"""Phase 6 Neo4j import, retrieval conformance, and bounded graph expansion."""

from __future__ import annotations

import hashlib
import importlib.metadata
import json
import math
import os
import re
import statistics
import subprocess
import threading
import time
from collections import Counter, defaultdict
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any, Literal

from legal_poc.errors import (
    Neo4jExpansionLimitError,
    Neo4jPhaseError,
    Neo4jStaleDatabaseError,
)
from legal_poc.io_utils import canonical_json_hash, load_json, sha256_file, utc_now_iso, write_json
from legal_poc.models import (
    DomainTaxonomy,
    EmbeddingConfig,
    Neo4jConfig,
    Neo4jGraphFixtureSet,
    RetrievalQuery,
    RetrievalQuerySet,
    TemporalExpected,
    TemporalRules,
)
from legal_poc.paths import (
    NEO4J_DIR,
    NEO4J_GRAPH_GOLD_MANIFEST_PATH,
    NEO4J_GRAPH_GOLD_PATH,
    PROJECT_ROOT,
    REPORT_DIR,
    TEMPORAL_DIR,
)
from legal_poc.lexical import LEXICAL_RRF_WEIGHT, bm25_rank, reciprocal_rank_fusion
from legal_poc.retrieval import (
    LocalExactRetriever,
    RetrievalHit,
    RetrievalRequest,
    hit_sort_key,
    hits_as_rows,
    load_owner_raw_text,
)
from legal_poc.temporal_query import evaluate_query

IDENTIFIER_PATTERN = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
SHA256_PATTERN = re.compile(r"^[0-9a-f]{64}$")


@dataclass(frozen=True)
class PreflightResult:
    artifact_paths: dict[str, Path]
    artifact_hashes: dict[str, str]
    node_counts: dict[str, int]
    relation_counts: dict[str, int]
    node_ids: frozenset[str]
    relationship_ids: frozenset[str]
    id_to_type: dict[str, str]
    relationship_endpoints: dict[str, tuple[str, str, str]]
    tags: dict[str, list[str]]
    structured_fields: frozenset[tuple[str, str, str]]
    query_vectors: dict[str, list[float]]
    exact_results: dict[str, list[dict[str, Any]]]
    phase5_runtime: str
    vector_dimension: int
    manifest_hash: str


@dataclass(frozen=True)
class ExpansionResult:
    seed_hits: list[RetrievalHit]
    paths: list[dict[str, Any]]
    nodes: list[dict[str, Any]]
    edges: list[dict[str, Any]]
    resolved_versions: list[dict[str, Any]]
    temporal_ambiguities: list[str]
    overflow: bool


def read_jsonl(path: Path) -> Iterator[dict[str, Any]]:
    with path.open("r", encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, start=1):
            try:
                value = json.loads(line)
            except json.JSONDecodeError as error:
                raise Neo4jPhaseError(f"Invalid JSONL at {path}:{line_number}: {error}") from error
            if not isinstance(value, dict):
                raise Neo4jPhaseError(f"JSONL row must be an object: {path}:{line_number}")
            yield value


def resolve_artifact_path(relative_path: str) -> Path:
    candidate = (PROJECT_ROOT / relative_path).resolve()
    try:
        candidate.relative_to(PROJECT_ROOT.resolve())
    except ValueError as error:
        raise Neo4jPhaseError(f"Artifact escapes the project root: {relative_path}") from error
    return candidate


def validate_identifier(identifier: str, allowlist: Iterable[str]) -> str:
    if not IDENTIFIER_PATTERN.fullmatch(identifier):
        raise Neo4jPhaseError(f"Unsafe Cypher identifier: {identifier!r}")
    if identifier not in set(allowlist):
        raise Neo4jPhaseError(
            f"Cypher identifier is outside the configured allowlist: {identifier}"
        )
    return f"`{identifier}`"


def _constraint_name(kind: Literal["node", "rel"], identifier: str) -> str:
    lowered = identifier.lower()
    name = f"uniq_{kind}_{lowered}_id"
    if not IDENTIFIER_PATTERN.fullmatch(name):
        raise Neo4jPhaseError(f"Unsafe generated constraint name: {name}")
    return name


def _artifact_contract(config: Neo4jConfig) -> tuple[dict[str, Path], dict[str, str]]:
    paths: dict[str, Path] = {}
    hashes: dict[str, str] = {}
    for name, spec in sorted(config.input_contract.artifacts.items()):
        path = resolve_artifact_path(spec.path)
        if not path.is_file():
            raise Neo4jPhaseError(f"Required Phase 6 artifact is missing: {name} -> {path}")
        actual = sha256_file(path)
        if actual != spec.sha256:
            raise Neo4jPhaseError(
                f"Stale Phase 6 artifact {name}: expected {spec.sha256}, found {actual}"
            )
        paths[name] = path
        hashes[name] = actual
    return paths, hashes


def _native_scalar_type(value: Any) -> type[Any] | None:
    if isinstance(value, bool):
        return bool
    if isinstance(value, int):
        return int
    if isinstance(value, float):
        return float
    if isinstance(value, str):
        return str
    return None


def value_requires_structured_json(value: Any) -> bool:
    if isinstance(value, dict):
        return True
    if not isinstance(value, list) or not value:
        return False
    types: set[type[Any]] = set()
    for item in value:
        item_type = _native_scalar_type(item)
        if item_type is None:
            return True
        types.add(item_type)
    return len(types) > 1


def profile_structured_fields(
    rows: Iterable[dict[str, Any]],
    *,
    kind: Literal["node", "relationship"],
    type_key: str,
) -> set[tuple[str, str, str]]:
    fields: set[tuple[str, str, str]] = set()
    for row in rows:
        entity_type = row.get(type_key)
        if not isinstance(entity_type, str):
            raise Neo4jPhaseError(f"{kind} row has no valid {type_key}")
        for key, value in row.items():
            if value_requires_structured_json(value):
                fields.add((kind, entity_type, key))
    return fields


def _validate_finite(value: float, context: str) -> None:
    if not math.isfinite(value):
        raise Neo4jPhaseError(f"Non-finite float in {context}")


