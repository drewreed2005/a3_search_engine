'''
binary.py - varint encoding and binary file header definitions for index
'''

# plan for redesigned binary file structures:
# i learned about varints and i want to use varints
# (very applicable)
#
# essentially, stores numbers as little-endian grouped 7-bit representations
# with a final bit dedicated to indicating if the integer value continues
# 
# this will require a lot of very magical stuff

import struct

MAGIC_NUM_BYTES = 4
MAX_UINT7 = 0x7F                # 2^7 - 1
MAX_UINT16 = 0xFFFF             # 2^16 - 1
MAX_UINT64 = (1 << 64) - 1      # 2^64 - 1
SINGLE_1_BIT = 0x01
VARINT_CONTINUE = 0x80          # 2^7
VARINT_NUM_BYTES = 10
VARINT_FINAL_BYTE_INDEX = VARINT_NUM_BYTES - 1
VARINT_VALUE_BITS = 7

FLAGS = 0


# we start by defining the binary file header to instruct reading

# header string here will define the format
HEADER_FORMAT_STRING = ">4sHHQ"
# >     means big endian, which is specified here to unify between systems as
#       emphasized in example documentation for Python binary/struct use
# 4s    means "4-byte string" (4 characters), which I will use for the magic
#       bytes that indicate the file type (since we have multiple binaries)
# H     this first H is an unsigned short (16-bit) integer used for version
#       (apparently standard)
# H     this second H, also indicating an unsigned short, holds flags
#       (in this version, hardcoded to 0; mainly for future-proofing, standard)
# Q     means unsigned long long (64-bit) integer used to hold the number of
#       records in the file, since varints cannot be divided easily to
#       determine this number otherwise
# (this sums to 4 + 2 + 2 + 8 = 16 bytes, which is typical of headers)

# python "struct" is used to bridge between Python style values and binary
HEADER_STRUCT = struct.Struct(HEADER_FORMAT_STRING)
HEADER_SIZE = HEADER_STRUCT.size

# the "magic" ASCII signatures used to identify between different binary files
POSTINGS_MAGIC = b"A3PS"        # Assignment 3 PoStings
GRAPH_MAGIC = b"A3GR"           # Assignment 3 GRaph
PAGERANK_MAGIC = b"A3PR"        # Assignment 3 PageRank

PAGERANK_RECORD_STRUCT = struct.Struct(">d")
# explanation for this one:
# >     still means big endian
# d     means 64-bit floating point number (d like double)
PAGERANK_RECORD_SIZE = PAGERANK_RECORD_STRUCT.size


def encode_varint(value: int) -> bytes:
    """
    Encodes an unsigned 64-bit integer as a variable length integer.
    
    Args:
        value (int): the 64-bit integer to be encoded
    
    Returns:
        bytes: the varint-format encoded value
    """
    
    # enforcing encoding types for safety
    if not isinstance(value, int):
        raise TypeError("Varint value must be an integer")
    if value < 0 or value > MAX_UINT64:
        raise ValueError(f"Varint value must be between 0 and {MAX_UINT64}.")
    
    # creating and filling the encoding structure
    encoded = bytearray()
    while value >= VARINT_CONTINUE:
        encoded.append((value & MAX_UINT7) | VARINT_CONTINUE)
        value >>= VARINT_VALUE_BITS # 7-bit right shift
    
    # appending the final cut-off value (no need for special processing by now)
    encoded.append(value)
    return bytes(encoded)


def decode_varint(data: bytes | memoryview, offset: int = 0) -> tuple[int, int]:
    """
    Decodes a given unsigned 64-bit varint, providing its value and the offset
    following it.
    
    Args:
        data (bytes | memoryview): the varint value to be decoded
        offset (int, optional): starting offset into the varint; defaults to 0
    
    Returns:
        int: the decoded varint's value
        int: the offset immediately after this value
    """
    
    # validating given offset
    if offset < 0 or offset >= len(data):
        raise ValueError("Varint offset is outside the available data")
    
    # starting value at 0 for calculation
    value = 0
    
    for byte_index in range(VARINT_NUM_BYTES):
        # validating that the varint has not been truncated early
        if offset >= len(data):
            raise ValueError("Truncated varint")
        
        # traversing each byte
        byte = data[offset]
        offset += 1
        
        # unsigned 64-bit int can use at most one bit of its 10th byte
        if byte_index == VARINT_FINAL_BYTE_INDEX and byte > SINGLE_1_BIT:
            raise ValueError("Varint exceeds the unsigned 64-bit range")
        
        # adding to the cumulative varint value with bitwise OR
        value |= (byte & MAX_UINT7) << (VARINT_VALUE_BITS * byte_index)
        # returning the value if we have reached a non-continue bit
        if not byte & VARINT_CONTINUE:
            return value, offset
    
    # if we exceeded the varint range with no non-continue byte, the varint is
    # invalid or oversized
    raise ValueError("Invalid or oversized varint")


def encode_header(magic: bytes, version: int, record_count: int) -> bytes:
    """
    Encodes the data within the established 16-byte binary file header format.
    
    Args:
        magic (bytes): 4-byte binary file magic indicator
        version (int): unsigned 16-bit integer header version
        record_count (int): unsigned 64-bit integer number of records in file
    
    Returns:
        bytes: encoded header value
    """
    
    # validating all header component arguments
    if len(magic) != MAGIC_NUM_BYTES:
        raise ValueError(
            f"Header magic indicator must be exactly 4 bytes long (was {len(magic)})."
        )
    if not 0 <= version <= MAX_UINT16:
        raise ValueError("Header version must fit in an unsigned 16-bit integer.")
    if not 0 <= record_count <= MAX_UINT64:
        raise ValueError("Record count must fit in an unsigned 64-bit integer.")
    
    # using struct.pack to pack values according to the header struct format
    return HEADER_STRUCT.pack(magic, version, FLAGS, record_count)


def decode_header(data: bytes, expected_magic: bytes, expected_version: int) -> int:
    """
    Decodes and validates the given binary header data. Returns its record
    count.
    
    Args:
        data (bytes): the binary header data to be decoded
        expected_magic (bytes): expected magic identifier value for the header
        expected_version (int): expected version number for the header
    
    Returns:
        int: the record count associated with the header
    """
    
    # validating basic header data
    if len(data) < HEADER_SIZE:
        raise ValueError("Incomplete binary file header.")
    
    # decoding the header values
    magic, version, flags, record_count = HEADER_STRUCT.unpack_from(data)
    
    # validating the header values using expected_values
    if magic != expected_magic:
        raise ValueError("Unexpected binary file identifier.")
    if version != expected_version:
        raise ValueError("Unsupported binary file version.")
    if flags != FLAGS:
        raise ValueError("Unsupported binary file flags.")
    
    return record_count