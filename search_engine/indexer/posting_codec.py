'''
posting_codec.py - encodes and decodes positional posting lists
'''

from collections.abc import Iterator, Sequence

from search_engine.indexer.binary import decode_varint, encode_varint
from search_engine.models import DocumentField, Posting, PostingOccurrence

FIRST_POSTING_INDEX = 0
FIRST_OCCURRENCE_INDEX = 0

# combining every defined field bit so that unknown flags can be rejected
VALID_FIELD_MASK = 0
for field in DocumentField:
    VALID_FIELD_MASK |= int(field)


def _add_occurrences_to_encoding_bytearray(posting: Posting,
        encoded: bytearray) -> None:
    """
    Helper that adds each occurrence in a posting to the byte representation.
    """
    
    # tracking the previous position for validation
    previous_position = 0
    for occurrence_index, occurrence in enumerate(posting.occurrences):
        # enforcing types
        if not isinstance(occurrence, PostingOccurrence):
            raise TypeError("Every occurrence must be a PostingOccurrence instance.")
        # enforcing occurrence order validity
        if occurrence_index > FIRST_OCCURRENCE_INDEX and occurrence.position <= previous_position:
            raise ValueError("Occurrence positions must be strictly increasing.")
        
        # further enforcing typing, now for fields
        if not isinstance(occurrence.fields, DocumentField):
            raise TypeError("Occurrence fields must be a DocumentField.")
        # ensuring the fields are all valid, recognized fields
        field_mask = int(occurrence.fields)
        if (
            field_mask & ~VALID_FIELD_MASK
            or not field_mask & int(DocumentField.BODY)
        ):
            raise ValueError("Occurrence contains an invalid field representation.")
        
        # extending the raw representation with this validated info
        position_delta = (
            occurrence.position if occurrence_index == FIRST_OCCURRENCE_INDEX
            else occurrence.position - previous_position
        )
        encoded.extend(encode_varint(position_delta))
        encoded.extend(encode_varint(field_mask))
        
        previous_position = occurrence.position


def _get_postings_data_bytearray(postings: Sequence[Posting]) -> bytearray:
    """
    Helper that returns a bytearray containing encoded document ID delta data,
    term frequency data, and position/field data.
    """
    encoded = bytearray()
    previous_doc_id = 0
    
    for posting_index, posting in enumerate(postings):
        # enforcing types
        if not isinstance(posting, Posting):
            raise TypeError("Every posting must be a Posting instance.")
        # enforcing ordering
        if posting_index > FIRST_POSTING_INDEX and posting.doc_id <= previous_doc_id:
            raise ValueError("Posting document IDs must be strictly increasing.")
        
        # extending with this validated data
        doc_id_delta = (
            posting.doc_id if posting_index == FIRST_POSTING_INDEX
            else posting.doc_id - previous_doc_id
        )
        encoded.extend(encode_varint(doc_id_delta))
        encoded.extend(encode_varint(posting.tf))
        
        # looping each occurrence to add occurence information to the bytearray
        _add_occurrences_to_encoding_bytearray(posting, encoded)
        
        previous_doc_id = posting.doc_id
    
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


def _get_occurrences(data_view: memoryview, offset: int,
        num_occurrences: int) -> tuple[list[PostingOccurrence], int]:
    """
    Helper that loops through and returns a list of all decoded occurrences
    within the given data, as well as the final offset value
    """
    occurrences: list[PostingOccurrence] = []
    previous_position = 0
    
    for occurrence_index in range(num_occurrences):
        # getting and validating the position delta data
        position_delta, offset = decode_varint(data_view, offset)
        if occurrence_index > FIRST_OCCURRENCE_INDEX and position_delta == 0:
            raise ValueError("Occurrence positions must be strictly increasing.")
        position = (
            position_delta if occurrence_index == FIRST_OCCURRENCE_INDEX
            else previous_position + position_delta
        )
        
        # getting and validating the field information
        fields, offset = decode_varint(data_view, offset)
        if (
            fields & ~VALID_FIELD_MASK
            or not fields & int(DocumentField.BODY)
        ):
            raise ValueError("Encoded occurrence contains an invalid field representation.")
        
        # appending the validated information as a PostingOccurrence
        occurrences.append(
            PostingOccurrence(
                position = position,
                fields = DocumentField(fields)
            )
        )
        
        previous_position = position
    
    return occurrences, offset


def _iter_postings(data_view: memoryview, num_postings: int) -> Iterator[Posting]:
    """
    Helper that yields each Posting object in sequential order within the given
    encoded data.
    """
    # preparing validation loop variables
    offset = 0
    previous_doc_id = 0
    
    for posting_index in range(num_postings):
        # getting document ID delta
        doc_id_delta, offset = decode_varint(data_view, offset)
        # validating document ID delta
        if posting_index > FIRST_POSTING_INDEX and doc_id_delta == 0:
            raise ValueError("Posting document IDs must be strictly increasing.")
        # determining the actual document ID
        doc_id = (
            doc_id_delta if posting_index == FIRST_POSTING_INDEX
            else previous_doc_id + doc_id_delta
        )
        
        # getting and validating the term frequency
        tf, offset = decode_varint(data_view, offset)
        if tf == 0:
            raise ValueError("Posting term frequency must be positive.")
        
        occurrences, offset = _get_occurrences(data_view, offset, tf)
        yield Posting(
            doc_id = doc_id,
            occurrences = tuple(occurrences)
        )
        
        previous_doc_id = doc_id
    
    # final validation step after having yielded all postings
    if offset != len(data_view):
        raise ValueError("Posting data contains unexpected trailing bytes.")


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
    # enforcing types
    if not isinstance(data, (bytes, memoryview)):
        raise TypeError("Posting data must be bytes or a memoryview.")
    if type(df) is not int:
        raise TypeError("Document frequency must be an integer.")
    # enforcing basic document frequency validity (at least one)
    if df <= 0:
        raise ValueError("Document frequency must be positive.")
    
    return tuple(_iter_postings(memoryview(data), df))