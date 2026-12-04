'''
pagerank.py - calculates and serializes PageRank scores per document
'''

import math
import os
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import BinaryIO

from search_engine.indexer.binary import (
    HEADER_SIZE,
    PAGERANK_MAGIC,
    PAGERANK_RECORD_SIZE,
    PAGERANK_RECORD_STRUCT,
    decode_header,
    encode_header,
)
from search_engine.indexer.storage_schema import PAGERANK_FORMAT_VERSION

AdjacencyList = Mapping[int, Sequence[int]]

DEFAULT_DAMPING_FACTOR = 0.85
DEFAULT_CONVERGENCE_THRESHOLD = 1e-10
DEFAULT_MAX_ITERATIONS = 100

TOTAL_PAGERANK_SCORE_RELATIVE_TOLERANCE = 1e-8
TOTAL_PAGERANK_SCORE_ABSOLUTE_TOLERANCE = 1e-10

TEMP_SUFFIX = ".tmp"
READ_BINARY_MODE = "rb"
EXCLUSIVE_BINARY_MODE = "xb"


def _validate_pagerank_parameters(damping_factor: float,
        convergence_threshold: float, max_iterations: int) -> None:
    """
    Helper that validates the given PageRank calculation parameters.
    """
    if not math.isfinite(damping_factor) or not 0 <= damping_factor < 1:
        raise ValueError("Damping factor must be finite and in [0, 1).")
    if (
        not math.isfinite(convergence_threshold)
        or convergence_threshold <= 0
    ):
        raise ValueError("Convergence threshold must be positive and finite.")
    if isinstance(max_iterations, bool) or not isinstance(max_iterations, int):
        raise TypeError("Maximum iterations must be an integer.")
    if max_iterations < 1:
        raise ValueError("Maximum iterations must be positive.")


def _validate_adjacency(adjacency: AdjacencyList, document_count: int) -> None:
    """
    Helper that validates the given adjacency list for the purposes of PageRank
    score calculation. Returns the total document count.
    """
    # validating adjacencies for each individual document
    for doc_id in range(document_count):
        if doc_id not in adjacency:
            raise ValueError(
                f"Graph is missing document ID {doc_id}."
            )
        targets = adjacency[doc_id]

        # handling type, ID range, ordering and self-link validation
        # all over the course of this loop
        previous_target = -1
        for target_id in targets:
            if (
                isinstance(target_id, bool)
                or not isinstance(target_id, int)
            ):
                raise TypeError("Graph target IDs must be integers.")

            if not 0 <= target_id < document_count:
                raise ValueError(
                    f"Invalid target ID {target_id} in document {doc_id}."
                )
            if target_id == doc_id:
                raise ValueError(
                    f"Self-link found for document {doc_id}."
                )
            if target_id <= previous_target:
                raise ValueError(
                    f"Unordered or duplicate targets for document {doc_id}."
                )
            
            previous_target = target_id


def calculate_pagerank(adjacency: AdjacencyList,
        damping_factor: float = DEFAULT_DAMPING_FACTOR,
        convergence_threshold: float = DEFAULT_CONVERGENCE_THRESHOLD,
        max_iterations: int = DEFAULT_MAX_ITERATIONS) -> list[float]:
    """
    Calculates PageRank scores with the given adjacency list. Dangling
    documents distribute their rank uniformly across the collection.
    The resulting score list is indexed by document ID.

    Args:
        adjacency (AdjacencyList): document IDs mapped to sorted outgoing
            target IDs
        damping_factor: probability of following an outgoing link
        convergence_threshold: maximum permitted difference between consecutive
            rank vectors
        max_iterations: maximum number of iterations before breaking out

    Returns:
        list[float]: PageRank scores indexed by document ID
    """
    # performing initial validation
    _validate_pagerank_parameters(
        damping_factor,
        convergence_threshold,
        max_iterations,
    )
    document_count = len(adjacency)
    _validate_adjacency(adjacency, document_count)
    
    # handling simple base case (empty adjacency list)
    if document_count == 0:
        return []

    # starting with uniform probability distribution as prescribed
    initial_rank = 1.0 / document_count
    ranks = [initial_rank] * document_count

    # iterating as many times as allowed by iteration cap
    for _ in range(max_iterations):
        # dangling documents have no outgoing edges,
        # so their rank is redistributed among all documents
        dangling_rank = sum(
            ranks[doc_id]
            for doc_id in range(document_count)
            if not adjacency[doc_id]
        )
        # incorporating dangling rank into base rank
        # (using same formula as standard PageRank contirbution)
        base_rank = (
            (1.0 - damping_factor) / document_count
            + damping_factor * dangling_rank / document_count
        )
        
        # storage for the modified ranks (to be assigned at end of iteration)
        next_ranks = [base_rank] * document_count

        # each source document distributes its rank equally among neighbors
        for source_id in range(document_count):
            targets = adjacency[source_id]
            if not targets:
                continue
            contribution = damping_factor * ranks[source_id] / len(targets)
            # adding contribution to each target
            for target_id in targets:
                next_ranks[target_id] += contribution

        # determining the difference between the overall ranks to determine
        # if convergence has occurred yet
        difference = sum(
            abs(next_ranks[doc_id] - ranks[doc_id])
            for doc_id in range(document_count)
        )

        ranks = next_ranks

        # breaking out if ranks have converged
        if difference <= convergence_threshold:
            break

    return ranks


