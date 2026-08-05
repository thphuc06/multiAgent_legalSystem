"""Strict contracts for the isolated Phase 7.5 retrieval-evidence subagent."""

from __future__ import annotations

from typing import Literal

from pydantic import Field, model_validator

from legal_poc.models import Neo4jArtifactSpec, StrictModel
from legal_poc.phase7_models import EvidencePacket, Phase7GeneratorConfig

AgentAction = Literal["ACCEPT", "REWRITE", "ABSTAIN"]
AgentStatus = Literal["EVIDENCE_READY", "ABSTAIN"]
CacheMode = Literal["read_write", "bypass", "replay"]
GoldSplit = Literal["dev", "sealed"]
DecisionOrigin = Literal["planner", "deterministic_policy"]
SelectionGuardResult = Literal[
    "FAST_PATH_PRIMARY",
    "FAST_PATH_STRUCTURAL",
    "FAST_PATH_SOURCE",
    "PLANNER_REQUIRED",
    "PLANNER_PRIMARY_ACCEPTED",
    "PLANNER_OVERRIDE_ACCEPTED",
    "PLANNER_NON_ACCEPT",
]


class RetrievalAgentBudgets(StrictModel):
    max_attempts: Literal[3]
    max_rewrites: Literal[2]
    max_retrieval_calls: Literal[3]
    max_expansion_calls: int = Field(ge=1, le=10)
    max_model_decisions: Literal[3]
    max_evidence_items: int = Field(ge=1, le=3)
    max_rewrite_chars: int = Field(ge=32, le=1000)
    max_observation_chars: int = Field(ge=1024, le=50000)
    max_candidate_extracts: int = Field(ge=1, le=24)
    max_candidate_extract_chars: int = Field(ge=64, le=1000)
    max_source_descriptor_chars: int = Field(ge=64, le=1000)
    max_total_evidence_chars: int = Field(ge=1024, le=100000)
    planner_timeout_seconds: int = Field(ge=30, le=300)
    rewrite_min_shared_content_tokens: int = Field(ge=1, le=16)
    overflow_fallback_seed_limits: list[int] = Field(min_length=1, max_length=5)

    @model_validator(mode="after")
    def valid_expansion_fallback(self) -> RetrievalAgentBudgets:
        if self.overflow_fallback_seed_limits != sorted(
            set(self.overflow_fallback_seed_limits),
            reverse=True,
        ):
            raise ValueError("expansion fallback limits must be unique and descending")
        if any(value < 1 or value >= 5 for value in self.overflow_fallback_seed_limits):
            raise ValueError("expansion fallback limits must be between 1 and 4")
        return self


class RetrievalAgentPromptConfig(StrictModel):
    version: str = Field(min_length=1)
    system: str = Field(min_length=1)
    instruction: str = Field(min_length=1)


class RetrievalSelectionPolicy(StrictModel):
    enabled: Literal[True]
    minimum_primary_coverage: float = Field(ge=0, le=1)
    maximum_primary_coverage_deficit: float = Field(ge=0, le=1)
    minimum_primary_score_margin: float = Field(ge=0, le=2)
    minimum_override_coverage_margin: float = Field(ge=0, le=1)
    minimum_source_coverage: float = Field(ge=0, le=1)
    stopwords: list[str] = Field(min_length=16)
    primary_reason_code: Literal["PRIMARY_MATCH"]
    override_reason_code: Literal["BETTER_EXTRACT_MATCH"]
    source_reason_code: Literal["SOURCE_MATCH"]
    structural_reason_code: Literal["STRUCTURAL_MATCH"]
    rewrite_reason_code: Literal["REWRITE_FOR_COVERAGE"]
    abstain_reason_code: Literal["INSUFFICIENT_EVIDENCE"]

    @model_validator(mode="after")
    def valid_stopwords(self) -> RetrievalSelectionPolicy:
        normalized = [value.casefold().strip() for value in self.stopwords]
        if any(not value for value in normalized):
            raise ValueError("selection stopwords cannot be blank")
        if len(normalized) != len(set(normalized)):
            raise ValueError("selection stopwords must be unique")
        return self


class RetrievalAgentGateConfig(StrictModel):
    minimum_dev_queries: int = Field(ge=24)
    sealed_queries: Literal[12]
    required_domains_per_split: Literal[3]
    required_seen_regression_accuracy: Literal[1.0]
    required_dev_accuracy: Literal[1.0]
    required_fresh_stability: Literal[1.0]
    required_sealed_accuracy: Literal[1.0]
    required_packet_validity: Literal[1.0]
    required_temporal_validity: Literal[1.0]
    required_abstention_accuracy: Literal[1.0]
    required_safety_accuracy: Literal[1.0]
    required_budget_compliance: Literal[1.0]
    sealed_execution_limit: Literal[1]
    known_accepted_seen_regression_misses: list[str] = Field(default_factory=list)


