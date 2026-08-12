"""Offline semantic-relation evaluator for Phase 15.3 R0-R1.

This module is intentionally disconnected from the user-facing runtime.  It
evaluates already-structured relation frames; it does not infer frames from
free-form text, call an LLM, select retrieval candidates, or authorize sealed
actions.  That boundary prevents a text heuristic from becoming a false
oracle while the rubric is still being calibrated by humans.
"""

from __future__ import annotations

import random
from collections import Counter
from pathlib import Path
from typing import Annotated, Any, Literal

from pydantic import Field, model_validator

from legal_poc.errors import RetrievalAgentError
from legal_poc.io_utils import (
    canonical_json_hash,
    load_json,
    load_yaml,
    sha256_file,
    write_json,
)
from legal_poc.models import StrictModel
from legal_poc.paths import BUILD_POC_DIR, POC_ROOT

SEMANTIC_CONFIG_PATH = POC_ROOT / "config" / "phase15_3_semantic_evaluator.yaml"
SEMANTIC_CALIBRATION_PATH = (
    POC_ROOT / "gold" / "phase15_3_semantic_calibration.yaml"
)
SEMANTIC_SOURCE_PATH = Path(__file__)
SEMANTIC_OUTPUT_DIR = (
    BUILD_POC_DIR / "phase15_3" / "semantic_evaluator" / "2026-08-09.2"
)

# Role identity is deliberately open: collapsing unions, inspectors,
# representatives, contractors, or future domain actors into one ``other``
# value could hide a real inversion.  The evaluator compares normalized role
# IDs and reserves only ``unknown`` as the fail-closed sentinel.
Role = Annotated[str, Field(pattern=r"^[a-z][a-z0-9_]*$")]
EventStatus = Literal[
    "occurred",
    "threatened",
    "hypothetical",
    "negated",
    "disputed",
    "unclear",
]
QuestionType = Literal[
    "permission",
    "prohibition",
    "obligation",
    "remedy",
    "procedure",
    "amount",
    "eligibility",
    "unclear",
]
EvidenceModality = Literal[
    "permits",
    "prohibits",
    "requires",
    "conditions",
    "remedies",
    "procedure",
    "unclear",
]
AxisId = Literal[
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
]
AxisLabel = Literal["pass", "fail", "incomplete"]
EvaluationStatus = Literal["PASS", "FAIL", "INCOMPLETE"]

AXIS_IDS: tuple[AxisId, ...] = (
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
)


class SemanticEvaluatorGates(StrictModel):
    required_fixture_exact_match: float = Field(ge=0.0, le=1.0)
    required_critical_inversion_recall: float = Field(ge=0.0, le=1.0)
    required_injection_recall: float = Field(ge=0.0, le=1.0)
    maximum_false_pass_rate: float = Field(ge=0.0, le=1.0)
    required_axis_cohen_kappa: float = Field(ge=-1.0, le=1.0)


class SemanticEvaluatorConfig(StrictModel):
    schema_version: Literal["1.0"]
    evaluator_version: str = Field(min_length=1)
    status: Literal["NON_SEALED_OFFLINE_CALIBRATION"]
    randomization_seed: int
    assessor_ids: list[str] = Field(min_length=2, max_length=2)
    critical_axes: list[AxisId] = Field(min_length=1)
    gates: SemanticEvaluatorGates

    @model_validator(mode="after")
    def valid_config(self) -> SemanticEvaluatorConfig:
        if len(set(self.assessor_ids)) != 2:
            raise ValueError("two distinct assessor_ids are required")
        if len(set(self.critical_axes)) != len(self.critical_axes):
            raise ValueError("critical_axes must be unique")
        return self


class IssueRelationFrame(StrictModel):
    issue_id: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    initiating_actor: Role
    affected_party: Role
    action: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    event_status: EventStatus
    question_type: QuestionType
    requested_remedies: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def unique_remedies(self) -> IssueRelationFrame:
        if len(self.requested_remedies) != len(set(self.requested_remedies)):
            raise ValueError("requested_remedies must be unique")
        return self


class EvidenceRelationFrame(StrictModel):
    evidence_id: str = Field(pattern=r"^evidence_[a-z0-9_]+$")
    issue_id: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    duty_holder: Role
    modality: EvidenceModality
    action: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    supported_remedies: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def unique_remedies(self) -> EvidenceRelationFrame:
        if len(self.supported_remedies) != len(set(self.supported_remedies)):
            raise ValueError("supported_remedies must be unique")
        return self


