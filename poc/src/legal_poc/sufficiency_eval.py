"""Phase 13 component evaluation, freeze and one-shot sealed controls."""

from __future__ import annotations

import unicodedata
from pathlib import Path
from typing import Any, Literal

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command

from legal_poc.case_file_eval import _validate_freeze_12
from legal_poc.case_file_models import AsOfDates
from legal_poc.errors import RetrievalAgentError
from legal_poc.intake_graph_phase13 import build_phase13_sufficiency_graph
from legal_poc.io_utils import (
    canonical_json_hash,
    load_json,
    load_yaml,
    sha256_file,
    utc_now_iso,
    write_json,
)
from legal_poc.paths import BUILD_POC_DIR, PROJECT_ROOT
from legal_poc.sufficiency_models import (
    IntakeFactEvidence,
    Phase13CaseState,
    Phase13Config,
    Phase13GoldFixture,
    Phase13GoldFixtureSet,
    Phase13GoldManifest,
)
from legal_poc.sufficiency_runtime import (
    PHASE13_CONFIG_PATH,
    SUFFICIENCY_CHECKLIST_CATALOG_PATH,
    SufficiencyRuntime,
    load_phase13_config,
    load_sufficiency_checklist_catalog,
)

FixtureSplit = Literal["dev", "negative", "sealed"]

PHASE12_DIR = BUILD_POC_DIR / "phase12"
PHASE12_RUN_PATH = PHASE12_DIR / "phase12_run.json"
PHASE12_DEV_FREEZE_PATH = PHASE12_DIR / "dev_freeze.json"
PHASE13_DIR = BUILD_POC_DIR / "phase13"
PHASE13_GOLD_PATH = PROJECT_ROOT / "poc" / "gold" / "phase13_intake_sufficiency.yaml"
PHASE13_GOLD_MANIFEST_PATH = (
    PROJECT_ROOT / "poc" / "gold" / "phase13_intake_sufficiency_manifest.json"
)

NEGATIVE_REPORT_PATH_13 = PHASE13_DIR / "negative_report.json"
DEV_REPORT_PATH_13 = PHASE13_DIR / "dev_report.json"
SEALED_REPORT_PATH_13 = PHASE13_DIR / "sealed_report.json"
STABILITY_REPORT_PATH_13 = PHASE13_DIR / "fresh_stability_report.json"
DEV_FREEZE_PATH_13 = PHASE13_DIR / "dev_freeze.json"
SEALED_STATE_PATH_13 = PHASE13_DIR / "sealed_state.json"
FINAL_REPORT_PATH_13 = PHASE13_DIR / "phase13_run.json"
PHASE12_REGRESSION_REPORT_PATH_13 = PHASE13_DIR / "phase12_regression_report.json"
REPLAY_REPORT_PATHS_13: dict[FixtureSplit, Path] = {
    split: PHASE13_DIR / f"{split}_replay_report.json"
    for split in ("dev", "negative", "sealed")
}

_REPORT_PATHS_13: dict[FixtureSplit, Path] = {
    "dev": DEV_REPORT_PATH_13,
    "negative": NEGATIVE_REPORT_PATH_13,
    "sealed": SEALED_REPORT_PATH_13,
}


def load_phase13_gold() -> Phase13GoldFixtureSet:
    return Phase13GoldFixtureSet.model_validate(load_yaml(PHASE13_GOLD_PATH))


def load_phase13_manifest() -> Phase13GoldManifest:
    return Phase13GoldManifest.model_validate(load_json(PHASE13_GOLD_MANIFEST_PATH))


def _normalized_literal(value: str) -> str:
    return " ".join(unicodedata.normalize("NFC", value).split()).casefold()


def _fixture_counts(gold: Phase13GoldFixtureSet) -> dict[str, int]:
    return {
        split: sum(row.split == split for row in gold.fixtures)
        for split in ("dev", "negative", "sealed")
    }


