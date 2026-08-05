"""Phase 11 — question rewriting for retrieval quality (`agent-orchestration-
spec.md` §2's target `CaseFile` already separates `narrative_raw` from a
clean `question_of_user`). Reuses Phase 9's `classify_loai_yeu_cau` node
and Phase 10's `extract_narrative_facts` node completely unmodified
(`intake_graph_phase9.py`, `intake_graph_phase10.py`, and `intake_graph.py`
are not edited; see `phase11-question-rewrite-plan.md`). This module adds
exactly one new node after `extract_narrative_facts`, on the
`vu_viec`/unresolved branch only: rewrite the raw narrative into a clean,
self-contained legal question, preserving the original in `narrative_raw`,
before the (unmodified) `specialist_call → intake_clarify` loop runs.
`tra_cuu` is unaffected -- it is already a clean question by the
classifier's own definition and skips this node entirely, same scoping as
Phase 10's own extraction node.
"""

from __future__ import annotations

from typing import Any, Literal

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, StateGraph

from legal_poc.intake_classifier import IntakeClassifierRuntime
from legal_poc.intake_graph import _gather_route, _make_intake_clarify, _make_specialist_call
from legal_poc.intake_graph_phase9 import _make_classify_loai_yeu_cau
from legal_poc.intake_graph_phase10 import _make_extract_narrative_facts
from legal_poc.intake_models import Phase11CaseState
from legal_poc.narrative_fact_extractor import NarrativeFactExtractionRuntime
from legal_poc.question_rewriter import QuestionRewriteRuntime
from legal_poc.specialist_lao_dong import SpecialistRuntime


def _make_rewrite_question(rewriter_runtime: QuestionRewriteRuntime, *, cache_mode: str):
    def rewrite_question(state: Phase11CaseState) -> dict[str, Any]:
        cleaned = rewriter_runtime.rewrite(state.question, cache_mode=cache_mode)
        if cleaned is None:
            # No confident rewrite -- keep the original narrative as
            # `question` unchanged (never worse than Phase 10's behavior).
            return {"narrative_raw": state.question}
        return {"narrative_raw": state.question, "question": cleaned}

    return rewrite_question


def _loai_yeu_cau_route_11(
    state: Phase11CaseState,
) -> Literal["specialist_call", "extract_narrative_facts"]:
    return "specialist_call" if state.loai_yeu_cau == "tra_cuu" else "extract_narrative_facts"


def build_phase11_intake_graph(
    specialist_runtime: SpecialistRuntime,
    intake_runtime: IntakeClassifierRuntime,
    extractor_runtime: NarrativeFactExtractionRuntime,
    rewriter_runtime: QuestionRewriteRuntime,
    *,
    checkpointer: BaseCheckpointSaver,
    cache_mode: str = "read_write",
):
    graph = StateGraph(Phase11CaseState)
    graph.add_node(
        "classify_loai_yeu_cau",
        _make_classify_loai_yeu_cau(intake_runtime, cache_mode=cache_mode),
    )
    graph.add_node(
        "extract_narrative_facts",
        _make_extract_narrative_facts(extractor_runtime, cache_mode=cache_mode),
    )
    graph.add_node(
        "rewrite_question", _make_rewrite_question(rewriter_runtime, cache_mode=cache_mode)
    )
    graph.add_node(
        "specialist_call", _make_specialist_call(specialist_runtime, cache_mode=cache_mode)
    )
    graph.add_node(
        "intake_clarify", _make_intake_clarify(specialist_runtime, cache_mode=cache_mode)
    )
    graph.set_entry_point("classify_loai_yeu_cau")
    graph.add_conditional_edges(
        "classify_loai_yeu_cau",
        _loai_yeu_cau_route_11,
        {
            "specialist_call": "specialist_call",
            "extract_narrative_facts": "extract_narrative_facts",
        },
    )
    graph.add_edge("extract_narrative_facts", "rewrite_question")
    graph.add_edge("rewrite_question", "specialist_call")
    graph.add_conditional_edges(
        "specialist_call",
        _gather_route,
        {"intake_clarify": "intake_clarify", END: END},
    )
    graph.add_edge("intake_clarify", "specialist_call")
    return graph.compile(checkpointer=checkpointer)
