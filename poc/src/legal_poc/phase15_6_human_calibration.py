"""Crash-safe human annotation sessions for Phase 15.6 Gate H.

This module is deliberately operational only.  It consumes already-blinded
Phase 11 relation-rubric task packages, writes one immutable judgment per
task, and exports the existing ``BlindAnnotationSubmission`` contract.  It
never reads the evaluator-only blind map and never calls an LLM.
"""

from __future__ import annotations

import shutil
import time
from pathlib import Path
from typing import Any, Literal

from pydantic import Field, model_validator

from legal_poc.errors import RetrievalAgentError
from legal_poc.io_utils import canonical_json_hash, load_json, sha256_file, write_json
from legal_poc.models import StrictModel
from legal_poc.phase11_relation_rubric import (
    BlindAnnotationSubmission,
    BlindRelationJudgment,
    BlindRelationTask,
    RelationRubricDimension,
    load_relation_rubric,
)

SESSION_MANIFEST_NAME = "session.json"
TASK_PACKAGE_NAME = "task_package.json"
JUDGMENT_DIR_NAME = "judgments"
BATCH_DIR_NAME = "batches"
COMPLETION_MANIFEST_NAME = "completion.json"

_FORBIDDEN_BLIND_FIELDS = {
    "candidate_id",
    "candidate_ids",
    "reference_candidate_id",
    "fixture_id",
    "source_cohort",
    "slice_id",
    "blind_map_sha256",
}


class AssessorRubric(StrictModel):
    schema_version: Literal["1.0"]
    rubric_version: str = Field(min_length=1)
    status: Literal["NON_SEALED_EVALUATOR_CALIBRATION"]
    gates: dict[str, Any]
    dimensions: list[RelationRubricDimension] = Field(min_length=1)
    instructions: dict[str, str]


class AssessorTaskPackage(StrictModel):
    schema_version: Literal["1.0"]
    status: Literal["BLINDED_NON_SEALED_CALIBRATION_TASKS"]
    rubric_version: str = Field(min_length=1)
    assessor_id: str = Field(min_length=1)
    rubric: AssessorRubric
    tasks: list[BlindRelationTask] = Field(min_length=1)

    @model_validator(mode="after")
    def consistent(self) -> AssessorTaskPackage:
        if self.rubric.rubric_version != self.rubric_version:
            raise ValueError("embedded rubric version mismatch")
        keys = [row.task_key for row in self.tasks]
        if len(keys) != len(set(keys)):
            raise ValueError("duplicate blinded task key")
        if any(row.rubric_version != self.rubric_version for row in self.tasks):
            raise ValueError("task rubric version mismatch")
        return self


class AnnotationSessionManifest(StrictModel):
    schema_version: Literal["1.0"]
    status: Literal["ANNOTATION_IN_PROGRESS", "ANNOTATION_COMPLETE"]
    session_id: str = Field(pattern=r"^[0-9a-f]{64}$")
    assessor_id: str
    rubric_version: str
    task_package_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    task_count: int = Field(gt=0)
    batch_size: int = Field(ge=1, le=20)
    batch_count: int = Field(gt=0)
    task_keys: list[str]
    blind_map_accessed: Literal[False]
    candidate_identity_available: Literal[False]

    @model_validator(mode="after")
    def complete_keys(self) -> AnnotationSessionManifest:
        if len(self.task_keys) != self.task_count or len(set(self.task_keys)) != len(
            self.task_keys
        ):
            raise ValueError("session task keys do not match task count")
        return self


class StoredBlindJudgment(StrictModel):
    schema_version: Literal["1.0"] = "1.0"
    session_id: str = Field(pattern=r"^[0-9a-f]{64}$")
    assessor_id: str
    task_package_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    judgment: BlindRelationJudgment


def _find_forbidden_fields(value: Any, path: str = "$") -> list[str]:
    found: list[str] = []
    if isinstance(value, dict):
        for key, child in value.items():
            child_path = f"{path}.{key}"
            if key in _FORBIDDEN_BLIND_FIELDS:
                found.append(child_path)
            found.extend(_find_forbidden_fields(child, child_path))
    elif isinstance(value, list):
        for index, child in enumerate(value):
            found.extend(_find_forbidden_fields(child, f"{path}[{index}]"))
    return found


