"""Phase 12 Case File context graphs.

``build_phase12_case_file_graph`` is the isolated promotion target: reviewed
case type + narrative + per-case consultation date enter Phase 12 context
extraction and deterministic pre-close, then END.

``build_phase12_intake_graph`` is non-gating composition evidence.  It wires
the frozen Phase 10/11 nodes and existing specialist/clarification loop
around the same Phase 12 nodes without editing any upstream module.
"""

from __future__ import annotations

from typing import Any, Literal

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, StateGraph

from legal_poc.case_context_extractor import CaseContextExtractionRuntime
from legal_poc.case_file_models import AsOfDates, IntakeErrorCode, Phase12CaseState
from legal_poc.intake_classifier import IntakeClassifierRuntime
from legal_poc.intake_graph import _gather_route, _make_intake_clarify, _make_specialist_call
from legal_poc.intake_graph_phase10 import _make_extract_narrative_facts
from legal_poc.intake_graph_phase11 import _make_rewrite_question
from legal_poc.narrative_fact_extractor import NarrativeFactExtractionRuntime
from legal_poc.question_rewriter import QuestionRewriteRuntime
from legal_poc.specialist_lao_dong import SpecialistRuntime


def _make_classify_loai_yeu_cau_12(
    intake_runtime: IntakeClassifierRuntime, *, cache_mode: str
):
    """Preserve Phase 9's safe effective route and also retain resolution.

    Phase 9 normalizes a model ``None`` to effective ``vu_viec``.  Phase 12
    may still take the conservative extraction branch, but pre-close must
    know that the raw classification was unresolved and fail closed.
    """

    def classify_loai_yeu_cau(state: Phase12CaseState) -> dict[str, Any]:
        raw = intake_runtime.classify_loai_yeu_cau(
            state.question, cache_mode=cache_mode
        )
        effective = raw if raw is not None else "vu_viec"
        return {
            "loai_yeu_cau": effective,
            "classification_resolved": raw is not None,
            "audit_log": [
                {
                    "node": "classify_loai_yeu_cau",
                    "raw_loai_yeu_cau": raw,
                    "effective_loai_yeu_cau": effective,
                    "classification_resolved": raw is not None,
                }
            ],
        }

    return classify_loai_yeu_cau


def _make_extract_case_context(
    runtime: CaseContextExtractionRuntime, *, cache_mode: str
):
    def extract_case_context(state: Phase12CaseState) -> dict[str, Any]:
        context = runtime.extract_context(
            state.question,
            consultation_date=state.consultation_date,
            cache_mode=cache_mode,
        )
        return {
            "parties": [row.model_dump(mode="json") for row in context.parties],
            "timeline": [row.model_dump(mode="json") for row in context.timeline],
            "extracted_su_viec": context.su_viec,
            "audit_log": [
                {
                    "node": "extract_case_context",
                    "party_count": len(context.parties),
                    "timeline_event_count": len(context.timeline),
                    "has_su_viec": context.su_viec is not None,
                }
            ],
        }

    return extract_case_context


def _classification_is_resolved(state: Phase12CaseState) -> bool:
    if state.classification_resolved is not None:
        return state.classification_resolved
    return state.loai_yeu_cau is not None


def _make_pre_close_case_file():
    def pre_close_case_file(state: Phase12CaseState) -> dict[str, Any]:
        narrative_raw = (state.narrative_raw or state.question).strip()
        question_of_user = state.question.strip()
        as_of_dates = AsOfDates(
            su_viec=state.extracted_su_viec,
            tu_van=state.consultation_date,
        )

        errors: list[IntakeErrorCode] = []
        if not _classification_is_resolved(state):
            errors.append("loai_yeu_cau_unresolved")
        if not narrative_raw:
            errors.append("missing_narrative_raw")
        if not question_of_user:
            errors.append("missing_question_of_user")
        if not as_of_dates.tu_van:
            errors.append("missing_tu_van")
        if state.loai_yeu_cau == "vu_viec" and not state.parties:
            errors.append("missing_party_for_vu_viec")

        return {
            "narrative_raw": narrative_raw,
            "question_of_user": question_of_user,
            "as_of_dates": as_of_dates.model_dump(mode="json"),
            "as_of_date": as_of_dates.su_viec or as_of_dates.tu_van,
            "intake_ready": not errors,
            "intake_errors": errors,
            "audit_log": [
                {
                    "node": "pre_close_case_file",
                    "intake_ready": not errors,
                    "intake_errors": errors,
                    "effective_as_of_date": (
                        as_of_dates.su_viec or as_of_dates.tu_van
                    ),
                }
            ],
        }

    return pre_close_case_file


