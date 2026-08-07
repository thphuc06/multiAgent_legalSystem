"""Deterministic filter-first exact retrieval over promoted Phase 5 vectors."""

from __future__ import annotations

import functools
import json
import os
import time
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

import numpy as np

from legal_poc.errors import Neo4jPhaseError
from legal_poc.io_utils import canonical_json_hash, sha256_file
from legal_poc.lexical import LEXICAL_RRF_WEIGHT, bm25_rank, reciprocal_rank_fusion
from legal_poc.models import DomainTaxonomy, EmbeddingConfig, Neo4jConfig
from legal_poc.paths import (
    HIERARCHY_DIR,
    PROJECT_ROOT,
    RETRIEVAL_DIR,
    ensure_output_directories,
)


@dataclass(frozen=True)
class RetrievalRequest:
    embedding: Sequence[float]
    query_text: str
    domain: str
    as_of_date: date | None
    top_k: int


@dataclass(frozen=True)
class RetrievalHit:
    dieu_id: str
    owner_id: str
    version_id: str
    source_doc_name: str
    score: float


@dataclass(frozen=True)
class LocalExactArtifacts:
    matrix_path: Path
    row_index_path: Path
    metadata_path: Path
    manifest_path: Path
    manifest: dict[str, Any]


def resolve_local_artifact_path(relative_path: str) -> Path:
    candidate = (PROJECT_ROOT / relative_path).resolve()
    try:
        candidate.relative_to(PROJECT_ROOT.resolve())
    except ValueError as error:
        raise Neo4jPhaseError(
            f"Local retrieval artifact escapes the project root: {relative_path}"
        ) from error
    return candidate


def local_artifact_paths(config: Neo4jConfig) -> LocalExactArtifacts:
    exact = config.retrieval.local_exact
    return LocalExactArtifacts(
        matrix_path=resolve_local_artifact_path(exact.matrix_path),
        row_index_path=resolve_local_artifact_path(exact.row_index_path),
        metadata_path=resolve_local_artifact_path(exact.metadata_path),
        manifest_path=resolve_local_artifact_path(exact.manifest_path),
        manifest={},
    )


