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
    
    BODY represents the full document text, included for every token.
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
    Represents a single normalized token occurrence in a document, including
    its position and associated fields.
    
    Attributes:
        term (str): lowercase, stemmed token from a document
        position (int): its zero-based position in the document token sequence
        fields (DocumentField): the HTML document fields this token was found
            within
    """
    
    term: str
    position: int
    fields: DocumentField # IntFlag enum represents multiple simultaneously
    
    # (the same lecture i learned about dataclass from also taught about
    #  common __post_init__ validation behaviors, so it seemed fitting here;
    #  we're also defining the position limitations here slightly)
    def __post_init__(self) -> None:
        # (technically, __post_init__ can return a value, but it is ignored)
        
        if not self.term:
            raise ValueError("Token term cannot be empty.")
        
        if self.position < 0:
            raise ValueError(f"Token position cannot be negative (was {self.position}).")
        
        # bitwise AND to confirm the mechanics of DocumentField
        if not self.fields & DocumentField.BODY:
            raise ValueError("Every token occurrence must belong to BODY.")


@dataclass(frozen = True)
class PostingOccurrence:
    """
    Represents one occurrence of a term within a posting.
    
    Attributes:
        position (int): the zero-based document position of the occurrence
        fields (DocumentField): the HTML document fields this token was found
            within
    """
    
    position: int
    fields: DocumentField
    
    def __post_init__(self) -> None:
        if self.position < 0:
            raise ValueError(f"Posting position cannot be negative (was {self.position}).")
        
        if not self.fields & DocumentField.BODY:
            raise ValueError("Every posting occurrence must belong to BODY.")


@dataclass(frozen = True)
class Posting:
    """
    Represents all occurrences of a single term within a document.
    
    Attributes:
        doc_id (int): the ID of the document containing the term
        occurrences (tuple[PostingOccurrence, ...]): the term's position and
            field information
    """
    
    doc_id: int
    occurrences: tuple[PostingOccurrence, ...]
    
    def __post_init__(self) -> None:
        if self.doc_id < 0:
            raise ValueError(f"Document ID cannot be negative (was {self.doc_id}).")
        
        if not self.occurrences:
            raise ValueError("A posting must contain at least one occurrence.")
        
        # enforcing increasing order of position representation
        if any(
            current.position <= previous.position
            for previous, current in zip(self.occurrences, self.occurrences[1:])
        ):
            raise ValueError("Posting positions must be strictly increasing.")
    
    
    # more heavy lifting from the dataclasses lecture content
    # (deriving term frequency per posting with this property)
    @property
    def tf(self) -> int:
        """
        Posting property representing the total number of term occurrences in
        this document.
        
        Returns:
            int: the number of term occurrences within this document
        """
        return len(self.occurrences)
    
    def field_tf(self, field: DocumentField) -> int:
        """
        Returns the number of occurrences of terms belonging to a given HTML
        document field for this posting.
        
        Args:
            field (DocumentField): the field for which tokens are counted

        Returns:
            int: the number of term occurrences within the specified field
        """
        # summing without generating an entirely new structure to check length
        return sum(
            1
            for occurrence in self.occurrences
            if occurrence.fields & field
        )
# this updated postings model will allow phrase- and proximity-based scoring


@dataclass(frozen = True)
class DocumentMetadata:
    """
    Represents metadata associated with an indexed document.
    """
    
    # this will be the actual document ID association
    # separate from source_id in Document (see indexer/document.py)
    doc_id: int
    url: str
    token_count: int
    
    def __post_init__(self) -> None:
        if self.doc_id < 0:
            raise ValueError(f"Document ID cannot be negative (was {self.doc_id}).")
        
        if not self.url:
            raise ValueError("Document URL cannot be empty.")
        
        if self.token_count < 0:
            raise ValueError(f"Token count cannot be negative (was {self.token_count}).")


@dataclass(frozen = True)
class ExtractedLinks:
    """
    Raw hyperlink references extracted from a document's HTML, not yet resolved
    to absolute URLs.
    """
    
    base_href: str | None
    hrefs: tuple[str, ...]
    
    def __post_init__(self) -> None:
        # basic type checking to validate for parser
        if self.base_href is not None and not isinstance(self.base_href, str):
            raise TypeError("base_href must be a string or None")
        if not isinstance(self.hrefs, tuple):
            raise TypeError("hrefs must be a tuple")
        if any(not isinstance(href, str) for href in self.hrefs):
            raise TypeError("Every hyperlink reference must be a string")