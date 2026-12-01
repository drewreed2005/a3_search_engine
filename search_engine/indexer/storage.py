'''
storage.py - handles serialization and merging of inverted index data
'''

import heapq
import sqlite3
from collections.abc import Mapping
from math import isfinite, sqrt
from math import log as ln
from pathlib import Path

from search_engine.field_weighting import (
    DEFAULT_FIELD_WEIGHTS,
    calculate_field_weighted_tf,
)
from search_engine.indexer.binary import POSTINGS_MAGIC, encode_header
from search_engine.indexer.builder import InvertedIndex, Posting
from search_engine.indexer.posting_codec import decode_postings, encode_postings
from search_engine.indexer.storage_schema import (
    POSTINGS_FORMAT_VERSION,
    get_connection,
    get_ordered_term_postings_cursor,
    initialize_final_database,
    initialize_partial_database,
    insert_document_norms,
    insert_missing_document_norms,
    insert_postings,
    insert_term,
    validate_postings_format_version,
    validate_schema_version,
)
from search_engine.models import DocumentField

# heap entries in the merge logic contain term, source file index, and postings
HeapEntry = tuple[str, int, list[Posting]]
# partial record type alias
PartialRecord = tuple[str, int, int, bytes]
# (term, partial database index, document frequency, and posting list BLOB)

# used in helper
_PartialTraversalRecord = tuple[int, bytes, int]

WRITE_BINARY_MODE = "wb"


# updated storage structure for the index:
# index/
# |—— partials/
# |   |—— partial_00000.sqlite3
# |   |—— partial_00001.sqlite3
# |   |—— ...
# |—— index.sqlite3
# |—— postings.bin
# |—— graph.bin
# |—— pagerank.bin
#
# this file defines the sqlite schema for the final and partial index tables
# 
# the data that was formerly represented as JSON will still be represented
# similarly here, and will be held in memory for direct access


def write_partial_index(inverted_index: InvertedIndex, output_path: Path) -> None:
    """
    Writes an in-memory inverted index to a SQLite partial index database, with
    terms inserted in sorted order. Posting lists are encoded into binary BLOB
    representations with document frequency stored separately.

    Args:
        inverted_index (InvertedIndex): in-memory inverted index for one batch
        output_path (Path): destination path of the partial database
    """
    if output_path.exists():
        raise FileExistsError(
            f"Partial index file already exists: {output_path}"
        )
    # ensuring the target directory exists
    output_path.parent.mkdir(parents = True, exist_ok = True)
    
    # performing the postings data insertion
    try:
        with get_connection(output_path) as connection:
            # initializing this partial database
            initialize_partial_database(connection)
            
            # looping each term in order
            for term in sorted(inverted_index):
                postings = inverted_index[term]
                encoded_postings = encode_postings(postings)
                # performing the actual database insertion
                insert_postings(
                    connection,
                    term = term,
                    df = len(postings),
                    postings_data = encoded_postings
                )
    
    except Exception:
        # making sure not to leave a partially-written database
        # (that could be mistaken for a successfully completed partial index)
        if output_path.exists():
            output_path.unlink()
        raise


def _validate_paths(partial_paths: list[Path], final_database_path: Path,
        postings_path: Path) -> None:
    """
    Helper that handles validation of the partial idnex paths, the final
    database path, and the postings path as they are used in the partial index
    merging function.
    """
    # ensuring the files do not yet exist
    if final_database_path.exists():
        raise FileExistsError(
            f"Final index database already exists: {final_database_path}"
        )
    if postings_path.exists():
        raise FileExistsError(
            f"Postings binary file already exists: {postings_path}"
        )
    # ensuring all partial paths are valid and exist
    for partial_path in partial_paths:
        if not partial_path.is_file():
            raise FileNotFoundError(
                f"Partial index database not found: {partial_path}"
            )
    
    if final_database_path.resolve() == postings_path.resolve():
        raise ValueError("Final database and postings paths must differ.")


