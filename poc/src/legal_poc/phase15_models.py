"""Strict contracts for Phase 15 single-domain answer composition.

Phase 15 is additive: the Phase 13 case state and the existing labor
specialist output stay intact.  These models carry the exact verified evidence
used by that specialist through a bounded pass-through Aggregator, a final
structural Verifier, and a deterministic Communicator.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import Field, model_validator

from legal_poc.models import StrictModel
from legal_poc.phase7_models import EvidenceCitation
from legal_poc.specialist_models import SpecialistIssue
from legal_poc.sufficiency_models import Phase13CaseState

Sha256 = str
OpinionStatus = Literal["ANSWERED", "ABSTAIN"]
AggregateStatus = Literal["READY", "ABSTAIN"]
FinalVerificationStatus = Literal["PASS", "FAIL"]


class Phase15CaseState(Phase13CaseState):
    """JSON-only additive channels used after the specialist finishes."""

    specialist_trace: list[dict[str, Any]] = Field(default_factory=list)
    specialist_evidence_packet: dict[str, Any] | None = None
    specialist_verification: dict[str, Any] | None = None
    opinions: list[dict[str, Any]] = Field(default_factory=list)
    aggregated: dict[str, Any] | None = None
    final_verification: dict[str, Any] | None = None
    communicator_output: dict[str, Any] | None = None
    final_answer: str | None = None
    # doc_name -> official tieu_de, captured at specialist-call time so the
    # Communicator can cite the real document title instead of the raw
    # internal doc_name (document/phase13-3-grounded-dynamic-sufficiency-
    # plan.md's live E2E pass surfaced this display bug).
    document_titles: dict[str, str] = Field(default_factory=dict)
    # Phase 15.7 dynamic Case File handoff. Raw context exists only in the
    # ephemeral graph state when consume mode is explicitly enabled; audit
    # records carry IDs/hashes/statuses instead of unrestricted source text.
    handoff_mode: Literal["off", "shadow", "consume"] = "off"
    handoff_status: Literal[
        "bypassed", "selected", "baseline_fallback", "rejected"
    ] = "bypassed"
    handoff_schema_version: str | None = None
    handoff_provider_status: str | None = None
    handoff_selected_source_ids: list[str] = Field(default_factory=list)
    handoff_registry_hash: str | None = Field(
        default=None, pattern=r"^[0-9a-f]{64}$"
    )
    handoff_compiled_hash: str | None = Field(
        default=None, pattern=r"^[0-9a-f]{64}$"
    )
    handoff_compiled: dict[str, Any] | None = None
    handoff_fallback_reason: str | None = None
    handoff_provider_trace: dict[str, Any] = Field(default_factory=dict)


class OpinionEvidence(StrictModel):
    evidence_id: str = Field(pattern=r"^evidence_[0-9]{2}$")
    owner_id: str = Field(min_length=1)
    citation: EvidenceCitation
    text_sha256: Sha256 = Field(pattern=r"^[0-9a-f]{64}$")
    provenance_sha256: Sha256 = Field(pattern=r"^[0-9a-f]{64}$")
    supporting_quote: str = Field(min_length=1)
    supporting_quote_sha256: Sha256 = Field(pattern=r"^[0-9a-f]{64}$")
    # Display-only; never used for grounding/verification decisions -- those
    # still key off `citation`/`evidence_id`. None when the lookup misses,
    # in which case the Communicator falls back to the raw doc_name.
    source_doc_title: str | None = None


class LegalOpinion(StrictModel):
    schema_version: Literal["1.0"] = "1.0"
    opinion_id: Sha256 = Field(pattern=r"^[0-9a-f]{64}$")
    source_specialist: Literal["specialist_lao_dong"]
    source_specialist_run_id: Sha256 = Field(pattern=r"^[0-9a-f]{64}$")
    domain: Literal["lao_dong"]
    status: OpinionStatus
    issue: SpecialistIssue | None
    evidence: list[OpinionEvidence] = Field(max_length=3)
    evidence_verification_status: Literal["VERIFIED", "REJECTED", "PASSTHROUGH_ABSTAIN", "MISSING"]
    source_retrieval_run_id: Sha256 | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    source_verification_run_id: Sha256 | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    abstention_reason: str | None = None

    @model_validator(mode="after")
    def valid_state(self) -> LegalOpinion:
        if self.status == "ANSWERED":
            if self.issue is None or self.abstention_reason is not None:
                raise ValueError("ANSWERED opinion requires issue and no abstention reason")
        elif self.issue is not None or self.evidence or not self.abstention_reason:
            raise ValueError("ABSTAIN opinion requires only an abstention reason")
        ids = [row.evidence_id for row in self.evidence]
        if len(ids) != len(set(ids)):
            raise ValueError("opinion evidence IDs must be unique")
        return self


class AggregatedOpinion(StrictModel):
    schema_version: Literal["1.0"] = "1.0"
    aggregate_id: Sha256 = Field(pattern=r"^[0-9a-f]{64}$")
    strategy: Literal["single_domain_passthrough"] = "single_domain_passthrough"
    source_opinion_ids: list[Sha256] = Field(min_length=1, max_length=1)
    status: AggregateStatus
    domain: Literal["lao_dong"]
    issue: SpecialistIssue | None
    evidence: list[OpinionEvidence] = Field(max_length=3)
    abstention_reason: str | None = None

    @model_validator(mode="after")
    def valid_state(self) -> AggregatedOpinion:
        if self.status == "READY":
            if self.issue is None or self.abstention_reason is not None:
                raise ValueError("READY aggregate requires issue and no abstention reason")
        elif self.issue is not None or self.evidence or not self.abstention_reason:
            raise ValueError("ABSTAIN aggregate requires only an abstention reason")
        return self


class FinalVerification(StrictModel):
    schema_version: Literal["1.0"] = "1.0"
    verification_id: Sha256 = Field(pattern=r"^[0-9a-f]{64}$")
    status: FinalVerificationStatus
    aggregate_id: Sha256 = Field(pattern=r"^[0-9a-f]{64}$")
    defect_codes: list[str]
    checked_evidence_ids: list[str]
    structural_grounding_only: Literal[True] = True

    @model_validator(mode="after")
    def valid_state(self) -> FinalVerification:
        if self.status == "PASS" and self.defect_codes:
            raise ValueError("PASS cannot carry defect codes")
        if self.status == "FAIL" and not self.defect_codes:
            raise ValueError("FAIL requires at least one defect code")
        if len(self.defect_codes) != len(set(self.defect_codes)):
            raise ValueError("defect codes must be unique")
        return self


class CommunicatorOutput(StrictModel):
    schema_version: Literal["1.0"] = "1.0"
    status: Literal["ANSWER", "SAFE_FAILURE", "ABSTAIN"]
    sections: dict[str, str]
    final_answer: str = Field(min_length=1)
    disclaimer_status: Literal["POC_PLACEHOLDER_PENDING_RISK_COMPLIANCE"]

    @model_validator(mode="after")
    def exact_sections(self) -> CommunicatorOutput:
        required = {
            "ket_luan",
            "vi_sao",
            "ban_nen_lam_gi",
            "gia_dinh_va_gioi_han",
            "disclaimer",
        }
        if set(self.sections) != required:
            raise ValueError("communicator must emit exactly the five required sections")
        if any(not value.strip() for value in self.sections.values()):
            raise ValueError("communicator sections cannot be blank")
        return self
