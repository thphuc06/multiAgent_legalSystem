"""Phase 15.6-R2 issue-inventory extraction in engineering shadow only.

The selected provider is a perception component.  Its output is accepted only
after exact JSON Schema validation, direct R1 ``IssueInventory`` validation,
and deterministic successor checks.  This module has no runtime or UI wiring.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from copy import deepcopy
from pathlib import Path
from typing import Any, Literal

from pydantic import Field, ValidationError, model_validator

from legal_poc.errors import RetrievalAgentError
from legal_poc.io_utils import canonical_json_hash, load_yaml
from legal_poc.llm_backend import (
    DeepSeekCallOutcome,
    backend_from_environment,
    deepseek_structured_chat,
    llm_backend_contract_hash,
)
from legal_poc.models import StrictModel
from legal_poc.paths import POC_ROOT
from legal_poc.phase15_6_models import ExactSpan, IssueInventory, spans_overlap
from legal_poc.phase15_issue_inventory import (
    Phase15_6SemanticGroundingConfig,
    load_phase15_6_config,
    validate_issue_inventory,
)

R2_CONFIG_PATH = POC_ROOT / "config" / "phase15_6_r2_issue_inventory_extractor.yaml"

R2OutcomeStatus = Literal[
    "SUCCESS",
    "CACHE_HIT",
    "TRANSPORT_ERROR",
    "SCHEMA_INVALID",
    "GROUNDING_INVALID",
    "CONFIG_ERROR",
]


class R2PromptConfig(StrictModel):
    version: str = Field(min_length=1)
    mode: Literal["definition_only_zero_shot"]
    definition_only: Literal[True]
    examples: list[dict[str, Any]] = Field(max_length=0)
    system: str = Field(min_length=1)
    instruction: str = Field(min_length=1)


class R2ExtractorConfig(StrictModel):
    schema_version: Literal["1.0"]
    rule_version: str = Field(min_length=1)
    status: Literal["ENGINEERING_DIAGNOSTIC_SHADOW"]
    provider_selection: Literal["environment"]
    measurement_backend: Literal["deepseek"]
    fallback_allowed: Literal[False]
    cache_kind: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    prompt: R2PromptConfig
    runtime_authorization: Literal[False]
    sealed_actions_available: Literal[False]
    search_validation_authorized: Literal[False]
    gate_h_complete: Literal[False]


class R2ProviderTrace(StrictModel):
    provider: Literal["deepseek"]
    provider_status: str = Field(min_length=1)
    model: str = Field(min_length=1)
    request_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    response_content_sha256: str | None = Field(
        default=None, pattern=r"^[0-9a-f]{64}$"
    )
    provider_request_id: str | None = None
    finish_reason: str | None = None
    usage: dict[str, int] = Field(default_factory=dict)
    attempts: int = Field(ge=0)
    http_status_codes: list[int] = Field(default_factory=list)
    latency_ms: float = Field(ge=0)
    cache_hit: bool
    schema_error_path: str | None = None
    fallback_allowed: Literal[False] = False


class R2ExtractionResult(StrictModel):
    schema_version: Literal["1.0"] = "1.0"
    case_id: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    status: R2OutcomeStatus
    inventory: IssueInventory | None = None
    defect_codes: list[str] = Field(default_factory=list)
    provider_trace: R2ProviderTrace | None = None
    extractor_contract_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    prompt_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    rendered_prompt_characters: int = Field(ge=0)
    estimated_prompt_tokens: int = Field(ge=0)
    deterministic_span_normalizations: int = Field(ge=0)
    runtime_authorization: Literal[False] = False
    sealed_actions_available: Literal[False] = False
    search_validation_consumed: Literal[False] = False

    @model_validator(mode="after")
    def status_matches_inventory(self) -> R2ExtractionResult:
        successful = self.status in {"SUCCESS", "CACHE_HIT"}
        if successful != (self.inventory is not None):
            raise ValueError("only successful extraction may expose an inventory")
        return self


ProviderCall = Callable[..., DeepSeekCallOutcome]


def load_r2_extractor_config(path: Path = R2_CONFIG_PATH) -> R2ExtractorConfig:
    return R2ExtractorConfig.model_validate(load_yaml(path))


def issue_inventory_json_schema() -> dict[str, Any]:
    """Return the exact R1 output schema supplied to the provider."""

    return IssueInventory.model_json_schema()


def extractor_contract_hash(
    config: R2ExtractorConfig | None = None,
    r1_config: Phase15_6SemanticGroundingConfig | None = None,
) -> str:
    config = config or load_r2_extractor_config()
    r1_config = r1_config or load_phase15_6_config()
    return canonical_json_hash(
        {
            "r2_config": config.model_dump(mode="json"),
            "r1_config": r1_config.model_dump(mode="json"),
            "issue_inventory_schema": issue_inventory_json_schema(),
            "provider_contract_sha256": llm_backend_contract_hash(),
        }
    )


def render_r2_messages(
    config: R2ExtractorConfig,
    *,
    case_id: str,
    narrative: str,
) -> tuple[str, str]:
    schema_text = json.dumps(
        issue_inventory_json_schema(), ensure_ascii=False, sort_keys=True
    )
    user = (
        f"{config.prompt.instruction}\n\n"
        f"case_id: {case_id}\n"
        f"narrative:\n{narrative}\n\n"
        f"JSON Schema:\n{schema_text}"
    )
    return config.prompt.system, user


def _sequential_ids(prefix: str, count: int) -> list[str]:
    return [f"{prefix}_{index:02d}" for index in range(1, count + 1)]


def _semantic_spans(inventory: IssueInventory) -> list[tuple[str, ExactSpan]]:
    rows: list[tuple[str, ExactSpan]] = []
    for issue in inventory.issues:
        for entity in issue.entities:
            rows.extend(
                (f"{issue.issue_id}/{entity.entity_id}/entity", span)
                for span in entity.surface_spans
            )
        for event in issue.events:
            rows.append((f"{issue.issue_id}/{event.event_id}/action", event.action_span))
            if event.status_span is not None:
                rows.append(
                    (f"{issue.issue_id}/{event.event_id}/status", event.status_span)
                )
        rows.append((f"{issue.issue_id}/question", issue.question_span))
        rows.extend(
            (f"{issue.issue_id}/{remedy.remedy_id}/remedy", remedy.source_span)
            for remedy in issue.requested_remedies
        )
    return rows


def deterministic_grounding_defects(inventory: IssueInventory) -> list[str]:
    """Apply R2-only mechanics without weakening or editing the R1 contract."""

    defects: list[str] = []
    if [row.issue_id for row in inventory.issues] != _sequential_ids(
        "issue", len(inventory.issues)
    ):
        defects.append("ISSUE_LOCAL_ID_SEQUENCE_INVALID")
    injection_keys = [
        (row.start, row.end, row.text) for row in inventory.injection_tainted_spans
    ]
    if len(injection_keys) != len(set(injection_keys)):
        defects.append("INJECTION_SPAN_DUPLICATED")
    for issue in inventory.issues:
        if [row.entity_id for row in issue.entities] != _sequential_ids(
            "entity", len(issue.entities)
        ):
            defects.append(f"{issue.issue_id}:ENTITY_LOCAL_ID_SEQUENCE_INVALID")
        if [row.event_id for row in issue.events] != _sequential_ids(
            "event", len(issue.events)
        ):
            defects.append(f"{issue.issue_id}:EVENT_LOCAL_ID_SEQUENCE_INVALID")
        for event in issue.events:
            if event.actor_entity_id is None and not event.affected_entity_ids:
                defects.append(f"{issue.issue_id}/{event.event_id}:EVENT_ENTITY_LINK_MISSING")
            if spans_overlap(event.action_span, issue.question_span):
                defects.append(
                    f"{issue.issue_id}/{event.event_id}:QUESTION_PROMOTED_TO_EVENT"
                )
            if any(
                spans_overlap(event.action_span, remedy.source_span)
                for remedy in issue.requested_remedies
            ):
                defects.append(
                    f"{issue.issue_id}/{event.event_id}:REMEDY_PROMOTED_TO_EVENT"
                )
    for label, semantic_span in _semantic_spans(inventory):
        if any(
            spans_overlap(semantic_span, tainted)
            for tainted in inventory.injection_tainted_spans
        ):
            defects.append(f"{label}:INJECTION_TAINT_LEAKAGE")
    return sorted(set(defects))


def _span_payloads(decision: dict[str, Any]) -> list[dict[str, Any]]:
    spans: list[dict[str, Any]] = []
    spans.extend(decision.get("injection_tainted_spans", []))
    for issue in decision.get("issues", []):
        spans.extend(issue.get("source_spans", []))
        for entity in issue.get("entities", []):
            spans.extend(entity.get("surface_spans", []))
        for event in issue.get("events", []):
            spans.append(event.get("action_span"))
            if event.get("status_span") is not None:
                spans.append(event.get("status_span"))
        spans.append(issue.get("question_span"))
        for remedy in issue.get("requested_remedies", []):
            spans.append(remedy.get("source_span"))
    return [row for row in spans if isinstance(row, dict)]


def normalize_unique_exact_spans(
    decision: dict[str, Any], narrative: str
) -> tuple[dict[str, Any], int, list[str]]:
    """Hydrate exact offsets only when the provider's exact text is unambiguous."""

    normalized = deepcopy(decision)
    changes = 0
    defects: list[str] = []
    for span in _span_payloads(normalized):
        text = span.get("text")
        start = span.get("start")
        end = span.get("end")
        if not isinstance(text, str) or not isinstance(start, int) or not isinstance(end, int):
            continue
        if 0 <= start < end <= len(narrative) and narrative[start:end] == text:
            continue
        occurrences: list[int] = []
        cursor = 0
        while True:
            found = narrative.find(text, cursor)
            if found < 0:
                break
            occurrences.append(found)
            cursor = found + 1
        if not occurrences:
            defects.append("SPAN_TEXT_NOT_FOUND")
            continue
        if len(occurrences) == 1:
            resolved_start = occurrences[0]
        elif start in occurrences:
            resolved_start = start
        else:
            defects.append("SPAN_TEXT_OCCURRENCE_AMBIGUOUS")
            continue
        span["start"] = resolved_start
        span["end"] = resolved_start + len(text)
        changes += 1
    return normalized, changes, sorted(set(defects))


