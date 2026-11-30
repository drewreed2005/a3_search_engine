'''
deduplication.py - manages document admission/duplicate URL handling
'''

# (milestones 1 and 2 ended up with some duplicate URLs not handled in any way)

from collections.abc import Mapping
from dataclasses import dataclass
from hashlib import sha256
from types import MappingProxyType

from search_engine.indexer.document import Document
from search_engine.indexer.reader import normalize_url

URLToData = dict[str, tuple[int, bytes]]

CONTENT_HASH_ENCODING = "utf-8"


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


@dataclass(frozen = True)
class DocumentAdmissionStatistics:
    """
    A summary of source document admission decisions.
    """
    source_documents_seen: int
    documents_admitted: int
    duplicates_rejected: int
    conflicting_duplicates: int


class DocumentAdmissionTracker:
    """
    Assigns final document IDs while rejecting duplicate normalized URLs. First
    UTL sources ar retained; later doucments are rejected with differing
    content recorded as conflicts. Only URL strings, final document IDs, and
    some hashed content within a fixed size are retained.
    """
    
    def __init__(self):
        self._seen_urls: URLToData = {}
        
        # data collected to review results after construction
        self._source_documents_seen = 0
        self._documents_admitted = 0
        self._duplicates_rejected = 0
        self._conflicting_duplicates = 0
    
    def admit(self, document: Document) -> DocumentAdmission:
        """
        Decides whether a source document should receive a final document ID.
        Final IDs are assigned sequentially and only to admitted documents.
        
        Args:
            document (Document): _description_
        
        Returns:
            DocumentAdmission: _description_
        """
        
        # tracking stats
        self._source_documents_seen += 1
        
        # preparing to compare to existing data
        normalized_url = normalize_url(document.url)
        content_hash = sha256(
            document.content.encode(CONTENT_HASH_ENCODING)
        ).digest()
        # (content is hashed to loosely check for essential differences in content)
        
        # looking for a matching document
        existing = self._seen_urls.get(normalized_url)
        if existing is not None:
            # if a matching document exists, recording data on the collision
            existing_doc_id, existing_content_hash = existing
            content_conflict = content_hash != existing_content_hash
            
            self._duplicates_rejected += 1
            
            if content_conflict:
                self._conflicting_duplicates += 1
            
            return DocumentAdmission(
                doc_id = None,
                duplicate_of_doc_id = existing_doc_id,
                content_conflict = content_conflict
            )
        
        # otherwise, there is no match, so this document is admitted
        doc_id = self._documents_admitted
        self._seen_urls[normalized_url] = (doc_id, content_hash)
        self._documents_admitted += 1
        
        return DocumentAdmission(
            doc_id = doc_id,
            duplicate_of_doc_id = None,
            content_conflict = False
        )
    
    def lookup_url(self, url: str) -> int | None:
        """
        Finds the final indexed document ID associated with a URL.

        Args:
            url (str): the URL to find the associated document ID of

        Returns:
            int | None: the document ID associated with the URL or None if
                no document with the URL has been admitted yet
        """
        normalized_url = normalize_url(url)
        existing = self._seen_urls.get(normalized_url)
        return existing[0] if existing is not None else None
    
    @property
    def statistics(self) -> DocumentAdmissionStatistics:
        """
        Tracker property that represents an immutable snapshot of document URL
        admission statistics.

        Returns:
            DeduplicationStatistics: the statistics associated with the
                deduplication process
        """
        return DocumentAdmissionStatistics(
            source_documents_seen = self._source_documents_seen,
            documents_admitted = self._documents_admitted,
            duplicates_rejected = self._duplicates_rejected,
            conflicting_duplicates = self._conflicting_duplicates
        )
    
    @property
    def url_to_doc_id(self) -> Mapping[str, int]:
        """
        Tracker property representing URL-to-ID information (read-only).
        
        Returns:
            Mapping[str, int]: associations between URLs and document IDs
        """
        # using MappingProxyType which is the best way I can find to make
        # a mapping that is frozen in python so far
        return MappingProxyType({
            url: doc_id
            for url, (doc_id, _) in self._seen_urls.items()
        })