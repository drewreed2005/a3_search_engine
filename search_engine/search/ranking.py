"""
ranking.py - functions for calculating TF-IDF scores and ordering results
"""

# for TF-IDF ranking, we use the very standard formula that i think was shown
# in lecture but was at least somewhere at some point:
#
#   with the following defined:
#       IDF(t) = ln(N / df(t))
#   where
#       N is the total number of indexed documents
#       df(t) is the number of documents containing term t
#
#   let:
#       TFIDF(t, d) = TF(t, d) x IDF(t)

# we can also weigh importance in ranking, since we store important term use
#
#   as a potential concept for how to do this, let:
#       TF_weighted(t, d) = TF(t, d) + (b - 1) x important_tf(t, d)
#   where b is an importance multiplier (which can be modified as seen fit)
#       (for example, b = 2 means an important text occurence contributes twice
#        as much as a normal occurrence)

# so for each matching document, the weighted TF-IDF scores of query terms
# can be summed, as in the following:
#       Score(d, q) = ∑_t∈q(TF_weighted(t, d) x IDF(t))
#   where qtf(t) is the number of times the term occurs in the original query
#       (allowing quantity of term occurrence in the original query to matter)


from bisect import bisect_right
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from math import isfinite, sqrt
from math import log as ln

from search_engine.field_weighting import (
    DEFAULT_FIELD_WEIGHTS,
    calculate_field_weighted_tf,
    validate_field_weights,
)
from search_engine.indexer.storage_schema import Lexicon
from search_engine.models import DocumentField, Posting

DocumentMatches = dict[int, dict[str, Posting]]
# vector lengths calculated over every distinct term in each document
DocumentVectorNorms = Mapping[int, float]

# setting to 2.0 as described in the theoretical example above
# (will need to be changed for full milestone 3 implementation)
DEFAULT_IMPORTANT_TERM_BOOST = 2.0

LEXICON_TERM_DF_INDEX = 2

# dataclass used to represent a document and its relevance score
# (more likely overcomplicated good typing behavior because i love it)
@dataclass(frozen = True)
class RankedDocument:
    """Represents a retrieved document and its relevance score"""
    doc_id: int
    score: float


def _calculate_log_tf(term_frequency: int) -> float:
    """
    Calculates logarithmic term-frequency weighting using SMART logarithmic
    weighting convention (w(tf) = 1 + ln(tf))
    
    Args:
        term_frequency (int): positive term frequency
    
    Returns:
        float: logarithmically weighted term frequency
    """
    # basic invariant check
    if term_frequency <= 0:
        raise ValueError("Term frequency must be positive.")
    
    return 1.0 + ln(term_frequency)


def calculate_document_vector_norm(term_frequencies: Iterable[int]) -> float:
    """
    Calculates the L2 norm of an unnormalized lnc document vector. Each input
    frequency represents one distinct term in the document.

    Args:
        term_frequencies (Iterable[int]): frequencies of all distinct terms
            in one document

    Returns:
        float: L2 norm of the document's (log-weighted) vector
    """
    squared_length = 0.0
    term_count = 0

    # summation for length normalization following the in-lecture formula
    # (cannot paste here but vector L2 norm summation of terms)
    for term_frequency in term_frequencies:
        weighted_tf = _calculate_log_tf(term_frequency)
        squared_length += weighted_tf ** 2
        term_count += 1

    if term_count == 0:
        return 0.0

    return sqrt(squared_length)


def _calculate_idf(document_count: int, document_frequency: int) -> float:
    """
    Calculates the inverse doucment frequency (IDF) of a term.

    Args:
        document_count (int): total number of indexed documents
        document_frequency (int): number of documents containing the term

    Returns:
        float: inverse document frequency
    """
    # more invariant checking that probably won't matter
    if document_count <= 0:
        raise ValueError(
            f"Document count must be positive. (Currently {document_count}.)"
        )
    if not 0 < document_frequency <= document_count:
        raise ValueError(
            f"Invalid document frequency. (Currently {document_frequency}.)"
        )
    
    # performing IDF(t) = ln(N / df(t))
    return ln(document_count / document_frequency)


