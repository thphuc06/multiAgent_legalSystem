"""Validate Phase 2 relation integrity and Codex-assisted frozen gold."""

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
    load_relation_config,
    load_relation_contexts,
    run_environment_smoke,
)
from legal_poc.errors import PocError  # noqa: E402
from legal_poc.relation_validation import validate_relations  # noqa: E402
from legal_poc.relations import freeze_codex_assisted_relation_gold  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--split", choices=("dev", "test", "all"), required=True)
    parser.add_argument(
        "--freeze-gold",
        action="store_true",
        help="One-time freeze of reviewed full output as Codex-assisted gold.",
    )
    parser.add_argument(
        "--overwrite-gold",
        action="store_true",
        help="Explicitly replace existing gold after a new reviewed run.",
    )
    parser.add_argument(
        "--no-fail",
        action="store_true",
        help="Write metrics and return success even when a gate fails.",
    )
    args = parser.parse_args()
    if args.overwrite_gold and not args.freeze_gold:
        parser.error("--overwrite-gold requires --freeze-gold")
    if args.freeze_gold and args.split != "all":
        parser.error("--freeze-gold requires --split all")
    try:
        run_environment_smoke()
        config = load_relation_config()
        contexts = load_relation_contexts()
        frozen = None
        if args.freeze_gold:
            frozen = freeze_codex_assisted_relation_gold(
                config,
                overwrite=args.overwrite_gold,
            )
        metrics = validate_relations(
            config,
            contexts,
            split=args.split,
            raise_on_failure=not args.no_fail,
        )
    except PocError as error:
        print(f"RELATION_VALIDATION_FAIL: {error}", file=sys.stderr)
        return 2
    print(
        json.dumps(
            {
                "status": metrics["status"],
                "split": metrics["split"],
                "integrity": metrics["integrity"]["status"],
                "relation_statuses": metrics["relation_statuses"],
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
