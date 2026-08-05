"""Phase 14 component evaluation, freeze, and one-shot sealed controls."""

from __future__ import annotations

import unicodedata
from pathlib import Path
from typing import Any, Literal

from langgraph.checkpoint.memory import InMemorySaver

from legal_poc.errors import RetrievalAgentError
from legal_poc.io_utils import (
    canonical_json_hash,
    load_json,
    load_yaml,
    sha256_file,
    utc_now_iso,
    write_json,
)
from legal_poc.paths import BUILD_POC_DIR, PROJECT_ROOT
from legal_poc.triage_graph_phase14 import build_phase14_triage_graph
from legal_poc.triage_models import (
    Phase14CaseState,
    Phase14Config,
    Phase14GoldFixture,
    Phase14GoldFixtureSet,
    Phase14GoldManifest,
)
from legal_poc.triage_runtime import (
    EMERGENCY_CATALOG_PATH,
    PHASE14_CONFIG_PATH,
    TriageRuntime,
    load_phase14_config,
)

FixtureSplit = Literal["dev", "negative", "sealed"]

PHASE13_DIR = BUILD_POC_DIR / "phase13"
PHASE13_RUN_PATH = PHASE13_DIR / "phase13_run.json"
PHASE13_DEV_FREEZE_PATH = PHASE13_DIR / "dev_freeze.json"
PHASE14_DIR = BUILD_POC_DIR / "phase14"
PHASE14_GOLD_PATH = PROJECT_ROOT / "poc" / "gold" / "phase14_triage_router.yaml"
PHASE14_GOLD_MANIFEST_PATH = (
    PROJECT_ROOT / "poc" / "gold" / "phase14_triage_router_manifest.json"
)

NEGATIVE_REPORT_PATH_14 = PHASE14_DIR / "negative_report.json"
DEV_REPORT_PATH_14 = PHASE14_DIR / "dev_report.json"
SEALED_REPORT_PATH_14 = PHASE14_DIR / "sealed_report.json"
STABILITY_REPORT_PATH_14 = PHASE14_DIR / "fresh_stability_report.json"
DEV_FREEZE_PATH_14 = PHASE14_DIR / "dev_freeze.json"
SEALED_STATE_PATH_14 = PHASE14_DIR / "sealed_state.json"
FINAL_REPORT_PATH_14 = PHASE14_DIR / "phase14_run.json"
PHASE13_REGRESSION_REPORT_PATH_14 = PHASE14_DIR / "phase13_regression_report.json"
REPLAY_REPORT_PATHS_14: dict[FixtureSplit, Path] = {
    split: PHASE14_DIR / f"{split}_replay_report.json"
    for split in ("dev", "negative", "sealed")
}

_REPORT_PATHS_14: dict[FixtureSplit, Path] = {
    "dev": DEV_REPORT_PATH_14,
    "negative": NEGATIVE_REPORT_PATH_14,
    "sealed": SEALED_REPORT_PATH_14,
}


def load_phase14_gold() -> Phase14GoldFixtureSet:
    return Phase14GoldFixtureSet.model_validate(load_yaml(PHASE14_GOLD_PATH))


def load_phase14_manifest() -> Phase14GoldManifest:
    return Phase14GoldManifest.model_validate(load_json(PHASE14_GOLD_MANIFEST_PATH))


def _normalized_literal(value: str) -> str:
    return " ".join(unicodedata.normalize("NFC", value).split()).casefold()


def _fixture_counts(gold: Phase14GoldFixtureSet) -> dict[str, int]:
    return {
        split: sum(row.split == split for row in gold.fixtures)
        for split in ("dev", "negative", "sealed")
    }