def transform_properties(
    row: Mapping[str, Any],
    *,
    kind: Literal["node", "relationship"],
    entity_type: str,
    structured_fields: Iterable[tuple[str, str, str]],
    config: Neo4jConfig,
    extra: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    structured = set(structured_fields)
    source = dict(row)
    if extra:
        overlap = set(source) & set(extra)
        if overlap:
            raise Neo4jPhaseError(
                f"Enriched properties collide with source fields: {sorted(overlap)}"
            )
        source.update(extra)
    output: dict[str, Any] = {}
    date_fields = set(config.properties.date_properties[kind])
    suffix = config.properties.structured_suffix
    for key, value in source.items():
        if not isinstance(key, str):
            raise Neo4jPhaseError("Neo4j property names must be strings")
        if value is None:
            continue
        target_key = key
        if (kind, entity_type, key) in structured:
            target_key = f"{key}{suffix}"
            if target_key in source:
                raise Neo4jPhaseError(f"Structured property suffix collision: {target_key}")
            output[target_key] = json.dumps(
                value,
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
                allow_nan=False,
            )
            continue
        if key in date_fields:
            if not isinstance(value, str):
                raise Neo4jPhaseError(f"Date property {key} must be an ISO string or null")
            try:
                output[key] = date.fromisoformat(value)
            except ValueError as error:
                raise Neo4jPhaseError(f"Invalid ISO date in {key}: {value}") from error
            continue
        scalar_type = _native_scalar_type(value)
        if scalar_type is not None:
            if scalar_type is float:
                _validate_finite(value, key)
            output[key] = value
            continue
        if isinstance(value, list):
            if value_requires_structured_json(value):
                raise Neo4jPhaseError(f"Unprofiled structured list property: {entity_type}.{key}")
            for item in value:
                if isinstance(item, float):
                    _validate_finite(item, key)
            output[key] = value
            continue
        raise Neo4jPhaseError(f"Unsupported property value: {entity_type}.{key}")
    return output


def decode_properties(
    properties: Mapping[str, Any],
    *,
    suffix: str,
) -> dict[str, Any]:
    decoded: dict[str, Any] = {}
    for key, value in properties.items():
        if key.endswith(suffix) and isinstance(value, str):
            original_key = key[: -len(suffix)]
            if original_key in properties:
                raise Neo4jPhaseError(f"Stored structured property collision: {key}")
            decoded[original_key] = json.loads(value)
        elif isinstance(value, date):
            decoded[key] = value.isoformat()
        elif callable(getattr(value, "iso_format", None)):
            decoded[key] = value.iso_format()
        else:
            decoded[key] = value
    return decoded


def _validate_vector(
    value: Any,
    *,
    dimension: int,
    norm_min: float,
    norm_max: float,
    context: str,
) -> list[float]:
    if not isinstance(value, list) or len(value) != dimension:
        actual = len(value) if isinstance(value, list) else type(value).__name__
        raise Neo4jPhaseError(f"{context} vector dimension must be {dimension}; found {actual}")
    output: list[float] = []
    for item in value:
        if isinstance(item, bool) or not isinstance(item, (int, float)):
            raise Neo4jPhaseError(f"{context} vector contains a non-numeric component")
        number = float(item)
        _validate_finite(number, context)
        output.append(number)
    norm = math.sqrt(math.fsum(number * number for number in output))
    if not norm_min <= norm <= norm_max:
        raise Neo4jPhaseError(f"{context} vector norm {norm} is outside [{norm_min}, {norm_max}]")
    return output


def _load_tags(path: Path, taxonomy: DomainTaxonomy) -> dict[str, list[str]]:
    allowed = set(taxonomy.label_ids)
    tags: dict[str, list[str]] = {}
    for row in read_jsonl(path):
        node_id = row.get("node_id")
        labels = row.get("labels")
        if not isinstance(node_id, str) or node_id in tags:
            raise Neo4jPhaseError(f"Duplicate or invalid Phase 4 tag identity: {node_id}")
        if not isinstance(labels, list) or not labels or set(labels) - allowed:
            raise Neo4jPhaseError(f"Invalid Phase 4 domain labels for {node_id}")
        tags[node_id] = sorted(set(labels))
    return tags


def validate_phase6_inputs(
    config: Neo4jConfig,
    embedding_config: EmbeddingConfig,
    taxonomy: DomainTaxonomy,
    retrieval_gold: RetrievalQuerySet,
    graph_gold: Neo4jGraphFixtureSet,
) -> PreflightResult:
    artifact_paths, artifact_hashes = _artifact_contract(config)
    temporal_run = load_json(TEMPORAL_DIR / "temporal_run.json")
    if temporal_run.get("deterministic_output_hash") != config.input_contract.phase3_hash:
        raise Neo4jPhaseError("Phase 3 hash differs from the Phase 6 input contract")
    if config.input_contract.phase3_hash != embedding_config.input_contract.phase3_hash:
        raise Neo4jPhaseError("Phase 5 and Phase 6 lock different Phase 3 graphs")
    phase5_run = load_json(artifact_paths["phase5_run"])
    if phase5_run.get("status") != config.input_contract.required_phase5_status:
        raise Neo4jPhaseError("Phase 5 is not TECHNICAL_PASS")
    if (
        phase5_run.get("performance_status")
        != config.input_contract.required_phase5_performance_status
    ):
        raise Neo4jPhaseError("Phase 5 performance gate has not passed")
    promoted_runtime = phase5_run.get("promoted_runtime")
    if not isinstance(promoted_runtime, str):
        raise Neo4jPhaseError("Phase 5 did not record a promoted runtime")
    if config.vector_index.label != config.graph.version_node_type:
        raise Neo4jPhaseError("Vector index must target the configured version node type")
    if config.retrieval.top_k != embedding_config.retrieval.top_k:
        raise Neo4jPhaseError("Phase 5 and Phase 6 top-k contracts differ")
    if set(config.retrieval.undated_excluded_statuses) != set(
        embedding_config.retrieval.undated_excluded_statuses
    ):
        raise Neo4jPhaseError("Phase 5 and Phase 6 undated temporal policies differ")
    dimension = embedding_config.model.expected_dimension

    tags = _load_tags(artifact_paths["domain_tags"], taxonomy)
    node_ids: set[str] = set()
    id_to_type: dict[str, str] = {}
    node_counts: Counter[str] = Counter()
    structured_fields: set[tuple[str, str, str]] = set()
    version_ids: set[str] = set()
    version_source_documents: dict[str, str] = {}
    for row in read_jsonl(artifact_paths["nodes_embedded"]):
        node_id = row.get(config.graph.id_property)
        node_type = row.get(config.graph.node_type_property)
        if not isinstance(node_id, str) or node_id in node_ids:
            raise Neo4jPhaseError(f"Duplicate or invalid node ID: {node_id}")
        if node_type not in set(config.graph.node_types):
            raise Neo4jPhaseError(f"Node type outside allowlist: {node_type}")
        node_ids.add(node_id)
        id_to_type[node_id] = node_type
        node_counts[node_type] += 1
        structured_fields.update(
            profile_structured_fields(
                [row],
                kind="node",
                type_key=config.graph.node_type_property,
            )
        )
        has_embedding = config.vector_index.property in row
        if node_type == config.graph.version_node_type:
            version_ids.add(node_id)
            source_document = row.get(config.property_roles.source_document)
            if not isinstance(source_document, str):
                raise Neo4jPhaseError(
                    f"Version source document property is missing: {node_id}"
                )
            version_source_documents[node_id] = source_document
            if not has_embedding:
                raise Neo4jPhaseError(f"Version node has no embedding: {node_id}")
            _validate_vector(
                row[config.vector_index.property],
                dimension=dimension,
                norm_min=embedding_config.thresholds.norm_min,
                norm_max=embedding_config.thresholds.norm_max,
                context=node_id,
            )
        elif has_embedding:
            raise Neo4jPhaseError(f"Non-version node contains an embedding: {node_id}")
    if version_ids != set(tags):
        raise Neo4jPhaseError("Phase 4 tags do not cover embedded versions one-to-one")

    relation_ids: set[str] = set()
    relation_endpoints: dict[str, tuple[str, str, str]] = {}
    relation_counts: Counter[str] = Counter()
    for row in read_jsonl(artifact_paths["temporal_edges"]):
        edge_id = row.get(config.property_roles.relationship_id)
        relation_type = row.get(config.graph.relation_type_property)
        from_id = row.get(config.property_roles.relationship_from_id)
        to_id = row.get(config.property_roles.relationship_to_id)
        if not isinstance(edge_id, str) or edge_id in relation_ids:
            raise Neo4jPhaseError(f"Duplicate or invalid relationship ID: {edge_id}")
        if relation_type not in set(config.graph.relation_types):
            raise Neo4jPhaseError(f"Relationship type outside allowlist: {relation_type}")
        if from_id not in node_ids or to_id not in node_ids:
            raise Neo4jPhaseError(f"Dangling relationship endpoint: {edge_id}")
        relation_ids.add(edge_id)
        relation_endpoints[edge_id] = (relation_type, from_id, to_id)
        relation_counts[relation_type] += 1
        structured_fields.update(
            profile_structured_fields(
                [row],
                kind="relationship",
                type_key=config.graph.relation_type_property,
            )
        )

    query_vectors: dict[str, list[float]] = {}
    for row in read_jsonl(artifact_paths["query_vectors"]):
        query_id = row.get("query_id")
        if not isinstance(query_id, str) or query_id in query_vectors:
            raise Neo4jPhaseError(f"Duplicate or invalid query vector ID: {query_id}")
        query_vectors[query_id] = _validate_vector(
            row.get("embedding"),
            dimension=dimension,
            norm_min=embedding_config.thresholds.norm_min,
            norm_max=embedding_config.thresholds.norm_max,
            context=query_id,
        )
    expected_query_ids = {row.query_id for row in retrieval_gold.queries}
    if set(query_vectors) != expected_query_ids:
        raise Neo4jPhaseError("Query vectors do not match retrieval gold one-to-one")

    exact_metrics = load_json(artifact_paths["exact_retrieval"])
    if exact_metrics.get("status") != "TECHNICAL_PASS":
        raise Neo4jPhaseError("Phase 5 exact retrieval did not pass")
    exact_results = {
        row["query_id"]: row["results"]
        for row in exact_metrics.get("queries", [])
        if isinstance(row, dict) and isinstance(row.get("query_id"), str)
    }
    if set(exact_results) != expected_query_ids:
        raise Neo4jPhaseError("Exact retrieval report does not cover retrieval gold")

    fixture_types = {row.relation_type for row in graph_gold.fixtures}
    if fixture_types != set(config.expansion.legal_relation_types):
        raise Neo4jPhaseError("Graph smoke fixtures do not cover every configured legal relation")
    for fixture in graph_gold.fixtures:
        actual = relation_endpoints.get(fixture.edge_id)
        expected = (fixture.relation_type, fixture.from_id, fixture.to_id)
        if actual != expected:
            raise Neo4jPhaseError(f"Graph smoke fixture drifted: {fixture.fixture_id}")
        if id_to_type.get(fixture.seed_dieu_id) != config.graph.article_node_type:
            raise Neo4jPhaseError(
                f"Graph fixture seed is not an article: {fixture.fixture_id}"
            )
        if id_to_type.get(fixture.seed_owner_id) not in {
            config.graph.article_node_type,
            config.graph.clause_node_type,
        }:
            raise Neo4jPhaseError(
                f"Graph fixture owner is not versionable: {fixture.fixture_id}"
            )
        if id_to_type.get(fixture.seed_version_id) != config.graph.version_node_type:
            raise Neo4jPhaseError(
                f"Graph fixture version is invalid: {fixture.fixture_id}"
            )
        owner_edge = (
            config.graph.version_relation,
            fixture.seed_owner_id,
            fixture.seed_version_id,
        )
        if owner_edge not in set(relation_endpoints.values()):
            raise Neo4jPhaseError(
                f"Graph fixture version owner drifted: {fixture.fixture_id}"
            )
        if (
            version_source_documents.get(fixture.seed_version_id)
            != fixture.seed_source_doc_name
        ):
            raise Neo4jPhaseError(
                f"Graph fixture source document drifted: {fixture.fixture_id}"
            )
        if fixture.as_of_date is not None:
            try:
                date.fromisoformat(fixture.as_of_date)
            except ValueError as error:
                raise Neo4jPhaseError(
                    f"Graph fixture date is invalid: {fixture.fixture_id}"
                ) from error
    _validate_graph_gold_manifest(config, graph_gold)

    manifest_payload = {
        "schema_version": "1.0",
        "phase3_hash": config.input_contract.phase3_hash,
        "phase5_runtime": promoted_runtime,
        "artifact_sha256": artifact_hashes,
        "counts": {
            "nodes": dict(sorted(node_counts.items())),
            "relationships": dict(sorted(relation_counts.items())),
            "domain_tags": len(tags),
            "query_vectors": len(query_vectors),
            "graph_fixtures": len(graph_gold.fixtures),
        },
        "structured_fields": [list(row) for row in sorted(structured_fields)],
        "vector_dimension": dimension,
    }
    return PreflightResult(
        artifact_paths=artifact_paths,
        artifact_hashes=artifact_hashes,
        node_counts=dict(node_counts),
        relation_counts=dict(relation_counts),
        node_ids=frozenset(node_ids),
        relationship_ids=frozenset(relation_ids),
        id_to_type=id_to_type,
        relationship_endpoints=relation_endpoints,
        tags=tags,
        structured_fields=frozenset(structured_fields),
        query_vectors=query_vectors,
        exact_results=exact_results,
        phase5_runtime=promoted_runtime,
        vector_dimension=dimension,
        manifest_hash=canonical_json_hash(manifest_payload),
    )


def _validate_graph_gold_manifest(
    config: Neo4jConfig,
    graph_gold: Neo4jGraphFixtureSet,
) -> None:
    manifest = load_json(NEO4J_GRAPH_GOLD_MANIFEST_PATH)
    if manifest.get("gold_sha256") != sha256_file(NEO4J_GRAPH_GOLD_PATH):
        raise Neo4jPhaseError("Neo4j graph smoke manifest is stale")
    if manifest.get("phase3_hash") != config.input_contract.phase3_hash:
        raise Neo4jPhaseError("Neo4j graph smoke manifest uses another Phase 3 graph")
    if manifest.get("fixture_count") != len(graph_gold.fixtures):
        raise Neo4jPhaseError("Neo4j graph smoke fixture count is stale")
    if manifest.get("fixture_set_version") != graph_gold.fixture_set_version:
        raise Neo4jPhaseError("Neo4j graph smoke fixture version is stale")


def preflight_report(config: Neo4jConfig, result: PreflightResult) -> dict[str, Any]:
    return {
        "schema_version": "1.0",
        "generated_at": utc_now_iso(),
        "status": "PASS",
        "claim_ceiling": "TECHNICAL_PASS",
        "independent_legal_signoff": False,
        "phase3_hash": config.input_contract.phase3_hash,
        "phase5_runtime": result.phase5_runtime,
        "input_manifest_hash": result.manifest_hash,
        "artifact_sha256": result.artifact_hashes,
        "counts": {
            "nodes": result.node_counts,
            "relationships": result.relation_counts,
            "domain_tags": len(result.tags),
            "query_vectors": len(result.query_vectors),
        },
        "vector_dimension": result.vector_dimension,
        "structured_property_mapping": [
            {
                "kind": kind,
                "entity_type": entity_type,
                "source_property": key,
                "stored_property": f"{key}{config.properties.structured_suffix}",
            }
            for kind, entity_type, key in sorted(result.structured_fields)
        ],
    }


def _run_command(command: list[str], *, timeout: int = 600) -> subprocess.CompletedProcess[str]:
    try:
        return subprocess.run(
            command,
            cwd=PROJECT_ROOT,
            check=False,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
        )
    except (FileNotFoundError, subprocess.TimeoutExpired) as error:
        raise Neo4jPhaseError(f"Command failed to execute: {command[0]}") from error


def _memory_bytes(value: str) -> int | None:
    match = re.fullmatch(r"\s*([0-9.]+)\s*([KMGTP]i?B)\s*", value, re.IGNORECASE)
    if not match:
        return None
    units = {
        "KB": 1000,
        "KIB": 1024,
        "MB": 1000**2,
        "MIB": 1024**2,
        "GB": 1000**3,
        "GIB": 1024**3,
        "TB": 1000**4,
        "TIB": 1024**4,
        "PB": 1000**5,
        "PIB": 1024**5,
    }
    return int(float(match.group(1)) * units[match.group(2).upper()])


class DockerMemorySampler:
    def __init__(self, container_name: str, *, interval_seconds: float = 1.0) -> None:
        self.container_name = container_name
        self.interval_seconds = interval_seconds
        self.peak_bytes: int | None = None
        self.samples = 0
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def __enter__(self) -> DockerMemorySampler:
        self._thread = threading.Thread(target=self._sample, daemon=True)
        self._thread.start()
        return self

    def __exit__(self, *_: object) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=10)

    def _sample(self) -> None:
        while not self._stop.is_set():
            result = _run_command(
                [
                    "docker",
                    "stats",
                    "--no-stream",
                    "--format",
                    "{{.MemUsage}}",
                    self.container_name,
                ],
                timeout=15,
            )
            if result.returncode == 0:
                used = result.stdout.strip().split("/", maxsplit=1)[0].strip()
                value = _memory_bytes(used)
                if value is not None:
                    self.peak_bytes = max(self.peak_bytes or 0, value)
                    self.samples += 1
            self._stop.wait(self.interval_seconds)


def verify_docker_image(config: Neo4jConfig, *, offline: bool) -> dict[str, Any]:
    info = _run_command(["docker", "info", "--format", "{{.ServerVersion}}"], timeout=30)
    if info.returncode != 0 or not info.stdout.strip():
        raise Neo4jPhaseError(
            "Docker daemon is unavailable; start Docker Desktop before Phase 6 integration"
        )
    reference = config.docker.image.immutable_reference
    if not offline:
        pull = _run_command(
            [
                "docker",
                "pull",
                "--platform",
                config.docker.image.platform,
                reference,
            ],
            timeout=1800,
        )
        if pull.returncode != 0:
            raise Neo4jPhaseError(f"Pinned Neo4j image pull failed: {pull.stderr.strip()}")
    inspect = _run_command(
        [
            "docker",
            "image",
            "inspect",
            reference,
            "--format",
            "{{json .RepoDigests}}",
        ],
        timeout=30,
    )
    if inspect.returncode != 0:
        mode = "offline " if offline else ""
        raise Neo4jPhaseError(f"Pinned Neo4j image is unavailable in {mode}mode")
    try:
        repo_digests = json.loads(inspect.stdout.strip())
    except json.JSONDecodeError as error:
        raise Neo4jPhaseError("Docker returned invalid image metadata") from error
    expected_suffix = f"@{config.docker.image.digest}"
    if not any(str(value).endswith(expected_suffix) for value in repo_digests or []):
        raise Neo4jPhaseError("Local Neo4j image digest differs from the pinned digest")
    compose_path = PROJECT_ROOT / "poc" / "neo4j" / "docker-compose.poc.yml"
    compose_text = compose_path.read_text(encoding="utf-8")
    for required in (
        reference,
        config.docker.image.platform,
        config.docker.container_name,
        config.docker.volume_name,
    ):
        if required not in compose_text:
            raise Neo4jPhaseError(f"Docker Compose drifted from neo4j_import.yaml: {required}")
    return {
        "server_version": info.stdout.strip(),
        "image": reference,
        "platform": config.docker.image.platform,
        "repo_digests": repo_digests,
        "offline": offline,
    }


def connection_settings(config: Neo4jConfig) -> dict[str, str]:
    names = {
        "uri": config.connection.uri_environment,
        "user": config.connection.user_environment,
        "password": config.connection.password_environment,
        "database": config.connection.database_environment,
    }
    values: dict[str, str] = {}
    missing = []
    for key, environment_name in names.items():
        value = os.environ.get(environment_name, "")
        if not value:
            missing.append(environment_name)
        values[key] = value
    if missing:
        raise Neo4jPhaseError(f"Missing Neo4j environment variables: {sorted(missing)}")
    if len(values["password"]) < config.connection.minimum_password_length:
        raise Neo4jPhaseError("Neo4j password is shorter than the configured minimum")
    return values


class Neo4jStore:
    """Small synchronous driver boundary with explicit database and timeouts."""

    def __init__(self, config: Neo4jConfig) -> None:
        settings = connection_settings(config)
        try:
            driver_version = importlib.metadata.version("neo4j")
        except importlib.metadata.PackageNotFoundError as error:
            raise Neo4jPhaseError(
                f"neo4j=={config.connection.driver_version} is required in .venv-neo4j"
            ) from error
        if driver_version != config.connection.driver_version:
            raise Neo4jPhaseError(
                f"neo4j driver must be {config.connection.driver_version}; "
                f"found {driver_version}"
            )
        try:
            from neo4j import GraphDatabase
        except ImportError as error:
            raise Neo4jPhaseError("Neo4j Python driver cannot be imported") from error
        self.config = config
        self.database = settings["database"]
        self._driver = GraphDatabase.driver(
            settings["uri"],
            auth=(settings["user"], settings["password"]),
            connection_timeout=config.connection.connection_timeout_seconds,
        )
        try:
            self._driver.verify_connectivity()
        except Exception as error:
            self._driver.close()
            raise Neo4jPhaseError(
                f"Cannot connect to the configured Neo4j database: {error}"
            ) from error
        rows = self.read(
            "CALL dbms.components() YIELD name, versions "
            "RETURN name, versions"
        )
        versions = [
            version
            for row in rows
            for version in row.get("versions", [])
            if isinstance(version, str)
        ]
        if config.docker.image.version.split("-", maxsplit=1)[0] not in versions:
            self.close()
            raise Neo4jPhaseError(
                f"Neo4j server version differs from config: found {versions}"
            )

    def close(self) -> None:
        self._driver.close()

    def __enter__(self) -> Neo4jStore:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def read(self, query: str, parameters: Mapping[str, Any] | None = None) -> list[dict[str, Any]]:
        try:
            from neo4j import Query

            wrapped = Query(
                query,
                timeout=self.config.connection.transaction_timeout_seconds,
            )
            with self._driver.session(database=self.database) as session:
                return session.run(wrapped, parameters or {}).data()
        except Exception as error:
            raise Neo4jPhaseError(f"Neo4j read failed: {error}") from error

    def write(self, query: str, parameters: Mapping[str, Any] | None = None) -> dict[str, Any]:
        try:
            from neo4j import unit_of_work

            def execute(transaction: Any) -> dict[str, Any]:
                result = transaction.run(query, parameters or {})
                summary = result.consume()
                counters = summary.counters
                return {
                    "nodes_created": counters.nodes_created,
                    "relationships_created": counters.relationships_created,
                    "properties_set": counters.properties_set,
                    "constraints_added": counters.constraints_added,
                    "indexes_added": counters.indexes_added,
                }

            execute = unit_of_work(
                timeout=self.config.connection.transaction_timeout_seconds
            )(execute)
            with self._driver.session(database=self.database) as session:
                return session.execute_write(execute)
        except Exception as error:
            raise Neo4jPhaseError(f"Neo4j write failed: {error}") from error


