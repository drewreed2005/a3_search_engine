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
# this file defines the sqlite schema for the partial and final index tables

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



def initialize_final_database(connection: sqlite3.Connection) -> None:
    """
    Initializes a new final index database. The database stores document
    metadata, term locations in postings.bin, and format metadata. The lexicon
    is loaded into memory by the search application at startup rather than
    queried for every search term.
    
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
    


def load_runtime_lexicon(connection: sqlite3.Connection) -> Lexicon:
    """
    Load the lexicon into a compact in-memory dictionary. Each value is
    (offset, length, df).
    
    Args:
        connection (sqlite3.Connection): SQLite3 connection used for loading
    """
    


def load_runtime_documents(connection: sqlite3.Connection) -> DocumentLookup:
    """
    Load document metadata into memory. Each value is (url, token_count),
    indexed by final doc_id.
    
    Args:
        connection (sqlite3.Connection): SQLite3 connection used for loading
    """
    