def _validate_upstream_phase13_contract_14(config: Phase14Config) -> dict[str, Any]:
    if not PHASE13_RUN_PATH.is_file() or not PHASE13_DEV_FREEZE_PATH.is_file():
        raise RetrievalAgentError("Phase 13 run or dev freeze is missing")
    if config.input_contract.phase13_run_sha256 != sha256_file(PHASE13_RUN_PATH):
        raise RetrievalAgentError("Phase 14 Phase 13 run input hash drift")
    if config.input_contract.phase13_dev_freeze_sha256 != sha256_file(
        PHASE13_DEV_FREEZE_PATH
    ):
        raise RetrievalAgentError("Phase 14 Phase 13 dev-freeze input hash drift")
    phase13 = load_json(PHASE13_RUN_PATH)
    internal_run_sha256 = phase13.get("run_sha256")
    unsigned_phase13 = {
        key: value for key, value in phase13.items() if key != "run_sha256"
    }
    if internal_run_sha256 != canonical_json_hash(unsigned_phase13):
        raise RetrievalAgentError("Phase 13 internal run hash mismatch")
    if (
        phase13.get("status") != "GO_NEXT_ISOLATED_TRIAGE_ROUTER"
        or phase13.get("claim_ceiling")
        != "TECHNICAL_PASS_FOR_BOUNDED_LABOR_INTAKE_SUFFICIENCY"
    ):
        raise RetrievalAgentError("Phase 13 final decision contract is invalid")
    return {
        "phase13_run_sha256": sha256_file(PHASE13_RUN_PATH),
        "phase13_internal_run_sha256": internal_run_sha256,
        "phase13_dev_freeze_sha256": sha256_file(PHASE13_DEV_FREEZE_PATH),
    }


def _phase14_report_source_paths() -> dict[str, Path]:
    return {
        "models": PROJECT_ROOT / "poc" / "src" / "legal_poc" / "triage_models.py",
        "runtime": PROJECT_ROOT / "poc" / "src" / "legal_poc" / "triage_runtime.py",
        "graph": PROJECT_ROOT / "poc" / "src" / "legal_poc" / "triage_graph_phase14.py",
        "evaluator": PROJECT_ROOT / "poc" / "src" / "legal_poc" / "triage_eval.py",
        "entrypoint": (
            PROJECT_ROOT / "poc" / "scripts" / "31_phase14_triage_router.py"
        ),
        "emergency_catalog": EMERGENCY_CATALOG_PATH,
    }


def _static_report_input_contract_14(
    split: FixtureSplit,
    *,
    fixtures: list[Phase14GoldFixture] | None = None,
) -> dict[str, Any]:
    config = load_phase14_config()
    gold = load_phase14_gold()
    manifest = load_phase14_manifest()
    selected = (
        fixtures
        if fixtures is not None
        else [row for row in gold.fixtures if row.split == split]
    )
    if not selected or any(row.split != split for row in selected):
        raise RetrievalAgentError(f"Invalid Phase 14 {split} fixture selection")
    upstream = _validate_upstream_phase13_contract_14(config)
    return {
        "schema_version": "1.0",
        "split": split,
        "fixture_set_version": gold.fixture_set_version,
        "fixture_ids": [row.fixture_id for row in selected],
        "fixture_contract_sha256": canonical_json_hash(
            [row.model_dump(mode="json") for row in selected]
        ),
        "gold_sha256": sha256_file(PHASE14_GOLD_PATH),
        "gold_manifest_sha256": sha256_file(PHASE14_GOLD_MANIFEST_PATH),
        "config_sha256": sha256_file(PHASE14_CONFIG_PATH),
        "emergency_catalog_sha256": sha256_file(EMERGENCY_CATALOG_PATH),
        "source_sha256": {
            name: sha256_file(path)
            for name, path in sorted(_phase14_report_source_paths().items())
        },
        "manifest_claim_ceiling": manifest.claim_ceiling,
        **upstream,
    }


def _report_input_contract_14(
    runtime: TriageRuntime,
    split: FixtureSplit,
    *,
    fixtures: list[Phase14GoldFixture] | None = None,
) -> dict[str, Any]:
    contract = _static_report_input_contract_14(split, fixtures=fixtures)
    contract["runtime_attestation"] = runtime.official_attestation()
    return contract


