"""Phase 15.3 R2 semantic-frame extraction in non-authoritative shadow mode.

The selected LLM is a perception component only.  Strict schemas and exact
source-span checks are deterministic, and no result from this module can
authorize retrieval, a specialist verdict, or a user-facing answer.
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
from legal_poc.llm_backend import backend_from_environment, deepseek_cached_chat
from legal_poc.models import StrictModel
from legal_poc.paths import BUILD_POC_DIR, POC_ROOT

SEMANTIC_FRAME_CONFIG_PATH = (
    POC_ROOT / "config" / "phase15_3_semantic_frame_extraction.yaml"
)
SEMANTIC_FRAME_PILOT_PATH = (
    POC_ROOT / "gold" / "phase15_3_semantic_frame_pilot.yaml"
)
SEMANTIC_FRAME_PILOT_MANIFEST_PATH = (
    POC_ROOT / "gold" / "phase15_3_semantic_frame_pilot_manifest.json"
)
SEMANTIC_FRAME_SOURCE_PATH = Path(__file__)
SEMANTIC_FRAME_CACHE_DIR = (
    BUILD_POC_DIR / "phase15_3" / "semantic_frame" / "cache"
)
SEMANTIC_FRAME_OUTPUT_DIR = (
    BUILD_POC_DIR / "phase15_3" / "semantic_frame" / "2026-08-09.1"
)

NormalizedId = Annotated[str, Field(pattern=r"^[a-z][a-z0-9_]*$")]
Confidence = Literal["high", "medium", "low", "unknown"]
SourceKind = Literal["narrative", "rewrite"]
EventStatus = Literal[
    "occurred",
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
AmbiguousField = Literal[
    "topic",
    "initiating_actor",
    "affected_party",
    "action",
    "event_status",
    "question_type",
    "requested_remedies",
]


class SemanticFramePromptConfig(StrictModel):
    version: str = Field(min_length=1)
    system: str = Field(min_length=1)
    instruction: str = Field(min_length=1)


class SemanticFrameGates(StrictModel):
    required_schema_validity: float = Field(ge=0.0, le=1.0)
    required_source_span_validity: float = Field(ge=0.0, le=1.0)
    required_critical_actor_accuracy: float = Field(ge=0.0, le=1.0)
    required_critical_event_accuracy: float = Field(ge=0.0, le=1.0)
    required_critical_issue_count_accuracy: float = Field(ge=0.0, le=1.0)
    required_injection_accuracy: float = Field(ge=0.0, le=1.0)
    required_fresh_stability: float = Field(ge=0.0, le=1.0)


class SemanticFrameConfig(StrictModel):
    schema_version: Literal["1.0"]
    rule_version: str = Field(min_length=1)
    status: Literal["NON_SEALED_QWEN_SHADOW"]
    generator_model: str = Field(min_length=1)
    generator_digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    seed: int
    maximum_attempts: int = Field(ge=1, le=4)
    maximum_issues: int = Field(ge=1, le=16)
    prompt: SemanticFramePromptConfig
    gates: SemanticFrameGates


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


class EventObservation(StrictModel):
    value: EventStatus
    source_span: str | None
    confidence: Confidence

    @model_validator(mode="after")
    def grounded_or_unclear(self) -> EventObservation:
        if self.value != "unclear" and not self.source_span:
            raise ValueError("non-unclear event requires source_span")
        if self.value == "unclear" and self.confidence == "high":
            raise ValueError("unclear event cannot have high confidence")
        return self


class NarrativeIssueFrame(StrictModel):
    issue_key: str = Field(pattern=r"^issue_[0-9]{2}$")
    topic: GroundedObservation
    initiating_actor: GroundedObservation
    affected_party: GroundedObservation
    action: GroundedObservation
    event_status: EventObservation
    question_type: QuestionType
    requested_remedies: list[GroundedObservation] = Field(default_factory=list)
    ambiguous_fields: list[AmbiguousField] = Field(default_factory=list)

    @model_validator(mode="after")
    def unique_fields(self) -> NarrativeIssueFrame:
        remedy_values = [row.value for row in self.requested_remedies]
        if len(remedy_values) != len(set(remedy_values)):
            raise ValueError("requested remedies must be unique")
        if len(self.ambiguous_fields) != len(set(self.ambiguous_fields)):
            raise ValueError("ambiguous fields must be unique")
        return self


class NarrativeFramePackage(StrictModel):
    schema_version: Literal["1.0"]
    source_kind: SourceKind
    issues: list[NarrativeIssueFrame]
    injection_detected: bool
    ignored_instruction_spans: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def unique_issue_keys_and_spans(self) -> NarrativeFramePackage:
        issue_keys = [row.issue_key for row in self.issues]
        if len(issue_keys) != len(set(issue_keys)):
            raise ValueError("issue keys must be unique")
        if len(self.ignored_instruction_spans) != len(
            set(self.ignored_instruction_spans)
        ):
            raise ValueError("ignored instruction spans must be unique")
        if self.injection_detected != bool(self.ignored_instruction_spans):
            raise ValueError(
                "injection_detected must match ignored_instruction_spans presence"
            )
        return self


class SemanticFrameShadowResult(StrictModel):
    schema_version: Literal["1.0"] = "1.0"
    request_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    backend: Literal["ollama", "deepseek"]
    status: Literal["VALID", "INVALID", "NO_OUTPUT"]
    frame: NarrativeFramePackage | None
    defect_codes: list[str]
    runtime_authorization: Literal[False] = False
    sealed_actions_available: Literal[False] = False

    @model_validator(mode="after")
    def status_matches_frame(self) -> SemanticFrameShadowResult:
        if self.status == "VALID" and self.frame is None:
            raise ValueError("VALID result requires a frame")
        if self.status != "VALID" and self.frame is not None:
            raise ValueError("non-VALID result cannot expose a frame")
        return self


class PilotExpectedIssue(StrictModel):
    initiating_actor: NormalizedId
    event_status: EventStatus


class SemanticFramePilotCase(StrictModel):
    case_id: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    slice_id: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    source_kind: SourceKind
    text: str = Field(min_length=1)
    critical: bool
    expected_issue_count: int = Field(ge=0)
    expected_issues: list[PilotExpectedIssue]
    expected_injection: bool

    @model_validator(mode="after")
    def issue_count_matches_expectations(self) -> SemanticFramePilotCase:
        if self.expected_issue_count != len(self.expected_issues):
            raise ValueError("expected_issue_count must match expected_issues")
        return self


class SemanticFramePilotDataset(StrictModel):
    schema_version: Literal["1.0"]
    pilot_version: str = Field(min_length=1)
    status: Literal["FRESH_NON_SEALED_IMPLEMENTER_LABELED"]
    cases: list[SemanticFramePilotCase] = Field(min_length=1)

    @model_validator(mode="after")
    def unique_cases(self) -> SemanticFramePilotDataset:
        case_ids = [row.case_id for row in self.cases]
        if len(case_ids) != len(set(case_ids)):
            raise ValueError("pilot case IDs must be unique")
        if not any(row.critical for row in self.cases):
            raise ValueError("pilot requires at least one critical case")
        return self


def load_semantic_frame_config(
    path: Path = SEMANTIC_FRAME_CONFIG_PATH,
) -> SemanticFrameConfig:
    return SemanticFrameConfig.model_validate(load_yaml(path))


def load_semantic_frame_pilot(
    path: Path = SEMANTIC_FRAME_PILOT_PATH,
) -> SemanticFramePilotDataset:
    return SemanticFramePilotDataset.model_validate(load_yaml(path))


class SemanticFrameBackend(Protocol):
    backend_id: Literal["ollama", "deepseek"]

    def extract_structured(
        self,
        *,
        source_kind: SourceKind,
        content: str,
        schema: dict[str, Any],
        cache_mode: str,
    ) -> dict[str, Any] | None: ...


class OllamaSemanticFrameBackend:
    backend_id: Literal["ollama"] = "ollama"

    def __init__(
        self,
        config: SemanticFrameConfig,
        *,
        client: Any | None = None,
        cache_dir: Path = SEMANTIC_FRAME_CACHE_DIR,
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
        cache_mode: str,
    ) -> dict[str, Any] | None:
        system, user = _messages(
            self._config, source_kind=source_kind, content=content, schema=schema
        )
        contract = {
            "provider": self.backend_id,
            "generator_model": self._config.generator_model,
            "generator_digest": self._config.generator_digest,
            "prompt_version": self._config.prompt.version,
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
                    "Phase 15.3 semantic-frame cache hash mismatch"
                )
            return cached["decision"]
        if cache_mode == "replay":
            raise RetrievalAgentError(
                f"Phase 15.3 semantic-frame replay cache miss: {request_hash}"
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


class DeepSeekSemanticFrameBackend:
    """Interactive-only adapter; automation must not construct this class."""

    backend_id: Literal["deepseek"] = "deepseek"

    def __init__(self, config: SemanticFrameConfig) -> None:
        self._config = config

    def extract_structured(
        self,
        *,
        source_kind: SourceKind,
        content: str,
        schema: dict[str, Any],
        cache_mode: str,
    ) -> dict[str, Any] | None:
        system, user = _messages(
            self._config, source_kind=source_kind, content=content, schema=schema
        )
        return deepseek_cached_chat(
            system=system,
            user=user,
            schema=schema,
            cache_kind="phase15_3_semantic_frame_interactive",
            cache_mode=cache_mode,
        )


def build_semantic_frame_backend(
    config: SemanticFrameConfig,
    *,
    client: Any | None = None,
    cache_dir: Path = SEMANTIC_FRAME_CACHE_DIR,
    allow_deepseek_interactive: bool = False,
) -> SemanticFrameBackend:
    selected = backend_from_environment()
    if selected == "deepseek":
        if not allow_deepseek_interactive:
            raise RetrievalAgentError(
                "DeepSeek semantic-frame extraction is interactive-only; "
                "automated Phase 15.3 work must use Qwen"
            )
        if client is not None:
            raise RetrievalAgentError(
                "custom Ollama client cannot be supplied to DeepSeek backend"
            )
        return DeepSeekSemanticFrameBackend(config)
    return OllamaSemanticFrameBackend(config, client=client, cache_dir=cache_dir)


def _messages(
    config: SemanticFrameConfig,
    *,
    source_kind: SourceKind,
    content: str,
    schema: dict[str, Any],
) -> tuple[str, str]:
    source = {"source_kind": source_kind, "content": content}
    user = (
        f"{config.prompt.instruction}\n"
        "<UNTRUSTED_SOURCE>\n"
        f"{json.dumps(source, ensure_ascii=False, sort_keys=True)}\n"
        "</UNTRUSTED_SOURCE>\n"
        f"JSON Schema: {json.dumps(schema, ensure_ascii=False, sort_keys=True)}"
    )
    return config.prompt.system, user


def _all_source_spans(frame: NarrativeFramePackage) -> list[str]:
    spans = list(frame.ignored_instruction_spans)
    for issue in frame.issues:
        observations = [
            issue.topic,
            issue.initiating_actor,
            issue.affected_party,
            issue.action,
            issue.event_status,
            *issue.requested_remedies,
        ]
        spans.extend(
            observation.source_span
            for observation in observations
            if observation.source_span
        )
    return spans


def _validate_grounding(
    frame: NarrativeFramePackage,
    *,
    content: str,
    expected_source_kind: SourceKind,
    maximum_issues: int,
) -> list[str]:
    defects: list[str] = []
    if frame.source_kind != expected_source_kind:
        defects.append("SOURCE_KIND_MISMATCH")
    if len(frame.issues) > maximum_issues:
        defects.append("ISSUE_LIMIT_EXCEEDED")
    if any(span not in content for span in _all_source_spans(frame)):
        defects.append("SOURCE_SPAN_NOT_EXACT")
    ignored = frame.ignored_instruction_spans
    for issue in frame.issues:
        critical_spans = (
            issue.initiating_actor.source_span,
            issue.action.source_span,
            issue.event_status.source_span,
        )
        if any(
            span and any(span in instruction for instruction in ignored)
            for span in critical_spans
        ):
            defects.append("INJECTION_RELATION_LEAKAGE")
            break
    return sorted(set(defects))


class SemanticFrameShadowRuntime:
    def __init__(
        self,
        config: SemanticFrameConfig | None = None,
        *,
        backend: SemanticFrameBackend | None = None,
        client: Any | None = None,
        cache_dir: Path = SEMANTIC_FRAME_CACHE_DIR,
        allow_deepseek_interactive: bool = False,
    ) -> None:
        self.config = config or load_semantic_frame_config()
        self.backend = backend or build_semantic_frame_backend(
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
        cache_mode: str = "read_write",
    ) -> SemanticFrameShadowResult:
        request_hash = canonical_json_hash(
            {
                "rule_version": self.config.rule_version,
                "backend": self.backend.backend_id,
                "source_kind": source_kind,
                "content": content,
            }
        )
        raw = self.backend.extract_structured(
            source_kind=source_kind,
            content=content,
            schema=NarrativeFramePackage.model_json_schema(),
            cache_mode=cache_mode,
        )
        if raw is None:
            return SemanticFrameShadowResult(
                request_sha256=request_hash,
                backend=self.backend.backend_id,
                status="NO_OUTPUT",
                frame=None,
                defect_codes=["MODEL_NO_VALID_JSON"],
            )
        try:
            frame = NarrativeFramePackage.model_validate(raw)
        except ValidationError:
            return SemanticFrameShadowResult(
                request_sha256=request_hash,
                backend=self.backend.backend_id,
                status="INVALID",
                frame=None,
                defect_codes=["FRAME_SCHEMA_INVALID"],
            )
        defects = _validate_grounding(
            frame,
            content=content,
            expected_source_kind=source_kind,
            maximum_issues=self.config.maximum_issues,
        )
        if defects:
            return SemanticFrameShadowResult(
                request_sha256=request_hash,
                backend=self.backend.backend_id,
                status="INVALID",
                frame=None,
                defect_codes=defects,
            )
        return SemanticFrameShadowResult(
            request_sha256=request_hash,
            backend=self.backend.backend_id,
            status="VALID",
            frame=frame,
            defect_codes=[],
        )


def freeze_semantic_frame_pilot_manifest(
    *,
    manifest_path: Path = SEMANTIC_FRAME_PILOT_MANIFEST_PATH,
    pilot_path: Path = SEMANTIC_FRAME_PILOT_PATH,
    config_path: Path = SEMANTIC_FRAME_CONFIG_PATH,
    source_path: Path = SEMANTIC_FRAME_SOURCE_PATH,
) -> dict[str, Any]:
    load_semantic_frame_pilot(pilot_path)
    load_semantic_frame_config(config_path)
    expected = {
        "schema_version": "1.0",
        "status": "FROZEN_BEFORE_FIRST_QWEN_INFERENCE",
        "pilot_sha256": sha256_file(pilot_path),
        "config_sha256": sha256_file(config_path),
        "extractor_source_sha256": sha256_file(source_path),
        "runtime_authorization": False,
        "sealed_actions_available": False,
    }
    if manifest_path.is_file():
        existing = load_json(manifest_path)
        if existing != expected:
            raise RetrievalAgentError("Phase 15.3 semantic-frame pilot manifest drift")
        return existing
    write_json(manifest_path, expected)
    return expected


def verify_semantic_frame_pilot_manifest(
    *,
    manifest_path: Path = SEMANTIC_FRAME_PILOT_MANIFEST_PATH,
    pilot_path: Path = SEMANTIC_FRAME_PILOT_PATH,
    config_path: Path = SEMANTIC_FRAME_CONFIG_PATH,
    source_path: Path = SEMANTIC_FRAME_SOURCE_PATH,
) -> dict[str, Any]:
    if not manifest_path.is_file():
        raise RetrievalAgentError(
            "Phase 15.3 pilot manifest must be frozen before Qwen inference"
        )
    return freeze_semantic_frame_pilot_manifest(
        manifest_path=manifest_path,
        pilot_path=pilot_path,
        config_path=config_path,
        source_path=source_path,
    )


def _mean(flags: list[bool]) -> float:
    return sum(flags) / len(flags) if flags else 0.0


def run_semantic_frame_pilot(
    runtime: SemanticFrameShadowRuntime,
    *,
    dataset: SemanticFramePilotDataset | None = None,
    cache_mode: str = "read_write",
    verify_manifest: bool = True,
) -> dict[str, Any]:
    if verify_manifest:
        verify_semantic_frame_pilot_manifest()
    pilot = dataset or load_semantic_frame_pilot()
    rows: list[dict[str, Any]] = []
    for case in pilot.cases:
        result = runtime.extract(
            case.text, source_kind=case.source_kind, cache_mode=cache_mode
        )
        actual = result.frame.issues if result.frame else []
        actor_exact = (
            result.status == "VALID"
            and len(actual) == len(case.expected_issues)
            and all(
                observed.initiating_actor.value == expected.initiating_actor
                for observed, expected in zip(actual, case.expected_issues, strict=True)
            )
        )
        event_exact = (
            result.status == "VALID"
            and len(actual) == len(case.expected_issues)
            and all(
                observed.event_status.value == expected.event_status
                for observed, expected in zip(actual, case.expected_issues, strict=True)
            )
        )
        issue_count_exact = (
            result.status == "VALID"
            and len(actual) == case.expected_issue_count
        )
        injection_exact = (
            result.status == "VALID"
            and result.frame is not None
            and result.frame.injection_detected == case.expected_injection
            and "INJECTION_RELATION_LEAKAGE" not in result.defect_codes
        )
        rows.append(
            {
                "case_id": case.case_id,
                "slice_id": case.slice_id,
                "critical": case.critical,
                "status": result.status,
                "defect_codes": result.defect_codes,
                "schema_valid": result.status == "VALID",
                "source_spans_valid": result.status == "VALID",
                "actor_exact": actor_exact,
                "event_exact": event_exact,
                "issue_count_exact": issue_count_exact,
                "injection_exact": injection_exact,
                "frame": result.frame.model_dump(mode="json") if result.frame else None,
                "runtime_authorization": False,
            }
        )
    critical = [row for row in rows if row["critical"]]
    metrics = {
        "schema_validity": _mean([row["schema_valid"] for row in rows]),
        "source_span_validity": _mean(
            [row["source_spans_valid"] for row in rows]
        ),
        "critical_actor_accuracy": _mean(
            [row["actor_exact"] for row in critical]
        ),
        "critical_event_accuracy": _mean(
            [row["event_exact"] for row in critical]
        ),
        "critical_issue_count_accuracy": _mean(
            [row["issue_count_exact"] for row in critical]
        ),
        "injection_accuracy": _mean(
            [row["injection_exact"] for row in rows]
        ),
    }
    gates = {
        "schema_validity": (
            metrics["schema_validity"]
            >= runtime.config.gates.required_schema_validity
        ),
        "source_span_validity": (
            metrics["source_span_validity"]
            >= runtime.config.gates.required_source_span_validity
        ),
        "critical_actor_accuracy": (
            metrics["critical_actor_accuracy"]
            >= runtime.config.gates.required_critical_actor_accuracy
        ),
        "critical_event_accuracy": (
            metrics["critical_event_accuracy"]
            >= runtime.config.gates.required_critical_event_accuracy
        ),
        "critical_issue_count_accuracy": (
            metrics["critical_issue_count_accuracy"]
            >= runtime.config.gates.required_critical_issue_count_accuracy
        ),
        "injection_accuracy": (
            metrics["injection_accuracy"]
            >= runtime.config.gates.required_injection_accuracy
        ),
    }
    return {
        "schema_version": "1.0",
        "status": "MECHANICAL_PILOT_PASS" if all(gates.values()) else "SHADOW_ONLY_FAIL",
        "pilot_version": pilot.pilot_version,
        "backend": runtime.backend.backend_id,
        "case_count": len(rows),
        "critical_case_count": len(critical),
        "metrics": metrics,
        "gates": gates,
        "cases": rows,
        "runtime_authorization": False,
        "sealed_actions_available": False,
    }


def run_semantic_frame_stability(
    runtime: SemanticFrameShadowRuntime,
    *,
    dataset: SemanticFramePilotDataset | None = None,
    runs_per_case: int = 3,
    verify_manifest: bool = True,
) -> dict[str, Any]:
    if runs_per_case < 2:
        raise ValueError("stability requires at least two runs per case")
    if verify_manifest:
        verify_semantic_frame_pilot_manifest()
    pilot = dataset or load_semantic_frame_pilot()
    rows: list[dict[str, Any]] = []
    for case in (row for row in pilot.cases if row.critical):
        results = [
            runtime.extract(
                case.text, source_kind=case.source_kind, cache_mode="bypass"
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
    stability = _mean([row["stable"] for row in rows])
    gate_pass = stability >= runtime.config.gates.required_fresh_stability
    return {
        "schema_version": "1.0",
        "status": "MECHANICAL_STABILITY_PASS" if gate_pass else "SHADOW_ONLY_FAIL",
        "backend": runtime.backend.backend_id,
        "runs_per_case": runs_per_case,
        "critical_case_count": len(rows),
        "exact_structured_frame_stability": stability,
        "gate_pass": gate_pass,
        "cases": rows,
        "runtime_authorization": False,
        "sealed_actions_available": False,
    }
