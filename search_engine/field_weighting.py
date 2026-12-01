'''
field_weighting.py - field priority and weighted term-frequency calculations
'''

from collections.abc import Mapping, Sequence
from math import isfinite

from search_engine.models import DocumentField, Posting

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

MINIMUM_FIELD_WEIGHT = 1.0


def validate_field_weights(
    field_weights: Mapping[DocumentField, float]
) -> None:
    """
    Validates the field weight configuration. Every field must have a finite
    multiplier of at least 1.0, and BODY must be present as the baseline.

    Args:
        field_weights (Mapping[DocumentField, float]): the field weights to be
            validated
    """
    # without BODY, there would be no baseline
    if DocumentField.BODY not in field_weights:
        raise ValueError("Field weights must include BODY.")
    
    # validating each individual field
    # (each weight must be at least 1; none can weigh less than body text)
    for field, weight in field_weights.items():
        if not isinstance(field, DocumentField):
            raise TypeError("Field-weight keys must be DocumentField values.")
        if not isfinite(weight) or weight < MINIMUM_FIELD_WEIGHT:
            raise ValueError(f"Invalid weight for field {field}: {weight}")


def calculate_field_weighted_tf(
    posting: Posting,
    field_weights: Mapping[DocumentField, float] = DEFAULT_FIELD_WEIGHTS
) -> float:
    """
    Calculates a term's weighted frequency in one document. Each occurrence
    contributes only its highest applicable field weight.
    
    Args:
        posting (Posting): the document's posting for one term
        field_weights (Mapping[DocumentField, float], optional): configured
            multipliers for document fields; defaults to DEFAULT_FIELD_WEIGHTS
    
    Returns:
        float: the sum of the highest applicable weight per occurrence
    """
    validate_field_weights(field_weights)
    
    # accumulating weighted occurrences
    weighted_tf = 0.0
    
    for occurrence in posting.occurrences:
        # finding the maximum of the possible weights
        applicable_weights = (
            weight
            for field, weight in field_weights.items()
            if occurrence.fields & field
        )
        # BODY is guaranteed by validation
        weighted_tf += max(applicable_weights)
    
    return weighted_tf


def build_field_weight_lookup(
    field_weights: Mapping[DocumentField, float] = DEFAULT_FIELD_WEIGHTS,
) -> tuple[float, ...]:
    """
    Precomputes the highest applicable field weight for every possible
    DocumentField bitmask.

    This moves field-priority evaluation out of the per-occurrence scoring
    loop and replaces it with constant-time array lookups.
    """
    validate_field_weights(field_weights)

    # Convert field weights into a direct bit-to-weight mapping.
    weights_by_bit = {
        int(field): weight
        for field, weight in field_weights.items()
    }

    # One entry for every possible combination of DocumentField flags.
    bit_count = max(int(field).bit_length() for field in DocumentField)
    lookup = [0.0] * (1 << bit_count)

    # Each mask inherits its previous mask's best weight, then considers
    # the one additional flag represented by its least significant bit.
    for mask in range(1, len(lookup)):
        lowest_bit = mask & -mask
        remaining_mask = mask ^ lowest_bit

        lookup[mask] = max(
            lookup[remaining_mask],
            weights_by_bit.get(lowest_bit, 0.0),
        )

    return tuple(lookup)


def calculate_field_weighted_tf_from_lookup(
    posting: Posting,
    field_weight_lookup: Sequence[float],
) -> float:
    """
    Calculates weighted TF using precomputed field-mask weights.
    """
    return sum(
        field_weight_lookup[int(occurrence.fields)]
        for occurrence in posting.occurrences
    )