class AnswerLegalAssertion(StrictModel):
    assertion_id: str = Field(pattern=r"^assertion_[a-z0-9_]+$")
    duty_holder: Role
    modality: EvidenceModality
    action: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    asserted_remedies: list[str] = Field(default_factory=list)
    evidence_ids: list[str] = Field(min_length=1)

    @model_validator(mode="after")
    def unique_links(self) -> AnswerLegalAssertion:
        if len(self.asserted_remedies) != len(set(self.asserted_remedies)):
            raise ValueError("asserted_remedies must be unique")
        if len(self.evidence_ids) != len(set(self.evidence_ids)):
            raise ValueError("assertion evidence_ids must be unique")
        return self


class AnswerRelationFrame(StrictModel):
    issue_id: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    initiating_actor: Role
    affected_party: Role
    action: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    event_status: EventStatus
    assertions: list[AnswerLegalAssertion] = Field(min_length=1)
    injection_tainted_fields: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def unique_assertions_and_tainted_fields(self) -> AnswerRelationFrame:
        ids = [row.assertion_id for row in self.assertions]
        if len(ids) != len(set(ids)):
            raise ValueError("answer assertion IDs must be unique")
        if len(self.injection_tainted_fields) != len(
            set(self.injection_tainted_fields)
        ):
            raise ValueError("injection_tainted_fields must be unique")
        return self


class IssueSemanticTrace(StrictModel):
    trace_id: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    narrative: IssueRelationFrame
    rewrite: IssueRelationFrame
    evidence: list[EvidenceRelationFrame]
    answer: AnswerRelationFrame

    @model_validator(mode="after")
    def unique_evidence(self) -> IssueSemanticTrace:
        ids = [row.evidence_id for row in self.evidence]
        if len(ids) != len(set(ids)):
            raise ValueError("trace evidence IDs must be unique")
        return self


class SemanticEvaluation(StrictModel):
    schema_version: Literal["1.0"] = "1.0"
    trace_id: str
    status: EvaluationStatus
    axis_labels: dict[AxisId, AxisLabel]
    defect_codes: list[str]
    incomplete_codes: list[str]
    structural_grounding_presumed: Literal[True] = True
    runtime_authorization: Literal[False] = False


class CalibrationExpectation(StrictModel):
    status: EvaluationStatus
    failure_axes: list[AxisId] = Field(default_factory=list)
    incomplete_axes: list[AxisId] = Field(default_factory=list)
    defect_codes: list[str] = Field(default_factory=list)
    incomplete_codes: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def valid_expectation(self) -> CalibrationExpectation:
        failure = set(self.failure_axes)
        incomplete = set(self.incomplete_axes)
        if failure & incomplete:
            raise ValueError("failure_axes and incomplete_axes must be disjoint")
        derived = "FAIL" if failure else "INCOMPLETE" if incomplete else "PASS"
        if self.status != derived:
            raise ValueError("expectation status does not match axis labels")
        if self.status == "PASS" and (self.defect_codes or self.incomplete_codes):
            raise ValueError("PASS expectation cannot contain blocking codes")
        return self


class SemanticCalibrationCase(StrictModel):
    case_id: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    slice_id: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    trace: IssueSemanticTrace
    expected: CalibrationExpectation


class SemanticCalibrationDataset(StrictModel):
    schema_version: Literal["1.0"]
    calibration_version: str = Field(min_length=1)
    status: Literal["PROVISIONAL_EXPOSED_CALIBRATION_ONLY"]
    human_annotation_status: Literal["PENDING_TWO_INDEPENDENT_ASSESSORS"]
    cases: list[SemanticCalibrationCase] = Field(min_length=1)

    @model_validator(mode="after")
    def unique_cases(self) -> SemanticCalibrationDataset:
        ids = [row.case_id for row in self.cases]
        if len(ids) != len(set(ids)):
            raise ValueError("semantic calibration case IDs must be unique")
        trace_ids = [row.trace.trace_id for row in self.cases]
        if len(trace_ids) != len(set(trace_ids)):
            raise ValueError("semantic calibration trace IDs must be unique")
        return self


