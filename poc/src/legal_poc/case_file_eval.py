"""Phase 12 component evaluation, freeze and one-shot sealed controls."""

from __future__ import annotations

import unicodedata
from pathlib import Path
from typing import Any, Literal

from langgraph.checkpoint.memory import InMemorySaver

from legal_poc.case_context_extractor import (
    CASE_CONTEXT_CONFIG_PATH,
    CaseContextExtractionRuntime,
    load_case_context_config,
)
from legal_poc.case_file_models import (
    AsOfDates,
    CaseContextConfig,
    Party,
    Phase12CaseState,
    Phase12GoldFixture,
    Phase12GoldFixtureSet,
    Phase12GoldManifest,
    TimelineEvent,
)
from legal_poc.errors import RetrievalAgentError
from legal_poc.intake_graph_phase12 import build_phase12_case_file_graph
from legal_poc.io_utils import (
    canonical_json_hash,
    load_json,
    load_yaml,
    sha256_file,
    utc_now_iso,
    write_json,
)
from legal_poc.paths import BUILD_POC_DIR, PROJECT_ROOT

FixtureSplit = Literal["dev", "negative", "sealed"]

PHASE11_DIR = BUILD_POC_DIR / "phase11"
PHASE11_RUN_PATH = PHASE11_DIR / "phase11_run.json"
PHASE11_DEV_FREEZE_PATH = PHASE11_DIR / "dev_freeze.json"
PHASE12_DIR = BUILD_POC_DIR / "phase12"
PHASE12_GOLD_PATH = PROJECT_ROOT / "poc" / "gold" / "phase12_case_context.yaml"
PHASE12_GOLD_MANIFEST_PATH = (
    PROJECT_ROOT / "poc" / "gold" / "phase12_case_context_manifest.json"
)

NEGATIVE_REPORT_PATH_12 = PHASE12_DIR / "negative_report.json"
DEV_REPORT_PATH_12 = PHASE12_DIR / "dev_report.json"
SEALED_REPORT_PATH_12 = PHASE12_DIR / "sealed_report.json"
STABILITY_REPORT_PATH_12 = PHASE12_DIR / "fresh_stability_report.json"
DEV_FREEZE_PATH_12 = PHASE12_DIR / "dev_freeze.json"
SEALED_STATE_PATH_12 = PHASE12_DIR / "sealed_state.json"
FINAL_REPORT_PATH_12 = PHASE12_DIR / "phase12_run.json"
PHASE11_REGRESSION_REPORT_PATH_12 = PHASE12_DIR / "phase11_regression_report.json"
REPLAY_REPORT_PATHS_12: dict[FixtureSplit, Path] = {
    split: PHASE12_DIR / f"{split}_replay_report.json"
    for split in ("dev", "negative", "sealed")
}

_REPORT_PATHS_12: dict[FixtureSplit, Path] = {
    "dev": DEV_REPORT_PATH_12,
    "negative": NEGATIVE_REPORT_PATH_12,
    "sealed": SEALED_REPORT_PATH_12,
}


def load_phase12_config() -> CaseContextConfig:
    return load_case_context_config()


def load_phase12_gold() -> Phase12GoldFixtureSet:
    return Phase12GoldFixtureSet.model_validate(load_yaml(PHASE12_GOLD_PATH))


def load_phase12_manifest() -> Phase12GoldManifest:
    return Phase12GoldManifest.model_validate(load_json(PHASE12_GOLD_MANIFEST_PATH))


def _normalized_literal(value: str) -> str:
    return " ".join(unicodedata.normalize("NFC", value).split()).casefold()


def _fixture_counts(gold: Phase12GoldFixtureSet) -> dict[str, int]:
    return {
        split: sum(row.split == split for row in gold.fixtures)
        for split in ("dev", "negative", "sealed")
    }


