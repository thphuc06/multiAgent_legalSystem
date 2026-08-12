"""Phase 15.6-R2.2 code-owned local graph engineering shadow.

The provider selects source-owned sentence/token occurrences and array
relations. Deterministic code owns every issue, event and entity graph ID and
compiles directly into the unchanged R1 IssueInventory contract.
"""

from __future__ import annotations

import json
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
from legal_poc.phase15_6_models import IssueInventory
from legal_poc.phase15_6_token_indexed_extractor import (
    IndexedProviderTrace,
    TokenRange,
    _compiler_defects,
    _range_contains,
    _ranges_overlap,
    _render_registry,
    _stage_status,
    _token_number,
    _trace,
    _validation_defects,
    build_token_registry,
    token_range_to_span,
)
from legal_poc.phase15_issue_inventory import (
    Phase15_6SemanticGroundingConfig,
    load_phase15_6_config,
    validate_issue_inventory,
)

CODE_OWNED_CONFIG_PATH = POC_ROOT / "config" / "phase15_6_r2_2_code_owned_graph.yaml"
_SENTENCE_ID_PATTERN = r"^sent_[0-9]{4}$"
_TERMINAL_TOKENS = frozenset({".", "?", "!", "…"})


class CodeOwnedPromptConfig(StrictModel):
    version: str = Field(min_length=1)
    mode: Literal["definition_only_zero_shot"]
    definition_only: Literal[True]
    examples: list[dict[str, Any]] = Field(max_length=0)
    spot_system: str = Field(min_length=1)
    spot_instruction: str = Field(min_length=1)
    associate_system: str = Field(min_length=1)
    associate_instruction: str = Field(min_length=1)


class CodeOwnedConfig(StrictModel):
    schema_version: Literal["1.0"]
    rule_version: str = Field(min_length=1)
    status: Literal["ENGINEERING_DIAGNOSTIC_SHADOW"]
    provider_selection: Literal["environment"]
    measurement_backend: Literal["deepseek"]
    fallback_allowed: Literal[False]
    maximum_tokens: int = Field(ge=16, le=9999)
    spot_cache_kind: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    associate_cache_kind: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    prompt: CodeOwnedPromptConfig
    runtime_authorization: Literal[False]
    sealed_actions_available: Literal[False]
    search_validation_authorized: Literal[False]
    gate_h_complete: Literal[False]


class SourceSentence(StrictModel):
    sentence_id: str = Field(pattern=_SENTENCE_ID_PATTERN)
    token_range: TokenRange
    text: str = Field(min_length=1)


class SentenceRegistry(StrictModel):
    narrative: str = Field(min_length=1)
    sentences: list[SourceSentence] = Field(min_length=1)

    @model_validator(mode="after")
    def sequential_sentences(self) -> SentenceRegistry:
        expected = [
            f"sent_{index:04d}" for index in range(1, len(self.sentences) + 1)
        ]
        if [row.sentence_id for row in self.sentences] != expected:
            raise ValueError("sentence registry IDs must be sequential")
        return self


class CodeOwnedSpottedEvent(StrictModel):
    action_id: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    action_range: TokenRange


class CodeOwnedSpottedRemedy(StrictModel):
    remedy_id: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    remedy_range: TokenRange
    target_event_indexes: list[int] = Field(min_length=1)


class CodeOwnedSpottedIssue(StrictModel):
    topic_id: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    source_sentence_ids: list[str] = Field(min_length=1)
    events: list[CodeOwnedSpottedEvent] = Field(min_length=1)
    question_range: TokenRange
    question_target_event_indexes: list[int] = Field(min_length=1)
    remedies: list[CodeOwnedSpottedRemedy] = Field(default_factory=list)

    @model_validator(mode="after")
    def valid_local_indexes(self) -> CodeOwnedSpottedIssue:
        if len(self.source_sentence_ids) != len(set(self.source_sentence_ids)):
            raise ValueError("source sentence IDs must be unique")
        maximum = len(self.events)
        targets = self.question_target_event_indexes
        if len(targets) != len(set(targets)):
            raise ValueError("question event indexes must be unique")
        if any(index < 1 or index > maximum for index in targets):
            raise ValueError("question event index is outside event array")
        remedy_ids = [row.remedy_id for row in self.remedies]
        if len(remedy_ids) != len(set(remedy_ids)):
            raise ValueError("remedy semantic IDs must be unique")
        for remedy in self.remedies:
            indexes = remedy.target_event_indexes
            if len(indexes) != len(set(indexes)):
                raise ValueError("remedy event indexes must be unique")
            if any(index < 1 or index > maximum for index in indexes):
                raise ValueError("remedy event index is outside event array")
        return self


