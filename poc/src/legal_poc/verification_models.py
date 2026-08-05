"""Strict contracts for the isolated Phase 7.6 deterministic Verification component."""

from __future__ import annotations

from typing import Literal

from pydantic import Field, model_validator

from legal_poc.models import StrictModel
from legal_poc.retrieval_agent_models import RetrievalAgentOutput

VerificationStatus = Literal["VERIFIED", "REJECTED", "PASSTHROUGH_ABSTAIN"]

VerificationDefectReason = Literal[
    "OWNER_NOT_FOUND",
    "DIEU_NOT_FOUND",
    "KHOAN_NOT_FOUND",
    "DIEM_NOT_FOUND",
    "VERSION_NOT_FOUND",
    "TEMPORAL_STATUS_MISMATCH",
    "TEMPORAL_WINDOW_EXPIRED",
    "TEMPORAL_WINDOW_NOT_YET_EFFECTIVE",
    "TEMPORAL_WINDOW_UNDATED_AMBIGUOUS",
    "TEMPORAL_WINDOW_STATUS_MISMATCH",
    "TEXT_HASH_MISMATCH",
    "EXTRACT_HASH_MISMATCH",
    "EXTRACT_NOT_SUBSTRING",
    "PROVENANCE_HASH_MISMATCH",
    "GRAPH_EDGE_STALE",
    "ENVELOPE_INCONSISTENT",
    "MALFORMED_INPUT_STATE",
]

ALL_VERIFICATION_DEFECT_REASONS: tuple[VerificationDefectReason, ...] = (
    "OWNER_NOT_FOUND",
    "DIEU_NOT_FOUND",
    "KHOAN_NOT_FOUND",
    "DIEM_NOT_FOUND",
    "VERSION_NOT_FOUND",
    "TEMPORAL_STATUS_MISMATCH",
    "TEMPORAL_WINDOW_EXPIRED",
    "TEMPORAL_WINDOW_NOT_YET_EFFECTIVE",
    "TEMPORAL_WINDOW_UNDATED_AMBIGUOUS",
    "TEMPORAL_WINDOW_STATUS_MISMATCH",
    "TEXT_HASH_MISMATCH",
    "EXTRACT_HASH_MISMATCH",
    "EXTRACT_NOT_SUBSTRING",
    "PROVENANCE_HASH_MISMATCH",
    "GRAPH_EDGE_STALE",
    "ENVELOPE_INCONSISTENT",
    "MALFORMED_INPUT_STATE",
)

CorruptionKind = Literal[
    "none",
    "rename_owner_id",
    "rename_dieu_id",
    "rename_khoan_id",
    "rename_diem_id",
    "rename_version_id",
    "flip_temporal_status",
    "flip_text_hash_char",
    "flip_extract_hash_char",
    "truncate_extract_text",
    "tamper_provenance_hash",
    "corrupt_graph_edge_id",
    "corrupt_envelope_selected_ids",
    "corrupt_envelope_abstain_reasons",
]


class VerificationGateConfig(StrictModel):
    minimum_dev_fixtures: int = Field(ge=24)
    minimum_negative_fixtures: int = Field(ge=16)
    sealed_fixtures: Literal[12]
    required_domains_per_split: Literal[3]
    required_seen_regression_accuracy: Literal[1.0]
    required_dev_accuracy: Literal[1.0]
    required_negative_accuracy: Literal[1.0]
    required_sealed_accuracy: Literal[1.0]
    required_fresh_stability: Literal[1.0]
    required_zero_model_calls: Literal[0]
    sealed_execution_limit: Literal[1]


class VerificationInputContract(StrictModel):
    phase7_5_r1_config_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    phase7_5_r1_gold_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    phase7_5_r1_gold_manifest_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    phase7_5_r1_sealed_report_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    phase7_5_r1_final_report_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


class VerificationConfig(StrictModel):
    schema_version: Literal["1.0"]
    rule_version: str = Field(min_length=1)
    seed: int
    gates: VerificationGateConfig
    input_contract: VerificationInputContract


class VerificationInput(StrictModel):
    request_id: str = Field(pattern=r"^[a-z0-9][a-z0-9_.-]{0,127}$")
    retrieval_agent_output: RetrievalAgentOutput
    verification_contract_hash: str = Field(pattern=r"^[0-9a-f]{64}$")


