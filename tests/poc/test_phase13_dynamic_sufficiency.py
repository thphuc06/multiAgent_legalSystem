"""Unit tests for the Phase 13.3 grounded dynamic sufficiency fallback
(`document/phase13-3-grounded-dynamic-sufficiency-plan.md`). No live
Ollama/Neo4j calls -- pure functions and model validation only. Live/graph-
level E2E coverage is run separately against the live stack (plan Section 4
point 4, WP6), not as a scripted pytest here, since faking the full
`VerificationRuntime`/`EvidenceItem` contract would duplicate infrastructure
this codebase already exercises live."""

from __future__ import annotations

import pytest
from legal_poc import phase13_dynamic_sufficiency as module
from legal_poc.phase13_dynamic_sufficiency import (
    _DEFAULT_DYNAMIC_MAX_ROUNDS,
    DecisiveFactCandidate,
    PreliminaryCandidateGrade,
    classify_preliminary_grades,
    decisive_fact_to_initial_question,
    dynamic_max_rounds,
    merge_fact_answer,
)
from legal_poc.sufficiency_models import IntakeFactEvidence
from pydantic import ValidationError


def _grade(evidence_id: str, *, relevant: bool, topic: str) -> PreliminaryCandidateGrade:
    return PreliminaryCandidateGrade(
        evidence_id=evidence_id, relevant=relevant, topic_label=topic
    )


def test_dynamic_planner_uses_deepseek_primary(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("LLM_BACKEND", raising=False)
    calls: list[str] = []

    def _deepseek(**kwargs):
        calls.append(kwargs["cache_kind"])
        return {"grades": []}

    monkeypatch.setattr(module, "deepseek_cached_chat", _deepseek)
    result = module._cached_chat(
        object(),
        config=object(),
        system="system",
        user="user",
        schema={"type": "object"},
        cache_kind="preliminary_grading",
        cache_mode="bypass",
    )

    assert result == {"grades": []}
    assert calls == ["phase13_dynamic_preliminary_grading"]


def test_classify_preliminary_grades_no_relevant_is_incorrect() -> None:
    grades = [_grade("evidence_01", relevant=False, topic="no_luong")]
    assert classify_preliminary_grades(grades) == "INCORRECT"


def test_classify_preliminary_grades_empty_is_incorrect() -> None:
    assert classify_preliminary_grades([]) == "INCORRECT"


def test_classify_preliminary_grades_single_topic_is_correct() -> None:
    grades = [
        _grade("evidence_01", relevant=True, topic="no_luong"),
        _grade("evidence_02", relevant=True, topic="No_Luong"),  # case-insensitive same topic
        _grade("evidence_03", relevant=False, topic="giu_giay_to"),
    ]
    assert classify_preliminary_grades(grades) == "CORRECT"


def test_classify_preliminary_grades_multiple_topics_is_ambiguous() -> None:
    grades = [
        _grade("evidence_01", relevant=True, topic="no_luong"),
        _grade("evidence_02", relevant=True, topic="giu_giay_to"),
    ]
    assert classify_preliminary_grades(grades) == "AMBIGUOUS"


def test_decisive_fact_candidate_requires_at_least_two_allowed_values() -> None:
    with pytest.raises(ValidationError):
        DecisiveFactCandidate(
            fact_key="thoi_gian_no_luong",
            cau_hoi="Công ty đã nợ lương bao lâu?",
            vi_sao_hoi="Điều 97 quy định mức xử lý khác nhau theo thời gian nợ.",
            evidence_id="evidence_01",
            allowed_values=["duoi_1_thang"],
        )


def test_decisive_fact_candidate_accepts_closed_set() -> None:
    fact = DecisiveFactCandidate(
        fact_key="thoi_gian_no_luong",
        cau_hoi="Công ty đã nợ lương bao lâu?",
        vi_sao_hoi="Điều 97 quy định mức xử lý khác nhau theo thời gian nợ.",
        evidence_id="evidence_01",
        allowed_values=["duoi_1_thang", "tu_1_den_3_thang", "tren_3_thang"],
    )
    assert fact.allowed_values == ["duoi_1_thang", "tu_1_den_3_thang", "tren_3_thang"]


def test_decisive_fact_to_initial_question_maps_fields_exactly() -> None:
    fact = DecisiveFactCandidate(
        fact_key="thoi_gian_no_luong",
        cau_hoi="Công ty đã nợ lương bao lâu?",
        vi_sao_hoi="Điều 97 quy định mức xử lý khác nhau theo thời gian nợ.",
        evidence_id="evidence_01",
        allowed_values=["duoi_1_thang", "tren_1_thang"],
    )
    question = decisive_fact_to_initial_question(fact)
    assert question.fact_key == fact.fact_key
    assert question.cau_hoi == fact.cau_hoi
    assert question.vi_sao_hoi == fact.vi_sao_hoi
    assert question.allowed_values == fact.allowed_values
    assert question.value_labels == {}


def test_merge_fact_answer_known_value() -> None:
    fact_evidence: dict[str, IntakeFactEvidence] = {}
    facts: dict[str, object] = {}
    merge_fact_answer(
        fact_evidence=fact_evidence,
        facts=facts,
        fact_key="thoi_gian_no_luong",
        matched_value="tren_1_thang",
    )
    assert fact_evidence["thoi_gian_no_luong"].resolution == "known"
    assert fact_evidence["thoi_gian_no_luong"].value == "tren_1_thang"
    assert facts["thoi_gian_no_luong"] == "tren_1_thang"


def test_merge_fact_answer_explicit_unknown() -> None:
    fact_evidence: dict[str, IntakeFactEvidence] = {}
    facts: dict[str, object] = {}
    merge_fact_answer(
        fact_evidence=fact_evidence,
        facts=facts,
        fact_key="thoi_gian_no_luong",
        matched_value=None,
    )
    assert fact_evidence["thoi_gian_no_luong"].resolution == "explicit_unknown"
    assert fact_evidence["thoi_gian_no_luong"].value is None
    assert "thoi_gian_no_luong" not in facts


def test_dynamic_max_rounds_defaults_when_unset(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("PHASE13_DYNAMIC_MAX_ROUNDS", raising=False)
    assert dynamic_max_rounds() == _DEFAULT_DYNAMIC_MAX_ROUNDS


def test_dynamic_max_rounds_reads_valid_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PHASE13_DYNAMIC_MAX_ROUNDS", "5")
    assert dynamic_max_rounds() == 5


def test_dynamic_max_rounds_falls_back_on_invalid_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PHASE13_DYNAMIC_MAX_ROUNDS", "not_a_number")
    assert dynamic_max_rounds() == _DEFAULT_DYNAMIC_MAX_ROUNDS


def test_dynamic_max_rounds_falls_back_on_negative_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PHASE13_DYNAMIC_MAX_ROUNDS", "-1")
    assert dynamic_max_rounds() == _DEFAULT_DYNAMIC_MAX_ROUNDS