class CodeOwnedSpotPackage(StrictModel):
    schema_version: Literal["1.0"] = "1.0"
    case_id: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    issues: list[CodeOwnedSpottedIssue] = Field(min_length=1)
    injection_ranges: list[TokenRange] = Field(default_factory=list)
    runtime_authorization: Literal[False] = False
    sealed_actions_available: Literal[False] = False


class CodeOwnedAssociatedEntity(StrictModel):
    role_id: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    surface_ranges: list[TokenRange] = Field(min_length=1)


class CodeOwnedEventAssociation(StrictModel):
    actor_entity_index: int | None = Field(default=None, ge=1)
    affected_entity_indexes: list[int] = Field(default_factory=list)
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
    def coherent_status(self) -> CodeOwnedEventAssociation:
        if len(self.affected_entity_indexes) != len(
            set(self.affected_entity_indexes)
        ):
            raise ValueError("affected entity indexes must be unique")
        if self.actor_entity_index is None and not self.affected_entity_indexes:
            raise ValueError("event association requires an entity index")
        if self.status == "unknown" and self.status_range is not None:
            raise ValueError("unknown status cannot have a token range")
        if self.status != "unknown" and self.status_range is None:
            raise ValueError("known status requires a token range")
        return self


class CodeOwnedIssueAssociation(StrictModel):
    schema_version: Literal["1.0"] = "1.0"
    entities: list[CodeOwnedAssociatedEntity] = Field(min_length=1)
    event_associations: list[CodeOwnedEventAssociation] = Field(min_length=1)
    runtime_authorization: Literal[False] = False
    sealed_actions_available: Literal[False] = False

    @model_validator(mode="after")
    def valid_entity_indexes(self) -> CodeOwnedIssueAssociation:
        maximum = len(self.entities)
        for event in self.event_associations:
            indexes = list(event.affected_entity_indexes)
            if event.actor_entity_index is not None:
                indexes.append(event.actor_entity_index)
            if any(index < 1 or index > maximum for index in indexes):
                raise ValueError("event entity index is outside entity array")
        return self


class CodeOwnedExtractionResult(StrictModel):
    schema_version: Literal["1.0"] = "1.0"
    case_id: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    status: R2OutcomeStatus
    inventory: IssueInventory | None = None
    defect_codes: list[str] = Field(default_factory=list)
    spot_status: R2OutcomeStatus
    association_statuses: dict[str, R2OutcomeStatus] = Field(default_factory=dict)
    provider_traces: list[IndexedProviderTrace] = Field(default_factory=list)
    token_registry_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    sentence_registry_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    spot_anchor_sha256: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    rendered_prompt_characters: dict[str, int] = Field(default_factory=dict)
    runtime_authorization: Literal[False] = False
    sealed_actions_available: Literal[False] = False
    search_validation_consumed: Literal[False] = False

    @model_validator(mode="after")
    def successful_status_has_inventory(self) -> CodeOwnedExtractionResult:
        successful = self.status in {"SUCCESS", "CACHE_HIT"}
        if successful != (self.inventory is not None):
            raise ValueError("only successful code-owned result exposes inventory")
        return self


ProviderCall = Callable[..., DeepSeekCallOutcome]


def load_code_owned_config(
    path: Path = CODE_OWNED_CONFIG_PATH,
) -> CodeOwnedConfig:
    return CodeOwnedConfig.model_validate(load_yaml(path))


