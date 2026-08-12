from __future__ import annotations

from collections.abc import Callable
from copy import deepcopy
from pathlib import Path
from typing import Any

import pytest
from legal_poc.errors import RetrievalAgentError
from legal_poc.llm_backend import DeepSeekCallOutcome
from legal_poc.phase15_6_code_owned_graph_extractor import (
    CODE_OWNED_CONFIG_PATH,
    CodeOwnedGraphShadowExtractor,
    CodeOwnedIssueAssociation,
    CodeOwnedSpotPackage,
    build_sentence_registry,
    compile_code_owned_inventory,
    load_code_owned_config,
    validate_code_owned_spots,
)
from legal_poc.phase15_6_token_indexed_extractor import build_token_registry
from legal_poc.phase15_issue_inventory import load_phase15_6_config
from pydantic import ValidationError


def _range(source: str, text: str, *, occurrence: int = 0) -> dict[str, str]:
    registry = build_token_registry(source)
    cursor = 0
    start = -1
    for _ in range(occurrence + 1):
        start = source.index(text, cursor)
        cursor = start + len(text)
    end = start + len(text)
    selected = [
        token for token in registry.tokens if start <= token.start and token.end <= end
    ]
    assert selected and selected[0].start == start and selected[-1].end == end
    return {
        "start_token_id": selected[0].token_id,
        "end_token_id": selected[-1].token_id,
    }