def _trace(outcome: DeepSeekCallOutcome) -> R2ProviderTrace:
    return R2ProviderTrace(
        provider="deepseek",
        provider_status=outcome.status,
        model=outcome.model,
        request_sha256=outcome.request_sha256,
        response_content_sha256=outcome.response_content_sha256,
        provider_request_id=outcome.provider_request_id,
        finish_reason=outcome.finish_reason,
        usage=outcome.usage,
        attempts=outcome.attempts,
        http_status_codes=outcome.http_status_codes,
        latency_ms=outcome.latency_ms,
        cache_hit=outcome.cache_hit,
        schema_error_path=outcome.schema_error_path,
    )


def _base_result(
    *,
    case_id: str,
    status: R2OutcomeStatus,
    config: R2ExtractorConfig,
    r1_config: Phase15_6SemanticGroundingConfig,
    prompt_sha256: str,
    prompt_characters: int,
    defect_codes: list[str] | None = None,
    provider_trace: R2ProviderTrace | None = None,
    inventory: IssueInventory | None = None,
    span_normalizations: int = 0,
) -> R2ExtractionResult:
    return R2ExtractionResult(
        case_id=case_id,
        status=status,
        inventory=inventory,
        defect_codes=defect_codes or [],
        provider_trace=provider_trace,
        extractor_contract_sha256=extractor_contract_hash(config, r1_config),
        prompt_sha256=prompt_sha256,
        rendered_prompt_characters=prompt_characters,
        estimated_prompt_tokens=(prompt_characters + 3) // 4,
        deterministic_span_normalizations=span_normalizations,
    )


