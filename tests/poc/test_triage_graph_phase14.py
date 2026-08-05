"""Scripted graph tests for Phase 14 Triage component graph (WP3)."""

from __future__ import annotations

from typing import Any

from langgraph.checkpoint.memory import InMemorySaver

from legal_poc.triage_graph_phase14 import build_phase14_triage_graph
from legal_poc.triage_models import (
    EmergencyCatalog,
    EmergencyCategory,
    EmergencyHotline,
    EmergencyMatch,
    Phase14CaseState,
    TriageRoutingEntry,
)


class ScriptedTriageRuntime:
    def __init__(
        self,
        *,
        emergency_match: EmergencyMatch | None = None,
        routing_result: tuple[list[TriageRoutingEntry], bool] | None = None,
    ) -> None:
        self.emergency_match = emergency_match
        self.routing_result = routing_result or (
            [
                TriageRoutingEntry(
                    domain="lao_dong",
                    muc_lien_quan="cao",
                    khia_canh="Trợ cấp thôi việc",
                )
            ],
            True,
        )
        self.check_emergency_calls: list[str] = []
        self.route_calls: list[tuple[str, str]] = []

    def check_emergency(self, text: str) -> EmergencyMatch | None:
        self.check_emergency_calls.append(text)
        return self.emergency_match

    def route_case_file(
        self, *, question_of_user: str, narrative_raw: str, cache_mode: str = "read_write"
    ) -> tuple[list[TriageRoutingEntry], bool]:
        self.route_calls.append((question_of_user, narrative_raw))
        return self.routing_result


def _base_state(question: str) -> Phase14CaseState:
    return Phase14CaseState(
        case_id="case14",
        question=question,
        domain="lao_dong",
        consultation_date="2026-08-03",
        loai_yeu_cau="vu_viec",
        question_of_user=question,
        narrative_raw=question,
        intake_ready=True,
        intake_errors=[],
        intake_domain_hint="lao_dong",
    )


def _cfg(case_id: str) -> dict[str, Any]:
    return {"configurable": {"thread_id": case_id}}


def test_emergency_match_halts_graph_immediately() -> None:
    match = EmergencyMatch(
        category_id="domestic_violence",
        display_name="Bạo lực gia đình",
        emergency_level="HIGH",
        matched_keyword="bạo hành gia đình",
        hotlines=[EmergencyHotline(number="111", label="111")],
    )
    runtime = ScriptedTriageRuntime(emergency_match=match)
    graph = build_phase14_triage_graph(runtime, checkpointer=InMemorySaver())

    state = _base_state("Tôi đang bị bạo hành gia đình dã dượi.")
    result = graph.invoke(state, config=_cfg("em1"))

    assert result["escalation"] == "EMERGENCY_DETECTED"
    assert result["emergency_details"]["category_id"] == "domestic_violence"
    assert result["routing"] == []
    assert runtime.route_calls == []  # LLM router skipped


def test_ordinary_question_routes_to_llm_router() -> None:
    runtime = ScriptedTriageRuntime(emergency_match=None)
    graph = build_phase14_triage_graph(runtime, checkpointer=InMemorySaver())

    state = _base_state("Tôi muốn xin nghỉ việc báo trước bao lâu?")
    result = graph.invoke(state, config=_cfg("ord1"))

    assert result.get("escalation") is None
    assert len(result["routing"]) == 1
    assert result["routing"][0]["domain"] == "lao_dong"
    assert len(runtime.route_calls) == 1


def test_unresolved_llm_router_sets_escalation() -> None:
    runtime = ScriptedTriageRuntime(
        emergency_match=None, routing_result=([], False)
    )
    graph = build_phase14_triage_graph(runtime, checkpointer=InMemorySaver())

    state = _base_state("Câu hỏi không rõ ràng")
    result = graph.invoke(state, config=_cfg("unres1"))

    assert result["escalation"] == "ROUTER_FAILED"
    assert "router_unresolved" in result["triage_warnings"]
    assert result["routing"] == []