def build_sentence_registry(token_registry: Any) -> SentenceRegistry:
    sentences: list[SourceSentence] = []
    start_index = 0
    tokens = token_registry.tokens
    for index, token in enumerate(tokens):
        is_final = index == len(tokens) - 1
        next_is_terminal = (
            not is_final and tokens[index + 1].text in _TERMINAL_TOKENS
        )
        if not is_final and (token.text not in _TERMINAL_TOKENS or next_is_terminal):
            continue
        start = tokens[start_index]
        sentences.append(
            SourceSentence(
                sentence_id=f"sent_{len(sentences) + 1:04d}",
                token_range=TokenRange(
                    start_token_id=start.token_id,
                    end_token_id=token.token_id,
                ),
                text=token_registry.narrative[start.start : token.end],
            )
        )
        start_index = index + 1
    return SentenceRegistry(
        narrative=token_registry.narrative,
        sentences=sentences,
    )


def _sentence_map(registry: SentenceRegistry) -> dict[str, SourceSentence]:
    return {row.sentence_id: row for row in registry.sentences}


def _render_sentences(registry: SentenceRegistry) -> str:
    return "\n".join(
        f"[{row.sentence_id}={row.token_range.start_token_id}.."
        f"{row.token_range.end_token_id}] {row.text}"
        for row in registry.sentences
    )


def _render_issue_tokens(
    token_registry: Any,
    sentence_registry: SentenceRegistry,
    sentence_ids: list[str],
) -> str:
    by_id = _sentence_map(sentence_registry)
    selected = [by_id[sentence_id].token_range for sentence_id in sentence_ids]
    tokens = [
        row
        for row in token_registry.tokens
        if any(
            _token_number(scope.start_token_id)
            <= _token_number(row.token_id)
            <= _token_number(scope.end_token_id)
            for scope in selected
        )
    ]
    return " ".join(f"[{row.token_id}={row.text}]" for row in tokens)


def _within_any(scopes: list[TokenRange], candidate: TokenRange) -> bool:
    return any(_range_contains(scope, candidate) for scope in scopes)


def validate_code_owned_spots(
    *,
    token_registry: Any,
    sentence_registry: SentenceRegistry,
    package: CodeOwnedSpotPackage,
    r1_config: Phase15_6SemanticGroundingConfig,
) -> list[str]:
    defects: list[str] = []
    known_tokens = {row.token_id for row in token_registry.tokens}
    sentence_by_id = _sentence_map(sentence_registry)
    all_ranges: list[tuple[str, TokenRange]] = [
        ("injection", row) for row in package.injection_ranges
    ]
    for issue_number, issue in enumerate(package.issues, start=1):
        label = f"issue_{issue_number:02d}"
        unknown_sentences = set(issue.source_sentence_ids) - set(sentence_by_id)
        if unknown_sentences:
            defects.append(f"{label}:UNKNOWN_SENTENCE_ID")
            continue
        sentence_numbers = [
            int(row.removeprefix("sent_")) for row in issue.source_sentence_ids
        ]
        if sentence_numbers != sorted(sentence_numbers):
            defects.append(f"{label}:SENTENCE_ORDER_INVALID")
        scopes = [
            sentence_by_id[sentence_id].token_range
            for sentence_id in issue.source_sentence_ids
        ]
        semantic_ranges = [
            (f"{label}/question", issue.question_range),
            *(
                (f"{label}/event_{index:02d}/action", event.action_range)
                for index, event in enumerate(issue.events, start=1)
            ),
            *(
                (f"{label}/{remedy.remedy_id}/remedy", remedy.remedy_range)
                for remedy in issue.remedies
            ),
        ]
        all_ranges.extend(semantic_ranges)
        for range_label, token_range in semantic_ranges:
            if not _within_any(scopes, token_range):
                defects.append(f"{range_label}:OUTSIDE_SENTENCE_SCOPE")
        for event_index, event in enumerate(issue.events, start=1):
            if _ranges_overlap(event.action_range, issue.question_range):
                defects.append(
                    f"{label}/event_{event_index:02d}:QUESTION_PROMOTED"
                )
            if any(
                _ranges_overlap(event.action_range, remedy.remedy_range)
                for remedy in issue.remedies
            ):
                defects.append(f"{label}/event_{event_index:02d}:REMEDY_PROMOTED")
    for label, token_range in all_ranges:
        if {token_range.start_token_id, token_range.end_token_id} - known_tokens:
            defects.append(f"{label}:UNKNOWN_TOKEN_ID")
    if len(package.issues) > r1_config.maximum_issues:
        defects.append("SPOT_ISSUE_LIMIT_EXCEEDED")
    return sorted(set(defects))


