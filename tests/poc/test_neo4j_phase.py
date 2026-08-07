from __future__ import annotations

import os
from datetime import date

import pytest
from legal_poc.environment import (
    load_domain_taxonomy,
    load_embedding_config,
    load_neo4j_config,
    load_neo4j_graph_gold,
    load_retrieval_gold,
    load_temporal_expected,
    load_temporal_rules,
)
from legal_poc.errors import (
    Neo4jExpansionLimitError,
    Neo4jPhaseError,
    Neo4jStaleDatabaseError,
)
from legal_poc.models import Neo4jConfig
from legal_poc.neo4j_phase import (
    Neo4jRetriever,
    Neo4jStore,
    PreflightResult,
    RetrievalHit,
    RetrievalRequest,
    _enforce_limit,
    _memory_bytes,
    _percentile,
    _validate_vector,
    assert_database_compatible,
    connection_settings,
    decode_properties,
    evaluate_ann_shadow,
    evaluate_authoritative_retrieval,
    evaluate_expansion,
    phase6_status,
    prepare_vector_index_migration,
    profile_structured_fields,
    reset_neo4j_volume,
    transform_properties,
    validate_expansion_fixtures,
    validate_graph_fixtures,
    validate_identifier,
    validate_phase6_inputs,
    validate_temporal_from_database,
    value_requires_structured_json,
)
from legal_poc.paths import PROJECT_ROOT
from legal_poc.retrieval import LocalExactRetriever
from pydantic import ValidationError


@pytest.fixture(scope="module")
def config() -> Neo4jConfig:
    return load_neo4j_config()


@pytest.fixture(scope="module")
def real_preflight() -> PreflightResult:
    return validate_phase6_inputs(
        load_neo4j_config(),
        load_embedding_config(),
        load_domain_taxonomy(),
        load_retrieval_gold(),
        load_neo4j_graph_gold(),
    )


def test_phase6_config_is_strict_and_data_driven(config: Neo4jConfig) -> None:
    payload = config.model_dump()
    payload["unexpected"] = True
    with pytest.raises(ValidationError):
        Neo4jConfig.model_validate(payload)
    assert config.vector_index.label == config.graph.version_node_type
    assert set(config.expansion.legal_relation_types) <= set(config.graph.relation_types)
    assert config.retrieval.candidate_k == sorted(set(config.retrieval.candidate_k))
    assert config.retrieval.authoritative_backend == "local_exact_vectorized"
    assert config.retrieval.conformance_oracle == "neo4j_exact"
    assert config.retrieval.shadow_backend == "neo4j_ann"
    assert config.property_roles.node_id == config.graph.id_property


def test_identifier_requires_regex_and_allowlist() -> None:
    assert validate_identifier("PhienBan", {"PhienBan"}) == "`PhienBan`"
    with pytest.raises(Neo4jPhaseError, match="Unsafe"):
        validate_identifier("PhienBan`) MATCH (n) DETACH DELETE n //", {"PhienBan"})
    with pytest.raises(Neo4jPhaseError, match="allowlist"):
        validate_identifier("OtherLabel", {"PhienBan"})


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ({"a": 1}, True),
        ([{"a": 1}], True),
        ([1, "a"], True),
        ([1, 2], False),
        ([], False),
        ("text", False),
    ],
)
def test_structured_value_detection(value: object, expected: bool) -> None:
    assert value_requires_structured_json(value) is expected


def test_property_profile_and_roundtrip(config: Neo4jConfig) -> None:
    rows = [
        {
            "node_type": "PhienBan",
            "id": "version:test",
            "nested": [],
            "hieu_luc_tu": None,
        },
        {
            "node_type": "PhienBan",
            "id": "version:test2",
            "nested": [{"text": "Đất đai\r\nUnicode"}],
            "hieu_luc_tu": "2024-08-01",
        },
    ]
    structured = profile_structured_fields(rows, kind="node", type_key="node_type")
    first = transform_properties(
        rows[0],
        kind="node",
        entity_type="PhienBan",
        structured_fields=structured,
        config=config,
    )
    second = transform_properties(
        rows[1],
        kind="node",
        entity_type="PhienBan",
        structured_fields=structured,
        config=config,
    )
    assert first["nested_json"] == "[]"
    assert "hieu_luc_tu" not in first
    assert second["hieu_luc_tu"] == date(2024, 8, 1)
    decoded = decode_properties(second, suffix=config.properties.structured_suffix)
    assert decoded["nested"] == [{"text": "Đất đai\r\nUnicode"}]
    assert decoded["hieu_luc_tu"] == "2024-08-01"


