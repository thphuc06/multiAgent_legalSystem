"""Parse the approved Phase 0 corpus into a deterministic char-span hierarchy."""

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
    load_hierarchy_config,
    load_source_config,
    run_environment_smoke,
)
from legal_poc.errors import PocError  # noqa: E402
from legal_poc.hierarchy import parse_hierarchy  # noqa: E402
from legal_poc.sources import verify_local_sources  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--stage", choices=("dev", "full"), required=True)
    parser.add_argument(
        "--import-review",
        type=Path,
        help="Apply accept/reject decisions bound to the generated template hash.",
    )
    args = parser.parse_args()
    if args.import_review and args.stage != "full":
        parser.error("--import-review is only supported with --stage full")
    try:
        run_environment_smoke()
        source_config = load_source_config()
        hierarchy_config = load_hierarchy_config()
        verify_local_sources(source_config)
        report = parse_hierarchy(
            source_config,
            hierarchy_config,
            stage=args.stage,
            review_path=args.import_review,
        )
    except PocError as error:
        print(f"HIERARCHY_PARSE_FAIL: {error}", file=sys.stderr)
        return 2
    print(
        json.dumps(
            {
                "status": report["status"],
                "stage": report["stage"],
                "document_count": report["document_count"],
                "counts": report["counts"],
                "deterministic_output_hash": report["deterministic_output_hash"],
                "offline_rerun": report["offline_rerun"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
