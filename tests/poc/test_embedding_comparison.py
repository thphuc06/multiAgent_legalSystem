from __future__ import annotations

import json
from pathlib import Path

import legal_poc.embedding_comparison as comparison_module
import numpy as np
import pytest
from legal_poc.embedding_comparison import (
    _retrieve,
    candidate_embedding_config,
    decide_candidate,
    materialize_comparison_queries,
    validate_comparison_contract,
)
from legal_poc.environment import (
    load_domain_taxonomy,
    load_embedding_candidate_config,
    load_embedding_comparison_gold,
    load_embedding_config,
    load_retrieval_gold,
)
from legal_poc.errors import EmbeddingValidationError
from legal_poc.models import EmbeddingCandidateConfig
from pydantic import ValidationError


def _candidate_config(**candidate_overrides: object) -> EmbeddingCandidateConfig:
    raw = load_embedding_candidate_config().model_dump()
    raw["candidate"].update(candidate_overrides)
    return EmbeddingCandidateConfig.model_validate(raw)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("revision", "0" * 39),
        ("expected_dimension", 768),
        ("native_max_seq_length", 512),
        ("evaluation_max_seq_length", 8192),
        ("truncate_dim", 768),
        ("trust_remote_code", True),
        ("query_prefix", "query: "),
        ("document_prefix", "passage: "),
    ],
)
def test_candidate_model_contract_rejects_drift(
    field: str,
    value: object,
) -> None:
    with pytest.raises(ValidationError):
        _candidate_config(**{field: value})


def test_candidate_effective_config_changes_only_model_window_contract() -> None:
    candidate = load_embedding_candidate_config()
    baseline = load_embedding_config()

    effective = candidate_embedding_config(candidate, baseline)

    assert effective.model.canonical_id == candidate.candidate.canonical_id
    assert effective.model.expected_dimension == 1024
    assert effective.model.max_seq_length == 512
    assert effective.model.query_prefix == ""
    assert effective.model.document_prefix == ""
    assert effective.model.truncate_dim is None
    assert effective.input_contract == baseline.input_contract


def test_comparison_gold_is_balanced_and_materializes_base_targets() -> None:
    config = load_embedding_candidate_config()
    baseline_gold = load_retrieval_gold()
    comparison_gold = load_embedding_comparison_gold()
    taxonomy = load_domain_taxonomy()

    rows = materialize_comparison_queries(baseline_gold, comparison_gold)
    base_by_id = {row.query_id: row for row in baseline_gold.queries}
    comparison_by_id = {row.query_id: row for row in comparison_gold.queries}

    assert len(rows) == config.evaluation.dev_queries + config.evaluation.test_queries
    assert sum(row.split == "dev" for row in rows) == config.evaluation.dev_queries
    assert sum(row.split == "test" for row in rows) == config.evaluation.test_queries
    for domain in taxonomy.label_ids:
        assert sum(row.domain == domain for row in rows) == (
            config.evaluation.queries_per_domain
        )
    for row in rows:
        comparison = comparison_by_id[row.query_id]
        base = base_by_id[comparison.base_query_id]
        assert row.expected_dieu_id == base.expected_dieu_id
        assert row.expected_version_id == base.expected_version_id
        assert row.as_of_date == base.as_of_date


def test_historical_comparison_preflight_is_sealed_after_promotion() -> None:
    with pytest.raises(EmbeddingValidationError, match="baseline_embedding_config"):
        validate_comparison_contract(
            load_embedding_candidate_config(),
            load_embedding_config(),
            load_domain_taxonomy(),
            load_retrieval_gold(),
            load_embedding_comparison_gold(),
        )


def test_candidate_retrieval_filters_temporal_domain_and_dedupes() -> None:
    matrix = np.asarray(
        [
            [1.0, 0.0],
            [1.0, 0.0],
            [0.8, 0.6],
            [1.0, 0.0],
        ],
        dtype=np.float32,
    )
    metadata = [
        {
            "version_id": "expired",
            "owner_id": "owner-expired",
            "dieu_id": "dieu:shared",
            "source_doc_name": "old",
            "domain_labels": ["dynamic"],
            "temporal_status": "verified",
            "hieu_luc_tu": "2020-01-01",
            "hieu_luc_den": "2022-01-01",
        },
        {
            "version_id": "active-b",
            "owner_id": "owner-b",
            "dieu_id": "dieu:shared",
            "source_doc_name": "new-b",
            "domain_labels": ["dynamic"],
            "temporal_status": "verified",
            "hieu_luc_tu": "2022-01-01",
            "hieu_luc_den": None,
        },
        {
            "version_id": "active-a",
            "owner_id": "owner-a",
            "dieu_id": "dieu:other",
            "source_doc_name": "new-a",
            "domain_labels": ["dynamic"],
            "temporal_status": "verified",
            "hieu_luc_tu": "2022-01-01",
            "hieu_luc_den": None,
        },
        {
            "version_id": "wrong-domain",
            "owner_id": "owner-wrong",
            "dieu_id": "dieu:wrong",
            "source_doc_name": "wrong",
            "domain_labels": ["other"],
            "temporal_status": "verified",
            "hieu_luc_tu": "2020-01-01",
            "hieu_luc_den": None,
        },
    ]
    query = load_retrieval_gold().queries[0].model_copy(
        update={"domain": "dynamic", "as_of_date": "2022-01-01"}
    )

    hits = _retrieve(matrix, metadata, np.asarray([1.0, 0.0], dtype=np.float32), query, 5)

    assert [row["version_id"] for row in hits] == ["active-b", "active-a"]


def test_tie_policy_keeps_baseline_without_opening_sealed(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    config = load_embedding_candidate_config()
    monkeypatch.setattr(comparison_module, "experiment_root", lambda _: tmp_path)
    (tmp_path / "runs" / "primary").mkdir(parents=True)
    (tmp_path / "comparison_dev.json").write_text(
        json.dumps(
            {
                "delta": {
                    "recall_at_5": 0.0,
                    "recall_at_1_queries": 0,
                    "mrr_at_5": 0.0,
                },
                "candidate": {"dated_version_accuracy": 1.0},
            }
        ),
        encoding="utf-8",
    )
    (tmp_path / "runs" / "primary" / "run.json").write_text(
        json.dumps(
            {
                "output_sha256": {"matrix": "same"},
                "deterministic_output_hash": "same",
                "timing_seconds": {"total": 1.0},
                "memory": {"peak_vram_bytes": 1},
            }
        ),
        encoding="utf-8",
    )

    result = decide_candidate(config)

    assert result["decision"] == "KEEP_BASELINE"
    assert result["sealed_test_execution_count"] == 0
    assert result["neo4j_mutated"] is False
