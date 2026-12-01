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
# this file defines the sqlite schema for the final and partial index tables
# 
# the data that was formerly represented as JSON will still be represented
# similarly here, and will be held in memory for direct access

import math
import sqlite3
from collections.abc import Mapping
from pathlib import Path

from search_engine.models import ExtractedLinks

Lexicon = dict[str, tuple[int, int, int]]
DocumentLookup = dict[int, tuple[str, int]]
DocumentVectorNorms = Mapping[int, float]

SCHEMA_VERSION = 2
POSTINGS_FORMAT_VERSION = 1
GRAPH_FORMAT_VERSION = 1
PAGERANK_FORMAT_VERSION = 1
SCHEMA_VERSION_COLUMN_NAME = "schema_version"
POSTINGS_FORMAT_VERSION_COLUMN_NAME = "postings_format_version"
GRAPH_FORMAT_VERSION_COLUMN_NAME = "graph_format_version"
PAGERANK_FORMAT_VERSION_COLUMN_NAME = "pagerank_format_version"

MINIMUM_BATCH_SIZE = 1
DEFAULT_BATCH_SIZE = 1000

FOREIGN_KEY_PRAGMA = "PRAGMA foreign_keys = ON"

FINAL_INDEX_DATABASE_CREATE_SCRIPT = \
    """
    CREATE TABLE metadata (
        key TEXT PRIMARY KEY,
        value TEXT NOT NULL
    ) WITHOUT ROWID;
    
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
    
    CREATE TABLE document_norms (
        doc_id INTEGER PRIMARY KEY
            REFERENCES documents(doc_id),
        norm REAL NOT NULL CHECK (norm >= 0)
    );
    """
