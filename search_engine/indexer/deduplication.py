'''
deduplication.py - manages document admission/duplicate URL handling
'''

# (milestones 1 and 2 ended up with some duplicate URLs not handled in any way)

from dataclasses import dataclass

from search_engine.models import DocumentMetadata

URLToData = dict[str, tuple[int, bytes]]


@dataclass(frozen = True)
class DocumentAdmission:
    """
    Decision of whether a source document should enter the final index or not,
    dictated by source uniqueness. Admissions have metadata with their final
    assigned doc_id value.
    """
    
    doc_id: int | None
    duplicate_of_doc_id: int | None
    content_conflict: bool
    
    @property
    def admitted(self) -> bool:
        """
        Document admission decision property indicating if this source document
        was admitted into the index.
        
        Returns:
            bool: true if the document was admitted; false otherwise
        """
        return self.doc_id is not None


class DocumentAdmissiontracker:
    """
    Assigns final document IDs while rejecting duplicate normalized URLs. First
    UTL sources ar retained; later doucments are rejected with differing
    content recorded as conflicts. Only URL strings, final document IDs, and
    some digested content within a fixed size are retained.
    """
    
    def __init__(self):
        self._seen_urls: URLToData = {}
        
        # data collected to review results after construction
        self._source_documents_seen = 0
        self._documents_admitted = 0
        self._duplicates_rejected = 0
        self._conflicting_duplicates = 0