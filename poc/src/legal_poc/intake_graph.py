"""Phase 8 — bounded Intake/`intake_clarify` loop.

The first compiled LangGraph graph in this project. Wraps the already-sealed
Phase 7.7/7.8 `specialist_lao_dong` engine unchanged; this module adds only
the orchestration (pause-for-a-real-answer, resume, re-invoke) that Phase 7.8
deliberately left open. See `document/phase8-intake-clarify-loop-plan.md`.
"""

from __future__ import annotations

from typing import Any, Literal

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, StateGraph
from langgraph.types import interrupt

from legal_poc.intake_models import IntakeCaseState
from legal_poc.specialist_lao_dong import SpecialistRuntime
from legal_poc.specialist_models import SpecialistInput

MAX_CLARIFY_ROUNDS = 1


def _make_specialist_call(runtime: SpecialistRuntime, *, cache_mode: str):
    def specialist_call(state: IntakeCaseState) -> dict[str, Any]:
        request = SpecialistInput(
            request_id=state.case_id,
            question=state.question,
            domain=state.domain,
            as_of_date=state.as_of_date,
            facts=state.facts,
            specialist_contract_hash=runtime.runtime_contract_hash,
        )
        output = runtime.invoke(request, cache_mode=cache_mode)
        return {
            "latest_output": output.model_dump(mode="json"),
            "audit_log": [
                {
                    "node": "specialist_call",
                    "status": output.status,
                    "verdict_trace": output.verdict_trace,
                    "abstention_reason": output.abstention_reason,
                    "has_open_question": output.open_question is not None,
                }
            ],
        }

    return specialist_call


def _gather_route(state: IntakeCaseState) -> Literal["intake_clarify", "__end__"]:
    output = state.latest_output
    if (
        output is not None
        and output.get("open_question") is not None
        and state.clarify_rounds < MAX_CLARIFY_ROUNDS
    ):
        return "intake_clarify"
    return END


def _make_intake_clarify(runtime: SpecialistRuntime, *, cache_mode: str):
    def intake_clarify(state: IntakeCaseState) -> dict[str, Any]:
        output = state.latest_output
        assert output is not None and output.get("open_question") is not None
        oq = output["open_question"]
        # Nothing above this line has any side effect: LangGraph re-executes this
        # node from the start on resume, so only pure payload construction may
        # precede the interrupt call (agent-orchestration-spec.md §3's own rule).
        raw_answer = interrupt(
            {
                "fact_key": oq["fact_key"],
                "cau_hoi": oq["cau_hoi"],
                "vi_sao_hoi": oq["vi_sao_hoi"],
            }
        )
        # Phase 8.5: raw_answer is genuine free text; classify it against the
        # fact's closed fact_values rather than trusting it as an exact token.
        matched_value = runtime.classify_fact_value(
            fact_key=oq["fact_key"], raw_answer=raw_answer, cache_mode=cache_mode
        )
        updated_facts = dict(state.facts)
        if matched_value is not None:
            updated_facts[oq["fact_key"]] = matched_value
        return {
            "facts": updated_facts,
            "clarify_rounds": state.clarify_rounds + 1,
            "audit_log": [
                {
                    "node": "intake_clarify",
                    "fact_key": oq["fact_key"],
                    "resumed": True,
                    "raw_answer_classified": matched_value is not None,
                }
            ],
        }

    return intake_clarify


def build_intake_graph(
    runtime: SpecialistRuntime,
    *,
    checkpointer: BaseCheckpointSaver,
    cache_mode: str = "read_write",
):
    graph = StateGraph(IntakeCaseState)
    graph.add_node("specialist_call", _make_specialist_call(runtime, cache_mode=cache_mode))
    graph.add_node("intake_clarify", _make_intake_clarify(runtime, cache_mode=cache_mode))
    graph.set_entry_point("specialist_call")
    graph.add_conditional_edges(
        "specialist_call",
        _gather_route,
        {"intake_clarify": "intake_clarify", END: END},
    )
    graph.add_edge("intake_clarify", "specialist_call")
    return graph.compile(checkpointer=checkpointer)
