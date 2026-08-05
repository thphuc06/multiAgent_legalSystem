from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

import pytest
from legal_poc.benefit_calculator import BenefitCalculatorResult
from legal_poc.io_utils import canonical_json_hash
from legal_poc.phase7_models import (
    EvidenceCitation,
    EvidenceCoverage,
    EvidenceExtract,
    EvidenceItem,
    EvidencePacket,
)
from legal_poc.retrieval_agent_models import (
    RetrievalAgentInput,
    RetrievalAgentOutput,
    RetrievalAgentUsage,
)
from legal_poc.specialist_engine import run_specialist
from legal_poc.specialist_models import (
    ConcludeDecision,
    DomainChecklistConfig,
    FactBranchEntry,
    NumericFormulaRoute,
    OpenQuestion,
    RelevanceGrade,
    SpecialistBudgets,
    SpecialistInput,
)
from legal_poc.verification_models import ItemVerification, VerificationResult
from pydantic import ValidationError

FAKE_HASH = "a" * 64
CONTRACT_HASH = "b" * 64


def _text_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _make_item(
    *,
    evidence_id: str = "evidence_01",
    owner_id: str = "khoan:dieu:139264:main:1:1",
    dieu_id: str = "dieu:139264:main:1",
    source_doc_name: str = "139264",
    text: str = "Nội dung điều luật thử nghiệm về quan hệ lao động.",
) -> EvidenceItem:
    body_text = text
    text_hash = _text_hash(body_text)
    citation = EvidenceCitation(
        citation_id="citation_01",
        source_doc_name=source_doc_name,
        dieu_id=dieu_id,
        khoan_id=owner_id,
        diem_ids=[],
        version_id=f"phien_ban:{owner_id}:139264:v1",
        temporal_status="unverified",
        hieu_luc_tu=None,
        hieu_luc_den=None,
    )
    provenance_payload = {
        "owner_id": owner_id,
        "citation": citation.model_dump(mode="json"),
        "text_sha256": text_hash,
        "graph_paths": [],
        "graph_edges": [],
    }
    return EvidenceItem(
        evidence_id=evidence_id,
        rank=1,
        score=0.9,
        owner_id=owner_id,
        citation=citation,
        text=body_text,
        text_sha256=text_hash,
        extracts=[
            EvidenceExtract(
                extract_id=f"extract_{evidence_id[-2:]}_01",
                text=body_text,
                text_sha256=text_hash,
            )
        ],
        subprovisions=[],
        graph_paths=[],
        graph_edges=[],
        provenance_sha256=canonical_json_hash(provenance_payload),
    )


def _make_ready_output(
    items: list[EvidenceItem], *, request_id: str = "r1"
) -> RetrievalAgentOutput:
    request = RetrievalAgentInput(
        request_id=request_id,
        question="Câu hỏi thử nghiệm?",
        domain="lao_dong",
        as_of_date=None,
        retrieval_contract_hash=FAKE_HASH,
    )
    usage = RetrievalAgentUsage(
        attempts=1, rewrites=0, retrieval_calls=1, expansion_calls=1, model_decisions=0
    )
    coverage = EvidenceCoverage(
        retrieval_hit_count=len(items),
        evidence_item_count=len(items),
        graph_path_count=0,
        graph_edge_count=0,
        total_evidence_chars=sum(len(item.text) for item in items),
        temporal_ambiguities=[],
        expansion_overflow=False,
        prompt_overflow=False,
    )
    packet = EvidencePacket(
        schema_version="1.0",
        packet_id=FAKE_HASH,
        query_id=request_id,
        question=request.question,
        domain=request.domain,
        as_of_date=None,
        status="READY",
        abstention_reasons=[],
        items=items,
        coverage=coverage,
        phase3_hash=FAKE_HASH,
        phase6_input_manifest_hash=FAKE_HASH,
        phase6_local_manifest_hash=FAKE_HASH,
    )
    return RetrievalAgentOutput(
        schema_version="1.0",
        run_id=FAKE_HASH,
        result_sha256=FAKE_HASH,
        runtime_contract_hash=FAKE_HASH,
        request=request,
        status="EVIDENCE_READY",
        packet=packet,
        selected_candidate_ids=["candidate_01_01"],
        selected_owner_ids=[items[0].owner_id],
        abstention_reasons=[],
        attempts=[],
        usage=usage,
        budget_compliant=True,
        packet_commit_ms=1.0,
        total_latency_ms=1.0,
    )


def _verified_result(status: str = "VERIFIED") -> VerificationResult:
    item_results = (
        [
            ItemVerification(
                evidence_id="evidence_01",
                owner_exists=True,
                dieu_exists=True,
                khoan_exists=True,
                diem_exists_all=None,
                version_exists=True,
                temporal_status_matches=True,
                temporal_window_current=True,
                text_hash_matches=True,
                extract_hashes_match=True,
                extracts_are_substrings=True,
                provenance_hash_matches=True,
                graph_edges_currently_resolve=True,
                defect_reasons=[],
            )
        ]
        if status == "VERIFIED"
        else []
    )
    envelope_defects = ["ENVELOPE_INCONSISTENT"] if status == "REJECTED" else []
    return VerificationResult(
        schema_version="1.0",
        request_id="r1",
        run_id=FAKE_HASH,
        result_sha256=FAKE_HASH,
        verification_contract_hash=FAKE_HASH,
        source_run_id=FAKE_HASH,
        source_result_sha256=FAKE_HASH,
        status=status,  # type: ignore[arg-type]
        item_results=item_results,
        envelope_defect_reasons=envelope_defects,
        model_calls=0,
        check_latency_ms=1.0,
    )