def _phase14_code_scan_source_paths() -> tuple[Path, ...]:
    return (
        PROJECT_ROOT / "poc" / "src" / "legal_poc" / "triage_models.py",
        PROJECT_ROOT / "poc" / "src" / "legal_poc" / "triage_runtime.py",
        PROJECT_ROOT / "poc" / "src" / "legal_poc" / "triage_graph_phase14.py",
        PROJECT_ROOT / "poc" / "src" / "legal_poc" / "triage_eval.py",
        PROJECT_ROOT / "poc" / "scripts" / "31_phase14_triage_router.py",
        PROJECT_ROOT / "tests" / "poc" / "test_triage_models.py",
        PROJECT_ROOT / "tests" / "poc" / "test_triage_runtime.py",
        PROJECT_ROOT / "tests" / "poc" / "test_triage_graph_phase14.py",
        PROJECT_ROOT / "tests" / "poc" / "test_triage_eval_phase14.py",
    )


def _phase14_reviewed_content_scan_source_paths() -> tuple[Path, ...]:
    return (PHASE14_CONFIG_PATH, EMERGENCY_CATALOG_PATH)


def find_gold_literal_leaks_14(
    gold: Phase14GoldFixtureSet,
    normalized_sources: str,
    *,
    normalized_reviewed_content: str = "",
) -> list[str]:
    leaked: list[str] = []
    dev_negative_text = "\n".join(
        _normalized_literal(row.question)
        for row in gold.fixtures
        if row.split in ("dev", "negative")
    )
    for fixture in gold.fixtures:
        for label, value in (
            ("fixture_id", fixture.fixture_id),
            ("question", fixture.question),
        ):
            normalized_value = _normalized_literal(value)
            if normalized_value in normalized_sources:
                leaked.append(f"{fixture.fixture_id}:{label}")
            elif (
                normalized_reviewed_content
                and normalized_value in normalized_reviewed_content
            ):
                leaked.append(f"{fixture.fixture_id}:{label}:reviewed_content")
        if fixture.split == "sealed":
            tokens = _normalized_literal(fixture.question).split()
            for index in range(max(0, len(tokens) - 3)):
                sentinel = " ".join(tokens[index : index + 4])
                if (
                    sentinel not in dev_negative_text
                    and sentinel in normalized_sources
                ):
                    leaked.append(f"{fixture.fixture_id}:sealed_4gram:{sentinel}")
    return sorted(leaked)


def scan_phase14_gold_literals(gold: Phase14GoldFixtureSet) -> None:
    code_paths = _phase14_code_scan_source_paths()
    reviewed_paths = _phase14_reviewed_content_scan_source_paths()
    missing = [
        str(path) for path in (*code_paths, *reviewed_paths) if not path.is_file()
    ]
    if missing:
        raise RetrievalAgentError(f"Phase 14 anti-hardcode scan source missing: {missing}")
    normalized_sources = _normalized_literal(
        "\n".join(path.read_text(encoding="utf-8") for path in code_paths)
    )
    normalized_reviewed_content = _normalized_literal(
        "\n".join(path.read_text(encoding="utf-8") for path in reviewed_paths)
    )
    leaked = find_gold_literal_leaks_14(
        gold,
        normalized_sources,
        normalized_reviewed_content=normalized_reviewed_content,
    )
    if leaked:
        raise RetrievalAgentError(f"Phase 14 gold literal leak: {leaked}")


