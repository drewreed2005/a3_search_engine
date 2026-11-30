'''
graph.py - resolves document hyperlinks and constructs the directed link graph
'''

import os
import sqlite3
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import BinaryIO
from urllib.parse import urljoin

from search_engine.indexer.binary import (
    GRAPH_MAGIC,
    HEADER_SIZE,
    VARINT_CONTINUE,
    VARINT_NUM_BYTES,
    decode_header,
    decode_varint,
    encode_header,
    encode_varint,
)
from search_engine.indexer.reader import normalize_url
from search_engine.indexer.storage_schema import (
    GRAPH_FORMAT_VERSION,
    get_ordered_link_edge_cursor,
    get_ordered_link_reference_cursor,
    insert_link_edge,
)

URLToDocID = Mapping[str, int]
AdjacencyList = Mapping[int, Sequence[int]]

LINK_FETCH_CAP = 1000

GRAPH_TEMP_SUFFIX = ".tmp"
GRAPH_READ_BUFFER_SIZE = 1

READ_BINARY_MODE = "rb"
EXCLUSIVE_BINARY_MODE = "xb"

FIRST_SOURCE_DOC_ID = 0


def resolve_base_url(source_url: str, base_href: str | None) -> str | None:
    """
    Resolves and normalizes a document's base URL. If no base href exists, a
    document's own URL is used for resolution.

    Args:
        source_url (str): the URL of the source document
        base_href (str | None): the document's base href, or None if it does
            not exist

    Returns:
        str | None: normalized HTTP(S) base URL, or None if invalid
    """
    try:
        normalized_source = normalize_url(source_url)
        
        # returning according to the source URL if no base href exists
        if base_href is None:
            return normalized_source
        
        # otherwise, we join with the base href
        return normalize_url(urljoin(normalized_source, base_href))
    
    except (TypeError, ValueError):
        # log?
        return None


def resolve_link_url(base_url: str | None, href: str) -> str | None:
    """
    Resolves an anchor reference with its base URL. Only absolute HTTP(S)
    destinations are allowed; the returned URL uses the same normalization
    rules as the indexed document URLs for consistency.

    Args:
        base_url (str | None): the document's base URL, or None if it does not
            exist
        href (str): the anchor reference to be resolved

    Returns:
        str | None: normalized destination URL, or None if invalid
    """
    # simple base case
    if base_url is None:
        return None
    
    # normalizing and handling any invalid formatting gracefully
    try:
        return normalize_url(urljoin(base_url, href.strip()))
    except (TypeError, ValueError):
        # log?
        return None


def resolve_staged_link_edges(connection: sqlite3.Connection,
        url_to_doc_id: URLToDocID) -> int:
    """
    Resolves staged hyperlink references into deduplicated graph edges.
    Only links pointing to admitted documents are retained. Ignores self-links,
    invalid URLs, unsupported schemes, and other external destinations.

    Args:
        connection: SQLite connection to the staging database
        url_to_doc_id: normalized URL-to-document ID mapping

    Returns:
        int: number of unique directed edges inserted
    """
    # creating the ordered link reference cursor for traversal
    cursor = get_ordered_link_reference_cursor(connection)

    # stat to return
    edges_inserted = 0
    # base values to be modified throughout iteration
    current_source_id = None
    resolved_base_url = None

    # looping through many links at a time
    while rows := cursor.fetchmany(LINK_FETCH_CAP):
        for (
            source_doc_id, source_url, base_href, link_order, href
        ) in rows:
            # each source document's base URL is resolved once
            if source_doc_id != current_source_id:
                current_source_id = source_doc_id
                resolved_base_url = resolve_base_url(source_url, base_href)

            # handling documens without anchors (returned by the left join)
            if href is None:
                continue
            
            target_url = resolve_link_url(resolved_base_url, href)
            # skipping if there is no target URL
            if target_url is None:
                continue
            
            # only retaining destinations that exist in the final index
            target_doc_id = url_to_doc_id.get(target_url)
            # if the document ID does not exist, we konw it doesn't
            if target_doc_id is None:
                continue

            # ignoring self-links
            if target_doc_id == source_doc_id:
                continue

            # duplicate links are handled here by "INSERT OR IGNORE"
            if insert_link_edge(connection, source_doc_id, target_doc_id):
                edges_inserted += 1

    return edges_inserted


