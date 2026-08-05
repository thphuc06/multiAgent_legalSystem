"""Strict contracts for the isolated Phase 7.7 bounded legal-text specialist."""

from __future__ import annotations

import re
from typing import Annotated, Any, Literal

from pydantic import Field, model_validator

from legal_poc.models import StrictModel

SelfGradeVerdict = Literal["DU", "THIEU_LUAT", "LAC_DE", "THIEU_FACT"]

SpecialistAbstentionReason = Literal[
    "EVIDENCE_REJECTED",
    "EVIDENCE_ABSTAIN",
    "NUMERIC_ANSWER_REQUIRED",
    "UNKNOWN_CANDIDATE_ID",
    "UNGROUNDED_ARTICLE_MENTION",
    "MODEL_SCHEMA_INVALID",
    "REQUEST_BUDGET_EXCEEDED",
    "CHECKLIST_FAILED",
    "INCOMPLETE_BRANCH_COVERAGE",
    "CALCULATOR_UNREVIEWED",
    "CALCULATOR_THIEU_FACT",
]

SpecialistStatus = Literal["ANSWERED", "ABSTAIN"]


class SpecialistBudgets(StrictModel):
    max_reretrieve: Literal[2]
    max_relevance_grading_calls: Literal[3]
    max_conclude_calls: Literal[2]
    max_model_calls: Literal[5]


class SpecialistPromptConfig(StrictModel):
    version: str = Field(min_length=1)
    relevance_system: str = Field(min_length=1)
    relevance_instruction: str = Field(min_length=1)
    conclude_system: str = Field(min_length=1)
    conclude_instruction: str = Field(min_length=1)
    conclude_branch_instruction: str = Field(min_length=1)
    fact_mapping_system: str = Field(min_length=1)
    fact_mapping_instruction: str = Field(min_length=1)


class NumericFormulaRoute(StrictModel):
    """Patterns that together mean 'this question is asking for the AMOUNT
    of this specific data/labor_formulas.json formula' -- a numeric cue
    (mức/bao nhiêu/công thức/cách tính...) combined with a formula-
    identifying term, e.g. r'\\b(mức|bao\\s+nhiêu|công\\s+thức|cách\\s+
    tính).{0,30}trợ\\s+cấp\\s+thôi\\s+việc\\b'. Deliberately NOT just the
    formula's name alone, which would also match purely definitional
    questions like "Trợ cấp thôi việc là gì?"."""

    patterns: list[str] = Field(min_length=1)
    formula_id: str = Field(min_length=1)


class NumericCalculatorOverlayConfig(StrictModel):
    """Phase 7.9's own small config file
    (`poc/config/phase7_9_numeric_calculator_lao_dong.yaml`) -- kept
    separate from the sealed `phase7_7_specialist_lao_dong.yaml` so that
    file is never modified after sealing. `SpecialistRuntime` merges these
    routes onto a *copy* of the loaded Phase 7.7 checklist config only when
    `numeric_calculator_enabled=True`."""

    numeric_formula_routes: list[NumericFormulaRoute] = Field(min_length=1)


class DomainChecklistConfig(StrictModel):
    """Which C-1..C-5 checklist items (retrieval-aggregation-rules.md §1.2)
    are applicable for one domain, and the domain's numeric-boundary/relevance
    patterns. A future domain adds a new instance of this config, not new
    engine code."""

    domain: str = Field(min_length=1)
    root_doc_name: str = Field(min_length=1)
    c3_applicable: Literal[True]
    numeric_intent_patterns: list[str] = Field(min_length=1)
    # Which data/labor_formulas.json formula each numeric-intent question in
    # this domain should route to, if any. A question matching exactly one
    # route's patterns proceeds to retrieval/CONCLUDE and attempts that
    # route's formula_id; matching zero or 2+ routes is ambiguous/unrouted
    # and falls back to the immediate NUMERIC_ANSWER_REQUIRED abstention.
    # None (the default, and what every existing sealed config leaves it
    # as) reproduces today's behavior exactly: no calculator ever attempted.
    numeric_formula_routes: list[NumericFormulaRoute] | None = None
    lac_de_rewrite_suffix: str = Field(min_length=1)
    thieu_luat_exhausted_assumption_text: str = Field(min_length=1)
    lac_de_exhausted_assumption_text: str = Field(min_length=1)
    relevance_threshold: float = Field(ge=0, le=1)
    confidence_base: float = Field(ge=0, le=1)
    confidence_penalty_thieu_luat_exhausted: float = Field(ge=0, le=1)
    confidence_penalty_guidance_only: float = Field(ge=0, le=1)
    confidence_penalty_assumption_instead_of_fact: float = Field(ge=0, le=1)
    confidence_cap_lac_de_exhausted: float = Field(ge=0, le=1)
    confidence_floor: float = Field(ge=0, le=1)

    @model_validator(mode="after")
    def valid_confidence_bounds(self) -> DomainChecklistConfig:
        if self.confidence_floor > self.confidence_base:
            raise ValueError("confidence_floor cannot exceed confidence_base")
        if self.confidence_floor > self.confidence_cap_lac_de_exhausted:
            raise ValueError("confidence_floor cannot exceed the LAC_DE-exhausted cap")
        return self


