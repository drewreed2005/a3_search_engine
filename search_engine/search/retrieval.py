'''
retrieval.py - runtime index access and document retrieval
'''

# we will get to implementing non-boolean mechanics soon

from pathlib import Path
from typing import BinaryIO, Self

from search_engine.indexer.binary import HEADER_SIZE, POSTINGS_MAGIC, decode_header
from search_engine.indexer.pagerank import read_pagerank
from search_engine.indexer.posting_codec import decode_postings
from search_engine.indexer.storage_schema import (
    POSTINGS_FORMAT_VERSION,
    DocumentLookup,
    Lexicon,
    get_connection,
    load_runtime_document_norms,
    load_runtime_lexicon,
    validate_pagerank_format_version,
    validate_postings_format_version,
    validate_schema_version,
)
from search_engine.models import Posting
from search_engine.search.metadata import load_document_metadata

# type alias mapping matching document IDs to postings for each query term
DocumentMatches = dict[int, dict[str, Posting]]

READ_BINARY_MODE = "rb"
START_OF_FILE = 0
END_OF_FILE = 2

LEXICON_TERM_DF_INDEX = 2


class IndexReader:
    """
    Provides runtime access to the final SQLite and binary index data. Lexicon
    and document metadata are loaded into memory while posting lists remain
    on disk, read selectively with byte offset.
    """
    
    def __init__(self, database_path: Path, postings_path: Path,
            pagerank_path: Path):
        # performing basic validation
        self._validate_paths(database_path, postings_path, pagerank_path)
        
        # getting needed information from the database with a connection
        connection = get_connection(database_path)
        try:
            # validating before loading all the data
            validate_schema_version(connection)
            validate_postings_format_version(connection)
            validate_pagerank_format_version(connection)
            self.lexicon: Lexicon = load_runtime_lexicon(connection)
            self.documents: DocumentLookup = load_document_metadata(connection)
            self.document_norms = load_runtime_document_norms(connection)
        finally:
            connection.close()
        
        # getting postings file info
        self.postings_file: BinaryIO | None = None
        try:
            self.postings_file = postings_path.open(READ_BINARY_MODE)
            self.postings_file.seek(START_OF_FILE, END_OF_FILE)
            self.postings_file_size = self.postings_file.tell()
            self.postings_file.seek(START_OF_FILE)
            self._validate_postings_file_info()
            
        except Exception:
            self.close()
            raise
        
        # getting PageRank records in their known format
        scores = read_pagerank(pagerank_path)
        self._validate_pagerank_scores(scores)
        self.page_ranks: dict[int, float] = dict(enumerate(scores))
    
    @staticmethod
    def _validate_paths(database_path: Path, postings_path: Path,
            pagerank_path: Path) -> None:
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
        if not pagerank_path.is_file():
            raise FileNotFoundError(
                f"Postings file not found: {postings_path}"
            )
    
    def _validate_postings_file_info(self) -> None:
        """
        Helper that validates the postings data currently assigned to the
        IndexReader's attributes.
        """
        # basic size validation compared to header
        if self.postings_file_size < HEADER_SIZE:
            raise ValueError("Postings file is smaller than its header.")
        
        # basic validation of the postings file term count integrity
        header = self.postings_file.read(HEADER_SIZE)
        record_count = decode_header(
            header,
            expected_magic = POSTINGS_MAGIC,
            expected_version = POSTINGS_FORMAT_VERSION
        )
        if record_count != len(self.lexicon):
            raise ValueError(
                "Postings header term count does not match the SQlite lexicon."
            )
    
    def _validate_pagerank_scores(self, scores: list[float]) -> None:
        if len(scores) != len(self.documents):
            raise ValueError(
                "PageRank record count does not match the document metadata count."
            )
        
        # PageRank records are stored in document-ID order
        # with the record position corresponding to the document ID
        expected_doc_ids = set(range(len(self.documents)))
        if self.documents.keys() != expected_doc_ids:
            raise ValueError(
                "Document IDs must be contiguous and start at zero "
                "to load the PageRank records."
            )
    
    def read_term_postings(self, term: str) -> tuple[Posting, ...]:
        """
        Reads and decodes one term's postings from the binary postings file.

        Args:
            term (str): the normalized, stemmed term whose data is to be read

        Returns:
            tuple[Posting, ...]: a tuple containing all of this term's postings
        """
        # ensuring the reader is open
        if self.is_closed():
            raise ValueError("The index reader is closed.")
        
        # getting the term from the lexicon
        entry = self.lexicon.get(term)
        if entry is None:
            return ()
        offset, length, df = entry
        
        # validating the record offsets
        if offset < HEADER_SIZE or length <= 0 or df <= 0:
            raise ValueError(f"Invalid postings metadata for term: {term}")
        if offset + length > self.postings_file_size:
            raise ValueError(
                f"Postings range exceeds file bounds for the term: {term}"
            )
        
        # seeking to read the next portion
        self.postings_file.seek(offset)
        raw_postings = self.postings_file.read(length)
        if len(raw_postings) != length:
            raise OSError(f"Incomplete postings data for term: {term}")
        
        # finally returning the decoded data
        return decode_postings(raw_postings, df)
    
    def close(self) -> None:
        """
        Closes the open postings binary file, if applicable.
        """
        if self.postings_file is not None:
            self.postings_file.close()
            self.postings_file = None
    
    def is_closed(self) -> bool:
        """
        Returns whether this index reader is closed.
        
        Returns:
            bool: true if the reader is closed; false otherwise
        """
        return self.postings_file is None
    
    # supporting context manager functionality
    def __enter__(self) -> Self:
        if self.postings_file is None:
            raise ValueError("Cannot enter a closed IndexReader.")
        return self
    
    def __exit__(self, exception_type: type[BaseException] | None,
            exception_value: BaseException | None, traceback: object):
        self.close()