def expected_constraint_names(config: Neo4jConfig) -> set[str]:
    return {
        *(_constraint_name("node", value) for value in config.graph.node_types),
        *(_constraint_name("rel", value) for value in config.graph.relation_types),
    }


def create_constraints(config: Neo4jConfig, store: Neo4jStore) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []
    for node_type in config.graph.node_types:
        label = validate_identifier(node_type, config.graph.node_types)
        name = _constraint_name("node", node_type)
        query = (
            f"CREATE CONSTRAINT `{name}` IF NOT EXISTS "
            f"FOR (n:{label}) REQUIRE n.`{config.graph.id_property}` IS UNIQUE"
        )
        started = time.perf_counter()
        counters = store.write(query)
        events.append(
            {
                "kind": "node",
                "entity_type": node_type,
                "constraint": name,
                "elapsed_seconds": time.perf_counter() - started,
                "counters": counters,
            }
        )
    for relation_type in config.graph.relation_types:
        typed = validate_identifier(relation_type, config.graph.relation_types)
        name = _constraint_name("rel", relation_type)
        query = (
            f"CREATE CONSTRAINT `{name}` IF NOT EXISTS "
            f"FOR ()-[r:{typed}]-() REQUIRE r.`{config.graph.id_property}` IS UNIQUE"
        )
        started = time.perf_counter()
        counters = store.write(query)
        events.append(
            {
                "kind": "relationship",
                "entity_type": relation_type,
                "constraint": name,
                "elapsed_seconds": time.perf_counter() - started,
                "counters": counters,
            }
        )
    return events


def _database_identities(
    config: Neo4jConfig,
    store: Neo4jStore,
) -> tuple[dict[str, str], dict[str, tuple[str, str, str]]]:
    node_rows = store.read(
        "MATCH (n) RETURN n[$id_property] AS id, labels(n) AS labels ORDER BY id",
        {"id_property": config.property_roles.node_id},
    )
    nodes: dict[str, str] = {}
    allowed_nodes = set(config.graph.node_types)
    for row in node_rows:
        labels = row.get("labels")
        node_id = row.get("id")
        if not isinstance(node_id, str) or not isinstance(labels, list) or len(labels) != 1:
            raise Neo4jStaleDatabaseError("Database contains an invalid or multi-label graph node")
        if labels[0] not in allowed_nodes or node_id in nodes:
            raise Neo4jStaleDatabaseError("Database contains unexpected labels or duplicate IDs")
        nodes[node_id] = labels[0]
    relationship_rows = store.read(
        "MATCH (a)-[r]->(b) "
        "RETURN r[$relationship_id_property] AS id, type(r) AS type, "
        "a[$id_property] AS from_id, b[$id_property] AS to_id ORDER BY id",
        {
            "id_property": config.property_roles.node_id,
            "relationship_id_property": config.property_roles.relationship_id,
        },
    )
    relationships: dict[str, tuple[str, str, str]] = {}
    allowed_relations = set(config.graph.relation_types)
    for row in relationship_rows:
        edge_id = row.get("id")
        relation_type = row.get("type")
        endpoints = (relation_type, row.get("from_id"), row.get("to_id"))
        if (
            not isinstance(edge_id, str)
            or relation_type not in allowed_relations
            or not all(isinstance(value, str) for value in endpoints)
            or edge_id in relationships
        ):
            raise Neo4jStaleDatabaseError("Database contains an unexpected relationship")
        relationships[edge_id] = endpoints  # type: ignore[assignment]
    return nodes, relationships


def assert_database_compatible(
    config: Neo4jConfig,
    preflight: PreflightResult,
    store: Neo4jStore,
) -> Literal["empty", "idempotent"]:
    nodes, relationships = _database_identities(config, store)
    if not nodes and not relationships:
        return "empty"
    if nodes != preflight.id_to_type:
        raise Neo4jStaleDatabaseError(
            "STALE_DATABASE: existing node identities differ; use the explicit reset workflow"
        )
    if relationships != preflight.relationship_endpoints:
        raise Neo4jStaleDatabaseError(
            "STALE_DATABASE: existing relationship identities differ; "
            "use the explicit reset workflow"
        )
    return "idempotent"


def _batched(values: Iterable[dict[str, Any]], size: int) -> Iterator[list[dict[str, Any]]]:
    batch: list[dict[str, Any]] = []
    for value in values:
        batch.append(value)
        if len(batch) == size:
            yield batch
            batch = []
    if batch:
        yield batch


def _node_rows(
    config: Neo4jConfig,
    preflight: PreflightResult,
    node_type: str,
) -> Iterator[dict[str, Any]]:
    path = preflight.artifact_paths["nodes_embedded"]
    for row in read_jsonl(path):
        if row.get(config.graph.node_type_property) != node_type:
            continue
        extra = None
        if node_type == config.graph.version_node_type:
            extra = {
                config.property_roles.domain_labels: preflight.tags[
                    row[config.graph.id_property]
                ]
            }
        properties = transform_properties(
            row,
            kind="node",
            entity_type=node_type,
            structured_fields=preflight.structured_fields,
            config=config,
            extra=extra,
        )
        yield {
            "id": row[config.graph.id_property],
            "properties": properties,
        }


def _relationship_rows(
    config: Neo4jConfig,
    preflight: PreflightResult,
    relation_type: str,
) -> Iterator[tuple[tuple[str, str], dict[str, Any]]]:
    path = preflight.artifact_paths["temporal_edges"]
    for row in read_jsonl(path):
        if row.get(config.graph.relation_type_property) != relation_type:
            continue
        from_id = row[config.property_roles.relationship_from_id]
        to_id = row[config.property_roles.relationship_to_id]
        properties = transform_properties(
            row,
            kind="relationship",
            entity_type=relation_type,
            structured_fields=preflight.structured_fields,
            config=config,
        )
        yield (
            (preflight.id_to_type[from_id], preflight.id_to_type[to_id]),
            {
                "id": row[config.property_roles.relationship_id],
                "from_id": from_id,
                "to_id": to_id,
                "properties": properties,
            },
        )


def import_graph(
    config: Neo4jConfig,
    preflight: PreflightResult,
    store: Neo4jStore,
) -> dict[str, Any]:
    started = time.perf_counter()
    database_mode = assert_database_compatible(config, preflight, store)
    constraint_events = create_constraints(config, store)
    batch_events: list[dict[str, Any]] = []
    for node_type in config.graph.node_types:
        label = validate_identifier(node_type, config.graph.node_types)
        query = (
            f"UNWIND $rows AS row "
            f"MERGE (n:{label} {{`{config.graph.id_property}`: row.id}}) "
            "SET n = row.properties"
        )
        for batch_number, batch in enumerate(
            _batched(_node_rows(config, preflight, node_type), config.batch_size),
            start=1,
        ):
            batch_started = time.perf_counter()
            counters = store.write(query, {"rows": batch})
            batch_events.append(
                {
                    "kind": "node",
                    "entity_type": node_type,
                    "batch": batch_number,
                    "rows": len(batch),
                    "elapsed_seconds": time.perf_counter() - batch_started,
                    "counters": counters,
                }
            )

    for relation_type in config.graph.relation_types:
        typed = validate_identifier(relation_type, config.graph.relation_types)
        grouped: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
        for endpoint_types, row in _relationship_rows(config, preflight, relation_type):
            grouped[endpoint_types].append(row)
        batch_number = 0
        for (from_type, to_type), rows in sorted(grouped.items()):
            from_label = validate_identifier(from_type, config.graph.node_types)
            to_label = validate_identifier(to_type, config.graph.node_types)
            query = (
                "UNWIND $rows AS row "
                f"MATCH (a:{from_label} {{`{config.graph.id_property}`: row.from_id}}) "
                f"MATCH (b:{to_label} {{`{config.graph.id_property}`: row.to_id}}) "
                f"MERGE (a)-[r:{typed} {{`{config.graph.id_property}`: row.id}}]->(b) "
                "SET r = row.properties"
            )
            for batch in _batched(rows, config.batch_size):
                batch_number += 1
                batch_started = time.perf_counter()
                counters = store.write(query, {"rows": batch})
                batch_events.append(
                    {
                        "kind": "relationship",
                        "entity_type": relation_type,
                        "endpoint_types": [from_type, to_type],
                        "batch": batch_number,
                        "rows": len(batch),
                        "elapsed_seconds": time.perf_counter() - batch_started,
                        "counters": counters,
                    }
                )
    return {
        "schema_version": "1.0",
        "generated_at": utc_now_iso(),
        "status": "PASS",
        "database_mode": database_mode,
        "batch_size": config.batch_size,
        "input_manifest_hash": preflight.manifest_hash,
        "counts": {
            "nodes": preflight.node_counts,
            "relationships": preflight.relation_counts,
        },
        "constraints": constraint_events,
        "batches": batch_events,
        "elapsed_seconds": time.perf_counter() - started,
    }


def _vector_index_rows(store: Neo4jStore) -> list[dict[str, Any]]:
    return store.read("SHOW VECTOR INDEXES YIELD * RETURN * ORDER BY name")


def _index_config(row: Mapping[str, Any]) -> Mapping[str, Any]:
    options = row.get("options")
    if not isinstance(options, Mapping):
        return {}
    index_config = options.get("indexConfig")
    return index_config if isinstance(index_config, Mapping) else {}


def _validate_vector_index_row(
    config: Neo4jConfig,
    preflight: PreflightResult,
    row: Mapping[str, Any],
    *,
    require_online: bool,
) -> list[str]:
    errors: list[str] = []
    if row.get("name") != config.vector_index.name:
        errors.append("vector index name mismatch")
    if row.get("entityType") != "NODE":
        errors.append("vector index entityType is not NODE")
    if row.get("labelsOrTypes") != [config.vector_index.label]:
        errors.append("vector index label mismatch")
    if row.get("properties") != [config.vector_index.property]:
        errors.append("vector index property mismatch")
    if require_online and row.get("state") != "ONLINE":
        errors.append(f"vector index state is {row.get('state')}")
    if require_online and float(row.get("populationPercent") or 0.0) != 100.0:
        errors.append("vector index population is not 100%")
    if row.get("failureMessage") not in {"", None}:
        errors.append(f"vector index failure: {row.get('failureMessage')}")
    index_config = _index_config(row)
    expected = {
        "vector.dimensions": preflight.vector_dimension,
        "vector.similarity_function": config.vector_index.similarity,
        "vector.quantization.enabled": config.vector_index.quantization_enabled,
        "vector.hnsw.m": config.vector_index.hnsw_m,
        "vector.hnsw.ef_construction": config.vector_index.hnsw_ef_construction,
    }
    for key, value in expected.items():
        actual = index_config.get(key)
        if isinstance(value, str):
            if str(actual).lower() != value.lower():
                errors.append(f"{key} expected {value}, found {actual}")
        elif actual != value:
            errors.append(f"{key} expected {value}, found {actual}")
    return errors


def create_vector_index(
    config: Neo4jConfig,
    preflight: PreflightResult,
    store: Neo4jStore,
) -> dict[str, Any]:
    started = time.perf_counter()
    existing = _vector_index_rows(store)
    existing_names = {row.get("name") for row in existing}
    unexpected = existing_names - {config.vector_index.name}
    if unexpected:
        raise Neo4jPhaseError(f"Unexpected vector indexes already exist: {sorted(unexpected)}")
    if existing:
        errors = _validate_vector_index_row(
            config,
            preflight,
            existing[0],
            require_online=False,
        )
        if errors:
            raise Neo4jPhaseError(
                "Existing vector index differs from the locked contract: " + "; ".join(errors)
            )
    else:
        name = validate_identifier(config.vector_index.name, {config.vector_index.name})
        label = validate_identifier(config.vector_index.label, config.graph.node_types)
        property_name = validate_identifier(
            config.vector_index.property,
            {config.vector_index.property},
        )
        query = (
            f"CREATE VECTOR INDEX {name} IF NOT EXISTS "
            f"FOR (n:{label}) ON (n.{property_name}) "
            "OPTIONS {indexConfig: {"
            "`vector.dimensions`: $dimension, "
            "`vector.similarity_function`: $similarity, "
            "`vector.quantization.enabled`: $quantization_enabled, "
            "`vector.hnsw.m`: $hnsw_m, "
            "`vector.hnsw.ef_construction`: $hnsw_ef_construction"
            "}}"
        )
        store.write(
            query,
            {
                "dimension": preflight.vector_dimension,
                "similarity": config.vector_index.similarity,
                "quantization_enabled": config.vector_index.quantization_enabled,
                "hnsw_m": config.vector_index.hnsw_m,
                "hnsw_ef_construction": config.vector_index.hnsw_ef_construction,
            },
        )
    deadline = time.monotonic() + config.vector_index.online_timeout_seconds
    selected: dict[str, Any] | None = None
    while time.monotonic() < deadline:
        rows = _vector_index_rows(store)
        by_name = {row.get("name"): row for row in rows}
        selected = by_name.get(config.vector_index.name)
        if selected and selected.get("state") == "ONLINE":
            break
        time.sleep(config.vector_index.poll_interval_seconds)
    if selected is None:
        raise Neo4jPhaseError("Configured vector index was not created")
    errors = _validate_vector_index_row(
        config,
        preflight,
        selected,
        require_online=True,
    )
    if errors:
        raise Neo4jPhaseError("Vector index validation failed: " + "; ".join(errors))
    return {
        "schema_version": "1.0",
        "generated_at": utc_now_iso(),
        "status": "PASS",
        "expected_index_names": [config.vector_index.name],
        "index": _json_safe(dict(selected)),
        "elapsed_seconds": time.perf_counter() - started,
        "out_of_scope": ["idx_hanhvi", "idx_fallback"],
    }


