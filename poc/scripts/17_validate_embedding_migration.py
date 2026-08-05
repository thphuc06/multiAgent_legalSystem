"""Validate an embedding-model migration across Phase 5 and Phase 6.

The original one-shot Phase 6 sealed split is never reopened here.  All
previously exposed retrieval queries are treated as post-promotion regression,
while fresh model-selection evidence is read from the separately frozen
candidate experiment.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
sys.stderr.reconfigure(encoding="utf-8")

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT / "poc" / "src"))

from legal_poc.environment import (  # noqa: E402
    load_domain_taxonomy,
    load_embedding_candidate_config,
    load_embedding_config,
    load_neo4j_config,
    load_neo4j_graph_gold,
    load_retrieval_gold,
    load_temporal_expected,
    load_temporal_rules,
)
from legal_poc.errors import Neo4jPhaseError  # noqa: E402
from legal_poc.io_utils import load_json, sha256_file, utc_now_iso, write_json  # noqa: E402
from legal_poc.neo4j_phase import (  # noqa: E402
    Neo4jRetriever,
    Neo4jStore,
    evaluate_expansion,
    evaluate_exposed_authoritative_regression,
    validate_database,
    validate_expansion_fixtures,
    validate_graph_fixtures,
    validate_phase6_inputs,
    validate_temporal_from_database,
    verify_docker_image,
)
from legal_poc.paths import BUILD_POC_DIR, NEO4J_DIR, REPORT_DIR  # noqa: E402
from legal_poc.retrieval import LocalExactRetriever  # noqa: E402


def _candidate_evidence(
    *,
    model_id: str,
    model_revision: str,
    phase3_hash: str,
) -> dict[str, object]:
    candidate = load_embedding_candidate_config()
    if (
        candidate.candidate.canonical_id != model_id
        or candidate.candidate.revision != model_revision
        or candidate.input_contract.phase3_hash != phase3_hash
    ):
        raise Neo4jPhaseError(
            "Selected-model experiment differs from the canonical embedding contract"
        )
    slug = model_id.lower().replace("/", "__").replace("-", "_")
    root = BUILD_POC_DIR / "embedding_candidates" / slug
    decision_path = root / "decision.json"
    sealed_state_path = root / "sealed_state.json"
    decision = load_json(decision_path)
    sealed = load_json(sealed_state_path)
    if (
        decision.get("status") != "PASS"
        or decision.get("decision") != "PROMOTE_CANDIDATE"
        or decision.get("reproducible") is not True
        or decision.get("phase3_hash") != phase3_hash
        or decision.get("sealed_test_execution_count") != 1
        or sealed.get("successful_executions") != 1
        or sealed.get("used_for_tuning") is not False
    ):
        raise Neo4jPhaseError("Selected-model comparison evidence is incomplete")
    return {
        "status": "PASS",
        "decision": decision["decision"],
        "decision_sha256": sha256_file(decision_path),
        "sealed_state_sha256": sha256_file(sealed_state_path),
        "sealed_test_execution_count": sealed["successful_executions"],
        "sealed_test_used_for_tuning": sealed["used_for_tuning"],
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--offline", action="store_true")
    args = parser.parse_args()
    try:
        config = load_neo4j_config()
        embedding = load_embedding_config()
        taxonomy = load_domain_taxonomy()
        retrieval_gold = load_retrieval_gold()
        graph_gold = load_neo4j_graph_gold()
        temporal_expected = load_temporal_expected()
        temporal_rules = load_temporal_rules()
        docker = verify_docker_image(config, offline=args.offline)
        preflight = validate_phase6_inputs(
            config,
            embedding,
            taxonomy,
            retrieval_gold,
            graph_gold,
        )
        selection = _candidate_evidence(
            model_id=embedding.model.canonical_id,
            model_revision=embedding.model.revision,
            phase3_hash=config.input_contract.phase3_hash,
        )
        local = LocalExactRetriever(config, embedding, taxonomy)
        with Neo4jStore(config) as store:
            database = validate_database(config, preflight, taxonomy, store)
            retriever = Neo4jRetriever(
                config,
                embedding,
                taxonomy,
                preflight,
                store,
            )
            retrieval = evaluate_exposed_authoritative_regression(
                config,
                retrieval_gold,
                preflight,
                local,
                retriever,
            )
            expansion = evaluate_expansion(
                config,
                retrieval_gold,
                preflight,
                retriever,
                retrieval,
            )
            expansion_fixtures = validate_expansion_fixtures(
                config,
                graph_gold,
                retriever,
                split="all",
            )
            graph = validate_graph_fixtures(
                config,
                graph_gold,
                store,
                split="all",
            )
            temporal = validate_temporal_from_database(
                config,
                temporal_expected,
                temporal_rules,
                store,
                split="all",
            )

        import_report = load_json(REPORT_DIR / "import_report.json")
        index_report = load_json(REPORT_DIR / "index_report.json")
        timing = load_json(REPORT_DIR / "phase6_remediation_timings.json")
        query_timing = load_json(REPORT_DIR / "phase6_query_embedding_timings.json")
        phase5 = load_json(BUILD_POC_DIR / "embedding" / "embedding_run.json")
        parity = load_json(REPORT_DIR / "embedding_parity.json")
        migration = import_report.get("vector_index_migration", {})
        index_dimension = (
            index_report.get("index", {})
            .get("options", {})
            .get("indexConfig", {})
            .get("vector.dimensions")
        )
        gates = {
            "selected_model_comparison": selection["status"],
            "phase5": phase5.get("status"),
            "database": database.get("status"),
            "import": import_report.get("status"),
            "import_performance": import_report.get("performance_status"),
            "index": index_report.get("status"),
            "local_exact": local.validation.get("status"),
            "exposed_retrieval_regression": retrieval.get("status"),
            "expansion": expansion.get("status"),
            "expansion_fixtures": expansion_fixtures.get("status"),
            "graph": graph.get("status"),
            "temporal": temporal.get("status"),
            "phase6_performance": timing.get("status"),
            "query_embedding_performance": query_timing.get("status"),
        }
        errors: list[str] = []
        accepted = {"PASS", "TECHNICAL_PASS"}
        errors.extend(
            f"{name} gate is {value}"
            for name, value in gates.items()
            if value not in accepted
        )
        if index_dimension != embedding.model.expected_dimension:
            errors.append("Neo4j vector-index dimension differs from Phase 5")
        if (
            migration.get("status") not in {"PREPARED", "NOT_REQUIRED"}
            or migration.get("database_reset") is not False
        ):
            errors.append("Controlled vector-index migration evidence is missing")
        if database.get("database_content_hash") != import_report.get(
            "idempotency", {}
        ).get("second_hash"):
            errors.append("Database content hash differs from import idempotency evidence")
        temporal_fixtures = temporal.get("fixtures", [])
        temporal_fixture_count = (
            len(temporal_fixtures)
            if isinstance(temporal_fixtures, list)
            else temporal_fixtures.get("selected")
            if isinstance(temporal_fixtures, dict)
            else None
        )
        result = {
            "schema_version": "1.0",
            "generated_at": utc_now_iso(),
            "status": "TECHNICAL_PASS" if not errors else "NO_GO_PHASE_7",
            "claim_ceiling": "TECHNICAL_PASS",
            "independent_legal_signoff": False,
            "q_and_a_ready": False,
            "phase3_hash": config.input_contract.phase3_hash,
            "input_manifest_hash": preflight.manifest_hash,
            "model": {
                "id": embedding.model.canonical_id,
                "revision": embedding.model.revision,
                "dimension": embedding.model.expected_dimension,
                "effective_max_seq_length": embedding.model.max_seq_length,
                "native_max_seq_length": embedding.model.native_max_seq_length,
            },
            "selection_evidence": selection,
            "runtime_comparison_status": parity.get("status"),
            "phase6_original_sealed_reexecuted": False,
            "regression_role": "all_original_queries_are_exposed_post_promotion",
            "vector_index_migration": migration,
            "database_content_hash": database.get("database_content_hash"),
            "local_manifest_hash": local.validation.get("manifest_hash"),
            "retrieval_metrics": retrieval.get("metrics"),
            "expansion_queries": len(expansion.get("queries", [])),
            "graph_fixtures": graph.get("selected"),
            "temporal_fixtures": temporal_fixture_count,
            "performance": {
                "import_index_elapsed_seconds": import_report.get(
                    "import_index_elapsed_seconds"
                ),
                "combined_p95_seconds": timing.get("latency_seconds", {})
                .get("combined", {})
                .get("p95"),
                "query_embedding_p95_seconds": query_timing.get(
                    "latency_seconds", {}
                ).get("p95"),
            },
            "docker": docker,
            "gates": gates,
            "errors": errors,
            "limitations": [
                "The original Phase 6 sealed split was not reopened.",
                "All original retrieval queries are exposed regression after promotion.",
                "Fresh model-selection sealed evidence is Codex-assisted, not legal sign-off.",
                "No Q&A, answer generation, agent, or LangGraph behavior is evaluated.",
            ],
        }
        write_json(
            REPORT_DIR / "phase6_embedding_migration_retrieval.json",
            retrieval,
        )
        write_json(
            REPORT_DIR / "phase6_embedding_migration_expansion.json",
            expansion,
        )
        write_json(
            REPORT_DIR / "phase6_embedding_migration_graph.json",
            graph,
        )
        write_json(
            REPORT_DIR / "phase6_embedding_migration_temporal.json",
            temporal,
        )
        write_json(NEO4J_DIR / "phase6_embedding_migration_run.json", result)
    except (Neo4jPhaseError, OSError, ValueError) as error:
        print(f"PHASE6_EMBEDDING_MIGRATION_FAIL: {error}", file=sys.stderr)
        return 2
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["status"] == "TECHNICAL_PASS" else 2


if __name__ == "__main__":
    raise SystemExit(main())
