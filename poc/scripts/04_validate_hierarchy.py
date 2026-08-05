"""Validate Phase 1 graph integrity and the frozen Codex-assisted gold."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
sys.stderr.reconfigure(encoding="utf-8")

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT / "poc" / "src"))

from legal_poc.environment import load_hierarchy_config, run_environment_smoke  # noqa: E402
from legal_poc.errors import PocError  # noqa: E402
from legal_poc.hierarchy import freeze_codex_assisted_gold  # noqa: E402
from legal_poc.hierarchy_validation import validate_hierarchy  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--split", choices=("dev", "test", "all"), required=True)
    parser.add_argument(
        "--freeze-gold",
        action="store_true",
        help="One-time freeze of the current full parse as Codex-assisted gold.",
    )
    parser.add_argument(
        "--overwrite-gold",
        action="store_true",
        help="Explicitly replace an existing gold after a new review.",
    )
    parser.add_argument(
        "--no-fail",
        action="store_true",
        help="Write metrics and return success even when a gate fails.",
    )
    args = parser.parse_args()
    if args.overwrite_gold and not args.freeze_gold:
        parser.error("--overwrite-gold requires --freeze-gold")
    try:
        run_environment_smoke()
        config = load_hierarchy_config()
        frozen = None
        if args.freeze_gold:
            frozen = freeze_codex_assisted_gold(
                config,
                overwrite=args.overwrite_gold,
            )
        metrics = validate_hierarchy(
            config,
            split=args.split,
            raise_on_failure=not args.no_fail,
        )
    except PocError as error:
        print(f"HIERARCHY_VALIDATION_FAIL: {error}", file=sys.stderr)
        return 2
    print(
        json.dumps(
            {
                "status": metrics["status"],
                "split": metrics["split"],
                "integrity": metrics["integrity"]["status"],
                "evaluation": metrics["evaluation"],
                "gate_errors": metrics["gate_errors"],
                "gold_frozen": frozen,
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