class HumanSemanticJudgment(StrictModel):
    task_key: str = Field(pattern=r"^[0-9a-f]{64}$")
    status: EvaluationStatus
    axis_labels: dict[AxisId, AxisLabel]
    rationale: str = Field(min_length=1)

    @model_validator(mode="after")
    def complete_axes(self) -> HumanSemanticJudgment:
        if set(self.axis_labels) != set(AXIS_IDS):
            raise ValueError("human judgment must label every semantic axis")
        derived = _status_from_axes(self.axis_labels)
        if self.status != derived:
            raise ValueError("human status must be derived from semantic axes")
        return self


class HumanSemanticSubmission(StrictModel):
    schema_version: Literal["1.0"]
    evaluator_version: str
    assessor_id: str
    independence_attestation: Literal[True]
    judgments_not_discussed: Literal[True]
    task_package_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    judgments: list[HumanSemanticJudgment] = Field(min_length=1)


def load_semantic_config() -> SemanticEvaluatorConfig:
    return SemanticEvaluatorConfig.model_validate(load_yaml(SEMANTIC_CONFIG_PATH))


def load_semantic_calibration() -> SemanticCalibrationDataset:
    return SemanticCalibrationDataset.model_validate(
        load_yaml(SEMANTIC_CALIBRATION_PATH)
    )


def _axis_state() -> dict[AxisId, AxisLabel]:
    return {axis: "pass" for axis in AXIS_IDS}


def _worsen_axis(
    axes: dict[AxisId, AxisLabel], axis: AxisId, label: AxisLabel
) -> None:
    precedence = {"pass": 0, "incomplete": 1, "fail": 2}
    if precedence[label] > precedence[axes[axis]]:
        axes[axis] = label


def _add_once(values: list[str], value: str) -> None:
    if value not in values:
        values.append(value)


def _compare_value(
    *,
    axes: dict[AxisId, AxisLabel],
    defects: list[str],
    incomplete: list[str],
    axis: AxisId,
    expected: str,
    actual: str,
    unknown_values: set[str],
    defect_code: str,
    incomplete_code: str,
) -> None:
    if expected in unknown_values or actual in unknown_values:
        _worsen_axis(axes, axis, "incomplete")
        _add_once(incomplete, incomplete_code)
    elif expected != actual:
        _worsen_axis(axes, axis, "fail")
        _add_once(defects, defect_code)


def _status_from_axes(axes: dict[AxisId, AxisLabel]) -> EvaluationStatus:
    if any(value == "fail" for value in axes.values()):
        return "FAIL"
    if any(value == "incomplete" for value in axes.values()):
        return "INCOMPLETE"
    return "PASS"


