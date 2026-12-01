'''
pipeline.py - coordinates corpus processing and index construction
'''

import sqlite3
from dataclasses import dataclass
from pathlib import Path

from search_engine.indexer.builder import (
    InvertedIndex,
    add_document_to_index_with_links,
)
from search_engine.indexer.deduplication import (
    DocumentAdmissionStatistics,
    DocumentAdmissionTracker,
)
from search_engine.indexer.graph import (
    read_graph,
    resolve_staged_link_edges,
    write_graph,
)
from search_engine.indexer.pagerank import calculate_pagerank, write_pagerank
from search_engine.indexer.reader import iter_documents
from search_engine.indexer.storage import (
    merge_partial_indexes,
    write_document_norms,
    write_partial_index,
)
from search_engine.indexer.storage_schema import (
    copy_document_metadata,
    get_connection,
    initialize_document_staging_database,
    insert_document_links,
    insert_document_metadata,
)

# defining the default number of documents processed per partial index
DEFAULT_DOCUMENTS_PER_PARTIAL = 10000
MIN_DOCUMENTS_PER_PARTIAL = 1
DOCUMENT_PROGRESS_LOGGING_THRESHOLD = 1000

PARTIAL_INDEX_DIRECTORY_NAME = "partials"
INDEX_DATABASE_FILE_NAME = "index.sqlite3"
POSTINGS_FILE_NAME = "postings.bin"
GRAPH_FILE_NAME = "graph.bin"
PAGERANK_FILE_NAME = "pagerank.bin"
DOCUMENT_METADATA_STAGING_FILE_NAME = ".documents_staging.sqlite3"


@dataclass(frozen = True)
class IndexingSummary:
    """
    Simple immutable dataclass representing data on index creation.
    """
    
    documents_indexed: int
    partial_indexes: int
    unique_terms: int
    edges_inserted: int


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


def _validate_documents_per_partial(documents_per_partial: int) -> None:
    """
    Helper that makes a basic check ensuring the number of documents per
    partial is at least the established minimum.
    """
    if documents_per_partial < MIN_DOCUMENTS_PER_PARTIAL:
        raise ValueError(
            "Documents per partial index must be at least "
            f"{MIN_DOCUMENTS_PER_PARTIAL}."
        )


def _validate_directories(data_directory: Path, index_directory: Path) -> None:
    """
    Helper that makes basic checks to confirm that the required directories for
    indexing exist.
    """
    if not data_directory.exists():
        raise FileNotFoundError(
            f"Data directory does not exist: {data_directory}"
        )
    if not data_directory.is_dir():
        raise NotADirectoryError(
            f"Dataset path is not a directory: {data_directory}"
        )


def _create_index_paths(
    index_directory: Path
) -> tuple[Path, Path, Path, Path, Path, Path]:
    """
    Helper that ensures the creation of key directories used in indexing and
    returns paths formed from the established directory information. (In order,
    returns the partial indexes directory path, the final index database path,
    the postings file path, and the staging database path.)
    """
    # ensuring the index directory itself exists
    index_directory.mkdir(parents = True, exist_ok = True)
    
    # forming the partial index directory
    partial_directory = index_directory / PARTIAL_INDEX_DIRECTORY_NAME
    partial_directory.mkdir(parents = True, exist_ok = True)
    
    # forming the relevant file paths with their established file names
    final_database_path = index_directory / INDEX_DATABASE_FILE_NAME
    postings_path = index_directory / POSTINGS_FILE_NAME
    staging_path = index_directory / DOCUMENT_METADATA_STAGING_FILE_NAME
    graph_path = index_directory / GRAPH_FILE_NAME
    pagerank_path = index_directory / PAGERANK_FILE_NAME
    
    # ensuring all output files do not already exist,
    # such as from some earlier indexing
    for output_path in (
        final_database_path,
        postings_path,
        staging_path, 
        graph_path,
        pagerank_path
    ):
        if output_path.exists():
            raise FileExistsError(
                f"Index output file already exists: {output_path}"
            )
    
    return (
        partial_directory,
        final_database_path,
        postings_path,
        staging_path,
        graph_path,
        pagerank_path
    )


