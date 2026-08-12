"""Provider contract for the active non-sealed Phase 9--15 runtime.

DeepSeek is the configured primary. Qwen/Ollama remains an explicit rollback
and an availability fallback while provider-specific validation is in
progress. Historical sealed phase artifacts retain their original Qwen model
identity; this module never rewrites those artifacts.
"""

from __future__ import annotations

import hashlib
import json
import os
import threading
import time
from contextvars import ContextVar
from typing import Any, Literal

import httpx
from jsonschema import exceptions as jsonschema_exceptions
from jsonschema.validators import validator_for
from pydantic import Field

from legal_poc.errors import RetrievalAgentError
from legal_poc.io_utils import canonical_json_hash, load_yaml, write_json
from legal_poc.models import StrictModel
from legal_poc.paths import BUILD_POC_DIR, POC_ROOT

LLM_BACKEND_CONTRACT_PATH = POC_ROOT / "config" / "llm_backend_primary.yaml"
DEEPSEEK_CACHE_DIR = BUILD_POC_DIR / "llm_experiments" / "deepseek" / "cache"


class DeepSeekProviderContract(StrictModel):
    model: str = Field(min_length=1)
    api_url: str = Field(pattern=r"^https://")
    thinking: Literal["disabled"]
    response_format: Literal["json_object"]
    temperature: Literal[0]
    max_output_tokens: int = Field(ge=256, le=384_000)
    timeout_seconds: float = Field(gt=0)
    maximum_attempts: int = Field(ge=1, le=5)
    retryable_http_statuses: list[int] = Field(min_length=1)
    retry_invalid_output: Literal[True]
    model_revision_attestation: Literal[
        "provider_managed_alias_without_weight_digest"
    ]


class OllamaRollbackContract(StrictModel):
    model: Literal["qwen3:8b"]
    digest: str = Field(pattern=r"^[0-9a-f]{64}$")


class ReproducibilityContract(StrictModel):
    fresh_agreement_runs: int = Field(ge=3)
    cache_replay_is_not_fresh_determinism: Literal[True]
    sealed_history_mutable: Literal[False]


class FailurePolicyContract(StrictModel):
    availability_failure: Literal["fallback"]
    transport_failure: Literal["fallback"]
    invalid_json: Literal["fallback"]
    schema_invalid: Literal["fallback"]
    semantic_grounding_invalid: Literal["abstain"]
    prompt_injection: Literal["abstain"]


class ObservabilityContract(StrictModel):
    maximum_trace_events: int = Field(ge=16, le=1024)
    record_provider_request_id: Literal[True]
    record_finish_reason: Literal[True]
    record_token_usage: Literal[True]
    store_raw_prompt_in_trace: Literal[False]
    store_raw_response_in_trace: Literal[False]


class LLMBackendContract(StrictModel):
    schema_version: Literal["1.0"]
    contract_version: str = Field(min_length=1)
    primary_backend: Literal["deepseek"]
    fallback_backend: Literal["ollama"]
    deepseek: DeepSeekProviderContract
    ollama_rollback: OllamaRollbackContract
    reproducibility: ReproducibilityContract
    failure_policy: FailurePolicyContract
    observability: ObservabilityContract


DeepSeekCallStatus = Literal[
    "SUCCESS",
    "CACHE_HIT",
    "UNAVAILABLE",
    "HTTP_ERROR",
    "TRANSPORT_ERROR",
    "INVALID_RESPONSE",
    "INVALID_JSON",
    "NON_OBJECT_JSON",
    "SCHEMA_INVALID",
]


class DeepSeekCallOutcome(StrictModel):
    """Typed provider outcome; trace serialization excludes `decision`."""

    schema_version: Literal["1.0"] = "1.0"
    provider: Literal["deepseek"] = "deepseek"
    model: str = Field(min_length=1)
    response_model: str | None = None
    cache_kind: str = Field(min_length=1)
    status: DeepSeekCallStatus
    request_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    response_content_sha256: str | None = Field(
        default=None,
        pattern=r"^[0-9a-f]{64}$",
    )
    provider_request_id: str | None = None
    finish_reason: str | None = None
    usage: dict[str, int] = Field(default_factory=dict)
    attempts: int = Field(ge=0)
    http_status_codes: list[int] = Field(default_factory=list)
    latency_ms: float = Field(ge=0)
    cache_hit: bool
    cache_rejected: bool = False
    schema_error_path: str | None = None
    fallback_recommended: bool
    decision: dict[str, Any] | None = None

    def trace_payload(self) -> dict[str, Any]:
        return self.model_dump(mode="json", exclude={"decision"})


