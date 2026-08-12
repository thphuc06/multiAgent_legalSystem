from __future__ import annotations

import json
from contextvars import copy_context
from pathlib import Path
from typing import Any

import pytest
from legal_poc.errors import RetrievalAgentError
from legal_poc.llm_backend import (
    DEEPSEEK_MODEL,
    LLM_BACKEND_CONTRACT,
    backend_from_environment,
    clear_llm_call_trace,
    deepseek_cached_chat,
    deepseek_structured_chat,
    get_llm_call_trace,
    llm_backend_contract_hash,
)
from legal_poc.phase15_deepseek_primary import Phase15PrimaryRetrievalPlanner
from legal_poc.retrieval_agent import load_retrieval_agent_config
from legal_poc.retrieval_agent_models import RetrievalAgentDecision


class _FallbackPlanner:
    def __init__(self) -> None:
        self.calls = 0

    def decide(self, _observation: object, *, cache_mode: str):
        self.calls += 1
        return (
            RetrievalAgentDecision(
                action="ABSTAIN",
                reason_code="FALLBACK_SELECTED",
            ),
            cache_mode == "replay",
        )


class _HttpResponse:
    def __init__(self, status_code: int, payload: dict[str, Any]) -> None:
        self.status_code = status_code
        self._payload = payload

    def json(self) -> dict[str, Any]:
        return self._payload


def _success_payload(decision: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": "provider-request-id",
        "model": "provider-resolved-model",
        "choices": [
            {
                "message": {
                    "content": json.dumps(decision, ensure_ascii=False),
                },
                "finish_reason": "stop",
            }
        ],
        "usage": {
            "prompt_tokens": 11,
            "completion_tokens": 7,
            "total_tokens": 18,
            "prompt_tokens_details": {"cached_tokens": 3},
        },
    }


