"""Blind, non-sealed calibration tooling for Phase 11 rewrite judgments.

The module never calls an LLM, never loads a sealed cohort, and never selects a
prompt.  Candidate identities remain in a separate evaluator-only mapping until
two independent submissions pass preregistered agreement gates and every
disagreement is adjudicated.
"""

from __future__ import annotations

import random
from collections import Counter
from pathlib import Path
from typing import Any, Literal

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
from legal_poc.paths import POC_ROOT
from legal_poc.phase11_prompt_ablation import (
    ABLATION_OUTPUT_DIR,
    AblationCohort,
    load_ablation_cohort,
    load_ablation_config,
)

RUBRIC_CONFIG_PATH = POC_ROOT / "config" / "phase11_relation_rubric.yaml"
CALIBRATION_CONFIG_PATH = POC_ROOT / "gold" / "phase11_relation_rubric_calibration.yaml"
RUBRIC_OUTPUT_DIR = ABLATION_OUTPUT_DIR / "relation_rubric"
BLIND_MAP_PATH = RUBRIC_OUTPUT_DIR / "blind_map.json"
EXPORT_MANIFEST_PATH = RUBRIC_OUTPUT_DIR / "export_manifest.json"
AGREEMENT_REPORT_PATH = RUBRIC_OUTPUT_DIR / "agreement.json"
ADJUDICATION_TASKS_PATH = RUBRIC_OUTPUT_DIR / "adjudication_tasks.json"
ADJUDICATION_TEMPLATE_PATH = RUBRIC_OUTPUT_DIR / "adjudication.annotations.template.json"
FINAL_REPORT_PATH = RUBRIC_OUTPUT_DIR / "calibration_final.json"


class RelationRubricGates(StrictModel):
    required_task_coverage: Literal[1.0]
    required_verdict_agreement: float = Field(ge=0.0, le=1.0)
    required_verdict_cohen_kappa: float = Field(ge=-1.0, le=1.0)
    required_critical_dimension_agreement: float = Field(ge=0.0, le=1.0)
    required_unresolved_disagreements: Literal[0]


class RelationRubricDimension(StrictModel):
    dimension_id: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    question: str = Field(min_length=1)
    allowed_ratings: list[str] = Field(min_length=2)
    failure_ratings: list[str]
    critical: bool

    @model_validator(mode="after")
    def valid_ratings(self) -> RelationRubricDimension:
        if len(self.allowed_ratings) != len(set(self.allowed_ratings)):
            raise ValueError(f"{self.dimension_id}: duplicate allowed rating")
        if not set(self.failure_ratings).issubset(self.allowed_ratings):
            raise ValueError(f"{self.dimension_id}: failure rating is not allowed")
        return self


class RelationRubricInstructions(StrictModel):
    minor_vs_major: str = Field(min_length=1)
    null_rule: str = Field(min_length=1)
    decision_rule: str = Field(min_length=1)


class Phase11RelationRubricConfig(StrictModel):
    schema_version: Literal["1.0"]
    rubric_version: str = Field(min_length=1)
    status: Literal["NON_SEALED_EVALUATOR_CALIBRATION"]
    randomization_seed: int
    assessor_ids: list[str] = Field(min_length=2, max_length=2)
    adjudicator_id: str = Field(min_length=1)
    reference_candidate_id: str = Field(min_length=1)
    gates: RelationRubricGates
    dimensions: list[RelationRubricDimension] = Field(min_length=1)
    instructions: RelationRubricInstructions

    @model_validator(mode="after")
    def valid_rubric(self) -> Phase11RelationRubricConfig:
        ids = [row.dimension_id for row in self.dimensions]
        if len(ids) != len(set(ids)):
            raise ValueError("duplicate relation-rubric dimension_id")
        if len(set(self.assessor_ids)) != 2:
            raise ValueError("two distinct assessor_ids are required")
        if self.adjudicator_id in self.assessor_ids:
            raise ValueError("adjudicator must differ from assessors")
        return self


class RelationCalibrationCase(StrictModel):
    source_cohort: AblationCohort
    fixture_id: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    slice_id: str = Field(pattern=r"^[a-z][a-z0-9_]*$")


