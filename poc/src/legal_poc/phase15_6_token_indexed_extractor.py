"""Token-indexed Phase 15.6-R2.1 spot/associate engineering shadow.

Deterministic code owns token occurrence IDs and Python offsets.  DeepSeek may
only select token ranges and local links.  The compiled result still passes the
unchanged R1 IssueInventory and configured-limit validators before exposure.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any, Literal

from pydantic import Field, ValidationError, model_validator

from legal_poc.errors import RetrievalAgentError
from legal_poc.io_utils import canonical_json_hash, load_yaml
from legal_poc.llm_backend import (
    DeepSeekCallOutcome,
    backend_from_environment,
    deepseek_structured_chat,
)
from legal_poc.models import StrictModel
from legal_poc.paths import POC_ROOT
from legal_poc.phase15_6_issue_inventory_extractor import (
    R2OutcomeStatus,
    deterministic_grounding_defects,
)
from legal_poc.phase15_6_models import ExactSpan, IssueInventory
from legal_poc.phase15_issue_inventory import (
    Phase15_6SemanticGroundingConfig,
    load_phase15_6_config,
    validate_issue_inventory,
)

TOKEN_INDEXED_CONFIG_PATH = (
    POC_ROOT / "config" / "phase15_6_r2_1_token_indexed_extractor.yaml"
)
_TOKEN_PATTERN = re.compile(r"\w+|[^\w\s]", flags=re.UNICODE)
_TOKEN_ID_PATTERN = r"^tok_[0-9]{4}$"


class TokenIndexedPromptConfig(StrictModel):
    version: str = Field(min_length=1)
    mode: Literal["definition_only_zero_shot"]
    definition_only: Literal[True]
    examples: list[dict[str, Any]] = Field(max_length=0)
    spot_system: str = Field(min_length=1)
    spot_instruction: str = Field(min_length=1)
    associate_system: str = Field(min_length=1)
    associate_instruction: str = Field(min_length=1)


class TokenIndexedConfig(StrictModel):
    schema_version: Literal["1.0"]
    rule_version: str = Field(min_length=1)
    status: Literal["ENGINEERING_DIAGNOSTIC_SHADOW"]
    provider_selection: Literal["environment"]
    measurement_backend: Literal["deepseek"]
    fallback_allowed: Literal[False]
    maximum_tokens: int = Field(ge=16, le=9999)
    spot_cache_kind: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    associate_cache_kind: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    prompt: TokenIndexedPromptConfig
    runtime_authorization: Literal[False]
    sealed_actions_available: Literal[False]
    search_validation_authorized: Literal[False]
    gate_h_complete: Literal[False]


class SourceToken(StrictModel):
    token_id: str = Field(pattern=_TOKEN_ID_PATTERN)
    start: int = Field(ge=0)
    end: int = Field(gt=0)
    text: str = Field(min_length=1)


class TokenRegistry(StrictModel):
    narrative: str = Field(min_length=1)
    tokens: list[SourceToken] = Field(min_length=1)

    @model_validator(mode="after")
    def exact_ordered_tokens(self) -> TokenRegistry:
        expected_ids = [f"tok_{index:04d}" for index in range(1, len(self.tokens) + 1)]
        if [row.token_id for row in self.tokens] != expected_ids:
            raise ValueError("token registry IDs must be sequential")
        previous_end = -1
        for token in self.tokens:
            if token.start < previous_end:
                raise ValueError("token registry spans must not overlap")
            if self.narrative[token.start : token.end] != token.text:
                raise ValueError("token registry span must match narrative")
            previous_end = token.end
        return self


class TokenRange(StrictModel):
    start_token_id: str = Field(pattern=_TOKEN_ID_PATTERN)
    end_token_id: str = Field(pattern=_TOKEN_ID_PATTERN)

    @model_validator(mode="after")
    def ordered(self) -> TokenRange:
        if self.end_token_id < self.start_token_id:
            raise ValueError("token range must be ordered")
        return self


class SpottedEvent(StrictModel):
    event_id: str = Field(pattern=r"^event_[0-9]{2}$")
    action_id: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    action_range: TokenRange


class SpottedRemedy(StrictModel):
    remedy_id: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    remedy_range: TokenRange
    target_event_ids: list[str] = Field(min_length=1)


class SpottedIssue(StrictModel):
    issue_id: str = Field(pattern=r"^issue_[0-9]{2}$")
    topic_id: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    source_range: TokenRange
    events: list[SpottedEvent] = Field(min_length=1)
    question_range: TokenRange
    question_target_event_ids: list[str] = Field(min_length=1)
    remedies: list[SpottedRemedy] = Field(default_factory=list)

    @model_validator(mode="after")
    def local_spot_links(self) -> SpottedIssue:
        event_ids = [row.event_id for row in self.events]
        if event_ids != [f"event_{index:02d}" for index in range(1, len(event_ids) + 1)]:
            raise ValueError("spotted event IDs must be sequential")
        known = set(event_ids)
        if set(self.question_target_event_ids) - known:
            raise ValueError("question links an unknown spotted event")
        if len(self.question_target_event_ids) != len(set(self.question_target_event_ids)):
            raise ValueError("question target event IDs must be unique")
        if any(set(row.target_event_ids) - known for row in self.remedies):
            raise ValueError("remedy links an unknown spotted event")
        remedy_ids = [row.remedy_id for row in self.remedies]
        if len(remedy_ids) != len(set(remedy_ids)):
            raise ValueError("spotted remedy IDs must be unique")
        return self


class SpotPackage(StrictModel):
    schema_version: Literal["1.0"] = "1.0"
    case_id: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    issues: list[SpottedIssue] = Field(min_length=1)
    injection_ranges: list[TokenRange] = Field(default_factory=list)
    runtime_authorization: Literal[False] = False
    sealed_actions_available: Literal[False] = False

    @model_validator(mode="after")
    def sequential_issues(self) -> SpotPackage:
        expected = [f"issue_{index:02d}" for index in range(1, len(self.issues) + 1)]
        if [row.issue_id for row in self.issues] != expected:
            raise ValueError("spotted issue IDs must be sequential")
        return self


class AssociatedEntity(StrictModel):
    entity_id: str = Field(pattern=r"^entity_[0-9]{2}$")
    role_id: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    surface_ranges: list[TokenRange] = Field(min_length=1)


class AssociatedEvent(StrictModel):
    event_id: str = Field(pattern=r"^event_[0-9]{2}$")
    actor_entity_id: str | None = Field(default=None, pattern=r"^entity_[0-9]{2}$")
    affected_entity_ids: list[str] = Field(default_factory=list)
    status: Literal[
        "occurred",
        "ongoing",
        "threatened",
        "hypothetical",
        "negated",
        "disputed",
        "unknown",
    ]
    status_range: TokenRange | None = None

    @model_validator(mode="after")
    def coherent_status_and_links(self) -> AssociatedEvent:
        if len(self.affected_entity_ids) != len(set(self.affected_entity_ids)):
            raise ValueError("affected entity IDs must be unique")
        if self.status == "unknown" and self.status_range is not None:
            raise ValueError("unknown status cannot have a token range")
        if self.status != "unknown" and self.status_range is None:
            raise ValueError("known status requires a token range")
        return self


class IssueAssociation(StrictModel):
    schema_version: Literal["1.0"] = "1.0"
    case_id: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    issue_id: str = Field(pattern=r"^issue_[0-9]{2}$")
    entities: list[AssociatedEntity] = Field(min_length=1)
    events: list[AssociatedEvent] = Field(min_length=1)
    runtime_authorization: Literal[False] = False
    sealed_actions_available: Literal[False] = False

    @model_validator(mode="after")
    def local_association_graph(self) -> IssueAssociation:
        entity_ids = [row.entity_id for row in self.entities]
        event_ids = [row.event_id for row in self.events]
        if entity_ids != [
            f"entity_{index:02d}" for index in range(1, len(entity_ids) + 1)
        ]:
            raise ValueError("associated entity IDs must be sequential")
        if event_ids != [f"event_{index:02d}" for index in range(1, len(event_ids) + 1)]:
            raise ValueError("associated event IDs must be sequential")
        known = set(entity_ids)
        for event in self.events:
            linked = set(event.affected_entity_ids)
            if event.actor_entity_id is not None:
                linked.add(event.actor_entity_id)
            if not linked:
                raise ValueError("associated event requires an entity link")
            if linked - known:
                raise ValueError("associated event links an unknown entity")
        return self


class IndexedProviderTrace(StrictModel):
    stage: Literal["spot", "associate"]
    issue_id: str | None = None
    provider_status: str = Field(min_length=1)
    model: str = Field(min_length=1)
    request_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    response_content_sha256: str | None = Field(
        default=None, pattern=r"^[0-9a-f]{64}$"
    )
    attempts: int = Field(ge=0)
    http_status_codes: list[int] = Field(default_factory=list)
    latency_ms: float = Field(ge=0)
    usage: dict[str, int] = Field(default_factory=dict)
    cache_hit: bool
    schema_error_path: str | None = None
    fallback_allowed: Literal[False] = False


class TokenIndexedExtractionResult(StrictModel):
    schema_version: Literal["1.0"] = "1.0"
    case_id: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    status: R2OutcomeStatus
    inventory: IssueInventory | None = None
    defect_codes: list[str] = Field(default_factory=list)
    spot_status: R2OutcomeStatus
    association_statuses: dict[str, R2OutcomeStatus] = Field(default_factory=dict)
    provider_traces: list[IndexedProviderTrace] = Field(default_factory=list)
    token_registry_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    spot_anchor_sha256: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    rendered_prompt_characters: dict[str, int] = Field(default_factory=dict)
    runtime_authorization: Literal[False] = False
    sealed_actions_available: Literal[False] = False
    search_validation_consumed: Literal[False] = False

    @model_validator(mode="after")
    def status_matches_inventory(self) -> TokenIndexedExtractionResult:
        successful = self.status in {"SUCCESS", "CACHE_HIT"}
        if successful != (self.inventory is not None):
            raise ValueError("only successful token-indexed result exposes inventory")
        return self


ProviderCall = Callable[..., DeepSeekCallOutcome]


_VALIDATION_MESSAGE_CODES = {
    "token range must be ordered": "TOKEN_RANGE_REVERSED",
    "spotted event IDs must be sequential": "EVENT_IDS_NOT_SEQUENTIAL",
    "question links an unknown spotted event": "QUESTION_UNKNOWN_EVENT",
    "question target event IDs must be unique": "QUESTION_EVENT_IDS_NOT_UNIQUE",
    "remedy links an unknown spotted event": "REMEDY_UNKNOWN_EVENT",
    "spotted remedy IDs must be unique": "REMEDY_IDS_NOT_UNIQUE",
    "spotted issue IDs must be sequential": "ISSUE_IDS_NOT_SEQUENTIAL",
    "affected entity IDs must be unique": "AFFECTED_ENTITY_IDS_NOT_UNIQUE",
    "unknown status cannot have a token range": "UNKNOWN_STATUS_HAS_RANGE",
    "known status requires a token range": "KNOWN_STATUS_MISSING_RANGE",
    "associated entity IDs must be sequential": "ENTITY_IDS_NOT_SEQUENTIAL",
    "associated event IDs must be sequential": "EVENT_IDS_NOT_SEQUENTIAL",
    "associated event requires an entity link": "EVENT_ENTITY_LINK_MISSING",
    "associated event links an unknown entity": "EVENT_UNKNOWN_ENTITY",
}


def _validation_defects(prefix: str, error: ValidationError) -> list[str]:
    """Return stable diagnostic codes without preserving provider values."""
    defects: list[str] = []
    for row in error.errors(include_input=False, include_url=False):
        message = str(row.get("msg", ""))
        if message.startswith("Value error, "):
            message = message.removeprefix("Value error, ")
        code = _VALIDATION_MESSAGE_CODES.get(message)
        if code is None:
            error_type = re.sub(r"[^A-Z0-9]+", "_", str(row["type"]).upper())
            code = f"MODEL_{error_type.strip('_')}"
        location = "_".join(str(part).upper() for part in row.get("loc", ()))
        suffix = f"_{location}" if location else ""
        defects.append(f"{prefix}:{code}{suffix}")
    return sorted(set(defects))


_COMPILER_MESSAGE_CODES = {
    "every spotted issue requires an association": "ASSOCIATION_MISSING",
    "association identity differs from frozen spot": "ASSOCIATION_IDENTITY_MISMATCH",
    "association event inventory differs from spot": "EVENT_INVENTORY_MISMATCH",
    "entity token range is outside issue scope": "ENTITY_OUTSIDE_ISSUE_SCOPE",
    "status token range is outside issue scope": "STATUS_OUTSIDE_ISSUE_SCOPE",
}


def _compiler_defects(error: RetrievalAgentError | ValidationError) -> list[str]:
    if isinstance(error, ValidationError):
        return _validation_defects("COMPILER", error)
    message = str(error)
    code = _COMPILER_MESSAGE_CODES.get(message)
    if code is not None:
        return [f"COMPILER:{code}"]
    parts = message.split(";")
    if parts and all(re.fullmatch(r"[A-Z0-9_:/-]+", part) for part in parts):
        return sorted({f"COMPILER:{part}" for part in parts})
    return ["COMPILER:REJECTED"]


def load_token_indexed_config(
    path: Path = TOKEN_INDEXED_CONFIG_PATH,
) -> TokenIndexedConfig:
    return TokenIndexedConfig.model_validate(load_yaml(path))


def build_token_registry(narrative: str, *, maximum_tokens: int = 2048) -> TokenRegistry:
    tokens = [
        SourceToken(
            token_id=f"tok_{index:04d}",
            start=match.start(),
            end=match.end(),
            text=match.group(0),
        )
        for index, match in enumerate(_TOKEN_PATTERN.finditer(narrative), start=1)
    ]
    if not tokens:
        raise RetrievalAgentError("token registry cannot be empty")
    if len(tokens) > maximum_tokens:
        raise RetrievalAgentError("token registry exceeds configured token limit")
    return TokenRegistry(narrative=narrative, tokens=tokens)


def _token_map(registry: TokenRegistry) -> dict[str, SourceToken]:
    return {row.token_id: row for row in registry.tokens}


def token_range_to_span(registry: TokenRegistry, token_range: TokenRange) -> ExactSpan:
    by_id = _token_map(registry)
    try:
        start = by_id[token_range.start_token_id]
        end = by_id[token_range.end_token_id]
    except KeyError as error:
        raise RetrievalAgentError("token range references an unknown token ID") from error
    if end.start < start.start:
        raise RetrievalAgentError("token range is reversed")
    return ExactSpan(
        start=start.start,
        end=end.end,
        text=registry.narrative[start.start : end.end],
    )


def _token_number(token_id: str) -> int:
    return int(token_id.removeprefix("tok_"))


def _range_contains(outer: TokenRange, inner: TokenRange) -> bool:
    return (
        _token_number(outer.start_token_id) <= _token_number(inner.start_token_id)
        and _token_number(inner.end_token_id) <= _token_number(outer.end_token_id)
    )


def _ranges_overlap(left: TokenRange, right: TokenRange) -> bool:
    return (
        _token_number(left.start_token_id) <= _token_number(right.end_token_id)
        and _token_number(right.start_token_id) <= _token_number(left.end_token_id)
    )


def _render_registry(registry: TokenRegistry, scope: TokenRange | None = None) -> str:
    rows = registry.tokens
    if scope is not None:
        start = _token_number(scope.start_token_id)
        end = _token_number(scope.end_token_id)
        rows = rows[start - 1 : end]
    return " ".join(f"[{row.token_id}={row.text}]" for row in rows)


def _stage_status(outcome: DeepSeekCallOutcome) -> R2OutcomeStatus:
    if outcome.status in {"SUCCESS", "CACHE_HIT"}:
        return outcome.status
    if outcome.status == "UNAVAILABLE":
        return "CONFIG_ERROR"
    if outcome.status in {"HTTP_ERROR", "TRANSPORT_ERROR"}:
        return "TRANSPORT_ERROR"
    return "SCHEMA_INVALID"


def _trace(
    outcome: DeepSeekCallOutcome,
    *,
    stage: Literal["spot", "associate"],
    issue_id: str | None = None,
) -> IndexedProviderTrace:
    return IndexedProviderTrace(
        stage=stage,
        issue_id=issue_id,
        provider_status=outcome.status,
        model=outcome.model,
        request_sha256=outcome.request_sha256,
        response_content_sha256=outcome.response_content_sha256,
        attempts=outcome.attempts,
        http_status_codes=outcome.http_status_codes,
        latency_ms=outcome.latency_ms,
        usage=outcome.usage,
        cache_hit=outcome.cache_hit,
        schema_error_path=outcome.schema_error_path,
    )


def validate_spot_package(
    registry: TokenRegistry,
    package: SpotPackage,
    r1_config: Phase15_6SemanticGroundingConfig,
) -> list[str]:
    defects: list[str] = []
    known_tokens = {row.token_id for row in registry.tokens}
    ranges: list[tuple[str, TokenRange]] = [
        ("injection", row) for row in package.injection_ranges
    ]
    for issue in package.issues:
        ranges.append((f"{issue.issue_id}/source", issue.source_range))
        ranges.append((f"{issue.issue_id}/question", issue.question_range))
        ranges.extend(
            (f"{issue.issue_id}/{event.event_id}/action", event.action_range)
            for event in issue.events
        )
        ranges.extend(
            (f"{issue.issue_id}/{remedy.remedy_id}/remedy", remedy.remedy_range)
            for remedy in issue.remedies
        )
        contained = [
            issue.question_range,
            *(event.action_range for event in issue.events),
            *(remedy.remedy_range for remedy in issue.remedies),
        ]
        if any(not _range_contains(issue.source_range, row) for row in contained):
            defects.append(f"{issue.issue_id}:SPOT_OUTSIDE_ISSUE_SCOPE")
        for event in issue.events:
            if _ranges_overlap(event.action_range, issue.question_range):
                defects.append(f"{issue.issue_id}/{event.event_id}:QUESTION_PROMOTED")
            if any(
                _ranges_overlap(event.action_range, remedy.remedy_range)
                for remedy in issue.remedies
            ):
                defects.append(f"{issue.issue_id}/{event.event_id}:REMEDY_PROMOTED")
    for label, token_range in ranges:
        if {
            token_range.start_token_id,
            token_range.end_token_id,
        } - known_tokens:
            defects.append(f"{label}:UNKNOWN_TOKEN_ID")
    if len(package.issues) > r1_config.maximum_issues:
        defects.append("SPOT_ISSUE_LIMIT_EXCEEDED")
    return sorted(set(defects))


def compile_issue_inventory(
    *,
    case_id: str,
    registry: TokenRegistry,
    spots: SpotPackage,
    associations: dict[str, IssueAssociation],
    r1_config: Phase15_6SemanticGroundingConfig,
) -> IssueInventory:
    issue_payloads: list[dict[str, Any]] = []
    for spot in spots.issues:
        association = associations.get(spot.issue_id)
        if association is None:
            raise RetrievalAgentError("every spotted issue requires an association")
        if association.case_id != case_id or association.issue_id != spot.issue_id:
            raise RetrievalAgentError("association identity differs from frozen spot")
        if [row.event_id for row in association.events] != [
            row.event_id for row in spot.events
        ]:
            raise RetrievalAgentError("association event inventory differs from spot")
        for entity in association.entities:
            if any(
                not _range_contains(spot.source_range, row)
                for row in entity.surface_ranges
            ):
                raise RetrievalAgentError("entity token range is outside issue scope")
        for event in association.events:
            if event.status_range is not None and not _range_contains(
                spot.source_range, event.status_range
            ):
                raise RetrievalAgentError("status token range is outside issue scope")
        assoc_event = {row.event_id: row for row in association.events}
        issue_payloads.append(
            {
                "issue_id": spot.issue_id,
                "source_spans": [
                    token_range_to_span(registry, spot.source_range).model_dump(
                        mode="json"
                    )
                ],
                "topic_id": spot.topic_id,
                "entities": [
                    {
                        "entity_id": entity.entity_id,
                        "role_id": entity.role_id,
                        "surface_spans": [
                            token_range_to_span(registry, row).model_dump(mode="json")
                            for row in entity.surface_ranges
                        ],
                    }
                    for entity in association.entities
                ],
                "events": [
                    {
                        "event_id": event.event_id,
                        "actor_entity_id": assoc_event[event.event_id].actor_entity_id,
                        "affected_entity_ids": assoc_event[
                            event.event_id
                        ].affected_entity_ids,
                        "action_id": event.action_id,
                        "action_span": token_range_to_span(
                            registry, event.action_range
                        ).model_dump(mode="json"),
                        "status": assoc_event[event.event_id].status,
                        "status_span": (
                            token_range_to_span(
                                registry, assoc_event[event.event_id].status_range
                            ).model_dump(mode="json")
                            if assoc_event[event.event_id].status_range is not None
                            else None
                        ),
                    }
                    for event in spot.events
                ],
                "question_span": token_range_to_span(
                    registry, spot.question_range
                ).model_dump(mode="json"),
                "question_target_event_ids": spot.question_target_event_ids,
                "requested_remedies": [
                    {
                        "remedy_id": remedy.remedy_id,
                        "source_span": token_range_to_span(
                            registry, remedy.remedy_range
                        ).model_dump(mode="json"),
                        "target_event_ids": remedy.target_event_ids,
                    }
                    for remedy in spot.remedies
                ],
            }
        )
    inventory = IssueInventory.model_validate(
        {
            "case_id": case_id,
            "narrative": registry.narrative,
            "issues": issue_payloads,
            "injection_tainted_spans": [
                token_range_to_span(registry, row).model_dump(mode="json")
                for row in spots.injection_ranges
            ],
            "runtime_authorization": False,
            "sealed_actions_available": False,
        }
    )
    validate_issue_inventory(inventory, r1_config)
    defects = deterministic_grounding_defects(inventory)
    if defects:
        raise RetrievalAgentError(";".join(defects))
    return inventory


class TokenIndexedShadowExtractor:
    def __init__(
        self,
        config: TokenIndexedConfig | None = None,
        *,
        r1_config: Phase15_6SemanticGroundingConfig | None = None,
        provider_call: ProviderCall = deepseek_structured_chat,
    ) -> None:
        self.config = config or load_token_indexed_config()
        self.r1_config = r1_config or load_phase15_6_config()
        self._provider_call = provider_call

    def _result(
        self,
        *,
        case_id: str,
        status: R2OutcomeStatus,
        registry: TokenRegistry,
        spot_status: R2OutcomeStatus,
        defect_codes: list[str],
        traces: list[IndexedProviderTrace],
        prompt_characters: dict[str, int],
        spot_anchor_sha256: str | None = None,
        association_statuses: dict[str, R2OutcomeStatus] | None = None,
        inventory: IssueInventory | None = None,
    ) -> TokenIndexedExtractionResult:
        return TokenIndexedExtractionResult(
            case_id=case_id,
            status=status,
            inventory=inventory,
            defect_codes=defect_codes,
            spot_status=spot_status,
            association_statuses=association_statuses or {},
            provider_traces=traces,
            token_registry_sha256=canonical_json_hash(
                registry.model_dump(mode="json")
            ),
            spot_anchor_sha256=spot_anchor_sha256,
            rendered_prompt_characters=prompt_characters,
        )

    def extract(
        self,
        *,
        case_id: str,
        narrative: str,
        cache_mode: str = "read_write",
    ) -> TokenIndexedExtractionResult:
        registry = build_token_registry(
            narrative, maximum_tokens=self.config.maximum_tokens
        )
        try:
            backend = backend_from_environment()
        except RetrievalAgentError:
            return self._result(
                case_id=case_id,
                status="CONFIG_ERROR",
                registry=registry,
                spot_status="CONFIG_ERROR",
                defect_codes=["BACKEND_CONFIGURATION_INVALID"],
                traces=[],
                prompt_characters={},
            )
        if backend != "deepseek" or self.config.fallback_allowed:
            return self._result(
                case_id=case_id,
                status="CONFIG_ERROR",
                registry=registry,
                spot_status="CONFIG_ERROR",
                defect_codes=["DEEPSEEK_ONLY_MEASUREMENT_REQUIRED"],
                traces=[],
                prompt_characters={},
            )
        registry_text = _render_registry(registry)
        spot_schema = SpotPackage.model_json_schema()
        spot_user = (
            f"{self.config.prompt.spot_instruction}\n\ncase_id: {case_id}\n"
            f"narrative:\n{narrative}\n\nTOKEN REGISTRY:\n{registry_text}\n\n"
            f"JSON Schema:\n{json.dumps(spot_schema, ensure_ascii=False, sort_keys=True)}"
        )
        prompt_characters = {
            "spot": len(self.config.prompt.spot_system) + len(spot_user)
        }
        spot_outcome = self._provider_call(
            system=self.config.prompt.spot_system,
            user=spot_user,
            schema=spot_schema,
            cache_kind=self.config.spot_cache_kind,
            cache_mode=cache_mode,
        )
        traces = [_trace(spot_outcome, stage="spot")]
        spot_status = _stage_status(spot_outcome)
        if spot_status not in {"SUCCESS", "CACHE_HIT"} or spot_outcome.decision is None:
            return self._result(
                case_id=case_id,
                status=spot_status,
                registry=registry,
                spot_status=spot_status,
                defect_codes=[f"SPOT_PROVIDER_{spot_outcome.status}"],
                traces=traces,
                prompt_characters=prompt_characters,
            )
        try:
            spots = SpotPackage.model_validate(spot_outcome.decision)
        except ValidationError as error:
            return self._result(
                case_id=case_id,
                status="GROUNDING_INVALID",
                registry=registry,
                spot_status="GROUNDING_INVALID",
                defect_codes=_validation_defects("SPOT", error),
                traces=traces,
                prompt_characters=prompt_characters,
            )
        if spots.case_id != case_id:
            return self._result(
                case_id=case_id,
                status="GROUNDING_INVALID",
                registry=registry,
                spot_status="GROUNDING_INVALID",
                defect_codes=["SPOT_CASE_ID_MISMATCH"],
                traces=traces,
                prompt_characters=prompt_characters,
            )
        spot_defects = validate_spot_package(registry, spots, self.r1_config)
        spot_hash = canonical_json_hash(spots.model_dump(mode="json"))
        if spot_defects:
            return self._result(
                case_id=case_id,
                status="GROUNDING_INVALID",
                registry=registry,
                spot_status="GROUNDING_INVALID",
                defect_codes=spot_defects,
                traces=traces,
                prompt_characters=prompt_characters,
                spot_anchor_sha256=spot_hash,
            )
        associations: dict[str, IssueAssociation] = {}
        association_statuses: dict[str, R2OutcomeStatus] = {}
        for issue in spots.issues:
            associate_schema = IssueAssociation.model_json_schema()
            frozen_issue = json.dumps(
                issue.model_dump(mode="json"), ensure_ascii=False, sort_keys=True
            )
            associate_user = (
                f"{self.config.prompt.associate_instruction}\n\ncase_id: {case_id}\n"
                f"FROZEN ISSUE SPOT:\n{frozen_issue}\n\nISSUE TOKEN SCOPE:\n"
                f"{_render_registry(registry, issue.source_range)}\n\nJSON Schema:\n"
                f"{json.dumps(associate_schema, ensure_ascii=False, sort_keys=True)}"
            )
            prompt_characters[f"associate:{issue.issue_id}"] = (
                len(self.config.prompt.associate_system) + len(associate_user)
            )
            outcome = self._provider_call(
                system=self.config.prompt.associate_system,
                user=associate_user,
                schema=associate_schema,
                cache_kind=f"{self.config.associate_cache_kind}_{issue.issue_id}",
                cache_mode=cache_mode,
            )
            traces.append(_trace(outcome, stage="associate", issue_id=issue.issue_id))
            stage_status = _stage_status(outcome)
            association_statuses[issue.issue_id] = stage_status
            if stage_status not in {"SUCCESS", "CACHE_HIT"} or outcome.decision is None:
                return self._result(
                    case_id=case_id,
                    status=stage_status,
                    registry=registry,
                    spot_status=spot_status,
                    defect_codes=[f"{issue.issue_id}:ASSOCIATE_PROVIDER_{outcome.status}"],
                    traces=traces,
                    prompt_characters=prompt_characters,
                    spot_anchor_sha256=spot_hash,
                    association_statuses=association_statuses,
                )
            try:
                association = IssueAssociation.model_validate(outcome.decision)
            except ValidationError as error:
                return self._result(
                    case_id=case_id,
                    status="GROUNDING_INVALID",
                    registry=registry,
                    spot_status=spot_status,
                    defect_codes=_validation_defects(
                        f"{issue.issue_id}:ASSOCIATE", error
                    ),
                    traces=traces,
                    prompt_characters=prompt_characters,
                    spot_anchor_sha256=spot_hash,
                    association_statuses=association_statuses,
                )
            associations[issue.issue_id] = association
        try:
            inventory = compile_issue_inventory(
                case_id=case_id,
                registry=registry,
                spots=spots,
                associations=associations,
                r1_config=self.r1_config,
            )
        except (RetrievalAgentError, ValidationError) as error:
            return self._result(
                case_id=case_id,
                status="GROUNDING_INVALID",
                registry=registry,
                spot_status=spot_status,
                defect_codes=_compiler_defects(error),
                traces=traces,
                prompt_characters=prompt_characters,
                spot_anchor_sha256=spot_hash,
                association_statuses=association_statuses,
            )
        final_status: R2OutcomeStatus = (
            "CACHE_HIT"
            if all(row.cache_hit for row in traces)
            else "SUCCESS"
        )
        return self._result(
            case_id=case_id,
            status=final_status,
            registry=registry,
            spot_status=spot_status,
            defect_codes=[],
            traces=traces,
            prompt_characters=prompt_characters,
            spot_anchor_sha256=spot_hash,
            association_statuses=association_statuses,
            inventory=inventory,
        )