def _build_query_vector(
        query_terms: list[str],
        lexicon: Lexicon,
        document_count: int) -> dict[str, float]:
    """
    Builds an ltc query vector using log TF and IDF weighting. Query terms
    absent from the lexicon are ignored; repeated terms contribute through
    their query frequency.
    
    Args:
        query_terms (list[str]): normalized query terms, including duplicates
        lexicon (Lexicon): runtime term metadata
        document_count (int): number of indexed documents
    
    Returns:
        dict[str, float]: normalized query-term weights
    """
    # efficient class for counting frequencies
    query_frequencies = Counter(query_terms)
    query_weights: dict[str, float] = {}

    for term, query_tf in query_frequencies.items():
        # non-entry is skipped
        entry = lexicon.get(term)
        if entry is None:
            continue
        
        # getting data used for calculation
        document_frequency = entry[LEXICON_TERM_DF_INDEX]
        idf = _calculate_idf(document_count, document_frequency)
        weighted_query_tf = _calculate_log_tf(query_tf)
        query_weights[term] = weighted_query_tf * idf

    # query normalization is necessary for actual cosine scores (even though
    # it does not change the relative ordering for a single query)
    query_length = sqrt(
        sum(weight ** 2 for weight in query_weights.values())
    )
    if query_length == 0.0:
        return {
            term: 0.0
            for term in query_weights
        }

    return {
        term: weight / query_length
        for term, weight in query_weights.items()
    }


def _score_document_vector_space(
    postings_by_term: dict[str, Posting],
    query_weights: dict[str, float],
    document_norm: float,
    field_weights: Mapping[DocumentField, float] = DEFAULT_FIELD_WEIGHTS
) -> float:
    """
    Calculates cosine similarity between a query and one document. Document
    term weights use logarithmic TF without IDF (lnc); query weights are
    already normalized using logarithmic TF and IDF (ltc).

    Args:
        postings_by_term (dict[str, Posting]): query-term postings for the
            document
        query_weights (dict[str, float]): normalized query vector
        document_norm (float): computed L2 norm of the complete document vector

    Returns:
        float: cosine similarity between the query and document vectors
    """
    # validating the given norm
    if not isfinite(document_norm) or document_norm <= 0.0:
        raise ValueError(
            "Document vector norm must be finite and positive "
            f"(was {document_norm})."
        )
    
    # preparing to dot product
    dot_product = 0.0
    for term, posting in postings_by_term.items():
        query_weight = query_weights.get(term)
        # non-weight queries are ignored
        if query_weight is None or query_weight == 0:
            continue
        
        # following the exact formula shown in lecture
        # (basic cosine similarity)
        weighted_tf = calculate_field_weighted_tf(
            posting, field_weights
        )
        document_weight = 1.0 + ln(weighted_tf)
        dot_product += query_weight * document_weight
    
    return dot_product / document_norm