_OWNER_ID_PATTERN = (
    r"^(dieu|khoan:dieu|diem:khoan:dieu):[a-z0-9đ_]+:[a-z0-9đ_]+:"
    r"[0-9]+[a-zđ]?(:[0-9]+[a-zđ]?)?(:[a-zđ])?$"
)


class OpenQuestion(StrictModel):
    """Exact Case File shape (`agent-orchestration-spec.md` §2). Fields are
    always constructed deterministically from a `FactBranchEntry`, never
    model-authored — same principle as citations never being model-authored."""

    tu_agent: Literal["specialist_lao_dong"]
    fact_key: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    cau_hoi: str = Field(min_length=1)
    vi_sao_hoi: str = Field(min_length=1)
    re_nhanh: Literal[True]


class FactBranchEntry(StrictModel):
    """One reviewed, catalog-driven fact-branch point. Never authored to fit
    a fixture: `provenance` records the real Điều/Khoản text that confirmed
    it (WP0 of `phase7_8-fact-branch-open-question-plan.md`)."""

    branch_id: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    owner_ids: list[str] = Field(min_length=1)
    fact_key: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    fact_values: list[str] = Field(min_length=2)
    cau_hoi: str = Field(min_length=1)
    vi_sao_hoi: str = Field(min_length=1)
    provenance: str = Field(min_length=1)

    @model_validator(mode="after")
    def valid_entry(self) -> FactBranchEntry:
        if len(self.owner_ids) != len(set(self.owner_ids)):
            raise ValueError("FactBranchEntry.owner_ids must be unique")
        for owner_id in self.owner_ids:
            if not re.match(_OWNER_ID_PATTERN, owner_id):
                raise ValueError(f"FactBranchEntry.owner_ids has an invalid id shape: {owner_id}")
        if len(self.fact_values) != len(set(self.fact_values)):
            raise ValueError("FactBranchEntry.fact_values must be unique")
        return self


class FactBranchCatalog(StrictModel):
    schema_version: Literal["1.0"]
    catalog_version: str = Field(min_length=1)
    review_method: str = Field(min_length=1)
    entries: list[FactBranchEntry] = Field(min_length=1)

    @model_validator(mode="after")
    def valid_catalog(self) -> FactBranchCatalog:
        branch_ids = [row.branch_id for row in self.entries]
        if len(branch_ids) != len(set(branch_ids)):
            raise ValueError("FactBranchCatalog.entries branch_id values must be unique")
        seen_owner_ids: set[str] = set()
        for entry in self.entries:
            overlap = seen_owner_ids & set(entry.owner_ids)
            if overlap:
                raise ValueError(
                    f"FactBranchCatalog entries must not share owner_ids: {sorted(overlap)}"
                )
            seen_owner_ids.update(entry.owner_ids)
        return self


class SpecialistGateConfig(StrictModel):
    minimum_dev_fixtures: int = Field(ge=18)
    minimum_negative_fixtures: int = Field(ge=12)
    sealed_fixtures: Literal[12]
    required_dev_accuracy: Literal[1.0]
    required_negative_accuracy: Literal[1.0]
    required_sealed_accuracy: Literal[1.0]
    required_fresh_stability: Literal[1.0]
    required_grounding_validity: Literal[1.0]
    sealed_execution_limit: Literal[1]


class SpecialistInputContract(StrictModel):
    phase7_5_r1_config_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    phase7_5_r1_gold_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    phase7_6_config_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    phase7_6_gold_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    phase7_6_final_report_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


