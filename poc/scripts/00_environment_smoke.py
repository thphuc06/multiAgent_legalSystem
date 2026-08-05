"""Validate the locked Phase 0 execution environment."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
sys.stderr.reconfigure(encoding="utf-8")

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT / "poc" / "src"))

from legal_poc.environment import print_report, run_environment_smoke  # noqa: E402
from legal_poc.errors import PocError  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--no-fail",
        action="store_true",
        help="Write/print the report but return success even when gates fail.",
    )
    args = parser.parse_args()
    try:
        report = run_environment_smoke(raise_on_failure=not args.no_fail)
    except PocError as error:
        print(f"ENVIRONMENT_SMOKE_FAIL: {error}", file=sys.stderr)
        return 2
    print_report(report)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
