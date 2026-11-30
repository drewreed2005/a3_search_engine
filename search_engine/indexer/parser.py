'''
parser.py - extracts normal and important text from webpage HTML
'''

import re
import warnings
from dataclasses import dataclass, field

# just like in Assignment 2, we're using BeautifulSoup
from bs4 import (
    BeautifulSoup,
    Comment,
    MarkupResemblesLocatorWarning,
    NavigableString,
    Tag,
    XMLParsedAsHTMLWarning,
)

from search_engine.models import DocumentField, ExtractedLinks

IGNORE_FILTER = "ignore"
LXML_PARSER = "lxml"
COLLECTIVE_WHITESPACE_PATTERN = r"\s+"
SINGLE_SPACE = " "
EMPTY = ""

BREAK_TAG_NAME = "br"
BASE_ELEMENT_NAME = "base"
ANCHOR_NAME = "a"
HREF_NAME = "href"

# text within these tags will be considered important
# (legacy)
IMPORTANT_TAGS = frozenset(["b", "strong", "title", "h1", "h2", "h3"])

# text within these tags won't be considered at all
NON_TEXT_TAGS = ("script", "style", "meta", "base")
# associating HTML tags with their corresponding DocumentField representation
FIELD_TAGS = {
    "title": DocumentField.TITLE,
    "h1": DocumentField.H1,
    "h2": DocumentField.H2,
    "h3": DocumentField.H3,
    "b": DocumentField.BOLD,
    "strong": DocumentField.STRONG,
    "i": DocumentField.ITALIC,
    "em": DocumentField.EMPHASIS,
    "a": DocumentField.ANCHOR
    # (ANCHOR here won't be used exactly the same as link extraction later)
}
# block-level elements (separation for surrounding text, since we need to
# determine whether or not a tag means a new text body is present without
# other spacing indication; this wasn't necessary before this new model)
BLOCK_TAGS = frozenset({
    "address", "article", "aside", "blockquote", "body", "dd", "div", "dl",
    "dt", "fieldset", "figcaption", "figure", "footer", "form", "h1", "h2",
    "h3", "h4", "h5", "h6", "header", "hr", "li", "main", "nav", "ol", "p",
    "pre", "section", "table", "tr", "ul"
})

# ignoring XMLParsedAsHTML warning; switching to XML parsing could affect
# how malformed HTML is interpreted
warnings.filterwarnings(
    IGNORE_FILTER,
    category = XMLParsedAsHTMLWarning
)
# ignoring this other unnecessary warning
warnings.filterwarnings(
    IGNORE_FILTER,
    category = MarkupResemblesLocatorWarning
)


@dataclass
class ParsedContent:
    """
    Stores the text extracted from webpage data.
    
    Attributes:
        text: all extracted webpage text
        important_text: a subset of text contained in impoortant HTML elements
                        (bold, title, and heading tags)
    """
    
    text: str
    important_text: str


@dataclass(frozen = True)
class FieldSpan:
    """
    Represents a range of character positions associated with one or more HTML
    document fields.
    
    Attributes:
        start (int): inclusive starting character offset in the text
        end (int): exclusive ending character offset in the text
        fields (DocumentField): document fields associated with this range
    """
    
    start: int
    end: int
    fields: DocumentField
    
    def __post_init__(self) -> None:
        if self.start < 0:
            raise ValueError(
                f"Field span start position cannot be negative (was {self.start}).")
        
        if self.end <= self.start:
            raise ValueError(
                f"Field span must have positive length (was {self.end - self.start})."
            )
        
        if not self.fields & DocumentField.BODY:
            raise ValueError("Every field span must belong to BODY.")


@dataclass(frozen = True)
class StructuredParsedContent:
    """
    Represents extracted document text and its HTML field membership.
    
    Attributes:
        text: the complete extracted text in document order
        field_spans: ordered, non-overlapping character ranges identifying
            the documnt fields associated with ranges in the text
    """
    
    text: str
    field_spans: tuple[FieldSpan, ...]
    links: ExtractedLinks = field(
        default_factory = lambda: ExtractedLinks(base_href = None, hrefs = ())
    )
    
    def __post_init__(self) -> None:
        # validating the non-overlapping nature of each span
        previous_end = 0
        
        for span in self.field_spans:
            if span.end > len(self.text):
                raise ValueError(
                    "Field span extends beyond the extracted text."
                )
            
            if span.start < previous_end:
                raise ValueError(
                    "Field spans must be ordered and non-overlapping."
                )
            
            previous_end = span.end