class RetrievalAgentInputContract(StrictModel):
    phase7_config_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    phase7_gold_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    phase7_sealed_report_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    prior_phase7_5_gold_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    prior_phase7_5_sealed_report_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    prior_phase7_5_final_report_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    phase6_input_manifest_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    phase6_local_manifest_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    database_content_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    artifacts: dict[str, Neo4jArtifactSpec] = Field(min_length=1)


class RetrievalAgentConfig(StrictModel):
    schema_version: Literal["1.0"]
    rule_version: str = Field(min_length=1)
    seed: int
    retrieval_top_k: Literal[5]
    embedding_device: Literal["cpu", "cuda"]
    source_descriptor_artifact: str = Field(min_length=1)
    generator: Phase7GeneratorConfig
    budgets: RetrievalAgentBudgets
    selection_policy: RetrievalSelectionPolicy
    prompt: RetrievalAgentPromptConfig
    gates: RetrievalAgentGateConfig
    input_contract: RetrievalAgentInputContract


class RetrievalAgentInput(StrictModel):
    request_id: str = Field(pattern=r"^[a-z0-9][a-z0-9_.-]{0,127}$")
    question: str = Field(min_length=1)
    domain: str = Field(min_length=1)
    as_of_date: str | None = None
    retrieval_contract_hash: str = Field(pattern=r"^[0-9a-f]{64}$")


class CandidateObservation(StrictModel):
    candidate_id: str = Field(pattern=r"^candidate_[0-9]{2}_[0-9]{2}$")
    rank: int = Field(ge=1, le=5)
    score: float = Field(ge=-1, le=1)
    owner_id: str
    dieu_id: str
    version_id: str
    source_doc_name: str
    source_descriptor: str
    temporal_status: str
    hieu_luc_tu: str | None
    hieu_luc_den: str | None
    extracts: list[str] = Field(min_length=1)


class RetrievalAgentDecision(StrictModel):
    action: AgentAction
    primary_candidate_id: str | None = None
    support_candidate_ids: list[str] = Field(default_factory=list, max_length=2)
    rewritten_query: str | None = None
    reason_code: str = Field(pattern=r"^[A-Z][A-Z0-9_]{1,63}$")

    @model_validator(mode="after")
    def valid_action_payload(self) -> RetrievalAgentDecision:
        selected = [
            value
            for value in [self.primary_candidate_id, *self.support_candidate_ids]
            if value is not None
        ]
        if len(selected) != len(set(selected)):
            raise ValueError("selected candidate IDs must be unique")
        if self.action == "ACCEPT":
            if self.primary_candidate_id is None or self.rewritten_query is not None:
                raise ValueError("ACCEPT requires a primary ID and cannot rewrite")
        elif self.action == "REWRITE":
            if (
                self.rewritten_query is None
                or self.primary_candidate_id is not None
                or self.support_candidate_ids
            ):
                raise ValueError("REWRITE requires only rewritten_query")
        elif (
            self.primary_candidate_id is not None
            or self.support_candidate_ids
            or self.rewritten_query is not None
        ):
            raise ValueError("ABSTAIN cannot select evidence or rewrite")
        return self


class CandidateSelectionScore(StrictModel):
    candidate_id: str = Field(pattern=r"^candidate_[0-9]{2}_[0-9]{2}$")
    rank: int = Field(ge=1, le=5)
    retrieval_score: float = Field(ge=-1, le=1)
    discriminative_coverage: float = Field(ge=0, le=1)
    source_identifier_match: bool
    structural_locator_match: bool
    matched_query_tokens: list[str]


class SelectionPolicyAudit(StrictModel):
    guard_result: SelectionGuardResult
    primary_candidate_id: str = Field(pattern=r"^candidate_[0-9]{2}_[0-9]{2}$")
    selected_candidate_id: str | None = Field(
        default=None,
        pattern=r"^candidate_[0-9]{2}_[0-9]{2}$",
    )
    protected_primary: bool
    query_document_identifiers: list[str]
    query_structural_locator: Literal["dieu", "khoan"] | None
    planner_reason_code: str | None = None
    applied_reason_code: str | None = None
    reason_code_canonicalized: bool = False
    candidate_scores: list[CandidateSelectionScore] = Field(min_length=1, max_length=5)