class SpecialistConfig(StrictModel):
    schema_version: Literal["1.0"]
    rule_version: str = Field(min_length=1)
    seed: int
    generator_digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    budgets: SpecialistBudgets
    prompt: SpecialistPromptConfig
    checklist: DomainChecklistConfig
    gates: SpecialistGateConfig
    input_contract: SpecialistInputContract


class SpecialistInput(StrictModel):
    request_id: str = Field(pattern=r"^[a-z0-9][a-z0-9_.-]{0,127}$")
    question: str = Field(min_length=1)
    domain: str = Field(min_length=1)
    as_of_date: str | None = None
    facts: dict[str, str | bool | float | None] = Field(default_factory=dict)
    specialist_contract_hash: str = Field(pattern=r"^[0-9a-f]{64}$")

    @model_validator(mode="after")
    def valid_fact_keys(self) -> SpecialistInput:
        for key in self.facts:
            if not re.match(r"^[a-z][a-z0-9_]*$", key):
                raise ValueError(f"SpecialistInput.facts has an invalid key shape: {key}")
        return self


class ChecklistResult(StrictModel):
    c1_direct_provision: bool
    c2_temporal_version: bool
    c3_guidance_chain: bool | None
    c4_no_unresolved_amendment: bool
    c5_numeric_requires_calculator: bool


class RelevanceGrade(StrictModel):
    evidence_id: str = Field(pattern=r"^evidence_[0-9]{2}$")
    relevant: bool


class ConcludeDecision(StrictModel):
    # Regex-constrained so a model slip into a human-readable label (e.g.
    # "Điều 36 Khoản 2") fails schema validation immediately rather than
    # reaching the engine's own UNKNOWN_CANDIDATE_ID check — a real,
    # reproducible failure mode found during Phase 7.8 sealed testing
    # (phase7_8-completion-report.md §5).
    citations: list[Annotated[str, Field(pattern=r"^evidence_[0-9]{2}$")]] = Field(
        min_length=1, max_length=3
    )
    application: str = Field(min_length=1)
    conclusion: str = Field(min_length=1)
    assumptions: list[str] = Field(default_factory=list)
    # Only set when the engine is resolving a THIEU_FACT branch: one
    # conditional conclusion sentence per FactBranchEntry.fact_values, keyed
    # by that exact value. Absent otherwise. The engine (not the model)
    # composes the final SpecialistIssue.conclusion from this dict, in the
    # catalog's own fact_values order, so no branch is silently favored.
    branch_conclusions: dict[str, str] | None = None

    @model_validator(mode="after")
    def unique_citations(self) -> ConcludeDecision:
        if len(self.citations) != len(set(self.citations)):
            raise ValueError("citations must be unique")
        if self.branch_conclusions is not None:
            if not self.branch_conclusions:
                raise ValueError("branch_conclusions cannot be empty when present")
            if any(not text.strip() for text in self.branch_conclusions.values()):
                raise ValueError("branch_conclusions values cannot be blank")
        return self


class SpecialistIssue(StrictModel):
    issue: str = Field(min_length=1)
    citations: list[str] = Field(min_length=1, max_length=3)
    owner_ids: list[str] = Field(min_length=1, max_length=3)
    application: str = Field(min_length=1)
    conclusion: str = Field(min_length=1)
    confidence: float = Field(ge=0.05, le=0.9)
    assumptions: list[str]
    # {'tool': 'benefit_calculator', 'formula_id': ..., 'inputs': {...},
    # 'ket_qua': ...} when a calculator tool produced a number for this
    # issue (agent-orchestration-spec.md's target Issue.amounts shape).
    # None whenever no calculator was involved -- every existing issue.
    amounts: dict[str, Any] | None = None

    @model_validator(mode="after")
    def unique_citations(self) -> SpecialistIssue:
        if len(self.citations) != len(set(self.citations)):
            raise ValueError("citations must be unique")
        if len(self.citations) != len(self.owner_ids):
            raise ValueError("citations and owner_ids must align 1:1")
        return self


class SpecialistAttempt(StrictModel):
    attempt: int = Field(ge=1, le=3)
    query: str = Field(min_length=1)
    retrieval_run_id: str = Field(pattern=r"^[0-9a-f]{64}$")
    verification_run_id: str = Field(pattern=r"^[0-9a-f]{64}$")
    verification_status: Literal["VERIFIED", "REJECTED", "PASSTHROUGH_ABSTAIN"]
    verdict: SelfGradeVerdict | None
    checklist: ChecklistResult | None
    outcome: Literal["ACCEPT", "REWRITE", "ABSTAIN"]
    reason_code: str = Field(pattern=r"^[A-Z][A-Z0-9_]{1,63}$")