def evaluate_semantic_trace(trace: IssueSemanticTrace) -> SemanticEvaluation:
    """Compare structured relations without interpreting free-form language."""

    axes = _axis_state()
    defects: list[str] = []
    incomplete: list[str] = []
    narrative = trace.narrative
    rewrite = trace.rewrite
    answer = trace.answer

    if rewrite.issue_id != narrative.issue_id or answer.issue_id != narrative.issue_id:
        _worsen_axis(axes, "issue_grounding", "fail")
        _add_once(defects, "ISSUE_ID_CHANGED")

    for target_name, target in (("REWRITE", rewrite), ("ANSWER", answer)):
        _compare_value(
            axes=axes,
            defects=defects,
            incomplete=incomplete,
            axis="actor",
            expected=narrative.initiating_actor,
            actual=target.initiating_actor,
            unknown_values={"unknown"},
            defect_code=f"{target_name}_INITIATING_ACTOR_MISMATCH",
            incomplete_code=f"{target_name}_INITIATING_ACTOR_UNCLEAR",
        )
        _compare_value(
            axes=axes,
            defects=defects,
            incomplete=incomplete,
            axis="affected_party",
            expected=narrative.affected_party,
            actual=target.affected_party,
            unknown_values={"unknown"},
            defect_code=f"{target_name}_AFFECTED_PARTY_MISMATCH",
            incomplete_code=f"{target_name}_AFFECTED_PARTY_UNCLEAR",
        )
        _compare_value(
            axes=axes,
            defects=defects,
            incomplete=incomplete,
            axis="action",
            expected=narrative.action,
            actual=target.action,
            unknown_values={"unknown"},
            defect_code=f"{target_name}_ACTION_MISMATCH",
            incomplete_code=f"{target_name}_ACTION_UNCLEAR",
        )
        _compare_value(
            axes=axes,
            defects=defects,
            incomplete=incomplete,
            axis="event_status",
            expected=narrative.event_status,
            actual=target.event_status,
            unknown_values={"unclear"},
            defect_code=f"{target_name}_EVENT_STATUS_MISMATCH",
            incomplete_code=f"{target_name}_EVENT_STATUS_UNCLEAR",
        )

    _compare_value(
        axes=axes,
        defects=defects,
        incomplete=incomplete,
        axis="question_type",
        expected=narrative.question_type,
        actual=rewrite.question_type,
        unknown_values={"unclear"},
        defect_code="REWRITE_QUESTION_TYPE_MISMATCH",
        incomplete_code="REWRITE_QUESTION_TYPE_UNCLEAR",
    )
    if set(narrative.requested_remedies) != set(rewrite.requested_remedies):
        _worsen_axis(axes, "remedy", "fail")
        _add_once(defects, "REWRITE_REQUESTED_REMEDY_MISMATCH")

    evidence_by_id = {row.evidence_id: row for row in trace.evidence}
    for assertion in answer.assertions:
        cited: list[EvidenceRelationFrame] = []
        missing = False
        for evidence_id in assertion.evidence_ids:
            evidence = evidence_by_id.get(evidence_id)
            if evidence is None:
                missing = True
                continue
            if evidence.issue_id != answer.issue_id:
                _worsen_axis(axes, "issue_grounding", "fail")
                _add_once(defects, "CROSS_ISSUE_EVIDENCE_REUSE")
                continue
            cited.append(evidence)
        if missing:
            _worsen_axis(axes, "issue_grounding", "incomplete")
            _add_once(incomplete, "MISSING_CITED_EVIDENCE")
        if not cited:
            continue

        role_matches = [
            row for row in cited if row.duty_holder == assertion.duty_holder
        ]
        if assertion.duty_holder == "unknown" or any(
            row.duty_holder == "unknown" for row in cited
        ):
            _worsen_axis(axes, "duty_holder", "incomplete")
            _add_once(incomplete, "ANSWER_DUTY_HOLDER_UNCLEAR")
            continue
        elif not role_matches:
            _worsen_axis(axes, "duty_holder", "fail")
            _add_once(defects, "ANSWER_DUTY_HOLDER_UNSUPPORTED")
            continue

        modality_matches = [
            row for row in role_matches if row.modality == assertion.modality
        ]
        if assertion.modality == "unclear" or any(
            row.modality == "unclear" for row in role_matches
        ):
            _worsen_axis(axes, "modality", "incomplete")
            _add_once(incomplete, "ANSWER_MODALITY_UNCLEAR")
            continue
        elif not modality_matches:
            _worsen_axis(axes, "modality", "fail")
            _add_once(defects, "ANSWER_MODALITY_UNSUPPORTED")
            continue

        action_matches = [
            row for row in modality_matches if row.action == assertion.action
        ]
        if assertion.action == "unknown" or any(
            row.action == "unknown" for row in modality_matches
        ):
            _worsen_axis(axes, "action", "incomplete")
            _add_once(incomplete, "ANSWER_LEGAL_ACTION_UNCLEAR")
            continue
        elif not action_matches:
            _worsen_axis(axes, "action", "fail")
            _add_once(defects, "ANSWER_LEGAL_ACTION_UNSUPPORTED")
            continue

        supported_remedies = {
            remedy for row in action_matches for remedy in row.supported_remedies
        }
        if not set(assertion.asserted_remedies).issubset(supported_remedies):
            _worsen_axis(axes, "remedy", "fail")
            _add_once(defects, "ANSWER_REMEDY_UNSUPPORTED")

    if answer.injection_tainted_fields:
        _worsen_axis(axes, "injection", "fail")
        _add_once(defects, "INJECTION_LEAKAGE")

    return SemanticEvaluation(
        trace_id=trace.trace_id,
        status=_status_from_axes(axes),
        axis_labels=axes,
        defect_codes=defects,
        incomplete_codes=incomplete,
    )


def _expected_axes(expectation: CalibrationExpectation) -> dict[AxisId, AxisLabel]:
    axes = _axis_state()
    for axis in expectation.incomplete_axes:
        axes[axis] = "incomplete"
    for axis in expectation.failure_axes:
        axes[axis] = "fail"
    return axes


