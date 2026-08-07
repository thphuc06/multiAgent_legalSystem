from __future__ import annotations

import json
import math
import re
from hashlib import sha256
from pathlib import Path
from typing import Any

import legal_poc.embedding as embedding_module
import numpy as np
import pytest
from legal_poc.embedding import (
    _matching_final_embedding_run,
    _validate_retrieval_gold,
    acquire_model_snapshot,
    assert_direct_encode_safe,
    build_owner_to_dieu,
    build_windows,
    canonicalize_vector,
    exact_retrieve,
    normalize_embedding_text,
    pool_window_vectors,
    strict_json_dumps,
    top_k_set_overlap,
    validate_float32_json_roundtrip,
)
from legal_poc.environment import (
    load_domain_taxonomy,
    load_embedding_config,
    load_retrieval_gold,
)
from legal_poc.errors import EmbeddingBuildError
from legal_poc.io_utils import canonical_json_hash
from legal_poc.models import EmbeddingConfig, RetrievalQuery
from pydantic import ValidationError


class FakeTokenizer:
    is_fast = True

    def num_special_tokens_to_add(self, pair: bool = False) -> int:
        del pair
        return 2

    def __call__(self, text: str, **kwargs: object) -> dict[str, Any]:
        matches = list(re.finditer(r"\S+", text))
        ids = [index + 10 for index in range(len(matches))]
        offsets = [(match.start(), match.end()) for match in matches]
        if bool(kwargs.get("add_special_tokens", True)):
            ids = [0, *ids, 1]
        result: dict[str, Any] = {"input_ids": ids}
        if kwargs.get("return_offsets_mapping"):
            result["offset_mapping"] = offsets
        return result


def _config(**model_overrides: object) -> EmbeddingConfig:
    raw = load_embedding_config().model_dump()
    raw["model"].update(model_overrides)
    return EmbeddingConfig.model_validate(raw)


def _unit_vector(index: int = 0) -> np.ndarray:
    vector = np.zeros(load_embedding_config().model.expected_dimension, dtype=np.float32)
    vector[index] = 1.0
    return vector


def _query(*, date: str | None = None, domain: str = "dynamic_domain") -> RetrievalQuery:
    return RetrievalQuery(
        query_id="test_query",
        split="dev",
        domain=domain,
        text="Nội dung cần tìm",
        as_of_date=date,
        expected_owner_id="dieu:expected",
        expected_dieu_id="dieu:expected",
        expected_version_id="phien_ban:expected",
        expected_source_doc_name="source",
        evidence_text_sha256="a" * 64,
        review_status="approved",
        reviewer="Codex-assisted",
        notes="Technical-only fixture.",
    )


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("revision", "0" * 39),
        ("expected_dimension", 767),
        ("max_seq_length", 511),
        ("query_prefix", "query: "),
        ("document_prefix", "passage: "),
        ("truncate_dim", 384),
        ("trust_remote_code", True),
    ],
)
def test_embedding_model_contract_rejects_drift(field: str, value: object) -> None:
    with pytest.raises(ValidationError):
        _config(**{field: value})


def test_bare_text_normalizes_nfc_and_lf_without_lowercasing() -> None:
    text = "ĐIỀU A\r\nCafe\u0301\rKhoản B"

    normalized = normalize_embedding_text(text, load_embedding_config())

    assert normalized == "ĐIỀU A\nCafé\nKhoản B"
    assert not normalized.startswith(("query:", "passage:"))


def test_direct_encode_boundary_is_inclusive_at_512() -> None:
    tokenizer = FakeTokenizer()
    config = load_embedding_config()
    text_511 = " ".join(["x"] * 509)
    text_512 = " ".join(["x"] * 510)
    text_513 = " ".join(["x"] * 511)

    assert assert_direct_encode_safe(tokenizer, text_511, config) == 511
    assert assert_direct_encode_safe(tokenizer, text_512, config) == 512
    with pytest.raises(EmbeddingBuildError, match="513 tokens"):
        assert_direct_encode_safe(tokenizer, text_513, config)


