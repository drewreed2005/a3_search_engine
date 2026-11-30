'''
posting_codec.py - encodes and decodes positional posting lists
'''

from collections.abc import Sequence

from search_engine.indexer.binary import decode_varint, encode_varint
from search_engine.models import DocumentField, Posting, PostingOccurrence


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