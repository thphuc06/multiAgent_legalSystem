from __future__ import annotations

import inspect

import pytest
from legal_poc.errors import RetrievalAgentError
from legal_poc.phase15_round18 import (
    Phase15Round18RetrievalRuntime,
    Phase15Round18SpecialistRuntime,
    Round18OnDemandRetrievalTools,
    _profile_hash,
    article_representatives,
    build_phase15_specialist_runtime,
    load_phase15_round18_profile,
    positive_title_bm25_nominee,
    swap_top1,
    triple_consensus_allowed,
    unique_tail,
    validate_phase15_round18_profile,
    validate_retrieval_profile,
)
from legal_poc.specialist_models import SpecialistInput


def _rehash(profile):
    return profile.model_copy(update={"profile_id": _profile_hash(profile)})


def _candidates():
    return [
        {
            "version_id": "v1",
            "dieu_id": "d1",
            "dense_score": 0.90,
            "lexical_score": 0.0,
        },
        {
            "version_id": "v2",
            "dieu_id": "d1",
            "dense_score": 0.89,
            "lexical_score": 0.0,
        },
        {
            "version_id": "v3",
            "dieu_id": "d2",
            "dense_score": 0.88,
            "lexical_score": 0.0,
        },
        {
            "version_id": "v4",
            "dieu_id": "d3",
            "dense_score": 0.87,
            "lexical_score": 0.0,
        },
        {
            "version_id": "v5",
            "dieu_id": "d4",
            "dense_score": 0.86,
            "lexical_score": 0.0,
        },
        {
            "version_id": "v6",
            "dieu_id": "d5",
            "dense_score": 0.85,
            "lexical_score": 0.0,
        },
        {
            "version_id": "v7",
            "dieu_id": "d6",
            "dense_score": 0.84,
            "lexical_score": 0.0,
        },
    ]


def test_profile_is_self_hashed_on_demand_and_non_sealed() -> None:
    profile = load_phase15_round18_profile()
    hashes = validate_phase15_round18_profile(profile)
    assert profile.profile_id == _profile_hash(profile)
    assert profile.status == "NON_SEALED_EXPERIMENTAL"
    assert profile.default_profile == "baseline_r2"
    assert profile.representation_mode == "on_demand"
    assert profile.cache_mode == "bypass"
    assert profile.persistence == "in_memory_only"
    assert len(hashes) == 11
    assert "DEFAULT_RETRIEVER_PROMOTION" in profile.prohibited_claims


def test_artifact_drift_fails_closed() -> None:
    profile = load_phase15_round18_profile()
    artifacts = dict(profile.artifacts)
    artifacts["vectors"] = artifacts["vectors"].model_copy(update={"sha256": "0" * 64})
    tampered = _rehash(profile.model_copy(update={"artifacts": artifacts}))
    with pytest.raises(RetrievalAgentError, match="artifact drift: vectors"):
        validate_phase15_round18_profile(tampered)


def test_feature_flag_defaults_to_baseline_and_rejects_unknown() -> None:
    signature = inspect.signature(build_phase15_specialist_runtime)
    assert signature.parameters["retrieval_profile"].default == "baseline_r2"
    assert validate_retrieval_profile("baseline_r2") == "baseline_r2"
    assert validate_retrieval_profile("round18_experimental") == (
        "round18_experimental"
    )
    with pytest.raises(RetrievalAgentError, match="Unsupported"):
        validate_retrieval_profile("latest")


def test_unique_dieu_representatives_match_frozen_rule() -> None:
    assert article_representatives(_candidates()) == [
        "v1",
        "v3",
        "v4",
        "v5",
        "v6",
        "v7",
    ]


def test_unique_tail_preserves_selected_and_removes_duplicate_dieu() -> None:
    candidates = _candidates()
    by_id = {row["version_id"]: row for row in candidates}
    dense_unique = article_representatives(candidates)
    result = unique_tail("v3", ["v4", "v1", "v3"], dense_unique, by_id)
    assert result == ["v3", "v4", "v1", "v5", "v6", "v7"]
    assert len({by_id[key]["dieu_id"] for key in result}) == len(result)


