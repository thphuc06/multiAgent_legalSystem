"""Validated configuration contracts for Phase 0."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

Domain = str
ReviewStatus = Literal["pending", "approved", "rejected"]
RelationType = Literal[
    "SUA_DOI",
    "BAI_BO",
    "THAY_THE",
    "HUONG_DAN",
    "DAN_CHIEU",
    "DINH_NGHIA",
]


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class DomainLabel(StrictModel):
    id: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    name_vi: str = Field(min_length=1)
    description: str = Field(min_length=1)
    inclusion_rules: list[str] = Field(min_length=1)
    exclusion_rules: list[str] = Field(min_length=1)


class DomainTaxonomy(StrictModel):
    schema_version: Literal["1.0"]
    taxonomy_version: str
    labels: list[DomainLabel] = Field(min_length=1)

    @model_validator(mode="after")
    def unique_labels(self) -> DomainTaxonomy:
        identifiers = [label.id for label in self.labels]
        if len(identifiers) != len(set(identifiers)):
            raise ValueError("domain taxonomy label IDs must be unique")
        return self

    @property
    def label_ids(self) -> list[str]:
        return [label.id for label in self.labels]


class SourceFileSpec(StrictModel):
    filename: str
    size: int = Field(gt=0)
    sha256: str | None = None
    git_blob_id: str | None = None
    blob_id: str

    @model_validator(mode="after")
    def has_integrity_reference(self) -> SourceFileSpec:
        if not self.sha256 and not self.git_blob_id:
            raise ValueError("source file requires sha256 or git_blob_id")
        return self


class SourceSpec(StrictModel):
    repo_id: str
    repo_type: Literal["dataset"] = "dataset"
    revision: str = Field(min_length=40, max_length=40)
    declared_license: str
    local_subdir: str
    files: list[SourceFileSpec]


class SourceConfig(StrictModel):
    schema_version: Literal["1.0"]
    minimum_free_disk_bytes: int = Field(gt=0)
    sources: dict[str, SourceSpec]


class CoreDocument(StrictModel):
    key: str
    canonical_number: str
    aliases: list[str] = Field(default_factory=list)
    expected_doc_type: str | None = None
    expected_scope: str | None = None
    expected_issue_date: str | None = None
    expected_doc_name: str | None = None
    domains: list[Domain]
    roles: list[str]
    required: bool = True
    review_status: ReviewStatus = "pending"
    note: str | None = None


class CoreConfig(StrictModel):
    schema_version: Literal["1.0"]
    documents: list[CoreDocument]


class DomainFilterRules(StrictModel):
    legal_area_allowlist: list[str]
    title_patterns: list[str]
    authority_patterns: list[str]
    authority_title_patterns: list[str]


class ReviewRules(StrictModel):
    thin_per_domain: int = Field(ge=1)
    final_per_domain: int = Field(ge=1)
    final_min_documents: int = Field(ge=1)
    final_max_documents: int = Field(ge=1)
    audit_selected: int = Field(ge=0)
    audit_excluded: int = Field(ge=0)
    audit_probability: int = Field(ge=0)
    dev_fraction: float = Field(gt=0, lt=1)

    @model_validator(mode="after")
    def valid_document_range(self) -> ReviewRules:
        if self.final_min_documents > self.final_max_documents:
            raise ValueError("final_min_documents cannot exceed final_max_documents")
        return self


class FilterConfig(StrictModel):
    schema_version: Literal["1.0"]
    rule_version: str
    seed: int
    unknown_label: str
    deep_scope: str
    domains: dict[Domain, DomainFilterRules]
    legal_area_requires_confirmation: list[Domain] = Field(default_factory=list)
    title_domain_overrides: dict[Domain, list[str]] = Field(default_factory=dict)
    global_exclusion_title_patterns: list[str]
    review: ReviewRules


class HierarchyThresholds(StrictModel):
    dieu_precision: float = Field(ge=0, le=1)
    dieu_recall: float = Field(ge=0, le=1)
    dieu_f1: float = Field(ge=0, le=1)
    khoan_precision: float = Field(ge=0, le=1)
    khoan_recall: float = Field(ge=0, le=1)
    khoan_f1: float = Field(ge=0, le=1)
    diem_precision: float = Field(ge=0, le=1)
    diem_recall: float = Field(ge=0, le=1)
    diem_f1: float = Field(ge=0, le=1)
    parent_accuracy: float = Field(ge=0, le=1)
    char_span_exactness: float = Field(ge=0, le=1)


class HierarchyGoldDocument(StrictModel):
    doc_name: str
    domain: Domain
    split: Literal["dev", "test"]


class HierarchyConfig(StrictModel):
    schema_version: Literal["1.0"]
    rule_version: str
    seed: int
    expected_document_count: int = Field(gt=0)
    component_heading_patterns: list[str]
    amendment_trigger_patterns: list[str]
    reference_prefix_patterns: list[str]
    point_alphabet: list[str]
    thresholds: HierarchyThresholds
    gold_documents: list[HierarchyGoldDocument]

    @model_validator(mode="after")
    def valid_gold_contract(self) -> HierarchyConfig:
        if len({document.doc_name for document in self.gold_documents}) != len(self.gold_documents):
            raise ValueError("hierarchy gold contains duplicate doc_name values")
        if len(self.point_alphabet) != len(set(self.point_alphabet)):
            raise ValueError("point_alphabet contains duplicates")
        if {"f", "j", "w", "z"} & set(self.point_alphabet):
            raise ValueError("point_alphabet contains a forbidden letter")
        return self


class RelationEndpointRule(StrictModel):
    from_types: list[str]
    to_types: list[str]


class RelationThresholds(StrictModel):
    keyword_precision: float = Field(ge=0, le=1)
    keyword_recall: float = Field(ge=0, le=1)
    dan_chieu_precision: float = Field(ge=0, le=1)
    dan_chieu_recall: float = Field(ge=0, le=1)
    minimum_positive_power: int = Field(ge=1)
    minimum_functional_positive: int = Field(ge=1)


class RelationSamplingRules(StrictModel):
    gold_documents_per_domain: int = Field(ge=15)
    dev_fraction: float = Field(gt=0, lt=1)
    dan_chieu_mentions: int = Field(ge=200)
    dan_chieu_probability_sentences: int = Field(ge=1)
    positives_per_relation: int = Field(ge=1)
    negatives_per_relation: int = Field(ge=1)


class RelationConfig(StrictModel):
    schema_version: Literal["1.0"]
    rule_version: str
    seed: int
    expected_document_count: int = Field(gt=0)
    relation_types: list[RelationType]
    precedence: list[RelationType]
    endpoint_matrix: dict[RelationType, RelationEndpointRule]
    patterns: dict[str, list[str]]
    sampling: RelationSamplingRules
    thresholds: RelationThresholds

    @model_validator(mode="after")
    def valid_relation_contract(self) -> RelationConfig:
        expected = {
            "SUA_DOI",
            "BAI_BO",
            "THAY_THE",
            "HUONG_DAN",
            "DAN_CHIEU",
            "DINH_NGHIA",
        }
        if set(self.relation_types) != expected:
            raise ValueError("relation_types must contain exactly the six Phase 2 types")
        if set(self.precedence) != expected - {"DINH_NGHIA"}:
            raise ValueError("precedence must contain five mention relation types")
        if set(self.endpoint_matrix) != expected:
            raise ValueError("endpoint_matrix must cover every Phase 2 relation")
        return self


class RelationAliases(StrictModel):
    schema_version: Literal["1.0"]
    aliases: dict[str, list[str]]

    @model_validator(mode="after")
    def valid_alias_targets(self) -> RelationAliases:
        if any(not alias.strip() for alias in self.aliases):
            raise ValueError("relation alias cannot be empty")
        if any(not targets for targets in self.aliases.values()):
            raise ValueError("relation alias requires at least one target doc_name")
        return self


class GoverningRelationContext(StrictModel):
    source_doc_name: str
    component_key: str = "main"
    article: str
    target_doc_name: str
    target_document_number: str
    review_status: Literal["approved"]
    evidence: str
    require_operative_edges: bool = False
    forbidden_relations: list[RelationType] = Field(default_factory=list)


class RelationExclusion(StrictModel):
    """Post-merge removal of a specific, verified-wrong relation edge.

    Scoped to one merged edge key (type/from_id/to_id/source_doc_id/pham_vi) so
    the fix cannot silently widen beyond the exact edge that was investigated.
    Build fails loudly if the key no longer matches any edge (stale exclusion).
    """

    type: RelationType
    from_id: str
    to_id: str
    source_doc_id: str
    pham_vi: str
    source_provision_ids: list[str] = Field(default_factory=list)
    reviewer: str
    evidence: str


class RelationContexts(StrictModel):
    schema_version: Literal["1.0"]
    rule_version: str
    contexts: list[GoverningRelationContext]
    self_modification_allowlist: list[str] = Field(default_factory=list)
    legacy_audit_expected_count: int = Field(default=0, ge=0)
    exclusions: list[RelationExclusion] = Field(default_factory=list)

    @model_validator(mode="after")
    def unique_context_scopes(self) -> RelationContexts:
        scopes = [(row.source_doc_name, row.component_key, row.article) for row in self.contexts]
        if len(scopes) != len(set(scopes)):
            raise ValueError("relation context scopes must be unique")
        exclusion_keys = [
            (row.type, row.from_id, row.to_id, row.source_doc_id, row.pham_vi)
            for row in self.exclusions
        ]
        if len(exclusion_keys) != len(set(exclusion_keys)):
            raise ValueError("relation exclusion edge keys must be unique")
        return self


TemporalStatus = Literal[
    "verified",
    "unverified",
    "never_effective",
    "external_dependency",
]


class TemporalOfficialSource(StrictModel):
    source_id: str
    title: str
    url: str
    role: Literal[
        "primary_text",
        "amending_text",
        "consolidated_control",
        "metadata_corroboration",
    ]
    source_doc_name: str | None = None
    required: bool = True
    expected_content_type: Literal["application/pdf", "text/html"]
    expected_markers: list[str] = Field(default_factory=list)


class TemporalSources(StrictModel):
    schema_version: Literal["1.0"]
    sources: list[TemporalOfficialSource]

    @model_validator(mode="after")
    def unique_source_ids(self) -> TemporalSources:
        values = [source.source_id for source in self.sources]
        if len(values) != len(set(values)):
            raise ValueError("temporal source_id values must be unique")
        if not any(source.role == "consolidated_control" for source in self.sources):
            raise ValueError("temporal sources require a consolidated control")
        return self


class SupportDocumentRule(StrictModel):
    doc_name: str
    document_number: str
    domain: Domain
    raw_sha256: str = Field(min_length=64, max_length=64)
    article_numbers: list[str]
    article_marker_starts: list[int]

    @model_validator(mode="after")
    def aligned_articles(self) -> SupportDocumentRule:
        if len(self.article_numbers) != len(self.article_marker_starts):
            raise ValueError("support article numbers and offsets must align")
        if len(set(self.article_numbers)) != len(self.article_numbers):
            raise ValueError("support article numbers must be unique")
        if self.article_marker_starts != sorted(self.article_marker_starts):
            raise ValueError("support article offsets must be increasing")
        return self


class TemporalCoverageRule(StrictModel):
    coverage_id: str
    owner_id: str
    source_doc_name: str
    hieu_luc_tu: str | None = None
    hieu_luc_den: str | None = None
    temporal_status: TemporalStatus
    source_ids: list[str]
    note: str
    patch_id: str | None = None


class TemporalPatchRule(StrictModel):
    patch_id: str
    owner_id: str
    source_doc_name: str
    source_provision_id: str
    mode: Literal["replace_owner", "replace_subprovision"]
    target_provision_id: str | None = None
    extract_pattern: str
    extract_group: str = "body"
    expected_output_markers: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def valid_patch_target(self) -> TemporalPatchRule:
        if self.mode == "replace_subprovision" and not self.target_provision_id:
            raise ValueError("replace_subprovision requires target_provision_id")
        if self.mode == "replace_owner" and self.target_provision_id is not None:
            raise ValueError("replace_owner cannot set target_provision_id")
        return self


class TemporalEffectiveException(StrictModel):
    exception_id: str
    coverage_id: str
    point_id: str
    hieu_luc_tu: str | None = None
    hieu_luc_den: str | None = None
    temporal_status: Literal["verified", "external_dependency"]
    trigger_code: str | None = None
    source_ids: list[str]
    precedence: Literal["point_over_owner"] = "point_over_owner"

    @model_validator(mode="after")
    def valid_exception(self) -> TemporalEffectiveException:
        if self.temporal_status == "verified" and not self.hieu_luc_tu:
            raise ValueError("verified point exception requires hieu_luc_tu")
        if self.temporal_status == "external_dependency" and not self.trigger_code:
            raise ValueError("external_dependency exception requires trigger_code")
        return self


class TemporalCondition(StrictModel):
    kind: Literal["all", "any", "not", "predicate"]
    clauses: list[TemporalCondition] = Field(default_factory=list)
    fact: str | None = None
    operator: (
        Literal[
            "exists",
            "bool_eq",
            "date_lt_boundary",
            "date_gte_boundary",
        ]
        | None
    ) = None
    value: bool | str | None = None

    @model_validator(mode="after")
    def valid_condition_shape(self) -> TemporalCondition:
        if self.kind == "predicate":
            if not self.fact or not self.operator or self.clauses:
                raise ValueError("predicate requires fact/operator and no clauses")
            if self.operator == "bool_eq" and not isinstance(self.value, bool):
                raise ValueError("bool_eq predicate requires a boolean value")
        elif self.kind == "not":
            if len(self.clauses) != 1 or self.fact or self.operator:
                raise ValueError("not condition requires exactly one clause")
        elif not self.clauses or self.fact or self.operator:
            raise ValueError("all/any condition requires clauses")
        return self


class TemporalTransitionRule(StrictModel):
    rule_id: str
    source_provision_id: str
    target_id: str
    boundary_from_owner_id: str
    boundary_to_owner_id: str
    condition_code: str
    required_facts: list[str]
    effect: str
    effective_boundary: str
    source_ids: list[str]
    condition: TemporalCondition
    selected_side: Literal["before", "after", "none"]
    result_status: str = "RESOLVED"


class TemporalConflictRule(StrictModel):
    conflict_id: str
    topic: str
    lower_authority_signal: str
    resolution: str
    resolution_basis: list[str]
    status: str


class TemporalRules(StrictModel):
    schema_version: Literal["2.0"]
    rule_version: str
    expected_base_documents: int = Field(gt=0)
    expected_total_documents: int = Field(gt=0)
    support_documents: list[SupportDocumentRule]
    coverage: list[TemporalCoverageRule]
    patches: list[TemporalPatchRule]
    effective_exceptions: list[TemporalEffectiveException]
    transitions: list[TemporalTransitionRule]
    conflicts: list[TemporalConflictRule]

    @model_validator(mode="after")
    def valid_temporal_contract(self) -> TemporalRules:
        if len({row.doc_name for row in self.support_documents}) != len(self.support_documents):
            raise ValueError("support doc_name values must be unique")
        coverage_ids = [row.coverage_id for row in self.coverage]
        if len(coverage_ids) != len(set(coverage_ids)):
            raise ValueError("temporal coverage_id values must be unique")
        transition_ids = [row.rule_id for row in self.transitions]
        if len(transition_ids) != len(set(transition_ids)):
            raise ValueError("transition rule_id values must be unique")
        patch_ids = [row.patch_id for row in self.patches]
        if len(patch_ids) != len(set(patch_ids)):
            raise ValueError("temporal patch_id values must be unique")
        referenced_patches = {row.patch_id for row in self.coverage if row.patch_id}
        if referenced_patches - set(patch_ids):
            raise ValueError("coverage references an unknown temporal patch")
        exception_ids = [row.exception_id for row in self.effective_exceptions]
        if len(exception_ids) != len(set(exception_ids)):
            raise ValueError("temporal exception IDs must be unique")
        coverage_id_set = set(coverage_ids)
        if {row.coverage_id for row in self.effective_exceptions} - coverage_id_set:
            raise ValueError("effective exception references unknown coverage")
        return self


class TemporalExpectedFixture(StrictModel):
    fixture_id: str
    pair: str
    split: Literal["dev", "test"]
    query: dict[str, object]
    expected: dict[str, object]


class TemporalExpected(StrictModel):
    schema_version: Literal["1.0"]
    seed: int
    minimum_fixture_count: int = Field(ge=1)
    minimum_pair_count: int = Field(ge=1)
    dev_fraction: float = Field(gt=0, lt=1)
    fixtures: list[TemporalExpectedFixture]

    @model_validator(mode="after")
    def valid_fixture_contract(self) -> TemporalExpected:
        if len(self.fixtures) < self.minimum_fixture_count:
            raise ValueError("temporal gold is below minimum_fixture_count")
        if len({row.fixture_id for row in self.fixtures}) != len(self.fixtures):
            raise ValueError("temporal fixture_id values must be unique")
        for pair in {row.pair for row in self.fixtures}:
            rows = [row for row in self.fixtures if row.pair == pair]
            if len(rows) < self.minimum_pair_count:
                raise ValueError(f"temporal gold is underpowered for {pair}")
        return self


class DomainTaggingModelConfig(StrictModel):
    name: str
    expected_short_id: str
    expected_architecture: str
    expected_parameters: int = Field(gt=0)
    expected_quantization: str
    expected_context_length: int = Field(gt=0)
    expected_ollama_version: str
    adapter: Literal["none"]
    stream: Literal[False]
    think: Literal[False]
    keep_alive: str
    options: dict[str, int | float]


class DomainTaggingSelection(StrictModel):
    max_input_chars: int = Field(gt=0)
    audit_probability_count: int = Field(ge=0)
    candidate_signals: list[str] = Field(min_length=1)


class DomainTaggingGoldConfig(StrictModel):
    minimum_items: int = Field(ge=1)
    minimum_exposure_per_label: int = Field(ge=1)
    cross_domain_candidate_count: int = Field(ge=0)
    dev_fraction: float = Field(gt=0, lt=1)


class DomainTaggingPromotion(StrictModel):
    allow_llm_remove_inherited: bool
    require_review_on_disagreement: bool
    invalid_response_retries: int = Field(ge=0, le=3)


class DomainTaggingThresholds(StrictModel):
    macro_f1: float = Field(ge=0, le=1)
    recall_per_label: float = Field(ge=0, le=1)
    repeatability_exact_agreement: float = Field(ge=0, le=1)


class DomainTaggingPrompt(StrictModel):
    system: str
    instruction: str


class DomainTaggingConfig(StrictModel):
    schema_version: Literal["1.0"]
    rule_version: str
    seed: int
    model: DomainTaggingModelConfig
    selection: DomainTaggingSelection
    gold: DomainTaggingGoldConfig
    promotion: DomainTaggingPromotion
    thresholds: DomainTaggingThresholds
    prompt: DomainTaggingPrompt


class EmbeddingModelConfig(StrictModel):
    canonical_id: str = Field(
        pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]*/[A-Za-z0-9][A-Za-z0-9._-]*$"
    )
    legacy_requested_id: str
    revision: str = Field(min_length=40, max_length=40)
    expected_dimension: Literal[768, 1024]
    max_seq_length: Literal[512]
    native_max_seq_length: int | None = Field(default=None, ge=512)
    truncate_dim: None
    trust_remote_code: Literal[False]
    query_prefix: Literal[""]
    document_prefix: Literal[""]
    expected_architecture: str
    expected_torch_dtype: Literal["float32"]
    declared_license: str


class EmbeddingRuntimePackages(StrictModel):
    sentence_transformers: str
    transformers: str
    torch: str
    numpy: str
    psutil: str


class EmbeddingRuntimeConfig(StrictModel):
    python: Literal["3.12.13"]
    baseline: EmbeddingRuntimePackages
    latest: EmbeddingRuntimePackages
    cpu_threads: int = Field(ge=1)
    batch_size_cpu: int = Field(ge=1)
    batch_size_cuda: int = Field(ge=1)


class EmbeddingTextConfig(StrictModel):
    policy_version: Literal["embedding_text_policy_v1"]
    unicode_normalization: Literal["NFC"]
    newline: Literal["LF"]
    lowercase: Literal[False]
    include_metadata: Literal[False]


class EmbeddingWindowConfig(StrictModel):
    strategy: Literal["paragraph_sentence_token_v1"]
    overlap_tokens: int = Field(ge=0, lt=512)
    pooling: Literal["window_mean_v1"]


class EmbeddingRetrievalConfig(StrictModel):
    top_k: Literal[5]
    as_of_requires_verified: Literal[True]
    undated_excluded_statuses: list[Literal["never_effective"]]
    dated_excluded_statuses: list[Literal["unverified", "never_effective", "external_dependency"]]


class EmbeddingThresholds(StrictModel):
    norm_min: float = Field(gt=0)
    norm_max: float = Field(gt=0)
    parity_mean_cosine: float = Field(ge=0, le=1)
    parity_min_cosine: float = Field(ge=0, le=1)
    top5_overlap: float = Field(ge=0, le=1)
    recall_at_5_hits: int = Field(ge=1)
    recall_at_5_total: int = Field(ge=1)
    recall_at_5_per_domain_hits: int = Field(ge=1)
    recall_at_5_per_domain_total: int = Field(ge=1)
    maximum_warm_minutes: float = Field(gt=0)
    minimum_warm_runs: int = Field(ge=1)

    @model_validator(mode="after")
    def valid_embedding_thresholds(self) -> EmbeddingThresholds:
        if self.norm_min >= self.norm_max:
            raise ValueError("embedding norm_min must be below norm_max")
        if self.recall_at_5_hits > self.recall_at_5_total:
            raise ValueError("retrieval hit threshold cannot exceed total")
        if self.recall_at_5_per_domain_hits > self.recall_at_5_per_domain_total:
            raise ValueError("per-domain hit threshold cannot exceed total")
        return self


class EmbeddingInputContract(StrictModel):
    phase3_hash: str = Field(min_length=64, max_length=64)
    require_phase4_tag_coverage: Literal[True]


class EmbeddingConfig(StrictModel):
    schema_version: Literal["1.0"]
    rule_version: str
    seed: int
    model: EmbeddingModelConfig
    runtimes: EmbeddingRuntimeConfig
    text: EmbeddingTextConfig
    windowing: EmbeddingWindowConfig
    retrieval: EmbeddingRetrievalConfig
    thresholds: EmbeddingThresholds
    input_contract: EmbeddingInputContract


class RetrievalQuery(StrictModel):
    query_id: str = Field(pattern=r"^[a-z0-9_]+$")
    split: Literal["dev", "test"]
    domain: str
    text: str = Field(min_length=1)
    as_of_date: str | None
    expected_owner_id: str
    expected_dieu_id: str
    expected_version_id: str
    expected_source_doc_name: str
    evidence_text_sha256: str = Field(min_length=64, max_length=64)
    review_status: Literal["approved"]
    reviewer: str
    notes: str


class RetrievalQuerySet(StrictModel):
    schema_version: Literal["1.0"]
    query_set_version: str
    seed: int
    review_method: str
    independent_legal_signoff: Literal[False]
    sealed_test_used_for_tuning: Literal[False]
    queries: list[RetrievalQuery] = Field(min_length=1)

    @model_validator(mode="after")
    def valid_retrieval_queries(self) -> RetrievalQuerySet:
        identifiers = [row.query_id for row in self.queries]
        if len(identifiers) != len(set(identifiers)):
            raise ValueError("retrieval query_id values must be unique")
        return self


class EmbeddingCandidateModelConfig(StrictModel):
    canonical_id: Literal["BAAI/bge-m3"]
    revision: str = Field(min_length=40, max_length=40)
    expected_dimension: Literal[1024]
    native_max_seq_length: Literal[8192]
    evaluation_max_seq_length: Literal[512]
    truncate_dim: None
    trust_remote_code: Literal[False]
    query_prefix: Literal[""]
    document_prefix: Literal[""]
    expected_architecture: Literal["XLMRobertaModel"]
    expected_torch_dtype: Literal["float32"]
    declared_license: str


class EmbeddingCandidateRuntimeConfig(StrictModel):
    runtime: Literal["latest"]
    device: Literal["cpu", "cuda"]
    cpu_threads: int = Field(gt=0)
    batch_size_cpu: int = Field(gt=0)
    batch_size_cuda: int = Field(gt=0)


class EmbeddingCandidateTextConfig(StrictModel):
    unicode_normalization: Literal["NFC"]
    newline: Literal["LF"]
    lowercase: Literal[False]
    include_metadata: Literal[False]


class EmbeddingCandidateWindowConfig(StrictModel):
    strategy: Literal["paragraph_sentence_token_v1"]
    overlap_tokens: int = Field(ge=0, lt=512)
    pooling: Literal["window_mean_v1"]


class EmbeddingCandidateEvaluationConfig(StrictModel):
    top_k: Literal[5]
    dev_queries: int = Field(gt=0)
    test_queries: int = Field(gt=0)
    queries_per_domain: int = Field(gt=0)
    test_execution_limit: Literal[1]
    query_warmup_runs: int = Field(gt=0)
    query_timing_runs: int = Field(gt=0)


class EmbeddingCandidatePromotionConfig(StrictModel):
    minimum_dev_recall_at_5_delta: float = Field(ge=0.0)
    minimum_dev_recall_at_1_delta_queries: int = Field(ge=0)
    minimum_dev_mrr_at_5_delta: float = Field(ge=0.0)
    minimum_test_recall_at_5_delta: float = Field(ge=0.0)
    minimum_test_mrr_at_5_delta: float = Field(ge=0.0)
    required_dated_version_accuracy: Literal[1.0]
    maximum_query_latency_ratio: float = Field(gt=0.0)
    maximum_full_corpus_minutes: float = Field(gt=0.0)
    maximum_peak_vram_bytes: int = Field(gt=0)
    deterministic_rebuild_required: Literal[True]
    tie_decision: Literal["KEEP_BASELINE"]


class EmbeddingCandidateInputContract(StrictModel):
    phase3_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    baseline_embedding_config_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    baseline_retrieval_gold_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    baseline_nodes_embedded_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    baseline_phase5_run_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    domain_taxonomy_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


class EmbeddingCandidateConfig(StrictModel):
    schema_version: Literal["1.0"]
    experiment_version: str
    seed: int
    candidate: EmbeddingCandidateModelConfig
    runtime: EmbeddingCandidateRuntimeConfig
    text: EmbeddingCandidateTextConfig
    windowing: EmbeddingCandidateWindowConfig
    evaluation: EmbeddingCandidateEvaluationConfig
    promotion: EmbeddingCandidatePromotionConfig
    input_contract: EmbeddingCandidateInputContract


class EmbeddingComparisonQuery(StrictModel):
    query_id: str = Field(pattern=r"^[a-z0-9_]+$")
    base_query_id: str = Field(pattern=r"^[a-z0-9_]+$")
    split: Literal["dev", "test"]
    text: str = Field(min_length=1)
    transformation: Literal["colloquial_paraphrase", "compressed_semantic"]
    review_status: Literal["approved"]
    reviewer: str
    notes: str


class EmbeddingComparisonQuerySet(StrictModel):
    schema_version: Literal["1.0"]
    query_set_version: str
    review_method: str
    independent_legal_signoff: Literal[False]
    sealed_test_used_for_tuning: Literal[False]
    queries: list[EmbeddingComparisonQuery] = Field(min_length=1)

    @model_validator(mode="after")
    def valid_comparison_queries(self) -> EmbeddingComparisonQuerySet:
        identifiers = [row.query_id for row in self.queries]
        if len(identifiers) != len(set(identifiers)):
            raise ValueError("embedding comparison query_id values must be unique")
        return self


class Neo4jArtifactSpec(StrictModel):
    path: str = Field(min_length=1)
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


class Neo4jImageSpec(StrictModel):
    repository: str = Field(min_length=1)
    version: str = Field(min_length=1)
    platform: str = Field(pattern=r"^[a-z0-9_]+/[a-z0-9_]+$")
    digest: str = Field(pattern=r"^sha256:[0-9a-f]{64}$")

    @property
    def immutable_reference(self) -> str:
        return f"{self.repository}@{self.digest}"


class Neo4jConnectionConfig(StrictModel):
    driver_version: str = Field(pattern=r"^[0-9]+\.[0-9]+\.[0-9]+$")
    uri_environment: str = Field(pattern=r"^[A-Z][A-Z0-9_]+$")
    user_environment: str = Field(pattern=r"^[A-Z][A-Z0-9_]+$")
    password_environment: str = Field(pattern=r"^[A-Z][A-Z0-9_]+$")
    database_environment: str = Field(pattern=r"^[A-Z][A-Z0-9_]+$")
    minimum_password_length: int = Field(ge=8)
    connection_timeout_seconds: float = Field(gt=0)
    transaction_timeout_seconds: float = Field(gt=0)


class Neo4jDockerConfig(StrictModel):
    compose_project: str = Field(pattern=r"^[a-z][a-z0-9_-]*$")
    service: str = Field(pattern=r"^[a-z][a-z0-9_-]*$")
    container_name: str = Field(pattern=r"^[a-z][a-z0-9_-]*$")
    volume_name: str = Field(pattern=r"^[a-z][a-z0-9_-]*$")
    image: Neo4jImageSpec
    heap_initial: str = Field(pattern=r"^[1-9][0-9]*[kKmMgG]$")
    heap_max: str = Field(pattern=r"^[1-9][0-9]*[kKmMgG]$")
    page_cache: str = Field(pattern=r"^[1-9][0-9]*[kKmMgG]$")


class Neo4jGraphSchema(StrictModel):
    node_types: list[str] = Field(min_length=1)
    relation_types: list[str] = Field(min_length=1)
    id_property: str = Field(pattern=r"^[A-Za-z_][A-Za-z0-9_]*$")
    node_type_property: str = Field(pattern=r"^[A-Za-z_][A-Za-z0-9_]*$")
    relation_type_property: str = Field(pattern=r"^[A-Za-z_][A-Za-z0-9_]*$")
    version_node_type: str
    article_node_type: str
    clause_node_type: str
    point_node_type: str
    document_node_type: str
    concept_node_type: str
    hierarchy_relation: str
    version_relation: str
    transition_relation: str

    @model_validator(mode="after")
    def valid_graph_schema(self) -> Neo4jGraphSchema:
        if len(self.node_types) != len(set(self.node_types)):
            raise ValueError("Neo4j node types must be unique")
        if len(self.relation_types) != len(set(self.relation_types)):
            raise ValueError("Neo4j relation types must be unique")
        required_nodes = {
            self.version_node_type,
            self.article_node_type,
            self.clause_node_type,
            self.point_node_type,
            self.document_node_type,
            self.concept_node_type,
        }
        if not required_nodes <= set(self.node_types):
            raise ValueError("Neo4j semantic node roles must belong to node_types")
        if {
            self.hierarchy_relation,
            self.version_relation,
            self.transition_relation,
        } - set(self.relation_types):
            raise ValueError("Neo4j structural relations must belong to relation_types")
        return self


class Neo4jPropertyPolicy(StrictModel):
    date_properties: dict[Literal["node", "relationship"], list[str]]
    structured_suffix: str = Field(pattern=r"^_[a-z][a-z0-9_]*$")
    omit_null: Literal[True]
    reject_non_finite: Literal[True]
    structured_detection: Literal["nested_or_mixed_json_v1"]


class Neo4jPropertyRoles(StrictModel):
    node_id: str = Field(pattern=r"^[A-Za-z_][A-Za-z0-9_]*$")
    node_type: str = Field(pattern=r"^[A-Za-z_][A-Za-z0-9_]*$")
    relationship_id: str = Field(pattern=r"^[A-Za-z_][A-Za-z0-9_]*$")
    relationship_type: str = Field(pattern=r"^[A-Za-z_][A-Za-z0-9_]*$")
    relationship_from_id: str = Field(pattern=r"^[A-Za-z_][A-Za-z0-9_]*$")
    relationship_to_id: str = Field(pattern=r"^[A-Za-z_][A-Za-z0-9_]*$")
    domain_labels: str = Field(pattern=r"^[A-Za-z_][A-Za-z0-9_]*$")
    temporal_status: str = Field(pattern=r"^[A-Za-z_][A-Za-z0-9_]*$")
    effective_from: str = Field(pattern=r"^[A-Za-z_][A-Za-z0-9_]*$")
    effective_to: str = Field(pattern=r"^[A-Za-z_][A-Za-z0-9_]*$")
    source_document: str = Field(pattern=r"^[A-Za-z_][A-Za-z0-9_]*$")


class Neo4jVectorIndexConfig(StrictModel):
    name: str = Field(pattern=r"^[A-Za-z_][A-Za-z0-9_]*$")
    label: str
    property: str = Field(pattern=r"^[A-Za-z_][A-Za-z0-9_]*$")
    similarity: Literal["cosine"]
    quantization_enabled: Literal[False]
    hnsw_m: int = Field(ge=1, le=512)
    hnsw_ef_construction: int = Field(ge=1, le=3200)
    online_timeout_seconds: int = Field(ge=1)
    poll_interval_seconds: float = Field(gt=0, le=10)


class LocalExactArtifactConfig(StrictModel):
    matrix_path: str = Field(min_length=1)
    row_index_path: str = Field(min_length=1)
    metadata_path: str = Field(min_length=1)
    manifest_path: str = Field(min_length=1)
    source_artifacts: list[str] = Field(min_length=1)
    dtype: Literal["<f4"]
    memory_order: Literal["C"]
    load_mode: Literal["mmap"]
    maximum_rows: int = Field(ge=1)
    maximum_matrix_bytes: int = Field(ge=1)
    maximum_load_seconds: float = Field(gt=0)
    retrieval_p95_max_seconds: float = Field(gt=0)

    @model_validator(mode="after")
    def unique_source_artifacts(self) -> LocalExactArtifactConfig:
        if len(self.source_artifacts) != len(set(self.source_artifacts)):
            raise ValueError("local exact source artifact roles must be unique")
        return self


class Neo4jRetrievalConfig(StrictModel):
    authoritative_backend: Literal["local_exact_vectorized"]
    conformance_oracle: Literal["neo4j_exact"]
    shadow_backend: Literal["neo4j_ann"]
    local_exact: LocalExactArtifactConfig
    candidate_k: list[int] = Field(min_length=1)
    top_k: int = Field(ge=1)
    dated_required_status: str = Field(min_length=1)
    undated_excluded_statuses: list[str]
    minimum_phase5_exact_recall_at_5: Literal[1.0]
    minimum_neo4j_exact_recall_at_5: Literal[1.0]
    minimum_ann_exact_recall_at_5: float = Field(ge=0, le=1)
    minimum_hits: int = Field(ge=1)
    minimum_hits_per_domain: int = Field(ge=1)
    sealed_execution_limit: Literal[1]

    @model_validator(mode="after")
    def valid_candidate_sweep(self) -> Neo4jRetrievalConfig:
        if self.candidate_k != sorted(set(self.candidate_k)):
            raise ValueError("candidate_k must be strictly increasing and unique")
        if self.candidate_k[0] < self.top_k:
            raise ValueError("candidate_k cannot be below top_k")
        return self


class Neo4jExpansionConfig(StrictModel):
    legal_relation_types: list[str] = Field(min_length=1)
    document_bridge_relation_types: list[str] = Field(min_length=1)
    hierarchy_depth: int = Field(ge=1, le=5)
    legal_hops: Literal[1]
    max_hierarchy_nodes: int = Field(ge=1)
    max_direct_legal_edges: int = Field(ge=1)
    max_document_bridge_edges: int = Field(ge=1)
    max_expanded_nodes: int = Field(ge=1)


class Neo4jPerformanceConfig(StrictModel):
    import_index_max_minutes: float = Field(gt=0)
    measured_query_runs: int = Field(ge=200)
    query_embedding_runs: int = Field(ge=200)
    concurrency: Literal[1]
    cypher_p95_max_seconds: float = Field(gt=0)
    warm_end_to_end_max_hours: float = Field(gt=0)


class Neo4jInputContract(StrictModel):
    phase3_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    required_phase5_status: Literal["TECHNICAL_PASS"]
    required_phase5_performance_status: Literal["PASS"]
    artifacts: dict[str, Neo4jArtifactSpec]


class Neo4jConfig(StrictModel):
    schema_version: Literal["1.0"]
    rule_version: str
    batch_size: int = Field(ge=500, le=1000)
    docker: Neo4jDockerConfig
    connection: Neo4jConnectionConfig
    graph: Neo4jGraphSchema
    properties: Neo4jPropertyPolicy
    property_roles: Neo4jPropertyRoles
    vector_index: Neo4jVectorIndexConfig
    retrieval: Neo4jRetrievalConfig
    expansion: Neo4jExpansionConfig
    performance: Neo4jPerformanceConfig
    input_contract: Neo4jInputContract

    @model_validator(mode="after")
    def valid_neo4j_contract(self) -> Neo4jConfig:
        node_types = set(self.graph.node_types)
        relation_types = set(self.graph.relation_types)
        if self.vector_index.label not in node_types:
            raise ValueError("vector index label must belong to graph node types")
        if set(self.expansion.legal_relation_types) - relation_types:
            raise ValueError("legal expansion relation is outside graph allowlist")
        if set(self.expansion.document_bridge_relation_types) - set(
            self.expansion.legal_relation_types
        ):
            raise ValueError("document bridge relation must also be a legal relation")
        if self.property_roles.node_id != self.graph.id_property:
            raise ValueError("node ID property role must match the graph schema")
        if self.property_roles.node_type != self.graph.node_type_property:
            raise ValueError("node type property role must match the graph schema")
        if self.property_roles.relationship_type != self.graph.relation_type_property:
            raise ValueError("relationship type property role must match the graph schema")
        if self.property_roles.relationship_id != self.graph.id_property:
            raise ValueError("relationship ID property role must match the graph schema")
        date_properties = set(self.properties.date_properties["node"])
        if {
            self.property_roles.effective_from,
            self.property_roles.effective_to,
        } - date_properties:
            raise ValueError("effective-date property roles must be native node dates")
        if set(self.retrieval.local_exact.source_artifacts) - set(
            self.input_contract.artifacts
        ):
            raise ValueError("local exact source artifact role is not hash-locked")
        return self


class Neo4jGraphFixture(StrictModel):
    fixture_id: str = Field(pattern=r"^[a-z0-9_]+$")
    split: Literal["dev", "test"]
    relation_type: str
    edge_id: str
    from_id: str
    to_id: str
    seed_dieu_id: str
    seed_owner_id: str
    seed_version_id: str
    seed_source_doc_name: str
    as_of_date: str | None
    traversal: Literal["direct_legal", "document_bridge"]
    expected_direction: Literal["incoming", "outgoing"]
    expected_temporal_ambiguities: list[str] = Field(default_factory=list)
    provenance: str = Field(min_length=1)
    structural_only: Literal[True]


class Neo4jGraphFixtureSet(StrictModel):
    schema_version: Literal["1.0"]
    fixture_set_version: str
    review_method: str
    independent_legal_signoff: Literal[False]
    fixtures: list[Neo4jGraphFixture] = Field(min_length=1)

    @model_validator(mode="after")
    def unique_graph_fixtures(self) -> Neo4jGraphFixtureSet:
        identifiers = [row.fixture_id for row in self.fixtures]
        if len(identifiers) != len(set(identifiers)):
            raise ValueError("Neo4j graph fixture IDs must be unique")
        return self