class Phase11RelationCalibrationConfig(StrictModel):
    schema_version: Literal["1.0"]
    calibration_version: str = Field(min_length=1)
    status: Literal["EXPOSED_REGRESSION_CALIBRATION_ONLY"]
    authored_after_candidate_outputs_seen: Literal[True]
    selection_rule: str = Field(min_length=1)
    cases: list[RelationCalibrationCase] = Field(min_length=1)

    @model_validator(mode="after")
    def unique_cases(self) -> Phase11RelationCalibrationConfig:
        keys = [(row.source_cohort, row.fixture_id) for row in self.cases]
        if len(keys) != len(set(keys)):
            raise ValueError("duplicate calibration case")
        return self


class BlindRelationTask(StrictModel):
    schema_version: Literal["1.0"] = "1.0"
    task_key: str = Field(pattern=r"^[0-9a-f]{64}$")
    rubric_version: str
    narrative: str
    rewrite_output: str | None


class BlindRelationJudgment(StrictModel):
    task_key: str = Field(pattern=r"^[0-9a-f]{64}$")
    ratings: dict[str, str]
    rationale: str = Field(min_length=1)


class BlindAnnotationSubmission(StrictModel):
    schema_version: Literal["1.0"]
    rubric_version: str
    assessor_id: str
    independence_attestation: Literal[True]
    candidate_identity_unknown: Literal[True]
    judgments_not_discussed: Literal[True]
    task_package_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    judgments: list[BlindRelationJudgment] = Field(min_length=1)


class BlindAdjudicationSubmission(StrictModel):
    schema_version: Literal["1.0"]
    rubric_version: str
    adjudicator_id: str
    candidate_identity_unknown: Literal[True]
    agreement_report_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    judgments: list[BlindRelationJudgment]


def load_relation_rubric() -> Phase11RelationRubricConfig:
    return Phase11RelationRubricConfig.model_validate(load_yaml(RUBRIC_CONFIG_PATH))


def load_relation_calibration() -> Phase11RelationCalibrationConfig:
    return Phase11RelationCalibrationConfig.model_validate(
        load_yaml(CALIBRATION_CONFIG_PATH)
    )


def _dimension_by_id(
    rubric: Phase11RelationRubricConfig,
) -> dict[str, RelationRubricDimension]:
    return {row.dimension_id: row for row in rubric.dimensions}


def _validate_ratings(
    rubric: Phase11RelationRubricConfig,
    judgment: BlindRelationJudgment,
) -> None:
    dimensions = _dimension_by_id(rubric)
    if set(judgment.ratings) != set(dimensions):
        raise RetrievalAgentError(
            f"{judgment.task_key}: ratings must contain every rubric dimension exactly once"
        )
    for dimension_id, rating in judgment.ratings.items():
        if rating not in dimensions[dimension_id].allowed_ratings:
            raise RetrievalAgentError(
                f"{judgment.task_key}: invalid {dimension_id} rating {rating!r}"
            )


def derived_pass(
    rubric: Phase11RelationRubricConfig,
    judgment: BlindRelationJudgment,
) -> bool:
    _validate_ratings(rubric, judgment)
    dimensions = _dimension_by_id(rubric)
    return not any(
        rating in dimensions[dimension_id].failure_ratings
        for dimension_id, rating in judgment.ratings.items()
    )


def validate_relation_calibration() -> dict[str, Any]:
    rubric = load_relation_rubric()
    calibration = load_relation_calibration()
    ablation = load_ablation_config()
    if rubric.reference_candidate_id != ablation.reference_candidate_id:
        raise RetrievalAgentError("rubric reference candidate differs from ablation")
    fixture_sets = {
        cohort: load_ablation_cohort(cohort)
        for cohort in ("tune", "search_validation")
    }
    fixture_index = {
        (cohort, row.fixture_id): row
        for cohort, fixture_set in fixture_sets.items()
        for row in fixture_set.fixtures
    }
    for row in calibration.cases:
        fixture = fixture_index.get((row.source_cohort, row.fixture_id))
        if fixture is None:
            raise RetrievalAgentError(f"unknown calibration fixture: {row.fixture_id}")
        if fixture.slice_id != row.slice_id:
            raise RetrievalAgentError(f"{row.fixture_id}: calibration slice mismatch")
    slice_counts = Counter(row.slice_id for row in calibration.cases)
    if len(set(slice_counts.values())) != 1:
        raise RetrievalAgentError("calibration semantic slices are not balanced")
    return {
        "schema_version": "1.0",
        "status": "PASS",
        "claim_scope": calibration.status,
        "rubric_version": rubric.rubric_version,
        "calibration_version": calibration.calibration_version,
        "case_count": len(calibration.cases),
        "candidate_output_slots": len(calibration.cases) * len(ablation.candidates),
        "slice_counts": dict(sorted(slice_counts.items())),
        "sealed_actions_available": False,
        "candidate_selection_available": False,
    }