def test_positive_title_bm25_requires_a_positive_nominee() -> None:
    ids = ["d1", "d2", "d3", "d4"]
    titles = {
        "d1": "quy định chung",
        "d2": "thời gian thử việc",
        "d3": "hợp đồng lao động",
        "d4": "tiền lương làm thêm giờ",
    }
    nominee, scores = positive_title_bm25_nominee("thời gian thử việc", ids, titles)
    assert nominee == "d2"
    assert scores["d2"] > 0
    none, zero_scores = positive_title_bm25_nominee("zzzz", ids, titles)
    assert none is None
    assert max(zero_scores.values()) <= 0


def test_missing_titles_cannot_nominate() -> None:
    nominee, scores = positive_title_bm25_nominee(
        "thời gian thử việc", ["d1", "d2"], {}
    )
    assert nominee is None
    assert scores == {"d1": 0.0, "d2": 0.0}


def test_triple_consensus_requires_all_fields_and_no_authority_guard() -> None:
    guarded = [
        "identity",
        "verified_dense",
        "verified_global",
        "hierarchy_dense",
        "hierarchy_global",
    ]
    assert triple_consensus_allowed(
        selection_reason="dense_fallback",
        body_nominee="d2",
        title_colbert_nominee="d2",
        title_bm25_nominee="d2",
        authority_evidence_reasons=guarded,
    )
    assert not triple_consensus_allowed(
        selection_reason="identity",
        body_nominee="d2",
        title_colbert_nominee="d2",
        title_bm25_nominee="d2",
        authority_evidence_reasons=guarded,
    )
    assert not triple_consensus_allowed(
        selection_reason="dense_fallback",
        body_nominee="d2",
        title_colbert_nominee="d1",
        title_bm25_nominee="d2",
        authority_evidence_reasons=guarded,
    )


def test_swap_is_top_five_preserving_and_deterministic() -> None:
    candidates = _candidates()
    by_id = {row["version_id"]: row for row in candidates}
    baseline = ["v1", "v3", "v4", "v5", "v6", "v7"]
    swapped = swap_top1(baseline, "d4", by_id, allow=True)
    assert swapped[:5] == ["v5", "v3", "v4", "v1", "v6"]
    assert {by_id[key]["dieu_id"] for key in swapped[:5]} == {
        by_id[key]["dieu_id"] for key in baseline[:5]
    }
    assert swap_top1(baseline, "d6", by_id, allow=True) == baseline
    assert swap_top1(baseline, "d4", by_id, allow=False) == baseline


def test_expansion_delegates_to_unchanged_graph() -> None:
    sentinel = object()

    class Graph:
        def expand(self, hits, *, as_of_date):
            assert hits == []
            assert as_of_date == "2026-08-08"
            return sentinel

    tools = Round18OnDemandRetrievalTools.__new__(Round18OnDemandRetrievalTools)
    tools._runtime = type("Runtime", (), {"graph": Graph()})()
    assert tools.expand([], as_of_date="2026-08-08") is sentinel


def test_experimental_runtime_and_specialist_reject_cache_modes() -> None:
    for mode in ("read_write", "replay"):
        with pytest.raises(RetrievalAgentError, match="requires cache_mode=bypass"):
            Phase15Round18RetrievalRuntime._require_bypass(mode)  # type: ignore[arg-type]

    runtime = Phase15Round18SpecialistRuntime.__new__(Phase15Round18SpecialistRuntime)
    request = SpecialistInput(
        request_id="round18-test",
        question="Câu hỏi thử nghiệm",
        domain="lao_dong",
        as_of_date=None,
        facts={},
        specialist_contract_hash="a" * 64,
    )
    with pytest.raises(RetrievalAgentError, match="requires cache_mode=bypass"):
        runtime.invoke(request, cache_mode="read_write")