def _config(**overrides: Any) -> DomainChecklistConfig:
    base = {
        "domain": "lao_dong",
        "root_doc_name": "139264",
        "c3_applicable": True,
        "numeric_intent_patterns": [r"\bbao\s+nhiêu\s+tiền\b"],
        "lac_de_rewrite_suffix": "theo Bộ luật Lao động",
        "thieu_luat_exhausted_assumption_text": "Chưa xác định đầy đủ văn bản hướng dẫn.",
        "lac_de_exhausted_assumption_text": "Bằng chứng có thể chưa khớp câu hỏi.",
        "relevance_threshold": 0.5,
        "confidence_base": 0.9,
        "confidence_penalty_thieu_luat_exhausted": 0.2,
        "confidence_penalty_guidance_only": 0.1,
        "confidence_penalty_assumption_instead_of_fact": 0.2,
        "confidence_cap_lac_de_exhausted": 0.3,
        "confidence_floor": 0.05,
    }
    base.update(overrides)
    return DomainChecklistConfig(**base)


def _budgets(**overrides: Any) -> SpecialistBudgets:
    base = {
        "max_reretrieve": 2,
        "max_relevance_grading_calls": 3,
        "max_conclude_calls": 2,
        "max_model_calls": 5,
    }
    base.update(overrides)
    return SpecialistBudgets(**base)


class ScriptedTools:
    def __init__(self, script: list[tuple[RetrievalAgentOutput, VerificationResult]]) -> None:
        self._script = script
        self._index = 0
        self.calls = 0

    def retrieve_and_verify(self, query: str, *, domain: str, as_of_date: str | None):
        self.calls += 1
        pair = self._script[min(self._index, len(self._script) - 1)]
        self._index += 1
        return pair

    def describe_document(self, doc_name: str) -> str | None:
        return f"Mô tả văn bản {doc_name}"


class ScriptedRelevancePlanner:
    def __init__(self, script: list[list[RelevanceGrade] | None]) -> None:
        self._script = script
        self._index = 0
        self.calls = 0

    def grade_relevance(self, question: str, items):
        self.calls += 1
        value = self._script[min(self._index, len(self._script) - 1)]
        self._index += 1
        return value


class ScriptedBenefitCalculator:
    """Same replay-list-with-call-counter shape as the other Scripted*
    fakes -- used to exercise `specialist_engine.py`'s new, optional
    `benefit_calculator` wiring without needing the real
    `data/labor_formulas.json` or `simpleeval`."""

    def __init__(self, script: list[BenefitCalculatorResult]) -> None:
        self._script = script
        self._index = 0
        self.calls = 0
        self.seen_facts: list[dict[str, Any]] = []
        self.seen_formula_ids: list[str] = []

    def __call__(self, formula_id: str, facts: dict[str, Any]) -> BenefitCalculatorResult:
        self.calls += 1
        self.seen_facts.append(facts)
        self.seen_formula_ids.append(formula_id)
        value = self._script[min(self._index, len(self._script) - 1)]
        self._index += 1
        return value


class ScriptedConcludePlanner:
    def __init__(self, script: list[ConcludeDecision | None]) -> None:
        self._script = script
        self._index = 0
        self.calls = 0
        self.fact_branches_seen: list[FactBranchEntry | None] = []

    def apply_conclude(self, question: str, items, *, fact_branch=None):
        self.calls += 1
        self.fact_branches_seen.append(fact_branch)
        value = self._script[min(self._index, len(self._script) - 1)]
        self._index += 1
        return value


def _input(
    question: str = "Câu hỏi thử nghiệm?",
    *,
    facts: dict[str, Any] | None = None,
) -> SpecialistInput:
    return SpecialistInput(
        request_id="r1",
        question=question,
        domain="lao_dong",
        as_of_date=None,
        facts=facts or {},
        specialist_contract_hash=CONTRACT_HASH,
    )


def _branch_entry(**overrides: Any) -> FactBranchEntry:
    base = {
        "branch_id": "test_branch",
        "owner_ids": ["khoan:dieu:139264:main:1:1"],
        "fact_key": "loai_hop_dong",
        "fact_values": ["gia_han", "khong_gia_han"],
        "cau_hoi": "Hợp đồng của bạn có gia hạn không?",
        "vi_sao_hoi": "Vì luật phân biệt theo loại hợp đồng.",
        "provenance": "unit test fixture, not a real corpus citation",
    }
    base.update(overrides)
    return FactBranchEntry(**base)


def _run(
    *,
    tools: ScriptedTools,
    relevance: ScriptedRelevancePlanner,
    conclude: ScriptedConcludePlanner,
    config: DomainChecklistConfig | None = None,
    budgets: SpecialistBudgets | None = None,
    question: str = "Câu hỏi thử nghiệm?",
    facts: dict[str, Any] | None = None,
    fact_catalog: list[FactBranchEntry] = (),
    specialist_name: str = "specialist_lao_dong",
    benefit_calculator=None,
):
    return run_specialist(
        _input(question, facts=facts),
        tools=tools,
        relevance_planner=relevance,
        conclude_planner=conclude,
        checklist_config=config or _config(),
        budgets=budgets or _budgets(),
        specialist_contract_hash=CONTRACT_HASH,
        specialist_name=specialist_name,
        fact_catalog=fact_catalog,
        benefit_calculator=benefit_calculator,
    )


# ---------------------------------------------------------------------------
# Numeric boundary (C-5) — pure gate, no tool/model call
# ---------------------------------------------------------------------------


def test_numeric_gate_abstains_before_any_call() -> None:
    tools = ScriptedTools([])
    relevance = ScriptedRelevancePlanner([])
    conclude = ScriptedConcludePlanner([])
    out = _run(
        tools=tools,
        relevance=relevance,
        conclude=conclude,
        question="Trợ cấp thôi việc bao nhiêu tiền?",
    )
    assert out.status == "ABSTAIN"
    assert out.abstention_reason == "NUMERIC_ANSWER_REQUIRED"
    assert tools.calls == 0
    assert relevance.calls == 0


# ---------------------------------------------------------------------------
# benefit_calculator wiring -- all opt-in via checklist_config.numeric_formula_routes
# + a benefit_calculator callable; every existing test above (all of which
# use the default _config()/no benefit_calculator) proves the byte-identical
# NUMERIC_ANSWER_REQUIRED path is untouched.
# ---------------------------------------------------------------------------


