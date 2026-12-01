'''
field_weighting.py - field priority and weighted term-frequency calculations
'''

from collections.abc import Mapping

from search_engine.models import DocumentField

# establishing base field weights per distinct document field;
# the one with the highest priority will be the source of value
# (it won't be additive or multiplicative)
DEFAULT_FIELD_WEIGHTS: Mapping[DocumentField, float] = {
    DocumentField.BODY: 1.0,
    DocumentField.TITLE: 4.0,
    DocumentField.H1: 2.5,
    DocumentField.H2: 2.0,
    DocumentField.H3: 1.5,
    DocumentField.BOLD: 1.25,
    DocumentField.STRONG: 1.5,
    DocumentField.ITALIC: 1.1,
    DocumentField.EMPHASIS: 1.1,
    DocumentField.ANCHOR: 1.25,
}