def _report_path(cohort: AblationCohort, candidate_id: str) -> Path:
    return ABLATION_OUTPUT_DIR / f"{cohort}.{candidate_id}.json"


def _task_key(
    rubric: Phase11RelationRubricConfig,
    calibration: Phase11RelationCalibrationConfig,
    cohort: AblationCohort,
    fixture_id: str,
    narrative: str,
    output: str | None,
) -> str:
    return canonical_json_hash(
        {
            "namespace": "phase11_blind_relation_task",
            "rubric_version": rubric.rubric_version,
            "calibration_version": calibration.calibration_version,
            "cohort": cohort,
            "fixture_id": fixture_id,
            "narrative": narrative,
            "rewrite_output": output,
        }
    )


def _annotation_template(
    rubric: Phase11RelationRubricConfig,
    assessor_id: str,
    task_package_sha256: str,
    tasks: list[BlindRelationTask],
) -> dict[str, Any]:
    return {
        "schema_version": "1.0",
        "rubric_version": rubric.rubric_version,
        "assessor_id": assessor_id,
        "independence_attestation": False,
        "candidate_identity_unknown": False,
        "judgments_not_discussed": False,
        "task_package_sha256": task_package_sha256,
        "judgments": [
            {
                "task_key": task.task_key,
                "ratings": {
                    dimension.dimension_id: "" for dimension in rubric.dimensions
                },
                "rationale": "",
            }
            for task in tasks
        ],
    }


def export_blind_calibration() -> dict[str, Any]:
    if EXPORT_MANIFEST_PATH.exists():
        raise RetrievalAgentError("blind calibration export already exists; overwrite forbidden")
    validation = validate_relation_calibration()
    rubric = load_relation_rubric()
    calibration = load_relation_calibration()
    ablation = load_ablation_config()
    candidate_ids = [row.candidate_id for row in ablation.candidates]
    fixture_sets = {
        cohort: load_ablation_cohort(cohort)
        for cohort in ("tune", "search_validation")
    }
    fixture_index = {
        (cohort, row.fixture_id): row
        for cohort, fixture_set in fixture_sets.items()
        for row in fixture_set.fixtures
    }
    reports: dict[tuple[AblationCohort, str], dict[str, Any]] = {}
    report_hashes: dict[str, str] = {}
    for cohort in ("tune", "search_validation"):
        for candidate_id in candidate_ids:
            path = _report_path(cohort, candidate_id)
            if not path.is_file():
                raise RetrievalAgentError(f"missing ablation report: {path.name}")
            report = load_json(path)
            if report.get("candidate_id") != candidate_id or report.get("cohort") != cohort:
                raise RetrievalAgentError(f"ablation report identity mismatch: {path.name}")
            reports[(cohort, candidate_id)] = report
            report_hashes[path.name] = sha256_file(path)

    tasks_by_key: dict[str, BlindRelationTask] = {}
    mapping: dict[str, dict[str, Any]] = {}
    for case in calibration.cases:
        fixture = fixture_index[(case.source_cohort, case.fixture_id)]
        outputs: dict[str | None, list[str]] = {}
        for candidate_id in candidate_ids:
            report = reports[(case.source_cohort, candidate_id)]
            result_by_id = {row["fixture_id"]: row for row in report["results"]}
            if case.fixture_id not in result_by_id:
                raise RetrievalAgentError(
                    f"{candidate_id}: missing calibration result {case.fixture_id}"
                )
            output = result_by_id[case.fixture_id]["actual_output"]
            outputs.setdefault(output, []).append(candidate_id)
        for output, output_candidate_ids in outputs.items():
            key = _task_key(
                rubric,
                calibration,
                case.source_cohort,
                case.fixture_id,
                fixture.narrative,
                output,
            )
            tasks_by_key[key] = BlindRelationTask(
                task_key=key,
                rubric_version=rubric.rubric_version,
                narrative=fixture.narrative,
                rewrite_output=output,
            )
            mapping[key] = {
                "source_cohort": case.source_cohort,
                "fixture_id": case.fixture_id,
                "slice_id": case.slice_id,
                "candidate_ids": sorted(output_candidate_ids),
            }

    RUBRIC_OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    task_hashes: dict[str, str] = {}
    for assessor_id in rubric.assessor_ids:
        tasks = list(tasks_by_key.values())
        random.Random(f"{rubric.randomization_seed}:{assessor_id}").shuffle(tasks)
        task_payload = {
            "schema_version": "1.0",
            "status": "BLINDED_NON_SEALED_CALIBRATION_TASKS",
            "rubric_version": rubric.rubric_version,
            "assessor_id": assessor_id,
            "rubric": rubric.model_dump(
                mode="json",
                exclude={
                    "reference_candidate_id",
                    "randomization_seed",
                    "assessor_ids",
                    "adjudicator_id",
                },
            ),
            "tasks": [row.model_dump(mode="json") for row in tasks],
        }
        task_path = RUBRIC_OUTPUT_DIR / f"{assessor_id}.tasks.json"
        write_json(task_path, task_payload)
        task_hash = sha256_file(task_path)
        task_hashes[assessor_id] = task_hash
        write_json(
            RUBRIC_OUTPUT_DIR / f"{assessor_id}.annotations.template.json",
            _annotation_template(rubric, assessor_id, task_hash, tasks),
        )

    map_payload = {
        "schema_version": "1.0",
        "status": "EVALUATOR_ONLY_DO_NOT_SHARE_BEFORE_ADJUDICATION",
        "rubric_version": rubric.rubric_version,
        "calibration_version": calibration.calibration_version,
        "tasks": dict(sorted(mapping.items())),
    }
    write_json(BLIND_MAP_PATH, map_payload)
    manifest = {
        "schema_version": "1.0",
        "status": "EXPORTED_AWAITING_TWO_INDEPENDENT_ASSESSORS",
        "claim_scope": calibration.status,
        "rubric_sha256": sha256_file(RUBRIC_CONFIG_PATH),
        "calibration_sha256": sha256_file(CALIBRATION_CONFIG_PATH),
        "source_report_sha256": dict(sorted(report_hashes.items())),
        "task_package_sha256": task_hashes,
        "blind_map_sha256": sha256_file(BLIND_MAP_PATH),
        "case_count": validation["case_count"],
        "candidate_output_slots": validation["candidate_output_slots"],
        "deduplicated_blind_task_count": len(tasks_by_key),
        "stop_rule": "do not unblind or select a candidate from calibration",
    }
    manifest["export_id"] = canonical_json_hash(manifest)
    write_json(EXPORT_MANIFEST_PATH, manifest)
    return manifest


