"""Redacted, read-only diagnostics for Phase 15 evidence readiness."""

from __future__ import annotations

import hashlib
import re
from pathlib import Path
from typing import Any, Literal

from pydantic import Field, model_validator

from legal_poc.io_utils import canonical_json_hash, load_yaml, sha256_file
from legal_poc.models import Neo4jArtifactSpec, StrictModel
from legal_poc.paths import POC_ROOT, PROJECT_ROOT
from legal_poc.phase15_runtime import Phase15SpecialistExecution

PHASE15_DIAGNOSTIC_CONTRACT_PATH = (
    POC_ROOT / "config" / "phase15_2a_evidence_diagnostic.yaml"
)

_PROFILES = {"baseline_r2", "round18_experimental"}
_PROHIBITED_CHANGES = {
    "retrieval_candidate_generation",
    "retrieval_ranking_or_weights",
    "query_rewrite_policy",
    "thresholds_or_acceptance_gates",
    "corpus_chunking_or_embeddings",
    "sealed_state",
}
_PROHIBITED_CLAIMS = {
    "RETRIEVAL_PASS",
    "BLIND_VALIDATION_PASS",
    "LEGAL_VALIDATION",
    "PRODUCTION_READY",
}
_SAFE_CODE = re.compile(r"^[A-Z][A-Z0-9_]{1,63}$")

RootStage = Literal[
    "RETRIEVAL_AGENT_ABSTAIN",
    "VERIFIER_PASSTHROUGH_INCONSISTENCY",
    "VERIFIER_REJECTED_PACKET",
    "SPECIALIST_MODEL_OR_SCHEMA_FAILURE",
    "SPECIALIST_RELEVANCE_OR_COVERAGE_LIMIT",
    "ANSWER_PATH_REACHED",
    "NO_RETRIEVAL_ATTEMPT",
    "INCONSISTENT_TRACE",
]


class Phase15DiagnosticContract(StrictModel):
    schema_version: Literal["1.0"]
    contract_id: str = Field(pattern=r"^[0-9a-f]{64}$")
    state: Literal["PREREGISTERED_NON_SEALED_DIAGNOSTIC"]
    claim_scope: Literal["EVIDENCE_READINESS_ROOT_CAUSE_ONLY"]
    question_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    domain: Literal["lao_dong"]
    consultation_date: str
    retrieval_profiles: list[Literal["baseline_r2", "round18_experimental"]]
    planned_runs_per_profile: Literal[1]
    cache_mode: Literal["bypass"]
    persistence: Literal["in_memory_only"]
    max_captured_attempts: Literal[3]
    allowed_live_output: list[str]
    forbidden_live_output: list[str]
    protected_artifacts: dict[str, Neo4jArtifactSpec]
    prohibited_changes: list[str]
    prohibited_claims: list[str]

    @model_validator(mode="after")
    def exact_protocol(self) -> Phase15DiagnosticContract:
        if set(self.retrieval_profiles) != _PROFILES or len(self.retrieval_profiles) != 2:
            raise ValueError("diagnostic profiles must be exact and unique")
        if set(self.prohibited_changes) != _PROHIBITED_CHANGES:
            raise ValueError("diagnostic prohibited changes drifted")
        if set(self.prohibited_claims) != _PROHIBITED_CLAIMS:
            raise ValueError("diagnostic prohibited claims drifted")
        return self


class RetrievalStepDiagnostic(StrictModel):
    attempt: int = Field(ge=1, le=3)
    query_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    retrieval_request_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    decision_action: str | None
    decision_origin: str | None
    decision_reason_code: str | None
    selection_guard_result: str | None
    applied_reason_code: str | None
    retrieval_hit_count: int = Field(ge=0, le=5)
    candidate_count: int = Field(ge=0, le=5)
    expansion_path_count: int = Field(ge=0)
    expansion_edge_count: int = Field(ge=0)
    temporal_ambiguity_count: int = Field(ge=0)
    validation_error_codes: list[str]
    retrieval_ms: float = Field(ge=0)
    expansion_ms: float = Field(ge=0)
    planner_ms: float = Field(ge=0)


class CapturedAttemptDiagnostic(StrictModel):
    capture_index: int = Field(ge=1, le=3)
    retrieval_run_id: str = Field(pattern=r"^[0-9a-f]{64}$")
    retrieval_status: Literal["EVIDENCE_READY", "ABSTAIN"]
    packet_status: Literal["READY", "ABSTAIN"] | None
    retrieval_abstention_reason_codes: list[str]
    packet_abstention_reason_codes: list[str]
    selected_count: int = Field(ge=0, le=3)
    budget_compliant: bool
    retrieval_agent_attempts: list[RetrievalStepDiagnostic] = Field(max_length=3)
    verification_run_id: str = Field(pattern=r"^[0-9a-f]{64}$")
    verification_status: Literal["VERIFIED", "REJECTED", "PASSTHROUGH_ABSTAIN"]
    verification_envelope_defect_codes: list[str]
    verification_item_defect_codes: list[str]


