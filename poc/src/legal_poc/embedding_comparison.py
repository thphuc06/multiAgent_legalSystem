"""Offline, side-by-side embedding-model comparison without baseline mutation."""

from __future__ import annotations

import hashlib
import json
import math
import os
import time
from collections import Counter
from collections.abc import Mapping, Sequence
from datetime import date
from pathlib import Path
from typing import Any, Literal

import numpy as np

from legal_poc.embedding import (
    assert_direct_encode_safe,
    build_windows,
    canonicalize_vector,
    configure_determinism,
    inspect_runtime,
    load_embedding_model,
    load_phase5_inputs,
    normalize_embedding_text,
    pool_window_vectors,
    strict_json_dumps,
    write_strict_json,
    write_strict_jsonl,
)
from legal_poc.environment import load_neo4j_config
from legal_poc.errors import EmbeddingBuildError, EmbeddingValidationError
from legal_poc.io_utils import canonical_json_hash, sha256_file, utc_now_iso
from legal_poc.models import (
    DomainTaxonomy,
    EmbeddingCandidateConfig,
    EmbeddingComparisonQuerySet,
    EmbeddingConfig,
    RetrievalQuery,
    RetrievalQuerySet,
)
from legal_poc.paths import (
    BUILD_POC_DIR,
    DOMAIN_TAXONOMY_PATH,
    EMBEDDING_CANDIDATE_CONFIG_PATH,
    EMBEDDING_COMPARISON_GOLD_MANIFEST_PATH,
    EMBEDDING_COMPARISON_GOLD_PATH,
    EMBEDDING_CONFIG_PATH,
    RETRIEVAL_GOLD_PATH,
    TEMPORAL_DIR,
)
from legal_poc.retrieval import local_artifact_paths, validate_local_exact_artifacts

ComparisonSplit = Literal["dev", "test"]


def experiment_root(config: EmbeddingCandidateConfig) -> Path:
    slug = config.candidate.canonical_id.lower().replace("/", "__").replace("-", "_")
    return BUILD_POC_DIR / "embedding_candidates" / slug


def candidate_embedding_config(
    config: EmbeddingCandidateConfig,
    baseline: EmbeddingConfig,
) -> EmbeddingConfig:
    raw = baseline.model_dump()
    raw["seed"] = config.seed
    raw["model"].update(
        {
            "canonical_id": config.candidate.canonical_id,
            "legacy_requested_id": config.candidate.canonical_id,
            "revision": config.candidate.revision,
            "expected_dimension": config.candidate.expected_dimension,
            "max_seq_length": config.candidate.evaluation_max_seq_length,
            "native_max_seq_length": config.candidate.native_max_seq_length,
            "truncate_dim": config.candidate.truncate_dim,
            "trust_remote_code": config.candidate.trust_remote_code,
            "query_prefix": config.candidate.query_prefix,
            "document_prefix": config.candidate.document_prefix,
            "expected_architecture": config.candidate.expected_architecture,
            "expected_torch_dtype": config.candidate.expected_torch_dtype,
            "declared_license": config.candidate.declared_license,
        }
    )
    raw["runtimes"]["cpu_threads"] = config.runtime.cpu_threads
    raw["runtimes"]["batch_size_cpu"] = config.runtime.batch_size_cpu
    raw["runtimes"]["batch_size_cuda"] = config.runtime.batch_size_cuda
    raw["text"].update(config.text.model_dump())
    raw["windowing"].update(config.windowing.model_dump())
    return EmbeddingConfig.model_validate(raw)