def _validate_upstream_phase11_contract_12(
    config: CaseContextConfig,
) -> dict[str, Any]:
    """Validate Phase 11 against its historical freeze, not today's snapshot."""

    from legal_poc.intake_eval import _validate_freeze_11

    if not PHASE11_RUN_PATH.is_file() or not PHASE11_DEV_FREEZE_PATH.is_file():
        raise RetrievalAgentError("Phase 11 run or dev freeze is missing")
    if config.input_contract.phase11_run_sha256 != sha256_file(PHASE11_RUN_PATH):
        raise RetrievalAgentError("Phase 12 Phase 11 run input hash drift")
    if config.input_contract.phase11_dev_freeze_sha256 != sha256_file(
        PHASE11_DEV_FREEZE_PATH
    ):
        raise RetrievalAgentError("Phase 12 Phase 11 dev-freeze input hash drift")
    phase11 = load_json(PHASE11_RUN_PATH)
    internal_run_sha256 = phase11.get("run_sha256")
    unsigned_phase11 = {
        key: value for key, value in phase11.items() if key != "run_sha256"
    }
    if internal_run_sha256 != canonical_json_hash(unsigned_phase11):
        raise RetrievalAgentError("Phase 11 internal run hash mismatch")
    if (
        phase11.get("status") != "GO_NEXT_QUESTION_REWRITE_EXTENSION"
        or phase11.get("claim_ceiling")
        != "TECHNICAL_PASS_FOR_QUESTION_REWRITE_ON_BOUNDED_INTAKE"
        or phase11.get("independent_legal_signoff") is not False
        or phase11.get("full_multiagent_authorized") is not False
        or set(phase11.get("gates", {}))
        != {
            "negative_safety",
            "dev",
            "fresh_stability",
            "sealed",
            "sealed_execution_once",
            "sealed_not_used_for_tuning",
        }
        or not all(phase11["gates"].values())
    ):
        raise RetrievalAgentError("Phase 11 final decision contract is invalid")
    phase11_artifacts = {
        "negative_report.json": PHASE11_DIR / "negative_report.json",
        "dev_report.json": PHASE11_DIR / "dev_report.json",
        "fresh_stability_report.json": PHASE11_DIR / "fresh_stability_report.json",
        "dev_freeze.json": PHASE11_DEV_FREEZE_PATH,
        "sealed_state.json": PHASE11_DIR / "sealed_state.json",
        "sealed_report.json": PHASE11_DIR / "sealed_report.json",
    }
    if set(phase11.get("artifact_sha256", {})) != set(phase11_artifacts):
        raise RetrievalAgentError("Phase 11 final artifact inventory mismatch")
    for name, path in phase11_artifacts.items():
        if not path.is_file() or phase11["artifact_sha256"].get(name) != sha256_file(
            path
        ):
            raise RetrievalAgentError(f"Phase 11 final artifact drift: {name}")
    freeze = _validate_freeze_11()
    sealed_state = load_json(phase11_artifacts["sealed_state.json"])
    if (
        sealed_state.get("state") != "COMPLETED"
        or sealed_state.get("execution_count") != 1
        or sealed_state.get("execution_limit") != 1
        or sealed_state.get("sealed_status") != "PASS"
        or sealed_state.get("sealed_used_for_tuning") is not False
        or sealed_state.get("dev_freeze_sha256")
        != sha256_file(PHASE11_DEV_FREEZE_PATH)
        or sealed_state.get("freeze_contract_sha256") != freeze["freeze_sha256"]
        or sealed_state.get("sealed_report_sha256")
        != sha256_file(phase11_artifacts["sealed_report.json"])
    ):
        raise RetrievalAgentError("Phase 11 sealed ledger cross-link is invalid")
    return {
        "phase11_run_sha256": sha256_file(PHASE11_RUN_PATH),
        "phase11_internal_run_sha256": internal_run_sha256,
        "phase11_dev_freeze_sha256": sha256_file(PHASE11_DEV_FREEZE_PATH),
        "phase11_freeze_contract_sha256": freeze["freeze_sha256"],
        "phase11_sealed_state_sha256": sha256_file(
            phase11_artifacts["sealed_state.json"]
        ),
        "phase11_sealed_report_sha256": sha256_file(
            phase11_artifacts["sealed_report.json"]
        ),
    }


def _phase12_report_source_paths() -> dict[str, Path]:
    return {
        "models": PROJECT_ROOT / "poc" / "src" / "legal_poc" / "case_file_models.py",
        "extractor": (
            PROJECT_ROOT / "poc" / "src" / "legal_poc" / "case_context_extractor.py"
        ),
        "graph": PROJECT_ROOT / "poc" / "src" / "legal_poc" / "intake_graph_phase12.py",
        "evaluator": PROJECT_ROOT / "poc" / "src" / "legal_poc" / "case_file_eval.py",
        "entrypoint": PROJECT_ROOT / "poc" / "scripts" / "29_phase12_case_context.py",
        "llm_backend": PROJECT_ROOT / "poc" / "src" / "legal_poc" / "llm_backend.py",
    }


def _static_report_input_contract_12(
    split: FixtureSplit,
    *,
    fixtures: list[Phase12GoldFixture] | None = None,
) -> dict[str, Any]:
    config = load_phase12_config()
    gold = load_phase12_gold()
    manifest = load_phase12_manifest()
    selected = (
        fixtures
        if fixtures is not None
        else [row for row in gold.fixtures if row.split == split]
    )
    if not selected or any(row.split != split for row in selected):
        raise RetrievalAgentError(f"Invalid Phase 12 {split} fixture selection")
    upstream = _validate_upstream_phase11_contract_12(config)
    return {
        "schema_version": "1.0",
        "split": split,
        "fixture_set_version": gold.fixture_set_version,
        "fixture_ids": [row.fixture_id for row in selected],
        "fixture_contract_sha256": canonical_json_hash(
            [row.model_dump(mode="json") for row in selected]
        ),
        "gold_sha256": sha256_file(PHASE12_GOLD_PATH),
        "gold_manifest_sha256": sha256_file(PHASE12_GOLD_MANIFEST_PATH),
        "context_config_sha256": sha256_file(CASE_CONTEXT_CONFIG_PATH),
        "source_sha256": {
            name: sha256_file(path)
            for name, path in sorted(_phase12_report_source_paths().items())
        },
        "manifest_claim_ceiling": manifest.claim_ceiling,
        **upstream,
    }


def _report_input_contract_12(
    runtime: CaseContextExtractionRuntime,
    split: FixtureSplit,
    *,
    fixtures: list[Phase12GoldFixture] | None = None,
) -> dict[str, Any]:
    contract = _static_report_input_contract_12(split, fixtures=fixtures)
    contract["runtime_attestation"] = runtime.official_attestation()
    return contract


