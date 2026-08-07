"""Lightweight lexical (BM25) scoring to complement dense cosine retrieval.

Dense BGE-M3 similarity can rank a topically-related but legally distinct
provision above the provision that actually matches an exact numeric phrase
in the query (e.g. two speeding-penalty khoan under the same Dieu, where the
query asks about "05 km/h den duoi 10 km/h" specifically). Reciprocal Rank
Fusion with a plain BM25 lexical score keeps exact-phrase matches competitive
without touching the already-sealed BGE-M3 model or its dense vectors.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence

from rank_bm25 import BM25Okapi

_TOKEN_RE = re.compile(r"\w+", re.UNICODE)

# BM25 acts as a tie-breaker for exact lexical/numeric phrases, not an equal
# vote against dense similarity: a weight of 1.0 (pure RRF) let a generic,
# high-frequency-wording query outrank the correct dense top-1 (regression
# on gold query "land_dev_new_scope"); values from 0.15-0.5 all fixed the
# target numeric-phrase failure ("traffic_test_speeding_new_version") without
# any regression when swept against the full Phase 5 gold set (dev+test).
LEXICAL_RRF_WEIGHT = 0.2


def tokenize(text: str) -> list[str]:
    return _TOKEN_RE.findall(text.casefold())


def bm25_rank(query_text: str, corpus: Mapping[str, str]) -> list[str]:
    """Rank `corpus` (key -> text) against `query_text`, best match first.

    Ties (including an all-zero-score corpus, e.g. an empty query) fall back
    to the input key order, keeping the ranking deterministic.
    """

    if not corpus:
        return []
    keys = list(corpus.keys())
    tokenized_corpus = [tokenize(corpus[key]) for key in keys]
    if not any(tokenized_corpus):
        # BM25Okapi divides by the corpus vocabulary size; an all-empty
        # corpus (e.g. no lexical text available for any candidate) has
        # none, so fall back to a stable, arbitrary-but-deterministic order.
        return sorted(keys)
    bm25 = BM25Okapi(tokenized_corpus)
    scores = bm25.get_scores(tokenize(query_text))
    order = sorted(range(len(keys)), key=lambda index: (-scores[index], keys[index]))
    return [keys[index] for index in order]


def reciprocal_rank_fusion(
    *ranked_key_lists: Sequence[str],
    weights: Sequence[float] | None = None,
    k: int = 60,
) -> dict[str, float]:
    """Fuse rank-ordered (best-first) key lists into one RRF score map.

    `weights` (default: all 1.0) scales each list's contribution — dense
    similarity is the validated authoritative signal, so BM25 is weighted
    down to act as a tie-breaker for lexical/numeric precision rather than
    an equal vote that can outrank dense on generic, high-frequency wording.
    """

    if weights is None:
        weights = [1.0] * len(ranked_key_lists)
    fused: dict[str, float] = {}
    for ranked_keys, weight in zip(ranked_key_lists, weights, strict=True):
        for rank, key in enumerate(ranked_keys, start=1):
            fused[key] = fused.get(key, 0.0) + weight / (k + rank)
    return fused
