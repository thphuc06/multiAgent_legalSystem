"""Build inventory, audit, or full config-driven Phase 4 domain tags."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
sys.stderr.reconfigure(encoding="utf-8")

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT / "poc" / "src"))

from legal_poc.domain_tagging import (  # noqa: E402
    build_domain_tags,
    load_inventory_inputs,
    write_codex_gold,
    write_codex_review,
)
from legal_poc.environment import (  # noqa: E402
    load_domain_tagging_config,
    load_domain_taxonomy,
    load_filter_config,
    run_environment_smoke,
)
from legal_poc.errors import PocError  # noqa: E402
from legal_poc.paths import DOMAIN_TAGGING_GOLD_PATH  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--stage", choices=("inventory", "audit", "full"), required=True)
    parser.add_argument("--replay-only", action="store_true")
    parser.add_argument("--import-review", type=Path)
    parser.add_argument("--write-codex-gold", action="store_true")
    parser.add_argument("--write-codex-review", type=Path)
    parser.add_argument("--overwrite", action="store_true")
    args = parser.parse_args()
    try:
        run_environment_smoke()
        taxonomy = load_domain_taxonomy()
        config = load_domain_tagging_config()
        filter_config = load_filter_config()
        run = build_domain_tags(
            taxonomy,
            config,
            filter_config,
            stage=args.stage,
            replay_only=args.replay_only,
            review_path=args.import_review,
        )
        extra: dict[str, object] = {}
        if args.write_codex_gold:
            if args.stage != "inventory":
                raise ValueError("--write-codex-gold requires --stage inventory")
            candidates, _ = load_inventory_inputs(taxonomy, config, filter_config)
            extra["codex_gold"] = write_codex_gold(
                taxonomy,
                config,
                candidates,
                output=DOMAIN_TAGGING_GOLD_PATH,
                overwrite=args.overwrite,
            )
        if args.write_codex_review:
            if args.stage != "audit":
                raise ValueError("--write-codex-review requires --stage audit")
            extra["codex_review"] = write_codex_review(
                output=args.write_codex_review,
                overwrite=args.overwrite,
            )
    except (PocError, ValueError) as error:
        print(f"DOMAIN_TAGGING_FAIL: {error}", file=sys.stderr)
        return 2
    print(
        json.dumps(
            {
                "status": run["status"],
                "stage": run["stage"],
                "replay_only": run["replay_only"],
                "counts": run["counts"],
                "deterministic_output_hash": run["deterministic_output_hash"],
                "live_replay": run["live_replay"],
                **extra,
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