def load_assessor_task_package(path: Path) -> AssessorTaskPackage:
    raw = load_json(path)
    forbidden = _find_forbidden_fields(raw)
    if forbidden:
        raise RetrievalAgentError(
            "assessor task package leaks evaluator-only fields: " + ", ".join(forbidden)
        )
    package = AssessorTaskPackage.model_validate(raw)
    current = load_relation_rubric()
    if package.rubric_version != current.rubric_version:
        raise RetrievalAgentError("assessor task package rubric version drift")
    expected_dimensions = [row.model_dump(mode="json") for row in current.dimensions]
    actual_dimensions = [row.model_dump(mode="json") for row in package.rubric.dimensions]
    if actual_dimensions != expected_dimensions:
        raise RetrievalAgentError("embedded assessor rubric dimension drift")
    return package


def _manifest_path(session_dir: Path) -> Path:
    return session_dir / SESSION_MANIFEST_NAME


def _load_session(session_dir: Path) -> tuple[AnnotationSessionManifest, AssessorTaskPackage]:
    manifest_path = _manifest_path(session_dir)
    package_path = session_dir / TASK_PACKAGE_NAME
    if not manifest_path.is_file() or not package_path.is_file():
        raise RetrievalAgentError("annotation session is incomplete or missing")
    manifest = AnnotationSessionManifest.model_validate(load_json(manifest_path))
    if sha256_file(package_path) != manifest.task_package_sha256:
        raise RetrievalAgentError("annotation task package drift")
    package = load_assessor_task_package(package_path)
    if package.assessor_id != manifest.assessor_id:
        raise RetrievalAgentError("annotation session assessor mismatch")
    if [row.task_key for row in package.tasks] != manifest.task_keys:
        raise RetrievalAgentError("annotation session task order drift")
    expected_session_id = canonical_json_hash(
        {
            "namespace": "phase15_6_human_annotation_session",
            "assessor_id": manifest.assessor_id,
            "rubric_version": manifest.rubric_version,
            "task_package_sha256": manifest.task_package_sha256,
            "batch_size": manifest.batch_size,
        }
    )
    if expected_session_id != manifest.session_id:
        raise RetrievalAgentError("annotation session identity mismatch")
    return manifest, package


def prepare_annotation_session(
    task_package_path: Path, session_dir: Path, *, batch_size: int = 8
) -> dict[str, Any]:
    if not 1 <= batch_size <= 20:
        raise RetrievalAgentError("batch_size must be between 1 and 20")
    package = load_assessor_task_package(task_package_path)
    task_hash = sha256_file(task_package_path)
    session_id = canonical_json_hash(
        {
            "namespace": "phase15_6_human_annotation_session",
            "assessor_id": package.assessor_id,
            "rubric_version": package.rubric_version,
            "task_package_sha256": task_hash,
            "batch_size": batch_size,
        }
    )
    if _manifest_path(session_dir).exists():
        manifest, _ = _load_session(session_dir)
        if manifest.session_id != session_id:
            raise RetrievalAgentError("existing session is bound to different inputs")
        return annotation_status(session_dir)
    if session_dir.exists() and any(session_dir.iterdir()):
        raise RetrievalAgentError("refusing to prepare into a nonempty session directory")

    session_dir.mkdir(parents=True, exist_ok=True)
    copied_package = session_dir / TASK_PACKAGE_NAME
    shutil.copyfile(task_package_path, copied_package)
    if sha256_file(copied_package) != task_hash:
        raise RetrievalAgentError("copied task package hash mismatch")
    (session_dir / JUDGMENT_DIR_NAME).mkdir()
    batch_dir = session_dir / BATCH_DIR_NAME
    batch_dir.mkdir()
    tasks = package.tasks
    batch_count = (len(tasks) + batch_size - 1) // batch_size
    for index in range(batch_count):
        rows = tasks[index * batch_size : (index + 1) * batch_size]
        write_json(
            batch_dir / f"batch_{index + 1:03d}.json",
            {
                "schema_version": "1.0",
                "status": "BLINDED_BOUNDED_ANNOTATION_BATCH",
                "session_id": session_id,
                "assessor_id": package.assessor_id,
                "task_package_sha256": task_hash,
                "batch_index": index + 1,
                "batch_count": batch_count,
                "tasks": [row.model_dump(mode="json") for row in rows],
            },
        )
    manifest = AnnotationSessionManifest(
        schema_version="1.0",
        status="ANNOTATION_IN_PROGRESS",
        session_id=session_id,
        assessor_id=package.assessor_id,
        rubric_version=package.rubric_version,
        task_package_sha256=task_hash,
        task_count=len(tasks),
        batch_size=batch_size,
        batch_count=batch_count,
        task_keys=[row.task_key for row in tasks],
        blind_map_accessed=False,
        candidate_identity_available=False,
    )
    write_json(_manifest_path(session_dir), manifest.model_dump(mode="json"))
    return annotation_status(session_dir)