class _LLMCallTraceBuffer:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._rows: list[dict[str, Any]] = []

    def append(self, row: dict[str, Any], *, maximum: int) -> None:
        with self._lock:
            self._rows.append(row)
            if len(self._rows) > maximum:
                del self._rows[:-maximum]

    def snapshot(self) -> list[dict[str, Any]]:
        with self._lock:
            return [dict(row) for row in self._rows]


_LLM_CALL_TRACE: ContextVar[_LLMCallTraceBuffer] = ContextVar(
    "legal_poc_llm_call_trace",
    default=_LLMCallTraceBuffer(),
)


def load_llm_backend_contract() -> LLMBackendContract:
    return LLMBackendContract.model_validate(load_yaml(LLM_BACKEND_CONTRACT_PATH))


LLM_BACKEND_CONTRACT = load_llm_backend_contract()
DEEPSEEK_MODEL = LLM_BACKEND_CONTRACT.deepseek.model
DEEPSEEK_API_URL = LLM_BACKEND_CONTRACT.deepseek.api_url
DEEPSEEK_TIMEOUT_SECONDS = LLM_BACKEND_CONTRACT.deepseek.timeout_seconds
DEEPSEEK_MAX_ATTEMPTS = LLM_BACKEND_CONTRACT.deepseek.maximum_attempts


def llm_backend_contract_hash() -> str:
    return canonical_json_hash(LLM_BACKEND_CONTRACT.model_dump(mode="json"))


def backend_from_environment() -> Literal["ollama", "deepseek"]:
    """Return the active backend; unset means the config-owned primary."""

    configured = os.environ.get("LLM_BACKEND", "").strip().casefold()
    if not configured:
        return LLM_BACKEND_CONTRACT.primary_backend
    if configured in {"deepseek", "ollama"}:
        return configured
    raise RetrievalAgentError(
        "LLM_BACKEND must be exactly 'deepseek' or 'ollama' when set"
    )


def clear_llm_call_trace() -> None:
    _LLM_CALL_TRACE.set(_LLMCallTraceBuffer())


def get_llm_call_trace() -> list[dict[str, Any]]:
    return _LLM_CALL_TRACE.get().snapshot()


def _record_llm_outcome(outcome: DeepSeekCallOutcome) -> None:
    maximum = LLM_BACKEND_CONTRACT.observability.maximum_trace_events
    _LLM_CALL_TRACE.get().append(outcome.trace_payload(), maximum=maximum)


def _schema_error_path(
    decision: dict[str, Any],
    schema: dict[str, Any],
) -> str | None:
    validator_class = validator_for(schema)
    try:
        validator_class.check_schema(schema)
    except jsonschema_exceptions.SchemaError as error:
        raise RetrievalAgentError("DeepSeek caller supplied an invalid JSON Schema") from error
    errors = sorted(
        validator_class(schema).iter_errors(decision),
        key=lambda row: tuple(str(part) for part in row.absolute_path),
    )
    if not errors:
        return None
    path = "/".join(str(part) for part in errors[0].absolute_path)
    return f"$/{path}" if path else "$"


