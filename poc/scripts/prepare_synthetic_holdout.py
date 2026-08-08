"""Deterministically select and freeze inputs for the Round-20 synthetic holdout."""

from __future__ import annotations

import argparse
import importlib.util
import json
from collections import Counter, defaultdict
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
BASE_SCRIPT = Path(__file__).with_name("blind_retrieval_evaluator.py")
PROTOCOL = ROOT / "document/codex_explore/round-20-synthetic-validation-protocol.json"
CONTRACT = ROOT / "document/codex_explore/round-20-synthetic-authoring-contract.md"
SEED = 2026080820
EXPOSED_COSINE_MAX = 0.92
SELECTED_COSINE_MAX = 0.94
AUTHOR_FILES = {
    "dat_dai": "author_dat_dai.jsonl",
    "giao_thong": "author_giao_thong.jsonl",
    "lao_dong": "author_lao_dong.jsonl",
}
AUTHOR_IDS = {
    "dat_dai": "author_dat_dai",
    "giao_thong": "author_giao_thong",
    "lao_dong": "author_lao_dong",
}
CANDIDATE_CELL_QUOTAS = {
    None: 36,
    "cross_document_repeated_phrase_title_governs": 6,
    "cross_document_repeated_phrase_body_governs_negative_control": 6,
    "same_document_precise_numeric_khoan": 4,
    "dated_or_version_sensitive": 4,
    "missing_or_duplicate_title_fallback": 4,
    "generic_scope_negative_control": 4,
}
SELECTED_CELL_QUOTAS = {
    None: 24,
    "cross_document_repeated_phrase_title_governs": 4,
    "cross_document_repeated_phrase_body_governs_negative_control": 4,
    "same_document_precise_numeric_khoan": 2,
    "dated_or_version_sensitive": 2,
    "missing_or_duplicate_title_fallback": 2,
    "generic_scope_negative_control": 2,
}


