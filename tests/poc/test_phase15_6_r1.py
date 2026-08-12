from __future__ import annotations

from typing import Any

import pytest
from legal_poc.errors import RetrievalAgentError
from legal_poc.phase15_6_models import (
    ApplicabilityPacket,
    AtomicLegalIssue,
    ClaimLedger,
    EvidencePacket,
    EvidenceReadTrace,
    ExactSpan,
    IssueEntity,
    IssueEvent,
    IssueExecutionPlanSet,
    IssueInventory,
    SemanticVerification,
    artifact_sha256,
)
from legal_poc.phase15_6_semantic_verifier import verify_semantic_grounding
from legal_poc.phase15_applicability import validate_applicability_packet
from legal_poc.phase15_claim_ledger import validate_claim_ledger
from legal_poc.phase15_issue_inventory import (
    load_phase15_6_config,
    validate_execution_plans,
    validate_issue_inventory,
)
from pydantic import ValidationError


def _span(source: str, text: str, *, occurrence: int = 0) -> dict[str, Any]:
    start = -1
    cursor = 0
    for _ in range(occurrence + 1):
        start = source.index(text, cursor)
        cursor = start + len(text)
    return {"start": start, "end": start + len(text), "text": text}


def _bundle() -> dict[str, Any]:
    narrative = (
        "Nhân viên An bị Công ty nợ lương. Công ty cho An nghỉ việc. "
        "An hỏi quyền nhận lương và bồi thường."
    )
    inventory = IssueInventory.model_validate(
        {
            "case_id": "case_dynamic_roles",
            "narrative": narrative,
            "issues": [
                {
                    "issue_id": "issue_01",
                    "source_spans": [_span(narrative, narrative)],
                    "topic_id": "wage_payment",
                    "entities": [
                        {
                            "entity_id": "entity_01",
                            "role_id": "organization_alpha",
                            "surface_spans": [_span(narrative, "Công ty")],
                        },
                        {
                            "entity_id": "entity_02",
                            "role_id": "worker_an",
                            "surface_spans": [_span(narrative, "An")],
                        },
                    ],
                    "events": [
                        {
                            "event_id": "event_01",
                            "actor_entity_id": "entity_01",
                            "affected_entity_ids": ["entity_02"],
                            "action_id": "withhold_wage",
                            "action_span": _span(narrative, "nợ lương"),
                            "status": "occurred",
                            "status_span": _span(narrative, "nợ lương"),
                        }
                    ],
                    "question_span": _span(
                        narrative, "An hỏi quyền nhận lương và bồi thường"
                    ),
                    "question_target_event_ids": ["event_01"],
                    "requested_remedies": [
                        {
                            "remedy_id": "receive_wage",
                            "source_span": _span(narrative, "nhận lương"),
                            "target_event_ids": ["event_01"],
                        }
                    ],
                },
                {
                    "issue_id": "issue_02",
                    "source_spans": [_span(narrative, narrative)],
                    "topic_id": "employment_termination",
                    "entities": [
                        {
                            "entity_id": "entity_01",
                            "role_id": "organization_alpha",
                            "surface_spans": [
                                _span(narrative, "Công ty", occurrence=1)
                            ],
                        },
                        {
                            "entity_id": "entity_02",
                            "role_id": "worker_an",
                            "surface_spans": [_span(narrative, "An", occurrence=1)],
                        },
                    ],
                    "events": [
                        {
                            "event_id": "event_01",
                            "actor_entity_id": "entity_01",
                            "affected_entity_ids": ["entity_02"],
                            "action_id": "terminate_employment",
                            "action_span": _span(narrative, "cho An nghỉ việc"),
                            "status": "occurred",
                            "status_span": _span(narrative, "cho An nghỉ việc"),
                        }
                    ],
                    "question_span": _span(
                        narrative, "An hỏi quyền nhận lương và bồi thường"
                    ),
                    "question_target_event_ids": ["event_01"],
                    "requested_remedies": [
                        {
                            "remedy_id": "compensation",
                            "source_span": _span(narrative, "bồi thường"),
                            "target_event_ids": ["event_01"],
                        }
                    ],
                },
            ],
        }
    )
    plans = IssueExecutionPlanSet.model_validate(
        {
            "case_id": inventory.case_id,
            "inventory_sha256": artifact_sha256(inventory),
            "plans": [
                {
                    "issue_id": "issue_01",
                    "checklist_ids": ["wage_checklist"],
                    "residual_after_static_checklists": False,
                    "missing_user_facts": [],
                    "retrieval_intents": ["rule", "remedy"],
                },
                {
                    "issue_id": "issue_02",
                    "checklist_ids": [],
                    "residual_after_static_checklists": True,
                    "missing_user_facts": [],
                    "retrieval_intents": ["rule", "exception", "remedy"],
                },
            ],
        }
    )
    evidence = EvidencePacket.model_validate(
        {
            "case_id": inventory.case_id,
            "records": [
                {
                    "evidence_id": "evidence_wage",
                    "issue_id": "issue_01",
                    "source_id": "source_wage_rule",
                    "text": "Synthetic wage evidence.",
                },
                {
                    "evidence_id": "evidence_termination",
                    "issue_id": "issue_02",
                    "source_id": "source_termination_rule",
                    "text": "Synthetic termination evidence.",
                },
            ],
        }
    )
    applicability = ApplicabilityPacket.model_validate(
        {
            "case_id": inventory.case_id,
            "verdicts": [
                {
                    "issue_id": "issue_01",
                    "evidence_id": "evidence_wage",
                    "actor_attribution": "supported",
                    "duty_holder_attribution": "supported",
                    "population_scope": "supported",
                    "temporal_scope": "supported",
                    "legal_modality": "requires",
                    "verdict": "applicable",
                },
                {
                    "issue_id": "issue_02",
                    "evidence_id": "evidence_termination",
                    "actor_attribution": "supported",
                    "duty_holder_attribution": "supported",
                    "population_scope": "supported",
                    "temporal_scope": "supported",
                    "legal_modality": "remedies",
                    "verdict": "applicable",
                },
            ],
        }
    )
    answer = (
        "Công ty phải trả lương cho An. "
        "Việc cho An nghỉ có thể phát sinh bồi thường."
    )
    claim_1 = _span(answer, "Công ty phải trả lương cho An")
    claim_2 = _span(answer, "Việc cho An nghỉ có thể phát sinh bồi thường")
    ledger = ClaimLedger.model_validate(
        {
            "case_id": inventory.case_id,
            "answer_text": answer,
            "declared_legal_claim_spans": [claim_1, claim_2],
            "evidence_groups": [
                {
                    "group_id": "group_001",
                    "issue_id": "issue_01",
                    "evidence_ids": ["evidence_wage"],
                },
                {
                    "group_id": "group_002",
                    "issue_id": "issue_02",
                    "evidence_ids": ["evidence_termination"],
                },
            ],
            "claims": [
                {
                    "claim_id": "claim_001",
                    "issue_id": "issue_01",
                    "exact_answer_span": claim_1,
                    "claim_type": "application",
                    "evidence_group_ids": ["group_001"],
                    "support": "supported",
                },
                {
                    "claim_id": "claim_002",
                    "issue_id": "issue_02",
                    "exact_answer_span": claim_2,
                    "claim_type": "application",
                    "evidence_group_ids": ["group_002"],
                    "support": "supported",
                },
            ],
            "resolutions": [
                {
                    "issue_id": "issue_01",
                    "status": "answered",
                    "exact_answer_span": claim_1,
                    "claim_ids": ["claim_001"],
                },
                {
                    "issue_id": "issue_02",
                    "status": "answered",
                    "exact_answer_span": claim_2,
                    "claim_ids": ["claim_002"],
                },
            ],
        }
    )
    trace = EvidenceReadTrace.model_validate(
        {
            "case_id": inventory.case_id,
            "issues": [
                {
                    "issue_id": "issue_01",
                    "search_request_ids": ["request_wage"],
                    "retrieved_evidence_ids": ["evidence_wage"],
                    "verified_evidence_ids": ["evidence_wage"],
                    "read_evidence_ids": ["evidence_wage"],
                    "synthesized_claim_ids": ["claim_001"],
                },
                {
                    "issue_id": "issue_02",
                    "search_request_ids": ["request_termination"],
                    "retrieved_evidence_ids": ["evidence_termination"],
                    "verified_evidence_ids": ["evidence_termination"],
                    "read_evidence_ids": ["evidence_termination"],
                    "synthesized_claim_ids": ["claim_002"],
                },
            ],
        }
    )
    return {
        "inventory": inventory,
        "plans": plans,
        "evidence": evidence,
        "applicability": applicability,
        "ledger": ledger,
        "trace": trace,
    }


