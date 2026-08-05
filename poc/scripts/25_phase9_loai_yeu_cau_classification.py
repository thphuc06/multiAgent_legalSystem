"""Run Phase 9 (`loai_yeu_cau` classification + `tra_cứu` fast path)
development, freeze, sealed, replay, and final gates."""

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
from legal_poc.intake_classifier import IntakeClassifierRuntime  # noqa: E402
from legal_poc.intake_eval import (  # noqa: E402
    evaluate_fresh_stability_9,
    evaluate_split_9,
    execute_sealed_once_9,
    finalize_phase9,
    freeze_dev_9,
    load_phase9_config,
    replay_split_9,
    validate_phase9_contracts,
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
        return freeze_dev_9()
    if args.action == "finalize":
        return finalize_phase9()
    intake_runtime = IntakeClassifierRuntime()
    with SpecialistRuntime() as specialist_runtime:
        config = load_phase9_config()
        validate_phase9_contracts(config)
        if args.action == "validate":
            return {"schema_version": "1.0", "status": "PASS"}
        if args.action == "negative":
            return evaluate_split_9(specialist_runtime, intake_runtime, "negative")
        if args.action == "dev":
            return evaluate_split_9(specialist_runtime, intake_runtime, "dev")
        if args.action == "stability":
            return evaluate_fresh_stability_9(specialist_runtime, intake_runtime)
        if args.action == "all-dev":
            results = {
                "negative": evaluate_split_9(specialist_runtime, intake_runtime, "negative"),
                "dev": evaluate_split_9(specialist_runtime, intake_runtime, "dev"),
            }
            if all(row["status"] == "PASS" for row in results.values()):
                results["fresh_stability"] = evaluate_fresh_stability_9(
                    specialist_runtime, intake_runtime
                )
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
            return execute_sealed_once_9(
                specialist_runtime, intake_runtime, confirmed=args.confirm_sealed
            )
        if args.action == "replay":
            if args.split is None:
                raise RetrievalAgentError("--split is required for replay")
            return replay_split_9(specialist_runtime, intake_runtime, args.split)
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
        print(f"PHASE9_FAIL: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
