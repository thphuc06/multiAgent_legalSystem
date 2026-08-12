"""Operate the non-sealed Phase 15.3 semantic-evaluator pilot."""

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
from legal_poc.io_utils import write_json  # noqa: E402
from legal_poc.phase15_semantic_evaluator import (  # noqa: E402
    SEMANTIC_OUTPUT_DIR,
    compare_human_calibration,
    export_human_calibration,
    run_axis_ablation,
    run_provisional_calibration,
)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--action",
        required=True,
        choices=["calibrate", "ablate", "export-human", "compare-human"],
    )
    parser.add_argument("--annotations-a", type=Path)
    parser.add_argument("--annotations-b", type=Path)
    parser.add_argument("--output-dir", type=Path, default=SEMANTIC_OUTPUT_DIR)
    return parser


def _required(path: Path | None, flag: str) -> Path:
    if path is None:
        raise RetrievalAgentError(f"{flag} is required for this action")
    return path


def main() -> int:
    args = _parser().parse_args()
    try:
        if args.action == "calibrate":
            result = run_provisional_calibration()
            write_json(args.output_dir / "provisional_calibration.json", result)
        elif args.action == "ablate":
            result = run_axis_ablation()
            write_json(args.output_dir / "axis_ablation.json", result)
        elif args.action == "export-human":
            result = export_human_calibration(args.output_dir)
        else:
            result = compare_human_calibration(
                _required(args.annotations_a, "--annotations-a"),
                _required(args.annotations_b, "--annotations-b"),
                args.output_dir,
            )
        print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
        return 0
    except (RetrievalAgentError, ValueError, FileNotFoundError) as error:
        print(f"PHASE15_3_SEMANTIC_FAIL: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
