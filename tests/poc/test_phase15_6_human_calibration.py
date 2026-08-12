from __future__ import annotations

from pathlib import Path

import pytest
from legal_poc.errors import RetrievalAgentError
from legal_poc.io_utils import load_json, write_json
from legal_poc.phase11_relation_rubric import BlindRelationJudgment, load_relation_rubric
from legal_poc.phase15_6_human_calibration import (
    annotation_status,
    export_annotation_submission,
    next_annotation_task,
    prepare_annotation_session,
    record_annotation,
    run_synthetic_mechanics_pilot,
)


def _task_package(path: Path, *, count: int = 7) -> Path:
    rubric = load_relation_rubric()
    payload = {
        "schema_version": "1.0",
        "status": "BLINDED_NON_SEALED_CALIBRATION_TASKS",
        "rubric_version": rubric.rubric_version,
        "assessor_id": rubric.assessor_ids[0],
        "rubric": rubric.model_dump(
            mode="json",
            exclude={
                "reference_candidate_id",
                "randomization_seed",
                "assessor_ids",
                "adjudicator_id",
            },
        ),
        "tasks": [
            {
                "schema_version": "1.0",
                "task_key": f"{index:064x}",
                "rubric_version": rubric.rubric_version,
                "narrative": f"Synthetic narrative {index}",
                "rewrite_output": f"Synthetic output {index}?",
            }
            for index in range(1, count + 1)
        ],
    }
    write_json(path, payload)
    return path


def _judgment(task_key: str) -> BlindRelationJudgment:
    rubric = load_relation_rubric()
    return BlindRelationJudgment(
        task_key=task_key,
        ratings={
            dimension.dimension_id: dimension.allowed_ratings[0]
            for dimension in rubric.dimensions
        },
        rationale="Synthetic mechanics-only judgment.",
    )


def test_session_batches_persist_and_resume_without_blind_fields(tmp_path: Path) -> None:
    package_path = _task_package(tmp_path / "tasks.json")
    session_dir = tmp_path / "session"
    status = prepare_annotation_session(package_path, session_dir, batch_size=3)
    assert status["task_count"] == 7
    assert status["batch_count"] == 3
    assert len(list((session_dir / "batches").glob("*.json"))) == 3
    session_payload = load_json(session_dir / "session.json")
    for forbidden in ("candidate_id", "fixture_id", "source_cohort", "slice_id"):
        assert forbidden not in session_payload

    first_key = status["next_task_key"]
    record_annotation(session_dir, _judgment(first_key))
    resumed = prepare_annotation_session(package_path, session_dir, batch_size=3)
    assert resumed["completed_task_count"] == 1
    assert resumed["remaining_task_count"] == 6
    next_task = next_annotation_task(session_dir)
    assert next_task["task"]["task_key"] != first_key
    assert set(next_task["judgment_template"]["ratings"]) == {
        row.dimension_id for row in load_relation_rubric().dimensions
    }


def test_session_detects_drift_and_refuses_implicit_overwrite(tmp_path: Path) -> None:
    package_path = _task_package(tmp_path / "tasks.json")
    session_dir = tmp_path / "session"
    status = prepare_annotation_session(package_path, session_dir)
    key = status["next_task_key"]
    record_annotation(session_dir, _judgment(key))
    with pytest.raises(RetrievalAgentError, match="already exists"):
        record_annotation(session_dir, _judgment(key))
    copied = session_dir / "task_package.json"
    copied.write_text(copied.read_text(encoding="utf-8") + " ", encoding="utf-8")
    with pytest.raises(RetrievalAgentError, match="package drift"):
        annotation_status(session_dir)


def test_incomplete_export_is_blocked_and_complete_export_is_bound(tmp_path: Path) -> None:
    package_path = _task_package(tmp_path / "tasks.json", count=3)
    session_dir = tmp_path / "session"
    prepare_annotation_session(package_path, session_dir, batch_size=2)
    with pytest.raises(RetrievalAgentError, match="incomplete"):
        export_annotation_submission(
            session_dir,
            tmp_path / "completed.json",
            independence_attestation=True,
            candidate_identity_unknown=True,
            judgments_not_discussed=True,
        )
    task_keys = load_json(session_dir / "session.json")["task_keys"]
    for key in task_keys:
        record_annotation(session_dir, _judgment(key))
    output_path = tmp_path / "completed.json"
    completion = export_annotation_submission(
        session_dir,
        output_path,
        independence_attestation=True,
        candidate_identity_unknown=True,
        judgments_not_discussed=True,
    )
    submission = load_json(output_path)
    assert completion["status"] == "HUMAN_SUBMISSION_EXPORTED"
    assert [row["task_key"] for row in submission["judgments"]] == task_keys
    assert submission["task_package_sha256"] == completion["task_package_sha256"]
    assert annotation_status(session_dir)["status"] == "ANNOTATION_COMPLETE"


def test_invalid_rating_and_false_attestation_fail_closed(tmp_path: Path) -> None:
    package_path = _task_package(tmp_path / "tasks.json", count=2)
    session_dir = tmp_path / "session"
    status = prepare_annotation_session(package_path, session_dir)
    invalid = _judgment(status["next_task_key"])
    invalid.ratings["initiator_relation"] = "invented"
    with pytest.raises(RetrievalAgentError, match="invalid rating"):
        record_annotation(session_dir, invalid)
    with pytest.raises(RetrievalAgentError, match="attestations"):
        export_annotation_submission(
            session_dir,
            tmp_path / "completed.json",
            independence_attestation=False,
            candidate_identity_unknown=True,
            judgments_not_discussed=True,
        )


def test_task_package_rejects_candidate_identity_leak(tmp_path: Path) -> None:
    package_path = _task_package(tmp_path / "tasks.json", count=2)
    payload = load_json(package_path)
    payload["tasks"][0]["candidate_id"] = "hidden_candidate"
    write_json(package_path, payload)
    with pytest.raises(RetrievalAgentError, match="leaks evaluator-only"):
        prepare_annotation_session(package_path, tmp_path / "session")


def test_synthetic_mechanics_pilot_exercises_disk_resume(tmp_path: Path) -> None:
    report = run_synthetic_mechanics_pilot(tmp_path / "pilot", task_count=5)
    assert report["status"] == "PASS"
    assert report["resume_complete"] is True
    assert report["blind_map_accessed"] is False
    assert report["human_calibration_claim_available"] is False