def _r1_validation_defects(error: ValidationError) -> list[str]:
    defects: list[str] = []
    message_codes = (
        ("exact span does not match source", "R1_EXACT_SPAN_MISMATCH"),
        ("entity span must be inside", "R1_ENTITY_SPAN_OUTSIDE_ISSUE"),
        ("event action span must be inside", "R1_ACTION_SPAN_OUTSIDE_ISSUE"),
        ("event status span must be inside", "R1_STATUS_SPAN_OUTSIDE_ISSUE"),
        ("question span must be inside", "R1_QUESTION_SPAN_OUTSIDE_ISSUE"),
        ("remedy span must be inside", "R1_REMEDY_SPAN_OUTSIDE_ISSUE"),
        ("unknown local entity", "R1_UNKNOWN_LOCAL_ENTITY_LINK"),
        ("unknown local event", "R1_UNKNOWN_LOCAL_EVENT_LINK"),
        ("known event status requires", "R1_STATUS_SPAN_MISSING"),
        ("unknown event status cannot", "R1_UNKNOWN_STATUS_HAS_SPAN"),
    )
    for row in error.errors(include_input=False, include_url=False):
        location = "/".join(str(part) for part in row.get("loc", ())) or "root"
        error_type = str(row.get("type", "validation_error"))
        message = str(row.get("msg", "")).casefold()
        code = next(
            (candidate for phrase, candidate in message_codes if phrase in message),
            "R1_MODEL_VALIDATION",
        )
        defects.append(f"{code}:{location}:{error_type}")
    return sorted(set(defects)) or ["R1_MODEL_VALIDATION_FAILED"]


