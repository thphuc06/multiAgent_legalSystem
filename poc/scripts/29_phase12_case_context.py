"""Run Phase 12 Case File context component gates."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
sys.stderr.reconfigure(encoding="utf-8")

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT / "poc" / "src"))

from legal_poc.case_context_extractor import CaseContextExtractionRuntime  # noqa: E402
from legal_poc.case_file_eval import (  # noqa: E402
    evaluate_fresh_stability_12,
    evaluate_phase11_regression_12,
    evaluate_split_12,
    execute_sealed_once_12,
    finalize_phase12,
    freeze_dev_12,
    load_phase12_config,
    replay_split_12,
    validate_phase12_contracts,
)
from legal_poc.errors import RetrievalAgentError  # noqa: E402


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
            "phase11-regression",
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
        return freeze_dev_12()
    if args.action == "finalize":
        return finalize_phase12()

    config = load_phase12_config()
    validate_phase12_contracts(config)
    if args.action == "validate":
        return {"schema_version": "1.0", "status": "PASS"}

    runtime = CaseContextExtractionRuntime()
    if args.action == "negative":
        return evaluate_split_12(runtime, "negative")
    if args.action == "dev":
        return evaluate_split_12(runtime, "dev")
    if args.action == "stability":
        return evaluate_fresh_stability_12(runtime)
    if args.action == "phase11-regression":
        return evaluate_phase11_regression_12()
    if args.action == "all-dev":
        results = {
            "negative": evaluate_split_12(runtime, "negative"),
            "dev": evaluate_split_12(runtime, "dev"),
        }
        if all(row["status"] == "PASS" for row in results.values()):
            results["fresh_stability"] = evaluate_fresh_stability_12(runtime)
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
        return execute_sealed_once_12(runtime, confirmed=args.confirm_sealed)
    if args.action == "replay":
        if args.split is None:
            raise RetrievalAgentError("--split is required for replay")
        return replay_split_12(runtime, args.split)
    raise RetrievalAgentError(f"Unsupported action: {args.action}")


def main() -> int:
    args = _parser().parse_args()
    try:
        result = _run(args)
        print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
        return (
            0
            if result.get("status")
            in {"PASS", "GO_NEXT_CASE_FILE_CONTEXT_EXTENSION"}
            or result.get("state") == "FROZEN_FOR_SEALED"
            else 1
        )
    except (RetrievalAgentError, ValueError) as error:
        print(f"PHASE12_FAIL: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