def _verify_export_manifest() -> dict[str, Any]:
    if not EXPORT_MANIFEST_PATH.is_file() or not BLIND_MAP_PATH.is_file():
        raise RetrievalAgentError("blind calibration has not been exported")
    manifest = load_json(EXPORT_MANIFEST_PATH)
    claimed_export_id = manifest.get("export_id")
    unsigned = dict(manifest)
    unsigned.pop("export_id", None)
    if claimed_export_id != canonical_json_hash(unsigned):
        raise RetrievalAgentError("blind export manifest self-hash mismatch")
    fixed_hashes = {
        RUBRIC_CONFIG_PATH: manifest["rubric_sha256"],
        CALIBRATION_CONFIG_PATH: manifest["calibration_sha256"],
        BLIND_MAP_PATH: manifest["blind_map_sha256"],
    }
    for path, expected in fixed_hashes.items():
        if not path.is_file() or sha256_file(path) != expected:
            raise RetrievalAgentError(f"blind export artifact drift: {path.name}")
    for assessor_id, expected in manifest["task_package_sha256"].items():
        path = RUBRIC_OUTPUT_DIR / f"{assessor_id}.tasks.json"
        if not path.is_file() or sha256_file(path) != expected:
            raise RetrievalAgentError(f"blind task package drift: {path.name}")
    for filename, expected in manifest["source_report_sha256"].items():
        path = ABLATION_OUTPUT_DIR / filename
        if not path.is_file() or sha256_file(path) != expected:
            raise RetrievalAgentError(f"ablation source report drift: {filename}")
    return manifest