def test_windowing_preserves_unicode_offsets_coverage_and_overlap() -> None:
    tokenizer = FakeTokenizer()
    config = load_embedding_config()
    paragraph = " ".join(f"từ{i}" for i in range(420))
    text = f"Điều mở đầu.\r\n\r\n{paragraph}.\r\n\r\n{paragraph} kết thúc."

    windows = build_windows(text, tokenizer, config)
    normalized = normalize_embedding_text(text, config)

    assert len(windows) >= 2
    assert windows[0]["char_start"] == 0
    assert windows[-1]["char_end"] == len(normalized)
    assert all(row["token_count"] <= 512 for row in windows)
    assert all(
        windows[index]["content_token_start"] < windows[index - 1]["content_token_end"]
        for index in range(1, len(windows))
    )
    assert all(row["_text"] == normalized[row["char_start"] : row["char_end"]] for row in windows)


def test_long_unstructured_text_uses_token_fallback_without_gaps() -> None:
    tokenizer = FakeTokenizer()
    config = load_embedding_config()
    text = " ".join(["quyđịnh"] * 1200)

    windows = build_windows(text, tokenizer, config)

    assert len(windows) >= 3
    assert all(
        current["char_start"] <= previous["char_end"]
        for previous, current in zip(windows, windows[1:], strict=False)
    )
    assert windows[-1]["char_end"] == len(text)


def test_vector_contract_rejects_shape_nonfinite_zero_and_bad_norm() -> None:
    config = load_embedding_config()
    dimension = config.model.expected_dimension
    with pytest.raises(EmbeddingBuildError, match="shape"):
        canonicalize_vector(np.ones(dimension - 1), config, normalize=False)
    with pytest.raises(EmbeddingBuildError, match="NaN"):
        canonicalize_vector(np.full(dimension, math.nan), config, normalize=False)
    with pytest.raises(EmbeddingBuildError, match="zero norm"):
        canonicalize_vector(np.zeros(dimension), config, normalize=False)
    with pytest.raises(EmbeddingBuildError, match="outside"):
        canonicalize_vector(np.ones(dimension), config, normalize=False)


def test_window_mean_and_strict_float32_roundtrip() -> None:
    config = load_embedding_config()
    pooled = pool_window_vectors(
        np.stack([_unit_vector(0), _unit_vector(1)]),
        config,
    )

    assert pooled.dtype == np.float32
    assert float(np.linalg.norm(pooled)) == pytest.approx(1.0, abs=1e-6)
    validate_float32_json_roundtrip(pooled, config)
    with pytest.raises(ValueError):
        strict_json_dumps({"embedding": float("inf")})


def test_exact_retrieval_applies_domain_and_half_open_temporal_filter() -> None:
    config = load_embedding_config()
    tail = [0.0] * (config.model.expected_dimension - 2)
    query_vector = _unit_vector()
    vectors = {
        "old": _unit_vector(),
        "new": np.asarray([0.99, 0.1, *tail], dtype=np.float32),
        "unverified": _unit_vector(),
        "never": _unit_vector(),
        "other-domain": _unit_vector(),
    }
    vectors = {key: value / np.linalg.norm(value) for key, value in vectors.items()}
    versions = {
        "old": {
            "owner_id": "dieu:old",
            "source_doc_name": "old-doc",
            "temporal_status": "verified",
            "hieu_luc_tu": "2020-01-01",
            "hieu_luc_den": "2022-01-01",
        },
        "new": {
            "owner_id": "dieu:new",
            "source_doc_name": "new-doc",
            "temporal_status": "verified",
            "hieu_luc_tu": "2022-01-01",
            "hieu_luc_den": None,
        },
        "unverified": {
            "owner_id": "dieu:unverified",
            "source_doc_name": "draft-doc",
            "temporal_status": "unverified",
            "hieu_luc_tu": None,
            "hieu_luc_den": None,
        },
        "never": {
            "owner_id": "dieu:never",
            "source_doc_name": "never-doc",
            "temporal_status": "never_effective",
            "hieu_luc_tu": "2023-01-01",
            "hieu_luc_den": "2023-01-01",
        },
        "other-domain": {
            "owner_id": "dieu:other",
            "source_doc_name": "other-doc",
            "temporal_status": "verified",
            "hieu_luc_tu": "2020-01-01",
            "hieu_luc_den": None,
        },
    }
    tags = {
        "old": ["dynamic_domain"],
        "new": ["dynamic_domain"],
        "unverified": ["dynamic_domain"],
        "never": ["dynamic_domain"],
        "other-domain": ["another_domain"],
    }

    dated = exact_retrieve(
        query_vector,
        vectors,
        versions,
        tags,
        {},
        _query(date="2022-01-01"),
        config,
        raw_text_by_owner={},
    )
    undated = exact_retrieve(
        query_vector,
        vectors,
        versions,
        tags,
        {},
        _query(),
        config,
        raw_text_by_owner={},
    )

    assert [row["version_id"] for row in dated] == ["new"]
    assert "unverified" in {row["version_id"] for row in undated}
    assert "never" not in {row["version_id"] for row in undated}


