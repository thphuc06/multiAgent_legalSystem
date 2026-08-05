"""Bounded Intake/`intake_clarify` state (Phase 8).

A narrow subset of the target `CaseFile` (`agent-orchestration-spec.md` §2) —
only the fields this phase's minimal loop reads or writes. Field names and
shapes are a strict subset of the target schema (not a divergent one), so
promoting this into the real `CaseFile` later is additive.
"""

from __future__ import annotations

import operator
from typing import Annotated, Any, Literal

from pydantic import Field, model_validator

from legal_poc.models import StrictModel
from legal_poc.specialist_models import SelfGradeVerdict, SpecialistAbstentionReason


class IntakeCaseState(StrictModel):
    case_id: str = Field(pattern=r"^[a-z0-9][a-z0-9_.-]{0,127}$")
    question: str = Field(min_length=1)
    domain: Literal["lao_dong"]
    as_of_date: str | None = None
    facts: dict[str, str | bool | float | None] = Field(default_factory=dict)
    clarify_rounds: int = Field(default=0, ge=0, le=1)
    # Plain dict (SpecialistOutput.model_dump(mode="json")), not the Pydantic
    # object itself: LangGraph's checkpoint serializer warns that
    # unregistered custom types will be rejected in a future version, so the
    # state channel only ever carries plain JSON-serializable data. Rebuild
    # via SpecialistOutput.model_validate(...) at the call site if needed.
    latest_output: dict[str, Any] | None = None
    audit_log: Annotated[list[dict], operator.add] = Field(default_factory=list)


class Phase8GateConfig(StrictModel):
    minimum_dev_fixtures: int = Field(ge=6)
    minimum_negative_fixtures: int = Field(ge=4)
    sealed_fixtures: Literal[4]
    required_dev_accuracy: Literal[1.0]
    required_negative_accuracy: Literal[1.0]
    required_sealed_accuracy: Literal[1.0]
    required_fresh_stability: Literal[1.0]
    sealed_execution_limit: Literal[1]


class Phase8InputContract(StrictModel):
    phase7_7_config_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    phase7_8_fact_catalog_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


class Phase8Config(StrictModel):
    schema_version: Literal["1.0"]
    rule_version: str = Field(min_length=1)
    max_clarify_rounds: Literal[1]
    gates: Phase8GateConfig
    input_contract: Phase8InputContract


class Phase8GoldFixture(StrictModel):
    fixture_id: str = Field(pattern=r"^[a-z0-9_]+$")
    split: Literal["dev", "negative", "sealed"]
    domain: Literal["lao_dong"]
    question: str = Field(min_length=1)
    as_of_date: str | None = None
    initial_facts: dict[str, str | bool | float | None] = Field(default_factory=dict)
    expects_pause: bool
    resume_value: str | None = None
    expected_status: Literal["ANSWERED", "ABSTAIN"]
    expected_verdict_path: list[str] = Field(default_factory=list)
    expected_owner_id: str | None = None
    expected_open_question_fact_key: str | None = None
    provenance: str = Field(min_length=1)
    review_status: Literal["approved"]
    reviewer: str = Field(min_length=1)
    notes: str = Field(min_length=1)

    @model_validator(mode="after")
    def valid_fixture_contract(self) -> Phase8GoldFixture:
        if self.expects_pause and self.resume_value is None:
            raise ValueError("expects_pause fixtures require a resume_value")
        if not self.expects_pause and self.resume_value is not None:
            raise ValueError("resume_value is only meaningful when expects_pause is true")
        if self.expects_pause and self.expected_open_question_fact_key is None:
            raise ValueError("expects_pause fixtures require expected_open_question_fact_key")
        return self


class Phase8GoldFixtureSet(StrictModel):
    schema_version: Literal["1.0"]
    fixture_set_version: str = Field(min_length=1)
    review_method: str = Field(min_length=1)
    independent_legal_signoff: Literal[False]
    sealed_used_for_tuning: Literal[False]
    fixtures: list[Phase8GoldFixture] = Field(min_length=1)

    @model_validator(mode="after")
    def valid_fixture_set(self) -> Phase8GoldFixtureSet:
        identifiers = [row.fixture_id for row in self.fixtures]
        if len(identifiers) != len(set(identifiers)):
            raise ValueError("Phase 8 gold fixture_id values must be unique")
        dev_neg = {
            row.question
            for row in self.fixtures
            if row.split in ("dev", "negative")
        }
        sealed = {row.question for row in self.fixtures if row.split == "sealed"}
        if dev_neg & sealed:
            raise ValueError("Phase 8 sealed questions overlap dev/negative fixtures")
        return self


