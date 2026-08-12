from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from legal_poc.errors import RetrievalAgentError
from legal_poc.llm_backend import DeepSeekCallOutcome
from legal_poc.phase15_6_token_indexed_extractor import (
    TOKEN_INDEXED_CONFIG_PATH,
    IssueAssociation,
    SpotPackage,
    TokenIndexedShadowExtractor,
    TokenRange,
    build_token_registry,
    compile_issue_inventory,
    load_token_indexed_config,
    token_range_to_span,
    validate_spot_package,
)
from legal_poc.phase15_issue_inventory import load_phase15_6_config
from pydantic import ValidationError


def _range(source: str, text: str, *, occurrence: int = 0) -> dict[str, str]:
    registry = build_token_registry(source)
    start = -1
    cursor = 0
    for _ in range(occurrence + 1):
        start = source.index(text, cursor)
        cursor = start + len(text)
    end = start + len(text)
    selected = [
        token for token in registry.tokens if start <= token.start and token.end <= end
    ]
    assert selected
    assert selected[0].start == start
    assert selected[-1].end == end
    return {
        "start_token_id": selected[0].token_id,
        "end_token_id": selected[-1].token_id,
    }


def _bundle(
    *,
    case_id: str = "case_token_indexed",
    role_id: str = "organization_alpha",
    action_id: str = "delay_payment",
) -> tuple[str, dict[str, Any], dict[str, Any]]:
    narrative = (
        "Tổ chức Alpha đã chậm thanh toán cho An. "
        "An hỏi có được yêu cầu thanh toán không."
    )
    registry = build_token_registry(narrative)
    spots = {
        "schema_version": "1.0",
        "case_id": case_id,
        "issues": [
            {
                "issue_id": "issue_01",
                "topic_id": "payment_delay",
                "source_range": {
                    "start_token_id": registry.tokens[0].token_id,
                    "end_token_id": registry.tokens[-1].token_id,
                },
                "events": [
                    {
                        "event_id": "event_01",
                        "action_id": action_id,
                        "action_range": _range(narrative, "chậm thanh toán"),
                    }
                ],
                "question_range": _range(
                    narrative, "An hỏi có được yêu cầu thanh toán không"
                ),
                "question_target_event_ids": ["event_01"],
                "remedies": [
                    {
                        "remedy_id": "request_payment",
                        "remedy_range": _range(narrative, "yêu cầu thanh toán"),
                        "target_event_ids": ["event_01"],
                    }
                ],
            }
        ],
        "injection_ranges": [],
        "runtime_authorization": False,
        "sealed_actions_available": False,
    }
    association = {
        "schema_version": "1.0",
        "case_id": case_id,
        "issue_id": "issue_01",
        "entities": [
            {
                "entity_id": "entity_01",
                "role_id": role_id,
                "surface_ranges": [_range(narrative, "Tổ chức Alpha")],
            },
            {
                "entity_id": "entity_02",
                "role_id": "person_an",
                "surface_ranges": [_range(narrative, "An")],
            },
        ],
        "events": [
            {
                "event_id": "event_01",
                "actor_entity_id": "entity_01",
                "affected_entity_ids": ["entity_02"],
                "status": "occurred",
                "status_range": _range(narrative, "đã"),
            }
        ],
        "runtime_authorization": False,
        "sealed_actions_available": False,
    }
    return narrative, spots, association


def _outcome(
    status: str,
    *,
    decision: dict[str, Any] | None = None,
    cache_kind: str = "phase15_6_r2_1_token_spot",
) -> DeepSeekCallOutcome:
    return DeepSeekCallOutcome(
        model="diagnostic-model",
        cache_kind=cache_kind,
        status=status,
        request_sha256="a" * 64,
        response_content_sha256="b" * 64 if decision is not None else None,
        attempts=1,
        http_status_codes=[200] if status in {"SUCCESS", "CACHE_HIT"} else [],
        latency_ms=10.0,
        cache_hit=status == "CACHE_HIT",
        fallback_recommended=status not in {"SUCCESS", "CACHE_HIT"},
        decision=decision,
    )


def _provider(
    spots: dict[str, Any],
    association: dict[str, Any],
) -> Callable[..., DeepSeekCallOutcome]:
    def call(**kwargs: Any) -> DeepSeekCallOutcome:
        if "associate" in kwargs["cache_kind"]:
            return _outcome(
                "SUCCESS", decision=association, cache_kind=kwargs["cache_kind"]
            )
        return _outcome("SUCCESS", decision=spots, cache_kind=kwargs["cache_kind"])

    return call