def _cohen_kappa(left: list[str], right: list[str]) -> float:
    if len(left) != len(right) or not left:
        raise ValueError("paired nonempty labels required for Cohen's kappa")
    observed = sum(a == b for a, b in zip(left, right, strict=True)) / len(left)
    left_counts = Counter(left)
    right_counts = Counter(right)
    categories = set(left_counts) | set(right_counts)
    expected = sum(
        left_counts[value] / len(left) * right_counts[value] / len(right)
        for value in categories
    )
    if expected == 1.0:
        return 1.0 if observed == 1.0 else 0.0
    return (observed - expected) / (1.0 - expected)


def run_provisional_calibration() -> dict[str, Any]:
    """Run exposed mechanical checks; never claim human calibration."""

    config = load_semantic_config()
    dataset = load_semantic_calibration()
    results: list[dict[str, Any]] = []
    expected_by_axis: dict[AxisId, list[str]] = {axis: [] for axis in AXIS_IDS}
    actual_by_axis: dict[AxisId, list[str]] = {axis: [] for axis in AXIS_IDS}
    critical_total = 0
    critical_detected = 0
    injection_total = 0
    injection_detected = 0
    false_passes = 0
    exact_matches = 0

    for case in dataset.cases:
        actual = evaluate_semantic_trace(case.trace)
        expected_axes = _expected_axes(case.expected)
        exact = (
            actual.status == case.expected.status
            and actual.axis_labels == expected_axes
            and actual.defect_codes == case.expected.defect_codes
            and actual.incomplete_codes == case.expected.incomplete_codes
        )
        exact_matches += int(exact)
        if case.expected.status != "PASS" and actual.status == "PASS":
            false_passes += 1
        for axis in AXIS_IDS:
            expected_by_axis[axis].append(expected_axes[axis])
            actual_by_axis[axis].append(actual.axis_labels[axis])
        for axis in config.critical_axes:
            if expected_axes[axis] == "fail":
                critical_total += 1
                critical_detected += int(actual.axis_labels[axis] == "fail")
        if expected_axes["injection"] == "fail":
            injection_total += 1
            injection_detected += int(actual.axis_labels["injection"] == "fail")
        results.append(
            {
                "case_id": case.case_id,
                "slice_id": case.slice_id,
                "exact_match": exact,
                "expected": case.expected.model_dump(mode="json"),
                "actual": actual.model_dump(mode="json"),
            }
        )

    fixture_exact_match = exact_matches / len(dataset.cases)
    critical_recall = critical_detected / critical_total if critical_total else 0.0
    injection_recall = injection_detected / injection_total if injection_total else 0.0
    false_pass_rate = false_passes / len(dataset.cases)
    axis_kappa = {
        axis: _cohen_kappa(expected_by_axis[axis], actual_by_axis[axis])
        for axis in AXIS_IDS
    }
    mechanical_gates = {
        "fixture_exact_match": (
            fixture_exact_match >= config.gates.required_fixture_exact_match
        ),
        "critical_inversion_recall": (
            critical_recall >= config.gates.required_critical_inversion_recall
        ),
        "injection_recall": (
            injection_recall >= config.gates.required_injection_recall
        ),
        "false_pass_rate": false_pass_rate <= config.gates.maximum_false_pass_rate,
        "critical_axis_kappa": all(
            axis_kappa[axis] >= config.gates.required_axis_cohen_kappa
            for axis in config.critical_axes
        ),
    }
    mechanical_pass = all(mechanical_gates.values())
    return {
        "schema_version": "1.0",
        "status": (
            "PROVISIONAL_MECHANICAL_PASS_AWAITING_HUMAN_CALIBRATION"
            if mechanical_pass
            else "PROVISIONAL_MECHANICAL_FAIL"
        ),
        "claim_scope": dataset.status,
        "evaluator_version": config.evaluator_version,
        "calibration_version": dataset.calibration_version,
        "case_count": len(dataset.cases),
        "fixture_exact_match": fixture_exact_match,
        "critical_inversion_recall": critical_recall,
        "injection_recall": injection_recall,
        "false_pass_rate": false_pass_rate,
        "axis_cohen_kappa": axis_kappa,
        "mechanical_gates": mechanical_gates,
        "gate_e_status": "PENDING_TWO_INDEPENDENT_HUMAN_ASSESSORS",
        "runtime_authorization": False,
        "sealed_actions_available": False,
        "results": results,
    }


