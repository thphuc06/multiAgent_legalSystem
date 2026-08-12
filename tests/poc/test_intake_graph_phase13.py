"""Scripted graph tests for the Phase 13 bounded labor Intake sufficiency
component (`build_phase13_sufficiency_graph`). No live Ollama/Neo4j calls --
the runtime is a duck-typed scripted double, mirroring
`test_intake_graph_phase12.py`'s `ScriptedCaseContextRuntime` pattern."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command
from legal_poc.case_file_models import AsOfDates, CaseContextExtraction, Party
from legal_poc.intake_graph_phase13 import (
    build_phase13_full_graph,
    build_phase13_sufficiency_graph,
)
from legal_poc.sufficiency_models import (
    IntakeFactEvidence,
    Phase13CaseState,
    Phase13Config,
    Phase13GateConfig,
    Phase13InputContract,
    Phase13PromptConfig,
    SufficiencyChecklist,
    SufficiencyChecklistCatalog,
    SufficiencyChecklistItem,
)
from test_intake_graph import _du_output
from test_intake_graph_phase9 import ScriptedIntakeClassifierRuntime
from test_intake_graph_phase10 import ScriptedNarrativeFactExtractionRuntime
from test_intake_graph_phase11 import ScriptedQuestionRewriteRuntime
from test_intake_graph_phase12 import ScriptedCaseContextRuntime, _RequestCapturingRuntime


def _item(
    fact_key: str, *, weight: float = 1, blocking: bool = True, priority: int = 10
) -> SufficiencyChecklistItem:
    return SufficiencyChecklistItem(
        fact_key=fact_key,
        value_type="categorical",
        allowed_values=["a", "b"],
        weight=weight,
        blocking=blocking,
        askable=True,
        priority=priority,
        cau_hoi=f"Câu hỏi cho {fact_key}?",
        vi_sao_hoi="Vì lý do kiểm thử.",
        owner_ids=["khoan:dieu:139264:main:34:1"],
        provenance="test",
        review_status="approved",
    )


def _catalog() -> SufficiencyChecklistCatalog:
    # 4 items total across 2 checklists, batch_size=3: the first batch
    # cannot fit everything, forcing a genuine second round in the
    # two-batch test below.
    return SufficiencyChecklistCatalog(
        schema_version="1.0",
        catalog_version="test",
        domain="lao_dong",
        independent_legal_signoff=False,
        review_method="test",
        checklists=[
            SufficiencyChecklist(
                checklist_id="c1",
                issue_description="d1",
                scope_note="s1",
                items=[
                    _item("fact_one", weight=2, blocking=True, priority=5),
                    _item("fact_two", weight=1, blocking=False, priority=10),
                ],
            ),
            SufficiencyChecklist(
                checklist_id="c2",
                issue_description="d2",
                scope_note="s2",
                items=[
                    _item("fact_three", weight=1, blocking=True, priority=5),
                    _item("fact_four", weight=1, blocking=False, priority=20),
                ],
            ),
        ],
    )


def _shared_fact_catalog() -> SufficiencyChecklistCatalog:
    """Mirrors the real severance-vs-job-loss shape: two checklists share
    one blocking fact, each restricted (via applicable_values) to a
    disjoint subset of that fact's allowed values."""

    ground_a = SufficiencyChecklistItem(
        fact_key="ground",
        value_type="categorical",
        allowed_values=["v1", "v2", "v3"],
        value_labels={"v1": "l1", "v2": "l2", "v3": "l3"},
        applicable_values=["v1", "v2"],
        weight=3,
        blocking=True,
        askable=True,
        priority=5,
        cau_hoi="Ground?",
        vi_sao_hoi="Vì lý do kiểm thử.",
        owner_ids=["khoan:dieu:139264:main:34:1"],
        provenance="test",
        review_status="approved",
    )
    ground_b = ground_a.model_copy(update={"applicable_values": ["v3"]})
    return SufficiencyChecklistCatalog(
        schema_version="1.0",
        catalog_version="test",
        domain="lao_dong",
        independent_legal_signoff=False,
        review_method="test",
        checklists=[
            SufficiencyChecklist(
                checklist_id="severance_like",
                issue_description="d1",
                scope_note="s1",
                items=[ground_a],
            ),
            SufficiencyChecklist(
                checklist_id="jobloss_like",
                issue_description="d2",
                scope_note="s2",
                items=[ground_b],
            ),
        ],
    )


