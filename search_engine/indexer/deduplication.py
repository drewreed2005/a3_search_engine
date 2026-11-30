'''
deduplication.py - manages document admission/duplicate URL handling
'''

# (milestones 1 and 2 ended up with some duplicate URLs not handled in any way)

from dataclasses import dataclass

from search_engine.models import DocumentMetadata


@dataclass(frozen = True)
class DocumentAdmission:
    """
    Decision of whether a source document should enter the final index or not,
    dictated by source uniqueness. Admissions have metadata with their final
    assigned doc_id value.
    """
    
    metadata: DocumentMetadata | None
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
        return self.metadata is not None


class DocumentAdmissiontracker:
    """
    Assigns final document IDs while rejecting duplicate normalized URLs. First
    UTL sources ar retained; later doucments are rejected with differing
    content recorded as conflicts. Only URL strings, final document IDs, and
    some digested content within a fixed size are retained.
    """