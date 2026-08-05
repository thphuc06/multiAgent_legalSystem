"""Build deterministic Phase 2 legal-relation candidates and graph edges."""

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
    load_core_config,
    load_hierarchy_config,
    load_relation_aliases,
    load_relation_config,
    load_relation_contexts,
    load_source_config,
    run_environment_smoke,
)
from legal_poc.errors import PocError  # noqa: E402
from legal_poc.relations import (  # noqa: E402
    build_relations,
    write_codex_assisted_relation_review,
)
from legal_poc.sources import verify_local_sources  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--stage", choices=("audit", "full"), required=True)
    parser.add_argument(
        "--import-review",
        type=Path,
        help="Apply approve/reject/retarget decisions bound to the template hash.",
    )
    parser.add_argument(
        "--write-codex-review",
        type=Path,
        help=(
            "After a full baseline build, write conservative Codex-assisted "
            "sample decisions to this YAML path."
        ),
    )
    parser.add_argument(
        "--overwrite-review",
        action="store_true",
        help="Allow --write-codex-review to replace an existing file.",
    )
    args = parser.parse_args()
    if args.import_review and args.stage != "full":
        parser.error("--import-review is only supported with --stage full")
    if args.write_codex_review and args.stage != "full":
        parser.error("--write-codex-review is only supported with --stage full")
    if args.overwrite_review and not args.write_codex_review:
        parser.error("--overwrite-review requires --write-codex-review")
    try:
        run_environment_smoke()
        source_config = load_source_config()
        hierarchy_config = load_hierarchy_config()
        relation_config = load_relation_config()
        aliases = load_relation_aliases()
        contexts = load_relation_contexts()
        core_config = load_core_config()
        verify_local_sources(source_config)
        report = build_relations(
            source_config,
            hierarchy_config,
            relation_config,
            aliases,
            contexts,
            core_config,
            stage=args.stage,
            review_path=args.import_review,
        )
        review = None
        if args.write_codex_review:
            review = write_codex_assisted_relation_review(
                target=args.write_codex_review,
                overwrite=args.overwrite_review,
            )
    except PocError as error:
        print(f"RELATION_BUILD_FAIL: {error}", file=sys.stderr)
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
                "codex_assisted_review": review,
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