def _outcome(
    *,
    cache_kind: str,
    status: DeepSeekCallStatus,
    request_hash: str,
    started_at: float,
    attempts: int,
    http_status_codes: list[int],
    decision: dict[str, Any] | None = None,
    content: str = "",
    response_model: str | None = None,
    provider_request_id: str | None = None,
    finish_reason: str | None = None,
    usage: dict[str, int] | None = None,
    cache_hit: bool = False,
    cache_rejected: bool = False,
    schema_error_path: str | None = None,
) -> DeepSeekCallOutcome:
    result = DeepSeekCallOutcome(
        model=DEEPSEEK_MODEL,
        response_model=response_model,
        cache_kind=cache_kind,
        status=status,
        request_sha256=request_hash,
        response_content_sha256=(
            hashlib.sha256(content.encode("utf-8")).hexdigest() if content else None
        ),
        provider_request_id=provider_request_id,
        finish_reason=finish_reason,
        usage=usage or {},
        attempts=attempts,
        http_status_codes=http_status_codes,
        latency_ms=(time.perf_counter() - started_at) * 1000,
        cache_hit=cache_hit,
        cache_rejected=cache_rejected,
        schema_error_path=schema_error_path,
        fallback_recommended=status not in {"SUCCESS", "CACHE_HIT"},
        decision=decision,
    )
    _record_llm_outcome(result)
    return result


