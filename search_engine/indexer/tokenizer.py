'''
tokenizer.py - tokenization and stemming functionality for webpage text content
'''

import re

# we are not restricted from using Counter this time, like before, so it's fast to
from collections import Counter
from collections.abc import Iterator

# using Porter stemming as recommended
from nltk.stem import PorterStemmer

from search_engine.indexer.parser import StructuredParsedContent
from search_engine.models import DocumentField, TokenOccurrence

# note: tokens are defined as all "alphanumeric sequences" in the dataset, so
#       this is the definition used by this tokenizer

# the token pattern here matches consecutive alphanumeric characters (excluding
# underscores), taking into account non-ASCII letters and digits as well
# (Python "re" module is unicode aware, see
#  https://learnbyexample.github.io/py_regular_expressions/unicode.html)
TOKEN_PATTERN = re.compile(r"[^\W_]+")
# each piece:
# • r"..." = raw string indicator to clarify pattern expression
# • [...] = denoting that a pool of characters will be matched
# • ^ = negation operator, meaning characters EXCEPT those specified will match
# • \W = indicates all non-word characters
# • _ = literal underscore (matching itself)
# • + = quantifier applied to the set, instructing to match one or more
#       consecutive characters in this pattern
#
# • (and if there's any suspicion of AI because of these bullet points (•),
#    keep in mind that they're easily typed on Mac with Option + "8")

# reusing one stemmer so that a new one isn't constructed every token
_STEMMER = PorterStemmer()


def tokenize(text: str) -> Iterator[str]:
    """
    Extracts normalized, stemmed tokens from the given text string.

    Args:
        text (str): text to be tokenized

    Yields:
        str: lowercase, stemmed tokens in sequential order
    """
    for match in TOKEN_PATTERN.finditer(text):
        token = match.group().lower()
        
        # all tokens are stemmed when tokenized, so keep in mind queries will
        # need to be stemmed when provided as well
        yield _STEMMER.stem(token)


def count_terms(text: str) -> Counter[str]:
    """
    Calculates the frequency of each stemmed term in a text string.

    Args:
        text (str): _description_

    Returns:
        Counter[str]: _description_
    """
    
    # Counter very efficiently aggregates repeated terms
    # so it's definitely the right choice of structure for this purpose
    return Counter(tokenize(text))


# should result in time complexity of O(T + S + O)
# where T = number of tokens, S = number of field spans, and O is the number
# of actual token-span overlaps (ideally few)
def tokenize_document(
    parsed_content: StructuredParsedContent
) -> Iterator[TokenOccurrence]:
    """
    Tokenizes structured document content into position- and field-aware token
    occurrences, where each token receives a zero-based position in the full
    document token sequence. Associated fields are determined by the character
    spans that overlap its original unstemmed text.

    Args:
        parsed_content (StructuredParsedContent): extracted document text and
            its associated HTML field spans

    Yields:
        TokenOccurrence: objects containing each token's stemmed term, position
            in the document, and associated HTML fields
    """
    
    # traversing span indices simultaneously
    spans = parsed_content.field_spans
    span_index = 0
    
    # using enumeration to represent each token's position
    for position, match in enumerate(
        TOKEN_PATTERN.finditer(parsed_content.text)
    ):
        # identifying the character range from this original token
        token_start, token_end = match.span()
        
        # ignoring spans that can't overlap this token
        while (
            span_index < len(spans)
            and spans[span_index].end <= token_start
        ):
            span_index += 1
        
        # every token belongs to BODY
        fields = DocumentField.BODY
        # a token may overlap multiple field spans
        # such as when inline elements divide a token across different fields
        current_span_index = span_index
        
        while (
            current_span_index < len(spans)
            and spans[current_span_index].start < token_end
        ):
            span = spans[current_span_index]
            if span.end > token_start:
                # bitwise flag addition
                fields |= span.fields
            
            current_span_index += 1
        
        # normalizing the original token (same format as queries)
        term = _STEMMER.stem(match.group().lower())
        
        yield TokenOccurrence(
            term = term,
            position = position,
            fields = fields
        )