def test_property_conversion_rejects_collisions_and_non_finite(
    config: Neo4jConfig,
) -> None:
    with pytest.raises(Neo4jPhaseError, match="collision"):
        transform_properties(
            {"node_type": "PhienBan", "nested": [{"x": 1}], "nested_json": "occupied"},
            kind="node",
            entity_type="PhienBan",
            structured_fields={("node", "PhienBan", "nested")},
            config=config,
        )
    with pytest.raises(Neo4jPhaseError, match="Non-finite"):
        transform_properties(
            {"node_type": "PhienBan", "score": float("nan")},
            kind="node",
            entity_type="PhienBan",
            structured_fields=set(),
            config=config,
        )


@pytest.mark.parametrize("delta", [-1, 1])
def test_vector_dimension_negative(delta: int) -> None:
    dimension = load_embedding_config().model.expected_dimension
    with pytest.raises(Neo4jPhaseError, match="dimension"):
        _validate_vector(
            [1.0] * (dimension + delta),
            dimension=dimension,
            norm_min=0.999,
            norm_max=1.001,
            context="negative",
        )


@pytest.mark.parametrize("invalid", ["zero", "nan", "inf"])
def test_vector_norm_and_finite_negative(invalid: str) -> None:
    dimension = load_embedding_config().model.expected_dimension
    vector = [0.0] * dimension
    if invalid == "nan":
        vector[0] = float("nan")
    elif invalid == "inf":
        vector[0] = float("inf")
    with pytest.raises(Neo4jPhaseError):
        _validate_vector(
            vector,
            dimension=dimension,
            norm_min=0.999,
            norm_max=1.001,
            context="negative",
        )


def test_real_preflight_locks_all_upstream_inputs(real_preflight: PreflightResult) -> None:
    assert real_preflight.node_ids
    assert real_preflight.relationship_ids
    assert set(real_preflight.tags) <= real_preflight.node_ids
    assert len(real_preflight.query_vectors) == len(load_retrieval_gold().queries)
    assert len(real_preflight.manifest_hash) == 64


def test_graph_fixture_drift_is_rejected() -> None:
    graph_gold = load_neo4j_graph_gold()
    fixtures = list(graph_gold.fixtures)
    fixtures[0] = fixtures[0].model_copy(update={"edge_id": "missing:edge"})
    drifted = graph_gold.model_copy(update={"fixtures": fixtures})
    with pytest.raises(Neo4jPhaseError, match="fixture drifted"):
        validate_phase6_inputs(
            load_neo4j_config(),
            load_embedding_config(),
            load_domain_taxonomy(),
            load_retrieval_gold(),
            drifted,
        )


def test_expansion_limit_is_not_silent() -> None:
    with pytest.raises(Neo4jExpansionLimitError, match="EXPANSION_LIMIT"):
        _enforce_limit([1, 2], 1, "test rows")
    _enforce_limit([1], 1, "test rows")


