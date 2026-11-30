'''
retrieval.py - runtime index access and document retrieval
'''

# we will get to implementing non-boolean mechanics soon

from pathlib import Path

from search_engine.models import Posting

# type alias mapping matching document IDs to postings for each query term
DocumentMatches = dict[int, dict[str, Posting]]


class IndexReader:
    """
    Provides runtime access to the final SQLite and binary index data. Lexicon
    and document metadata are loaded into memory while posting lists remain
    on disk, read selectively with byte offset.
    """
    