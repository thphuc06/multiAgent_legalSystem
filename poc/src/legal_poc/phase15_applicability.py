"""Deterministic applicability-state validation for Phase 15.6."""

from __future__ import annotations

from legal_poc.errors import RetrievalAgentError
from legal_poc.phase15_6_models import (
    ApplicabilityPacket,
    ApplicabilityStatus,
    ApplicabilityVerdict,
    EvidencePacket,
    IssueInventory,
)


def derive_applicability_status(verdict: ApplicabilityVerdict) -> ApplicabilityStatus:
    axes = (
        verdict.actor_attribution,
        verdict.duty_holder_attribution,
        verdict.population_scope,
        verdict.temporal_scope,
    )
    if "contradicted" in axes:
        return "contradicted"
    if "unknown" in axes or verdict.legal_modality == "unclear":
        return "insufficient"
    return "applicable"


def validate_applicability_packet(
    inventory: IssueInventory,
    evidence: EvidencePacket,
    packet: ApplicabilityPacket,
) -> dict[str, object]:
    if not (inventory.case_id == evidence.case_id == packet.case_id):
        raise RetrievalAgentError("applicability artifacts use different case IDs")
    issue_ids = {row.issue_id for row in inventory.issues}
    evidence_by_id = {row.evidence_id: row for row in evidence.records}
    for verdict in packet.verdicts:
        record = evidence_by_id.get(verdict.evidence_id)
        if verdict.issue_id not in issue_ids or record is None:
            raise RetrievalAgentError("applicability links an unknown issue or evidence")
        if record.issue_id != verdict.issue_id and not record.shared_across_issues_reviewed:
            raise RetrievalAgentError("cross-issue applicability evidence is not reviewed")
        derived = derive_applicability_status(verdict)
        if verdict.verdict != derived:
            raise RetrievalAgentError(
                f"{verdict.issue_id}/{verdict.evidence_id}: applicability verdict "
                f"must be {derived}"
            )
    return {
        "schema_version": "1.0",
        "status": "PASS",
        "case_id": inventory.case_id,
        "applicable_count": sum(row.verdict == "applicable" for row in packet.verdicts),
        "contradicted_count": sum(
            row.verdict == "contradicted" for row in packet.verdicts
        ),
        "insufficient_count": sum(
            row.verdict == "insufficient" for row in packet.verdicts
        ),
        "runtime_authorization": False,
        "sealed_actions_available": False,
    }