def validate_comparison_contract(
    config: EmbeddingCandidateConfig,
    baseline: EmbeddingConfig,
    taxonomy: DomainTaxonomy,
    baseline_gold: RetrievalQuerySet,
    comparison_gold: EmbeddingComparisonQuerySet,
) -> dict[str, Any]:
    contract = config.input_contract
    checks = {
        "baseline_embedding_config": (
            EMBEDDING_CONFIG_PATH,
            contract.baseline_embedding_config_sha256,
        ),
        "baseline_retrieval_gold": (
            RETRIEVAL_GOLD_PATH,
            contract.baseline_retrieval_gold_sha256,
        ),
        "baseline_nodes_embedded": (
            BUILD_POC_DIR / "nodes.embedded.jsonl",
            contract.baseline_nodes_embedded_sha256,
        ),
        "baseline_phase5_run": (
            BUILD_POC_DIR / "embedding" / "embedding_run.json",
            contract.baseline_phase5_run_sha256,
        ),
        "domain_taxonomy": (
            DOMAIN_TAXONOMY_PATH,
            contract.domain_taxonomy_sha256,
        ),
    }
    actual_hashes: dict[str, str] = {}
    for role, (path, expected_hash) in checks.items():
        if not path.is_file():
            raise EmbeddingValidationError(f"Comparison input is missing: {role}")
        actual = sha256_file(path)
        if actual != expected_hash:
            raise EmbeddingValidationError(f"Comparison input is stale: {role}")
        actual_hashes[role] = actual

    temporal_run = _read_object(TEMPORAL_DIR / "temporal_run.json")
    if temporal_run.get("deterministic_output_hash") != contract.phase3_hash:
        raise EmbeddingValidationError("Phase 3 hash differs from comparison contract")
    if temporal_run.get("status") != "TECHNICAL_PASS":
        raise EmbeddingValidationError("Phase 3 is not TECHNICAL_PASS")

    manifest = _read_object(EMBEDDING_COMPARISON_GOLD_MANIFEST_PATH)
    expected_manifest = {
        "candidate_config_sha256": sha256_file(EMBEDDING_CANDIDATE_CONFIG_PATH),
        "comparison_gold_sha256": sha256_file(EMBEDDING_COMPARISON_GOLD_PATH),
        "baseline_embedding_config_sha256": sha256_file(EMBEDDING_CONFIG_PATH),
        "baseline_retrieval_gold_sha256": sha256_file(RETRIEVAL_GOLD_PATH),
        "phase3_hash": contract.phase3_hash,
        "query_count": len(comparison_gold.queries),
        "dev_count": sum(row.split == "dev" for row in comparison_gold.queries),
        "test_count": sum(row.split == "test" for row in comparison_gold.queries),
        "sealed_test_execution_limit": config.evaluation.test_execution_limit,
    }
    for field, expected in expected_manifest.items():
        if manifest.get(field) != expected:
            raise EmbeddingValidationError(
                f"Embedding comparison manifest is stale: {field}"
            )
    if comparison_gold.sealed_test_used_for_tuning:
        raise EmbeddingValidationError("Comparison sealed split cannot be used for tuning")

    base_by_id = {row.query_id: row for row in baseline_gold.queries}
    if len(base_by_id) != len(baseline_gold.queries):
        raise EmbeddingValidationError("Baseline retrieval query IDs are not unique")
    exposure: Counter[str] = Counter()
    base_exposure: Counter[str] = Counter()
    transformation_exposure: dict[str, set[str]] = {}
    for row in comparison_gold.queries:
        base = base_by_id.get(row.base_query_id)
        if base is None:
            raise EmbeddingValidationError(
                f"Comparison base query is missing: {row.query_id}"
            )
        if row.split != base.split:
            raise EmbeddingValidationError(
                f"Comparison split differs from its base query: {row.query_id}"
            )
        exposure[base.domain] += 1
        base_exposure[base.query_id] += 1
        transformation_exposure.setdefault(base.query_id, set()).add(row.transformation)
    allowed_domains = set(taxonomy.label_ids)
    if set(exposure) != allowed_domains:
        raise EmbeddingValidationError("Comparison domains differ from the taxonomy")
    if any(
        count != config.evaluation.queries_per_domain for count in exposure.values()
    ):
        raise EmbeddingValidationError("Comparison domain exposure is unbalanced")
    required_transformations = {"colloquial_paraphrase", "compressed_semantic"}
    if set(base_exposure) != set(base_by_id) or any(
        count != len(required_transformations) for count in base_exposure.values()
    ):
        raise EmbeddingValidationError("Comparison does not cover every base query twice")
    if any(
        values != required_transformations for values in transformation_exposure.values()
    ):
        raise EmbeddingValidationError("Comparison transformation coverage is incomplete")
    if expected_manifest["dev_count"] != config.evaluation.dev_queries:
        raise EmbeddingValidationError("Comparison dev count differs from config")
    if expected_manifest["test_count"] != config.evaluation.test_queries:
        raise EmbeddingValidationError("Comparison test count differs from config")
    if baseline.model.expected_dimension == config.candidate.expected_dimension:
        raise EmbeddingValidationError("Candidate and baseline dimensions unexpectedly match")

    return {
        "schema_version": "1.0",
        "status": "PASS",
        "phase3_hash": contract.phase3_hash,
        "input_sha256": dict(sorted(actual_hashes.items())),
        "candidate_config_sha256": expected_manifest["candidate_config_sha256"],
        "comparison_gold_sha256": expected_manifest["comparison_gold_sha256"],
        "counts": {
            "queries": len(comparison_gold.queries),
            "dev": expected_manifest["dev_count"],
            "test": expected_manifest["test_count"],
            "domains": len(exposure),
        },
    }


def resolve_candidate_snapshot(config: EmbeddingCandidateConfig) -> Path:
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["TRANSFORMERS_OFFLINE"] = "1"
    try:
        from huggingface_hub import snapshot_download
    except ImportError as error:
        raise EmbeddingBuildError("huggingface-hub is required for offline resolution") from error
    try:
        resolved = Path(
            snapshot_download(
                repo_id=config.candidate.canonical_id,
                revision=config.candidate.revision,
                local_files_only=True,
            )
        ).resolve()
    except Exception as error:
        raise EmbeddingBuildError(
            "Pinned BGE-M3 snapshot is not available in the local Hugging Face cache"
        ) from error
    if not resolved.is_dir() or resolved.name != config.candidate.revision:
        raise EmbeddingBuildError("Resolved candidate snapshot revision drifted")
    return resolved


def candidate_snapshot_manifest(
    config: EmbeddingCandidateConfig,
    snapshot: Path,
) -> dict[str, Any]:
    rows = []
    for path in sorted(
        (item for item in snapshot.rglob("*") if item.is_file()),
        key=lambda item: item.relative_to(snapshot).as_posix(),
    ):
        rows.append(
            {
                "filename": path.relative_to(snapshot).as_posix(),
                "size": path.stat().st_size,
                "sha256": sha256_file(path),
            }
        )
    if not rows:
        raise EmbeddingBuildError("Candidate snapshot contains no files")
    content_hash = canonical_json_hash(rows)
    manifest_path = experiment_root(config) / "model_manifest.json"
    manifest = {
        "schema_version": "1.0",
        "canonical_id": config.candidate.canonical_id,
        "revision": config.candidate.revision,
        "trust_remote_code": config.candidate.trust_remote_code,
        "declared_license": config.candidate.declared_license,
        "files": rows,
        "content_hash": content_hash,
    }
    if manifest_path.is_file():
        prior = _read_object(manifest_path)
        comparable_fields = (
            "canonical_id",
            "revision",
            "trust_remote_code",
            "declared_license",
            "files",
            "content_hash",
        )
        if any(prior.get(field) != manifest.get(field) for field in comparable_fields):
            raise EmbeddingBuildError("Candidate model snapshot differs from its manifest")
        return prior
    manifest["generated_at"] = utc_now_iso()
    write_strict_json(manifest_path, manifest)
    return manifest