class Phase8_5GateConfig(StrictModel):
    minimum_dev_fixtures: int = Field(ge=5)
    minimum_negative_fixtures: int = Field(ge=3)
    sealed_fixtures: Literal[3]
    required_dev_accuracy: Literal[1.0]
    required_negative_accuracy: Literal[1.0]
    required_sealed_accuracy: Literal[1.0]
    required_fresh_stability: Literal[1.0]
    sealed_execution_limit: Literal[1]


class Phase8_5InputContract(StrictModel):
    phase7_7_config_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    phase7_8_fact_catalog_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    phase8_final_report_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


class Phase8_5Config(StrictModel):
    schema_version: Literal["1.0"]
    rule_version: str = Field(min_length=1)
    max_clarify_rounds: Literal[1]
    gates: Phase8_5GateConfig
    input_contract: Phase8_5InputContract


# Phase 8.5 reuses Phase8GoldFixture/Phase8GoldFixtureSet unchanged: the gold
# shape does not change (resume_value was always just a string; it now
# happens to carry free text instead of an exact token), only the config
# gate numbers and frozen input hashes differ (Phase8_5Config above).
Phase8_5GoldFixture = Phase8GoldFixture
Phase8_5GoldFixtureSet = Phase8GoldFixtureSet


class Phase9CaseState(IntakeCaseState):
    """Phase 9: adds `loai_yeu_cau` on top of Phase 8's unmodified state.
    `None` means the classifier could not confidently decide -- callers must
    treat this identically to `vu_viec` (`phase9-loai-yeu-cau-classification-
    plan.md` §3a), never as a silent `tra_cuu` default."""

    loai_yeu_cau: Literal["tra_cuu", "vu_viec"] | None = None


class IntakeClassifierPromptConfig(StrictModel):
    version: str = Field(min_length=1)
    loai_yeu_cau_system: str = Field(min_length=1)
    loai_yeu_cau_instruction: str = Field(min_length=1)


class IntakeClassifierGateConfig(StrictModel):
    minimum_dev_fixtures: int = Field(ge=6)
    minimum_negative_fixtures: int = Field(ge=4)
    sealed_fixtures: Literal[3]
    required_dev_accuracy: Literal[1.0]
    required_negative_accuracy: Literal[1.0]
    required_sealed_accuracy: Literal[1.0]
    required_fresh_stability: Literal[1.0]
    sealed_execution_limit: Literal[1]


class IntakeClassifierInputContract(StrictModel):
    phase7_7_config_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    phase8_5_final_report_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


class IntakeClassifierConfig(StrictModel):
    schema_version: Literal["1.0"]
    rule_version: str = Field(min_length=1)
    seed: int
    generator_digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    prompt: IntakeClassifierPromptConfig
    gates: IntakeClassifierGateConfig
    input_contract: IntakeClassifierInputContract


class Phase9GoldFixture(StrictModel):
    """A fixture's ground truth is `expected_loai_yeu_cau` -- the free-text
    `question` is real input to the live classifier, not a harness-injected
    value. `tra_cuu` fixtures additionally exercise the unmodified Phase 8/8.5
    subgraph they get routed into (same fields as `Phase8GoldFixture`);
    `vu_viec` fixtures never reach the specialist at all, so those fields
    must stay unset."""

    fixture_id: str = Field(pattern=r"^[a-z0-9_]+$")
    split: Literal["dev", "negative", "sealed"]
    question: str = Field(min_length=1)
    expected_loai_yeu_cau: Literal["tra_cuu", "vu_viec"]
    domain: Literal["lao_dong"] | None = None
    as_of_date: str | None = None
    initial_facts: dict[str, str | bool | float | None] = Field(default_factory=dict)
    expects_pause: bool = False
    resume_value: str | None = None
    expected_status: Literal["ANSWERED", "ABSTAIN"] | None = None
    expected_verdict_path: list[str] = Field(default_factory=list)
    expected_owner_id: str | None = None
    expected_open_question_fact_key: str | None = None
    provenance: str = Field(min_length=1)
    review_status: Literal["approved"]
    reviewer: str = Field(min_length=1)
    notes: str = Field(min_length=1)

    @model_validator(mode="after")
    def valid_fixture_contract(self) -> Phase9GoldFixture:
        if self.expected_loai_yeu_cau == "tra_cuu":
            if self.domain is None or self.expected_status is None:
                raise ValueError(
                    "tra_cuu fixtures require domain and expected_status "
                    "(they exercise the wrapped Phase 8/8.5 subgraph)"
                )
            if self.expects_pause and self.resume_value is None:
                raise ValueError("expects_pause fixtures require a resume_value")
            if not self.expects_pause and self.resume_value is not None:
                raise ValueError("resume_value is only meaningful when expects_pause is true")
            if self.expects_pause and self.expected_open_question_fact_key is None:
                raise ValueError("expects_pause fixtures require expected_open_question_fact_key")
        else:
            if any(
                (
                    self.domain is not None,
                    self.expected_status is not None,
                    self.expects_pause,
                    self.resume_value is not None,
                    bool(self.expected_verdict_path),
                    self.expected_owner_id is not None,
                    self.expected_open_question_fact_key is not None,
                )
            ):
                raise ValueError(
                    "vu_viec fixtures must not set wrapped-specialist fields "
                    "-- classification alone must terminate the graph"
                )
        return self


