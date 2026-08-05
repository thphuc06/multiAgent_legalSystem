"""Scripted graph tests for Phase 12 Case File context promotion."""

from __future__ import annotations

from typing import Any

from langgraph.checkpoint.memory import InMemorySaver
from legal_poc.case_file_models import (
    AsOfDates,
    CaseContextExtraction,
    Party,
    Phase12CaseState,
    TimelineEvent,
)
from legal_poc.intake_graph_phase12 import (
    _make_extract_case_context,
    build_phase12_case_file_graph,
    build_phase12_intake_graph,
)
from test_intake_graph import ScriptedRuntime, _du_output
from test_intake_graph_phase9 import ScriptedIntakeClassifierRuntime
from test_intake_graph_phase10 import ScriptedNarrativeFactExtractionRuntime
from test_intake_graph_phase11 import ScriptedQuestionRewriteRuntime


class ScriptedCaseContextRuntime:
    def __init__(self, result: CaseContextExtraction) -> None:
        self.result = result
        self.calls: list[tuple[str, str, str]] = []

    def extract_context(
        self,
        narrative: str,
        *,
        consultation_date: str,
        cache_mode: str = "read_write",
    ) -> CaseContextExtraction:
        self.calls.append((narrative, consultation_date, cache_mode))
        return self.result


class _RequestCapturingRuntime(ScriptedRuntime):
    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.requests: list[Any] = []

    def invoke(self, request: Any, cache_mode: str = "read_write"):
        self.requests.append(request)
        return super().invoke(request, cache_mode=cache_mode)


def _config(case_id: str) -> dict[str, Any]:
    return {"configurable": {"thread_id": case_id}}


def _state(
    case_id: str,
    question: str,
    *,
    loai_yeu_cau: str | None,
) -> Phase12CaseState:
    return Phase12CaseState(
        case_id=case_id,
        question=question,
        domain="lao_dong",
        consultation_date="2026-08-02",
        loai_yeu_cau=loai_yeu_cau,
    )


def test_component_tra_cuu_closes_minimal_case_without_model_call() -> None:
    context_runtime = ScriptedCaseContextRuntime(CaseContextExtraction())
    graph = build_phase12_case_file_graph(
        context_runtime,
        checkpointer=InMemorySaver(),
        cache_mode="bypass",
    )
    question = "Thời gian thử việc tối đa là bao lâu?"
    result = graph.invoke(
        _state("p12lookup", question, loai_yeu_cau="tra_cuu"),
        config=_config("p12lookup"),
    )
    assert context_runtime.calls == []
    assert result["narrative_raw"] == question
    assert result["question_of_user"] == question
    assert result["parties"] == []
    assert result["timeline"] == []
    assert result["as_of_dates"] == {"su_viec": None, "tu_van": "2026-08-02"}
    assert result["as_of_date"] == "2026-08-02"
    assert result["intake_ready"] is True
    assert result["intake_errors"] == []


def test_component_vu_viec_preserves_validated_context_and_event_date() -> None:
    narrative = "Ngày 15/06/2024 Công ty A thông báo cho tôi nghỉ việc."
    context = CaseContextExtraction(
        parties=[
            Party(role="nguoi_lao_dong", la_user=True, mo_ta="tôi"),
            Party(
                role="nguoi_su_dung_lao_dong",
                la_user=False,
                mo_ta="Công ty A",
            ),
        ],
        timeline=[TimelineEvent(date="2024-06-15", event=narrative)],
        su_viec="2024-06-15",
    )
    context_runtime = ScriptedCaseContextRuntime(context)
    graph = build_phase12_case_file_graph(
        context_runtime,
        checkpointer=InMemorySaver(),
        cache_mode="bypass",
    )
    result = graph.invoke(
        _state("p12case", narrative, loai_yeu_cau="vu_viec"),
        config=_config("p12case"),
    )
    assert context_runtime.calls == [(narrative, "2026-08-02", "bypass")]
    assert result["narrative_raw"] == narrative
    assert result["question_of_user"] == narrative
    assert result["as_of_dates"] == {
        "su_viec": "2024-06-15",
        "tu_van": "2026-08-02",
    }
    assert result["as_of_date"] == "2024-06-15"
    assert result["intake_ready"] is True


def test_component_unresolved_classification_fails_closed() -> None:
    context_runtime = ScriptedCaseContextRuntime(CaseContextExtraction())
    graph = build_phase12_case_file_graph(
        context_runtime,
        checkpointer=InMemorySaver(),
    )
    result = graph.invoke(
        _state("p12unknown", "Tôi cần hỏi luật.", loai_yeu_cau=None),
        config=_config("p12unknown"),
    )
    assert context_runtime.calls == []
    assert result["intake_ready"] is False
    assert result["intake_errors"] == ["loai_yeu_cau_unresolved"]