def _config() -> Phase13Config:
    return Phase13Config(
        schema_version="1.0",
        rule_version="test",
        seed=1,
        generator_model="qwen3:8b",
        generator_digest="0" * 64,
        sufficiency_threshold=0.7,
        max_batch_size=3,
        max_initial_clarify_rounds=2,
        max_selected_checklists=3,
        explicit_unknown_markers=["không biết"],
        prompt=Phase13PromptConfig(
            version="test",
            checklist_selection_system="s",
            checklist_selection_instruction="i",
            fact_extraction_system="s",
            fact_extraction_instruction="i",
            answer_mapping_system="s",
            answer_mapping_instruction="i",
        ),
        gates=Phase13GateConfig(
            minimum_dev_fixtures=8,
            minimum_negative_fixtures=6,
            sealed_fixtures=4,
            required_dev_accuracy=1.0,
            required_negative_accuracy=1.0,
            required_sealed_accuracy=1.0,
            required_fresh_stability=1.0,
            sealed_execution_limit=1,
        ),
        input_contract=Phase13InputContract(
            phase12_run_sha256="0" * 64, phase12_dev_freeze_sha256="0" * 64
        ),
    )


class ScriptedSufficiencyRuntime:
    """A duck-typed double for `SufficiencyRuntime`. `map_answer_batch`
    interprets the *actual* resume answers (like the real
    `OllamaAnswerMapper`): a normalized-unknown marker or empty string maps
    to `None`; an exact allowed value maps to itself; anything else is an
    unmapped/injected answer and also becomes `None` (fail closed)."""

    def __init__(
        self,
        *,
        selection_result: tuple[list[str], bool],
        extraction_result: tuple[dict[str, IntakeFactEvidence], list[str]] | None = None,
        catalog: SufficiencyChecklistCatalog | None = None,
    ) -> None:
        self.catalog = catalog if catalog is not None else _catalog()
        self.config = _config()
        self._selection_result = selection_result
        self._extraction_result = extraction_result or ({}, [])
        self.select_calls: list[tuple[str, str, str]] = []
        self.extract_calls: list[tuple[str, list[str], str]] = []
        self.map_calls: list[tuple[list[str], str]] = []

    def select_checklists(
        self, *, question_of_user: str, narrative: str, cache_mode: str = "read_write"
    ) -> tuple[list[str], bool]:
        self.select_calls.append((question_of_user, narrative, cache_mode))
        return self._selection_result

    def extract_checklist_facts(
        self, *, narrative, contracts, existing_fact_evidence, cache_mode="read_write"
    ):
        self.extract_calls.append((narrative, sorted(contracts), cache_mode))
        return self._extraction_result

    def map_answer_batch(self, *, pending, answers, cache_mode="read_write"):
        self.map_calls.append((sorted(answers), cache_mode))
        result: dict[str, str | None] = {}
        for question in pending:
            raw = (answers.get(question.fact_key) or "").strip()
            if not raw or "không biết" in raw:
                result[question.fact_key] = None
            elif raw in question.allowed_values:
                result[question.fact_key] = raw
            else:
                result[question.fact_key] = None
        return result


def _base_state(**overrides: Any) -> Phase13CaseState:
    fields: dict[str, Any] = dict(
        case_id="p13case",
        question="Tôi bị cho thôi việc, tôi được trợ cấp gì?",
        domain="lao_dong",
        consultation_date="2026-08-02",
        loai_yeu_cau="vu_viec",
        narrative_raw="Tôi bị công ty cho thôi việc, tôi được trợ cấp gì?",
        question_of_user="Tôi được trợ cấp gì khi bị cho thôi việc?",
        as_of_dates=AsOfDates(su_viec=None, tu_van="2026-08-02"),
        intake_ready=True,
        intake_errors=[],
        intake_domain_hint="lao_dong",
    )
    fields.update(overrides)
    return Phase13CaseState(**fields)


def _cfg(case_id: str) -> dict[str, Any]:
    return {"configurable": {"thread_id": case_id}}


def _evidence(fact_key: str, value: str) -> IntakeFactEvidence:
    return IntakeFactEvidence(
        fact_key=fact_key,
        value=value,
        resolution="known",
        origin="narrative",
        source_quote="quote",
    )