def _flush(inverted_index: InvertedIndex, partial_directory: Path,
        partial_paths: list[Path]) -> None:
    """
    Helper that performs a flush from the inverted memory into an on-disk
    partial index, logging if necessary.
    """
    # performing the flush
    partial_path = get_partial_index_path(
        partial_directory, len(partial_paths)
    )
    write_partial_index(inverted_index, partial_path)
    partial_paths.append(partial_path)
    inverted_index.clear()


def _copy_metadata_to_final(staging_connection: sqlite3.Connection,
        final_database_path: Path) -> int:
    """
    Helper that performs the document metadata copying query once the full
    final database exists. Returns the number of documents copied.
    """
    # creating a connection for the final database
    with get_connection(final_database_path) as final_connection:
        # using default batch size for copying
        return copy_document_metadata(
            staging_connection, final_connection
        )


def _log_admission_statistics(statistics: DocumentAdmissionStatistics) -> None:
    """
    Helper that handles logging the deduplication admission statistics, only
    called when the user has indicated that the process should be logged.
    """
    print(
        f"Source documents processed: "
        f"{statistics.source_documents_seen:,}"
    )
    print(
        f"Duplicate URLs rejected: "
        f"{statistics.duplicates_rejected:,}"
    )
    print(
        f"Conflicting duplicates: "
        f"{statistics.conflicting_duplicates:,}"
    )


