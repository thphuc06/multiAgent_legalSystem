"""Build the Phase 3 support overlay, valid-time versions, and transitions."""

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
    load_source_config,
    load_temporal_expected,
    load_temporal_rules,
    load_temporal_sources,
    run_environment_smoke,
)
from legal_poc.errors import PocError  # noqa: E402
from legal_poc.sources import verify_local_sources  # noqa: E402
from legal_poc.temporal import (  # noqa: E402
    build_temporal,
    write_codex_assisted_temporal_review,
)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--stage", choices=("audit", "full"), required=True)
    parser.add_argument("--offline", action="store_true")
    parser.add_argument(
        "--import-review",
        type=Path,
        help="Apply approve/reject decisions bound to the temporal template hash.",
    )
    parser.add_argument(
        "--write-codex-review",
        type=Path,
        help="Write conservative Codex-assisted decisions after the audit build.",
    )
    parser.add_argument("--overwrite-review", action="store_true")
    args = parser.parse_args()
    if args.stage == "full" and args.import_review is None:
        parser.error("--stage full requires --import-review")
    if args.stage == "audit" and args.import_review is not None:
        parser.error("--import-review is only supported with --stage full")
    if args.write_codex_review and args.stage != "audit":
        parser.error("--write-codex-review is only supported with --stage audit")
    if args.overwrite_review and not args.write_codex_review:
        parser.error("--overwrite-review requires --write-codex-review")
    try:
        run_environment_smoke()
        source_config = load_source_config()
        verify_local_sources(source_config)
        report = build_temporal(
            source_config,
            load_temporal_sources(),
            load_temporal_rules(),
            load_temporal_expected(),
            load_relation_contexts(),
            stage=args.stage,
            offline=args.offline,
            review_path=args.import_review,
        )
        review = None
        if args.write_codex_review:
            review = write_codex_assisted_temporal_review(
                target=args.write_codex_review,
                overwrite=args.overwrite_review,
            )
    except PocError as error:
        print(f"TEMPORAL_BUILD_FAIL: {error}", file=sys.stderr)
        return 2
    print(
        json.dumps(
            {
                "status": report["status"],
                "stage": report["stage"],
                "offline": report["offline"],
                "counts": report["counts"],
                "deterministic_output_hash": report["deterministic_output_hash"],
                "offline_rerun": report["offline_rerun"],
                "codex_assisted_review": review,
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