class Round18Diagnostic(StrictModel):
    selection_reason: str = Field(pattern=r"^[a-z][a-z0-9_]{1,63}$")
    authority_evidence_guard: bool
    triple_consensus: bool
    swapped: bool
    top5_set_invariant: bool


class EvidenceReadinessDiagnostic(StrictModel):
    schema_version: Literal["1.0"]
    diagnostic_id: str = Field(pattern=r"^[0-9a-f]{64}$")
    contract_id: str = Field(pattern=r"^[0-9a-f]{64}$")
    profile: Literal["baseline_r2", "round18_experimental"]
    query_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    root_stage: RootStage
    captured_attempts: list[CapturedAttemptDiagnostic] = Field(max_length=3)
    specialist_status: Literal["ANSWERED", "ABSTAIN"]
    specialist_abstention_reason_code: str | None
    specialist_model_calls: int = Field(ge=0)
    specialist_tool_calls: int = Field(ge=0)
    specialist_verdict_count: int = Field(ge=0)
    relevance_stage_reached: bool
    conclude_stage_reached: bool
    round18: Round18Diagnostic | None
    outcome: Literal["DIAGNOSTIC_COMPLETE"]

    @model_validator(mode="after")
    def valid_identity_and_profile(self) -> EvidenceReadinessDiagnostic:
        payload = self.model_dump(mode="json", exclude={"diagnostic_id"})
        if self.diagnostic_id != canonical_json_hash(payload):
            raise ValueError("diagnostic_id does not match redacted payload")
        if self.profile == "baseline_r2" and self.round18 is not None:
            raise ValueError("baseline diagnostic cannot carry a Round-18 trace")
        return self


def _contract_hash(contract: Phase15DiagnosticContract) -> str:
    return canonical_json_hash(contract.model_dump(mode="json", exclude={"contract_id"}))


def _project_path(relative_path: str) -> Path:
    path = (PROJECT_ROOT / relative_path).resolve()
    try:
        path.relative_to(PROJECT_ROOT.resolve())
    except ValueError as error:
        raise ValueError(f"diagnostic artifact escapes project root: {relative_path}") from error
    return path


def load_phase15_diagnostic_contract(
    path: Path = PHASE15_DIAGNOSTIC_CONTRACT_PATH,
) -> Phase15DiagnosticContract:
    return Phase15DiagnosticContract.model_validate(load_yaml(path))


def validate_phase15_diagnostic_contract(
    contract: Phase15DiagnosticContract,
) -> dict[str, str]:
    if contract.contract_id != _contract_hash(contract):
        raise ValueError("Phase 15.2a diagnostic contract hash mismatch")
    hashes: dict[str, str] = {}
    for name, artifact in sorted(contract.protected_artifacts.items()):
        path = _project_path(artifact.path)
        if not path.is_file():
            raise ValueError(f"diagnostic protected artifact missing: {name}")
        actual = sha256_file(path)
        hashes[name] = actual
        if actual != artifact.sha256:
            raise ValueError(f"diagnostic protected artifact drift: {name}")
    return hashes


def _safe_codes(values: list[str]) -> list[str]:
    result: list[str] = []
    for value in values:
        candidate = value.strip()
        if _SAFE_CODE.fullmatch(candidate):
            safe = candidate
        else:
            digest = hashlib.sha256(candidate.encode("utf-8")).hexdigest()[:12].upper()
            safe = f"UNSTRUCTURED_{digest}"
        if safe not in result:
            result.append(safe)
    return result


def _captured_attempt(index: int, row: Any) -> CapturedAttemptDiagnostic:
    retrieval = row.retrieval_output
    verification = row.verification_result
    packet = retrieval.packet
    steps = [
        RetrievalStepDiagnostic(
            attempt=attempt.attempt,
            query_sha256=attempt.query_sha256,
            retrieval_request_sha256=attempt.retrieval_request_sha256,
            decision_action=(attempt.decision.action if attempt.decision else None),
            decision_origin=attempt.decision_origin,
            decision_reason_code=(attempt.decision.reason_code if attempt.decision else None),
            selection_guard_result=(
                attempt.selection_policy.guard_result if attempt.selection_policy else None
            ),
            applied_reason_code=(
                attempt.selection_policy.applied_reason_code
                if attempt.selection_policy
                else None
            ),
            retrieval_hit_count=len(attempt.retrieval_hit_owner_ids),
            candidate_count=len(attempt.candidates),
            expansion_path_count=attempt.expansion_path_count,
            expansion_edge_count=attempt.expansion_edge_count,
            temporal_ambiguity_count=len(attempt.temporal_ambiguities),
            validation_error_codes=_safe_codes(attempt.validation_errors),
            retrieval_ms=attempt.retrieval_ms,
            expansion_ms=attempt.expansion_ms,
            planner_ms=attempt.planner_ms,
        )
        for attempt in retrieval.attempts
    ]
    item_defects = _safe_codes(
        [reason for item in verification.item_results for reason in item.defect_reasons]
    )
    return CapturedAttemptDiagnostic(
        capture_index=index,
        retrieval_run_id=retrieval.run_id,
        retrieval_status=retrieval.status,
        packet_status=packet.status if packet else None,
        retrieval_abstention_reason_codes=_safe_codes(retrieval.abstention_reasons),
        packet_abstention_reason_codes=(
            _safe_codes(packet.abstention_reasons) if packet else []
        ),
        selected_count=len(retrieval.selected_candidate_ids),
        budget_compliant=retrieval.budget_compliant,
        retrieval_agent_attempts=steps,
        verification_run_id=verification.run_id,
        verification_status=verification.status,
        verification_envelope_defect_codes=_safe_codes(
            verification.envelope_defect_reasons
        ),
        verification_item_defect_codes=item_defects,
    )


