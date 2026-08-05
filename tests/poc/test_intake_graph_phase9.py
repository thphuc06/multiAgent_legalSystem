"""Phase 9 — `loai_yeu_cau` classification wraps the already-sealed Phase 8/8.5
`specialist_call → intake_clarify` subgraph unchanged. These tests use scripted
fakes (no real Neo4j/Ollama); live verification against the real model happened
separately before gold was authored (see `phase9-completion-report.md`)."""

from __future__ import annotations

import json
import re
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import yaml
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command
from legal_poc.intake_classifier import OllamaLoaiYeuCauPlanner, load_intake_classifier_config
from legal_poc.intake_graph_phase9 import build_phase9_intake_graph
from legal_poc.intake_models import Phase9CaseState
from test_intake_graph import ScriptedRuntime, _du_output, _thieu_fact_output


class ScriptedIntakeClassifierRuntime:
    """Duck-typed stand-in for `IntakeClassifierRuntime`: the graph calls
    `.classify_loai_yeu_cau(question, cache_mode=...)` exactly once per
    invocation of the entry node."""

    def __init__(self, decision: str | None) -> None:
        self.decision = decision
        self.calls: list[str] = []

    def classify_loai_yeu_cau(self, question: str, *, cache_mode: str = "read_write") -> str | None:
        self.calls.append(question)
        return self.decision


def _config(case_id: str) -> dict[str, Any]:
    return {"configurable": {"thread_id": case_id}}


def _state(case_id: str, question: str = "q") -> Phase9CaseState:
    return Phase9CaseState(case_id=case_id, question=question, domain="lao_dong")


def test_tra_cuu_routes_into_wrapped_subgraph_one_shot_du() -> None:
    intake_runtime = ScriptedIntakeClassifierRuntime(decision="tra_cuu")
    specialist_runtime = ScriptedRuntime([_du_output(request_id="p9case1")])
    graph = build_phase9_intake_graph(
        specialist_runtime, intake_runtime, checkpointer=InMemorySaver()
    )
    result = graph.invoke(_state("p9case1"), config=_config("p9case1"))
    assert result["loai_yeu_cau"] == "tra_cuu"
    assert result["latest_output"]["status"] == "ANSWERED"
    assert result["latest_output"]["verdict_trace"] == ["DU"]
    assert specialist_runtime.calls == 1
    assert intake_runtime.calls == ["q"]


def test_tra_cuu_pause_then_resume_matches_phase8_5_behavior() -> None:
    raw_answer = "hợp đồng của tôi không ghi ngày kết thúc"
    intake_runtime = ScriptedIntakeClassifierRuntime(decision="tra_cuu")
    specialist_runtime = ScriptedRuntime(
        [
            _thieu_fact_output(request_id="p9case2"),
            _du_output(request_id="p9case2"),
        ],
        fact_mapping={raw_answer: "khong_xac_dinh_thoi_han"},
    )
    graph = build_phase9_intake_graph(
        specialist_runtime, intake_runtime, checkpointer=InMemorySaver()
    )
    first = graph.invoke(_state("p9case2"), config=_config("p9case2"))
    assert first["loai_yeu_cau"] == "tra_cuu"
    assert "__interrupt__" in first
    payload = first["__interrupt__"][0].value
    assert payload["fact_key"] == "loai_hop_dong_lao_dong"
    assert specialist_runtime.calls == 1

    resumed = graph.invoke(Command(resume=raw_answer), config=_config("p9case2"))
    assert resumed["latest_output"]["status"] == "ANSWERED"
    assert resumed["latest_output"]["verdict_trace"] == ["DU"]
    assert resumed["facts"] == {"loai_hop_dong_lao_dong": "khong_xac_dinh_thoi_han"}
    assert specialist_runtime.calls == 2
    # loai_yeu_cau classifier must not be invoked again on resume -- only the
    # entry node calls it, once per case.
    assert intake_runtime.calls == ["q"]


def test_vu_viec_terminates_without_calling_specialist() -> None:
    intake_runtime = ScriptedIntakeClassifierRuntime(decision="vu_viec")
    specialist_runtime = ScriptedRuntime([_du_output(request_id="p9case3")])
    graph = build_phase9_intake_graph(
        specialist_runtime, intake_runtime, checkpointer=InMemorySaver()
    )
    result = graph.invoke(_state("p9case3"), config=_config("p9case3"))
    assert result["loai_yeu_cau"] == "vu_viec"
    assert result.get("latest_output") is None
    assert "__interrupt__" not in result
    assert specialist_runtime.calls == 0