def _validate_document_count(document_count: int) -> None:
    """
    Helper to validate supplied document count argument.
    """
    if not isinstance(document_count, int):
        raise TypeError("Document count must be an integer.")
    if not 0 <= document_count <= (1 << 64) - 1:
        raise ValueError("Document count is outside the unsigned 64-bit range.")


def _validate_paths(output_path: Path, temporary_path: Path) -> None:
    """
    Helper to validate the path and its derivative temporary file path.
    """
    if output_path.exists():
        raise FileExistsError(f"Graph output already exists: {output_path}")
    if temporary_path.exists():
        raise FileExistsError(
            f"Temporary graph output already exists: {temporary_path}"
        )


def _validate_graph_source_id(source_doc_id: int, edge_source_id: int) -> None:
    """
    Helper that validates the source document ID with edge source ID.
    """
    if edge_source_id < source_doc_id:
        raise ValueError(
            "Invalid graph source document ID: "
            f"{edge_source_id}"
        )


def _validate_graph_target_id(source_doc_id: int, target_doc_id: int,
        previous_target_id: int, document_count: int) -> None:
    """
    Helper that validates the target document ID considering the source info.
    """
    if not 0 <= target_doc_id < document_count:
        raise ValueError(
            "Invalid graph target document ID: "
            f"{target_doc_id}"
        )
    if target_doc_id == source_doc_id:
        raise ValueError(
            f"Self-link found for document {source_doc_id}"
        )
    if target_doc_id <= previous_target_id:
        raise ValueError(
            "Duplicate or unordered targets for document "
            f"with ID {source_doc_id}."
        )


def _write_target_data(graph_file: BinaryIO, targets: list[int]) -> int:
    """
    Helper that writes the target ID info (as deltas when appropriate) to the
    open graph file. Returns the final target ID.
    """
    # first target is absolute; later ones are deltas
    # (same as for document IDs previously)
    previous_target_id = 0

    for target_index, target_doc_id in enumerate(targets):
        target_delta = (
            target_doc_id
            if target_index == 0
            else target_doc_id - previous_target_id
        )

        graph_file.write(encode_varint(target_delta))
        previous_target_id = target_doc_id
    
    return previous_target_id


def write_graph(connection: sqlite3.Connection, output_path: Path,
        document_count: int) -> int:
    """
    Serializes the staged directed graph into a binary file. Every indexed
    document receives a single adjacency record, including those with no
    outgoing edges.

    Args:
        connection (sqlite3.Connection): SQLite connection containing resolved
            link edges
        output_path (Path): destination path for graph binary file
        document_count (int): numebr of indexed documents

    Returns:
        int: the number of unique directed edges written
    """
    _validate_document_count(document_count)
    temporary_path = output_path.with_name(
        output_path.name + GRAPH_TEMP_SUFFIX
    )
    _validate_paths(output_path, temporary_path)
    
    # getting the cursor used for link edge traversal
    cursor = get_ordered_link_edge_cursor(connection)
    edges_written = 0
    next_edge = cursor.fetchone()
    
    try:
        with temporary_path.open(EXCLUSIVE_BINARY_MODE) as graph_file:
            # writing the graph file header
            graph_file.write(
                encode_header(
                    GRAPH_MAGIC,
                    GRAPH_FORMAT_VERSION,
                    document_count
                )
            )
            
            previous_doc_id = 0
            for source_doc_id in range(document_count):
                # collecting this document's sorted outgoing targets
                targets: list[int] = []
                previous_target_id = -1
                
                while next_edge is not None:
                    edge_source_id, target_doc_id = next_edge
                    
                    _validate_graph_source_id(source_doc_id, edge_source_id)
                    
                    if edge_source_id > source_doc_id:
                        break
                    
                    _validate_graph_target_id(source_doc_id, target_doc_id,
                        previous_target_id, document_count)
                    
                    targets.append(target_doc_id)
                    previous_target_id = target_doc_id
                    edges_written += 1
                    
                    next_edge = cursor.fetchone()
                
                # first document ID is stored absolutely; subsequent are deltas
                # (mirroring previous binary serialization implementations)
                document_delta = (
                    source_doc_id
                    if source_doc_id == FIRST_SOURCE_DOC_ID
                    else source_doc_id - previous_doc_id
                )
                
                # writing the encoded information
                graph_file.write(encode_varint(document_delta))
                graph_file.write(encode_varint(len(targets)))
                
                # writing the encoded target information
                previous_target_id = _write_target_data(graph_file, targets)

                previous_doc_id = source_doc_id
            
            if next_edge is not None:
                raise ValueError(
                    "Graph conains an edge with an invalid source ID: "
                    f"{next_edge[0]}"
                )
        
        # publishing the completed file only after success
        os.replace(temporary_path, output_path)
    
    except Exception:
        # deleting the temporary file
        if temporary_path.exists():
            temporary_path.unlink()
        raise

    finally:
        # ensuring the cursor is closed regardless of errors
        cursor.close()

    return edges_written


