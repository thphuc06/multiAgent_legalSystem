from __future__ import annotations

from pathlib import Path
from typing import Any

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command
from legal_poc.intake_graph import build_intake_graph
from legal_poc.intake_models import IntakeCaseState
from legal_poc.specialist_models import (
    OpenQuestion,
    SpecialistIssue,
    SpecialistOutput,
)

FAKE_HASH = "a" * 64
CONTRACT_HASH = "b" * 64


def _du_output(*, request_id: str) -> SpecialistOutput:
    issue = SpecialistIssue(
        issue="q",
        citations=["evidence_01"],
        owner_ids=["khoan:dieu:139264:main:36:2"],
        application="a",
        conclusion="c",
        confidence=0.9,
        assumptions=[],
    )
    payload = {
        "schema_version": "1.0",
        "specialist_contract_hash": CONTRACT_HASH,
        "request": {
            "request_id": request_id,
            "question": "q",
            "domain": "lao_dong",
            "as_of_date": None,
            "facts": {},
            "specialist_contract_hash": CONTRACT_HASH,
        },
        "status": "ANSWERED",
        "issue": issue.model_dump(mode="json"),
        "abstention_reason": None,
        "verdict_trace": ["DU"],
        "open_question": None,
        "attempts": [],
        "model_calls": 2,
        "tool_calls": 1,
        "budget_compliant": True,
        "total_latency_ms": 1.0,
    }
    return SpecialistOutput(run_id=FAKE_HASH, result_sha256=FAKE_HASH, **payload)


def _thieu_fact_output(
    *, request_id: str, fact_key: str = "loai_hop_dong_lao_dong"
) -> SpecialistOutput:
    issue = SpecialistIssue(
        issue="q",
        citations=["evidence_01"],
        owner_ids=["khoan:dieu:139264:main:36:2"],
        application="a",
        conclusion="c",
        confidence=0.7,
        assumptions=[f"... {fact_key} ..."],
    )
    open_question = OpenQuestion(
        tu_agent="specialist_lao_dong",
        fact_key=fact_key,
        cau_hoi="Hợp đồng loại nào?",
        vi_sao_hoi="Vì luật phân biệt theo loại hợp đồng.",
        re_nhanh=True,
    )
    payload = {
        "schema_version": "1.0",
        "specialist_contract_hash": CONTRACT_HASH,
        "request": {
            "request_id": request_id,
            "question": "q",
            "domain": "lao_dong",
            "as_of_date": None,
            "facts": {},
            "specialist_contract_hash": CONTRACT_HASH,
        },
        "status": "ANSWERED",
        "issue": issue.model_dump(mode="json"),
        "abstention_reason": None,
        "verdict_trace": ["THIEU_FACT"],
        "open_question": open_question.model_dump(mode="json"),
        "attempts": [],
        "model_calls": 2,
        "tool_calls": 1,
        "budget_compliant": True,
        "total_latency_ms": 1.0,
    }
    return SpecialistOutput(run_id=FAKE_HASH, result_sha256=FAKE_HASH, **payload)


class ScriptedRuntime:
    """Duck-typed stand-in for SpecialistRuntime: the graph calls `.invoke(request)`,
    `.classify_fact_value(...)`, and reads `.runtime_contract_hash`.

    `fact_mapping`, if given, maps a raw free-text answer to the matched closed
    `fact_value` (or `None` for "could not classify"). If omitted, classification
    passes the raw answer through unchanged — the pre-Phase-8.5 harness shape,
    kept as the default so tests that don't care about classification itself
    don't need to configure it.
    """

    def __init__(
        self,
        outputs: list[SpecialistOutput],
        *,
        fact_mapping: dict[str, str | None] | None = None,
    ) -> None:
        self._outputs = outputs
        self._index = 0
        self.runtime_contract_hash = CONTRACT_HASH
        self.calls = 0
        self._fact_mapping = fact_mapping
        self.classify_calls: list[tuple[str, str]] = []

    def invoke(self, request: Any, cache_mode: str = "read_write") -> SpecialistOutput:
        self.calls += 1
        output = self._outputs[min(self._index, len(self._outputs) - 1)]
        self._index += 1
        return output

    def classify_fact_value(
        self, *, fact_key: str, raw_answer: str, cache_mode: str = "read_write"
    ) -> str | None:
        self.classify_calls.append((fact_key, raw_answer))
        if self._fact_mapping is not None:
            return self._fact_mapping.get(raw_answer)
        return raw_answer


def _config(case_id: str) -> dict[str, Any]:
    return {"configurable": {"thread_id": case_id}}


def test_no_open_question_completes_in_one_shot() -> None:
    runtime = ScriptedRuntime([_du_output(request_id="case1")])
    graph = build_intake_graph(runtime, checkpointer=InMemorySaver())
    state = IntakeCaseState(case_id="case1", question="q", domain="lao_dong")
    result = graph.invoke(state, config=_config("case1"))
    assert result["latest_output"]["status"] == "ANSWERED"
    assert result["latest_output"]["verdict_trace"] == ["DU"]
    assert runtime.calls == 1