def test_unset_backend_selects_configured_deepseek_primary(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("LLM_BACKEND", raising=False)
    assert backend_from_environment() == "deepseek"
    assert LLM_BACKEND_CONTRACT.primary_backend == "deepseek"
    assert DEEPSEEK_MODEL == "deepseek-v4-flash"
    assert len(llm_backend_contract_hash()) == 64


def test_explicit_ollama_is_rollback(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LLM_BACKEND", "ollama")
    assert backend_from_environment() == "ollama"


def test_invalid_backend_fails_closed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LLM_BACKEND", "automatic")
    with pytest.raises(RetrievalAgentError, match="must be exactly"):
        backend_from_environment()


def test_deepseek_rejects_non_object_json_before_caller_schema_validation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class _Response:
        status_code = 200

        @staticmethod
        def json() -> dict[str, object]:
            return {"choices": [{"message": {"content": "[]"}}]}

    monkeypatch.setenv("DEEPSEEK_API_KEY", "test-key")
    monkeypatch.setattr(
        "legal_poc.llm_backend.httpx.post",
        lambda *_args, **_kwargs: _Response(),
    )
    assert (
        deepseek_cached_chat(
            system="system",
            user="user",
            schema={"type": "object"},
            cache_kind="non_object_regression",
            cache_mode="bypass",
        )
        is None
    )


def test_deepseek_exact_schema_failure_is_typed_and_never_returned(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = 0

    def _post(*_args: Any, **_kwargs: Any) -> _HttpResponse:
        nonlocal calls
        calls += 1
        return _HttpResponse(200, _success_payload({"action": "ACCEPT"}))

    monkeypatch.setenv("DEEPSEEK_API_KEY", "test-key")
    monkeypatch.setattr("legal_poc.llm_backend.httpx.post", _post)
    clear_llm_call_trace()
    schema = {
        "type": "object",
        "properties": {
            "action": {"const": "ACCEPT"},
            "reason_code": {"type": "string"},
        },
        "required": ["action", "reason_code"],
        "additionalProperties": False,
    }

    result = deepseek_cached_chat(
        system="system",
        user="untrusted user data",
        schema=schema,
        cache_kind="schema_failure_regression",
        cache_mode="bypass",
    )

    assert result is None
    assert calls == LLM_BACKEND_CONTRACT.deepseek.maximum_attempts
    trace = get_llm_call_trace()
    assert trace[-1]["status"] == "SCHEMA_INVALID"
    assert trace[-1]["schema_error_path"] == "$"
    assert trace[-1]["fallback_recommended"] is True
    assert "decision" not in trace[-1]
    assert "untrusted user data" not in json.dumps(trace, ensure_ascii=False)


def test_deepseek_success_records_metadata_without_raw_content(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    decision = {"label": "safe"}
    monkeypatch.setenv("DEEPSEEK_API_KEY", "test-key")
    monkeypatch.setattr(
        "legal_poc.llm_backend.httpx.post",
        lambda *_args, **_kwargs: _HttpResponse(200, _success_payload(decision)),
    )
    clear_llm_call_trace()

    outcome = deepseek_structured_chat(
        system="private system prompt",
        user="private narrative",
        schema={
            "type": "object",
            "properties": {"label": {"const": "safe"}},
            "required": ["label"],
            "additionalProperties": False,
        },
        cache_kind="success_metadata_regression",
        cache_mode="bypass",
    )

    assert outcome.status == "SUCCESS"
    assert outcome.decision == decision
    assert outcome.provider_request_id == "provider-request-id"
    assert outcome.finish_reason == "stop"
    assert outcome.usage["total_tokens"] == 18
    trace_json = json.dumps(get_llm_call_trace(), ensure_ascii=False)
    assert "private system prompt" not in trace_json
    assert "private narrative" not in trace_json
    assert '"decision"' not in trace_json


def test_deepseek_non_retryable_http_error_stops_after_one_attempt(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = 0

    def _post(*_args: Any, **_kwargs: Any) -> _HttpResponse:
        nonlocal calls
        calls += 1
        return _HttpResponse(400, {})

    monkeypatch.setenv("DEEPSEEK_API_KEY", "test-key")
    monkeypatch.setattr("legal_poc.llm_backend.httpx.post", _post)
    clear_llm_call_trace()

    outcome = deepseek_structured_chat(
        system="system",
        user="user",
        schema={"type": "object"},
        cache_kind="http_400_regression",
        cache_mode="bypass",
    )

    assert calls == 1
    assert outcome.status == "HTTP_ERROR"
    assert outcome.http_status_codes == [400]


def test_deepseek_cache_hit_is_revalidated_and_observable(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    calls = 0

    def _post(*_args: Any, **_kwargs: Any) -> _HttpResponse:
        nonlocal calls
        calls += 1
        return _HttpResponse(200, _success_payload({"label": "safe"}))

    monkeypatch.setenv("DEEPSEEK_API_KEY", "test-key")
    monkeypatch.setattr("legal_poc.llm_backend.DEEPSEEK_CACHE_DIR", tmp_path)
    monkeypatch.setattr("legal_poc.llm_backend.httpx.post", _post)
    schema = {
        "type": "object",
        "properties": {"label": {"const": "safe"}},
        "required": ["label"],
        "additionalProperties": False,
    }
    clear_llm_call_trace()

    first = deepseek_structured_chat(
        system="system",
        user="user",
        schema=schema,
        cache_kind="cache_revalidation_regression",
        cache_mode="read_write",
    )
    second = deepseek_structured_chat(
        system="system",
        user="user",
        schema=schema,
        cache_kind="cache_revalidation_regression",
        cache_mode="read_write",
    )

    assert first.status == "SUCCESS"
    assert second.status == "CACHE_HIT"
    assert second.cache_hit is True
    assert calls == 1


def test_deepseek_trace_is_visible_after_child_context_call(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("DEEPSEEK_API_KEY", "test-key")
    monkeypatch.setattr(
        "legal_poc.llm_backend.httpx.post",
        lambda *_args, **_kwargs: _HttpResponse(
            200,
            _success_payload({"label": "safe"}),
        ),
    )
    clear_llm_call_trace()

    copy_context().run(
        deepseek_structured_chat,
        system="system",
        user="user",
        schema={
            "type": "object",
            "properties": {"label": {"const": "safe"}},
            "required": ["label"],
            "additionalProperties": False,
        },
        cache_kind="child_context_trace_regression",
        cache_mode="bypass",
    )

    assert get_llm_call_trace()[-1]["status"] == "SUCCESS"


def test_phase15_retrieval_planner_uses_deepseek_before_qwen(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("LLM_BACKEND", raising=False)
    fallback = _FallbackPlanner()
    monkeypatch.setattr(
        "legal_poc.phase15_deepseek_primary.deepseek_cached_chat",
        lambda **_kwargs: {
            "action": "ABSTAIN",
            "reason_code": "NO_SAFE_CANDIDATE",
        },
    )
    planner = Phase15PrimaryRetrievalPlanner(
        load_retrieval_agent_config(),
        qwen_fallback=fallback,
    )

    decision, cache_hit = planner.decide({}, cache_mode="bypass")

    assert decision.reason_code == "NO_SAFE_CANDIDATE"
    assert cache_hit is False
    assert fallback.calls == 0


def test_phase15_retrieval_planner_falls_back_on_schema_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("LLM_BACKEND", "deepseek")
    fallback = _FallbackPlanner()
    monkeypatch.setattr(
        "legal_poc.phase15_deepseek_primary.deepseek_cached_chat",
        lambda **_kwargs: {"action": "ACCEPT"},
    )
    planner = Phase15PrimaryRetrievalPlanner(
        load_retrieval_agent_config(),
        qwen_fallback=fallback,
    )

    decision, _cache_hit = planner.decide({}, cache_mode="bypass")

    assert decision.reason_code == "FALLBACK_SELECTED"
    assert fallback.calls == 1
