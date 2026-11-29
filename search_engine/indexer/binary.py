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

MAX_UINT7 = 0x7F                # 2^7 - 1
VARINT_CONTINUE = 0x80     # 2^7
MAX_UINT64 = (1 << 64) - 1      # 2^64 - 1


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
#       items in the file, since varints cannot be divided easily to determine
#       this number otherwise
# (this sums to 4 + 2 + 2 + 8 = 16 bytes, which is typical of headers)

# python "struct" is used to bridge between Python style values and binary
HEADER_STRUCT = struct.Struct(HEADER_FORMAT_STRING)
HEADER_SIZE = HEADER_STRUCT.size

# the "magic" ASCII signatures used to identify between different binary files
POSTINGS_MAGIC = b"A3PS"        # Assignment 3 PoStings
GRAPH_MAGIC = b"A3GR"           # Assignment 3 GRaph
PAGERANK_MAGIC = b"A3PR"        # Assignment 3 PageRank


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
        value >>= 7 # 7-bit right shift
    
    encoded.append(value)
    return bytes(encoded)