def is_important_text(text_node: NavigableString) -> bool:
    """
    Returns true if a given text node belongs to an important HTML element,
    according to IMPORTANT_TAGS.

    Args:
        text_node (str): a BeautifulSoup text node

    Returns:
        bool: True if the node belongs to an important element; False otherwise
    """
    
    # checking all levels of depth within an important element
    for ancestor in text_node.parent.parents:
        if ancestor.name in IMPORTANT_TAGS:
            return True
    
    # also checking the immediate parent
    return text_node.parent.name in IMPORTANT_TAGS


def parse_html(html_content: str) -> ParsedContent:
    """
    Extracts normal and important text from HTML webpage data and returns it in
    the form of a ParsedContent data object.

    Args:
        html_content (str): raw HTML content from a webpage document

    Returns:
        ParsedContent: data object containing normal and important parsed text
    """
    
    # if the content is empty, no need to parse
    if not html_content:
        return ParsedContent(text = "", important_text = "")
    
    # usming lxml to handle malformed HTML like in Assignment 2
    soup = BeautifulSoup(html_content, LXML_PARSER)
    
    # removing content that should not contribute
    for tag in soup.find_all(NON_TEXT_TAGS):
        tag.decompose()
    
    text_segments: list[str] = []
    important_segments: list[str] = []
    
    # parsing all remaining content by traversing text nodes directly
    # (prevents nested important elements from duplicating of normal text collection)
    for text_node in soup.find_all(string = True):
        # skipping HTML comments detected as readable text
        if isinstance(text_node, Comment):
            continue
        # if not a comment, we'll actually read it
        segment = str(text_node).strip()
        
        # ignoring empty/whitespace-only nodes
        if not segment:
            continue
        
        text_segments.append(segment)
        if is_important_text(text_node):
            important_segments.append(segment)
    
    return ParsedContent(
        text = " ".join(text_segments),
        important_text = " ".join(important_segments)
    )


