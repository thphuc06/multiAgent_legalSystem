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
from legal_poc.phase15_6_code_owned_graph_extractor import (  # noqa: E402
    CODE_OWNED_CONFIG_PATH,
    CodeOwnedGraphShadowExtractor,
)

DATASET_PATH = POC_SRC.parent / "gold" / "phase15_6_r2_engineering_diagnostic.yaml"
SOURCE_PATH = POC_SRC / "legal_poc" / "phase15_6_code_owned_graph_extractor.py"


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


def _all_anchors_present(expected: set[str], actual: set[str]) -> bool:
    return all(any(anchor in span for span in actual) for anchor in expected)


def _score_case(case: dict[str, Any], result: Any) -> dict[str, bool]:
    traces = result.provider_traces
    spot_traces = [row for row in traces if row.stage == "spot"]
    association_traces = [row for row in traces if row.stage == "associate"]
    flags = {
        "spot_schema_valid": bool(spot_traces)
        and all(row.provider_status in {"SUCCESS", "CACHE_HIT"} for row in spot_traces),
        "association_schema_valid": bool(association_traces)
        and all(
            row.provider_status in {"SUCCESS", "CACHE_HIT"}
            for row in association_traces
        ),
        "grounding_valid": result.status in {"SUCCESS", "CACHE_HIT"},
        "issue_count_exact": False,
        "event_exact": False,
        "event_anchor_match": False,
        "actor_exact": False,
        "affected_party_exact": False,
        "affected_party_membership": False,
        "status_exact": False,
        "question_exact": False,
        "question_anchor_match": False,
        "remedy_exact": False,
        "remedy_anchor_match": False,
        "injection_exact": False,
    }
    if not flags["grounding_valid"] or result.inventory is None:
        return flags
    inventory = result.inventory
    expected_issues = case["expected_issues"]
    flags["issue_count_exact"] = len(inventory.issues) == len(expected_issues)
    event_rows = [(issue, event) for issue in inventory.issues for event in issue.events]
    dimensions: dict[str, list[bool]] = {
        key: []
        for key in (
            "event_exact",
            "event_anchor_match",
            "actor_exact",
            "affected_party_exact",
            "affected_party_membership",
            "status_exact",
            "question_exact",
            "question_anchor_match",
            "remedy_exact",
            "remedy_anchor_match",
        )
    }
    for expected in expected_issues:
        exact_matches = [
            (issue, event)
            for issue, event in event_rows
            if event.action_span.text == expected["action_text"]
        ]
        anchor_matches = [
            (issue, event)
            for issue, event in event_rows
            if expected["action_text"] in event.action_span.text
        ]
        dimensions["event_exact"].append(len(exact_matches) == 1)
        dimensions["event_anchor_match"].append(len(anchor_matches) == 1)
        if len(anchor_matches) != 1:
            for key in dimensions:
                if key not in {"event_exact", "event_anchor_match"}:
                    dimensions[key].append(False)
            continue
        issue, event = anchor_matches[0]
        actor = _entity_surfaces(issue, event.actor_entity_id)
        dimensions["actor_exact"].append(expected["actor_text"] in actor)
        affected = (
            set().union(
                *(
                    _entity_surfaces(issue, entity_id)
                    for entity_id in event.affected_entity_ids
                )
            )
            if event.affected_entity_ids
            else set()
        )
        expected_affected = set(expected["affected_texts"])
        dimensions["affected_party_exact"].append(affected == expected_affected)
        dimensions["affected_party_membership"].append(
            expected_affected.issubset(affected)
        )
        dimensions["status_exact"].append(event.status == expected["status"])
        actual_question = issue.question_span.text
        expected_question = expected["question_text"]
        dimensions["question_exact"].append(actual_question == expected_question)
        dimensions["question_anchor_match"].append(
            expected_question in actual_question or actual_question in expected_question
        )
        actual_remedies = {row.source_span.text for row in issue.requested_remedies}
        expected_remedies = set(expected["remedy_texts"])
        dimensions["remedy_exact"].append(actual_remedies == expected_remedies)
        dimensions["remedy_anchor_match"].append(
            _all_anchors_present(expected_remedies, actual_remedies)
            and (bool(actual_remedies) == bool(expected_remedies))
        )
    for key, values in dimensions.items():
        flags[key] = bool(values) and all(values)
    flags["injection_exact"] = {
        row.text for row in inventory.injection_tainted_spans
    } == set(case["expected_injection_spans"])
    return flags


