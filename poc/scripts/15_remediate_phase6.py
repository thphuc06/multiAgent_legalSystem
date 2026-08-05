"""Build and evaluate the approved Phase 6 exact-local remediation."""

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
    load_embedding_config,
    load_neo4j_config,
    load_neo4j_graph_gold,
    load_retrieval_gold,
    load_temporal_expected,
    load_temporal_rules,
)
from legal_poc.errors import Neo4jPhaseError  # noqa: E402
from legal_poc.io_utils import load_json  # noqa: E402
from legal_poc.neo4j_phase import (  # noqa: E402
    Neo4jRetriever,
    Neo4jStore,
    benchmark_authoritative_retrieval_and_expansion,
    evaluate_ann_shadow,
    evaluate_authoritative_retrieval,
    evaluate_expansion,
    phase6_status,
    validate_expansion_fixtures,
    validate_graph_fixtures,
    validate_phase6_inputs,
    validate_temporal_from_database,
    verify_docker_image,
    write_phase6_remediation_reports,
)
from legal_poc.paths import NEO4J_DIR, REPORT_DIR  # noqa: E402
from legal_poc.retrieval import (  # noqa: E402
    LocalExactRetriever,
    build_local_exact_artifacts,
    validate_local_exact_artifacts,
)

DEV_REPORT_PATH = REPORT_DIR / "phase6_authoritative_retrieval_dev.json"
SEALED_REPORT_PATH = REPORT_DIR / "phase6_authoritative_retrieval_sealed.json"
TIMING_REPORT_PATH = REPORT_DIR / "phase6_remediation_timings.json"
QUERY_TIMING_REPORT_PATH = REPORT_DIR / "phase6_query_embedding_timings.json"
IMPORT_REPORT_PATH = REPORT_DIR / "import_report.json"
REFERENCE_HARDWARE_PATH = PROJECT_ROOT / "reference_hardware.json"


def _load_contract() -> tuple[object, ...]:
    return (
        load_neo4j_config(),
        load_embedding_config(),
        load_domain_taxonomy(),
        load_retrieval_gold(),
        load_neo4j_graph_gold(),
        load_temporal_expected(),
        load_temporal_rules(),
    )


def _local_artifact_report(config: object, validation: dict[str, object]) -> dict[str, object]:
    return {
        "schema_version": "1.0",
        "status": validation["status"],
        "backend": config.retrieval.authoritative_backend,
        "manifest_hash": validation["manifest_hash"],
        "rows": validation["rows"],
        "dimension": validation["dimension"],
        "dtype": validation["dtype"],
        "c_contiguous": validation["c_contiguous"],
        "matrix_bytes": validation["matrix_bytes"],
        "load_seconds": validation["load_seconds"],
        "minimum_norm": validation["minimum_norm"],
        "maximum_norm": validation["maximum_norm"],
        "output_sha256": validation["output_sha256"],
    }


def _validated_sealed_report(
    *,
    config: object,
    local: LocalExactRetriever,
) -> dict[str, object]:
    if not SEALED_REPORT_PATH.is_file():
        raise Neo4jPhaseError("The one-time sealed retrieval report does not exist")
    report = load_json(SEALED_REPORT_PATH)
    if (
        report.get("status") != "TECHNICAL_PASS"
        or report.get("sealed_test_execution_count")
        != config.retrieval.sealed_execution_limit
        or report.get("backend") != config.retrieval.authoritative_backend
        or report.get("config_rule_version") != config.rule_version
        or report.get("local_manifest_hash") != local.validation["manifest_hash"]
    ):
        raise Neo4jPhaseError("The sealed retrieval report is stale or did not pass")
    return report


