"""Operate the non-sealed Phase 15.3 R2 semantic-frame shadow pilot."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
sys.stderr.reconfigure(encoding="utf-8")

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT / "poc" / "src"))

from legal_poc.errors import RetrievalAgentError  # noqa: E402
from legal_poc.io_utils import write_json  # noqa: E402
from legal_poc.phase15_semantic_frame_extractor import (  # noqa: E402
    SEMANTIC_FRAME_OUTPUT_DIR,
    SemanticFrameShadowRuntime,
    freeze_semantic_frame_pilot_manifest,
    load_semantic_frame_config,
    load_semantic_frame_pilot,
    run_semantic_frame_pilot,
    run_semantic_frame_stability,
    verify_semantic_frame_pilot_manifest,
)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--action",
        required=True,
        choices=["validate", "freeze-pilot", "run-pilot", "run-stability"],
    )
    parser.add_argument("--output-dir", type=Path, default=SEMANTIC_FRAME_OUTPUT_DIR)
    parser.add_argument(
        "--cache-mode",
        choices=["read_write", "replay", "bypass"],
        default="read_write",
    )
    parser.add_argument("--stability-runs", type=int, default=3)
    return parser


def _require_qwen_automation() -> None:
    os.environ["LLM_BACKEND"] = "ollama"


def main() -> int:
    args = _parser().parse_args()
    try:
        if args.action == "validate":
            config = load_semantic_frame_config()
            pilot = load_semantic_frame_pilot()
            result = {
                "schema_version": "1.0",
                "status": "VALID",
                "rule_version": config.rule_version,
                "pilot_version": pilot.pilot_version,
                "case_count": len(pilot.cases),
                "runtime_authorization": False,
            }
        elif args.action == "freeze-pilot":
            _require_qwen_automation()
            result = freeze_semantic_frame_pilot_manifest()
        elif args.action == "run-pilot":
            _require_qwen_automation()
            verify_semantic_frame_pilot_manifest()
            result = run_semantic_frame_pilot(
                SemanticFrameShadowRuntime(), cache_mode=args.cache_mode
            )
            write_json(args.output_dir / "qwen_pilot_report.json", result)
        else:
            _require_qwen_automation()
            verify_semantic_frame_pilot_manifest()
            result = run_semantic_frame_stability(
                SemanticFrameShadowRuntime(), runs_per_case=args.stability_runs
            )
            write_json(args.output_dir / "qwen_stability_report.json", result)
        print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
        return 0
    except (RetrievalAgentError, ValueError, FileNotFoundError) as error:
        print(f"PHASE15_3_SEMANTIC_FRAME_FAIL: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