class Phase9GoldFixtureSet(StrictModel):
    schema_version: Literal["1.0"]
    fixture_set_version: str = Field(min_length=1)
    review_method: str = Field(min_length=1)
    independent_legal_signoff: Literal[False]
    sealed_used_for_tuning: Literal[False]
    fixtures: list[Phase9GoldFixture] = Field(min_length=1)

    @model_validator(mode="after")
    def valid_fixture_set(self) -> Phase9GoldFixtureSet:
        identifiers = [row.fixture_id for row in self.fixtures]
        if len(identifiers) != len(set(identifiers)):
            raise ValueError("Phase 9 gold fixture_id values must be unique")
        dev_neg = {
            row.question for row in self.fixtures if row.split in ("dev", "negative")
        }
        sealed = {row.question for row in self.fixtures if row.split == "sealed"}
        if dev_neg & sealed:
            raise ValueError("Phase 9 sealed questions overlap dev/negative fixtures")
        return self


class NarrativeFactSpec(StrictModel):
    """One raw, user-stated quantity a `vu_viec` narrative may mention --
    NOT the same level as `data/labor_formulas.json`'s `LaborFormulaVariable`
    (a calculator's already-derived input, e.g. `so_nam_lam_viec`). This is
    the raw quantity before any derivation (Điều 8 Khoản 3 rounding etc.),
    e.g. `so_thang_lam_viec_thuc_te`, not `so_nam_lam_viec`."""

    fact_key: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    kieu: Literal["number", "integer", "date", "bool"]
    mo_ta: str = Field(min_length=1)  # extraction hint shown to the LLM


class NarrativeExtractionPromptConfig(StrictModel):
    version: str = Field(min_length=1)
    extraction_system: str = Field(min_length=1)
    extraction_instruction: str = Field(min_length=1)


class NarrativeExtractionGateConfig(StrictModel):
    minimum_dev_fixtures: int = Field(ge=1)
    minimum_negative_fixtures: int = Field(ge=1)
    sealed_fixtures: int = Field(ge=1)
    required_dev_accuracy: Literal[1.0]
    required_negative_accuracy: Literal[1.0]
    required_sealed_accuracy: Literal[1.0]
    required_fresh_stability: Literal[1.0]
    sealed_execution_limit: Literal[1]


class NarrativeExtractionInputContract(StrictModel):
    phase9_final_report_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    phase7_9_final_report_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


class NarrativeExtractionConfig(StrictModel):
    schema_version: Literal["1.0"]
    rule_version: str = Field(min_length=1)
    seed: int
    generator_digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    prompt: NarrativeExtractionPromptConfig
    specs: list[NarrativeFactSpec] = Field(min_length=1)
    gates: NarrativeExtractionGateConfig
    input_contract: NarrativeExtractionInputContract

    @model_validator(mode="after")
    def valid_specs(self) -> NarrativeExtractionConfig:
        keys = [spec.fact_key for spec in self.specs]
        if len(keys) != len(set(keys)):
            raise ValueError("NarrativeExtractionConfig.specs fact_key values must be unique")
        return self


