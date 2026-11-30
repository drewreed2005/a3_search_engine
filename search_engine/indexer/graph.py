'''
graph.py - resolves document hyperlinks and constructs the directed link graph
'''

from urllib.parse import urljoin

from search_engine.indexer.reader import normalize_url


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