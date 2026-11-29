'''
models.py - shared logical structures/data models for the search engine

(this file is mainly to unify the data we need into one place, since the
structure is becoming highly complex)
'''

from dataclasses import dataclass
from enum import IntFlag, auto


class DocumentField(IntFlag):
    """
    Identifies document fields associated with a token occurrence.
    
    BODY represents thec omplex document text, included for every token.
    Additional flags are used to specify additional HTML fields.
    """
    
    # note:
    # IntFlag is a Python enum subtype that essentially allows one to
    # represent multiple simultaneous values via a super compact bitmap
    # (i used it here because i just got done learning about it and
    #  it seems super applicable here for tuning weights of multiple
    #  types of field ownership)
    
    BODY = auto()
    TITLE = auto()
    H1 = auto()
    H2 = auto()
    H3 = auto()
    BOLD = auto()
    STRONG = auto() # separated from "bold" in case we want different weights
    ITALIC = auto()
    EMPHASIS = auto()
    ANCHOR = auto()


# frozen dataclass for a simple immutable token structure
@dataclass(frozen = True)
class TokenOccurrence:
    """
    Represents a single normalized (stemmed) token occurrence in a document,
    including its position and associated fields.
    """
    
    term: str
    position: int
    fields: DocumentField # IntFlag enum represents multiple simultaneously