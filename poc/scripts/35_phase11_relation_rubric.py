"""Operate the non-sealed blind relation-rubric calibration workflow."""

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
from legal_poc.phase11_relation_rubric import (  # noqa: E402
    compare_blind_annotations,
    export_blind_calibration,
    finalize_blind_calibration,
    validate_relation_calibration,
)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--action", required=True, choices=["validate", "export", "compare", "finalize"]
    )
    parser.add_argument("--annotations-a", type=Path)
    parser.add_argument("--annotations-b", type=Path)
    parser.add_argument("--adjudication", type=Path)
    return parser


def _required(path: Path | None, flag: str) -> Path:
    if path is None:
        raise RetrievalAgentError(f"{flag} is required for this action")
    return path


def main() -> int:
    args = _parser().parse_args()
    try:
        if args.action == "validate":
            result = validate_relation_calibration()
        elif args.action == "export":
            result = export_blind_calibration()
        elif args.action == "compare":
            result = compare_blind_annotations(
                _required(args.annotations_a, "--annotations-a"),
                _required(args.annotations_b, "--annotations-b"),
            )
        else:
            result = finalize_blind_calibration(
                _required(args.annotations_a, "--annotations-a"),
                _required(args.annotations_b, "--annotations-b"),
                _required(args.adjudication, "--adjudication"),
            )
        print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
        return 0
    except (RetrievalAgentError, ValueError, FileNotFoundError) as error:
        print(f"PHASE11_RUBRIC_FAIL: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