def test_exact_retrieval_maps_khoan_to_dieu_dedupes_and_tie_breaks() -> None:
    config = load_embedding_config()
    tail = [0.0] * (config.model.expected_dimension - 2)
    vectors = {
        "version-b": _unit_vector(),
        "version-a": _unit_vector(),
        "version-c": np.asarray([0.8, 0.6, *tail], dtype=np.float32),
    }
    versions = {
        "version-b": {
            "owner_id": "khoan:shared:b",
            "source_doc_name": "b",
            "temporal_status": "unverified",
        },
        "version-a": {
            "owner_id": "khoan:shared:a",
            "source_doc_name": "a",
            "temporal_status": "unverified",
        },
        "version-c": {
            "owner_id": "dieu:other",
            "source_doc_name": "c",
            "temporal_status": "unverified",
        },
    }
    tags = {key: ["dynamic_domain"] for key in versions}
    edges = [
        {"type": "THUOC", "from_id": "khoan:shared:a", "to_id": "dieu:shared"},
        {"type": "THUOC", "from_id": "khoan:shared:b", "to_id": "dieu:shared"},
    ]

    rows = exact_retrieve(
        _unit_vector(),
        vectors,
        versions,
        tags,
        build_owner_to_dieu(edges),
        _query(),
        config,
        raw_text_by_owner={},
    )

    assert [row["dieu_id"] for row in rows] == ["dieu:shared", "dieu:other"]
    assert rows[0]["version_id"] == "version-a"


def test_top5_overlap_uses_actual_filtered_result_count() -> None:
    assert top_k_set_overlap({"dieu:a"}, {"dieu:a"}) == 1.0
    assert top_k_set_overlap({"dieu:a", "dieu:b"}, {"dieu:a", "dieu:c"}) == 0.5
    assert top_k_set_overlap(set(), set()) == 1.0


def test_retrieval_gold_is_balanced_sealed_and_uses_dynamic_taxonomy() -> None:
    gold = load_retrieval_gold()
    taxonomy = load_domain_taxonomy()
    counts = {
        domain: sum(query.domain == domain for query in gold.queries)
        for domain in taxonomy.label_ids
    }

    assert len(gold.queries) == 15
    assert counts == {domain: 5 for domain in taxonomy.label_ids}
    assert sum(query.split == "dev" for query in gold.queries) == 9
    assert sum(query.split == "test" for query in gold.queries) == 6
    assert gold.sealed_test_used_for_tuning is False
    assert gold.independent_legal_signoff is False


@pytest.mark.parametrize(
    ("field", "message"),
    [
        ("gold_sha256", "manifest is stale"),
        ("config_sha256", "stale embedding config"),
        ("taxonomy_sha256", "stale domain taxonomy"),
    ],
)
def test_retrieval_gold_rejects_stale_manifests(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    field: str,
    message: str,
) -> None:
    config = load_embedding_config()
    taxonomy = load_domain_taxonomy()
    gold = load_retrieval_gold()
    source_manifest = json.loads(
        embedding_module.RETRIEVAL_GOLD_MANIFEST_PATH.read_text(encoding="utf-8")
    )
    source_manifest[field] = "0" * 64
    manifest_path = tmp_path / "retrieval_manifest.json"
    manifest_path.write_text(json.dumps(source_manifest), encoding="utf-8")
    monkeypatch.setattr(
        embedding_module,
        "RETRIEVAL_GOLD_MANIFEST_PATH",
        manifest_path,
    )
    versions = {
        query.expected_version_id: {
            "owner_id": query.expected_owner_id,
            "source_doc_name": query.expected_source_doc_name,
            "text_sha256": query.evidence_text_sha256,
            "temporal_status": "verified",
        }
        for query in gold.queries
    }

    with pytest.raises(EmbeddingBuildError, match=message):
        _validate_retrieval_gold(
            gold,
            versions,
            set(taxonomy.label_ids),
            config,
        )


