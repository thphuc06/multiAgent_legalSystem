"""Phase 10 — narrative fact extraction for `vu_viec` (`agent-orchestration-
spec.md` §4.1 "parse narrative -> điền draft"). Reuses Phase 9's
`classify_loai_yeu_cau` node and Phase 8's `specialist_call ->
intake_clarify` loop completely unmodified (`intake_graph_phase9.py` and
`intake_graph.py` are not edited; see `phase10-narrative-fact-extraction-
plan.md` for why this is a new module rather than an edit to either). This
module adds exactly one new node in front of the loop: on `vu_viec` (or
unresolved classification, treated identically per Phase 9's own rule),
extract raw severance facts from the narrative, deterministically derive
`so_nam_lam_viec_tro_cap`, and merge into `state.facts` before calling the
specialist -- `tra_cuu` is routed straight into the unmodified loop, exactly
as Phase 9 already does.
"""

from __future__ import annotations

from typing import Any, Literal

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, StateGraph

from legal_poc.benefit_calculator import derive_severance_facts
from legal_poc.intake_classifier import IntakeClassifierRuntime
from legal_poc.intake_graph import _gather_route, _make_intake_clarify, _make_specialist_call
from legal_poc.intake_graph_phase9 import _make_classify_loai_yeu_cau
from legal_poc.intake_models import Phase9CaseState
from legal_poc.narrative_fact_extractor import NarrativeFactExtractionRuntime
from legal_poc.specialist_lao_dong import SpecialistRuntime


def _make_extract_narrative_facts(
    extractor_runtime: NarrativeFactExtractionRuntime, *, cache_mode: str
):
    def extract_narrative_facts(state: Phase9CaseState) -> dict[str, Any]:
        raw = extractor_runtime.extract_facts(state.question, cache_mode=cache_mode)
        derived, audit_notes = derive_severance_facts(raw)
        return {
            "facts": {**state.facts, **derived},
            "audit_log": [
                {"node": "extract_narrative_facts", **note} for note in audit_notes
            ],
        }

    return extract_narrative_facts


def _loai_yeu_cau_route_10(
    state: Phase9CaseState,
) -> Literal["specialist_call", "extract_narrative_facts"]:
    # None (unresolved classification) is treated identically to vu_viec,
    # same rule as Phase 9 itself: never silently fast-track an ambiguous
    # input past extraction and into the specialist without a chance to
    # populate facts first.
    return "specialist_call" if state.loai_yeu_cau == "tra_cuu" else "extract_narrative_facts"


def build_phase10_intake_graph(
    specialist_runtime: SpecialistRuntime,
    intake_runtime: IntakeClassifierRuntime,
    extractor_runtime: NarrativeFactExtractionRuntime,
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
        "extract_narrative_facts",
        _make_extract_narrative_facts(extractor_runtime, cache_mode=cache_mode),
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
        _loai_yeu_cau_route_10,
        {
            "specialist_call": "specialist_call",
            "extract_narrative_facts": "extract_narrative_facts",
        },
    )
    graph.add_edge("extract_narrative_facts", "specialist_call")
    graph.add_conditional_edges(
        "specialist_call",
        _gather_route,
        {"intake_clarify": "intake_clarify", END: END},
    )
    graph.add_edge("intake_clarify", "specialist_call")
    return graph.compile(checkpointer=checkpointer)