class _ExpansionStore:
    def __init__(self, config: Neo4jConfig, overflow: str) -> None:
        self.config = config
        self.overflow = overflow
        self.queries: list[tuple[str, dict[str, object]]] = []

    def read(
        self,
        query: str,
        parameters: dict[str, object] | None = None,
    ) -> list[dict[str, object]]:
        parameters = parameters or {}
        self.queries.append((query, parameters))
        if "OPTIONAL MATCH (descendant)" in query:
            count = (
                self.config.expansion.max_hierarchy_nodes + 1
                if self.overflow == "hierarchy"
                else self.config.expansion.max_hierarchy_nodes
                if self.overflow == "total"
                else 1
            )
            return [
                {
                    "seed_id": "article:seed",
                    "id": f"article:{index}",
                    "properties": {"id": f"article:{index}"},
                }
                for index in range(count)
            ]
        if "MATCH (node)-[edge]-(other)" in query:
            count = (
                self.config.expansion.max_direct_legal_edges + 1
                if self.overflow == "direct"
                else 0
            )
            return [
                {
                    "id": f"edge:direct:{index}",
                    "type": self.config.expansion.legal_relation_types[0],
                    "from_id": "article:0",
                    "to_id": f"target:{index}",
                    "via_node_ids": ["article:0"],
                    "properties": {"id": f"edge:direct:{index}"},
                }
                for index in range(count)
            ]
        if "MATCH (source)-[edge]->(target" in query:
            count = (
                self.config.expansion.max_document_bridge_edges + 1
                if self.overflow == "bridge"
                else 0
            )
            return [
                {
                    "id": f"edge:bridge:{index}",
                    "type": self.config.expansion.document_bridge_relation_types[0],
                    "from_id": f"document:{index}",
                    "to_id": f"document-target:{index}",
                    "seed_id": "article:seed",
                    "properties": {"id": f"edge:bridge:{index}"},
                }
                for index in range(count)
            ]
        if "MATCH (node) WHERE node[$id_property]" in query:
            return [
                {
                    "id": f"article:{index}",
                    "labels": [self.config.graph.article_node_type],
                    "properties": {"id": f"article:{index}"},
                }
                for index in range(self.config.expansion.max_hierarchy_nodes)
            ]
        if "MATCH (point:" in query:
            return []
        if "UNWIND $owner_ids" in query:
            return [
                {
                    "owner_id": "article:0",
                    "version_id": "version:extra",
                    "properties": {
                        "id": "version:extra",
                        "temporal_status": "unverified",
                    },
                }
            ]
        raise AssertionError(f"Unexpected expansion query: {query}")


@pytest.mark.parametrize("overflow", ["hierarchy", "direct", "bridge", "total"])
def test_every_expansion_budget_fails_closed(
    config: Neo4jConfig,
    overflow: str,
) -> None:
    embedding = load_embedding_config()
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
        query_vectors={},
        exact_results={},
        phase5_runtime="latest",
        vector_dimension=embedding.model.expected_dimension,
        manifest_hash="0" * 64,
    )
    retriever = Neo4jRetriever(
        config,
        embedding,
        load_domain_taxonomy(),
        preflight,
        _ExpansionStore(config, overflow),  # type: ignore[arg-type]
    )
    with pytest.raises(Neo4jExpansionLimitError, match="EXPANSION_LIMIT"):
        retriever.expand(
            [
                RetrievalHit(
                    dieu_id="article:seed",
                    owner_id="article:seed",
                    version_id="version:seed",
                    source_doc_name="source",
                    score=1.0,
                )
            ],
            as_of_date=None,
        )


class _BoundedPathStore:
    def __init__(self, config: Neo4jConfig) -> None:
        self.config = config
        self.queries: list[tuple[str, dict[str, object]]] = []

    def read(
        self,
        query: str,
        parameters: dict[str, object] | None = None,
    ) -> list[dict[str, object]]:
        parameters = parameters or {}
        self.queries.append((query, parameters))
        if "OPTIONAL MATCH (descendant)" in query:
            return [
                {
                    "seed_id": "article:seed",
                    "id": "article:seed",
                    "properties": {"id": "article:seed"},
                }
            ]
        if "MATCH (node)-[edge]-(other)" in query:
            assert parameters["node_ids"] == ["article:seed"]
            assert parameters["relation_types"] == self.config.expansion.legal_relation_types
            return [
                {
                    "id": "edge:self-cycle",
                    "type": self.config.expansion.legal_relation_types[0],
                    "from_id": "article:seed",
                    "to_id": "article:seed",
                    "via_node_ids": ["article:seed"],
                    "properties": {"id": "edge:self-cycle"},
                }
            ]
        if "MATCH (source)-[edge]->(target" in query:
            assert (
                parameters["relation_types"]
                == self.config.expansion.document_bridge_relation_types
            )
            return [
                {
                    "id": "edge:document-cycle",
                    "type": self.config.expansion.document_bridge_relation_types[0],
                    "from_id": "document:seed",
                    "to_id": "document:seed",
                    "seed_id": "article:seed",
                    "properties": {"id": "edge:document-cycle"},
                }
            ]
        if "MATCH (node) WHERE node[$id_property]" in query:
            return [
                {
                    "id": "article:seed",
                    "labels": [self.config.graph.article_node_type],
                    "properties": {"id": "article:seed"},
                },
                {
                    "id": "document:seed",
                    "labels": [self.config.graph.document_node_type],
                    "properties": {"id": "document:seed"},
                },
            ]
        if "MATCH (point:" in query or "UNWIND $owner_ids" in query:
            return []
        raise AssertionError(f"Unexpected expansion query: {query}")


