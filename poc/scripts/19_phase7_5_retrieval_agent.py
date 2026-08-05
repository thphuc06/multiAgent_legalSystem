"""Run bounded Phase 7.5 development, freeze, sealed, replay, and final gates."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
sys.stderr.reconfigure(encoding="utf-8")

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT / "poc" / "src"))

from legal_poc.errors import RetrievalAgentError  # noqa: E402
from legal_poc.retrieval_agent import RetrievalAgentRuntime  # noqa: E402
from legal_poc.retrieval_agent_eval import (  # noqa: E402
    evaluate_fresh_stability,
    evaluate_negative,
    evaluate_split,
    execute_sealed_once,
    finalize_phase7_5,
    freeze_dev,
    replay_split,
)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--action",
        required=True,
        choices=[
            "validate",
            "negative",
            "seen",
            "dev",
            "stability",
            "all-dev",
            "freeze",
            "sealed",
            "replay",
            "finalize",
        ],
    )
    parser.add_argument(
        "--split",
        choices=["seen_regression", "dev", "sealed"],
    )
    parser.add_argument("--query-id")
    parser.add_argument("--confirm-sealed", action="store_true")
    return parser


def _run(args: argparse.Namespace) -> dict[str, object]:
    if args.action == "freeze":
        return freeze_dev()
    if args.action == "finalize":
        return finalize_phase7_5()
    with RetrievalAgentRuntime() as runtime:
        if args.action == "validate":
            return {
                "schema_version": "1.0",
                "status": "PASS",
                "gold_queries": len(runtime.gold.queries),
                "runtime_contract_hash": runtime.runtime_contract_hash,
                "artifact_hashes": runtime.artifact_hashes,
                "generator_manifest": runtime.phase7.generator_manifest,
                "database_content_hash": runtime.phase7.database_hash,
                "graph_nodes": sorted(runtime.subgraph.graph.get_graph().nodes),
            }
        if args.action == "negative":
            return evaluate_negative(runtime)
        if args.action == "seen":
            return evaluate_split(
                runtime,
                "seen_regression",
                cache_mode="read_write",
                query_id=args.query_id,
            )
        if args.action == "dev":
            return evaluate_split(
                runtime,
                "dev",
                cache_mode="read_write",
                query_id=args.query_id,
            )
        if args.action == "stability":
            return evaluate_fresh_stability(runtime)
        if args.action == "all-dev":
            results = {
                "negative": evaluate_negative(runtime),
                "seen_regression": evaluate_split(
                    runtime,
                    "seen_regression",
                    cache_mode="read_write",
                ),
                "dev": evaluate_split(
                    runtime,
                    "dev",
                    cache_mode="read_write",
                ),
            }
            if all(row["status"] == "PASS" for row in results.values()):
                results["fresh_stability"] = evaluate_fresh_stability(runtime)
            return {
                "schema_version": "1.0",
                "status": (
                    "PASS"
                    if len(results) == 4
                    and all(row["status"] == "PASS" for row in results.values())
                    else "FAIL"
                ),
                "results": results,
            }
        if args.action == "sealed":
            return execute_sealed_once(runtime, confirmed=args.confirm_sealed)
        if args.action == "replay":
            if args.split is None:
                raise RetrievalAgentError("--split is required for replay")
            return replay_split(runtime, args.split)
    raise RetrievalAgentError(f"Unsupported action: {args.action}")


def main() -> int:
    args = _parser().parse_args()
    try:
        result = _run(args)
        print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
        return 0 if result.get("status") in {
            "PASS",
            "GO_NEXT_DETERMINISTIC_VERIFICATION",
        } or result.get("state") == "FROZEN_FOR_SEALED" else 1
    except (RetrievalAgentError, ValueError) as error:
        print(f"PHASE7_5_FAIL: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
