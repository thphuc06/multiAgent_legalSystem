from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
sys.stderr.reconfigure(encoding="utf-8")

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT / "poc" / "src"))

from legal_poc.errors import PocError  # noqa: E402
from legal_poc.io_utils import (  # noqa: E402
    canonical_json_hash,
    load_json,
    utc_now_iso,
    write_json,
)
from legal_poc.phase7 import (  # noqa: E402
    PHASE7_DIR,
    Phase7Runtime,
    evaluate_queries,
    load_phase7_config,
    run_negative_fixtures,
)
from legal_poc.phase7_models import Phase7GoldQuery  # noqa: E402

DEV_REPORT_PATH = PHASE7_DIR / "dev_report.json"
SEALED_REPORT_PATH = PHASE7_DIR / "sealed_report.json"
SEALED_STATE_PATH = PHASE7_DIR / "sealed_state.json"
NEGATIVE_REPORT_PATH = PHASE7_DIR / "negative_report.json"
RUNTIME_MANIFEST_PATH = PHASE7_DIR / "runtime_manifest.json"
FINAL_REPORT_PATH = PHASE7_DIR / "phase7_run.json"


def _write_negative() -> dict[str, object]:
    report = run_negative_fixtures(load_phase7_config())
    write_json(NEGATIVE_REPORT_PATH, report)
    return report


def _run_dev(*, replay_only: bool) -> dict[str, object]:
    negative = _write_negative()
    with Phase7Runtime(replay_only=replay_only) as runtime:
        report = evaluate_queries(runtime, split="dev")
        report.update(
            {
                "dev_frozen": report["status"] == "TECHNICAL_PASS",
                "sealed_test_execution_count": 0,
                "negative_fixture_status": negative["status"],
            }
        )
        if negative["status"] != "PASS":
            report["status"] = "NO_GO_PHASE_8"
        if replay_only:
            _assert_frozen_hash(DEV_REPORT_PATH, report)
            return {**report, "replay_validation_only": True}
        write_json(DEV_REPORT_PATH, report)
        write_json(RUNTIME_MANIFEST_PATH, runtime.runtime_manifest())
        return report


def _run_sealed(*, confirm: bool) -> dict[str, object]:
    if SEALED_REPORT_PATH.is_file():
        report = load_json(SEALED_REPORT_PATH)
        state = load_json(SEALED_STATE_PATH)
        if (
            report.get("status") not in {"TECHNICAL_PASS", "NO_GO_PHASE_8"}
            or state.get("sealed_test_execution_count") != 1
            or state.get("deterministic_hash") != report.get("deterministic_hash")
        ):
            raise PocError("Frozen Phase 7 sealed evidence is stale or invalid")
        return {**report, "replay_validation_only": True}
    if not confirm:
        raise PocError("The Phase 7 sealed split requires --confirm-sealed")
    if not DEV_REPORT_PATH.is_file():
        raise PocError("The Phase 7 sealed split requires a frozen dev report")
    dev = load_json(DEV_REPORT_PATH)
    if dev.get("status") != "TECHNICAL_PASS" or dev.get("dev_frozen") is not True:
        raise PocError("The Phase 7 dev gate has not passed and frozen")
    negative = _write_negative()
    if negative.get("status") != "PASS":
        raise PocError("Phase 7 negative gates failed before sealed execution")

    with Phase7Runtime(replay_only=False) as runtime:
        report = evaluate_queries(runtime, split="test")
        report.update(
            {
                "sealed_test_execution_count": 1,
                "sealed_test_used_for_tuning": False,
                "dev_deterministic_hash": dev["deterministic_hash"],
                "negative_fixture_status": negative["status"],
            }
        )
        write_json(SEALED_REPORT_PATH, report)
        write_json(
            SEALED_STATE_PATH,
            {
                "schema_version": "1.0",
                "created_at": utc_now_iso(),
                "sealed_test_execution_count": 1,
                "sealed_test_used_for_tuning": False,
                "query_set_version": runtime.gold.query_set_version,
                "dev_deterministic_hash": dev["deterministic_hash"],
                "deterministic_hash": report["deterministic_hash"],
            },
        )
        write_json(RUNTIME_MANIFEST_PATH, runtime.runtime_manifest())
        return report