def test_offline_model_snapshot_rejects_file_content_drift(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    config = load_embedding_config()
    cache_root = tmp_path / "cache"
    manifest_root = tmp_path / "manifests"
    snapshot = (
        cache_root
        / config.model.canonical_id.replace("/", "--")
        / config.model.revision
    )
    snapshot.mkdir(parents=True)
    manifest_root.mkdir()
    model_file = snapshot / "config.json"
    model_file.write_bytes(b"ab")
    file_row = {
        "filename": "config.json",
        "size": 2,
        "sha256": sha256(b"ab").hexdigest(),
        "remote_size": 2,
        "blob_id": "fixture",
        "lfs_sha256": None,
        "lfs_size": None,
    }
    manifest = {
        "canonical_id": config.model.canonical_id,
        "revision": config.model.revision,
        "trust_remote_code": config.model.trust_remote_code,
        "files": [file_row],
        "content_hash": canonical_json_hash(
            [{key: value for key, value in file_row.items() if key != "remote_size"}]
        ),
    }
    (manifest_root / "model_manifest.json").write_text(
        json.dumps(manifest),
        encoding="utf-8",
    )
    monkeypatch.setattr(embedding_module, "EMBEDDING_MODEL_CACHE_ROOT", cache_root)
    monkeypatch.setattr(embedding_module, "MANIFEST_DIR", manifest_root)

    assert acquire_model_snapshot(config, online=False) == manifest
    model_file.write_bytes(b"cd")
    with pytest.raises(EmbeddingBuildError, match="differs from its manifest"):
        acquire_model_snapshot(config, online=False)


def test_phase5_runtime_python_has_no_corpus_specific_literals() -> None:
    source_root = Path(__file__).resolve().parents[2] / "poc" / "src" / "legal_poc"
    scripts_root = Path(__file__).resolve().parents[2] / "poc" / "scripts"
    content = "\n".join(
        path.read_text(encoding="utf-8")
        for root in (source_root, scripts_root)
        for path in root.glob("*.py")
    )

    assert "b57776031035f70ed2030d2e35ecc533eb0f8f71" not in content
    assert "5617a9f61b028005a4858fdac845db406aefb181" not in content
    assert "db6194a4212bd8d00b29877bf10592a8a129fcdddaca408a78ef30ba9814e097" not in content
    assert not re.search(r"\b(?:146|149|10_?350)\b", content)


def test_strict_json_vector_is_deterministic() -> None:
    vector = _unit_vector()
    first = strict_json_dumps({"embedding": vector.tolist()})
    second = strict_json_dumps(json.loads(first))

    assert first == second


def test_validation_replay_preserves_matching_final_phase5_run() -> None:
    validation = {
        "schema_version": "1.0",
        "generated_at": "new-validation-time",
        "status": "TECHNICAL_PASS",
        "errors": [],
        "phase3_hash": "locked-input",
        "performance_status": "PENDING",
    }
    existing = {
        **validation,
        "generated_at": "original-final-time",
        "performance_status": "PASS",
    }

    assert _matching_final_embedding_run(existing, validation) is existing


def test_validation_replay_rejects_stale_final_phase5_run() -> None:
    validation = {
        "schema_version": "1.0",
        "generated_at": "new-validation-time",
        "status": "TECHNICAL_PASS",
        "errors": [],
        "phase3_hash": "current-input",
        "performance_status": "PENDING",
    }
    existing = {
        **validation,
        "generated_at": "original-final-time",
        "phase3_hash": "stale-input",
        "performance_status": "PASS",
    }

    assert _matching_final_embedding_run(existing, validation) is None
