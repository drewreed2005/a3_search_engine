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
    
    BODY = auto()
    TITLE = auto()
    H1 = auto()
    H2 = auto()
    H3 = auto()
    BOLD = auto()
    STRONG = auto()
    ITALIC = auto()
    EMPHASIS = auto()
    ANCHOR = auto()