def _replay(split: str) -> dict[str, object]:
    frozen_path = DEV_REPORT_PATH if split == "dev" else SEALED_REPORT_PATH
    if not frozen_path.is_file():
        raise PocError(f"Phase 7 {split} frozen report is missing")
    if split == "test":
        state = load_json(SEALED_STATE_PATH)
        if state.get("sealed_test_execution_count") != 1:
            raise PocError("Phase 7 sealed execution state is invalid")
    with Phase7Runtime(replay_only=True) as runtime:
        report = evaluate_queries(runtime, split=split)
    equivalence_hash = _assert_frozen_hash(frozen_path, report)
    frozen = load_json(frozen_path)
    return {
        **report,
        "replay_validation_only": True,
        "frozen_deterministic_hash": frozen["deterministic_hash"],
        "replay_equivalence_hash": equivalence_hash,
    }


def _assert_frozen_hash(path: Path, report: dict[str, object]) -> str:
    frozen = load_json(path)
    frozen_hash = _replay_equivalence_hash(frozen)
    replay_hash = _replay_equivalence_hash(report)
    if frozen_hash != replay_hash:
        raise PocError(f"Phase 7 replay differs from frozen evidence: {path.name}")
    return replay_hash


def _replay_equivalence_hash(report: dict[str, object]) -> str:
    results = []
    for row in report.get("results", []):
        if not isinstance(row, dict):
            raise PocError("Phase 7 evaluation report contains a non-object result")
        results.append(
            {
                key: value
                for key, value in row.items()
                if key != "generation_cache_hit"
            }
        )
    payload = {
        "split": report.get("split"),
        "query_set_version": report.get("query_set_version"),
        "results": results,
        "metrics": report.get("metrics"),
        "gates": report.get("gates"),
    }
    return canonical_json_hash(payload)


def _finalize() -> dict[str, object]:
    required = (
        DEV_REPORT_PATH,
        SEALED_REPORT_PATH,
        SEALED_STATE_PATH,
        NEGATIVE_REPORT_PATH,
        RUNTIME_MANIFEST_PATH,
    )
    missing = [str(path) for path in required if not path.is_file()]
    if missing:
        raise PocError(f"Phase 7 finalization evidence is missing: {missing}")
    dev = load_json(DEV_REPORT_PATH)
    sealed = load_json(SEALED_REPORT_PATH)
    state = load_json(SEALED_STATE_PATH)
    negative = load_json(NEGATIVE_REPORT_PATH)
    runtime = load_json(RUNTIME_MANIFEST_PATH)
    gates = {
        "dev": dev.get("status") == "TECHNICAL_PASS",
        "sealed": sealed.get("status") == "TECHNICAL_PASS",
        "negative_fixtures": negative.get("status") == "PASS",
        "sealed_execution_limit": state.get("sealed_test_execution_count") == 1,
        "sealed_not_used_for_tuning": (
            state.get("sealed_test_used_for_tuning") is False
        ),
        "runtime_manifest": runtime.get("status") == "PASS",
    }
    deterministic_payload = {
        "phase": 7,
        "scope": "bounded_single_turn_smoke_qa",
        "dev_deterministic_hash": dev.get("deterministic_hash"),
        "sealed_deterministic_hash": sealed.get("deterministic_hash"),
        "negative_fixture_count": negative.get("fixture_count"),
        "runtime_contract": {
            "phase3_hash": runtime.get("phase3_hash"),
            "phase6_input_manifest_hash": runtime.get("phase6_input_manifest_hash"),
            "phase6_local_manifest_hash": runtime.get("phase6_local_manifest_hash"),
            "database_content_hash": runtime.get("database_content_hash"),
            "generator_digest": runtime.get("generator", {}).get("digest"),
        },
        "gates": gates,
    }
    passed = all(gates.values())
    report = {
        "schema_version": "1.0",
        "generated_at": utc_now_iso(),
        "status": "TECHNICAL_PASS" if passed else "NO_GO_PHASE_8",
        "claim_ceiling": "TECHNICAL_PASS_FOR_BOUNDED_SMOKE_QA",
        "independent_legal_signoff": False,
        "q_and_a_ready": False,
        "bounded_smoke_q_and_a_ready": passed,
        "agent_ready": False,
        "next_phase_decision": (
            "GO_PHASE_8_RESEARCH_ONLY" if passed else "NO_GO_PHASE_8"
        ),
        **deterministic_payload,
        "deterministic_hash": canonical_json_hash(deterministic_payload),
        "limitations": [
            "Answers are exact evidence selections, not legal advice.",
            "No monetary amount, formula, or procedural guidance is in scope.",
            "No multi-turn, multi-agent, LangGraph, or specialist-agent behavior is evaluated.",
            "Gold and reviews are Codex-assisted without independent legal sign-off.",
        ],
    }
    write_json(FINAL_REPORT_PATH, report)
    return report


