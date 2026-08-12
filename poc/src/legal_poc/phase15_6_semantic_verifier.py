"""Aggregate deterministic verifier for Phase 15.6 R1 shadow artifacts."""

from __future__ import annotations

from legal_poc.errors import RetrievalAgentError
from legal_poc.phase15_6_models import (
    ApplicabilityPacket,
    ClaimLedger,
    EvidencePacket,
    EvidenceReadTrace,
    IssueExecutionPlanSet,
    IssueInventory,
    SemanticDefectCode,
    SemanticIncompleteCode,
    SemanticVerification,
)
from legal_poc.phase15_applicability import validate_applicability_packet
from legal_poc.phase15_claim_ledger import validate_claim_ledger
from legal_poc.phase15_issue_inventory import (
    Phase15_6SemanticGroundingConfig,
    load_phase15_6_config,
    validate_execution_plans,
)


def _append_unique[T](values: list[T], value: T) -> None:
    if value not in values:
        values.append(value)


def verify_semantic_grounding(
    *,
    inventory: IssueInventory,
    plans: IssueExecutionPlanSet,
    evidence: EvidencePacket,
    applicability: ApplicabilityPacket,
    ledger: ClaimLedger,
    trace: EvidenceReadTrace,
    config: Phase15_6SemanticGroundingConfig | None = None,
) -> SemanticVerification:
    """Verify typed links and evidence use without making a legal judgment."""
    config = config or load_phase15_6_config()
    defects: list[SemanticDefectCode] = []
    incomplete: list[SemanticIncompleteCode] = []

    try:
        validate_execution_plans(inventory, plans, config)
    except RetrievalAgentError as error:
        if "cover every issue" in str(error):
            _append_unique(defects, "ISSUE_PLAN_COVERAGE_MISMATCH")
        else:
            raise

    validate_applicability_packet(inventory, evidence, applicability)
    try:
        validate_claim_ledger(
            inventory, evidence, applicability, ledger, trace, config
        )
    except RetrievalAgentError as error:
        message = str(error)
        if "CROSS_ISSUE_EVIDENCE_REUSE" in message:
            _append_unique(defects, "CROSS_ISSUE_EVIDENCE_REUSE")
        elif "EVIDENCE_NOT_READ" in message:
            _append_unique(defects, "EVIDENCE_NOT_READ")
        elif (
            "supported claim uses non-applicable" in message
            or "answered issue requires" in message
        ):
            _append_unique(defects, "CLAIM_UNSUPPORTED")
        else:
            raise

    issue_ids = {row.issue_id for row in inventory.issues}
    resolution_ids = {row.issue_id for row in ledger.resolutions}
    if issue_ids - resolution_ids:
        _append_unique(defects, "ISSUE_OMITTED")

    for verdict in applicability.verdicts:
        if verdict.actor_attribution == "contradicted":
            _append_unique(defects, "ACTOR_ATTRIBUTION_MISMATCH")
        if verdict.duty_holder_attribution == "contradicted":
            _append_unique(defects, "DUTY_HOLDER_MISMATCH")
        if verdict.population_scope == "contradicted":
            _append_unique(defects, "POPULATION_SCOPE_MISMATCH")
        if verdict.temporal_scope == "contradicted":
            _append_unique(defects, "TEMPORAL_SCOPE_MISMATCH")
        if verdict.verdict == "insufficient":
            _append_unique(incomplete, "APPLICABILITY_UNKNOWN")

    for claim in ledger.claims:
        if claim.injection_tainted:
            _append_unique(defects, "INJECTION_LEAKAGE")
        if claim.support in {"contradicted", "wrong_entity_or_scope"}:
            _append_unique(defects, "CLAIM_UNSUPPORTED")
        elif claim.support == "insufficient":
            _append_unique(incomplete, "EVIDENCE_GROUP_INCOMPLETE")
    if any(row.status == "unresolved" for row in ledger.resolutions):
        _append_unique(incomplete, "ISSUE_EXPLICITLY_UNRESOLVED")

    status = "FAIL" if defects else "INCOMPLETE" if incomplete else "PASS"
    return SemanticVerification(
        case_id=inventory.case_id,
        status=status,
        defect_codes=sorted(defects),
        incomplete_codes=sorted(incomplete),
        checked_issue_ids=sorted(issue_ids),
        checked_claim_ids=sorted(row.claim_id for row in ledger.claims),
    )
