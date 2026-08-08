from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
EVALUATOR = ROOT / "poc/scripts/synthetic_retrieval_evaluator.py"
ANNOTATOR = ROOT / "poc/scripts/annotate_synthetic_qrels.py"


def load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def synthetic_queries():
    evaluator = load("synthetic_eval_fixture", EVALUATOR)
    rows = []
    index = 0
    for domain in evaluator.base.DOMAINS:
        author = f"author_{domain}"
        for _ in range(24):
            index += 1
            rows.append(
                {
                    "query_key": f"{index:064x}",
                    "domain": domain,
                    "text": f"Tình huống độc lập số {index}",
                    "as_of_date": None,
                    "stream": "naturalistic_core",
                    "source_type": "synthetic_isolated_author",
                    "diagnostic_cell": None,
                    "topic_author_id": author,
                    "scenario_leakage_reviewed": True,
                }
            )
        for cell, count in evaluator.base.DIAGNOSTIC_CELLS.items():
            for _ in range(count):
                index += 1
                rows.append(
                    {
                        "query_key": f"{index:064x}",
                        "domain": domain,
                        "text": f"Diagnostic độc lập số {index}",
                        "as_of_date": "2026-01-01",
                        "stream": "diagnostic_challenge",
                        "source_type": "synthetic_isolated_author",
                        "diagnostic_cell": cell,
                        "topic_author_id": author,
                        "scenario_leakage_reviewed": True,
                    }
                )
    return evaluator, rows


def test_synthetic_query_contract_accepts_only_frozen_quota() -> None:
    evaluator, rows = synthetic_queries()
    summary = evaluator.validate_queries(rows)
    assert summary["queries"] == 120
    assert summary["streams"] == {
        "naturalistic_core": 72,
        "diagnostic_challenge": 48,
    }
    rows[0]["source_type"] = "deidentified_consultation"
    with pytest.raises(ValueError, match="synthetic source_type"):
        evaluator.validate_queries(rows)


def test_annotation_response_rejects_unknown_pool_item() -> None:
    annotator = load("synthetic_qrel_response_test", ANNOTATOR)
    raw = {
        "positives": [
            {
                "pool_item_id": "unknown",
                "grade": 3,
                "minimal_evidence_quote": "evidence",
                "effective_date_rationale": "eligible",
                "reason": "governing",
            }
        ],
        "manual_research_needed": False,
        "assessment_note": "",
    }
    with pytest.raises(ValueError, match="unknown/duplicate"):
        annotator.validate_response(raw, {"known"}, require_evidence=True)


def test_compact_text_is_bounded_and_deterministic() -> None:
    annotator = load("synthetic_qrel_compact_test", ANNOTATOR)
    text = "Mở đầu chung. " + "Quy định về tiền lương và thời giờ làm việc. " * 100
    first = annotator.compact_text("tiền lương làm việc", text, 500)
    second = annotator.compact_text("tiền lương làm việc", text, 500)
    assert first == second
    assert len(first) <= 500
    assert "tiền lương" in first


def test_assessor_schema_constrains_candidate_identifiers() -> None:
    annotator = load("synthetic_qrel_schema_test", ANNOTATOR)
    schema = annotator.assessor_schema({"item-b", "item-a"})
    item_schema = schema["properties"]["positives"]["items"]
    assert item_schema["properties"]["pool_item_id"]["enum"] == ["item-a", "item-b"]
    assert (
        "enum"
        not in annotator.ASSESSOR_RESPONSE_SCHEMA["properties"]["positives"]["items"]["properties"][
            "pool_item_id"
        ]
    )
