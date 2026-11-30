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


# (i anticipate that this primary metadata will likely be needed on its own,
#  so it's nice to have this narrower utility function for later)
def load_document_urls(connection: sqlite3.Connection) -> dict[int, str]:
    """
    Loads the document ID-to-URL mapping from the final index database.

    Args:
        connection (sqlite3.Connection): SQLite3 connection used for loading
    
    Returns:
        dict[int, str]: document ID-to-URL mapping structure
    """
    return {
        doc_id: url
        for doc_id, (url, _) in load_document_metadata(connection).items()
    }