def _root_stage(execution: Phase15SpecialistExecution) -> RootStage:
    if not execution.trace:
        return "NO_RETRIEVAL_ATTEMPT"
    terminal = execution.trace[-1]
    retrieval = terminal.retrieval_output
    verification = terminal.verification_result
    output = execution.output
    if retrieval.status == "ABSTAIN":
        return "RETRIEVAL_AGENT_ABSTAIN"
    if verification.status == "PASSTHROUGH_ABSTAIN":
        return "VERIFIER_PASSTHROUGH_INCONSISTENCY"
    if verification.status == "REJECTED":
        return "VERIFIER_REJECTED_PACKET"
    if verification.status != "VERIFIED":
        return "INCONSISTENT_TRACE"
    if output.status == "ANSWERED":
        return "ANSWER_PATH_REACHED"
    if output.abstention_reason in {
        "MODEL_SCHEMA_INVALID",
        "UNKNOWN_CANDIDATE_ID",
        "UNGROUNDED_ARTICLE_MENTION",
        "INCOMPLETE_BRANCH_COVERAGE",
    }:
        return "SPECIALIST_MODEL_OR_SCHEMA_FAILURE"
    return "SPECIALIST_RELEVANCE_OR_COVERAGE_LIMIT"


def _round18_summary(trace: Any | None) -> Round18Diagnostic | None:
    if trace is None:
        return None
    return Round18Diagnostic(
        selection_reason=trace.selection_reason,
        authority_evidence_guard=trace.authority_evidence_guard,
        triple_consensus=trace.triple_consensus,
        swapped=trace.swapped,
        top5_set_invariant=trace.top5_set_invariant,
    )


def build_evidence_readiness_diagnostic(
    execution: Phase15SpecialistExecution,
    *,
    profile: Literal["baseline_r2", "round18_experimental"],
    query_sha256: str,
    contract: Phase15DiagnosticContract,
    round18_trace: Any | None = None,
) -> EvidenceReadinessDiagnostic:
    """Summarize an existing execution without replaying retrieval or exposing text."""

    validate_phase15_diagnostic_contract(contract)
    if profile not in contract.retrieval_profiles:
        raise ValueError(f"profile is outside diagnostic contract: {profile}")
    if query_sha256 != contract.question_sha256:
        raise ValueError("query hash differs from preregistered diagnostic question")
    if len(execution.trace) > contract.max_captured_attempts:
        raise ValueError("captured specialist attempts exceed diagnostic contract")
    if profile == "round18_experimental" and round18_trace is None:
        raise ValueError("Round-18 diagnostic requires its in-memory selection trace")
    captured = [
        _captured_attempt(index, row) for index, row in enumerate(execution.trace, start=1)
    ]
    output = execution.output
    verdict_count = len(output.verdict_trace)
    payload = {
        "schema_version": "1.0",
        "contract_id": contract.contract_id,
        "profile": profile,
        "query_sha256": query_sha256,
        "root_stage": _root_stage(execution),
        "captured_attempts": [row.model_dump(mode="json") for row in captured],
        "specialist_status": output.status,
        "specialist_abstention_reason_code": output.abstention_reason,
        "specialist_model_calls": output.model_calls,
        "specialist_tool_calls": output.tool_calls,
        "specialist_verdict_count": verdict_count,
        "relevance_stage_reached": verdict_count > 0,
        "conclude_stage_reached": output.model_calls > verdict_count,
        "round18": (
            summary.model_dump(mode="json")
            if (summary := _round18_summary(round18_trace)) is not None
            else None
        ),
        "outcome": "DIAGNOSTIC_COMPLETE",
    }
    return EvidenceReadinessDiagnostic(
        diagnostic_id=canonical_json_hash(payload),
        **payload,
    )