def test_open_question_pauses_then_resumes_to_du() -> None:
    raw_answer = "hợp đồng của tôi không ghi ngày kết thúc"
    runtime = ScriptedRuntime(
        [
            _thieu_fact_output(request_id="case2"),
            _du_output(request_id="case2"),
        ],
        fact_mapping={raw_answer: "khong_xac_dinh_thoi_han"},
    )
    graph = build_intake_graph(runtime, checkpointer=InMemorySaver())
    state = IntakeCaseState(case_id="case2", question="q", domain="lao_dong")
    first = graph.invoke(state, config=_config("case2"))
    assert "__interrupt__" in first
    payload = first["__interrupt__"][0].value
    assert payload["fact_key"] == "loai_hop_dong_lao_dong"
    assert runtime.calls == 1

    resumed = graph.invoke(Command(resume=raw_answer), config=_config("case2"))
    assert resumed["latest_output"]["status"] == "ANSWERED"
    assert resumed["latest_output"]["verdict_trace"] == ["DU"]
    assert resumed["facts"] == {"loai_hop_dong_lao_dong": "khong_xac_dinh_thoi_han"}
    assert resumed["clarify_rounds"] == 1
    assert runtime.calls == 2
    assert runtime.classify_calls == [("loai_hop_dong_lao_dong", raw_answer)]


def test_unclear_free_text_leaves_fact_unset_and_still_consumes_round() -> None:
    raw_answer = "tôi không chắc lắm"
    runtime = ScriptedRuntime(
        [
            _thieu_fact_output(request_id="case4"),
            _thieu_fact_output(request_id="case4"),
        ],
        fact_mapping={raw_answer: None},
    )
    graph = build_intake_graph(runtime, checkpointer=InMemorySaver())
    state = IntakeCaseState(case_id="case4", question="q", domain="lao_dong")
    first = graph.invoke(state, config=_config("case4"))
    assert "__interrupt__" in first

    resumed = graph.invoke(Command(resume=raw_answer), config=_config("case4"))
    # Classification could not confidently map the answer: the fact stays
    # unset (same shape as "never answered"), but the one allowed clarify
    # round is still consumed, so gather must route to END, not ask again.
    assert "__interrupt__" not in resumed
    assert resumed["facts"] == {}
    assert resumed["clarify_rounds"] == 1
    assert runtime.calls == 2


def test_clarify_round_cap_never_asks_twice() -> None:
    always_thieu_fact = [
        _thieu_fact_output(request_id="case3"),
        _thieu_fact_output(request_id="case3"),
        _thieu_fact_output(request_id="case3"),
    ]
    runtime = ScriptedRuntime(always_thieu_fact)
    graph = build_intake_graph(runtime, checkpointer=InMemorySaver())
    state = IntakeCaseState(case_id="case3", question="q", domain="lao_dong")
    first = graph.invoke(state, config=_config("case3"))
    assert "__interrupt__" in first

    resumed = graph.invoke(Command(resume="vinh_vien"), config=_config("case3"))
    # Second specialist_call still returns THIEU_FACT (scripted), but
    # clarify_rounds is now 1 == MAX_CLARIFY_ROUNDS, so gather must route to
    # END rather than asking a second time.
    assert "__interrupt__" not in resumed
    assert resumed["clarify_rounds"] == 1
    assert runtime.calls == 2


def test_intake_clarify_has_exactly_one_interrupt_call_site() -> None:
    source = Path("poc/src/legal_poc/intake_graph.py").read_text(encoding="utf-8")
    assert source.count("interrupt(") == 1


def test_intake_source_has_no_phase8_5_gold_literal() -> None:
    import yaml

    gold = yaml.safe_load(
        Path("poc/gold/phase8_5_free_text_fact_mapping.yaml").read_text(encoding="utf-8")
    )
    sources = "\n".join(
        Path(p).read_text(encoding="utf-8")
        for p in (
            "poc/src/legal_poc/intake_graph.py",
            "poc/src/legal_poc/intake_eval.py",
            "poc/src/legal_poc/specialist_lao_dong.py",
        )
    )
    for fixture in gold["fixtures"]:
        assert fixture["fixture_id"] not in sources
        if fixture.get("resume_value"):
            assert fixture["resume_value"] not in sources
        if fixture.get("expected_owner_id"):
            assert fixture["expected_owner_id"] not in sources


def test_nothing_precedes_interrupt_in_intake_clarify_body() -> None:
    source = Path("poc/src/legal_poc/intake_graph.py").read_text(encoding="utf-8")
    start = source.index("def intake_clarify")
    body = source[start : source.index("interrupt(", start)]
    # Only comments, an assert on already-validated state, and pure local
    # variable construction may precede interrupt() — no tool/model calls,
    # no writes.
    forbidden = ("runtime.", ".invoke(", "write_json", "open(")
    for token in forbidden:
        assert token not in body, f"side-effect-looking token before the interrupt call: {token}"
