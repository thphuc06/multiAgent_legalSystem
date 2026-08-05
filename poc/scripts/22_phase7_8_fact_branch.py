"""Run Phase 7.8 compatibility, development, freeze, sealed, replay, and
final gates for THIEU_FACT / OpenQuestion fact-branch detection."""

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
from legal_poc.specialist_eval import (  # noqa: E402
    evaluate_fact_branch_fresh_stability,
    evaluate_fact_branch_split,
    execute_fact_branch_sealed_once,
    finalize_phase7_8,
    freeze_phase7_8,
    replay_fact_branch_split,
    run_compatibility_regression,
)
from legal_poc.specialist_lao_dong import SpecialistRuntime, load_fact_branch_gold  # noqa: E402


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--action",
        required=True,
        choices=[
            "validate",
            "compatibility",
            "negative",
            "dev",
            "stability",
            "all-dev",
            "freeze",
            "sealed",
            "replay",
            "finalize",
        ],
    )
    parser.add_argument("--split", choices=["dev", "negative", "sealed"])
    parser.add_argument("--confirm-sealed", action="store_true")
    return parser


def _run(args: argparse.Namespace) -> dict[str, object]:
    if args.action == "freeze":
        return freeze_phase7_8()
    if args.action == "finalize":
        return finalize_phase7_8()
    with SpecialistRuntime() as runtime:
        gold = load_fact_branch_gold()
        if args.action == "validate":
            return {
                "schema_version": "1.0",
                "status": "PASS",
                "fixture_count": len(gold.fixtures),
                "fact_catalog_entries": len(runtime.fact_catalog.entries),
                "runtime_contract_hash": runtime.runtime_contract_hash,
            }
        if args.action == "compatibility":
            return run_compatibility_regression(runtime)
        if args.action == "negative":
            return evaluate_fact_branch_split(runtime, gold.fixtures, "negative")
        if args.action == "dev":
            return evaluate_fact_branch_split(runtime, gold.fixtures, "dev")
        if args.action == "stability":
            return evaluate_fact_branch_fresh_stability(runtime, gold.fixtures)
        if args.action == "all-dev":
            results = {
                "compatibility": run_compatibility_regression(runtime),
                "negative": evaluate_fact_branch_split(runtime, gold.fixtures, "negative"),
                "dev": evaluate_fact_branch_split(runtime, gold.fixtures, "dev"),
            }
            if all(row["status"] == "PASS" for row in results.values()):
                results["fresh_stability"] = evaluate_fact_branch_fresh_stability(
                    runtime, gold.fixtures
                )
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
            return execute_fact_branch_sealed_once(
                runtime, gold.fixtures, confirmed=args.confirm_sealed
            )
        if args.action == "replay":
            if args.split is None:
                raise RetrievalAgentError("--split is required for replay")
            return replay_fact_branch_split(runtime, gold.fixtures, args.split)
    raise RetrievalAgentError(f"Unsupported action: {args.action}")


def main() -> int:
    args = _parser().parse_args()
    try:
        result = _run(args)
        print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
        return (
            0
            if result.get("status") in {"PASS", "GO_NEXT_FACT_BRANCH_EXTENSION"}
            or result.get("state") == "FROZEN_FOR_SEALED"
            else 1
        )
    except (RetrievalAgentError, ValueError) as error:
        print(f"PHASE7_8_FAIL: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