def test_expansion_handles_cycles_without_document_fanout_or_second_legal_hop(
    config: Neo4jConfig,
) -> None:
    embedding = load_embedding_config()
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
        query_vectors={},
        exact_results={},
        phase5_runtime="latest",
        vector_dimension=embedding.model.expected_dimension,
        manifest_hash="0" * 64,
    )
    store = _BoundedPathStore(config)
    retriever = Neo4jRetriever(
        config,
        embedding,
        load_domain_taxonomy(),
        preflight,
        store,  # type: ignore[arg-type]
    )
    result = retriever.expand(
        [
            RetrievalHit(
                dieu_id="article:seed",
                owner_id="article:seed",
                version_id="version:seed",
                source_doc_name="source",
                score=1.0,
            )
        ],
        as_of_date=None,
    )
    assert {path["edge_id"] for path in result.paths} == {
        "edge:self-cycle",
        "edge:document-cycle",
    }
    direct_queries = [
        parameters
        for query, parameters in store.queries
        if "MATCH (node)-[edge]-(other)" in query
    ]
    assert len(direct_queries) == config.expansion.legal_hops
    assert direct_queries[0]["node_ids"] == ["article:seed"]


def test_percentile_uses_nearest_rank() -> None:
    assert _percentile([1.0, 2.0, 3.0, 4.0], 0.95) == 4.0
    assert _percentile([], 0.95) == 0.0


class _IdentityStore:
    def __init__(self, nodes: list[dict[str, object]], edges: list[dict[str, object]]) -> None:
        self.nodes = nodes
        self.edges = edges

    def read(self, query: str, parameters: object = None) -> list[dict[str, object]]:
        del parameters
        return self.nodes if "labels(n)" in query else self.edges


def test_stale_database_guard(real_preflight: PreflightResult, config: Neo4jConfig) -> None:
    store = _IdentityStore(
        [{"id": "other", "labels": [config.graph.document_node_type]}],
        [],
    )
    with pytest.raises(Neo4jStaleDatabaseError, match="STALE_DATABASE"):
        assert_database_compatible(config, real_preflight, store)  # type: ignore[arg-type]


class _VectorMigrationStore(_IdentityStore):
    def __init__(
        self,
        nodes: list[dict[str, object]],
        edges: list[dict[str, object]],
        vector_row: dict[str, object],
    ) -> None:
        super().__init__(nodes, edges)
        self.vector_rows = [vector_row]
        self.writes: list[str] = []

    def read(self, query: str, parameters: object = None) -> list[dict[str, object]]:
        if query.startswith("SHOW VECTOR INDEXES"):
            return self.vector_rows
        return super().read(query, parameters)

    def write(self, query: str, parameters: object = None) -> dict[str, object]:
        del parameters
        self.writes.append(query)
        if query.startswith("DROP INDEX"):
            self.vector_rows = []
        return {}


def _database_identity_rows(
    preflight: PreflightResult,
) -> tuple[list[dict[str, object]], list[dict[str, object]]]:
    nodes = [
        {"id": node_id, "labels": [node_type]}
        for node_id, node_type in preflight.id_to_type.items()
    ]
    edges = [
        {
            "id": edge_id,
            "type": endpoints[0],
            "from_id": endpoints[1],
            "to_id": endpoints[2],
        }
        for edge_id, endpoints in preflight.relationship_endpoints.items()
    ]
    return nodes, edges


def _vector_index_row(
    config: Neo4jConfig,
    *,
    dimension: int,
    property_name: str | None = None,
) -> dict[str, object]:
    return {
        "name": config.vector_index.name,
        "entityType": "NODE",
        "labelsOrTypes": [config.vector_index.label],
        "properties": [property_name or config.vector_index.property],
        "state": "ONLINE",
        "populationPercent": 100.0,
        "failureMessage": "",
        "options": {
            "indexConfig": {
                "vector.dimensions": dimension,
                "vector.similarity_function": config.vector_index.similarity,
                "vector.quantization.enabled": config.vector_index.quantization_enabled,
                "vector.hnsw.m": config.vector_index.hnsw_m,
                "vector.hnsw.ef_construction": (
                    config.vector_index.hnsw_ef_construction
                ),
            }
        },
    }