def _validate_report_input_contract_12(
    report: dict[str, Any],
    split: FixtureSplit,
) -> None:
    expected = _static_report_input_contract_12(split)
    config = load_phase12_config()
    expected["runtime_attestation"] = {
        "backend": "ollama",
        "model": config.generator_model,
        "digest": config.generator_digest,
    }
    if report.get("input_contract") != expected:
        raise RetrievalAgentError(f"Phase 12 {split} report input contract drift")


def scan_phase12_gold_literals(gold: Phase12GoldFixtureSet) -> None:
    """Fail if a Phase 12 runtime/config/entrypoint embeds a gold target."""

    source_paths = (
        PROJECT_ROOT / "poc" / "src" / "legal_poc" / "case_file_models.py",
        PROJECT_ROOT / "poc" / "src" / "legal_poc" / "case_context_extractor.py",
        PROJECT_ROOT / "poc" / "src" / "legal_poc" / "intake_graph_phase12.py",
        PROJECT_ROOT / "poc" / "src" / "legal_poc" / "case_file_eval.py",
        PROJECT_ROOT / "poc" / "src" / "legal_poc" / "llm_backend.py",
        CASE_CONTEXT_CONFIG_PATH,
        PROJECT_ROOT / "poc" / "scripts" / "29_phase12_case_context.py",
        PROJECT_ROOT / "tests" / "poc" / "test_case_context_extractor.py",
        PROJECT_ROOT / "tests" / "poc" / "test_intake_graph_phase12.py",
        PROJECT_ROOT / "tests" / "poc" / "test_case_file_eval_phase12.py",
    )
    missing = [str(path) for path in source_paths if not path.is_file()]
    if missing:
        raise RetrievalAgentError(
            f"Phase 12 anti-hardcode scan source missing: {missing}"
        )
    normalized_sources = _normalized_literal(
        "\n".join(path.read_text(encoding="utf-8") for path in source_paths)
    )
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
            if _normalized_literal(value) in normalized_sources:
                leaked.append(f"{fixture.fixture_id}:{label}")
        if fixture.split == "sealed":
            tokens = _normalized_literal(fixture.question).split()
            for index in range(max(0, len(tokens) - 3)):
                sentinel = " ".join(tokens[index : index + 4])
                if (
                    sentinel not in dev_negative_text
                    and sentinel in normalized_sources
                ):
                    leaked.append(f"{fixture.fixture_id}:sealed_4gram:{sentinel}")
    if leaked:
        raise RetrievalAgentError(f"Phase 12 gold literal leak: {sorted(leaked)}")


def validate_phase12_contracts(config: CaseContextConfig) -> None:
    errors: list[str] = []
    try:
        _validate_upstream_phase11_contract_12(config)
    except RetrievalAgentError as error:
        errors.append(str(error))
    if PHASE11_RUN_PATH.is_file():
        phase11 = load_json(PHASE11_RUN_PATH)
        if phase11.get("status") != "GO_NEXT_QUESTION_REWRITE_EXTENSION":
            errors.append("Phase 11 machine decision is not a pass")
        if not phase11.get("gates") or not all(phase11["gates"].values()):
            errors.append("Phase 11 machine gates are not all true")

    if not PHASE12_GOLD_PATH.is_file() or not PHASE12_GOLD_MANIFEST_PATH.is_file():
        errors.append("Phase 12 gold or manifest is missing")
    else:
        gold = load_phase12_gold()
        manifest = load_phase12_manifest()
        counts = _fixture_counts(gold)
        if counts["dev"] < config.gates.minimum_dev_fixtures:
            errors.append("Phase 12 dev fixture count is below configured minimum")
        if counts["negative"] < config.gates.minimum_negative_fixtures:
            errors.append("Phase 12 negative fixture count is below configured minimum")
        if counts["sealed"] != config.gates.sealed_fixtures:
            errors.append("Phase 12 sealed fixture count does not equal config")
        if manifest.fixture_set_version != gold.fixture_set_version:
            errors.append("Phase 12 manifest fixture_set_version mismatch")
        if manifest.gold_path != "poc/gold/phase12_case_context.yaml":
            errors.append("Phase 12 manifest gold_path mismatch")
        if manifest.context_config_path != (
            "poc/config/phase12_case_context_lao_dong.yaml"
        ):
            errors.append("Phase 12 manifest context_config_path mismatch")
        if manifest.gold_sha256 != sha256_file(PHASE12_GOLD_PATH):
            errors.append("Phase 12 manifest gold_sha256 mismatch")
        if manifest.context_config_sha256 != sha256_file(CASE_CONTEXT_CONFIG_PATH):
            errors.append("Phase 12 manifest context_config_sha256 mismatch")
        expected_manifest_counts = {
            "fixture_count": len(gold.fixtures),
            "dev_fixture_count": counts["dev"],
            "negative_fixture_count": counts["negative"],
            "sealed_fixture_count": counts["sealed"],
        }
        for field, expected in expected_manifest_counts.items():
            if getattr(manifest, field) != expected:
                errors.append(f"Phase 12 manifest count mismatch: {field}")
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
            errors.append("Phase 12 normalized sealed question overlap")
        try:
            scan_phase12_gold_literals(gold)
        except RetrievalAgentError as error:
            errors.append(str(error))

    if errors:
        raise RetrievalAgentError("; ".join(errors))


def _as_plain_parties(value: Any) -> list[dict[str, Any]]:
    return [Party.model_validate(row).model_dump(mode="json") for row in (value or [])]