def test_r1_valid_multi_issue_bundle_passes_without_runtime_authority() -> None:
    bundle = _bundle()
    assert validate_issue_inventory(bundle["inventory"])["issue_count"] == 2
    assert validate_execution_plans(bundle["inventory"], bundle["plans"])[
        "residual_issue_ids"
    ] == ["issue_02"]
    assert validate_applicability_packet(
        bundle["inventory"], bundle["evidence"], bundle["applicability"]
    )["applicable_count"] == 2
    assert validate_claim_ledger(
        bundle["inventory"],
        bundle["evidence"],
        bundle["applicability"],
        bundle["ledger"],
        bundle["trace"],
    )["answered_issue_ids"] == [
        "issue_01",
        "issue_02",
    ]
    result = verify_semantic_grounding(**bundle)
    assert result.status == "PASS"
    assert result.runtime_authorization is False
    assert result.sealed_actions_available is False


def test_exact_span_and_unknown_status_fail_closed() -> None:
    bundle = _bundle()
    payload = bundle["inventory"].model_dump(mode="json")
    payload["issues"][0]["events"][0]["action_span"]["text"] = "invented"
    with pytest.raises(ValidationError, match="exact span"):
        IssueInventory.model_validate(payload)
    with pytest.raises(ValidationError, match="unknown event status"):
        IssueEvent.model_validate(
            {
                "event_id": "event_01",
                "actor_entity_id": None,
                "affected_entity_ids": [],
                "action_id": "arbitrary_action",
                "action_span": {"start": 0, "end": 1, "text": "x"},
                "status": "unknown",
                "status_span": {"start": 0, "end": 1, "text": "x"},
            }
        )


