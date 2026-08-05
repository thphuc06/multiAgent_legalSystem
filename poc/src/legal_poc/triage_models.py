"""Phase 14 isolated multi-label Triage / Router & Emergency Detection models.

Additive on top of Phase 13's ``Phase13CaseState`` contract.
Never edits Phase 8-13 modules.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import Field, model_validator

from legal_poc.models import StrictModel
from legal_poc.sufficiency_models import Phase13CaseState

MucLienQuan = Literal["cao", "trung_binh", "thap"]
EmergencyLevel = Literal["HIGH", "CRITICAL"]


class TriageRoutingEntry(StrictModel):
    domain: str  # lao_dong | giao_thong | dat_dai | generalist
    muc_lien_quan: MucLienQuan
    khia_canh: str


class EmergencyHotline(StrictModel):
    number: str
    label: str


class EmergencyCategory(StrictModel):
    category_id: str
    display_name: str
    emergency_level: EmergencyLevel
    hotlines: list[EmergencyHotline]
    keywords: list[str] = Field(default_factory=list)
    regex_patterns: list[str] = Field(default_factory=list)


class EmergencyCatalog(StrictModel):
    schema_version: str
    catalog_version: str
    review_method: str
    independent_legal_signoff: bool = False
    categories: list[EmergencyCategory]


class EmergencyMatch(StrictModel):
    category_id: str
    display_name: str
    emergency_level: EmergencyLevel
    matched_keyword: str
    hotlines: list[EmergencyHotline]
    reasoning: str = ""
    detected_indicators: list[str] = Field(default_factory=list)


class Phase14GateConfig(StrictModel):
    minimum_dev_fixtures: int = 6
    minimum_negative_fixtures: int = 5
    sealed_fixtures: int = 4
    required_dev_accuracy: float = 1.0
    required_negative_accuracy: float = 1.0
    required_sealed_accuracy: float = 1.0
    required_fresh_stability: float = 1.0
    sealed_execution_limit: int = 1


class Phase14PromptConfig(StrictModel):
    version: str
    triage_system: str
    triage_instruction: str


class Phase14InputContract(StrictModel):
    phase13_run_sha256: str
    phase13_dev_freeze_sha256: str


class Phase14Config(StrictModel):
    schema_version: str
    rule_version: str
    seed: int
    generator_model: str
    generator_digest: str
    prompt: Phase14PromptConfig
    gates: Phase14GateConfig
    input_contract: Phase14InputContract


class Phase14CaseState(Phase13CaseState):
    routing: list[TriageRoutingEntry] = Field(default_factory=list)
    escalation: str | None = None  # None | "EMERGENCY_DETECTED" | "ROUTER_FAILED"
    emergency_details: EmergencyMatch | None = None
    triage_warnings: list[str] = Field(default_factory=list)


class Phase14GoldFixture(StrictModel):
    fixture_id: str
    split: Literal["dev", "negative", "sealed"]
    question: str
    narrative_raw: str | None = None
    question_of_user: str | None = None
    expected_emergency_detected: bool = False
    expected_emergency_category_id: str | None = None
    expected_escalation: str | None = None
    expected_routing: list[dict[str, Any]] = Field(default_factory=list)
    expected_primary_domain: str = "lao_dong"
    provenance: str
    review_status: Literal["approved", "draft", "rejected"] = "approved"
    reviewer: str = "project_owner"
    notes: str = ""

    @model_validator(mode="after")
    def validate_emergency_fixture_contract(self) -> Phase14GoldFixture:
        if self.expected_emergency_detected:
            if not self.expected_emergency_category_id:
                raise ValueError(
                    "Emergency fixture requires expected_emergency_category_id"
                )
            if self.expected_escalation != "EMERGENCY_DETECTED":
                raise ValueError(
                    "Emergency fixture requires expected_escalation='EMERGENCY_DETECTED'"
                )
        return self


class Phase14GoldFixtureSet(StrictModel):
    schema_version: str
    fixture_set_version: str
    review_method: str
    independent_legal_signoff: bool = False
    sealed_used_for_tuning: bool = False
    fixtures: list[Phase14GoldFixture]


class Phase14GoldManifest(StrictModel):
    schema_version: str
    fixture_set_version: str
    fixture_count: int
    dev_fixture_count: int
    negative_fixture_count: int
    sealed_fixture_count: int
    gold_path: str
    config_path: str
    emergency_catalog_path: str
    gold_sha256: str
    config_sha256: str
    emergency_catalog_sha256: str
    claim_ceiling: str = "TECHNICAL_PASS_FOR_ISOLATED_MULTI_LABEL_TRIAGE_ROUTER"
