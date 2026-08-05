"""Run Phase 8.5 (free-text fact-value mapping) development, freeze, sealed,
replay, and final gates."""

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
from legal_poc.intake_eval import (  # noqa: E402
    evaluate_fresh_stability_8_5,
    evaluate_split_8_5,
    execute_sealed_once_8_5,
    finalize_phase8_5,
    freeze_dev_8_5,
    load_phase8_5_config,
    replay_split_8_5,
    validate_phase8_5_contracts,
)
from legal_poc.specialist_lao_dong import SpecialistRuntime  # noqa: E402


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
            "replay",
            "finalize",
        ],
    )
    parser.add_argument("--split", choices=["dev", "negative", "sealed"])
    parser.add_argument("--confirm-sealed", action="store_true")
    return parser


def _run(args: argparse.Namespace) -> dict[str, object]:
    if args.action == "freeze":
        return freeze_dev_8_5()
    if args.action == "finalize":
        return finalize_phase8_5()
    with SpecialistRuntime() as runtime:
        config = load_phase8_5_config()
        validate_phase8_5_contracts(config)
        if args.action == "validate":
            return {"schema_version": "1.0", "status": "PASS"}
        if args.action == "negative":
            return evaluate_split_8_5(runtime, "negative")
        if args.action == "dev":
            return evaluate_split_8_5(runtime, "dev")
        if args.action == "stability":
            return evaluate_fresh_stability_8_5(runtime)
        if args.action == "all-dev":
            results = {
                "negative": evaluate_split_8_5(runtime, "negative"),
                "dev": evaluate_split_8_5(runtime, "dev"),
            }
            if all(row["status"] == "PASS" for row in results.values()):
                results["fresh_stability"] = evaluate_fresh_stability_8_5(runtime)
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
            return execute_sealed_once_8_5(runtime, confirmed=args.confirm_sealed)
        if args.action == "replay":
            if args.split is None:
                raise RetrievalAgentError("--split is required for replay")
            return replay_split_8_5(runtime, args.split)
    raise RetrievalAgentError(f"Unsupported action: {args.action}")


def main() -> int:
    args = _parser().parse_args()
    try:
        result = _run(args)
        print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
        return (
            0
            if result.get("status") in {"PASS", "GO_NEXT_INTAKE_EXTENSION"}
            or result.get("state") == "FROZEN_FOR_SEALED"
            else 1
        )
    except (RetrievalAgentError, ValueError) as error:
        print(f"PHASE8_5_FAIL: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