PARTIAL_INDEX_DATABASE_CREATE_SCRIPT = \
    """
    CREATE TABLE metadata (
        key TEXT PRIMARY KEY,
        value TEXT NOT NULL
    ) WITHOUT ROWID;
    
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
DOCUMENT_METADATA_STAGING_CREATE_SCRIPT = \
    """
    CREATE TABLE documents (
        doc_id INTEGER PRIMARY KEY,
        url TEXT NOT NULL UNIQUE,
        token_count INTEGER NOT NULL CHECK (token_count >= 0)
    );

    CREATE TABLE link_sources (
        source_doc_id INTEGER PRIMARY KEY,
        base_href TEXT
    );

    CREATE TABLE link_references (
        source_doc_id INTEGER NOT NULL,
        link_order INTEGER NOT NULL CHECK (link_order >= 0),
        href TEXT NOT NULL,
        PRIMARY KEY (source_doc_id, link_order)
    ) WITHOUT ROWID;
    
    CREATE TABLE link_edges (
        source_doc_id INTEGER NOT NULL,
        target_doc_id INTEGER NOT NULL,
        PRIMARY KEY (source_doc_id, target_doc_id)
    ) WITHOUT ROWID;
    """

LEXICON_SELECTION_SCRIPT = "SELECT term, offset, length, df FROM terms"
DOCUMENT_SELECTION_SCRIPT = "SELECT doc_id, url, token_count FROM documents"
SCHEMA_VERSION_SELECTION_SCRIPT = "SELECT value FROM metadata WHERE key = 'schema_version'"
PAGERANK_FORMAT_VERSION_SELECTION_SCRIPT = \
    """
    SELECT value
    FROM metadata
    WHERE key = 'pagerank_format_version'
    """
POSTINGS_FORMAT_VERSION_SELECTION_SCRIPT = \
    """
    SELECT value
    FROM metadata
    WHERE key = 'postings_format_version'
    """

ORDERED_TERM_POSTINGS_SELECTION_SCRIPT = \
    """
    SELECT term, df, data
    FROM postings
    ORDER BY term
    """
ORDERED_DOCUMENT_NORMS_SELECTION_SCRIPT = \
    """
    SELECT doc_id, norm
    FROM document_norms
    ORDER BY doc_id
    """
ORDERED_DOCUMENT_METADATA_SELECTION_SCRIPT = \
    """
    SELECT doc_id, url, token_count
    FROM documents
    ORDER BY doc_id
    """
ORDERED_LINK_REFERENCE_SELECTION_SCRIPT = \
    """
    SELECT
        sources.source_doc_id,
        documents.url,
        sources.base_href,
        references_table.link_order,
        references_table.href
    FROM link_sources AS sources
    JOIN documents
        ON documents.doc_id = sources.source_doc_id
    LEFT JOIN link_references AS references_table
        ON sources.source_doc_id = references_table.source_doc_id
    ORDER BY sources.source_doc_id, references_table.link_order
    """
ORDERED_LINK_EDGE_SELECTION_SCRIPT = \
    """
    SELECT source_doc_id, target_doc_id
    FROM link_edges
    ORDER BY source_doc_id, target_doc_id
    """

METADATA_INSERTION_SCRIPT = "INSERT INTO metadata (key, value) VALUES (?, ?)"
POSTINGS_INSERTION_SCRIPT = \
    """
    INSERT INTO postings (term, df, data)
    VALUES (?, ?, ?)
    """
TERM_INSERTION_SCRIPT = \
    """
    INSERT INTO terms (term, offset, length, df)
    VALUES (?, ?, ?, ?)
    """
DOCUMENT_NORM_INSERTION_SCRIPT = \
    """
    INSERT INTO document_norms (doc_id, norm)
    VALUES (?, ?)
    """
DOCUMENT_INSERTION_SCRIPT = \
    """
    INSERT INTO documents (doc_id, url, token_count)
    VALUES (?, ?, ?)
    """
MISSING_DOCUMENT_NORMS_INSERTION_SCRIPT = \
    """
    INSERT INTO document_norms (doc_id, norm)
    SELECT documents.doc_id, 0.0
    FROM documents
    LEFT JOIN document_norms
        ON document_norms.doc_id = documents.doc_id
    WHERE document_norms.doc_id IS NULL
    """
LINK_SOURCE_INSERTION_SCRIPT = \
    """
    INSERT INTO link_sources (source_doc_id, base_href)
    VALUES (?, ?)
    """
LINK_REFERENCE_INSERTION_SCRIPT = \
    """
    INSERT INTO link_references (source_doc_id, link_order, href)
    VALUES (?, ?, ?)
    """
LINK_EDGE_INSERTION_SCRIPT = \
    """
    INSERT OR IGNORE INTO link_edges (source_doc_id, target_doc_id)
    VALUES (?, ?)
    """


def get_connection(path: Path) -> sqlite3.Connection:
    """
    Creates a SQLite3 connection object associated with the given path.

    Args:
        path (Path): path to the file to which a connection should be generated

    Returns:
        sqlite3.Connection: a SQLite3 connection to the specified path
    """
    # enforcing type
    if not isinstance(path, (Path, str)):
        raise TypeError(f"Expected path-readable object (got {type(path).__name__}).")
    
    # handling any errors associated with beginning this connection
    try:
        # (we could ensure the parent directories exist here, but that is more
        #  likely an outside responsibility, so i chose not to)
        connection = sqlite3.connect(path)
        # enforcing foreign key constraints for safety
        connection.execute(FOREIGN_KEY_PRAGMA)
        return connection
        
    except sqlite3.OperationalError as error:
        raise sqlite3.OperationalError(
            f"Unable to open SQLite database at \"{path}\": {error}"
        ) from error


def initialize_final_database(connection: sqlite3.Connection) -> None:
    """
    Initializes a new final index database. The database stores document
    metadata, term locations in postings.bin, and format metadata.
    
    Args:
        connection (sqlite3.Connection): SQLite3 connection used for creation
    """
    connection.executescript(FINAL_INDEX_DATABASE_CREATE_SCRIPT)
    
    connection.executemany(
        METADATA_INSERTION_SCRIPT,
        [
            (SCHEMA_VERSION_COLUMN_NAME, str(SCHEMA_VERSION)),
            (POSTINGS_FORMAT_VERSION_COLUMN_NAME, str(POSTINGS_FORMAT_VERSION)),
            (GRAPH_FORMAT_VERSION_COLUMN_NAME, str(GRAPH_FORMAT_VERSION)),
            (PAGERANK_FORMAT_VERSION_COLUMN_NAME, str(PAGERANK_FORMAT_VERSION))
        ],
    )


def initialize_partial_database(connection: sqlite3.Connection) -> None:
    """
    Initializes a new temporary partial-index database. Each term has one BLOB
        containing its encoded positional postings.

    Args:
        connection (sqlite3.Connection): SQLite3 connection used for creation
    """
    connection.executescript(PARTIAL_INDEX_DATABASE_CREATE_SCRIPT)
    
    connection.executemany(
        METADATA_INSERTION_SCRIPT,
        [
            (SCHEMA_VERSION_COLUMN_NAME, str(SCHEMA_VERSION)),
            (POSTINGS_FORMAT_VERSION_COLUMN_NAME, str(POSTINGS_FORMAT_VERSION))
        ],
    )


def initialize_document_staging_database(connection: sqlite3.Connection) -> None:
    """
    Initializes a temporary database for document metadata staging. The staging
    database prevents the indexing pipeline from retaining every single
    document's metadata in memory.
    """
    connection.executescript(DOCUMENT_METADATA_STAGING_CREATE_SCRIPT)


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
        for doc_id, url, token_count in connection.execute(
            DOCUMENT_SELECTION_SCRIPT
        )
    }


def load_runtime_document_norms(connection: sqlite3.Connection) -> DocumentVectorNorms:
    """
    Loads persisted document vector norms, keyed by document ID.
    
    Args:
        connection (sqlite3.Connection): SQLite3 connection used for loading
    """
    rows = connection.execute(ORDERED_DOCUMENT_NORMS_SELECTION_SCRIPT)
    
    document_norms: DocumentVectorNorms = {}
    
    # compiling document norms data from the database
    for doc_id, norm in rows:
        # validating the data
        if not isinstance(norm, (int, float)):
            raise TypeError(
                f"Invalid vector norm for document {doc_id}."
            )
        if not math.isfinite(norm) or norm < 0.0:
            raise ValueError(
                f"Invalid vector norm for document {doc_id}."
            )
        
        # adding the valid data
        document_norms[doc_id] = float(norm)

    return document_norms


def validate_schema_version(connection: sqlite3.Connection) -> None:
    """
    Rejects databases created with an unsupported schema version.

    Args:
        connection (sqlite3.Connection): SQLite3 connection used for validation
    """
    row = connection.execute(SCHEMA_VERSION_SELECTION_SCRIPT).fetchone()
    if row is None or int(row[0]) != SCHEMA_VERSION:
        raise ValueError("Unsupported or missing index schema version.")


def validate_postings_format_version(connection: sqlite3.Connection) -> None:
    """
    Rejects databases using an unsupported postings format version.

    Args:
        connection (sqlite3.Connection): SQLite3 connection used for validation
    """
    row = connection.execute(
        POSTINGS_FORMAT_VERSION_SELECTION_SCRIPT
    ).fetchone()
    if row is None or int(row[0]) != POSTINGS_FORMAT_VERSION:
        raise ValueError("Unsupported or missing postings format version.")


def validate_pagerank_format_version(connection: sqlite3.Connection) -> None:
    """
    Rejects databases using an unsupported PageRank format version.
    
    Args:
        connection (sqlite3.Connection): SQLite connection used for validation
    """
    row = connection.execute(
        PAGERANK_FORMAT_VERSION_SELECTION_SCRIPT
    ).fetchone()
    if row is None or int(row[0]) != PAGERANK_FORMAT_VERSION:
        raise ValueError("Unsupported or missing PageRank format version.")


def get_ordered_term_postings_cursor(connection: sqlite3.Connection) -> sqlite3.Cursor:
    """
    Returns a cursor used to read lexicographically-ordered term entries in
    the postings database.

    Args:
        connection (sqlite3.Connection): SQLite3 connection used for cursor
            creation

    Returns:
        sqlite3.Cursor: the lexicographic-order term cursor
    """
    return connection.execute(ORDERED_TERM_POSTINGS_SELECTION_SCRIPT)


def get_ordered_link_reference_cursor(
    connection: sqlite3.Connection
) -> sqlite3.Cursor:
    """
    Returns a cursor over staged link references, ordered by source document ID
    and original anchor order. Documents without anchor references are included
    with NULL href.

    Args:
        connection (sqlite3.Connection): SQLite3 connection used for cursor
            creation

    Returns:
        sqlite3.Cursor: the ordered link reference cursor
    """
    return connection.execute(ORDERED_LINK_REFERENCE_SELECTION_SCRIPT)


def get_ordered_link_edge_cursor(
    connection: sqlite3.Connection
) -> sqlite3.Cursor:
    """
    Returns a cursor with graph edges ordered by source and target document ID.

    Args:
        connection (sqlite3.Connection): SQLite3 connection used for cursor
            creation

    Returns:
        sqlite3.Cursor: the ordered link edge cursor
    """
    return connection.execute(ORDERED_LINK_EDGE_SELECTION_SCRIPT)


def insert_postings(connection: sqlite3.Connection, term: str, df: int,
        postings_data: bytes) -> None:
    """
    Queries a partial index database to perform an insertion of specified
    postings data, with arguments protected from direct SQL insertion.
    
    Args:
        connection (sqlite3.Connection): SQLite connection to final index
            database
        term (str): the term associated with the postings
        df (int): the term's document frequency
        postings_data (bytes): encoded postings data
    """
    connection.execute(
        POSTINGS_INSERTION_SCRIPT,
        (term, df, postings_data)
    )


def insert_term(connection: sqlite3.Connection, term: str, offset: int,
        length: int, df: int) -> None:
    """
    Inserts one term's location and document frequency into the lexicon.

    Args:
        connection (sqlite3.Connection): SQLite connection to final index
            database
        term (str): the indexed term
        offset (int): byte offset of the term's posting list
        length (int): the encoded byte length of the posting list
        df (int): the number of documents containing this term
    """
    connection.execute(
        TERM_INSERTION_SCRIPT,
        (term, offset, length, df)
    )


def insert_document_norms(connection: sqlite3.Connection,
    document_norms: list[DocumentVectorNorms]) -> None:
    """
    Inserts the calculated vector norm for each document with indexed terms.

    Args:
        connection (sqlite3.Connection): SQLite connection to final index
            database
        document_norms: (doc_id, norm) pairs for documents with postings
    """
    connection.executemany(
        DOCUMENT_NORM_INSERTION_SCRIPT,
        document_norms,
    )


def insert_missing_document_norms(connection: sqlite3.Connection) -> None:
    """
    Inserts zero norms for documents with no terms. (These documents are absent
    from every postings list, so they would not be encountered during a merge
    otherwise.)

    Args:
        connection (sqlite3.Connection): SQLite connection to final index
            database
    """
    connection.execute(MISSING_DOCUMENT_NORMS_INSERTION_SCRIPT)


def insert_document_metadata(connection: sqlite3.Connection, doc_id: int,
    url: str, token_count: int) -> None:
    """
    Inserts one admitted document's metadata into the staging database.

    Args:
        connection (sqlite3.Connection): SQLite connection to staging database
        doc_id (int): the document ID of the associated document
        url (str): the URL associated with this document
        token_count (int): the total number of tokens in this document
    """
    connection.execute(
        DOCUMENT_INSERTION_SCRIPT,
        (doc_id, url, token_count),
    )


def insert_document_links(connection: sqlite3.Connection, doc_id: int,
        extracted_links: ExtractedLinks) -> None:
    """
    Inserts one document's base href and extracted anchor references into the
    staging database. Anchor references retain original document order;
    duplicate hrefs are preserved intentionally so that graph construction can
    perform its own deduplication.

    Args:
        connection (sqlite3.Connection): SQLite connection to staging database
        doc_id (int): the document ID of the associated document
        extracted_links (ExtractedLinks): raw references from HTML parsing
    """
    # inserting link sources
    connection.execute(
        LINK_SOURCE_INSERTION_SCRIPT,
        (doc_id, extracted_links.base_href)
    )
    
    # inserting link reference data
    connection.executemany(
        LINK_REFERENCE_INSERTION_SCRIPT,
        [
            (doc_id, link_order, href)
            for link_order, href in enumerate(extracted_links.hrefs)
        ]
    )


def insert_link_edge(connection: sqlite3.Connection, source_doc_id: int,
        target_doc_id: int) -> bool:
    """
    Inserts a directed graph edge into the database if it does not already
    exist.

    Args:
        connection (sqlite3.Connection): SQLite connection to staging database
        source_doc_id (int): document ID of the source of the link edge
        target_doc_id (int): document ID of the target of the link edge

    Returns:
        bool: true if a new edge was inserted; false otherwise
    """
    cursor = connection.execute(
        LINK_EDGE_INSERTION_SCRIPT,
        (source_doc_id, target_doc_id)
    )
    return cursor.rowcount == 1


def copy_document_metadata(
    source_connection: sqlite3.Connection,
    destination_connection: sqlite3.Connection,
    batch_size: int = DEFAULT_BATCH_SIZE,
) -> int:
    """
    Copies staged document metadata into the final index database, transferring
    rows incrementally to prevent excessive memory use.
    
    Args:
        connection (sqlite3.Connection): SQLite connection to staging database
        doc_id (int): the document ID of the associated document
        url (str): the URL associated with this document
        token_count (int): the total number of tokens in this document

    Returns:
        int: the number of document records copied
    """
    
    # validating batch size
    if batch_size < MINIMUM_BATCH_SIZE:
        raise ValueError(
            "Batch size must be at least "
            f"{MINIMUM_BATCH_SIZE} (was {batch_size})."
        )
    
    # getting ordered cursor used to access document metadata
    cursor = source_connection.execute(
        ORDERED_DOCUMENT_METADATA_SELECTION_SCRIPT
    )

    # copying staged document metadata
    documents_copied = 0
    while rows := cursor.fetchmany(batch_size):
        destination_connection.executemany(
            DOCUMENT_INSERTION_SCRIPT,
            rows,
        )
        documents_copied += len(rows)

    return documents_copied