def _validate_judgment(
    manifest: AnnotationSessionManifest, judgment: BlindRelationJudgment
) -> None:
    if judgment.task_key not in set(manifest.task_keys):
        raise RetrievalAgentError("judgment task key is not in this session")
    rubric = load_relation_rubric()
    dimensions = {row.dimension_id: row for row in rubric.dimensions}
    if set(judgment.ratings) != set(dimensions):
        raise RetrievalAgentError("judgment must rate every rubric dimension exactly once")
    for dimension_id, rating in judgment.ratings.items():
        if rating not in dimensions[dimension_id].allowed_ratings:
            raise RetrievalAgentError(
                f"invalid rating for {dimension_id}: {rating!r}"
            )


def record_annotation(
    session_dir: Path, judgment: BlindRelationJudgment, *, replace: bool = False
) -> dict[str, Any]:
    manifest, _ = _load_session(session_dir)
    _validate_judgment(manifest, judgment)
    output_path = session_dir / JUDGMENT_DIR_NAME / f"{judgment.task_key}.json"
    if output_path.exists() and not replace:
        raise RetrievalAgentError("judgment already exists; use explicit replace to revise")
    stored = StoredBlindJudgment(
        session_id=manifest.session_id,
        assessor_id=manifest.assessor_id,
        task_package_sha256=manifest.task_package_sha256,
        judgment=judgment,
    )
    write_json(output_path, stored.model_dump(mode="json"))
    return annotation_status(session_dir)


def _stored_judgments(
    session_dir: Path, manifest: AnnotationSessionManifest
) -> dict[str, BlindRelationJudgment]:
    rows: dict[str, BlindRelationJudgment] = {}
    judgment_dir = session_dir / JUDGMENT_DIR_NAME
    for path in judgment_dir.glob("*.json"):
        stored = StoredBlindJudgment.model_validate(load_json(path))
        if (
            stored.session_id != manifest.session_id
            or stored.assessor_id != manifest.assessor_id
            or stored.task_package_sha256 != manifest.task_package_sha256
        ):
            raise RetrievalAgentError(f"stored judgment binding mismatch: {path.name}")
        _validate_judgment(manifest, stored.judgment)
        if stored.judgment.task_key in rows:
            raise RetrievalAgentError("duplicate stored judgment task key")
        rows[stored.judgment.task_key] = stored.judgment
    unknown = set(rows) - set(manifest.task_keys)
    if unknown:
        raise RetrievalAgentError("session contains unknown judgment files")
    return rows


def annotation_status(session_dir: Path) -> dict[str, Any]:
    manifest, _ = _load_session(session_dir)
    rows = _stored_judgments(session_dir, manifest)
    completed = len(rows)
    next_key = next((key for key in manifest.task_keys if key not in rows), None)
    complete_batches = sum(
        all(key in rows for key in manifest.task_keys[start : start + manifest.batch_size])
        for start in range(0, manifest.task_count, manifest.batch_size)
    )
    return {
        "schema_version": "1.0",
        "status": (
            "ANNOTATION_COMPLETE"
            if completed == manifest.task_count
            else "ANNOTATION_IN_PROGRESS"
        ),
        "session_id": manifest.session_id,
        "assessor_id": manifest.assessor_id,
        "task_package_sha256": manifest.task_package_sha256,
        "completed_task_count": completed,
        "remaining_task_count": manifest.task_count - completed,
        "task_count": manifest.task_count,
        "completed_batch_count": complete_batches,
        "batch_count": manifest.batch_count,
        "next_task_key": next_key,
        "blind_map_accessed": False,
        "candidate_identity_available": False,
    }


def next_annotation_task(session_dir: Path) -> dict[str, Any]:
    manifest, package = _load_session(session_dir)
    rows = _stored_judgments(session_dir, manifest)
    task = next((row for row in package.tasks if row.task_key not in rows), None)
    return {
        "schema_version": "1.0",
        "status": "ANNOTATION_COMPLETE" if task is None else "TASK_READY",
        "session_id": manifest.session_id,
        "assessor_id": manifest.assessor_id,
        "rubric": package.rubric.model_dump(mode="json"),
        "task": None if task is None else task.model_dump(mode="json"),
        "judgment_template": (
            None
            if task is None
            else {
                "task_key": task.task_key,
                "ratings": {
                    dimension.dimension_id: ""
                    for dimension in package.rubric.dimensions
                },
                "rationale": "",
            }
        ),
        "blind_map_accessed": False,
        "candidate_identity_available": False,
    }


