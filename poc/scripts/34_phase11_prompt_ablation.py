"""Validate or run the non-sealed Phase 11 rewrite-only ablation pilot."""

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
from legal_poc.phase11_prompt_ablation import (  # noqa: E402
    run_nonsealed_ablation,
    validate_nonsealed_ablation,
)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser()
    parser.add_argument("--action", required=True, choices=["validate", "run"])
    return parser


def main() -> int:
    args = _parser().parse_args()
    try:
        result = (
            validate_nonsealed_ablation()
            if args.action == "validate"
            else run_nonsealed_ablation()
        )
        print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
        status = result.get("selection", {}).get("status", result.get("status"))
        return 0 if status in {"PASS", "WINNER_SELECTED", "NO_WINNER"} else 1
    except (RetrievalAgentError, ValueError) as error:
        print(f"PHASE11_ABLATION_FAIL: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
