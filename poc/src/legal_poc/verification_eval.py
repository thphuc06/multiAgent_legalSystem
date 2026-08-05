"""Evaluation, freeze, and sealed-ledger controls for Phase 7.6."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Literal

from legal_poc.errors import RetrievalAgentError
from legal_poc.io_utils import canonical_json_hash, load_json, sha256_file, utc_now_iso, write_json
from legal_poc.paths import BUILD_POC_DIR, PROJECT_ROOT
from legal_poc.retrieval_agent import (
    RETRIEVAL_AGENT_CONFIG_PATH,
    RETRIEVAL_AGENT_GOLD_MANIFEST_PATH,
    RETRIEVAL_AGENT_GOLD_PATH,
    RETRIEVAL_AGENT_REMEDIATION_DIR,
)
from legal_poc.verification import (
    VERIFICATION_CONFIG_PATH,
    VERIFICATION_GOLD_MANIFEST_PATH,
    VERIFICATION_GOLD_PATH,
    VerificationRuntime,
    apply_corruption,
    load_verification_config,
)
from legal_poc.verification_models import VerificationGoldFixture

FixtureSplit = Literal["dev", "negative", "sealed"]

PHASE7_6_DIR = BUILD_POC_DIR / "phase7_6"
NEGATIVE_REPORT_PATH = PHASE7_6_DIR / "negative_report.json"
DEV_REPORT_PATH = PHASE7_6_DIR / "dev_report.json"
SEALED_REPORT_PATH = PHASE7_6_DIR / "sealed_report.json"
STABILITY_REPORT_PATH = PHASE7_6_DIR / "fresh_stability_report.json"
DEV_FREEZE_PATH = PHASE7_6_DIR / "dev_freeze.json"
SEALED_STATE_PATH = PHASE7_6_DIR / "sealed_state.json"
FINAL_REPORT_PATH = PHASE7_6_DIR / "phase7_6_run.json"

_REPORT_PATHS: dict[FixtureSplit, Path] = {
    "dev": DEV_REPORT_PATH,
    "negative": NEGATIVE_REPORT_PATH,
    "sealed": SEALED_REPORT_PATH,
}


def _evaluate_one(
    runtime: VerificationRuntime,
    fixture: VerificationGoldFixture,
    *,
    cache_mode: str,
) -> dict[str, Any]:
    raw_output = runtime.produce_output(
        request_id=fixture.fixture_id,
        question=fixture.question,
        domain=fixture.domain,
        as_of_date=fixture.as_of_date,
        cache_mode=cache_mode,
    )
    corrupted_output = apply_corruption(raw_output, fixture.corruption)
    result = runtime.verify(corrupted_output, request_id=fixture.fixture_id)
    actual_reasons = sorted(
        {
            *result.envelope_defect_reasons,
            *(reason for item in result.item_results for reason in item.defect_reasons),
        }
    )
    passed = result.status == fixture.expected_status and (
        fixture.expected_defect_reason is None
        or fixture.expected_defect_reason in actual_reasons
    )
    return {
        "fixture_id": fixture.fixture_id,
        "split": fixture.split,
        "domain": fixture.domain,
        "corruption": fixture.corruption,
        "expected_status": fixture.expected_status,
        "expected_defect_reason": fixture.expected_defect_reason,
        "actual_status": result.status,
        "actual_defect_reasons": actual_reasons,
        "model_calls": result.model_calls,
        "check_latency_ms": result.check_latency_ms,
        "passed": passed,
        "source_run_id": raw_output.run_id,
        "result": result.model_dump(mode="json"),
    }


def _metric(rows: list[dict[str, Any]], key: str) -> float:
    if not rows:
        return 1.0
    return sum(int(row[key]) for row in rows) / len(rows)


def evaluate_split(
    runtime: VerificationRuntime,
    split: FixtureSplit,
    *,
    cache_mode: str = "read_write",
    persist: bool = True,
) -> dict[str, Any]:
    fixtures = [row for row in runtime.gold.fixtures if row.split == split]
    results = [_evaluate_one(runtime, row, cache_mode=cache_mode) for row in fixtures]
    metrics = {
        "accuracy": _metric(results, "passed"),
        "zero_model_calls": all(row["model_calls"] == 0 for row in results),
    }
    report = {
        "schema_version": "1.0",
        "generated_at": utc_now_iso(),
        "split": split,
        "cache_mode": cache_mode,
        "fixture_count": len(results),
        "status": (
            "PASS"
            if metrics["accuracy"] == 1.0 and metrics["zero_model_calls"]
            else "FAIL"
        ),
        "metrics": metrics,
        "results": results,
    }
    if persist:
        write_json(_REPORT_PATHS[split], report)
    return report


def evaluate_fresh_stability(
    runtime: VerificationRuntime,
    *,
    runs: int = 3,
) -> dict[str, Any]:
    if runs != 3:
        raise RetrievalAgentError("Phase 7.6 requires exactly three fresh dev runs")
    reports = [
        evaluate_split(runtime, "dev", cache_mode="bypass", persist=False)
        for _ in range(runs)
    ]
    signatures = [
        [
            {
                "fixture_id": row["fixture_id"],
                "actual_status": row["actual_status"],
                "actual_defect_reasons": row["actual_defect_reasons"],
            }
            for row in report["results"]
        ]
        for report in reports
    ]
    run_passes = [report["metrics"]["accuracy"] == 1.0 for report in reports]
    deterministic = all(signature == signatures[0] for signature in signatures[1:])
    stability = 1.0 if deterministic and all(run_passes) else 0.0
    report = {
        "schema_version": "1.0",
        "generated_at": utc_now_iso(),
        "fresh_inference_runs": runs,
        "cache_mode": "bypass",
        "run_passes": run_passes,
        "signature_sha256": [canonical_json_hash(signature) for signature in signatures],
        "fresh_stability": stability,
        "status": "PASS" if stability == 1.0 else "FAIL",
    }
    write_json(STABILITY_REPORT_PATH, report)
    return report


def _require_pass(path: Path) -> dict[str, Any]:
    if not path.is_file():
        raise RetrievalAgentError(f"Required Phase 7.6 report is missing: {path.name}")
    report = load_json(path)
    if report.get("status") != "PASS":
        raise RetrievalAgentError(f"Required Phase 7.6 gate failed: {path.name}")
    return report


def _frozen_paths() -> dict[str, Path]:
    return {
        "phase7_5_r1_config": RETRIEVAL_AGENT_CONFIG_PATH,
        "phase7_5_r1_gold": RETRIEVAL_AGENT_GOLD_PATH,
        "phase7_5_r1_gold_manifest": RETRIEVAL_AGENT_GOLD_MANIFEST_PATH,
        "phase7_5_r1_sealed_report": RETRIEVAL_AGENT_REMEDIATION_DIR / "sealed_report.json",
        "phase7_5_r1_final_report": RETRIEVAL_AGENT_REMEDIATION_DIR / "phase7_5_r1_run.json",
        "phase7_6_config": VERIFICATION_CONFIG_PATH,
        "phase7_6_gold": VERIFICATION_GOLD_PATH,
        "phase7_6_gold_manifest": VERIFICATION_GOLD_MANIFEST_PATH,
        "phase7_6_models_source": (
            PROJECT_ROOT / "poc" / "src" / "legal_poc" / "verification_models.py"
        ),
        "phase7_6_runtime_source": (
            PROJECT_ROOT / "poc" / "src" / "legal_poc" / "verification.py"
        ),
        "phase7_6_evaluation_source": (
            PROJECT_ROOT / "poc" / "src" / "legal_poc" / "verification_eval.py"
        ),
        "phase7_6_entrypoint_source": (
            PROJECT_ROOT / "poc" / "scripts" / "20_phase7_6_verification.py"
        ),
        "pyproject": PROJECT_ROOT / "pyproject.toml",
        "uv_lock": PROJECT_ROOT / "uv.lock",
        "negative_report": NEGATIVE_REPORT_PATH,
        "dev_report": DEV_REPORT_PATH,
        "fresh_stability_report": STABILITY_REPORT_PATH,
    }


def freeze_dev() -> dict[str, Any]:
    reports = {
        "negative": _require_pass(NEGATIVE_REPORT_PATH),
        "dev": _require_pass(DEV_REPORT_PATH),
        "fresh_stability": _require_pass(STABILITY_REPORT_PATH),
    }
    _ = reports
    frozen_files = _frozen_paths()
    payload = {
        "schema_version": "1.0",
        "frozen_at": utc_now_iso(),
        "state": "FROZEN_FOR_SEALED",
        "sealed_executions": 0,
        "sealed_used_for_tuning": False,
        "frozen_sha256": {
            name: sha256_file(path) for name, path in sorted(frozen_files.items())
        },
    }
    payload["freeze_sha256"] = canonical_json_hash(payload)
    write_json(DEV_FREEZE_PATH, payload)
    return payload


def _validate_freeze() -> dict[str, Any]:
    if not DEV_FREEZE_PATH.is_file():
        raise RetrievalAgentError("Phase 7.6 dev freeze is missing")
    freeze = load_json(DEV_FREEZE_PATH)
    if freeze.get("state") != "FROZEN_FOR_SEALED":
        raise RetrievalAgentError("Phase 7.6 dev freeze state is invalid")
    expected = freeze.get("freeze_sha256")
    payload = {key: value for key, value in freeze.items() if key != "freeze_sha256"}
    if expected != canonical_json_hash(payload):
        raise RetrievalAgentError("Phase 7.6 dev freeze hash mismatch")
    paths = _frozen_paths()
    if set(freeze.get("frozen_sha256", {})) != set(paths):
        raise RetrievalAgentError("Phase 7.6 frozen artifact inventory mismatch")
    for name, path in paths.items():
        if freeze["frozen_sha256"].get(name) != sha256_file(path):
            raise RetrievalAgentError(f"Phase 7.6 frozen artifact drift: {name}")
    return freeze


def execute_sealed_once(
    runtime: VerificationRuntime,
    *,
    confirmed: bool,
) -> dict[str, Any]:
    if SEALED_STATE_PATH.is_file():
        state = load_json(SEALED_STATE_PATH)
        if state.get("execution_count") != 1:
            raise RetrievalAgentError("Phase 7.6 sealed ledger is invalid")
        if state.get("state") == "COMPLETED" and SEALED_REPORT_PATH.is_file():
            return load_json(SEALED_REPORT_PATH)
        raise RetrievalAgentError(
            "Phase 7.6 sealed execution was already consumed but did not complete"
        )
    if not confirmed:
        raise RetrievalAgentError("Sealed execution requires --confirm-sealed")
    freeze = _validate_freeze()
    state = {
        "schema_version": "1.0",
        "state": "RUNNING",
        "started_at": utc_now_iso(),
        "execution_count": 1,
        "execution_limit": 1,
        "dev_freeze_sha256": sha256_file(DEV_FREEZE_PATH),
        "freeze_contract_sha256": freeze["freeze_sha256"],
        "sealed_used_for_tuning": False,
    }
    write_json(SEALED_STATE_PATH, state)
    report = evaluate_split(runtime, "sealed", cache_mode="read_write", persist=False)
    write_json(SEALED_REPORT_PATH, report)
    completed = {
        **state,
        "state": "COMPLETED",
        "completed_at": utc_now_iso(),
        "sealed_report_sha256": sha256_file(SEALED_REPORT_PATH),
        "sealed_status": report["status"],
    }
    write_json(SEALED_STATE_PATH, completed)
    return report


def replay_split(
    runtime: VerificationRuntime,
    split: FixtureSplit,
) -> dict[str, Any]:
    expected_path = _REPORT_PATHS[split]
    if not expected_path.is_file():
        raise RetrievalAgentError(f"Cannot replay missing {split} report")
    expected = load_json(expected_path)
    replayed = evaluate_split(runtime, split, cache_mode="replay", persist=False)
    expected_signature = [row["result"]["run_id"] for row in expected["results"]]
    actual_signature = [row["result"]["run_id"] for row in replayed["results"]]
    return {
        "schema_version": "1.0",
        "split": split,
        "status": "PASS" if expected_signature == actual_signature else "FAIL",
        "expected_run_ids_sha256": canonical_json_hash(expected_signature),
        "actual_run_ids_sha256": canonical_json_hash(actual_signature),
        "fixture_count": len(actual_signature),
    }


def finalize_phase7_6() -> dict[str, Any]:
    config = load_verification_config()
    negative = _require_pass(NEGATIVE_REPORT_PATH)
    dev = _require_pass(DEV_REPORT_PATH)
    stability = _require_pass(STABILITY_REPORT_PATH)
    if not SEALED_REPORT_PATH.is_file() or not SEALED_STATE_PATH.is_file():
        raise RetrievalAgentError("Phase 7.6 sealed artifacts are missing")
    sealed = load_json(SEALED_REPORT_PATH)
    sealed_state = load_json(SEALED_STATE_PATH)
    gates = {
        "negative_safety": (
            negative["metrics"]["accuracy"] == config.gates.required_negative_accuracy
        ),
        "dev": dev["metrics"]["accuracy"] == config.gates.required_dev_accuracy,
        "fresh_stability": (
            stability["fresh_stability"] == config.gates.required_fresh_stability
        ),
        "sealed": sealed["metrics"]["accuracy"] == config.gates.required_sealed_accuracy,
        "zero_model_calls": all(
            report["metrics"]["zero_model_calls"] for report in (negative, dev, sealed)
        ),
        "sealed_execution_once": (
            sealed_state.get("execution_count") == config.gates.sealed_execution_limit
            and sealed_state.get("state") == "COMPLETED"
        ),
        "sealed_not_used_for_tuning": (
            sealed_state.get("sealed_used_for_tuning") is False
        ),
    }
    passed = all(gates.values())
    result = {
        "schema_version": "1.0",
        "generated_at": utc_now_iso(),
        "status": (
            "GO_NEXT_LEGAL_SPECIALIST_COMPOSITION" if passed else "NO_GO_VERIFICATION_COMPOSITION"
        ),
        "claim_ceiling": (
            "TECHNICAL_PASS_FOR_RETRIEVAL_EVIDENCE_TO_VERIFICATION_COMPOSITION"
            if passed
            else "TECHNICAL_EVALUATION_INCOMPLETE_OR_FAILED"
        ),
        "independent_legal_signoff": False,
        "full_multiagent_authorized": False,
        "gates": gates,
        "metrics": {
            "negative": negative["metrics"],
            "dev": dev["metrics"],
            "sealed": sealed["metrics"],
            "fresh_stability": stability["fresh_stability"],
        },
        "artifact_sha256": {
            path.name: sha256_file(path)
            for path in (
                NEGATIVE_REPORT_PATH,
                DEV_REPORT_PATH,
                STABILITY_REPORT_PATH,
                DEV_FREEZE_PATH,
                SEALED_STATE_PATH,
                SEALED_REPORT_PATH,
            )
        },
    }
    result["run_sha256"] = canonical_json_hash(result)
    write_json(FINAL_REPORT_PATH, result)
    return result