def _validate_upstream_phase12_contract_13(config: Phase13Config) -> dict[str, Any]:
    """Validate Phase 12 against its own final report/freeze, not today's
    live re-run -- mirrors `case_file_eval._validate_upstream_phase11_contract_12`."""

    if not PHASE12_RUN_PATH.is_file() or not PHASE12_DEV_FREEZE_PATH.is_file():
        raise RetrievalAgentError("Phase 12 run or dev freeze is missing")
    if config.input_contract.phase12_run_sha256 != sha256_file(PHASE12_RUN_PATH):
        raise RetrievalAgentError("Phase 13 Phase 12 run input hash drift")
    if config.input_contract.phase12_dev_freeze_sha256 != sha256_file(
        PHASE12_DEV_FREEZE_PATH
    ):
        raise RetrievalAgentError("Phase 13 Phase 12 dev-freeze input hash drift")
    phase12 = load_json(PHASE12_RUN_PATH)
    internal_run_sha256 = phase12.get("run_sha256")
    unsigned_phase12 = {
        key: value for key, value in phase12.items() if key != "run_sha256"
    }
    if internal_run_sha256 != canonical_json_hash(unsigned_phase12):
        raise RetrievalAgentError("Phase 12 internal run hash mismatch")
    if (
        phase12.get("status") != "GO_NEXT_CASE_FILE_CONTEXT_EXTENSION"
        or phase12.get("claim_ceiling")
        != "TECHNICAL_PASS_FOR_CASE_FILE_CONTEXT_ON_BOUNDED_INTAKE"
        or phase12.get("independent_legal_signoff") is not False
        or phase12.get("full_multiagent_authorized") is not False
        or set(phase12.get("gates", {}))
        != {
            "phase11_frozen_regression",
            "negative_safety",
            "dev",
            "fresh_stability",
            "sealed",
            "sealed_execution_once",
            "sealed_not_used_for_tuning",
            "replay_negative",
            "replay_dev",
            "replay_sealed",
        }
        or not all(phase12["gates"].values())
    ):
        raise RetrievalAgentError("Phase 12 final decision contract is invalid")
    phase12_artifacts = {
        "dev_freeze.json": PHASE12_DEV_FREEZE_PATH,
        "dev_replay_report.json": PHASE12_DIR / "dev_replay_report.json",
        "dev_report.json": PHASE12_DIR / "dev_report.json",
        "fresh_stability_report.json": PHASE12_DIR / "fresh_stability_report.json",
        "negative_replay_report.json": PHASE12_DIR / "negative_replay_report.json",
        "negative_report.json": PHASE12_DIR / "negative_report.json",
        "phase11_regression_report.json": PHASE12_DIR / "phase11_regression_report.json",
        "sealed_replay_report.json": PHASE12_DIR / "sealed_replay_report.json",
        "sealed_report.json": PHASE12_DIR / "sealed_report.json",
        "sealed_state.json": PHASE12_DIR / "sealed_state.json",
    }
    if set(phase12.get("artifact_sha256", {})) != set(phase12_artifacts):
        raise RetrievalAgentError("Phase 12 final artifact inventory mismatch")
    for name, path in phase12_artifacts.items():
        if not path.is_file() or phase12["artifact_sha256"].get(name) != sha256_file(
            path
        ):
            raise RetrievalAgentError(f"Phase 12 final artifact drift: {name}")
    freeze = _validate_freeze_12()
    sealed_state = load_json(phase12_artifacts["sealed_state.json"])
    if (
        sealed_state.get("state") != "COMPLETED"
        or sealed_state.get("execution_count") != 1
        or sealed_state.get("execution_limit") != 1
        or sealed_state.get("sealed_status") != "PASS"
        or sealed_state.get("sealed_used_for_tuning") is not False
        or sealed_state.get("dev_freeze_sha256") != sha256_file(PHASE12_DEV_FREEZE_PATH)
        or sealed_state.get("freeze_contract_sha256") != freeze["freeze_sha256"]
        or sealed_state.get("sealed_report_sha256")
        != sha256_file(phase12_artifacts["sealed_report.json"])
    ):
        raise RetrievalAgentError("Phase 12 sealed ledger cross-link is invalid")
    return {
        "phase12_run_sha256": sha256_file(PHASE12_RUN_PATH),
        "phase12_internal_run_sha256": internal_run_sha256,
        "phase12_dev_freeze_sha256": sha256_file(PHASE12_DEV_FREEZE_PATH),
        "phase12_freeze_contract_sha256": freeze["freeze_sha256"],
        "phase12_sealed_state_sha256": sha256_file(phase12_artifacts["sealed_state.json"]),
        "phase12_sealed_report_sha256": sha256_file(
            phase12_artifacts["sealed_report.json"]
        ),
    }


def _phase13_report_source_paths() -> dict[str, Path]:
    return {
        "models": PROJECT_ROOT / "poc" / "src" / "legal_poc" / "sufficiency_models.py",
        "runtime": PROJECT_ROOT / "poc" / "src" / "legal_poc" / "sufficiency_runtime.py",
        "graph": PROJECT_ROOT / "poc" / "src" / "legal_poc" / "intake_graph_phase13.py",
        "evaluator": PROJECT_ROOT / "poc" / "src" / "legal_poc" / "sufficiency_eval.py",
        "entrypoint": (
            PROJECT_ROOT / "poc" / "scripts" / "30_phase13_intake_sufficiency.py"
        ),
        "checklist_catalog": SUFFICIENCY_CHECKLIST_CATALOG_PATH,
    }


def _static_report_input_contract_13(
    split: FixtureSplit,
    *,
    fixtures: list[Phase13GoldFixture] | None = None,
) -> dict[str, Any]:
    config = load_phase13_config()
    gold = load_phase13_gold()
    manifest = load_phase13_manifest()
    selected = (
        fixtures
        if fixtures is not None
        else [row for row in gold.fixtures if row.split == split]
    )
    if not selected or any(row.split != split for row in selected):
        raise RetrievalAgentError(f"Invalid Phase 13 {split} fixture selection")
    upstream = _validate_upstream_phase12_contract_13(config)
    return {
        "schema_version": "1.0",
        "split": split,
        "fixture_set_version": gold.fixture_set_version,
        "fixture_ids": [row.fixture_id for row in selected],
        "fixture_contract_sha256": canonical_json_hash(
            [row.model_dump(mode="json") for row in selected]
        ),
        "gold_sha256": sha256_file(PHASE13_GOLD_PATH),
        "gold_manifest_sha256": sha256_file(PHASE13_GOLD_MANIFEST_PATH),
        "config_sha256": sha256_file(PHASE13_CONFIG_PATH),
        "checklist_catalog_sha256": sha256_file(SUFFICIENCY_CHECKLIST_CATALOG_PATH),
        "source_sha256": {
            name: sha256_file(path)
            for name, path in sorted(_phase13_report_source_paths().items())
        },
        "manifest_claim_ceiling": manifest.claim_ceiling,
        **upstream,
    }


def _report_input_contract_13(
    runtime: SufficiencyRuntime,
    split: FixtureSplit,
    *,
    fixtures: list[Phase13GoldFixture] | None = None,
) -> dict[str, Any]:
    contract = _static_report_input_contract_13(split, fixtures=fixtures)
    contract["runtime_attestation"] = runtime.official_attestation()
    return contract