def test_tra_cuu_makes_zero_calls_and_never_interrupts() -> None:
    runtime = ScriptedSufficiencyRuntime(selection_result=([], False))
    graph = build_phase13_sufficiency_graph(runtime, checkpointer=InMemorySaver())
    state = _base_state(case_id="tra1", loai_yeu_cau="tra_cuu", intake_ready=True)
    result = graph.invoke(state, config=_cfg("tra1"))
    assert runtime.select_calls == []
    assert result["sufficiency_status"] == "NOT_APPLICABLE_TRA_CUU"
    assert result["sufficiency_score"] == {}
    assert result["intake_ready"] is True


def test_phase12_blocked_state_short_circuits() -> None:
    runtime = ScriptedSufficiencyRuntime(selection_result=([], False))
    graph = build_phase13_sufficiency_graph(runtime, checkpointer=InMemorySaver())
    state = _base_state(
        case_id="blocked1",
        intake_ready=False,
        intake_errors=["missing_party_for_vu_viec"],
    )
    result = graph.invoke(state, config=_cfg("blocked1"))
    assert runtime.select_calls == []
    assert result["intake_ready"] is False
    assert result["intake_errors"] == ["missing_party_for_vu_viec"]


def test_already_sufficient_narrative_no_interrupt() -> None:
    runtime = ScriptedSufficiencyRuntime(
        selection_result=(["c1", "c2"], True),
        extraction_result=(
            {
                "fact_one": _evidence("fact_one", "a"),
                "fact_two": _evidence("fact_two", "a"),
                "fact_three": _evidence("fact_three", "a"),
            },
            [],
        ),
    )
    graph = build_phase13_sufficiency_graph(runtime, checkpointer=InMemorySaver())
    state = _base_state(case_id="suff1")
    result = graph.invoke(state, config=_cfg("suff1"))
    assert result["sufficiency_status"] == "SUFFICIENT"
    assert result["intake_ready"] is True
    assert result["initial_clarify_rounds"] == 0
    assert result["pending_initial_questions"] == []


def test_shared_fact_checklist_selection_narrows_after_extraction() -> None:
    """Reproduces and proves the fix for a confirmed live bug: the
    checklist-selection model picked only "jobloss_like" for a narrative
    whose ground later resolves to a severance_like-only value (mirrors
    Dieu 34 Khoan 8 disciplinary dismissal being misrouted to the job-loss
    checklist). Code-level expand/narrow, not the model's guess, must be
    what determines the final selected checklist."""

    runtime = ScriptedSufficiencyRuntime(
        selection_result=(["jobloss_like"], True),
        extraction_result=({"ground": _evidence("ground", "v1")}, []),
        catalog=_shared_fact_catalog(),
    )
    graph = build_phase13_sufficiency_graph(runtime, checkpointer=InMemorySaver())
    state = _base_state(case_id="shared_fact1")
    result = graph.invoke(state, config=_cfg("shared_fact1"))
    assert result["selected_checklist_ids"] == ["severance_like"]
    assert result["sufficiency_status"] == "SUFFICIENT"


def test_shared_fact_checklist_selection_keeps_both_when_unresolved() -> None:
    runtime = ScriptedSufficiencyRuntime(
        selection_result=(["severance_like"], True),
        extraction_result=({}, []),
        catalog=_shared_fact_catalog(),
    )
    graph = build_phase13_sufficiency_graph(runtime, checkpointer=InMemorySaver())
    state = _base_state(case_id="shared_fact2")
    paused = graph.invoke(state, config=_cfg("shared_fact2"))
    assert "__interrupt__" in paused
    result = graph.invoke(
        Command(resume={"answers": {"ground": "không biết"}}),
        config=_cfg("shared_fact2"),
    )
    assert set(result["selected_checklist_ids"]) == {"severance_like", "jobloss_like"}
    assert result["sufficiency_status"] == "EXHAUSTED_WITH_GAPS"


def test_unresolved_checklist_selection_blocks() -> None:
    runtime = ScriptedSufficiencyRuntime(selection_result=([], False))
    graph = build_phase13_sufficiency_graph(runtime, checkpointer=InMemorySaver())
    state = _base_state(case_id="unresolved1")
    result = graph.invoke(state, config=_cfg("unresolved1"))
    assert result["sufficiency_status"] == "BLOCKED_CHECKLIST_UNRESOLVED"
    assert result["intake_ready"] is False
    assert "checklist_selection_unresolved" in result["sufficiency_warnings"]