def _component_context_route(
    state: Phase12CaseState,
) -> Literal["extract_case_context", "pre_close_case_file"]:
    return (
        "extract_case_context"
        if state.loai_yeu_cau == "vu_viec"
        else "pre_close_case_file"
    )


def _full_context_route(
    state: Phase12CaseState,
) -> Literal["extract_case_context", "pre_close_case_file"]:
    return (
        "pre_close_case_file"
        if state.loai_yeu_cau == "tra_cuu"
        else "extract_case_context"
    )


def _pre_close_route(
    state: Phase12CaseState,
) -> Literal["specialist_call", "__end__"]:
    return "specialist_call" if state.intake_ready else END


def build_phase12_case_file_graph(
    context_runtime: CaseContextExtractionRuntime,
    *,
    checkpointer: BaseCheckpointSaver,
    cache_mode: str = "read_write",
):
    """Compile the isolated Phase 12 component/sealed target."""

    graph = StateGraph(Phase12CaseState)
    graph.add_node(
        "extract_case_context",
        _make_extract_case_context(context_runtime, cache_mode=cache_mode),
    )
    graph.add_node("pre_close_case_file", _make_pre_close_case_file())
    # Route from a tiny pure entry node so tra_cuu/unresolved never call the
    # model, while vu_viec does.  The node itself writes nothing.
    graph.add_node("route_case_context", lambda _state: {})
    graph.set_entry_point("route_case_context")
    graph.add_conditional_edges(
        "route_case_context",
        _component_context_route,
        {
            "extract_case_context": "extract_case_context",
            "pre_close_case_file": "pre_close_case_file",
        },
    )
    graph.add_edge("extract_case_context", "pre_close_case_file")
    graph.add_edge("pre_close_case_file", END)
    return graph.compile(checkpointer=checkpointer)


def build_phase12_intake_graph(
    specialist_runtime: SpecialistRuntime,
    intake_runtime: IntakeClassifierRuntime,
    fact_extractor_runtime: NarrativeFactExtractionRuntime,
    rewriter_runtime: QuestionRewriteRuntime,
    context_runtime: CaseContextExtractionRuntime,
    *,
    checkpointer: BaseCheckpointSaver,
    upstream_cache_mode: str = "read_write",
    context_cache_mode: str = "read_write",
):
    """Compile the non-gating full Phase 9–12 compatibility composition."""

    graph = StateGraph(Phase12CaseState)
    graph.add_node(
        "classify_loai_yeu_cau",
        _make_classify_loai_yeu_cau_12(
            intake_runtime, cache_mode=upstream_cache_mode
        ),
    )
    graph.add_node(
        "extract_case_context",
        _make_extract_case_context(context_runtime, cache_mode=context_cache_mode),
    )
    graph.add_node(
        "extract_narrative_facts",
        _make_extract_narrative_facts(
            fact_extractor_runtime, cache_mode=upstream_cache_mode
        ),
    )
    graph.add_node(
        "rewrite_question",
        _make_rewrite_question(rewriter_runtime, cache_mode=upstream_cache_mode),
    )
    graph.add_node("pre_close_case_file", _make_pre_close_case_file())
    graph.add_node(
        "specialist_call",
        _make_specialist_call(specialist_runtime, cache_mode=upstream_cache_mode),
    )
    graph.add_node(
        "intake_clarify",
        _make_intake_clarify(specialist_runtime, cache_mode=upstream_cache_mode),
    )
    graph.set_entry_point("classify_loai_yeu_cau")
    graph.add_conditional_edges(
        "classify_loai_yeu_cau",
        _full_context_route,
        {
            "extract_case_context": "extract_case_context",
            "pre_close_case_file": "pre_close_case_file",
        },
    )
    graph.add_edge("extract_case_context", "extract_narrative_facts")
    graph.add_edge("extract_narrative_facts", "rewrite_question")
    graph.add_edge("rewrite_question", "pre_close_case_file")
    graph.add_conditional_edges(
        "pre_close_case_file",
        _pre_close_route,
        {"specialist_call": "specialist_call", END: END},
    )
    graph.add_conditional_edges(
        "specialist_call",
        _gather_route,
        {"intake_clarify": "intake_clarify", END: END},
    )
    graph.add_edge("intake_clarify", "specialist_call")
    return graph.compile(checkpointer=checkpointer)