def _validate_paths(temporary_path: Path, output_path: Path) -> None:
    """
    Helper that performs basic validation of the given paths.
    """
    if output_path.exists():
        raise FileExistsError(f"PageRank output already exists: {output_path}")
    if temporary_path.exists():
        raise FileExistsError(
            f"Temporary PageRank output already exists: {temporary_path}"
        )


def _validate_scores(scores: Sequence[float]) -> None:
    """
    Helper that performs basic validation of the given scores.
    """
    for score in scores:
        if not math.isfinite(score) or score < 0:
            raise ValueError("PageRank scores must be finite and nonnegative.")


def write_pagerank(scores: Sequence[float], output_path: Path) -> None:
    """
    Serializes PageRank scores into a binary file. Record position corresponds
    directly to document ID.

    Args:
        scores (Sequence[float]): PageRank scores ordered by document ID
        output_path (Path): destination path for the binary file
    """
    temporary_path = output_path.with_name(
        output_path.name + TEMP_SUFFIX
    )
    _validate_paths(temporary_path, output_path)
    # validating scores before creating the output file
    _validate_scores(scores)
    
    try:
        with temporary_path.open(EXCLUSIVE_BINARY_MODE) as pagerank_file:
            # writing the pagerank header
            pagerank_file.write(
                encode_header(
                    PAGERANK_MAGIC,
                    PAGERANK_FORMAT_VERSION,
                    len(scores),
                )
            )
            # writing struct-encoded score data
            for score in scores:
                pagerank_file.write(
                    PAGERANK_RECORD_STRUCT.pack(score)
                )

        # publishing only after the complete file has been written
        os.replace(temporary_path, output_path)

    except Exception:
        if temporary_path.exists():
            temporary_path.unlink()
        raise


def _validate_pagerank_file(pagerank_file: BinaryIO,
        document_count: int) -> bytes:
    """
    Validates the header and file size of PageRank data file at the given path.
    Returns the data from the pagerank file.
    """
    expected_size = document_count * PAGERANK_RECORD_SIZE
    data = pagerank_file.read(expected_size)
    
    # checking if the data has been somehow truncated
    if len(data) != expected_size:
        raise ValueError("Truncated PageRank data.")
    # checking if there is trailing data beyond the expected file end
    if pagerank_file.read(1):
        raise ValueError("Unexpected trailing data in PageRank file.")
    
    return data


def _validate_scores(scores: list[float]) -> None:
    """
    Helper to validate the calculated scores from a PageRank data file.
    """
    # score must be finite and nonnegative
    if any(not math.isfinite(score) or score < 0 for score in scores):
        raise ValueError("Invalid PageRank score in binary file.")
    
    # scores should add up to close to 1
    if scores and not math.isclose(
        sum(scores), 1.0,
        rel_tol = TOTAL_PAGERANK_SCORE_RELATIVE_TOLERANCE,
        abs_tol = TOTAL_PAGERANK_SCORE_ABSOLUTE_TOLERANCE
    ):
        raise ValueError("PageRank scores are not normalized.")


def read_pagerank(pagerank_path: Path) -> list[float]:
    """
    Loads and validates a serialized PageRank score file.
    
    Args:
        pagerank_path (Path): path to the PageRank score binary file
    
    Returns:
        list[float]: scores indexed by document ID
    """
    with pagerank_path.open(READ_BINARY_MODE) as pagerank_file:
        # reading the header
        header = pagerank_file.read(HEADER_SIZE)
        document_count = decode_header(
            header, PAGERANK_MAGIC, PAGERANK_FORMAT_VERSION
        )
        data = _validate_pagerank_file(pagerank_file, document_count)
    
    # constructing score list from the PageRank file data
    scores = [
        PAGERANK_RECORD_STRUCT.unpack_from(
            data, doc_id * PAGERANK_RECORD_SIZE
        )[0]
        for doc_id in range(document_count)
    ]
    _validate_scores(scores)
    
    return scores