'''
pagerank.py - calculates and serializes PageRank scores per document
'''

import math
from collections.abc import Sequence
from pathlib import Path

from search_engine.indexer.binary import PAGERANK_MAGIC, decode_header, encode_header
from search_engine.indexer.storage_schema import PAGERANK_FORMAT_VERSION

DEFAULT_DAMPING_FACTOR = 0.85
DEFAULT_CONVERGENCE_THRESHOLD = 1e-10
DEFAULT_MAX_ITERATIONS = 100

TEMP_SUFFIX = ".tmp"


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
    Serializes PageRank scores into a binary file.

    Each record is one big-endian 64-bit floating-point score. Record
    position corresponds directly to document ID.

    Args:
        scores: PageRank scores ordered by document ID
        output_path: destination path for the binary file
    """
    temporary_path = output_path.with_name(
        output_path.name + TEMP_SUFFIX
    )
    _validate_paths(temporary_path, output_path)
    # validating scores before creating the output file
    _validate_scores(scores)