def build_local_exact_artifacts(
    config: Neo4jConfig,
    embedding_config: EmbeddingConfig,
    taxonomy: DomainTaxonomy,
) -> dict[str, Any]:
    """Build byte-deterministic matrix/index/metadata files from locked Phase 5 inputs."""

    ensure_output_directories()
    paths = local_artifact_paths(config)
    source_hashes = _validate_source_artifacts(config)
    roles = config.property_roles
    node_path = _source_path(config, "nodes_embedded")
    edge_path = _source_path(config, "temporal_edges")
    tag_path = _source_path(config, "domain_tags")

    nodes = _unique_rows(read_jsonl(node_path), roles.node_id, "node")
    tags = _load_tags(tag_path, taxonomy)
    version_type = config.graph.version_node_type
    version_rows = {
        node_id: row
        for node_id, row in nodes.items()
        if row.get(roles.node_type) == version_type
    }
    if set(version_rows) != set(tags):
        raise Neo4jPhaseError(
            "Local exact metadata requires one domain-tag row per version"
        )

    owner_by_version: dict[str, str] = {}
    parent_by_child: dict[str, str] = {}
    for edge in read_jsonl(edge_path):
        relation_type = edge.get(roles.relationship_type)
        from_id = edge.get(roles.relationship_from_id)
        to_id = edge.get(roles.relationship_to_id)
        if not isinstance(from_id, str) or not isinstance(to_id, str):
            raise Neo4jPhaseError("Local exact source edge has invalid endpoints")
        if relation_type == config.graph.version_relation:
            if to_id in owner_by_version:
                raise Neo4jPhaseError(f"Version has multiple owners: {to_id}")
            owner_by_version[to_id] = from_id
        elif relation_type == config.graph.hierarchy_relation:
            if from_id in parent_by_child:
                raise Neo4jPhaseError(f"Hierarchy node has multiple parents: {from_id}")
            parent_by_child[from_id] = to_id
    if set(owner_by_version) != set(version_rows):
        raise Neo4jPhaseError("Version ownership is not one-to-one")

    ordered_ids = sorted(version_rows)
    dimension = embedding_config.model.expected_dimension
    if len(ordered_ids) > config.retrieval.local_exact.maximum_rows:
        raise Neo4jPhaseError("RETRIEVAL_SCALE_LIMIT: vector rows exceed configured maximum")
    matrix = np.empty((len(ordered_ids), dimension), dtype=np.dtype("<f4"), order="C")
    row_index: list[dict[str, Any]] = []
    metadata: list[dict[str, Any]] = []
    for row_number, version_id in enumerate(ordered_ids):
        version = version_rows[version_id]
        vector = validate_request_vector(
            version.get(config.vector_index.property),
            dimension=dimension,
            norm_min=embedding_config.thresholds.norm_min,
            norm_max=embedding_config.thresholds.norm_max,
            context=version_id,
        )
        matrix[row_number] = np.asarray(vector, dtype=np.dtype("<f4"))
        owner_id = owner_by_version[version_id]
        dieu_id = _resolve_article(
            owner_id,
            nodes,
            parent_by_child,
            node_type_property=roles.node_type,
            article_type=config.graph.article_node_type,
        )
        source_document = version.get(roles.source_document)
        temporal_status = version.get(roles.temporal_status)
        if not isinstance(source_document, str) or not isinstance(temporal_status, str):
            raise Neo4jPhaseError(f"Version metadata is incomplete: {version_id}")
        row_index.append({"row": row_number, "version_id": version_id})
        metadata.append(
            {
                "row": row_number,
                "version_id": version_id,
                "owner_id": owner_id,
                "dieu_id": dieu_id,
                "source_doc_name": source_document,
                "domain_labels": tags[version_id],
                "temporal_status": temporal_status,
                "hieu_luc_tu": _optional_iso_date(
                    version.get(roles.effective_from),
                    f"{version_id}.{roles.effective_from}",
                ),
                "hieu_luc_den": _optional_iso_date(
                    version.get(roles.effective_to),
                    f"{version_id}.{roles.effective_to}",
                ),
            }
        )
    if matrix.nbytes > config.retrieval.local_exact.maximum_matrix_bytes:
        raise Neo4jPhaseError("RETRIEVAL_SCALE_LIMIT: vector matrix exceeds configured bytes")
    if not matrix.flags.c_contiguous or matrix.dtype.str != config.retrieval.local_exact.dtype:
        raise Neo4jPhaseError("Local exact matrix dtype/order contract failed")

    RETRIEVAL_DIR.mkdir(parents=True, exist_ok=True)
    _write_npy(paths.matrix_path, matrix)
    _write_strict_jsonl(paths.row_index_path, row_index)
    _write_strict_jsonl(paths.metadata_path, metadata)
    output_hashes = {
        "matrix": sha256_file(paths.matrix_path),
        "row_index": sha256_file(paths.row_index_path),
        "metadata": sha256_file(paths.metadata_path),
    }
    manifest = {
        "schema_version": "1.0",
        "rule_version": config.rule_version,
        "backend": config.retrieval.authoritative_backend,
        "phase3_hash": config.input_contract.phase3_hash,
        "phase5_runtime": _phase5_runtime(config),
        "config_hash": canonical_json_hash(config.model_dump(mode="json")),
        "source_sha256": source_hashes,
        "matrix": {
            "shape": [len(ordered_ids), dimension],
            "dtype": config.retrieval.local_exact.dtype,
            "memory_order": config.retrieval.local_exact.memory_order,
            "nbytes": matrix.nbytes,
        },
        "output_sha256": output_hashes,
    }
    manifest["manifest_hash"] = canonical_json_hash(manifest)
    _write_strict_json(paths.manifest_path, manifest)
    validation = validate_local_exact_artifacts(config, embedding_config, taxonomy)
    return {
        "schema_version": "1.0",
        "status": "PASS",
        "backend": config.retrieval.authoritative_backend,
        "manifest_hash": manifest["manifest_hash"],
        "output_sha256": output_hashes,
        "rows": len(ordered_ids),
        "dimension": dimension,
        "matrix_bytes": matrix.nbytes,
        "validation": validation,
    }