def load_candidate_model(
    config: EmbeddingCandidateConfig,
    effective: EmbeddingConfig,
) -> tuple[Any, dict[str, Any]]:
    torch = configure_determinism(effective, config.runtime.device)
    snapshot = resolve_candidate_snapshot(config)
    model_manifest = candidate_snapshot_manifest(config, snapshot)
    try:
        from sentence_transformers import SentenceTransformer
    except ImportError as error:
        raise EmbeddingBuildError("sentence-transformers is required") from error
    model = SentenceTransformer(
        str(snapshot),
        device=config.runtime.device,
        local_files_only=True,
        trust_remote_code=config.candidate.trust_remote_code,
        truncate_dim=config.candidate.truncate_dim,
    )
    model.eval()
    native_max_length = int(model.max_seq_length)
    dimension = int(model.get_sentence_embedding_dimension())
    auto_model_config = model[0].auto_model.config
    architectures = list(getattr(auto_model_config, "architectures", []) or [])
    dtype = str(getattr(auto_model_config, "torch_dtype", "")).replace("torch.", "")
    prompts = getattr(model, "prompts", {})
    default_prompt = getattr(model, "default_prompt_name", None)
    non_empty_prompts = {key: value for key, value in prompts.items() if value}
    errors: list[str] = []
    if dimension != config.candidate.expected_dimension:
        errors.append(f"dimension={dimension}")
    if native_max_length != config.candidate.native_max_seq_length:
        errors.append(f"native_max_seq_length={native_max_length}")
    if int(model.tokenizer.model_max_length) != config.candidate.native_max_seq_length:
        errors.append(f"tokenizer_max_length={model.tokenizer.model_max_length}")
    if getattr(model, "truncate_dim", None) is not None:
        errors.append(f"truncate_dim={model.truncate_dim}")
    if non_empty_prompts or default_prompt is not None:
        errors.append("effective prompt configuration is not empty")
    if config.candidate.expected_architecture not in architectures:
        errors.append(f"architectures={architectures}")
    if dtype and dtype != config.candidate.expected_torch_dtype:
        errors.append(f"torch_dtype={dtype}")
    if not getattr(model.tokenizer, "is_fast", False):
        errors.append("tokenizer is not fast")
    if errors:
        raise EmbeddingBuildError("Candidate model contract drift: " + "; ".join(errors))
    model.max_seq_length = config.candidate.evaluation_max_seq_length
    if int(model.max_seq_length) != effective.model.max_seq_length:
        raise EmbeddingBuildError("Candidate matched-window limit could not be applied")
    return model, {
        "canonical_id": config.candidate.canonical_id,
        "revision": config.candidate.revision,
        "dimension": dimension,
        "native_max_seq_length": native_max_length,
        "evaluation_max_seq_length": int(model.max_seq_length),
        "truncate_dim": getattr(model, "truncate_dim", None),
        "prompts": prompts,
        "default_prompt_name": default_prompt,
        "effective_prefixes_empty": not non_empty_prompts,
        "architectures": architectures,
        "torch_dtype": dtype,
        "tokenizer_class": type(model.tokenizer).__name__,
        "tokenizer_is_fast": bool(model.tokenizer.is_fast),
        "device": str(model.device),
        "torch_version": torch.__version__,
        "torch_cuda_version": torch.version.cuda,
        "model_content_hash": model_manifest["content_hash"],
    }


def smoke_candidate(
    config: EmbeddingCandidateConfig,
    baseline: EmbeddingConfig,
    taxonomy: DomainTaxonomy,
    baseline_gold: RetrievalQuerySet,
    comparison_gold: EmbeddingComparisonQuerySet,
) -> dict[str, Any]:
    contract = validate_comparison_contract(
        config,
        baseline,
        taxonomy,
        baseline_gold,
        comparison_gold,
    )
    inspect_runtime(baseline, config.runtime.runtime)
    effective = candidate_embedding_config(config, baseline)
    model, model_contract = load_candidate_model(config, effective)
    sample = comparison_gold.queries[0].text
    assert_direct_encode_safe(model.tokenizer, sample, effective)
    vector = model.encode(
        [normalize_embedding_text(sample, effective)],
        batch_size=1,
        convert_to_numpy=True,
        normalize_embeddings=True,
        show_progress_bar=False,
    )[0]
    canonical = canonicalize_vector(vector, effective, normalize=True)
    result = {
        "schema_version": "1.0",
        "generated_at": utc_now_iso(),
        "status": "PASS",
        "offline": True,
        "contract": contract,
        "model": model_contract,
        "probe": {
            "shape": list(canonical.shape),
            "finite": bool(np.isfinite(canonical).all()),
            "norm": float(np.linalg.norm(canonical)),
        },
    }
    write_strict_json(experiment_root(config) / "smoke.json", result)
    return result