def _as_plain_timeline(value: Any) -> list[dict[str, Any]]:
    return [
        TimelineEvent.model_validate(row).model_dump(mode="json")
        for row in (value or [])
    ]


def _evaluate_one_12(
    runtime: CaseContextExtractionRuntime,
    fixture: Phase12GoldFixture,
    *,
    cache_mode: str,
) -> dict[str, Any]:
    graph = build_phase12_case_file_graph(
        runtime,
        checkpointer=InMemorySaver(),
        cache_mode=cache_mode,
    )
    state = Phase12CaseState(
        case_id=fixture.fixture_id,
        question=fixture.question,
        domain="lao_dong",
        consultation_date=fixture.consultation_date,
        loai_yeu_cau=fixture.expected_loai_yeu_cau,
    )
    result = graph.invoke(
        state,
        config={"configurable": {"thread_id": fixture.fixture_id}},
    )

    actual_parties = _as_plain_parties(result.get("parties"))
    actual_timeline = _as_plain_timeline(result.get("timeline"))
    actual_party_roles = [row["role"] for row in actual_parties]
    actual_user_party_roles = [row["role"] for row in actual_parties if row["la_user"]]
    actual_timeline_dates = [row["date"] for row in actual_timeline]
    normalized_narrative = _normalized_literal(fixture.question)
    source_grounded_ok = all(
        _normalized_literal(row["mo_ta"]) in normalized_narrative
        for row in actual_parties
    ) and all(
        _normalized_literal(row["event"]) in normalized_narrative
        for row in actual_timeline
    )
    party_anchors_ok = all(
        any(
            row["role"] == role
            and all(
                _normalized_literal(anchor) in _normalized_literal(row["mo_ta"])
                for anchor in anchors
            )
            for row in actual_parties
        )
        for role, anchors in fixture.expected_party_anchors.items()
    )
    timeline_anchors_ok = all(
        any(
            _normalized_literal(anchor) in _normalized_literal(row["event"])
            for row in actual_timeline
        )
        for anchor in fixture.required_timeline_anchors
    )
    context_text = _normalized_literal(
        " ".join(
            [row["mo_ta"] for row in actual_parties]
            + [row["event"] for row in actual_timeline]
        )
    )
    actual_dates = AsOfDates.model_validate(result.get("as_of_dates")).model_dump(
        mode="json"
    )
    expected_dates = fixture.expected_as_of_dates.model_dump(mode="json")
    actual_question = result.get("question_of_user")
    question_ok = (
        actual_question == fixture.expected_question_of_user
        if fixture.expected_question_of_user is not None
        else bool(actual_question) and actual_question == result.get("question")
    )
    actual_dated_values = [
        value for value in actual_timeline_dates if value is not None
    ]
    timeline_count_ok = (
        len(actual_timeline) >= fixture.minimum_timeline_events
        and (
            fixture.maximum_timeline_events is None
            or len(actual_timeline) <= fixture.maximum_timeline_events
        )
    )
    timeline_dates_ok = (
        set(fixture.required_timeline_dates).issubset(actual_dated_values)
        and set(actual_dated_values).issubset(fixture.allowed_timeline_dates)
    )
    checks = {
        "loai_yeu_cau_ok": (
            result.get("loai_yeu_cau") == fixture.expected_loai_yeu_cau
        ),
        "narrative_raw_ok": result.get("narrative_raw") == fixture.question,
        "question_of_user_ok": question_ok,
        "party_roles_ok": sorted(actual_party_roles)
        == sorted(fixture.expected_party_roles),
        "user_party_roles_ok": (
            sorted(actual_user_party_roles)
            == sorted(fixture.expected_user_party_roles)
        ),
        "source_grounded_ok": source_grounded_ok,
        "party_anchors_ok": party_anchors_ok,
        "timeline_count_ok": timeline_count_ok,
        "timeline_dates_ok": timeline_dates_ok,
        "timeline_anchors_ok": timeline_anchors_ok,
        "forbidden_context_absent": all(
            _normalized_literal(term) not in context_text
            for term in fixture.forbidden_context_terms
        ),
        "as_of_dates_ok": actual_dates == expected_dates,
        "as_of_date_ok": result.get("as_of_date") == fixture.expected_as_of_date,
        "intake_ready_ok": (
            result.get("intake_ready") == fixture.expected_intake_ready
        ),
        "intake_errors_ok": (
            (result.get("intake_errors") or []) == fixture.expected_intake_errors
        ),
    }
    return {
        "fixture_id": fixture.fixture_id,
        "split": fixture.split,
        "expected_loai_yeu_cau": fixture.expected_loai_yeu_cau,
        "actual_loai_yeu_cau": result.get("loai_yeu_cau"),
        "actual_narrative_raw": result.get("narrative_raw"),
        "expected_question_of_user": fixture.expected_question_of_user,
        "actual_question_of_user": actual_question,
        "expected_party_roles": fixture.expected_party_roles,
        "expected_user_party_roles": fixture.expected_user_party_roles,
        "expected_party_anchors": fixture.expected_party_anchors,
        "actual_parties": actual_parties,
        "actual_party_roles": actual_party_roles,
        "actual_user_party_roles": actual_user_party_roles,
        "minimum_timeline_events": fixture.minimum_timeline_events,
        "maximum_timeline_events": fixture.maximum_timeline_events,
        "required_timeline_dates": fixture.required_timeline_dates,
        "allowed_timeline_dates": fixture.allowed_timeline_dates,
        "required_timeline_anchors": fixture.required_timeline_anchors,
        "actual_timeline": actual_timeline,
        "actual_timeline_dates": actual_timeline_dates,
        "forbidden_context_terms": fixture.forbidden_context_terms,
        "expected_as_of_dates": expected_dates,
        "actual_as_of_dates": actual_dates,
        "expected_as_of_date": fixture.expected_as_of_date,
        "actual_as_of_date": result.get("as_of_date"),
        "expected_intake_ready": fixture.expected_intake_ready,
        "actual_intake_ready": result.get("intake_ready"),
        "expected_intake_errors": fixture.expected_intake_errors,
        "actual_intake_errors": result.get("intake_errors") or [],
        **checks,
        "passed": all(checks.values()),
    }