def test_one_batch_interrupt_then_sufficient() -> None:
    # Only c2 selected: fact_three (blocking) + fact_four (non-blocking) --
    # both fit in one batch (size 3), so a single round suffices.
    runtime = ScriptedSufficiencyRuntime(selection_result=(["c2"], True))
    graph = build_phase13_sufficiency_graph(runtime, checkpointer=InMemorySaver())
    state = _base_state(case_id="batch1")
    paused = graph.invoke(state, config=_cfg("batch1"))
    assert "__interrupt__" in paused
    payload = paused["__interrupt__"][0].value
    asked_keys = {row["fact_key"] for row in payload["questions"]}
    assert asked_keys == {"fact_three", "fact_four"}
    result = graph.invoke(
        Command(resume={"answers": {"fact_three": "a", "fact_four": "a"}}),
        config=_cfg("batch1"),
    )
    assert result["sufficiency_status"] == "SUFFICIENT"
    assert result["initial_clarify_rounds"] == 1
    assert set(result["asked_initial_fact_keys"]) == {"fact_three", "fact_four"}
    assert len(runtime.map_calls) == 1


def test_two_batch_resolution() -> None:
    # All 4 items across both checklists: batch_size=3 forces round 1 to
    # cover the 2 blocking items + one optional one, leaving the last
    # optional item for round 2.
    runtime = ScriptedSufficiencyRuntime(selection_result=(["c1", "c2"], True))
    graph = build_phase13_sufficiency_graph(runtime, checkpointer=InMemorySaver())
    state = _base_state(case_id="twobatch1")
    paused = graph.invoke(state, config=_cfg("twobatch1"))
    assert "__interrupt__" in paused
    first_payload = paused["__interrupt__"][0].value
    first_keys = [row["fact_key"] for row in first_payload["questions"]]
    assert set(first_keys) == {"fact_one", "fact_three", "fact_two"}
    paused_again = graph.invoke(
        Command(
            resume={"answers": {"fact_one": "không biết", "fact_three": "a", "fact_two": "a"}}
        ),
        config=_cfg("twobatch1"),
    )
    assert "__interrupt__" in paused_again  # fact_four remains, one round left
    second_payload = paused_again["__interrupt__"][0].value
    second_keys = {row["fact_key"] for row in second_payload["questions"]}
    assert second_keys == {"fact_four"}
    assert "fact_one" not in second_keys  # explicit_unknown, never re-asked
    result = graph.invoke(
        Command(resume={"answers": {"fact_four": "a"}}), config=_cfg("twobatch1")
    )
    assert result["initial_clarify_rounds"] == 2
    assert result["sufficiency_status"] == "EXHAUSTED_WITH_GAPS"
    assert result["intake_ready"] is True
    assert "fact_one" in result["missing_decisive_facts"]
    assert "fact_one" in result["explicit_unknown_facts"]


def test_explicit_unknown_closes_with_gaps_and_assumptions() -> None:
    runtime = ScriptedSufficiencyRuntime(selection_result=(["c1"], True))
    graph = build_phase13_sufficiency_graph(runtime, checkpointer=InMemorySaver())
    state = _base_state(case_id="unknown1")
    graph.invoke(state, config=_cfg("unknown1"))
    result = graph.invoke(
        Command(resume={"answers": {"fact_one": "không biết", "fact_two": "không biết"}}),
        config=_cfg("unknown1"),
    )
    assert result["sufficiency_status"] == "EXHAUSTED_WITH_GAPS"
    assert "fact_one" in result["explicit_unknown_facts"]
    assert "Chưa xác định: Câu hỏi cho fact_one?" in result["intake_assumptions"]
    assert "Người dùng không biết: Câu hỏi cho fact_one?" in result["intake_assumptions"]
    assert "Người dùng không biết: Câu hỏi cho fact_two?" in result["intake_assumptions"]
    assert result["intake_ready"] is True


def test_stale_or_extra_answer_key_is_ignored() -> None:
    runtime = ScriptedSufficiencyRuntime(selection_result=(["c2"], True))
    graph = build_phase13_sufficiency_graph(runtime, checkpointer=InMemorySaver())
    state = _base_state(case_id="stale1")
    graph.invoke(state, config=_cfg("stale1"))
    result = graph.invoke(
        Command(
            resume={
                "answers": {
                    "fact_three": "a",
                    "fact_four": "a",
                    "injected_fact": "malicious_value",
                }
            }
        ),
        config=_cfg("stale1"),
    )
    assert "injected_fact" not in result["facts"]
    assert "injected_fact" not in result["fact_evidence"]


