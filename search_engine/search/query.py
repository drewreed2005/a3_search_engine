'''
query.py - functions to normalize, tokenize, and stem user queries
'''

from search_engine.indexer.tokenizer import tokenize

STOP_WORDS = frozenset(
    tokenize(
        """
        a about above after again against all am an and any are aren't as at
        be because been before being below between both but by
        can't cannot could couldn't
        did didn't do does doesn't doing don't down during
        each
        few for from further
        had hadn't has hasn't have haven't having he he'd he'll he's her here here's hers herself him himself his how how's
        i i'd i'll i'm i've if in into is isn't it it's its itself
        let's
        me more most mustn't my myself
        no nor not
        of off on once only or other ought our ours ourselves out over own
        same shan't she she'd she'll she's should shouldn't so some such
        than that that's the their theirs them themselves then there there's these they they'd they'll they're they've this those through to too
        under until up
        very
        was wasn't we we'd we'll we're we've were weren't what what's when when's where where's which while who who's whom why why's with won't would wouldn't
        you you'd you'll you're you've your yours yourself yourselves
        """
    )
)

def process_query(query: str, remove_stopwords: bool = True) -> list[str]:
    """
    Normalizes a user query into tokenized, stemmed search terms.

    Args:
        query (str): the search query to be processed

    Returns:
        list[str]: a list of normalized query terms
    """
    # reusing the existing indexer tokenizer to ensure the same rules are followed
    terms = list(tokenize(query))
    
    if not remove_stopwords:
        return terms
    
    # can return nothing if only stopwords are present
    return [term for term in terms if term not in STOP_WORDS]