def test_numeric_intent_with_review_pending_calculator_abstains_after_retrieval() -> None:
    # Mirrors today's *real* data/labor_formulas.json state -- proves that
    # wiring the real calculator in still cannot produce a spendable number,
    # but only after genuinely trying retrieval/CONCLUDE first (unlike the
    # pre-retrieval immediate abstain when no calculator is configured).
    item = _make_item()
    tools = ScriptedTools([(_make_ready_output([item]), _verified_result())])
    relevance = ScriptedRelevancePlanner(
        [[RelevanceGrade(evidence_id="evidence_01", relevant=True)]]
    )
    conclude = ScriptedConcludePlanner([_du_decision()])
    calculator = ScriptedBenefitCalculator(
        [
            BenefitCalculatorResult(
                status="REVIEW_PENDING",
                formula_id="tro_cap_thoi_viec",
                dien_giai="chưa qua review",
                can_cu=["Điều 46 Luật 45/2019/QH14"],
            )
        ]
    )
    out = _run(
        tools=tools,
        relevance=relevance,
        conclude=conclude,
        config=_config(
            numeric_formula_routes=[
                NumericFormulaRoute(
                    patterns=[r"\bbao\s+nhiêu\s+tiền\b"], formula_id="tro_cap_thoi_viec"
                )
            ]
        ),
        benefit_calculator=calculator,
        question="Trợ cấp thôi việc bao nhiêu tiền?",
        facts={"luong_binh_quan_6_thang": 10_000_000, "so_nam_lam_viec_tro_cap": 3},
    )
    assert tools.calls == 1  # real retrieval was attempted, unlike the bare gate
    assert calculator.calls == 1
    assert out.status == "ABSTAIN"
    assert out.abstention_reason == "CALCULATOR_UNREVIEWED"
    assert out.issue is None


def test_numeric_intent_with_ok_calculator_produces_amounts() -> None:
    item = _make_item()
    tools = ScriptedTools([(_make_ready_output([item]), _verified_result())])
    relevance = ScriptedRelevancePlanner(
        [[RelevanceGrade(evidence_id="evidence_01", relevant=True)]]
    )
    conclude = ScriptedConcludePlanner([_du_decision()])
    calculator = ScriptedBenefitCalculator(
        [
            BenefitCalculatorResult(
                status="OK",
                formula_id="tro_cap_thoi_viec",
                ket_qua=15_000_000.0,
                dien_giai="0.5 * 10000000 * 3 = 15000000",
                can_cu=["Điều 46 Luật 45/2019/QH14"],
            )
        ]
    )
    facts = {"luong_binh_quan_6_thang": 10_000_000, "so_nam_lam_viec_tro_cap": 3}
    out = _run(
        tools=tools,
        relevance=relevance,
        conclude=conclude,
        config=_config(
            numeric_formula_routes=[
                NumericFormulaRoute(
                    patterns=[r"\bbao\s+nhiêu\s+tiền\b"], formula_id="tro_cap_thoi_viec"
                )
            ]
        ),
        benefit_calculator=calculator,
        question="Trợ cấp thôi việc bao nhiêu tiền?",
        facts=facts,
    )
    assert out.status == "ANSWERED"
    assert out.issue is not None
    assert out.issue.amounts == {
        "tool": "benefit_calculator",
        "formula_id": "tro_cap_thoi_viec",
        "inputs": facts,
        "ket_qua": 15_000_000.0,
    }
    # citations/owner_ids still come from the real (scripted) retrieved
    # evidence, not from the calculator -- the calculator only adds a number.
    assert out.issue.owner_ids == [item.owner_id]
    assert calculator.seen_facts == [facts]


def test_numeric_intent_with_thieu_fact_calculator_aborts() -> None:
    item = _make_item()
    tools = ScriptedTools([(_make_ready_output([item]), _verified_result())])
    relevance = ScriptedRelevancePlanner(
        [[RelevanceGrade(evidence_id="evidence_01", relevant=True)]]
    )
    conclude = ScriptedConcludePlanner([_du_decision()])
    calculator = ScriptedBenefitCalculator(
        [
            BenefitCalculatorResult(
                status="THIEU_FACT",
                formula_id="tro_cap_thoi_viec",
                missing_facts=["so_nam_lam_viec_tro_cap"],
                dien_giai="thiếu fact",
            )
        ]
    )
    out = _run(
        tools=tools,
        relevance=relevance,
        conclude=conclude,
        config=_config(
            numeric_formula_routes=[
                NumericFormulaRoute(
                    patterns=[r"\bbao\s+nhiêu\s+tiền\b"], formula_id="tro_cap_thoi_viec"
                )
            ]
        ),
        benefit_calculator=calculator,
        question="Trợ cấp thôi việc bao nhiêu tiền?",
        facts={"luong_binh_quan_6_thang": 10_000_000},
    )
    assert out.status == "ABSTAIN"
    assert out.abstention_reason == "CALCULATOR_THIEU_FACT"


def test_numeric_intent_with_unknown_formula_calculator_aborts() -> None:
    item = _make_item()
    tools = ScriptedTools([(_make_ready_output([item]), _verified_result())])
    relevance = ScriptedRelevancePlanner(
        [[RelevanceGrade(evidence_id="evidence_01", relevant=True)]]
    )
    conclude = ScriptedConcludePlanner([_du_decision()])
    calculator = ScriptedBenefitCalculator(
        [
            BenefitCalculatorResult(
                status="UNKNOWN_FORMULA",
                formula_id="does_not_exist",
                dien_giai="not found",
            )
        ]
    )
    out = _run(
        tools=tools,
        relevance=relevance,
        conclude=conclude,
        config=_config(
            numeric_formula_routes=[
                NumericFormulaRoute(
                    patterns=[r"\bbao\s+nhiêu\s+tiền\b"], formula_id="does_not_exist"
                )
            ]
        ),
        benefit_calculator=calculator,
        question="Trợ cấp thôi việc bao nhiêu tiền?",
    )
    assert out.status == "ABSTAIN"
    assert out.abstention_reason == "CALCULATOR_UNREVIEWED"


