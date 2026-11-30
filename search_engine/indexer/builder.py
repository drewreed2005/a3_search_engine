'''
builder.py - builds in-memory inverted index from webpage documents
'''

from search_engine.indexer.document import Document
from search_engine.indexer.parser import (
    StructuredParsedContent,
    parse_structured_html,
)
from search_engine.indexer.tokenizer import tokenize_document
from search_engine.models import ExtractedLinks, Posting, PostingOccurrence

# (creating type aliases for readability)

# old model
# Posting = tuple[int, int, int]

# inverted index maps token terms to a postings list (needs variable length)
InvertedIndex = dict[str, list[Posting]]
# postings associated with a single document
DocumentPostings = dict[str, Posting]


def _get_document_postings(doc_id: int,
        parsed_content: StructuredParsedContent) -> DocumentPostings:
    """
    Helper that tokenizes and loops through the parsed content to extract
    posting data. Returns the document postings and the term count.
    """
    occurrences_by_term: dict[str, list[PostingOccurrence]] = {}
    token_count = 0
    
    for token in tokenize_document(parsed_content):
        occurrences_by_term.setdefault(token.term, []).append(
            PostingOccurrence(
                position = token.position,
                fields = token.fields
            )
        )
        token_count += 1
    
    # each term occurs in the document exactly once as a Posting,
    # regardless of how many individual occurrences the posting contains
    document_postings = {
        term: Posting(
            doc_id = doc_id,
            occurrences = tuple(occurrences)
        )
        for term, occurrences in occurrences_by_term.items()
    }
    
    return document_postings, token_count


def build_document_artifacts(document: Document,
        doc_id: int) -> tuple[DocumentPostings, int, ExtractedLinks]:
    """
    Parses and tokenizes a document, grouping term occurrences into postings.
    Supplied doc_id is the final admitted document ID, not the traversal ID.
    Returned token count includes every token occurrence, including repeated
    terms.
    
    Extracted hyperlink references are also returned.

    Args:
        document (Document): the source webpage to process
        doc_id (int): the final document ID assigned by URL admission tracker

    Returns:
        DocumentPostings: the document's term-to-posting mapping
        int: the document's total token count
        ExtractedLinks: links extracted from the document
    """
    # basic validation of the given document ID
    if doc_id < 0:
        raise ValueError(f"Document ID must be nonnegative (was {doc_id}).")
    
    parsed_content = parse_structured_html(document.content)
    
    document_postings, token_count = _get_document_postings(
        doc_id, parsed_content
    )
    return document_postings, token_count, parsed_content.links


def build_document_postings(document: Document,
        doc_id: int) -> tuple[DocumentPostings, int]:
    """
    Parses and tokenizes a document, grouping term occurrences into postings.
    Supplied doc_id is the final admitted document ID, not the traversal ID.
    Returned token count includes every token occurrence, including repeated
    terms.

    Args:
        document (Document): the source webpage to process
        doc_id (int): the final document ID assigned by URL admission tracker

    Returns:
        DocumentPostings: the document's term-to-posting mapping
        int: the document's total token count
    """
    
    # basic validation of the given document ID
    if doc_id < 0:
        raise ValueError(f"Document ID must be nonnegative (was {doc_id}).")
    
    parsed_content = parse_structured_html(document.content)
    
    # each term occurs in the document exactly once as a Posting,
    # regardless of how many individual occurrences the posting contains
    document_postings, token_count = _get_document_postings(
        doc_id, parsed_content
    )
    
    return document_postings, token_count


def _append_document_postings(document_postings: DocumentPostings,
        doc_id: int, inverted_index: InvertedIndex) -> None:
    """
    Helper that validates and appends a document's postings to the batch
    inverted index.
    """

    # validating every affected term before modifying the index
    for term in document_postings:
        existing_postings = inverted_index.get(term)

        if existing_postings and existing_postings[-1].doc_id >= doc_id:
            previous_doc_id = existing_postings[-1].doc_id
            raise ValueError(
                f"Received document with ID {doc_id} after document with ID "
                f"{previous_doc_id} for term \"{term}\". "
                "(Documents must be added in strictly increasing final "
                "document ID order.)"
            )

    # appending only after all are validated
    for term, posting in document_postings.items():
        inverted_index.setdefault(term, []).append(posting)


def add_document_to_index(document: Document, doc_id: int,
        inverted_index: InvertedIndex) -> int:
    """
    Adds one document's postings to a single batch inverted index. Postings for
    each term must be in strictly increasing document ID order. Returns the
    total number of token occurrences in the document, counting duplicates.

    Args:
        document (Document): the source webpage document to process
        doc_id (int): the document's final admitted ID
        inverted_index (InvertedIndex): batch inverted index to update

    Returns:
        int: total number of token occurrences in the document
    """
    
    # building the postings for this one document
    document_postings, token_count = build_document_postings(document, doc_id)
    
    _append_document_postings(document_postings, doc_id, inverted_index)
    
    return token_count


def add_document_to_index_with_links(
    document: Document,
    doc_id: int,
    inverted_index: InvertedIndex
) -> tuple[int, ExtractedLinks]:
    """
    Adds one document's postings to a batch inverted index and returns its
    extracted raw hyperlink references.

    The document is parsed only once.
    """

    document_postings, token_count, extracted_links = build_document_artifacts(
        document,
        doc_id
    )

    _append_document_postings(document_postings, doc_id, inverted_index)

    return token_count, extracted_links