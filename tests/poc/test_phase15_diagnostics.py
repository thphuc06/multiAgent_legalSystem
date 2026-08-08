from __future__ import annotations

import json
from types import SimpleNamespace

import pytest
from legal_poc.phase15_diagnostics import (
    EvidenceReadinessDiagnostic,
    _safe_codes,
    build_evidence_readiness_diagnostic,
    load_phase15_diagnostic_contract,
    validate_phase15_diagnostic_contract,
)
from legal_poc.phase15_runtime import (
    CapturedSpecialistAttempt,
    Phase15SpecialistExecution,
)
from legal_poc.retrieval_agent_models import RetrievalAgentOutput
from pydantic import ValidationError
from test_phase15_composition import _abstain_execution, _answered_execution
from test_specialist_engine import _verified_result


def _report(
    execution: Phase15SpecialistExecution,
    *,
    profile: str = "baseline_r2",
    round18_trace: object | None = None,
) -> EvidenceReadinessDiagnostic:
    contract = load_phase15_diagnostic_contract()
    return build_evidence_readiness_diagnostic(
        execution,
        profile=profile,  # type: ignore[arg-type]
        query_sha256=contract.question_sha256,
        contract=contract,
        round18_trace=round18_trace,
    )


def _with_verification(
    execution: Phase15SpecialistExecution,
    status: str,
) -> Phase15SpecialistExecution:
    captured = execution.trace[0]
    verification = _verified_result(status)
    verification = verification.model_copy(
        update={
            "request_id": captured.verification_result.request_id,
            "source_run_id": captured.retrieval_output.run_id,
            "source_result_sha256": captured.retrieval_output.result_sha256,
        }
    )
    return execution.model_copy(
        update={
            "trace": [
                captured.model_copy(update={"verification_result": verification})
            ]
        }
    )


def _retrieval_abstain_execution() -> Phase15SpecialistExecution:
    answered = _answered_execution()
    ready = answered.trace[0].retrieval_output
    raw = ready.model_dump(mode="json")
    raw.update(
        {
            "status": "ABSTAIN",
            "packet": None,
            "selected_candidate_ids": [],
            "selected_owner_ids": [],
            "abstention_reasons": ["INSUFFICIENT_EVIDENCE"],
        }
    )
    retrieval = RetrievalAgentOutput.model_validate(raw)
    verification = _verified_result("PASSTHROUGH_ABSTAIN").model_copy(
        update={
            "request_id": retrieval.request.request_id,
            "source_run_id": retrieval.run_id,
            "source_result_sha256": retrieval.result_sha256,
        }
    )
    abstain = _abstain_execution(retrieval.request.request_id)
    return abstain.model_copy(
        update={
            "trace": [
                CapturedSpecialistAttempt(
                    retrieval_output=retrieval,
                    verification_result=verification,
                )
            ]
        }
    )


def test_contract_is_self_hashed_and_protected_inputs_match() -> None:
    contract = load_phase15_diagnostic_contract()
    hashes = validate_phase15_diagnostic_contract(contract)
    assert set(contract.retrieval_profiles) == {
        "baseline_r2",
        "round18_experimental",
    }
    assert len(hashes) == 6
    assert contract.cache_mode == "bypass"
    assert contract.persistence == "in_memory_only"


def test_ready_answer_is_classified_without_exposing_legal_content() -> None:
    execution = _answered_execution()
    report = _report(execution)
    assert report.root_stage == "ANSWER_PATH_REACHED"
    assert report.relevance_stage_reached
    assert report.conclude_stage_reached
    serialized = json.dumps(report.model_dump(mode="json"), ensure_ascii=False)
    forbidden_values = [
        execution.output.request.question,
        execution.trace[0].retrieval_output.packet.items[0].text,  # type: ignore[union-attr]
        execution.trace[0].retrieval_output.selected_owner_ids[0],
        "Bộ luật Lao động 2019",
        "candidate_01_01",
        "evidence_01",
    ]
    assert all(value not in serialized for value in forbidden_values)


def test_retrieval_abstain_is_root_cause_before_specialist_models() -> None:
    report = _report(_retrieval_abstain_execution())
    assert report.root_stage == "RETRIEVAL_AGENT_ABSTAIN"
    assert report.specialist_abstention_reason_code == "EVIDENCE_ABSTAIN"
    assert not report.relevance_stage_reached
    assert not report.conclude_stage_reached
    assert report.captured_attempts[0].retrieval_abstention_reason_codes == [
        "INSUFFICIENT_EVIDENCE"
    ]
    assert report.captured_attempts[0].verification_status == "PASSTHROUGH_ABSTAIN"


def test_ready_packet_passthrough_is_reported_as_contract_inconsistency() -> None:
    report = _report(_with_verification(_answered_execution(), "PASSTHROUGH_ABSTAIN"))
    assert report.root_stage == "VERIFIER_PASSTHROUGH_INCONSISTENCY"


def test_verifier_rejection_is_distinct_from_retrieval_abstention() -> None:
    report = _report(_with_verification(_answered_execution(), "REJECTED"))
    assert report.root_stage == "VERIFIER_REJECTED_PACKET"
    assert report.captured_attempts[0].verification_envelope_defect_codes == [
        "ENVELOPE_INCONSISTENT"
    ]


def test_round18_requires_and_redacts_selection_trace() -> None:
    trace = SimpleNamespace(
        selection_reason="identity",
        authority_evidence_guard=True,
        triple_consensus=False,
        swapped=False,
        top5_set_invariant=True,
    )
    report = _report(
        _retrieval_abstain_execution(),
        profile="round18_experimental",
        round18_trace=trace,
    )
    assert report.round18 is not None
    assert report.round18.selection_reason == "identity"
    with pytest.raises(ValueError, match="requires its in-memory selection trace"):
        _report(_retrieval_abstain_execution(), profile="round18_experimental")


def test_unstructured_validation_text_is_replaced_by_one_way_code() -> None:
    raw = "candidate_01_01 chứa nội dung không hợp lệ"
    result = _safe_codes([raw, raw])
    assert len(result) == 1
    assert result[0].startswith("UNSTRUCTURED_")
    assert raw not in result[0]


def test_diagnostic_identity_rejects_tampering() -> None:
    report = _report(_answered_execution())
    raw = report.model_dump(mode="json")
    raw["specialist_tool_calls"] += 1
    with pytest.raises(ValidationError, match="diagnostic_id"):
        EvidenceReadinessDiagnostic.model_validate(raw)


def test_query_hash_drift_fails_before_serialization() -> None:
    contract = load_phase15_diagnostic_contract()
    with pytest.raises(ValueError, match="query hash differs"):
        build_evidence_readiness_diagnostic(
            _answered_execution(),
            profile="baseline_r2",
            query_sha256="0" * 64,
            contract=contract,
        )