def _advance_partial_cursor(cursors: list[sqlite3.Cursor],
        heap: list[PartialRecord], cursor_index: int) -> None:
    """
    Helper that reads the next term record from one partial database into the
    merge heap.
    """
    # selecting using the cursor index
    row = cursors[cursor_index].fetchone()
    
    if row is not None:
        term, df, data = row
        
        # pushing the partial record data with heapq
        heapq.heappush(
            heap,
            (term, cursor_index, df, data),
        )


def _initialize_partial_cursors(
    connections: list[sqlite3.Connection]
) -> tuple[list[sqlite3.Cursor], list[PartialRecord]]:
    """
    Helper that initializes one sorted term cursor per partial database,
    returning first a list of those cursors and then the initalized merge heap.
    """
    cursors: list[sqlite3.Cursor] = []
    heap: list[PartialRecord] = []
    
    for connection in connections:
        # getting the sorted term access cursor
        cursor = get_ordered_term_postings_cursor(connection)
        cursors.append(cursor)
        # advancing once to initialize the heap
        _advance_partial_cursor(cursors, heap, len(cursors) - 1)
    
    return cursors, heap


def _merge_term_postings(
    partial_records: list[_PartialTraversalRecord]
) -> tuple[Posting, ...]:
    """
    Helper that decodes and merges posting lists for one term across partial
    indexes. Lists are merged by document ID independently of the order in
    which they were supplied.
    """
    # decoding the data for each of the partial records
    decoded_lists = [
        decode_postings(data, df)
        for df, data, _ in partial_records
    ]
    
    # establishing the merge iterator for the heap
    # sorted by document ID per posting
    merged_iterator = heapq.merge(
        *decoded_lists, key = lambda posting: posting.doc_id
    )
    
    # getting postings data with the merge generator
    merged_postings = []
    previous_doc_id = -1    # used for validation
    for posting in merged_iterator:
        if posting.doc_id <= previous_doc_id:
            raise ValueError(
                f"Duplicate or unordered document ID {posting.doc_id} "
                "while merging partial indexes."
            )
        
        merged_postings.append(posting)
        previous_doc_id = posting.doc_id
    
    return tuple(merged_postings)


def _accumulate_document_norm_squares(
    postings: tuple[Posting, ...],
    norm_squares: dict[int, float],
    field_weights: Mapping[DocumentField, float] = DEFAULT_FIELD_WEIGHTS
) -> None:
    """
    Adds each posting's squared log-TF weight to its document's running
    vector-length total. A document contributes once per term because each
    posting represents one distinct term in that document.
    """
    for posting in postings:
        weighted_tf = calculate_field_weighted_tf(
            posting, field_weights
        )
        document_weight = 1.0 + ln(weighted_tf)
        
        norm_squares[posting.doc_id] = (
            norm_squares.get(posting.doc_id, 0.0)
            + document_weight ** 2
        )


