"""Phase 12 Case File context models.

This module is intentionally additive: Phase 11's frozen
``intake_models.py`` remains byte-for-byte unchanged.  The types below are
the bounded Intake-owned slice of the target Case File from
``document/agent-orchestration-spec.md`` §2, plus Phase 12's own config and
evaluation contracts.
"""

from __future__ import annotations

import datetime
import re
from typing import Literal

from pydantic import Field, field_validator, model_validator

from legal_poc.intake_models import Phase11CaseState
from legal_poc.models import StrictModel

IntakeErrorCode = Literal[
    "loai_yeu_cau_unresolved",
    "missing_narrative_raw",
    "missing_question_of_user",
    "missing_as_of_dates",
    "missing_tu_van",
    "missing_party_for_vu_viec",
]


def _validate_iso_date(value: str) -> str:
    try:
        parsed = datetime.date.fromisoformat(value)
    except ValueError as error:
        raise ValueError("date must be a real ISO YYYY-MM-DD value") from error
    if parsed.isoformat() != value:
        raise ValueError("date must use canonical ISO YYYY-MM-DD form")
    return value


class Party(StrictModel):
    role: str = Field(pattern=r"^[a-z][a-z0-9_]{0,63}$")
    la_user: bool = False
    mo_ta: str = Field(default="", max_length=500)


class TimelineEvent(StrictModel):
    date: str | None
    event: str = Field(min_length=1, max_length=1_000)

    @field_validator("date")
    @classmethod
    def valid_date(cls, value: str | None) -> str | None:
        return None if value is None else _validate_iso_date(value)


class AsOfDates(StrictModel):
    su_viec: str | None
    tu_van: str

    @field_validator("su_viec")
    @classmethod
    def valid_su_viec(cls, value: str | None) -> str | None:
        return None if value is None else _validate_iso_date(value)

    @field_validator("tu_van")
    @classmethod
    def valid_tu_van(cls, value: str) -> str:
        return _validate_iso_date(value)


class CaseContextExtraction(StrictModel):
    """Validated, source-anchored output of the Phase 12 extractor."""

    parties: list[Party] = Field(default_factory=list)
    timeline: list[TimelineEvent] = Field(default_factory=list)
    su_viec: str | None = None

    @model_validator(mode="after")
    def primary_date_belongs_to_timeline(self) -> CaseContextExtraction:
        dated_events = {row.date for row in self.timeline if row.date is not None}
        if self.su_viec is not None and self.su_viec not in dated_events:
            raise ValueError("su_viec must identify a validated dated timeline event")
        return self


class Phase12CaseState(Phase11CaseState):
    """Bounded Case File promotion layered on Phase 11's frozen state."""

    consultation_date: str
    parties: list[Party] = Field(default_factory=list)
    timeline: list[TimelineEvent] = Field(default_factory=list)
    extracted_su_viec: str | None = None
    classification_resolved: bool | None = None
    question_of_user: str = ""
    as_of_dates: AsOfDates | None = None
    intake_ready: bool = False
    intake_errors: list[IntakeErrorCode] = Field(default_factory=list)

    @field_validator("consultation_date", "extracted_su_viec")
    @classmethod
    def valid_state_dates(cls, value: str | None) -> str | None:
        return None if value is None else _validate_iso_date(value)


class CaseContextPromptConfig(StrictModel):
    version: str = Field(min_length=1)
    extraction_system: str = Field(min_length=1)
    extraction_instruction: str = Field(min_length=1)


class CaseContextGateConfig(StrictModel):
    minimum_dev_fixtures: int = Field(ge=3)
    minimum_negative_fixtures: int = Field(ge=3)
    sealed_fixtures: int = Field(ge=3)
    required_dev_accuracy: Literal[1.0]
    required_negative_accuracy: Literal[1.0]
    required_sealed_accuracy: Literal[1.0]
    required_fresh_stability: Literal[1.0]
    sealed_execution_limit: Literal[1]


class CaseContextInputContract(StrictModel):
    phase11_run_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    phase11_dev_freeze_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


class CaseContextConfig(StrictModel):
    schema_version: Literal["1.0"]
    rule_version: str = Field(min_length=1)
    seed: int
    generator_model: Literal["qwen3:8b"]
    generator_digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    max_parties: int = Field(ge=1, le=12)
    max_timeline_events: int = Field(ge=1, le=20)
    allowed_party_roles: list[str] = Field(min_length=1)
    prompt: CaseContextPromptConfig
    gates: CaseContextGateConfig
    input_contract: CaseContextInputContract

    @field_validator("allowed_party_roles")
    @classmethod
    def valid_roles(cls, values: list[str]) -> list[str]:
        if len(values) != len(set(values)):
            raise ValueError("allowed_party_roles values must be unique")
        for value in values:
            if re.fullmatch(r"[a-z][a-z0-9_]{0,63}", value) is None:
                raise ValueError("allowed_party_roles must be lowercase snake_case")
        return values