_NUMERIC_CUE = r"(mức|bao\s+nhiêu|công\s+thức|cách\s+tính)"
_TWO_ROUTES = [
    NumericFormulaRoute(
        patterns=[rf"\b{_NUMERIC_CUE}.{{0,40}}trợ\s+cấp\s+thôi\s+việc\b"],
        formula_id="tro_cap_thoi_viec",
    ),
    NumericFormulaRoute(
        patterns=[rf"\b{_NUMERIC_CUE}.{{0,40}}trợ\s+cấp\s+mất\s+việc\s+làm\b"],
        formula_id="tro_cap_mat_viec_lam",
    ),
]


def test_numeric_route_picks_matching_formula_not_any_configured_one() -> None:
    # Two routes configured (severance-quit and severance-layoff); a
    # question naming only one of them must call the calculator with THAT
    # route's formula_id, proving routing selects by pattern match, not by
    # "whichever formula happens to be configured".
    item = _make_item()
    tools = ScriptedTools([(_make_ready_output([item]), _verified_result())])
    relevance = ScriptedRelevancePlanner(
        [[RelevanceGrade(evidence_id="evidence_01", relevant=True)]]
    )
    conclude = ScriptedConcludePlanner([_du_decision()])
    calculator = ScriptedBenefitCalculator(
        [
            BenefitCalculatorResult(
                status="REVIEW_PENDING",
                formula_id="tro_cap_thoi_viec",
                dien_giai="chưa qua review",
            )
        ]
    )
    out = _run(
        tools=tools,
        relevance=relevance,
        conclude=conclude,
        config=_config(numeric_formula_routes=_TWO_ROUTES),
        benefit_calculator=calculator,
        question="Mức trợ cấp thôi việc là bao nhiêu?",
    )
    assert calculator.calls == 1
    # The engine itself must have called the calculator with the route
    # that actually matched, not the other configured route.
    assert calculator.seen_formula_ids == ["tro_cap_thoi_viec"]
    assert out.abstention_reason == "CALCULATOR_UNREVIEWED"


def test_numeric_question_matching_both_routes_is_ambiguous_and_abstains_early() -> None:
    # A contrived question naming both benefits at once matches two routes
    # -- ambiguous, so it must fail closed to the pre-retrieval abstain,
    # exactly like an unrouted numeric question, rather than guessing.
    tools = ScriptedTools([])
    relevance = ScriptedRelevancePlanner([])
    conclude = ScriptedConcludePlanner([])
    calculator = ScriptedBenefitCalculator([])
    out = _run(
        tools=tools,
        relevance=relevance,
        conclude=conclude,
        config=_config(numeric_formula_routes=_TWO_ROUTES),
        benefit_calculator=calculator,
        question="Cách tính trợ cấp thôi việc và trợ cấp mất việc làm là gì?",
    )
    assert out.status == "ABSTAIN"
    assert out.abstention_reason == "NUMERIC_ANSWER_REQUIRED"
    assert tools.calls == 0
    assert calculator.calls == 0


def test_answered_issue_without_calculator_has_no_amounts() -> None:
    # Regression: a plain (non-numeric-intent) DU answer must still get
    # amounts=None -- the new field must not leak a stray value in.
    item = _make_item()
    tools = ScriptedTools([(_make_ready_output([item]), _verified_result())])
    relevance = ScriptedRelevancePlanner(
        [[RelevanceGrade(evidence_id="evidence_01", relevant=True)]]
    )
    conclude = ScriptedConcludePlanner([_du_decision()])
    out = _run(tools=tools, relevance=relevance, conclude=conclude)
    assert out.status == "ANSWERED"
    assert out.issue is not None
    assert out.issue.amounts is None


# ---------------------------------------------------------------------------
# Upstream evidence not VERIFIED
# ---------------------------------------------------------------------------


def test_evidence_rejected_passthrough() -> None:
    item = _make_item()
    tools = ScriptedTools([(_make_ready_output([item]), _verified_result("REJECTED"))])
    out = _run(
        tools=tools,
        relevance=ScriptedRelevancePlanner([]),
        conclude=ScriptedConcludePlanner([]),
    )
    assert out.status == "ABSTAIN"
    assert out.abstention_reason == "EVIDENCE_REJECTED"


def test_evidence_abstain_passthrough() -> None:
    item = _make_item()
    tools = ScriptedTools(
        [(_make_ready_output([item]), _verified_result("PASSTHROUGH_ABSTAIN"))]
    )
    out = _run(
        tools=tools,
        relevance=ScriptedRelevancePlanner([]),
        conclude=ScriptedConcludePlanner([]),
    )
    assert out.status == "ABSTAIN"
    assert out.abstention_reason == "EVIDENCE_ABSTAIN"


# ---------------------------------------------------------------------------
# Clean DU
# ---------------------------------------------------------------------------


def test_clean_du_answers() -> None:
    item = _make_item()
    tools = ScriptedTools([(_make_ready_output([item]), _verified_result())])
    relevance = ScriptedRelevancePlanner(
        [[RelevanceGrade(evidence_id="evidence_01", relevant=True)]]
    )
    conclude = ScriptedConcludePlanner(
        [
            ConcludeDecision(
                citations=["evidence_01"],
                application="Áp dụng Điều 1.",
                conclusion="Kết luận theo Điều 1.",
                assumptions=[],
            )
        ]
    )
    out = _run(tools=tools, relevance=relevance, conclude=conclude)
    assert out.status == "ANSWERED"
    assert out.verdict_trace == ["DU"]
    assert out.issue is not None
    assert out.issue.owner_ids == [item.owner_id]
    assert out.issue.confidence == 0.9