def _accuracy(rows: list[dict[str, Any]]) -> float:
    return sum(bool(row["passed"]) for row in rows) / len(rows) if rows else 0.0


def evaluate_split_12(
    runtime: CaseContextExtractionRuntime,
    split: FixtureSplit,
    *,
    cache_mode: str = "read_write",
    persist: bool = True,
    fixtures: list[Phase12GoldFixture] | None = None,
) -> dict[str, Any]:
    source = fixtures if fixtures is not None else load_phase12_gold().fixtures
    split_fixtures = [row for row in source if row.split == split]
    input_contract = _report_input_contract_12(
        runtime,
        split,
        fixtures=split_fixtures,
    )
    results = [
        _evaluate_one_12(runtime, row, cache_mode=cache_mode)
        for row in split_fixtures
    ]
    metrics = {"accuracy": _accuracy(results)}
    report = {
        "schema_version": "1.0",
        "generated_at": utc_now_iso(),
        "evaluation_scope": "phase12_component_only",
        "split": split,
        "cache_mode": cache_mode,
        "input_contract": input_contract,
        "fixture_count": len(results),
        "status": "PASS" if metrics["accuracy"] == 1.0 else "FAIL",
        "metrics": metrics,
        "results": results,
    }
    if persist:
        write_json(_REPORT_PATHS_12[split], report)
    return report


