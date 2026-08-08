"""Round-20 synthetic wrapper around the frozen blind retrieval evaluator.

The shared evaluator state machine and scoring rules remain unchanged. This
wrapper changes only query provenance validation and the public bundle lineage;
it never changes a retrieval mechanism, weight, threshold, gold, or runtime.
"""

from __future__ import annotations

import importlib.metadata
import importlib.util
from collections import Counter, defaultdict
from collections.abc import Mapping, Sequence
from datetime import date
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
BASE_SCRIPT = Path(__file__).with_name("blind_retrieval_evaluator.py")
SYNTHETIC_MANIFEST = Path(__file__).with_name("synthetic_retrieval_evaluator_manifest.json")
SYNTHETIC_PROTOCOL = ROOT / "document/codex_explore/round-20-synthetic-validation-protocol.json"
AUTHORING_CONTRACT = ROOT / "document/codex_explore/round-20-synthetic-authoring-contract.md"


def import_base() -> Any:
    spec = importlib.util.spec_from_file_location("round20_blind_base", BASE_SCRIPT)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot import {BASE_SCRIPT}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


base = import_base()


def bundle_dependency_paths() -> list[Path]:
    fixed = [
        Path(__file__).resolve(),
        BASE_SCRIPT,
        Path(__file__).with_name("prepare_synthetic_holdout.py"),
        SYNTHETIC_PROTOCOL,
        AUTHORING_CONTRACT,
        ROOT / "document/codex_explore/round-20-technical-amendments.md",
        base.ROUND18_DIR / "preregistered_design.json",
        base.ROUND18_DIR / "frozen_winner.json",
        ROOT / "build/poc/retrieval/vectors.f32.npy",
        ROOT / "build/poc/retrieval/metadata.jsonl",
        ROOT / "build/poc/retrieval/retrieval_manifest.json",
        ROOT / "build/poc/hierarchy/nodes.base.jsonl",
        ROOT / "data/raw/poc/metadata.jsonl",
        ROOT / "poc/config/core_documents.yaml",
        ROOT / "poc/config/embedding_text_policy.yaml",
        ROOT / "poc/config/neo4j_import.yaml",
        ROOT / "poc/src/legal_poc/embedding.py",
        ROOT / "poc/src/legal_poc/lexical.py",
        ROOT / "poc/src/legal_poc/retrieval.py",
        ROOT / "poc/src/legal_poc/neo4j_phase.py",
    ]
    return [*fixed, *base.research_runner_paths()]


def freeze_bundle(*, confirm_refreeze: bool) -> dict[str, Any]:
    if SYNTHETIC_MANIFEST.exists() and not confirm_refreeze:
        raise RuntimeError("synthetic bundle exists; use --confirm-refreeze explicitly")
    missing = [path for path in bundle_dependency_paths() if not path.is_file()]
    if missing:
        raise FileNotFoundError("missing bundle dependencies: " + ", ".join(map(str, missing)))
    revision = base.load_embedding_config().model.revision
    head_path = base.find_colbert_head(revision)
    if head_path is None:
        raise FileNotFoundError("pinned BGE-M3 ColBERT head is unavailable")
    environment: dict[str, str | None] = {}
    for package in (
        "numpy",
        "torch",
        "transformers",
        "sentence-transformers",
        "rank-bm25",
    ):
        try:
            environment[package] = importlib.metadata.version(package)
        except importlib.metadata.PackageNotFoundError:
            environment[package] = None
    payload: dict[str, Any] = {
        "schema_version": "20.0",
        "status": "FROZEN_AWAITING_SYNTHETIC_QUERY_PACKAGE",
        "scientific_label": "SYNTHETIC_FROZEN_POC_HOLDOUT",
        "purpose": "one-way POC evaluation of the frozen Round-18 title consensus",
        "round18_design_hash": base.ROUND18_DESIGN_HASH,
        "protocol_sha256": base.sha256_file(SYNTHETIC_PROTOCOL),
        "authoring_contract_sha256": base.sha256_file(AUTHORING_CONTRACT),
        "files": {
            path.relative_to(ROOT).as_posix(): {
                "sha256": base.sha256_file(path),
                "size": path.stat().st_size,
            }
            for path in bundle_dependency_paths()
        },
        "model": {
            "canonical_id": "BAAI/bge-m3",
            "revision": revision,
            "colbert_head_sha256": base.sha256_file(head_path),
        },
        "environment": environment,
        "private_data_policy": {
            "location": "outside repository",
            "synthetic_provenance": True,
            "candidate_frozen_before_generation": True,
            "qrels_parsed_by_retrieval_actions": False,
            "single_final_score": True,
        },
    }
    payload["bundle_id"] = base.object_hash(payload)
    base.write_json(SYNTHETIC_MANIFEST, payload)
    return payload