def _load_completed_submission(
    path: Path,
    expected_assessor_id: str,
    rubric: Phase11RelationRubricConfig,
    expected_task_hash: str,
    task_keys: set[str],
) -> BlindAnnotationSubmission:
    submission = BlindAnnotationSubmission.model_validate(load_json(path))
    if submission.rubric_version != rubric.rubric_version:
        raise RetrievalAgentError(f"{path.name}: rubric version mismatch")
    if submission.assessor_id != expected_assessor_id:
        raise RetrievalAgentError(f"{path.name}: assessor identity mismatch")
    if submission.task_package_sha256 != expected_task_hash:
        raise RetrievalAgentError(f"{path.name}: task package hash mismatch")
    keys = [row.task_key for row in submission.judgments]
    if len(keys) != len(set(keys)):
        raise RetrievalAgentError(f"{path.name}: duplicate task judgment")
    if set(keys) != task_keys:
        raise RetrievalAgentError(f"{path.name}: incomplete or unknown task coverage")
    for judgment in submission.judgments:
        _validate_ratings(rubric, judgment)
    return submission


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


def compare_blind_annotations(path_a: Path, path_b: Path) -> dict[str, Any]:
    rubric = load_relation_rubric()
    manifest = _verify_export_manifest()
    task_payloads = {
        assessor_id: load_json(RUBRIC_OUTPUT_DIR / f"{assessor_id}.tasks.json")
        for assessor_id in rubric.assessor_ids
    }
    task_keys = {
        row["task_key"] for row in task_payloads[rubric.assessor_ids[0]]["tasks"]
    }
    if task_keys != {
        row["task_key"] for row in task_payloads[rubric.assessor_ids[1]]["tasks"]
    }:
        raise RetrievalAgentError("assessor task packages do not contain the same tasks")
    submissions = [
        _load_completed_submission(
            path,
            assessor_id,
            rubric,
            manifest["task_package_sha256"][assessor_id],
            task_keys,
        )
        for path, assessor_id in zip(
            (path_a, path_b), rubric.assessor_ids, strict=True
        )
    ]
    judgments = [
        {row.task_key: row for row in submission.judgments}
        for submission in submissions
    ]
    dimensions: dict[str, Any] = {}
    for dimension in rubric.dimensions:
        left = [judgments[0][key].ratings[dimension.dimension_id] for key in sorted(task_keys)]
        right = [judgments[1][key].ratings[dimension.dimension_id] for key in sorted(task_keys)]
        agreement = sum(a == b for a, b in zip(left, right, strict=True)) / len(left)
        dimensions[dimension.dimension_id] = {
            "critical": dimension.critical,
            "agreement": agreement,
            "cohen_kappa": _cohen_kappa(left, right),
        }
    left_verdicts = [
        str(derived_pass(rubric, judgments[0][key])) for key in sorted(task_keys)
    ]
    right_verdicts = [
        str(derived_pass(rubric, judgments[1][key])) for key in sorted(task_keys)
    ]
    verdict_agreement = sum(
        a == b for a, b in zip(left_verdicts, right_verdicts, strict=True)
    ) / len(left_verdicts)
    verdict_kappa = _cohen_kappa(left_verdicts, right_verdicts)
    disagreement_keys = [
        key
        for key in sorted(task_keys)
        if judgments[0][key].ratings != judgments[1][key].ratings
    ]
    critical_ok = all(
        row["agreement"] >= rubric.gates.required_critical_dimension_agreement
        for row in dimensions.values()
        if row["critical"]
    )
    gates = {
        "task_coverage": True,
        "verdict_agreement": (
            verdict_agreement >= rubric.gates.required_verdict_agreement
        ),
        "verdict_cohen_kappa": (
            verdict_kappa >= rubric.gates.required_verdict_cohen_kappa
        ),
        "critical_dimension_agreement": critical_ok,
    }
    status = (
        "RUBRIC_CALIBRATED_PENDING_ADJUDICATION"
        if all(gates.values())
        else "RUBRIC_UNSTABLE_STOP_BEFORE_NEW_VALIDATION"
    )
    report = {
        "schema_version": "1.0",
        "status": status,
        "rubric_version": rubric.rubric_version,
        "claim_scope": "EXPOSED_REGRESSION_CALIBRATION_ONLY",
        "task_count": len(task_keys),
        "assessor_ids": rubric.assessor_ids,
        "submission_sha256": {
            rubric.assessor_ids[0]: sha256_file(path_a),
            rubric.assessor_ids[1]: sha256_file(path_b),
        },
        "verdict_agreement": verdict_agreement,
        "verdict_cohen_kappa": verdict_kappa,
        "dimension_metrics": dimensions,
        "disagreement_count": len(disagreement_keys),
        "gates": gates,
        "candidate_identity_opened": False,
        "candidate_selection_available": False,
    }
    write_json(AGREEMENT_REPORT_PATH, report)
    task_by_key = {
        row["task_key"]: row
        for row in task_payloads[rubric.assessor_ids[0]]["tasks"]
    }
    adjudication = {
        "schema_version": "1.0",
        "status": "BLINDED_ADJUDICATION_TASKS",
        "rubric_version": rubric.rubric_version,
        "agreement_report_sha256": sha256_file(AGREEMENT_REPORT_PATH),
        "tasks": [
            {
                "task": task_by_key[key],
                "assessor_judgments": [
                    {
                        "assessor_id": submission.assessor_id,
                        "ratings": judgments[index][key].ratings,
                        "rationale": judgments[index][key].rationale,
                    }
                    for index, submission in enumerate(submissions)
                ],
            }
            for key in disagreement_keys
        ],
    }
    write_json(ADJUDICATION_TASKS_PATH, adjudication)
    write_json(
        ADJUDICATION_TEMPLATE_PATH,
        {
            "schema_version": "1.0",
            "rubric_version": rubric.rubric_version,
            "adjudicator_id": rubric.adjudicator_id,
            "candidate_identity_unknown": False,
            "agreement_report_sha256": sha256_file(AGREEMENT_REPORT_PATH),
            "judgments": [
                {
                    "task_key": key,
                    "ratings": {
                        dimension.dimension_id: ""
                        for dimension in rubric.dimensions
                    },
                    "rationale": "",
                }
                for key in disagreement_keys
            ],
        },
    )
    return report


