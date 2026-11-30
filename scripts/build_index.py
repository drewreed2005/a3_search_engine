'''
scripts/build_index.py - runs the complete corpus indexing process and reports statistics
'''

import argparse
from pathlib import Path

from search_engine.indexer.pipeline import (
    GRAPH_FILE_NAME,
    INDEX_DATABASE_FILE_NAME,
    PAGERANK_FILE_NAME,
    POSTINGS_FILE_NAME,
    build_index,
)

BYTES_PER_KILOBYTE = 1024

# data file path info
DATA_DIRECTORY_NAME = "data"
RAW_DIRECTORY_NAME = "raw"
INDEX_DIRECTORY_NAME = "index"

# # handling issues with importing from external package
# PROJECT_ROOT = Path(__file__).resolve().parents[1]
# DATA_DIRECTORY = PROJECT_ROOT / DATA_DIRECTORY_NAME / RAW_DIRECTORY_NAME
# INDEX_DIRECTORY = PROJECT_ROOT / INDEX_DIRECTORY_NAME


def main() -> None:
    """Builds the main corpus index and displays associated statistics."""
    
    # completely optional addition for quality of life:
    # allows the user to use "--log" to have increased transparency during indexing
    parser = argparse.ArgumentParser(
        description = "Build the search engine index."
    )
    parser.add_argument(
        "--log",
        action = "store_true",
        help = "Display benchmarks during the indexer process."
    )
    args = parser.parse_args()
    
    # creating paths relative to repository root
    data_directory = Path(f"{DATA_DIRECTORY_NAME}/{RAW_DIRECTORY_NAME}")
    index_directory = Path(INDEX_DIRECTORY_NAME)
    
    # building index with default documents per partial index flush (10,000)
    indexing_summary = build_index(data_directory, index_directory,
            should_log = args.log)
    
    # measuring the sizes of final index files
    index_files = {
        "SQLite index (lexicon + documents)": (
            index_directory / INDEX_DATABASE_FILE_NAME
        ),
        "Postings": index_directory / POSTINGS_FILE_NAME,
        "Graph": index_directory / GRAPH_FILE_NAME,
        "PageRank": index_directory / PAGERANK_FILE_NAME
    }
    file_sizes_in_bytes = {
        name: path.stat().st_size
        for name, path in index_files.items()
    }
    total_size_bytes = sum(file_sizes_in_bytes.values())
    
    # printing measured metrics
    print("\nIndexing completed.")
    print(f"Documents indexed: {indexing_summary.documents_indexed:,}")
    print(f"Partial indexes created: {indexing_summary.partial_indexes:,}")
    print(f"Unique terms: {indexing_summary.unique_terms:,}")
    print(f"Graph edges inserted: {indexing_summary.edges_inserted:,}")
    
    print("\nFinal index file sizes:")
    for name, size_bytes in file_sizes_in_bytes.items():
        size_kb = size_bytes / BYTES_PER_KILOBYTE
        print(f"  {name}: {size_kb:,.2f} KB")
    print(f"Total: {total_size_bytes / BYTES_PER_KILOBYTE:,.2f} KB")


if __name__ == "__main__":
    main()