def test_component_vu_viec_without_party_is_blocked() -> None:
    context_runtime = ScriptedCaseContextRuntime(
        CaseContextExtraction(
            timeline=[TimelineEvent(date=None, event="Tuần trước có việc xảy ra.")]
        )
    )
    graph = build_phase12_case_file_graph(
        context_runtime,
        checkpointer=InMemorySaver(),
    )
    result = graph.invoke(
        _state(
            "p12noparty",
            "Tuần trước có việc xảy ra.",
            loai_yeu_cau="vu_viec",
        ),
        config=_config("p12noparty"),
    )
    assert result["intake_ready"] is False
    assert result["intake_errors"] == ["missing_party_for_vu_viec"]


def test_extract_node_writes_only_its_intake_owned_slice() -> None:
    runtime = ScriptedCaseContextRuntime(
        CaseContextExtraction(
            parties=[Party(role="nguoi_lao_dong", la_user=True, mo_ta="Tôi")]
        )
    )
    node = _make_extract_case_context(runtime, cache_mode="bypass")
    update = node(_state("p12writes", "Tôi bị cho nghỉ.", loai_yeu_cau="vu_viec"))
    assert set(update) == {
        "parties",
        "timeline",
        "extracted_su_viec",
        "audit_log",
    }


def test_full_composition_rewrites_then_closes_before_specialist() -> None:
    narrative = "Tôi làm 2 năm tại Công ty A và bị cho nghỉ việc."
    context_runtime = ScriptedCaseContextRuntime(
        CaseContextExtraction(
            parties=[
                Party(role="nguoi_lao_dong", la_user=True, mo_ta="Tôi"),
                Party(
                    role="nguoi_su_dung_lao_dong",
                    la_user=False,
                    mo_ta="Công ty A",
                ),
            ]
        )
    )
    fact_runtime = ScriptedNarrativeFactExtractionRuntime(
        {
            "so_thang_lam_viec_thuc_te": 24,
            "so_thang_da_tham_gia_bhtn": None,
            "so_thang_da_duoc_chi_tra_truoc": None,
        }
    )
    rewriter_runtime = ScriptedQuestionRewriteRuntime(
        cleaned="Tôi có được trợ cấp khi công ty cho nghỉ việc không?"
    )
    specialist_runtime = _RequestCapturingRuntime([_du_output(request_id="p12full")])
    graph = build_phase12_intake_graph(
        specialist_runtime,
        ScriptedIntakeClassifierRuntime(decision="vu_viec"),
        fact_runtime,
        rewriter_runtime,
        context_runtime,
        checkpointer=InMemorySaver(),
        upstream_cache_mode="bypass",
        context_cache_mode="bypass",
    )
    result = graph.invoke(
        _state("p12full", narrative, loai_yeu_cau=None),
        config=_config("p12full"),
    )
    assert context_runtime.calls == [(narrative, "2026-08-02", "bypass")]
    assert fact_runtime.calls == [narrative]
    assert rewriter_runtime.calls == [narrative]
    assert result["narrative_raw"] == narrative
    assert result["question_of_user"] == (
        "Tôi có được trợ cấp khi công ty cho nghỉ việc không?"
    )
    assert result["intake_ready"] is True
    assert len(specialist_runtime.requests) == 1
    request = specialist_runtime.requests[0]
    assert request.question == result["question_of_user"]
    assert request.as_of_date == "2026-08-02"
    assert request.facts["so_nam_lam_viec_tro_cap"] == 2.0


def test_full_composition_unresolved_classifier_never_calls_specialist() -> None:
    context_runtime = ScriptedCaseContextRuntime(
        CaseContextExtraction(
            parties=[Party(role="nguoi_lao_dong", la_user=True, mo_ta="Tôi")]
        )
    )
    specialist_runtime = _RequestCapturingRuntime([_du_output(request_id="p12blocked")])
    graph = build_phase12_intake_graph(
        specialist_runtime,
        ScriptedIntakeClassifierRuntime(decision=None),
        ScriptedNarrativeFactExtractionRuntime({}),
        ScriptedQuestionRewriteRuntime(cleaned=None),
        context_runtime,
        checkpointer=InMemorySaver(),
        upstream_cache_mode="bypass",
        context_cache_mode="bypass",
    )
    result = graph.invoke(
        _state("p12blocked", "Tôi cần hỏi luật.", loai_yeu_cau=None),
        config=_config("p12blocked"),
    )
    assert result["loai_yeu_cau"] == "vu_viec"  # legacy safe effective route
    assert result["classification_resolved"] is False
    assert result["intake_ready"] is False
    assert "loai_yeu_cau_unresolved" in result["intake_errors"]
    assert specialist_runtime.requests == []


def test_as_of_dates_model_rejects_non_iso_dates() -> None:
    try:
        AsOfDates(su_viec=None, tu_van="02/08/2026")
    except ValueError:
        pass
    else:  # pragma: no cover - assertion branch
        raise AssertionError("non-ISO tu_van must be rejected")

