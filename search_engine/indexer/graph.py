'''
graph.py - resolves document hyperlinks and constructs the directed link graph
'''

import sqlite3
from collections.abc import Mapping
from urllib.parse import urljoin

from search_engine.indexer.reader import normalize_url
from search_engine.indexer.storage_schema import (
    get_ordered_link_reference_cursor,
    insert_link_edge,
)

URLToDocID = Mapping[str, int]

LINK_FETCH_CAP = 1000


def resolve_base_url(source_url: str, base_href: str | None) -> str | None:
    """
    Resolves and normalizes a document's base URL. If no base href exists, a
    document's own URL is used for resolution.

    Args:
        source_url (str): the URL of the source document
        base_href (str | None): the document's base href, or None if it does
            not exist

    Returns:
        str | None: normalized HTTP(S) base URL, or None if invalid
    """
    try:
        normalized_source = normalize_url(source_url)
        
        # returning according to the source URL if no base href exists
        if base_href is None:
            return normalized_source
        
        # otherwise, we join with the base href
        return normalize_url(urljoin(normalized_source, base_href))
    
    except (TypeError, ValueError):
        # log?
        return None


def resolve_link_url(base_url: str | None, href: str) -> str | None:
    """
    Resolves an anchor reference with its base URL. Only absolute HTTP(S)
    destinations are allowed; the returned URL uses the same normalization
    rules as the indexed document URLs for consistency.

    Args:
        base_url (str | None): the document's base URL, or None if it does not
            exist
        href (str): the anchor reference to be resolved

    Returns:
        str | None: normalized destination URL, or None if invalid
    """
    # simple base case
    if base_url is None:
        return None
    
    # normalizing and handling any invalid formatting gracefully
    try:
        return normalize_url(urljoin(base_url, href.strip()))
    except (TypeError, ValueError):
        # log?
        return None


def resolve_staged_link_edges(connection: sqlite3.Connection,
        url_to_doc_id: URLToDocID) -> int:
    """
    Resolves staged hyperlink references into deduplicated graph edges.
    Only links pointing to admitted documents are retained. Ignores self-links,
    invalid URLs, unsupported schemes, and other external destinations.

    Args:
        connection: SQLite connection to the staging database
        url_to_doc_id: normalized URL-to-document ID mapping

    Returns:
        int: number of unique directed edges inserted
    """
    # creating the ordered link reference cursor for traversal
    cursor = get_ordered_link_reference_cursor(connection)

    # stat to return
    edges_inserted = 0
    # base values to be modified throughout iteration
    current_source_id = None
    resolved_base_url = None

    # looping through many links at a time
    while rows := cursor.fetchmany(LINK_FETCH_CAP):
        for (
            source_doc_id, source_url, base_href, link_order, href
        ) in rows:
            # each source document's base URL is resolved once
            if source_doc_id != current_source_id:
                current_source_id = source_doc_id
                resolved_base_url = resolve_base_url(source_url, base_href)

            # handling documens without anchors (returned by the left join)
            if href is None:
                continue
            
            target_url = resolve_link_url(resolved_base_url, href)
            # skipping if there is no target URL
            if target_url is None:
                continue
            
            # only retaining destinations that exist in the final index
            target_doc_id = url_to_doc_id.get(target_url)
            # if the document ID does not exist, we konw it doesn't
            if target_doc_id is None:
                continue

            # ignoring self-links
            if target_doc_id == source_doc_id:
                continue

            # duplicate links are handled here by "INSERT OR IGNORE"
            if insert_link_edge(connection, source_doc_id, target_doc_id):
                edges_inserted += 1

    return edges_inserted