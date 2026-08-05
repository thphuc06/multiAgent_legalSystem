"""Validate the Phase 3 temporal graph and bounded fixture split."""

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
    load_relation_contexts,
    load_temporal_expected,
    load_temporal_rules,
    run_environment_smoke,
)
from legal_poc.errors import PocError  # noqa: E402
from legal_poc.temporal_validation import validate_temporal  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--split", choices=("dev", "test", "all"), required=True)
    parser.add_argument(
        "--no-fail",
        action="store_true",
        help="Write metrics and return success even when a gate fails.",
    )
    args = parser.parse_args()
    try:
        run_environment_smoke()
        metrics = validate_temporal(
            load_temporal_rules(),
            load_temporal_expected(),
            load_relation_contexts(),
            split=args.split,
            raise_on_failure=not args.no_fail,
        )
    except PocError as error:
        print(f"TEMPORAL_VALIDATION_FAIL: {error}", file=sys.stderr)
        return 2
    print(
        json.dumps(
            {
                "status": metrics["status"],
                "split": metrics["split"],
                "integrity": metrics["integrity"]["status"],
                "fixtures": {
                    key: metrics["fixtures"][key]
                    for key in ("selected", "passed", "failed", "by_pair")
                },
                "gate_errors": metrics["gate_errors"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
