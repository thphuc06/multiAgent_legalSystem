"""Deterministic validation for Phase 15.6 issue inventories and plans."""

from __future__ import annotations

from pathlib import Path
from typing import Literal

from pydantic import Field

from legal_poc.errors import RetrievalAgentError
from legal_poc.io_utils import load_yaml
from legal_poc.models import StrictModel
from legal_poc.paths import POC_ROOT
from legal_poc.phase15_6_models import (
    IssueExecutionPlanSet,
    IssueInventory,
    artifact_sha256,
)

PHASE15_6_CONFIG_PATH = POC_ROOT / "config" / "phase15_6_semantic_grounding.yaml"


class Phase15_6SemanticGroundingConfig(StrictModel):
    schema_version: Literal["1.0"]
    rule_version: str = Field(min_length=1)
    status: Literal["NON_SEALED_DETERMINISTIC_SHADOW"]
    maximum_issues: int = Field(ge=1, le=64)
    maximum_source_spans_per_issue: int = Field(ge=1, le=64)
    maximum_entities_per_issue: int = Field(ge=1, le=128)
    maximum_events_per_issue: int = Field(ge=1, le=128)
    maximum_remedies_per_issue: int = Field(ge=0, le=64)
    maximum_missing_facts_per_issue: int = Field(ge=0, le=64)
    maximum_retrieval_intents_per_issue: int = Field(ge=1, le=8)
    maximum_claims: int = Field(ge=1, le=512)
    maximum_evidence_groups: int = Field(ge=1, le=512)
    maximum_evidence_per_group: int = Field(ge=1, le=64)
    runtime_authorization: Literal[False]
    sealed_actions_available: Literal[False]


def load_phase15_6_config(
    path: Path = PHASE15_6_CONFIG_PATH,
) -> Phase15_6SemanticGroundingConfig:
    return Phase15_6SemanticGroundingConfig.model_validate(load_yaml(path))


def validate_issue_inventory(
    inventory: IssueInventory,
    config: Phase15_6SemanticGroundingConfig | None = None,
) -> dict[str, object]:
    config = config or load_phase15_6_config()
    if len(inventory.issues) > config.maximum_issues:
        raise RetrievalAgentError("issue inventory exceeds configured issue limit")
    for issue in inventory.issues:
        limits = (
            ("source spans", len(issue.source_spans), config.maximum_source_spans_per_issue),
            ("entities", len(issue.entities), config.maximum_entities_per_issue),
            ("events", len(issue.events), config.maximum_events_per_issue),
            ("remedies", len(issue.requested_remedies), config.maximum_remedies_per_issue),
        )
        for label, actual, maximum in limits:
            if actual > maximum:
                raise RetrievalAgentError(
                    f"{issue.issue_id}: {label} exceed configured limit"
                )
    return {
        "schema_version": "1.0",
        "status": "PASS",
        "case_id": inventory.case_id,
        "issue_count": len(inventory.issues),
        "inventory_sha256": artifact_sha256(inventory),
        "runtime_authorization": False,
        "sealed_actions_available": False,
    }


def validate_execution_plans(
    inventory: IssueInventory,
    plan_set: IssueExecutionPlanSet,
    config: Phase15_6SemanticGroundingConfig | None = None,
) -> dict[str, object]:
    config = config or load_phase15_6_config()
    inventory_report = validate_issue_inventory(inventory, config)
    if plan_set.case_id != inventory.case_id:
        raise RetrievalAgentError("execution plan case differs from issue inventory")
    if plan_set.inventory_sha256 != inventory_report["inventory_sha256"]:
        raise RetrievalAgentError("execution plan is not bound to this issue inventory")
    inventory_ids = {row.issue_id for row in inventory.issues}
    plan_ids = {row.issue_id for row in plan_set.plans}
    if inventory_ids != plan_ids:
        raise RetrievalAgentError("execution plans must cover every issue exactly once")
    for plan in plan_set.plans:
        if len(plan.missing_user_facts) > config.maximum_missing_facts_per_issue:
            raise RetrievalAgentError(
                f"{plan.issue_id}: missing facts exceed configured limit"
            )
        if len(plan.retrieval_intents) > config.maximum_retrieval_intents_per_issue:
            raise RetrievalAgentError(
                f"{plan.issue_id}: retrieval intents exceed configured limit"
            )
    return {
        "schema_version": "1.0",
        "status": "PASS",
        "case_id": inventory.case_id,
        "issue_count": len(inventory_ids),
        "residual_issue_ids": sorted(
            row.issue_id for row in plan_set.plans if row.residual_after_static_checklists
        ),
        "runtime_authorization": False,
        "sealed_actions_available": False,
    }