def export_annotation_submission(
    session_dir: Path,
    output_path: Path,
    *,
    independence_attestation: bool,
    candidate_identity_unknown: bool,
    judgments_not_discussed: bool,
) -> dict[str, Any]:
    if not (
        independence_attestation
        and candidate_identity_unknown
        and judgments_not_discussed
    ):
        raise RetrievalAgentError("all human-independence attestations must be true")
    if output_path.exists():
        raise RetrievalAgentError("completed submission already exists; overwrite forbidden")
    manifest, _ = _load_session(session_dir)
    rows = _stored_judgments(session_dir, manifest)
    if set(rows) != set(manifest.task_keys):
        raise RetrievalAgentError("cannot export an incomplete annotation session")
    submission = BlindAnnotationSubmission(
        schema_version="1.0",
        rubric_version=manifest.rubric_version,
        assessor_id=manifest.assessor_id,
        independence_attestation=True,
        candidate_identity_unknown=True,
        judgments_not_discussed=True,
        task_package_sha256=manifest.task_package_sha256,
        judgments=[rows[key] for key in manifest.task_keys],
    )
    write_json(output_path, submission.model_dump(mode="json"))
    completion = {
        "schema_version": "1.0",
        "status": "HUMAN_SUBMISSION_EXPORTED",
        "session_id": manifest.session_id,
        "assessor_id": manifest.assessor_id,
        "task_package_sha256": manifest.task_package_sha256,
        "task_count": manifest.task_count,
        "submission_sha256": sha256_file(output_path),
        "judgment_sha256": {
            key: sha256_file(session_dir / JUDGMENT_DIR_NAME / f"{key}.json")
            for key in manifest.task_keys
        },
        "blind_map_accessed": False,
        "candidate_identity_available": False,
        "next_required_stage": "SECOND_INDEPENDENT_ASSESSOR_OR_BLIND_COMPARISON",
    }
    write_json(session_dir / COMPLETION_MANIFEST_NAME, completion)
    finished = manifest.model_copy(update={"status": "ANNOTATION_COMPLETE"})
    write_json(_manifest_path(session_dir), finished.model_dump(mode="json"))
    return completion


def run_synthetic_mechanics_pilot(output_dir: Path, *, task_count: int = 8) -> dict[str, Any]:
    """Exercise persistence/resume/export with synthetic, non-legal task text."""
    if not 2 <= task_count <= 20:
        raise RetrievalAgentError("synthetic pilot task_count must be between 2 and 20")
    if output_dir.exists() and any(output_dir.iterdir()):
        raise RetrievalAgentError("synthetic pilot output directory must be empty")
    output_dir.mkdir(parents=True, exist_ok=True)
    rubric = load_relation_rubric()
    assessor_id = rubric.assessor_ids[0]
    tasks = [
        BlindRelationTask(
            task_key=canonical_json_hash({"synthetic_mechanics_task": index}),
            rubric_version=rubric.rubric_version,
            narrative=f"Synthetic mechanics narrative {index}.",
            rewrite_output=f"Synthetic mechanics output {index}?",
        )
        for index in range(task_count)
    ]
    package_path = output_dir / "synthetic.tasks.json"
    write_json(
        package_path,
        {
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
        },
    )
    session_dir = output_dir / "session"
    prepare_annotation_session(package_path, session_dir, batch_size=3)
    latencies_ms: list[float] = []
    for task in tasks:
        ratings = {
            dimension.dimension_id: dimension.allowed_ratings[0]
            for dimension in rubric.dimensions
        }
        started = time.perf_counter()
        record_annotation(
            session_dir,
            BlindRelationJudgment(
                task_key=task.task_key,
                ratings=ratings,
                rationale="Synthetic mechanics-only annotation.",
            ),
        )
        latencies_ms.append((time.perf_counter() - started) * 1000)
    # Reloading the session here exercises the same disk-only resume path used
    # after an interrupted human annotation run.
    resumed_status = annotation_status(session_dir)
    submission_path = output_dir / "synthetic.completed.json"
    completion = export_annotation_submission(
        session_dir,
        submission_path,
        independence_attestation=True,
        candidate_identity_unknown=True,
        judgments_not_discussed=True,
    )
    ordered = sorted(latencies_ms)
    p95_index = min(len(ordered) - 1, int(0.95 * len(ordered)))
    report = {
        "schema_version": "1.0",
        "status": "PASS",
        "claim_scope": "SYNTHETIC_OPERATIONAL_MECHANICS_ONLY",
        "task_count": task_count,
        "resume_complete": resumed_status["remaining_task_count"] == 0,
        "submission_sha256": completion["submission_sha256"],
        "record_latency_ms": {
            "median": ordered[len(ordered) // 2],
            "p95": ordered[p95_index],
        },
        "blind_map_accessed": False,
        "candidate_identity_available": False,
        "human_calibration_claim_available": False,
    }
    write_json(output_dir / "synthetic_pilot_report.json", report)
    return report
