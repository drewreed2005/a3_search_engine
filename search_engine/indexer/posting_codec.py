'''
posting_codec.py - encodes and decodes positional posting lists
'''

from collections.abc import Sequence

from search_engine.indexer.binary import decode_varint, encode_varint
from search_engine.models import DocumentField, Posting, PostingOccurrence

FIRST_POSTING_INDEX = 0


def _get_postings_data_bytearray(postings: Sequence[Posting]) -> bytearray:
    """
    Helper that returns a bytearray containing encoded document ID delta data,
    term frequency data, and position/field data.
    """
    encoded = bytearray()
    previous_doc_id = 0
    
    for posting_index, posting in enumerate(postings):
        # further enforcing types
        if not isinstance(posting, Posting):
            raise TypeError("Every posting must be a Posting instance.")
        # enforcing ordering
        if posting_index > 0 and posting.doc_id <= previous_doc_id:
            raise ValueError("Posting document IDs must be strictly increasing.")
        
        # extending with this validated data
        doc_id_delta = (
            posting.doc_id if posting_index == FIRST_POSTING_INDEX
            else posting.doc_id - previous_doc_id
        )
        encoded.extend(encode_varint(doc_id_delta))
        encoded.extend(encode_varint(posting.tf))
        
        # looping each occurrence to add occurence information to the bytearray
    
    return encoded

def encode_postings(postings: Sequence[Posting]) -> bytes:
    """
    Encodes a term's document postings with delta-encoded varints. Document IDs
    must be in strictly increasing order. Occurrence positions must be strictly
    increasing within each posting.

    Args:
        postings (Sequence[Posting]): ordered postings for one term

    Returns:
        bytes: encoded posting list data
    """
    
    # enforcing types
    if not isinstance(postings, Sequence):
        raise TypeError("Postings must be provided as a sequence.")
    # enforcing expected form of postings list (shouldn't be empty)
    if not postings:
        raise ValueError("A posting list must contain at least one posting.")
    
    # generating the encoded data
    encoded = _get_postings_data_bytearray(postings)
    
    return bytes(encoded)

def decode_postings(data: bytes | memoryview, df: int) -> tuple[Posting, ...]:
    """
    Decodes posting list data into its original model objects. The given
    document frequency count determines the number of postings to decode.
    Malformed or truncated data is rejected.

    Args:
        data (bytes | memoryview): encoded posting list data
        df (int): the number of document postings in the encoded data

    Returns:
        tuple[Posting, ...]: reconstructed document posting data
    """