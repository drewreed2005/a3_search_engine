'''
document.py - defines the Document data structure used for indexing
'''

from dataclasses import dataclass
from pathlib import Path


# using Python dataclass to automatically generate initializer
# and helpful representation methods
@dataclass(frozen = True)
class Document:
    """
    Represents a single webpage loaded from the provided dataset.

    Attributes:
        doc_id: sequential identifier assigned during source traversal
        url: original webpage URL before duplicate admission checks
        content: the raw HTML content of the webpage
        encoding: the original webpage encoding, as specified in JSON data
        source_path: file system path to JSON file
    """

    # source_id is resolved to doc_id according to URL information
    # such that hub/authority can be established according to URL identity
    source_id: int
    url: str
    content: str
    encoding: str
    source_path: Path

    def __post_init__(self) -> None:
        if self.source_id < 0:
            raise ValueError("source_id must be nonnegative")