def build_index(data_directory: Path, index_directory: Path,
        documents_per_partial: int = DEFAULT_DOCUMENTS_PER_PARTIAL,
        should_log: bool = False) -> IndexingSummary:
    """
    Builds the final positional inerted index from the corpus. Documents are
    processed sequentially, deduplicated by normalized URL, and assigned final
    document IDs. Posting data is addumulated in batches and stored in SQLite
    partial index files before being merged into single files at the end.
    Document metadata and extracted hyperlink references are staged in a
    temporary SQLite database. Metadata is copied into the final index after
    merging completes while hyperlink references are retained for graph
    construction.

    Args:
        data_directory (Path): directory containing webpage JSON files
        index_directory (Path): destination directory for index files
        documents_per_partial (int, optional): maximum number of admitted
            documents per partial index; defaults to 10,000
        should_log (bool, optional): whether or not to print status messages
            throughout the indexing process; defaults to false

    Returns:
        IndexingSummary: indexing statistics summary containing indexed
            document count, partial index count, and unique term count
    """
    # basic validation of arguments
    _validate_documents_per_partial(documents_per_partial)
    _validate_directories(data_directory, index_directory)
    
    # establishing the paths used in the index structure
    (
        partial_directory,
        final_database_path,
        postings_path,
        staging_path,
        graph_path,
        pagerank_path
    ) = _create_index_paths(index_directory)
    
    # establishing the inverted index and paths to partial indices
    inverted_index: InvertedIndex = {}
    partial_paths: list[Path] = []
    # setting up the document admission tracker
    admission_tracker = DocumentAdmissionTracker()
    # preparing to store important stats
    documents_indexed = 0
    documents_since_flush = 0
    
    staging_connection: sqlite3.Connection | None = None
    # flag used to make sure the state does not become invalid
    indexing_succeeded = False
    # preparing to accumulate norms
    document_norm_squares: dict[int, float] = {}
    
    try:
        # setting up the staging connection/database
        staging_connection = get_connection(staging_path)
        initialize_document_staging_database(staging_connection)
        
        # iterating each document
        for document in iter_documents(data_directory):
            # determining if this document should be admitted to the index
            admission = admission_tracker.admit(document)
            if not admission.admitted:
                continue
            # assigning and validating sequential final document id
            doc_id = admission.doc_id
            if doc_id is None:
                raise RuntimeError("Admitted document has no final document ID.")
            
            # getting data and inserting metadata
            token_count, extracted_links = add_document_to_index_with_links(
                document, doc_id, inverted_index
            )
            # staging document metadata and raw hyperlink references
            insert_document_metadata(staging_connection, doc_id, document.url, token_count)
            insert_document_links(staging_connection, doc_id, extracted_links)
            
            documents_indexed += 1
            documents_since_flush += 1
            
            # logging if necessary
            if (
                should_log
                and documents_indexed % DOCUMENT_PROGRESS_LOGGING_THRESHOLD == 0
            ):
                print(f"{documents_indexed:,} documents indexed.")
            
            # checking if flushing (and logging) is necessary
            if documents_since_flush >= documents_per_partial:
                if should_log:
                    print(
                        "Flushing partial index containing "
                        f"{documents_since_flush:,} documents..."
                )
                _flush(inverted_index, partial_directory, partial_paths)
                documents_since_flush = 0
                if should_log:
                    print(f"Partial indexes written: {len(partial_paths):,}")
        
        # flushing the final incomplete batch, if it exists
        if documents_since_flush > 0:
            print(
                "Flushing final partial index containing "
                f"{documents_since_flush:,} documents..."
            )
            _flush(inverted_index, partial_directory, partial_paths)

        # merging partial indexes
        if should_log:
            print("Merging partial indexes...")
        # documenting the number of unique terms for statistics
        unique_terms = merge_partial_indexes(
            partial_paths,
            final_database_path,
            postings_path,
            norm_squares = document_norm_squares
        )
        
        # copying document metadata now that the final database exists
        if staging_connection is None:
            raise RuntimeError(
                "Document staging database was not initialized."
            )
        if _copy_metadata_to_final(
            staging_connection, final_database_path
        ) != documents_indexed:
            raise RuntimeError(
                "Document metadata count does not match "
                "the number of admitted documents."
            )
        
        # writing document norms data to the final database
        write_document_norms(final_database_path, document_norm_squares)
        
        # resolving the link edges
        edges_inserted = resolve_staged_link_edges(
            staging_connection, admission_tracker.url_to_doc_id
        )
        staging_connection.commit()
        
        # serlializing the directed hyperlink graph
        if should_log:
            print("Serializing edges in graph file...")
        edges_serialized = write_graph(
            staging_connection, graph_path, documents_indexed
        )
        if edges_serialized != edges_inserted:
            raise RuntimeError(
                "Serialized graph edge count does not match staged edge count."
            )
        
        # loading adjacency data and using for PageRank calculation/serialization
        if should_log:
            print("Calculating PageRank scores...")
        adjacency = read_graph(graph_path)
        pagerank_scores = calculate_pagerank(adjacency)
        if should_log:
            print("Serializing PageRank scores...")
        write_pagerank(pagerank_scores, pagerank_path)
        
        # indicating success; we're done
        indexing_succeeded = True
        
        # potentially logging results
        if should_log:
            print("Indexing complete.")
            _log_admission_statistics(admission_tracker.statistics)
        
        return IndexingSummary(
            documents_indexed = documents_indexed,
            partial_indexes = len(partial_paths),
            unique_terms = unique_terms,
            edges_inserted = edges_inserted
        )

    except Exception:
        # making sure not to leave an incomplete final index that looks usable
        for output_path in (
            final_database_path,
            postings_path,
            graph_path,
            pagerank_path
        ):
            if output_path.exists():
                output_path.unlink()
        
        raise
    
    finally:
        # closing any started connections
        
        if staging_connection is not None:
            staging_connection.close()
        
        # we no longer need the staging data, since we have serialized all data
        if staging_path.exists():
            staging_path.unlink()
        
        # removing partial indexes only after successfully finalizing the index
        if indexing_succeeded:
            for partial_path in partial_paths:
                if partial_path.exists():
                    partial_path.unlink()