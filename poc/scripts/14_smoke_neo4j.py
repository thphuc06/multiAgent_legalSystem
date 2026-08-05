"""Run Phase 6 ANN, temporal, graph-expansion, and performance gates."""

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
    benchmark_retrieval_and_expansion,
    evaluate_ann_retrieval,
    evaluate_expansion,
    phase6_status,
    validate_graph_fixtures,
    validate_phase6_inputs,
    validate_temporal_from_database,
    verify_docker_image,
    write_phase6_reports,
)
from legal_poc.paths import NEO4J_DIR, REPORT_DIR  # noqa: E402


def _enrich_timing_report(timing: dict[str, object]) -> None:
    query_timing_path = REPORT_DIR / "phase6_query_embedding_timings.json"
    import_path = REPORT_DIR / "import_report.json"
    hardware_path = PROJECT_ROOT / "reference_hardware.json"
    if query_timing_path.exists():
        query_timing = load_json(query_timing_path)
        timing["query_embedding"] = query_timing
        if query_timing.get("status") != "PASS":
            timing["status"] = "FAIL"
            timing.setdefault("errors", []).append(
                "Phase 6 query-embedding benchmark did not pass"
            )
    if import_path.exists():
        import_report = load_json(import_path)
        timing["import_and_index"] = {
            "status": import_report.get("performance_status"),
            "elapsed_seconds": import_report.get("import_index_elapsed_seconds"),
            "peak_container_memory_bytes": import_report.get(
                "peak_container_memory_bytes"
            ),
        }
        if import_report.get("performance_status") != "PASS":
            timing["status"] = "FAIL"
            timing.setdefault("errors", []).append(
                "Phase 6 import and index benchmark did not pass"
            )
    if hardware_path.exists():
        timing["reference_hardware"] = load_json(hardware_path)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--action",
        choices=("retrieval", "temporal", "expansion", "benchmark", "all"),
        required=True,
    )
    parser.add_argument("--split", choices=("dev", "test", "all"), default="all")
    parser.add_argument("--offline", action="store_true")
    args = parser.parse_args()
    try:
        config = load_neo4j_config()
        embedding_config = load_embedding_config()
        taxonomy = load_domain_taxonomy()
        retrieval_gold = load_retrieval_gold()
        graph_gold = load_neo4j_graph_gold()
        temporal_expected = load_temporal_expected()
        temporal_rules = load_temporal_rules()
        verify_docker_image(config, offline=args.offline)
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
            if args.action == "temporal":
                result = validate_temporal_from_database(
                    config,
                    temporal_expected,
                    temporal_rules,
                    store,
                    split=args.split,
                )
                write_phase6_reports(temporal_report=result)
            else:
                retrieval = evaluate_ann_retrieval(
                    config,
                    retrieval_gold,
                    preflight,
                    retriever,
                )
                if args.action == "retrieval":
                    result = retrieval
                    write_phase6_reports(retrieval_report=retrieval)
                else:
                    expansion = evaluate_expansion(
                        config,
                        retrieval_gold,
                        preflight,
                        retriever,
                        retrieval,
                    )
                    if args.action == "expansion":
                        result = expansion
                        write_phase6_reports(
                            retrieval_report=retrieval,
                            expansion_report=expansion,
                        )
                    else:
                        timing = benchmark_retrieval_and_expansion(
                            config,
                            retrieval_gold,
                            preflight,
                            retriever,
                            candidate_k=(
                                retrieval["selected_candidate_k"]
                                or max(config.retrieval.candidate_k)
                            ),
                        )
                        _enrich_timing_report(timing)
                        if args.action == "benchmark":
                            result = timing
                            write_phase6_reports(
                                retrieval_report=retrieval,
                                expansion_report=expansion,
                                timing_report=timing,
                            )
                        else:
                            temporal = validate_temporal_from_database(
                                config,
                                temporal_expected,
                                temporal_rules,
                                store,
                                split="all",
                            )
                            graph = validate_graph_fixtures(
                                config,
                                graph_gold,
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
                                retrieval_report=retrieval,
                                temporal_report=temporal,
                                graph_report=graph,
                                expansion_report=expansion,
                                timing_report=timing,
                            )
                            run.update(
                                {
                                    "phase3_hash": config.input_contract.phase3_hash,
                                    "input_manifest_hash": preflight.manifest_hash,
                                    "selected_candidate_k": retrieval[
                                        "selected_candidate_k"
                                    ],
                                }
                            )
                            write_phase6_reports(
                                retrieval_report=retrieval,
                                temporal_report=temporal,
                                graph_report=graph,
                                expansion_report=expansion,
                                timing_report=timing,
                                run_report=run,
                            )
                            result = run
    except (Neo4jPhaseError, OSError, ValueError, StopIteration) as error:
        blocked = {
            "schema_version": "1.0",
            "status": "BLOCKED_ENVIRONMENT"
            if "Docker daemon" in str(error) or "connect" in str(error).lower()
            else "NO_GO_PHASE_7",
            "claim_ceiling": "TECHNICAL_PASS",
            "independent_legal_signoff": False,
            "errors": [str(error)],
        }
        NEO4J_DIR.mkdir(parents=True, exist_ok=True)
        print(f"NEO4J_PHASE6_FAIL: {error}", file=sys.stderr)
        print(json.dumps(blocked, ensure_ascii=False, indent=2))
        return 2
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result.get("status") in {"PASS", "TECHNICAL_PASS"} else 2


if __name__ == "__main__":
    raise SystemExit(main())