def validate_local_exact_artifacts(
    config: Neo4jConfig,
    embedding_config: EmbeddingConfig,
    taxonomy: DomainTaxonomy,
) -> dict[str, Any]:
    paths = local_artifact_paths(config)
    for path in (
        paths.matrix_path,
        paths.row_index_path,
        paths.metadata_path,
        paths.manifest_path,
    ):
        if not path.is_file():
            raise Neo4jPhaseError(f"Required local retrieval artifact is missing: {path}")
    manifest = _read_object(paths.manifest_path)
    recorded_hash = manifest.pop("manifest_hash", None)
    actual_manifest_hash = canonical_json_hash(manifest)
    manifest["manifest_hash"] = recorded_hash
    if recorded_hash != actual_manifest_hash:
        raise Neo4jPhaseError("Local retrieval manifest hash is stale")
    if manifest.get("backend") != config.retrieval.authoritative_backend:
        raise Neo4jPhaseError("Local retrieval manifest backend drifted")
    if manifest.get("phase3_hash") != config.input_contract.phase3_hash:
        raise Neo4jPhaseError("Local retrieval manifest uses another Phase 3 graph")
    if manifest.get("phase5_runtime") != _phase5_runtime(config):
        raise Neo4jPhaseError("Local retrieval manifest uses another Phase 5 runtime")
    expected_config_hash = canonical_json_hash(config.model_dump(mode="json"))
    if manifest.get("config_hash") != expected_config_hash:
        raise Neo4jPhaseError("Local retrieval manifest uses a stale Phase 6 config")
    if manifest.get("source_sha256") != _validate_source_artifacts(config):
        raise Neo4jPhaseError("Local retrieval source artifacts are stale")
    expected_output_hashes = {
        "matrix": sha256_file(paths.matrix_path),
        "row_index": sha256_file(paths.row_index_path),
        "metadata": sha256_file(paths.metadata_path),
    }
    if manifest.get("output_sha256") != expected_output_hashes:
        raise Neo4jPhaseError("Local retrieval output hash differs from its manifest")

    started = time.perf_counter()
    matrix = np.load(paths.matrix_path, mmap_mode="r", allow_pickle=False)
    load_seconds = time.perf_counter() - started
    expected_shape = tuple(manifest.get("matrix", {}).get("shape", []))
    if matrix.shape != expected_shape:
        raise Neo4jPhaseError("Local retrieval matrix shape drifted")
    if matrix.ndim != 2 or matrix.shape[1] != embedding_config.model.expected_dimension:
        raise Neo4jPhaseError("Local retrieval matrix has an invalid dimension")
    if matrix.dtype.str != config.retrieval.local_exact.dtype:
        raise Neo4jPhaseError("Local retrieval matrix dtype drifted")
    if not matrix.flags.c_contiguous:
        raise Neo4jPhaseError("Local retrieval matrix is not C-contiguous")
    if matrix.shape[0] > config.retrieval.local_exact.maximum_rows:
        raise Neo4jPhaseError("RETRIEVAL_SCALE_LIMIT: vector rows exceed configured maximum")
    if matrix.nbytes > config.retrieval.local_exact.maximum_matrix_bytes:
        raise Neo4jPhaseError("RETRIEVAL_SCALE_LIMIT: vector matrix exceeds configured bytes")
    if load_seconds > config.retrieval.local_exact.maximum_load_seconds:
        raise Neo4jPhaseError("RETRIEVAL_SCALE_LIMIT: matrix load exceeds configured latency")
    if not np.isfinite(matrix).all():
        raise Neo4jPhaseError("Local retrieval matrix contains NaN or Infinity")
    norms = np.linalg.norm(matrix, axis=1)
    if (
        np.any(norms < embedding_config.thresholds.norm_min)
        or np.any(norms > embedding_config.thresholds.norm_max)
    ):
        raise Neo4jPhaseError("Local retrieval matrix contains a non-unit vector")

    row_index = read_jsonl(paths.row_index_path)
    metadata = read_jsonl(paths.metadata_path)
    if len(row_index) != matrix.shape[0] or len(metadata) != matrix.shape[0]:
        raise Neo4jPhaseError("Local retrieval index/metadata row count drifted")
    allowed_domains = set(taxonomy.label_ids)
    version_ids: list[str] = []
    for expected_row, (index_row, metadata_row) in enumerate(
        zip(row_index, metadata, strict=True)
    ):
        if index_row.get("row") != expected_row or metadata_row.get("row") != expected_row:
            raise Neo4jPhaseError("Local retrieval row order is not contiguous")
        version_id = index_row.get("version_id")
        if not isinstance(version_id, str) or metadata_row.get("version_id") != version_id:
            raise Neo4jPhaseError("Local retrieval ID index and metadata are not bijective")
        labels = metadata_row.get("domain_labels")
        if (
            not isinstance(labels, list)
            or not labels
            or any(not isinstance(label, str) or label not in allowed_domains for label in labels)
        ):
            raise Neo4jPhaseError(f"Invalid local retrieval domain metadata: {version_id}")
        version_ids.append(version_id)
    if version_ids != sorted(version_ids) or len(version_ids) != len(set(version_ids)):
        raise Neo4jPhaseError("Local retrieval stable ID order is invalid")
    return {
        "schema_version": "1.0",
        "status": "PASS",
        "manifest_hash": recorded_hash,
        "rows": matrix.shape[0],
        "dimension": matrix.shape[1],
        "dtype": matrix.dtype.str,
        "c_contiguous": bool(matrix.flags.c_contiguous),
        "matrix_bytes": matrix.nbytes,
        "load_seconds": load_seconds,
        "minimum_norm": float(norms.min(initial=1.0)),
        "maximum_norm": float(norms.max(initial=1.0)),
        "output_sha256": expected_output_hashes,
    }