def _validate_report_input_contract_13(report: dict[str, Any], split: FixtureSplit) -> None:
    expected = _static_report_input_contract_13(split)
    config = load_phase13_config()
    expected["runtime_attestation"] = {
        "backend": "ollama",
        "model": config.generator_model,
        "digest": config.generator_digest,
    }
    if report.get("input_contract") != expected:
        raise RetrievalAgentError(f"Phase 13 {split} report input contract drift")


def _phase13_code_scan_source_paths() -> tuple[Path, ...]:
    """Runtime/entrypoint/test source: must never embed a gold fixture_id,
    full question, or a sealed-question 4-gram sentinel (the exposure this
    guards against is a developer literally hardcoding fixture content into
    code/prompts to make a test pass)."""

    return (
        PROJECT_ROOT / "poc" / "src" / "legal_poc" / "sufficiency_models.py",
        PROJECT_ROOT / "poc" / "src" / "legal_poc" / "sufficiency_runtime.py",
        PROJECT_ROOT / "poc" / "src" / "legal_poc" / "intake_graph_phase13.py",
        PROJECT_ROOT / "poc" / "src" / "legal_poc" / "sufficiency_eval.py",
        PROJECT_ROOT / "poc" / "scripts" / "30_phase13_intake_sufficiency.py",
        PROJECT_ROOT / "tests" / "poc" / "test_sufficiency_models.py",
        PROJECT_ROOT / "tests" / "poc" / "test_sufficiency_runtime.py",
        PROJECT_ROOT / "tests" / "poc" / "test_intake_graph_phase13.py",
        PROJECT_ROOT / "tests" / "poc" / "test_sufficiency_eval_phase13.py",
    )


def _phase13_reviewed_content_scan_source_paths() -> tuple[Path, ...]:
    """The WP0 checklist catalog and Phase 13 config: reviewed, authored
    independently of any fixture, but legitimately sharing narrow legal
    vocabulary (worker/employer terms, notice-period phrasing, ...) with
    real sealed questions about the same bounded topics -- a short 4-gram
    sentinel would false-positive constantly here, so only an exact
    fixture_id/full-question match is checked against these files, never
    the sealed partial-sentinel check."""

    return (PHASE13_CONFIG_PATH, SUFFICIENCY_CHECKLIST_CATALOG_PATH)


def find_gold_literal_leaks(
    gold: Phase13GoldFixtureSet,
    normalized_sources: str,
    *,
    normalized_reviewed_content: str = "",
) -> list[str]:
    """Pure comparison, split out from `scan_phase13_gold_literals` so the
    leak-detection logic itself is unit-testable without real source files
    (inputs must already be `_normalized_literal`-normalized).
    `normalized_sources` gets the full check (exact + sealed 4-gram);
    `normalized_reviewed_content` gets only the exact fixture_id/question
    check (see `_phase13_reviewed_content_scan_source_paths`)."""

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
            elif normalized_reviewed_content and normalized_value in normalized_reviewed_content:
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


def scan_phase13_gold_literals(gold: Phase13GoldFixtureSet) -> None:
    """Fail if a Phase 13 runtime/config/entrypoint/test embeds a gold target."""

    code_paths = _phase13_code_scan_source_paths()
    reviewed_paths = _phase13_reviewed_content_scan_source_paths()
    missing = [
        str(path) for path in (*code_paths, *reviewed_paths) if not path.is_file()
    ]
    if missing:
        raise RetrievalAgentError(f"Phase 13 anti-hardcode scan source missing: {missing}")
    normalized_sources = _normalized_literal(
        "\n".join(path.read_text(encoding="utf-8") for path in code_paths)
    )
    normalized_reviewed_content = _normalized_literal(
        "\n".join(path.read_text(encoding="utf-8") for path in reviewed_paths)
    )
    leaked = find_gold_literal_leaks(
        gold,
        normalized_sources,
        normalized_reviewed_content=normalized_reviewed_content,
    )
    if leaked:
        raise RetrievalAgentError(f"Phase 13 gold literal leak: {leaked}")