def validate_queries(queries: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    if len(queries) != 120:
        raise ValueError(f"synthetic holdout requires exactly 120 queries, got {len(queries)}")
    keys: set[str] = set()
    domains: Counter[str] = Counter()
    streams: Counter[str] = Counter()
    cells: dict[str, Counter[str]] = defaultdict(Counter)
    authors: Counter[str] = Counter()
    forbidden = {
        "expected_owner_id",
        "expected_dieu_id",
        "expected_version_id",
        "relevance_grade",
    }
    for row in queries:
        key = row.get("query_key")
        if not isinstance(key, str) or not base.HEX64.fullmatch(key) or key in keys:
            raise ValueError("query_key must be unique lowercase SHA-256")
        keys.add(key)
        if forbidden.intersection(row):
            raise ValueError(f"{key}: retrieval query contains forbidden qrel fields")
        domain = row.get("domain")
        if domain not in base.DOMAINS:
            raise ValueError(f"{key}: invalid domain")
        text = row.get("text")
        if not isinstance(text, str) or not text.strip():
            raise ValueError(f"{key}: nonempty text required")
        as_of = row.get("as_of_date")
        if as_of is not None:
            date.fromisoformat(str(as_of))
        if row.get("scenario_leakage_reviewed") is not True:
            raise ValueError(f"{key}: deterministic leakage review required")
        author = row.get("topic_author_id")
        if not isinstance(author, str) or not author:
            raise ValueError(f"{key}: topic_author_id required")
        if row.get("source_type") != "synthetic_isolated_author":
            raise ValueError(f"{key}: synthetic source_type required")
        stream = row.get("stream")
        if stream not in {"naturalistic_core", "diagnostic_challenge"}:
            raise ValueError(f"{key}: invalid stream")
        cell = row.get("diagnostic_cell")
        if stream == "naturalistic_core" and cell is not None:
            raise ValueError(f"{key}: naturalistic query cannot have diagnostic_cell")
        if stream == "diagnostic_challenge" and cell not in base.DIAGNOSTIC_CELLS:
            raise ValueError(f"{key}: invalid diagnostic_cell")
        domains[str(domain)] += 1
        streams[str(stream)] += 1
        authors[author] += 1
        if cell is not None:
            cells[str(domain)][str(cell)] += 1
    if domains != Counter({domain: 40 for domain in base.DOMAINS}):
        raise ValueError(f"domain quota mismatch: {dict(domains)}")
    if streams != Counter({"naturalistic_core": 72, "diagnostic_challenge": 48}):
        raise ValueError(f"stream quota mismatch: {dict(streams)}")
    for domain in base.DOMAINS:
        if cells[domain] != Counter(base.DIAGNOSTIC_CELLS):
            raise ValueError(f"{domain}: diagnostic quota mismatch: {dict(cells[domain])}")
    return {
        "queries": len(queries),
        "domains": dict(domains),
        "streams": dict(streams),
        "authors": dict(authors),
        "source_type": "synthetic_isolated_author",
        "diagnostic_cells": {domain: dict(cells[domain]) for domain in base.DOMAINS},
    }


def validate_package_metadata(metadata: Mapping[str, Any]) -> dict[str, Any]:
    required = (
        "development_role_id",
        "topic_author_ids",
        "assessor_ids",
        "adjudicator_id",
    )
    for field in required:
        if field not in metadata:
            raise ValueError(f"package_metadata missing {field}")
    if metadata.get("schema_version") != "20.0":
        raise ValueError("synthetic package metadata schema_version must be 20.0")
    if metadata.get("scientific_label") != "SYNTHETIC_FROZEN_POC_HOLDOUT":
        raise ValueError("synthetic scientific label is required")
    if metadata.get("mechanism_frozen_before_query_generation") is not True:
        raise ValueError("mechanism freeze certificate is required")
    if metadata.get("synthetic_benchmark_acknowledged") is not True:
        raise ValueError("synthetic provenance acknowledgement is required")
    if metadata.get("generator_seed") != 2026080820:
        raise ValueError("generator seed does not match preregistration")
    if metadata.get("protocol_design_sha256") != base.sha256_file(SYNTHETIC_PROTOCOL):
        raise ValueError("private package pins the wrong synthetic protocol")
    if metadata.get("generator_contract_sha256") != base.sha256_file(AUTHORING_CONTRACT):
        raise ValueError("private package pins the wrong authoring contract")
    authors = metadata["topic_author_ids"]
    assessors = metadata["assessor_ids"]
    if not isinstance(authors, list) or set(authors) != {
        "author_dat_dai",
        "author_giao_thong",
        "author_lao_dong",
    }:
        raise ValueError("three frozen synthetic topic authors are required")
    if not isinstance(assessors, list) or len(set(assessors)) < 2:
        raise ValueError("at least two assessor IDs are required")
    roles = [
        metadata["development_role_id"],
        *authors,
        *assessors,
        metadata["adjudicator_id"],
    ]
    if len(roles) != len(set(roles)):
        raise ValueError("development, author, assessor and adjudicator IDs must be disjoint")
    return {
        "role_count": len(roles),
        "mechanism_frozen": True,
        "synthetic_provenance": True,
    }


base.BUNDLE_MANIFEST = SYNTHETIC_MANIFEST
base.PROTOCOL_PATH = SYNTHETIC_PROTOCOL
base.bundle_dependency_paths = bundle_dependency_paths
base.freeze_bundle = freeze_bundle
base.validate_queries = validate_queries
base.validate_package_metadata = validate_package_metadata


if __name__ == "__main__":
    raise SystemExit(base.main())