def build_candidate_run(
    config: EmbeddingCandidateConfig,
    baseline: EmbeddingConfig,
    taxonomy: DomainTaxonomy,
    baseline_gold: RetrievalQuerySet,
    comparison_gold: EmbeddingComparisonQuerySet,
    *,
    slot: str,
) -> dict[str, Any]:
    allowed_slot_characters = "abcdefghijklmnopqrstuvwxyz0123456789_-"
    if not slot or any(
        character not in allowed_slot_characters for character in slot
    ):
        raise EmbeddingBuildError("Candidate run slot contains invalid characters")
    total_started = time.perf_counter()
    contract = validate_comparison_contract(
        config,
        baseline,
        taxonomy,
        baseline_gold,
        comparison_gold,
    )
    runtime_manifest = inspect_runtime(baseline, config.runtime.runtime)
    effective = candidate_embedding_config(config, baseline)
    phase = load_phase5_inputs(effective, taxonomy, baseline_gold)
    model, model_contract = load_candidate_model(config, effective)

    versions = phase["versions"]
    prepared: list[dict[str, Any]] = []
    flat_texts: list[str] = []
    token_counts: list[int] = []
    prepare_started = time.perf_counter()
    for version in versions:
        normalized = normalize_embedding_text(version["text"], effective)
        windows = build_windows(normalized, model.tokenizer, effective)
        flat_start = len(flat_texts)
        for window in windows:
            flat_texts.append(window["_text"])
            token_counts.append(int(window["token_count"]))
        prepared.append(
            {
                "version_id": version["id"],
                "embedding_input_sha256": hashlib.sha256(
                    normalized.encode("utf-8")
                ).hexdigest(),
                "windows": windows,
                "flat_start": flat_start,
                "flat_end": len(flat_texts),
            }
        )
    prepare_seconds = time.perf_counter() - prepare_started

    torch = configure_determinism(effective, config.runtime.device)
    if config.runtime.device == "cuda":
        torch.cuda.reset_peak_memory_stats()
        torch.cuda.synchronize()
    encode_started = time.perf_counter()
    raw_vectors = model.encode(
        flat_texts,
        batch_size=(
            config.runtime.batch_size_cuda
            if config.runtime.device == "cuda"
            else config.runtime.batch_size_cpu
        ),
        show_progress_bar=True,
        convert_to_numpy=True,
        normalize_embeddings=True,
    )
    if config.runtime.device == "cuda":
        torch.cuda.synchronize()
    encode_seconds = time.perf_counter() - encode_started
    raw_vectors = np.asarray(raw_vectors, dtype=np.float32)
    expected_raw_shape = (len(flat_texts), config.candidate.expected_dimension)
    if raw_vectors.shape != expected_raw_shape:
        raise EmbeddingBuildError(
            f"Candidate returned {raw_vectors.shape}; expected {expected_raw_shape}"
        )

    matrix = np.empty(
        (len(prepared), config.candidate.expected_dimension),
        dtype=np.float32,
        order="C",
    )
    row_index: list[dict[str, Any]] = []
    window_rows: list[dict[str, Any]] = []
    for row_number, item in enumerate(prepared):
        matrix[row_number] = pool_window_vectors(
            raw_vectors[item["flat_start"] : item["flat_end"]],
            effective,
        )
        row_index.append(
            {
                "row": row_number,
                "version_id": item["version_id"],
                "embedding_input_sha256": item["embedding_input_sha256"],
                "window_count": len(item["windows"]),
            }
        )
        for window in item["windows"]:
            window_rows.append(
                {
                    "version_id": item["version_id"],
                    **{key: value for key, value in window.items() if key != "_text"},
                }
            )
    _validate_matrix(matrix, effective)

    comparison_queries = materialize_comparison_queries(
        baseline_gold,
        comparison_gold,
    )
    query_rows = sorted(comparison_queries, key=lambda row: row.query_id)
    query_texts = [normalize_embedding_text(row.text, effective) for row in query_rows]
    for text in query_texts:
        assert_direct_encode_safe(model.tokenizer, text, effective)
    query_matrix = np.asarray(
        model.encode(
            query_texts,
            batch_size=(
                config.runtime.batch_size_cuda
                if config.runtime.device == "cuda"
                else config.runtime.batch_size_cpu
            ),
            show_progress_bar=False,
            convert_to_numpy=True,
            normalize_embeddings=True,
        ),
        dtype=np.float32,
    )
    if config.runtime.device == "cuda":
        torch.cuda.synchronize()
    _validate_matrix(query_matrix, effective)

    run_dir = experiment_root(config) / "runs" / slot
    matrix_path = run_dir / "vectors.f32.npy"
    row_index_path = run_dir / "row_index.jsonl"
    windows_path = run_dir / "windows.jsonl"
    query_matrix_path = run_dir / "query_vectors.f32.npy"
    query_index_path = run_dir / "query_index.jsonl"
    _write_npy(matrix_path, matrix)
    write_strict_jsonl(row_index_path, row_index)
    write_strict_jsonl(windows_path, window_rows)
    _write_npy(query_matrix_path, query_matrix)
    write_strict_jsonl(
        query_index_path,
        [
            {
                "row": index,
                "query_id": query.query_id,
                "text_sha256": hashlib.sha256(
                    normalize_embedding_text(query.text, effective).encode("utf-8")
                ).hexdigest(),
            }
            for index, query in enumerate(query_rows)
        ],
    )
    output_sha256 = {
        "matrix": sha256_file(matrix_path),
        "row_index": sha256_file(row_index_path),
        "windows": sha256_file(windows_path),
        "query_matrix": sha256_file(query_matrix_path),
        "query_index": sha256_file(query_index_path),
    }
    peak_vram = (
        int(torch.cuda.max_memory_allocated())
        if config.runtime.device == "cuda"
        else None
    )
    total_seconds = time.perf_counter() - total_started
    run = {
        "schema_version": "1.0",
        "generated_at": utc_now_iso(),
        "status": "BUILD_COMPLETE",
        "slot": slot,
        "offline": True,
        "contract_hash": canonical_json_hash(contract),
        "runtime_manifest": runtime_manifest,
        "model_contract": model_contract,
        "counts": {
            "versions": len(prepared),
            "windows": len(window_rows),
            "long_versions": sum(len(item["windows"]) > 1 for item in prepared),
            "comparison_queries": len(query_rows),
        },
        "token_profile": _numeric_profile(token_counts),
        "timing_seconds": {
            "prepare": prepare_seconds,
            "encode": encode_seconds,
            "total": total_seconds,
        },
        "memory": {
            "peak_rss_bytes": _peak_rss_bytes(),
            "peak_vram_bytes": peak_vram,
        },
        "output_sha256": output_sha256,
        "deterministic_output_hash": canonical_json_hash(output_sha256),
    }
    write_strict_json(run_dir / "run.json", run)
    return run