def prepare_vector_index_migration(
    config: Neo4jConfig,
    preflight: PreflightResult,
    store: Neo4jStore,
    *,
    confirm_model_migration: bool,
) -> dict[str, Any]:
    """Drop only a dimension-stale configured index before an embedding migration.

    Node and relationship identities must already match the preflight source.  The
    operation deliberately refuses contract drift beyond ``vector.dimensions`` so
    the migration flag cannot become a general-purpose index reset.
    """

    if not confirm_model_migration:
        raise Neo4jPhaseError(
            "Embedding model migration requires --confirm-model-migration"
        )
    database_mode = assert_database_compatible(config, preflight, store)
    rows = _vector_index_rows(store)
    names = {row.get("name") for row in rows}
    unexpected = names - {config.vector_index.name}
    if unexpected:
        raise Neo4jPhaseError(
            f"Unexpected vector indexes already exist: {sorted(unexpected)}"
        )
    if not rows:
        return {
            "schema_version": "1.0",
            "generated_at": utc_now_iso(),
            "status": "NOT_REQUIRED",
            "database_mode": database_mode,
            "index_name": config.vector_index.name,
            "reason": "configured vector index is absent",
        }

    row = rows[0]
    errors = _validate_vector_index_row(
        config,
        preflight,
        row,
        require_online=False,
    )
    if not errors:
        return {
            "schema_version": "1.0",
            "generated_at": utc_now_iso(),
            "status": "NOT_REQUIRED",
            "database_mode": database_mode,
            "index_name": config.vector_index.name,
            "reason": "configured vector index already matches the embedding contract",
        }
    non_dimension_errors = [
        error for error in errors if not error.startswith("vector.dimensions expected ")
    ]
    if non_dimension_errors:
        raise Neo4jPhaseError(
            "Refusing vector-index migration with non-dimension contract drift: "
            + "; ".join(non_dimension_errors)
        )

    old_dimension = _index_config(row).get("vector.dimensions")
    name = validate_identifier(config.vector_index.name, {config.vector_index.name})
    store.write(f"DROP INDEX {name} IF EXISTS")
    if _vector_index_rows(store):
        raise Neo4jPhaseError("Configured vector index still exists after DROP INDEX")
    return {
        "schema_version": "1.0",
        "generated_at": utc_now_iso(),
        "status": "PREPARED",
        "database_mode": database_mode,
        "index_name": config.vector_index.name,
        "old_dimension": old_dimension,
        "new_dimension": preflight.vector_dimension,
        "scope": "configured_vector_index_only",
        "database_reset": False,
    }


def _json_safe(value: Any) -> Any:
    if isinstance(value, Mapping):
        return {str(key): _json_safe(item) for key, item in sorted(value.items())}
    if isinstance(value, (list, tuple)):
        return [_json_safe(item) for item in value]
    if isinstance(value, date):
        return value.isoformat()
    iso_format = getattr(value, "iso_format", None)
    if callable(iso_format):
        return iso_format()
    if isinstance(value, float):
        _validate_finite(value, "database fingerprint")
    return value


def database_content_hash(config: Neo4jConfig, store: Neo4jStore) -> str:
    digest = hashlib.sha256()
    for node_type in sorted(config.graph.node_types):
        label = validate_identifier(node_type, config.graph.node_types)
        rows = store.read(
            f"MATCH (n:{label}) "
            f"RETURN n.`{config.graph.id_property}` AS id, properties(n) AS properties "
            "ORDER BY id"
        )
        for row in rows:
            payload = {
                "kind": "node",
                "type": node_type,
                "id": row["id"],
                "properties": _json_safe(row["properties"]),
            }
            digest.update(
                json.dumps(
                    payload,
                    ensure_ascii=False,
                    sort_keys=True,
                    separators=(",", ":"),
                    allow_nan=False,
                ).encode("utf-8")
            )
            digest.update(b"\n")
    for relation_type in sorted(config.graph.relation_types):
        typed = validate_identifier(relation_type, config.graph.relation_types)
        rows = store.read(
            f"MATCH (a)-[r:{typed}]->(b) "
            f"RETURN r.`{config.graph.id_property}` AS id, "
            f"a.`{config.graph.id_property}` AS from_id, "
            f"b.`{config.graph.id_property}` AS to_id, properties(r) AS properties "
            "ORDER BY id"
        )
        for row in rows:
            payload = {
                "kind": "relationship",
                "type": relation_type,
                "id": row["id"],
                "from_id": row["from_id"],
                "to_id": row["to_id"],
                "properties": _json_safe(row["properties"]),
            }
            digest.update(
                json.dumps(
                    payload,
                    ensure_ascii=False,
                    sort_keys=True,
                    separators=(",", ":"),
                    allow_nan=False,
                ).encode("utf-8")
            )
            digest.update(b"\n")
    return digest.hexdigest()


def validate_database(
    config: Neo4jConfig,
    preflight: PreflightResult,
    taxonomy: DomainTaxonomy,
    store: Neo4jStore,
) -> dict[str, Any]:
    errors: list[str] = []
    node_rows = store.read(
        "MATCH (n) RETURN labels(n) AS labels, count(*) AS count ORDER BY labels"
    )
    actual_nodes: Counter[str] = Counter()
    for row in node_rows:
        labels = row.get("labels")
        if not isinstance(labels, list) or len(labels) != 1:
            errors.append(f"Unexpected node labels: {labels}")
            continue
        actual_nodes[labels[0]] += int(row["count"])
    if dict(actual_nodes) != preflight.node_counts:
        errors.append("Database node counts differ from the input manifest")

    relation_rows = store.read(
        "MATCH ()-[r]->() RETURN type(r) AS type, count(*) AS count ORDER BY type"
    )
    actual_relations = {row["type"]: int(row["count"]) for row in relation_rows}
    if actual_relations != preflight.relation_counts:
        errors.append("Database relationship counts differ from the input manifest")

    constraints = store.read("SHOW CONSTRAINTS YIELD name RETURN name ORDER BY name")
    actual_constraints = {row["name"] for row in constraints}
    expected_constraints = expected_constraint_names(config)
    if actual_constraints != expected_constraints:
        errors.append(
            "Constraint set mismatch: "
            f"expected {sorted(expected_constraints)}, found {sorted(actual_constraints)}"
        )

    indexes = _vector_index_rows(store)
    if {row.get("name") for row in indexes} != {config.vector_index.name}:
        errors.append("Vector index set differs from the locked singleton")
    elif indexes:
        errors.extend(
            _validate_vector_index_row(
                config,
                preflight,
                indexes[0],
                require_online=True,
            )
        )

    label = validate_identifier(config.vector_index.label, config.graph.node_types)
    property_name = validate_identifier(
        config.vector_index.property,
        {config.vector_index.property},
    )
    embedding_profile = store.read(
        f"MATCH (n:{label}) WHERE n.{property_name} IS NOT NULL "
        f"RETURN count(n) AS count, min(size(n.{property_name})) AS min_dimension, "
        f"max(size(n.{property_name})) AS max_dimension"
    )[0]
    expected_versions = preflight.node_counts[config.graph.version_node_type]
    if embedding_profile.get("count") != expected_versions:
        errors.append("Not every version node has an embedding")
    if {
        embedding_profile.get("min_dimension"),
        embedding_profile.get("max_dimension"),
    } != {preflight.vector_dimension}:
        errors.append("Stored embedding dimensions are inconsistent")

    date_type_rows = store.read(
        f"MATCH (n:{label}) WHERE n[$effective_from_property] IS NOT NULL "
        "RETURN DISTINCT valueType(n[$effective_from_property]) AS value_type",
        {"effective_from_property": config.property_roles.effective_from},
    )
    if any(not str(row.get("value_type", "")).startswith("DATE") for row in date_type_rows):
        errors.append("Effective dates are not stored as native Neo4j DATE values")

    domain_samples: dict[str, str | None] = {}
    for domain in taxonomy.label_ids:
        rows = store.read(
            f"MATCH (n:{label}) "
            "WHERE $domain IN coalesce(n[$domain_property], []) "
            "RETURN n[$id_property] AS id ORDER BY id LIMIT 1",
            {
                "domain": domain,
                "domain_property": config.property_roles.domain_labels,
                "id_property": config.property_roles.node_id,
            },
        )
        domain_samples[domain] = rows[0]["id"] if rows else None
        if not rows:
            errors.append(f"No retrievable version sample for taxonomy label {domain}")

    positive_vector = next(iter(preflight.query_vectors.values()))
    positive = store.read(
        "CALL db.index.vector.queryNodes($name, 1, $embedding) "
        "YIELD node, score RETURN node[$id_property] AS id, score",
        {
            "name": config.vector_index.name,
            "embedding": positive_vector,
            "id_property": config.property_roles.node_id,
        },
    )
    if not positive:
        errors.append("Positive vector-index query returned no result")
    dimension_negative_pass = False
    try:
        store.read(
            "CALL db.index.vector.queryNodes($name, 1, $embedding) "
            "YIELD node, score RETURN node[$id_property] AS id, score",
            {
                "name": config.vector_index.name,
                "embedding": positive_vector[:-1],
                "id_property": config.property_roles.node_id,
            },
        )
    except Neo4jPhaseError:
        dimension_negative_pass = True
    if not dimension_negative_pass:
        errors.append("Database did not reject the wrong query-vector dimension")

    content_hash = database_content_hash(config, store)
    return {
        "schema_version": "1.0",
        "generated_at": utc_now_iso(),
        "status": "PASS" if not errors else "FAIL",
        "errors": errors,
        "node_counts": dict(actual_nodes),
        "relationship_counts": actual_relations,
        "constraints": sorted(actual_constraints),
        "vector_indexes": [_json_safe(row) for row in indexes],
        "embedding_profile": embedding_profile,
        "domain_samples": domain_samples,
        "dimension_negative_pass": dimension_negative_pass,
        "database_content_hash": content_hash,
    }


def reset_neo4j_volume(config: Neo4jConfig, *, confirm_reset: bool) -> dict[str, Any]:
    if not confirm_reset:
        raise Neo4jPhaseError("Volume reset requires --confirm-reset")
    inspect = _run_command(
        ["docker", "volume", "inspect", config.docker.volume_name],
        timeout=30,
    )
    if inspect.returncode != 0:
        return {"status": "NOT_FOUND", "volume": config.docker.volume_name}
    values = json.loads(inspect.stdout)
    if not isinstance(values, list) or len(values) != 1:
        raise Neo4jPhaseError("Docker returned ambiguous volume metadata")
    labels = values[0].get("Labels") or {}
    if (
        labels.get("com.docker.compose.project") != config.docker.compose_project
        or labels.get("com.docker.compose.volume") != config.docker.volume_name
    ):
        raise Neo4jPhaseError("Refusing to remove a volume outside the configured Compose project")
    compose_path = PROJECT_ROOT / "poc" / "neo4j" / "docker-compose.poc.yml"
    down = _run_command(
        [
            "docker",
            "compose",
            "-f",
            str(compose_path),
            "-p",
            config.docker.compose_project,
            "down",
        ],
        timeout=120,
    )
    if down.returncode != 0:
        raise Neo4jPhaseError(f"Could not stop the Phase 6 Compose project: {down.stderr}")
    remove = _run_command(
        ["docker", "volume", "rm", config.docker.volume_name],
        timeout=60,
    )
    if remove.returncode != 0:
        raise Neo4jPhaseError(f"Could not remove the Phase 6 volume: {remove.stderr}")
    return {
        "status": "REMOVED",
        "volume": config.docker.volume_name,
        "recoverable": False,
    }


