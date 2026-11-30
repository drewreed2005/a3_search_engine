'''
retrieval.py - runtime index access and document retrieval
'''

# we will get to implementing non-boolean mechanics soon

from pathlib import Path

from search_engine.indexer.storage_schema import (
    DocumentLookup,
    Lexicon,
    get_connection,
    load_runtime_lexicon,
    validate_postings_format_version,
    validate_schema_version,
)
from search_engine.models import Posting
from search_engine.search.metadata import load_document_metadata

# type alias mapping matching document IDs to postings for each query term
DocumentMatches = dict[int, dict[str, Posting]]


class IndexReader:
    """
    Provides runtime access to the final SQLite and binary index data. Lexicon
    and document metadata are loaded into memory while posting lists remain
    on disk, read selectively with byte offset.
    """
    
    def __init__(self, database_path: Path, postings_path: Path):
        # performing basic validation
        self._validate_paths(database_path, postings_path)
        
        # getting needed information from the database with a connection
        connection = get_connection(database_path)
        try:
            # validating before loading all the data
            validate_schema_version(connection)
            validate_postings_format_version(connection)
            self.lexicon: Lexicon = load_runtime_lexicon(connection)
            self.documents: DocumentLookup = load_document_metadata(connection)
        finally:
            connection.close()
        
        # getting postings file info
        
    
    @staticmethod
    def _validate_paths(database_path: Path, postings_path: Path) -> None:
        """
        Static helper method that performs basic validation of given index
        file paths.
        """
        if not database_path.is_file():
            raise FileNotFoundError(
                f"Index database not found: {database_path}"
            )
        
        if not postings_path.is_file():
            raise FileNotFoundError(
                f"Postings file not found: {postings_path}"
            )