class LocalExactRetriever:
    """Authoritative filter-first vectorized cosine retrieval, fused with a
    plain BM25 lexical score via Reciprocal Rank Fusion so exact numeric
    phrases stay competitive against dense-embedding vocabulary confusion."""

    def __init__(
        self,
        config: Neo4jConfig,
        embedding_config: EmbeddingConfig,
        taxonomy: DomainTaxonomy,
    ) -> None:
        validation = validate_local_exact_artifacts(config, embedding_config, taxonomy)
        paths = local_artifact_paths(config)
        self.config = config
        self.embedding_config = embedding_config
        self.allowed_domains = frozenset(taxonomy.label_ids)
        self.validation = validation
        self.matrix = np.load(paths.matrix_path, mmap_mode="r", allow_pickle=False)
        self.metadata = read_jsonl(paths.metadata_path)
        self.domain_rows: dict[str, np.ndarray] = {
            domain: np.asarray(
                [
                    row_number
                    for row_number, row in enumerate(self.metadata)
                    if domain in row["domain_labels"]
                ],
                dtype=np.int64,
            )
            for domain in sorted(self.allowed_domains)
        }
        self.raw_text_by_owner = load_owner_raw_text()

    def retrieve(self, request: RetrievalRequest) -> list[RetrievalHit]:
        if request.domain not in self.allowed_domains:
            raise Neo4jPhaseError(
                f"Retrieval domain is outside the taxonomy: {request.domain}"
            )
        if request.top_k != self.config.retrieval.top_k:
            raise Neo4jPhaseError(
                "Retrieval top_k differs from the locked Phase 6 contract"
            )
        vector = np.asarray(
            validate_request_vector(
                request.embedding,
                dimension=self.matrix.shape[1],
                norm_min=self.embedding_config.thresholds.norm_min,
                norm_max=self.embedding_config.thresholds.norm_max,
                context="retrieval request",
            ),
            dtype=np.float32,
        )
        candidate_rows = [
            int(row_number)
            for row_number in self.domain_rows[request.domain]
            if self._temporal_eligible(self.metadata[int(row_number)], request.as_of_date)
        ]
        if len(candidate_rows) > self.config.retrieval.local_exact.maximum_rows:
            raise Neo4jPhaseError(
                "RETRIEVAL_SCALE_LIMIT: eligible rows exceed configured maximum"
            )
        if not candidate_rows:
            return []
        row_numbers = np.asarray(candidate_rows, dtype=np.int64)
        scores = np.asarray(self.matrix[row_numbers] @ vector, dtype=np.float32)
        fused_scores = fuse_dense_and_lexical(
            request.query_text,
            candidate_rows,
            scores,
            metadata=self.metadata,
            raw_text_by_owner=self.raw_text_by_owner,
        )
        hits = [
            RetrievalHit(
                dieu_id=self.metadata[row_number]["dieu_id"],
                owner_id=self.metadata[row_number]["owner_id"],
                version_id=self.metadata[row_number]["version_id"],
                source_doc_name=self.metadata[row_number]["source_doc_name"],
                score=fused_scores[self.metadata[row_number]["version_id"]],
            )
            for row_number in candidate_rows
        ]
        best: dict[str, RetrievalHit] = {}
        for hit in sorted(hits, key=hit_sort_key):
            best.setdefault(hit.dieu_id, hit)
        return sorted(best.values(), key=hit_sort_key)[: request.top_k]

    def _temporal_eligible(
        self,
        metadata: Mapping[str, Any],
        as_of_date: date | None,
    ) -> bool:
        status = metadata["temporal_status"]
        if as_of_date is None:
            return status not in set(self.config.retrieval.undated_excluded_statuses)
        if status != self.config.retrieval.dated_required_status:
            return False
        start = _parsed_optional_date(metadata.get("hieu_luc_tu"))
        if start is None or as_of_date < start:
            return False
        end = _parsed_optional_date(metadata.get("hieu_luc_den"))
        if end is not None and as_of_date >= end:
            return False
        return True