def validate_phase13_contracts(config: Phase13Config) -> None:
    errors: list[str] = []
    try:
        _validate_upstream_phase12_contract_13(config)
    except RetrievalAgentError as error:
        errors.append(str(error))
    if PHASE12_RUN_PATH.is_file():
        phase12 = load_json(PHASE12_RUN_PATH)
        if phase12.get("status") != "GO_NEXT_CASE_FILE_CONTEXT_EXTENSION":
            errors.append("Phase 12 machine decision is not a pass")
        if not phase12.get("gates") or not all(phase12["gates"].values()):
            errors.append("Phase 12 machine gates are not all true")

    if not PHASE13_GOLD_PATH.is_file() or not PHASE13_GOLD_MANIFEST_PATH.is_file():
        errors.append("Phase 13 gold or manifest is missing")
    else:
        gold = load_phase13_gold()
        manifest = load_phase13_manifest()
        counts = _fixture_counts(gold)
        if counts["dev"] < config.gates.minimum_dev_fixtures:
            errors.append("Phase 13 dev fixture count is below configured minimum")
        if counts["negative"] < config.gates.minimum_negative_fixtures:
            errors.append("Phase 13 negative fixture count is below configured minimum")
        if counts["sealed"] != config.gates.sealed_fixtures:
            errors.append("Phase 13 sealed fixture count does not equal config")
        if manifest.fixture_set_version != gold.fixture_set_version:
            errors.append("Phase 13 manifest fixture_set_version mismatch")
        if manifest.gold_path != "poc/gold/phase13_intake_sufficiency.yaml":
            errors.append("Phase 13 manifest gold_path mismatch")
        if manifest.config_path != "poc/config/phase13_intake_sufficiency.yaml":
            errors.append("Phase 13 manifest config_path mismatch")
        if manifest.checklist_catalog_path != (
            "poc/config/sufficiency_checklists_lao_dong.v1.yaml"
        ):
            errors.append("Phase 13 manifest checklist_catalog_path mismatch")
        if manifest.gold_sha256 != sha256_file(PHASE13_GOLD_PATH):
            errors.append("Phase 13 manifest gold_sha256 mismatch")
        if manifest.config_sha256 != sha256_file(PHASE13_CONFIG_PATH):
            errors.append("Phase 13 manifest config_sha256 mismatch")
        if manifest.checklist_catalog_sha256 != sha256_file(
            SUFFICIENCY_CHECKLIST_CATALOG_PATH
        ):
            errors.append("Phase 13 manifest checklist_catalog_sha256 mismatch")
        expected_manifest_counts = {
            "fixture_count": len(gold.fixtures),
            "dev_fixture_count": counts["dev"],
            "negative_fixture_count": counts["negative"],
            "sealed_fixture_count": counts["sealed"],
        }
        for field, expected in expected_manifest_counts.items():
            if getattr(manifest, field) != expected:
                errors.append(f"Phase 13 manifest count mismatch: {field}")
        normalized_dev_negative = {
            _normalized_literal(row.question)
            for row in gold.fixtures
            if row.split in ("dev", "negative")
        }
        normalized_sealed = {
            _normalized_literal(row.question)
            for row in gold.fixtures
            if row.split == "sealed"
        }
        if normalized_dev_negative & normalized_sealed:
            errors.append("Phase 13 normalized sealed question overlap")
        try:
            scan_phase13_gold_literals(gold)
        except RetrievalAgentError as error:
            errors.append(str(error))
        try:
            load_sufficiency_checklist_catalog()
        except Exception as error:  # noqa: BLE001
            errors.append(f"Phase 13 checklist catalog is invalid: {error}")

    if errors:
        raise RetrievalAgentError("; ".join(errors))


def _build_initial_state(fixture: Phase13GoldFixture) -> Phase13CaseState:
    fact_evidence = {
        key: IntakeFactEvidence(
            fact_key=key, value=value, resolution="known", origin="upstream"
        )
        for key, value in fixture.initial_facts.items()
        if value is not None
    }
    intake_errors: list[str] = (
        [] if fixture.intake_ready_from_phase12 else ["missing_party_for_vu_viec"]
    )
    return Phase13CaseState(
        case_id=fixture.fixture_id,
        question=fixture.question,
        domain="lao_dong",
        consultation_date=fixture.consultation_date,
        loai_yeu_cau=fixture.loai_yeu_cau,
        classification_resolved=True,
        narrative_raw=fixture.question,
        question_of_user=fixture.question,
        as_of_dates=AsOfDates(su_viec=None, tu_van=fixture.consultation_date),
        as_of_date=fixture.consultation_date,
        intake_ready=fixture.intake_ready_from_phase12,
        intake_errors=intake_errors,
        intake_domain_hint="lao_dong",
        facts=dict(fixture.initial_facts),
        fact_evidence=fact_evidence,
    )


def _evaluate_one_13(
    runtime: SufficiencyRuntime,
    fixture: Phase13GoldFixture,
    *,
    cache_mode: str,
) -> dict[str, Any]:
    graph = build_phase13_sufficiency_graph(
        runtime, checkpointer=InMemorySaver(), cache_mode=cache_mode
    )
    thread_config = {"configurable": {"thread_id": fixture.fixture_id}}
    result = graph.invoke(_build_initial_state(fixture), config=thread_config)
    batch_index = 0
    while "__interrupt__" in result:
        if batch_index >= len(fixture.scripted_answers):
            raise RetrievalAgentError(
                f"Fixture {fixture.fixture_id} paused beyond its scripted answers"
            )
        result = graph.invoke(
            Command(resume={"answers": fixture.scripted_answers[batch_index]}),
            config=thread_config,
        )
        batch_index += 1
    if batch_index != len(fixture.scripted_answers):
        raise RetrievalAgentError(
            f"Fixture {fixture.fixture_id} did not consume all scripted batches"
        )

    fact_evidence_raw: dict[str, Any] = result.get("fact_evidence") or {}
    actual_known = {
        key: row["value"]
        for key, row in fact_evidence_raw.items()
        if row.get("resolution") == "known"
    }
    actual_explicit_unknown = sorted(
        key for key, row in fact_evidence_raw.items() if row.get("resolution") == "explicit_unknown"
    )
    actual_selected = sorted(result.get("selected_checklist_ids") or [])
    actual_asked = sorted(result.get("asked_initial_fact_keys") or [])
    checks = {
        "selected_checklist_ids_ok": (
            actual_selected == sorted(fixture.expected_selected_checklist_ids)
        ),
        "known_facts_ok": actual_known == dict(fixture.expected_known_facts),
        "explicit_unknown_facts_ok": (
            actual_explicit_unknown == sorted(fixture.expected_explicit_unknown_facts)
        ),
        "asked_fact_keys_ok": actual_asked == sorted(fixture.expected_asked_fact_keys),
        "initial_clarify_rounds_ok": (
            result.get("initial_clarify_rounds") == fixture.expected_initial_clarify_rounds
        ),
        "sufficiency_status_ok": (
            result.get("sufficiency_status") == fixture.expected_sufficiency_status
        ),
        "intake_ready_ok": result.get("intake_ready") == fixture.expected_intake_ready,
        "no_pending_questions_ok": not result.get("pending_initial_questions"),
        "batch_budget_ok": len(fixture.scripted_answers) <= 2,
    }
    return {
        "fixture_id": fixture.fixture_id,
        "split": fixture.split,
        "expected_selected_checklist_ids": sorted(fixture.expected_selected_checklist_ids),
        "actual_selected_checklist_ids": actual_selected,
        "expected_known_facts": dict(fixture.expected_known_facts),
        "actual_known_facts": actual_known,
        "expected_explicit_unknown_facts": sorted(fixture.expected_explicit_unknown_facts),
        "actual_explicit_unknown_facts": actual_explicit_unknown,
        "expected_asked_fact_keys": sorted(fixture.expected_asked_fact_keys),
        "actual_asked_fact_keys": actual_asked,
        "expected_initial_clarify_rounds": fixture.expected_initial_clarify_rounds,
        "actual_initial_clarify_rounds": result.get("initial_clarify_rounds"),
        "expected_sufficiency_status": fixture.expected_sufficiency_status,
        "actual_sufficiency_status": result.get("sufficiency_status"),
        "expected_intake_ready": fixture.expected_intake_ready,
        "actual_intake_ready": result.get("intake_ready"),
        "actual_sufficiency_score": result.get("sufficiency_score"),
        "actual_missing_decisive_facts": sorted(result.get("missing_decisive_facts") or []),
        "actual_intake_assumptions": sorted(result.get("intake_assumptions") or []),
        "actual_sufficiency_warnings": sorted(result.get("sufficiency_warnings") or []),
        **checks,
        "passed": all(checks.values()),
    }