def rank_documents_vector_space(
    matches: DocumentMatches,
    query_terms: list[str],
    lexicon: Lexicon,
    document_count: int,
    document_norms: DocumentVectorNorms,
    field_weights: Mapping[DocumentField, float] = DEFAULT_FIELD_WEIGHTS
) -> list[RankedDocument]:
    """
    Ranks candidate documents using lnc.ltc cosine vector space scoring model.
    Candidate documents must be generated by ranked candidate retrieval;
    document vector norms must be precomputed over all terms in each document.

    Args:
        matches (DocumentMatches): candidate documents and their postings
        query_terms (list[str]): normalized query terms, including duplicates
        lexicon (Lexicon): runtime term metadata
        document_count (int): total number of indexed documents
        document_norms (DocumentVectorNorms): precomputed document vector norms

    Returns:
        list[RankedDocument]: documents ordered by descending cosine similarity
    """
    # simple count validation
    if document_count <= 0:
        raise ValueError("Document count must be positive.")
    # simple base case
    if not matches or not query_terms:
        return []
    
    query_weights = _build_query_vector(query_terms, lexicon, document_count)
    
    ranked_documents: list[RankedDocument] = []
    for doc_id, postings_by_term in matches.items():
        # trying to get norm data
        try:
            document_norm = document_norms[doc_id]
        except KeyError:
            raise KeyError(
                f"Missing document vector norm for document with ID {doc_id}."
            )
        
        # calculating cosine score
        score = _score_document_vector_space(
            postings_by_term,
            query_weights,
            document_norm,
            field_weights
        )
        ranked_documents.append(RankedDocument(doc_id = doc_id, score = score))
    
    # returning documents sorted in highest to lowest score order
    return sorted(
        ranked_documents,
        key = lambda result: (-result.score, result.doc_id)
    )


def _calculate_field_boost(posting: Posting,
        field_weights: Mapping[DocumentField, float]) -> float:
    """
    Calculates the average field boost for a term in one document. Each
    occurrence contributes its highest-priority applicable field weight.
    Outputs an average multiplier relative to ordinary TF.
    """
    weighted_tf = calculate_field_weighted_tf(
        posting,
        field_weights,
    )
    return weighted_tf / posting.tf - 1.0


def _score_document_term_incidence(postings_by_term: Mapping[str, Posting],
        query_frequencies: Mapping[str, int], lexicon: Lexicon,
        document_count: int,
        field_weights: Mapping[DocumentField, float]) -> float:
    """
    Calculates the field-weighted TF-IDF term-incidence score for a document.
    Uses log-scaled document TF, inverse document frequency, query frequency,
    and the average field boost for each matching term.
    """
    score = 0.0

    # calculating per term
    for term, posting in postings_by_term.items():
        # starting with IDF
        document_frequency = lexicon[term][LEXICON_TERM_DF_INDEX]
        idf = _calculate_idf(document_count, document_frequency)

        # calculating term frequency weight with field-based boost
        document_tf_weight = _calculate_log_tf(posting.tf)
        field_boost = _calculate_field_boost(
            posting,
            field_weights,
        )

        # incorporating query frequency in scoring
        query_frequency = query_frequencies[term]
        # can be tuned for the final model
        score += (
            query_frequency
            * document_tf_weight
            * idf
            * (1.0 + field_boost)
        )

    return score
# for each term:
# (1 + ln(tf)) * ln(N / df) * qtf * (1 + P)


def rank_documents_term_incidence(
    matches: DocumentMatches,
    query_terms: Sequence[str],
    lexicon: Lexicon,
    document_count: int,
    field_weights: Mapping[DocumentField, float] = DEFAULT_FIELD_WEIGHTS,
) -> list[RankedDocument]:
    """
    Ranks candidate documents using field-weighted TF-IDF term incidence.
    """
    # basic validation
    if document_count <= 0:
        raise ValueError("Document count must be positive.")
    validate_field_weights(field_weights)

    # simple base case to handle
    if not matches or not query_terms:
        return []

    # considering query frequencies for weighting
    query_frequencies = Counter(query_terms)
    
    # preparing output
    ranked_documents: list[RankedDocument] = []
    for doc_id, postings_by_term in matches.items():
        # scoring according to all provided factors (see helper)
        score = _score_document_term_incidence(
            postings_by_term,
            query_frequencies,
            lexicon,
            document_count,
            field_weights,
        )
        
        # appending the scored document to the final output
        ranked_documents.append(
            RankedDocument(doc_id=doc_id, score=score)
        )

    # returning documents sorted by score
    return sorted(
        ranked_documents,
        key=lambda document: (-document.score, document.doc_id),
    )


