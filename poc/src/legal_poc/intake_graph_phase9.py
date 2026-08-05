"""Phase 9 — `loai_yeu_cau` classification wraps the already-sealed Phase 8/8.5
`specialist_call → intake_clarify` subgraph unchanged (`intake_graph.py` is
not modified; see `phase9-loai-yeu-cau-classification-plan.md` §3b for why
this is a new module rather than an edit to that one). This module adds only
a single new node in front: classify, then route `tra_cuu` into the existing
subgraph or terminate immediately for `vu_viec`/unresolved.
"""

from __future__ import annotations

from typing import Any, Literal

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, StateGraph

from legal_poc.intake_classifier import IntakeClassifierRuntime
from legal_poc.intake_graph import _gather_route, _make_intake_clarify, _make_specialist_call
from legal_poc.intake_models import Phase9CaseState
from legal_poc.specialist_lao_dong import SpecialistRuntime


def _make_classify_loai_yeu_cau(intake_runtime: IntakeClassifierRuntime, *, cache_mode: str):
    def classify_loai_yeu_cau(state: Phase9CaseState) -> dict[str, Any]:
        raw = intake_runtime.classify_loai_yeu_cau(state.question, cache_mode=cache_mode)
        # Unresolved classification is treated identically to vu_viec
        # (phase9-loai-yeu-cau-classification-plan.md §3a): never silently
        # fast-track an ambiguous input into the tra_cuu path.
        effective = raw if raw is not None else "vu_viec"
        return {
            "loai_yeu_cau": effective,
            "audit_log": [
                {
                    "node": "classify_loai_yeu_cau",
                    "raw_loai_yeu_cau": raw,
                    "effective_loai_yeu_cau": effective,
                }
            ],
        }

    return classify_loai_yeu_cau


def _loai_yeu_cau_route(state: Phase9CaseState) -> Literal["specialist_call", "__end__"]:
    return "specialist_call" if state.loai_yeu_cau == "tra_cuu" else END


def build_phase9_intake_graph(
    specialist_runtime: SpecialistRuntime,
    intake_runtime: IntakeClassifierRuntime,
    *,
    checkpointer: BaseCheckpointSaver,
    cache_mode: str = "read_write",
):
    graph = StateGraph(Phase9CaseState)
    graph.add_node(
        "classify_loai_yeu_cau",
        _make_classify_loai_yeu_cau(intake_runtime, cache_mode=cache_mode),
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
        _loai_yeu_cau_route,
        {"specialist_call": "specialist_call", END: END},
    )
    graph.add_conditional_edges(
        "specialist_call",
        _gather_route,
        {"intake_clarify": "intake_clarify", END: END},
    )
    graph.add_edge("intake_clarify", "specialist_call")
    return graph.compile(checkpointer=checkpointer)
