"""Phase 14 Case File Triage / Router graph.

``build_phase14_triage_graph`` is the isolated promotion target: a closed
Case File (post-Phase 13) enters emergency check -> LLM router -> END.
"""

from __future__ import annotations

from typing import Any, Literal

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, StateGraph

from legal_poc.triage_models import Phase14CaseState
from legal_poc.triage_runtime import TriageRuntime


def _make_check_emergency(runtime: TriageRuntime):
    def check_emergency(state: Phase14CaseState) -> dict[str, Any]:
        text_to_check = f"{state.question_of_user}\n{state.narrative_raw or ''}"
        match = runtime.check_emergency(text_to_check)
        if match is not None:
            return {
                "escalation": "EMERGENCY_DETECTED",
                "emergency_details": match.model_dump(mode="json"),
                "audit_log": [
                    {
                        "node": "check_emergency",
                        "emergency_detected": True,
                        "category_id": match.category_id,
                        "emergency_level": match.emergency_level,
                    }
                ],
            }
        return {
            "audit_log": [
                {
                    "node": "check_emergency",
                    "emergency_detected": False,
                }
            ],
        }

    return check_emergency


def _make_run_llm_router(runtime: TriageRuntime, *, cache_mode: str):
    def run_llm_router(state: Phase14CaseState) -> dict[str, Any]:
        if state.escalation == "EMERGENCY_DETECTED":
            return {
                "audit_log": [
                    {
                        "node": "run_llm_router",
                        "skipped": True,
                        "reason": "emergency_detected",
                    }
                ],
            }

        entries, resolved = runtime.route_case_file(
            question_of_user=state.question_of_user,
            narrative_raw=state.narrative_raw or state.question_of_user,
            cache_mode=cache_mode,
        )

        warnings = list(state.triage_warnings)
        if not resolved:
            warnings.append("router_unresolved")
            return {
                "escalation": "ROUTER_FAILED",
                "triage_warnings": warnings,
                "audit_log": [
                    {
                        "node": "run_llm_router",
                        "resolved": False,
                    }
                ],
            }

        return {
            "routing": [entry.model_dump(mode="json") for entry in entries],
            "audit_log": [
                {
                    "node": "run_llm_router",
                    "resolved": True,
                    "routing_count": len(entries),
                    "domains": [e.domain for e in entries],
                }
            ],
        }

    return run_llm_router


def _triage_entry_route(
    state: Phase14CaseState,
) -> Literal["run_llm_router", "__end__"]:
    if state.escalation == "EMERGENCY_DETECTED":
        return END
    return "run_llm_router"


def build_phase14_triage_graph(
    runtime: TriageRuntime,
    *,
    checkpointer: BaseCheckpointSaver,
    cache_mode: str = "read_write",
):
    """Compile the isolated Phase 14 component graph."""

    graph = StateGraph(Phase14CaseState)
    graph.add_node("check_emergency", _make_check_emergency(runtime))
    graph.add_node(
        "run_llm_router", _make_run_llm_router(runtime, cache_mode=cache_mode)
    )

    graph.set_entry_point("check_emergency")
    graph.add_conditional_edges(
        "check_emergency",
        _triage_entry_route,
        {
            "run_llm_router": "run_llm_router",
            END: END,
        },
    )
    graph.add_edge("run_llm_router", END)

    return graph.compile(checkpointer=checkpointer)
