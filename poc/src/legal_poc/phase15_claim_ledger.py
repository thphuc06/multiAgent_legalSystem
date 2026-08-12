"""Deterministic claim/evidence/read-trace invariants for Phase 15.6."""

from __future__ import annotations

from collections import defaultdict

from legal_poc.errors import RetrievalAgentError
from legal_poc.phase15_6_models import (
    ApplicabilityPacket,
    ClaimLedger,
    EvidencePacket,
    EvidenceReadTrace,
    IssueInventory,
)
from legal_poc.phase15_issue_inventory import (
    Phase15_6SemanticGroundingConfig,
    load_phase15_6_config,
)


def validate_claim_ledger(
    inventory: IssueInventory,
    evidence: EvidencePacket,
    applicability: ApplicabilityPacket,
    ledger: ClaimLedger,
    trace: EvidenceReadTrace,
    config: Phase15_6SemanticGroundingConfig | None = None,
) -> dict[str, object]:
    config = config or load_phase15_6_config()
    case_ids = {
        inventory.case_id,
        evidence.case_id,
        applicability.case_id,
        ledger.case_id,
        trace.case_id,
    }
    if len(case_ids) != 1:
        raise RetrievalAgentError("claim artifacts use different case IDs")
    if len(ledger.claims) > config.maximum_claims:
        raise RetrievalAgentError("claim ledger exceeds configured claim limit")
    if len(ledger.evidence_groups) > config.maximum_evidence_groups:
        raise RetrievalAgentError("claim ledger exceeds configured evidence-group limit")

    issue_ids = {row.issue_id for row in inventory.issues}
    evidence_by_id = {row.evidence_id: row for row in evidence.records}
    groups_by_id = {row.group_id: row for row in ledger.evidence_groups}
    claims_by_id = {row.claim_id: row for row in ledger.claims}
    applicability_by_pair = {
        (row.issue_id, row.evidence_id): row for row in applicability.verdicts
    }
    traces_by_issue = {row.issue_id: row for row in trace.issues}

    if {row.issue_id for row in ledger.resolutions} != issue_ids:
        raise RetrievalAgentError("every issue requires an explicit answer resolution")
    if set(traces_by_issue) != issue_ids:
        raise RetrievalAgentError("every issue requires an evidence-read trace")

    evidence_use: dict[str, set[str]] = defaultdict(set)
    for group in ledger.evidence_groups:
        if group.issue_id not in issue_ids:
            raise RetrievalAgentError("evidence group links an unknown issue")
        if len(group.evidence_ids) > config.maximum_evidence_per_group:
            raise RetrievalAgentError("evidence group exceeds configured evidence limit")
        for evidence_id in group.evidence_ids:
            record = evidence_by_id.get(evidence_id)
            if record is None:
                raise RetrievalAgentError("evidence group links unknown evidence")
            evidence_use[evidence_id].add(group.issue_id)
            if record.issue_id != group.issue_id and not (
                record.shared_across_issues_reviewed and group.shared_evidence_reviewed
            ):
                raise RetrievalAgentError("CROSS_ISSUE_EVIDENCE_REUSE")
    for evidence_id, used_by in evidence_use.items():
        if len(used_by) > 1:
            record = evidence_by_id[evidence_id]
            related_groups = [
                row for row in ledger.evidence_groups if evidence_id in row.evidence_ids
            ]
            if not record.shared_across_issues_reviewed or not all(
                row.shared_evidence_reviewed for row in related_groups
            ):
                raise RetrievalAgentError("CROSS_ISSUE_EVIDENCE_REUSE")

    resolution_by_issue = {row.issue_id: row for row in ledger.resolutions}
    for claim in ledger.claims:
        if claim.issue_id not in issue_ids:
            raise RetrievalAgentError("claim links an unknown issue")
        for group_id in claim.evidence_group_ids:
            if groups_by_id[group_id].issue_id != claim.issue_id:
                raise RetrievalAgentError("CROSS_ISSUE_EVIDENCE_REUSE")
        if claim.support == "supported":
            used_evidence = {
                evidence_id
                for group_id in claim.evidence_group_ids
                for evidence_id in groups_by_id[group_id].evidence_ids
            }
            if any(
                applicability_by_pair.get((claim.issue_id, evidence_id)) is None
                or applicability_by_pair[(claim.issue_id, evidence_id)].verdict
                != "applicable"
                for evidence_id in used_evidence
            ):
                raise RetrievalAgentError("supported claim uses non-applicable evidence")
            issue_trace = traces_by_issue[claim.issue_id]
            if not used_evidence.issubset(issue_trace.read_evidence_ids):
                raise RetrievalAgentError("EVIDENCE_NOT_READ")
            if claim.claim_id not in issue_trace.synthesized_claim_ids:
                raise RetrievalAgentError("supported claim is absent from synthesis trace")

    for resolution in ledger.resolutions:
        linked_claims = [claims_by_id[claim_id] for claim_id in resolution.claim_ids]
        if any(row.issue_id != resolution.issue_id for row in linked_claims):
            raise RetrievalAgentError("resolution links a claim from another issue")
        if resolution.status == "answered" and not any(
            row.claim_type == "application" and row.support == "supported"
            for row in linked_claims
        ):
            raise RetrievalAgentError(
                "answered issue requires a supported application claim"
            )
        if resolution.status == "unresolved" and all(
            row.support == "supported" for row in linked_claims
        ):
            raise RetrievalAgentError(
                "unresolved issue requires an explicit non-supported claim"
            )

    return {
        "schema_version": "1.0",
        "status": "PASS",
        "case_id": inventory.case_id,
        "claim_count": len(ledger.claims),
        "answered_issue_ids": sorted(
            issue_id
            for issue_id, row in resolution_by_issue.items()
            if row.status == "answered"
        ),
        "unresolved_issue_ids": sorted(
            issue_id
            for issue_id, row in resolution_by_issue.items()
            if row.status == "unresolved"
        ),
        "runtime_authorization": False,
        "sealed_actions_available": False,
    }
