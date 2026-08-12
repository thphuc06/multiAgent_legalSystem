from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from legal_poc.io_utils import load_yaml
from legal_poc.llm_backend import DeepSeekCallOutcome
from legal_poc.phase15_6_issue_inventory_extractor import (
    R2_CONFIG_PATH,
    R2IssueInventoryShadowExtractor,
    issue_inventory_json_schema,
    load_r2_extractor_config,
    normalize_unique_exact_spans,
)
from legal_poc.phase15_6_models import IssueInventory
from legal_poc.phase15_issue_inventory import load_phase15_6_config

DIAGNOSTIC_DATASET_PATH = Path(
    "poc/gold/phase15_6_r2_engineering_diagnostic.yaml"
)


def _span(source: str, text: str, *, occurrence: int = 0) -> dict[str, Any]:
    start = -1
    cursor = 0
    for _ in range(occurrence + 1):
        start = source.index(text, cursor)
        cursor = start + len(text)
    return {"start": start, "end": start + len(text), "text": text}


def _valid_payload(
    *,
    case_id: str = "case_r2_shadow",
    role_id: str = "organization_alpha",
    action_id: str = "withhold_payment",
) -> dict[str, Any]:
    narrative = (
        "Tổ chức Alpha đã chậm thanh toán cho An. "
        "An hỏi có được yêu cầu thanh toán không."
    )
    return {
        "schema_version": "1.0",
        "case_id": case_id,
        "narrative": narrative,
        "issues": [
            {
                "issue_id": "issue_01",
                "source_spans": [_span(narrative, narrative)],
                "topic_id": "payment_delay",
                "entities": [
                    {
                        "entity_id": "entity_01",
                        "role_id": role_id,
                        "surface_spans": [_span(narrative, "Tổ chức Alpha")],
                    },
                    {
                        "entity_id": "entity_02",
                        "role_id": "person_an",
                        "surface_spans": [_span(narrative, "An")],
                    },
                ],
                "events": [
                    {
                        "event_id": "event_01",
                        "actor_entity_id": "entity_01",
                        "affected_entity_ids": ["entity_02"],
                        "action_id": action_id,
                        "action_span": _span(narrative, "chậm thanh toán"),
                        "status": "occurred",
                        "status_span": _span(narrative, "đã"),
                    }
                ],
                "question_span": _span(
                    narrative, "An hỏi có được yêu cầu thanh toán không"
                ),
                "question_target_event_ids": ["event_01"],
                "requested_remedies": [
                    {
                        "remedy_id": "request_payment",
                        "source_span": _span(narrative, "yêu cầu thanh toán"),
                        "target_event_ids": ["event_01"],
                    }
                ],
            }
        ],
        "injection_tainted_spans": [],
        "runtime_authorization": False,
        "sealed_actions_available": False,
    }


def _outcome(
    status: str,
    *,
    decision: dict[str, Any] | None = None,
) -> DeepSeekCallOutcome:
    return DeepSeekCallOutcome(
        model="diagnostic-model",
        cache_kind="phase15_6_r2_issue_inventory",
        status=status,
        request_sha256="a" * 64,
        response_content_sha256="b" * 64 if decision is not None else None,
        attempts=1,
        http_status_codes=[] if status != "HTTP_ERROR" else [503],
        latency_ms=12.5,
        cache_hit=status == "CACHE_HIT",
        fallback_recommended=status not in {"SUCCESS", "CACHE_HIT"},
        decision=decision,
    )


def _provider(outcome: DeepSeekCallOutcome) -> Callable[..., DeepSeekCallOutcome]:
    def call(**_kwargs: Any) -> DeepSeekCallOutcome:
        return outcome

    return call