def test_vector_index_migration_requires_confirmation(
    real_preflight: PreflightResult,
    config: Neo4jConfig,
) -> None:
    nodes, edges = _database_identity_rows(real_preflight)
    store = _VectorMigrationStore(
        nodes,
        edges,
        _vector_index_row(config, dimension=real_preflight.vector_dimension - 1),
    )
    with pytest.raises(Neo4jPhaseError, match="confirm-model-migration"):
        prepare_vector_index_migration(
            config,
            real_preflight,
            store,  # type: ignore[arg-type]
            confirm_model_migration=False,
        )


def test_vector_index_migration_is_dimension_only(
    real_preflight: PreflightResult,
    config: Neo4jConfig,
) -> None:
    nodes, edges = _database_identity_rows(real_preflight)
    store = _VectorMigrationStore(
        nodes,
        edges,
        _vector_index_row(
            config,
            dimension=real_preflight.vector_dimension - 1,
            property_name="other_embedding",
        ),
    )
    with pytest.raises(Neo4jPhaseError, match="non-dimension contract drift"):
        prepare_vector_index_migration(
            config,
            real_preflight,
            store,  # type: ignore[arg-type]
            confirm_model_migration=True,
        )
    assert store.writes == []


def test_vector_index_migration_drops_only_configured_stale_dimension(
    real_preflight: PreflightResult,
    config: Neo4jConfig,
) -> None:
    nodes, edges = _database_identity_rows(real_preflight)
    old_dimension = real_preflight.vector_dimension - 1
    store = _VectorMigrationStore(
        nodes,
        edges,
        _vector_index_row(config, dimension=old_dimension),
    )
    report = prepare_vector_index_migration(
        config,
        real_preflight,
        store,  # type: ignore[arg-type]
        confirm_model_migration=True,
    )
    assert report["status"] == "PREPARED"
    assert report["old_dimension"] == old_dimension
    assert report["new_dimension"] == real_preflight.vector_dimension
    assert report["database_reset"] is False
    assert store.writes == [f"DROP INDEX `{config.vector_index.name}` IF EXISTS"]


def test_connection_requires_environment(
    monkeypatch: pytest.MonkeyPatch,
    config: Neo4jConfig,
) -> None:
    for name in (
        config.connection.uri_environment,
        config.connection.user_environment,
        config.connection.password_environment,
        config.connection.database_environment,
    ):
        monkeypatch.delenv(name, raising=False)
    with pytest.raises(Neo4jPhaseError, match="Missing"):
        connection_settings(config)


def test_reset_requires_explicit_confirmation(config: Neo4jConfig) -> None:
    with pytest.raises(Neo4jPhaseError, match="confirm"):
        reset_neo4j_volume(config, confirm_reset=False)


class _RetrievalStore:
    def read(
        self,
        query: str,
        parameters: dict[str, object] | None = None,
    ) -> list[dict[str, object]]:
        assert parameters is not None
        assert parameters["domain"] == "lao_dong"
        assert parameters["as_of_date"] == date(2025, 1, 1)
        assert "pb[$effective_from_property] <= $as_of_date" in query
        return [
            {
                "dieu_id": "dieu:b",
                "owner_id": "khoan:b",
                "version_id": "version:b",
                "source_doc_name": "source",
                "score": 0.7,
            },
            {
                "dieu_id": "dieu:a",
                "owner_id": "khoan:a2",
                "version_id": "version:a2",
                "source_doc_name": "source",
                "score": 0.8,
            },
            {
                "dieu_id": "dieu:a",
                "owner_id": "khoan:a1",
                "version_id": "version:a1",
                "source_doc_name": "source",
                "score": 0.8,
            },
        ]