# functions for the purposes of using these methods

def read_term_postings(term: str,
        index_reader: IndexReader) -> tuple[Posting, ...]:
    """
    Reads one term's postings using the given index reader object.

    Args:
        term (str): the term whose postings data is read
        index_reader (IndexReader): open runtime index reader object

    Returns:
        tuple[Posting, ...]: all postings associated with the given term
    """
    return index_reader.read_term_postings(term)


# ranked retrieval

def retrieve_documents_ranked(query_terms: list[str],
        index_reader: IndexReader) -> DocumentMatches:
    """
    Retrieves the union of documents containing at least one query term as
    candidate documents for ranked retrieval. Does not calculate relevance
    scores or require every query term to match.
    
    Args:
        query_terms (list[str]): normalized, stemmed query terms
        index_reader (IndexReader): open runtime index reader object

    Returns:
        DocumentMatches: candidate documents and their matching postings,
            ordered by document ID
    """
    # empty query cannot produce candidates
    if not query_terms:
        return {}
    
    lexicon = index_reader.lexicon
    matches: DocumentMatches = {}
    
    # each distinct query term only needs to be retrieved once
    # (query frequency preserved separately for scoring)
    unique_terms = dict.fromkeys(query_terms)
    
    read_term_postings = index_reader.read_term_postings
    for term in unique_terms:
        # missing terms contribute no candidates
        if term not in lexicon:
            continue
        
        postings = read_term_postings(term)
        
        for posting in postings:
            # accumulates every matching term's posting
            term_matches = matches.setdefault(posting.doc_id, {})
            term_matches[term] = posting
    
    # posting lists are individually ordered by document ID;
    # documents across different terms don't need to be globally ordered
    return dict(sorted(matches.items()))


def _get_query_terms_in_retrieval_order(query_terms: list[str],
        lexicon: Lexicon) -> list[str]:
    """
    Helper function that removes duplicate terms (since this is Boolean search)
    and prioritizes terms with fewer postings.
    """
    unique_terms = list(dict.fromkeys(query_terms))
    return sorted(
        unique_terms, key = lambda term: lexicon[term][LEXICON_TERM_DF_INDEX]
    )


def _get_matches_for_term(term: str, prior_matches: DocumentMatches,
        index_reader: IndexReader) -> DocumentMatches:
    """
    Helper that handles finding matches for a given term according to prior
    term matches using the given open index reader object.
    """
    # getting all postings associated with the term
    postings = index_reader.read_term_postings(term)
    # ending if we ever end up with no results
    if not postings:
        return {}
    
    updated_matches: DocumentMatches = {}
    posting_index = 0
    # both candidate IDs and postings are in ascending document-ID order
    for doc_id, term_matches in prior_matches.items():
        # traversing to the first potential match
        while (
            posting_index < len(postings)
            and postings[posting_index].doc_id < doc_id
        ):
            posting_index += 1
        if posting_index == len(postings):
            break
        
        # adding found match to matches dictionary
        posting = postings[posting_index]
        if posting.doc_id == doc_id:
            updated_term_matches = dict(term_matches)
            updated_term_matches[term] = posting
            updated_matches[doc_id] = updated_term_matches

    return updated_matches

# legacy

# def retrieve_documents_boolean(query_terms: list[str],
#         index_reader: IndexReader) -> DocumentMatches:
#     """
#     Performs Boolean retrieval by retrieving all documents containing every
#     distinct query term provided using the given index reader object.

#     Args:
#         query_terms (list[str]): normalized query terms
#         index_reader (IndexReader): open runtime index reader object

#     Returns:
#         DocumentMatches: matching documents and their postings ordered by ID
#     """
#     # handling simple base cases
#     if not query_terms:
#         return {}
    
#     # (its own variable for faster access; we want speed)
#     lexicon = index_reader.lexicon
    
#     # missing term means the query has no results
#     if any(term not in lexicon for term in query_terms):
#         return {}
    
#     ordered_terms = _get_query_terms_in_retrieval_order(query_terms, lexicon)
    
#     # getting matches with the first term for some initial matches content
#     first_term = ordered_terms[0]
#     first_postings = index_reader.read_term_postings(first_term)
#     # (rarest term may have no results)
#     if not first_postings:
#         return {}
#     matches: DocumentMatches = {
#         posting.doc_id: {first_term: posting}
#         for posting in first_postings
#     }

#     # intersecting the current candidates with each remaining term
#     for term in ordered_terms[1:]:
#         matches = _get_matches_for_term(term, matches, index_reader)
#         # always stopping if there are no matches
#         if not matches:
#             return {}

#     return matches