"""Pre-inference Phase 15.7 registry census and artifact validation."""

from __future__ import annotations

import argparse
import json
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
    DynamicHandoffSelection,
    build_source_registry,
    compile_handoff,
    load_dynamic_handoff_config,
)
from legal_poc.phase15_models import Phase15CaseState  # noqa: E402
from legal_poc.sufficiency_models import IntakeFactEvidence  # noqa: E402

GOLD_PATH = POC_SRC.parent / "gold" / "phase15_7_dynamic_handoff_diagnostic.yaml"
MANIFEST_PATH = POC_SRC.parent / "gold" / "phase15_7_dynamic_handoff_manifest.json"
DEFAULT_OUTPUT = PROJECT_ROOT / "build" / "poc" / "phase15_7" / "handoff_census.json"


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


def run_census() -> dict[str, Any]:
    config = load_dynamic_handoff_config()
    cohort = load_yaml(GOLD_PATH)
    manifest = load_json(MANIFEST_PATH)
    if sha256_file(GOLD_PATH) != manifest["gold_sha256"]:
        raise ValueError("diagnostic gold hash differs from frozen manifest")
    if sha256_file(POC_SRC.parent / "config" / "phase15_7_dynamic_case_handoff.yaml") != (
        manifest["config_sha256"]
    ):
        raise ValueError("dynamic handoff config hash differs from frozen manifest")

    rows: list[dict[str, Any]] = []
    for fixture in cohort["fixtures"]:
        registry = build_source_registry(_state(fixture), limits=config.limits)
        by_path = {item.source_path: item for item in registry.items}
        expected_paths = list(fixture["expected_relevant_source_paths"])
        missing = sorted(set(expected_paths) - set(by_path))
        if missing:
            raise ValueError(f"{fixture['fixture_id']}: unresolved expected paths {missing}")
        forbidden = set(fixture.get("forbidden_distractor_source_paths") or [])
        if forbidden & set(expected_paths):
            raise ValueError(f"{fixture['fixture_id']}: expected/forbidden path overlap")
        selection = DynamicHandoffSelection(
            schema_version="phase15_7_dynamic_case_handoff_v1",
            selected_source_ids=[by_path[path].source_id for path in expected_paths],
            selection_complete=True,
        )
        compiled = compile_handoff(selection, registry, limits=config.limits)
        registry_json = json.dumps(
            registry.model_dump(mode="json"),
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        )
        rows.append(
            {
                "fixture_id": fixture["fixture_id"],
                "registry_hash": registry.registry_hash,
                "registry_items": len(registry.items),
                "registry_chars": len(registry_json),
                "maximum_item_chars": max(len(item.value_json) for item in registry.items),
                "expected_selected_items": len(compiled.items),
                "expected_compiled_chars": len(compiled.context_json),
                "expected_compiled_hash": compiled.compiled_hash,
            }
        )

    maxima = {
        "registry_items": max(row["registry_items"] for row in rows),
        "registry_chars": max(row["registry_chars"] for row in rows),
        "item_chars": max(row["maximum_item_chars"] for row in rows),
        "selected_items": max(row["expected_selected_items"] for row in rows),
        "compiled_chars": max(row["expected_compiled_chars"] for row in rows),
    }
    limits = config.limits.model_dump(mode="json")
    return {
        "schema_version": "1.0",
        "status": "PRE_INFERENCE_CENSUS_PASS",
        "generated_at": utc_now_iso(),
        "candidate_inference_executed": False,
        "gold_sha256": manifest["gold_sha256"],
        "config_sha256": manifest["config_sha256"],
        "fixture_count": len(rows),
        "configured_limits": limits,
        "observed_maxima": maxima,
        "all_within_limits": (
            maxima["registry_items"] <= limits["max_registry_items"]
            and maxima["registry_chars"] <= limits["max_registry_chars"]
            and maxima["item_chars"] <= limits["max_item_chars"]
            and maxima["selected_items"] <= limits["max_selected_items"]
            and maxima["compiled_chars"] <= limits["max_compiled_chars"]
        ),
        "fixtures": rows,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    result = run_census()
    if not result["all_within_limits"]:
        raise SystemExit("configured limits do not cover the frozen diagnostic cohort")
    write_json(args.output, result)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