def calculate_proximity_weight(query_terms: Sequence[str],
        postings_by_term: Mapping[str, Posting]) -> float:
    """
    Calculates an ordered phrase/proximity weight for a document using the
    provided (ordered) query terms and postings data. Score is based on the
    smallest excess distance between query terms in their original order, as
    was affirmed in lecture discussion of this kind of scoring. (Exact
    consecutive matches receive 1.0; matches with some intervening terms
    receive smaller and smaller weights.)
    
    Args:
        query_terms (Sequence[str]): the query terms in order
        postings_by_term (Mapping[str, Posting]): document postings data

    Returns:
        float: the proximity weight calculated for the document
    """
    # no meaningful phrase/proximity scoring can occur for a one-word query
    if len(query_terms) < 2:
        return 0.0
    
    # retrieving sorted occurrence positions for each term
    # (repeated query terms intentionally reuse the same position list;
    #  using bisect_right later on means each match uses later occurrences)
    positions_by_term: list[list[int]] = []
    for term in query_terms:
        # getting all position data from postings
        posting = postings_by_term.get(term)
        if posting is None:
            return 0.0
        positions_by_term.append(
            [occurrence.position for occurrence in posting.occurrences]
        )
    
    minimum_excess_gap: int | None = None
    expected_distance = len(query_terms) - 1

    # trying each occurrence of the first query term as a possible phrase start
    for start_position in positions_by_term[0]:
        previous_position = start_position

        # greedily choosing the earliest valid occurrence of each next term
        # (minimizes the ending position for the current starting occurrence)
        for term_positions in positions_by_term[1:]:
            next_index = bisect_right(
                term_positions,
                previous_position,
            )
            # breaking if the next position is out of range
            if next_index >= len(term_positions):
                break
            previous_position = term_positions[next_index]
        
        else:
            # calculating the gap for scoring
            actual_distance = previous_position - start_position
            excess_gap = actual_distance - expected_distance

            # best consecutive score is 1.0
            if excess_gap == 0:
                return 1.0

            if (
                minimum_excess_gap is None
                or excess_gap < minimum_excess_gap
            ):
                minimum_excess_gap = excess_gap

    # if it never changed, there is no weighting to use
    if minimum_excess_gap is None:
        return 0.0

    return 1.0 / (1.0 + minimum_excess_gap)



def rank_documents_term_incidence_with_proximity(
    matches: DocumentMatches,
    query_terms: Sequence[str],
    lexicon: Mapping[str, tuple],
    document_count: int,
    field_weights: Mapping[DocumentField, float] = DEFAULT_FIELD_WEIGHTS,
) -> list[RankedDocument]:
    """
    Ranks documents using field-weighted term incidence and proximity scoring.
    The existing term-incidence score is multiplied by (1 + phi), where phi
    rewards ordered, closely spaced query-term occurrences.
    """
    query_terms = tuple(query_terms)
    # wrapping this existing ranking scheme
    base_rankings = rank_documents_term_incidence(
        matches, query_terms, lexicon, document_count, field_weights,
    )

    ranked_documents: list[RankedDocument] = []
    for result in base_rankings:
        # getting proximity weighting with postings data
        postings_by_term = matches[result.doc_id]
        proximity_weight = calculate_proximity_weight(
            query_terms,
            postings_by_term,
        )

        # adjusting scores with proximity weighting
        adjusted_score = result.score * (1.0 + proximity_weight)
        ranked_documents.append(
            RankedDocument(
                doc_id=result.doc_id,
                score=adjusted_score,
            )
        )

    # returning in sorted order of calculated scores
    return sorted(
        ranked_documents,
        key=lambda result: (-result.score, result.doc_id),
    )


# -------


# legacy

def _count_important_occurrences(posting: Posting) -> int:
    """
    Helper that counts occurrences appearing in at least one non-body field.
    """
    return sum(
        occurrence.fields != DocumentField.BODY
        for occurrence in posting.occurrences
    )


