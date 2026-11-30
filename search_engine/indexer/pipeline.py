'''
pipeline.py - coordinates corpus processing and index construction
'''

import sqlite3
from pathlib import Path

from search_engine.indexer.builder import InvertedIndex, add_document_to_index
from search_engine.indexer.reader import iter_documents
from search_engine.indexer.storage import (
    merge_partial_indexes,
    write_document_metadata_record,
    write_partial_index,
)

# defining the default number of documents processed per partial index
DEFAULT_DOCUMENTS_PER_PARTIAL = 10000
MIN_DOCUMENTS_PER_PARTIAL = 1

PARTIAL_INDEX_DIRECTORY_NAME = "partials"
INDEX_DATABASE_FILE_NAME = "index.sqlite3"
POSTINGS_FILE_NAME = "postings.bin"
DOCUMENT_METADATA_STAGING_FILE_NAME = ".documents_staging.sqlite3"

DOCUMENTS_INDEXED_KEY = "documents_indexed"
PARTIAL_INDEXES_KEY = "partial_indexes"
UNIQUE_TERMS_KEY = "unique_terms"


def get_partial_index_path(
    partial_index_directory: Path,
    file_number: int
) -> Path:
    """
    Constructs a deterministic filename for a partial index file.

    Args:
        partial_index_directory (Path): the directory in which the partial
            index file is kept
        file_number (int): the next number of partial index file to use here

    Returns:
        Path: the partial index file path
    """
    return partial_index_directory / f"partial_{file_number:05d}.sqlite3"