def validate_phase14_contracts(config: Phase14Config) -> None:
    errors: list[str] = []
    try:
        _validate_upstream_phase13_contract_14(config)
    except RetrievalAgentError as error:
        errors.append(str(error))

    if not PHASE14_GOLD_PATH.is_file() or not PHASE14_GOLD_MANIFEST_PATH.is_file():
        errors.append("Phase 14 gold or manifest is missing")
    else:
        gold = load_phase14_gold()
        manifest = load_phase14_manifest()
        counts = _fixture_counts(gold)
        if counts["dev"] < config.gates.minimum_dev_fixtures:
            errors.append("Phase 14 dev fixture count is below configured minimum")
        if counts["negative"] < config.gates.minimum_negative_fixtures:
            errors.append("Phase 14 negative fixture count is below configured minimum")
        if counts["sealed"] != config.gates.sealed_fixtures:
            errors.append("Phase 14 sealed fixture count does not equal config")
        if manifest.fixture_set_version != gold.fixture_set_version:
            errors.append("Phase 14 manifest fixture_set_version mismatch")
        try:
            scan_phase14_gold_literals(gold)
        except RetrievalAgentError as error:
            errors.append(str(error))

    if errors:
        raise RetrievalAgentError("; ".join(errors))


def _build_initial_state_14(fixture: Phase14GoldFixture) -> Phase14CaseState:
    return Phase14CaseState(
        case_id=fixture.fixture_id,
        question=fixture.question,
        domain="lao_dong",
        consultation_date="2026-08-03",
        loai_yeu_cau="vu_viec",
        narrative_raw=fixture.narrative_raw or fixture.question,
        question_of_user=fixture.question_of_user or fixture.question,
        intake_ready=True,
        intake_errors=[],
        intake_domain_hint="lao_dong",
    )


def _evaluate_one_14(
    runtime: TriageRuntime,
    fixture: Phase14GoldFixture,
    *,
    cache_mode: str,
) -> dict[str, Any]:
    graph = build_phase14_triage_graph(
        runtime, checkpointer=InMemorySaver(), cache_mode=cache_mode
    )
    thread_config = {"configurable": {"thread_id": fixture.fixture_id}}
    result = graph.invoke(_build_initial_state_14(fixture), config=thread_config)

    actual_emergency = result.get("escalation") == "EMERGENCY_DETECTED"
    actual_category_id = (
        result.get("emergency_details", {}).get("category_id")
        if isinstance(result.get("emergency_details"), dict)
        else None
    )
    actual_escalation = result.get("escalation")
    actual_routing = result.get("routing") or []
    actual_primary_domain = (
        actual_routing[0]["domain"] if actual_routing else "none"
    )

    checks = {
        "emergency_detected_ok": actual_emergency == fixture.expected_emergency_detected,
        "emergency_category_ok": (
            actual_category_id == fixture.expected_emergency_category_id
            if fixture.expected_emergency_detected
            else True
        ),
        "escalation_ok": actual_escalation == fixture.expected_escalation,
        "primary_domain_ok": (
            actual_primary_domain == fixture.expected_primary_domain
            if not fixture.expected_emergency_detected
            else True
        ),
    }

    return {
        "fixture_id": fixture.fixture_id,
        "split": fixture.split,
        "expected_emergency_detected": fixture.expected_emergency_detected,
        "actual_emergency_detected": actual_emergency,
        "expected_emergency_category_id": fixture.expected_emergency_category_id,
        "actual_emergency_category_id": actual_category_id,
        "expected_escalation": fixture.expected_escalation,
        "actual_escalation": actual_escalation,
        "expected_primary_domain": fixture.expected_primary_domain,
        "actual_primary_domain": actual_primary_domain,
        "actual_routing": actual_routing,
        **checks,
        "passed": all(checks.values()),
    }


def _accuracy(rows: list[dict[str, Any]]) -> float:
    return sum(bool(row["passed"]) for row in rows) / len(rows) if rows else 0.0