def _bundle(
    *,
    case_id: str = "case_code_owned",
    role_id: str = "organization_alpha",
    action_id: str = "delay_payment",
    remedy_id: str = "request_payment",
) -> tuple[str, dict[str, Any], dict[str, Any]]:
    narrative = (
        "Tổ chức Alpha đã chậm thanh toán cho An. "
        "An hỏi có được yêu cầu thanh toán không."
    )
    spots = {
        "schema_version": "1.0",
        "case_id": case_id,
        "issues": [
            {
                "topic_id": "payment_delay",
                "source_sentence_ids": ["sent_0001", "sent_0002"],
                "events": [
                    {
                        "action_id": action_id,
                        "action_range": _range(narrative, "chậm thanh toán"),
                    }
                ],
                "question_range": _range(
                    narrative, "An hỏi có được yêu cầu thanh toán không"
                ),
                "question_target_event_indexes": [1],
                "remedies": [
                    {
                        "remedy_id": remedy_id,
                        "remedy_range": _range(narrative, "yêu cầu thanh toán"),
                        "target_event_indexes": [1],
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
        "entities": [
            {
                "role_id": role_id,
                "surface_ranges": [_range(narrative, "Tổ chức Alpha")],
            },
            {
                "role_id": "person_an",
                "surface_ranges": [_range(narrative, "An")],
            },
        ],
        "event_associations": [
            {
                "actor_entity_index": 1,
                "affected_entity_indexes": [2],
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
    cache_kind: str = "phase15_6_r2_2_code_owned_spot",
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
    spots: dict[str, Any], association: dict[str, Any]
) -> Callable[..., DeepSeekCallOutcome]:
    def call(**kwargs: Any) -> DeepSeekCallOutcome:
        decision = association if "associate" in kwargs["cache_kind"] else spots
        return _outcome(
            "SUCCESS", decision=decision, cache_kind=kwargs["cache_kind"]
        )

    return call


def _compile(
    narrative: str,
    spots: dict[str, Any],
    associations: list[dict[str, Any]],
) -> Any:
    tokens = build_token_registry(narrative)
    return compile_code_owned_inventory(
        case_id=spots["case_id"],
        token_registry=tokens,
        sentence_registry=build_sentence_registry(tokens),
        spots=CodeOwnedSpotPackage.model_validate(spots),
        associations=[
            CodeOwnedIssueAssociation.model_validate(row) for row in associations
        ],
        r1_config=load_phase15_6_config(),
    )


def test_sentence_registry_owns_exact_ordered_source_occurrences() -> None:
    narrative = "An hỏi An không? Đúng!"
    tokens = build_token_registry(narrative)
    sentences = build_sentence_registry(tokens)
    assert [row.sentence_id for row in sentences.sentences] == [
        "sent_0001",
        "sent_0002",
    ]
    assert [row.text for row in sentences.sentences] == ["An hỏi An không?", "Đúng!"]
    assert sentences.sentences[0].token_range.start_token_id == "tok_0001"


def test_successful_shadow_compiles_code_owned_ids_and_r1(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("LLM_BACKEND", "deepseek")
    narrative, spots, association = _bundle()
    schemas: list[dict[str, Any]] = []

    def provider(**kwargs: Any) -> DeepSeekCallOutcome:
        schemas.append(kwargs["schema"])
        return _provider(spots, association)(**kwargs)

    result = CodeOwnedGraphShadowExtractor(provider_call=provider).extract(
        case_id=spots["case_id"], narrative=narrative, cache_mode="bypass"
    )
    assert result.status == "SUCCESS"
    assert result.inventory is not None
    issue = result.inventory.issues[0]
    assert issue.issue_id == "issue_01"
    assert [row.event_id for row in issue.events] == ["event_01"]
    assert [row.entity_id for row in issue.entities] == ["entity_01", "entity_02"]
    assert issue.question_target_event_ids == ["event_01"]
    assert len(schemas) == 2
    assert "event_id" not in str(schemas[0])
    assert "entity_id" not in str(schemas[1])


def test_each_issue_receives_fresh_local_event_and_entity_ids() -> None:
    narrative, spots, association = _bundle()
    second_issue = deepcopy(spots["issues"][0])
    second_issue["topic_id"] = "second_topic"
    spots["issues"].append(second_issue)
    inventory = _compile(narrative, spots, [association, deepcopy(association)])
    assert [row.issue_id for row in inventory.issues] == ["issue_01", "issue_02"]
    assert all(issue.events[0].event_id == "event_01" for issue in inventory.issues)
    assert all(issue.entities[0].entity_id == "entity_01" for issue in inventory.issues)


def test_question_and_remedy_indexes_must_reference_local_array() -> None:
    _narrative, spots, _association = _bundle()
    spots["issues"][0]["question_target_event_indexes"] = [2]
    with pytest.raises(ValidationError, match="outside event array"):
        CodeOwnedSpotPackage.model_validate(spots)

    _narrative, spots, _association = _bundle()
    spots["issues"][0]["remedies"][0]["target_event_indexes"] = [0]
    with pytest.raises(ValidationError, match="outside event array"):
        CodeOwnedSpotPackage.model_validate(spots)


def test_unknown_reordered_and_out_of_scope_sentences_fail_closed() -> None:
    narrative, spots, _association = _bundle()
    tokens = build_token_registry(narrative)
    sentences = build_sentence_registry(tokens)
    spots["issues"][0]["source_sentence_ids"] = ["sent_9999"]
    defects = validate_code_owned_spots(
        token_registry=tokens,
        sentence_registry=sentences,
        package=CodeOwnedSpotPackage.model_validate(spots),
        r1_config=load_phase15_6_config(),
    )
    assert defects == ["issue_01:UNKNOWN_SENTENCE_ID"]

    narrative, spots, _association = _bundle()
    spots["issues"][0]["source_sentence_ids"] = ["sent_0002", "sent_0001"]
    defects = validate_code_owned_spots(
        token_registry=build_token_registry(narrative),
        sentence_registry=build_sentence_registry(build_token_registry(narrative)),
        package=CodeOwnedSpotPackage.model_validate(spots),
        r1_config=load_phase15_6_config(),
    )
    assert "issue_01:SENTENCE_ORDER_INVALID" in defects

    narrative, spots, _association = _bundle()
    spots["issues"][0]["source_sentence_ids"] = ["sent_0001"]
    defects = validate_code_owned_spots(
        token_registry=build_token_registry(narrative),
        sentence_registry=build_sentence_registry(build_token_registry(narrative)),
        package=CodeOwnedSpotPackage.model_validate(spots),
        r1_config=load_phase15_6_config(),
    )
    assert "issue_01/question:OUTSIDE_SENTENCE_SCOPE" in defects


def test_question_and_remedy_promotion_fail_before_association() -> None:
    narrative, spots, _association = _bundle()
    spots["issues"][0]["events"][0]["action_range"] = spots["issues"][0][
        "question_range"
    ]
    tokens = build_token_registry(narrative)
    defects = validate_code_owned_spots(
        token_registry=tokens,
        sentence_registry=build_sentence_registry(tokens),
        package=CodeOwnedSpotPackage.model_validate(spots),
        r1_config=load_phase15_6_config(),
    )
    assert "issue_01/event_01:QUESTION_PROMOTED" in defects

    narrative, spots, _association = _bundle()
    spots["issues"][0]["events"][0]["action_range"] = spots["issues"][0][
        "remedies"
    ][0]["remedy_range"]
    tokens = build_token_registry(narrative)
    defects = validate_code_owned_spots(
        token_registry=tokens,
        sentence_registry=build_sentence_registry(tokens),
        package=CodeOwnedSpotPackage.model_validate(spots),
        r1_config=load_phase15_6_config(),
    )
    assert "issue_01/event_01:REMEDY_PROMOTED" in defects


def test_association_indexes_and_event_row_alignment_fail_closed() -> None:
    narrative, spots, association = _bundle()
    association["event_associations"][0]["actor_entity_index"] = 3
    with pytest.raises(ValidationError, match="outside entity array"):
        CodeOwnedIssueAssociation.model_validate(association)

    narrative, spots, association = _bundle()
    association["event_associations"] = []
    with pytest.raises(ValidationError):
        CodeOwnedIssueAssociation.model_validate(association)

    narrative, spots, association = _bundle()
    association["event_associations"].append(
        deepcopy(association["event_associations"][0])
    )
    with pytest.raises(RetrievalAgentError, match="EVENT_COUNT_MISMATCH"):
        _compile(narrative, spots, [association])


def test_entity_and_status_ranges_must_stay_in_selected_sentences() -> None:
    narrative, spots, association = _bundle()
    spots["issues"][0]["source_sentence_ids"] = ["sent_0002"]
    association["entities"][0]["surface_ranges"] = [_range(narrative, "Tổ chức")]
    with pytest.raises(RetrievalAgentError, match="ENTITY_OUTSIDE"):
        _compile(narrative, spots, [association])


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
def test_provider_failures_keep_typed_outcomes(
    monkeypatch: pytest.MonkeyPatch,
    provider_status: str,
    expected: str,
) -> None:
    monkeypatch.setenv("LLM_BACKEND", "deepseek")
    narrative, spots, _association = _bundle()
    result = CodeOwnedGraphShadowExtractor(
        provider_call=lambda **_kwargs: _outcome(provider_status)
    ).extract(case_id=spots["case_id"], narrative=narrative)
    assert result.status == expected
    assert result.inventory is None


def test_association_provider_failure_is_separate(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("LLM_BACKEND", "deepseek")
    narrative, spots, _association = _bundle()

    def provider(**kwargs: Any) -> DeepSeekCallOutcome:
        if "associate" in kwargs["cache_kind"]:
            return _outcome("SCHEMA_INVALID", cache_kind=kwargs["cache_kind"])
        return _outcome("SUCCESS", decision=spots, cache_kind=kwargs["cache_kind"])

    result = CodeOwnedGraphShadowExtractor(provider_call=provider).extract(
        case_id=spots["case_id"], narrative=narrative
    )
    assert result.spot_status == "SUCCESS"
    assert result.association_statuses == {"issue_01": "SCHEMA_INVALID"}
    assert result.status == "SCHEMA_INVALID"


def test_ollama_cannot_fallback_or_call_provider(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("LLM_BACKEND", "ollama")
    narrative, spots, _association = _bundle()
    calls = 0

    def forbidden(**_kwargs: Any) -> DeepSeekCallOutcome:
        nonlocal calls
        calls += 1
        raise AssertionError("provider call forbidden")

    result = CodeOwnedGraphShadowExtractor(provider_call=forbidden).extract(
        case_id=spots["case_id"], narrative=narrative
    )
    assert result.status == "CONFIG_ERROR"
    assert calls == 0


def test_100_unseen_open_semantic_ids_compile_without_graph_ids() -> None:
    for index in range(100):
        narrative, spots, association = _bundle(
            case_id=f"case_code_owned_mutation_{index}",
            role_id=f"unseen_role_{index}",
            action_id=f"unseen_action_{index}",
            remedy_id=f"unseen_remedy_{index}",
        )
        inventory = _compile(narrative, spots, [association])
        assert inventory.issues[0].events[0].action_id == f"unseen_action_{index}"
        assert inventory.issues[0].entities[0].role_id == f"unseen_role_{index}"


def test_config_is_zero_shot_nonruntime_and_has_no_case_patch() -> None:
    config = load_code_owned_config()
    assert config.prompt.mode == "definition_only_zero_shot"
    assert config.prompt.examples == []
    assert config.fallback_allowed is False
    assert config.runtime_authorization is False
    assert config.search_validation_authorized is False
    source = Path(
        "poc/src/legal_poc/phase15_6_code_owned_graph_extractor.py"
    ).read_text(encoding="utf-8")
    config_text = CODE_OWNED_CONFIG_PATH.read_text(encoding="utf-8")
    combined = source + config_text
    forbidden = (
        "Điều 40",
        "Điều 41",
        "khoan:dieu:",
        "phase15_3_atomic_event_search_validation",
        "Tổ chức Alpha",
        "case_code_owned",
        "intake_graph_phase15",
        "debug_ui",
    )
    assert all(literal not in combined for literal in forbidden)
