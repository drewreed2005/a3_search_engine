'''
metadata.py - loads document metadata from the final SQLite index
'''

import sqlite3

from search_engine.indexer.storage_schema import DocumentLookup, load_runtime_documents


def load_document_metadata(connection: sqlite3.Connection) -> DocumentLookup:
    """
    Loads document metadata into an in-memory lookup structure, which maps each
    document ID to its URL and token count. Loads only once to avoid repeated
    querying during searching.
    
    Args:
        connection (sqlite3.Connection): SQLite3 connection used for loading
    
    Returns:
        DocumentLookup: the document ID to metadata mapping structure
    """
    return load_runtime_documents(connection)