class Neo4jRetriever:
    def __init__(
        self,
        config: Neo4jConfig,
        embedding_config: EmbeddingConfig,
        taxonomy: DomainTaxonomy,
        preflight: PreflightResult,
        store: Neo4jStore,
    ) -> None:
        self.config = config
        self.embedding_config = embedding_config
        self.taxonomy = taxonomy
        self.preflight = preflight
        self.store = store
        self.raw_text_by_owner = load_owner_raw_text()

    def retrieve_ann_shadow(
        self,
        request: RetrievalRequest,
        *,
        candidate_k: int,
    ) -> list[RetrievalHit]:
        if request.domain not in set(self.taxonomy.label_ids):
            raise Neo4jPhaseError(f"Retrieval domain is outside the taxonomy: {request.domain}")
        if request.top_k != self.config.retrieval.top_k:
            raise Neo4jPhaseError("Retrieval top_k differs from the locked Phase 6 contract")
        if candidate_k not in set(self.config.retrieval.candidate_k):
            raise Neo4jPhaseError("candidate_k is outside the configured sweep")
        vector = _validate_vector(
            list(request.embedding),
            dimension=self.preflight.vector_dimension,
            norm_min=self.embedding_config.thresholds.norm_min,
            norm_max=self.embedding_config.thresholds.norm_max,
            context="retrieval request",
        )
        hierarchy = validate_identifier(
            self.config.graph.hierarchy_relation,
            self.config.graph.relation_types,
        )
        version_relation = validate_identifier(
            self.config.graph.version_relation,
            self.config.graph.relation_types,
        )
        clause = validate_identifier(
            self.config.graph.clause_node_type,
            self.config.graph.node_types,
        )
        article = validate_identifier(
            self.config.graph.article_node_type,
            self.config.graph.node_types,
        )
        roles = self.config.property_roles
        query = (
            "CALL db.index.vector.queryNodes($index_name, $candidate_k, $embedding) "
            "YIELD node AS pb, score "
            "WHERE $domain IN coalesce(pb[$domain_property], []) "
            "AND ("
            "($as_of_date IS NULL "
            " AND NOT pb[$temporal_status_property] IN $undated_excluded_statuses) "
            "OR "
            "($as_of_date IS NOT NULL "
            " AND pb[$temporal_status_property] = $dated_required_status "
            " AND pb[$effective_from_property] IS NOT NULL "
            " AND pb[$effective_from_property] <= $as_of_date "
            " AND (pb[$effective_to_property] IS NULL "
            "      OR $as_of_date < pb[$effective_to_property]))"
            ") "
            f"MATCH (owner)-[:{version_relation}]->(pb) "
            f"OPTIONAL MATCH (owner:{clause})-[:{hierarchy}]->(parent:{article}) "
            f"WITH pb, owner, score, "
            f"CASE WHEN owner:{article} THEN owner ELSE parent END AS dieu "
            "WHERE dieu IS NOT NULL "
            "RETURN dieu[$id_property] AS dieu_id, owner[$id_property] AS owner_id, "
            "pb[$id_property] AS version_id, "
            "pb[$source_document_property] AS source_doc_name, score "
            "ORDER BY score DESC, dieu_id, version_id"
        )
        rows = self.store.read(
            query,
            {
                "index_name": self.config.vector_index.name,
                "candidate_k": candidate_k,
                "embedding": vector,
                "domain": request.domain,
                "as_of_date": request.as_of_date,
                "domain_property": roles.domain_labels,
                "temporal_status_property": roles.temporal_status,
                "effective_from_property": roles.effective_from,
                "effective_to_property": roles.effective_to,
                "source_document_property": roles.source_document,
                "id_property": roles.node_id,
                "undated_excluded_statuses": self.config.retrieval.undated_excluded_statuses,
                "dated_required_status": self.config.retrieval.dated_required_status,
            },
        )
        best: dict[str, RetrievalHit] = {}
        hits = [
            RetrievalHit(
                dieu_id=row["dieu_id"],
                owner_id=row["owner_id"],
                version_id=row["version_id"],
                source_doc_name=row["source_doc_name"],
                score=float(row["score"]),
            )
            for row in rows
        ]
        for hit in sorted(hits, key=hit_sort_key):
            best.setdefault(hit.dieu_id, hit)
        return sorted(best.values(), key=hit_sort_key)[: request.top_k]

    def retrieve_exact(self, request: RetrievalRequest) -> list[RetrievalHit]:
        """Exact Neo4j cosine oracle after domain and temporal eligibility filtering."""

        if request.domain not in set(self.taxonomy.label_ids):
            raise Neo4jPhaseError(
                f"Retrieval domain is outside the taxonomy: {request.domain}"
            )
        if request.top_k != self.config.retrieval.top_k:
            raise Neo4jPhaseError(
                "Retrieval top_k differs from the locked Phase 6 contract"
            )
        vector = _validate_vector(
            list(request.embedding),
            dimension=self.preflight.vector_dimension,
            norm_min=self.embedding_config.thresholds.norm_min,
            norm_max=self.embedding_config.thresholds.norm_max,
            context="retrieval request",
        )
        hierarchy = validate_identifier(
            self.config.graph.hierarchy_relation,
            self.config.graph.relation_types,
        )
        version_relation = validate_identifier(
            self.config.graph.version_relation,
            self.config.graph.relation_types,
        )
        clause = validate_identifier(
            self.config.graph.clause_node_type,
            self.config.graph.node_types,
        )
        article = validate_identifier(
            self.config.graph.article_node_type,
            self.config.graph.node_types,
        )
        version = validate_identifier(
            self.config.graph.version_node_type,
            self.config.graph.node_types,
        )
        roles = self.config.property_roles
        rows = self.store.read(
            f"MATCH (pb:{version}) "
            "WHERE $domain IN coalesce(pb[$domain_property], []) "
            "AND ("
            "($as_of_date IS NULL "
            " AND NOT pb[$temporal_status_property] IN $undated_excluded_statuses) "
            "OR "
            "($as_of_date IS NOT NULL "
            " AND pb[$temporal_status_property] = $dated_required_status "
            " AND pb[$effective_from_property] IS NOT NULL "
            " AND pb[$effective_from_property] <= $as_of_date "
            " AND (pb[$effective_to_property] IS NULL "
            "      OR $as_of_date < pb[$effective_to_property]))"
            ") "
            f"MATCH (owner)-[:{version_relation}]->(pb) "
            f"OPTIONAL MATCH (owner:{clause})-[:{hierarchy}]->(parent:{article}) "
            f"WITH pb, owner, CASE WHEN owner:{article} THEN owner ELSE parent END AS dieu "
            "WHERE dieu IS NOT NULL "
            "WITH pb, owner, dieu, "
            "vector.similarity.cosine(pb[$embedding_property], $embedding) AS score "
            "RETURN dieu[$id_property] AS dieu_id, owner[$id_property] AS owner_id, "
            "pb[$id_property] AS version_id, "
            "pb[$source_document_property] AS source_doc_name, score "
            "ORDER BY score DESC, dieu_id, version_id",
            {
                "embedding": vector,
                "embedding_property": self.config.vector_index.property,
                "domain": request.domain,
                "as_of_date": request.as_of_date,
                "domain_property": roles.domain_labels,
                "temporal_status_property": roles.temporal_status,
                "effective_from_property": roles.effective_from,
                "effective_to_property": roles.effective_to,
                "source_document_property": roles.source_document,
                "id_property": roles.node_id,
                "undated_excluded_statuses": self.config.retrieval.undated_excluded_statuses,
                "dated_required_status": self.config.retrieval.dated_required_status,
            },
        )
        dense_rank = [
            row["version_id"]
            for row in sorted(rows, key=lambda item: (-float(item["score"]), item["version_id"]))
        ]
        lexical_corpus = {
            row["version_id"]: self.raw_text_by_owner.get(row["owner_id"], "") for row in rows
        }
        lexical_rank = bm25_rank(request.query_text, lexical_corpus)
        fused_scores = reciprocal_rank_fusion(
            dense_rank, lexical_rank, weights=[1.0, LEXICAL_RRF_WEIGHT]
        )
        best: dict[str, RetrievalHit] = {}
        for row in rows:
            hit = RetrievalHit(
                dieu_id=row["dieu_id"],
                owner_id=row["owner_id"],
                version_id=row["version_id"],
                source_doc_name=row["source_doc_name"],
                score=fused_scores[row["version_id"]],
            )
            current = best.get(hit.dieu_id)
            if current is None or hit_sort_key(hit) < hit_sort_key(current):
                best[hit.dieu_id] = hit
        return sorted(best.values(), key=hit_sort_key)[: request.top_k]

    def expand(
        self,
        seed_hits: Sequence[RetrievalHit],
        *,
        as_of_date: date | None,
    ) -> ExpansionResult:
        seed_ids = sorted({row.dieu_id for row in seed_hits})
        if not seed_ids:
            return ExpansionResult([], [], [], [], [], [], False)
        article = validate_identifier(
            self.config.graph.article_node_type,
            self.config.graph.node_types,
        )
        document = validate_identifier(
            self.config.graph.document_node_type,
            self.config.graph.node_types,
        )
        point = validate_identifier(
            self.config.graph.point_node_type,
            self.config.graph.node_types,
        )
        clause = validate_identifier(
            self.config.graph.clause_node_type,
            self.config.graph.node_types,
        )
        hierarchy = validate_identifier(
            self.config.graph.hierarchy_relation,
            self.config.graph.relation_types,
        )
        version_relation = validate_identifier(
            self.config.graph.version_relation,
            self.config.graph.relation_types,
        )
        depth = self.config.expansion.hierarchy_depth
        roles = self.config.property_roles
        hierarchy_rows = self.store.read(
            f"MATCH (seed:{article}) WHERE seed[$id_property] IN $seed_ids "
            f"OPTIONAL MATCH (descendant)-[:{hierarchy}*1..{depth}]->(seed) "
            "WITH seed, collect(DISTINCT seed) + collect(DISTINCT descendant) AS nodes "
            "UNWIND nodes AS node WITH seed, node WHERE node IS NOT NULL "
            "WITH node, min(seed[$id_property]) AS seed_id "
            "RETURN seed_id, node[$id_property] AS id, properties(node) AS properties "
            "ORDER BY id LIMIT $limit",
            {
                "seed_ids": seed_ids,
                "id_property": roles.node_id,
                "limit": self.config.expansion.max_hierarchy_nodes + 1,
            },
        )
        _enforce_limit(
            hierarchy_rows,
            self.config.expansion.max_hierarchy_nodes,
            "hierarchy nodes",
        )
        provision_ids = [row["id"] for row in hierarchy_rows]
        direct_edges = self.store.read(
            "MATCH (node)-[edge]-(other) "
            "WHERE node[$id_property] IN $node_ids AND type(edge) IN $relation_types "
            "WITH edge, collect(DISTINCT node[$id_property]) AS via_node_ids "
            "RETURN edge[$relationship_id_property] AS id, type(edge) AS type, "
            "startNode(edge)[$id_property] AS from_id, "
            "endNode(edge)[$id_property] AS to_id, via_node_ids, "
            "properties(edge) AS properties "
            "ORDER BY id LIMIT $limit",
            {
                "node_ids": provision_ids,
                "relation_types": self.config.expansion.legal_relation_types,
                "id_property": roles.node_id,
                "relationship_id_property": roles.relationship_id,
                "limit": self.config.expansion.max_direct_legal_edges + 1,
            },
        )
        _enforce_limit(
            direct_edges,
            self.config.expansion.max_direct_legal_edges,
            "direct legal edges",
        )
        bridge_edges = self.store.read(
            f"MATCH (seed:{article})-[:{hierarchy}]->(source:{document}) "
            "WHERE seed[$id_property] IN $seed_ids "
            f"MATCH (source)-[edge]->(target:{document}) "
            "WHERE type(edge) IN $relation_types "
            "WITH edge, min(seed[$id_property]) AS seed_id, source, target "
            "RETURN edge[$relationship_id_property] AS id, type(edge) AS type, "
            "source[$id_property] AS from_id, target[$id_property] AS to_id, "
            "seed_id, "
            "properties(edge) AS properties "
            "ORDER BY id LIMIT $limit",
            {
                "seed_ids": seed_ids,
                "relation_types": self.config.expansion.document_bridge_relation_types,
                "id_property": roles.node_id,
                "relationship_id_property": roles.relationship_id,
                "limit": self.config.expansion.max_document_bridge_edges + 1,
            },
        )
        _enforce_limit(
            bridge_edges,
            self.config.expansion.max_document_bridge_edges,
            "document bridge edges",
        )
        edge_by_id = {
            row["id"]: {
                **row,
                "properties": decode_properties(
                    row["properties"],
                    suffix=self.config.properties.structured_suffix,
                ),
            }
            for row in [*direct_edges, *bridge_edges]
        }
        seed_by_provision = {row["id"]: row["seed_id"] for row in hierarchy_rows}
        paths: list[dict[str, Any]] = []
        for row in direct_edges:
            for via_node_id in sorted(row.get("via_node_ids", [])):
                seed_id = seed_by_provision.get(via_node_id)
                if seed_id is None:
                    raise Neo4jPhaseError(
                        f"Expansion edge has no hierarchy seed: {row['id']}"
                    )
                other_id = (
                    row["to_id"] if row["from_id"] == via_node_id else row["from_id"]
                )
                node_ids = [seed_id]
                if via_node_id != seed_id:
                    node_ids.append(via_node_id)
                node_ids.append(other_id)
                paths.append(
                    {
                        "kind": "direct_legal",
                        "seed_id": seed_id,
                        "node_ids": node_ids,
                        "edge_id": row["id"],
                        "edge_type": row["type"],
                        "direction": (
                            "outgoing"
                            if row["from_id"] == via_node_id
                            else "incoming"
                        ),
                    }
                )
        for row in bridge_edges:
            paths.append(
                {
                    "kind": "document_bridge",
                    "seed_id": row["seed_id"],
                    "node_ids": [row["seed_id"], row["from_id"], row["to_id"]],
                    "edge_id": row["id"],
                    "edge_type": row["type"],
                    "direction": "outgoing",
                }
            )
        paths.sort(
            key=lambda row: (
                row["kind"],
                row["seed_id"],
                row["edge_id"],
                row["direction"],
                row["node_ids"],
            )
        )
        endpoint_ids = {
            value
            for row in edge_by_id.values()
            for value in (row["from_id"], row["to_id"])
        }
        expanded_ids = set(provision_ids) | endpoint_ids
        node_rows = self.store.read(
            "MATCH (node) WHERE node[$id_property] IN $node_ids "
            "RETURN node[$id_property] AS id, labels(node) AS labels, "
            "properties(node) AS properties "
            "ORDER BY id",
            {"node_ids": sorted(expanded_ids), "id_property": roles.node_id},
        )
        node_by_id = {
            row["id"]: {
                "id": row["id"],
                "labels": row["labels"],
                "properties": decode_properties(
                    row["properties"],
                    suffix=self.config.properties.structured_suffix,
                ),
            }
            for row in node_rows
        }
        point_ids = [
            node_id
            for node_id, row in node_by_id.items()
            if self.config.graph.point_node_type in row["labels"]
        ]
        point_owner_rows = self.store.read(
            f"MATCH (point:{point})-[:{hierarchy}]->(owner:{clause}) "
            "WHERE point[$id_property] IN $point_ids "
            "RETURN point[$id_property] AS point_id, "
            "owner[$id_property] AS owner_id ORDER BY point_id",
            {"point_ids": point_ids, "id_property": roles.node_id},
        )
        point_owners = {row["point_id"]: row["owner_id"] for row in point_owner_rows}
        owner_ids: set[str] = set()
        for node_id, row in node_by_id.items():
            labels = set(row["labels"])
            if (
                self.config.graph.article_node_type in labels
                or self.config.graph.clause_node_type in labels
            ):
                owner_ids.add(node_id)
            elif self.config.graph.point_node_type in labels and node_id in point_owners:
                owner_ids.add(point_owners[node_id])
        version_rows = self.store.read(
            "UNWIND $owner_ids AS owner_id "
            f"MATCH (owner)-[:{version_relation}]->(pb) "
            "WHERE owner[$id_property] = owner_id AND ("
            "($as_of_date IS NULL "
            " AND NOT pb[$temporal_status_property] IN $undated_excluded_statuses) "
            "OR "
            "($as_of_date IS NOT NULL "
            " AND pb[$temporal_status_property] = $dated_required_status "
            " AND pb[$effective_from_property] IS NOT NULL "
            " AND pb[$effective_from_property] <= $as_of_date "
            " AND (pb[$effective_to_property] IS NULL "
            "      OR $as_of_date < pb[$effective_to_property]))"
            ") "
            "RETURN owner[$id_property] AS owner_id, "
            "pb[$id_property] AS version_id, "
            "properties(pb) AS properties "
            "ORDER BY owner_id, version_id",
            {
                "owner_ids": sorted(owner_ids),
                "as_of_date": as_of_date,
                "id_property": roles.node_id,
                "temporal_status_property": roles.temporal_status,
                "effective_from_property": roles.effective_from,
                "effective_to_property": roles.effective_to,
                "undated_excluded_statuses": self.config.retrieval.undated_excluded_statuses,
                "dated_required_status": self.config.retrieval.dated_required_status,
            },
        )
        versions_by_owner: dict[str, list[dict[str, Any]]] = defaultdict(list)
        resolved_versions: list[dict[str, Any]] = []
        for row in version_rows:
            decoded = {
                "owner_id": row["owner_id"],
                "version_id": row["version_id"],
                "properties": decode_properties(
                    row["properties"],
                    suffix=self.config.properties.structured_suffix,
                ),
            }
            versions_by_owner[row["owner_id"]].append(decoded)
            resolved_versions.append(decoded)
        temporal_ambiguities = []
        seed_provision_prefixes = {
            hit.dieu_id if hasattr(hit, "dieu_id") and hit.dieu_id else hit.owner_id
            for hit in seed_hits
        }
        seed_owner_ids = {hit.owner_id for hit in seed_hits}
        for path in paths:
            node_ids = path["node_ids"]
            if path["kind"] == "direct_legal" and len(node_ids) == 3:
                via_owner = point_owners.get(node_ids[1], node_ids[1])
                if via_owner not in seed_owner_ids:
                    continue
            seed_provision_prefixes.update(node_ids)
        for owner_id in sorted(owner_ids):
            matches = versions_by_owner.get(owner_id, [])
            if as_of_date is not None and len(matches) != 1:
                if not matches:
                    has_family_match = any(
                        (oid.startswith(f"khoan:{owner_id}") or owner_id.startswith(f"khoan:{oid}") or oid in owner_id or owner_id in oid)
                        for oid, m in versions_by_owner.items()
                        if m
                    )
                    if has_family_match:
                        continue
                    # Only flag gap if owner_id is directly related to a seed hit provision
                    is_seed_related = any(
                        p_prefix in owner_id or owner_id in p_prefix
                        for p_prefix in seed_provision_prefixes
                    )
                    if not is_seed_related:
                        continue
                temporal_ambiguities.append(
                    f"{owner_id}:{'gap' if not matches else 'overlap'}"
                )
            elif as_of_date is None and len(matches) > 1:
                temporal_ambiguities.append(f"{owner_id}:undated_multi")

        total_nodes = len(set(node_by_id) | {row["version_id"] for row in resolved_versions})
        if total_nodes > self.config.expansion.max_expanded_nodes:
            raise Neo4jExpansionLimitError(
                "EXPANSION_LIMIT: expanded nodes exceed "
                f"{self.config.expansion.max_expanded_nodes}"
            )
        return ExpansionResult(
            seed_hits=list(seed_hits),
            paths=paths,
            nodes=[node_by_id[key] for key in sorted(node_by_id)],
            edges=[edge_by_id[key] for key in sorted(edge_by_id)],
            resolved_versions=resolved_versions,
            temporal_ambiguities=temporal_ambiguities,
            overflow=False,
        )