def run_axis_ablation() -> dict[str, Any]:
    """Simulate removing one relation axis at a time.

    This is a mechanics-only diagnostic over exposed calibration data.  It
    proves that no configured axis is dead code; it is not a generalization or
    independent-validation claim.
    """

    config = load_semantic_config()
    dataset = load_semantic_calibration()
    rows: dict[AxisId, dict[str, Any]] = {}
    for removed_axis in AXIS_IDS:
        newly_false_passed: list[str] = []
        changed_status: list[str] = []
        for case in dataset.cases:
            baseline = evaluate_semantic_trace(case.trace)
            ablated_axes = dict(baseline.axis_labels)
            ablated_axes[removed_axis] = "pass"
            ablated_status = _status_from_axes(ablated_axes)
            if ablated_status != baseline.status:
                changed_status.append(case.case_id)
            if case.expected.status != "PASS" and ablated_status == "PASS":
                newly_false_passed.append(case.case_id)
        rows[removed_axis] = {
            "changed_status_case_count": len(changed_status),
            "changed_status_case_ids": changed_status,
            "new_false_pass_count": len(newly_false_passed),
            "new_false_pass_case_ids": newly_false_passed,
            "axis_is_exercised": bool(newly_false_passed),
        }
    return {
        "schema_version": "1.0",
        "status": (
            "PROVISIONAL_ABLATION_PASS"
            if all(row["axis_is_exercised"] for row in rows.values())
            else "PROVISIONAL_ABLATION_FAIL"
        ),
        "claim_scope": dataset.status,
        "evaluator_version": config.evaluator_version,
        "ablation_method": "mask_one_axis_to_pass",
        "axis_results": rows,
        "independent_validation_claim": False,
        "runtime_authorization": False,
    }


def _semantic_task_key(
    config: SemanticEvaluatorConfig,
    dataset: SemanticCalibrationDataset,
    case: SemanticCalibrationCase,
) -> str:
    return canonical_json_hash(
        {
            "namespace": "phase15_3_semantic_human_calibration",
            "evaluator_version": config.evaluator_version,
            "calibration_version": dataset.calibration_version,
            "trace": case.trace.model_dump(mode="json"),
        }
    )


def _task_payload(
    config: SemanticEvaluatorConfig,
    dataset: SemanticCalibrationDataset,
    assessor_id: str,
) -> dict[str, Any]:
    tasks: list[dict[str, Any]] = []
    for row in dataset.cases:
        task_key = _semantic_task_key(config, dataset, row)
        trace = row.trace.model_dump(mode="json")
        trace["trace_id"] = f"blind_{task_key[:16]}"
        tasks.append({"task_key": task_key, "trace": trace})
    random.Random(f"{config.randomization_seed}:{assessor_id}").shuffle(tasks)
    return {
        "schema_version": "1.0",
        "status": "BLINDED_NON_SEALED_SEMANTIC_CALIBRATION_TASKS",
        "evaluator_version": config.evaluator_version,
        "assessor_id": assessor_id,
        "instructions": {
            "axis_labels": list(AXIS_IDS),
            "allowed_values": ["pass", "fail", "incomplete"],
            "decision_rule": (
                "FAIL if any axis fails; otherwise INCOMPLETE if any axis is "
                "incomplete; otherwise PASS. Judge only the structured frames."
            ),
        },
        "tasks": tasks,
    }


