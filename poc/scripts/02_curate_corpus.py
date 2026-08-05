"""Filter the pinned corpus and drive the thin/final human-review checkpoints."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
sys.stderr.reconfigure(encoding="utf-8")

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT / "poc" / "src"))

from legal_poc.curation import (  # noqa: E402
    curate_corpus,
    import_audit_review_decisions,
    import_final_review_decisions,
    import_thin_review_decisions,
)
from legal_poc.environment import (  # noqa: E402
    load_core_config,
    load_filter_config,
    load_source_config,
    run_environment_smoke,
)
from legal_poc.errors import PocError  # noqa: E402
from legal_poc.profile import profile_datasets  # noqa: E402
from legal_poc.sources import verify_local_sources  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--stage", choices=("thin", "final"), required=True)
    parser.add_argument(
        "--regenerate-review",
        action="store_true",
        help="Overwrite generated review templates; never use after review has started.",
    )
    parser.add_argument(
        "--no-fail",
        action="store_true",
        help="Write reports but return success when a gate is awaiting review/fails.",
    )
    parser.add_argument(
        "--import-thin-review",
        type=Path,
        help="Import a complete YAML decision set into the thin-review CSV.",
    )
    parser.add_argument(
        "--import-audit-review",
        type=Path,
        help="Import a complete YAML decision policy into the sealed audit CSV.",
    )
    parser.add_argument(
        "--import-final-review",
        type=Path,
        help="Import complete YAML decisions into the final corpus review CSV.",
    )
    args = parser.parse_args()
    if args.import_thin_review and args.stage != "thin":
        parser.error("--import-thin-review requires --stage thin")
    if (args.import_audit_review or args.import_final_review) and args.stage != "final":
        parser.error("--import-audit-review/--import-final-review require --stage final")
    if args.regenerate_review and (
        args.import_audit_review or args.import_final_review
    ):
        parser.error("do not combine --regenerate-review with final review imports")
    try:
        run_environment_smoke()
        source_config = load_source_config()
        core_config = load_core_config()
        filter_config = load_filter_config()
        verify_local_sources(source_config)
        profile_datasets(source_config)
        has_final_imports = bool(args.import_audit_review or args.import_final_review)
        report = curate_corpus(
            source_config,
            core_config,
            filter_config,
            stage=args.stage,
            regenerate_review=args.regenerate_review,
            raise_on_failure=not args.no_fail and not has_final_imports,
        )
        thin_review_metrics = None
        audit_review_metrics = None
        final_review_metrics = None
        if args.import_thin_review:
            thin_review_metrics = import_thin_review_decisions(
                Path(report["thin_slice"]["review_file"]),
                args.import_thin_review,
                report,
            )
        if args.import_audit_review:
            audit_review_metrics = import_audit_review_decisions(
                PROJECT_ROOT / "build" / "poc" / "reports" / "filter_review.csv",
                args.import_audit_review,
            )
        if args.import_final_review:
            final_review_metrics = import_final_review_decisions(
                PROJECT_ROOT
                / "build"
                / "poc"
                / "reports"
                / "final_corpus_review.csv",
                args.import_final_review,
            )
        if has_final_imports:
            report = curate_corpus(
                source_config,
                core_config,
                filter_config,
                stage="final",
                regenerate_review=False,
                raise_on_failure=not args.no_fail,
            )
    except PocError as error:
        print(f"CURATION_FAIL: {error}", file=sys.stderr)
        return 2
    summary = {
        "status": report["status"],
        "candidate_rows": report["candidate_rows"],
        "candidate_domain_counts": report["candidate_domain_counts"],
        "thin_slice": report["thin_slice"],
        "final_proposal": report["final_proposal"],
        "core_resolution": report["core_resolution"]["counts"],
        "errors": report["errors"],
        "thin_review_metrics": thin_review_metrics,
        "audit_review_metrics": audit_review_metrics,
        "final_review_metrics": final_review_metrics,
        "materialization": report.get("materialization"),
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
