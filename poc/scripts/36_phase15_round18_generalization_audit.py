"""Validate or execute the preregistered Round-18 G0/G1 temporal audit."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
sys.stderr.reconfigure(encoding="utf-8")

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT / "poc" / "src"))

from legal_poc.io_utils import write_json  # noqa: E402
from legal_poc.phase15_round18_generalization_audit import (  # noqa: E402
    GENERALIZATION_PREREGISTRATION_PATH,
    load_generalization_preregistration,
    run_live_temporal_generalization_audit,
    validate_generalization_preregistration,
)

DEFAULT_OUTPUT = (
    PROJECT_ROOT
    / "build"
    / "poc"
    / "experiments"
    / "phase15_round18_generalization"
    / "g1_temporal_audit.json"
)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser()
    parser.add_argument("--action", required=True, choices=["validate", "run"])
    parser.add_argument("--question")
    parser.add_argument("--protocol", type=Path, default=GENERALIZATION_PREREGISTRATION_PATH)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    return parser


def main() -> int:
    args = _parser().parse_args()
    try:
        if args.action == "validate":
            protocol = load_generalization_preregistration(args.protocol)
            hashes = validate_generalization_preregistration(protocol)
            result = {
                "status": "G0_PROTOCOL_AND_INVENTORY_VALID",
                "protocol_id": protocol["protocol_id"],
                "protected_artifact_count": len(hashes),
                "authorized_stages": protocol["immediate_authorized_scope"],
            }
        else:
            if args.question is None:
                raise ValueError("--question is required for action=run")
            report = run_live_temporal_generalization_audit(
                args.question,
                protocol_path=args.protocol,
            )
            write_json(args.output, report.model_dump(mode="json"))
            result = {
                "status": "G1_AUDIT_WRITTEN",
                "report_id": report.report_id,
                "outcome": report.outcome,
                "output": str(args.output.resolve()),
                "profiles": [
                    {
                        "profile": row.profile,
                        "hit_count": row.hit_count,
                        "aggregate_ambiguity_count": len(row.aggregate_ambiguities),
                        "outcome": row.outcome,
                    }
                    for row in report.profiles
                ],
            }
        print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
        return 0
    except (ValueError, FileNotFoundError, RuntimeError) as error:
        print(f"PHASE15_ROUND18_GENERALIZATION_AUDIT_FAIL: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