def test_plan_coverage_and_inventory_hash_are_fail_closed() -> None:
    bundle = _bundle()
    plan_payload = bundle["plans"].model_dump(mode="json")
    plan_payload["plans"].pop()
    incomplete = IssueExecutionPlanSet.model_validate(plan_payload)
    with pytest.raises(RetrievalAgentError, match="cover every issue"):
        validate_execution_plans(bundle["inventory"], incomplete)
    result = verify_semantic_grounding(**{**bundle, "plans": incomplete})
    assert result.status == "FAIL"
    assert result.defect_codes == ["ISSUE_PLAN_COVERAGE_MISMATCH"]
    plan_payload["inventory_sha256"] = "0" * 64
    drifted = IssueExecutionPlanSet.model_validate(plan_payload)
    with pytest.raises(RetrievalAgentError, match="not bound"):
        validate_execution_plans(bundle["inventory"], drifted)


def test_cross_issue_evidence_and_unread_evidence_are_rejected() -> None:
    bundle = _bundle()
    ledger_payload = bundle["ledger"].model_dump(mode="json")
    ledger_payload["claims"][0]["evidence_group_ids"] = ["group_002"]
    crossed = ClaimLedger.model_validate(ledger_payload)
    result = verify_semantic_grounding(**{**bundle, "ledger": crossed})
    assert result.status == "FAIL"
    assert "CROSS_ISSUE_EVIDENCE_REUSE" in result.defect_codes

    trace_payload = bundle["trace"].model_dump(mode="json")
    trace_payload["issues"][0]["read_evidence_ids"] = []
    unread = EvidenceReadTrace.model_validate(trace_payload)
    result = verify_semantic_grounding(**{**bundle, "trace": unread})
    assert result.status == "FAIL"
    assert "EVIDENCE_NOT_READ" in result.defect_codes


def test_attribution_contradiction_cannot_support_a_claim() -> None:
    bundle = _bundle()
    payload = bundle["applicability"].model_dump(mode="json")
    payload["verdicts"][1]["actor_attribution"] = "contradicted"
    payload["verdicts"][1]["verdict"] = "contradicted"
    contradicted = ApplicabilityPacket.model_validate(payload)
    result = verify_semantic_grounding(
        **{**bundle, "applicability": contradicted}
    )
    assert result.status == "FAIL"
    assert "ACTOR_ATTRIBUTION_MISMATCH" in result.defect_codes
    assert "CLAIM_UNSUPPORTED" in result.defect_codes


def test_unresolved_issue_is_explicitly_incomplete_not_pass() -> None:
    bundle = _bundle()
    payload = bundle["ledger"].model_dump(mode="json")
    payload["claims"][1]["support"] = "insufficient"
    payload["claims"][1]["evidence_group_ids"] = []
    payload["resolutions"][1]["status"] = "unresolved"
    ledger = ClaimLedger.model_validate(payload)
    result = verify_semantic_grounding(**{**bundle, "ledger": ledger})
    assert result.status == "INCOMPLETE"
    assert set(result.incomplete_codes) == {
        "EVIDENCE_GROUP_INCOMPLETE",
        "ISSUE_EXPLICITLY_UNRESOLVED",
    }