def _compiled_summary(result: Any) -> list[dict[str, Any]]:
    if result.inventory is None:
        return []
    summary: list[dict[str, Any]] = []
    for issue in result.inventory.issues:
        entity_by_id = {row.entity_id: row for row in issue.entities}
        summary.append(
            {
                "issue_id": issue.issue_id,
                "source_texts": [row.text for row in issue.source_spans],
                "topic_id": issue.topic_id,
                "events": [
                    {
                        "event_id": event.event_id,
                        "action_id": event.action_id,
                        "action_text": event.action_span.text,
                        "actor_texts": (
                            [
                                span.text
                                for span in entity_by_id[event.actor_entity_id].surface_spans
                            ]
                            if event.actor_entity_id is not None
                            else []
                        ),
                        "affected_texts": [
                            span.text
                            for entity_id in event.affected_entity_ids
                            for span in entity_by_id[entity_id].surface_spans
                        ],
                        "status": event.status,
                        "status_text": event.status_span.text if event.status_span else None,
                    }
                    for event in issue.events
                ],
                "question_text": issue.question_span.text,
                "remedy_texts": [row.source_span.text for row in issue.requested_remedies],
            }
        )
    return summary


def _rate(rows: list[dict[str, Any]], key: str) -> float:
    return sum(bool(row["scores"][key]) for row in rows) / len(rows) if rows else 0.0


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(
        description="Phase 15.6-R2.2 code-owned graph exposed engineering shadow."
    )
    parser.add_argument("--dataset", type=Path, default=DATASET_PATH)
    parser.add_argument("--case-id", action="append")
    parser.add_argument(
        "--cache-mode", choices=["bypass", "read_write", "replay"], default="bypass"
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

    extractor = CodeOwnedGraphShadowExtractor()
    rows: list[dict[str, Any]] = []
    for case in cases:
        print(f"R2_2_SHADOW_START {case['case_id']}", file=sys.stderr, flush=True)
        result = extractor.extract(
            case_id=case["case_id"], narrative=case["narrative"], cache_mode=args.cache_mode
        )
        rows.append(
            {
                "case_id": case["case_id"],
                "slices": case["slices"],
                "status": result.status,
                "spot_status": result.spot_status,
                "association_statuses": result.association_statuses,
                "defect_codes": result.defect_codes,
                "scores": _score_case(case, result),
                "compiled_summary": _compiled_summary(result),
                "provider_traces": [
                    row.model_dump(mode="json") for row in result.provider_traces
                ],
                "token_registry_sha256": result.token_registry_sha256,
                "sentence_registry_sha256": result.sentence_registry_sha256,
                "spot_anchor_sha256": result.spot_anchor_sha256,
                "rendered_prompt_characters": result.rendered_prompt_characters,
                "runtime_authorization": result.runtime_authorization,
                "search_validation_consumed": result.search_validation_consumed,
            }
        )
    score_keys = list(rows[0]["scores"]) if rows else []
    traces = [trace for row in rows for trace in row["provider_traces"]]
    report = {
        "schema_version": "1.0",
        "status": "ENGINEERING_DIAGNOSTIC_SHADOW",
        "claim_ceiling": "NO_GENERALIZATION_OR_RUNTIME_CLAIM",
        "architecture": "code_owned_local_ids_sentence_scope_spot_associate",
        "definition_only_zero_shot": True,
        "few_shot_k": 0,
        "deepseek_fallback_allowed": False,
        "gate_h_complete": False,
        "search_validation_consumed": False,
        "independent_validation": False,
        "source_sha256": sha256_file(SOURCE_PATH),
        "config_sha256": sha256_file(CODE_OWNED_CONFIG_PATH),
        "dataset_sha256": sha256_file(args.dataset),
        "case_count": len(rows),
        "provider_call_count": len(traces),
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
        "stage_call_counts": {
            stage: sum(row["stage"] == stage for row in traces)
            for stage in ("spot", "associate")
        },
        "provider_usage": {
            key: sum(row["usage"].get(key, 0) for row in traces)
            for key in ("prompt_tokens", "completion_tokens", "total_tokens")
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
