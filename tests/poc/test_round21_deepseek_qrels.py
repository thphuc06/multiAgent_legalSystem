from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
RUNNER = ROOT / "poc/scripts/annotate_synthetic_qrels_round21.py"


def load_runner():
    spec = importlib.util.spec_from_file_location("round21_deepseek_qrel_test", RUNNER)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def fake_query():
    return {
        "query_key": "1" * 64,
        "domain": "lao_dong",
        "as_of_date": None,
        "text": "mẫu nào có tín hiệu chính",
    }


def fake_candidates(count: int = 42):
    return [
        {
            "pool_item_id": f"{index:064x}",
            "source_doc_name": f"Nguồn giả {index}",
            "dieu_title": f"Mục giả {index}",
            "provision_text": f"Nội dung hoàn toàn giả {index} có tín hiệu chính.",
            "owner_id": f"owner-{index}",
            "dieu_id": f"dieu-{index}",
            "version_id": f"version-{index}",
        }
        for index in range(1, count + 1)
    ]


def test_short_key_mapping_is_deterministic_role_separated_and_hides_pool_ids() -> None:
    runner = load_runner()
    query = fake_query()
    rows = fake_candidates()
    first, first_map, first_hash = runner.short_key_context(query, rows, runner.ASSESSORS[0], 320)
    repeat, repeat_map, repeat_hash = runner.short_key_context(
        query, rows, runner.ASSESSORS[0], 320
    )
    second, second_map, second_hash = runner.short_key_context(
        query, rows, runner.ASSESSORS[1], 320
    )
    assert first == repeat
    assert list(first_map) == [f"c{index:03d}" for index in range(1, 43)]
    assert first_hash == repeat_hash
    assert [row["pool_item_id"] for row in first_map.values()] == [
        row["pool_item_id"] for row in repeat_map.values()
    ]
    assert first_hash != second_hash
    assert [row["pool_item_id"] for row in first_map.values()] != [
        row["pool_item_id"] for row in second_map.values()
    ]
    serialized = json.dumps(first + second, ensure_ascii=False)
    assert not any(row["pool_item_id"] in serialized for row in rows)


def test_assessor_grade_map_accepts_omitted_zero_and_requires_grade3() -> None:
    runner = load_runner()
    clean = runner.validate_assessor_response(
        {
            "grades": {"c003": 3, "c017": 1},
            "manual_research_needed": False,
            "assessment_note": "ok",
        },
        {"c003", "c017", "c018"},
    )
    assert clean["grades"] == {"c003": 3, "c017": 1}
    assert "c018" not in clean["grades"]
    with pytest.raises(ValueError, match="grade 3"):
        runner.validate_assessor_response(
            {
                "grades": {"c003": 2},
                "manual_research_needed": False,
                "assessment_note": "",
            },
            {"c003"},
        )


@pytest.mark.parametrize("grade", [0, 4, True, "3", 1.5])
def test_grade_map_rejects_invalid_grade(grade) -> None:
    runner = load_runner()
    with pytest.raises(ValueError, match="grade"):
        runner.validate_assessor_response(
            {
                "grades": {"c001": grade},
                "manual_research_needed": True,
                "assessment_note": "",
            },
            {"c001"},
        )


def test_grade_map_rejects_unknown_key_missing_field_and_raw_uuid() -> None:
    runner = load_runner()
    with pytest.raises(ValueError, match="unknown"):
        runner.validate_assessor_response(
            {
                "grades": {"c999": 3},
                "manual_research_needed": False,
                "assessment_note": "",
            },
            {"c001"},
        )
    with pytest.raises(ValueError, match="fields"):
        runner.validate_assessor_response(
            {"grades": {"c001": 3}, "manual_research_needed": False}, {"c001"}
        )
    with pytest.raises(ValueError, match="raw identifier"):
        runner.validate_assessor_response(
            {
                "grades": {"c001": 3},
                "manual_research_needed": False,
                "assessment_note": "a" * 64,
            },
            {"c001"},
        )


def test_adjudicator_requires_complete_evidence_and_exact_quote() -> None:
    runner = load_runner()
    by_key = {"c001": {"provision_text": "Đầu câu. Bằng chứng chính xác. Cuối câu."}}
    clean = runner.validate_adjudicator_response(
        {
            "grades": {
                "c001": {
                    "grade": 3,
                    "minimal_evidence_quote": "Bằng chứng chính xác.",
                    "effective_date_rationale": "Đúng thời điểm giả lập.",
                    "reason": "Khớp tín hiệu.",
                }
            },
            "manual_research_needed": False,
            "assessment_note": "",
        },
        by_key,
    )
    assert clean["grades"]["c001"]["grade"] == 3
    invalid = {
        "grades": {
            "c001": {
                "grade": 3,
                "minimal_evidence_quote": "Câu không có trong candidate.",
                "effective_date_rationale": "Đúng thời điểm giả lập.",
                "reason": "Khớp tín hiệu.",
            }
        },
        "manual_research_needed": False,
        "assessment_note": "",
    }
    with pytest.raises(ValueError, match="not in candidate"):
        runner.validate_adjudicator_response(invalid, by_key)
    del invalid["grades"]["c001"]["reason"]
    with pytest.raises(ValueError, match="fields"):
        runner.validate_adjudicator_response(invalid, by_key)


def test_resume_rows_reject_duplicates_and_tampering(tmp_path: Path) -> None:
    runner = load_runner()
    role = runner.ASSESSORS[0]
    row = {
        "query_key": "1" * 64,
        "role_id": role,
        "request_hash": "2" * 64,
        "response_content_sha256": "3" * 64,
        "mapping_hash": "4" * 64,
        "elapsed_seconds": 1.0,
        "grades": {"c001": 3},
        "manual_research_needed": False,
        "assessment_note": "",
    }
    row["row_id"] = runner.base.object_hash(row)
    path = tmp_path / "rows.jsonl"
    path.write_text(json.dumps(row, ensure_ascii=False) + "\n", encoding="utf-8")
    loaded = runner._read_unique_rows(path, role)
    assert set(loaded) == {"1" * 64}
    path.write_text(
        json.dumps(row, ensure_ascii=False) + "\n" + json.dumps(row, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    with pytest.raises(RuntimeError, match="duplicate"):
        runner._read_unique_rows(path, role)
    altered = dict(row)
    altered["assessment_note"] = "changed"
    path.write_text(json.dumps(altered, ensure_ascii=False) + "\n", encoding="utf-8")
    with pytest.raises(RuntimeError, match="self-hash"):
        runner._read_unique_rows(path, role)


def test_backend_requirements_fail_closed_without_fallback(monkeypatch) -> None:
    runner = load_runner()
    monkeypatch.delenv("LLM_BACKEND", raising=False)
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    with pytest.raises(RuntimeError, match="LLM_BACKEND=deepseek"):
        runner.require_environment()
    monkeypatch.setenv("LLM_BACKEND", "deepseek")
    with pytest.raises(RuntimeError, match="DEEPSEEK_API_KEY"):
        runner.require_environment()