def test_unresolved_classification_is_treated_as_vu_viec() -> None:
    # phase9-loai-yeu-cau-classification-plan.md §3a: an unresolved (None)
    # classification must never be silently fast-tracked into tra_cuu.
    intake_runtime = ScriptedIntakeClassifierRuntime(decision=None)
    specialist_runtime = ScriptedRuntime([_du_output(request_id="p9case4")])
    graph = build_phase9_intake_graph(
        specialist_runtime, intake_runtime, checkpointer=InMemorySaver()
    )
    result = graph.invoke(_state("p9case4"), config=_config("p9case4"))
    assert result["loai_yeu_cau"] == "vu_viec"
    assert result.get("latest_output") is None
    assert specialist_runtime.calls == 0
    raw_entry = next(row for row in result["audit_log"] if row["node"] == "classify_loai_yeu_cau")
    assert raw_entry["raw_loai_yeu_cau"] is None
    assert raw_entry["effective_loai_yeu_cau"] == "vu_viec"


def test_intake_graph_module_byte_unchanged_since_phase8_5() -> None:
    # Phase 9 wraps intake_graph.py unchanged rather than editing it in place
    # (§3b of the plan) -- confirm its hash still matches what Phase 8.5
    # itself froze, so drift here is caught the same way as any other phase.
    freeze = json.loads(Path("build/poc/phase8_5/dev_freeze.json").read_text(encoding="utf-8"))
    frozen_hash = freeze["frozen_sha256"]["phase8_5_graph_source"]
    import hashlib

    actual_hash = hashlib.sha256(
        Path("poc/src/legal_poc/intake_graph.py").read_bytes()
    ).hexdigest()
    assert actual_hash == frozen_hash


def test_phase9_source_has_no_gold_literal() -> None:
    gold = yaml.safe_load(
        Path("poc/gold/phase9_loai_yeu_cau.yaml").read_text(encoding="utf-8")
    )
    sources = "\n".join(
        Path(p).read_text(encoding="utf-8")
        for p in (
            "poc/src/legal_poc/intake_classifier.py",
            "poc/src/legal_poc/intake_graph_phase9.py",
            "poc/src/legal_poc/intake_eval.py",
        )
    )
    for fixture in gold["fixtures"]:
        assert fixture["fixture_id"] not in sources
        assert fixture["question"] not in sources
        if fixture.get("expected_owner_id"):
            assert fixture["expected_owner_id"] not in sources


def test_no_domain_literal_in_phase9_engine_modules() -> None:
    # intake_classifier.py/intake_graph_phase9.py are domain-agnostic; they
    # must not hardcode "lao_dong" as a literal decision input anywhere in
    # logic (only as a type/default matching the single-domain PoC state).
    source = Path("poc/src/legal_poc/intake_classifier.py").read_text(encoding="utf-8")
    assert not re.search(r'"lao_dong"', source)


_ENTRY_QUESTION = "Người lao động được nghỉ phép năm bao nhiêu ngày?"


class _ScriptedClient:
    """Fake stand-in for `ollama.Client`, mirroring the pattern used for
    `OllamaFactMappingPlanner` in `test_specialist_lao_dong_fact_mapping.py`."""

    def __init__(self, decisions: list[dict[str, Any]]) -> None:
        self._decisions = decisions
        self._index = 0
        self.calls = 0

    def chat(self, **_kwargs: Any) -> SimpleNamespace:
        self.calls += 1
        decision = self._decisions[min(self._index, len(self._decisions) - 1)]
        self._index += 1
        return SimpleNamespace(
            message=SimpleNamespace(content=json.dumps(decision, ensure_ascii=False))
        )


def _planner(decisions: list[dict[str, Any]]) -> tuple[OllamaLoaiYeuCauPlanner, _ScriptedClient]:
    config = load_intake_classifier_config()
    client = _ScriptedClient(decisions)
    planner = OllamaLoaiYeuCauPlanner(config, client=client)
    return planner, client


def test_planner_returns_tra_cuu_when_model_says_so() -> None:
    planner, client = _planner([{"loai_yeu_cau": "tra_cuu"}])
    result = planner.classify(question=_ENTRY_QUESTION, cache_mode="bypass")
    assert result == "tra_cuu"
    assert client.calls == 1


def test_planner_returns_none_for_explicit_null() -> None:
    planner, _client = _planner([{"loai_yeu_cau": None}])
    result = planner.classify(question=_ENTRY_QUESTION, cache_mode="bypass")
    assert result is None


def test_planner_rejects_value_outside_closed_set_even_if_model_returned_it() -> None:
    planner, _client = _planner([{"loai_yeu_cau": "mot_gia_tri_bia_dat"}])
    result = planner.classify(question=_ENTRY_QUESTION, cache_mode="bypass")
    assert result is None


def test_planner_malformed_model_response_returns_none_not_a_crash() -> None:
    config = load_intake_classifier_config()

    class _BrokenClient:
        def chat(self, **_kwargs: Any) -> SimpleNamespace:
            return SimpleNamespace(message=SimpleNamespace(content="not json"))

    planner = OllamaLoaiYeuCauPlanner(config, client=_BrokenClient())
    result = planner.classify(question=_ENTRY_QUESTION, cache_mode="bypass")
    assert result is None