def _read_varint(file: BinaryIO) -> int:
    """
    Reads and decodes one unsigned varint from the given binary IO data.

    Args:
        file (BinaryIO): the file to read from at the target position

    Returns:
        int: the varint value
    """
    encoded = bytearray()

    for _ in range(VARINT_NUM_BYTES):
        byte = file.read(GRAPH_READ_BUFFER_SIZE)

        if not byte:
            raise ValueError("Truncated graph varint.")

        encoded.extend(byte)

        if not byte[0] & VARINT_CONTINUE:
            value, offset = decode_varint(encoded)

            if offset != len(encoded):
                raise ValueError("Invalid graph varint.")

            return value

    raise ValueError("Invalid or oversized graph varint.")


def _validate_doc_id(doc_id: int, expected_doc_id: int) -> None:
    """
    Helper that validates the given document ID with its expected value.
    """
    if doc_id != expected_doc_id:
        raise ValueError(
            f"Unexpected graph document ID: {doc_id}; "
            f"expected {expected_doc_id}."
        )


def _validate_out_degree(doc_id: int, out_degree: int,
        document_count: int) -> None:
    """
    Helper that validates the given out degree for a document using the total
    document count provided.
    """
    if out_degree > document_count:
        raise ValueError(
            f"Invalid out degree for document {doc_id}."
        )


def _validate_read_target_id(target_doc_id: int, doc_id: int, target_index: int,
        previous_target_id: int, document_count: int) -> None:
    """
    Helper that validates the target document ID given the other provided ID
    and counts information.
    """
    if target_doc_id >= document_count:
        raise ValueError(
            f"Target document ID outside graph range: "
            f"{target_doc_id}."
        )
    if target_index > 0 and target_doc_id <= previous_target_id:
        raise ValueError(
            f"Unordered or duplicate targets for document "
            f"{doc_id}."
        )
    if target_doc_id == doc_id:
        raise ValueError(
            f"Self-link found for document {doc_id}."
        )


def _read_target_data(graph_file: BinaryIO, doc_id: int, out_degree: int,
        document_count: int) -> tuple[list[int]]:
    """
    Helper that reads the target ID info from the given graph file, validating
    with the other provided arguments.
    """
    targets = []
    previous_target_id = 0
    
    for target_index in range(out_degree):
        # resolving the target document ID from the delta data
        target_delta = _read_varint(graph_file)
        target_doc_id = (
            target_delta
            if target_index == 0
            else previous_target_id + target_delta
        )
        
        _validate_read_target_id(target_doc_id, doc_id, target_index,
                previous_target_id, document_count)

        targets.append(target_doc_id)
        previous_target_id = target_doc_id
    
    return targets


def read_graph(graph_path: Path) -> AdjacencyList:
    """
    Loads and validates a serialized directed graph.
    
    Args:
        graph_path (Path): path to the serialized directed graph

    Returns:
        dict[int, tuple[int, ...]]: document IDs mapped to sorted target IDs
    """
    # storage for adjacency data
    adjacency: AdjacencyList = {}

    with graph_path.open(READ_BINARY_MODE) as graph_file:
        # reading the header
        header = graph_file.read(HEADER_SIZE)
        document_count = decode_header(
            header,
            GRAPH_MAGIC,
            GRAPH_FORMAT_VERSION
        )

        previous_doc_id = 0
        for expected_doc_id in range(document_count):
            # reading document delta data from the graph file
            document_delta = _read_varint(graph_file)

            doc_id = (
                document_delta
                if expected_doc_id == 0
                else previous_doc_id + document_delta
            )
            _validate_doc_id(doc_id, expected_doc_id)

            # determining outward facing degree
            out_degree = _read_varint(graph_file)
            _validate_out_degree(doc_id, out_degree, document_count)

            targets = _read_target_data(
                graph_file, doc_id, out_degree, document_count
            )

            adjacency[doc_id] = tuple(targets)
            previous_doc_id = doc_id

        if graph_file.read(1):
            raise ValueError("Unexpected trailing data in graph file.")
    
    return adjacency