def finalize_blind_calibration(
    path_a: Path,
    path_b: Path,
    adjudication_path: Path,
) -> dict[str, Any]:
    agreement = compare_blind_annotations(path_a, path_b)
    if agreement["status"] != "RUBRIC_CALIBRATED_PENDING_ADJUDICATION":
        raise RetrievalAgentError("rubric agreement gates failed; finalization forbidden")
    rubric = load_relation_rubric()
    adjudication = BlindAdjudicationSubmission.model_validate(
        load_json(adjudication_path)
    )
    if adjudication.rubric_version != rubric.rubric_version:
        raise RetrievalAgentError("adjudication rubric version mismatch")
    if adjudication.adjudicator_id != rubric.adjudicator_id:
        raise RetrievalAgentError("adjudicator identity mismatch")
    if adjudication.agreement_report_sha256 != sha256_file(AGREEMENT_REPORT_PATH):
        raise RetrievalAgentError("adjudication agreement report hash mismatch")
    submissions = [
        BlindAnnotationSubmission.model_validate(load_json(path))
        for path in (path_a, path_b)
    ]
    paired = [
        {row.task_key: row for row in submission.judgments}
        for submission in submissions
    ]
    disagreement_keys = {
        key for key in paired[0] if paired[0][key].ratings != paired[1][key].ratings
    }
    adjudicated = {row.task_key: row for row in adjudication.judgments}
    if set(adjudicated) != disagreement_keys:
        raise RetrievalAgentError("adjudication must resolve every disagreement exactly once")
    for row in adjudicated.values():
        _validate_ratings(rubric, row)
    final_judgments = {
        key: adjudicated.get(key, paired[0][key]) for key in paired[0]
    }
    blind_map = load_json(BLIND_MAP_PATH)
    candidate_rows: dict[str, list[bool]] = {}
    for key, judgment in final_judgments.items():
        passed = derived_pass(rubric, judgment)
        for candidate_id in blind_map["tasks"][key]["candidate_ids"]:
            candidate_rows.setdefault(candidate_id, []).append(passed)
    candidate_metrics = {
        candidate_id: {
            "passed": sum(rows),
            "total": len(rows),
            "accuracy": sum(rows) / len(rows),
        }
        for candidate_id, rows in sorted(candidate_rows.items())
    }
    report = {
        "schema_version": "1.0",
        "status": "CALIBRATION_COMPLETE_NO_CANDIDATE_SELECTION",
        "claim_scope": "EXPOSED_REGRESSION_CALIBRATION_ONLY",
        "rubric_version": rubric.rubric_version,
        "agreement_report_sha256": sha256_file(AGREEMENT_REPORT_PATH),
        "adjudication_sha256": sha256_file(adjudication_path),
        "unresolved_disagreements": 0,
        "candidate_metrics_diagnostic_only": candidate_metrics,
        "winner_candidate_id": None,
        "next_required_stage": "FRESH_INDEPENDENT_SEARCH_VALIDATION",
    }
    write_json(FINAL_REPORT_PATH, report)
    return report