def merge_partial_indexes(
    partial_paths: list[Path],
    final_database_path: Path,
    postings_path: Path,
    norm_squares: dict[int, float] | None = None,
    *,
    field_weights: Mapping[DocumentField, float] = DEFAULT_FIELD_WEIGHTS
) -> int:
    """
    Merges the SQLite partial indexes into the final SQLite and binary index
    files. Partial databases are read in lexicographic term order; posting
    lists for matching terms are decoded, merged by document ID, and re-
    encoded into the postings binary file. Offsets and lengths are recorded
    in the final database.
    
    Args:
        partial_paths (list[Path]): paths to completed partial index databases
        final_database_path (Path): destination for the final SQLite index
        postings_path (Path): destination for the full postings file
    
    Returns:
        int: the number of distinct terms written to the final index
    """
    # validating the provided paths
    _validate_paths(partial_paths, final_database_path, postings_path)
    
    # ensuring the path directories exist
    final_database_path.parent.mkdir(parents = True, exist_ok = True)
    postings_path.parent.mkdir(parents = True, exist_ok = True)
    
    partial_connections: list[sqlite3.Connection] = []
    final_connection: sqlite3.Connection | None = None
    
    try:
        # establishing connections
        for partial_path in partial_paths:
            connection = get_connection(partial_path)

            # validating all partial databases
            try:
                validate_schema_version(connection)
                validate_postings_format_version(connection)
            except Exception:
                connection.close()
                raise
            
            partial_connections.append(connection)

        # creating the final index database
        final_connection = get_connection(final_database_path)
        initialize_final_database(final_connection)

        # establishing cursors for each connection
        cursors, heap = _initialize_partial_cursors(partial_connections)
                
        # writing postings information
        term_count = 0
        with postings_path.open(WRITE_BINARY_MODE) as postings_file:
            # reserving header space
            postings_file.write(
                encode_header(POSTINGS_MAGIC, POSTINGS_FORMAT_VERSION, 0)
            )
            # (0 is the placeholder record count until it is determined here)
        
            # processing terms in lexicographic order
            while heap:
                current_term = heap[0][0]
                partial_records: _PartialTraversalRecord = []
                # (not all of the PartialRecord alias data; has cursor index)
                
                # collecting all occurrences of the term across the partial DBs
                while heap and heap[0][0] == current_term:
                    _, cursor_index, df, data = heapq.heappop(heap)
                    partial_records.append((df, data, cursor_index))
                    
                    # advancing cursors that read a record in
                    _advance_partial_cursor(cursors, heap, cursor_index)
                
                # merging the posting list
                merged_postings = _merge_term_postings(partial_records)
                # handling norm accumulations if possible
                if norm_squares is not None:
                    _accumulate_document_norm_squares(
                        merged_postings,
                        norm_squares,
                        field_weights
                    )
                # encoding the combined posting list
                encoded_postings = encode_postings(merged_postings)
                
                # recording the location of the posting list
                offset = postings_file.tell()
                postings_file.write(encoded_postings)
                length = len(encoded_postings)
                df = len(merged_postings)
                insert_term(
                    final_connection,
                    term = current_term,
                    offset = offset,
                    length = length,
                    df = df
                )
                
                term_count += 1
            
            # establishing the completed header information
            postings_file.seek(0)
            postings_file.write(
                encode_header(
                    POSTINGS_MAGIC,
                    POSTINGS_FORMAT_VERSION,
                    term_count
                )
            )
        
        # finally committing and returning
        final_connection.commit()
        return term_count
    
    # handling SQL exceptions
    except Exception:
        # incomplete final indexes must never be mistakeable for valid ones
        if final_connection is not None:
            final_connection.rollback()
        # explicitly deleting unfinished files
        for output_path in (final_database_path, postings_path):
            if output_path.exists():
                output_path.unlink()
        
        raise
    
    # ensuring all connections are closed even if an exception occurs
    finally:
        if final_connection is not None:
            final_connection.close()
        
        for connection in partial_connections:
            connection.close()


def write_document_norms(final_database_path: Path,
        norm_squares: dict[int, float]) -> None:
    """
    Converts accumulated squared vector lengths into document norms and
    writes them in the final index database. Documents without indexed terms
    are assigned a norm of zero.
    """
    document_norms: list[tuple[int, float]] = []

    for doc_id, squared_length in norm_squares.items():
        if not isfinite(squared_length) or squared_length < 0.0:
            raise ValueError(
                f"Invalid squared vector length for document {doc_id}."
            )

        document_norms.append((doc_id, sqrt(squared_length)))

    # writing norms to the final database
    connection = get_connection(final_database_path)
    try:
        insert_document_norms(connection, document_norms)
        insert_missing_document_norms(connection)
        connection.commit()
    except Exception:
        # rolling back in case of an issue
        connection.rollback()
        raise
    finally:
        # this does force explicit closing rather than context manager entry
        connection.close()