def evaluate_split_14(
    runtime: TriageRuntime,
    split: FixtureSplit,
    *,
    cache_mode: str = "read_write",
    persist: bool = True,
    fixtures: list[Phase14GoldFixture] | None = None,
) -> dict[str, Any]:
    source = fixtures if fixtures is not None else load_phase14_gold().fixtures
    split_fixtures = [row for row in source if row.split == split]
    input_contract = _report_input_contract_14(runtime, split, fixtures=split_fixtures)
    results = [
        _evaluate_one_14(runtime, row, cache_mode=cache_mode) for row in split_fixtures
    ]
    metrics = {"accuracy": _accuracy(results)}
    report = {
        "schema_version": "1.0",
        "generated_at": utc_now_iso(),
        "evaluation_scope": "phase14_component_only",
        "split": split,
        "cache_mode": cache_mode,
        "input_contract": input_contract,
        "fixture_count": len(results),
        "status": "PASS" if metrics["accuracy"] == 1.0 else "FAIL",
        "metrics": metrics,
        "results": results,
    }
    if persist:
        write_json(_REPORT_PATHS_14[split], report)
    return report


def evaluate_fresh_stability_14(
    runtime: TriageRuntime, *, runs: int = 3
) -> dict[str, Any]:
    if runs != 3:
        raise RetrievalAgentError("Phase 14 requires exactly three fresh runs")
    dev_fixtures = [row for row in load_phase14_gold().fixtures if row.split == "dev"]
    reports = [
        evaluate_split_14(
            runtime, "dev", cache_mode="bypass", persist=False, fixtures=dev_fixtures
        )
        for _ in range(runs)
    ]
    signatures = [
        [
            {
                "fixture_id": row["fixture_id"],
                "actual_emergency_detected": row["actual_emergency_detected"],
                "actual_emergency_category_id": row["actual_emergency_category_id"],
                "actual_escalation": row["actual_escalation"],
                "actual_primary_domain": row["actual_primary_domain"],
                "actual_routing": row["actual_routing"],
            }
            for row in report["results"]
        ]
        for report in reports
    ]
    run_passes = [report["status"] == "PASS" for report in reports]
    input_contracts = [report["input_contract"] for report in reports]
    deterministic = all(signature == signatures[0] for signature in signatures[1:])
    contract_stable = all(
        contract == input_contracts[0] for contract in input_contracts[1:]
    )
    stability = 1.0 if deterministic and contract_stable and all(run_passes) else 0.0
    report = {
        "schema_version": "1.0",
        "generated_at": utc_now_iso(),
        "evaluation_scope": "phase14_component_only",
        "fresh_inference_runs": runs,
        "input_contract": input_contracts[0],
        "input_contract_stable": contract_stable,
        "run_passes": run_passes,
        "signature_sha256": [canonical_json_hash(row) for row in signatures],
        "fresh_stability": stability,
        "status": "PASS" if stability == 1.0 else "FAIL",
    }
    write_json(STABILITY_REPORT_PATH_14, report)
    return report


def freeze_dev_14() -> dict[str, Any]:
    if SEALED_STATE_PATH_14.is_file() or SEALED_REPORT_PATH_14.is_file():
        raise RetrievalAgentError(
            "Cannot create or replace a Phase 14 freeze after sealed use"
        )
    config = load_phase14_config()
    validate_phase14_contracts(config)
    runtime = TriageRuntime()

    evaluate_split_14(runtime, "negative")
    evaluate_split_14(runtime, "dev")
    evaluate_fresh_stability_14(runtime)

    frozen_paths = {
        "phase13_run": PHASE13_RUN_PATH,
        "phase13_dev_freeze": PHASE13_DEV_FREEZE_PATH,
        "phase14_config": PHASE14_CONFIG_PATH,
        "emergency_catalog": EMERGENCY_CATALOG_PATH,
        "phase14_gold": PHASE14_GOLD_PATH,
        "phase14_gold_manifest": PHASE14_GOLD_MANIFEST_PATH,
        "negative_report": NEGATIVE_REPORT_PATH_14,
        "dev_report": DEV_REPORT_PATH_14,
        "fresh_stability_report": STABILITY_REPORT_PATH_14,
    }
    frozen_sha256 = {name: sha256_file(path) for name, path in sorted(frozen_paths.items())}
    freeze = {
        "schema_version": "1.0",
        "frozen_at": utc_now_iso(),
        "state": "FROZEN_FOR_SEALED",
        "sealed_used_for_tuning": False,
        "sealed_executions": 0,
        "frozen_sha256": frozen_sha256,
    }
    freeze["freeze_sha256"] = canonical_json_hash(freeze)
    write_json(DEV_FREEZE_PATH_14, freeze)
    return freeze