def test_unicode_token_registry_owns_exact_offsets_and_repeated_occurrences() -> None:
    narrative = "An hỏi An có đồng ý không."
    registry = build_token_registry(narrative)
    an_tokens = [row for row in registry.tokens if row.text == "An"]
    assert len(an_tokens) == 2
    assert an_tokens[0].token_id != an_tokens[1].token_id
    second = token_range_to_span(
        registry,
        TokenRange(
            start_token_id=an_tokens[1].token_id,
            end_token_id=an_tokens[1].token_id,
        ),
    )
    assert second.text == "An"
    assert second.start == narrative.rindex("An")


def test_successful_two_stage_compile_validates_directly_as_r1(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("LLM_BACKEND", "deepseek")
    narrative, spots, association = _bundle()
    observed_schemas: list[dict[str, Any]] = []

    def provider(**kwargs: Any) -> DeepSeekCallOutcome:
        observed_schemas.append(kwargs["schema"])
        return _provider(spots, association)(**kwargs)

    result = TokenIndexedShadowExtractor(provider_call=provider).extract(
        case_id=spots["case_id"], narrative=narrative, cache_mode="bypass"
    )
    assert result.status == "SUCCESS"
    assert result.inventory is not None
    assert result.inventory.runtime_authorization is False
    assert result.inventory.issues[0].events[0].action_span.text == "chậm thanh toán"
    assert len(observed_schemas) == 2
    assert observed_schemas[0] == SpotPackage.model_json_schema()
    assert observed_schemas[1] == IssueAssociation.model_json_schema()
    assert [row.stage for row in result.provider_traces] == ["spot", "associate"]
    assert all(row.fallback_allowed is False for row in result.provider_traces)


def test_compile_never_uses_quote_matching_for_repeated_entity() -> None:
    narrative, spot_payload, association_payload = _bundle()
    registry = build_token_registry(narrative)
    second_an = _range(narrative, "An", occurrence=1)
    association_payload["entities"][1]["surface_ranges"] = [second_an]
    inventory = compile_issue_inventory(
        case_id=spot_payload["case_id"],
        registry=registry,
        spots=SpotPackage.model_validate(spot_payload),
        associations={
            "issue_01": IssueAssociation.model_validate(association_payload)
        },
        r1_config=load_phase15_6_config(),
    )
    entity_span = inventory.issues[0].entities[1].surface_spans[0]
    assert entity_span.start == narrative.rindex("An")


def test_question_and_remedy_promotion_are_rejected_before_association() -> None:
    narrative, payload, _association = _bundle()
    registry = build_token_registry(narrative)
    payload["issues"][0]["events"][0]["action_range"] = payload["issues"][0][
        "question_range"
    ]
    defects = validate_spot_package(
        registry, SpotPackage.model_validate(payload), load_phase15_6_config()
    )
    assert "issue_01/event_01:QUESTION_PROMOTED" in defects

    _narrative, payload, _association = _bundle()
    payload["issues"][0]["events"][0]["action_range"] = payload["issues"][0][
        "remedies"
    ][0]["remedy_range"]
    defects = validate_spot_package(
        registry, SpotPackage.model_validate(payload), load_phase15_6_config()
    )
    assert "issue_01/event_01:REMEDY_PROMOTED" in defects


def test_unknown_and_out_of_scope_token_ranges_fail_closed() -> None:
    narrative, payload, association = _bundle()
    registry = build_token_registry(narrative)
    payload["issues"][0]["question_range"] = {
        "start_token_id": "tok_9998",
        "end_token_id": "tok_9999",
    }
    defects = validate_spot_package(
        registry, SpotPackage.model_validate(payload), load_phase15_6_config()
    )
    assert any("UNKNOWN_TOKEN_ID" in row for row in defects)

    narrative, payload, association = _bundle()
    scope = payload["issues"][0]["source_range"]
    scope["start_token_id"] = _range(narrative, "chậm thanh toán")[
        "start_token_id"
    ]
    with pytest.raises(RetrievalAgentError, match="outside issue scope"):
        compile_issue_inventory(
            case_id=payload["case_id"],
            registry=build_token_registry(narrative),
            spots=SpotPackage.model_validate(payload),
            associations={"issue_01": IssueAssociation.model_validate(association)},
            r1_config=load_phase15_6_config(),
        )


def test_association_links_and_status_are_strict() -> None:
    _narrative, _spots, association = _bundle()
    association["events"][0]["actor_entity_id"] = "entity_99"
    with pytest.raises(ValidationError, match="unknown entity"):
        IssueAssociation.model_validate(association)

    _narrative, _spots, association = _bundle()
    association["events"][0]["status_range"] = None
    with pytest.raises(ValidationError, match="known status requires"):
        IssueAssociation.model_validate(association)


def test_typed_validator_failure_exposes_sanitized_stable_defect(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("LLM_BACKEND", "deepseek")
    narrative, spots, association = _bundle()
    spots["issues"][0]["events"][0]["event_id"] = "event_02"
    result = TokenIndexedShadowExtractor(
        provider_call=_provider(spots, association)
    ).extract(case_id=spots["case_id"], narrative=narrative)
    assert result.status == "GROUNDING_INVALID"
    assert result.defect_codes == [
        "SPOT:EVENT_IDS_NOT_SEQUENTIAL_ISSUES_0"
    ]


def test_compiler_failure_exposes_sanitized_stable_defect(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("LLM_BACKEND", "deepseek")
    narrative, spots, association = _bundle()
    association["case_id"] = "different_case"
    result = TokenIndexedShadowExtractor(
        provider_call=_provider(spots, association)
    ).extract(case_id=spots["case_id"], narrative=narrative)
    assert result.status == "GROUNDING_INVALID"
    assert result.defect_codes == ["COMPILER:ASSOCIATION_IDENTITY_MISMATCH"]


@pytest.mark.parametrize(
    ("provider_status", "expected"),
    [
        ("UNAVAILABLE", "CONFIG_ERROR"),
        ("TRANSPORT_ERROR", "TRANSPORT_ERROR"),
        ("HTTP_ERROR", "TRANSPORT_ERROR"),
        ("SCHEMA_INVALID", "SCHEMA_INVALID"),
        ("INVALID_JSON", "SCHEMA_INVALID"),
    ],
)
def test_spot_provider_failures_keep_six_typed_outcomes(
    monkeypatch: pytest.MonkeyPatch,
    provider_status: str,
    expected: str,
) -> None:
    monkeypatch.setenv("LLM_BACKEND", "deepseek")
    narrative, spots, _association = _bundle()
    extractor = TokenIndexedShadowExtractor(
        provider_call=lambda **_kwargs: _outcome(provider_status)
    )
    result = extractor.extract(case_id=spots["case_id"], narrative=narrative)
    assert result.status == expected
    assert result.inventory is None


def test_association_provider_failure_is_separate_from_spot_success(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("LLM_BACKEND", "deepseek")
    narrative, spots, _association = _bundle()

    def provider(**kwargs: Any) -> DeepSeekCallOutcome:
        if "associate" in kwargs["cache_kind"]:
            return _outcome("SCHEMA_INVALID", cache_kind=kwargs["cache_kind"])
        return _outcome("SUCCESS", decision=spots, cache_kind=kwargs["cache_kind"])

    result = TokenIndexedShadowExtractor(provider_call=provider).extract(
        case_id=spots["case_id"], narrative=narrative
    )
    assert result.spot_status == "SUCCESS"
    assert result.association_statuses == {"issue_01": "SCHEMA_INVALID"}
    assert result.status == "SCHEMA_INVALID"


def test_environment_ollama_cannot_fallback_or_call_provider(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("LLM_BACKEND", "ollama")
    narrative, spots, _association = _bundle()
    calls = 0

    def forbidden(**_kwargs: Any) -> DeepSeekCallOutcome:
        nonlocal calls
        calls += 1
        raise AssertionError("provider call forbidden")

    result = TokenIndexedShadowExtractor(provider_call=forbidden).extract(
        case_id=spots["case_id"], narrative=narrative
    )
    assert result.status == "CONFIG_ERROR"
    assert calls == 0


def test_token_limit_fails_closed() -> None:
    with pytest.raises(RetrievalAgentError, match="token limit"):
        build_token_registry("a b c", maximum_tokens=2)


def test_100_unseen_open_role_and_action_ids_compile_without_literals() -> None:
    for index in range(100):
        narrative, spot_payload, association_payload = _bundle(
            case_id=f"case_token_mutation_{index}",
            role_id=f"unseen_role_{index}",
            action_id=f"unseen_action_{index}",
        )
        inventory = compile_issue_inventory(
            case_id=spot_payload["case_id"],
            registry=build_token_registry(narrative),
            spots=SpotPackage.model_validate(spot_payload),
            associations={
                "issue_01": IssueAssociation.model_validate(association_payload)
            },
            r1_config=load_phase15_6_config(),
        )
        assert inventory.issues[0].events[0].action_id == f"unseen_action_{index}"


def test_config_is_zero_shot_nonruntime_and_source_has_no_case_patch() -> None:
    config = load_token_indexed_config()
    assert config.prompt.mode == "definition_only_zero_shot"
    assert config.prompt.examples == []
    assert config.fallback_allowed is False
    assert config.runtime_authorization is False
    assert config.search_validation_authorized is False
    source = Path(
        "poc/src/legal_poc/phase15_6_token_indexed_extractor.py"
    ).read_text(encoding="utf-8")
    config_text = TOKEN_INDEXED_CONFIG_PATH.read_text(encoding="utf-8")
    combined = source + config_text
    forbidden = (
        "Điều 40",
        "Điều 41",
        "khoan:dieu:",
        "phase15_3_atomic_event_search_validation",
        "case_token_indexed",
        "Tổ chức Alpha",
        "intake_graph_phase15",
        "debug_ui",
    )
    assert all(literal not in combined for literal in forbidden)
