"""Run the offline BGE-M3 candidate comparison without mutating Phase 5/6."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
sys.stderr.reconfigure(encoding="utf-8")

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT / "poc" / "src"))

from legal_poc.embedding_comparison import (  # noqa: E402
    build_candidate_run,
    decide_candidate,
    evaluate_comparison,
    smoke_candidate,
    validate_comparison_contract,
)
from legal_poc.environment import (  # noqa: E402
    load_domain_taxonomy,
    load_embedding_candidate_config,
    load_embedding_comparison_gold,
    load_embedding_config,
    load_retrieval_gold,
)
from legal_poc.errors import PocError  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--action",
        choices=("preflight", "smoke", "build", "evaluate", "decide"),
        required=True,
    )
    parser.add_argument("--slot")
    parser.add_argument("--split", choices=("dev", "test"))
    args = parser.parse_args()
    if args.action == "build" and not args.slot:
        parser.error("--action build requires --slot")
    if args.action == "evaluate" and not args.split:
        parser.error("--action evaluate requires --split")

    try:
        config = load_embedding_candidate_config()
        baseline = load_embedding_config()
        taxonomy = load_domain_taxonomy()
        baseline_gold = load_retrieval_gold()
        comparison_gold = load_embedding_comparison_gold()
        if args.action == "preflight":
            result = validate_comparison_contract(
                config,
                baseline,
                taxonomy,
                baseline_gold,
                comparison_gold,
            )
        elif args.action == "smoke":
            result = smoke_candidate(
                config,
                baseline,
                taxonomy,
                baseline_gold,
                comparison_gold,
            )
        elif args.action == "build":
            result = build_candidate_run(
                config,
                baseline,
                taxonomy,
                baseline_gold,
                comparison_gold,
                slot=args.slot,
            )
        elif args.action == "evaluate":
            result = evaluate_comparison(
                config,
                baseline,
                taxonomy,
                baseline_gold,
                comparison_gold,
                split=args.split,
            )
        else:
            result = decide_candidate(config)
    except (PocError, OSError, ValueError) as error:
        print(f"EMBEDDING_COMPARISON_FAIL: {error}", file=sys.stderr)
        return 2
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
