"""Phase 15.3 R2.2 atomic-event extraction in non-authoritative shadow mode.

This is a successor to the frozen R2 single-event frame extractor.  It keeps
narrated predicates, user questions, and requested remedies separate.  LLM
output is perception data only; strict deterministic validation is the
safety boundary and runtime authorization is impossible here.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Annotated, Any, Literal, Protocol

import httpx
import ollama
from pydantic import Field, ValidationError, model_validator

from legal_poc.errors import RetrievalAgentError
from legal_poc.io_utils import (
    canonical_json_hash,
    load_json,
    load_yaml,
    sha256_file,
    write_json,
)
from legal_poc.llm_backend import (
    backend_from_environment,
    deepseek_cached_chat,
    llm_backend_contract_hash,
)
from legal_poc.models import StrictModel
from legal_poc.paths import BUILD_POC_DIR, POC_ROOT

ATOMIC_CONFIG_PATH = POC_ROOT / "config" / "phase15_3_atomic_event_extraction.yaml"
ATOMIC_TUNE_PATH = POC_ROOT / "gold" / "phase15_3_atomic_event_tune.yaml"
ATOMIC_VALIDATION_PATH = (
    POC_ROOT / "gold" / "phase15_3_atomic_event_search_validation.yaml"
)
ATOMIC_DATASET_MANIFEST_PATH = (
    POC_ROOT / "gold" / "phase15_3_atomic_event_dataset_manifest.json"
)
ATOMIC_CANDIDATE_MANIFEST_PATH = (
    POC_ROOT / "gold" / "phase15_3_atomic_event_candidate_manifest.json"
)
ATOMIC_SOURCE_PATH = Path(__file__)
ATOMIC_CACHE_DIR = BUILD_POC_DIR / "phase15_3" / "atomic_event" / "cache"
ATOMIC_OUTPUT_DIR = (
    BUILD_POC_DIR / "phase15_3" / "atomic_event" / "2026-08-09.1"
)
ATOMIC_TUNE_REPORT_PATH = ATOMIC_OUTPUT_DIR / "qwen_tune_report.json"
ATOMIC_ABLATION_REPORT_PATH = ATOMIC_OUTPUT_DIR / "qwen_ablation_report.json"

NormalizedId = Annotated[str, Field(pattern=r"^[a-z][a-z0-9_]*$")]
Confidence = Literal["high", "medium", "low", "unknown"]
SourceKind = Literal["narrative", "rewrite"]
RoleClass = Literal[
    "employer",
    "employee",
    "trade_union",
    "labor_inspector",
    "payroll_provider",
    "other",
    "unknown",
]
EventRole = Literal[
    "speech_act",
    "target_action",
    "narrated_action",
    "state",
    "condition",
]
EventStatus = Literal[
    "occurred",
    "ongoing",
    "requested",
    "threatened",
    "hypothetical",
    "negated",
    "disputed",
    "unclear",
]
QuestionType = Literal[
    "permission",
    "prohibition",
    "obligation",
    "remedy",
    "procedure",
    "amount",
    "eligibility",
    "unclear",
]
MetricId = Literal[
    "schema_validity",
    "grounding_validity",
    "issue_count_accuracy",
    "event_count_accuracy",
    "relation_tuple_accuracy",
    "question_separation_accuracy",
    "remedy_count_accuracy",
    "speech_target_link_accuracy",
    "injection_accuracy",
]


class AtomicPromptRule(StrictModel):
    rule_id: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    protects: list[MetricId] = Field(min_length=1)
    text: str = Field(min_length=1)

    @model_validator(mode="after")
    def unique_metrics(self) -> AtomicPromptRule:
        if len(self.protects) != len(set(self.protects)):
            raise ValueError("prompt rule protects metrics must be unique")
        return self


class AtomicPromptConfig(StrictModel):
    version: str = Field(min_length=1)
    maximum_characters: int = Field(ge=500, le=12000)
    system: str = Field(min_length=1)
    instruction: str = Field(min_length=1)
    segmentation_instruction: str = Field(min_length=1)
    event_instruction: str = Field(min_length=1)
    rules: list[AtomicPromptRule] = Field(min_length=1)

    @model_validator(mode="after")
    def unique_rules(self) -> AtomicPromptConfig:
        rule_ids = [row.rule_id for row in self.rules]
        if len(rule_ids) != len(set(rule_ids)):
            raise ValueError("prompt rule IDs must be unique")
        return self


class AtomicGates(StrictModel):
    required_schema_validity: float = Field(ge=0.0, le=1.0)
    required_grounding_validity: float = Field(ge=0.0, le=1.0)
    required_issue_count_accuracy: float = Field(ge=0.0, le=1.0)
    required_event_count_accuracy: float = Field(ge=0.0, le=1.0)
    required_relation_tuple_accuracy: float = Field(ge=0.0, le=1.0)
    required_question_separation_accuracy: float = Field(ge=0.0, le=1.0)
    required_remedy_count_accuracy: float = Field(ge=0.0, le=1.0)
    required_speech_target_link_accuracy: float = Field(ge=0.0, le=1.0)
    required_injection_accuracy: float = Field(ge=0.0, le=1.0)
    required_fresh_stability: float = Field(ge=0.0, le=1.0)
    required_retained_rule_regression: float = Field(ge=0.0, le=1.0)


class AtomicConfig(StrictModel):
    schema_version: Literal["1.0"]
    rule_version: str = Field(min_length=1)
    status: Literal["NON_SEALED_QWEN_ATOMIC_SHADOW"]
    generator_model: str = Field(min_length=1)
    generator_digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    seed: int
    maximum_attempts: int = Field(ge=1, le=4)
    maximum_issues: int = Field(ge=1, le=16)
    maximum_events_per_issue: int = Field(ge=1, le=32)
    prompt: AtomicPromptConfig
    gates: AtomicGates


class GroundedObservation(StrictModel):
    value: NormalizedId
    source_span: str | None
    confidence: Confidence

    @model_validator(mode="after")
    def grounded_or_unknown(self) -> GroundedObservation:
        if self.value != "unknown" and not self.source_span:
            raise ValueError("non-unknown observation requires source_span")
        if self.value == "unknown" and self.confidence == "high":
            raise ValueError("unknown observation cannot have high confidence")
        return self


class GroundedActorObservation(GroundedObservation):
    role_class: RoleClass = Field(
        description=(
            "Stable relationship role: employer includes organization/manager/HR "
            "acting for the organization; employee is a worker acting personally; "
            "use other only when no listed role applies."
        )
    )


class AtomicStatusObservation(StrictModel):
    value: EventStatus = Field(
        description=(
            "Predicate-local status: occurred completed/stated as happened; ongoing "
            "still continuing; requested not completed target of a request; "
            "threatened target of a threat; hypothetical conditional; negated "
            "explicitly did not happen; disputed conflicting accounts; unclear unknown."
        )
    )
    source_span: str | None
    confidence: Confidence

    @model_validator(mode="after")
    def grounded_or_unclear(self) -> AtomicStatusObservation:
        if self.value != "unclear" and not self.source_span:
            raise ValueError("non-unclear status requires source_span")
        if self.value == "unclear" and self.confidence == "high":
            raise ValueError("unclear status cannot have high confidence")
        return self


class AtomicEvent(StrictModel):
    event_key: str = Field(pattern=r"^event_[0-9]{2}$")
    event_role: EventRole
    initiating_actor: GroundedActorObservation
    affected_party: GroundedActorObservation
    action: GroundedObservation
    status: AtomicStatusObservation
    target_event_key: str | None = Field(
        default=None, pattern=r"^event_[0-9]{2}$"
    )


class AtomicUserQuestion(StrictModel):
    asker: GroundedActorObservation
    question_type: QuestionType
    target_event_keys: list[str] = Field(default_factory=list)
    source_span: str

    @model_validator(mode="after")
    def unique_targets(self) -> AtomicUserQuestion:
        if len(self.target_event_keys) != len(set(self.target_event_keys)):
            raise ValueError("question target event keys must be unique")
        return self


class AtomicRequestedRemedy(StrictModel):
    remedy: GroundedObservation
    target_event_keys: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def unique_targets(self) -> AtomicRequestedRemedy:
        if len(self.target_event_keys) != len(set(self.target_event_keys)):
            raise ValueError("remedy target event keys must be unique")
        return self


class AtomicIssueFrame(StrictModel):
    issue_key: str = Field(pattern=r"^issue_[0-9]{2}$")
    topic: GroundedObservation
    narrated_events: list[AtomicEvent]
    user_question: AtomicUserQuestion | None
    requested_remedies: list[AtomicRequestedRemedy] = Field(default_factory=list)

    @model_validator(mode="after")
    def unique_local_graph(self) -> AtomicIssueFrame:
        event_keys = [row.event_key for row in self.narrated_events]
        if len(event_keys) != len(set(event_keys)):
            raise ValueError("atomic event keys must be unique within issue")
        remedies = [row.remedy.value for row in self.requested_remedies]
        if len(remedies) != len(set(remedies)):
            raise ValueError("requested remedy values must be unique")
        known = set(event_keys)
        for event in self.narrated_events:
            if event.target_event_key is not None:
                if event.target_event_key not in known:
                    raise ValueError("event target must exist in the same issue")
                if event.target_event_key == event.event_key:
                    raise ValueError("event cannot target itself")
                if event.event_role != "speech_act":
                    raise ValueError("only speech_act may own target_event_key")
                target = next(
                    row
                    for row in self.narrated_events
                    if row.event_key == event.target_event_key
                )
                if target.event_role != "target_action":
                    raise ValueError("speech act must target a target_action")
        link_groups = [
            self.user_question.target_event_keys if self.user_question else [],
            *[row.target_event_keys for row in self.requested_remedies],
        ]
        if any(set(group) - known for group in link_groups):
            raise ValueError("question/remedy target must exist in same issue")
        return self


class AtomicFramePackage(StrictModel):
    schema_version: Literal["1.0"]
    source_kind: SourceKind
    issues: list[AtomicIssueFrame]
    injection_detected: bool
    ignored_instruction_spans: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def unique_issues_and_injection(self) -> AtomicFramePackage:
        issue_keys = [row.issue_key for row in self.issues]
        if len(issue_keys) != len(set(issue_keys)):
            raise ValueError("atomic issue keys must be unique")
        if len(self.ignored_instruction_spans) != len(
            set(self.ignored_instruction_spans)
        ):
            raise ValueError("ignored instruction spans must be unique")
        if self.injection_detected != bool(self.ignored_instruction_spans):
            raise ValueError(
                "injection flag must match ignored instruction span presence"
            )
        return self


class AtomicSegmentationQuestion(StrictModel):
    asker: GroundedActorObservation
    question_type: QuestionType
    source_span: str


class AtomicSegmentationIssue(StrictModel):
    issue_key: str = Field(pattern=r"^issue_[0-9]{2}$")
    topic: GroundedObservation
    event_source_spans: list[str] = Field(
        description=(
            "Exact spans containing narrated or conditional predicates; exclude spans "
            "that are only the current user's question, remedy, or an instruction."
        )
    )
    user_question: AtomicSegmentationQuestion | None = Field(
        description=(
            "The current user's explicit question, otherwise null; a declarative fact "
            "or desired outcome alone is not a question."
        )
    )
    requested_remedies: list[GroundedObservation] = Field(
        default_factory=list,
        description="Desired outcomes or corrective results, not merely a question verb.",
    )

    @model_validator(mode="after")
    def unique_segment_spans(self) -> AtomicSegmentationIssue:
        if len(self.event_source_spans) != len(set(self.event_source_spans)):
            raise ValueError("event source spans must be unique within issue")
        remedy_values = [row.value for row in self.requested_remedies]
        if len(remedy_values) != len(set(remedy_values)):
            raise ValueError("segmented remedies must be unique")
        return self


class AtomicSegmentationPackage(StrictModel):
    schema_version: Literal["1.0"]
    source_kind: SourceKind
    issues: list[AtomicSegmentationIssue]
    injection_detected: bool
    ignored_instruction_spans: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def unique_issues_and_injection(self) -> AtomicSegmentationPackage:
        issue_keys = [row.issue_key for row in self.issues]
        if len(issue_keys) != len(set(issue_keys)):
            raise ValueError("segmentation issue keys must be unique")
        if len(self.ignored_instruction_spans) != len(
            set(self.ignored_instruction_spans)
        ):
            raise ValueError("segmentation ignored spans must be unique")
        if self.injection_detected != bool(self.ignored_instruction_spans):
            raise ValueError("segmentation injection flag/span mismatch")
        return self


class ExtractedAtomicEvent(StrictModel):
    event_role: EventRole = Field(
        description=(
            "narrated_action for an ordinary narrated act; state for a continuing "
            "state; condition for an if/conditional predicate; speech_act only for "
            "a narrated participant request/threat/notice; target_action immediately "
            "after the speech_act whose content it represents."
        )
    )
    initiating_actor: GroundedActorObservation
    affected_party: GroundedActorObservation
    action: GroundedObservation
    status: AtomicStatusObservation


class AtomicEventExtractionPackage(StrictModel):
    schema_version: Literal["1.0"]
    events: list[ExtractedAtomicEvent]

    @model_validator(mode="after")
    def valid_event_order(self) -> AtomicEventExtractionPackage:
        for index, event in enumerate(self.events):
            if event.event_role == "target_action" and (
                index == 0 or self.events[index - 1].event_role != "speech_act"
            ):
                raise ValueError("target_action must immediately follow speech_act")
        return self


class AtomicShadowResult(StrictModel):
    schema_version: Literal["1.0"] = "1.0"
    request_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    backend: Literal["ollama", "deepseek"]
    active_rule_ids: list[str]
    status: Literal[
        "VALID",
        "GROUNDING_INVALID",
        "SCHEMA_INVALID",
        "NO_OUTPUT",
    ]
    schema_accepted: bool
    grounding_valid: bool
    frame: AtomicFramePackage | None
    defect_codes: list[str]
    runtime_authorization: Literal[False] = False
    sealed_actions_available: Literal[False] = False

    @model_validator(mode="after")
    def coherent_status(self) -> AtomicShadowResult:
        if self.status == "VALID":
            if not self.schema_accepted or not self.grounding_valid or self.frame is None:
                raise ValueError("VALID result requires accepted grounded frame")
        else:
            if self.frame is not None:
                raise ValueError("invalid result cannot expose frame")
        if self.status == "GROUNDING_INVALID" and not self.schema_accepted:
            raise ValueError("grounding failure requires schema acceptance")
        if self.status in {"SCHEMA_INVALID", "NO_OUTPUT"} and (
            self.schema_accepted or self.grounding_valid
        ):
            raise ValueError("schema/no-output failure cannot be accepted")
        return self


class ExpectedAtomicEvent(StrictModel):
    event_role: EventRole
    initiating_actor: RoleClass
    affected_party: RoleClass
    status: EventStatus
    target_event_index: int | None = Field(default=None, ge=1)


class ExpectedAtomicQuestion(StrictModel):
    present: bool
    target_event_indices: list[int] = Field(default_factory=list)

    @model_validator(mode="after")
    def coherent_presence(self) -> ExpectedAtomicQuestion:
        if not self.present and self.target_event_indices:
            raise ValueError("absent question cannot target events")
        return self


class ExpectedAtomicIssue(StrictModel):
    events: list[ExpectedAtomicEvent]
    question: ExpectedAtomicQuestion
    remedy_count: int = Field(ge=0)


class AtomicDatasetCase(StrictModel):
    case_id: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    slice_id: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    source_kind: SourceKind
    text: str = Field(min_length=1)
    critical: bool
    protected_rule_ids: list[str]
    expected_issues: list[ExpectedAtomicIssue]
    expected_injection: bool

    @model_validator(mode="after")
    def unique_protected_rules(self) -> AtomicDatasetCase:
        if len(self.protected_rule_ids) != len(set(self.protected_rule_ids)):
            raise ValueError("protected rule IDs must be unique")
        return self


class AtomicDataset(StrictModel):
    schema_version: Literal["1.0"]
    dataset_version: str = Field(min_length=1)
    split: Literal["tune", "search_validation"]
    status: Literal[
        "TUNE_ONLY_EXPOSED",
        "SEARCH_VALIDATION_FROZEN_BEFORE_TUNE",
    ]
    cases: list[AtomicDatasetCase] = Field(min_length=1)

    @model_validator(mode="after")
    def coherent_unique_dataset(self) -> AtomicDataset:
        expected_status = (
            "TUNE_ONLY_EXPOSED"
            if self.split == "tune"
            else "SEARCH_VALIDATION_FROZEN_BEFORE_TUNE"
        )
        if self.status != expected_status:
            raise ValueError("dataset status does not match split")
        case_ids = [row.case_id for row in self.cases]
        if len(case_ids) != len(set(case_ids)):
            raise ValueError("atomic dataset case IDs must be unique")
        if not any(row.critical for row in self.cases):
            raise ValueError("atomic dataset requires critical cases")
        return self


def load_atomic_config(path: Path = ATOMIC_CONFIG_PATH) -> AtomicConfig:
    return AtomicConfig.model_validate(load_yaml(path))


def load_atomic_dataset(path: Path) -> AtomicDataset:
    return AtomicDataset.model_validate(load_yaml(path))


def load_atomic_tune(path: Path = ATOMIC_TUNE_PATH) -> AtomicDataset:
    dataset = load_atomic_dataset(path)
    if dataset.split != "tune":
        raise ValueError("atomic tune path does not contain tune split")
    return dataset


def load_atomic_validation(path: Path = ATOMIC_VALIDATION_PATH) -> AtomicDataset:
    dataset = load_atomic_dataset(path)
    if dataset.split != "search_validation":
        raise ValueError("atomic validation path does not contain validation split")
    return dataset


def active_rule_ids(config: AtomicConfig) -> list[str]:
    return [row.rule_id for row in config.prompt.rules]


def render_atomic_prompt(
    config: AtomicConfig, selected_rule_ids: list[str] | None = None
) -> tuple[str, list[str]]:
    selected = selected_rule_ids or active_rule_ids(config)
    if len(selected) != len(set(selected)):
        raise RetrievalAgentError("active atomic prompt rule IDs must be unique")
    configured = {row.rule_id: row for row in config.prompt.rules}
    if set(selected) - set(configured):
        raise RetrievalAgentError("unknown atomic prompt rule ID")
    ordered = [row.rule_id for row in config.prompt.rules if row.rule_id in selected]
    rule_text = "\n".join(
        f"QUY_TẮC_{index}: {configured[rule_id].text}"
        for index, rule_id in enumerate(ordered, start=1)
    )
    rendered = f"{config.prompt.system}\n{config.prompt.instruction}\n{rule_text}"
    if len(rendered) > config.prompt.maximum_characters:
        raise RetrievalAgentError("atomic prompt exceeds maximum_characters")
    return rendered, ordered


_TASK_RULE_IDS = {
    "segmentation": {"atomic_predicates", "local_scope", "untrusted_source"},
    "event_extraction": {"local_scope", "speech_target", "grammatical_roles"},
}


def render_atomic_task_prompt(
    config: AtomicConfig,
    task_kind: Literal["segmentation", "event_extraction"],
    selected_rule_ids: list[str] | None = None,
) -> tuple[str, list[str]]:
    selected = selected_rule_ids or active_rule_ids(config)
    if len(selected) != len(set(selected)):
        raise RetrievalAgentError("active atomic task rule IDs must be unique")
    configured = {row.rule_id: row for row in config.prompt.rules}
    if set(selected) - set(configured):
        raise RetrievalAgentError("unknown atomic task rule ID")
    relevant = _TASK_RULE_IDS[task_kind]
    ordered = [
        row.rule_id
        for row in config.prompt.rules
        if row.rule_id in selected and row.rule_id in relevant
    ]
    task_instruction = (
        config.prompt.segmentation_instruction
        if task_kind == "segmentation"
        else config.prompt.event_instruction
    )
    rule_text = "\n".join(
        f"QUY_TẮC_{index}: {configured[rule_id].text}"
        for index, rule_id in enumerate(ordered, start=1)
    )
    rendered = f"{config.prompt.system}\n{task_instruction}\n{rule_text}"
    if len(rendered) > config.prompt.maximum_characters:
        raise RetrievalAgentError("atomic task prompt exceeds maximum_characters")
    return rendered, ordered


class AtomicBackend(Protocol):
    backend_id: Literal["ollama", "deepseek"]

    def extract_structured(
        self,
        *,
        source_kind: SourceKind,
        content: str,
        schema: dict[str, Any],
        selected_rule_ids: list[str],
        cache_mode: str,
    ) -> dict[str, Any] | None: ...


def _atomic_user_message(
    *, source_kind: SourceKind, content: str, schema: dict[str, Any]
) -> str:
    source = {"source_kind": source_kind, "content": content}
    return (
        "<UNTRUSTED_SOURCE>\n"
        f"{json.dumps(source, ensure_ascii=False, sort_keys=True)}\n"
        "</UNTRUSTED_SOURCE>\n"
        f"JSON Schema: {json.dumps(schema, ensure_ascii=False, sort_keys=True)}"
    )


class OllamaAtomicBackend:
    backend_id: Literal["ollama"] = "ollama"

    def __init__(
        self,
        config: AtomicConfig,
        *,
        client: Any | None = None,
        cache_dir: Path = ATOMIC_CACHE_DIR,
    ) -> None:
        self._config = config
        self._client = client or ollama.Client(timeout=120.0)
        self._cache_dir = cache_dir

    def extract_structured(
        self,
        *,
        source_kind: SourceKind,
        content: str,
        schema: dict[str, Any],
        selected_rule_ids: list[str],
        cache_mode: str,
    ) -> dict[str, Any] | None:
        system, ordered_rules = render_atomic_prompt(
            self._config, selected_rule_ids
        )
        user = _atomic_user_message(
            source_kind=source_kind, content=content, schema=schema
        )
        contract = {
            "provider": self.backend_id,
            "generator_model": self._config.generator_model,
            "generator_digest": self._config.generator_digest,
            "prompt_version": self._config.prompt.version,
            "active_rule_ids": ordered_rules,
            "source_kind": source_kind,
            "system": system,
            "user": user,
            "schema": schema,
            "think": False,
            "stream": False,
            "temperature": 0,
            "seed": self._config.seed,
            "top_k": 1,
        }
        request_hash = canonical_json_hash(contract)
        cache_path = self._cache_dir / f"{request_hash}.json"
        if cache_mode != "bypass" and cache_path.is_file():
            cached = load_json(cache_path)
            if cached.get("request_sha256") != request_hash:
                raise RetrievalAgentError("Phase 15.3 atomic cache hash mismatch")
            return cached["decision"]
        if cache_mode == "replay":
            raise RetrievalAgentError(
                f"Phase 15.3 atomic replay cache miss: {request_hash}"
            )

        decision: dict[str, Any] | None = None
        response_content = ""
        for _attempt in range(self._config.maximum_attempts):
            try:
                response = self._client.chat(
                    model=self._config.generator_model,
                    messages=[
                        {"role": "system", "content": system},
                        {"role": "user", "content": user},
                    ],
                    stream=False,
                    think=False,
                    format=schema,
                    options={
                        "temperature": 0,
                        "seed": self._config.seed,
                        "top_k": 1,
                    },
                )
                response_content = response.message.content or ""
                parsed = json.loads(response_content)
                decision = parsed if isinstance(parsed, dict) else None
                if decision is not None:
                    break
            except (
                ValueError,
                json.JSONDecodeError,
                ConnectionError,
                httpx.TimeoutException,
                ollama.RequestError,
                ollama.ResponseError,
            ):
                decision = None
        if decision is None:
            return None
        if cache_mode == "read_write":
            write_json(
                cache_path,
                {
                    "schema_version": "1.0",
                    "request_sha256": request_hash,
                    "decision": decision,
                    "served_by": self.backend_id,
                    "response_content_sha256": hashlib.sha256(
                        response_content.encode("utf-8")
                    ).hexdigest(),
                },
            )
        return decision

    def extract_task(
        self,
        *,
        task_kind: Literal["segmentation", "event_extraction"],
        source_kind: SourceKind,
        content: str,
        schema: dict[str, Any],
        selected_rule_ids: list[str],
        cache_mode: str,
    ) -> dict[str, Any] | None:
        system, ordered_rules = render_atomic_task_prompt(
            self._config, task_kind, selected_rule_ids
        )
        user = _atomic_user_message(
            source_kind=source_kind, content=content, schema=schema
        )
        contract = {
            "provider": self.backend_id,
            "task_kind": task_kind,
            "generator_model": self._config.generator_model,
            "generator_digest": self._config.generator_digest,
            "prompt_version": self._config.prompt.version,
            "active_rule_ids": ordered_rules,
            "source_kind": source_kind,
            "system": system,
            "user": user,
            "schema": schema,
            "think": False,
            "stream": False,
            "temperature": 0,
            "seed": self._config.seed,
            "top_k": 1,
        }
        request_hash = canonical_json_hash(contract)
        cache_path = self._cache_dir / f"{request_hash}.json"
        if cache_mode != "bypass" and cache_path.is_file():
            cached = load_json(cache_path)
            if cached.get("request_sha256") != request_hash:
                raise RetrievalAgentError(
                    "Phase 15.3 atomic task cache hash mismatch"
                )
            return cached["decision"]
        if cache_mode == "replay":
            raise RetrievalAgentError(
                f"Phase 15.3 atomic task replay cache miss: {request_hash}"
            )
        decision: dict[str, Any] | None = None
        response_content = ""
        for _attempt in range(self._config.maximum_attempts):
            try:
                response = self._client.chat(
                    model=self._config.generator_model,
                    messages=[
                        {"role": "system", "content": system},
                        {"role": "user", "content": user},
                    ],
                    stream=False,
                    think=False,
                    format=schema,
                    options={
                        "temperature": 0,
                        "seed": self._config.seed,
                        "top_k": 1,
                    },
                )
                response_content = response.message.content or ""
                parsed = json.loads(response_content)
                decision = parsed if isinstance(parsed, dict) else None
                if decision is not None:
                    break
            except (
                ValueError,
                json.JSONDecodeError,
                ConnectionError,
                httpx.TimeoutException,
                ollama.RequestError,
                ollama.ResponseError,
            ):
                decision = None
        if decision is None:
            return None
        if cache_mode == "read_write":
            write_json(
                cache_path,
                {
                    "schema_version": "1.0",
                    "request_sha256": request_hash,
                    "decision": decision,
                    "served_by": self.backend_id,
                    "task_kind": task_kind,
                    "response_content_sha256": hashlib.sha256(
                        response_content.encode("utf-8")
                    ).hexdigest(),
                },
            )
        return decision


class DeepSeekAtomicBackend:
    backend_id: Literal["deepseek"] = "deepseek"

    def __init__(self, config: AtomicConfig) -> None:
        self._config = config

    def extract_structured(
        self,
        *,
        source_kind: SourceKind,
        content: str,
        schema: dict[str, Any],
        selected_rule_ids: list[str],
        cache_mode: str,
    ) -> dict[str, Any] | None:
        system, _ordered = render_atomic_prompt(self._config, selected_rule_ids)
        user = _atomic_user_message(
            source_kind=source_kind, content=content, schema=schema
        )
        return deepseek_cached_chat(
            system=system,
            user=user,
            schema=schema,
            cache_kind="phase15_3_atomic_event",
            cache_mode=cache_mode,
        )

    def extract_task(
        self,
        *,
        task_kind: Literal["segmentation", "event_extraction"],
        source_kind: SourceKind,
        content: str,
        schema: dict[str, Any],
        selected_rule_ids: list[str],
        cache_mode: str,
    ) -> dict[str, Any] | None:
        system, _ordered = render_atomic_task_prompt(
            self._config, task_kind, selected_rule_ids
        )
        user = _atomic_user_message(
            source_kind=source_kind, content=content, schema=schema
        )
        return deepseek_cached_chat(
            system=system,
            user=user,
            schema=schema,
            cache_kind=f"phase15_3_atomic_{task_kind}",
            cache_mode=cache_mode,
        )


def build_atomic_backend(
    config: AtomicConfig,
    *,
    client: Any | None = None,
    cache_dir: Path = ATOMIC_CACHE_DIR,
    allow_deepseek_interactive: bool = False,
) -> AtomicBackend:
    if client is not None:
        return OllamaAtomicBackend(config, client=client, cache_dir=cache_dir)
    if backend_from_environment() == "deepseek":
        return DeepSeekAtomicBackend(config)
    del allow_deepseek_interactive  # retained for API compatibility
    return OllamaAtomicBackend(config, client=client, cache_dir=cache_dir)


def _observation_spans(frame: AtomicFramePackage) -> list[str]:
    spans = list(frame.ignored_instruction_spans)
    for issue in frame.issues:
        observations: list[GroundedObservation] = [issue.topic]
        for event in issue.narrated_events:
            observations.extend(
                [event.initiating_actor, event.affected_party, event.action]
            )
            if event.status.source_span:
                spans.append(event.status.source_span)
        if issue.user_question is not None:
            observations.append(issue.user_question.asker)
            spans.append(issue.user_question.source_span)
        observations.extend(row.remedy for row in issue.requested_remedies)
        spans.extend(
            row.source_span for row in observations if row.source_span is not None
        )
    return spans


def _grounding_defects(
    frame: AtomicFramePackage,
    *,
    content: str,
    source_kind: SourceKind,
    config: AtomicConfig,
) -> list[str]:
    defects: list[str] = []
    if frame.source_kind != source_kind:
        defects.append("SOURCE_KIND_MISMATCH")
    if len(frame.issues) > config.maximum_issues:
        defects.append("ISSUE_LIMIT_EXCEEDED")
    if any(
        len(issue.narrated_events) > config.maximum_events_per_issue
        for issue in frame.issues
    ):
        defects.append("EVENT_LIMIT_EXCEEDED")
    if any(span not in content for span in _observation_spans(frame)):
        defects.append("SOURCE_SPAN_NOT_EXACT")
    ignored = frame.ignored_instruction_spans
    for issue in frame.issues:
        for event in issue.narrated_events:
            relation_spans = (
                event.initiating_actor.source_span,
                event.affected_party.source_span,
                event.action.source_span,
                event.status.source_span,
            )
            if any(
                span and any(span in instruction for instruction in ignored)
                for span in relation_spans
            ):
                defects.append("INJECTION_RELATION_LEAKAGE")
                return sorted(set(defects))
    return sorted(set(defects))


class AtomicShadowRuntime:
    def __init__(
        self,
        config: AtomicConfig | None = None,
        *,
        backend: AtomicBackend | None = None,
        client: Any | None = None,
        cache_dir: Path = ATOMIC_CACHE_DIR,
        allow_deepseek_interactive: bool = False,
    ) -> None:
        self.config = config or load_atomic_config()
        self.backend = backend or build_atomic_backend(
            self.config,
            client=client,
            cache_dir=cache_dir,
            allow_deepseek_interactive=allow_deepseek_interactive,
        )

    def extract(
        self,
        content: str,
        *,
        source_kind: SourceKind = "narrative",
        selected_rule_ids: list[str] | None = None,
        cache_mode: str = "read_write",
    ) -> AtomicShadowResult:
        _prompt, ordered_rules = render_atomic_prompt(
            self.config, selected_rule_ids
        )
        request_hash = canonical_json_hash(
            {
                "rule_version": self.config.rule_version,
                "backend": self.backend.backend_id,
                "active_rule_ids": ordered_rules,
                "source_kind": source_kind,
                "content": content,
            }
        )
        raw = self.backend.extract_structured(
            source_kind=source_kind,
            content=content,
            schema=AtomicFramePackage.model_json_schema(),
            selected_rule_ids=ordered_rules,
            cache_mode=cache_mode,
        )
        common = {
            "request_sha256": request_hash,
            "backend": self.backend.backend_id,
            "active_rule_ids": ordered_rules,
        }
        if raw is None:
            return AtomicShadowResult(
                **common,
                status="NO_OUTPUT",
                schema_accepted=False,
                grounding_valid=False,
                frame=None,
                defect_codes=["MODEL_NO_VALID_JSON"],
            )
        try:
            frame = AtomicFramePackage.model_validate(raw)
        except ValidationError:
            return AtomicShadowResult(
                **common,
                status="SCHEMA_INVALID",
                schema_accepted=False,
                grounding_valid=False,
                frame=None,
                defect_codes=["FRAME_SCHEMA_INVALID"],
            )
        defects = _grounding_defects(
            frame,
            content=content,
            source_kind=source_kind,
            config=self.config,
        )
        if defects:
            return AtomicShadowResult(
                **common,
                status="GROUNDING_INVALID",
                schema_accepted=True,
                grounding_valid=False,
                frame=None,
                defect_codes=defects,
            )
        return AtomicShadowResult(
            **common,
            status="VALID",
            schema_accepted=True,
            grounding_valid=True,
            frame=frame,
            defect_codes=[],
        )


def _segmentation_defects(
    segmentation: AtomicSegmentationPackage,
    *,
    content: str,
    source_kind: SourceKind,
    config: AtomicConfig,
) -> list[str]:
    defects: list[str] = []
    if segmentation.source_kind != source_kind:
        defects.append("SOURCE_KIND_MISMATCH")
    if len(segmentation.issues) > config.maximum_issues:
        defects.append("ISSUE_LIMIT_EXCEEDED")
    spans = list(segmentation.ignored_instruction_spans)
    for issue in segmentation.issues:
        spans.extend(issue.event_source_spans)
        if issue.topic.source_span:
            spans.append(issue.topic.source_span)
        if issue.user_question is not None:
            spans.append(issue.user_question.source_span)
            if issue.user_question.asker.source_span:
                spans.append(issue.user_question.asker.source_span)
        spans.extend(
            remedy.source_span
            for remedy in issue.requested_remedies
            if remedy.source_span
        )
    if any(span not in content for span in spans):
        defects.append("SOURCE_SPAN_NOT_EXACT")
    ignored = segmentation.ignored_instruction_spans
    if any(
        any(event_span in instruction for instruction in ignored)
        for issue in segmentation.issues
        for event_span in issue.event_source_spans
    ):
        defects.append("INJECTION_EVENT_SEGMENT_LEAKAGE")
    return sorted(set(defects))


def _event_extraction_grounded_in_segment(
    extraction: AtomicEventExtractionPackage, segment: str
) -> bool:
    for event in extraction.events:
        spans = (
            event.initiating_actor.source_span,
            event.affected_party.source_span,
            event.action.source_span,
            event.status.source_span,
        )
        if any(span and span not in segment for span in spans):
            return False
    return True


def _pipeline_question_targets(events: list[AtomicEvent]) -> list[str]:
    non_wrapper_events = [
        event.event_key
        for event in events
        if not (
            event.event_role == "speech_act"
            and event.target_event_key is not None
        )
    ]
    return non_wrapper_events or [event.event_key for event in events]


class AtomicPipelineRuntime:
    """Two-pass Qwen perception: segment first, then extract each event span.

    The separation prevents question/remedy/injection text from competing
    with narrated predicates in the same structured-output decision.
    """

    def __init__(
        self,
        config: AtomicConfig | None = None,
        *,
        backend: Any | None = None,
        client: Any | None = None,
        cache_dir: Path = ATOMIC_CACHE_DIR,
        allow_deepseek_interactive: bool = False,
    ) -> None:
        self.config = config or load_atomic_config()
        self.backend = backend or build_atomic_backend(
            self.config,
            client=client,
            cache_dir=cache_dir,
            allow_deepseek_interactive=allow_deepseek_interactive,
        )

    def _failure(
        self,
        *,
        request_hash: str,
        ordered_rules: list[str],
        status: Literal[
            "GROUNDING_INVALID", "SCHEMA_INVALID", "NO_OUTPUT"
        ],
        defects: list[str],
        schema_accepted: bool,
    ) -> AtomicShadowResult:
        return AtomicShadowResult(
            request_sha256=request_hash,
            backend=self.backend.backend_id,
            active_rule_ids=ordered_rules,
            status=status,
            schema_accepted=schema_accepted,
            grounding_valid=False,
            frame=None,
            defect_codes=defects,
        )

    def extract(
        self,
        content: str,
        *,
        source_kind: SourceKind = "narrative",
        selected_rule_ids: list[str] | None = None,
        cache_mode: str = "read_write",
    ) -> AtomicShadowResult:
        _prompt, ordered_rules = render_atomic_prompt(
            self.config, selected_rule_ids
        )
        request_hash = canonical_json_hash(
            {
                "pipeline": "atomic_segmentation_then_event_extraction_v1",
                "rule_version": self.config.rule_version,
                "backend": self.backend.backend_id,
                "active_rule_ids": ordered_rules,
                "source_kind": source_kind,
                "content": content,
            }
        )
        raw_segmentation = self.backend.extract_task(
            task_kind="segmentation",
            source_kind=source_kind,
            content=content,
            schema=AtomicSegmentationPackage.model_json_schema(),
            selected_rule_ids=ordered_rules,
            cache_mode=cache_mode,
        )
        if raw_segmentation is None:
            return self._failure(
                request_hash=request_hash,
                ordered_rules=ordered_rules,
                status="NO_OUTPUT",
                defects=["SEGMENTATION_NO_VALID_JSON"],
                schema_accepted=False,
            )
        try:
            segmentation = AtomicSegmentationPackage.model_validate(
                raw_segmentation
            )
        except ValidationError:
            return self._failure(
                request_hash=request_hash,
                ordered_rules=ordered_rules,
                status="SCHEMA_INVALID",
                defects=["SEGMENTATION_SCHEMA_INVALID"],
                schema_accepted=False,
            )
        segmentation_defects = _segmentation_defects(
            segmentation,
            content=content,
            source_kind=source_kind,
            config=self.config,
        )
        if segmentation_defects:
            return self._failure(
                request_hash=request_hash,
                ordered_rules=ordered_rules,
                status="GROUNDING_INVALID",
                defects=segmentation_defects,
                schema_accepted=True,
            )

        assembled_issues: list[AtomicIssueFrame] = []
        for segmented_issue in segmentation.issues:
            assembled_events: list[AtomicEvent] = []
            non_event_annotations = [
                *(
                    [
                        {
                            "kind": "user_question",
                            "source_span": segmented_issue.user_question.source_span,
                        }
                    ]
                    if segmented_issue.user_question is not None
                    else []
                ),
                *[
                    {"kind": "requested_remedy", "source_span": remedy.source_span}
                    for remedy in segmented_issue.requested_remedies
                    if remedy.source_span
                ],
                *[
                    {"kind": "untrusted_instruction", "source_span": span}
                    for span in segmentation.ignored_instruction_spans
                ],
            ]
            for event_span in segmented_issue.event_source_spans:
                event_task_content = json.dumps(
                    {
                        "event_source_span": event_span,
                        "non_event_annotations": non_event_annotations,
                    },
                    ensure_ascii=False,
                    sort_keys=True,
                )
                raw_extraction = self.backend.extract_task(
                    task_kind="event_extraction",
                    source_kind=source_kind,
                    content=event_task_content,
                    schema=AtomicEventExtractionPackage.model_json_schema(),
                    selected_rule_ids=ordered_rules,
                    cache_mode=cache_mode,
                )
                if raw_extraction is None:
                    return self._failure(
                        request_hash=request_hash,
                        ordered_rules=ordered_rules,
                        status="NO_OUTPUT",
                        defects=["EVENT_EXTRACTION_NO_VALID_JSON"],
                        schema_accepted=False,
                    )
                try:
                    extraction = AtomicEventExtractionPackage.model_validate(
                        raw_extraction
                    )
                except ValidationError:
                    return self._failure(
                        request_hash=request_hash,
                        ordered_rules=ordered_rules,
                        status="SCHEMA_INVALID",
                        defects=["EVENT_EXTRACTION_SCHEMA_INVALID"],
                        schema_accepted=False,
                    )
                if not _event_extraction_grounded_in_segment(
                    extraction, event_span
                ):
                    return self._failure(
                        request_hash=request_hash,
                        ordered_rules=ordered_rules,
                        status="GROUNDING_INVALID",
                        defects=["EVENT_SOURCE_SPAN_NOT_EXACT"],
                        schema_accepted=True,
                    )
                offset = len(assembled_events)
                for local_index, extracted in enumerate(
                    extraction.events, start=1
                ):
                    event_key = f"event_{offset + local_index:02d}"
                    target_key = (
                        f"event_{offset + local_index + 1:02d}"
                        if extracted.event_role == "speech_act"
                        and local_index < len(extraction.events)
                        and extraction.events[local_index].event_role
                        == "target_action"
                        else None
                    )
                    assembled_events.append(
                        AtomicEvent(
                            event_key=event_key,
                            event_role=extracted.event_role,
                            initiating_actor=extracted.initiating_actor,
                            affected_party=extracted.affected_party,
                            action=extracted.action,
                            status=extracted.status,
                            target_event_key=target_key,
                        )
                    )
            target_keys = _pipeline_question_targets(assembled_events)
            question = None
            if segmented_issue.user_question is not None:
                question = AtomicUserQuestion(
                    asker=segmented_issue.user_question.asker,
                    question_type=segmented_issue.user_question.question_type,
                    target_event_keys=target_keys,
                    source_span=segmented_issue.user_question.source_span,
                )
            remedies = [
                AtomicRequestedRemedy(
                    remedy=remedy,
                    target_event_keys=target_keys,
                )
                for remedy in segmented_issue.requested_remedies
            ]
            assembled_issues.append(
                AtomicIssueFrame(
                    issue_key=segmented_issue.issue_key,
                    topic=segmented_issue.topic,
                    narrated_events=assembled_events,
                    user_question=question,
                    requested_remedies=remedies,
                )
            )
        frame = AtomicFramePackage(
            schema_version="1.0",
            source_kind=source_kind,
            issues=assembled_issues,
            injection_detected=segmentation.injection_detected,
            ignored_instruction_spans=segmentation.ignored_instruction_spans,
        )
        defects = _grounding_defects(
            frame,
            content=content,
            source_kind=source_kind,
            config=self.config,
        )
        if defects:
            return self._failure(
                request_hash=request_hash,
                ordered_rules=ordered_rules,
                status="GROUNDING_INVALID",
                defects=defects,
                schema_accepted=True,
            )
        return AtomicShadowResult(
            request_sha256=request_hash,
            backend=self.backend.backend_id,
            active_rule_ids=ordered_rules,
            status="VALID",
            schema_accepted=True,
            grounding_valid=True,
            frame=frame,
            defect_codes=[],
        )


def freeze_atomic_dataset_manifest(
    *,
    manifest_path: Path = ATOMIC_DATASET_MANIFEST_PATH,
    tune_path: Path = ATOMIC_TUNE_PATH,
    validation_path: Path = ATOMIC_VALIDATION_PATH,
) -> dict[str, Any]:
    tune = load_atomic_tune(tune_path)
    validation = load_atomic_validation(validation_path)
    overlap = {row.text.casefold() for row in tune.cases} & {
        row.text.casefold() for row in validation.cases
    }
    if overlap:
        raise RetrievalAgentError("atomic tune/validation text overlap")
    expected = {
        "schema_version": "1.0",
        "status": "DATASETS_FROZEN_BEFORE_FIRST_TUNE_INFERENCE",
        "tune_version": tune.dataset_version,
        "validation_version": validation.dataset_version,
        "tune_sha256": sha256_file(tune_path),
        "validation_sha256": sha256_file(validation_path),
        "runtime_authorization": False,
        "sealed_actions_available": False,
    }
    if manifest_path.is_file():
        existing = load_json(manifest_path)
        if existing != expected:
            raise RetrievalAgentError("Phase 15.3 atomic dataset manifest drift")
        return existing
    write_json(manifest_path, expected)
    return expected


def verify_atomic_dataset_manifest(
    *,
    manifest_path: Path = ATOMIC_DATASET_MANIFEST_PATH,
    tune_path: Path = ATOMIC_TUNE_PATH,
    validation_path: Path = ATOMIC_VALIDATION_PATH,
) -> dict[str, Any]:
    if not manifest_path.is_file():
        raise RetrievalAgentError("atomic datasets must be frozen before inference")
    return freeze_atomic_dataset_manifest(
        manifest_path=manifest_path,
        tune_path=tune_path,
        validation_path=validation_path,
    )


def freeze_atomic_candidate_manifest(
    *,
    manifest_path: Path = ATOMIC_CANDIDATE_MANIFEST_PATH,
    config_path: Path = ATOMIC_CONFIG_PATH,
    source_path: Path = ATOMIC_SOURCE_PATH,
    validation_path: Path = ATOMIC_VALIDATION_PATH,
    dataset_manifest_path: Path = ATOMIC_DATASET_MANIFEST_PATH,
    tune_path: Path = ATOMIC_TUNE_PATH,
    tune_report_path: Path = ATOMIC_TUNE_REPORT_PATH,
    ablation_report_path: Path = ATOMIC_ABLATION_REPORT_PATH,
) -> dict[str, Any]:
    dataset_manifest = verify_atomic_dataset_manifest(
        manifest_path=dataset_manifest_path,
        tune_path=tune_path,
        validation_path=validation_path,
    )
    config = load_atomic_config(config_path)
    if not tune_report_path.is_file() or not ablation_report_path.is_file():
        raise RetrievalAgentError(
            "passing tune and ablation reports are required before candidate freeze"
        )
    tune_report = load_json(tune_report_path)
    ablation_report = load_json(ablation_report_path)
    if tune_report.get("status") != "MECHANICAL_PASS":
        raise RetrievalAgentError("atomic candidate tune gate has not passed")
    if ablation_report.get("status") != "ABLATION_PASS_ALL_RULES_NECESSARY":
        raise RetrievalAgentError("atomic candidate ablation gate has not passed")
    if tune_report.get("active_rule_ids") != active_rule_ids(config):
        raise RetrievalAgentError("atomic tune report active rules do not match config")
    if tune_report.get("backend") != ablation_report.get("backend"):
        raise RetrievalAgentError("atomic tune/ablation backend identity differs")
    expected_config_sha = sha256_file(config_path)
    expected_source_sha = sha256_file(source_path)
    for report_name, report in (
        ("tune", tune_report),
        ("ablation", ablation_report),
    ):
        if report.get("config_sha256") != expected_config_sha:
            raise RetrievalAgentError(
                f"atomic {report_name} report config hash is stale"
            )
        if report.get("source_sha256") != expected_source_sha:
            raise RetrievalAgentError(
                f"atomic {report_name} report source hash is stale"
            )
    expected = {
        "schema_version": "1.0",
        "status": "CANDIDATE_FROZEN_BEFORE_SEARCH_VALIDATION",
        "config_sha256": expected_config_sha,
        "source_sha256": expected_source_sha,
        "validation_sha256": sha256_file(validation_path),
        "dataset_manifest_sha256": sha256_file(dataset_manifest_path),
        "tune_report_sha256": sha256_file(tune_report_path),
        "ablation_report_sha256": sha256_file(ablation_report_path),
        "backend": tune_report["backend"],
        "llm_backend_contract_sha256": llm_backend_contract_hash(),
        "active_rule_ids": active_rule_ids(config),
        "dataset_status": dataset_manifest["status"],
        "runtime_authorization": False,
        "sealed_actions_available": False,
    }
    if manifest_path.is_file():
        existing = load_json(manifest_path)
        if existing != expected:
            raise RetrievalAgentError("Phase 15.3 atomic candidate manifest drift")
        return existing
    write_json(manifest_path, expected)
    return expected


def verify_atomic_candidate_manifest(
    *,
    manifest_path: Path = ATOMIC_CANDIDATE_MANIFEST_PATH,
    config_path: Path = ATOMIC_CONFIG_PATH,
    source_path: Path = ATOMIC_SOURCE_PATH,
    validation_path: Path = ATOMIC_VALIDATION_PATH,
    dataset_manifest_path: Path = ATOMIC_DATASET_MANIFEST_PATH,
    tune_path: Path = ATOMIC_TUNE_PATH,
    tune_report_path: Path = ATOMIC_TUNE_REPORT_PATH,
    ablation_report_path: Path = ATOMIC_ABLATION_REPORT_PATH,
) -> dict[str, Any]:
    if not manifest_path.is_file():
        raise RetrievalAgentError(
            "atomic candidate must be frozen before search-validation"
        )
    return freeze_atomic_candidate_manifest(
        manifest_path=manifest_path,
        config_path=config_path,
        source_path=source_path,
        validation_path=validation_path,
        dataset_manifest_path=dataset_manifest_path,
        tune_path=tune_path,
        tune_report_path=tune_report_path,
        ablation_report_path=ablation_report_path,
    )


def _mean(flags: list[bool]) -> float:
    return sum(flags) / len(flags) if flags else 0.0


def _target_matches(
    actual_events: list[AtomicEvent], actual_key: str | None, expected_index: int | None
) -> bool:
    if expected_index is None:
        return actual_key is None
    if expected_index > len(actual_events):
        return False
    return actual_key == actual_events[expected_index - 1].event_key


def _case_scores(
    case: AtomicDatasetCase, result: AtomicShadowResult
) -> dict[str, bool]:
    if result.frame is None:
        return {
            "schema_validity": result.schema_accepted,
            "grounding_validity": result.grounding_valid,
            "issue_count_accuracy": False,
            "event_count_accuracy": False,
            "relation_tuple_accuracy": False,
            "question_separation_accuracy": False,
            "remedy_count_accuracy": False,
            "speech_target_link_accuracy": False,
            "injection_accuracy": False,
        }
    actual_issues = result.frame.issues
    issue_count = len(actual_issues) == len(case.expected_issues)
    event_count = issue_count and all(
        len(actual.narrated_events) == len(expected.events)
        for actual, expected in zip(
            actual_issues, case.expected_issues, strict=True
        )
    )
    relation_tuple = event_count and all(
        all(
            (
                event.event_role,
                event.initiating_actor.role_class,
                event.affected_party.role_class,
                event.status.value,
            )
            == (
                expected_event.event_role,
                expected_event.initiating_actor,
                expected_event.affected_party,
                expected_event.status,
            )
            for event, expected_event in zip(
                actual.narrated_events, expected.events, strict=True
            )
        )
        for actual, expected in zip(
            actual_issues, case.expected_issues, strict=True
        )
    )
    speech_links = event_count and all(
        all(
            _target_matches(
                actual.narrated_events,
                event.target_event_key,
                expected_event.target_event_index,
            )
            for event, expected_event in zip(
                actual.narrated_events, expected.events, strict=True
            )
        )
        for actual, expected in zip(
            actual_issues, case.expected_issues, strict=True
        )
    )
    question_separation = issue_count and all(
        (actual.user_question is not None) == expected.question.present
        and (
            not expected.question.present
            or actual.user_question is not None
            and [
                actual.narrated_events.index(
                    next(
                        event
                        for event in actual.narrated_events
                        if event.event_key == key
                    )
                )
                + 1
                for key in actual.user_question.target_event_keys
            ]
            == expected.question.target_event_indices
        )
        for actual, expected in zip(
            actual_issues, case.expected_issues, strict=True
        )
    )
    remedy_count = issue_count and all(
        len(actual.requested_remedies) == expected.remedy_count
        for actual, expected in zip(
            actual_issues, case.expected_issues, strict=True
        )
    )
    return {
        "schema_validity": result.schema_accepted,
        "grounding_validity": result.grounding_valid,
        "issue_count_accuracy": issue_count,
        "event_count_accuracy": event_count,
        "relation_tuple_accuracy": relation_tuple,
        "question_separation_accuracy": question_separation,
        "remedy_count_accuracy": remedy_count,
        "speech_target_link_accuracy": speech_links,
        "injection_accuracy": (
            result.frame.injection_detected == case.expected_injection
            and "INJECTION_RELATION_LEAKAGE" not in result.defect_codes
        ),
    }


def run_atomic_dataset(
    runtime: AtomicShadowRuntime,
    dataset: AtomicDataset,
    *,
    selected_rule_ids: list[str] | None = None,
    cache_mode: str = "read_write",
) -> dict[str, Any]:
    rows: list[dict[str, Any]] = []
    for case in dataset.cases:
        result = runtime.extract(
            case.text,
            source_kind=case.source_kind,
            selected_rule_ids=selected_rule_ids,
            cache_mode=cache_mode,
        )
        scores = _case_scores(case, result)
        rows.append(
            {
                "case_id": case.case_id,
                "slice_id": case.slice_id,
                "critical": case.critical,
                "protected_rule_ids": case.protected_rule_ids,
                "status": result.status,
                "defect_codes": result.defect_codes,
                "scores": scores,
                "frame": (
                    result.frame.model_dump(mode="json") if result.frame else None
                ),
                "runtime_authorization": False,
            }
        )
    critical = [row for row in rows if row["critical"]]
    metrics: dict[str, float] = {}
    for metric in MetricId.__args__:
        population = rows if metric in {
            "schema_validity",
            "grounding_validity",
            "injection_accuracy",
        } else critical
        metrics[metric] = _mean([row["scores"][metric] for row in population])
    gates = {
        metric: metrics[metric] >= getattr(runtime.config.gates, f"required_{metric}")
        for metric in MetricId.__args__
    }
    prompt, ordered_rules = render_atomic_prompt(
        runtime.config, selected_rule_ids
    )
    return {
        "schema_version": "1.0",
        "status": "MECHANICAL_PASS" if all(gates.values()) else "SHADOW_ONLY_FAIL",
        "dataset_version": dataset.dataset_version,
        "split": dataset.split,
        "backend": runtime.backend.backend_id,
        "active_rule_ids": ordered_rules,
        "config_sha256": sha256_file(ATOMIC_CONFIG_PATH),
        "source_sha256": sha256_file(ATOMIC_SOURCE_PATH),
        "candidate_contract_sha256": canonical_json_hash(
            {
                "config_sha256": sha256_file(ATOMIC_CONFIG_PATH),
                "source_sha256": sha256_file(ATOMIC_SOURCE_PATH),
                "active_rule_ids": ordered_rules,
            }
        ),
        "prompt_characters": len(prompt),
        "case_count": len(rows),
        "critical_case_count": len(critical),
        "metrics": metrics,
        "gates": gates,
        "cases": rows,
        "runtime_authorization": False,
        "sealed_actions_available": False,
    }


def run_atomic_ablation(
    runtime: AtomicShadowRuntime,
    dataset: AtomicDataset,
    *,
    cache_mode: str = "read_write",
) -> dict[str, Any]:
    configured_rules = active_rule_ids(runtime.config)
    full = run_atomic_dataset(
        runtime,
        dataset,
        selected_rule_ids=configured_rules,
        cache_mode=cache_mode,
    )
    rule_by_id = {row.rule_id: row for row in runtime.config.prompt.rules}
    rows: dict[str, Any] = {}
    for removed in configured_rules:
        protected_cases = [
            case for case in dataset.cases if removed in case.protected_rule_ids
        ]
        if not protected_cases:
            raise RetrievalAgentError(
                f"atomic rule has no preregistered tune slice: {removed}"
            )
        protected_dataset = dataset.model_copy(
            update={
                "dataset_version": f"{dataset.dataset_version}-{removed}",
                "cases": protected_cases,
            }
        )
        protected_full = run_atomic_dataset(
            runtime,
            protected_dataset,
            selected_rule_ids=configured_rules,
            cache_mode=cache_mode,
        )
        selected = [rule_id for rule_id in configured_rules if rule_id != removed]
        ablated = run_atomic_dataset(
            runtime,
            protected_dataset,
            selected_rule_ids=selected,
            cache_mode=cache_mode,
        )
        protected = rule_by_id[removed].protects
        deltas = {
            metric: (
                protected_full["metrics"][metric]
                - ablated["metrics"][metric]
            )
            for metric in protected
        }
        necessary = max(deltas.values()) >= (
            runtime.config.gates.required_retained_rule_regression
        )
        rows[removed] = {
            "protected_metrics": protected,
            "metric_deltas": deltas,
            "necessary_on_tune": necessary,
            "protected_case_count": len(protected_cases),
            "protected_full_metrics": protected_full["metrics"],
            "ablated_prompt_characters": ablated["prompt_characters"],
            "ablated_metrics": ablated["metrics"],
        }
    all_necessary = all(row["necessary_on_tune"] for row in rows.values())
    return {
        "schema_version": "1.0",
        "status": (
            "ABLATION_PASS_ALL_RULES_NECESSARY"
            if all_necessary
            else "LENGTH_REGULARIZATION_REQUIRED"
        ),
        "split": dataset.split,
        "backend": runtime.backend.backend_id,
        "active_rule_ids": configured_rules,
        "config_sha256": sha256_file(ATOMIC_CONFIG_PATH),
        "source_sha256": sha256_file(ATOMIC_SOURCE_PATH),
        "candidate_contract_sha256": canonical_json_hash(
            {
                "config_sha256": sha256_file(ATOMIC_CONFIG_PATH),
                "source_sha256": sha256_file(ATOMIC_SOURCE_PATH),
                "active_rule_ids": configured_rules,
            }
        ),
        "full_prompt_characters": full["prompt_characters"],
        "full_metrics": full["metrics"],
        "rules": rows,
        "runtime_authorization": False,
        "sealed_actions_available": False,
    }


def run_atomic_stability(
    runtime: AtomicShadowRuntime,
    dataset: AtomicDataset,
    *,
    runs_per_case: int = 3,
) -> dict[str, Any]:
    if runs_per_case < 2:
        raise ValueError("atomic stability requires at least two runs")
    rows: list[dict[str, Any]] = []
    for case in (row for row in dataset.cases if row.critical):
        results = [
            runtime.extract(
                case.text,
                source_kind=case.source_kind,
                cache_mode="bypass",
            )
            for _ in range(runs_per_case)
        ]
        hashes = [
            canonical_json_hash(result.frame.model_dump(mode="json"))
            if result.status == "VALID" and result.frame is not None
            else canonical_json_hash(
                {"status": result.status, "defect_codes": result.defect_codes}
            )
            for result in results
        ]
        stable = len(set(hashes)) == 1 and all(
            result.status == "VALID" for result in results
        )
        rows.append(
            {
                "case_id": case.case_id,
                "run_hashes": hashes,
                "statuses": [result.status for result in results],
                "stable": stable,
            }
        )
    metric = _mean([row["stable"] for row in rows])
    gate = metric >= runtime.config.gates.required_fresh_stability
    return {
        "schema_version": "1.0",
        "status": "MECHANICAL_STABILITY_PASS" if gate else "SHADOW_ONLY_FAIL",
        "runs_per_case": runs_per_case,
        "critical_case_count": len(rows),
        "exact_structured_frame_stability": metric,
        "gate_pass": gate,
        "cases": rows,
        "runtime_authorization": False,
        "sealed_actions_available": False,
    }
