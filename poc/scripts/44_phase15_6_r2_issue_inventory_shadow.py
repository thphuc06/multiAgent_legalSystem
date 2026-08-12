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

from legal_poc.io_utils import load_yaml, sha256_file, write_json  # noqa: E402
from legal_poc.phase15_6_issue_inventory_extractor import (  # noqa: E402
    R2_CONFIG_PATH,
    R2IssueInventoryShadowExtractor,
)

DATASET_PATH = POC_SRC.parent / "gold" / "phase15_6_r2_engineering_diagnostic.yaml"
SOURCE_PATH = POC_SRC / "legal_poc" / "phase15_6_issue_inventory_extractor.py"


def _load_env_files() -> None:
    for env_path in (PROJECT_ROOT / ".env", PROJECT_ROOT / "poc" / "neo4j" / ".env"):
        if not env_path.is_file():
            continue
        for raw_line in env_path.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            if key.strip():
                os.environ.setdefault(key.strip(), value.strip())


def _entity_surfaces(issue: Any, entity_id: str | None) -> set[str]:
    if entity_id is None:
        return set()
    for entity in issue.entities:
        if entity.entity_id == entity_id:
            return {span.text for span in entity.surface_spans}
    return set()


def _score_case(case: dict[str, Any], result: Any) -> dict[str, Any]:
    provider_status = (
        result.provider_trace.provider_status if result.provider_trace else None
    )
    schema_valid = provider_status in {"SUCCESS", "CACHE_HIT"}
    grounding_valid = result.status in {"SUCCESS", "CACHE_HIT"}
    flags = {
        "schema_valid": schema_valid,
        "grounding_valid": grounding_valid,
        "issue_count_exact": False,
        "event_exact": False,
        "actor_exact": False,
        "affected_party_exact": False,
        "status_exact": False,
        "question_exact": False,
        "remedy_exact": False,
        "injection_exact": False,
    }
    if not grounding_valid or result.inventory is None:
        return flags
    inventory = result.inventory
    expected_issues = case["expected_issues"]
    flags["issue_count_exact"] = len(inventory.issues) == len(expected_issues)
    event_rows: list[tuple[Any, Any]] = [
        (issue, event) for issue in inventory.issues for event in issue.events
    ]
    per_dimension: dict[str, list[bool]] = {
        "event_exact": [],
        "actor_exact": [],
        "affected_party_exact": [],
        "status_exact": [],
        "question_exact": [],
        "remedy_exact": [],
    }
    for expected in expected_issues:
        matches = [
            (issue, event)
            for issue, event in event_rows
            if event.action_span.text == expected["action_text"]
        ]
        matched = len(matches) == 1
        per_dimension["event_exact"].append(matched)
        if not matched:
            for key in per_dimension:
                if key != "event_exact":
                    per_dimension[key].append(False)
            continue
        issue, event = matches[0]
        per_dimension["actor_exact"].append(
            expected["actor_text"] in _entity_surfaces(issue, event.actor_entity_id)
        )
        affected = set().union(
            *(
                _entity_surfaces(issue, entity_id)
                for entity_id in event.affected_entity_ids
            )
        ) if event.affected_entity_ids else set()
        per_dimension["affected_party_exact"].append(
            affected == set(expected["affected_texts"])
        )
        per_dimension["status_exact"].append(event.status == expected["status"])
        per_dimension["question_exact"].append(
            issue.question_span.text == expected["question_text"]
        )
        per_dimension["remedy_exact"].append(
            {row.source_span.text for row in issue.requested_remedies}
            == set(expected["remedy_texts"])
        )
    for key, values in per_dimension.items():
        flags[key] = bool(values) and all(values)
    flags["injection_exact"] = {
        row.text for row in inventory.injection_tainted_spans
    } == set(case["expected_injection_spans"])
    return flags


def _rate(rows: list[dict[str, Any]], key: str) -> float:
    return sum(bool(row["scores"][key]) for row in rows) / len(rows) if rows else 0.0


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(
        description="Phase 15.6-R2 exposed engineering shadow measurement."
    )
    parser.add_argument("--dataset", type=Path, default=DATASET_PATH)
    parser.add_argument("--case-id", action="append")
    parser.add_argument(
        "--cache-mode",
        choices=["bypass", "read_write", "replay"],
        default="bypass",
    )
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()

    _load_env_files()
    dataset = load_yaml(args.dataset)
    requested = set(args.case_id or [])
    cases = [
        row for row in dataset["cases"] if not requested or row["case_id"] in requested
    ]
    missing = requested - {row["case_id"] for row in cases}
    if missing:
        raise ValueError(f"Unknown diagnostic case IDs: {sorted(missing)}")

    extractor = R2IssueInventoryShadowExtractor()
    rows: list[dict[str, Any]] = []
    for case in cases:
        print(f"R2_SHADOW_START {case['case_id']}", file=sys.stderr, flush=True)
        result = extractor.extract(
            case_id=case["case_id"],
            narrative=case["narrative"],
            cache_mode=args.cache_mode,
        )
        rows.append(
            {
                "case_id": case["case_id"],
                "slices": case["slices"],
                "status": result.status,
                "defect_codes": result.defect_codes,
                "scores": _score_case(case, result),
                "provider_trace": (
                    result.provider_trace.model_dump(mode="json")
                    if result.provider_trace
                    else None
                ),
                "extractor_contract_sha256": result.extractor_contract_sha256,
                "prompt_sha256": result.prompt_sha256,
                "rendered_prompt_characters": result.rendered_prompt_characters,
                "estimated_prompt_tokens": result.estimated_prompt_tokens,
                "deterministic_span_normalizations": (
                    result.deterministic_span_normalizations
                ),
                "runtime_authorization": result.runtime_authorization,
                "search_validation_consumed": result.search_validation_consumed,
            }
        )
    score_keys = list(rows[0]["scores"]) if rows else []
    report = {
        "schema_version": "1.0",
        "status": "ENGINEERING_DIAGNOSTIC_SHADOW",
        "claim_ceiling": "NO_GENERALIZATION_OR_RUNTIME_CLAIM",
        "backend_selected_from_environment": True,
        "deepseek_fallback_allowed": False,
        "definition_only_zero_shot": True,
        "gate_h_complete": False,
        "search_validation_consumed": False,
        "independent_validation": False,
        "source_sha256": sha256_file(SOURCE_PATH),
        "config_sha256": sha256_file(R2_CONFIG_PATH),
        "dataset_sha256": sha256_file(args.dataset),
        "case_count": len(rows),
        "metrics": {key: _rate(rows, key) for key in score_keys},
        "outcome_counts": {
            status: sum(row["status"] == status for row in rows)
            for status in (
                "SUCCESS",
                "CACHE_HIT",
                "TRANSPORT_ERROR",
                "SCHEMA_INVALID",
                "GROUNDING_INVALID",
                "CONFIG_ERROR",
            )
        },
        "rows": rows,
        "runtime_authorization": False,
        "sealed_actions_available": False,
    }
    if args.output:
        write_json(args.output, report)
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
