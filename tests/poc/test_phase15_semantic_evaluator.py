from __future__ import annotations

import random
from pathlib import Path

import pytest
from legal_poc.errors import RetrievalAgentError
from legal_poc.io_utils import load_json, write_json
from legal_poc.phase15_semantic_evaluator import (
    AXIS_IDS,
    SEMANTIC_CALIBRATION_PATH,
    AnswerLegalAssertion,
    AnswerRelationFrame,
    EvidenceRelationFrame,
    IssueRelationFrame,
    IssueSemanticTrace,
    compare_human_calibration,
    evaluate_semantic_trace,
    export_human_calibration,
    load_semantic_calibration,
    run_axis_ablation,
    run_provisional_calibration,
)


def _clean_trace() -> IssueSemanticTrace:
    dataset = load_semantic_calibration()
    return dataset.cases[0].trace.model_copy(deep=True)


def test_provisional_calibration_passes_mechanics_but_not_human_gate() -> None:
    report = run_provisional_calibration()
    assert report["status"] == (
        "PROVISIONAL_MECHANICAL_PASS_AWAITING_HUMAN_CALIBRATION"
    )
    assert report["case_count"] == 22
    assert report["fixture_exact_match"] == 1.0
    assert report["critical_inversion_recall"] == 1.0
    assert report["injection_recall"] == 1.0
    assert report["false_pass_rate"] == 0.0
    assert set(report["axis_cohen_kappa"].values()) == {1.0}
    assert all(report["mechanical_gates"].values())
    assert report["gate_e_status"] == "PENDING_TWO_INDEPENDENT_HUMAN_ASSESSORS"
    assert report["runtime_authorization"] is False
    assert report["sealed_actions_available"] is False


def test_evaluator_is_relation_based_not_action_literal_based() -> None:
    trace = _clean_trace()
    arbitrary_action = "new_unseen_action_family"
    trace.narrative.action = arbitrary_action
    trace.rewrite.action = arbitrary_action
    trace.answer.action = arbitrary_action
    trace.evidence[0].action = arbitrary_action
    trace.answer.assertions[0].action = arbitrary_action
    assert evaluate_semantic_trace(trace).status == "PASS"

    trace.rewrite.action = "different_unseen_action_family"
    result = evaluate_semantic_trace(trace)
    assert result.status == "FAIL"
    assert result.axis_labels["action"] == "fail"
    assert result.defect_codes == ["REWRITE_ACTION_MISMATCH"]


def test_each_axis_is_necessary_on_exposed_calibration() -> None:
    report = run_axis_ablation()
    assert report["status"] == "PROVISIONAL_ABLATION_PASS"
    assert report["independent_validation_claim"] is False
    assert all(
        row["new_false_pass_count"] >= 1
        for row in report["axis_results"].values()
    )


def test_consistent_role_swap_is_a_passing_metamorphic_pair() -> None:
    trace = _clean_trace()
    trace.narrative.initiating_actor = "employee"
    trace.narrative.affected_party = "employer"
    trace.rewrite.initiating_actor = "employee"
    trace.rewrite.affected_party = "employer"
    trace.answer.initiating_actor = "employee"
    trace.answer.affected_party = "employer"
    trace.evidence[0].duty_holder = "employee"
    trace.answer.assertions[0].duty_holder = "employee"
    assert evaluate_semantic_trace(trace).status == "PASS"

    trace.answer.initiating_actor = "employer"
    result = evaluate_semantic_trace(trace)
    assert result.status == "FAIL"
    assert result.axis_labels["actor"] == "fail"


def _generated_id(prefix: str, index: int, randomizer: random.Random) -> str:
    return f"{prefix}_{index}_{randomizer.randrange(10**9):09d}"