# ---------------------------------------------------------------------------
# LAC_DE -> rewrite -> DU
# ---------------------------------------------------------------------------


def test_lac_de_then_rewrite_resolves_to_du() -> None:
    item = _make_item()
    tools = ScriptedTools(
        [
            (_make_ready_output([item]), _verified_result()),
            (_make_ready_output([item]), _verified_result()),
        ]
    )
    relevance = ScriptedRelevancePlanner(
        [
            [RelevanceGrade(evidence_id="evidence_01", relevant=False)],
            [RelevanceGrade(evidence_id="evidence_01", relevant=True)],
        ]
    )
    conclude = ScriptedConcludePlanner(
        [
            ConcludeDecision(
                citations=["evidence_01"],
                application="Áp dụng Điều 1.",
                conclusion="Kết luận theo Điều 1.",
                assumptions=[],
            )
        ]
    )
    out = _run(tools=tools, relevance=relevance, conclude=conclude)
    assert out.verdict_trace == ["LAC_DE", "DU"]
    assert out.status == "ANSWERED"
    assert out.issue is not None
    assert out.issue.confidence == 0.9
    assert tools.calls == 2


# ---------------------------------------------------------------------------
# LAC_DE exhausted -> degraded answer, not abstain
# ---------------------------------------------------------------------------


def test_lac_de_exhausted_produces_capped_confidence_answer() -> None:
    item = _make_item()
    tools = ScriptedTools([(_make_ready_output([item]), _verified_result())])
    relevance = ScriptedRelevancePlanner(
        [[RelevanceGrade(evidence_id="evidence_01", relevant=False)]]
    )
    conclude = ScriptedConcludePlanner(
        [
            ConcludeDecision(
                citations=["evidence_01"],
                application="Không chắc chắn evidence phù hợp.",
                conclusion="Không tìm được căn cứ phù hợp trực tiếp.",
                assumptions=[],
            )
        ]
    )
    out = _run(tools=tools, relevance=relevance, conclude=conclude)
    # The bounded rewrite can only append its fixed suffix once; on the
    # second attempt the suffix is already present so no further rewrite is
    # possible, and the verdict exhausts at attempt 2 (not attempt 3) even
    # though max_reretrieve=2 would otherwise allow one more attempt. This
    # matches the real, live-confirmed behavior in dev_lac_de_exhausted_overwork.
    assert out.status == "ANSWERED"
    assert out.verdict_trace == ["LAC_DE", "LAC_DE"]
    assert out.issue is not None
    assert out.issue.confidence <= 0.3
    assert any(
        "chưa khớp câu hỏi" in assumption for assumption in out.issue.assumptions
    )


# ---------------------------------------------------------------------------
# THIEU_LUAT -> rewrite -> DU (guidance-chain gate)
# ---------------------------------------------------------------------------


def _item_with_guidance_gap(*, resolved: bool) -> tuple[EvidenceItem, EvidenceItem]:
    primary = _make_item(evidence_id="evidence_01")
    edge = {
        "id": "relation:huong_dan:test",
        "type": "HUONG_DAN",
        "from_id": "dieu:999999:main:1",
        "to_id": primary.citation.dieu_id,
        "properties": {"pham_vi": "dieu"},
    }
    primary = primary.model_copy(update={"graph_edges": [edge], "graph_paths": [edge]})
    if resolved:
        support = _make_item(
            evidence_id="evidence_02",
            owner_id="dieu:999999:main:1",
            dieu_id="dieu:999999:main:1",
        )
        return primary, support
    return primary, primary


def test_thieu_luat_then_rewrite_resolves_to_du() -> None:
    primary_missing, _ = _item_with_guidance_gap(resolved=False)
    primary_resolved, support = _item_with_guidance_gap(resolved=True)
    tools = ScriptedTools(
        [
            (_make_ready_output([primary_missing]), _verified_result()),
            (_make_ready_output([primary_resolved, support]), _verified_result()),
        ]
    )
    relevance = ScriptedRelevancePlanner(
        [
            [RelevanceGrade(evidence_id="evidence_01", relevant=True)],
            [
                RelevanceGrade(evidence_id="evidence_01", relevant=True),
                RelevanceGrade(evidence_id="evidence_02", relevant=True),
            ],
        ]
    )
    conclude = ScriptedConcludePlanner(
        [
            ConcludeDecision(
                citations=["evidence_01", "evidence_02"],
                application="Áp dụng Điều 1 và văn bản hướng dẫn.",
                conclusion="Kết luận theo Điều 1.",
                assumptions=[],
            )
        ]
    )
    out = _run(tools=tools, relevance=relevance, conclude=conclude)
    assert out.verdict_trace == ["THIEU_LUAT", "DU"]
    assert out.status == "ANSWERED"


def test_thieu_luat_exhausted_produces_penalized_answer() -> None:
    # Budgets are locked (Literal) at max_reretrieve=2, i.e. 3 total attempts;
    # script every attempt with the same unresolved guidance gap so the
    # verdict genuinely exhausts at the third (last) attempt rather than
    # shrinking the budget artificially.
    primary_missing, _ = _item_with_guidance_gap(resolved=False)
    ready = (_make_ready_output([primary_missing]), _verified_result())
    tools = ScriptedTools([ready, ready, ready])
    grade = [RelevanceGrade(evidence_id="evidence_01", relevant=True)]
    relevance = ScriptedRelevancePlanner([grade, grade, grade])
    conclude = ScriptedConcludePlanner(
        [
            ConcludeDecision(
                citations=["evidence_01"],
                application="Áp dụng Điều 1 dù chưa đủ văn bản hướng dẫn.",
                conclusion="Kết luận sơ bộ theo Điều 1.",
                assumptions=[],
            )
        ]
    )
    out = _run(tools=tools, relevance=relevance, conclude=conclude)
    assert out.verdict_trace == ["THIEU_LUAT", "THIEU_LUAT", "THIEU_LUAT"]
    assert out.status == "ANSWERED"
    assert out.issue is not None
    assert out.issue.confidence == pytest.approx(0.7)
    assert any("hướng dẫn" in assumption for assumption in out.issue.assumptions)