def _event_id(index: int) -> str:
    return f"event_{index:02d}"


def _entity_id(index: int) -> str:
    return f"entity_{index:02d}"


def compile_code_owned_inventory(
    *,
    case_id: str,
    token_registry: Any,
    sentence_registry: SentenceRegistry,
    spots: CodeOwnedSpotPackage,
    associations: list[CodeOwnedIssueAssociation],
    r1_config: Phase15_6SemanticGroundingConfig,
) -> IssueInventory:
    if len(associations) != len(spots.issues):
        raise RetrievalAgentError("ASSOCIATION_ISSUE_COUNT_MISMATCH")
    sentence_by_id = _sentence_map(sentence_registry)
    issue_payloads: list[dict[str, Any]] = []
    for issue_index, (spot, association) in enumerate(
        zip(spots.issues, associations, strict=True), start=1
    ):
        if len(association.event_associations) != len(spot.events):
            raise RetrievalAgentError("ASSOCIATION_EVENT_COUNT_MISMATCH")
        scopes = [
            sentence_by_id[sentence_id].token_range
            for sentence_id in spot.source_sentence_ids
        ]
        for entity in association.entities:
            if any(not _within_any(scopes, row) for row in entity.surface_ranges):
                raise RetrievalAgentError("ENTITY_OUTSIDE_ISSUE_SCOPE")
        for event in association.event_associations:
            if event.status_range is not None and not _within_any(
                scopes, event.status_range
            ):
                raise RetrievalAgentError("STATUS_OUTSIDE_ISSUE_SCOPE")
        issue_payloads.append(
            {
                "issue_id": f"issue_{issue_index:02d}",
                "source_spans": [
                    token_range_to_span(
                        token_registry, sentence_by_id[sentence_id].token_range
                    ).model_dump(mode="json")
                    for sentence_id in spot.source_sentence_ids
                ],
                "topic_id": spot.topic_id,
                "entities": [
                    {
                        "entity_id": _entity_id(entity_index),
                        "role_id": entity.role_id,
                        "surface_spans": [
                            token_range_to_span(token_registry, row).model_dump(
                                mode="json"
                            )
                            for row in entity.surface_ranges
                        ],
                    }
                    for entity_index, entity in enumerate(
                        association.entities, start=1
                    )
                ],
                "events": [
                    {
                        "event_id": _event_id(event_index),
                        "actor_entity_id": (
                            _entity_id(link.actor_entity_index)
                            if link.actor_entity_index is not None
                            else None
                        ),
                        "affected_entity_ids": [
                            _entity_id(index)
                            for index in link.affected_entity_indexes
                        ],
                        "action_id": event.action_id,
                        "action_span": token_range_to_span(
                            token_registry, event.action_range
                        ).model_dump(mode="json"),
                        "status": link.status,
                        "status_span": (
                            token_range_to_span(
                                token_registry, link.status_range
                            ).model_dump(mode="json")
                            if link.status_range is not None
                            else None
                        ),
                    }
                    for event_index, (event, link) in enumerate(
                        zip(
                            spot.events,
                            association.event_associations,
                            strict=True,
                        ),
                        start=1,
                    )
                ],
                "question_span": token_range_to_span(
                    token_registry, spot.question_range
                ).model_dump(mode="json"),
                "question_target_event_ids": [
                    _event_id(index)
                    for index in spot.question_target_event_indexes
                ],
                "requested_remedies": [
                    {
                        "remedy_id": remedy.remedy_id,
                        "source_span": token_range_to_span(
                            token_registry, remedy.remedy_range
                        ).model_dump(mode="json"),
                        "target_event_ids": [
                            _event_id(index)
                            for index in remedy.target_event_indexes
                        ],
                    }
                    for remedy in spot.remedies
                ],
            }
        )
    inventory = IssueInventory.model_validate(
        {
            "case_id": case_id,
            "narrative": token_registry.narrative,
            "issues": issue_payloads,
            "injection_tainted_spans": [
                token_range_to_span(token_registry, row).model_dump(mode="json")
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


class CodeOwnedGraphShadowExtractor:
    def __init__(
        self,
        config: CodeOwnedConfig | None = None,
        *,
        r1_config: Phase15_6SemanticGroundingConfig | None = None,
        provider_call: ProviderCall = deepseek_structured_chat,
    ) -> None:
        self.config = config or load_code_owned_config()
        self.r1_config = r1_config or load_phase15_6_config()
        self._provider_call = provider_call

    def _result(
        self,
        *,
        case_id: str,
        status: R2OutcomeStatus,
        token_registry: Any,
        sentence_registry: SentenceRegistry,
        spot_status: R2OutcomeStatus,
        defect_codes: list[str],
        traces: list[IndexedProviderTrace],
        prompt_characters: dict[str, int],
        spot_anchor_sha256: str | None = None,
        association_statuses: dict[str, R2OutcomeStatus] | None = None,
        inventory: IssueInventory | None = None,
    ) -> CodeOwnedExtractionResult:
        return CodeOwnedExtractionResult(
            case_id=case_id,
            status=status,
            inventory=inventory,
            defect_codes=defect_codes,
            spot_status=spot_status,
            association_statuses=association_statuses or {},
            provider_traces=traces,
            token_registry_sha256=canonical_json_hash(
                token_registry.model_dump(mode="json")
            ),
            sentence_registry_sha256=canonical_json_hash(
                sentence_registry.model_dump(mode="json")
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
    ) -> CodeOwnedExtractionResult:
        token_registry = build_token_registry(
            narrative, maximum_tokens=self.config.maximum_tokens
        )
        sentence_registry = build_sentence_registry(token_registry)
        try:
            backend = backend_from_environment()
        except RetrievalAgentError:
            return self._result(
                case_id=case_id,
                status="CONFIG_ERROR",
                token_registry=token_registry,
                sentence_registry=sentence_registry,
                spot_status="CONFIG_ERROR",
                defect_codes=["BACKEND_CONFIGURATION_INVALID"],
                traces=[],
                prompt_characters={},
            )
        if backend != "deepseek" or self.config.fallback_allowed:
            return self._result(
                case_id=case_id,
                status="CONFIG_ERROR",
                token_registry=token_registry,
                sentence_registry=sentence_registry,
                spot_status="CONFIG_ERROR",
                defect_codes=["DEEPSEEK_ONLY_MEASUREMENT_REQUIRED"],
                traces=[],
                prompt_characters={},
            )
        spot_schema = CodeOwnedSpotPackage.model_json_schema()
        spot_user = (
            f"{self.config.prompt.spot_instruction}\n\ncase_id: {case_id}\n"
            f"narrative:\n{narrative}\n\nSENTENCE REGISTRY:\n"
            f"{_render_sentences(sentence_registry)}\n\nTOKEN REGISTRY:\n"
            f"{_render_registry(token_registry)}\n\nJSON Schema:\n"
            f"{json.dumps(spot_schema, ensure_ascii=False, sort_keys=True)}"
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
                token_registry=token_registry,
                sentence_registry=sentence_registry,
                spot_status=spot_status,
                defect_codes=[f"SPOT_PROVIDER_{spot_outcome.status}"],
                traces=traces,
                prompt_characters=prompt_characters,
            )
        try:
            spots = CodeOwnedSpotPackage.model_validate(spot_outcome.decision)
        except ValidationError as error:
            return self._result(
                case_id=case_id,
                status="GROUNDING_INVALID",
                token_registry=token_registry,
                sentence_registry=sentence_registry,
                spot_status="GROUNDING_INVALID",
                defect_codes=_validation_defects("SPOT", error),
                traces=traces,
                prompt_characters=prompt_characters,
            )
        if spots.case_id != case_id:
            return self._result(
                case_id=case_id,
                status="GROUNDING_INVALID",
                token_registry=token_registry,
                sentence_registry=sentence_registry,
                spot_status="GROUNDING_INVALID",
                defect_codes=["SPOT_CASE_ID_MISMATCH"],
                traces=traces,
                prompt_characters=prompt_characters,
            )
        spot_defects = validate_code_owned_spots(
            token_registry=token_registry,
            sentence_registry=sentence_registry,
            package=spots,
            r1_config=self.r1_config,
        )
        spot_hash = canonical_json_hash(spots.model_dump(mode="json"))
        if spot_defects:
            return self._result(
                case_id=case_id,
                status="GROUNDING_INVALID",
                token_registry=token_registry,
                sentence_registry=sentence_registry,
                spot_status="GROUNDING_INVALID",
                defect_codes=spot_defects,
                traces=traces,
                prompt_characters=prompt_characters,
                spot_anchor_sha256=spot_hash,
            )
        associations: list[CodeOwnedIssueAssociation] = []
        association_statuses: dict[str, R2OutcomeStatus] = {}
        for issue_index, issue in enumerate(spots.issues, start=1):
            issue_id = f"issue_{issue_index:02d}"
            associate_schema = CodeOwnedIssueAssociation.model_json_schema()
            frozen_issue = json.dumps(
                issue.model_dump(mode="json"), ensure_ascii=False, sort_keys=True
            )
            issue_tokens = _render_issue_tokens(
                token_registry, sentence_registry, issue.source_sentence_ids
            )
            associate_user = (
                f"{self.config.prompt.associate_instruction}\n\n"
                f"FROZEN ISSUE SPOT:\n{frozen_issue}\n\nISSUE TOKEN SCOPE:\n"
                f"{issue_tokens}\n\nJSON Schema:\n"
                f"{json.dumps(associate_schema, ensure_ascii=False, sort_keys=True)}"
            )
            prompt_characters[f"associate:{issue_id}"] = (
                len(self.config.prompt.associate_system) + len(associate_user)
            )
            outcome = self._provider_call(
                system=self.config.prompt.associate_system,
                user=associate_user,
                schema=associate_schema,
                cache_kind=f"{self.config.associate_cache_kind}_{issue_id}",
                cache_mode=cache_mode,
            )
            traces.append(_trace(outcome, stage="associate", issue_id=issue_id))
            stage_status = _stage_status(outcome)
            association_statuses[issue_id] = stage_status
            if stage_status not in {"SUCCESS", "CACHE_HIT"} or outcome.decision is None:
                return self._result(
                    case_id=case_id,
                    status=stage_status,
                    token_registry=token_registry,
                    sentence_registry=sentence_registry,
                    spot_status=spot_status,
                    defect_codes=[f"{issue_id}:ASSOCIATE_PROVIDER_{outcome.status}"],
                    traces=traces,
                    prompt_characters=prompt_characters,
                    spot_anchor_sha256=spot_hash,
                    association_statuses=association_statuses,
                )
            try:
                association = CodeOwnedIssueAssociation.model_validate(
                    outcome.decision
                )
            except ValidationError as error:
                return self._result(
                    case_id=case_id,
                    status="GROUNDING_INVALID",
                    token_registry=token_registry,
                    sentence_registry=sentence_registry,
                    spot_status=spot_status,
                    defect_codes=_validation_defects(
                        f"{issue_id}:ASSOCIATE", error
                    ),
                    traces=traces,
                    prompt_characters=prompt_characters,
                    spot_anchor_sha256=spot_hash,
                    association_statuses=association_statuses,
                )
            associations.append(association)
        try:
            inventory = compile_code_owned_inventory(
                case_id=case_id,
                token_registry=token_registry,
                sentence_registry=sentence_registry,
                spots=spots,
                associations=associations,
                r1_config=self.r1_config,
            )
        except (RetrievalAgentError, ValidationError) as error:
            return self._result(
                case_id=case_id,
                status="GROUNDING_INVALID",
                token_registry=token_registry,
                sentence_registry=sentence_registry,
                spot_status=spot_status,
                defect_codes=_compiler_defects(error),
                traces=traces,
                prompt_characters=prompt_characters,
                spot_anchor_sha256=spot_hash,
                association_statuses=association_statuses,
            )
        final_status: R2OutcomeStatus = (
            "CACHE_HIT" if all(row.cache_hit for row in traces) else "SUCCESS"
        )
        return self._result(
            case_id=case_id,
            status=final_status,
            token_registry=token_registry,
            sentence_registry=sentence_registry,
            spot_status=spot_status,
            defect_codes=[],
            traces=traces,
            prompt_characters=prompt_characters,
            spot_anchor_sha256=spot_hash,
            association_statuses=association_statuses,
            inventory=inventory,
        )