def test_known_fact_never_re_asked() -> None:
    runtime = ScriptedSufficiencyRuntime(
        selection_result=(["c2"], True),
        extraction_result=({"fact_three": _evidence("fact_three", "a")}, []),
    )
    graph = build_phase13_sufficiency_graph(runtime, checkpointer=InMemorySaver())
    state = _base_state(case_id="known1")
    paused = graph.invoke(state, config=_cfg("known1"))
    assert "__interrupt__" in paused
    payload = paused["__interrupt__"][0].value
    asked_keys = {row["fact_key"] for row in payload["questions"]}
    assert "fact_three" not in asked_keys  # already known from narrative extraction
    assert asked_keys == {"fact_four"}


def test_exactly_three_interrupt_call_sites() -> None:
    # 1 static-checklist site (`intake_initial_clarify`, reachable from both
    # `build_phase13_sufficiency_graph` and `build_phase13_full_graph`) + 2
    # Phase 13.3 grounded-dynamic-fallback sites (`dynamic_ask_disambiguation`,
    # `dynamic_ask_decisive`), reachable only from `build_phase13_full_graph`
    # -- the isolated sealed-promotion graph still has exactly one.
    source = Path("poc/src/legal_poc/intake_graph_phase13.py").read_text(encoding="utf-8")
    assert source.count("interrupt(") == 3


# ---------- non-gating full Phase 9-13 composition wiring ----------


def _full_config(case_id: str) -> dict[str, Any]:
    return {"configurable": {"thread_id": case_id}}


def test_full_composition_unresolved_classifier_never_reaches_sufficiency() -> None:
    sufficiency_runtime = ScriptedSufficiencyRuntime(selection_result=(["c1"], True))
    specialist_runtime = _RequestCapturingRuntime([_du_output(request_id="p13blocked")])
    graph = build_phase13_full_graph(
        specialist_runtime,
        ScriptedIntakeClassifierRuntime(decision=None),
        ScriptedNarrativeFactExtractionRuntime({}),
        ScriptedQuestionRewriteRuntime(cleaned=None),
        ScriptedCaseContextRuntime(
            CaseContextExtraction(parties=[Party(role="nguoi_lao_dong", la_user=True, mo_ta="Tôi")])
        ),
        sufficiency_runtime,
        checkpointer=InMemorySaver(),
        upstream_cache_mode="bypass",
        context_cache_mode="bypass",
        sufficiency_cache_mode="bypass",
    )
    result = graph.invoke(
        Phase13CaseState(
            case_id="p13blocked",
            question="Tôi cần hỏi luật.",
            domain="lao_dong",
            consultation_date="2026-08-02",
            loai_yeu_cau=None,
            intake_domain_hint="lao_dong",
        ),
        config=_full_config("p13blocked"),
    )
    assert result["intake_ready"] is False
    assert "loai_yeu_cau_unresolved" in result["intake_errors"]
    assert sufficiency_runtime.select_calls == []


def test_full_composition_tra_cuu_reaches_specialist_after_sufficiency_bypass() -> None:
    sufficiency_runtime = ScriptedSufficiencyRuntime(selection_result=(["c1"], True))
    specialist_runtime = _RequestCapturingRuntime([_du_output(request_id="p13traup")])
    graph = build_phase13_full_graph(
        specialist_runtime,
        ScriptedIntakeClassifierRuntime(decision="tra_cuu"),
        ScriptedNarrativeFactExtractionRuntime({}),
        ScriptedQuestionRewriteRuntime(cleaned=None),
        ScriptedCaseContextRuntime(CaseContextExtraction()),
        sufficiency_runtime,
        checkpointer=InMemorySaver(),
        upstream_cache_mode="bypass",
        context_cache_mode="bypass",
        sufficiency_cache_mode="bypass",
    )
    question = "Thời gian thử việc tối đa là bao lâu?"
    result = graph.invoke(
        Phase13CaseState(
            case_id="p13traup",
            question=question,
            domain="lao_dong",
            consultation_date="2026-08-02",
            loai_yeu_cau=None,
            intake_domain_hint="lao_dong",
        ),
        config=_full_config("p13traup"),
    )
    assert sufficiency_runtime.select_calls == []  # tra_cuu never runs checklist selection
    assert result["sufficiency_status"] == "NOT_APPLICABLE_TRA_CUU"
    assert result["intake_ready"] is True
    assert len(specialist_runtime.requests) == 1