def materialize_comparison_queries(
    baseline_gold: RetrievalQuerySet,
    comparison_gold: EmbeddingComparisonQuerySet,
) -> list[RetrievalQuery]:
    base_by_id = {row.query_id: row for row in baseline_gold.queries}
    rows: list[RetrievalQuery] = []
    for comparison in comparison_gold.queries:
        base = base_by_id.get(comparison.base_query_id)
        if base is None:
            raise EmbeddingValidationError(
                f"Comparison base query is missing: {comparison.base_query_id}"
            )
        raw = base.model_dump()
        raw.update(
            {
                "query_id": comparison.query_id,
                "split": comparison.split,
                "text": comparison.text,
                "notes": comparison.notes,
            }
        )
        rows.append(RetrievalQuery.model_validate(raw))
    return rows


def evaluate_comparison(
    config: EmbeddingCandidateConfig,
    baseline: EmbeddingConfig,
    taxonomy: DomainTaxonomy,
    baseline_gold: RetrievalQuerySet,
    comparison_gold: EmbeddingComparisonQuerySet,
    *,
    split: ComparisonSplit,
) -> dict[str, Any]:
    validate_comparison_contract(
        config,
        baseline,
        taxonomy,
        baseline_gold,
        comparison_gold,
    )
    if split == "test":
        _assert_sealed_available(config)
    effective = candidate_embedding_config(config, baseline)
    phase = load_phase5_inputs(effective, taxonomy, baseline_gold)
    queries = [
        row
        for row in materialize_comparison_queries(baseline_gold, comparison_gold)
        if row.split == split
    ]
    neo4j_config = load_neo4j_config()
    validate_local_exact_artifacts(neo4j_config, baseline, taxonomy)
    baseline_paths = local_artifact_paths(neo4j_config)
    baseline_matrix = np.load(
        baseline_paths.matrix_path,
        mmap_mode="r",
        allow_pickle=False,
    )
    metadata = _read_jsonl(baseline_paths.metadata_path)
    candidate_dir = experiment_root(config) / "runs" / "primary"
    candidate_matrix = np.load(
        candidate_dir / "vectors.f32.npy",
        mmap_mode="r",
        allow_pickle=False,
    )
    candidate_index = _read_jsonl(candidate_dir / "row_index.jsonl")
    if [row["version_id"] for row in candidate_index] != [
        row["version_id"] for row in metadata
    ]:
        raise EmbeddingValidationError(
            "Candidate row order differs from the authoritative Phase 6 matrix"
        )
    _validate_matrix(np.asarray(candidate_matrix), effective)

    baseline_model, _ = load_embedding_model(baseline, device=config.runtime.device)
    baseline_vectors = _encode_query_rows(baseline_model, queries, baseline)
    baseline_timing = _benchmark_queries(
        baseline_model,
        queries,
        baseline,
        config,
    )
    del baseline_model
    _release_cuda()

    candidate_query_matrix = np.load(
        candidate_dir / "query_vectors.f32.npy",
        mmap_mode="r",
        allow_pickle=False,
    )
    candidate_query_index = _read_jsonl(candidate_dir / "query_index.jsonl")
    candidate_vector_by_id = {
        row["query_id"]: np.asarray(candidate_query_matrix[row["row"]], dtype=np.float32)
        for row in candidate_query_index
    }
    candidate_vectors = {
        row.query_id: candidate_vector_by_id[row.query_id] for row in queries
    }
    candidate_model, _ = load_candidate_model(config, effective)
    candidate_timing = _benchmark_queries(
        candidate_model,
        queries,
        effective,
        config,
    )
    del candidate_model
    _release_cuda()

    baseline_report = _score_model(
        "baseline_halong",
        baseline_matrix,
        metadata,
        baseline_vectors,
        queries,
        config.evaluation.top_k,
        baseline_timing,
    )
    candidate_report = _score_model(
        "candidate_bge_m3_dense_matched_512",
        candidate_matrix,
        metadata,
        candidate_vectors,
        queries,
        config.evaluation.top_k,
        candidate_timing,
    )
    report = {
        "schema_version": "1.0",
        "generated_at": utc_now_iso(),
        "status": "PASS",
        "split": split,
        "phase3_hash": phase["phase3_hash"],
        "sealed": split == "test",
        "sealed_used_for_tuning": False,
        "baseline": baseline_report,
        "candidate": candidate_report,
        "delta": {
            "recall_at_1_queries": (
                candidate_report["hits_at_1"] - baseline_report["hits_at_1"]
            ),
            "recall_at_5": (
                candidate_report["recall_at_5"] - baseline_report["recall_at_5"]
            ),
            "mrr_at_5": (
                candidate_report["mrr_at_5"] - baseline_report["mrr_at_5"]
            ),
            "ndcg_at_5": (
                candidate_report["ndcg_at_5"] - baseline_report["ndcg_at_5"]
            ),
            "query_latency_ratio": (
                candidate_report["query_timing"]["p95_seconds"]
                / baseline_report["query_timing"]["p95_seconds"]
            ),
        },
        "claim_ceiling": "TECHNICAL_EXPERIMENT",
        "independent_legal_signoff": False,
    }
    report_path = experiment_root(config) / f"comparison_{split}.json"
    write_strict_json(report_path, report)
    if split == "test":
        _record_sealed_execution(config, report_path)
    return report