def _accuracy(rows: list[dict[str, Any]]) -> float:
    return sum(bool(row["passed"]) for row in rows) / len(rows) if rows else 0.0


def evaluate_split_13(
    runtime: SufficiencyRuntime,
    split: FixtureSplit,
    *,
    cache_mode: str = "read_write",
    persist: bool = True,
    fixtures: list[Phase13GoldFixture] | None = None,
) -> dict[str, Any]:
    source = fixtures if fixtures is not None else load_phase13_gold().fixtures
    split_fixtures = [row for row in source if row.split == split]
    input_contract = _report_input_contract_13(runtime, split, fixtures=split_fixtures)
    results = [
        _evaluate_one_13(runtime, row, cache_mode=cache_mode) for row in split_fixtures
    ]
    metrics = {"accuracy": _accuracy(results)}
    report = {
        "schema_version": "1.0",
        "generated_at": utc_now_iso(),
        "evaluation_scope": "phase13_component_only",
        "split": split,
        "cache_mode": cache_mode,
        "input_contract": input_contract,
        "fixture_count": len(results),
        "status": "PASS" if metrics["accuracy"] == 1.0 else "FAIL",
        "metrics": metrics,
        "results": results,
    }
    if persist:
        write_json(_REPORT_PATHS_13[split], report)
    return report


