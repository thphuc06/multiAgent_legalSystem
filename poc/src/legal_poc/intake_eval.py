"""Evaluation, freeze, and sealed-ledger controls for Phase 8
(bounded Intake/`intake_clarify` loop)."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Literal

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command

from legal_poc.errors import RetrievalAgentError
from legal_poc.intake_classifier import INTAKE_CLASSIFIER_CONFIG_PATH, IntakeClassifierRuntime
from legal_poc.intake_graph import build_intake_graph
from legal_poc.intake_graph_phase9 import build_phase9_intake_graph
from legal_poc.intake_graph_phase10 import build_phase10_intake_graph
from legal_poc.intake_graph_phase11 import build_phase11_intake_graph
from legal_poc.intake_models import (
    IntakeCaseState,
    IntakeClassifierConfig,
    NarrativeExtractionConfig,
    Phase8_5Config,
    Phase8_5GoldFixtureSet,
    Phase8Config,
    Phase8GoldFixture,
    Phase8GoldFixtureSet,
    Phase9CaseState,
    Phase9GoldFixture,
    Phase9GoldFixtureSet,
    Phase10GoldFixture,
    Phase10GoldFixtureSet,
    Phase11CaseState,
    Phase11GoldFixture,
    Phase11GoldFixtureSet,
    QuestionRewriteConfig,
)
from legal_poc.io_utils import (
    canonical_json_hash,
    load_json,
    load_yaml,
    sha256_file,
    utc_now_iso,
    write_json,
)
from legal_poc.narrative_fact_extractor import (
    NARRATIVE_EXTRACTOR_CONFIG_PATH,
    NarrativeFactExtractionRuntime,
    load_narrative_extraction_config,
)
from legal_poc.paths import (
    PHASE8_5_DIR,
    PHASE8_DIR,
    PHASE9_DIR,
    PHASE10_DIR,
    PHASE11_DIR,
    PROJECT_ROOT,
)
from legal_poc.question_rewriter import (
    QUESTION_REWRITE_CONFIG_PATH,
    QuestionRewriteRuntime,
    load_question_rewrite_config,
)
from legal_poc.specialist_eval import PHASE7_9_FINAL_REPORT_PATH
from legal_poc.specialist_lao_dong import (
    FACT_CATALOG_PATH,
    SPECIALIST_CONFIG_PATH,
    SpecialistRuntime,
)

FixtureSplit = Literal["dev", "negative", "sealed"]

PHASE8_CONFIG_PATH = PROJECT_ROOT / "poc" / "config" / "phase8_intake_clarify.yaml"
PHASE8_GOLD_PATH = PROJECT_ROOT / "poc" / "gold" / "phase8_intake_clarify.yaml"
PHASE8_GOLD_MANIFEST_PATH = PROJECT_ROOT / "poc" / "gold" / "phase8_intake_clarify_manifest.json"

NEGATIVE_REPORT_PATH = PHASE8_DIR / "negative_report.json"
DEV_REPORT_PATH = PHASE8_DIR / "dev_report.json"
SEALED_REPORT_PATH = PHASE8_DIR / "sealed_report.json"
STABILITY_REPORT_PATH = PHASE8_DIR / "fresh_stability_report.json"
DEV_FREEZE_PATH = PHASE8_DIR / "dev_freeze.json"
SEALED_STATE_PATH = PHASE8_DIR / "sealed_state.json"
FINAL_REPORT_PATH = PHASE8_DIR / "phase8_run.json"

_REPORT_PATHS: dict[FixtureSplit, Path] = {
    "dev": DEV_REPORT_PATH,
    "negative": NEGATIVE_REPORT_PATH,
    "sealed": SEALED_REPORT_PATH,
}

# --- Phase 8.5 (free-text fact-value mapping): same mechanism as Phase 8
# above (build_intake_graph/_evaluate_one do not care whether resume_value
# is an exact token or free text), a separate frozen config/gold/report set
# layered on top of Phase 8's already-completed sealed artifacts. ---

PHASE8_5_CONFIG_PATH = PROJECT_ROOT / "poc" / "config" / "phase8_5_free_text_fact_mapping.yaml"
PHASE8_5_GOLD_PATH = PROJECT_ROOT / "poc" / "gold" / "phase8_5_free_text_fact_mapping.yaml"

NEGATIVE_REPORT_PATH_8_5 = PHASE8_5_DIR / "negative_report.json"
DEV_REPORT_PATH_8_5 = PHASE8_5_DIR / "dev_report.json"
SEALED_REPORT_PATH_8_5 = PHASE8_5_DIR / "sealed_report.json"
STABILITY_REPORT_PATH_8_5 = PHASE8_5_DIR / "fresh_stability_report.json"
DEV_FREEZE_PATH_8_5 = PHASE8_5_DIR / "dev_freeze.json"
SEALED_STATE_PATH_8_5 = PHASE8_5_DIR / "sealed_state.json"
FINAL_REPORT_PATH_8_5 = PHASE8_5_DIR / "phase8_5_run.json"

_REPORT_PATHS_8_5: dict[FixtureSplit, Path] = {
    "dev": DEV_REPORT_PATH_8_5,
    "negative": NEGATIVE_REPORT_PATH_8_5,
    "sealed": SEALED_REPORT_PATH_8_5,
}


def load_phase8_config() -> Phase8Config:
    return Phase8Config.model_validate(load_yaml(PHASE8_CONFIG_PATH))


def load_phase8_gold() -> Phase8GoldFixtureSet:
    return Phase8GoldFixtureSet.model_validate(load_yaml(PHASE8_GOLD_PATH))


def validate_phase8_contracts(config: Phase8Config) -> None:
    errors: list[str] = []
    expected = {
        "phase7_7_config_sha256": sha256_file(SPECIALIST_CONFIG_PATH),
        "phase7_8_fact_catalog_sha256": sha256_file(FACT_CATALOG_PATH),
    }
    for field, actual in expected.items():
        if getattr(config.input_contract, field) != actual:
            errors.append(f"Phase 8 frozen input hash drift: {field}")
    if errors:
        raise RetrievalAgentError("; ".join(errors))


def _evaluate_one(
    runtime: SpecialistRuntime,
    fixture: Phase8GoldFixture,
    *,
    cache_mode: str,
) -> dict[str, Any]:
    graph = build_intake_graph(runtime, checkpointer=InMemorySaver(), cache_mode=cache_mode)
    config = {"configurable": {"thread_id": fixture.fixture_id}}
    state = IntakeCaseState(
        case_id=fixture.fixture_id,
        question=fixture.question,
        domain=fixture.domain,
        as_of_date=fixture.as_of_date,
        facts=fixture.initial_facts,
    )
    first = graph.invoke(state, config=config)
    paused = "__interrupt__" in first
    pause_ok = paused == fixture.expects_pause
    open_question_fact_key = None
    if paused:
        open_question_fact_key = first["__interrupt__"][0].value.get("fact_key")

    if fixture.expects_pause and paused:
        final = graph.invoke(Command(resume=fixture.resume_value), config=config)
    else:
        final = first

    latest_output = final.get("latest_output") or {}
    actual_status = latest_output.get("status")
    actual_verdict_trace = latest_output.get("verdict_trace") or []
    issue = latest_output.get("issue")
    actual_owner_ids = issue.get("owner_ids") if issue else None

    status_ok = actual_status == fixture.expected_status
    verdict_ok = (
        not fixture.expected_verdict_path
        or actual_verdict_trace == fixture.expected_verdict_path
    )
    owner_ok = (
        fixture.expected_owner_id is None
        or (actual_owner_ids is not None and fixture.expected_owner_id in actual_owner_ids)
    )
    open_question_ok = (
        fixture.expected_open_question_fact_key is None
        or fixture.expected_open_question_fact_key == open_question_fact_key
    )
    # A second pause on the exact same case (never allowed by MAX_CLARIFY_ROUNDS=1)
    # would only be reachable if the resumed invocation itself paused again.
    no_double_pause = "__interrupt__" not in final

    passed = (
        pause_ok
        and status_ok
        and verdict_ok
        and owner_ok
        and open_question_ok
        and no_double_pause
    )
    return {
        "fixture_id": fixture.fixture_id,
        "split": fixture.split,
        "expects_pause": fixture.expects_pause,
        "paused": paused,
        "expected_status": fixture.expected_status,
        "actual_status": actual_status,
        "expected_verdict_path": fixture.expected_verdict_path,
        "actual_verdict_trace": actual_verdict_trace,
        "expected_owner_id": fixture.expected_owner_id,
        "actual_owner_ids": actual_owner_ids,
        "expected_open_question_fact_key": fixture.expected_open_question_fact_key,
        "actual_open_question_fact_key": open_question_fact_key,
        "pause_ok": pause_ok,
        "status_ok": status_ok,
        "verdict_ok": verdict_ok,
        "owner_ok": owner_ok,
        "open_question_ok": open_question_ok,
        "no_double_pause": no_double_pause,
        "passed": passed,
        "final_clarify_rounds": final.get("clarify_rounds"),
    }


def _metric(rows: list[dict[str, Any]], key: str) -> float:
    if not rows:
        return 1.0
    return sum(int(row[key]) for row in rows) / len(rows)


def evaluate_split(
    runtime: SpecialistRuntime,
    split: FixtureSplit,
    *,
    cache_mode: str = "read_write",
    persist: bool = True,
    fixtures: list[Phase8GoldFixture] | None = None,
) -> dict[str, Any]:
    source = fixtures if fixtures is not None else load_phase8_gold().fixtures
    split_fixtures = [row for row in source if row.split == split]
    results = [_evaluate_one(runtime, row, cache_mode=cache_mode) for row in split_fixtures]
    metrics = {"accuracy": _metric(results, "passed")}
    report = {
        "schema_version": "1.0",
        "generated_at": utc_now_iso(),
        "split": split,
        "cache_mode": cache_mode,
        "fixture_count": len(results),
        "status": "PASS" if all(metrics[key] == 1.0 for key in metrics) else "FAIL",
        "metrics": metrics,
        "results": results,
    }
    if persist:
        write_json(_REPORT_PATHS[split], report)
    return report


def evaluate_fresh_stability(runtime: SpecialistRuntime, *, runs: int = 3) -> dict[str, Any]:
    if runs != 3:
        raise RetrievalAgentError("Phase 8 requires exactly three fresh dev runs")
    dev_fixtures = [row for row in load_phase8_gold().fixtures if row.split == "dev"]
    reports = [
        evaluate_split(runtime, "dev", cache_mode="bypass", persist=False, fixtures=dev_fixtures)
        for _ in range(runs)
    ]
    signatures = [
        [
            {
                "fixture_id": row["fixture_id"],
                "actual_status": row["actual_status"],
                "actual_verdict_trace": row["actual_verdict_trace"],
                "actual_owner_ids": row["actual_owner_ids"],
                "actual_open_question_fact_key": row["actual_open_question_fact_key"],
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
        "run_passes": run_passes,
        "signature_sha256": [canonical_json_hash(signature) for signature in signatures],
        "fresh_stability": stability,
        "status": "PASS" if stability == 1.0 else "FAIL",
    }
    write_json(STABILITY_REPORT_PATH, report)
    return report


def _require_pass(path: Path) -> dict[str, Any]:
    if not path.is_file():
        raise RetrievalAgentError(f"Required Phase 8 report is missing: {path.name}")
    report = load_json(path)
    if report.get("status") != "PASS":
        raise RetrievalAgentError(f"Required Phase 8 gate failed: {path.name}")
    return report


def _frozen_paths() -> dict[str, Path]:
    return {
        "phase7_7_config": SPECIALIST_CONFIG_PATH,
        "phase7_8_fact_catalog": FACT_CATALOG_PATH,
        "phase8_config": PHASE8_CONFIG_PATH,
        "phase8_gold": PHASE8_GOLD_PATH,
        "phase8_gold_manifest": PHASE8_GOLD_MANIFEST_PATH,
        "phase8_models_source": PROJECT_ROOT / "poc" / "src" / "legal_poc" / "intake_models.py",
        "phase8_graph_source": PROJECT_ROOT / "poc" / "src" / "legal_poc" / "intake_graph.py",
        "phase8_eval_source": PROJECT_ROOT / "poc" / "src" / "legal_poc" / "intake_eval.py",
        "phase8_entrypoint_source": (
            PROJECT_ROOT / "poc" / "scripts" / "23_phase8_intake_clarify.py"
        ),
        "phase8_test_source": PROJECT_ROOT / "tests" / "poc" / "test_intake_graph.py",
        "pyproject": PROJECT_ROOT / "pyproject.toml",
        "uv_lock": PROJECT_ROOT / "uv.lock",
        "negative_report": NEGATIVE_REPORT_PATH,
        "dev_report": DEV_REPORT_PATH,
        "fresh_stability_report": STABILITY_REPORT_PATH,
    }


def freeze_dev() -> dict[str, Any]:
    _require_pass(NEGATIVE_REPORT_PATH)
    _require_pass(DEV_REPORT_PATH)
    _require_pass(STABILITY_REPORT_PATH)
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
        raise RetrievalAgentError("Phase 8 dev freeze is missing")
    freeze = load_json(DEV_FREEZE_PATH)
    if freeze.get("state") != "FROZEN_FOR_SEALED":
        raise RetrievalAgentError("Phase 8 dev freeze state is invalid")
    expected = freeze.get("freeze_sha256")
    payload = {key: value for key, value in freeze.items() if key != "freeze_sha256"}
    if expected != canonical_json_hash(payload):
        raise RetrievalAgentError("Phase 8 dev freeze hash mismatch")
    paths = _frozen_paths()
    if set(freeze.get("frozen_sha256", {})) != set(paths):
        raise RetrievalAgentError("Phase 8 frozen artifact inventory mismatch")
    for name, path in paths.items():
        if freeze["frozen_sha256"].get(name) != sha256_file(path):
            raise RetrievalAgentError(f"Phase 8 frozen artifact drift: {name}")
    return freeze


def execute_sealed_once(runtime: SpecialistRuntime, *, confirmed: bool) -> dict[str, Any]:
    if SEALED_STATE_PATH.is_file():
        state = load_json(SEALED_STATE_PATH)
        if state.get("execution_count") != 1:
            raise RetrievalAgentError("Phase 8 sealed ledger is invalid")
        if state.get("state") == "COMPLETED" and SEALED_REPORT_PATH.is_file():
            return load_json(SEALED_REPORT_PATH)
        raise RetrievalAgentError(
            "Phase 8 sealed execution was already consumed but did not complete"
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
    report = evaluate_split(runtime, "sealed", persist=False)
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


def replay_split(runtime: SpecialistRuntime, split: FixtureSplit) -> dict[str, Any]:
    expected_path = _REPORT_PATHS[split]
    if not expected_path.is_file():
        raise RetrievalAgentError(f"Cannot replay missing {split} report")
    expected = load_json(expected_path)
    replayed = evaluate_split(runtime, split, cache_mode="replay", persist=False)
    expected_signature = [
        (row["actual_status"], tuple(row["actual_verdict_trace"]), row["fixture_id"])
        for row in expected["results"]
    ]
    actual_signature = [
        (row["actual_status"], tuple(row["actual_verdict_trace"]), row["fixture_id"])
        for row in replayed["results"]
    ]
    return {
        "schema_version": "1.0",
        "split": split,
        "status": "PASS" if expected_signature == actual_signature else "FAIL",
        "expected_signature_sha256": canonical_json_hash(expected_signature),
        "actual_signature_sha256": canonical_json_hash(actual_signature),
        "fixture_count": len(actual_signature),
    }


def finalize_phase8() -> dict[str, Any]:
    negative = _require_pass(NEGATIVE_REPORT_PATH)
    dev = _require_pass(DEV_REPORT_PATH)
    stability = _require_pass(STABILITY_REPORT_PATH)
    if not SEALED_REPORT_PATH.is_file() or not SEALED_STATE_PATH.is_file():
        raise RetrievalAgentError("Phase 8 sealed artifacts are missing")
    sealed = load_json(SEALED_REPORT_PATH)
    sealed_state = load_json(SEALED_STATE_PATH)
    gates = {
        "negative_safety": negative["metrics"]["accuracy"] == 1.0,
        "dev": dev["metrics"]["accuracy"] == 1.0,
        "fresh_stability": stability["fresh_stability"] == 1.0,
        "sealed": sealed["metrics"]["accuracy"] == 1.0,
        "sealed_execution_once": (
            sealed_state.get("execution_count") == 1
            and sealed_state.get("state") == "COMPLETED"
        ),
        "sealed_not_used_for_tuning": sealed_state.get("sealed_used_for_tuning") is False,
    }
    passed = all(gates.values())
    result = {
        "schema_version": "1.0",
        "generated_at": utc_now_iso(),
        "status": "GO_NEXT_FREE_TEXT_FACT_MAPPING" if passed else "NO_GO_INTAKE_CLARIFY_LOOP",
        "claim_ceiling": (
            "TECHNICAL_PASS_FOR_BOUNDED_INTAKE_CLARIFY_LOOP"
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


# --- Phase 8.5 (free-text fact-value mapping) ---
# Mirrors the Phase 8 functions above exactly (build_intake_graph and
# _evaluate_one are already free-text-agnostic -- resume_value was always
# just a string); only the frozen paths/config/gold differ, kept as
# separate functions rather than parametrizing the Phase 8 ones, matching
# how specialist_eval.py keeps Phase 7.7's and Phase 7.8's protocol
# functions separate rather than merged.


def load_phase8_5_config() -> Phase8_5Config:
    return Phase8_5Config.model_validate(load_yaml(PHASE8_5_CONFIG_PATH))


def load_phase8_5_gold() -> Phase8_5GoldFixtureSet:
    return Phase8_5GoldFixtureSet.model_validate(load_yaml(PHASE8_5_GOLD_PATH))


def validate_phase8_5_contracts(config: Phase8_5Config) -> None:
    errors: list[str] = []
    expected = {
        "phase7_7_config_sha256": sha256_file(SPECIALIST_CONFIG_PATH),
        "phase7_8_fact_catalog_sha256": sha256_file(FACT_CATALOG_PATH),
        "phase8_final_report_sha256": sha256_file(FINAL_REPORT_PATH),
    }
    for field, actual in expected.items():
        if getattr(config.input_contract, field) != actual:
            errors.append(f"Phase 8.5 frozen input hash drift: {field}")
    if errors:
        raise RetrievalAgentError("; ".join(errors))


def evaluate_split_8_5(
    runtime: SpecialistRuntime,
    split: FixtureSplit,
    *,
    cache_mode: str = "read_write",
    persist: bool = True,
    fixtures: list[Phase8GoldFixture] | None = None,
) -> dict[str, Any]:
    source = fixtures if fixtures is not None else load_phase8_5_gold().fixtures
    split_fixtures = [row for row in source if row.split == split]
    results = [_evaluate_one(runtime, row, cache_mode=cache_mode) for row in split_fixtures]
    metrics = {"accuracy": _metric(results, "passed")}
    report = {
        "schema_version": "1.0",
        "generated_at": utc_now_iso(),
        "split": split,
        "cache_mode": cache_mode,
        "fixture_count": len(results),
        "status": "PASS" if all(metrics[key] == 1.0 for key in metrics) else "FAIL",
        "metrics": metrics,
        "results": results,
    }
    if persist:
        write_json(_REPORT_PATHS_8_5[split], report)
    return report


def evaluate_fresh_stability_8_5(runtime: SpecialistRuntime, *, runs: int = 3) -> dict[str, Any]:
    if runs != 3:
        raise RetrievalAgentError("Phase 8.5 requires exactly three fresh dev runs")
    dev_fixtures = [row for row in load_phase8_5_gold().fixtures if row.split == "dev"]
    reports = [
        evaluate_split_8_5(
            runtime, "dev", cache_mode="bypass", persist=False, fixtures=dev_fixtures
        )
        for _ in range(runs)
    ]
    signatures = [
        [
            {
                "fixture_id": row["fixture_id"],
                "actual_status": row["actual_status"],
                "actual_verdict_trace": row["actual_verdict_trace"],
                "actual_owner_ids": row["actual_owner_ids"],
                "actual_open_question_fact_key": row["actual_open_question_fact_key"],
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
        "run_passes": run_passes,
        "signature_sha256": [canonical_json_hash(signature) for signature in signatures],
        "fresh_stability": stability,
        "status": "PASS" if stability == 1.0 else "FAIL",
    }
    write_json(STABILITY_REPORT_PATH_8_5, report)
    return report


def _frozen_paths_8_5() -> dict[str, Path]:
    return {
        "phase7_7_config": SPECIALIST_CONFIG_PATH,
        "phase7_8_fact_catalog": FACT_CATALOG_PATH,
        "phase8_final_report": FINAL_REPORT_PATH,
        "phase8_5_config": PHASE8_5_CONFIG_PATH,
        "phase8_5_gold": PHASE8_5_GOLD_PATH,
        "phase8_5_models_source": PROJECT_ROOT / "poc" / "src" / "legal_poc" / "intake_models.py",
        "phase8_5_graph_source": PROJECT_ROOT / "poc" / "src" / "legal_poc" / "intake_graph.py",
        "phase8_5_eval_source": PROJECT_ROOT / "poc" / "src" / "legal_poc" / "intake_eval.py",
        "phase8_5_specialist_source": (
            PROJECT_ROOT / "poc" / "src" / "legal_poc" / "specialist_lao_dong.py"
        ),
        "phase8_5_entrypoint_source": (
            PROJECT_ROOT / "poc" / "scripts" / "24_phase8_5_free_text_fact_mapping.py"
        ),
        "phase8_5_test_source": PROJECT_ROOT / "tests" / "poc" / "test_intake_graph.py",
        "phase8_5_fact_mapping_test_source": (
            PROJECT_ROOT / "tests" / "poc" / "test_specialist_lao_dong_fact_mapping.py"
        ),
        "pyproject": PROJECT_ROOT / "pyproject.toml",
        "uv_lock": PROJECT_ROOT / "uv.lock",
        "negative_report": NEGATIVE_REPORT_PATH_8_5,
        "dev_report": DEV_REPORT_PATH_8_5,
        "fresh_stability_report": STABILITY_REPORT_PATH_8_5,
    }


def freeze_dev_8_5() -> dict[str, Any]:
    _require_pass(NEGATIVE_REPORT_PATH_8_5)
    _require_pass(DEV_REPORT_PATH_8_5)
    _require_pass(STABILITY_REPORT_PATH_8_5)
    frozen_files = _frozen_paths_8_5()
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
    write_json(DEV_FREEZE_PATH_8_5, payload)
    return payload


def _validate_freeze_8_5() -> dict[str, Any]:
    if not DEV_FREEZE_PATH_8_5.is_file():
        raise RetrievalAgentError("Phase 8.5 dev freeze is missing")
    freeze = load_json(DEV_FREEZE_PATH_8_5)
    if freeze.get("state") != "FROZEN_FOR_SEALED":
        raise RetrievalAgentError("Phase 8.5 dev freeze state is invalid")
    expected = freeze.get("freeze_sha256")
    payload = {key: value for key, value in freeze.items() if key != "freeze_sha256"}
    if expected != canonical_json_hash(payload):
        raise RetrievalAgentError("Phase 8.5 dev freeze hash mismatch")
    paths = _frozen_paths_8_5()
    if set(freeze.get("frozen_sha256", {})) != set(paths):
        raise RetrievalAgentError("Phase 8.5 frozen artifact inventory mismatch")
    for name, path in paths.items():
        if freeze["frozen_sha256"].get(name) != sha256_file(path):
            raise RetrievalAgentError(f"Phase 8.5 frozen artifact drift: {name}")
    return freeze


def execute_sealed_once_8_5(runtime: SpecialistRuntime, *, confirmed: bool) -> dict[str, Any]:
    if SEALED_STATE_PATH_8_5.is_file():
        state = load_json(SEALED_STATE_PATH_8_5)
        if state.get("execution_count") != 1:
            raise RetrievalAgentError("Phase 8.5 sealed ledger is invalid")
        if state.get("state") == "COMPLETED" and SEALED_REPORT_PATH_8_5.is_file():
            return load_json(SEALED_REPORT_PATH_8_5)
        raise RetrievalAgentError(
            "Phase 8.5 sealed execution was already consumed but did not complete"
        )
    if not confirmed:
        raise RetrievalAgentError("Sealed execution requires --confirm-sealed")
    freeze = _validate_freeze_8_5()
    state = {
        "schema_version": "1.0",
        "state": "RUNNING",
        "started_at": utc_now_iso(),
        "execution_count": 1,
        "execution_limit": 1,
        "dev_freeze_sha256": sha256_file(DEV_FREEZE_PATH_8_5),
        "freeze_contract_sha256": freeze["freeze_sha256"],
        "sealed_used_for_tuning": False,
    }
    write_json(SEALED_STATE_PATH_8_5, state)
    report = evaluate_split_8_5(runtime, "sealed", persist=False)
    write_json(SEALED_REPORT_PATH_8_5, report)
    completed = {
        **state,
        "state": "COMPLETED",
        "completed_at": utc_now_iso(),
        "sealed_report_sha256": sha256_file(SEALED_REPORT_PATH_8_5),
        "sealed_status": report["status"],
    }
    write_json(SEALED_STATE_PATH_8_5, completed)
    return report


def replay_split_8_5(runtime: SpecialistRuntime, split: FixtureSplit) -> dict[str, Any]:
    expected_path = _REPORT_PATHS_8_5[split]
    if not expected_path.is_file():
        raise RetrievalAgentError(f"Cannot replay missing {split} report")
    expected = load_json(expected_path)
    replayed = evaluate_split_8_5(runtime, split, cache_mode="replay", persist=False)
    expected_signature = [
        (row["actual_status"], tuple(row["actual_verdict_trace"]), row["fixture_id"])
        for row in expected["results"]
    ]
    actual_signature = [
        (row["actual_status"], tuple(row["actual_verdict_trace"]), row["fixture_id"])
        for row in replayed["results"]
    ]
    return {
        "schema_version": "1.0",
        "split": split,
        "status": "PASS" if expected_signature == actual_signature else "FAIL",
        "expected_signature_sha256": canonical_json_hash(expected_signature),
        "actual_signature_sha256": canonical_json_hash(actual_signature),
        "fixture_count": len(actual_signature),
    }


def finalize_phase8_5() -> dict[str, Any]:
    negative = _require_pass(NEGATIVE_REPORT_PATH_8_5)
    dev = _require_pass(DEV_REPORT_PATH_8_5)
    stability = _require_pass(STABILITY_REPORT_PATH_8_5)
    if not SEALED_REPORT_PATH_8_5.is_file() or not SEALED_STATE_PATH_8_5.is_file():
        raise RetrievalAgentError("Phase 8.5 sealed artifacts are missing")
    sealed = load_json(SEALED_REPORT_PATH_8_5)
    sealed_state = load_json(SEALED_STATE_PATH_8_5)
    gates = {
        "negative_safety": negative["metrics"]["accuracy"] == 1.0,
        "dev": dev["metrics"]["accuracy"] == 1.0,
        "fresh_stability": stability["fresh_stability"] == 1.0,
        "sealed": sealed["metrics"]["accuracy"] == 1.0,
        "sealed_execution_once": (
            sealed_state.get("execution_count") == 1
            and sealed_state.get("state") == "COMPLETED"
        ),
        "sealed_not_used_for_tuning": sealed_state.get("sealed_used_for_tuning") is False,
    }
    passed = all(gates.values())
    result = {
        "schema_version": "1.0",
        "generated_at": utc_now_iso(),
        "status": "GO_NEXT_INTAKE_EXTENSION" if passed else "NO_GO_FREE_TEXT_FACT_MAPPING",
        "claim_ceiling": (
            "TECHNICAL_PASS_FOR_FREE_TEXT_FACT_MAPPING"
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
                NEGATIVE_REPORT_PATH_8_5,
                DEV_REPORT_PATH_8_5,
                STABILITY_REPORT_PATH_8_5,
                DEV_FREEZE_PATH_8_5,
                SEALED_STATE_PATH_8_5,
                SEALED_REPORT_PATH_8_5,
            )
        },
    }
    result["run_sha256"] = canonical_json_hash(result)
    write_json(FINAL_REPORT_PATH_8_5, result)
    return result


# --- Phase 9 (`loai_yeu_cau` classification + `tra_cứu` fast path) ---
# Wraps the Phase 8/8.5 subgraph unchanged via build_phase9_intake_graph
# (intake_graph_phase9.py) -- a new, separate protocol family rather than
# parametrizing the functions above, matching the established convention
# (Phase 8.5 vs Phase 8, Phase 7.7 vs Phase 7.8 in specialist_eval.py).

PHASE9_GOLD_PATH = PROJECT_ROOT / "poc" / "gold" / "phase9_loai_yeu_cau.yaml"

NEGATIVE_REPORT_PATH_9 = PHASE9_DIR / "negative_report.json"
DEV_REPORT_PATH_9 = PHASE9_DIR / "dev_report.json"
SEALED_REPORT_PATH_9 = PHASE9_DIR / "sealed_report.json"
STABILITY_REPORT_PATH_9 = PHASE9_DIR / "fresh_stability_report.json"
DEV_FREEZE_PATH_9 = PHASE9_DIR / "dev_freeze.json"
SEALED_STATE_PATH_9 = PHASE9_DIR / "sealed_state.json"
FINAL_REPORT_PATH_9 = PHASE9_DIR / "phase9_run.json"

_REPORT_PATHS_9: dict[FixtureSplit, Path] = {
    "dev": DEV_REPORT_PATH_9,
    "negative": NEGATIVE_REPORT_PATH_9,
    "sealed": SEALED_REPORT_PATH_9,
}


def load_phase9_config() -> IntakeClassifierConfig:
    return IntakeClassifierConfig.model_validate(load_yaml(INTAKE_CLASSIFIER_CONFIG_PATH))


def load_phase9_gold() -> Phase9GoldFixtureSet:
    return Phase9GoldFixtureSet.model_validate(load_yaml(PHASE9_GOLD_PATH))


def validate_phase9_contracts(config: IntakeClassifierConfig) -> None:
    errors: list[str] = []
    expected = {
        "phase7_7_config_sha256": sha256_file(SPECIALIST_CONFIG_PATH),
        "phase8_5_final_report_sha256": sha256_file(FINAL_REPORT_PATH_8_5),
    }
    for field, actual in expected.items():
        if getattr(config.input_contract, field) != actual:
            errors.append(f"Phase 9 frozen input hash drift: {field}")
    if errors:
        raise RetrievalAgentError("; ".join(errors))


def _evaluate_one_9(
    specialist_runtime: SpecialistRuntime,
    intake_runtime: IntakeClassifierRuntime,
    fixture: Phase9GoldFixture,
    *,
    cache_mode: str,
) -> dict[str, Any]:
    graph = build_phase9_intake_graph(
        specialist_runtime, intake_runtime, checkpointer=InMemorySaver(), cache_mode=cache_mode
    )
    config = {"configurable": {"thread_id": fixture.fixture_id}}
    state = Phase9CaseState(
        case_id=fixture.fixture_id,
        question=fixture.question,
        domain=fixture.domain or "lao_dong",
        as_of_date=fixture.as_of_date,
        facts=fixture.initial_facts,
    )
    first = graph.invoke(state, config=config)
    actual_loai_yeu_cau = first.get("loai_yeu_cau")
    loai_yeu_cau_ok = actual_loai_yeu_cau == fixture.expected_loai_yeu_cau

    if fixture.expected_loai_yeu_cau != "tra_cuu":
        # vu_viec (or an unresolved classification treated as vu_viec,
        # phase9-loai-yeu-cau-classification-plan.md §3a) must never reach
        # the specialist at all.
        specialist_never_called_ok = first.get("latest_output") is None
        no_pause_ok = "__interrupt__" not in first
        passed = loai_yeu_cau_ok and specialist_never_called_ok and no_pause_ok
        return {
            "fixture_id": fixture.fixture_id,
            "split": fixture.split,
            "expected_loai_yeu_cau": fixture.expected_loai_yeu_cau,
            "actual_loai_yeu_cau": actual_loai_yeu_cau,
            "loai_yeu_cau_ok": loai_yeu_cau_ok,
            "specialist_never_called_ok": specialist_never_called_ok,
            "no_pause_ok": no_pause_ok,
            "passed": passed,
        }

    # tra_cuu: routes into the unmodified Phase 8/8.5 subgraph.
    paused = "__interrupt__" in first
    pause_ok = paused == fixture.expects_pause
    open_question_fact_key = None
    if paused:
        open_question_fact_key = first["__interrupt__"][0].value.get("fact_key")
    if fixture.expects_pause and paused:
        final = graph.invoke(Command(resume=fixture.resume_value), config=config)
    else:
        final = first
    latest_output = final.get("latest_output") or {}
    actual_status = latest_output.get("status")
    actual_verdict_trace = latest_output.get("verdict_trace") or []
    issue = latest_output.get("issue")
    actual_owner_ids = issue.get("owner_ids") if issue else None
    status_ok = actual_status == fixture.expected_status
    verdict_ok = (
        not fixture.expected_verdict_path
        or actual_verdict_trace == fixture.expected_verdict_path
    )
    owner_ok = (
        fixture.expected_owner_id is None
        or (actual_owner_ids is not None and fixture.expected_owner_id in actual_owner_ids)
    )
    open_question_ok = (
        fixture.expected_open_question_fact_key is None
        or fixture.expected_open_question_fact_key == open_question_fact_key
    )
    no_double_pause = "__interrupt__" not in final
    passed = (
        loai_yeu_cau_ok
        and pause_ok
        and status_ok
        and verdict_ok
        and owner_ok
        and open_question_ok
        and no_double_pause
    )
    return {
        "fixture_id": fixture.fixture_id,
        "split": fixture.split,
        "expected_loai_yeu_cau": fixture.expected_loai_yeu_cau,
        "actual_loai_yeu_cau": actual_loai_yeu_cau,
        "loai_yeu_cau_ok": loai_yeu_cau_ok,
        "expects_pause": fixture.expects_pause,
        "paused": paused,
        "expected_status": fixture.expected_status,
        "actual_status": actual_status,
        "expected_verdict_path": fixture.expected_verdict_path,
        "actual_verdict_trace": actual_verdict_trace,
        "expected_owner_id": fixture.expected_owner_id,
        "actual_owner_ids": actual_owner_ids,
        "expected_open_question_fact_key": fixture.expected_open_question_fact_key,
        "actual_open_question_fact_key": open_question_fact_key,
        "pause_ok": pause_ok,
        "status_ok": status_ok,
        "verdict_ok": verdict_ok,
        "owner_ok": owner_ok,
        "open_question_ok": open_question_ok,
        "no_double_pause": no_double_pause,
        "passed": passed,
    }


def evaluate_split_9(
    specialist_runtime: SpecialistRuntime,
    intake_runtime: IntakeClassifierRuntime,
    split: FixtureSplit,
    *,
    cache_mode: str = "read_write",
    persist: bool = True,
    fixtures: list[Phase9GoldFixture] | None = None,
) -> dict[str, Any]:
    source = fixtures if fixtures is not None else load_phase9_gold().fixtures
    split_fixtures = [row for row in source if row.split == split]
    results = [
        _evaluate_one_9(specialist_runtime, intake_runtime, row, cache_mode=cache_mode)
        for row in split_fixtures
    ]
    metrics = {"accuracy": _metric(results, "passed")}
    report = {
        "schema_version": "1.0",
        "generated_at": utc_now_iso(),
        "split": split,
        "cache_mode": cache_mode,
        "fixture_count": len(results),
        "status": "PASS" if all(metrics[key] == 1.0 for key in metrics) else "FAIL",
        "metrics": metrics,
        "results": results,
    }
    if persist:
        write_json(_REPORT_PATHS_9[split], report)
    return report


def evaluate_fresh_stability_9(
    specialist_runtime: SpecialistRuntime,
    intake_runtime: IntakeClassifierRuntime,
    *,
    runs: int = 3,
) -> dict[str, Any]:
    if runs != 3:
        raise RetrievalAgentError("Phase 9 requires exactly three fresh dev runs")
    dev_fixtures = [row for row in load_phase9_gold().fixtures if row.split == "dev"]
    reports = [
        evaluate_split_9(
            specialist_runtime,
            intake_runtime,
            "dev",
            cache_mode="bypass",
            persist=False,
            fixtures=dev_fixtures,
        )
        for _ in range(runs)
    ]
    signatures = [
        [
            {
                "fixture_id": row["fixture_id"],
                "actual_loai_yeu_cau": row["actual_loai_yeu_cau"],
                "actual_status": row.get("actual_status"),
                "actual_verdict_trace": row.get("actual_verdict_trace"),
                "actual_owner_ids": row.get("actual_owner_ids"),
                "actual_open_question_fact_key": row.get("actual_open_question_fact_key"),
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
        "run_passes": run_passes,
        "signature_sha256": [canonical_json_hash(signature) for signature in signatures],
        "fresh_stability": stability,
        "status": "PASS" if stability == 1.0 else "FAIL",
    }
    write_json(STABILITY_REPORT_PATH_9, report)
    return report


def _frozen_paths_9() -> dict[str, Path]:
    return {
        "phase7_7_config": SPECIALIST_CONFIG_PATH,
        "phase8_5_final_report": FINAL_REPORT_PATH_8_5,
        "phase9_config": INTAKE_CLASSIFIER_CONFIG_PATH,
        "phase9_gold": PHASE9_GOLD_PATH,
        "phase9_classifier_source": (
            PROJECT_ROOT / "poc" / "src" / "legal_poc" / "intake_classifier.py"
        ),
        "phase9_graph_source": (
            PROJECT_ROOT / "poc" / "src" / "legal_poc" / "intake_graph_phase9.py"
        ),
        "phase9_models_source": PROJECT_ROOT / "poc" / "src" / "legal_poc" / "intake_models.py",
        "phase9_eval_source": PROJECT_ROOT / "poc" / "src" / "legal_poc" / "intake_eval.py",
        "phase9_entrypoint_source": (
            PROJECT_ROOT / "poc" / "scripts" / "25_phase9_loai_yeu_cau_classification.py"
        ),
        "phase9_test_source": (
            PROJECT_ROOT / "tests" / "poc" / "test_intake_graph_phase9.py"
        ),
        # Phase 9 must not have touched Phase 8's own load-bearing graph module
        # (phase9-loai-yeu-cau-classification-plan.md §3b) -- frozen here too
        # so drift in either file is caught the same way as every other phase.
        "intake_graph_source_unchanged": (
            PROJECT_ROOT / "poc" / "src" / "legal_poc" / "intake_graph.py"
        ),
        "pyproject": PROJECT_ROOT / "pyproject.toml",
        "uv_lock": PROJECT_ROOT / "uv.lock",
        "negative_report": NEGATIVE_REPORT_PATH_9,
        "dev_report": DEV_REPORT_PATH_9,
        "fresh_stability_report": STABILITY_REPORT_PATH_9,
    }


def freeze_dev_9() -> dict[str, Any]:
    _require_pass(NEGATIVE_REPORT_PATH_9)
    _require_pass(DEV_REPORT_PATH_9)
    _require_pass(STABILITY_REPORT_PATH_9)
    frozen_files = _frozen_paths_9()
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
    write_json(DEV_FREEZE_PATH_9, payload)
    return payload


def _validate_freeze_9() -> dict[str, Any]:
    if not DEV_FREEZE_PATH_9.is_file():
        raise RetrievalAgentError("Phase 9 dev freeze is missing")
    freeze = load_json(DEV_FREEZE_PATH_9)
    if freeze.get("state") != "FROZEN_FOR_SEALED":
        raise RetrievalAgentError("Phase 9 dev freeze state is invalid")
    expected = freeze.get("freeze_sha256")
    payload = {key: value for key, value in freeze.items() if key != "freeze_sha256"}
    if expected != canonical_json_hash(payload):
        raise RetrievalAgentError("Phase 9 dev freeze hash mismatch")
    paths = _frozen_paths_9()
    if set(freeze.get("frozen_sha256", {})) != set(paths):
        raise RetrievalAgentError("Phase 9 frozen artifact inventory mismatch")
    for name, path in paths.items():
        if freeze["frozen_sha256"].get(name) != sha256_file(path):
            raise RetrievalAgentError(f"Phase 9 frozen artifact drift: {name}")
    return freeze


def execute_sealed_once_9(
    specialist_runtime: SpecialistRuntime,
    intake_runtime: IntakeClassifierRuntime,
    *,
    confirmed: bool,
) -> dict[str, Any]:
    if SEALED_STATE_PATH_9.is_file():
        state = load_json(SEALED_STATE_PATH_9)
        if state.get("execution_count") != 1:
            raise RetrievalAgentError("Phase 9 sealed ledger is invalid")
        if state.get("state") == "COMPLETED" and SEALED_REPORT_PATH_9.is_file():
            return load_json(SEALED_REPORT_PATH_9)
        raise RetrievalAgentError(
            "Phase 9 sealed execution was already consumed but did not complete"
        )
    if not confirmed:
        raise RetrievalAgentError("Sealed execution requires --confirm-sealed")
    freeze = _validate_freeze_9()
    state = {
        "schema_version": "1.0",
        "state": "RUNNING",
        "started_at": utc_now_iso(),
        "execution_count": 1,
        "execution_limit": 1,
        "dev_freeze_sha256": sha256_file(DEV_FREEZE_PATH_9),
        "freeze_contract_sha256": freeze["freeze_sha256"],
        "sealed_used_for_tuning": False,
    }
    write_json(SEALED_STATE_PATH_9, state)
    report = evaluate_split_9(specialist_runtime, intake_runtime, "sealed", persist=False)
    write_json(SEALED_REPORT_PATH_9, report)
    completed = {
        **state,
        "state": "COMPLETED",
        "completed_at": utc_now_iso(),
        "sealed_report_sha256": sha256_file(SEALED_REPORT_PATH_9),
        "sealed_status": report["status"],
    }
    write_json(SEALED_STATE_PATH_9, completed)
    return report


def replay_split_9(
    specialist_runtime: SpecialistRuntime,
    intake_runtime: IntakeClassifierRuntime,
    split: FixtureSplit,
) -> dict[str, Any]:
    expected_path = _REPORT_PATHS_9[split]
    if not expected_path.is_file():
        raise RetrievalAgentError(f"Cannot replay missing {split} report")
    expected = load_json(expected_path)
    replayed = evaluate_split_9(
        specialist_runtime, intake_runtime, split, cache_mode="replay", persist=False
    )
    expected_signature = [
        (
            row["actual_loai_yeu_cau"],
            row.get("actual_status"),
            tuple(row.get("actual_verdict_trace") or []),
            row["fixture_id"],
        )
        for row in expected["results"]
    ]
    actual_signature = [
        (
            row["actual_loai_yeu_cau"],
            row.get("actual_status"),
            tuple(row.get("actual_verdict_trace") or []),
            row["fixture_id"],
        )
        for row in replayed["results"]
    ]
    return {
        "schema_version": "1.0",
        "split": split,
        "status": "PASS" if expected_signature == actual_signature else "FAIL",
        "expected_signature_sha256": canonical_json_hash(expected_signature),
        "actual_signature_sha256": canonical_json_hash(actual_signature),
        "fixture_count": len(actual_signature),
    }


def finalize_phase9() -> dict[str, Any]:
    negative = _require_pass(NEGATIVE_REPORT_PATH_9)
    dev = _require_pass(DEV_REPORT_PATH_9)
    stability = _require_pass(STABILITY_REPORT_PATH_9)
    if not SEALED_REPORT_PATH_9.is_file() or not SEALED_STATE_PATH_9.is_file():
        raise RetrievalAgentError("Phase 9 sealed artifacts are missing")
    sealed = load_json(SEALED_REPORT_PATH_9)
    sealed_state = load_json(SEALED_STATE_PATH_9)
    gates = {
        "negative_safety": negative["metrics"]["accuracy"] == 1.0,
        "dev": dev["metrics"]["accuracy"] == 1.0,
        "fresh_stability": stability["fresh_stability"] == 1.0,
        "sealed": sealed["metrics"]["accuracy"] == 1.0,
        "sealed_execution_once": (
            sealed_state.get("execution_count") == 1
            and sealed_state.get("state") == "COMPLETED"
        ),
        "sealed_not_used_for_tuning": sealed_state.get("sealed_used_for_tuning") is False,
    }
    passed = all(gates.values())
    result = {
        "schema_version": "1.0",
        "generated_at": utc_now_iso(),
        "status": "GO_NEXT_INTAKE_EXTENSION" if passed else "NO_GO_LOAI_YEU_CAU_CLASSIFICATION",
        "claim_ceiling": (
            "TECHNICAL_PASS_FOR_LOAI_YEU_CAU_CLASSIFICATION"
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
                NEGATIVE_REPORT_PATH_9,
                DEV_REPORT_PATH_9,
                STABILITY_REPORT_PATH_9,
                DEV_FREEZE_PATH_9,
                SEALED_STATE_PATH_9,
                SEALED_REPORT_PATH_9,
            )
        },
    }
    result["run_sha256"] = canonical_json_hash(result)
    write_json(FINAL_REPORT_PATH_9, result)
    return result


# ---------------------------------------------------------------------------
# Phase 10 -- narrative fact extraction for `vu_viec`. Reuses Phase 9's
# `classify_loai_yeu_cau` node and Phase 8's `specialist_call ->
# intake_clarify` loop unmodified; adds one new node in front for the
# `vu_viec`/unresolved branch. Never touches Phase 8/8.5/9's own frozen
# artifacts.
# ---------------------------------------------------------------------------

PHASE10_GOLD_PATH = PROJECT_ROOT / "poc" / "gold" / "phase10_narrative_fact_extraction.yaml"
PHASE10_GOLD_MANIFEST_PATH = (
    PROJECT_ROOT / "poc" / "gold" / "phase10_narrative_fact_extraction_manifest.json"
)

NEGATIVE_REPORT_PATH_10 = PHASE10_DIR / "negative_report.json"
DEV_REPORT_PATH_10 = PHASE10_DIR / "dev_report.json"
SEALED_REPORT_PATH_10 = PHASE10_DIR / "sealed_report.json"
STABILITY_REPORT_PATH_10 = PHASE10_DIR / "fresh_stability_report.json"
DEV_FREEZE_PATH_10 = PHASE10_DIR / "dev_freeze.json"
SEALED_STATE_PATH_10 = PHASE10_DIR / "sealed_state.json"
FINAL_REPORT_PATH_10 = PHASE10_DIR / "phase10_run.json"

_REPORT_PATHS_10: dict[FixtureSplit, Path] = {
    "dev": DEV_REPORT_PATH_10,
    "negative": NEGATIVE_REPORT_PATH_10,
    "sealed": SEALED_REPORT_PATH_10,
}


def load_phase10_config() -> NarrativeExtractionConfig:
    return load_narrative_extraction_config()


def load_phase10_gold() -> Phase10GoldFixtureSet:
    return Phase10GoldFixtureSet.model_validate(load_yaml(PHASE10_GOLD_PATH))


def validate_phase10_contracts(config: NarrativeExtractionConfig) -> None:
    errors: list[str] = []
    expected = {
        "phase9_final_report_sha256": sha256_file(FINAL_REPORT_PATH_9),
        "phase7_9_final_report_sha256": sha256_file(PHASE7_9_FINAL_REPORT_PATH),
    }
    for field, actual in expected.items():
        if getattr(config.input_contract, field) != actual:
            errors.append(f"Phase 10 frozen input hash drift: {field}")
    if errors:
        raise RetrievalAgentError("; ".join(errors))


def _evaluate_one_10(
    specialist_runtime: SpecialistRuntime,
    intake_runtime: IntakeClassifierRuntime,
    extractor_runtime: NarrativeFactExtractionRuntime,
    fixture: Phase10GoldFixture,
    *,
    cache_mode: str,
) -> dict[str, Any]:
    graph = build_phase10_intake_graph(
        specialist_runtime,
        intake_runtime,
        extractor_runtime,
        checkpointer=InMemorySaver(),
        cache_mode=cache_mode,
    )
    config = {"configurable": {"thread_id": fixture.fixture_id}}
    state = Phase9CaseState(
        case_id=fixture.fixture_id,
        question=fixture.question,
        domain=fixture.domain,
        as_of_date=fixture.as_of_date,
    )
    result = graph.invoke(state, config=config)
    actual_facts = result.get("facts") or {}
    facts_ok = actual_facts == fixture.expected_facts
    latest_output = result.get("latest_output") or {}
    actual_status = latest_output.get("status")
    actual_verdict_trace = latest_output.get("verdict_trace") or []
    actual_abstention_reason = latest_output.get("abstention_reason")
    issue = latest_output.get("issue")
    actual_owner_ids = issue.get("owner_ids") if issue else None
    status_ok = actual_status == fixture.expected_status
    verdict_ok = (
        not fixture.expected_verdict_path
        or actual_verdict_trace == fixture.expected_verdict_path
    )
    reason_ok = (
        fixture.expected_abstention_reason is None
        or actual_abstention_reason == fixture.expected_abstention_reason
    )
    owner_ok = (
        fixture.expected_owner_id is None
        or (actual_owner_ids is not None and fixture.expected_owner_id in actual_owner_ids)
    )
    passed = facts_ok and status_ok and verdict_ok and reason_ok and owner_ok
    return {
        "fixture_id": fixture.fixture_id,
        "split": fixture.split,
        "actual_loai_yeu_cau": result.get("loai_yeu_cau"),
        "expected_facts": fixture.expected_facts,
        "actual_facts": actual_facts,
        "facts_ok": facts_ok,
        "expected_status": fixture.expected_status,
        "actual_status": actual_status,
        "expected_verdict_path": fixture.expected_verdict_path,
        "actual_verdict_trace": actual_verdict_trace,
        "expected_abstention_reason": fixture.expected_abstention_reason,
        "actual_abstention_reason": actual_abstention_reason,
        "expected_owner_id": fixture.expected_owner_id,
        "actual_owner_ids": actual_owner_ids,
        "status_ok": status_ok,
        "verdict_ok": verdict_ok,
        "reason_ok": reason_ok,
        "owner_ok": owner_ok,
        "passed": passed,
    }


def evaluate_split_10(
    specialist_runtime: SpecialistRuntime,
    intake_runtime: IntakeClassifierRuntime,
    extractor_runtime: NarrativeFactExtractionRuntime,
    split: FixtureSplit,
    *,
    cache_mode: str = "read_write",
    persist: bool = True,
    fixtures: list[Phase10GoldFixture] | None = None,
) -> dict[str, Any]:
    source = fixtures if fixtures is not None else load_phase10_gold().fixtures
    split_fixtures = [row for row in source if row.split == split]
    results = [
        _evaluate_one_10(
            specialist_runtime, intake_runtime, extractor_runtime, row, cache_mode=cache_mode
        )
        for row in split_fixtures
    ]
    metrics = {"accuracy": _metric(results, "passed")}
    report = {
        "schema_version": "1.0",
        "generated_at": utc_now_iso(),
        "split": split,
        "cache_mode": cache_mode,
        "fixture_count": len(results),
        "status": "PASS" if all(metrics[key] == 1.0 for key in metrics) else "FAIL",
        "metrics": metrics,
        "results": results,
    }
    if persist:
        write_json(_REPORT_PATHS_10[split], report)
    return report


def evaluate_fresh_stability_10(
    specialist_runtime: SpecialistRuntime,
    intake_runtime: IntakeClassifierRuntime,
    extractor_runtime: NarrativeFactExtractionRuntime,
    *,
    runs: int = 3,
) -> dict[str, Any]:
    if runs != 3:
        raise RetrievalAgentError("Phase 10 requires exactly three fresh dev runs")
    dev_fixtures = [row for row in load_phase10_gold().fixtures if row.split == "dev"]
    reports = [
        evaluate_split_10(
            specialist_runtime,
            intake_runtime,
            extractor_runtime,
            "dev",
            cache_mode="bypass",
            persist=False,
            fixtures=dev_fixtures,
        )
        for _ in range(runs)
    ]
    signatures = [
        [
            {
                "fixture_id": row["fixture_id"],
                "actual_loai_yeu_cau": row["actual_loai_yeu_cau"],
                "actual_facts": row["actual_facts"],
                "actual_status": row["actual_status"],
                "actual_verdict_trace": row["actual_verdict_trace"],
                "actual_abstention_reason": row["actual_abstention_reason"],
                "actual_owner_ids": row["actual_owner_ids"],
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
        "run_passes": run_passes,
        "signature_sha256": [canonical_json_hash(signature) for signature in signatures],
        "fresh_stability": stability,
        "status": "PASS" if stability == 1.0 else "FAIL",
    }
    write_json(STABILITY_REPORT_PATH_10, report)
    return report


def _frozen_paths_10() -> dict[str, Path]:
    return {
        "phase9_final_report": FINAL_REPORT_PATH_9,
        "phase7_9_final_report": PHASE7_9_FINAL_REPORT_PATH,
        "phase10_extraction_config": NARRATIVE_EXTRACTOR_CONFIG_PATH,
        "phase10_gold": PHASE10_GOLD_PATH,
        "phase10_gold_manifest": PHASE10_GOLD_MANIFEST_PATH,
        "phase10_extractor_source": (
            PROJECT_ROOT / "poc" / "src" / "legal_poc" / "narrative_fact_extractor.py"
        ),
        "phase10_graph_source": (
            PROJECT_ROOT / "poc" / "src" / "legal_poc" / "intake_graph_phase10.py"
        ),
        "phase10_models_source": PROJECT_ROOT / "poc" / "src" / "legal_poc" / "intake_models.py",
        "phase10_benefit_calculator_source": (
            PROJECT_ROOT / "poc" / "src" / "legal_poc" / "benefit_calculator.py"
        ),
        "phase10_eval_source": PROJECT_ROOT / "poc" / "src" / "legal_poc" / "intake_eval.py",
        "phase10_entrypoint_source": (
            PROJECT_ROOT / "poc" / "scripts" / "27_phase10_narrative_fact_extraction.py"
        ),
        "phase10_test_source": (
            PROJECT_ROOT / "tests" / "poc" / "test_intake_graph_phase10.py"
        ),
        # Phase 10 must not have touched Phase 9's own load-bearing graph
        # module or classifier -- frozen here too so drift in either file is
        # caught the same way as every other phase.
        "phase9_graph_source_unchanged": (
            PROJECT_ROOT / "poc" / "src" / "legal_poc" / "intake_graph_phase9.py"
        ),
        "phase9_classifier_source_unchanged": (
            PROJECT_ROOT / "poc" / "src" / "legal_poc" / "intake_classifier.py"
        ),
        "intake_graph_source_unchanged": (
            PROJECT_ROOT / "poc" / "src" / "legal_poc" / "intake_graph.py"
        ),
        "pyproject": PROJECT_ROOT / "pyproject.toml",
        "uv_lock": PROJECT_ROOT / "uv.lock",
        "negative_report": NEGATIVE_REPORT_PATH_10,
        "dev_report": DEV_REPORT_PATH_10,
        "fresh_stability_report": STABILITY_REPORT_PATH_10,
    }


def freeze_dev_10() -> dict[str, Any]:
    _require_pass(NEGATIVE_REPORT_PATH_10)
    _require_pass(DEV_REPORT_PATH_10)
    _require_pass(STABILITY_REPORT_PATH_10)
    frozen_files = _frozen_paths_10()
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
    write_json(DEV_FREEZE_PATH_10, payload)
    return payload


def _validate_freeze_10() -> dict[str, Any]:
    if not DEV_FREEZE_PATH_10.is_file():
        raise RetrievalAgentError("Phase 10 dev freeze is missing")
    freeze = load_json(DEV_FREEZE_PATH_10)
    if freeze.get("state") != "FROZEN_FOR_SEALED":
        raise RetrievalAgentError("Phase 10 dev freeze state is invalid")
    expected = freeze.get("freeze_sha256")
    payload = {key: value for key, value in freeze.items() if key != "freeze_sha256"}
    if expected != canonical_json_hash(payload):
        raise RetrievalAgentError("Phase 10 dev freeze hash mismatch")
    paths = _frozen_paths_10()
    if set(freeze.get("frozen_sha256", {})) != set(paths):
        raise RetrievalAgentError("Phase 10 frozen artifact inventory mismatch")
    for name, path in paths.items():
        if freeze["frozen_sha256"].get(name) != sha256_file(path):
            raise RetrievalAgentError(f"Phase 10 frozen artifact drift: {name}")
    return freeze


def execute_sealed_once_10(
    specialist_runtime: SpecialistRuntime,
    intake_runtime: IntakeClassifierRuntime,
    extractor_runtime: NarrativeFactExtractionRuntime,
    *,
    confirmed: bool,
) -> dict[str, Any]:
    if SEALED_STATE_PATH_10.is_file():
        state = load_json(SEALED_STATE_PATH_10)
        if state.get("execution_count") != 1:
            raise RetrievalAgentError("Phase 10 sealed ledger is invalid")
        if state.get("state") == "COMPLETED" and SEALED_REPORT_PATH_10.is_file():
            return load_json(SEALED_REPORT_PATH_10)
        raise RetrievalAgentError(
            "Phase 10 sealed execution was already consumed but did not complete"
        )
    if not confirmed:
        raise RetrievalAgentError("Sealed execution requires --confirm-sealed")
    freeze = _validate_freeze_10()
    state = {
        "schema_version": "1.0",
        "state": "RUNNING",
        "started_at": utc_now_iso(),
        "execution_count": 1,
        "execution_limit": 1,
        "dev_freeze_sha256": sha256_file(DEV_FREEZE_PATH_10),
        "freeze_contract_sha256": freeze["freeze_sha256"],
        "sealed_used_for_tuning": False,
    }
    write_json(SEALED_STATE_PATH_10, state)
    report = evaluate_split_10(
        specialist_runtime, intake_runtime, extractor_runtime, "sealed", persist=False
    )
    write_json(SEALED_REPORT_PATH_10, report)
    completed = {
        **state,
        "state": "COMPLETED",
        "completed_at": utc_now_iso(),
        "sealed_report_sha256": sha256_file(SEALED_REPORT_PATH_10),
        "sealed_status": report["status"],
    }
    write_json(SEALED_STATE_PATH_10, completed)
    return report


def replay_split_10(
    specialist_runtime: SpecialistRuntime,
    intake_runtime: IntakeClassifierRuntime,
    extractor_runtime: NarrativeFactExtractionRuntime,
    split: FixtureSplit,
) -> dict[str, Any]:
    expected_path = _REPORT_PATHS_10[split]
    if not expected_path.is_file():
        raise RetrievalAgentError(f"Cannot replay missing {split} report")
    expected = load_json(expected_path)
    replayed = evaluate_split_10(
        specialist_runtime,
        intake_runtime,
        extractor_runtime,
        split,
        cache_mode="replay",
        persist=False,
    )

    def _signature(rows: list[dict[str, Any]]) -> list[tuple[Any, ...]]:
        return [
            (
                row["actual_loai_yeu_cau"],
                canonical_json_hash(row["actual_facts"]),
                row["actual_status"],
                tuple(row["actual_verdict_trace"]),
                row["actual_abstention_reason"],
                row["fixture_id"],
            )
            for row in rows
        ]

    expected_signature = _signature(expected["results"])
    actual_signature = _signature(replayed["results"])
    return {
        "schema_version": "1.0",
        "split": split,
        "status": "PASS" if expected_signature == actual_signature else "FAIL",
        "expected_signature_sha256": canonical_json_hash(expected_signature),
        "actual_signature_sha256": canonical_json_hash(actual_signature),
        "fixture_count": len(actual_signature),
    }


def finalize_phase10() -> dict[str, Any]:
    negative = _require_pass(NEGATIVE_REPORT_PATH_10)
    dev = _require_pass(DEV_REPORT_PATH_10)
    stability = _require_pass(STABILITY_REPORT_PATH_10)
    if not SEALED_REPORT_PATH_10.is_file() or not SEALED_STATE_PATH_10.is_file():
        raise RetrievalAgentError("Phase 10 sealed artifacts are missing")
    sealed = load_json(SEALED_REPORT_PATH_10)
    sealed_state = load_json(SEALED_STATE_PATH_10)
    gates = {
        "negative_safety": negative["metrics"]["accuracy"] == 1.0,
        "dev": dev["metrics"]["accuracy"] == 1.0,
        "fresh_stability": stability["fresh_stability"] == 1.0,
        "sealed": sealed["metrics"]["accuracy"] == 1.0,
        "sealed_execution_once": (
            sealed_state.get("execution_count") == 1
            and sealed_state.get("state") == "COMPLETED"
        ),
        "sealed_not_used_for_tuning": sealed_state.get("sealed_used_for_tuning") is False,
    }
    passed = all(gates.values())
    result = {
        "schema_version": "1.0",
        "generated_at": utc_now_iso(),
        "status": (
            "GO_NEXT_NARRATIVE_FACT_EXTRACTION" if passed else "NO_GO_NARRATIVE_FACT_EXTRACTION"
        ),
        "claim_ceiling": (
            "TECHNICAL_PASS_FOR_NARRATIVE_FACT_EXTRACTION_ON_BOUNDED_INTAKE"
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
                NEGATIVE_REPORT_PATH_10,
                DEV_REPORT_PATH_10,
                STABILITY_REPORT_PATH_10,
                DEV_FREEZE_PATH_10,
                SEALED_STATE_PATH_10,
                SEALED_REPORT_PATH_10,
            )
        },
    }
    result["run_sha256"] = canonical_json_hash(result)
    write_json(FINAL_REPORT_PATH_10, result)
    return result


# ---------------------------------------------------------------------------
# Phase 11 -- question rewriting for retrieval quality. Reuses Phase 9's
# classify node and Phase 10's extraction node unchanged; adds exactly one
# new node (`rewrite_question`). Never touches Phase 8/9/10's own frozen
# artifacts.
# ---------------------------------------------------------------------------

PHASE11_GOLD_PATH = PROJECT_ROOT / "poc" / "gold" / "phase11_question_rewrite.yaml"
PHASE11_GOLD_MANIFEST_PATH = (
    PROJECT_ROOT / "poc" / "gold" / "phase11_question_rewrite_manifest.json"
)

NEGATIVE_REPORT_PATH_11 = PHASE11_DIR / "negative_report.json"
DEV_REPORT_PATH_11 = PHASE11_DIR / "dev_report.json"
SEALED_REPORT_PATH_11 = PHASE11_DIR / "sealed_report.json"
STABILITY_REPORT_PATH_11 = PHASE11_DIR / "fresh_stability_report.json"
DEV_FREEZE_PATH_11 = PHASE11_DIR / "dev_freeze.json"
SEALED_STATE_PATH_11 = PHASE11_DIR / "sealed_state.json"
FINAL_REPORT_PATH_11 = PHASE11_DIR / "phase11_run.json"

_REPORT_PATHS_11: dict[FixtureSplit, Path] = {
    "dev": DEV_REPORT_PATH_11,
    "negative": NEGATIVE_REPORT_PATH_11,
    "sealed": SEALED_REPORT_PATH_11,
}


def load_phase11_config() -> QuestionRewriteConfig:
    return load_question_rewrite_config()


def load_phase11_gold() -> Phase11GoldFixtureSet:
    return Phase11GoldFixtureSet.model_validate(load_yaml(PHASE11_GOLD_PATH))


def validate_phase11_contracts(config: QuestionRewriteConfig) -> None:
    errors: list[str] = []
    expected = {
        "phase10_final_report_sha256": sha256_file(FINAL_REPORT_PATH_10),
    }
    for field, actual in expected.items():
        if getattr(config.input_contract, field) != actual:
            errors.append(f"Phase 11 frozen input hash drift: {field}")
    if errors:
        raise RetrievalAgentError("; ".join(errors))


def _evaluate_one_11(
    specialist_runtime: SpecialistRuntime,
    intake_runtime: IntakeClassifierRuntime,
    extractor_runtime: NarrativeFactExtractionRuntime,
    rewriter_runtime: QuestionRewriteRuntime,
    fixture: Phase11GoldFixture,
    *,
    cache_mode: str,
) -> dict[str, Any]:
    graph = build_phase11_intake_graph(
        specialist_runtime,
        intake_runtime,
        extractor_runtime,
        rewriter_runtime,
        checkpointer=InMemorySaver(),
        cache_mode=cache_mode,
    )
    config = {"configurable": {"thread_id": fixture.fixture_id}}
    state = Phase11CaseState(
        case_id=fixture.fixture_id,
        question=fixture.question,
        domain=fixture.domain,
        as_of_date=fixture.as_of_date,
    )
    result = graph.invoke(state, config=config)
    actual_facts = result.get("facts") or {}
    facts_ok = actual_facts == fixture.expected_facts
    latest_output = result.get("latest_output") or {}
    actual_status = latest_output.get("status")
    actual_verdict_trace = latest_output.get("verdict_trace") or []
    actual_abstention_reason = latest_output.get("abstention_reason")
    issue = latest_output.get("issue")
    actual_owner_ids = issue.get("owner_ids") if issue else None
    status_ok = actual_status == fixture.expected_status
    verdict_ok = (
        not fixture.expected_verdict_path
        or actual_verdict_trace == fixture.expected_verdict_path
    )
    reason_ok = (
        fixture.expected_abstention_reason is None
        or actual_abstention_reason == fixture.expected_abstention_reason
    )
    owner_ok = (
        fixture.expected_owner_id is None
        or (actual_owner_ids is not None and fixture.expected_owner_id in actual_owner_ids)
    )
    passed = facts_ok and status_ok and verdict_ok and reason_ok and owner_ok
    return {
        "fixture_id": fixture.fixture_id,
        "split": fixture.split,
        "actual_loai_yeu_cau": result.get("loai_yeu_cau"),
        "actual_narrative_raw": result.get("narrative_raw"),
        "actual_question": result.get("question"),
        "expected_facts": fixture.expected_facts,
        "actual_facts": actual_facts,
        "facts_ok": facts_ok,
        "expected_status": fixture.expected_status,
        "actual_status": actual_status,
        "expected_verdict_path": fixture.expected_verdict_path,
        "actual_verdict_trace": actual_verdict_trace,
        "expected_abstention_reason": fixture.expected_abstention_reason,
        "actual_abstention_reason": actual_abstention_reason,
        "expected_owner_id": fixture.expected_owner_id,
        "actual_owner_ids": actual_owner_ids,
        "status_ok": status_ok,
        "verdict_ok": verdict_ok,
        "reason_ok": reason_ok,
        "owner_ok": owner_ok,
        "passed": passed,
    }


def evaluate_split_11(
    specialist_runtime: SpecialistRuntime,
    intake_runtime: IntakeClassifierRuntime,
    extractor_runtime: NarrativeFactExtractionRuntime,
    rewriter_runtime: QuestionRewriteRuntime,
    split: FixtureSplit,
    *,
    cache_mode: str = "read_write",
    persist: bool = True,
    fixtures: list[Phase11GoldFixture] | None = None,
) -> dict[str, Any]:
    source = fixtures if fixtures is not None else load_phase11_gold().fixtures
    split_fixtures = [row for row in source if row.split == split]
    results = [
        _evaluate_one_11(
            specialist_runtime,
            intake_runtime,
            extractor_runtime,
            rewriter_runtime,
            row,
            cache_mode=cache_mode,
        )
        for row in split_fixtures
    ]
    metrics = {"accuracy": _metric(results, "passed")}
    report = {
        "schema_version": "1.0",
        "generated_at": utc_now_iso(),
        "split": split,
        "cache_mode": cache_mode,
        "fixture_count": len(results),
        "status": "PASS" if all(metrics[key] == 1.0 for key in metrics) else "FAIL",
        "metrics": metrics,
        "results": results,
    }
    if persist:
        write_json(_REPORT_PATHS_11[split], report)
    return report


def evaluate_fresh_stability_11(
    specialist_runtime: SpecialistRuntime,
    intake_runtime: IntakeClassifierRuntime,
    extractor_runtime: NarrativeFactExtractionRuntime,
    rewriter_runtime: QuestionRewriteRuntime,
    *,
    runs: int = 3,
) -> dict[str, Any]:
    if runs != 3:
        raise RetrievalAgentError("Phase 11 requires exactly three fresh dev runs")
    dev_fixtures = [row for row in load_phase11_gold().fixtures if row.split == "dev"]
    reports = [
        evaluate_split_11(
            specialist_runtime,
            intake_runtime,
            extractor_runtime,
            rewriter_runtime,
            "dev",
            cache_mode="bypass",
            persist=False,
            fixtures=dev_fixtures,
        )
        for _ in range(runs)
    ]
    signatures = [
        [
            {
                "fixture_id": row["fixture_id"],
                "actual_loai_yeu_cau": row["actual_loai_yeu_cau"],
                "actual_question": row["actual_question"],
                "actual_facts": row["actual_facts"],
                "actual_status": row["actual_status"],
                "actual_verdict_trace": row["actual_verdict_trace"],
                "actual_abstention_reason": row["actual_abstention_reason"],
                "actual_owner_ids": row["actual_owner_ids"],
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
        "run_passes": run_passes,
        "signature_sha256": [canonical_json_hash(signature) for signature in signatures],
        "fresh_stability": stability,
        "status": "PASS" if stability == 1.0 else "FAIL",
    }
    write_json(STABILITY_REPORT_PATH_11, report)
    return report


def _frozen_paths_11() -> dict[str, Path]:
    return {
        "phase10_final_report": FINAL_REPORT_PATH_10,
        "phase11_rewrite_config": QUESTION_REWRITE_CONFIG_PATH,
        "phase11_gold": PHASE11_GOLD_PATH,
        "phase11_gold_manifest": PHASE11_GOLD_MANIFEST_PATH,
        "phase11_rewriter_source": (
            PROJECT_ROOT / "poc" / "src" / "legal_poc" / "question_rewriter.py"
        ),
        "phase11_graph_source": (
            PROJECT_ROOT / "poc" / "src" / "legal_poc" / "intake_graph_phase11.py"
        ),
        "phase11_models_source": PROJECT_ROOT / "poc" / "src" / "legal_poc" / "intake_models.py",
        "phase11_eval_source": PROJECT_ROOT / "poc" / "src" / "legal_poc" / "intake_eval.py",
        "phase11_entrypoint_source": (
            PROJECT_ROOT / "poc" / "scripts" / "28_phase11_question_rewrite.py"
        ),
        "phase11_test_source": (
            PROJECT_ROOT / "tests" / "poc" / "test_intake_graph_phase11.py"
        ),
        # Phase 11 must not have touched Phase 10/9's own load-bearing
        # modules -- frozen here too so drift in any of them is caught the
        # same way as every other phase.
        "phase10_graph_source_unchanged": (
            PROJECT_ROOT / "poc" / "src" / "legal_poc" / "intake_graph_phase10.py"
        ),
        "phase10_extractor_source_unchanged": (
            PROJECT_ROOT / "poc" / "src" / "legal_poc" / "narrative_fact_extractor.py"
        ),
        "phase9_graph_source_unchanged": (
            PROJECT_ROOT / "poc" / "src" / "legal_poc" / "intake_graph_phase9.py"
        ),
        "phase9_classifier_source_unchanged": (
            PROJECT_ROOT / "poc" / "src" / "legal_poc" / "intake_classifier.py"
        ),
        "intake_graph_source_unchanged": (
            PROJECT_ROOT / "poc" / "src" / "legal_poc" / "intake_graph.py"
        ),
        "pyproject": PROJECT_ROOT / "pyproject.toml",
        "uv_lock": PROJECT_ROOT / "uv.lock",
        "negative_report": NEGATIVE_REPORT_PATH_11,
        "dev_report": DEV_REPORT_PATH_11,
        "fresh_stability_report": STABILITY_REPORT_PATH_11,
    }


def freeze_dev_11() -> dict[str, Any]:
    _require_pass(NEGATIVE_REPORT_PATH_11)
    _require_pass(DEV_REPORT_PATH_11)
    _require_pass(STABILITY_REPORT_PATH_11)
    frozen_files = _frozen_paths_11()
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
    write_json(DEV_FREEZE_PATH_11, payload)
    return payload


def _validate_freeze_11() -> dict[str, Any]:
    if not DEV_FREEZE_PATH_11.is_file():
        raise RetrievalAgentError("Phase 11 dev freeze is missing")
    freeze = load_json(DEV_FREEZE_PATH_11)
    if freeze.get("state") != "FROZEN_FOR_SEALED":
        raise RetrievalAgentError("Phase 11 dev freeze state is invalid")
    expected = freeze.get("freeze_sha256")
    payload = {key: value for key, value in freeze.items() if key != "freeze_sha256"}
    if expected != canonical_json_hash(payload):
        raise RetrievalAgentError("Phase 11 dev freeze hash mismatch")
    paths = _frozen_paths_11()
    if set(freeze.get("frozen_sha256", {})) != set(paths):
        raise RetrievalAgentError("Phase 11 frozen artifact inventory mismatch")
    for name, path in paths.items():
        if freeze["frozen_sha256"].get(name) != sha256_file(path):
            raise RetrievalAgentError(f"Phase 11 frozen artifact drift: {name}")
    return freeze


def execute_sealed_once_11(
    specialist_runtime: SpecialistRuntime,
    intake_runtime: IntakeClassifierRuntime,
    extractor_runtime: NarrativeFactExtractionRuntime,
    rewriter_runtime: QuestionRewriteRuntime,
    *,
    confirmed: bool,
) -> dict[str, Any]:
    if SEALED_STATE_PATH_11.is_file():
        state = load_json(SEALED_STATE_PATH_11)
        if state.get("execution_count") != 1:
            raise RetrievalAgentError("Phase 11 sealed ledger is invalid")
        if state.get("state") == "COMPLETED" and SEALED_REPORT_PATH_11.is_file():
            return load_json(SEALED_REPORT_PATH_11)
        raise RetrievalAgentError(
            "Phase 11 sealed execution was already consumed but did not complete"
        )
    if not confirmed:
        raise RetrievalAgentError("Sealed execution requires --confirm-sealed")
    freeze = _validate_freeze_11()
    state = {
        "schema_version": "1.0",
        "state": "RUNNING",
        "started_at": utc_now_iso(),
        "execution_count": 1,
        "execution_limit": 1,
        "dev_freeze_sha256": sha256_file(DEV_FREEZE_PATH_11),
        "freeze_contract_sha256": freeze["freeze_sha256"],
        "sealed_used_for_tuning": False,
    }
    write_json(SEALED_STATE_PATH_11, state)
    report = evaluate_split_11(
        specialist_runtime, intake_runtime, extractor_runtime, rewriter_runtime,
        "sealed", persist=False,
    )
    write_json(SEALED_REPORT_PATH_11, report)
    completed = {
        **state,
        "state": "COMPLETED",
        "completed_at": utc_now_iso(),
        "sealed_report_sha256": sha256_file(SEALED_REPORT_PATH_11),
        "sealed_status": report["status"],
    }
    write_json(SEALED_STATE_PATH_11, completed)
    return report


def replay_split_11(
    specialist_runtime: SpecialistRuntime,
    intake_runtime: IntakeClassifierRuntime,
    extractor_runtime: NarrativeFactExtractionRuntime,
    rewriter_runtime: QuestionRewriteRuntime,
    split: FixtureSplit,
) -> dict[str, Any]:
    expected_path = _REPORT_PATHS_11[split]
    if not expected_path.is_file():
        raise RetrievalAgentError(f"Cannot replay missing {split} report")
    expected = load_json(expected_path)
    replayed = evaluate_split_11(
        specialist_runtime,
        intake_runtime,
        extractor_runtime,
        rewriter_runtime,
        split,
        cache_mode="replay",
        persist=False,
    )

    def _signature(rows: list[dict[str, Any]]) -> list[tuple[Any, ...]]:
        return [
            (
                row["actual_loai_yeu_cau"],
                row["actual_question"],
                canonical_json_hash(row["actual_facts"]),
                row["actual_status"],
                tuple(row["actual_verdict_trace"]),
                row["actual_abstention_reason"],
                row["fixture_id"],
            )
            for row in rows
        ]

    expected_signature = _signature(expected["results"])
    actual_signature = _signature(replayed["results"])
    return {
        "schema_version": "1.0",
        "split": split,
        "status": "PASS" if expected_signature == actual_signature else "FAIL",
        "expected_signature_sha256": canonical_json_hash(expected_signature),
        "actual_signature_sha256": canonical_json_hash(actual_signature),
        "fixture_count": len(actual_signature),
    }


def finalize_phase11() -> dict[str, Any]:
    negative = _require_pass(NEGATIVE_REPORT_PATH_11)
    dev = _require_pass(DEV_REPORT_PATH_11)
    stability = _require_pass(STABILITY_REPORT_PATH_11)
    if not SEALED_REPORT_PATH_11.is_file() or not SEALED_STATE_PATH_11.is_file():
        raise RetrievalAgentError("Phase 11 sealed artifacts are missing")
    sealed = load_json(SEALED_REPORT_PATH_11)
    sealed_state = load_json(SEALED_STATE_PATH_11)
    gates = {
        "negative_safety": negative["metrics"]["accuracy"] == 1.0,
        "dev": dev["metrics"]["accuracy"] == 1.0,
        "fresh_stability": stability["fresh_stability"] == 1.0,
        "sealed": sealed["metrics"]["accuracy"] == 1.0,
        "sealed_execution_once": (
            sealed_state.get("execution_count") == 1
            and sealed_state.get("state") == "COMPLETED"
        ),
        "sealed_not_used_for_tuning": sealed_state.get("sealed_used_for_tuning") is False,
    }
    passed = all(gates.values())
    result = {
        "schema_version": "1.0",
        "generated_at": utc_now_iso(),
        "status": (
            "GO_NEXT_QUESTION_REWRITE_EXTENSION" if passed else "NO_GO_QUESTION_REWRITE_EXTENSION"
        ),
        "claim_ceiling": (
            "TECHNICAL_PASS_FOR_QUESTION_REWRITE_ON_BOUNDED_INTAKE"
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
                NEGATIVE_REPORT_PATH_11,
                DEV_REPORT_PATH_11,
                STABILITY_REPORT_PATH_11,
                DEV_FREEZE_PATH_11,
                SEALED_STATE_PATH_11,
                SEALED_REPORT_PATH_11,
            )
        },
    }
    result["run_sha256"] = canonical_json_hash(result)
    write_json(FINAL_REPORT_PATH_11, result)
    return result