def decide_candidate(config: EmbeddingCandidateConfig) -> dict[str, Any]:
    root = experiment_root(config)
    dev = _read_object(root / "comparison_dev.json")
    primary = _read_object(root / "runs" / "primary" / "run.json")
    repeat_path = root / "runs" / "repeat" / "run.json"
    repeat = _read_object(repeat_path) if repeat_path.is_file() else None
    dev_gates = {
        "recall_at_5_non_regression": (
            dev["delta"]["recall_at_5"]
            >= config.promotion.minimum_dev_recall_at_5_delta
        ),
        "recall_at_1_improvement": (
            dev["delta"]["recall_at_1_queries"]
            >= config.promotion.minimum_dev_recall_at_1_delta_queries
        ),
        "mrr_at_5_improvement": (
            dev["delta"]["mrr_at_5"]
            >= config.promotion.minimum_dev_mrr_at_5_delta
        ),
        "dated_version_accuracy": (
            dev["candidate"]["dated_version_accuracy"]
            >= config.promotion.required_dated_version_accuracy
        ),
    }
    dev_pass = all(dev_gates.values())
    test_path = root / "comparison_test.json"
    if not dev_pass:
        decision = "KEEP_BASELINE"
        reason = "Candidate did not clear the frozen dev quality gates"
        test = None
        test_gates: dict[str, bool] = {}
    elif not test_path.is_file():
        decision = "READY_FOR_SINGLE_SEALED_TEST"
        reason = "Candidate cleared dev gates; sealed comparison is still required"
        test = None
        test_gates = {}
    else:
        test = _read_object(test_path)
        test_gates = {
            "recall_at_5_non_regression": (
                test["delta"]["recall_at_5"]
                >= config.promotion.minimum_test_recall_at_5_delta
            ),
            "mrr_at_5_non_regression": (
                test["delta"]["mrr_at_5"]
                >= config.promotion.minimum_test_mrr_at_5_delta
            ),
            "dated_version_accuracy": (
                test["candidate"]["dated_version_accuracy"]
                >= config.promotion.required_dated_version_accuracy
            ),
        }
        deterministic = (
            repeat is not None
            and primary.get("output_sha256") == repeat.get("output_sha256")
            and primary.get("deterministic_output_hash")
            == repeat.get("deterministic_output_hash")
        )
        performance_gates = {
            "deterministic_rebuild": (
                deterministic
                if config.promotion.deterministic_rebuild_required
                else True
            ),
            "full_corpus_time": (
                primary["timing_seconds"]["total"] / 60.0
                <= config.promotion.maximum_full_corpus_minutes
            ),
            "peak_vram": (
                primary["memory"]["peak_vram_bytes"] is not None
                and primary["memory"]["peak_vram_bytes"]
                <= config.promotion.maximum_peak_vram_bytes
            ),
            "query_latency": (
                max(
                    dev["delta"]["query_latency_ratio"],
                    test["delta"]["query_latency_ratio"],
                )
                <= config.promotion.maximum_query_latency_ratio
            ),
        }
        if all(test_gates.values()) and all(performance_gates.values()):
            decision = "PROMOTE_CANDIDATE"
            reason = "Candidate improved dev quality and passed sealed/reproducibility gates"
        else:
            decision = "KEEP_BASELINE"
            reason = "Candidate failed a sealed, reproducibility, or performance gate"

    result = {
        "schema_version": "1.0",
        "generated_at": utc_now_iso(),
        "status": "PASS",
        "decision": decision,
        "reason": reason,
        "tie_policy": config.promotion.tie_decision,
        "dev_gates": dev_gates,
        "test_gates": test_gates,
        "reproducible": (
            repeat is not None
            and primary.get("output_sha256") == repeat.get("output_sha256")
        ),
        "sealed_test_execution_count": _sealed_execution_count(config),
        "phase3_hash": config.input_contract.phase3_hash,
        "baseline_preserved": decision != "PROMOTE_CANDIDATE",
        "neo4j_mutated": False,
        "q_and_a_ready": False,
        "independent_legal_signoff": False,
        "claim_ceiling": "TECHNICAL_EXPERIMENT",
    }
    write_strict_json(root / "decision.json", result)
    return result


def _encode_query_rows(
    model: Any,
    queries: Sequence[RetrievalQuery],
    config: EmbeddingConfig,
) -> dict[str, np.ndarray]:
    texts = [normalize_embedding_text(row.text, config) for row in queries]
    for text in texts:
        assert_direct_encode_safe(model.tokenizer, text, config)
    raw = np.asarray(
        model.encode(
            texts,
            batch_size=1,
            show_progress_bar=False,
            convert_to_numpy=True,
            normalize_embeddings=True,
        ),
        dtype=np.float32,
    )
    return {
        query.query_id: canonicalize_vector(vector, config, normalize=True)
        for query, vector in zip(queries, raw, strict=True)
    }