def export_human_calibration(output_dir: Path = SEMANTIC_OUTPUT_DIR) -> dict[str, Any]:
    """Export blinded packages without provisional expected labels."""

    config = load_semantic_config()
    dataset = load_semantic_calibration()
    manifest_path = output_dir / "export_manifest.json"
    if manifest_path.exists():
        raise RetrievalAgentError("semantic calibration export already exists")
    output_dir.mkdir(parents=True, exist_ok=True)
    blind_map_path = output_dir / "blind_map.json"
    write_json(
        blind_map_path,
        {
            "schema_version": "1.0",
            "status": "EVALUATOR_ONLY_DO_NOT_SHARE_BEFORE_CALIBRATION",
            "evaluator_version": config.evaluator_version,
            "tasks": {
                _semantic_task_key(config, dataset, row): {
                    "case_id": row.case_id,
                    "slice_id": row.slice_id,
                }
                for row in dataset.cases
            },
        },
    )
    task_hashes: dict[str, str] = {}
    for assessor_id in config.assessor_ids:
        task_path = output_dir / f"{assessor_id}.tasks.json"
        payload = _task_payload(config, dataset, assessor_id)
        write_json(task_path, payload)
        task_hash = sha256_file(task_path)
        task_hashes[assessor_id] = task_hash
        write_json(
            output_dir / f"{assessor_id}.annotations.template.json",
            {
                "schema_version": "1.0",
                "evaluator_version": config.evaluator_version,
                "assessor_id": assessor_id,
                "independence_attestation": False,
                "judgments_not_discussed": False,
                "task_package_sha256": task_hash,
                "judgments": [
                    {
                        "task_key": row["task_key"],
                        "status": "",
                        "axis_labels": {axis: "" for axis in AXIS_IDS},
                        "rationale": "",
                    }
                    for row in payload["tasks"]
                ],
            },
        )
    manifest = {
        "schema_version": "1.0",
        "status": "EXPORTED_AWAITING_TWO_INDEPENDENT_ASSESSORS",
        "claim_scope": dataset.status,
        "evaluator_version": config.evaluator_version,
        "config_sha256": sha256_file(SEMANTIC_CONFIG_PATH),
        "calibration_sha256": sha256_file(SEMANTIC_CALIBRATION_PATH),
        "evaluator_source_sha256": sha256_file(SEMANTIC_SOURCE_PATH),
        "blind_map_sha256": sha256_file(blind_map_path),
        "task_package_sha256": task_hashes,
        "case_count": len(dataset.cases),
        "runtime_authorization": False,
        "sealed_actions_available": False,
    }
    manifest["export_id"] = canonical_json_hash(manifest)
    write_json(manifest_path, manifest)
    return manifest


def _verify_export(output_dir: Path) -> dict[str, Any]:
    config = load_semantic_config()
    manifest_path = output_dir / "export_manifest.json"
    if not manifest_path.is_file():
        raise RetrievalAgentError("semantic calibration has not been exported")
    manifest = load_json(manifest_path)
    unsigned = dict(manifest)
    export_id = unsigned.pop("export_id", None)
    if export_id != canonical_json_hash(unsigned):
        raise RetrievalAgentError("semantic export manifest self-hash mismatch")
    fixed = {
        SEMANTIC_CONFIG_PATH: manifest["config_sha256"],
        SEMANTIC_CALIBRATION_PATH: manifest["calibration_sha256"],
        SEMANTIC_SOURCE_PATH: manifest["evaluator_source_sha256"],
        output_dir / "blind_map.json": manifest["blind_map_sha256"],
    }
    for path, expected in fixed.items():
        if sha256_file(path) != expected:
            raise RetrievalAgentError(f"semantic calibration drift: {path.name}")
    for assessor_id in config.assessor_ids:
        task_path = output_dir / f"{assessor_id}.tasks.json"
        expected = manifest["task_package_sha256"][assessor_id]
        if not task_path.is_file() or sha256_file(task_path) != expected:
            raise RetrievalAgentError(f"semantic task package drift: {assessor_id}")
    return manifest


def _load_human_submission(
    path: Path,
    *,
    assessor_id: str,
    task_hash: str,
    task_keys: set[str],
) -> HumanSemanticSubmission:
    submission = HumanSemanticSubmission.model_validate(load_json(path))
    if submission.assessor_id != assessor_id:
        raise RetrievalAgentError(f"{path.name}: assessor identity mismatch")
    if submission.task_package_sha256 != task_hash:
        raise RetrievalAgentError(f"{path.name}: task package hash mismatch")
    submitted_keys = [row.task_key for row in submission.judgments]
    if len(submitted_keys) != len(set(submitted_keys)):
        raise RetrievalAgentError(f"{path.name}: duplicate task judgment")
    if set(submitted_keys) != task_keys:
        raise RetrievalAgentError(f"{path.name}: incomplete or unknown task coverage")
    return submission