class ItemVerification(StrictModel):
    evidence_id: str = Field(pattern=r"^evidence_[0-9]{2}$")
    owner_exists: bool
    dieu_exists: bool
    khoan_exists: bool | None
    diem_exists_all: bool | None
    version_exists: bool
    temporal_status_matches: bool
    temporal_window_current: bool
    text_hash_matches: bool
    extract_hashes_match: bool
    extracts_are_substrings: bool
    provenance_hash_matches: bool
    graph_edges_currently_resolve: bool
    defect_reasons: list[VerificationDefectReason]

    @model_validator(mode="after")
    def valid_defect_consistency(self) -> ItemVerification:
        checks = {
            "OWNER_NOT_FOUND": not self.owner_exists,
            "DIEU_NOT_FOUND": not self.dieu_exists,
            "KHOAN_NOT_FOUND": self.khoan_exists is False,
            "DIEM_NOT_FOUND": self.diem_exists_all is False,
            "VERSION_NOT_FOUND": not self.version_exists,
            "TEMPORAL_STATUS_MISMATCH": not self.temporal_status_matches,
            "TEXT_HASH_MISMATCH": not self.text_hash_matches,
            "EXTRACT_HASH_MISMATCH": not self.extract_hashes_match,
            "EXTRACT_NOT_SUBSTRING": not self.extracts_are_substrings,
            "PROVENANCE_HASH_MISMATCH": not self.provenance_hash_matches,
            "GRAPH_EDGE_STALE": not self.graph_edges_currently_resolve,
        }
        for reason, should_be_present in checks.items():
            if should_be_present and reason not in self.defect_reasons:
                raise ValueError(f"failing check did not record {reason}")
        temporal_reasons = {
            "TEMPORAL_WINDOW_EXPIRED",
            "TEMPORAL_WINDOW_NOT_YET_EFFECTIVE",
            "TEMPORAL_WINDOW_UNDATED_AMBIGUOUS",
            "TEMPORAL_WINDOW_STATUS_MISMATCH",
        }
        if (
            not self.temporal_window_current
            and self.temporal_status_matches
            and not (set(self.defect_reasons) & temporal_reasons)
        ):
            raise ValueError("stale temporal window did not record a window defect reason")
        return self


class VerificationResult(StrictModel):
    schema_version: Literal["1.0"]
    request_id: str
    run_id: str = Field(pattern=r"^[0-9a-f]{64}$")
    result_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    verification_contract_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    source_run_id: str = Field(pattern=r"^[0-9a-f]{64}$")
    source_result_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    status: VerificationStatus
    item_results: list[ItemVerification]
    envelope_defect_reasons: list[VerificationDefectReason]
    model_calls: Literal[0]
    check_latency_ms: float = Field(ge=0)

    @model_validator(mode="after")
    def valid_result_state(self) -> VerificationResult:
        any_item_defect = any(row.defect_reasons for row in self.item_results)
        if self.status == "VERIFIED":
            if self.item_results and (any_item_defect or self.envelope_defect_reasons):
                raise ValueError("VERIFIED cannot carry any defect reason")
            if not self.item_results:
                raise ValueError("VERIFIED requires at least one verified item")
        elif self.status == "PASSTHROUGH_ABSTAIN":
            if self.item_results or self.envelope_defect_reasons:
                raise ValueError("PASSTHROUGH_ABSTAIN cannot carry items or defects")
        elif not (any_item_defect or self.envelope_defect_reasons):
            raise ValueError("REJECTED requires at least one recorded defect reason")
        if self.run_id != self.result_sha256:
            raise ValueError("run_id and result_sha256 must match")
        return self


class VerificationGoldFixture(StrictModel):
    fixture_id: str = Field(pattern=r"^[a-z0-9_]+$")
    split: Literal["dev", "negative", "sealed"]
    domain: str = Field(min_length=1)
    question: str = Field(min_length=1)
    as_of_date: str | None = None
    corruption: CorruptionKind
    expected_status: VerificationStatus
    expected_defect_reason: VerificationDefectReason | None = None
    source_gold_query_id: str = Field(min_length=1)
    provenance: str = Field(min_length=1)
    review_status: Literal["approved"]
    reviewer: str = Field(min_length=1)
    notes: str = Field(min_length=1)

    @model_validator(mode="after")
    def valid_fixture_contract(self) -> VerificationGoldFixture:
        if self.corruption == "none" and self.expected_status == "REJECTED":
            raise ValueError("an uncorrupted fixture cannot expect REJECTED")
        if self.corruption != "none" and self.expected_status != "REJECTED":
            raise ValueError("a corrupted fixture must expect REJECTED")
        if self.expected_status == "REJECTED" and self.expected_defect_reason is None:
            raise ValueError("REJECTED fixtures require expected_defect_reason")
        if self.expected_status != "REJECTED" and self.expected_defect_reason is not None:
            raise ValueError("only REJECTED fixtures set expected_defect_reason")
        return self


class VerificationGoldFixtureSet(StrictModel):
    schema_version: Literal["1.0"]
    fixture_set_version: str = Field(min_length=1)
    seed: int
    review_method: str = Field(min_length=1)
    independent_legal_signoff: Literal[False]
    sealed_used_for_tuning: Literal[False]
    fixtures: list[VerificationGoldFixture] = Field(min_length=1)

    @model_validator(mode="after")
    def valid_fixture_set(self) -> VerificationGoldFixtureSet:
        identifiers = [row.fixture_id for row in self.fixtures]
        if len(identifiers) != len(set(identifiers)):
            raise ValueError("Phase 7.6 gold fixture_id values must be unique")
        return self