def validate_request_vector(
    value: Any,
    *,
    dimension: int,
    norm_min: float,
    norm_max: float,
    context: str,
) -> list[float]:
    try:
        vector = np.asarray(value, dtype=np.float32)
    except (TypeError, ValueError) as error:
        raise Neo4jPhaseError(f"{context}: vector is not numeric") from error
    if vector.shape != (dimension,):
        raise Neo4jPhaseError(
            f"{context}: expected vector dimension {dimension}, got {vector.shape}"
        )
    if not np.isfinite(vector).all():
        raise Neo4jPhaseError(f"{context}: vector contains NaN or Infinity")
    norm = float(np.linalg.norm(vector))
    if norm == 0.0 or not norm_min <= norm <= norm_max:
        raise Neo4jPhaseError(f"{context}: vector norm {norm} is outside the contract")
    return vector.tolist()


def hit_sort_key(hit: RetrievalHit) -> tuple[float, str, str]:
    return (-hit.score, hit.dieu_id, hit.version_id)


@functools.cache
def load_owner_raw_text() -> dict[str, str]:
    """Load Dieu/Khoan/Diem raw_text keyed by owner_id, for BM25 lexical scoring.

    Cached process-wide: nodes.base.jsonl is tens of MB and unchanged for the
    lifetime of a run, so re-parsing it per retriever instance is wasteful.
    """

    lookup: dict[str, str] = {}
    for row in read_jsonl(HIERARCHY_DIR / "nodes.base.jsonl"):
        if row["node_type"] in ("Dieu", "Khoan", "Diem"):
            lookup[row["id"]] = row["raw_text"]
    return lookup


def fuse_dense_and_lexical(
    query_text: str,
    candidate_rows: Sequence[int],
    dense_scores: np.ndarray,
    *,
    metadata: Sequence[Mapping[str, Any]],
    raw_text_by_owner: Mapping[str, str],
) -> dict[str, float]:
    """Fuse dense cosine ranking with a BM25 lexical ranking via RRF.

    Keyed by version_id so a stable tie-break (dieu_id, version_id) survives
    the fusion; both rankings cover the exact same candidate set, so this
    never introduces or drops a candidate versus pure dense scoring.
    """

    version_ids = [metadata[row_number]["version_id"] for row_number in candidate_rows]
    dense_rank = [
        version_id
        for _, version_id in sorted(
            zip((-float(score) for score in dense_scores), version_ids, strict=True)
        )
    ]
    lexical_corpus = {
        metadata[row_number]["version_id"]: raw_text_by_owner.get(
            metadata[row_number]["owner_id"], ""
        )
        for row_number in candidate_rows
    }
    lexical_rank = bm25_rank(query_text, lexical_corpus)
    return reciprocal_rank_fusion(dense_rank, lexical_rank, weights=[1.0, LEXICAL_RRF_WEIGHT])


def hits_as_rows(hits: Sequence[RetrievalHit]) -> list[dict[str, Any]]:
    return [
        {
            "dieu_id": hit.dieu_id,
            "owner_id": hit.owner_id,
            "version_id": hit.version_id,
            "source_doc_name": hit.source_doc_name,
            "score": hit.score,
        }
        for hit in hits
    ]


def _validate_source_artifacts(config: Neo4jConfig) -> dict[str, str]:
    hashes: dict[str, str] = {}
    for role in config.retrieval.local_exact.source_artifacts:
        spec = config.input_contract.artifacts[role]
        path = resolve_local_artifact_path(spec.path)
        if not path.is_file():
            raise Neo4jPhaseError(f"Required local retrieval source is missing: {role}")
        actual = sha256_file(path)
        if actual != spec.sha256:
            raise Neo4jPhaseError(f"Required local retrieval source is stale: {role}")
        hashes[role] = actual
    return dict(sorted(hashes.items()))