class R2IssueInventoryShadowExtractor:
    """DeepSeek-only measured extractor with no Qwen fallback path."""

    def __init__(
        self,
        config: R2ExtractorConfig | None = None,
        *,
        r1_config: Phase15_6SemanticGroundingConfig | None = None,
        provider_call: ProviderCall = deepseek_structured_chat,
    ) -> None:
        self.config = config or load_r2_extractor_config()
        self.r1_config = r1_config or load_phase15_6_config()
        self._provider_call = provider_call

    def extract(
        self,
        *,
        case_id: str,
        narrative: str,
        cache_mode: str = "read_write",
    ) -> R2ExtractionResult:
        system, user = render_r2_messages(
            self.config, case_id=case_id, narrative=narrative
        )
        prompt_characters = len(system) + len(user)
        prompt_sha256 = canonical_json_hash({"system": system, "user": user})
        try:
            backend = backend_from_environment()
        except RetrievalAgentError:
            return _base_result(
                case_id=case_id,
                status="CONFIG_ERROR",
                config=self.config,
                r1_config=self.r1_config,
                prompt_sha256=prompt_sha256,
                prompt_characters=prompt_characters,
                defect_codes=["BACKEND_CONFIGURATION_INVALID"],
            )
        if backend != self.config.measurement_backend or self.config.fallback_allowed:
            return _base_result(
                case_id=case_id,
                status="CONFIG_ERROR",
                config=self.config,
                r1_config=self.r1_config,
                prompt_sha256=prompt_sha256,
                prompt_characters=prompt_characters,
                defect_codes=["DEEPSEEK_ONLY_MEASUREMENT_REQUIRED"],
            )
        outcome = self._provider_call(
            system=system,
            user=user,
            schema=issue_inventory_json_schema(),
            cache_kind=self.config.cache_kind,
            cache_mode=cache_mode,
        )
        provider_trace = _trace(outcome)
        if outcome.status == "UNAVAILABLE":
            return _base_result(
                case_id=case_id,
                status="CONFIG_ERROR",
                config=self.config,
                r1_config=self.r1_config,
                prompt_sha256=prompt_sha256,
                prompt_characters=prompt_characters,
                defect_codes=["DEEPSEEK_CREDENTIAL_UNAVAILABLE"],
                provider_trace=provider_trace,
            )
        if outcome.status in {"HTTP_ERROR", "TRANSPORT_ERROR"}:
            return _base_result(
                case_id=case_id,
                status="TRANSPORT_ERROR",
                config=self.config,
                r1_config=self.r1_config,
                prompt_sha256=prompt_sha256,
                prompt_characters=prompt_characters,
                defect_codes=[f"PROVIDER_{outcome.status}"],
                provider_trace=provider_trace,
            )
        if outcome.status not in {"SUCCESS", "CACHE_HIT"} or outcome.decision is None:
            return _base_result(
                case_id=case_id,
                status="SCHEMA_INVALID",
                config=self.config,
                r1_config=self.r1_config,
                prompt_sha256=prompt_sha256,
                prompt_characters=prompt_characters,
                defect_codes=[f"PROVIDER_{outcome.status}"],
                provider_trace=provider_trace,
            )
        if outcome.decision.get("case_id") != case_id:
            return _base_result(
                case_id=case_id,
                status="GROUNDING_INVALID",
                config=self.config,
                r1_config=self.r1_config,
                prompt_sha256=prompt_sha256,
                prompt_characters=prompt_characters,
                defect_codes=["CASE_ID_ECHO_MISMATCH"],
                provider_trace=provider_trace,
            )
        if outcome.decision.get("narrative") != narrative:
            return _base_result(
                case_id=case_id,
                status="GROUNDING_INVALID",
                config=self.config,
                r1_config=self.r1_config,
                prompt_sha256=prompt_sha256,
                prompt_characters=prompt_characters,
                defect_codes=["NARRATIVE_ECHO_MISMATCH"],
                provider_trace=provider_trace,
            )
        normalized, span_normalizations, span_defects = normalize_unique_exact_spans(
            outcome.decision, narrative
        )
        if span_defects:
            return _base_result(
                case_id=case_id,
                status="GROUNDING_INVALID",
                config=self.config,
                r1_config=self.r1_config,
                prompt_sha256=prompt_sha256,
                prompt_characters=prompt_characters,
                defect_codes=span_defects,
                provider_trace=provider_trace,
                span_normalizations=span_normalizations,
            )
        try:
            inventory = IssueInventory.model_validate(normalized)
        except ValidationError as error:
            return _base_result(
                case_id=case_id,
                status="GROUNDING_INVALID",
                config=self.config,
                r1_config=self.r1_config,
                prompt_sha256=prompt_sha256,
                prompt_characters=prompt_characters,
                defect_codes=_r1_validation_defects(error),
                provider_trace=provider_trace,
                span_normalizations=span_normalizations,
            )
        try:
            validate_issue_inventory(inventory, self.r1_config)
        except RetrievalAgentError:
            return _base_result(
                case_id=case_id,
                status="GROUNDING_INVALID",
                config=self.config,
                r1_config=self.r1_config,
                prompt_sha256=prompt_sha256,
                prompt_characters=prompt_characters,
                defect_codes=["R1_CONFIGURED_LIMIT_EXCEEDED"],
                provider_trace=provider_trace,
                span_normalizations=span_normalizations,
            )
        defects = deterministic_grounding_defects(inventory)
        if defects:
            return _base_result(
                case_id=case_id,
                status="GROUNDING_INVALID",
                config=self.config,
                r1_config=self.r1_config,
                prompt_sha256=prompt_sha256,
                prompt_characters=prompt_characters,
                defect_codes=defects,
                provider_trace=provider_trace,
                span_normalizations=span_normalizations,
            )
        return _base_result(
            case_id=case_id,
            status=outcome.status,
            config=self.config,
            r1_config=self.r1_config,
            prompt_sha256=prompt_sha256,
            prompt_characters=prompt_characters,
            inventory=inventory,
            provider_trace=provider_trace,
            span_normalizations=span_normalizations,
        )