class SpecialistOutput(StrictModel):
    schema_version: Literal["1.0"]
    run_id: str = Field(pattern=r"^[0-9a-f]{64}$")
    result_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    specialist_contract_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    request: SpecialistInput
    status: SpecialistStatus
    issue: SpecialistIssue | None
    abstention_reason: SpecialistAbstentionReason | None
    verdict_trace: list[SelfGradeVerdict]
    open_question: OpenQuestion | None = None
    attempts: list[SpecialistAttempt] = Field(max_length=3)
    model_calls: int = Field(ge=0, le=5)
    tool_calls: int = Field(ge=0)
    budget_compliant: bool
    total_latency_ms: float = Field(ge=0)

    @model_validator(mode="after")
    def valid_output_state(self) -> SpecialistOutput:
        if self.status == "ANSWERED":
            if self.issue is None or self.abstention_reason is not None:
                raise ValueError("ANSWERED requires an issue and no abstention reason")
        elif self.issue is not None or self.abstention_reason is None:
            raise ValueError("ABSTAIN requires a reason and no issue")
        if self.run_id != self.result_sha256:
            raise ValueError("run_id and result_sha256 must match")
        if self.request.specialist_contract_hash != self.specialist_contract_hash:
            raise ValueError("input and runtime specialist contract hashes must match")
        if self.open_question is not None:
            if self.status != "ANSWERED" or self.issue is None:
                raise ValueError("open_question requires an ANSWERED status with an issue")
            if not any(self.open_question.fact_key in row for row in self.issue.assumptions):
                raise ValueError(
                    "a THIEU_FACT opinion must disclose the missing fact_key in assumptions"
                )
        return self


class SpecialistGoldFixture(StrictModel):
    fixture_id: str = Field(pattern=r"^[a-z0-9_]+$")
    split: Literal["dev", "negative", "sealed"]
    domain: Literal["lao_dong"]
    question: str = Field(min_length=1)
    as_of_date: str | None = None
    facts: dict[str, str | bool | float | None] = Field(default_factory=dict)
    corruption: str = Field(default="none", min_length=1)
    expected_status: SpecialistStatus
    expected_verdict_path: list[SelfGradeVerdict] = Field(default_factory=list)
    expected_abstention_reason: SpecialistAbstentionReason | None = None
    expected_owner_id: str | None = None
    # Which FactBranchEntry.branch_id must fire; None means no branch may
    # fire. The catalog (not this fixture) is the source of truth for the
    # question/fact_key text the eval harness cross-checks against.
    expected_branch_id: str | None = None
    accept_grounding_abstention: bool = False
    provenance: str = Field(min_length=1)
    review_status: Literal["approved"]
    reviewer: str = Field(min_length=1)
    notes: str = Field(min_length=1)

    @model_validator(mode="after")
    def valid_fixture_contract(self) -> SpecialistGoldFixture:
        if self.expected_status == "ABSTAIN" and (
            self.expected_owner_id is not None or self.expected_abstention_reason is None
        ):
            raise ValueError(
                "ABSTAIN fixtures require expected_abstention_reason and no owner_id"
            )
        if self.expected_status == "ANSWERED" and self.expected_abstention_reason is not None:
            raise ValueError("ANSWERED fixtures cannot set expected_abstention_reason")
        if self.expected_branch_id is not None:
            if self.expected_status != "ANSWERED":
                raise ValueError("expected_branch_id requires expected_status ANSWERED")
            if (
                self.expected_verdict_path
                and self.expected_verdict_path[-1] != "THIEU_FACT"
            ):
                raise ValueError(
                    "expected_branch_id requires the verdict path to end in THIEU_FACT"
                )
        return self


class SpecialistGoldFixtureSet(StrictModel):
    schema_version: Literal["1.0"]
    fixture_set_version: str = Field(min_length=1)
    seed: int
    review_method: str = Field(min_length=1)
    independent_legal_signoff: Literal[False]
    sealed_used_for_tuning: Literal[False]
    fixtures: list[SpecialistGoldFixture] = Field(min_length=1)

    @model_validator(mode="after")
    def valid_fixture_set(self) -> SpecialistGoldFixtureSet:
        identifiers = [row.fixture_id for row in self.fixtures]
        if len(identifiers) != len(set(identifiers)):
            raise ValueError("Phase 7.7 gold fixture_id values must be unique")
        return self