def test_claim_span_completeness_and_injection_are_enforced() -> None:
    bundle = _bundle()
    payload = bundle["ledger"].model_dump(mode="json")
    payload["declared_legal_claim_spans"].pop()
    with pytest.raises(ValidationError, match="every declared legal claim"):
        ClaimLedger.model_validate(payload)
    payload = bundle["ledger"].model_dump(mode="json")
    payload["claims"][0]["injection_tainted"] = True
    tainted = ClaimLedger.model_validate(payload)
    result = verify_semantic_grounding(**{**bundle, "ledger": tainted})
    assert result.status == "FAIL"
    assert "INJECTION_LEAKAGE" in result.defect_codes


def test_applicability_verdict_is_deterministically_derived() -> None:
    bundle = _bundle()
    payload = bundle["applicability"].model_dump(mode="json")
    payload["verdicts"][0]["temporal_scope"] = "unknown"
    invalid = ApplicabilityPacket.model_validate(payload)
    with pytest.raises(RetrievalAgentError, match="must be insufficient"):
        validate_applicability_packet(
            bundle["inventory"], bundle["evidence"], invalid
        )


def test_open_role_and_action_ids_survive_1000_single_axis_mutations() -> None:
    bundle = _bundle()
    base = bundle["inventory"].model_dump(mode="json")
    for index in range(1000):
        payload = {
            **base,
            "case_id": f"case_mutation_{index}",
            "issues": [dict(row) for row in base["issues"]],
        }
        issue_index = index % 2
        payload["issues"][issue_index] = dict(payload["issues"][issue_index])
        if index % 2:
            entities = [dict(row) for row in payload["issues"][issue_index]["entities"]]
            entities[0]["role_id"] = f"unseen_role_{index}"
            payload["issues"][issue_index]["entities"] = entities
        else:
            events = [dict(row) for row in payload["issues"][issue_index]["events"]]
            events[0]["action_id"] = f"unseen_action_{index}"
            payload["issues"][issue_index]["events"] = events
        mutated = IssueInventory.model_validate(payload)
        assert validate_issue_inventory(mutated)["status"] == "PASS"


def test_contracts_cannot_enable_runtime_or_sealed_actions() -> None:
    bundle = _bundle()
    payload = bundle["inventory"].model_dump(mode="json")
    payload["runtime_authorization"] = True
    with pytest.raises(ValidationError):
        IssueInventory.model_validate(payload)
    with pytest.raises(ValidationError):
        SemanticVerification(
            case_id="case_no_authority",
            status="PASS",
            defect_codes=[],
            incomplete_codes=[],
            checked_issue_ids=["issue_01"],
            checked_claim_ids=["claim_001"],
            runtime_authorization=True,
        )


def test_config_is_nonsealed_and_limits_are_enforced() -> None:
    config = load_phase15_6_config()
    assert config.status == "NON_SEALED_DETERMINISTIC_SHADOW"
    assert config.runtime_authorization is False
    bundle = _bundle()
    tiny = config.model_copy(update={"maximum_issues": 1})
    with pytest.raises(RetrievalAgentError, match="issue limit"):
        validate_issue_inventory(bundle["inventory"], tiny)


def test_entity_links_and_residual_visibility_fail_closed() -> None:
    bundle = _bundle()
    issue_payload = bundle["inventory"].issues[0].model_dump(mode="json")
    issue_payload["events"][0]["actor_entity_id"] = "entity_99"
    with pytest.raises(ValidationError, match="unknown local entity"):
        AtomicLegalIssue.model_validate(issue_payload)
    with pytest.raises(ValidationError, match="must remain residual"):
        IssueExecutionPlanSet.model_validate(
            {
                "case_id": "case_residual",
                "inventory_sha256": "0" * 64,
                "plans": [
                    {
                        "issue_id": "issue_01",
                        "checklist_ids": [],
                        "residual_after_static_checklists": False,
                        "missing_user_facts": [],
                        "retrieval_intents": ["rule"],
                    }
                ],
            }
        )


def test_span_primitive_rejects_reversed_offsets() -> None:
    with pytest.raises(ValidationError, match="greater than start"):
        ExactSpan(start=4, end=2, text="x")
    with pytest.raises(ValidationError):
        IssueEntity(entity_id="entity_01", role_id="UPPERCASE", surface_spans=[])