class Phase12GoldFixture(StrictModel):
    fixture_id: str = Field(pattern=r"^[a-z0-9_]+$")
    split: Literal["dev", "negative", "sealed"]
    question: str = Field(min_length=1)
    consultation_date: str
    expected_loai_yeu_cau: Literal["tra_cuu", "vu_viec"] | None
    expected_party_roles: list[str] = Field(default_factory=list)
    expected_user_party_roles: list[str] = Field(default_factory=list)
    expected_party_anchors: dict[str, list[str]] = Field(default_factory=dict)
    minimum_timeline_events: int = Field(default=0, ge=0)
    maximum_timeline_events: int | None = Field(default=None, ge=0)
    required_timeline_dates: list[str] = Field(default_factory=list)
    allowed_timeline_dates: list[str] = Field(default_factory=list)
    required_timeline_anchors: list[str] = Field(default_factory=list)
    forbidden_context_terms: list[str] = Field(default_factory=list)
    expected_as_of_dates: AsOfDates
    expected_as_of_date: str
    expected_question_of_user: str | None = None
    expected_intake_ready: bool
    expected_intake_errors: list[IntakeErrorCode] = Field(default_factory=list)
    provenance: str = Field(min_length=1)
    review_status: Literal["approved"]
    reviewer: str = Field(min_length=1)
    notes: str = Field(min_length=1)

    @field_validator("consultation_date", "expected_as_of_date")
    @classmethod
    def valid_fixture_dates(cls, value: str) -> str:
        return _validate_iso_date(value)

    @field_validator("required_timeline_dates", "allowed_timeline_dates")
    @classmethod
    def valid_timeline_dates(cls, values: list[str]) -> list[str]:
        if len(values) != len(set(values)):
            raise ValueError("timeline date expectations must be unique")
        return [_validate_iso_date(value) for value in values]

    @model_validator(mode="after")
    def valid_expected_contract(self) -> Phase12GoldFixture:
        if self.expected_as_of_dates.tu_van != self.consultation_date:
            raise ValueError("expected as_of_dates.tu_van must equal consultation_date")
        expected_effective = (
            self.expected_as_of_dates.su_viec or self.expected_as_of_dates.tu_van
        )
        if self.expected_as_of_date != expected_effective:
            raise ValueError("expected_as_of_date must be su_viec or fall back to tu_van")
        if self.expected_intake_ready and self.expected_intake_errors:
            raise ValueError("ready fixtures cannot expect intake errors")
        if not self.expected_intake_ready and not self.expected_intake_errors:
            raise ValueError("blocked fixtures must name at least one intake error")
        if not set(self.expected_user_party_roles).issubset(
            set(self.expected_party_roles)
        ):
            raise ValueError("expected user roles must be a subset of party roles")
        if len(self.expected_party_roles) != len(set(self.expected_party_roles)):
            raise ValueError("expected party roles must be unique")
        if len(self.expected_user_party_roles) != len(
            set(self.expected_user_party_roles)
        ):
            raise ValueError("expected user party roles must be unique")
        if not set(self.expected_party_anchors).issubset(
            set(self.expected_party_roles)
        ):
            raise ValueError("party anchor roles must be expected party roles")
        if any(
            not anchors or any(not anchor.strip() for anchor in anchors)
            for anchors in self.expected_party_anchors.values()
        ):
            raise ValueError("party anchor lists must contain non-empty terms")
        if any(not anchor.strip() for anchor in self.required_timeline_anchors):
            raise ValueError("timeline anchors must be non-empty")
        if (
            self.maximum_timeline_events is not None
            and self.maximum_timeline_events < self.minimum_timeline_events
        ):
            raise ValueError("maximum_timeline_events cannot be below the minimum")
        if not set(self.required_timeline_dates).issubset(
            set(self.allowed_timeline_dates)
        ):
            raise ValueError("required timeline dates must also be allowed")
        if self.expected_loai_yeu_cau == "tra_cuu" and (
            self.expected_party_roles
            or self.expected_party_anchors
            or self.minimum_timeline_events
            or self.required_timeline_dates
            or self.allowed_timeline_dates
            or self.required_timeline_anchors
        ):
            raise ValueError("tra_cuu fast-path fixtures must not expect parties/timeline")
        return self


class Phase12GoldFixtureSet(StrictModel):
    schema_version: Literal["1.0"]
    fixture_set_version: str = Field(min_length=1)
    review_method: str = Field(min_length=1)
    independent_legal_signoff: Literal[False]
    sealed_used_for_tuning: Literal[False]
    fixtures: list[Phase12GoldFixture] = Field(min_length=1)

    @model_validator(mode="after")
    def valid_fixture_set(self) -> Phase12GoldFixtureSet:
        identifiers = [row.fixture_id for row in self.fixtures]
        if len(identifiers) != len(set(identifiers)):
            raise ValueError("Phase 12 fixture_id values must be unique")
        dev_negative = {
            row.question for row in self.fixtures if row.split in ("dev", "negative")
        }
        sealed = {row.question for row in self.fixtures if row.split == "sealed"}
        if dev_negative & sealed:
            raise ValueError("Phase 12 sealed questions overlap dev/negative fixtures")
        return self


class Phase12GoldManifest(StrictModel):
    schema_version: Literal["1.0"]
    fixture_set_version: str = Field(min_length=1)
    gold_path: str = Field(min_length=1)
    gold_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    context_config_path: str = Field(min_length=1)
    context_config_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    fixture_count: int = Field(ge=1)
    dev_fixture_count: int = Field(ge=1)
    negative_fixture_count: int = Field(ge=1)
    sealed_fixture_count: int = Field(ge=1)
    domain: Literal["lao_dong"]
    sealed_used_for_tuning: Literal[False]
    sealed_question_overlap_with_dev_or_negative: Literal[0]
    independent_legal_signoff: Literal[False]
    review_method: str = Field(min_length=1)
    claim_ceiling: Literal["TECHNICAL_EVALUATION_ONLY"]