def _enforce_limit(rows: Sequence[Any], maximum: int, description: str) -> None:
    if len(rows) > maximum:
        raise Neo4jExpansionLimitError(
            f"EXPANSION_LIMIT: {description} exceed configured maximum {maximum}"
        )


def _request_for_query(
    query: RetrievalQuery,
    vector: Sequence[float],
    config: Neo4jConfig,
) -> RetrievalRequest:
    return RetrievalRequest(
        embedding=vector,
        query_text=query.text,
        domain=query.domain,
        as_of_date=date.fromisoformat(query.as_of_date) if query.as_of_date else None,
        top_k=config.retrieval.top_k,
    )


def _percentile(values: Sequence[float], percentile: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    index = max(0, math.ceil(percentile * len(ordered)) - 1)
    return float(ordered[index])


def _retrieval_metrics(
    queries: Sequence[RetrievalQuery],
    result_rows: Sequence[dict[str, Any]],
    exact_results: Mapping[str, list[dict[str, Any]]],
) -> dict[str, Any]:
    row_by_id = {row["query_id"]: row for row in result_rows}
    hits = 0
    dated_failures: list[str] = []
    exact_recalls: list[float] = []
    per_domain: dict[str, Counter[str]] = defaultdict(Counter)
    latencies: list[float] = []
    for query in queries:
        row = row_by_id[query.query_id]
        results = row["results"]
        result_dieu = {item["dieu_id"] for item in results}
        expected_hit = query.expected_dieu_id in result_dieu
        hits += int(expected_hit)
        per_domain[query.domain]["total"] += 1
        per_domain[query.domain]["hits"] += int(expected_hit)
        if query.as_of_date is not None:
            match = next(
                (item for item in results if item["dieu_id"] == query.expected_dieu_id),
                None,
            )
            if not match or match["version_id"] != query.expected_version_id:
                dated_failures.append(query.query_id)
        exact_set = {item["dieu_id"] for item in exact_results[query.query_id]}
        exact_recalls.append(len(result_dieu & exact_set) / len(exact_set) if exact_set else 1.0)
        latencies.append(float(row["latency_seconds"]))
    return {
        "selected_queries": len(queries),
        "hits_at_5": hits,
        "dated_version_failures": dated_failures,
        "mean_ann_exact_recall_at_5": statistics.fmean(exact_recalls) if exact_recalls else 0.0,
        "per_domain": {
            domain: {
                "hits": counts["hits"],
                "total": counts["total"],
                "recall_at_5": counts["hits"] / counts["total"],
            }
            for domain, counts in sorted(per_domain.items())
        },
        "latency_seconds": {
            "p50": _percentile(latencies, 0.50),
            "p95": _percentile(latencies, 0.95),
            "max": max(latencies, default=0.0),
        },
    }


def evaluate_authoritative_retrieval(
    config: Neo4jConfig,
    retrieval_gold: RetrievalQuerySet,
    preflight: PreflightResult,
    local_retriever: LocalExactRetriever,
    neo4j_retriever: Neo4jRetriever,
    *,
    split: Literal["dev", "test"],
    dev_report: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Evaluate dev first, then permit one sealed split under the frozen dev contract."""

    if split == "test":
        if dev_report is None or dev_report.get("status") != "PASS":
            raise Neo4jPhaseError("Sealed retrieval requires a passing frozen dev report")
        if dev_report.get("backend") != config.retrieval.authoritative_backend:
            raise Neo4jPhaseError("Sealed retrieval dev backend drifted")
        if (
            dev_report.get("local_manifest_hash")
            != local_retriever.validation["manifest_hash"]
        ):
            raise Neo4jPhaseError("Sealed retrieval local artifact drifted after dev")
        if dev_report.get("config_rule_version") != config.rule_version:
            raise Neo4jPhaseError("Sealed retrieval config drifted after dev")
        if dev_report.get("sealed_test_execution_count") != 0:
            raise Neo4jPhaseError("Sealed retrieval dev report has an invalid execution count")

    selected = [query for query in retrieval_gold.queries if query.split == split]
    rows = _execute_authoritative_queries(
        config,
        selected,
        preflight,
        local_retriever,
        neo4j_retriever,
    )
    selected_metrics = _authoritative_metrics(
        selected,
        rows,
        preflight.exact_results,
    )
    errors: list[str] = []
    if split == "dev":
        if selected_metrics["hits_at_5"] != len(selected):
            errors.append("Authoritative dev retrieval did not hit every expected article")
        if selected_metrics["dated_version_failures"]:
            errors.append("Authoritative dev retrieval selected a wrong dated version")
        if (
            selected_metrics["minimum_phase5_exact_recall_at_5"]
            < config.retrieval.minimum_phase5_exact_recall_at_5
        ):
            errors.append("Authoritative dev retrieval drifted from Phase 5 exact")
        if (
            selected_metrics["minimum_neo4j_exact_recall_at_5"]
            < config.retrieval.minimum_neo4j_exact_recall_at_5
        ):
            errors.append("Authoritative dev retrieval drifted from Neo4j exact")
        if (
            selected_metrics["latency_seconds"]["p95"]
            > config.retrieval.local_exact.retrieval_p95_max_seconds
        ):
            errors.append("Authoritative dev retrieval p95 exceeded its configured gate")
        result_rows = rows
        metrics = selected_metrics
        sealed_count = 0
        status = "PASS" if not errors else "FAIL"
    else:
        dev_rows = list(dev_report.get("queries", [])) if dev_report is not None else []
        row_by_id = {
            row["query_id"]: row
            for row in [*dev_rows, *rows]
            if isinstance(row, dict) and isinstance(row.get("query_id"), str)
        }
        all_queries = list(retrieval_gold.queries)
        if set(row_by_id) != {query.query_id for query in all_queries}:
            raise Neo4jPhaseError("Sealed retrieval cannot reconstruct the full query set")
        result_rows = [row_by_id[query.query_id] for query in all_queries]
        metrics = _authoritative_metrics(
            all_queries,
            result_rows,
            preflight.exact_results,
        )
        if metrics["hits_at_5"] < config.retrieval.minimum_hits:
            errors.append("Overall authoritative retrieval hit gate failed")
        for domain, counts in metrics["per_domain"].items():
            if counts["hits"] < config.retrieval.minimum_hits_per_domain:
                errors.append(f"Per-domain authoritative retrieval gate failed: {domain}")
        if metrics["dated_version_failures"]:
            errors.append("At least one dated authoritative query selected a wrong version")
        if (
            metrics["minimum_phase5_exact_recall_at_5"]
            < config.retrieval.minimum_phase5_exact_recall_at_5
        ):
            errors.append("Authoritative retrieval drifted from Phase 5 exact")
        if (
            metrics["minimum_neo4j_exact_recall_at_5"]
            < config.retrieval.minimum_neo4j_exact_recall_at_5
        ):
            errors.append("Authoritative retrieval drifted from Neo4j exact")
        sealed_count = config.retrieval.sealed_execution_limit
        status = "TECHNICAL_PASS" if not errors else "FAIL"
    report = {
        "schema_version": "1.0",
        "generated_at": utc_now_iso(),
        "status": status,
        "backend_role": "authoritative",
        "backend": config.retrieval.authoritative_backend,
        "conformance_oracle": config.retrieval.conformance_oracle,
        "config_rule_version": config.rule_version,
        "local_manifest_hash": local_retriever.validation["manifest_hash"],
        "split": split,
        "sealed_test_execution_count": sealed_count,
        "sealed_test_used_for_tuning": False,
        "metrics": metrics,
        "queries": sorted(result_rows, key=lambda row: row["query_id"]),
        "errors": errors,
        "independent_legal_signoff": False,
    }
    if split == "dev":
        report["dev_contract_hash"] = canonical_json_hash(
            {
                "backend": report["backend"],
                "config_rule_version": config.rule_version,
                "local_manifest_hash": report["local_manifest_hash"],
                "queries": report["queries"],
            }
        )
    elif dev_report is not None:
        report["dev_contract_hash"] = dev_report.get("dev_contract_hash")
    return report


def evaluate_exposed_authoritative_regression(
    config: Neo4jConfig,
    retrieval_gold: RetrievalQuerySet,
    preflight: PreflightResult,
    local_retriever: LocalExactRetriever,
    neo4j_retriever: Neo4jRetriever,
) -> dict[str, Any]:
    """Re-run all already-exposed queries after a model/index migration.

    This deliberately does not increment or impersonate the one-shot sealed
    gate.  Fresh model-selection evidence must come from a separately frozen
    comparison; this function only checks that the promoted artefacts still
    agree with the exact Neo4j oracle and retain expected dated versions.
    """

    selected = list(retrieval_gold.queries)
    rows = _execute_authoritative_queries(
        config,
        selected,
        preflight,
        local_retriever,
        neo4j_retriever,
    )
    metrics = _authoritative_metrics(selected, rows, preflight.exact_results)
    errors: list[str] = []
    if metrics["hits_at_5"] != len(selected):
        errors.append("Exposed regression did not hit every expected article")
    if metrics["dated_version_failures"]:
        errors.append("Exposed regression selected a wrong dated version")
    if (
        metrics["minimum_phase5_exact_recall_at_5"]
        < config.retrieval.minimum_phase5_exact_recall_at_5
    ):
        errors.append("Exposed regression drifted from Phase 5 exact")
    if (
        metrics["minimum_neo4j_exact_recall_at_5"]
        < config.retrieval.minimum_neo4j_exact_recall_at_5
    ):
        errors.append("Exposed regression drifted from Neo4j exact")
    return {
        "schema_version": "1.0",
        "generated_at": utc_now_iso(),
        "status": "PASS" if not errors else "FAIL",
        "backend_role": "authoritative",
        "backend": config.retrieval.authoritative_backend,
        "conformance_oracle": config.retrieval.conformance_oracle,
        "config_rule_version": config.rule_version,
        "local_manifest_hash": local_retriever.validation["manifest_hash"],
        "split": "all_exposed_regression",
        "evaluation_role": "post_promotion_exposed_regression",
        "fresh_sealed_execution": False,
        "sealed_test_execution_count": 0,
        "sealed_test_used_for_tuning": False,
        "metrics": metrics,
        "queries": sorted(rows, key=lambda row: row["query_id"]),
        "errors": errors,
        "independent_legal_signoff": False,
    }


def _execute_authoritative_queries(
    config: Neo4jConfig,
    queries: Sequence[RetrievalQuery],
    preflight: PreflightResult,
    local_retriever: LocalExactRetriever,
    neo4j_retriever: Neo4jRetriever,
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for query in queries:
        request = _request_for_query(
            query,
            preflight.query_vectors[query.query_id],
            config,
        )
        started = time.perf_counter()
        local_hits = local_retriever.retrieve(request)
        latency = time.perf_counter() - started
        oracle_hits = neo4j_retriever.retrieve_exact(request)
        rows.append(
            {
                "query_id": query.query_id,
                "split": query.split,
                "domain": query.domain,
                "as_of_date": query.as_of_date,
                "latency_seconds": latency,
                "results": hits_as_rows(local_hits),
                "oracle_results": hits_as_rows(oracle_hits),
            }
        )
    return rows


def _authoritative_metrics(
    queries: Sequence[RetrievalQuery],
    result_rows: Sequence[dict[str, Any]],
    phase5_results: Mapping[str, list[dict[str, Any]]],
) -> dict[str, Any]:
    base = _retrieval_metrics(queries, result_rows, phase5_results)
    row_by_id = {row["query_id"]: row for row in result_rows}
    phase5_recalls: list[float] = []
    oracle_recalls: list[float] = []
    for query in queries:
        row = row_by_id[query.query_id]
        authoritative = {item["dieu_id"] for item in row["results"]}
        phase5 = {item["dieu_id"] for item in phase5_results[query.query_id]}
        oracle = {item["dieu_id"] for item in row["oracle_results"]}
        phase5_recalls.append(
            len(authoritative & phase5) / len(phase5) if phase5 else 1.0
        )
        oracle_recalls.append(
            len(authoritative & oracle) / len(oracle) if oracle else 1.0
        )
        row["phase5_exact_recall_at_5"] = phase5_recalls[-1]
        row["neo4j_exact_recall_at_5"] = oracle_recalls[-1]
    base["mean_phase5_exact_recall_at_5"] = (
        statistics.fmean(phase5_recalls) if phase5_recalls else 0.0
    )
    base["minimum_phase5_exact_recall_at_5"] = min(
        phase5_recalls,
        default=0.0,
    )
    base["mean_neo4j_exact_recall_at_5"] = (
        statistics.fmean(oracle_recalls) if oracle_recalls else 0.0
    )
    base["minimum_neo4j_exact_recall_at_5"] = min(
        oracle_recalls,
        default=0.0,
    )
    base.pop("mean_ann_exact_recall_at_5", None)
    return base


def evaluate_ann_shadow(
    config: Neo4jConfig,
    retrieval_gold: RetrievalQuerySet,
    preflight: PreflightResult,
    retriever: Neo4jRetriever,
    *,
    split: Literal["dev", "test", "all"],
) -> dict[str, Any]:
    selected = [
        query
        for query in retrieval_gold.queries
        if split == "all" or query.split == split
    ]
    sweeps: list[dict[str, Any]] = []
    for candidate_k in config.retrieval.candidate_k:
        rows = _execute_retrieval_queries(
            config,
            selected,
            preflight,
            retriever,
            candidate_k,
        )
        sweeps.append(
            {
                "candidate_k": candidate_k,
                "metrics": _retrieval_metrics(
                    selected,
                    rows,
                    preflight.exact_results,
                ),
            }
        )
    return {
        "schema_version": "1.0",
        "generated_at": utc_now_iso(),
        "status": "PASS",
        "backend_role": "shadow_diagnostic",
        "backend": config.retrieval.shadow_backend,
        "split": split,
        "candidate_sweep": sweeps,
        "selected_candidate_k": None,
        "promotion_eligible": False,
        "changes_authoritative_results": False,
        "independent_legal_signoff": False,
    }


def evaluate_ann_retrieval(
    config: Neo4jConfig,
    retrieval_gold: RetrievalQuerySet,
    preflight: PreflightResult,
    retriever: Neo4jRetriever,
) -> dict[str, Any]:
    dev_queries = [row for row in retrieval_gold.queries if row.split == "dev"]
    test_queries = [row for row in retrieval_gold.queries if row.split == "test"]
    sweeps: list[dict[str, Any]] = []
    selected_candidate_k: int | None = None
    selected_dev_rows: list[dict[str, Any]] = []
    last_dev_rows: list[dict[str, Any]] = []
    for candidate_k in config.retrieval.candidate_k:
        rows = _execute_retrieval_queries(
            config,
            dev_queries,
            preflight,
            retriever,
            candidate_k,
        )
        metrics = _retrieval_metrics(dev_queries, rows, preflight.exact_results)
        last_dev_rows = rows
        passed = (
            metrics["hits_at_5"] == len(dev_queries)
            and not metrics["dated_version_failures"]
            and metrics["mean_ann_exact_recall_at_5"]
            >= config.retrieval.minimum_ann_exact_recall_at_5
            and metrics["latency_seconds"]["p95"]
            <= config.performance.cypher_p95_max_seconds
        )
        sweeps.append(
            {
                "candidate_k": candidate_k,
                "status": "PASS" if passed else "FAIL",
                "metrics": metrics,
            }
        )
        if passed:
            selected_candidate_k = candidate_k
            selected_dev_rows = rows
            break
    if selected_candidate_k is None:
        dev_metrics = _retrieval_metrics(
            dev_queries,
            last_dev_rows,
            preflight.exact_results,
        )
        return {
            "schema_version": "1.0",
            "generated_at": utc_now_iso(),
            "status": "FAIL",
            "selected_candidate_k": None,
            "candidate_sweep_dev_only": sweeps,
            "sealed_test_execution_count": 0,
            "metrics": dev_metrics,
            "queries": sorted(last_dev_rows, key=lambda row: row["query_id"]),
            "errors": ["No configured candidate_k passed the dev retrieval gate"],
            "independent_legal_signoff": False,
        }
    test_rows = _execute_retrieval_queries(
        config,
        test_queries,
        preflight,
        retriever,
        selected_candidate_k,
    )
    all_rows = [*selected_dev_rows, *test_rows]
    all_queries = [*dev_queries, *test_queries]
    metrics = _retrieval_metrics(all_queries, all_rows, preflight.exact_results)
    errors: list[str] = []
    if metrics["hits_at_5"] < config.retrieval.minimum_hits:
        errors.append("Overall retrieval hit gate failed")
    for domain, counts in metrics["per_domain"].items():
        if counts["hits"] < config.retrieval.minimum_hits_per_domain:
            errors.append(f"Per-domain retrieval gate failed: {domain}")
    if metrics["dated_version_failures"]:
        errors.append("At least one dated query selected the wrong version")
    if (
        metrics["mean_ann_exact_recall_at_5"]
        < config.retrieval.minimum_ann_exact_recall_at_5
    ):
        errors.append("ANN-vs-exact Recall@5 gate failed")
    return {
        "schema_version": "1.0",
        "generated_at": utc_now_iso(),
        "status": "TECHNICAL_PASS" if not errors else "FAIL",
        "selected_candidate_k": selected_candidate_k,
        "candidate_sweep_dev_only": sweeps,
        "sealed_test_execution_count": 1,
        "metrics": metrics,
        "queries": sorted(all_rows, key=lambda row: row["query_id"]),
        "errors": errors,
        "independent_legal_signoff": False,
    }


def _execute_retrieval_queries(
    config: Neo4jConfig,
    queries: Sequence[RetrievalQuery],
    preflight: PreflightResult,
    retriever: Neo4jRetriever,
    candidate_k: int,
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for query in queries:
        request = _request_for_query(query, preflight.query_vectors[query.query_id], config)
        started = time.perf_counter()
        hits = retriever.retrieve_ann_shadow(request, candidate_k=candidate_k)
        latency = time.perf_counter() - started
        rows.append(
            {
                "query_id": query.query_id,
                "split": query.split,
                "domain": query.domain,
                "as_of_date": query.as_of_date,
                "latency_seconds": latency,
                "results": [
                    {
                        "dieu_id": hit.dieu_id,
                        "owner_id": hit.owner_id,
                        "version_id": hit.version_id,
                        "source_doc_name": hit.source_doc_name,
                        "score": hit.score,
                    }
                    for hit in hits
                ],
            }
        )
    return rows


def validate_graph_fixtures(
    config: Neo4jConfig,
    graph_gold: Neo4jGraphFixtureSet,
    store: Neo4jStore,
    *,
    split: Literal["dev", "test", "all"],
) -> dict[str, Any]:
    selected = [
        row for row in graph_gold.fixtures if split == "all" or row.split == split
    ]
    fixture_rows = []
    for fixture in selected:
        relation_type = validate_identifier(
            fixture.relation_type,
            config.graph.relation_types,
        )
        rows = store.read(
            f"MATCH (source)-[edge:{relation_type}]->(target) "
            "WHERE edge[$relationship_id_property] = $edge_id "
            "RETURN source[$id_property] AS from_id, "
            "target[$id_property] AS to_id, "
            "edge[$relationship_id_property] AS edge_id",
            {
                "edge_id": fixture.edge_id,
                "id_property": config.property_roles.node_id,
                "relationship_id_property": config.property_roles.relationship_id,
            },
        )
        passed = len(rows) == 1 and (
            rows[0]["from_id"],
            rows[0]["to_id"],
        ) == (fixture.from_id, fixture.to_id)
        fixture_rows.append(
            {
                "fixture_id": fixture.fixture_id,
                "relation_type": fixture.relation_type,
                "status": "PASS" if passed else "FAIL",
                "structural_only": True,
            }
        )
    failures = [row["fixture_id"] for row in fixture_rows if row["status"] != "PASS"]
    return {
        "status": "PASS" if not failures else "FAIL",
        "split": split,
        "selected": len(selected),
        "passed": len(selected) - len(failures),
        "failed": failures,
        "fixtures": fixture_rows,
        "independent_legal_signoff": False,
    }


def validate_expansion_fixtures(
    config: Neo4jConfig,
    graph_gold: Neo4jGraphFixtureSet,
    retriever: Neo4jRetriever,
    *,
    split: Literal["dev", "test", "all"],
) -> dict[str, Any]:
    """Assert real bounded traversal paths, directions, and temporal resolution."""

    selected = [
        row for row in graph_gold.fixtures if split == "all" or row.split == split
    ]
    fixture_rows: list[dict[str, Any]] = []
    failures: list[str] = []
    for fixture in selected:
        seed = RetrievalHit(
            dieu_id=fixture.seed_dieu_id,
            owner_id=fixture.seed_owner_id,
            version_id=fixture.seed_version_id,
            source_doc_name=fixture.seed_source_doc_name,
            score=1.0,
        )
        try:
            expansion = retriever.expand(
                [seed],
                as_of_date=(
                    date.fromisoformat(fixture.as_of_date)
                    if fixture.as_of_date is not None
                    else None
                ),
            )
        except Neo4jExpansionLimitError as error:
            failures.append(fixture.fixture_id)
            fixture_rows.append(
                {
                    "fixture_id": fixture.fixture_id,
                    "status": "EXPANSION_LIMIT",
                    "error": str(error),
                }
            )
            continue
        matching_paths = [
            path
            for path in expansion.paths
            if path["edge_id"] == fixture.edge_id
            and path["kind"] == fixture.traversal
            and path["direction"] == fixture.expected_direction
            and fixture.from_id in path["node_ids"]
            and fixture.to_id in path["node_ids"]
        ]
        expected_ambiguities = set(fixture.expected_temporal_ambiguities)
        actual_ambiguities = set(expansion.temporal_ambiguities)
        invalid_dated_versions = []
        if fixture.as_of_date is not None:
            target = date.fromisoformat(fixture.as_of_date)
            roles = config.property_roles
            for version in expansion.resolved_versions:
                properties = version["properties"]
                start = properties.get(roles.effective_from)
                end = properties.get(roles.effective_to)
                if (
                    properties.get(roles.temporal_status)
                    != config.retrieval.dated_required_status
                    or start is None
                    or target < date.fromisoformat(start)
                    or (end is not None and target >= date.fromisoformat(end))
                ):
                    invalid_dated_versions.append(version["version_id"])
        passed = (
            bool(matching_paths)
            and expected_ambiguities <= actual_ambiguities
            and not invalid_dated_versions
            and not expansion.overflow
        )
        if not passed:
            failures.append(fixture.fixture_id)
        fixture_rows.append(
            {
                "fixture_id": fixture.fixture_id,
                "relation_type": fixture.relation_type,
                "status": "PASS" if passed else "FAIL",
                "expected_path": {
                    "edge_id": fixture.edge_id,
                    "traversal": fixture.traversal,
                    "direction": fixture.expected_direction,
                    "from_id": fixture.from_id,
                    "to_id": fixture.to_id,
                },
                "matched_paths": matching_paths,
                "expected_temporal_ambiguities": sorted(expected_ambiguities),
                "actual_temporal_ambiguities": sorted(actual_ambiguities),
                "invalid_dated_versions": invalid_dated_versions,
            }
        )
    return {
        "schema_version": "1.0",
        "status": "PASS" if not failures else "FAIL",
        "split": split,
        "selected": len(selected),
        "passed": len(selected) - len(failures),
        "failed": failures,
        "fixtures": fixture_rows,
        "independent_legal_signoff": False,
    }


def validate_temporal_from_database(
    config: Neo4jConfig,
    expected: TemporalExpected,
    rules: TemporalRules,
    store: Neo4jStore,
    *,
    split: Literal["dev", "test", "all"],
) -> dict[str, Any]:
    version_label = validate_identifier(
        config.graph.version_node_type,
        config.graph.node_types,
    )
    transition_type = validate_identifier(
        config.graph.transition_relation,
        config.graph.relation_types,
    )
    version_rows = store.read(
        f"MATCH (node:{version_label}) RETURN properties(node) AS properties "
        "ORDER BY node[$id_property]",
        {"id_property": config.property_roles.node_id},
    )
    versions = []
    for row in version_rows:
        version = decode_properties(
            row["properties"],
            suffix=config.properties.structured_suffix,
        )
        for property_name in config.properties.date_properties["node"]:
            version.setdefault(property_name, None)
        versions.append(version)
    transition_rows = store.read(
        f"MATCH (source)-[edge:{transition_type}]->(target) "
        "RETURN source[$id_property] AS from_id, "
        "target[$id_property] AS to_id, properties(edge) AS properties "
        "ORDER BY edge[$relationship_id_property]",
        {
            "id_property": config.property_roles.node_id,
            "relationship_id_property": config.property_roles.relationship_id,
        },
    )
    transitions = []
    for row in transition_rows:
        transition = decode_properties(
            row["properties"],
            suffix=config.properties.structured_suffix,
        )
        transition.update(from_id=row["from_id"], to_id=row["to_id"])
        transitions.append(transition)
    selected = [
        fixture
        for fixture in expected.fixtures
        if split == "all" or fixture.split == split
    ]
    fixture_rows = []
    for fixture in selected:
        actual = evaluate_query(fixture.query, versions, transitions, rules)
        passed = all(actual.get(key) == value for key, value in fixture.expected.items())
        fixture_rows.append(
            {
                "fixture_id": fixture.fixture_id,
                "split": fixture.split,
                "status": "PASS" if passed else "FAIL",
                "expected": fixture.expected,
                "actual": actual,
            }
        )
    failed = [row["fixture_id"] for row in fixture_rows if row["status"] != "PASS"]
    return {
        "status": "PASS" if not failed else "FAIL",
        "split": split,
        "selected": len(selected),
        "passed": len(selected) - len(failed),
        "failed": failed,
        "fixtures": fixture_rows,
    }


def evaluate_expansion(
    config: Neo4jConfig,
    retrieval_gold: RetrievalQuerySet,
    preflight: PreflightResult,
    retriever: Neo4jRetriever,
    retrieval_report: Mapping[str, Any],
) -> dict[str, Any]:
    if retrieval_report.get("backend_role") != "authoritative":
        raise Neo4jPhaseError("Expansion requires authoritative retrieval results")
    if retrieval_report.get("backend") != config.retrieval.authoritative_backend:
        raise Neo4jPhaseError("Expansion retrieval backend differs from the config")
    stored_by_id = {
        row["query_id"]: row for row in retrieval_report.get("queries", [])
    }
    query_by_id = {query.query_id: query for query in retrieval_gold.queries}
    if not stored_by_id or set(stored_by_id) - set(query_by_id):
        raise Neo4jPhaseError("Expansion retrieval report has invalid query identities")
    rows = []
    errors: list[str] = []
    for query_id in sorted(stored_by_id):
        query = query_by_id[query_id]
        stored = stored_by_id[query_id]
        source_results = stored.get("results", [])
        hits = [
            RetrievalHit(
                dieu_id=row["dieu_id"],
                owner_id=row["owner_id"],
                version_id=row["version_id"],
                source_doc_name=row["source_doc_name"],
                score=float(row["score"]),
            )
            for row in source_results
        ]
        try:
            expansion = retriever.expand(
                hits,
                as_of_date=date.fromisoformat(query.as_of_date)
                if query.as_of_date
                else None,
            )
        except Neo4jExpansionLimitError as error:
            errors.append(f"{query.query_id}: {error}")
            rows.append(
                {
                    "query_id": query.query_id,
                    "status": "EXPANSION_LIMIT",
                    "error": str(error),
                }
            )
            continue
        seed_retained = any(
            hit.dieu_id == query.expected_dieu_id for hit in expansion.seed_hits
        )
        dated_version_retained = (
            True
            if query.as_of_date is None
            else any(
                hit.dieu_id == query.expected_dieu_id
                and hit.version_id == query.expected_version_id
                for hit in expansion.seed_hits
            )
        )
        invalid_dated_version = False
        if query.as_of_date is not None:
            target = date.fromisoformat(query.as_of_date)
            roles = config.property_roles
            for version in expansion.resolved_versions:
                properties = version["properties"]
                start = properties.get(roles.effective_from)
                end = properties.get(roles.effective_to)
                if (
                    properties.get(roles.temporal_status)
                    != config.retrieval.dated_required_status
                    or start is None
                    or target < date.fromisoformat(start)
                    or (end is not None and target >= date.fromisoformat(end))
                ):
                    invalid_dated_version = True
                    break
        status = (
            "PASS"
            if seed_retained and dated_version_retained and not invalid_dated_version
            else "FAIL"
        )
        if status == "FAIL":
            errors.append(f"{query.query_id}: expansion retention or temporal guard failed")
        rows.append(
            {
                "query_id": query.query_id,
                "status": status,
                "seed_retained": seed_retained,
                "dated_version_retained": dated_version_retained,
                "invalid_dated_version": invalid_dated_version,
                "hierarchy_and_related_nodes": len(expansion.nodes),
                "legal_edges": len(expansion.edges),
                "resolved_versions": len(expansion.resolved_versions),
                "temporal_ambiguities": expansion.temporal_ambiguities,
                "overflow": expansion.overflow,
                "seed_hits": hits_as_rows(expansion.seed_hits),
                "paths": expansion.paths,
                "edge_ids": sorted(edge["id"] for edge in expansion.edges),
            }
        )
    return {
        "schema_version": "1.0",
        "generated_at": utc_now_iso(),
        "status": "PASS" if not errors else "FAIL",
        "retrieval_split": retrieval_report.get("split"),
        "seed_source": config.retrieval.authoritative_backend,
        "queries": rows,
        "errors": errors,
        "budgets": config.expansion.model_dump(),
        "unrestricted_document_fanout": False,
        "legal_hops": config.expansion.legal_hops,
    }


def benchmark_retrieval_and_expansion(
    config: Neo4jConfig,
    retrieval_gold: RetrievalQuerySet,
    preflight: PreflightResult,
    retriever: Neo4jRetriever,
    *,
    candidate_k: int,
) -> dict[str, Any]:
    queries = list(retrieval_gold.queries)
    for query in queries:
        request = _request_for_query(query, preflight.query_vectors[query.query_id], config)
        hits = retriever.retrieve_ann_shadow(request, candidate_k=candidate_k)
        retriever.expand(hits, as_of_date=request.as_of_date)
    latencies: list[float] = []
    retrieval_latencies: list[float] = []
    expansion_latencies: list[float] = []
    process = None
    peak_rss = None
    try:
        import psutil

        process = psutil.Process()
        peak_rss = process.memory_info().rss
    except ImportError:
        pass
    with DockerMemorySampler(config.docker.container_name) as container_memory:
        for index in range(config.performance.measured_query_runs):
            query = queries[index % len(queries)]
            request = _request_for_query(
                query,
                preflight.query_vectors[query.query_id],
                config,
            )
            started = time.perf_counter()
            retrieval_started = time.perf_counter()
            hits = retriever.retrieve_ann_shadow(request, candidate_k=candidate_k)
            retrieval_elapsed = time.perf_counter() - retrieval_started
            expansion_started = time.perf_counter()
            retriever.expand(hits, as_of_date=request.as_of_date)
            expansion_elapsed = time.perf_counter() - expansion_started
            latencies.append(time.perf_counter() - started)
            retrieval_latencies.append(retrieval_elapsed)
            expansion_latencies.append(expansion_elapsed)
            if process is not None:
                peak_rss = max(peak_rss or 0, process.memory_info().rss)
    profile = {
        "combined": _latency_profile(latencies),
        "retrieval": _latency_profile(retrieval_latencies),
        "expansion": _latency_profile(expansion_latencies),
    }
    errors = []
    if profile["combined"]["p95"] > config.performance.cypher_p95_max_seconds:
        errors.append("Warm Cypher retrieval+expansion p95 exceeded the configured gate")
    return {
        "schema_version": "1.0",
        "generated_at": utc_now_iso(),
        "status": "PASS" if not errors else "FAIL",
        "measured_runs": len(latencies),
        "concurrency": config.performance.concurrency,
        "selected_candidate_k": candidate_k,
        "latency_seconds": profile,
        "peak_process_rss_bytes": peak_rss,
        "peak_container_memory_bytes": container_memory.peak_bytes,
        "container_memory_samples": container_memory.samples,
        "errors": errors,
    }


def benchmark_authoritative_retrieval_and_expansion(
    config: Neo4jConfig,
    retrieval_gold: RetrievalQuerySet,
    preflight: PreflightResult,
    local_retriever: LocalExactRetriever,
    neo4j_retriever: Neo4jRetriever,
    *,
    split: Literal["dev", "all"] = "dev",
) -> dict[str, Any]:
    queries = [
        query
        for query in retrieval_gold.queries
        if split == "all" or query.split == split
    ]
    for query in queries:
        request = _request_for_query(
            query,
            preflight.query_vectors[query.query_id],
            config,
        )
        hits = local_retriever.retrieve(request)
        neo4j_retriever.expand(hits, as_of_date=request.as_of_date)
    combined_latencies: list[float] = []
    retrieval_latencies: list[float] = []
    expansion_latencies: list[float] = []
    process = None
    peak_rss = None
    try:
        import psutil

        process = psutil.Process()
        peak_rss = process.memory_info().rss
    except ImportError:
        pass
    with DockerMemorySampler(config.docker.container_name) as container_memory:
        for index in range(config.performance.measured_query_runs):
            query = queries[index % len(queries)]
            request = _request_for_query(
                query,
                preflight.query_vectors[query.query_id],
                config,
            )
            combined_started = time.perf_counter()
            retrieval_started = time.perf_counter()
            hits = local_retriever.retrieve(request)
            retrieval_elapsed = time.perf_counter() - retrieval_started
            expansion_started = time.perf_counter()
            neo4j_retriever.expand(hits, as_of_date=request.as_of_date)
            expansion_elapsed = time.perf_counter() - expansion_started
            combined_latencies.append(time.perf_counter() - combined_started)
            retrieval_latencies.append(retrieval_elapsed)
            expansion_latencies.append(expansion_elapsed)
            if process is not None:
                peak_rss = max(peak_rss or 0, process.memory_info().rss)
    profile = {
        "combined": _latency_profile(combined_latencies),
        "retrieval": _latency_profile(retrieval_latencies),
        "expansion": _latency_profile(expansion_latencies),
    }
    errors = []
    if profile["combined"]["p95"] > config.performance.cypher_p95_max_seconds:
        errors.append("Warm authoritative retrieval+expansion p95 exceeded its gate")
    if (
        profile["retrieval"]["p95"]
        > config.retrieval.local_exact.retrieval_p95_max_seconds
    ):
        errors.append("Warm authoritative local retrieval p95 exceeded its gate")
    return {
        "schema_version": "1.0",
        "generated_at": utc_now_iso(),
        "status": "PASS" if not errors else "FAIL",
        "backend": config.retrieval.authoritative_backend,
        "query_scope": split,
        "measured_runs": len(combined_latencies),
        "concurrency": config.performance.concurrency,
        "latency_seconds": profile,
        "matrix_load_seconds": local_retriever.validation["load_seconds"],
        "matrix_bytes": local_retriever.validation["matrix_bytes"],
        "peak_process_rss_bytes": peak_rss,
        "peak_container_memory_bytes": container_memory.peak_bytes,
        "container_memory_samples": container_memory.samples,
        "errors": errors,
    }


def _latency_profile(values: Sequence[float]) -> dict[str, float]:
    return {
        "p50": _percentile(values, 0.50),
        "p95": _percentile(values, 0.95),
        "max": max(values, default=0.0),
        "mean": statistics.fmean(values) if values else 0.0,
    }


def phase6_status(
    *,
    input_manifest_hash: str,
    import_report: Mapping[str, Any],
    index_report: Mapping[str, Any],
    database_report: Mapping[str, Any],
    retrieval_report: Mapping[str, Any],
    temporal_report: Mapping[str, Any],
    graph_report: Mapping[str, Any],
    expansion_report: Mapping[str, Any],
    timing_report: Mapping[str, Any],
    retrieval_artifact_report: Mapping[str, Any] | None = None,
    expansion_fixture_report: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    gates = {
        "input_contract": (
            "PASS"
            if import_report.get("input_manifest_hash") == input_manifest_hash
            else "FAIL"
        ),
        "import": import_report.get("status"),
        "index": index_report.get("status"),
        "database": database_report.get("status"),
        "retrieval": retrieval_report.get("status"),
        "temporal": temporal_report.get("status"),
        "graph_fixtures": graph_report.get("status"),
        "expansion": expansion_report.get("status"),
        "performance": timing_report.get("status"),
    }
    if retrieval_artifact_report is not None:
        gates["retrieval_artifact"] = retrieval_artifact_report.get("status")
    if expansion_fixture_report is not None:
        gates["expansion_path_fixtures"] = expansion_fixture_report.get("status")
    passed = all(value in {"PASS", "TECHNICAL_PASS"} for value in gates.values())
    return {
        "schema_version": "1.0",
        "generated_at": utc_now_iso(),
        "status": "TECHNICAL_PASS" if passed else "NO_GO_PHASE_7",
        "claim_ceiling": "TECHNICAL_PASS",
        "independent_legal_signoff": False,
        "gates": gates,
        "q_and_a_ready": False,
        "agent_ready": False,
    }


def write_phase6_reports(
    *,
    preflight: Mapping[str, Any] | None = None,
    import_report: Mapping[str, Any] | None = None,
    index_report: Mapping[str, Any] | None = None,
    database_report: Mapping[str, Any] | None = None,
    retrieval_report: Mapping[str, Any] | None = None,
    temporal_report: Mapping[str, Any] | None = None,
    graph_report: Mapping[str, Any] | None = None,
    expansion_report: Mapping[str, Any] | None = None,
    timing_report: Mapping[str, Any] | None = None,
    run_report: Mapping[str, Any] | None = None,
) -> None:
    NEO4J_DIR.mkdir(parents=True, exist_ok=True)
    mappings = {
        REPORT_DIR / "neo4j_preflight.json": preflight,
        REPORT_DIR / "import_report.json": import_report,
        REPORT_DIR / "index_report.json": index_report,
        REPORT_DIR / "database_integrity_report.json": database_report,
        REPORT_DIR / "cypher_smoke_report.json": retrieval_report,
        REPORT_DIR / "temporal_cypher_report.json": temporal_report,
        REPORT_DIR / "graph_fixture_report.json": graph_report,
        REPORT_DIR / "graph_expansion_report.json": expansion_report,
        REPORT_DIR / "timings.json": timing_report,
        NEO4J_DIR / "phase6_run.json": run_report,
    }
    for path, value in mappings.items():
        if value is not None:
            write_json(path, dict(value))


def write_phase6_remediation_reports(
    *,
    local_artifact_report: Mapping[str, Any] | None = None,
    dev_retrieval_report: Mapping[str, Any] | None = None,
    sealed_retrieval_report: Mapping[str, Any] | None = None,
    ann_shadow_report: Mapping[str, Any] | None = None,
    expansion_report: Mapping[str, Any] | None = None,
    expansion_fixture_report: Mapping[str, Any] | None = None,
    graph_report: Mapping[str, Any] | None = None,
    temporal_report: Mapping[str, Any] | None = None,
    timing_report: Mapping[str, Any] | None = None,
    run_report: Mapping[str, Any] | None = None,
) -> None:
    mappings = {
        REPORT_DIR / "phase6_local_exact_artifact.json": local_artifact_report,
        REPORT_DIR / "phase6_authoritative_retrieval_dev.json": dev_retrieval_report,
        REPORT_DIR
        / "phase6_authoritative_retrieval_sealed.json": sealed_retrieval_report,
        REPORT_DIR / "phase6_ann_shadow.json": ann_shadow_report,
        REPORT_DIR / "phase6_authoritative_expansion.json": expansion_report,
        REPORT_DIR / "phase6_expansion_fixture_report.json": expansion_fixture_report,
        REPORT_DIR / "phase6_graph_regression.json": graph_report,
        REPORT_DIR / "phase6_temporal_regression.json": temporal_report,
        REPORT_DIR / "phase6_remediation_timings.json": timing_report,
        NEO4J_DIR / "phase6_remediation_run.json": run_report,
    }
    for path, value in mappings.items():
        if value is not None:
            write_json(path, dict(value))