class _HTMLTextExtractor:
    """
    Helper class that extracts document text and HTML field spans from a
    BeautifulSoup tree, maintaining the accumulated text and field ranges
    throughout traversal.
    """
    
    
    def __init__(self):
        self.text_parts: list[str] = []
        self.field_spans: list[FieldSpan] = []
        self.text_length: int = 0
    
    
    def _append_segment(self, segment: str, fields: DocumentField) -> None:
        """
        Appends normalized text and records its associated field range.
        (Adjacent segments with identical field memberships are combined into
        a single span to prevent overly fragmented representation.)
        
        Args:
            segment (str): the segment to be appended
            fields (DocumentField): the fields associated with the segment
        """
        
        # collapsing consecutive whitespace into a single space
        segment = re.sub(COLLECTIVE_WHITESPACE_PATTERN, SINGLE_SPACE, segment)
        if not segment:
            return
        
        # removing leading whitespace if this is the first appended segment
        # and avoiding introducing duplicate spaces between adjacencies
        # (only if this is not the first)
        if self.text_length == 0 or (
            self.text_parts[-1].endswith(SINGLE_SPACE)
            and segment.startswith(SINGLE_SPACE)
        ):
            segment = segment.lstrip()
        if not segment:
            return
        
        # performing the text appending while documenting position
        start = self.text_length
        end = start + len(segment)
        self.text_parts.append(segment)
        
        # merging adjacent ranges with identical field membership
        if (
            self.field_spans
            and self.field_spans[-1].end == start
            and self.field_spans[-1].fields == fields
        ):
            previous_span = self.field_spans[-1]
            self.field_spans[-1] = FieldSpan(
                start = previous_span.start,
                end = end,
                fields = fields
            )
        
        # otherwise, just appending the range normally
        else:
            self.field_spans.append(
                FieldSpan(start = start, end = end, fields = fields)
            )
        
        # updating the parsed text length for the next append process
        self.text_length = end
    
    
    def _append_separator(self) -> None:
        """
        Appends a single-space separator to ensure separate block elements do
        not concatenate their text.
        """
        
        if self.text_length and not self.text_parts[-1].endswith(SINGLE_SPACE):
            self._append_segment(SINGLE_SPACE, DocumentField.BODY)
    
    
    def _visit(self, node: NavigableString | Tag, inherited_fields: DocumentField) -> None:
        """
        Recursively traverses an HTML node and its descendents, inheriting
        field membership for each.
        
        Args:
            node (NavigableString | Tag): the HTML node being traversed
            inherited_field (DocumentField): the combined field inherited from the
                encompassing block
        """
        
        # comments shouldn't contribute
        if isinstance(node, Comment):
            return
        
        # text nodes contribute with inherited fields
        if isinstance(node, NavigableString):
            self._append_segment(str(node), inherited_fields)
            return
        
        # other non-element nodes are irrelevant
        if not isinstance(node, Tag):
            return
        
        tag_name = node.name.lower()
        
        # ignoring non-text tags
        if tag_name in NON_TEXT_TAGS:
            return
        
        # potentially inheriting field membership with bitwise OR
        fields = inherited_fields | FIELD_TAGS.get(
            tag_name, DocumentField(0) # no flags if this tag does not match
        )
        is_block = tag_name in BLOCK_TAGS or tag_name == BREAK_TAG_NAME
        # adding separation if this is a block
        if is_block:
            self._append_separator()
        # (if this is a break tag, no need to search inward; we are done)
        if tag_name == BREAK_TAG_NAME:
            return
        
        # recursing into child nodes
        for child in node.children:
            self._visit(child, fields)
        
        # separating at this level
        if is_block:
            self._append_separator()
    
    
    def extract(self, soup: BeautifulSoup,
            links: ExtractedLinks) -> StructuredParsedContent:
        """
        Extracts text data and field spans from the given BeautifulSoup tree.
        
        Args:
            soup (BeautifulSoup): the tree from which to extract data
            links (ExtractedLinks): extracted links to return with content
        
        Returns:
            StructuredParsedContent: parsed text and field span data
        """
        # extracting every token within the document body
        # by calling this recursive method from the top level of the soup tree
        self._visit(soup, DocumentField.BODY)
        
        # counting the length of the full text with trailing whitespace removed
        text = "".join(self.text_parts).rstrip()
        final_length = len(text)
        
        # clipping spans to the final text length
        final_spans = tuple(
            FieldSpan(
                start = span.start,
                end = min(span.end, final_length),
                fields = span.fields
            )
            for span in self.field_spans
            if span.start < final_length
        )
        
        return StructuredParsedContent(
            text = text,
            field_spans = final_spans,
            links = links
        )


def _extract_links(soup: BeautifulSoup) -> ExtractedLinks:
    """
    Extracts the document's base URL reference and anchor hyperlink references
    without resolving them. The first base element containing an href attribute
    determines the document's base URL. Anchor references are retained in
    document order.

    Args:
        soup (BeautifulSoup): the tree from which to extract link data

    Returns:
        ExtractedLinks: raw base and anchor URL references
    """

    # only the first base element with an href attribute is applicable
    base_tag = soup.find(BASE_ELEMENT_NAME, href = True)
    base_href = str(base_tag[HREF_NAME]) if base_tag is not None else None

    # preserving anchor order and duplicate references here;
    # duplicate edges will be handled in graph construction
    hrefs = tuple(
        str(anchor[HREF_NAME])
        for anchor in soup.find_all(ANCHOR_NAME, href = True)
    )

    return ExtractedLinks(
        base_href = base_href,
        hrefs = hrefs
    )


def parse_structured_html(html_content: str) -> StructuredParsedContent:
    """
    Extracts webpage text with HTML field membership extracted in document
    order.

    Args:
        html_content (str): the raw HTML content from a document to parse

    Returns:
        StructuredParsedContent: the extracted text and its field spans
    """
    
    # checking for empty content before performing normal logic
    if not html_content:
        return StructuredParsedContent(text = EMPTY, field_spans = ())
    
    soup = BeautifulSoup(html_content, LXML_PARSER)
    
    # extracting links before removing non-text elements
    links = _extract_links(soup)
    
    # removing elements whose contents shouldn't contribute to the index
    for tag in soup.find_all(NON_TEXT_TAGS):
        tag.decompose()
    
    # using the extractor helper to receive output
    return _HTMLTextExtractor().extract(soup, links)