# ---------------------------------------------------------------------------
# Deterministic grounding gates
# ---------------------------------------------------------------------------


def test_unknown_candidate_id_from_relevance_planner_aborts() -> None:
    item = _make_item()
    tools = ScriptedTools([(_make_ready_output([item]), _verified_result())])
    relevance = ScriptedRelevancePlanner(
        [[RelevanceGrade(evidence_id="evidence_99", relevant=True)]]
    )
    out = _run(tools=tools, relevance=relevance, conclude=ScriptedConcludePlanner([]))
    assert out.status == "ABSTAIN"
    assert out.abstention_reason == "UNKNOWN_CANDIDATE_ID"


def test_unknown_candidate_id_from_conclude_planner_aborts() -> None:
    item = _make_item()
    tools = ScriptedTools([(_make_ready_output([item]), _verified_result())])
    relevance = ScriptedRelevancePlanner(
        [[RelevanceGrade(evidence_id="evidence_01", relevant=True)]]
    )
    conclude = ScriptedConcludePlanner(
        [
            ConcludeDecision(
                citations=["evidence_99"],
                application="x",
                conclusion="y",
                assumptions=[],
            )
        ]
    )
    out = _run(tools=tools, relevance=relevance, conclude=conclude)
    assert out.status == "ABSTAIN"
    assert out.abstention_reason == "UNKNOWN_CANDIDATE_ID"


def test_ungrounded_article_mention_aborts() -> None:
    item = _make_item(dieu_id="dieu:139264:main:1")
    tools = ScriptedTools([(_make_ready_output([item]), _verified_result())])
    relevance = ScriptedRelevancePlanner(
        [[RelevanceGrade(evidence_id="evidence_01", relevant=True)]]
    )
    conclude = ScriptedConcludePlanner(
        [
            ConcludeDecision(
                citations=["evidence_01"],
                application="Theo Điều 1, người lao động được nghỉ.",
                conclusion="Theo Điều 99, quyền lợi khác cũng áp dụng.",
                assumptions=[],
            )
        ]
    )
    out = _run(tools=tools, relevance=relevance, conclude=conclude)
    assert out.status == "ABSTAIN"
    assert out.abstention_reason == "UNGROUNDED_ARTICLE_MENTION"


def test_model_schema_invalid_relevance_aborts() -> None:
    item = _make_item()
    tools = ScriptedTools([(_make_ready_output([item]), _verified_result())])
    relevance = ScriptedRelevancePlanner([None])
    out = _run(tools=tools, relevance=relevance, conclude=ScriptedConcludePlanner([]))
    assert out.status == "ABSTAIN"
    assert out.abstention_reason == "MODEL_SCHEMA_INVALID"


def test_model_schema_invalid_conclude_aborts() -> None:
    item = _make_item()
    tools = ScriptedTools([(_make_ready_output([item]), _verified_result())])
    relevance = ScriptedRelevancePlanner(
        [[RelevanceGrade(evidence_id="evidence_01", relevant=True)]]
    )
    conclude = ScriptedConcludePlanner([None])
    out = _run(tools=tools, relevance=relevance, conclude=conclude)
    assert out.status == "ABSTAIN"
    assert out.abstention_reason == "MODEL_SCHEMA_INVALID"


class _TinyBudgets:
    """Duck-typed stand-in for SpecialistBudgets: the real model locks these
    fields to fixed Literal values (matching the actual runtime contract),
    so the defensive REQUEST_BUDGET_EXCEEDED path — unreachable through
    normal engine flow at the real ceiling of 5 — is exercised here with a
    plain object instead of relaxing the schema's locked values."""

    max_reretrieve = 2
    max_relevance_grading_calls = 3
    max_conclude_calls = 2
    max_model_calls = 1


def test_request_budget_exceeded_when_model_ceiling_too_low() -> None:
    item = _make_item()
    tools = ScriptedTools([(_make_ready_output([item]), _verified_result())])
    relevance = ScriptedRelevancePlanner(
        [[RelevanceGrade(evidence_id="evidence_01", relevant=True)]]
    )
    conclude = ScriptedConcludePlanner(
        [
            ConcludeDecision(
                citations=["evidence_01"], application="x", conclusion="y", assumptions=[]
            )
        ]
    )
    out = run_specialist(
        _input(),
        tools=tools,
        relevance_planner=relevance,
        conclude_planner=conclude,
        checklist_config=_config(),
        budgets=_TinyBudgets(),  # type: ignore[arg-type]
        specialist_contract_hash=CONTRACT_HASH,
    )
    assert out.status == "ABSTAIN"
    assert out.abstention_reason == "REQUEST_BUDGET_EXCEEDED"


# ---------------------------------------------------------------------------
# THIEU_FACT / OpenQuestion (Phase 7.8)
# ---------------------------------------------------------------------------


def _du_decision() -> ConcludeDecision:
    return ConcludeDecision(
        citations=["evidence_01"],
        application="Áp dụng Điều 1.",
        conclusion="Kết luận theo Điều 1.",
        assumptions=[],
    )


def test_no_catalog_configured_behaves_as_phase7_7() -> None:
    """An empty fact_catalog (the Phase 7.7 default) must reproduce Phase
    7.7 behavior exactly — this is the WP4 compatibility contract in
    engine-unit-test form."""
    item = _make_item()
    tools = ScriptedTools([(_make_ready_output([item]), _verified_result())])
    relevance = ScriptedRelevancePlanner(
        [[RelevanceGrade(evidence_id="evidence_01", relevant=True)]]
    )
    conclude = ScriptedConcludePlanner([_du_decision()])
    out = _run(tools=tools, relevance=relevance, conclude=conclude, fact_catalog=())
    assert out.verdict_trace == ["DU"]
    assert out.open_question is None
    assert conclude.fact_branches_seen == [None]