def _ask(args: argparse.Namespace) -> dict[str, object]:
    if not args.question or not args.domain:
        raise PocError("--action ask requires --question and --domain")
    query = Phase7GoldQuery(
        query_id="interactive_smoke",
        split="dev",
        domain=args.domain,
        text=args.question,
        as_of_date=args.as_of_date,
        expected_status="ABSTAIN",
        provenance="Interactive smoke request; no gold target.",
        review_status="approved",
        reviewer="interactive",
        notes="Not scored and not legal sign-off.",
    )
    with Phase7Runtime(replay_only=args.replay_only) as runtime:
        result = runtime.answer(query)
    return {
        "schema_version": "1.0",
        "status": result.verified.status,
        "claim_ceiling": "TECHNICAL_PASS_FOR_BOUNDED_SMOKE_QA",
        "independent_legal_signoff": False,
        "answer": result.verified.model_dump(mode="json"),
        "evidence_packet": result.packet.model_dump(mode="json"),
        "generation_cache_hit": result.generation_cache_hit,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--action",
        choices=("negative", "dev", "sealed", "replay", "finalize", "ask"),
        required=True,
    )
    parser.add_argument("--split", choices=("dev", "test"), default="dev")
    parser.add_argument("--confirm-sealed", action="store_true")
    parser.add_argument("--replay-only", action="store_true")
    parser.add_argument("--question")
    parser.add_argument("--domain")
    parser.add_argument("--as-of-date")
    args = parser.parse_args()
    try:
        if args.action == "negative":
            result = _write_negative()
        elif args.action == "dev":
            result = _run_dev(replay_only=args.replay_only)
        elif args.action == "sealed":
            result = _run_sealed(confirm=args.confirm_sealed)
        elif args.action == "replay":
            result = _replay(args.split)
        elif args.action == "finalize":
            result = _finalize()
        else:
            result = _ask(args)
    except (PocError, OSError, ValueError, KeyError) as error:
        blocked = {
            "schema_version": "1.0",
            "status": (
                "BLOCKED_ENVIRONMENT"
                if "connect" in str(error).lower()
                or "cuda" in str(error).lower()
                or "ollama" in str(error).lower()
                else "NO_GO_PHASE_8"
            ),
            "claim_ceiling": "TECHNICAL_PASS_FOR_BOUNDED_SMOKE_QA",
            "independent_legal_signoff": False,
            "errors": [str(error)],
        }
        print(f"PHASE7_FAIL: {error}", file=sys.stderr)
        print(json.dumps(blocked, ensure_ascii=False, indent=2))
        return 2
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result.get("status") in {"PASS", "ANSWER", "TECHNICAL_PASS"} else 2


if __name__ == "__main__":
    raise SystemExit(main())