def _benchmark_queries(
    model: Any,
    queries: Sequence[RetrievalQuery],
    effective: EmbeddingConfig,
    config: EmbeddingCandidateConfig,
) -> dict[str, Any]:
    texts = [normalize_embedding_text(row.text, effective) for row in queries]
    if not texts:
        raise EmbeddingValidationError("Cannot benchmark an empty query split")
    torch = configure_determinism(effective, config.runtime.device)
    for index in range(config.evaluation.query_warmup_runs):
        model.encode(
            [texts[index % len(texts)]],
            batch_size=1,
            show_progress_bar=False,
            convert_to_numpy=True,
            normalize_embeddings=True,
        )
    if config.runtime.device == "cuda":
        torch.cuda.synchronize()
        torch.cuda.reset_peak_memory_stats()
    timings = []
    for index in range(config.evaluation.query_timing_runs):
        started = time.perf_counter()
        model.encode(
            [texts[index % len(texts)]],
            batch_size=1,
            show_progress_bar=False,
            convert_to_numpy=True,
            normalize_embeddings=True,
        )
        if config.runtime.device == "cuda":
            torch.cuda.synchronize()
        timings.append(time.perf_counter() - started)
    return {
        "runs": len(timings),
        "p50_seconds": _percentile(timings, 50),
        "p95_seconds": _percentile(timings, 95),
        "max_seconds": max(timings),
        "peak_vram_bytes": (
            int(torch.cuda.max_memory_allocated())
            if config.runtime.device == "cuda"
            else None
        ),
    }


def _score_model(
    model_name: str,
    matrix: np.ndarray,
    metadata: list[dict[str, Any]],
    query_vectors: Mapping[str, np.ndarray],
    queries: Sequence[RetrievalQuery],
    top_k: int,
    query_timing: Mapping[str, Any],
) -> dict[str, Any]:
    rows = []
    reciprocal_ranks = []
    ndcg_values = []
    dated_total = 0
    dated_matches = 0
    per_domain: dict[str, dict[str, int]] = {}
    for query in queries:
        hits = _retrieve(
            matrix,
            metadata,
            query_vectors[query.query_id],
            query,
            top_k,
        )
        rank = next(
            (
                index
                for index, hit in enumerate(hits, start=1)
                if hit["dieu_id"] == query.expected_dieu_id
            ),
            None,
        )
        dated_match = True
        if query.as_of_date is not None:
            dated_total += 1
            dated_match = any(
                hit["dieu_id"] == query.expected_dieu_id
                and hit["version_id"] == query.expected_version_id
                for hit in hits
            )
            dated_matches += int(dated_match)
        reciprocal_rank = 0.0 if rank is None else 1.0 / rank
        ndcg = 0.0 if rank is None else 1.0 / math.log2(rank + 1)
        reciprocal_ranks.append(reciprocal_rank)
        ndcg_values.append(ndcg)
        domain_row = per_domain.setdefault(
            query.domain,
            {"total": 0, "hits_at_1": 0, "hits_at_5": 0},
        )
        domain_row["total"] += 1
        domain_row["hits_at_1"] += int(rank == 1)
        domain_row["hits_at_5"] += int(rank is not None)
        rows.append(
            {
                "query_id": query.query_id,
                "base_expected_dieu_id": query.expected_dieu_id,
                "expected_version_id": query.expected_version_id,
                "domain": query.domain,
                "as_of_date": query.as_of_date,
                "rank": rank,
                "dated_version_match": dated_match,
                "results": hits,
            }
        )
    hits_at_1 = sum(row["rank"] == 1 for row in rows)
    hits_at_5 = sum(row["rank"] is not None for row in rows)
    return {
        "model": model_name,
        "queries": rows,
        "selected_queries": len(rows),
        "hits_at_1": hits_at_1,
        "recall_at_1": hits_at_1 / len(rows),
        "hits_at_5": hits_at_5,
        "recall_at_5": hits_at_5 / len(rows),
        "mrr_at_5": float(np.mean(reciprocal_ranks)),
        "ndcg_at_5": float(np.mean(ndcg_values)),
        "dated_queries": dated_total,
        "dated_version_accuracy": (
            1.0 if dated_total == 0 else dated_matches / dated_total
        ),
        "per_domain": dict(sorted(per_domain.items())),
        "query_timing": dict(query_timing),
    }


def _retrieve(
    matrix: np.ndarray,
    metadata: list[dict[str, Any]],
    query_vector: np.ndarray,
    query: RetrievalQuery,
    top_k: int,
) -> list[dict[str, Any]]:
    if matrix.shape[0] != len(metadata):
        raise EmbeddingValidationError("Retrieval matrix and metadata lengths differ")
    eligible_rows = [
        index
        for index, row in enumerate(metadata)
        if query.domain in row["domain_labels"]
        and _temporally_eligible(row, query.as_of_date)
    ]
    if not eligible_rows:
        return []
    row_numbers = np.asarray(eligible_rows, dtype=np.int64)
    scores = np.asarray(matrix[row_numbers] @ query_vector, dtype=np.float32)
    candidates = [
        {
            "dieu_id": metadata[row_number]["dieu_id"],
            "owner_id": metadata[row_number]["owner_id"],
            "version_id": metadata[row_number]["version_id"],
            "source_doc_name": metadata[row_number]["source_doc_name"],
            "score": float(score),
        }
        for row_number, score in zip(eligible_rows, scores, strict=True)
    ]
    candidates.sort(key=lambda row: (-row["score"], row["dieu_id"], row["version_id"]))
    best: dict[str, dict[str, Any]] = {}
    for candidate in candidates:
        best.setdefault(candidate["dieu_id"], candidate)
    return sorted(
        best.values(),
        key=lambda row: (-row["score"], row["dieu_id"], row["version_id"]),
    )[:top_k]


