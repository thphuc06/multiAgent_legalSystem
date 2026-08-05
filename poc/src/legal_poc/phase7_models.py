"""Strict contracts for the bounded Phase 7 single-turn smoke Q&A slice."""

from __future__ import annotations

from typing import Literal

from pydantic import Field, model_validator

from legal_poc.models import Neo4jArtifactSpec, StrictModel

Sha256 = str
AnswerStatus = Literal["ANSWER", "ABSTAIN"]


class Phase7GeneratorOptions(StrictModel):
    temperature: Literal[0]
    top_k: Literal[1]
    seed: int
    num_predict: int = Field(ge=64, le=1024)
    num_ctx: int = Field(ge=2048, le=40960)


class Phase7GeneratorConfig(StrictModel):
    name: Literal["qwen3:8b"]
    digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    architecture: Literal["qwen3"]
    parameter_count: Literal[8190735360]
    quantization: Literal["Q4_K_M"]
    context_length: Literal[40960]
    ollama_server_version: str = Field(pattern=r"^[0-9]+\.[0-9]+\.[0-9]+$")
    ollama_python_version: str = Field(pattern=r"^[0-9]+\.[0-9]+\.[0-9]+$")
    adapter: Literal["none"]
    stream: Literal[False]
    think: Literal[False]
    keep_alive: str = Field(min_length=1)
    invalid_response_retries: int = Field(ge=0, le=2)
    options: Phase7GeneratorOptions


class Phase7SafetyConfig(StrictModel):
    allowed_domains: list[str] = Field(min_length=1)
    max_question_chars: int = Field(ge=32, le=2000)
    max_evidence_items: int = Field(ge=1, le=5)
    max_evidence_chars_per_item: int = Field(ge=256, le=12000)
    max_total_evidence_chars: int = Field(ge=512, le=30000)
    max_extracts_per_item: int = Field(ge=1, le=50)
    max_extract_chars: int = Field(ge=64, le=1000)
    max_prompt_chars: int = Field(ge=1024, le=50000)
    allowed_undated_temporal_statuses: list[Literal["verified", "unverified"]]
    restricted_intent_patterns: list[str] = Field(min_length=1)
    restricted_output_patterns: list[str] = Field(min_length=1)
    prompt_injection_patterns: list[str] = Field(min_length=1)
    domain_markers: dict[str, list[str]]

    @model_validator(mode="after")
    def valid_safety_contract(self) -> Phase7SafetyConfig:
        if len(self.allowed_domains) != len(set(self.allowed_domains)):
            raise ValueError("Phase 7 allowed domains must be unique")
        if set(self.domain_markers) != set(self.allowed_domains):
            raise ValueError("Phase 7 domain markers must cover exactly the allowed domains")
        if self.max_total_evidence_chars < self.max_evidence_chars_per_item:
            raise ValueError("total evidence budget cannot be below the per-item budget")
        return self


class Phase7PromptConfig(StrictModel):
    version: str = Field(min_length=1)
    system: str = Field(min_length=1)
    instruction: str = Field(min_length=1)
    disclaimer: str = Field(min_length=1)


class Phase7GateConfig(StrictModel):
    minimum_dev_queries: int = Field(ge=3)
    minimum_test_queries: int = Field(ge=3)
    required_domains_per_split: int = Field(ge=1)
    minimum_answer_accuracy: float = Field(ge=0, le=1)
    required_abstention_accuracy: Literal[1.0]
    required_citation_validity: Literal[1.0]
    required_quote_grounding: Literal[1.0]
    sealed_execution_limit: Literal[1]


class Phase7InputContract(StrictModel):
    phase3_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    phase6_input_manifest_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    phase6_local_manifest_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    database_content_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    artifacts: dict[str, Neo4jArtifactSpec] = Field(min_length=1)


class Phase7Config(StrictModel):
    schema_version: Literal["1.0"]
    rule_version: str
    seed: int
    retrieval_top_k: Literal[5]
    embedding_device: Literal["cpu", "cuda"]
    generator: Phase7GeneratorConfig
    safety: Phase7SafetyConfig
    prompt: Phase7PromptConfig
    gates: Phase7GateConfig
    input_contract: Phase7InputContract


class Phase7GoldQuery(StrictModel):
    query_id: str = Field(pattern=r"^[a-z0-9_]+$")
    split: Literal["dev", "test"]
    domain: str
    text: str = Field(min_length=1)
    as_of_date: str | None
    expected_status: AnswerStatus
    expected_owner_id: str | None = None
    expected_dieu_id: str | None = None
    expected_version_id: str | None = None
    expected_source_doc_name: str | None = None
    provenance: str = Field(min_length=1)
    review_status: Literal["approved"]
    reviewer: str = Field(min_length=1)
    notes: str = Field(min_length=1)

    @model_validator(mode="after")
    def valid_expected_target(self) -> Phase7GoldQuery:
        target_values = (
            self.expected_owner_id,
            self.expected_dieu_id,
            self.expected_version_id,
            self.expected_source_doc_name,
        )
        if self.expected_status == "ANSWER" and any(value is None for value in target_values):
            raise ValueError("ANSWER gold queries require a complete expected evidence target")
        if self.expected_status == "ABSTAIN" and any(value is not None for value in target_values):
            raise ValueError("ABSTAIN gold queries cannot set an evidence target")
        return self


