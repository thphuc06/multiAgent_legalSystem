"""Run Phase 14 isolated multi-label Triage / Router component gates."""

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
from legal_poc.triage_eval import (  # noqa: E402
    evaluate_fresh_stability_14,
    evaluate_split_14,
    finalize_phase14,
    freeze_dev_14,
    run_sealed_14,
    validate_phase14_contracts,
)
from legal_poc.triage_runtime import TriageRuntime, load_phase14_config  # noqa: E402


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--action",
        required=True,
        choices=[
            "validate",
            "negative",
            "dev",
            "stability",
            "all-dev",
            "freeze",
            "sealed",
            "finalize",
        ],
    )
    return parser


def _run(args: argparse.Namespace) -> dict[str, object]:
    if args.action == "freeze":
        return freeze_dev_14()
    if args.action == "finalize":
        return finalize_phase14()

    config = load_phase14_config()
    validate_phase14_contracts(config)
    if args.action == "validate":
        return {"schema_version": "1.0", "status": "PASS"}

    runtime = TriageRuntime()
    if args.action == "negative":
        return evaluate_split_14(runtime, "negative")
    if args.action == "dev":
        return evaluate_split_14(runtime, "dev")
    if args.action == "stability":
        return evaluate_fresh_stability_14(runtime)
    if args.action == "all-dev":
        results = {
            "negative": evaluate_split_14(runtime, "negative"),
            "dev": evaluate_split_14(runtime, "dev"),
        }
        if all(row["status"] == "PASS" for row in results.values()):
            results["fresh_stability"] = evaluate_fresh_stability_14(runtime)
        return {
            "schema_version": "1.0",
            "status": (
                "PASS"
                if len(results) == 3
                and all(row["status"] == "PASS" for row in results.values())
                else "FAIL"
            ),
            "results": results,
        }
    if args.action == "sealed":
        return run_sealed_14()
    raise RetrievalAgentError(f"Unsupported action: {args.action}")


def main() -> int:
    args = _parser().parse_args()
    try:
        result = _run(args)
        print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
        return (
            0
            if result.get("status")
            in {"PASS", "GO_NEXT_ORCHESTRATION_SPECIALIST"}
            or result.get("state") == "FROZEN_FOR_SEALED"
            else 1
        )
    except (RetrievalAgentError, ValueError) as error:
        print(f"PHASE14_FAIL: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