def deepseek_structured_chat(
    *,
    system: str,
    user: str,
    schema: dict[str, Any],
    cache_kind: str,
    cache_mode: str = "read_write",
) -> DeepSeekCallOutcome:
    """Call DeepSeek and return a typed, exact-schema-validated outcome."""

    started_at = time.perf_counter()
    contract = {
        "provider": "deepseek",
        "provider_contract_version": LLM_BACKEND_CONTRACT.contract_version,
        "model": DEEPSEEK_MODEL,
        "thinking": LLM_BACKEND_CONTRACT.deepseek.thinking,
        "cache_kind": cache_kind,
        "system": system,
        "user": user,
        "schema": schema,
        "temperature": LLM_BACKEND_CONTRACT.deepseek.temperature,
        "max_tokens": LLM_BACKEND_CONTRACT.deepseek.max_output_tokens,
    }
    request_hash = canonical_json_hash(contract)
    cache_path = DEEPSEEK_CACHE_DIR / f"{request_hash}.json"
    cache_rejected = False
    if cache_mode != "bypass" and cache_path.is_file():
        try:
            cached = json.loads(cache_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as error:
            raise RetrievalAgentError("DeepSeek planner cache is unreadable") from error
        if cached.get("request_sha256") != request_hash:
            raise RetrievalAgentError("DeepSeek planner cache hash mismatch")
        cached_decision = cached.get("decision")
        schema_path = (
            _schema_error_path(cached_decision, schema)
            if isinstance(cached_decision, dict)
            else "$"
        )
        if schema_path is None:
            return _outcome(
                cache_kind=cache_kind,
                status="CACHE_HIT",
                request_hash=request_hash,
                started_at=started_at,
                attempts=0,
                http_status_codes=[],
                decision=cached_decision,
                response_model=cached.get("response_model"),
                provider_request_id=cached.get("provider_request_id"),
                finish_reason=cached.get("finish_reason"),
                usage=cached.get("usage") if isinstance(cached.get("usage"), dict) else {},
                cache_hit=True,
            )
        if cache_mode == "replay":
            raise RetrievalAgentError("DeepSeek replay cache decision is schema-invalid")
        cache_rejected = True
    if cache_mode == "replay":
        raise RetrievalAgentError(f"DeepSeek planner replay cache miss: {request_hash}")

    api_key = os.environ.get("DEEPSEEK_API_KEY", "")
    if not api_key:
        return _outcome(
            cache_kind=cache_kind,
            status="UNAVAILABLE",
            request_hash=request_hash,
            started_at=started_at,
            attempts=0,
            http_status_codes=[],
            cache_rejected=cache_rejected,
        )

    final_status: DeepSeekCallStatus = "TRANSPORT_ERROR"
    content = ""
    decision: dict[str, Any] | None = None
    schema_path: str | None = None
    http_status_codes: list[int] = []
    response_model: str | None = None
    provider_request_id: str | None = None
    finish_reason: str | None = None
    usage: dict[str, int] = {}
    attempts = 0
    for attempt in range(1, DEEPSEEK_MAX_ATTEMPTS + 1):
        attempts = attempt
        try:
            response = httpx.post(
                DEEPSEEK_API_URL,
                timeout=DEEPSEEK_TIMEOUT_SECONDS,
                headers={
                    "Authorization": f"Bearer {api_key}",
                    "Content-Type": "application/json",
                },
                json={
                    "model": DEEPSEEK_MODEL,
                    "messages": [
                        {"role": "system", "content": system},
                        {"role": "user", "content": user},
                    ],
                    "response_format": {
                        "type": LLM_BACKEND_CONTRACT.deepseek.response_format
                    },
                    "thinking": {
                        "type": LLM_BACKEND_CONTRACT.deepseek.thinking
                    },
                    "temperature": LLM_BACKEND_CONTRACT.deepseek.temperature,
                    "max_tokens": LLM_BACKEND_CONTRACT.deepseek.max_output_tokens,
                },
            )
            http_status_codes.append(response.status_code)
            if response.status_code != 200:
                final_status = "HTTP_ERROR"
                if response.status_code not in (
                    LLM_BACKEND_CONTRACT.deepseek.retryable_http_statuses
                ):
                    break
                continue

            try:
                payload = response.json()
                choice = payload["choices"][0]
                message = choice["message"]
                content = message["content"] or ""
                response_model = payload.get("model")
                provider_request_id = payload.get("id")
                finish_reason = choice.get("finish_reason")
                raw_usage = payload.get("usage")
                usage = (
                    {
                        str(key): value
                        for key, value in raw_usage.items()
                        if isinstance(value, int) and not isinstance(value, bool)
                    }
                    if isinstance(raw_usage, dict)
                    else {}
                )
            except (KeyError, TypeError, ValueError):
                final_status = "INVALID_RESPONSE"
                if LLM_BACKEND_CONTRACT.deepseek.retry_invalid_output:
                    continue
                break
            try:
                parsed = json.loads(content)
            except (TypeError, json.JSONDecodeError):
                final_status = "INVALID_JSON"
                if LLM_BACKEND_CONTRACT.deepseek.retry_invalid_output:
                    continue
                break
            if not isinstance(parsed, dict):
                final_status = "NON_OBJECT_JSON"
                if LLM_BACKEND_CONTRACT.deepseek.retry_invalid_output:
                    continue
                break
            schema_path = _schema_error_path(parsed, schema)
            if schema_path is not None:
                final_status = "SCHEMA_INVALID"
                if LLM_BACKEND_CONTRACT.deepseek.retry_invalid_output:
                    continue
                break
            decision = parsed
            final_status = "SUCCESS"
            break
        except httpx.HTTPError:
            final_status = "TRANSPORT_ERROR"
            continue

    result = _outcome(
        cache_kind=cache_kind,
        status=final_status,
        request_hash=request_hash,
        started_at=started_at,
        attempts=attempts,
        http_status_codes=http_status_codes,
        decision=decision,
        content=content,
        response_model=response_model,
        provider_request_id=provider_request_id,
        finish_reason=finish_reason,
        usage=usage,
        cache_rejected=cache_rejected,
        schema_error_path=schema_path,
    )
    if result.status == "SUCCESS" and cache_mode == "read_write":
        write_json(
            cache_path,
            {
                "schema_version": "1.1",
                "request_sha256": request_hash,
                "decision": result.decision,
                "served_by": "deepseek",
                "response_model": result.response_model,
                "provider_request_id": result.provider_request_id,
                "finish_reason": result.finish_reason,
                "usage": result.usage,
                "response_content_sha256": result.response_content_sha256,
            },
        )
    return result


def deepseek_cached_chat(
    *,
    system: str,
    user: str,
    schema: dict[str, Any],
    cache_kind: str,
    cache_mode: str = "read_write",
) -> dict[str, Any] | None:
    """Compatibility adapter returning only exact-schema-valid decisions.

    A non-success outcome becomes `None`, preserving legacy availability
    fallback behavior while preventing malformed DeepSeek output from reaching
    downstream runtime code. Detailed metadata remains available through
    `get_llm_call_trace()`.
    """

    result = deepseek_structured_chat(
        system=system,
        user=user,
        schema=schema,
        cache_kind=cache_kind,
        cache_mode=cache_mode,
    )
    if result.status in {"SUCCESS", "CACHE_HIT"}:
        assert result.decision is not None
        return result.decision
    return None