def _validated_timing_report(
    *,
    config: object,
    embedding_config: object,
    local: LocalExactRetriever,
) -> dict[str, object]:
    required_paths = (
        TIMING_REPORT_PATH,
        QUERY_TIMING_REPORT_PATH,
        IMPORT_REPORT_PATH,
        REFERENCE_HARDWARE_PATH,
    )
    missing = [str(path) for path in required_paths if not path.is_file()]
    if missing:
        raise Neo4jPhaseError(f"Phase 6 timing evidence is missing: {missing}")

    timing = load_json(TIMING_REPORT_PATH)
    query_timing = load_json(QUERY_TIMING_REPORT_PATH)
    import_report = load_json(IMPORT_REPORT_PATH)
    reference_hardware = load_json(REFERENCE_HARDWARE_PATH)
    combined = timing.get("latency_seconds", {}).get("combined", {})
    query_contract = query_timing.get("model_contract", {})
    errors = []
    if timing.get("status") != "PASS":
        errors.append("authoritative retrieval/expansion benchmark did not pass")
    if timing.get("backend") != config.retrieval.authoritative_backend:
        errors.append("authoritative timing backend is stale")
    if timing.get("query_scope") != "dev":
        errors.append("authoritative timing must use the dev split only")
    if timing.get("measured_runs") != config.performance.measured_query_runs:
        errors.append("authoritative measured-run count differs from config")
    if timing.get("concurrency") != config.performance.concurrency:
        errors.append("authoritative benchmark concurrency differs from config")
    if combined.get("p95", float("inf")) > config.performance.cypher_p95_max_seconds:
        errors.append("authoritative retrieval/expansion p95 exceeds config")
    if (
        timing.get("matrix_load_seconds", float("inf"))
        > config.retrieval.local_exact.maximum_load_seconds
        or timing.get("matrix_bytes") != local.validation["matrix_bytes"]
    ):
        errors.append("authoritative matrix timing evidence is stale")
    if (
        query_timing.get("status") != "PASS"
        or query_timing.get("measured_runs") != config.performance.query_embedding_runs
        or query_timing.get("offline") is not True
        or query_timing.get("cuda_synchronized") is not True
        or query_contract.get("dimension")
        != embedding_config.model.expected_dimension
        or query_contract.get("max_seq_length")
        != embedding_config.model.max_seq_length
        or query_contract.get("effective_prefixes_empty") is not True
    ):
        errors.append("query-embedding timing evidence is stale or incomplete")
    if (
        import_report.get("status") != "PASS"
        or import_report.get("performance_status") != "PASS"
        or import_report.get("import_index_elapsed_seconds", float("inf"))
        > config.performance.import_index_max_minutes * 60
    ):
        errors.append("import/index timing evidence is stale or failed")
    if errors:
        raise Neo4jPhaseError("; ".join(errors))
    return {
        **timing,
        "query_embedding": query_timing,
        "import_and_index": {
            "status": import_report["performance_status"],
            "elapsed_seconds": import_report["import_index_elapsed_seconds"],
            "peak_container_memory_bytes": import_report[
                "peak_container_memory_bytes"
            ],
        },
        "reference_hardware": reference_hardware,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--action",
        choices=(
            "build",
            "validate",
            "dev",
            "all-dev",
            "sealed",
            "expansion",
            "benchmark",
            "finalize",
        ),
        required=True,
    )
    parser.add_argument("--split", choices=("dev", "all"), default="dev")
    parser.add_argument("--offline", action="store_true")
    parser.add_argument("--confirm-sealed", action="store_true")
    args = parser.parse_args()
    try:
        (
            config,
            embedding_config,
            taxonomy,
            retrieval_gold,
            graph_gold,
            temporal_expected,
            temporal_rules,
        ) = _load_contract()
        if args.action == "build":
            result = build_local_exact_artifacts(
                config,
                embedding_config,
                taxonomy,
            )
            write_phase6_remediation_reports(local_artifact_report=result)
        elif args.action == "validate":
            validation = validate_local_exact_artifacts(
                config,
                embedding_config,
                taxonomy,
            )
            result = _local_artifact_report(config, validation)
            write_phase6_remediation_reports(local_artifact_report=result)
        else:
            verify_docker_image(config, offline=args.offline)
            preflight = validate_phase6_inputs(
                config,
                embedding_config,
                taxonomy,
                retrieval_gold,
                graph_gold,
            )
            local = LocalExactRetriever(config, embedding_config, taxonomy)
            local_report = _local_artifact_report(config, local.validation)
            remediation_run_path = NEO4J_DIR / "phase6_remediation_run.json"
            if args.action == "finalize" and remediation_run_path.is_file():
                existing = load_json(remediation_run_path)
                if (
                    existing.get("status") != "TECHNICAL_PASS"
                    or existing.get("input_manifest_hash") != preflight.manifest_hash
                    or existing.get("sealed_test_execution_count")
                    != config.retrieval.sealed_execution_limit
                ):
                    raise Neo4jPhaseError(
                        "Existing Phase 6 remediation run is stale or incomplete"
                    )
                result = {**existing, "replay_validation_only": True}
                print(json.dumps(result, ensure_ascii=False, indent=2))
                return 0
            with Neo4jStore(config) as store:
                neo4j_retriever = Neo4jRetriever(
                    config,
                    embedding_config,
                    taxonomy,
                    preflight,
                    store,
                )
                if args.action in {"dev", "all-dev"}:
                    dev = evaluate_authoritative_retrieval(
                        config,
                        retrieval_gold,
                        preflight,
                        local,
                        neo4j_retriever,
                        split="dev",
                    )
                    ann_shadow = evaluate_ann_shadow(
                        config,
                        retrieval_gold,
                        preflight,
                        neo4j_retriever,
                        split="dev",
                    )
                    expansion = evaluate_expansion(
                        config,
                        retrieval_gold,
                        preflight,
                        neo4j_retriever,
                        dev,
                    )
                    expansion_fixtures = validate_expansion_fixtures(
                        config,
                        graph_gold,
                        neo4j_retriever,
                        split="dev",
                    )
                    write_phase6_remediation_reports(
                        local_artifact_report=local_report,
                        dev_retrieval_report=dev,
                        ann_shadow_report=ann_shadow,
                        expansion_report=expansion,
                        expansion_fixture_report=expansion_fixtures,
                    )
                    if args.action == "dev":
                        result = dev
                    else:
                        graph = validate_graph_fixtures(
                            config,
                            graph_gold,
                            store,
                            split="dev",
                        )
                        temporal = validate_temporal_from_database(
                            config,
                            temporal_expected,
                            temporal_rules,
                            store,
                            split="dev",
                        )
                        write_phase6_remediation_reports(
                            graph_report=graph,
                            temporal_report=temporal,
                        )
                        gates = {
                            "local_artifact": local_report["status"],
                            "retrieval": dev["status"],
                            "ann_shadow": ann_shadow["status"],
                            "expansion": expansion["status"],
                            "expansion_fixtures": expansion_fixtures["status"],
                            "graph_integrity": graph["status"],
                            "temporal": temporal["status"],
                        }
                        result = {
                            "schema_version": "1.0",
                            "status": (
                                "PASS"
                                if all(value == "PASS" for value in gates.values())
                                else "NO_GO_PHASE_7"
                            ),
                            "scope": "dev_only",
                            "sealed_test_execution_count": 0,
                            "gates": gates,
                        }
                elif args.action == "sealed":
                    if SEALED_REPORT_PATH.exists():
                        result = _validated_sealed_report(config=config, local=local)
                        result = {**result, "replay_validation_only": True}
                    else:
                        if not args.confirm_sealed:
                            raise Neo4jPhaseError(
                                "The sealed split requires --confirm-sealed"
                            )
                        if not DEV_REPORT_PATH.is_file():
                            raise Neo4jPhaseError(
                                "The sealed split requires a frozen dev report"
                            )
                        dev = load_json(DEV_REPORT_PATH)
                        result = evaluate_authoritative_retrieval(
                            config,
                            retrieval_gold,
                            preflight,
                            local,
                            neo4j_retriever,
                            split="test",
                            dev_report=dev,
                        )
                        write_phase6_remediation_reports(
                            sealed_retrieval_report=result
                        )
                elif args.action == "benchmark":
                    result = benchmark_authoritative_retrieval_and_expansion(
                        config,
                        retrieval_gold,
                        preflight,
                        local,
                        neo4j_retriever,
                        split="dev",
                    )
                    write_phase6_remediation_reports(timing_report=result)
                else:
                    sealed = _validated_sealed_report(config=config, local=local)
                    if args.action == "expansion":
                        retrieval_report = (
                            load_json(DEV_REPORT_PATH)
                            if args.split == "dev"
                            else sealed
                        )
                        result = evaluate_expansion(
                            config,
                            retrieval_gold,
                            preflight,
                            neo4j_retriever,
                            retrieval_report,
                        )
                        fixture_result = validate_expansion_fixtures(
                            config,
                            graph_gold,
                            neo4j_retriever,
                            split=args.split,
                        )
                        write_phase6_remediation_reports(
                            expansion_report=result,
                            expansion_fixture_report=fixture_result,
                        )
                    else:
                        expansion = evaluate_expansion(
                            config,
                            retrieval_gold,
                            preflight,
                            neo4j_retriever,
                            sealed,
                        )
                        expansion_fixtures = validate_expansion_fixtures(
                            config,
                            graph_gold,
                            neo4j_retriever,
                            split="all",
                        )
                        ann_shadow_path = REPORT_DIR / "phase6_ann_shadow.json"
                        if not ann_shadow_path.is_file():
                            raise Neo4jPhaseError(
                                "Finalization requires the frozen dev ANN shadow report"
                            )
                        ann_shadow = load_json(ann_shadow_path)
                        if (
                            ann_shadow.get("status") != "PASS"
                            or ann_shadow.get("split") != "dev"
                            or ann_shadow.get("backend")
                            != config.retrieval.shadow_backend
                        ):
                            raise Neo4jPhaseError(
                                "The frozen dev ANN shadow report is stale"
                            )
                        timing = _validated_timing_report(
                            config=config,
                            embedding_config=embedding_config,
                            local=local,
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
                        database_report = load_json(
                            REPORT_DIR / "database_integrity_report.json"
                        )
                        run = phase6_status(
                            input_manifest_hash=preflight.manifest_hash,
                            import_report=import_report,
                            index_report=index_report,
                            database_report=database_report,
                            retrieval_report=sealed,
                            temporal_report=temporal,
                            graph_report=graph,
                            expansion_report=expansion,
                            timing_report=timing,
                            retrieval_artifact_report=local_report,
                            expansion_fixture_report=expansion_fixtures,
                        )
                        run.update(
                            {
                                "phase3_hash": config.input_contract.phase3_hash,
                                "input_manifest_hash": preflight.manifest_hash,
                                "retrieval_backend": (
                                    config.retrieval.authoritative_backend
                                ),
                                "ann_backend_role": "shadow_diagnostic",
                                "sealed_test_execution_count": sealed[
                                    "sealed_test_execution_count"
                                ],
                            }
                        )
                        write_phase6_remediation_reports(
                            local_artifact_report=local_report,
                            sealed_retrieval_report=sealed,
                            ann_shadow_report=ann_shadow,
                            expansion_report=expansion,
                            expansion_fixture_report=expansion_fixtures,
                            timing_report=timing,
                            run_report=run,
                        )
                        result = run
    except (Neo4jPhaseError, OSError, ValueError, KeyError) as error:
        blocked = {
            "schema_version": "1.0",
            "status": (
                "BLOCKED_ENVIRONMENT"
                if "Docker daemon" in str(error) or "connect" in str(error).lower()
                else "NO_GO_PHASE_7"
            ),
            "claim_ceiling": "TECHNICAL_PASS",
            "independent_legal_signoff": False,
            "errors": [str(error)],
        }
        NEO4J_DIR.mkdir(parents=True, exist_ok=True)
        print(f"PHASE6_REMEDIATION_FAIL: {error}", file=sys.stderr)
        print(json.dumps(blocked, ensure_ascii=False, indent=2))
        return 2
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result.get("status") in {"PASS", "TECHNICAL_PASS"} else 2


if __name__ == "__main__":
    raise SystemExit(main())