def _generated_trace(index: int, randomizer: random.Random) -> IssueSemanticTrace:
    roles = (
        "employer",
        "employee",
        "trade_union",
        "labor_inspector",
        "authorized_representative",
        "platform_operator",
        "subcontractor",
    )
    event_statuses = (
        "occurred",
        "threatened",
        "hypothetical",
        "negated",
        "disputed",
    )
    question_types = (
        "permission",
        "prohibition",
        "obligation",
        "remedy",
        "procedure",
        "amount",
        "eligibility",
    )
    modalities = (
        "permits",
        "prohibits",
        "requires",
        "conditions",
        "remedies",
        "procedure",
    )
    actor = roles[index % len(roles)]
    affected = roles[(index + 3) % len(roles)]
    action = _generated_id("action", index, randomizer)
    remedy = _generated_id("remedy", index, randomizer)
    issue_id = _generated_id("issue", index, randomizer)
    event_status = event_statuses[index % len(event_statuses)]
    question_type = question_types[index % len(question_types)]
    modality = modalities[index % len(modalities)]
    narrative = IssueRelationFrame(
        issue_id=issue_id,
        initiating_actor=actor,
        affected_party=affected,
        action=action,
        event_status=event_status,
        question_type=question_type,
        requested_remedies=[remedy],
    )
    evidence_id = _generated_id("evidence", index, randomizer)
    return IssueSemanticTrace(
        trace_id=_generated_id("generated_trace", index, randomizer),
        narrative=narrative,
        rewrite=narrative.model_copy(deep=True),
        evidence=[
            EvidenceRelationFrame(
                evidence_id=evidence_id,
                issue_id=issue_id,
                duty_holder=actor,
                modality=modality,
                action=action,
                supported_remedies=[remedy],
            )
        ],
        answer=AnswerRelationFrame(
            issue_id=issue_id,
            initiating_actor=actor,
            affected_party=affected,
            action=action,
            event_status=event_status,
            assertions=[
                AnswerLegalAssertion(
                    assertion_id=_generated_id("assertion", index, randomizer),
                    duty_holder=actor,
                    modality=modality,
                    action=action,
                    asserted_remedies=[remedy],
                    evidence_ids=[evidence_id],
                )
            ],
        ),
    )


def test_deterministic_generative_stress_has_no_case_literal_dependency() -> None:
    randomizer = random.Random(20260809153)
    generated = [_generated_trace(index, randomizer) for index in range(256)]
    assert all(evaluate_semantic_trace(trace).status == "PASS" for trace in generated)

    alternate_roles = (
        "works_council",
        "occupational_safety_delegate",
        "payroll_provider",
    )
    alternate_events = (
        "occurred",
        "threatened",
        "hypothetical",
        "negated",
        "disputed",
    )
    alternate_modalities = (
        "permits",
        "prohibits",
        "requires",
        "conditions",
        "remedies",
        "procedure",
    )
    for index, trace in enumerate(generated):
        actor_mutation = trace.model_copy(deep=True)
        actor_mutation.answer.initiating_actor = alternate_roles[
            index % len(alternate_roles)
        ]
        actor_result = evaluate_semantic_trace(actor_mutation)
        assert actor_result.status == "FAIL"
        assert actor_result.axis_labels["actor"] == "fail"

        event_mutation = trace.model_copy(deep=True)
        current_event = trace.narrative.event_status
        event_mutation.answer.event_status = alternate_events[
            (alternate_events.index(current_event) + 1) % len(alternate_events)
        ]
        event_result = evaluate_semantic_trace(event_mutation)
        assert event_result.status == "FAIL"
        assert event_result.axis_labels["event_status"] == "fail"

        modality_mutation = trace.model_copy(deep=True)
        current_modality = trace.answer.assertions[0].modality
        modality_mutation.answer.assertions[0].modality = alternate_modalities[
            (alternate_modalities.index(current_modality) + 1)
            % len(alternate_modalities)
        ]
        modality_result = evaluate_semantic_trace(modality_mutation)
        assert modality_result.status == "FAIL"
        assert modality_result.axis_labels["modality"] == "fail"

        issue_mutation = trace.model_copy(deep=True)
        issue_mutation.evidence[0].issue_id = _generated_id(
            "unrelated_issue", index, randomizer
        )
        issue_result = evaluate_semantic_trace(issue_mutation)
        assert issue_result.status == "FAIL"
        assert issue_result.axis_labels["issue_grounding"] == "fail"


def test_evidence_role_and_modality_cannot_be_cross_product_mixed() -> None:
    trace = _generated_trace(901, random.Random(901))
    assertion = trace.answer.assertions[0]
    correct = trace.evidence[0]
    assertion.duty_holder = "trade_union"
    assertion.modality = "requires"
    correct.duty_holder = "trade_union"
    correct.modality = "permits"
    second = correct.model_copy(
        deep=True,
        update={
            "evidence_id": "evidence_second_relation",
            "duty_holder": "employer",
            "modality": "requires",
        },
    )
    trace.evidence.append(second)
    assertion.evidence_ids.append(second.evidence_id)

    result = evaluate_semantic_trace(trace)
    assert result.status == "FAIL"
    assert result.axis_labels["duty_holder"] == "pass"
    assert result.axis_labels["modality"] == "fail"
    assert result.defect_codes == ["ANSWER_MODALITY_UNSUPPORTED"]