def _calculate_weighted_tf(tf: int, important_tf: int,
        important_term_boost: float) -> float:
    """
    Calculates term frequency with additional weight for important text.

    Args:
        tf (int): total frequency of the term in a document
        important_tf (int): frequency of the term within important text
        important_term_boost (float): multiplier for important term occurrences

    Returns:
        float: adjusted term frequency
    """
    # performing TF_weighted(t, d) = TF(t, d) + (b - 1) x important_tf(t, d)
    return tf + ((important_term_boost - 1.0) * important_tf)
    # (- 1.0 is needed because the important term frequency is already being
    #  added on top of its existing appearance within the normal terms)


def _score_document(postings_by_term: dict[str, Posting],
        query_frequencies: Counter[str], lexicon: Lexicon, document_count: int,
        important_term_boost: float) -> float:
    """
    Calculates the total weighted TF-IDF score for one document.

    Args:
        postings_by_term (dict[str, Posting]): query-term postings associated
            with the document
        query_frequencies (Counter[str]): frequency of each term in the
            original query
        lexicon (Lexicon): loaded term metadata
        document_count (int): total number of indexed documents
        important_term_boost (float): multiplier for important term occurrences

    Returns:
        float: the sum of the document's query-term TF-IDF contributions
    """
    
    score = 0.0
    for term, posting in postings_by_term.items():
        # query term frequency allows repeated terms to add weight as described
        query_tf = query_frequencies[term]
        
        # document frequency is already available
        document_frequency = lexicon[term][LEXICON_TERM_DF_INDEX]
        idf = _calculate_idf(document_count, document_frequency)
        
        important_tf = _count_important_occurrences(posting)
        weighted_tf = _calculate_weighted_tf(
            posting.tf, important_tf, important_term_boost
        )
        
        # performing Score(d, q) = ∑_t∈q(TF_weighted(t, d) x IDF(t))
        # (where the summation ∑ is represented by this for loop)
        score += query_tf * weighted_tf * idf
    
    return score


def rank_documents(matches: DocumentMatches, query_terms: list[str],
            lexicon: Lexicon, document_count: int,
            important_term_boost: float = DEFAULT_IMPORTANT_TERM_BOOST
        ) -> list[RankedDocument]:
    """
    Scores and ranks documents retrieved through Boolean AND search using the
    sum of weighted TF-IDF contributions for all query terms. Results are
    ordered by descending score, tiebroken by document ID.

    Args:
        matches (DocumentMatches): retrieved documents and their postings
        query_terms (list[str]): normalized query terms, including duplicates
        lexicon (Lexicon): loaded term metadata
        document_count (int): total number of indexed documents
        important_term_boost (float, optional): multiplier for important term
            occurrences; defaults to 2.0 right now

    Returns:
        list[RankedDocument]: documents ordered from highest to lowest score
    
    Raises:
        ValueError: if document_count or important_term_boost are invalid
    """
    # basic invariant handling
    if document_count <= 0:
        raise ValueError(
            f"Document count must be positive. (Currently {document_count}.)"
        )
    if important_term_boost < 1.0:
        raise ValueError(
            "Important term boost must be at least 1.0. "
            f"(Currently {important_term_boost}.)"
        )
    
    # empty input results in empty output
    if not matches or not query_terms:
        return []
    
    # considering frequencies of query terms as conceptualized before
    query_frequencies = Counter(query_terms)
    
    # ranking all documents within matches
    ranked_documents = [
        RankedDocument(
            doc_id = doc_id,
            score = _score_document(
                postings_by_term,
                query_frequencies,
                lexicon,
                document_count,
                important_term_boost
            )
        )
        for doc_id, postings_by_term in matches.items()
    ]
    
    # in order from highest score to lowest, since higher score = more relevant
    # (resolving ties with document ID, as specified)
    return sorted(
        ranked_documents,
        key = lambda result: (-result.score, result.doc_id)
    )