def run_sealed_14() -> dict[str, Any]:
    if not DEV_FREEZE_PATH_14.is_file():
        raise RetrievalAgentError("Phase 14 dev freeze is missing")
    if SEALED_STATE_PATH_14.is_file():
        raise RetrievalAgentError("Phase 14 sealed state already exists")

    config = load_phase14_config()
    runtime = TriageRuntime()
    started_at = utc_now_iso()

    sealed_report = evaluate_split_14(runtime, "sealed", cache_mode="sealed_fresh")
    completed_at = utc_now_iso()

    sealed_state = {
        "schema_version": "1.0",
        "started_at": started_at,
        "completed_at": completed_at,
        "state": "COMPLETED",
        "execution_count": 1,
        "execution_limit": 1,
        "sealed_status": sealed_report["status"],
        "sealed_used_for_tuning": False,
        "fixture_set_version": load_phase14_gold().fixture_set_version,
        "gold_sha256": sha256_file(PHASE14_GOLD_PATH),
        "dev_freeze_sha256": sha256_file(DEV_FREEZE_PATH_14),
        "sealed_report_sha256": sha256_file(SEALED_REPORT_PATH_14),
        "runtime_attestation": runtime.official_attestation(),
    }
    write_json(SEALED_STATE_PATH_14, sealed_state)
    return sealed_report


def finalize_phase14() -> dict[str, Any]:
    config = load_phase14_config()
    runtime = TriageRuntime()

    # Run replay checks
    for split in ("negative", "dev", "sealed"):
        report = evaluate_split_14(runtime, split, cache_mode="replay", persist=False)
        write_json(REPLAY_REPORT_PATHS_14[split], report)

    gates = {
        "negative_safety": load_json(NEGATIVE_REPORT_PATH_14).get("status") == "PASS",
        "dev": load_json(DEV_REPORT_PATH_14).get("status") == "PASS",
        "fresh_stability": load_json(STABILITY_REPORT_PATH_14).get("status") == "PASS",
        "sealed": load_json(SEALED_REPORT_PATH_14).get("status") == "PASS",
        "sealed_execution_once": load_json(SEALED_STATE_PATH_14).get("execution_count") == 1,
        "sealed_not_used_for_tuning": load_json(SEALED_STATE_PATH_14).get("sealed_used_for_tuning") is False,
        "replay_negative": load_json(REPLAY_REPORT_PATHS_14["negative"]).get("status") == "PASS",
        "replay_dev": load_json(REPLAY_REPORT_PATHS_14["dev"]).get("status") == "PASS",
        "replay_sealed": load_json(REPLAY_REPORT_PATHS_14["sealed"]).get("status") == "PASS",
    }

    status = "GO_NEXT_ORCHESTRATION_SPECIALIST" if all(gates.values()) else "REJECTED"

    report = {
        "schema_version": "1.0",
        "generated_at": utc_now_iso(),
        "evaluation_scope": "phase14_component_only",
        "claim_ceiling": "TECHNICAL_PASS_FOR_ISOLATED_MULTI_LABEL_TRIAGE_ROUTER",
        "status": status,
        "independent_legal_signoff": False,
        "full_multiagent_authorized": False,
        "gates": gates,
        "metrics": {
            "dev": load_json(DEV_REPORT_PATH_14).get("metrics", {}),
            "negative": load_json(NEGATIVE_REPORT_PATH_14).get("metrics", {}),
            "sealed": load_json(SEALED_REPORT_PATH_14).get("metrics", {}),
            "fresh_stability": load_json(STABILITY_REPORT_PATH_14).get("fresh_stability"),
        },
    }
    report["run_sha256"] = canonical_json_hash(report)
    write_json(FINAL_REPORT_PATH_14, report)
    return report