def test_no_catalog_match_behaves_as_plain_du() -> None:
    """A non-empty catalog whose owner_ids never intersect this evidence
    must not affect the outcome — absence of a match is not evidence of a
    missing fact."""
    item = _make_item(owner_id="khoan:dieu:139264:main:99:1")
    tools = ScriptedTools([(_make_ready_output([item]), _verified_result())])
    relevance = ScriptedRelevancePlanner(
        [[RelevanceGrade(evidence_id="evidence_01", relevant=True)]]
    )
    conclude = ScriptedConcludePlanner([_du_decision()])
    out = _run(
        tools=tools,
        relevance=relevance,
        conclude=conclude,
        fact_catalog=[_branch_entry()],
    )
    assert out.verdict_trace == ["DU"]
    assert out.open_question is None


def test_fact_present_and_valid_behaves_as_plain_du() -> None:
    item = _make_item()
    tools = ScriptedTools([(_make_ready_output([item]), _verified_result())])
    relevance = ScriptedRelevancePlanner(
        [[RelevanceGrade(evidence_id="evidence_01", relevant=True)]]
    )
    conclude = ScriptedConcludePlanner([_du_decision()])
    out = _run(
        tools=tools,
        relevance=relevance,
        conclude=conclude,
        fact_catalog=[_branch_entry()],
        facts={"loai_hop_dong": "gia_han"},
    )
    assert out.verdict_trace == ["DU"]
    assert out.open_question is None
    assert out.issue is not None
    assert out.issue.confidence == 0.9
    assert conclude.fact_branches_seen == [None]


def test_fact_missing_triggers_thieu_fact_with_open_question() -> None:
    item = _make_item()
    tools = ScriptedTools([(_make_ready_output([item]), _verified_result())])
    relevance = ScriptedRelevancePlanner(
        [[RelevanceGrade(evidence_id="evidence_01", relevant=True)]]
    )
    entry = _branch_entry()
    conclude = ScriptedConcludePlanner(
        [
            ConcludeDecision(
                citations=["evidence_01"],
                application="Áp dụng Điều 1.",
                conclusion="Câu trả lời phụ thuộc loại hợp đồng.",
                assumptions=[],
                branch_conclusions={
                    "gia_han": "Nếu gia hạn, áp dụng theo Điều 1.",
                    "khong_gia_han": "Nếu không gia hạn, áp dụng theo Điều 1.",
                },
            )
        ]
    )
    out = _run(
        tools=tools,
        relevance=relevance,
        conclude=conclude,
        fact_catalog=[entry],
        facts={},
    )
    assert out.verdict_trace == ["THIEU_FACT"]
    assert out.status == "ANSWERED"
    assert conclude.fact_branches_seen == [entry]
    assert out.open_question == OpenQuestion(
        tu_agent="specialist_lao_dong",
        fact_key=entry.fact_key,
        cau_hoi=entry.cau_hoi,
        vi_sao_hoi=entry.vi_sao_hoi,
        re_nhanh=True,
    )
    assert out.issue is not None
    assert out.issue.confidence == pytest.approx(0.7)  # 0.9 base - 0.2 assumption penalty
    assert any(entry.fact_key in assumption for assumption in out.issue.assumptions)
    assert "gia_han" in out.issue.conclusion
    assert "khong_gia_han" in out.issue.conclusion


def test_fact_invalid_value_triggers_thieu_fact() -> None:
    item = _make_item()
    tools = ScriptedTools([(_make_ready_output([item]), _verified_result())])
    relevance = ScriptedRelevancePlanner(
        [[RelevanceGrade(evidence_id="evidence_01", relevant=True)]]
    )
    entry = _branch_entry()
    conclude = ScriptedConcludePlanner(
        [
            ConcludeDecision(
                citations=["evidence_01"],
                application="Áp dụng Điều 1.",
                conclusion="Câu trả lời phụ thuộc loại hợp đồng.",
                assumptions=[],
                branch_conclusions={
                    "gia_han": "Nếu gia hạn, áp dụng theo Điều 1.",
                    "khong_gia_han": "Nếu không gia hạn, áp dụng theo Điều 1.",
                },
            )
        ]
    )
    out = _run(
        tools=tools,
        relevance=relevance,
        conclude=conclude,
        fact_catalog=[entry],
        facts={"loai_hop_dong": "gia_tri_khong_hop_le"},
    )
    assert out.verdict_trace == ["THIEU_FACT"]
    assert out.open_question is not None


def test_incomplete_branch_coverage_aborts() -> None:
    item = _make_item()
    tools = ScriptedTools([(_make_ready_output([item]), _verified_result())])
    relevance = ScriptedRelevancePlanner(
        [[RelevanceGrade(evidence_id="evidence_01", relevant=True)]]
    )
    entry = _branch_entry()
    conclude = ScriptedConcludePlanner(
        [
            ConcludeDecision(
                citations=["evidence_01"],
                application="Áp dụng Điều 1.",
                conclusion="Câu trả lời phụ thuộc loại hợp đồng.",
                assumptions=[],
                branch_conclusions={"gia_han": "Nếu gia hạn, áp dụng theo Điều 1."},
            )
        ]
    )
    out = _run(
        tools=tools, relevance=relevance, conclude=conclude, fact_catalog=[entry], facts={}
    )
    assert out.status == "ABSTAIN"
    assert out.abstention_reason == "INCOMPLETE_BRANCH_COVERAGE"


def test_thieu_fact_ungrounded_branch_mention_aborts() -> None:
    item = _make_item(dieu_id="dieu:139264:main:1")
    tools = ScriptedTools([(_make_ready_output([item]), _verified_result())])
    relevance = ScriptedRelevancePlanner(
        [[RelevanceGrade(evidence_id="evidence_01", relevant=True)]]
    )
    entry = _branch_entry()
    conclude = ScriptedConcludePlanner(
        [
            ConcludeDecision(
                citations=["evidence_01"],
                application="Áp dụng Điều 1.",
                conclusion="Câu trả lời phụ thuộc loại hợp đồng.",
                assumptions=[],
                branch_conclusions={
                    "gia_han": "Theo Điều 99, áp dụng khác.",
                    "khong_gia_han": "Nếu không gia hạn, áp dụng theo Điều 1.",
                },
            )
        ]
    )
    out = _run(
        tools=tools, relevance=relevance, conclude=conclude, fact_catalog=[entry], facts={}
    )
    assert out.status == "ABSTAIN"
    assert out.abstention_reason == "UNGROUNDED_ARTICLE_MENTION"