def import_file(name: str, path: Path) -> Any:
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot import {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


base = import_file("round20_prepare_base", BASE_SCRIPT)


def validate_author_batch(domain: str, rows: Sequence[Mapping[str, Any]]) -> None:
    if len(rows) != 64:
        raise ValueError(f"{domain}: expected 64 author rows, got {len(rows)}")
    ids: set[str] = set()
    cells: Counter[str | None] = Counter()
    for row in rows:
        local_id = row.get("local_id")
        if not isinstance(local_id, str) or not local_id or local_id in ids:
            raise ValueError(f"{domain}: local_id must be unique nonempty text")
        ids.add(local_id)
        if row.get("domain") != domain:
            raise ValueError(f"{local_id}: wrong domain")
        if row.get("topic_author_id") != AUTHOR_IDS[domain]:
            raise ValueError(f"{local_id}: wrong topic author")
        if row.get("source_type") != "synthetic_isolated_author":
            raise ValueError(f"{local_id}: wrong source_type")
        if row.get("scenario_leakage_reviewed") is not False:
            raise ValueError(f"{local_id}: author must not self-certify leakage review")
        text = row.get("text")
        if not isinstance(text, str) or not text.strip():
            raise ValueError(f"{local_id}: nonempty text required")
        cell = row.get("diagnostic_cell")
        stream = row.get("stream")
        if cell is None and stream != "naturalistic_core":
            raise ValueError(f"{local_id}: naturalistic stream mismatch")
        if cell is not None and stream != "diagnostic_challenge":
            raise ValueError(f"{local_id}: diagnostic stream mismatch")
        if cell not in CANDIDATE_CELL_QUOTAS:
            raise ValueError(f"{local_id}: unknown diagnostic cell")
        cells[cell] += 1
    if cells != Counter(CANDIDATE_CELL_QUOTAS):
        raise ValueError(f"{domain}: author quota mismatch: {dict(cells)}")


def encode_texts(texts: Sequence[str], device: str, work: Path) -> tuple[np.ndarray, str]:
    runtime = base.load_round18(work)
    corpus = runtime.r1.load_corpus()
    model, _ = runtime.r1.load_embedding_model(corpus.embedding_config, device=device)
    normalized = [
        runtime.r1.normalize_embedding_text(text, corpus.embedding_config) for text in texts
    ]
    for text in normalized:
        runtime.r1.assert_direct_encode_safe(model.tokenizer, text, corpus.embedding_config)
    vectors = model.encode(
        normalized,
        batch_size=(
            corpus.embedding_config.runtimes.batch_size_cuda
            if device.startswith("cuda")
            else corpus.embedding_config.runtimes.batch_size_cpu
        ),
        show_progress_bar=True,
        convert_to_numpy=True,
        normalize_embeddings=True,
    )
    snapshot = (
        f"{corpus.embedding_config.model.canonical_id}@{corpus.embedding_config.model.revision}"
    )
    del model
    return np.asarray(vectors, dtype=np.float32), snapshot


def selection_key(row: Mapping[str, Any]) -> str:
    return base.object_hash(
        {
            "seed": SEED,
            "domain": row["domain"],
            "local_id": row["local_id"],
            "text": base.normalize_text(row["text"]),
        }
    )


def prepare(private: Path, device: str) -> dict[str, Any]:
    private = base.external_private_dir(str(private))
    outputs = (
        private / "queries.jsonl",
        private / "package_metadata.json",
        private / "generation_manifest.json",
    )
    if any(path.exists() for path in outputs):
        raise RuntimeError("synthetic query outputs already exist; regeneration is forbidden")
    author_rows: list[dict[str, Any]] = []
    author_hashes: dict[str, dict[str, Any]] = {}
    for domain, filename in AUTHOR_FILES.items():
        path = private / filename
        if not path.is_file():
            raise FileNotFoundError(path)
        rows = base.read_jsonl(path)
        validate_author_batch(domain, rows)
        author_rows.extend(rows)
        author_hashes[filename] = {
            "sha256": base.sha256_file(path),
            "size": path.stat().st_size,
            "rows": len(rows),
        }

    exposed = base.read_json(base.ROUND18_DIR / "query_inventory.json")["included"]
    exposed_texts = [str(row["text"]) for row in exposed]
    all_texts = exposed_texts + [str(row["text"]) for row in author_rows]
    vectors, model_snapshot = encode_texts(
        all_texts, device, private / ".synthetic_generation_work"
    )
    exposed_vectors = vectors[: len(exposed)]
    candidate_vectors = vectors[len(exposed) :]
    exposed_normalized = {base.normalize_text(text) for text in exposed_texts}
    exposed_tokens = [base.leakage_tokens(text) for text in exposed_texts]

    eligible: dict[str, list[dict[str, Any]]] = defaultdict(list)
    rejected: list[dict[str, Any]] = []
    seen_candidate_text: dict[str, str] = {}
    for index, row in enumerate(author_rows):
        normalized = base.normalize_text(str(row["text"]))
        reason: str | None = None
        detail: Any = None
        if normalized in exposed_normalized:
            reason = "exact_exposed_duplicate"
        elif normalized in seen_candidate_text:
            reason = "exact_author_duplicate"
            detail = seen_candidate_text[normalized]
        else:
            tokens = base.leakage_tokens(str(row["text"]))
            shared_index = next(
                (
                    old_index
                    for old_index, old_tokens in enumerate(exposed_tokens)
                    if base.shared_span(tokens, old_tokens)
                ),
                None,
            )
            if shared_index is not None:
                reason = "shared_eight_token_span_with_exposed"
                detail = exposed[shared_index]["query_key"]
            else:
                similarities = exposed_vectors @ candidate_vectors[index]
                maximum = float(np.max(similarities))
                if maximum >= EXPOSED_COSINE_MAX:
                    reason = "semantic_near_duplicate_of_exposed"
                    detail = {
                        "cosine": maximum,
                        "query_key": exposed[int(np.argmax(similarities))]["query_key"],
                    }
        if reason:
            rejected.append(
                {
                    "local_id": row["local_id"],
                    "domain": row["domain"],
                    "reason": reason,
                    "detail": detail,
                }
            )
            continue
        seen_candidate_text[normalized] = str(row["local_id"])
        item = dict(row)
        item["_vector_index"] = index
        item["_selection_key"] = selection_key(row)
        eligible[str(row["domain"])].append(item)

    selected: list[dict[str, Any]] = []
    selected_tokens: list[list[str]] = []
    selected_vectors: dict[str, list[np.ndarray]] = defaultdict(list)
    for domain in base.DOMAINS:
        domain_rows = eligible[domain]
        for cell, required in SELECTED_CELL_QUOTAS.items():
            bucket = sorted(
                (row for row in domain_rows if row.get("diagnostic_cell") == cell),
                key=lambda row: row["_selection_key"],
            )
            accepted = 0
            for row in bucket:
                tokens = base.leakage_tokens(str(row["text"]))
                if any(base.shared_span(tokens, prior) for prior in selected_tokens):
                    rejected.append(
                        {
                            "local_id": row["local_id"],
                            "domain": domain,
                            "reason": "shared_eight_token_span_with_selected",
                        }
                    )
                    continue
                vector = candidate_vectors[int(row["_vector_index"])]
                same_domain = selected_vectors[domain]
                maximum = max((float(prior @ vector) for prior in same_domain), default=-1.0)
                if maximum >= SELECTED_COSINE_MAX:
                    rejected.append(
                        {
                            "local_id": row["local_id"],
                            "domain": domain,
                            "reason": "semantic_near_duplicate_with_selected",
                            "detail": {"cosine": maximum},
                        }
                    )
                    continue
                public = {key: value for key, value in row.items() if not key.startswith("_")}
                public["author_local_id"] = public.pop("local_id")
                public["query_key"] = base.object_hash(
                    {
                        "namespace": "round20-synthetic-query",
                        "seed": SEED,
                        "author_local_id": public["author_local_id"],
                        "text": base.normalize_text(str(public["text"])),
                    }
                )
                public["scenario_leakage_reviewed"] = True
                selected.append(public)
                selected_tokens.append(tokens)
                selected_vectors[domain].append(vector)
                accepted += 1
                if accepted == required:
                    break
            if accepted != required:
                raise RuntimeError(
                    f"{domain}/{cell}: selected {accepted}/{required}; "
                    "regenerate the complete author batch"
                )

    selected.sort(key=lambda row: (row["domain"], row["query_key"]))
    base.write_jsonl(private / "queries.jsonl", selected)
    metadata = {
        "schema_version": "20.0",
        "scientific_label": "SYNTHETIC_FROZEN_POC_HOLDOUT",
        "development_role_id": "round18_frozen_development_role",
        "topic_author_ids": [AUTHOR_IDS[domain] for domain in base.DOMAINS],
        "assessor_ids": ["synthetic_assessor_a", "synthetic_assessor_b"],
        "adjudicator_id": "synthetic_adjudicator",
        "mechanism_frozen_before_query_generation": True,
        "synthetic_benchmark_acknowledged": True,
        "generator_seed": SEED,
        "protocol_design_sha256": base.sha256_file(PROTOCOL),
        "generator_contract_sha256": base.sha256_file(CONTRACT),
    }
    base.write_json(private / "package_metadata.json", metadata)
    selected_counts = {
        domain: {
            str(cell): sum(
                row["domain"] == domain and row.get("diagnostic_cell") == cell for row in selected
            )
            for cell in SELECTED_CELL_QUOTAS
        }
        for domain in base.DOMAINS
    }
    manifest: dict[str, Any] = {
        "schema_version": "20.0",
        "status": "SYNTHETIC_QUERIES_SELECTED_BEFORE_RETRIEVAL",
        "scientific_label": "SYNTHETIC_FROZEN_POC_HOLDOUT",
        "seed": SEED,
        "protocol_sha256": base.sha256_file(PROTOCOL),
        "contract_sha256": base.sha256_file(CONTRACT),
        "author_files": author_hashes,
        "model": {
            "canonical_id": base.load_embedding_config().model.canonical_id,
            "revision": base.load_embedding_config().model.revision,
            "snapshot": model_snapshot,
        },
        "thresholds": {
            "exposed_cosine": EXPOSED_COSINE_MAX,
            "selected_same_domain_cosine": SELECTED_COSINE_MAX,
            "shared_token_span": 8,
        },
        "candidate_queries": len(author_rows),
        "selected_queries": len(selected),
        "selected_counts": selected_counts,
        "rejections": rejected,
        "files": {
            "queries.jsonl": {
                "sha256": base.sha256_file(private / "queries.jsonl"),
                "size": (private / "queries.jsonl").stat().st_size,
            },
            "package_metadata.json": {
                "sha256": base.sha256_file(private / "package_metadata.json"),
                "size": (private / "package_metadata.json").stat().st_size,
            },
        },
    }
    manifest["generation_id"] = base.object_hash(manifest)
    base.write_json(private / "generation_manifest.json", manifest)
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--private-dir", required=True)
    parser.add_argument("--device", default="cuda")
    args = parser.parse_args()
    result = prepare(Path(args.private_dir), args.device)
    print(json.dumps(result, ensure_ascii=False, sort_keys=True, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