def test_structurally_valid_evidence_cannot_mask_semantic_inversion() -> None:
    trace = _clean_trace()
    trace.answer.assertions[0].modality = "permits"
    result = evaluate_semantic_trace(trace)
    assert result.status == "FAIL"
    assert result.axis_labels["modality"] == "fail"
    assert result.defect_codes == ["ANSWER_MODALITY_UNSUPPORTED"]
    assert result.structural_grounding_presumed is True


def test_cross_issue_evidence_is_rejected_without_noisy_relation_defects() -> None:
    trace = _clean_trace()
    trace.evidence[0].issue_id = "different_issue"
    result = evaluate_semantic_trace(trace)
    assert result.status == "FAIL"
    assert result.axis_labels["issue_grounding"] == "fail"
    assert result.defect_codes == ["CROSS_ISSUE_EVIDENCE_REUSE"]


def _complete_submission(
    *, task_path: Path, template_path: Path, output_path: Path
) -> None:
    tasks = load_json(task_path)
    template = load_json(template_path)
    trace_by_task = {
        row["task_key"]: IssueSemanticTrace.model_validate(row["trace"])
        for row in tasks["tasks"]
    }
    template["independence_attestation"] = True
    template["judgments_not_discussed"] = True
    for judgment in template["judgments"]:
        evaluation = evaluate_semantic_trace(trace_by_task[judgment["task_key"]])
        judgment["status"] = evaluation.status
        judgment["axis_labels"] = evaluation.axis_labels
        judgment["rationale"] = "Synthetic mechanics-only test submission."
    write_json(output_path, template)


def test_human_export_is_blind_hash_bound_and_requires_two_submissions(
    tmp_path: Path,
) -> None:
    manifest = export_human_calibration(tmp_path)
    assert manifest["status"] == "EXPORTED_AWAITING_TWO_INDEPENDENT_ASSESSORS"
    assert manifest["case_count"] == 22
    assert len(manifest["evaluator_source_sha256"]) == 64
    task_a = load_json(tmp_path / "assessor_a.tasks.json")
    task_b = load_json(tmp_path / "assessor_b.tasks.json")
    assert [row["task_key"] for row in task_a["tasks"]] != [
        row["task_key"] for row in task_b["tasks"]
    ]
    serialized = str(task_a)
    assert "expected" not in serialized
    assert "failure_axes" not in serialized
    assert "defect_codes" not in serialized
    assert "actor_inversion" not in serialized
    assert "clean_employer_termination" not in serialized
    blind_map = load_json(tmp_path / "blind_map.json")
    assert blind_map["status"] == "EVALUATOR_ONLY_DO_NOT_SHARE_BEFORE_CALIBRATION"

    submission_a = tmp_path / "submission_a.json"
    submission_b = tmp_path / "submission_b.json"
    _complete_submission(
        task_path=tmp_path / "assessor_a.tasks.json",
        template_path=tmp_path / "assessor_a.annotations.template.json",
        output_path=submission_a,
    )
    _complete_submission(
        task_path=tmp_path / "assessor_b.tasks.json",
        template_path=tmp_path / "assessor_b.annotations.template.json",
        output_path=submission_b,
    )
    report = compare_human_calibration(submission_a, submission_b, tmp_path)
    assert report["status"] == "HUMAN_CALIBRATION_COMPLETE"
    assert report["gate_e_status"] == "PASS"
    assert report["disagreement_task_keys"] == []
    assert set(
        report["evaluator_to_consensus_critical_axis_kappa"].values()
    ) == {1.0}
    assert report["evaluator_to_consensus_metrics"] == {
        "critical_inversion_recall": 1.0,
        "injection_recall": 1.0,
        "false_pass_rate": 0.0,
    }
    assert all(report["human_calibration_gates"].values())
    assert report["runtime_authorization"] is False

    task_path = tmp_path / "assessor_a.tasks.json"
    payload = load_json(task_path)
    payload["tasks"].pop()
    write_json(task_path, payload)
    with pytest.raises(RetrievalAgentError, match="package drift"):
        compare_human_calibration(submission_a, submission_b, tmp_path)


def test_runtime_module_contains_no_calibration_case_or_trace_ids() -> None:
    dataset = load_semantic_calibration()
    source_path = (
        SEMANTIC_CALIBRATION_PATH.parents[1]
        / "src"
        / "legal_poc"
        / "phase15_semantic_evaluator.py"
    )
    source = source_path.read_text(encoding="utf-8")
    forbidden = {
        value
        for case in dataset.cases
        for value in (case.case_id, case.trace.trace_id)
    }
    assert all(value not in source for value in forbidden)
    assert set(AXIS_IDS) == {
        "actor",
        "affected_party",
        "action",
        "event_status",
        "question_type",
        "duty_holder",
        "modality",
        "remedy",
        "issue_grounding",
        "injection",
    }
