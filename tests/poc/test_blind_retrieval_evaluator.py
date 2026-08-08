from __future__ import annotations

import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "poc/scripts/blind_retrieval_evaluator.py"


def load_module():
    spec = importlib.util.spec_from_file_location("blind_retrieval_evaluator_test", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_exact_mcnemar_preregistered_minimum_signal() -> None:
    module = load_module()
    assert module.exact_mcnemar(0, 6) == pytest.approx(0.03125)
    assert module.exact_mcnemar(0, 5) == pytest.approx(0.0625)
    assert module.exact_mcnemar(0, 0) == 1.0


def test_private_holdout_cannot_live_inside_repository() -> None:
    module = load_module()
    with pytest.raises(ValueError, match="outside the repository"):
        module.external_private_dir(str(ROOT))


def test_eight_token_leakage_span_is_deterministic() -> None:
    module = load_module()
    left = ["một", "hai", "ba", "bốn", "năm", "sáu", "bảy", "tám", "chín"]
    right = ["khác", "một", "hai", "ba", "bốn", "năm", "sáu", "bảy", "tám", "cuối"]
    assert module.shared_span(left, right)
    assert not module.shared_span(left, right, length=9)


def test_synthetic_pass_and_safety_fail_paths() -> None:
    module = load_module()
    result = module.synthetic_selftest()
    assert result["status"] == "PASS"
    assert result["positive_decision"] == "BLIND_PASS_ELIGIBLE_FOR_USER_IMPLEMENTATION_REVIEW"
    assert result["negative_decision"] == "BLIND_FAIL_NEW_MECHANISM_CLASS_REQUIRED"


def test_assessment_pool_is_separate_from_query_and_qrel_seals(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    module = load_module()
    monkeypatch.setattr(module, "verify_bundle", lambda: {"bundle_id": "bundle"})
    query_path, metadata_path, query_manifest_path = module.query_seal_paths(tmp_path)
    module.write_jsonl(query_path, [{"query_key": "a" * 64}])
    module.write_json(metadata_path, {"schema_version": "1.0"})
    query_manifest = {
        "schema_version": "1.0",
        "status": "PRIVATE_QUERIES_SEALED_BEFORE_POOLING",
        "bundle_id": "bundle",
        "files": {
            path.name: {"sha256": module.sha256_file(path), "size": path.stat().st_size}
            for path in (query_path, metadata_path)
        },
    }
    query_manifest["query_package_id"] = module.object_hash(query_manifest)
    module.write_json(query_manifest_path, query_manifest)

    pool_path, pool_manifest_path = module.assessment_pool_paths(tmp_path)
    module.write_jsonl(
        pool_path,
        [
            {
                "pool_item_id": "b" * 64,
                "query_key": "a" * 64,
                "owner_id": "owner",
                "dieu_id": "dieu",
                "version_id": "version",
                "source_doc_name": "source",
                "dieu_title": "title",
                "provision_text": "text",
            }
        ],
    )
    pool_manifest = {
        "schema_version": "1.0",
        "status": "ASSESSMENT_POOL_FROZEN_BEFORE_QRELS",
        "query_package_id": query_manifest["query_package_id"],
        "pooled_items": 1,
        "files": {
            pool_path.name: {
                "sha256": module.sha256_file(pool_path),
                "size": pool_path.stat().st_size,
            }
        },
    }
    pool_manifest["assessment_pool_id"] = module.object_hash(pool_manifest)
    module.write_json(pool_manifest_path, pool_manifest)

    verified = module.verify_assessment_pool(tmp_path)
    assert verified["assessment_pool_id"] == pool_manifest["assessment_pool_id"]
    assert query_manifest_path.name != pool_manifest_path.name
    assert (tmp_path / "private_manifest.json").exists() is False


def test_pool_generation_hides_per_item_system_identity(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    module = load_module()
    query = {"query_key": "c" * 64}
    monkeypatch.setattr(
        module,
        "verify_query_seal",
        lambda _private: {"query_package_id": "query-package"},
    )

    def fake_rank(_query, mechanism, _limit=20):
        hit = {
            "rank": 1,
            "owner_id": f"owner-{mechanism}",
            "dieu_id": f"dieu-{mechanism}",
            "version_id": f"version-{mechanism}",
            "source_doc_name": f"source-{mechanism}",
        }
        return [hit], f"hash-{mechanism}", {}

    monkeypatch.setattr(
        module,
        "build_private_ranker",
        lambda _private, _device: (
            [query],
            fake_rank,
            {"cache_id": "cache"},
            SimpleNamespace(
                raw_text={
                    f"owner-{mechanism}": f"text-{mechanism}"
                    for mechanism in module.ASSESSMENT_SYSTEMS
                }
            ),
            {},
        ),
    )
    monkeypatch.setattr(
        module,
        "read_json",
        lambda path: (
            {"bundle_id": "bundle"}
            if path == module.BUNDLE_MANIFEST
            else json.loads(path.read_text(encoding="utf-8"))
        ),
    )

    manifest = module.prepare_assessment_pool(tmp_path, "cpu")
    rows = module.read_jsonl(tmp_path / "assessment_pool.jsonl")
    assert manifest["pooled_items"] == len(module.ASSESSMENT_SYSTEMS)
    assert len(rows) == len(module.ASSESSMENT_SYSTEMS)
    assert all(not {"mechanism", "rank", "score", "system_id"}.intersection(row) for row in rows)


def test_final_score_marker_blocks_retry_after_label_access_starts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    module = load_module()
    monkeypatch.setattr(
        module,
        "verify_private_run",
        lambda _private: {"run_id": "run", "deterministic": True},
    )
    monkeypatch.setattr(
        module,
        "verify_private_seal",
        lambda _private: {"private_package_id": "private"},
    )
    monkeypatch.setattr(
        module,
        "read_jsonl",
        lambda _path: (_ for _ in ()).throw(RuntimeError("synthetic read failure")),
    )

    with pytest.raises(RuntimeError, match="synthetic read failure"):
        module.score_private_evaluation(tmp_path)
    assert (tmp_path / ".blind_eval_work/score_started.json").is_file()
    with pytest.raises(RuntimeError, match="already started"):
        module.score_private_evaluation(tmp_path)
