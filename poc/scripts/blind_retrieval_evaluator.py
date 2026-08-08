"""Frozen, evaluator-side harness for the Phase-7 retrieval blind holdout.

This is evaluation tooling, not runtime retrieval. Private queries and qrels
must remain outside the repository. Retrieval actions parse queries only; qrels
are opened for package sealing and final scoring, never for ranking.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.metadata
import importlib.util
import json
import math
import os
import random
import re
import statistics
import sys
import time
import unicodedata
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Mapping, Sequence
from datetime import date
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "poc" / "src"))

from legal_poc.environment import load_embedding_config  # noqa: E402
BUNDLE_MANIFEST = Path(__file__).with_name("blind_retrieval_evaluator_manifest.json")
PROTOCOL_PATH = ROOT / "document/codex_explore/phase7-retrieval-blind-validation-protocol.json"
ROUND18_DIR = ROOT / "build/poc/experiments/hybrid_retrieval_research_round18"
ROUND18_RUNNER = ROUND18_DIR / "run_round18.py"
ROUND18_DESIGN_HASH = "17dd217907e5529f26220c10bd4789bdedd7a1d0c3a5f107d21a1c969b6ee234"
ROUND19_DESIGN_FILE_HASH = "04155c6cbd236f036521f509be6af23670dbc0faac89222158d731e844c157b0"

PARENT = "round16_authority_unique_dieu_colbert"
CANDIDATE = "body_title_colbert_bm25_consensus_swap"
GLOBAL = "global_rrf"
DENSE = "dense_bge_m3"
BM25 = "bm25"
HIERARCHY = "round10_authority_hierarchy"
SYSTEMS = (GLOBAL, PARENT, CANDIDATE)
ASSESSMENT_SYSTEMS = (BM25, DENSE, GLOBAL, HIERARCHY, PARENT, CANDIDATE)
DOMAINS = ("dat_dai", "giao_thong", "lao_dong")
DIAGNOSTIC_CELLS = {
    "cross_document_repeated_phrase_title_governs": 4,
    "cross_document_repeated_phrase_body_governs_negative_control": 4,
    "same_document_precise_numeric_khoan": 2,
    "dated_or_version_sensitive": 2,
    "missing_or_duplicate_title_fallback": 2,
    "generic_scope_negative_control": 2,
}
HEX64 = re.compile(r"^[0-9a-f]{64}$")
TOKEN_RE = re.compile(r"[\wÀ-ỹ]+", re.UNICODE)
PHASE6_P95_MAX_SECONDS = 0.25
RELATIVE_P95_MAX = 1.10
RANDOMIZATION_TRIALS = 100_000
BOOTSTRAP_TRIALS = 10_000
STAT_SEED = 190019


def canonical_bytes(value: Any) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode(
        "utf-8"
    )


def object_hash(value: Any) -> str:
    return hashlib.sha256(canonical_bytes(value)).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
        encoding="utf-8",
        newline="\n",
    )


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, 1):
            if not line.strip():
                continue
            value = json.loads(line)
            if not isinstance(value, dict):
                raise ValueError(f"{path.name}:{line_number}: object required")
            rows.append(value)
    return rows


def write_jsonl(path: Path, values: Iterable[Mapping[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        for value in values:
            handle.write(json.dumps(value, ensure_ascii=False, sort_keys=True) + "\n")


def is_within(path: Path, parent: Path) -> bool:
    try:
        path.resolve().relative_to(parent.resolve())
        return True
    except ValueError:
        return False


def external_private_dir(raw: str | None) -> Path:
    if not raw:
        raise ValueError("--private-dir is required for this action")
    path = Path(raw).resolve()
    if is_within(path, ROOT):
        raise ValueError("private holdout must be outside the repository workspace")
    if not path.is_dir():
        raise FileNotFoundError(path)
    return path


def import_file(name: str, path: Path) -> Any:
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot import {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def research_runner_paths() -> list[Path]:
    roots = [
        ROOT / "build/poc/experiments/hybrid_retrieval_research",
        *[
            ROOT / f"build/poc/experiments/hybrid_retrieval_research_round{number}"
            for number in (2, 8, 9, 10, 11, 14, 15, 16, 17, 18)
        ],
    ]
    paths: list[Path] = []
    for base in roots:
        paths.extend(sorted(base.glob("run*.py")))
    return paths


def bundle_dependency_paths() -> list[Path]:
    fixed = [
        Path(__file__).resolve(),
        PROTOCOL_PATH,
        ROOT / "document/codex_explore/phase7-retrieval-blind-validation-proposal.md",
        ROOT / "document/codex_explore/phase7-blind-holdout-authoring-guide.md",
        ROUND18_DIR / "preregistered_design.json",
        ROUND18_DIR / "frozen_winner.json",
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
    return [*fixed, *research_runner_paths()]


def find_colbert_head(revision: str) -> Path | None:
    roots: list[Path] = []
    if os.environ.get("HF_HOME"):
        roots.append(Path(os.environ["HF_HOME"]) / "hub")
    if os.environ.get("HUGGINGFACE_HUB_CACHE"):
        roots.append(Path(os.environ["HUGGINGFACE_HUB_CACHE"]))
    roots.extend(
        [
            Path.home() / ".cache/huggingface/hub",
            Path.home() / ".cache/huggingface/transformers",
        ]
    )
    relative = Path("models--BAAI--bge-m3/snapshots") / revision / "colbert_linear.pt"
    for root in roots:
        candidate = root / relative
        if candidate.is_file():
            return candidate.resolve()
    return None


def freeze_bundle(*, confirm_refreeze: bool) -> dict[str, Any]:
    if BUNDLE_MANIFEST.exists() and not confirm_refreeze:
        raise RuntimeError("bundle manifest exists; use --confirm-refreeze explicitly")
    missing = [path for path in bundle_dependency_paths() if not path.is_file()]
    if missing:
        raise FileNotFoundError("missing bundle dependencies: " + ", ".join(map(str, missing)))
    revision = load_embedding_config().model.revision
    head_path = find_colbert_head(revision)
    if head_path is None:
        raise FileNotFoundError("pinned BGE-M3 colbert_linear.pt is not in the local HF cache")
    files = {
        path.relative_to(ROOT).as_posix(): {
            "sha256": sha256_file(path),
            "size": path.stat().st_size,
        }
        for path in bundle_dependency_paths()
    }
    environment = {}
    for package in ("numpy", "torch", "transformers", "sentence-transformers", "rank-bm25"):
        try:
            environment[package] = importlib.metadata.version(package)
        except importlib.metadata.PackageNotFoundError:
            environment[package] = None
    payload: dict[str, Any] = {
        "schema_version": "1.0",
        "status": "FROZEN_AWAITING_INDEPENDENT_PRIVATE_HOLDOUT",
        "purpose": "external blind evaluation of frozen Round-18 title consensus",
        "round18_design_hash": ROUND18_DESIGN_HASH,
        "round19_design_file_sha256": ROUND19_DESIGN_FILE_HASH,
        "protocol_sha256": sha256_file(PROTOCOL_PATH),
        "files": files,
        "model": {
            "canonical_id": "BAAI/bge-m3",
            "revision": revision,
            "colbert_head_sha256": sha256_file(head_path),
        },
        "environment": environment,
        "private_data_policy": {
            "location": "outside repository",
            "queries_sealed_before_assessment_pool": True,
            "queries_available_to_retrieval_actions": True,
            "qrels_parsed_by_retrieval_actions": False,
            "qrel_bytes_hashed_for_seal_integrity": True,
            "single_final_score": True,
        },
    }
    payload["bundle_id"] = object_hash(payload)
    write_json(BUNDLE_MANIFEST, payload)
    return payload


def verify_bundle() -> dict[str, Any]:
    if not BUNDLE_MANIFEST.is_file():
        raise FileNotFoundError("bundle is not frozen")
    manifest = read_json(BUNDLE_MANIFEST)
    claimed = manifest.pop("bundle_id")
    actual = object_hash(manifest)
    manifest["bundle_id"] = claimed
    if claimed != actual:
        raise RuntimeError("bundle manifest self-hash mismatch")
    if manifest["round18_design_hash"] != ROUND18_DESIGN_HASH:
        raise RuntimeError("Round-18 design hash mismatch")
    for relative, expected in manifest["files"].items():
        path = ROOT / relative
        if not path.is_file() or path.stat().st_size != expected["size"]:
            raise RuntimeError(f"bundle dependency missing/size drift: {relative}")
        if sha256_file(path) != expected["sha256"]:
            raise RuntimeError(f"bundle dependency hash drift: {relative}")
    head_path = find_colbert_head(manifest["model"]["revision"])
    if head_path is None or sha256_file(head_path) != manifest["model"]["colbert_head_sha256"]:
        raise RuntimeError("pinned ColBERT head missing or drifted")
    for package, expected in manifest["environment"].items():
        try:
            actual_version = importlib.metadata.version(package)
        except importlib.metadata.PackageNotFoundError:
            actual_version = None
        if actual_version != expected:
            raise RuntimeError(
                f"evaluator environment drift: {package}={actual_version!r}, expected {expected!r}"
            )
    return manifest


def normalize_text(value: str) -> str:
    return " ".join(unicodedata.normalize("NFC", value).casefold().split())


def leakage_tokens(value: str) -> list[str]:
    cleaned = re.sub(
        r"\b(?:điều|khoản|điểm)\s+[\w.-]+|\b\d{1,4}/\d{4}/[\w-]+\b",
        " ",
        normalize_text(value),
    )
    return TOKEN_RE.findall(cleaned)


def shared_span(left: Sequence[str], right: Sequence[str], length: int = 8) -> bool:
    if len(left) < length or len(right) < length:
        return False
    spans = {tuple(left[index : index + length]) for index in range(len(left) - length + 1)}
    return any(
        tuple(right[index : index + length]) in spans for index in range(len(right) - length + 1)
    )


def query_paths(private: Path) -> tuple[Path, Path, Path, Path]:
    return (
        private / "queries.jsonl",
        private / "qrels.jsonl",
        private / "package_metadata.json",
        private / "private_manifest.json",
    )


def query_seal_paths(private: Path) -> tuple[Path, Path, Path]:
    return (
        private / "queries.jsonl",
        private / "package_metadata.json",
        private / "query_manifest.json",
    )


def assessment_pool_paths(private: Path) -> tuple[Path, Path]:
    return (
        private / "assessment_pool.jsonl",
        private / "assessment_pool_manifest.json",
    )


def validate_queries(queries: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    if len(queries) != 120:
        raise ValueError(f"holdout requires exactly 120 queries, got {len(queries)}")
    keys: set[str] = set()
    domains: Counter[str] = Counter()
    streams: Counter[str] = Counter()
    source_types: Counter[str] = Counter()
    naturalistic_source_types: Counter[str] = Counter()
    cells: dict[str, Counter[str]] = defaultdict(Counter)
    forbidden = {
        "expected_owner_id",
        "expected_dieu_id",
        "expected_version_id",
        "relevance_grade",
    }
    for row in queries:
        key = row.get("query_key")
        if not isinstance(key, str) or not HEX64.fullmatch(key) or key in keys:
            raise ValueError("query_key must be unique lowercase SHA-256")
        keys.add(key)
        if forbidden.intersection(row):
            raise ValueError(f"{key}: retrieval query contains forbidden qrel fields")
        domain = row.get("domain")
        if domain not in DOMAINS:
            raise ValueError(f"{key}: invalid domain")
        text = row.get("text")
        if not isinstance(text, str) or not text.strip():
            raise ValueError(f"{key}: nonempty text required")
        as_of = row.get("as_of_date")
        if as_of is not None:
            date.fromisoformat(str(as_of))
        if row.get("scenario_leakage_reviewed") is not True:
            raise ValueError(f"{key}: independent scenario leakage review required")
        if not isinstance(row.get("topic_author_id"), str) or not row["topic_author_id"]:
            raise ValueError(f"{key}: topic_author_id required")
        stream = row.get("stream")
        if stream not in {"naturalistic_core", "diagnostic_challenge"}:
            raise ValueError(f"{key}: invalid stream")
        source_type = row.get("source_type")
        if source_type not in {"deidentified_consultation", "neutral_fact_sheet"}:
            raise ValueError(f"{key}: invalid source_type")
        cell = row.get("diagnostic_cell")
        if stream == "naturalistic_core" and cell is not None:
            raise ValueError(f"{key}: naturalistic query cannot have diagnostic_cell")
        if stream == "diagnostic_challenge" and cell not in DIAGNOSTIC_CELLS:
            raise ValueError(f"{key}: invalid diagnostic_cell")
        domains[domain] += 1
        streams[stream] += 1
        source_types[source_type] += 1
        if stream == "naturalistic_core":
            naturalistic_source_types[source_type] += 1
        if cell is not None:
            cells[domain][cell] += 1
    if domains != Counter({domain: 40 for domain in DOMAINS}):
        raise ValueError(f"domain quota mismatch: {dict(domains)}")
    if streams != Counter({"naturalistic_core": 72, "diagnostic_challenge": 48}):
        raise ValueError(f"stream quota mismatch: {dict(streams)}")
    if naturalistic_source_types["deidentified_consultation"] < 36:
        raise ValueError("naturalistic core requires at least 36 deidentified consultations")
    for domain in DOMAINS:
        if cells[domain] != Counter(DIAGNOSTIC_CELLS):
            raise ValueError(f"{domain}: diagnostic quota mismatch: {dict(cells[domain])}")
    return {
        "queries": len(queries),
        "domains": dict(domains),
        "streams": dict(streams),
        "source_types": dict(source_types),
        "naturalistic_source_types": dict(naturalistic_source_types),
        "diagnostic_cells": {domain: dict(cells[domain]) for domain in DOMAINS},
    }


def validate_query_leakage(queries: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    inventory = read_json(ROUND18_DIR / "query_inventory.json")
    exposed = inventory["included"]
    exposed_normalized = {normalize_text(row["text"]): row["query_key"] for row in exposed}
    exposed_tokens = [(row["query_key"], leakage_tokens(row["text"])) for row in exposed]
    for row in queries:
        key = row["query_key"]
        normalized = normalize_text(row["text"])
        if normalized in exposed_normalized:
            raise ValueError(f"{key}: exact duplicate of existing query")
        tokens = leakage_tokens(row["text"])
        for old_key, old_tokens in exposed_tokens:
            if shared_span(tokens, old_tokens):
                raise ValueError(f"{key}: shared >=8-token span with existing query {old_key}")
    return {"exact_duplicates": 0, "shared_eight_token_spans": 0}


def temporal_eligible(row: Mapping[str, Any], as_of: str | None) -> bool:
    status = row.get("temporal_status")
    if as_of is None:
        return status != "never_effective"
    if status != "verified" or not row.get("hieu_luc_tu"):
        return False
    target = date.fromisoformat(as_of)
    start = date.fromisoformat(row["hieu_luc_tu"])
    end = date.fromisoformat(row["hieu_luc_den"]) if row.get("hieu_luc_den") else None
    return start <= target and (end is None or target < end)


def validate_qrels(
    queries: Sequence[Mapping[str, Any]],
    qrels: Sequence[Mapping[str, Any]],
    pooled_pairs: set[tuple[str, str]],
) -> dict[str, Any]:
    query_by_key = {row["query_key"]: row for row in queries}
    metadata_rows = read_jsonl(ROOT / "build/poc/retrieval/metadata.jsonl")
    metadata_by_version = {row["version_id"]: row for row in metadata_rows}
    old_inventory = read_json(ROUND18_DIR / "query_inventory.json")["included"]
    old_pairs = {
        (row["expected_owner_id"], row["expected_version_id"])
        for row in old_inventory
        if row.get("expected_version_id")
    }
    old_docs_by_domain: dict[str, set[str]] = defaultdict(set)
    for row in old_inventory:
        if row.get("expected_source_doc_name"):
            old_docs_by_domain[row["domain"]].add(str(row["expected_source_doc_name"]))
    grade3: Counter[str] = Counter()
    primary_docs: dict[str, set[str]] = defaultdict(set)
    judged_pairs: set[tuple[str, str]] = set()
    grades: Counter[int] = Counter()
    for row in qrels:
        key = row.get("query_key")
        if key not in query_by_key:
            raise ValueError("qrel references unknown query_key")
        grade = row.get("relevance_grade")
        if grade not in {0, 1, 2, 3}:
            raise ValueError(f"{key}: relevance_grade must be 0..3")
        version = row.get("version_id")
        if not isinstance(version, str) or version not in metadata_by_version:
            raise ValueError(f"{key}: unknown version_id")
        pair = (key, version)
        if pair in judged_pairs:
            raise ValueError(f"{key}: duplicate version judgment")
        judged_pairs.add(pair)
        metadata = metadata_by_version[version]
        for field in ("owner_id", "dieu_id", "source_doc_name"):
            if str(row.get(field)) != str(metadata[field]):
                raise ValueError(f"{key}: {field} does not match retrieval metadata")
        annotators = row.get("annotator_ids")
        if not isinstance(annotators, list) or len(set(annotators)) < 2:
            raise ValueError(f"{key}: two independent annotator_ids required")
        if row.get("adjudication_status") not in {"agreed", "adjudicated"}:
            raise ValueError(f"{key}: unresolved adjudication")
        if grade > 0:
            if (
                not isinstance(row.get("minimal_evidence_quote"), str)
                or not row["minimal_evidence_quote"].strip()
            ):
                raise ValueError(f"{key}: positive qrel requires minimal evidence")
            marker = row.get("evidence_start_or_sha256")
            if not (
                (isinstance(marker, int) and marker >= 0)
                or (isinstance(marker, str) and HEX64.fullmatch(marker))
            ):
                raise ValueError(f"{key}: evidence offset/hash required")
            if (
                not isinstance(row.get("effective_date_rationale"), str)
                or not row["effective_date_rationale"].strip()
            ):
                raise ValueError(f"{key}: effective_date_rationale required")
            if not temporal_eligible(metadata, query_by_key[key].get("as_of_date")):
                raise ValueError(f"{key}: positive qrel version is temporally ineligible")
        if grade == 3:
            target = (metadata["owner_id"], version)
            if target in old_pairs:
                raise ValueError(f"{key}: primary owner/version reuses existing gold")
            grade3[key] += 1
            primary_docs[query_by_key[key]["domain"]].add(str(metadata["source_doc_name"]))
        grades[int(grade)] += 1
    missing = sorted(set(query_by_key) - set(grade3))
    if missing:
        raise ValueError(f"queries without grade-3 authority: {missing[:5]}")
    missing_pool_judgments = sorted(pooled_pairs - judged_pairs)
    if missing_pool_judgments:
        raise ValueError(f"assessment pool contains unjudged items: {missing_pool_judgments[:5]}")
    overlap: dict[str, Any] = {}
    for domain in DOMAINS:
        docs = primary_docs[domain]
        new_docs = docs - old_docs_by_domain[domain]
        ratio = len(new_docs) / len(docs) if docs else 0.0
        if ratio < 0.5:
            raise ValueError(f"{domain}: fewer than half of primary documents are new")
        overlap[domain] = {
            "primary_documents": len(docs),
            "new_documents": len(new_docs),
            "new_ratio": ratio,
        }
    return {
        "qrels": len(qrels),
        "grades": dict(grades),
        "queries_with_grade3": len(grade3),
        "pooled_items_judged": len(pooled_pairs),
        "primary_document_novelty": overlap,
    }


def validate_package_metadata(metadata: Mapping[str, Any]) -> dict[str, Any]:
    required_roles = (
        "development_role_id",
        "topic_author_ids",
        "assessor_ids",
        "adjudicator_id",
    )
    for field in required_roles:
        if field not in metadata:
            raise ValueError(f"package_metadata missing {field}")
    if metadata.get("schema_version") != "1.0":
        raise ValueError("package_metadata schema_version must be 1.0")
    if metadata.get("development_role_blind_certified") is not True:
        raise ValueError("development-role blindness certificate required")
    seed_commit = metadata.get("sampling_seed_commit_sha256")
    if not isinstance(seed_commit, str) or not HEX64.fullmatch(seed_commit):
        raise ValueError("sampling seed commitment must be lowercase SHA-256")
    if metadata.get("protocol_design_sha256") != sha256_file(PROTOCOL_PATH):
        raise ValueError("private package pins the wrong protocol")
    authors = metadata["topic_author_ids"]
    assessors = metadata["assessor_ids"]
    if not isinstance(authors, list) or not authors:
        raise ValueError("topic_author_ids must be nonempty")
    if not isinstance(assessors, list) or len(set(assessors)) < 2:
        raise ValueError("at least two assessor_ids required")
    roles = [metadata["development_role_id"], *authors, *assessors, metadata["adjudicator_id"]]
    if len(roles) != len(set(roles)):
        raise ValueError("development, author, assessor and adjudicator roles must be disjoint")
    return {"role_count": len(roles), "blind_certified": True}


def validate_query_package(private: Path) -> dict[str, Any]:
    queries_path, metadata_path, _ = query_seal_paths(private)
    for path in (queries_path, metadata_path):
        if not path.is_file():
            raise FileNotFoundError(path)
    queries = read_jsonl(queries_path)
    metadata = read_json(metadata_path)
    authors = set(metadata.get("topic_author_ids") or [])
    for row in queries:
        if row.get("topic_author_id") not in authors:
            raise ValueError(f"{row.get('query_key')}: topic_author_id is not declared")
    return {
        "queries": validate_queries(queries),
        "leakage": validate_query_leakage(queries),
        "roles": validate_package_metadata(metadata),
    }


def seal_query_package(private: Path) -> dict[str, Any]:
    bundle = verify_bundle()
    summary = validate_query_package(private)
    queries_path, metadata_path, manifest_path = query_seal_paths(private)
    if (private / "qrels.jsonl").exists():
        raise RuntimeError("qrels must not exist before the query package is sealed")
    if manifest_path.exists():
        raise RuntimeError("private query package is already sealed")
    payload: dict[str, Any] = {
        "schema_version": "1.0",
        "status": "PRIVATE_QUERIES_SEALED_BEFORE_POOLING",
        "bundle_id": bundle["bundle_id"],
        "protocol_sha256": bundle["protocol_sha256"],
        "files": {
            path.name: {"sha256": sha256_file(path), "size": path.stat().st_size}
            for path in (queries_path, metadata_path)
        },
        "validation_summary": summary,
    }
    payload["query_package_id"] = object_hash(payload)
    write_json(manifest_path, payload)
    return payload


def verify_query_seal(private: Path) -> dict[str, Any]:
    queries_path, metadata_path, manifest_path = query_seal_paths(private)
    if not manifest_path.is_file():
        raise FileNotFoundError("private queries have not been sealed")
    manifest = read_json(manifest_path)
    claimed = manifest.pop("query_package_id")
    actual = object_hash(manifest)
    manifest["query_package_id"] = claimed
    if claimed != actual:
        raise RuntimeError("query manifest self-hash mismatch")
    bundle = verify_bundle()
    if manifest["bundle_id"] != bundle["bundle_id"]:
        raise RuntimeError("query package pins a different evaluator bundle")
    for path in (queries_path, metadata_path):
        expected = manifest["files"][path.name]
        if path.stat().st_size != expected["size"] or sha256_file(path) != expected["sha256"]:
            raise RuntimeError(f"sealed query file drift: {path.name}")
    return manifest


def verify_assessment_pool(private: Path) -> dict[str, Any]:
    query_seal = verify_query_seal(private)
    pool_path, manifest_path = assessment_pool_paths(private)
    if not pool_path.is_file() or not manifest_path.is_file():
        raise FileNotFoundError("assessment pool has not been prepared")
    manifest = read_json(manifest_path)
    claimed = manifest.pop("assessment_pool_id")
    actual = object_hash(manifest)
    manifest["assessment_pool_id"] = claimed
    if claimed != actual:
        raise RuntimeError("assessment-pool manifest self-hash mismatch")
    if manifest["query_package_id"] != query_seal["query_package_id"]:
        raise RuntimeError("assessment pool pins a different query package")
    expected = manifest["files"][pool_path.name]
    if pool_path.stat().st_size != expected["size"] or sha256_file(pool_path) != expected["sha256"]:
        raise RuntimeError("assessment pool drift")
    query_keys = {row["query_key"] for row in read_jsonl(private / "queries.jsonl")}
    seen: set[tuple[str, str]] = set()
    forbidden = {"mechanism", "rank", "score", "retrieval_score", "system_id"}
    for row in read_jsonl(pool_path):
        key = row.get("query_key")
        version = row.get("version_id")
        if key not in query_keys or not isinstance(version, str):
            raise ValueError("assessment pool references an unknown query/version")
        pair = (str(key), version)
        if pair in seen:
            raise ValueError(f"duplicate assessment-pool item: {pair}")
        if forbidden.intersection(row):
            raise ValueError(f"assessment pool leaks rank/system identity: {pair}")
        if not isinstance(row.get("pool_item_id"), str) or not HEX64.fullmatch(row["pool_item_id"]):
            raise ValueError(f"assessment pool item has invalid opaque ID: {pair}")
        seen.add(pair)
    if len(seen) != manifest["pooled_items"]:
        raise RuntimeError("assessment-pool item count mismatch")
    return manifest


def validate_private_package(private: Path) -> dict[str, Any]:
    query_seal = verify_query_seal(private)
    pool_manifest = verify_assessment_pool(private)
    queries_path, qrels_path, metadata_path, _ = query_paths(private)
    if not qrels_path.is_file():
        raise FileNotFoundError(qrels_path)
    queries = read_jsonl(queries_path)
    qrels = read_jsonl(qrels_path)
    metadata = read_json(metadata_path)
    assessors = set(metadata.get("assessor_ids") or [])
    adjudicator = metadata.get("adjudicator_id")
    for row in qrels:
        if not set(row.get("annotator_ids") or []).issubset(assessors):
            raise ValueError(f"{row.get('query_key')}: undeclared assessor ID")
        if (
            row.get("adjudication_status") == "adjudicated"
            and row.get("adjudicator_id") != adjudicator
        ):
            raise ValueError(f"{row.get('query_key')}: adjudicator_id mismatch")
    pooled_pairs = {
        (str(row["query_key"]), str(row["version_id"]))
        for row in read_jsonl(private / "assessment_pool.jsonl")
    }
    return {
        "query_package_id": query_seal["query_package_id"],
        "assessment_pool_id": pool_manifest["assessment_pool_id"],
        "qrels": validate_qrels(queries, qrels, pooled_pairs),
    }


def seal_private_package(private: Path) -> dict[str, Any]:
    bundle = verify_bundle()
    summary = validate_private_package(private)
    queries_path, qrels_path, metadata_path, manifest_path = query_paths(private)
    pool_path, pool_manifest_path = assessment_pool_paths(private)
    if manifest_path.exists():
        raise RuntimeError("private package is already sealed")
    payload: dict[str, Any] = {
        "schema_version": "1.0",
        "status": "PRIVATE_HOLDOUT_SEALED",
        "bundle_id": bundle["bundle_id"],
        "protocol_sha256": bundle["protocol_sha256"],
        "files": {
            path.name: {"sha256": sha256_file(path), "size": path.stat().st_size}
            for path in (
                queries_path,
                qrels_path,
                metadata_path,
                pool_path,
                pool_manifest_path,
            )
        },
        "validation_summary": summary,
    }
    payload["private_package_id"] = object_hash(payload)
    write_json(manifest_path, payload)
    return payload


def verify_private_seal(private: Path) -> dict[str, Any]:
    queries_path, qrels_path, metadata_path, manifest_path = query_paths(private)
    pool_path, pool_manifest_path = assessment_pool_paths(private)
    if not manifest_path.is_file():
        raise FileNotFoundError("private package has not been sealed")
    manifest = read_json(manifest_path)
    claimed = manifest.pop("private_package_id")
    actual = object_hash(manifest)
    manifest["private_package_id"] = claimed
    if claimed != actual:
        raise RuntimeError("private manifest self-hash mismatch")
    bundle = verify_bundle()
    if manifest["bundle_id"] != bundle["bundle_id"]:
        raise RuntimeError("private package pins a different evaluator bundle")
    for path in (queries_path, qrels_path, metadata_path, pool_path, pool_manifest_path):
        expected = manifest["files"][path.name]
        if path.stat().st_size != expected["size"] or sha256_file(path) != expected["sha256"]:
            raise RuntimeError(f"sealed private file drift: {path.name}")
    return manifest


def load_round18(work: Path) -> Any:
    runtime = import_file("blind_round18", ROUND18_RUNNER)
    runtime.r1.OUT = work / "dense"
    runtime.r1.OUT.mkdir(parents=True, exist_ok=True)
    return runtime


def encode_cache(
    *,
    runtime: Any,
    keys: Sequence[str],
    texts: Sequence[str],
    model: Any,
    head: Any,
    tokenizer: Any,
    device: str,
    matrix_path: Path,
    index_path: Path,
    schema_version: str,
) -> dict[str, Any]:
    import numpy as np

    embedding_config = runtime.r1.load_embedding_config()
    normalized = [
        runtime.r1.normalize_embedding_text(text, embedding_config) if text.strip() else None
        for text in texts
    ]
    positions = [index for index, text in enumerate(normalized) if text is not None]
    encoded_nonempty = runtime.r11.encode_colbert(
        [normalized[index] for index in positions], model, head, tokenizer, device
    )
    encoded = [np.zeros((0, head.out_features), dtype=np.float16) for _ in keys]
    for position, value in zip(positions, encoded_nonempty, strict=True):
        encoded[position] = value
    indptr = [0]
    for value in encoded:
        indptr.append(indptr[-1] + len(value))
    matrix = (
        np.concatenate(encoded, axis=0)
        if encoded
        else np.zeros((0, head.out_features), dtype=np.float16)
    )
    matrix_path.parent.mkdir(parents=True, exist_ok=True)
    np.save(matrix_path, matrix, allow_pickle=False)
    index = {
        "schema_version": schema_version,
        "keys": list(keys),
        "indptr": indptr,
        "empty_entry_keys": [keys[index] for index, text in enumerate(normalized) if text is None],
        "matrix_sha256": sha256_file(matrix_path),
        "tokens": len(matrix),
    }
    write_json(index_path, index)
    return index


def prepare_private_cache(private: Path, device: str) -> dict[str, Any]:
    sealed = verify_query_seal(private)
    queries_path, _, _, _ = query_paths(private)
    queries = read_jsonl(queries_path)
    work = private / ".blind_eval_work"
    cache_manifest_path = work / "cache_manifest.json"
    if cache_manifest_path.exists():
        return verify_cache(private)
    runtime = load_round18(work)
    corpus = runtime.r1.load_corpus()
    vectors = runtime.r1.query_vectors(queries, corpus, device=device)
    passage_rows: set[int] = set()
    dieu_ids: set[str] = set()
    for query in queries:
        candidates = runtime.r1.score_candidates(query, vectors[query["query_key"]], corpus)
        if not candidates:
            raise RuntimeError(f"{query['query_key']}: no temporally eligible candidates")
        by_id = {row["version_id"]: row for row in candidates}
        pool = runtime.r15.article_representatives(candidates)[: runtime.ARTICLE_POOL_K]
        for version_id in pool:
            passage_rows.add(int(by_id[version_id]["row"]))
            dieu_ids.add(str(by_id[version_id]["dieu_id"]))
    model, head, tokenizer = runtime.r11.load_colbert_model(corpus, device)
    bundle = read_json(BUNDLE_MANIFEST)
    snapshot = Path(model.name_or_path).resolve()
    if bundle["model"]["revision"] not in snapshot.parts:
        raise RuntimeError("loaded BGE-M3 snapshot is not the frozen revision")
    head_path = snapshot / "colbert_linear.pt"
    if sha256_file(head_path) != bundle["model"]["colbert_head_sha256"]:
        raise RuntimeError("loaded ColBERT head drifted")
    body_keys = [f"q:{row['query_key']}" for row in queries] + [
        f"p:{row}" for row in sorted(passage_rows)
    ]
    body_texts = [row["text"] for row in queries] + [
        corpus.raw_text.get(corpus.metadata[row]["owner_id"], "") for row in sorted(passage_rows)
    ]
    body_dir = work / "body"
    body_index = encode_cache(
        runtime=runtime,
        keys=body_keys,
        texts=body_texts,
        model=model,
        head=head,
        tokenizer=tokenizer,
        device=device,
        matrix_path=body_dir / "colbert_vectors.f16.npy",
        index_path=body_dir / "colbert_index.json",
        schema_version="blind-body-1.0",
    )
    titles = runtime.load_titles()
    sorted_dieu = sorted(dieu_ids)
    title_dir = work / "title"
    title_index = encode_cache(
        runtime=runtime,
        keys=sorted_dieu,
        texts=[titles.get(dieu, "") for dieu in sorted_dieu],
        model=model,
        head=head,
        tokenizer=tokenizer,
        device=device,
        matrix_path=title_dir / "title_colbert_vectors.f16.npy",
        index_path=title_dir / "title_colbert_index.json",
        schema_version="blind-title-1.0",
    )
    del model
    payload: dict[str, Any] = {
        "schema_version": "1.0",
        "status": "PRIVATE_CACHE_READY",
        "query_package_id": sealed["query_package_id"],
        "bundle_id": read_json(BUNDLE_MANIFEST)["bundle_id"],
        "query_count": len(queries),
        "passage_rows": len(passage_rows),
        "dieu_titles": len(dieu_ids),
        "body_matrix_sha256": body_index["matrix_sha256"],
        "body_index_sha256": sha256_file(body_dir / "colbert_index.json"),
        "title_matrix_sha256": title_index["matrix_sha256"],
        "title_index_sha256": sha256_file(title_dir / "title_colbert_index.json"),
        "query_vector_cache_sha256": sha256_file(work / "dense/query_vector_cache.jsonl"),
    }
    payload["cache_id"] = object_hash(payload)
    write_json(cache_manifest_path, payload)
    return payload


def verify_cache(private: Path) -> dict[str, Any]:
    sealed = verify_query_seal(private)
    work = private / ".blind_eval_work"
    manifest_path = work / "cache_manifest.json"
    if not manifest_path.is_file():
        raise FileNotFoundError("private retrieval cache is not prepared")
    manifest = read_json(manifest_path)
    claimed = manifest.pop("cache_id")
    actual = object_hash(manifest)
    manifest["cache_id"] = claimed
    if claimed != actual or manifest["query_package_id"] != sealed["query_package_id"]:
        raise RuntimeError("private cache manifest mismatch")
    checks = {
        "body_matrix_sha256": work / "body/colbert_vectors.f16.npy",
        "body_index_sha256": work / "body/colbert_index.json",
        "title_matrix_sha256": work / "title/title_colbert_vectors.f16.npy",
        "title_index_sha256": work / "title/title_colbert_index.json",
        "query_vector_cache_sha256": work / "dense/query_vector_cache.jsonl",
    }
    for field, path in checks.items():
        if not path.is_file() or sha256_file(path) != manifest[field]:
            raise RuntimeError(f"private cache drift: {path.name}")
    return manifest


def synchronize(device: str) -> None:
    if device.startswith("cuda"):
        import torch

        torch.cuda.synchronize()


def timed(device: str, function: Callable[[], Any]) -> tuple[Any, float]:
    synchronize(device)
    started = time.perf_counter()
    result = function()
    synchronize(device)
    return result, time.perf_counter() - started


def hits_from_order(
    runtime: Any,
    order: Sequence[str],
    candidates: Sequence[Mapping[str, Any]],
    limit: int = 10,
) -> tuple[list[dict[str, Any]], str]:
    by_id = {row["version_id"]: row for row in candidates}
    final = runtime.r8.unique_dieu(order, by_id)
    hits = [
        {
            "rank": rank,
            "owner_id": by_id[key]["owner_id"],
            "dieu_id": by_id[key]["dieu_id"],
            "version_id": key,
            "source_doc_name": by_id[key]["source_doc_name"],
        }
        for rank, key in enumerate(final[:limit], 1)
    ]
    return hits, object_hash(final)


def build_private_ranker(
    private: Path, device: str
) -> tuple[
    list[dict[str, Any]],
    Callable[[Mapping[str, Any], str, int], tuple[list[dict[str, Any]], str, dict[str, Any]]],
    dict[str, Any],
    Any,
    Mapping[str, str],
]:
    cache = verify_cache(private)
    work = private / ".blind_eval_work"
    queries = read_jsonl(private / "queries.jsonl")
    runtime = load_round18(work)
    corpus = runtime.r1.load_corpus()
    vectors = runtime.r1.query_vectors(queries, corpus, device=device)
    authority = runtime.r9.authority_index()
    version_meta = {row["version_id"]: row for row in corpus.metadata}
    titles = runtime.load_titles()
    body_cache = runtime.r15.GpuCache(device, base=work / "body")
    title_cache = runtime.TitleCache(device, base=work / "title")

    def rank(
        query: Mapping[str, Any], mechanism: str, limit: int = 10
    ) -> tuple[list[dict[str, Any]], str, dict[str, Any]]:
        candidates = runtime.r1.score_candidates(query, vectors[query["query_key"]], corpus)
        by_id = {row["version_id"]: row for row in candidates}
        query_vec = body_cache.get(f"q:{query['query_key']}")
        if mechanism == BM25:
            order = runtime.r1.lexical_order(list(by_id), by_id)
            detail: dict[str, Any] = {}
        elif mechanism == DENSE:
            order = runtime.r1.dense_order(candidates)
            detail = {}
        elif mechanism == GLOBAL:
            order, _ = runtime.r1.mechanism_order("global_rrf", candidates)
            detail = {}
        elif mechanism == HIERARCHY:
            orders, detail = runtime.r10.orders(query, candidates, version_meta, authority)
            order = orders["identity_status_hierarchy_dense_tail"]
        elif mechanism == PARENT:
            order, detail = runtime.r16.order_for(
                query,
                candidates,
                body_cache,
                authority,
                version_meta,
                runtime.r16.single_transfer_scores,
                query_vec,
            )
        else:
            orders, detail = runtime.make_orders(
                query,
                candidates,
                body_cache,
                title_cache,
                titles,
                authority,
                version_meta,
                query_vec,
            )
            order = orders[CANDIDATE]
        hits, full_hash = hits_from_order(runtime, order, candidates, limit=limit)
        return (
            hits,
            full_hash,
            {
                "selection_reason": detail.get("selection_reason"),
                "triple_consensus": detail.get("triple_consensus"),
                "top5_set_invariant": detail.get("top5_set_invariant"),
                "candidate_membership_invariant": detail.get("candidate_membership_invariant"),
                "unique_dieu_invariant": detail.get("unique_dieu_invariant"),
                "candidate_count": len(by_id),
            },
        )

    return queries, rank, cache, corpus, titles


def prepare_assessment_pool(private: Path, device: str) -> dict[str, Any]:
    query_seal = verify_query_seal(private)
    pool_path, manifest_path = assessment_pool_paths(private)
    if (private / "qrels.jsonl").exists():
        raise RuntimeError("qrels must be authored only after the assessment pool is frozen")
    if pool_path.exists() or manifest_path.exists():
        raise RuntimeError("assessment pool already exists; regeneration is forbidden")
    queries, rank, cache, corpus, titles = build_private_ranker(private, device)
    pool_rows: list[dict[str, Any]] = []
    per_query_counts: list[int] = []
    for query in queries:
        pooled: dict[tuple[str, str], dict[str, Any]] = {}
        for mechanism in ASSESSMENT_SYSTEMS:
            hits, _, _ = rank(query, mechanism, 20)
            for hit in hits:
                pair = (str(hit["owner_id"]), str(hit["version_id"]))
                pooled[pair] = dict(hit)
        randomized = list(pooled.values())
        random.Random(int(query["query_key"][:16], 16) ^ STAT_SEED).shuffle(randomized)
        for hit in randomized:
            owner_id = str(hit["owner_id"])
            version_id = str(hit["version_id"])
            pool_rows.append(
                {
                    "pool_item_id": object_hash(
                        {
                            "query_package_id": query_seal["query_package_id"],
                            "query_key": query["query_key"],
                            "owner_id": owner_id,
                            "version_id": version_id,
                        }
                    ),
                    "query_key": query["query_key"],
                    "owner_id": owner_id,
                    "dieu_id": str(hit["dieu_id"]),
                    "version_id": version_id,
                    "source_doc_name": str(hit["source_doc_name"]),
                    "dieu_title": str(titles.get(str(hit["dieu_id"]), "")),
                    "provision_text": str(corpus.raw_text.get(owner_id, "")),
                }
            )
        per_query_counts.append(len(randomized))
    write_jsonl(pool_path, pool_rows)
    payload: dict[str, Any] = {
        "schema_version": "1.0",
        "status": "ASSESSMENT_POOL_FROZEN_BEFORE_QRELS",
        "bundle_id": read_json(BUNDLE_MANIFEST)["bundle_id"],
        "query_package_id": query_seal["query_package_id"],
        "cache_id": cache["cache_id"],
        "pool_depth_per_system": 20,
        "systems": list(ASSESSMENT_SYSTEMS),
        "rank_score_identity_exposed_to_assessors": False,
        "queries": len(queries),
        "pooled_items": len(pool_rows),
        "minimum_items_per_query": min(per_query_counts),
        "maximum_items_per_query": max(per_query_counts),
        "files": {
            pool_path.name: {
                "sha256": sha256_file(pool_path),
                "size": pool_path.stat().st_size,
            }
        },
    }
    payload["assessment_pool_id"] = object_hash(payload)
    write_json(manifest_path, payload)
    return payload


def run_private_evaluation(private: Path, device: str) -> dict[str, Any]:
    sealed = verify_private_seal(private)
    work = private / ".blind_eval_work"
    if (work / "run_manifest.json").exists():
        raise RuntimeError("blind rankings already exist; rerun is forbidden")
    queries, rank, cache, _, _ = build_private_ranker(private, device)

    for query in queries[: min(10, len(queries))]:
        for mechanism in SYSTEMS:
            rank(query, mechanism)
    repeat_hashes: list[str] = []
    latency_by_system: dict[str, list[float]] = defaultdict(list)
    for repeat in range(1, 4):
        rows: list[dict[str, Any]] = []
        query_order = list(queries)
        random.Random(1900 + repeat).shuffle(query_order)
        for query_index, query in enumerate(query_order):
            mechanism_order = list(SYSTEMS)
            shift = query_index % len(mechanism_order)
            mechanism_order = mechanism_order[shift:] + mechanism_order[:shift]
            for mechanism in mechanism_order:
                (hits, full_hash, detail), elapsed = timed(
                    device, lambda q=query, m=mechanism: rank(q, m)
                )
                latency_by_system[mechanism].append(elapsed)
                rows.append(
                    {
                        "query_key": query["query_key"],
                        "domain": query["domain"],
                        "stream": query["stream"],
                        "diagnostic_cell": query.get("diagnostic_cell"),
                        "mechanism": mechanism,
                        "full_order_hash": full_hash,
                        "top10": hits,
                        "decision_trace": detail,
                    }
                )
        rows.sort(key=lambda row: (row["query_key"], SYSTEMS.index(row["mechanism"])))
        rank_hash = object_hash(rows)
        repeat_hashes.append(rank_hash)
        write_jsonl(work / f"run_{repeat:02d}.jsonl", rows)
    latency = {
        mechanism: {
            "count": len(values),
            "p50_seconds": percentile(values, 50),
            "p95_seconds": percentile(values, 95),
            "max_seconds": max(values),
        }
        for mechanism, values in latency_by_system.items()
    }
    payload: dict[str, Any] = {
        "schema_version": "1.0",
        "status": "RANKINGS_FROZEN_READY_FOR_SINGLE_SCORE",
        "bundle_id": read_json(BUNDLE_MANIFEST)["bundle_id"],
        "private_package_id": sealed["private_package_id"],
        "cache_id": cache["cache_id"],
        "repeat_hashes": repeat_hashes,
        "deterministic": len(set(repeat_hashes)) == 1,
        "latency": latency,
    }
    payload["run_id"] = object_hash(payload)
    write_json(work / "run_manifest.json", payload)
    if not payload["deterministic"]:
        raise RuntimeError("three ranking hashes differ; final scoring is blocked")
    return payload


def verify_private_run(private: Path) -> dict[str, Any]:
    sealed = verify_private_seal(private)
    cache = verify_cache(private)
    work = private / ".blind_eval_work"
    manifest_path = work / "run_manifest.json"
    if not manifest_path.is_file():
        raise FileNotFoundError("private rankings have not been run")
    manifest = read_json(manifest_path)
    claimed = manifest.pop("run_id")
    actual = object_hash(manifest)
    manifest["run_id"] = claimed
    if claimed != actual:
        raise RuntimeError("run manifest self-hash mismatch")
    bundle = verify_bundle()
    if manifest["bundle_id"] != bundle["bundle_id"]:
        raise RuntimeError("run pins a different evaluator bundle")
    if manifest["private_package_id"] != sealed["private_package_id"]:
        raise RuntimeError("run pins a different private package")
    if manifest["cache_id"] != cache["cache_id"]:
        raise RuntimeError("run pins a different private cache")
    repeat_hashes = manifest.get("repeat_hashes")
    if not isinstance(repeat_hashes, list) or len(repeat_hashes) != 3:
        raise RuntimeError("run must contain exactly three ranking hashes")
    for repeat, expected in enumerate(repeat_hashes, 1):
        run_path = work / f"run_{repeat:02d}.jsonl"
        if not run_path.is_file() or object_hash(read_jsonl(run_path)) != expected:
            raise RuntimeError(f"ranking output drift: {run_path.name}")
    if manifest.get("deterministic") is not True or len(set(repeat_hashes)) != 1:
        raise RuntimeError("three ranking repetitions are not deterministic")
    return manifest


def percentile(values: Sequence[float], value: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(float(item) for item in values)
    position = (len(ordered) - 1) * value / 100.0
    lower = math.floor(position)
    upper = math.ceil(position)
    if lower == upper:
        return ordered[lower]
    return ordered[lower] * (upper - position) + ordered[upper] * (position - lower)


def dcg(grades: Sequence[int]) -> float:
    return sum((2**grade - 1) / math.log2(rank + 1) for rank, grade in enumerate(grades, 1))


def exact_mcnemar(losses: int, wins: int) -> float:
    discordant = losses + wins
    if discordant == 0:
        return 1.0
    tail = min(losses, wins)
    probability = sum(math.comb(discordant, index) for index in range(tail + 1)) / (2**discordant)
    return min(1.0, 2.0 * probability)


def paired_randomization(deltas: Sequence[float], trials: int = RANDOMIZATION_TRIALS) -> float:
    if not deltas or all(abs(value) < 1e-15 for value in deltas):
        return 1.0
    observed = abs(statistics.fmean(deltas))
    rng = random.Random(STAT_SEED)
    exceed = 0
    for _ in range(trials):
        value = statistics.fmean(delta if rng.getrandbits(1) else -delta for delta in deltas)
        if abs(value) >= observed - 1e-15:
            exceed += 1
    return (exceed + 1) / (trials + 1)


def paired_bootstrap_ci(deltas: Sequence[float]) -> tuple[float, float]:
    if not deltas:
        return (0.0, 0.0)
    rng = random.Random(STAT_SEED + 1)
    means = [statistics.fmean(rng.choice(deltas) for _ in deltas) for _ in range(BOOTSTRAP_TRIALS)]
    return percentile(means, 2.5), percentile(means, 97.5)


def score_one(
    query: Mapping[str, Any],
    hits: Sequence[Mapping[str, Any]],
    qrels: Mapping[tuple[str, str], Mapping[str, Any]],
) -> dict[str, Any]:
    grade3 = {pair for pair, value in qrels.items() if value["grade"] == 3}
    relevant = {pair for pair, value in qrels.items() if value["grade"] >= 2}
    grade3_owners = {owner for owner, _ in grade3}
    grade3_versions = {version for _, version in grade3}
    grade3_dieu = {str(value["dieu_id"]) for value in qrels.values() if value["grade"] == 3}
    top = hits[0] if hits else None
    top_pair = (str(top["owner_id"]), str(top["version_id"])) if top else None
    retrieved_pairs = [(str(row["owner_id"]), str(row["version_id"])) for row in hits[:5]]
    grades = [int(qrels.get(pair, {"grade": 0})["grade"]) for pair in retrieved_pairs]
    ideal = sorted((int(value["grade"]) for value in qrels.values()), reverse=True)[:5]
    ideal_dcg = dcg(ideal)
    first_grade3 = next(
        (rank for rank, pair in enumerate(retrieved_pairs, 1) if pair in grade3), None
    )
    return {
        "query_key": query["query_key"],
        "domain": query["domain"],
        "stream": query["stream"],
        "diagnostic_cell": query.get("diagnostic_cell"),
        "exact_top1": top_pair in grade3 if top_pair else False,
        "owner_top1": bool(top and str(top["owner_id"]) in grade3_owners),
        "version_top1": bool(top and str(top["version_id"]) in grade3_versions),
        "dieu_top1": bool(top and str(top["dieu_id"]) in grade3_dieu),
        "recall_at_5": len(set(retrieved_pairs).intersection(relevant)) / len(relevant)
        if relevant
        else 0.0,
        "ndcg_at_5": dcg(grades) / ideal_dcg if ideal_dcg else 0.0,
        "mrr": 1.0 / first_grade3 if first_grade3 else 0.0,
        "dated_version_failure": bool(
            query.get("as_of_date")
            and top
            and str(top["dieu_id"]) in grade3_dieu
            and top_pair not in grade3
        ),
        "top5_dieu": [str(row["dieu_id"]) for row in hits[:5]],
        "unjudged_top5": [
            str(row["version_id"])
            for row, pair in zip(hits[:5], retrieved_pairs, strict=True)
            if pair not in qrels
        ],
    }


def summarize(rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    return {
        "queries": len(rows),
        "exact_top1": sum(bool(row["exact_top1"]) for row in rows),
        "owner_top1": sum(bool(row["owner_top1"]) for row in rows),
        "version_top1": sum(bool(row["version_top1"]) for row in rows),
        "dieu_top1": sum(bool(row["dieu_top1"]) for row in rows),
        "mean_recall_at_5": statistics.fmean(float(row["recall_at_5"]) for row in rows),
        "mean_ndcg_at_5": statistics.fmean(float(row["ndcg_at_5"]) for row in rows),
        "mean_mrr": statistics.fmean(float(row["mrr"]) for row in rows),
        "dated_version_failures": sum(bool(row["dated_version_failure"]) for row in rows),
    }


def decision_from_rows(
    *,
    queries: Sequence[Mapping[str, Any]],
    qrel_rows: Sequence[Mapping[str, Any]],
    run_rows: Sequence[Mapping[str, Any]],
    run_manifest: Mapping[str, Any],
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    query_by_key = {row["query_key"]: row for row in queries}
    qrels: dict[str, dict[tuple[str, str], dict[str, Any]]] = defaultdict(dict)
    for row in qrel_rows:
        qrels[row["query_key"]][(str(row["owner_id"]), str(row["version_id"]))] = {
            "grade": int(row["relevance_grade"]),
            "dieu_id": str(row.get("dieu_id") or ""),
        }
    scored: dict[str, dict[str, dict[str, Any]]] = {name: {} for name in SYSTEMS}
    trace: list[dict[str, Any]] = []
    for row in run_rows:
        score = score_one(query_by_key[row["query_key"]], row["top10"], qrels[row["query_key"]])
        score["mechanism"] = row["mechanism"]
        scored[row["mechanism"]][row["query_key"]] = score
        trace.append(score)
    if any(set(values) != set(query_by_key) for values in scored.values()):
        raise RuntimeError("run output does not contain every system/query pair")
    unjudged = [row for row in trace if row["unjudged_top5"]]
    if unjudged:
        raise RuntimeError(
            "top-five contains unjudged results; assessor review required before scoring"
        )
    metrics = {name: summarize(list(rows.values())) for name, rows in scored.items()}
    losses: list[str] = []
    wins: list[str] = []
    natural_wins: list[str] = []
    top5_failures: list[str] = []
    new_dated_failures: list[str] = []
    mrr_deltas: list[float] = []
    ndcg_deltas: list[float] = []
    for key, query in query_by_key.items():
        parent = scored[PARENT][key]
        candidate = scored[CANDIDATE][key]
        if parent["exact_top1"] and not candidate["exact_top1"]:
            losses.append(key)
        if candidate["exact_top1"] and not parent["exact_top1"]:
            wins.append(key)
            if query["stream"] == "naturalistic_core":
                natural_wins.append(key)
        if set(parent["top5_dieu"]) != set(candidate["top5_dieu"]):
            top5_failures.append(key)
        if candidate["dated_version_failure"] and not parent["dated_version_failure"]:
            new_dated_failures.append(key)
        mrr_deltas.append(float(candidate["mrr"]) - float(parent["mrr"]))
        ndcg_deltas.append(float(candidate["ndcg_at_5"]) - float(parent["ndcg_at_5"]))
    mcnemar_p = exact_mcnemar(len(losses), len(wins))
    mrr_p = paired_randomization(mrr_deltas)
    ndcg_p = paired_randomization(ndcg_deltas)
    mrr_ci = paired_bootstrap_ci(mrr_deltas)
    candidate_latency = run_manifest["latency"][CANDIDATE]["p95_seconds"]
    global_latency = run_manifest["latency"][GLOBAL]["p95_seconds"]
    latency_ratio = candidate_latency / global_latency if global_latency else math.inf
    gates = {
        "zero_exact_regressions": not losses,
        "zero_new_dated_failures": not new_dated_failures,
        "top5_dieu_set_invariant": not top5_failures,
        "at_least_six_exact_wins": len(wins) >= 6,
        "at_least_one_naturalistic_win": bool(natural_wins),
        "mcnemar_p_le_0_05": mcnemar_p <= 0.05,
        "positive_mrr_with_p_le_0_05": statistics.fmean(mrr_deltas) > 0 and mrr_p <= 0.05,
        "recall_at_5_not_lower": metrics[CANDIDATE]["mean_recall_at_5"]
        >= metrics[PARENT]["mean_recall_at_5"] - 1e-15,
        "deterministic_three_runs": bool(run_manifest["deterministic"]),
        "phase6_latency": candidate_latency <= PHASE6_P95_MAX_SECONDS,
        "relative_latency": latency_ratio <= RELATIVE_P95_MAX,
    }
    safety_names = (
        "zero_exact_regressions",
        "zero_new_dated_failures",
        "top5_dieu_set_invariant",
        "deterministic_three_runs",
        "phase6_latency",
        "relative_latency",
    )
    benefit_names = tuple(name for name in gates if name not in safety_names)
    if not all(gates[name] for name in safety_names):
        status = "BLIND_FAIL_NEW_MECHANISM_CLASS_REQUIRED"
    elif not all(gates[name] for name in benefit_names):
        status = "INCONCLUSIVE_NO_DEMONSTRATED_BENEFIT"
    else:
        status = "BLIND_PASS_ELIGIBLE_FOR_USER_IMPLEMENTATION_REVIEW"
    decision = {
        "schema_version": "1.0",
        "status": status,
        "systems": {"parent": PARENT, "candidate": CANDIDATE, "latency_control": GLOBAL},
        "metrics": metrics,
        "paired": {
            "candidate_only_wins": len(wins),
            "parent_only_losses": len(losses),
            "naturalistic_wins": len(natural_wins),
            "mcnemar_two_sided_exact_p": mcnemar_p,
            "mean_mrr_delta": statistics.fmean(mrr_deltas),
            "mrr_randomization_two_sided_p": mrr_p,
            "mrr_bootstrap_95_ci": list(mrr_ci),
            "mean_ndcg_at_5_delta": statistics.fmean(ndcg_deltas),
            "ndcg_randomization_two_sided_p": ndcg_p,
        },
        "failures": {
            "exact_regression_query_keys": losses,
            "new_dated_failure_query_keys": new_dated_failures,
            "top5_invariant_query_keys": top5_failures,
        },
        "latency": {
            "candidate_p95_seconds": candidate_latency,
            "global_rrf_p95_seconds": global_latency,
            "ratio": latency_ratio,
        },
        "gates": gates,
        "stop_rule": (
            "The private holdout is exposed after this decision. Never score a "
            "modified mechanism on it."
        ),
    }
    decision["decision_id"] = object_hash(decision)
    return decision, sorted(
        trace, key=lambda row: (row["query_key"], SYSTEMS.index(row["mechanism"]))
    )


def score_private_evaluation(private: Path) -> dict[str, Any]:
    work = private / ".blind_eval_work"
    final_path = work / "final_decision.json"
    score_marker_path = work / "score_started.json"
    if final_path.exists() or score_marker_path.exists():
        raise RuntimeError("final scoring was already started; holdout cannot be rescored")
    run_manifest = verify_private_run(private)
    sealed = verify_private_seal(private)
    score_marker: dict[str, Any] = {
        "schema_version": "1.0",
        "status": "FINAL_SCORE_STARTED_IRREVERSIBLE",
        "private_package_id": sealed["private_package_id"],
        "run_id": run_manifest["run_id"],
    }
    score_marker["score_action_id"] = object_hash(score_marker)
    write_json(score_marker_path, score_marker)
    queries = read_jsonl(private / "queries.jsonl")
    qrels = read_jsonl(private / "qrels.jsonl")
    run_rows = read_jsonl(work / "run_01.jsonl")
    decision, trace = decision_from_rows(
        queries=queries, qrel_rows=qrels, run_rows=run_rows, run_manifest=run_manifest
    )
    decision.pop("decision_id")
    decision["lineage"] = {
        "private_package_id": sealed["private_package_id"],
        "run_id": run_manifest["run_id"],
        "score_action_id": score_marker["score_action_id"],
    }
    decision["decision_id"] = object_hash(decision)
    write_jsonl(work / "scored_trace.jsonl", trace)
    write_json(final_path, decision)
    return decision


def synthetic_selftest() -> dict[str, Any]:
    queries = [
        {
            "query_key": hashlib.sha256(f"synthetic-{index}".encode()).hexdigest(),
            "domain": DOMAINS[index % 3],
            "stream": "naturalistic_core" if index == 0 else "diagnostic_challenge",
            "diagnostic_cell": None
            if index == 0
            else "cross_document_repeated_phrase_title_governs",
            "as_of_date": None,
        }
        for index in range(8)
    ]
    qrels: list[dict[str, Any]] = []
    runs: list[dict[str, Any]] = []
    for index, query in enumerate(queries):
        expected = f"v{index}"
        wrong = f"w{index}"
        qrels.extend(
            [
                {
                    "query_key": query["query_key"],
                    "owner_id": f"o{index}",
                    "dieu_id": f"d{index}",
                    "version_id": expected,
                    "relevance_grade": 3,
                },
                {
                    "query_key": query["query_key"],
                    "owner_id": f"x{index}",
                    "dieu_id": f"z{index}",
                    "version_id": wrong,
                    "relevance_grade": 0,
                },
            ]
        )
        correct_hit = {
            "rank": 1,
            "owner_id": f"o{index}",
            "dieu_id": f"d{index}",
            "version_id": expected,
            "source_doc_name": f"s{index}",
        }
        wrong_hit = {
            "rank": 1,
            "owner_id": f"x{index}",
            "dieu_id": f"z{index}",
            "version_id": wrong,
            "source_doc_name": f"t{index}",
        }
        for system in SYSTEMS:
            if system == PARENT and index < 6:
                hits = [wrong_hit, correct_hit]
            elif system == CANDIDATE and index < 6:
                hits = [correct_hit, wrong_hit]
            else:
                hits = [correct_hit, wrong_hit]
            runs.append({"query_key": query["query_key"], "mechanism": system, "top10": hits})
    run_manifest = {
        "deterministic": True,
        "latency": {
            GLOBAL: {"p95_seconds": 0.10},
            PARENT: {"p95_seconds": 0.10},
            CANDIDATE: {"p95_seconds": 0.105},
        },
    }
    decision, _ = decision_from_rows(
        queries=queries, qrel_rows=qrels, run_rows=runs, run_manifest=run_manifest
    )
    if decision["status"] != "BLIND_PASS_ELIGIBLE_FOR_USER_IMPLEMENTATION_REVIEW":
        raise RuntimeError(f"positive synthetic selftest failed: {decision['status']}")
    for row in runs:
        if row["mechanism"] == CANDIDATE and row["query_key"] == queries[-1]["query_key"]:
            row["top10"] = [
                {
                    "rank": 1,
                    "owner_id": "bad",
                    "dieu_id": "bad",
                    "version_id": "bad",
                    "source_doc_name": "bad",
                },
                row["top10"][0],
            ]
            qrels.append(
                {
                    "query_key": row["query_key"],
                    "owner_id": "bad",
                    "dieu_id": "bad",
                    "version_id": "bad",
                    "relevance_grade": 0,
                }
            )
            break
    failed, _ = decision_from_rows(
        queries=queries, qrel_rows=qrels, run_rows=runs, run_manifest=run_manifest
    )
    if failed["status"] != "BLIND_FAIL_NEW_MECHANISM_CLASS_REQUIRED":
        raise RuntimeError("safety-regression synthetic selftest did not fail")
    return {
        "status": "PASS",
        "positive_decision": decision["status"],
        "negative_decision": failed["status"],
        "mcnemar_six_wins_zero_losses": exact_mcnemar(0, 6),
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--action",
        required=True,
        choices=(
            "freeze-bundle",
            "verify-bundle",
            "selftest",
            "validate-queries",
            "seal-queries",
            "prepare-private-cache",
            "prepare-assessment-pool",
            "validate-private",
            "seal-private",
            "run-private",
            "score-private",
        ),
    )
    parser.add_argument("--private-dir")
    parser.add_argument("--device", default="cuda")
    parser.add_argument("--confirm-refreeze", action="store_true")
    args = parser.parse_args()
    if args.action == "freeze-bundle":
        result = freeze_bundle(confirm_refreeze=args.confirm_refreeze)
    elif args.action == "verify-bundle":
        result = verify_bundle()
    elif args.action == "selftest":
        result = synthetic_selftest()
    else:
        private = external_private_dir(args.private_dir)
        if args.action == "validate-queries":
            result = validate_query_package(private)
        elif args.action == "seal-queries":
            result = seal_query_package(private)
        elif args.action == "prepare-private-cache":
            result = prepare_private_cache(private, args.device)
        elif args.action == "prepare-assessment-pool":
            result = prepare_assessment_pool(private, args.device)
        elif args.action == "validate-private":
            result = validate_private_package(private)
        elif args.action == "seal-private":
            result = seal_private_package(private)
        elif args.action == "run-private":
            result = run_private_evaluation(private, args.device)
        else:
            result = score_private_evaluation(private)
    print(json.dumps(result, ensure_ascii=False, sort_keys=True, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