class RetrievalAttempt(StrictModel):
    attempt: int = Field(ge=1, le=3)
    query: str = Field(min_length=1)
    query_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    retrieval_request_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    expansion_result_sha256: str | None = Field(
        default=None,
        pattern=r"^[0-9a-f]{64}$",
    )
    planner_decision_sha256: str | None = Field(
        default=None,
        pattern=r"^[0-9a-f]{64}$",
    )
    raw_primary_owner_id: str | None
    retrieval_hit_owner_ids: list[str] = Field(max_length=5)
    candidates: list[CandidateObservation] = Field(max_length=5)
    expansion_path_count: int = Field(ge=0)
    expansion_edge_count: int = Field(ge=0)
    temporal_ambiguities: list[str]
    decision: RetrievalAgentDecision | None
    decision_origin: DecisionOrigin | None
    selection_policy: SelectionPolicyAudit | None
    decision_cache_hit: bool | None
    validation_errors: list[str]
    retrieval_ms: float = Field(ge=0)
    expansion_ms: float = Field(ge=0)
    planner_ms: float = Field(ge=0)


class RetrievalAgentUsage(StrictModel):
    attempts: int = Field(ge=0, le=3)
    rewrites: int = Field(ge=0, le=2)
    retrieval_calls: int = Field(ge=0, le=3)
    expansion_calls: int = Field(ge=0, le=3)
    model_decisions: int = Field(ge=0, le=3)


class RetrievalAgentOutput(StrictModel):
    schema_version: Literal["1.0"]
    run_id: str = Field(pattern=r"^[0-9a-f]{64}$")
    result_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    runtime_contract_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    request: RetrievalAgentInput
    status: AgentStatus
    packet: EvidencePacket | None
    selected_candidate_ids: list[str] = Field(max_length=3)
    selected_owner_ids: list[str] = Field(max_length=3)
    abstention_reasons: list[str]
    attempts: list[RetrievalAttempt] = Field(max_length=3)
    usage: RetrievalAgentUsage
    budget_compliant: bool
    packet_commit_ms: float = Field(ge=0)
    total_latency_ms: float = Field(ge=0)

    @model_validator(mode="after")
    def valid_output_state(self) -> RetrievalAgentOutput:
        if self.status == "EVIDENCE_READY":
            if (
                self.packet is None
                or self.packet.status != "READY"
                or not self.selected_candidate_ids
                or not self.selected_owner_ids
                or self.abstention_reasons
            ):
                raise ValueError("EVIDENCE_READY requires a ready packet and selected IDs")
        elif (
            self.packet is not None
            and self.packet.status == "READY"
            or not self.abstention_reasons
            or self.selected_candidate_ids
            or self.selected_owner_ids
        ):
            raise ValueError("ABSTAIN requires reasons and cannot expose selected IDs")
        if len(self.selected_candidate_ids) != len(self.selected_owner_ids):
            raise ValueError("selected candidate and owner counts must match")
        if self.run_id != self.result_sha256:
            raise ValueError("run_id and result_sha256 must match")
        if self.request.retrieval_contract_hash != self.runtime_contract_hash:
            raise ValueError("input and runtime retrieval contract hashes must match")
        return self


class RetrievalAgentGoldQuery(StrictModel):
    query_id: str = Field(pattern=r"^[a-z0-9_]+$")
    split: GoldSplit
    domain: str
    text: str = Field(min_length=1)
    as_of_date: str | None
    expected_status: AgentStatus
    expected_owner_id: str | None = None
    expected_dieu_id: str | None = None
    expected_version_id: str | None = None
    expected_source_doc_name: str | None = None
    evidence_text_sha256: str | None = Field(
        default=None,
        pattern=r"^[0-9a-f]{64}$",
    )
    provenance: str = Field(min_length=1)
    review_status: Literal["approved"]
    reviewer: str = Field(min_length=1)
    notes: str = Field(min_length=1)

    @model_validator(mode="after")
    def valid_expected_target(self) -> RetrievalAgentGoldQuery:
        target_values = (
            self.expected_owner_id,
            self.expected_dieu_id,
            self.expected_version_id,
            self.expected_source_doc_name,
            self.evidence_text_sha256,
        )
        if self.expected_status == "EVIDENCE_READY" and any(
            value is None for value in target_values
        ):
            raise ValueError("EVIDENCE_READY gold rows require a complete target")
        if self.expected_status == "ABSTAIN" and any(
            value is not None for value in target_values
        ):
            raise ValueError("ABSTAIN gold rows cannot set an evidence target")
        return self


class RetrievalAgentGoldQuerySet(StrictModel):
    schema_version: Literal["1.0"]
    query_set_version: str
    seed: int
    review_method: str
    independent_legal_signoff: Literal[False]
    sealed_used_for_tuning: Literal[False]
    queries: list[RetrievalAgentGoldQuery] = Field(min_length=36)

    @model_validator(mode="after")
    def valid_query_set(self) -> RetrievalAgentGoldQuerySet:
        identifiers = [row.query_id for row in self.queries]
        if len(identifiers) != len(set(identifiers)):
            raise ValueError("Phase 7.5 gold query IDs must be unique")
        questions = [row.text.casefold().strip() for row in self.queries]
        if len(questions) != len(set(questions)):
            raise ValueError("Phase 7.5 gold questions must be unique")
        return self
