"""Build, compare, validate, and benchmark Phase 5 embeddings."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
sys.stderr.reconfigure(encoding="utf-8")

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT / "poc" / "src"))

from legal_poc.embedding import (  # noqa: E402
    benchmark_query_embeddings,
    build_embedding_run,
    compare_and_promote,
    evaluate_runtime_retrieval,
    promote_latest_from_model_comparison,
    promote_latest_same_model_refresh,
    validate_promoted_artifacts,
    write_performance_report,
)
from legal_poc.environment import (  # noqa: E402
    load_domain_taxonomy,
    load_embedding_candidate_config,
    load_embedding_config,
    load_neo4j_config,
    load_retrieval_gold,
)
from legal_poc.errors import PocError  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--action",
        choices=(
            "build",
            "evaluate",
            "compare-promote",
            "promote-selected-model",
            "promote-same-model",
            "validate",
            "performance",
            "query-performance",
        ),
        required=True,
    )
    parser.add_argument("--runtime", choices=("baseline", "latest"))
    parser.add_argument("--slot")
    parser.add_argument("--device", choices=("cpu", "cuda"), default="cpu")
    parser.add_argument("--split", choices=("dev", "test", "all"), default="all")
    parser.add_argument(
        "--performance-slots",
        nargs="+",
        help="Three or more measured warm-run slot names.",
    )
    args = parser.parse_args()
    if args.action in {"build", "evaluate"} and (not args.runtime or not args.slot):
        parser.error(f"--action {args.action} requires --runtime and --slot")
    if args.action == "performance" and (not args.runtime or not args.performance_slots):
        parser.error("--action performance requires --runtime and --performance-slots")
    if args.action == "query-performance" and not args.runtime:
        parser.error("--action query-performance requires --runtime")

    try:
        config = load_embedding_config()
        taxonomy = load_domain_taxonomy()
        gold = load_retrieval_gold()
        if args.action == "build":
            result = build_embedding_run(
                config,
                taxonomy,
                gold,
                runtime=args.runtime,
                slot=args.slot,
                device=args.device,
            )
        elif args.action == "evaluate":
            result = evaluate_runtime_retrieval(
                config,
                taxonomy,
                gold,
                runtime=args.runtime,
                slot=args.slot,
                split=args.split,
            )
        elif args.action == "compare-promote":
            result = compare_and_promote(config, taxonomy, gold)
        elif args.action == "promote-selected-model":
            result = promote_latest_from_model_comparison(
                config,
                taxonomy,
                gold,
                load_embedding_candidate_config(),
            )
        elif args.action == "promote-same-model":
            result = promote_latest_same_model_refresh(config, taxonomy, gold)
        elif args.action == "validate":
            result = validate_promoted_artifacts(config, taxonomy, gold)
        elif args.action == "performance":
            result = write_performance_report(
                config,
                runtime=args.runtime,
                slots=args.performance_slots,
            )
        else:
            neo4j_config = load_neo4j_config()
            result = benchmark_query_embeddings(
                config,
                gold,
                runtime=args.runtime,
                device=args.device,
                measured_runs=neo4j_config.performance.query_embedding_runs,
            )
    except (PocError, OSError, ValueError) as error:
        print(f"EMBEDDING_PHASE5_FAIL: {error}", file=sys.stderr)
        return 2
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