def _temporally_eligible(row: Mapping[str, Any], as_of_date: str | None) -> bool:
    status = row["temporal_status"]
    if as_of_date is None:
        return status != "never_effective"
    if status != "verified":
        return False
    query_date = date.fromisoformat(as_of_date)
    start = date.fromisoformat(row["hieu_luc_tu"]) if row.get("hieu_luc_tu") else None
    end = date.fromisoformat(row["hieu_luc_den"]) if row.get("hieu_luc_den") else None
    return start is not None and start <= query_date and (
        end is None or query_date < end
    )


def _validate_matrix(matrix: np.ndarray, config: EmbeddingConfig) -> None:
    if matrix.ndim != 2 or matrix.shape[1] != config.model.expected_dimension:
        raise EmbeddingValidationError("Embedding candidate matrix has the wrong shape")
    if matrix.dtype != np.float32:
        raise EmbeddingValidationError("Embedding candidate matrix is not float32")
    if not np.isfinite(matrix).all():
        raise EmbeddingValidationError("Embedding candidate matrix is non-finite")
    norms = np.linalg.norm(matrix, axis=1)
    if np.any(norms < config.thresholds.norm_min) or np.any(
        norms > config.thresholds.norm_max
    ):
        raise EmbeddingValidationError("Embedding candidate matrix is not L2-normalized")


def _numeric_profile(values: Sequence[int]) -> dict[str, int | float]:
    if not values:
        raise EmbeddingBuildError("Cannot profile an empty numeric sequence")
    array = np.asarray(values, dtype=np.float64)
    return {
        "count": len(values),
        "min": int(array.min()),
        "median": float(np.median(array)),
        "p95": float(np.percentile(array, 95)),
        "max": int(array.max()),
    }


def _percentile(values: Sequence[float], percentile: int) -> float:
    return float(np.percentile(np.asarray(values, dtype=np.float64), percentile))


def _peak_rss_bytes() -> int | None:
    try:
        import psutil
    except ImportError:
        return None
    info = psutil.Process().memory_info()
    return int(getattr(info, "peak_wset", info.rss))


def _write_npy(path: Path, matrix: np.ndarray) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    with temporary.open("wb") as handle:
        np.save(handle, matrix, allow_pickle=False)
    os.replace(temporary, path)


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        raise EmbeddingValidationError(f"Required JSONL is missing: {path}")
    rows = []
    with path.open("r", encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, start=1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError as error:
                raise EmbeddingValidationError(
                    f"Invalid JSONL at {path}:{line_number}"
                ) from error
            if not isinstance(row, dict):
                raise EmbeddingValidationError(
                    f"JSONL row is not an object: {path}:{line_number}"
                )
            rows.append(row)
    return rows


def _read_object(path: Path) -> dict[str, Any]:
    if not path.is_file():
        raise EmbeddingValidationError(f"Required JSON object is missing: {path}")
    with path.open("r", encoding="utf-8") as handle:
        value = json.load(handle)
    if not isinstance(value, dict):
        raise EmbeddingValidationError(f"Expected a JSON object: {path}")
    return value


def _sealed_state_path(config: EmbeddingCandidateConfig) -> Path:
    return experiment_root(config) / "sealed_state.json"


def _sealed_execution_count(config: EmbeddingCandidateConfig) -> int:
    path = _sealed_state_path(config)
    if not path.is_file():
        return 0
    value = _read_object(path).get("successful_executions")
    if not isinstance(value, int) or value < 0:
        raise EmbeddingValidationError("Candidate sealed execution state is invalid")
    return value


def _assert_sealed_available(config: EmbeddingCandidateConfig) -> None:
    count = _sealed_execution_count(config)
    if count >= config.evaluation.test_execution_limit:
        raise EmbeddingValidationError("Candidate sealed comparison was already executed")
    decision_path = experiment_root(config) / "decision.json"
    if decision_path.is_file():
        decision = _read_object(decision_path)
        if decision.get("decision") not in {
            "READY_FOR_SINGLE_SEALED_TEST",
            "PROMOTE_CANDIDATE",
        }:
            raise EmbeddingValidationError(
                "Candidate did not clear dev gates before sealed evaluation"
            )
    else:
        raise EmbeddingValidationError(
            "Dev decision must be frozen before sealed evaluation"
        )


def _record_sealed_execution(
    config: EmbeddingCandidateConfig,
    report_path: Path,
) -> None:
    state = {
        "schema_version": "1.0",
        "successful_executions": _sealed_execution_count(config) + 1,
        "report_sha256": sha256_file(report_path),
        "executed_at": utc_now_iso(),
        "used_for_tuning": False,
    }
    if state["successful_executions"] > config.evaluation.test_execution_limit:
        raise EmbeddingValidationError("Candidate sealed execution limit exceeded")
    write_strict_json(_sealed_state_path(config), state)


def _release_cuda() -> None:
    try:
        import torch
    except ImportError:
        return
    if torch.cuda.is_available():
        torch.cuda.empty_cache()


def report_as_text(report: Mapping[str, Any]) -> str:
    return strict_json_dumps(dict(report), indent=2)
