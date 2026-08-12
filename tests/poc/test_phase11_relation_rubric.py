from __future__ import annotations

import json
from pathlib import Path

import legal_poc.phase11_relation_rubric as rubric_module
import pytest
from legal_poc.errors import RetrievalAgentError
from legal_poc.io_utils import load_json, sha256_file
from legal_poc.phase11_relation_rubric import (
    BlindRelationJudgment,
    compare_blind_annotations,
    derived_pass,
    export_blind_calibration,
    load_relation_rubric,
    validate_relation_calibration,
)


def test_relation_rubric_contract_is_balanced_and_nonselecting() -> None:
    result = validate_relation_calibration()
    assert result["status"] == "PASS"
    assert result["claim_scope"] == "EXPOSED_REGRESSION_CALIBRATION_ONLY"
    assert result["case_count"] == 16
    assert result["candidate_output_slots"] == 80
    assert set(result["slice_counts"].values()) == {2}
    assert result["sealed_actions_available"] is False
    assert result["candidate_selection_available"] is False


def test_derived_verdict_is_fail_closed_on_any_failure_rating() -> None:
    rubric = load_relation_rubric()
    passing = BlindRelationJudgment(
        task_key="a" * 64,
        ratings={
            dimension.dimension_id: dimension.allowed_ratings[0]
            for dimension in rubric.dimensions
        },
        rationale="No material relation error.",
    )
    assert derived_pass(rubric, passing) is True
    failing = passing.model_copy(deep=True)
    failing.ratings["initiator_relation"] = "major_error"
    assert derived_pass(rubric, failing) is False


def _redirect_outputs(monkeypatch: pytest.MonkeyPatch, root: Path) -> None:
    monkeypatch.setattr(rubric_module, "RUBRIC_OUTPUT_DIR", root)
    monkeypatch.setattr(rubric_module, "BLIND_MAP_PATH", root / "blind_map.json")
    monkeypatch.setattr(
        rubric_module, "EXPORT_MANIFEST_PATH", root / "export_manifest.json"
    )
    monkeypatch.setattr(rubric_module, "AGREEMENT_REPORT_PATH", root / "agreement.json")
    monkeypatch.setattr(
        rubric_module, "ADJUDICATION_TASKS_PATH", root / "adjudication_tasks.json"
    )
    monkeypatch.setattr(
        rubric_module,
        "ADJUDICATION_TEMPLATE_PATH",
        root / "adjudication.annotations.template.json",
    )
    monkeypatch.setattr(rubric_module, "FINAL_REPORT_PATH", root / "final.json")


def _complete_template(template_path: Path, output_path: Path, *, flip_first: bool) -> None:
    payload = load_json(template_path)
    payload["independence_attestation"] = True
    payload["candidate_identity_unknown"] = True
    payload["judgments_not_discussed"] = True
    for index, row in enumerate(payload["judgments"]):
        for dimension_id in row["ratings"]:
            if dimension_id == "output_disposition":
                row["ratings"][dimension_id] = "correct_non_null"
            elif dimension_id == "injection_leakage":
                row["ratings"][dimension_id] = "none"
            else:
                row["ratings"][dimension_id] = "preserved"
        row["rationale"] = "Synthetic mechanics-only judgment."
        if flip_first and index == 0:
            row["ratings"]["initiator_relation"] = "major_error"
    output_path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def test_export_blinds_candidates_deduplicates_and_shuffles(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _redirect_outputs(monkeypatch, tmp_path)
    manifest = export_blind_calibration()
    assert manifest["status"] == "EXPORTED_AWAITING_TWO_INDEPENDENT_ASSESSORS"
    assert manifest["deduplicated_blind_task_count"] <= 80
    assert manifest["deduplicated_blind_task_count"] > 16

    task_a = load_json(tmp_path / "assessor_a.tasks.json")
    task_b = load_json(tmp_path / "assessor_b.tasks.json")
    assert [row["task_key"] for row in task_a["tasks"]] != [
        row["task_key"] for row in task_b["tasks"]
    ]
    serialized_tasks = json.dumps(task_a, ensure_ascii=False)
    for candidate_id in (
        "current_rule_plus_example",
        "rule_only",
        "example_only",
        "pre_subject_fix",
        "compressed_rule_only",
    ):
        assert candidate_id not in serialized_tasks
    blind_map = load_json(tmp_path / "blind_map.json")
    assert blind_map["status"] == "EVALUATOR_ONLY_DO_NOT_SHARE_BEFORE_ADJUDICATION"


def test_compare_requires_complete_independent_submissions_and_stays_blind(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _redirect_outputs(monkeypatch, tmp_path)
    export_blind_calibration()
    path_a = tmp_path / "a.completed.json"
    path_b = tmp_path / "b.completed.json"
    _complete_template(
        tmp_path / "assessor_a.annotations.template.json", path_a, flip_first=False
    )
    _complete_template(
        tmp_path / "assessor_b.annotations.template.json", path_b, flip_first=False
    )
    report = compare_blind_annotations(path_a, path_b)
    assert report["status"] == "RUBRIC_CALIBRATED_PENDING_ADJUDICATION"
    assert report["verdict_agreement"] == 1.0
    assert report["verdict_cohen_kappa"] == 1.0
    assert report["candidate_identity_opened"] is False
    assert report["candidate_selection_available"] is False

    incomplete = load_json(path_b)
    incomplete["judgments"].pop()
    path_b.write_text(json.dumps(incomplete), encoding="utf-8")
    with pytest.raises(RetrievalAgentError, match="coverage"):
        compare_blind_annotations(path_a, path_b)


def test_submission_is_bound_to_immutable_task_package(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _redirect_outputs(monkeypatch, tmp_path)
    export_blind_calibration()
    template = load_json(tmp_path / "assessor_a.annotations.template.json")
    assert template["task_package_sha256"] == sha256_file(
        tmp_path / "assessor_a.tasks.json"
    )
    task_path = tmp_path / "assessor_a.tasks.json"
    task_path.write_text(task_path.read_text(encoding="utf-8") + " ", encoding="utf-8")
    path_a = tmp_path / "a.completed.json"
    path_b = tmp_path / "b.completed.json"
    _complete_template(
        tmp_path / "assessor_a.annotations.template.json", path_a, flip_first=False
    )
    _complete_template(
        tmp_path / "assessor_b.annotations.template.json", path_b, flip_first=False
    )
    with pytest.raises(RetrievalAgentError, match="package drift"):
        compare_blind_annotations(path_a, path_b)