def _source_path(config: Neo4jConfig, role: str) -> Path:
    if role not in config.retrieval.local_exact.source_artifacts:
        raise Neo4jPhaseError(f"Local retrieval source role is not configured: {role}")
    return resolve_local_artifact_path(config.input_contract.artifacts[role].path)


def _phase5_runtime(config: Neo4jConfig) -> str:
    value = _read_object(_source_path(config, "phase5_run")).get("promoted_runtime")
    if not isinstance(value, str):
        raise Neo4jPhaseError("Phase 5 promoted runtime is missing")
    return value


def _resolve_article(
    owner_id: str,
    nodes: Mapping[str, Mapping[str, Any]],
    parent_by_child: Mapping[str, str],
    *,
    node_type_property: str,
    article_type: str,
) -> str:
    current = owner_id
    visited: set[str] = set()
    while current not in visited:
        visited.add(current)
        node = nodes.get(current)
        if node is None:
            break
        if node.get(node_type_property) == article_type:
            return current
        parent = parent_by_child.get(current)
        if parent is None:
            break
        current = parent
    raise Neo4jPhaseError(f"Version owner has no article identity: {owner_id}")


def _load_tags(path: Path, taxonomy: DomainTaxonomy) -> dict[str, list[str]]:
    allowed = set(taxonomy.label_ids)
    tags: dict[str, list[str]] = {}
    for row in read_jsonl(path):
        node_id = row.get("node_id")
        labels = row.get("labels")
        if (
            not isinstance(node_id, str)
            or node_id in tags
            or not isinstance(labels, list)
            or not labels
            or any(not isinstance(label, str) or label not in allowed for label in labels)
        ):
            raise Neo4jPhaseError("Domain tag source is not one-to-one and taxonomy-valid")
        tags[node_id] = sorted(labels)
    return tags


def _optional_iso_date(value: Any, context: str) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise Neo4jPhaseError(f"{context}: expected an ISO date or null")
    try:
        return date.fromisoformat(value).isoformat()
    except ValueError as error:
        raise Neo4jPhaseError(f"{context}: invalid ISO date") from error


def _parsed_optional_date(value: Any) -> date | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise Neo4jPhaseError("Local retrieval date metadata must be ISO text or null")
    try:
        return date.fromisoformat(value)
    except ValueError as error:
        raise Neo4jPhaseError("Local retrieval date metadata is invalid") from error


def _unique_rows(
    rows: Iterable[dict[str, Any]],
    key: str,
    label: str,
) -> dict[str, dict[str, Any]]:
    result: dict[str, dict[str, Any]] = {}
    for row in rows:
        identifier = row.get(key)
        if not isinstance(identifier, str) or identifier in result:
            raise Neo4jPhaseError(f"Duplicate or invalid {label} identifier")
        result[identifier] = row
    return result


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        raise Neo4jPhaseError(f"Required JSONL is missing: {path}")
    rows: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, start=1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError as error:
                raise Neo4jPhaseError(
                    f"Invalid JSONL at {path}:{line_number}"
                ) from error
            if not isinstance(row, dict):
                raise Neo4jPhaseError(f"JSONL row must be an object: {path}:{line_number}")
            rows.append(row)
    return rows


def _read_object(path: Path) -> dict[str, Any]:
    if not path.is_file():
        raise Neo4jPhaseError(f"Required JSON object is missing: {path}")
    with path.open("r", encoding="utf-8") as handle:
        value = json.load(handle)
    if not isinstance(value, dict):
        raise Neo4jPhaseError(f"Expected JSON object: {path}")
    return value


def _write_npy(path: Path, matrix: np.ndarray) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    with temporary.open("wb") as handle:
        np.save(handle, matrix, allow_pickle=False)
    os.replace(temporary, path)


def _write_strict_json(path: Path, value: Mapping[str, Any]) -> None:
    payload = (
        json.dumps(
            dict(value),
            ensure_ascii=False,
            indent=2,
            sort_keys=True,
            allow_nan=False,
        )
        + "\n"
    )
    _atomic_write_text(path, payload)


def _write_strict_jsonl(path: Path, rows: Iterable[Mapping[str, Any]]) -> None:
    payload = "".join(
        json.dumps(
            dict(row),
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        )
        + "\n"
        for row in rows
    )
    _atomic_write_text(path, payload)


def _atomic_write_text(path: Path, payload: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(payload, encoding="utf-8", newline="\n")
    os.replace(temporary, path)