def test_thieu_fact_confidence_penalty_stacks_with_guidance_only() -> None:
    item = _make_item(source_doc_name="999999")
    tools = ScriptedTools([(_make_ready_output([item]), _verified_result())])
    relevance = ScriptedRelevancePlanner(
        [[RelevanceGrade(evidence_id="evidence_01", relevant=True)]]
    )
    entry = _branch_entry()
    conclude = ScriptedConcludePlanner(
        [
            ConcludeDecision(
                citations=["evidence_01"],
                application="Áp dụng theo văn bản hướng dẫn.",
                conclusion="Câu trả lời phụ thuộc loại hợp đồng.",
                assumptions=[],
                branch_conclusions={
                    "gia_han": "Nếu gia hạn, áp dụng như trên.",
                    "khong_gia_han": "Nếu không gia hạn, áp dụng như trên.",
                },
            )
        ]
    )
    out = _run(
        tools=tools, relevance=relevance, conclude=conclude, fact_catalog=[entry], facts={}
    )
    assert out.issue is not None
    # root_doc_name is "139264" but citation.dieu_id here is "999999" (a
    # guidance decree, not the root Luật) -> guidance_only penalty stacks
    # with the new assumption-instead-of-fact penalty: 0.9 - 0.2 - 0.1
    assert out.issue.confidence == pytest.approx(0.6)


# ---------------------------------------------------------------------------
# FactBranchEntry / FactBranchCatalog / SpecialistInput.facts contracts
# ---------------------------------------------------------------------------


def test_conclude_decision_rejects_non_evidence_id_citation() -> None:
    """Real, reproducible Phase 7.8 sealed failure (phase7_8-completion-report.md
    §5): the model wrote citations=["Điều 36 Khoản 2"] instead of the
    required evidence_XX token. This must fail schema validation, not reach
    the engine's own UNKNOWN_CANDIDATE_ID check."""
    with pytest.raises(ValidationError):
        ConcludeDecision(
            citations=["Điều 36 Khoản 2"],
            application="a",
            conclusion="c",
        )


def test_fact_branch_entry_rejects_duplicate_fact_values() -> None:
    with pytest.raises(ValidationError):
        _branch_entry(fact_values=["a", "a"])


def test_fact_branch_entry_rejects_bad_owner_id_shape() -> None:
    with pytest.raises(ValidationError):
        _branch_entry(owner_ids=["not_a_real_id"])


def test_specialist_input_rejects_malformed_fact_key() -> None:
    with pytest.raises(ValidationError):
        SpecialistInput(
            request_id="r1",
            question="q",
            domain="lao_dong",
            specialist_contract_hash=CONTRACT_HASH,
            facts={"NOT-valid-key": "x"},
        )


def test_open_question_requires_disclosure_in_assumptions() -> None:
    """SpecialistOutput's own validator rejects an open_question whose
    fact_key is not disclosed anywhere in issue.assumptions — this is a
    contract test, not reachable through the normal engine flow (the engine
    always appends the disclosure itself)."""
    from legal_poc.specialist_models import SpecialistIssue, SpecialistOutput

    issue = SpecialistIssue(
        issue="q",
        citations=["evidence_01"],
        owner_ids=["khoan:dieu:139264:main:1:1"],
        application="a",
        conclusion="c",
        confidence=0.7,
        assumptions=["some unrelated assumption"],
    )
    with pytest.raises(ValidationError):
        SpecialistOutput(
            schema_version="1.0",
            run_id=FAKE_HASH,
            result_sha256=FAKE_HASH,
            specialist_contract_hash=CONTRACT_HASH,
            request=_input(),
            status="ANSWERED",
            issue=issue,
            abstention_reason=None,
            verdict_trace=["THIEU_FACT"],
            open_question=OpenQuestion(
                tu_agent="specialist_lao_dong",
                fact_key="loai_hop_dong",
                cau_hoi="x?",
                vi_sao_hoi="y",
                re_nhanh=True,
            ),
            attempts=[],
            model_calls=2,
            tool_calls=1,
            budget_compliant=True,
            total_latency_ms=1.0,
        )


# ---------------------------------------------------------------------------
# Contract / no-hardcode
# ---------------------------------------------------------------------------


def test_engine_module_has_no_domain_literal() -> None:
    source = Path("poc/src/legal_poc/specialist_engine.py").read_text(encoding="utf-8")
    code_lines = source.splitlines()[8:]  # skip the module docstring block
    code = "\n".join(code_lines)
    assert '"lao_dong"' not in code
    assert "'lao_dong'" not in code
    assert "139264" not in code


def test_engine_never_calls_retrieval_or_verification_directly() -> None:
    source = Path("poc/src/legal_poc/specialist_engine.py").read_text(encoding="utf-8")
    assert "RetrievalAgentRuntime" not in source
    assert "VerificationChecker" not in source
    assert "LocalExactRetriever" not in source


def test_lao_dong_wiring_has_no_gold_literal() -> None:
    source = Path("poc/src/legal_poc/specialist_lao_dong.py").read_text(encoding="utf-8")
    import yaml

    gold = yaml.safe_load(
        Path("poc/gold/phase7_7_specialist_lao_dong.yaml").read_text(encoding="utf-8")
    )
    for fixture in gold["fixtures"]:
        assert fixture["fixture_id"] not in source
        if fixture.get("expected_owner_id"):
            assert fixture["expected_owner_id"] not in source
