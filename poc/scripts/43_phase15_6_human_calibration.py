"""Operate bounded, crash-safe Phase 15.6 human annotation sessions."""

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
from legal_poc.io_utils import load_json  # noqa: E402
from legal_poc.phase11_relation_rubric import BlindRelationJudgment  # noqa: E402
from legal_poc.phase15_6_human_calibration import (  # noqa: E402
    annotation_status,
    export_annotation_submission,
    next_annotation_task,
    prepare_annotation_session,
    record_annotation,
    run_synthetic_mechanics_pilot,
)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--action",
        required=True,
        choices=["prepare", "status", "next", "record", "export", "pilot"],
    )
    parser.add_argument("--task-package", type=Path)
    parser.add_argument("--session-dir", type=Path)
    parser.add_argument("--judgment", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--batch-size", type=int, default=8)
    parser.add_argument("--replace", action="store_true")
    parser.add_argument("--attest-independent", action="store_true")
    parser.add_argument("--attest-identity-unknown", action="store_true")
    parser.add_argument("--attest-not-discussed", action="store_true")
    parser.add_argument("--task-count", type=int, default=8)
    return parser


def _required(value: Path | None, flag: str) -> Path:
    if value is None:
        raise RetrievalAgentError(f"{flag} is required for this action")
    return value


def main() -> int:
    args = _parser().parse_args()
    try:
        if args.action == "prepare":
            result = prepare_annotation_session(
                _required(args.task_package, "--task-package"),
                _required(args.session_dir, "--session-dir"),
                batch_size=args.batch_size,
            )
        elif args.action == "status":
            result = annotation_status(_required(args.session_dir, "--session-dir"))
        elif args.action == "next":
            result = next_annotation_task(_required(args.session_dir, "--session-dir"))
        elif args.action == "record":
            judgment = BlindRelationJudgment.model_validate(
                load_json(_required(args.judgment, "--judgment"))
            )
            result = record_annotation(
                _required(args.session_dir, "--session-dir"),
                judgment,
                replace=args.replace,
            )
        elif args.action == "export":
            result = export_annotation_submission(
                _required(args.session_dir, "--session-dir"),
                _required(args.output, "--output"),
                independence_attestation=args.attest_independent,
                candidate_identity_unknown=args.attest_identity_unknown,
                judgments_not_discussed=args.attest_not_discussed,
            )
        else:
            result = run_synthetic_mechanics_pilot(
                _required(args.output, "--output"), task_count=args.task_count
            )
        print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
        return 0
    except (RetrievalAgentError, ValueError, FileNotFoundError) as error:
        print(f"PHASE15_6_HUMAN_CALIBRATION_FAIL: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
