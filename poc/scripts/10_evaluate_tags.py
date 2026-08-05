"""Evaluate Phase 4 domain tags on dev, sealed test, or all gold."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
sys.stderr.reconfigure(encoding="utf-8")

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT / "poc" / "src"))

from legal_poc.domain_tagging_validation import validate_domain_tags  # noqa: E402
from legal_poc.environment import (  # noqa: E402
    load_domain_tagging_config,
    load_domain_taxonomy,
    run_environment_smoke,
)
from legal_poc.errors import PocError  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--split", choices=("dev", "test", "all"), required=True)
    parser.add_argument("--no-fail", action="store_true")
    args = parser.parse_args()
    try:
        run_environment_smoke()
        metrics = validate_domain_tags(
            load_domain_taxonomy(),
            load_domain_tagging_config(),
            split=args.split,
            raise_on_failure=not args.no_fail,
        )
    except PocError as error:
        print(f"DOMAIN_TAGGING_VALIDATION_FAIL: {error}", file=sys.stderr)
        return 2
    print(
        json.dumps(
            {
                "status": metrics["status"],
                "split": metrics["split"],
                "selected_gold": metrics["selected_gold"],
                "macro_f1": metrics["macro_f1"],
                "repeatability": metrics["repeatability_exact_agreement"],
                "cross_domain": metrics["cross_domain"],
                "gate_errors": metrics["gate_errors"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