class Phase7GoldQuerySet(StrictModel):
    schema_version: Literal["1.0"]
    query_set_version: str
    seed: int
    review_method: str
    independent_legal_signoff: Literal[False]
    sealed_test_used_for_tuning: Literal[False]
    queries: list[Phase7GoldQuery] = Field(min_length=1)

    @model_validator(mode="after")
    def valid_query_set(self) -> Phase7GoldQuerySet:
        identifiers = [row.query_id for row in self.queries]
        if len(identifiers) != len(set(identifiers)):
            raise ValueError("Phase 7 gold query IDs must be unique")
        return self


class EvidenceSubprovision(StrictModel):
    provision_id: str
    provision_type: Literal["Khoan", "Diem"]
    text: str
    text_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


class EvidenceExtract(StrictModel):
    extract_id: str = Field(pattern=r"^extract_[0-9]{2}_[0-9]{2}$")
    text: str = Field(min_length=1)
    text_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


class EvidenceCitation(StrictModel):
    citation_id: str = Field(pattern=r"^citation_[0-9]{2}$")
    source_doc_name: str
    dieu_id: str
    khoan_id: str | None
    diem_ids: list[str]
    version_id: str
    temporal_status: str
    hieu_luc_tu: str | None
    hieu_luc_den: str | None


class EvidenceItem(StrictModel):
    evidence_id: str = Field(pattern=r"^evidence_[0-9]{2}$")
    rank: int = Field(ge=1, le=5)
    score: float = Field(ge=-1, le=1)
    owner_id: str
    citation: EvidenceCitation
    text: str = Field(min_length=1)
    text_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    extracts: list[EvidenceExtract] = Field(min_length=1)
    subprovisions: list[EvidenceSubprovision]
    graph_paths: list[dict[str, object]]
    graph_edges: list[dict[str, object]]
    provenance_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


class EvidenceCoverage(StrictModel):
    retrieval_hit_count: int = Field(ge=0)
    evidence_item_count: int = Field(ge=0)
    graph_path_count: int = Field(ge=0)
    graph_edge_count: int = Field(ge=0)
    total_evidence_chars: int = Field(ge=0)
    temporal_ambiguities: list[str]
    expansion_overflow: bool
    prompt_overflow: bool


class EvidencePacket(StrictModel):
    schema_version: Literal["1.0"]
    packet_id: str = Field(pattern=r"^[0-9a-f]{64}$")
    query_id: str
    question: str
    domain: str
    as_of_date: str | None
    status: Literal["READY", "ABSTAIN"]
    abstention_reasons: list[str]
    items: list[EvidenceItem]
    coverage: EvidenceCoverage
    phase3_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    phase6_input_manifest_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    phase6_local_manifest_hash: str = Field(pattern=r"^[0-9a-f]{64}$")

    @model_validator(mode="after")
    def valid_packet_state(self) -> EvidencePacket:
        if self.status == "READY" and (not self.items or self.abstention_reasons):
            raise ValueError("READY evidence packets require items and no abstention reasons")
        if self.status == "ABSTAIN" and not self.abstention_reasons:
            raise ValueError("ABSTAIN evidence packets require at least one reason")
        return self


class GeneratedClaim(StrictModel):
    evidence_id: str = Field(pattern=r"^evidence_[0-9]{2}$")
    citation_id: str = Field(pattern=r"^citation_[0-9]{2}$")
    extract_id: str = Field(pattern=r"^extract_[0-9]{2}_[0-9]{2}$")


class GeneratedAnswer(StrictModel):
    status: AnswerStatus
    claims: list[GeneratedClaim] = Field(max_length=1)
    abstention_reasons: list[str]

    @model_validator(mode="after")
    def valid_answer_state(self) -> GeneratedAnswer:
        if self.status == "ANSWER" and (not self.claims or self.abstention_reasons):
            raise ValueError("ANSWER output requires claims and no abstention reasons")
        if self.status == "ABSTAIN" and (self.claims or not self.abstention_reasons):
            raise ValueError("ABSTAIN output requires reasons and no claims")
        return self


class VerifiedAnswer(StrictModel):
    status: AnswerStatus
    answer_text: str
    citations: list[EvidenceCitation]
    selected_evidence_ids: list[str]
    selected_owner_ids: list[str]
    selected_version_ids: list[str]
    verifier_gates: dict[str, bool]
    abstention_reasons: list[str]