def evaluate_fresh_stability_13(
    runtime: SufficiencyRuntime, *, runs: int = 3
) -> dict[str, Any]:
    if runs != 3:
        raise RetrievalAgentError("Phase 13 requires exactly three fresh runs")
    dev_fixtures = [row for row in load_phase13_gold().fixtures if row.split == "dev"]
    reports = [
        evaluate_split_13(
            runtime, "dev", cache_mode="bypass", persist=False, fixtures=dev_fixtures
        )
        for _ in range(runs)
    ]
    signatures = [
        [
            {
                "fixture_id": row["fixture_id"],
                "actual_selected_checklist_ids": row["actual_selected_checklist_ids"],
                "actual_known_facts": row["actual_known_facts"],
                "actual_explicit_unknown_facts": row["actual_explicit_unknown_facts"],
                "actual_asked_fact_keys": row["actual_asked_fact_keys"],
                "actual_initial_clarify_rounds": row["actual_initial_clarify_rounds"],
                "actual_sufficiency_status": row["actual_sufficiency_status"],
                "actual_intake_ready": row["actual_intake_ready"],
                "actual_sufficiency_score": row["actual_sufficiency_score"],
                "actual_missing_decisive_facts": row["actual_missing_decisive_facts"],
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
        "evaluation_scope": "phase13_component_only",
        "fresh_inference_runs": runs,
        "input_contract": input_contracts[0],
        "input_contract_stable": contract_stable,
        "run_passes": run_passes,
        "signature_sha256": [canonical_json_hash(row) for row in signatures],
        "fresh_stability": stability,
        "status": "PASS" if stability == 1.0 else "FAIL",
    }
    write_json(STABILITY_REPORT_PATH_13, report)
    return report


def evaluate_phase12_regression_13() -> dict[str, Any]:
    """Replay frozen Phase 12 caches once and persist a stronger signature."""

    from legal_poc.case_context_extractor import CaseContextExtractionRuntime
    from legal_poc.case_file_eval import evaluate_split_12

    upstream = _validate_upstream_phase12_contract_13(load_phase13_config())
    context_runtime = CaseContextExtractionRuntime()

    def signature(rows: list[dict[str, Any]]) -> list[tuple[Any, ...]]:
        return [
            (
                row["fixture_id"],
                row["actual_loai_yeu_cau"],
                row["actual_narrative_raw"],
                row["actual_question_of_user"],
                canonical_json_hash(row["actual_parties"]),
                canonical_json_hash(row["actual_timeline"]),
                canonical_json_hash(row["actual_as_of_dates"]),
                row["actual_as_of_date"],
                row["actual_intake_ready"],
                tuple(row["actual_intake_errors"]),
            )
            for row in rows
        ]

    split_results: dict[str, dict[str, Any]] = {}
    for split in ("negative", "dev", "sealed"):
        expected_path = PHASE12_DIR / f"{split}_report.json"
        expected = load_json(expected_path)
        replayed = evaluate_split_12(
            context_runtime, split, cache_mode="replay", persist=False
        )
        expected_signature = signature(expected["results"])
        actual_signature = signature(replayed["results"])
        split_results[split] = {
            "schema_version": "1.0",
            "split": split,
            "status": "PASS" if expected_signature == actual_signature else "FAIL",
            "expected_signature_sha256": canonical_json_hash(expected_signature),
            "actual_signature_sha256": canonical_json_hash(actual_signature),
            "fixture_count": len(actual_signature),
        }
    report = {
        "schema_version": "1.0",
        "generated_at": utc_now_iso(),
        "upstream_contract": upstream,
        "splits": split_results,
        "status": (
            "PASS"
            if all(row["status"] == "PASS" for row in split_results.values())
            else "FAIL"
        ),
    }
    write_json(PHASE12_REGRESSION_REPORT_PATH_13, report)
    return report


def _validate_phase12_regression_report_13() -> dict[str, Any]:
    if not PHASE12_REGRESSION_REPORT_PATH_13.is_file():
        raise RetrievalAgentError("Phase 12 regression report is missing")
    report = load_json(PHASE12_REGRESSION_REPORT_PATH_13)
    expected_upstream = _validate_upstream_phase12_contract_13(load_phase13_config())
    if report.get("status") != "PASS":
        raise RetrievalAgentError("Phase 12 regression report did not pass")
    if report.get("upstream_contract") != expected_upstream:
        raise RetrievalAgentError("Phase 12 regression input contract drift")
    splits = report.get("splits", {})
    if set(splits) != {"negative", "dev", "sealed"}:
        raise RetrievalAgentError("Phase 12 regression split inventory mismatch")
    for split, result in splits.items():
        if (
            result.get("split") != split
            or result.get("status") != "PASS"
            or result.get("expected_signature_sha256")
            != result.get("actual_signature_sha256")
        ):
            raise RetrievalAgentError(f"Phase 12 regression failed: {split}")
    return report


def _frozen_paths_13() -> dict[str, Path]:
    return {
        "phase12_run": PHASE12_RUN_PATH,
        "phase12_dev_freeze": PHASE12_DEV_FREEZE_PATH,
        "phase13_config": PHASE13_CONFIG_PATH,
        "phase13_checklist_catalog": SUFFICIENCY_CHECKLIST_CATALOG_PATH,
        "phase13_gold": PHASE13_GOLD_PATH,
        "phase13_gold_manifest": PHASE13_GOLD_MANIFEST_PATH,
        "phase13_models_source": (
            PROJECT_ROOT / "poc" / "src" / "legal_poc" / "sufficiency_models.py"
        ),
        "phase13_runtime_source": (
            PROJECT_ROOT / "poc" / "src" / "legal_poc" / "sufficiency_runtime.py"
        ),
        "phase13_graph_source": (
            PROJECT_ROOT / "poc" / "src" / "legal_poc" / "intake_graph_phase13.py"
        ),
        "phase13_eval_source": (
            PROJECT_ROOT / "poc" / "src" / "legal_poc" / "sufficiency_eval.py"
        ),
        "phase13_entrypoint_source": (
            PROJECT_ROOT / "poc" / "scripts" / "30_phase13_intake_sufficiency.py"
        ),
        "phase13_models_test": (
            PROJECT_ROOT / "tests" / "poc" / "test_sufficiency_models.py"
        ),
        "phase13_runtime_test": (
            PROJECT_ROOT / "tests" / "poc" / "test_sufficiency_runtime.py"
        ),
        "phase13_graph_test": (
            PROJECT_ROOT / "tests" / "poc" / "test_intake_graph_phase13.py"
        ),
        "phase13_eval_test": (
            PROJECT_ROOT / "tests" / "poc" / "test_sufficiency_eval_phase13.py"
        ),
        "phase12_models_unchanged": (
            PROJECT_ROOT / "poc" / "src" / "legal_poc" / "case_file_models.py"
        ),
        "phase12_extractor_unchanged": (
            PROJECT_ROOT / "poc" / "src" / "legal_poc" / "case_context_extractor.py"
        ),
        "phase12_graph_unchanged": (
            PROJECT_ROOT / "poc" / "src" / "legal_poc" / "intake_graph_phase12.py"
        ),
        "phase12_eval_unchanged": (
            PROJECT_ROOT / "poc" / "src" / "legal_poc" / "case_file_eval.py"
        ),
        "base_intake_graph_unchanged": (
            PROJECT_ROOT / "poc" / "src" / "legal_poc" / "intake_graph.py"
        ),
        "pyproject": PROJECT_ROOT / "pyproject.toml",
        "uv_lock": PROJECT_ROOT / "uv.lock",
        "negative_report": NEGATIVE_REPORT_PATH_13,
        "dev_report": DEV_REPORT_PATH_13,
        "fresh_stability_report": STABILITY_REPORT_PATH_13,
        "phase12_regression_report": PHASE12_REGRESSION_REPORT_PATH_13,
        "negative_replay_report": REPLAY_REPORT_PATHS_13["negative"],
        "dev_replay_report": REPLAY_REPORT_PATHS_13["dev"],
    }


def _require_pass(path: Path) -> dict[str, Any]:
    if not path.is_file():
        raise RetrievalAgentError(f"Required report is missing: {path}")
    report = load_json(path)
    if report.get("status") != "PASS":
        raise RetrievalAgentError(f"Required report did not pass: {path}")
    for split, report_path in _REPORT_PATHS_13.items():
        if path == report_path:
            _validate_report_input_contract_13(report, split)
            break
    if path == STABILITY_REPORT_PATH_13:
        _validate_report_input_contract_13(report, "dev")
        if (
            report.get("fresh_inference_runs") != 3
            or report.get("input_contract_stable") is not True
            or len(report.get("signature_sha256", [])) != 3
        ):
            raise RetrievalAgentError("Phase 13 fresh-stability report is incomplete")
    return report


def freeze_dev_13() -> dict[str, Any]:
    if SEALED_STATE_PATH_13.is_file() or SEALED_REPORT_PATH_13.is_file():
        raise RetrievalAgentError(
            "Cannot create or replace a Phase 13 freeze after sealed use"
        )
    if DEV_FREEZE_PATH_13.is_file():
        return _validate_freeze_13()
    config = load_phase13_config()
    validate_phase13_contracts(config)
    _require_pass(NEGATIVE_REPORT_PATH_13)
    _require_pass(DEV_REPORT_PATH_13)
    _require_pass(STABILITY_REPORT_PATH_13)
    _validate_phase12_regression_report_13()
    _validate_replay_report_13("negative")
    _validate_replay_report_13("dev")
    frozen_files = _frozen_paths_13()
    missing = [name for name, path in frozen_files.items() if not path.is_file()]
    if missing:
        raise RetrievalAgentError(f"Phase 13 frozen artifacts missing: {missing}")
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
    write_json(DEV_FREEZE_PATH_13, payload)
    return payload


def _validate_freeze_13() -> dict[str, Any]:
    if not DEV_FREEZE_PATH_13.is_file():
        raise RetrievalAgentError("Phase 13 dev freeze is missing")
    freeze = load_json(DEV_FREEZE_PATH_13)
    if freeze.get("state") != "FROZEN_FOR_SEALED":
        raise RetrievalAgentError("Phase 13 dev freeze state is invalid")
    expected = freeze.get("freeze_sha256")
    payload = {key: value for key, value in freeze.items() if key != "freeze_sha256"}
    if expected != canonical_json_hash(payload):
        raise RetrievalAgentError("Phase 13 dev freeze hash mismatch")
    paths = _frozen_paths_13()
    if set(freeze.get("frozen_sha256", {})) != set(paths):
        raise RetrievalAgentError("Phase 13 frozen artifact inventory mismatch")
    for name, path in paths.items():
        if freeze["frozen_sha256"].get(name) != sha256_file(path):
            raise RetrievalAgentError(f"Phase 13 frozen artifact drift: {name}")
    return freeze


def execute_sealed_once_13(
    runtime: SufficiencyRuntime, *, confirmed: bool
) -> dict[str, Any]:
    if SEALED_STATE_PATH_13.is_file():
        state = load_json(SEALED_STATE_PATH_13)
        if state.get("execution_count") != 1:
            raise RetrievalAgentError("Phase 13 sealed ledger is invalid")
        if state.get("state") == "COMPLETED" and SEALED_REPORT_PATH_13.is_file():
            freeze = _validate_freeze_13()
            report = load_json(SEALED_REPORT_PATH_13)
            _validate_report_input_contract_13(report, "sealed")
            gold = load_phase13_gold()
            if (
                state.get("freeze_contract_sha256") != freeze["freeze_sha256"]
                or state.get("sealed_report_sha256")
                != sha256_file(SEALED_REPORT_PATH_13)
                or state.get("fixture_set_version") != gold.fixture_set_version
                or state.get("gold_sha256") != sha256_file(PHASE13_GOLD_PATH)
                or state.get("sealed_status") != report.get("status")
            ):
                raise RetrievalAgentError("Phase 13 completed sealed ledger drift")
            return report
        raise RetrievalAgentError(
            "Phase 13 sealed execution was already consumed but did not complete"
        )
    if not confirmed:
        raise RetrievalAgentError("Sealed execution requires --confirm-sealed")
    freeze = _validate_freeze_13()
    attestation = runtime.official_attestation()
    gold = load_phase13_gold()
    state = {
        "schema_version": "1.0",
        "state": "RUNNING",
        "started_at": utc_now_iso(),
        "execution_count": 1,
        "execution_limit": 1,
        "dev_freeze_sha256": sha256_file(DEV_FREEZE_PATH_13),
        "freeze_contract_sha256": freeze["freeze_sha256"],
        "fixture_set_version": gold.fixture_set_version,
        "gold_sha256": sha256_file(PHASE13_GOLD_PATH),
        "checklist_catalog_sha256": sha256_file(SUFFICIENCY_CHECKLIST_CATALOG_PATH),
        "runtime_attestation": attestation,
        "sealed_used_for_tuning": False,
    }
    # Consume the one-shot ledger before any sealed model/cache call.
    write_json(SEALED_STATE_PATH_13, state)
    report = evaluate_split_13(runtime, "sealed", cache_mode="sealed_fresh", persist=False)
    write_json(SEALED_REPORT_PATH_13, report)
    completed = {
        **state,
        "state": "COMPLETED",
        "completed_at": utc_now_iso(),
        "sealed_report_sha256": sha256_file(SEALED_REPORT_PATH_13),
        "sealed_status": report["status"],
    }
    write_json(SEALED_STATE_PATH_13, completed)
    return report


def replay_split_13(
    runtime: SufficiencyRuntime, split: FixtureSplit, *, persist: bool = True
) -> dict[str, Any]:
    expected_path = _REPORT_PATHS_13[split]
    if not expected_path.is_file():
        raise RetrievalAgentError(f"Cannot replay missing {split} report")
    expected = _require_pass(expected_path)
    replayed = evaluate_split_13(runtime, split, cache_mode="replay", persist=False)

    def signature(rows: list[dict[str, Any]]) -> list[tuple[Any, ...]]:
        return [
            (
                row["fixture_id"],
                tuple(row["actual_selected_checklist_ids"]),
                canonical_json_hash(row["actual_known_facts"]),
                tuple(row["actual_explicit_unknown_facts"]),
                tuple(row["actual_asked_fact_keys"]),
                row["actual_initial_clarify_rounds"],
                row["actual_sufficiency_status"],
                row["actual_intake_ready"],
            )
            for row in rows
        ]

    expected_signature = signature(expected["results"])
    actual_signature = signature(replayed["results"])
    result = {
        "schema_version": "1.0",
        "split": split,
        "status": (
            "PASS"
            if replayed["status"] == "PASS" and expected_signature == actual_signature
            else "FAIL"
        ),
        "input_contract": replayed["input_contract"],
        "source_report_sha256": sha256_file(expected_path),
        "expected_signature_sha256": canonical_json_hash(expected_signature),
        "actual_signature_sha256": canonical_json_hash(actual_signature),
        "fixture_count": len(actual_signature),
    }
    if persist:
        write_json(REPLAY_REPORT_PATHS_13[split], result)
    return result


def _validate_replay_report_13(split: FixtureSplit) -> dict[str, Any]:
    path = REPLAY_REPORT_PATHS_13[split]
    if not path.is_file():
        raise RetrievalAgentError(f"Phase 13 {split} replay report is missing")
    report = load_json(path)
    _validate_report_input_contract_13(report, split)
    if (
        report.get("status") != "PASS"
        or report.get("expected_signature_sha256")
        != report.get("actual_signature_sha256")
        or report.get("source_report_sha256") != sha256_file(_REPORT_PATHS_13[split])
    ):
        raise RetrievalAgentError(f"Phase 13 {split} replay report is invalid")
    return report


def finalize_phase13() -> dict[str, Any]:
    freeze = _validate_freeze_13()
    phase12_regression = _validate_phase12_regression_report_13()
    negative = _require_pass(NEGATIVE_REPORT_PATH_13)
    dev = _require_pass(DEV_REPORT_PATH_13)
    stability = _require_pass(STABILITY_REPORT_PATH_13)
    if not SEALED_REPORT_PATH_13.is_file() or not SEALED_STATE_PATH_13.is_file():
        raise RetrievalAgentError("Phase 13 sealed artifacts are missing")
    sealed = load_json(SEALED_REPORT_PATH_13)
    _validate_report_input_contract_13(sealed, "sealed")
    sealed_state = load_json(SEALED_STATE_PATH_13)
    if sealed_state.get("freeze_contract_sha256") != freeze.get("freeze_sha256"):
        raise RetrievalAgentError("Phase 13 sealed ledger freeze reference mismatch")
    if sealed_state.get("sealed_report_sha256") != sha256_file(SEALED_REPORT_PATH_13):
        raise RetrievalAgentError("Phase 13 sealed report hash mismatch")
    replay_reports = {
        split: _validate_replay_report_13(split) for split in ("negative", "dev", "sealed")
    }
    if sealed_state.get("runtime_attestation") != sealed.get("input_contract", {}).get(
        "runtime_attestation"
    ):
        raise RetrievalAgentError("Phase 13 sealed runtime attestation mismatch")
    gates = {
        "phase12_frozen_regression": phase12_regression["status"] == "PASS",
        "negative_safety": negative["metrics"]["accuracy"] == 1.0,
        "dev": dev["metrics"]["accuracy"] == 1.0,
        "fresh_stability": stability["fresh_stability"] == 1.0,
        "sealed": sealed["metrics"]["accuracy"] == 1.0,
        "sealed_execution_once": (
            sealed_state.get("execution_count") == 1
            and sealed_state.get("state") == "COMPLETED"
        ),
        "sealed_not_used_for_tuning": sealed_state.get("sealed_used_for_tuning") is False,
        "replay_negative": replay_reports["negative"]["status"] == "PASS",
        "replay_dev": replay_reports["dev"]["status"] == "PASS",
        "replay_sealed": replay_reports["sealed"]["status"] == "PASS",
    }
    passed = all(gates.values())
    result = {
        "schema_version": "1.0",
        "generated_at": utc_now_iso(),
        "evaluation_scope": "phase13_component_only",
        "status": (
            "GO_NEXT_ISOLATED_TRIAGE_ROUTER" if passed else "NO_GO_INTAKE_SUFFICIENCY"
        ),
        "claim_ceiling": (
            "TECHNICAL_PASS_FOR_BOUNDED_LABOR_INTAKE_SUFFICIENCY"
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
                NEGATIVE_REPORT_PATH_13,
                DEV_REPORT_PATH_13,
                STABILITY_REPORT_PATH_13,
                DEV_FREEZE_PATH_13,
                SEALED_STATE_PATH_13,
                SEALED_REPORT_PATH_13,
                PHASE12_REGRESSION_REPORT_PATH_13,
                REPLAY_REPORT_PATHS_13["negative"],
                REPLAY_REPORT_PATHS_13["dev"],
                REPLAY_REPORT_PATHS_13["sealed"],
            )
        },
    }
    result["run_sha256"] = canonical_json_hash(result)
    write_json(FINAL_REPORT_PATH_13, result)
    return result