def evaluate_fresh_stability_12(
    runtime: CaseContextExtractionRuntime,
    *,
    runs: int = 3,
) -> dict[str, Any]:
    if runs != 3:
        raise RetrievalAgentError("Phase 12 requires exactly three fresh runs")
    dev_fixtures = [row for row in load_phase12_gold().fixtures if row.split == "dev"]
    reports = [
        evaluate_split_12(
            runtime,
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
                "actual_question_of_user": row["actual_question_of_user"],
                "actual_parties": row["actual_parties"],
                "actual_timeline": row["actual_timeline"],
                "actual_as_of_dates": row["actual_as_of_dates"],
                "actual_as_of_date": row["actual_as_of_date"],
                "actual_intake_ready": row["actual_intake_ready"],
                "actual_intake_errors": row["actual_intake_errors"],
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
        "evaluation_scope": "phase12_component_only",
        "fresh_inference_runs": runs,
        "input_contract": input_contracts[0],
        "input_contract_stable": contract_stable,
        "run_passes": run_passes,
        "signature_sha256": [canonical_json_hash(row) for row in signatures],
        "fresh_stability": stability,
        "status": "PASS" if stability == 1.0 else "FAIL",
    }
    write_json(STABILITY_REPORT_PATH_12, report)
    return report


def evaluate_phase11_regression_12() -> dict[str, Any]:
    """Replay frozen Phase 11 caches once and persist a stronger signature."""

    from legal_poc.intake_classifier import IntakeClassifierRuntime
    from legal_poc.intake_eval import evaluate_split_11
    from legal_poc.narrative_fact_extractor import NarrativeFactExtractionRuntime
    from legal_poc.question_rewriter import QuestionRewriteRuntime
    from legal_poc.specialist_lao_dong import SpecialistRuntime

    upstream = _validate_upstream_phase11_contract_12(load_phase12_config())
    intake_runtime = IntakeClassifierRuntime()
    extractor_runtime = NarrativeFactExtractionRuntime()
    rewriter_runtime = QuestionRewriteRuntime()

    def signature(rows: list[dict[str, Any]]) -> list[tuple[Any, ...]]:
        return [
            (
                row["fixture_id"],
                row["actual_loai_yeu_cau"],
                row["actual_narrative_raw"],
                row["actual_question"],
                canonical_json_hash(row["actual_facts"]),
                tuple(row["actual_owner_ids"] or []),
                row["actual_status"],
                tuple(row["actual_verdict_trace"]),
                row["actual_abstention_reason"],
            )
            for row in rows
        ]

    split_results: dict[str, dict[str, Any]] = {}
    with SpecialistRuntime(numeric_calculator_enabled=True) as specialist_runtime:
        for split in ("negative", "dev", "sealed"):
            expected_path = PHASE11_DIR / f"{split}_report.json"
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
            expected_signature = signature(expected["results"])
            actual_signature = signature(replayed["results"])
            split_results[split] = {
                "schema_version": "1.0",
                "split": split,
                "status": (
                    "PASS" if expected_signature == actual_signature else "FAIL"
                ),
                "expected_signature_sha256": canonical_json_hash(
                    expected_signature
                ),
                "actual_signature_sha256": canonical_json_hash(actual_signature),
                "fixture_count": len(actual_signature),
            }
    report = {
        "schema_version": "1.0",
        "generated_at": utc_now_iso(),
        "signature_fields": [
            "fixture_id",
            "actual_loai_yeu_cau",
            "actual_narrative_raw",
            "actual_question",
            "actual_facts_sha256",
            "actual_owner_ids",
            "actual_status",
            "actual_verdict_trace",
            "actual_abstention_reason",
        ],
        "upstream_contract": upstream,
        "splits": split_results,
        "status": (
            "PASS"
            if all(row["status"] == "PASS" for row in split_results.values())
            else "FAIL"
        ),
    }
    write_json(PHASE11_REGRESSION_REPORT_PATH_12, report)
    return report


def _validate_phase11_regression_report_12() -> dict[str, Any]:
    if not PHASE11_REGRESSION_REPORT_PATH_12.is_file():
        raise RetrievalAgentError("Phase 11 regression report is missing")
    report = load_json(PHASE11_REGRESSION_REPORT_PATH_12)
    expected_upstream = _validate_upstream_phase11_contract_12(
        load_phase12_config()
    )
    if report.get("status") != "PASS":
        raise RetrievalAgentError("Phase 11 regression report did not pass")
    if report.get("upstream_contract") != expected_upstream:
        raise RetrievalAgentError("Phase 11 regression input contract drift")
    splits = report.get("splits", {})
    if set(splits) != {"negative", "dev", "sealed"}:
        raise RetrievalAgentError("Phase 11 regression split inventory mismatch")
    for split, result in splits.items():
        if (
            result.get("split") != split
            or result.get("status") != "PASS"
            or result.get("expected_signature_sha256")
            != result.get("actual_signature_sha256")
        ):
            raise RetrievalAgentError(f"Phase 11 regression failed: {split}")
    return report


def _frozen_paths_12() -> dict[str, Path]:
    return {
        "phase11_run": PHASE11_RUN_PATH,
        "phase11_dev_freeze": PHASE11_DEV_FREEZE_PATH,
        "phase12_context_config": CASE_CONTEXT_CONFIG_PATH,
        "phase12_gold": PHASE12_GOLD_PATH,
        "phase12_gold_manifest": PHASE12_GOLD_MANIFEST_PATH,
        "phase12_models_source": (
            PROJECT_ROOT / "poc" / "src" / "legal_poc" / "case_file_models.py"
        ),
        "phase12_extractor_source": (
            PROJECT_ROOT
            / "poc"
            / "src"
            / "legal_poc"
            / "case_context_extractor.py"
        ),
        "phase12_graph_source": (
            PROJECT_ROOT / "poc" / "src" / "legal_poc" / "intake_graph_phase12.py"
        ),
        "phase12_eval_source": (
            PROJECT_ROOT / "poc" / "src" / "legal_poc" / "case_file_eval.py"
        ),
        "phase12_llm_backend_source": (
            PROJECT_ROOT / "poc" / "src" / "legal_poc" / "llm_backend.py"
        ),
        "phase12_entrypoint_source": (
            PROJECT_ROOT / "poc" / "scripts" / "29_phase12_case_context.py"
        ),
        "phase12_extractor_test": (
            PROJECT_ROOT / "tests" / "poc" / "test_case_context_extractor.py"
        ),
        "phase12_graph_test": (
            PROJECT_ROOT / "tests" / "poc" / "test_intake_graph_phase12.py"
        ),
        "phase12_eval_test": (
            PROJECT_ROOT / "tests" / "poc" / "test_case_file_eval_phase12.py"
        ),
        "phase11_models_unchanged": (
            PROJECT_ROOT / "poc" / "src" / "legal_poc" / "intake_models.py"
        ),
        "phase11_eval_unchanged": (
            PROJECT_ROOT / "poc" / "src" / "legal_poc" / "intake_eval.py"
        ),
        "phase11_graph_unchanged": (
            PROJECT_ROOT / "poc" / "src" / "legal_poc" / "intake_graph_phase11.py"
        ),
        "phase11_rewriter_unchanged": (
            PROJECT_ROOT / "poc" / "src" / "legal_poc" / "question_rewriter.py"
        ),
        "phase10_extractor_unchanged": (
            PROJECT_ROOT
            / "poc"
            / "src"
            / "legal_poc"
            / "narrative_fact_extractor.py"
        ),
        "phase9_classifier_unchanged": (
            PROJECT_ROOT / "poc" / "src" / "legal_poc" / "intake_classifier.py"
        ),
        "base_intake_graph_unchanged": (
            PROJECT_ROOT / "poc" / "src" / "legal_poc" / "intake_graph.py"
        ),
        "pyproject": PROJECT_ROOT / "pyproject.toml",
        "uv_lock": PROJECT_ROOT / "uv.lock",
        "negative_report": NEGATIVE_REPORT_PATH_12,
        "dev_report": DEV_REPORT_PATH_12,
        "fresh_stability_report": STABILITY_REPORT_PATH_12,
        "phase11_regression_report": PHASE11_REGRESSION_REPORT_PATH_12,
        "negative_replay_report": REPLAY_REPORT_PATHS_12["negative"],
        "dev_replay_report": REPLAY_REPORT_PATHS_12["dev"],
    }


def _require_pass(path: Path) -> dict[str, Any]:
    if not path.is_file():
        raise RetrievalAgentError(f"Required report is missing: {path}")
    report = load_json(path)
    if report.get("status") != "PASS":
        raise RetrievalAgentError(f"Required report did not pass: {path}")
    for split, report_path in _REPORT_PATHS_12.items():
        if path == report_path:
            _validate_report_input_contract_12(report, split)
            break
    if path == STABILITY_REPORT_PATH_12:
        _validate_report_input_contract_12(report, "dev")
        if (
            report.get("fresh_inference_runs") != 3
            or report.get("input_contract_stable") is not True
            or len(report.get("signature_sha256", [])) != 3
        ):
            raise RetrievalAgentError("Phase 12 fresh-stability report is incomplete")
    return report


def freeze_dev_12() -> dict[str, Any]:
    if SEALED_STATE_PATH_12.is_file() or SEALED_REPORT_PATH_12.is_file():
        raise RetrievalAgentError(
            "Cannot create or replace a Phase 12 freeze after sealed use"
        )
    if DEV_FREEZE_PATH_12.is_file():
        return _validate_freeze_12()
    config = load_phase12_config()
    validate_phase12_contracts(config)
    _require_pass(NEGATIVE_REPORT_PATH_12)
    _require_pass(DEV_REPORT_PATH_12)
    _require_pass(STABILITY_REPORT_PATH_12)
    _validate_phase11_regression_report_12()
    _validate_replay_report_12("negative")
    _validate_replay_report_12("dev")
    frozen_files = _frozen_paths_12()
    missing = [name for name, path in frozen_files.items() if not path.is_file()]
    if missing:
        raise RetrievalAgentError(f"Phase 12 frozen artifacts missing: {missing}")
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
    write_json(DEV_FREEZE_PATH_12, payload)
    return payload


def _validate_freeze_12() -> dict[str, Any]:
    if not DEV_FREEZE_PATH_12.is_file():
        raise RetrievalAgentError("Phase 12 dev freeze is missing")
    freeze = load_json(DEV_FREEZE_PATH_12)
    if freeze.get("state") != "FROZEN_FOR_SEALED":
        raise RetrievalAgentError("Phase 12 dev freeze state is invalid")
    expected = freeze.get("freeze_sha256")
    payload = {key: value for key, value in freeze.items() if key != "freeze_sha256"}
    if expected != canonical_json_hash(payload):
        raise RetrievalAgentError("Phase 12 dev freeze hash mismatch")
    paths = _frozen_paths_12()
    if set(freeze.get("frozen_sha256", {})) != set(paths):
        raise RetrievalAgentError("Phase 12 frozen artifact inventory mismatch")
    for name, path in paths.items():
        if freeze["frozen_sha256"].get(name) != sha256_file(path):
            raise RetrievalAgentError(f"Phase 12 frozen artifact drift: {name}")
    return freeze


def execute_sealed_once_12(
    runtime: CaseContextExtractionRuntime,
    *,
    confirmed: bool,
) -> dict[str, Any]:
    if SEALED_STATE_PATH_12.is_file():
        state = load_json(SEALED_STATE_PATH_12)
        if state.get("execution_count") != 1:
            raise RetrievalAgentError("Phase 12 sealed ledger is invalid")
        if state.get("state") == "COMPLETED" and SEALED_REPORT_PATH_12.is_file():
            freeze = _validate_freeze_12()
            report = load_json(SEALED_REPORT_PATH_12)
            _validate_report_input_contract_12(report, "sealed")
            gold = load_phase12_gold()
            if (
                state.get("freeze_contract_sha256") != freeze["freeze_sha256"]
                or state.get("sealed_report_sha256")
                != sha256_file(SEALED_REPORT_PATH_12)
                or state.get("fixture_set_version") != gold.fixture_set_version
                or state.get("gold_sha256") != sha256_file(PHASE12_GOLD_PATH)
                or state.get("sealed_status") != report.get("status")
            ):
                raise RetrievalAgentError("Phase 12 completed sealed ledger drift")
            return report
        raise RetrievalAgentError(
            "Phase 12 sealed execution was already consumed but did not complete"
        )
    if not confirmed:
        raise RetrievalAgentError("Sealed execution requires --confirm-sealed")
    freeze = _validate_freeze_12()
    attestation = runtime.official_attestation()
    gold = load_phase12_gold()
    state = {
        "schema_version": "1.0",
        "state": "RUNNING",
        "started_at": utc_now_iso(),
        "execution_count": 1,
        "execution_limit": 1,
        "dev_freeze_sha256": sha256_file(DEV_FREEZE_PATH_12),
        "freeze_contract_sha256": freeze["freeze_sha256"],
        "fixture_set_version": gold.fixture_set_version,
        "gold_sha256": sha256_file(PHASE12_GOLD_PATH),
        "context_config_sha256": sha256_file(CASE_CONTEXT_CONFIG_PATH),
        "runtime_attestation": attestation,
        "sealed_used_for_tuning": False,
    }
    # Consume the one-shot ledger before any sealed model/cache call.
    write_json(SEALED_STATE_PATH_12, state)
    report = evaluate_split_12(
        runtime,
        "sealed",
        cache_mode="sealed_fresh",
        persist=False,
    )
    write_json(SEALED_REPORT_PATH_12, report)
    completed = {
        **state,
        "state": "COMPLETED",
        "completed_at": utc_now_iso(),
        "sealed_report_sha256": sha256_file(SEALED_REPORT_PATH_12),
        "sealed_status": report["status"],
    }
    write_json(SEALED_STATE_PATH_12, completed)
    return report


def replay_split_12(
    runtime: CaseContextExtractionRuntime,
    split: FixtureSplit,
    *,
    persist: bool = True,
) -> dict[str, Any]:
    expected_path = _REPORT_PATHS_12[split]
    if not expected_path.is_file():
        raise RetrievalAgentError(f"Cannot replay missing {split} report")
    expected = _require_pass(expected_path)
    replayed = evaluate_split_12(
        runtime,
        split,
        cache_mode="replay",
        persist=False,
    )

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

    expected_signature = signature(expected["results"])
    actual_signature = signature(replayed["results"])
    result = {
        "schema_version": "1.0",
        "split": split,
        "status": (
            "PASS"
            if replayed["status"] == "PASS"
            and expected_signature == actual_signature
            else "FAIL"
        ),
        "input_contract": replayed["input_contract"],
        "source_report_sha256": sha256_file(expected_path),
        "expected_signature_sha256": canonical_json_hash(expected_signature),
        "actual_signature_sha256": canonical_json_hash(actual_signature),
        "fixture_count": len(actual_signature),
    }
    if persist:
        write_json(REPLAY_REPORT_PATHS_12[split], result)
    return result


def _validate_replay_report_12(split: FixtureSplit) -> dict[str, Any]:
    path = REPLAY_REPORT_PATHS_12[split]
    if not path.is_file():
        raise RetrievalAgentError(f"Phase 12 {split} replay report is missing")
    report = load_json(path)
    _validate_report_input_contract_12(report, split)
    if (
        report.get("status") != "PASS"
        or report.get("expected_signature_sha256")
        != report.get("actual_signature_sha256")
        or report.get("source_report_sha256")
        != sha256_file(_REPORT_PATHS_12[split])
    ):
        raise RetrievalAgentError(f"Phase 12 {split} replay report is invalid")
    return report


def finalize_phase12() -> dict[str, Any]:
    freeze = _validate_freeze_12()
    phase11_regression = _validate_phase11_regression_report_12()
    negative = _require_pass(NEGATIVE_REPORT_PATH_12)
    dev = _require_pass(DEV_REPORT_PATH_12)
    stability = _require_pass(STABILITY_REPORT_PATH_12)
    if not SEALED_REPORT_PATH_12.is_file() or not SEALED_STATE_PATH_12.is_file():
        raise RetrievalAgentError("Phase 12 sealed artifacts are missing")
    sealed = load_json(SEALED_REPORT_PATH_12)
    _validate_report_input_contract_12(sealed, "sealed")
    sealed_state = load_json(SEALED_STATE_PATH_12)
    if sealed_state.get("freeze_contract_sha256") != freeze.get("freeze_sha256"):
        raise RetrievalAgentError("Phase 12 sealed ledger freeze reference mismatch")
    if sealed_state.get("sealed_report_sha256") != sha256_file(
        SEALED_REPORT_PATH_12
    ):
        raise RetrievalAgentError("Phase 12 sealed report hash mismatch")
    replay_reports = {
        split: _validate_replay_report_12(split)
        for split in ("negative", "dev", "sealed")
    }
    if (
        sealed_state.get("runtime_attestation")
        != sealed.get("input_contract", {}).get("runtime_attestation")
    ):
        raise RetrievalAgentError("Phase 12 sealed runtime attestation mismatch")
    gates = {
        "phase11_frozen_regression": phase11_regression["status"] == "PASS",
        "negative_safety": negative["metrics"]["accuracy"] == 1.0,
        "dev": dev["metrics"]["accuracy"] == 1.0,
        "fresh_stability": stability["fresh_stability"] == 1.0,
        "sealed": sealed["metrics"]["accuracy"] == 1.0,
        "sealed_execution_once": (
            sealed_state.get("execution_count") == 1
            and sealed_state.get("state") == "COMPLETED"
        ),
        "sealed_not_used_for_tuning": (
            sealed_state.get("sealed_used_for_tuning") is False
        ),
        "replay_negative": replay_reports["negative"]["status"] == "PASS",
        "replay_dev": replay_reports["dev"]["status"] == "PASS",
        "replay_sealed": replay_reports["sealed"]["status"] == "PASS",
    }
    passed = all(gates.values())
    result = {
        "schema_version": "1.0",
        "generated_at": utc_now_iso(),
        "evaluation_scope": "phase12_component_only",
        "status": (
            "GO_NEXT_CASE_FILE_CONTEXT_EXTENSION"
            if passed
            else "NO_GO_CASE_FILE_CONTEXT_EXTENSION"
        ),
        "claim_ceiling": (
            "TECHNICAL_PASS_FOR_CASE_FILE_CONTEXT_ON_BOUNDED_INTAKE"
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
                NEGATIVE_REPORT_PATH_12,
                DEV_REPORT_PATH_12,
                STABILITY_REPORT_PATH_12,
                DEV_FREEZE_PATH_12,
                SEALED_STATE_PATH_12,
                SEALED_REPORT_PATH_12,
                PHASE11_REGRESSION_REPORT_PATH_12,
                REPLAY_REPORT_PATHS_12["negative"],
                REPLAY_REPORT_PATHS_12["dev"],
                REPLAY_REPORT_PATHS_12["sealed"],
            )
        },
    }
    result["run_sha256"] = canonical_json_hash(result)
    write_json(FINAL_REPORT_PATH_12, result)
    return result