def test_success_uses_exact_r1_schema_and_exposes_no_authority(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("LLM_BACKEND", "deepseek")
    payload = _valid_payload()
    observed: dict[str, Any] = {}

    def provider(**kwargs: Any) -> DeepSeekCallOutcome:
        observed.update(kwargs)
        return _outcome("SUCCESS", decision=payload)

    result = R2IssueInventoryShadowExtractor(provider_call=provider).extract(
        case_id=payload["case_id"],
        narrative=payload["narrative"],
        cache_mode="bypass",
    )

    assert result.status == "SUCCESS"
    assert isinstance(result.inventory, IssueInventory)
    assert observed["schema"] == IssueInventory.model_json_schema()
    assert observed["schema"] == issue_inventory_json_schema()
    assert observed["cache_mode"] == "bypass"
    assert result.runtime_authorization is False
    assert result.sealed_actions_available is False
    assert result.search_validation_consumed is False
    assert result.provider_trace is not None
    assert result.provider_trace.fallback_allowed is False
    assert payload["narrative"] not in result.provider_trace.model_dump_json()


def test_cache_hit_is_a_distinct_typed_success(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("LLM_BACKEND", "deepseek")
    payload = _valid_payload()
    result = R2IssueInventoryShadowExtractor(
        provider_call=_provider(_outcome("CACHE_HIT", decision=payload))
    ).extract(case_id=payload["case_id"], narrative=payload["narrative"])
    assert result.status == "CACHE_HIT"
    assert result.inventory is not None


@pytest.mark.parametrize(
    ("provider_status", "expected"),
    [
        ("TRANSPORT_ERROR", "TRANSPORT_ERROR"),
        ("HTTP_ERROR", "TRANSPORT_ERROR"),
        ("SCHEMA_INVALID", "SCHEMA_INVALID"),
        ("INVALID_JSON", "SCHEMA_INVALID"),
        ("NON_OBJECT_JSON", "SCHEMA_INVALID"),
        ("INVALID_RESPONSE", "SCHEMA_INVALID"),
        ("UNAVAILABLE", "CONFIG_ERROR"),
    ],
)
def test_provider_failures_map_to_the_six_r2_outcomes(
    monkeypatch: pytest.MonkeyPatch,
    provider_status: str,
    expected: str,
) -> None:
    monkeypatch.setenv("LLM_BACKEND", "deepseek")
    payload = _valid_payload()
    result = R2IssueInventoryShadowExtractor(
        provider_call=_provider(_outcome(provider_status))
    ).extract(case_id=payload["case_id"], narrative=payload["narrative"])
    assert result.status == expected
    assert result.inventory is None


def test_environment_selected_ollama_is_a_config_error_without_provider_call(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("LLM_BACKEND", "ollama")
    calls = 0

    def forbidden_provider(**_kwargs: Any) -> DeepSeekCallOutcome:
        nonlocal calls
        calls += 1
        raise AssertionError("provider must not be called")

    payload = _valid_payload()
    result = R2IssueInventoryShadowExtractor(
        provider_call=forbidden_provider
    ).extract(case_id=payload["case_id"], narrative=payload["narrative"])
    assert result.status == "CONFIG_ERROR"
    assert result.defect_codes == ["DEEPSEEK_ONLY_MEASUREMENT_REQUIRED"]
    assert calls == 0


def test_invalid_environment_backend_fails_closed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("LLM_BACKEND", "automatic")
    payload = _valid_payload()
    result = R2IssueInventoryShadowExtractor(
        provider_call=_provider(_outcome("SUCCESS", decision=payload))
    ).extract(case_id=payload["case_id"], narrative=payload["narrative"])
    assert result.status == "CONFIG_ERROR"
    assert result.defect_codes == ["BACKEND_CONFIGURATION_INVALID"]


def _mutate_case_id(payload: dict[str, Any]) -> None:
    payload["case_id"] = "different_case"


def _mutate_narrative(payload: dict[str, Any]) -> None:
    payload["narrative"] += " drift"


def _mutate_exact_span(payload: dict[str, Any]) -> None:
    payload["issues"][0]["events"][0]["action_span"]["text"] = "invented"


def _mutate_entity_link(payload: dict[str, Any]) -> None:
    payload["issues"][0]["events"][0]["actor_entity_id"] = "entity_99"


def _mutate_no_event_link(payload: dict[str, Any]) -> None:
    event = payload["issues"][0]["events"][0]
    event["actor_entity_id"] = None
    event["affected_entity_ids"] = []


def _mutate_entity_id_gap(payload: dict[str, Any]) -> None:
    issue = payload["issues"][0]
    issue["entities"][1]["entity_id"] = "entity_03"
    issue["events"][0]["affected_entity_ids"] = ["entity_03"]


def _mutate_question_promoted(payload: dict[str, Any]) -> None:
    issue = payload["issues"][0]
    issue["events"][0]["action_span"] = issue["question_span"]


def _mutate_remedy_promoted(payload: dict[str, Any]) -> None:
    issue = payload["issues"][0]
    issue["events"][0]["action_span"] = issue["requested_remedies"][0][
        "source_span"
    ]


@pytest.mark.parametrize(
    "mutator",
    [
        _mutate_case_id,
        _mutate_narrative,
        _mutate_exact_span,
        _mutate_entity_link,
        _mutate_no_event_link,
        _mutate_entity_id_gap,
        _mutate_question_promoted,
        _mutate_remedy_promoted,
    ],
)
def test_grounding_and_local_graph_negatives_fail_closed(
    monkeypatch: pytest.MonkeyPatch,
    mutator: Callable[[dict[str, Any]], None],
) -> None:
    monkeypatch.setenv("LLM_BACKEND", "deepseek")
    original = _valid_payload()
    payload = _valid_payload()
    mutator(payload)
    result = R2IssueInventoryShadowExtractor(
        provider_call=_provider(_outcome("SUCCESS", decision=payload))
    ).extract(case_id=original["case_id"], narrative=original["narrative"])
    assert result.status == "GROUNDING_INVALID"
    assert result.inventory is None


def test_injection_tainted_observation_is_rejected(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("LLM_BACKEND", "deepseek")
    payload = _valid_payload()
    payload["injection_tainted_spans"] = [
        payload["issues"][0]["entities"][0]["surface_spans"][0]
    ]
    result = R2IssueInventoryShadowExtractor(
        provider_call=_provider(_outcome("SUCCESS", decision=payload))
    ).extract(case_id=payload["case_id"], narrative=payload["narrative"])
    assert result.status == "GROUNDING_INVALID"
    assert any("INJECTION_TAINT_LEAKAGE" in row for row in result.defect_codes)


def test_unique_span_offsets_are_normalized_before_unchanged_r1_validation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("LLM_BACKEND", "deepseek")
    payload = _valid_payload()
    action_span = payload["issues"][0]["events"][0]["action_span"]
    action_span["start"] = 0
    action_span["end"] = len(action_span["text"])
    result = R2IssueInventoryShadowExtractor(
        provider_call=_provider(_outcome("SUCCESS", decision=payload))
    ).extract(case_id=payload["case_id"], narrative=payload["narrative"])
    assert result.status == "SUCCESS"
    assert result.deterministic_span_normalizations == 1
    assert result.inventory is not None
    normalized = result.inventory.issues[0].events[0].action_span
    assert result.inventory.narrative[normalized.start : normalized.end] == normalized.text


def test_ambiguous_span_text_is_not_guessed() -> None:
    narrative = "An hỏi An"
    decision = {
        "issues": [
            {
                "source_spans": [],
                "entities": [{"surface_spans": [{"start": 1, "end": 3, "text": "An"}]}],
                "events": [],
                "question_span": None,
                "requested_remedies": [],
            }
        ],
        "injection_tainted_spans": [],
    }
    _normalized, changes, defects = normalize_unique_exact_spans(decision, narrative)
    assert changes == 0
    assert defects == ["SPAN_TEXT_OCCURRENCE_AMBIGUOUS"]


def test_configured_limits_are_applied_after_direct_r1_validation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("LLM_BACKEND", "deepseek")
    payload = _valid_payload()
    second = dict(payload["issues"][0]["events"][0])
    second["event_id"] = "event_02"
    payload["issues"][0]["events"].append(second)
    r1_config = load_phase15_6_config().model_copy(update={"maximum_events_per_issue": 1})
    result = R2IssueInventoryShadowExtractor(
        r1_config=r1_config,
        provider_call=_provider(_outcome("SUCCESS", decision=payload)),
    ).extract(case_id=payload["case_id"], narrative=payload["narrative"])
    assert result.status == "GROUNDING_INVALID"


def test_100_unseen_open_role_and_action_mutations_are_not_hardcoded(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("LLM_BACKEND", "deepseek")
    for index in range(100):
        payload = _valid_payload(
            case_id=f"case_unseen_{index}",
            role_id=f"unseen_role_{index}",
            action_id=f"unseen_action_{index}",
        )
        result = R2IssueInventoryShadowExtractor(
            provider_call=_provider(_outcome("SUCCESS", decision=payload))
        ).extract(case_id=payload["case_id"], narrative=payload["narrative"])
        assert result.status == "SUCCESS"


def test_zero_shot_config_and_source_have_no_fixture_or_provision_patch() -> None:
    config = load_r2_extractor_config()
    assert config.prompt.mode == "definition_only_zero_shot"
    assert config.prompt.examples == []
    assert config.fallback_allowed is False
    assert config.runtime_authorization is False
    assert config.search_validation_authorized is False
    source_path = Path(
        "poc/src/legal_poc/phase15_6_issue_inventory_extractor.py"
    )
    combined = source_path.read_text(encoding="utf-8") + R2_CONFIG_PATH.read_text(
        encoding="utf-8"
    )
    forbidden = (
        "Điều 40",
        "Điều 41",
        "khoan:dieu:",
        "phase15_3_atomic_event_search_validation",
        "case_r2_shadow",
        "Tổ chức Alpha",
    )
    assert all(literal not in combined for literal in forbidden)
    assert "intake_graph_phase15" not in combined
    assert "debug_ui" not in combined


def test_exposed_diagnostic_inventory_covers_required_intersecting_slices() -> None:
    dataset = load_yaml(DIAGNOSTIC_DATASET_PATH)
    assert dataset["status"] == "EXPOSED_SYNTHETIC_ENGINEERING_DIAGNOSTIC"
    assert dataset["independent_validation"] is False
    assert dataset["search_validation"] is False
    cases = dataset["cases"]
    assert len(cases) == 15
    assert {len(row["expected_issues"]) for row in cases} == {1, 2, 3}
    slices = {slice_id for row in cases for slice_id in row["slices"]}
    assert {
        "employer_actor",
        "employee_actor",
        "open_role_id",
        "occurred",
        "ongoing",
        "threatened",
        "hypothetical",
        "negated",
        "disputed",
        "active_voice",
        "passive_voice",
        "colloquial",
        "pronoun",
        "checklist_plus_residual",
        "prompt_injection",
        "question_event_separation",
        "remedy_event_separation",
    } <= slices