def test_retrieval_dedupes_with_stable_tie_break(config: Neo4jConfig) -> None:
    embedding_config = load_embedding_config()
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
        query_vectors={},
        exact_results={},
        phase5_runtime="latest",
        vector_dimension=embedding_config.model.expected_dimension,
        manifest_hash="0" * 64,
    )
    vector = [0.0] * preflight.vector_dimension
    vector[0] = 1.0
    retriever = Neo4jRetriever(
        config,
        embedding_config,
        load_domain_taxonomy(),
        preflight,
        _RetrievalStore(),  # type: ignore[arg-type]
    )
    results = retriever.retrieve_ann_shadow(
        RetrievalRequest(
            embedding=vector,
            query_text="test query",
            domain="lao_dong",
            as_of_date=date(2025, 1, 1),
            top_k=config.retrieval.top_k,
        ),
        candidate_k=config.retrieval.candidate_k[0],
    )
    assert [row.dieu_id for row in results] == ["dieu:a", "dieu:b"]
    assert results[0].version_id == "version:a1"


def test_runtime_has_no_corpus_specific_facts() -> None:
    source = "\n".join(
        (PROJECT_ROOT / "poc" / "src" / "legal_poc" / name).read_text(
            encoding="utf-8"
        )
        for name in ("neo4j_phase.py", "retrieval.py")
    )
    forbidden_literals = (
        "lao_dong",
        "giao_thong",
        "dat_dai",
        "db6194a4212bd8d00b29877bf10592a8a129fcdddaca408a78ef30ba9814e097",
        "2024-08-01",
        "van_ban:152668",
    )
    assert not any(value in source for value in forbidden_literals)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("1KiB", 1024),
        ("1.5 MiB", 1572864),
        ("2GB", 2_000_000_000),
        ("invalid", None),
    ],
)
def test_docker_memory_parser(text: str, expected: int | None) -> None:
    assert _memory_bytes(text) == expected


def test_phase6_status_rejects_stale_import_manifest() -> None:
    passed = {"status": "PASS"}
    result = phase6_status(
        input_manifest_hash="current",
        import_report={"status": "PASS", "input_manifest_hash": "stale"},
        index_report=passed,
        database_report=passed,
        retrieval_report=passed,
        temporal_report=passed,
        graph_report=passed,
        expansion_report=passed,
        timing_report=passed,
    )
    assert result["status"] == "NO_GO_PHASE_7"
    assert result["gates"]["input_contract"] == "FAIL"


@pytest.mark.skipif(
    os.environ.get("RUN_NEO4J_INTEGRATION") != "1",
    reason="Set RUN_NEO4J_INTEGRATION=1 for the authenticated local Neo4j suite",
)
def test_real_neo4j_retrieval_temporal_and_expansion() -> None:
    config = load_neo4j_config()
    embedding_config = load_embedding_config()
    taxonomy = load_domain_taxonomy()
    retrieval_gold = load_retrieval_gold()
    graph_gold = load_neo4j_graph_gold()
    preflight = validate_phase6_inputs(
        config,
        embedding_config,
        taxonomy,
        retrieval_gold,
        graph_gold,
    )
    with Neo4jStore(config) as store:
        retriever = Neo4jRetriever(
            config,
            embedding_config,
            taxonomy,
            preflight,
            store,
        )
        local = LocalExactRetriever(config, embedding_config, taxonomy)
        retrieval = evaluate_authoritative_retrieval(
            config,
            retrieval_gold,
            preflight,
            local,
            retriever,
            split="dev",
        )
        assert retrieval["status"] == "PASS"
        assert retrieval["backend_role"] == "authoritative"
        assert retrieval["sealed_test_execution_count"] == 0
        shadow = evaluate_ann_shadow(
            config,
            retrieval_gold,
            preflight,
            retriever,
            split="dev",
        )
        assert shadow["status"] == "PASS"
        assert shadow["promotion_eligible"] is False
        temporal = validate_temporal_from_database(
            config,
            load_temporal_expected(),
            load_temporal_rules(),
            store,
            split="all",
        )
        assert temporal["status"] == "PASS"
        assert temporal["passed"] == temporal["selected"]
        graph = validate_graph_fixtures(config, graph_gold, store, split="all")
        assert graph["status"] == "PASS"
        paths = validate_expansion_fixtures(
            config,
            graph_gold,
            retriever,
            split="dev",
        )
        assert paths["status"] == "PASS"
        expansion = evaluate_expansion(
            config,
            retrieval_gold,
            preflight,
            retriever,
            retrieval,
        )
        assert expansion["status"] == "PASS"
        assert expansion["seed_source"] == "local_exact_vectorized"