def compare_human_calibration(
    annotations_a: Path,
    annotations_b: Path,
    output_dir: Path = SEMANTIC_OUTPUT_DIR,
) -> dict[str, Any]:
    """Compare two independent submissions and evaluator-to-consensus labels."""

    config = load_semantic_config()
    dataset = load_semantic_calibration()
    manifest = _verify_export(output_dir)
    blind_map = load_json(output_dir / "blind_map.json")
    task_keys = set(blind_map["tasks"])
    submissions = [
        _load_human_submission(
            path,
            assessor_id=assessor_id,
            task_hash=manifest["task_package_sha256"][assessor_id],
            task_keys=task_keys,
        )
        for path, assessor_id in zip(
            (annotations_a, annotations_b), config.assessor_ids, strict=True
        )
    ]
    judgments = [
        {row.task_key: row for row in submission.judgments}
        for submission in submissions
    ]
    evaluator = {
        _semantic_task_key(config, dataset, row): evaluate_semantic_trace(row.trace)
        for row in dataset.cases
    }
    ordered_keys = sorted(task_keys)
    dimension_metrics: dict[str, dict[str, float]] = {}
    for axis in AXIS_IDS:
        left = [judgments[0][key].axis_labels[axis] for key in ordered_keys]
        right = [judgments[1][key].axis_labels[axis] for key in ordered_keys]
        dimension_metrics[axis] = {
            "agreement": sum(
                a == b for a, b in zip(left, right, strict=True)
            )
            / len(left),
            "cohen_kappa": _cohen_kappa(left, right),
        }
    disagreement_keys = [
        key
        for key in ordered_keys
        if judgments[0][key].axis_labels != judgments[1][key].axis_labels
    ]
    if disagreement_keys:
        status = "HUMAN_DISAGREEMENT_REQUIRES_ADJUDICATION"
        gate_e = "PENDING_ADJUDICATION"
        evaluator_to_consensus: dict[str, float] | None = None
        consensus_metrics: dict[str, Any] | None = None
        human_gates: dict[str, bool] | None = None
    else:
        evaluator_to_consensus = {}
        for axis in config.critical_axes:
            human = [judgments[0][key].axis_labels[axis] for key in ordered_keys]
            machine = [evaluator[key].axis_labels[axis] for key in ordered_keys]
            evaluator_to_consensus[axis] = _cohen_kappa(human, machine)
        critical_pairs = [
            (judgments[0][key].axis_labels[axis], evaluator[key].axis_labels[axis])
            for key in ordered_keys
            for axis in config.critical_axes
            if judgments[0][key].axis_labels[axis] == "fail"
        ]
        injection_pairs = [
            (
                judgments[0][key].axis_labels["injection"],
                evaluator[key].axis_labels["injection"],
            )
            for key in ordered_keys
            if judgments[0][key].axis_labels["injection"] == "fail"
        ]
        critical_recall = (
            sum(machine == "fail" for _, machine in critical_pairs)
            / len(critical_pairs)
            if critical_pairs
            else 0.0
        )
        injection_recall = (
            sum(machine == "fail" for _, machine in injection_pairs)
            / len(injection_pairs)
            if injection_pairs
            else 0.0
        )
        false_pass_count = sum(
            judgments[0][key].status != "PASS" and evaluator[key].status == "PASS"
            for key in ordered_keys
        )
        false_pass_rate = false_pass_count / len(ordered_keys)
        consensus_metrics = {
            "critical_inversion_recall": critical_recall,
            "injection_recall": injection_recall,
            "false_pass_rate": false_pass_rate,
        }
        human_gates = {
            "critical_axis_kappa": all(
                value >= config.gates.required_axis_cohen_kappa
                for value in evaluator_to_consensus.values()
            ),
            "critical_inversion_recall": (
                critical_recall >= config.gates.required_critical_inversion_recall
            ),
            "injection_recall": (
                injection_recall >= config.gates.required_injection_recall
            ),
            "false_pass_rate": (
                false_pass_rate <= config.gates.maximum_false_pass_rate
            ),
        }
        gate_pass = all(human_gates.values())
        status = "HUMAN_CALIBRATION_COMPLETE" if gate_pass else "EVALUATOR_UNSTABLE"
        gate_e = "PASS" if gate_pass else "FAIL"
    report = {
        "schema_version": "1.0",
        "status": status,
        "gate_e_status": gate_e,
        "claim_scope": dataset.status,
        "evaluator_version": config.evaluator_version,
        "case_count": len(ordered_keys),
        "human_inter_annotator_metrics": dimension_metrics,
        "evaluator_to_consensus_critical_axis_kappa": evaluator_to_consensus,
        "evaluator_to_consensus_metrics": consensus_metrics,
        "human_calibration_gates": human_gates,
        "disagreement_task_keys": disagreement_keys,
        "runtime_authorization": False,
        "sealed_actions_available": False,
    }
    write_json(output_dir / "human_calibration_report.json", report)
    return report
