"""Phase 11 — question rewriting wraps Phase 9's `classify_loai_yeu_cau`
node and Phase 10's `extract_narrative_facts` node unchanged. These tests
use scripted fakes (no real Neo4j/Ollama); live verification against the
real model happened separately before gold was authored (see
`phase11-question-rewrite-plan.md`)."""

from __future__ import annotations

from typing import Any

from langgraph.checkpoint.memory import InMemorySaver
from legal_poc.intake_graph_phase11 import build_phase11_intake_graph
from legal_poc.intake_models import Phase11CaseState
from test_intake_graph import _du_output
from test_intake_graph_phase9 import ScriptedIntakeClassifierRuntime
from test_intake_graph_phase10 import ScriptedNarrativeFactExtractionRuntime, _FactCapturingRuntime


class ScriptedQuestionRewriteRuntime:
    """Duck-typed stand-in for `QuestionRewriteRuntime`: the graph calls
    `.rewrite(narrative, cache_mode=...)` exactly once, only on the
    `vu_viec`/unresolved branch, after extraction."""

    def __init__(self, cleaned: str | None) -> None:
        self.cleaned = cleaned
        self.calls: list[str] = []

    def rewrite(self, narrative: str, *, cache_mode: str = "read_write") -> str | None:
        self.calls.append(narrative)
        return self.cleaned


def _config(case_id: str) -> dict[str, Any]:
    return {"configurable": {"thread_id": case_id}}


def _state(case_id: str, question: str = "q") -> Phase11CaseState:
    return Phase11CaseState(case_id=case_id, question=question, domain="lao_dong")


def test_tra_cuu_skips_extraction_and_rewrite_entirely() -> None:
    intake_runtime = ScriptedIntakeClassifierRuntime(decision="tra_cuu")
    extractor_runtime = ScriptedNarrativeFactExtractionRuntime({})
    rewriter_runtime = ScriptedQuestionRewriteRuntime(cleaned="should never be used")
    specialist_runtime = _FactCapturingRuntime([_du_output(request_id="p11case1")])
    graph = build_phase11_intake_graph(
        specialist_runtime,
        intake_runtime,
        extractor_runtime,
        rewriter_runtime,
        checkpointer=InMemorySaver(),
    )
    result = graph.invoke(_state("p11case1"), config=_config("p11case1"))
    assert result["loai_yeu_cau"] == "tra_cuu"
    assert extractor_runtime.calls == []
    assert rewriter_runtime.calls == []
    assert result.get("narrative_raw") is None
    assert specialist_runtime.seen_facts == [{}]


def test_vu_viec_rewrites_question_after_extraction() -> None:
    intake_runtime = ScriptedIntakeClassifierRuntime(decision="vu_viec")
    extractor_runtime = ScriptedNarrativeFactExtractionRuntime(
        {
            "so_thang_lam_viec_thuc_te": 24,
            "luong_binh_quan_6_thang": 8_000_000,
            "so_thang_da_tham_gia_bhtn": None,
            "so_thang_da_duoc_chi_tra_truoc": None,
        }
    )
    narrative = "Tôi làm việc 2 năm, lương 8 triệu. Trợ cấp thôi việc bao nhiêu?"
    rewriter_runtime = ScriptedQuestionRewriteRuntime(cleaned="Trợ cấp thôi việc bao nhiêu?")
    specialist_runtime = _FactCapturingRuntime([_du_output(request_id="p11case2")])
    graph = build_phase11_intake_graph(
        specialist_runtime,
        intake_runtime,
        extractor_runtime,
        rewriter_runtime,
        checkpointer=InMemorySaver(),
    )
    result = graph.invoke(
        _state("p11case2", question=narrative), config=_config("p11case2")
    )
    assert result["loai_yeu_cau"] == "vu_viec"
    assert extractor_runtime.calls == [narrative]
    assert rewriter_runtime.calls == [narrative]
    assert result["narrative_raw"] == narrative
    assert result["question"] == "Trợ cấp thôi việc bao nhiêu?"
    assert result["facts"] == {
        "so_nam_lam_viec_tro_cap": 2.0,
        "luong_binh_quan_6_thang": 8_000_000,
    }
    assert specialist_runtime.calls == 1


def test_rewrite_returning_none_keeps_original_question() -> None:
    intake_runtime = ScriptedIntakeClassifierRuntime(decision="vu_viec")
    extractor_runtime = ScriptedNarrativeFactExtractionRuntime({})
    narrative = "Tôi bị công ty đối xử bất công, tôi muốn hỏi luật."
    rewriter_runtime = ScriptedQuestionRewriteRuntime(cleaned=None)
    specialist_runtime = _FactCapturingRuntime([_du_output(request_id="p11case3")])
    graph = build_phase11_intake_graph(
        specialist_runtime,
        intake_runtime,
        extractor_runtime,
        rewriter_runtime,
        checkpointer=InMemorySaver(),
    )
    result = graph.invoke(
        _state("p11case3", question=narrative), config=_config("p11case3")
    )
    assert result["narrative_raw"] == narrative
    assert result["question"] == narrative  # unchanged, rewrite opted out
    assert specialist_runtime.seen_facts == [{}]


def test_unresolved_classification_still_routes_through_extraction_and_rewrite() -> None:
    intake_runtime = ScriptedIntakeClassifierRuntime(decision=None)
    extractor_runtime = ScriptedNarrativeFactExtractionRuntime({})
    rewriter_runtime = ScriptedQuestionRewriteRuntime(cleaned=None)
    specialist_runtime = _FactCapturingRuntime([_du_output(request_id="p11case4")])
    graph = build_phase11_intake_graph(
        specialist_runtime,
        intake_runtime,
        extractor_runtime,
        rewriter_runtime,
        checkpointer=InMemorySaver(),
    )
    result = graph.invoke(_state("p11case4"), config=_config("p11case4"))
    assert result["loai_yeu_cau"] == "vu_viec"
    assert extractor_runtime.calls == ["q"]
    assert rewriter_runtime.calls == ["q"]
    assert specialist_runtime.calls == 1
