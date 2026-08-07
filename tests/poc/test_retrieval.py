from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from legal_poc.environment import (
    load_domain_taxonomy,
    load_embedding_config,
    load_neo4j_config,
)
from legal_poc.errors import Neo4jPhaseError
from legal_poc.io_utils import canonical_json_hash, sha256_file
from legal_poc.models import Neo4jConfig, RetrievalQuerySet
from legal_poc.neo4j_phase import (
    PreflightResult,
    evaluate_authoritative_retrieval,
    evaluate_exposed_authoritative_regression,
)
from legal_poc.retrieval import (
    LocalExactRetriever,
    RetrievalHit,
    RetrievalRequest,
    build_local_exact_artifacts,
    local_artifact_paths,
    validate_local_exact_artifacts,
    validate_request_vector,
)


def _write_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "".join(
            json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n"
            for row in rows
        ),
        encoding="utf-8",
        newline="\n",
    )


def _unit_vector(index: int) -> list[float]:
    vector = [0.0] * load_embedding_config().model.expected_dimension
    vector[index] = 1.0
    return vector


def _tiny_contract(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> tuple[Neo4jConfig, str, str]:
    import legal_poc.retrieval as retrieval_module

    monkeypatch.setattr(retrieval_module, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(retrieval_module, "RETRIEVAL_DIR", tmp_path / "out")
    taxonomy = load_domain_taxonomy()
    first_domain, second_domain = taxonomy.label_ids[:2]
    node_rows = [
        {"id": "article:a", "node_type": "Dieu"},
        {"id": "article:b", "node_type": "Dieu"},
        {
            "id": "version:a_old",
            "node_type": "PhienBan",
            "source_doc_name": "source:a",
            "temporal_status": "verified",
            "hieu_luc_tu": "2020-01-01",
            "hieu_luc_den": "2022-01-01",
            "embedding": _unit_vector(0),
        },
        {
            "id": "version:a_current",
            "node_type": "PhienBan",
            "source_doc_name": "source:a",
            "temporal_status": "verified",
            "hieu_luc_tu": "2022-01-01",
            "hieu_luc_den": None,
            "embedding": _unit_vector(1),
        },
        {
            "id": "version:b",
            "node_type": "PhienBan",
            "source_doc_name": "source:b",
            "temporal_status": "unverified",
            "hieu_luc_tu": None,
            "hieu_luc_den": None,
            "embedding": _unit_vector(0),
        },
        {
            "id": "version:never",
            "node_type": "PhienBan",
            "source_doc_name": "source:b",
            "temporal_status": "never_effective",
            "hieu_luc_tu": None,
            "hieu_luc_den": None,
            "embedding": _unit_vector(0),
        },
    ]
    edge_rows = [
        {
            "id": "owner:a_old",
            "type": "CO_PHIEN_BAN",
            "from_id": "article:a",
            "to_id": "version:a_old",
        },
        {
            "id": "owner:a_current",
            "type": "CO_PHIEN_BAN",
            "from_id": "article:a",
            "to_id": "version:a_current",
        },
        {
            "id": "owner:b",
            "type": "CO_PHIEN_BAN",
            "from_id": "article:b",
            "to_id": "version:b",
        },
        {
            "id": "owner:never",
            "type": "CO_PHIEN_BAN",
            "from_id": "article:b",
            "to_id": "version:never",
        },
    ]
    tag_rows = [
        {"node_id": "version:a_old", "labels": [first_domain]},
        {"node_id": "version:a_current", "labels": [first_domain]},
        {"node_id": "version:b", "labels": [second_domain]},
        {"node_id": "version:never", "labels": [second_domain]},
    ]
    phase5_run = {"status": "TECHNICAL_PASS", "promoted_runtime": "unit"}
    files = {
        "nodes_embedded": tmp_path / "source" / "nodes.jsonl",
        "temporal_edges": tmp_path / "source" / "edges.jsonl",
        "domain_tags": tmp_path / "source" / "tags.jsonl",
        "phase5_run": tmp_path / "source" / "phase5.json",
    }
    _write_jsonl(files["nodes_embedded"], node_rows)
    _write_jsonl(files["temporal_edges"], edge_rows)
    _write_jsonl(files["domain_tags"], tag_rows)
    files["phase5_run"].write_text(
        json.dumps(phase5_run, sort_keys=True),
        encoding="utf-8",
    )
    raw = load_neo4j_config().model_dump(mode="json")
    raw["retrieval"]["local_exact"].update(
        {
            "matrix_path": "out/vectors.npy",
            "row_index_path": "out/index.jsonl",
            "metadata_path": "out/metadata.jsonl",
            "manifest_path": "out/manifest.json",
            "source_artifacts": list(files),
            "maximum_rows": 10,
            "maximum_matrix_bytes": 10 * 1024 * 1024,
        }
    )
    for role, path in files.items():
        raw["input_contract"]["artifacts"][role] = {
            "path": path.relative_to(tmp_path).as_posix(),
            "sha256": sha256_file(path),
        }
    config = Neo4jConfig.model_validate(raw)
    return config, first_domain, second_domain


def test_local_exact_artifacts_are_byte_deterministic(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    config, _, _ = _tiny_contract(tmp_path, monkeypatch)
    embedding = load_embedding_config()
    taxonomy = load_domain_taxonomy()
    first = build_local_exact_artifacts(config, embedding, taxonomy)
    paths = local_artifact_paths(config)
    first_hashes = {
        path.name: sha256_file(path)
        for path in (
            paths.matrix_path,
            paths.row_index_path,
            paths.metadata_path,
            paths.manifest_path,
        )
    }
    second = build_local_exact_artifacts(config, embedding, taxonomy)
    second_hashes = {
        path.name: sha256_file(path)
        for path in (
            paths.matrix_path,
            paths.row_index_path,
            paths.metadata_path,
            paths.manifest_path,
        )
    }
    assert first["manifest_hash"] == second["manifest_hash"]
    assert first_hashes == second_hashes


def test_filter_first_temporal_domain_dedupe_and_expired_nearest(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    config, first_domain, second_domain = _tiny_contract(tmp_path, monkeypatch)
    embedding = load_embedding_config()
    taxonomy = load_domain_taxonomy()
    build_local_exact_artifacts(config, embedding, taxonomy)
    retriever = LocalExactRetriever(config, embedding, taxonomy)

    dated = retriever.retrieve(
        RetrievalRequest(
            embedding=_unit_vector(0),
            query_text="test query",
            domain=first_domain,
            as_of_date=date(2023, 1, 1),
            top_k=config.retrieval.top_k,
        )
    )
    assert [hit.dieu_id for hit in dated] == ["article:a"]
    assert dated[0].version_id == "version:a_current"

    undated = retriever.retrieve(
        RetrievalRequest(
            embedding=_unit_vector(0),
            query_text="test query",
            domain=second_domain,
            as_of_date=None,
            top_k=config.retrieval.top_k,
        )
    )
    assert [hit.version_id for hit in undated] == ["version:b"]

    dated_with_only_unverified_versions = retriever.retrieve(
        RetrievalRequest(
            embedding=_unit_vector(0),
            query_text="test query",
            domain=second_domain,
            as_of_date=date(2023, 1, 1),
            top_k=config.retrieval.top_k,
        )
    )
    assert dated_with_only_unverified_versions == []


@pytest.mark.parametrize("invalid", ["short", "long", "zero", "nan", "inf"])
def test_local_request_vector_rejects_shape_zero_and_non_finite(
    invalid: str,
) -> None:
    dimension = load_embedding_config().model.expected_dimension
    vector = [0.0] * dimension
    if invalid == "short":
        vector = [1.0] * (dimension - 1)
    elif invalid == "long":
        vector = [1.0] * (dimension + 1)
    elif invalid == "nan":
        vector[0] = float("nan")
    elif invalid == "inf":
        vector[0] = float("inf")
    with pytest.raises(Neo4jPhaseError):
        validate_request_vector(
            vector,
            dimension=dimension,
            norm_min=0.999,
            norm_max=1.001,
            context="negative",
        )


def test_local_artifact_rejects_stale_source_and_config(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    config, _, _ = _tiny_contract(tmp_path, monkeypatch)
    embedding = load_embedding_config()
    taxonomy = load_domain_taxonomy()
    build_local_exact_artifacts(config, embedding, taxonomy)

    drifted_raw = config.model_dump(mode="json")
    drifted_raw["rule_version"] = "drifted"
    with pytest.raises(Neo4jPhaseError, match="stale Phase 6 config"):
        validate_local_exact_artifacts(
            Neo4jConfig.model_validate(drifted_raw),
            embedding,
            taxonomy,
        )

    source = tmp_path / config.input_contract.artifacts["phase5_run"].path
    source.write_text('{"promoted_runtime":"changed"}', encoding="utf-8")
    with pytest.raises(Neo4jPhaseError, match="Phase 5 runtime|source is stale"):
        validate_local_exact_artifacts(config, embedding, taxonomy)


def test_local_artifact_rejects_wrong_matrix_dimension(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    config, _, _ = _tiny_contract(tmp_path, monkeypatch)
    embedding = load_embedding_config()
    taxonomy = load_domain_taxonomy()
    build_local_exact_artifacts(config, embedding, taxonomy)
    paths = local_artifact_paths(config)
    matrix = np.load(paths.matrix_path, allow_pickle=False)[:, :-1]
    with paths.matrix_path.open("wb") as handle:
        np.save(handle, matrix, allow_pickle=False)
    manifest = json.loads(paths.manifest_path.read_text(encoding="utf-8"))
    manifest["matrix"]["shape"] = list(matrix.shape)
    manifest["matrix"]["nbytes"] = matrix.nbytes
    manifest["output_sha256"]["matrix"] = sha256_file(paths.matrix_path)
    manifest_without_hash = {
        key: value for key, value in manifest.items() if key != "manifest_hash"
    }
    manifest["manifest_hash"] = canonical_json_hash(manifest_without_hash)
    paths.manifest_path.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    with pytest.raises(Neo4jPhaseError, match="invalid dimension"):
        validate_local_exact_artifacts(config, embedding, taxonomy)


def test_local_builder_fails_closed_at_scale_limit(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    config, _, _ = _tiny_contract(tmp_path, monkeypatch)
    raw = config.model_dump(mode="json")
    raw["retrieval"]["local_exact"]["maximum_rows"] = 1
    with pytest.raises(Neo4jPhaseError, match="RETRIEVAL_SCALE_LIMIT"):
        build_local_exact_artifacts(
            Neo4jConfig.model_validate(raw),
            load_embedding_config(),
            load_domain_taxonomy(),
        )


class _SyntheticExactRetriever:
    def __init__(self, by_domain: dict[str, RetrievalHit]) -> None:
        self.by_domain = by_domain
        self.validation = {"manifest_hash": "a" * 64}

    def retrieve(self, request: RetrievalRequest) -> list[RetrievalHit]:
        return [self.by_domain[request.domain]]


class _SyntheticNeo4jOracle:
    def __init__(self, by_domain: dict[str, RetrievalHit]) -> None:
        self.by_domain = by_domain

    def retrieve_exact(self, request: RetrievalRequest) -> list[RetrievalHit]:
        return [self.by_domain[request.domain]]


def test_authoritative_dev_must_pass_before_one_synthetic_sealed_execution() -> None:
    taxonomy = load_domain_taxonomy()
    dev_domain, test_domain = taxonomy.label_ids[:2]
    raw_config = load_neo4j_config().model_dump(mode="json")
    raw_config["retrieval"]["minimum_hits"] = 2
    raw_config["retrieval"]["minimum_hits_per_domain"] = 1
    config = Neo4jConfig.model_validate(raw_config)
    gold = RetrievalQuerySet.model_validate(
        {
            "schema_version": "1.0",
            "query_set_version": "synthetic",
            "seed": 1,
            "review_method": "synthetic unit contract",
            "independent_legal_signoff": False,
            "sealed_test_used_for_tuning": False,
            "queries": [
                {
                    "query_id": "synthetic_dev",
                    "split": "dev",
                    "domain": dev_domain,
                    "text": "dev",
                    "as_of_date": None,
                    "expected_owner_id": "article:dev",
                    "expected_dieu_id": "article:dev",
                    "expected_version_id": "version:dev",
                    "expected_source_doc_name": "source:dev",
                    "evidence_text_sha256": "0" * 64,
                    "review_status": "approved",
                    "reviewer": "synthetic",
                    "notes": "unit only",
                },
                {
                    "query_id": "synthetic_test",
                    "split": "test",
                    "domain": test_domain,
                    "text": "test",
                    "as_of_date": None,
                    "expected_owner_id": "article:test",
                    "expected_dieu_id": "article:test",
                    "expected_version_id": "version:test",
                    "expected_source_doc_name": "source:test",
                    "evidence_text_sha256": "1" * 64,
                    "review_status": "approved",
                    "reviewer": "synthetic",
                    "notes": "unit only",
                },
            ],
        }
    )
    hits = {
        dev_domain: RetrievalHit(
            "article:dev",
            "article:dev",
            "version:dev",
            "source:dev",
            1.0,
        ),
        test_domain: RetrievalHit(
            "article:test",
            "article:test",
            "version:test",
            "source:test",
            1.0,
        ),
    }
    query_vectors = {
        "synthetic_dev": _unit_vector(0),
        "synthetic_test": _unit_vector(1),
    }
    exact_results = {
        "synthetic_dev": [
            {
                "dieu_id": "article:dev",
                "owner_id": "article:dev",
                "version_id": "version:dev",
                "source_doc_name": "source:dev",
                "score": 1.0,
            }
        ],
        "synthetic_test": [
            {
                "dieu_id": "article:test",
                "owner_id": "article:test",
                "version_id": "version:test",
                "source_doc_name": "source:test",
                "score": 1.0,
            }
        ],
    }
    preflight = PreflightResult(
        artifact_paths={},
        artifact_hashes={},
        node_counts={},
        relation_counts={},
        node_ids=frozenset(),
        relationship_ids=frozenset(),
        id_to_type={},
        relationship_endpoints={},
        tags={},
        structured_fields=frozenset(),
        query_vectors=query_vectors,
        exact_results=exact_results,
        phase5_runtime="synthetic",
        vector_dimension=768,
        manifest_hash="b" * 64,
    )
    local = _SyntheticExactRetriever(hits)
    oracle = _SyntheticNeo4jOracle(hits)
    dev = evaluate_authoritative_retrieval(
        config,
        gold,
        preflight,
        local,  # type: ignore[arg-type]
        oracle,  # type: ignore[arg-type]
        split="dev",
    )
    assert dev["status"] == "PASS"
    assert dev["sealed_test_execution_count"] == 0
    sealed = evaluate_authoritative_retrieval(
        config,
        gold,
        preflight,
        local,  # type: ignore[arg-type]
        oracle,  # type: ignore[arg-type]
        split="test",
        dev_report=dev,
    )
    assert sealed["status"] == "TECHNICAL_PASS"
    assert sealed["sealed_test_execution_count"] == 1
    exposed = evaluate_exposed_authoritative_regression(
        config,
        gold,
        preflight,
        local,  # type: ignore[arg-type]
        oracle,  # type: ignore[arg-type]
    )
    assert exposed["status"] == "PASS"
    assert exposed["fresh_sealed_execution"] is False
    assert exposed["sealed_test_execution_count"] == 0
    assert exposed["metrics"]["hits_at_5"] == len(gold.queries)

    stale = {**dev, "config_rule_version": "drifted"}
    with pytest.raises(Neo4jPhaseError, match="config drifted"):
        evaluate_authoritative_retrieval(
            config,
            gold,
            preflight,
            local,  # type: ignore[arg-type]
            oracle,  # type: ignore[arg-type]
            split="test",
            dev_report=stale,
        )
