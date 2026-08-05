"""Phase 10 — narrative fact extraction wraps Phase 9's `classify_loai_yeu_cau`
node and Phase 8's `specialist_call → intake_clarify` subgraph unchanged.
These tests use scripted fakes (no real Neo4j/Ollama); live verification
against the real model happened separately before gold was authored (see
`phase10-narrative-fact-extraction-plan.md`)."""

from __future__ import annotations

from typing import Any

from langgraph.checkpoint.memory import InMemorySaver
from legal_poc.intake_graph_phase10 import build_phase10_intake_graph
from legal_poc.intake_models import Phase9CaseState
from test_intake_graph import ScriptedRuntime, _du_output
from test_intake_graph_phase9 import ScriptedIntakeClassifierRuntime


class _FactCapturingRuntime(ScriptedRuntime):
    """Same duck-typed stand-in as Phase 8/9's tests, plus recording each
    `invoke(request)`'s `facts` so this phase's tests can assert what
    `extract_narrative_facts` actually merged in before the specialist saw
    it."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.seen_facts: list[dict[str, Any]] = []

    def invoke(self, request: Any, cache_mode: str = "read_write"):
        self.seen_facts.append(dict(request.facts))
        return super().invoke(request, cache_mode=cache_mode)


class ScriptedNarrativeFactExtractionRuntime:
    """Duck-typed stand-in for `NarrativeFactExtractionRuntime`: the graph
    calls `.extract_facts(question, cache_mode=...)` exactly once, only on
    the `vu_viec`/unresolved branch."""

    def __init__(self, raw: dict[str, Any]) -> None:
        self.raw = raw
        self.calls: list[str] = []

    def extract_facts(self, question: str, *, cache_mode: str = "read_write") -> dict[str, Any]:
        self.calls.append(question)
        return self.raw


def _config(case_id: str) -> dict[str, Any]:
    return {"configurable": {"thread_id": case_id}}


def _state(case_id: str, question: str = "q") -> Phase9CaseState:
    return Phase9CaseState(case_id=case_id, question=question, domain="lao_dong")


def test_tra_cuu_skips_extraction_entirely() -> None:
    intake_runtime = ScriptedIntakeClassifierRuntime(decision="tra_cuu")
    extractor_runtime = ScriptedNarrativeFactExtractionRuntime(
        {"so_thang_lam_viec_thuc_te": 36, "luong_binh_quan_6_thang": 10_000_000}
    )
    specialist_runtime = _FactCapturingRuntime([_du_output(request_id="p10case1")])
    graph = build_phase10_intake_graph(
        specialist_runtime, intake_runtime, extractor_runtime, checkpointer=InMemorySaver()
    )
    result = graph.invoke(_state("p10case1"), config=_config("p10case1"))
    assert result["loai_yeu_cau"] == "tra_cuu"
    assert result["latest_output"]["status"] == "ANSWERED"
    assert extractor_runtime.calls == []
    assert specialist_runtime.seen_facts == [{}]


def test_vu_viec_extracts_and_merges_facts_before_specialist_call() -> None:
    intake_runtime = ScriptedIntakeClassifierRuntime(decision="vu_viec")
    extractor_runtime = ScriptedNarrativeFactExtractionRuntime(
        {
            "so_thang_lam_viec_thuc_te": 36,
            "luong_binh_quan_6_thang": 10_000_000,
            "so_thang_da_tham_gia_bhtn": None,
            "so_thang_da_duoc_chi_tra_truoc": None,
        }
    )
    specialist_runtime = _FactCapturingRuntime([_du_output(request_id="p10case2")])
    graph = build_phase10_intake_graph(
        specialist_runtime, intake_runtime, extractor_runtime, checkpointer=InMemorySaver()
    )
    result = graph.invoke(
        _state("p10case2", question="Tôi làm việc 3 năm, lương 10 triệu, công ty cho tôi nghỉ."),
        config=_config("p10case2"),
    )
    assert result["loai_yeu_cau"] == "vu_viec"
    assert extractor_runtime.calls == [
        "Tôi làm việc 3 năm, lương 10 triệu, công ty cho tôi nghỉ."
    ]
    assert result["facts"] == {
        "so_nam_lam_viec_tro_cap": 3.0,
        "luong_binh_quan_6_thang": 10_000_000,
    }
    assert specialist_runtime.seen_facts == [result["facts"]]
    assert specialist_runtime.calls == 1
    audit_notes = [row for row in result["audit_log"] if row["node"] == "extract_narrative_facts"]
    assert any(note["fact_key"] == "so_thang_da_tham_gia_bhtn" for note in audit_notes)


def test_unresolved_classification_still_routes_into_extraction() -> None:
    # Mirrors Phase 9's own rule: None must never be silently fast-tracked
    # past extraction into a bare specialist call with no facts attempted.
    intake_runtime = ScriptedIntakeClassifierRuntime(decision=None)
    extractor_runtime = ScriptedNarrativeFactExtractionRuntime(
        {
            "so_thang_lam_viec_thuc_te": None,
            "luong_binh_quan_6_thang": None,
            "so_thang_da_tham_gia_bhtn": None,
            "so_thang_da_duoc_chi_tra_truoc": None,
        }
    )
    specialist_runtime = _FactCapturingRuntime([_du_output(request_id="p10case3")])
    graph = build_phase10_intake_graph(
        specialist_runtime, intake_runtime, extractor_runtime, checkpointer=InMemorySaver()
    )
    result = graph.invoke(_state("p10case3"), config=_config("p10case3"))
    assert result["loai_yeu_cau"] == "vu_viec"
    assert extractor_runtime.calls == ["q"]
    # Nothing extractable -> facts stay empty, but extraction was still
    # attempted (not skipped).
    assert result["facts"] == {}
    assert specialist_runtime.calls == 1


def test_extraction_missing_months_worked_leaves_facts_empty() -> None:
    intake_runtime = ScriptedIntakeClassifierRuntime(decision="vu_viec")
    extractor_runtime = ScriptedNarrativeFactExtractionRuntime(
        {
            "so_thang_lam_viec_thuc_te": None,
            "luong_binh_quan_6_thang": 5_000_000,
            "so_thang_da_tham_gia_bhtn": None,
            "so_thang_da_duoc_chi_tra_truoc": None,
        }
    )
    specialist_runtime = _FactCapturingRuntime([_du_output(request_id="p10case4")])
    graph = build_phase10_intake_graph(
        specialist_runtime, intake_runtime, extractor_runtime, checkpointer=InMemorySaver()
    )
    result = graph.invoke(_state("p10case4"), config=_config("p10case4"))
    # so_thang_lam_viec_thuc_te missing -> derive_severance_facts can't
    # derive so_nam_lam_viec_tro_cap, so nothing is merged at all (not even
    # the salary alone), matching derive_severance_facts's own contract.
    assert result["facts"] == {}
