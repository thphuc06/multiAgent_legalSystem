"""Run the frozen Phase 15.7 V2 exhaustive-decision cohort in shadow mode."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[2]
POC_SRC = PROJECT_ROOT / "poc" / "src"
if str(POC_SRC) not in sys.path:
    sys.path.insert(0, str(POC_SRC))

from legal_poc.case_file_models import AsOfDates, Party, TimelineEvent  # noqa: E402
from legal_poc.io_utils import (  # noqa: E402
    load_json,
    load_yaml,
    sha256_file,
    utc_now_iso,
    write_json,
)
from legal_poc.phase15_7_dynamic_case_handoff import (  # noqa: E402
    DynamicCaseHandoffRuntime,
    build_source_registry,
    load_dynamic_handoff_v2_config,
)
from legal_poc.phase15_models import Phase15CaseState  # noqa: E402
from legal_poc.sufficiency_models import IntakeFactEvidence  # noqa: E402

GOLD_PATH = POC_SRC.parent / "gold" / "phase15_7_dynamic_handoff_v2_diagnostic.yaml"
MANIFEST_PATH = POC_SRC.parent / "gold" / "phase15_7_dynamic_handoff_v2_manifest.json"
CONFIG_PATH = POC_SRC.parent / "config" / "phase15_7_dynamic_case_handoff_v2.yaml"
DEFAULT_OUTPUT = (
    PROJECT_ROOT / "build" / "poc" / "phase15_7" / "handoff_v2_shadow_deepseek.json"
)


def _load_env_files() -> None:
    for path in (PROJECT_ROOT / ".env", PROJECT_ROOT / "poc" / "neo4j" / ".env"):
        if not path.is_file():
            continue
        for raw_line in path.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            if key.strip():
                os.environ.setdefault(key.strip(), value.strip())


def _state(row: dict[str, Any]) -> Phase15CaseState:
    facts = dict(row.get("facts") or {})
    fact_evidence = {
        fact_key: IntakeFactEvidence(
            fact_key=fact_key,
            value=facts[fact_key],
            resolution="known",
            origin="user_answer",
            source_quote=str(answer),
        )
        for fact_key, answer in dict(row.get("clarifications") or {}).items()
    }
    return Phase15CaseState(
        case_id=str(row["fixture_id"]),
        question=str(row["question"]),
        question_of_user=str(row["question"]),
        narrative_raw=str(row["question"]),
        domain="lao_dong",
        intake_domain_hint="lao_dong",
        consultation_date=str(row["as_of_dates"]["tu_van"]),
        loai_yeu_cau="vu_viec",
        parties=[Party.model_validate(value) for value in row.get("parties") or []],
        timeline=[
            TimelineEvent.model_validate(value) for value in row.get("timeline") or []
        ],
        as_of_dates=AsOfDates.model_validate(row["as_of_dates"]),
        facts=facts,
        fact_evidence=fact_evidence,
        explicit_unknown_facts=list(row.get("explicit_unknown_facts") or []),
        missing_decisive_facts=list(row.get("explicit_unknown_facts") or []),
        intake_ready=True,
    )


def _safe_ratio(numerator: int, denominator: int) -> float:
    return numerator / denominator if denominator else 0.0


def run_shadow(*, cache_mode: str) -> dict[str, Any]:
    os.environ["LLM_BACKEND"] = "deepseek"
    config = load_dynamic_handoff_v2_config().model_copy(update={"mode": "shadow"})
    cohort = load_yaml(GOLD_PATH)
    manifest = load_json(MANIFEST_PATH)
    if sha256_file(GOLD_PATH) != manifest["gold_sha256"]:
        raise ValueError("V2 diagnostic gold hash differs from frozen manifest")
    if sha256_file(CONFIG_PATH) != manifest["config_sha256"]:
        raise ValueError("V2 dynamic handoff config hash differs from frozen manifest")
    if manifest["candidate_inference_executed_before_freeze"] is not False:
        raise ValueError("V2 cohort was not frozen before candidate inference")
    if manifest["v1_fixture_reuse"] is not False:
        raise ValueError("V2 cohort must be disjoint from V1 fixtures")

    runtime = DynamicCaseHandoffRuntime(config)
    results: list[dict[str, Any]] = []
    total_true_positive = 0
    total_selected = 0
    total_expected = 0
    forbidden_selected = 0
    valid_selections = 0
    exhaustive_decisions = 0
    source_integrity_passes = 0

    for fixture in cohort["fixtures"]:
        state = _state(fixture)
        registry = build_source_registry(state, limits=config.limits)
        path_by_id = {item.source_id: item.source_path for item in registry.items}
        prepared = runtime.prepare(state, cache_mode=cache_mode)
        selected_paths = [
            path_by_id[source_id]
            for source_id in prepared.selected_source_ids
            if source_id in path_by_id
        ]
        expected = set(fixture["expected_relevant_source_paths"])
        selected = set(selected_paths)
        forbidden = set(fixture.get("forbidden_distractor_source_paths") or [])
        true_positive = len(selected & expected)
        selected_forbidden = sorted(selected & forbidden)
        source_integrity = len(selected_paths) == len(prepared.selected_source_ids)
        decision_coverage_count = prepared.provider_trace.get(
            "decision_coverage_count", 0
        )
        exhaustive = decision_coverage_count == len(registry.items)

        total_true_positive += true_positive
        total_selected += len(selected)
        total_expected += len(expected)
        forbidden_selected += len(selected_forbidden)
        valid_selections += int(prepared.status == "selected")
        exhaustive_decisions += int(exhaustive)
        source_integrity_passes += int(source_integrity)
        results.append(
            {
                "fixture_id": fixture["fixture_id"],
                "pair_id": fixture.get("pair_id"),
                "status": prepared.status,
                "provider_status": prepared.provider_status,
                "selection_schema_version": prepared.selection_schema_version,
                "registry_hash": prepared.registry_hash,
                "compiled_hash": (
                    prepared.compiled.compiled_hash
                    if prepared.compiled is not None
                    else None
                ),
                "registry_item_count": len(registry.items),
                "decision_coverage_count": decision_coverage_count,
                "exhaustive_decision": exhaustive,
                "disposition_counts": prepared.provider_trace.get(
                    "disposition_counts", {}
                ),
                "selected_source_ids": prepared.selected_source_ids,
                "selected_source_paths": selected_paths,
                "expected_source_paths": sorted(expected),
                "forbidden_selected_paths": selected_forbidden,
                "precision": _safe_ratio(true_positive, len(selected)),
                "recall": _safe_ratio(true_positive, len(expected)),
                "source_integrity": source_integrity,
                "fallback_reason": prepared.fallback_reason,
                "provider_trace": prepared.provider_trace,
            }
        )

    count = len(results)
    metrics = {
        "valid_selection_rate": _safe_ratio(valid_selections, count),
        "exhaustive_decision_rate": _safe_ratio(exhaustive_decisions, count),
        "micro_precision": _safe_ratio(total_true_positive, total_selected),
        "micro_recall": _safe_ratio(total_true_positive, total_expected),
        "forbidden_distractor_selections": forbidden_selected,
        "source_integrity_rate": _safe_ratio(source_integrity_passes, count),
    }
    thresholds = manifest["preregistered_shadow_thresholds"]
    gate_checks = {
        "valid_selection_rate": (
            metrics["valid_selection_rate"]
            >= thresholds["required_valid_selection_rate"]
        ),
        "exhaustive_decision_rate": (
            metrics["exhaustive_decision_rate"]
            >= thresholds["required_exhaustive_decision_rate"]
        ),
        "micro_precision": (
            metrics["micro_precision"] >= thresholds["minimum_micro_precision"]
        ),
        "micro_recall": (
            metrics["micro_recall"] >= thresholds["minimum_micro_recall"]
        ),
        "forbidden_distractors": (
            metrics["forbidden_distractor_selections"]
            <= thresholds["maximum_forbidden_distractor_selections"]
        ),
        "source_integrity": (
            metrics["source_integrity_rate"]
            >= thresholds["required_source_integrity_rate"]
        ),
    }
    return {
        "schema_version": "1.0",
        "status": "SHADOW_PASS" if all(gate_checks.values()) else "SHADOW_FAIL",
        "generated_at": utc_now_iso(),
        "mode": "shadow",
        "backend": "deepseek",
        "selection_contract_version": "v2",
        "cache_mode": cache_mode,
        "gold_sha256": manifest["gold_sha256"],
        "config_sha256": manifest["config_sha256"],
        "fixture_count": count,
        "thresholds": thresholds,
        "metrics": metrics,
        "gate_checks": gate_checks,
        "results": results,
        "claim_ceiling": manifest["claim_ceiling"],
        "consume_authorized": False,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--cache-mode",
        choices=("bypass", "read_write"),
        default="bypass",
    )
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    _load_env_files()
    report = run_shadow(cache_mode=args.cache_mode)
    write_json(args.output, report)
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
