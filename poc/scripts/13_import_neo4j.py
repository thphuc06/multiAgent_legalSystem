"""Preflight, import, index, validate, or explicitly reset Phase 6 Neo4j."""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
sys.stderr.reconfigure(encoding="utf-8")

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT / "poc" / "src"))

from legal_poc.environment import (  # noqa: E402
    load_domain_taxonomy,
    load_embedding_config,
    load_neo4j_config,
    load_neo4j_graph_gold,
    load_retrieval_gold,
)
from legal_poc.errors import Neo4jPhaseError  # noqa: E402
from legal_poc.neo4j_phase import (  # noqa: E402
    DockerMemorySampler,
    Neo4jStore,
    create_vector_index,
    import_graph,
    preflight_report,
    prepare_vector_index_migration,
    reset_neo4j_volume,
    validate_database,
    validate_phase6_inputs,
    verify_docker_image,
    write_phase6_reports,
)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--action",
        choices=("preflight", "import", "validate", "all", "reset"),
        required=True,
    )
    parser.add_argument("--offline", action="store_true")
    parser.add_argument("--confirm-reset", action="store_true")
    parser.add_argument(
        "--rebuild-vector-index",
        action="store_true",
        help="Allow a dimension-only migration of the configured vector index.",
    )
    parser.add_argument("--confirm-model-migration", action="store_true")
    args = parser.parse_args()
    config = load_neo4j_config()
    if args.action == "reset":
        try:
            result = reset_neo4j_volume(config, confirm_reset=args.confirm_reset)
        except Neo4jPhaseError as error:
            print(f"NEO4J_PHASE6_FAIL: {error}", file=sys.stderr)
            return 2
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    try:
        embedding_config = load_embedding_config()
        taxonomy = load_domain_taxonomy()
        retrieval_gold = load_retrieval_gold()
        graph_gold = load_neo4j_graph_gold()
        docker = verify_docker_image(config, offline=args.offline)
        preflight = validate_phase6_inputs(
            config,
            embedding_config,
            taxonomy,
            retrieval_gold,
            graph_gold,
        )
        preflight_payload = preflight_report(config, preflight)
        preflight_payload["docker"] = docker
        write_phase6_reports(preflight=preflight_payload)
        if args.action == "preflight":
            result = preflight_payload
        else:
            with Neo4jStore(config) as store:
                if args.action == "validate":
                    if args.rebuild_vector_index:
                        raise Neo4jPhaseError(
                            "--rebuild-vector-index is only valid with import or all"
                        )
                    result = validate_database(config, preflight, taxonomy, store)
                    write_phase6_reports(database_report=result)
                else:
                    with DockerMemorySampler(
                        config.docker.container_name
                    ) as container_memory:
                        started = time.perf_counter()
                        migration_report = None
                        if args.rebuild_vector_index:
                            migration_report = prepare_vector_index_migration(
                                config,
                                preflight,
                                store,
                                confirm_model_migration=args.confirm_model_migration,
                            )
                        first_import = import_graph(config, preflight, store)
                        index_report = create_vector_index(config, preflight, store)
                        if migration_report is not None:
                            migration_report["resulting_index_status"] = index_report[
                                "status"
                            ]
                            first_import["vector_index_migration"] = migration_report
                        first_validation = validate_database(
                            config,
                            preflight,
                            taxonomy,
                            store,
                        )
                        if args.action == "all":
                            second_import = import_graph(config, preflight, store)
                            second_validation = validate_database(
                                config,
                                preflight,
                                taxonomy,
                                store,
                            )
                            hash_match = (
                                first_validation["database_content_hash"]
                                == second_validation["database_content_hash"]
                            )
                            first_import["idempotency"] = {
                                "status": "PASS" if hash_match else "FAIL",
                                "second_database_mode": second_import["database_mode"],
                                "content_hash_match": hash_match,
                                "first_hash": first_validation[
                                    "database_content_hash"
                                ],
                                "second_hash": second_validation[
                                    "database_content_hash"
                                ],
                            }
                            if not hash_match:
                                first_import["status"] = "FAIL"
                            database_report = second_validation
                        else:
                            database_report = first_validation
                        elapsed = time.perf_counter() - started
                    first_import["import_index_elapsed_seconds"] = elapsed
                    first_import["peak_container_memory_bytes"] = (
                        container_memory.peak_bytes
                    )
                    first_import["container_memory_samples"] = container_memory.samples
                    first_import["performance_status"] = (
                        "PASS"
                        if elapsed / 60 <= config.performance.import_index_max_minutes
                        else "FAIL"
                    )
                    if first_import["performance_status"] == "FAIL":
                        first_import["status"] = "FAIL"
                    write_phase6_reports(
                        import_report=first_import,
                        index_report=index_report,
                        database_report=database_report,
                    )
                    result = {
                        "status": (
                            "PASS"
                            if all(
                                row.get("status") == "PASS"
                                for row in (first_import, index_report, database_report)
                            )
                            else "NO_GO_PHASE_7"
                        ),
                        "import": first_import,
                        "index": index_report,
                        "database": database_report,
                    }
    except (Neo4jPhaseError, OSError, ValueError) as error:
        print(f"NEO4J_PHASE6_FAIL: {error}", file=sys.stderr)
        return 2
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result.get("status") in {"PASS", "TECHNICAL_PASS"} else 2


if __name__ == "__main__":
    raise SystemExit(main())
