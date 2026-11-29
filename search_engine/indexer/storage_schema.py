'''
storage_schema.py - defines SQLite schemas used by the indexer
'''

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
# we're consolidating documents.jsonl and lexicon.json into the index sqlite
# table, since it would be unreasonable to hold it all in memory, but loading
# small fragments of JSON will not be as performant as querying SQL, which i
# had theorized before but not moved forward with implementing
#
# this file defines the sqlite schema for the final and partial index tables

import sqlite3

Lexicon = dict[str, tuple[int, int, int]]
DocumentLookup = dict[int, tuple[str, int]]


FINAL_INDEX_DATABASE_CREATE_SCRIPT = \
    """
    CREATE TABLE documents (
        doc_id INTEGER PRIMARY KEY,
        url TEXT NOT NULL UNIQUE,
        token_count INTEGER NOT NULL CHECK (token_count >= 0)
    );
    
    CREATE TABLE terms (
        term TEXT PRIMARY KEY,
        offset INTEGER NOT NULL CHECK (offset >= 0),
        length INTEGER NOT NULL CHECK (length > 0),
        df INTEGER NOT NULL CHECK (df > 0)
    ) WITHOUT ROWID;
    """

PARTIAL_INDEX_DATABASE_CREATE_SCRIPT = \
    """
    CREATE TABLE postings (
        term TEXT PRIMARY KEY,
        df INTEGER NOT NULL CHECK (df > 0),
        data BLOB NOT NULL
            CHECK (
                typeof(data) = 'blob'
                AND length(data) > 0
            )
    ) WITHOUT ROWID;
    """

LEXICON_SELECTION_SCRIPT = "SELECT term, offset, length, df FROM terms"
DOCUMENT_SELECTION_SCRIPT = "SELECT doc_id, url, token_count FROM documents"


def initialize_final_database(connection: sqlite3.Connection) -> None:
    """
    Initializes a new final index database. The database stores document
    metadata, term locations in postings.bin, and format metadata.
    
    Args:
        connection (sqlite3.Connection): SQLite3 connection used for creation
    """
    connection.executescript(FINAL_INDEX_DATABASE_CREATE_SCRIPT)


def initialize_partial_database(connection: sqlite3.Connection) -> None:
    """
    Initializes a new temporary partial-index database. Each term has one BLOB
        containing its encoded positional postings.

    Args:
        connection (sqlite3.Connection): SQLite3 connection used for creation
    """
    connection.executescript(PARTIAL_INDEX_DATABASE_CREATE_SCRIPT)


def load_runtime_lexicon(connection: sqlite3.Connection) -> Lexicon:
    """
    Loads the lexicon into a compact in-memory dictionary. Each value is
    (offset, length, df).
    
    Args:
        connection (sqlite3.Connection): SQLite3 connection used for loading
    """
    return {
        term: (offset, length, df)
        for term, offset, length, df in connection.execute(
            LEXICON_SELECTION_SCRIPT
        )
    }


def load_runtime_documents(connection: sqlite3.Connection) -> DocumentLookup:
    """
    Loads document metadata into memory. Each value is (url, token_count),
    indexed by final doc_id.
    
    Args:
        connection (sqlite3.Connection): SQLite3 connection used for loading
    """
    return {
        doc_id: (url, token_count)
        for doc_id, url, token_count in connection.executescript(
            DOCUMENT_SELECTION_SCRIPT
        )
    }