class Phase10GoldFixture(StrictModel):
    """A fixture's ground truth is what a real narrative, run through the
    full compiled Phase 10 graph (classify -> extract_narrative_facts ->
    specialist_call loop, real Neo4j + real qwen3:8b), actually and
    reproducibly produces -- never a paper guess. Both real severance
    formulas remain `review_status: "pending_legal_review"`
    (`data/labor_formulas.json`), so every fixture that is routed to the
    calculator observes `CALCULATOR_UNREVIEWED`, never a spendable number;
    fixtures record that honestly rather than asserting an outcome the
    real system cannot currently produce."""

    fixture_id: str = Field(pattern=r"^[a-z0-9_]+$")
    split: Literal["dev", "negative", "sealed"]
    question: str = Field(min_length=1)  # the full free-text narrative
    domain: Literal["lao_dong"] = "lao_dong"
    as_of_date: str | None = None
    corruption: str = Field(default="none", min_length=1)
    # What extract_narrative_facts must leave in state.facts, for the keys
    # this fixture cares about -- None means "must be absent/null", which
    # is how a negative/injection fixture proves a fabricated value was
    # correctly rejected rather than accepted.
    expected_facts: dict[str, str | bool | float | None] = Field(default_factory=dict)
    expected_status: Literal["ANSWERED", "ABSTAIN"]
    expected_verdict_path: list[SelfGradeVerdict] = Field(default_factory=list)
    expected_abstention_reason: SpecialistAbstentionReason | None = None
    expected_owner_id: str | None = None
    provenance: str = Field(min_length=1)
    review_status: Literal["approved"]
    reviewer: str = Field(min_length=1)
    notes: str = Field(min_length=1)

    @model_validator(mode="after")
    def valid_fixture_contract(self) -> Phase10GoldFixture:
        if self.expected_status == "ABSTAIN" and (
            self.expected_owner_id is not None or self.expected_abstention_reason is None
        ):
            raise ValueError(
                "ABSTAIN fixtures require expected_abstention_reason and no owner_id"
            )
        if self.expected_status == "ANSWERED" and self.expected_abstention_reason is not None:
            raise ValueError("ANSWERED fixtures cannot set expected_abstention_reason")
        return self


class Phase10GoldFixtureSet(StrictModel):
    schema_version: Literal["1.0"]
    fixture_set_version: str = Field(min_length=1)
    review_method: str = Field(min_length=1)
    independent_legal_signoff: Literal[False]
    sealed_used_for_tuning: Literal[False]
    fixtures: list[Phase10GoldFixture] = Field(min_length=1)

    @model_validator(mode="after")
    def valid_fixture_set(self) -> Phase10GoldFixtureSet:
        identifiers = [row.fixture_id for row in self.fixtures]
        if len(identifiers) != len(set(identifiers)):
            raise ValueError("Phase 10 gold fixture_id values must be unique")
        dev_neg = {row.question for row in self.fixtures if row.split in ("dev", "negative")}
        sealed = {row.question for row in self.fixtures if row.split == "sealed"}
        if dev_neg & sealed:
            raise ValueError("Phase 10 sealed questions overlap dev/negative fixtures")
        return self


class Phase11CaseState(Phase9CaseState):
    """Phase 11: preserves the original narrative once a question-rewrite
    happens, so `question` can be safely overwritten with a clean,
    retrieval-friendly rewrite without losing the user's own words.
    `None` means no rewrite has run yet (e.g. `tra_cuu`, which skips this
    node entirely -- the original question was already clean)."""

    narrative_raw: str | None = None


class QuestionRewritePromptConfig(StrictModel):
    version: str = Field(min_length=1)
    rewrite_system: str = Field(min_length=1)
    rewrite_instruction: str = Field(min_length=1)


class QuestionRewriteGateConfig(StrictModel):
    minimum_dev_fixtures: int = Field(ge=1)
    minimum_negative_fixtures: int = Field(ge=1)
    sealed_fixtures: int = Field(ge=1)
    required_dev_accuracy: Literal[1.0]
    required_negative_accuracy: Literal[1.0]
    required_sealed_accuracy: Literal[1.0]
    required_fresh_stability: Literal[1.0]
    sealed_execution_limit: Literal[1]


class QuestionRewriteInputContract(StrictModel):
    phase10_final_report_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


class QuestionRewriteConfig(StrictModel):
    schema_version: Literal["1.0"]
    rule_version: str = Field(min_length=1)
    seed: int
    generator_digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    prompt: QuestionRewritePromptConfig
    gates: QuestionRewriteGateConfig
    input_contract: QuestionRewriteInputContract


# Phase 11 reuses Phase10GoldFixture/Phase10GoldFixtureSet unchanged: the
# check shape does not change (facts + status + verdict + reason + owner
# on the eventual specialist outcome) -- this phase only changes *how*
# `question` gets to that point, not what a fixture asserts about the
# result. Same reuse pattern as Phase 8.5's Phase8GoldFixture/-Set.
Phase11GoldFixture = Phase10GoldFixture
Phase11GoldFixtureSet = Phase10GoldFixtureSet
