"""Validation and sealed evaluation for Phase 4 domain tagging."""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from typing import Any, Literal

from legal_poc.errors import DomainTaggingValidationError
from legal_poc.io_utils import sha256_file, utc_now_iso, write_csv, write_json, write_text
from legal_poc.models import DomainTaggingConfig, DomainTaxonomy
from legal_poc.paths import (
    DOMAIN_TAGGING_GOLD_MANIFEST_PATH,
    DOMAIN_TAGGING_GOLD_PATH,
    DOMAIN_TAGGING_PATH,
    DOMAIN_TAXONOMY_PATH,
    PROJECT_ROOT,
    TAGGING_DIR,
    TEMPORAL_DIR,
)

Split = Literal["dev", "test", "all"]


def validate_domain_tags(
    taxonomy: DomainTaxonomy,
    config: DomainTaggingConfig,
    *,
    split: Split,
    raise_on_failure: bool = True,
) -> dict[str, Any]:
    run = _read_object(TAGGING_DIR / "domain_tagging_run.json")
    if run.get("stage") != "full":
        raise DomainTaggingValidationError("Domain validation requires a full tagging run")
    tags = _read_jsonl(TAGGING_DIR / "domain_tags.jsonl")
    predictions = {
        row["node_id"]: row["runs"]
        for row in _read_jsonl(TAGGING_DIR / "domain_predictions.jsonl")
    }
    gold_all = _read_jsonl(DOMAIN_TAGGING_GOLD_PATH)
    gold = [row for row in gold_all if split == "all" or row["split"] == split]
    versions = _read_jsonl(TEMPORAL_DIR / "nodes.versions.jsonl")
    phase3 = _read_object(TEMPORAL_DIR / "temporal_run.json")
    gold_manifest = _read_object(DOMAIN_TAGGING_GOLD_MANIFEST_PATH)
    allowed = set(taxonomy.label_ids)
    errors: list[str] = []

    tag_by_id = {row["node_id"]: row for row in tags}
    version_ids = {row["id"] for row in versions}
    if len(tag_by_id) != len(tags) or set(tag_by_id) != version_ids:
        errors.append("Domain tags are not a one-to-one cover of all PhienBan")
    for row in tags:
        labels = row.get("labels")
        if not isinstance(labels, list) or len(labels) != len(set(labels)):
            errors.append(f"Tag labels are invalid or duplicated: {row.get('node_id')}")
            continue
        if set(labels) - allowed:
            errors.append(f"Tag contains labels outside taxonomy: {row['node_id']}")
        if not labels and row.get("method") != "unclassified":
            errors.append(f"Empty tag is not explicitly unclassified: {row['node_id']}")
        if set(row.get("inherited_labels", [])) - set(labels):
            errors.append(f"Inherited labels were removed: {row['node_id']}")
    if run.get("phase3_hash") != phase3.get("deterministic_output_hash"):
        errors.append("Phase 3 graph hash changed after tagging")
    if run.get("taxonomy_sha256") != sha256_file(DOMAIN_TAXONOMY_PATH):
        errors.append("Tagging run uses a stale taxonomy")
    if run.get("config_sha256") != sha256_file(DOMAIN_TAGGING_PATH):
        errors.append("Tagging run uses a stale config")
    if gold_manifest.get("gold_sha256") != sha256_file(DOMAIN_TAGGING_GOLD_PATH):
        errors.append("Domain gold manifest is stale")
    if gold_manifest.get("sealed_test_used_for_prompt_tuning") is not False:
        errors.append("Sealed-test tuning flag is not locked false")
    doc_splits: dict[str, set[str]] = {}
    for row in gold_all:
        doc_splits.setdefault(row["source_doc_name"], set()).add(row["split"])
    if any(len(splits) != 1 for splits in doc_splits.values()):
        errors.append("Gold has document leakage across dev/test")

    mismatches: list[dict[str, Any]] = []
    per_label = {
        label: Counter({"tp": 0, "fp": 0, "fn": 0}) for label in taxonomy.label_ids
    }
    repeat_equal = 0
    repeat_total = 0
    promoted_valid = 0
    promoted_total = 0
    for item in gold:
        runs = predictions.get(item["node_id"], [])
        primary = next((row for row in runs if row["slot"] == "primary"), None)
        repeat = next((row for row in runs if row["slot"] == "repeat"), None)
        tag = tag_by_id.get(item["node_id"], {})
        predicted = set(tag.get("labels", []))
        expected = set(item["labels_gold"])
        if tag.get("method") == "llm":
            promoted_total += 1
            if (
                primary
                and primary.get("status") == "valid"
                and set(primary.get("labels", [])) == predicted
            ):
                promoted_valid += 1
        if primary and repeat:
            repeat_total += 1
            repeat_equal += int(primary.get("labels") == repeat.get("labels"))
        for label, counts in per_label.items():
            counts["tp"] += int(label in predicted and label in expected)
            counts["fp"] += int(label in predicted and label not in expected)
            counts["fn"] += int(label not in predicted and label in expected)
        if predicted != expected:
            mismatches.append(
                {
                    "node_id": item["node_id"],
                    "split": item["split"],
                    "expected": json.dumps(sorted(expected), ensure_ascii=False),
                    "predicted": json.dumps(sorted(predicted), ensure_ascii=False),
                }
            )
    label_metrics: dict[str, dict[str, float | int]] = {}
    f1_values = []
    for label, counts in per_label.items():
        tp, fp, fn = counts["tp"], counts["fp"], counts["fn"]
        precision = tp / (tp + fp) if tp + fp else 0.0
        recall = tp / (tp + fn) if tp + fn else 0.0
        f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
        f1_values.append(f1)
        label_metrics[label] = {
            "tp": tp,
            "fp": fp,
            "fn": fn,
            "precision": precision,
            "recall": recall,
            "f1": f1,
        }
    macro_f1 = sum(f1_values) / len(f1_values) if f1_values else 0.0
    repeatability = repeat_equal / repeat_total if repeat_total else 0.0
    schema_validity = promoted_valid / promoted_total if promoted_total else 1.0
    if not gold:
        errors.append("Selected gold split is empty")
    if schema_validity != 1.0:
        errors.append("Promoted Qwen outputs are not 100% schema-valid")
    if macro_f1 < config.thresholds.macro_f1:
        errors.append("Macro-F1 is below the configured gate")
    for label, metrics in label_metrics.items():
        if metrics["recall"] < config.thresholds.recall_per_label:
            errors.append(f"Recall is below gate for {label}")
    if repeatability < config.thresholds.repeatability_exact_agreement:
        errors.append("Exact label-set repeatability is below gate")
    if not run.get("live_replay", {}).get("content_hash_match"):
        errors.append("Live/replay deterministic hash has not been demonstrated")

    cross_positive = sum(len(row["labels_gold"]) > 1 for row in gold_all)
    cross_power = "PASS" if cross_positive >= config.gold.cross_domain_candidate_count else (
        "INCONCLUSIVE"
    )
    status = "FAIL" if errors else "TECHNICAL_PASS"
    metrics = {
        "schema_version": "1.0",
        "generated_at": utc_now_iso(),
        "status": status,
        "claim": status,
        "split": split,
        "selected_gold": len(gold),
        "schema_validity": schema_validity,
        "promoted_qwen_count": promoted_total,
        "macro_f1": macro_f1,
        "per_label": label_metrics,
        "repeatability_exact_agreement": repeatability,
        "mismatch_count": len(mismatches),
        "cross_domain": {
            "positive_count": cross_positive,
            "power": cross_power,
        },
        "tag_coverage": {
            "versions": len(versions),
            "tagged_or_unclassified": len(tags),
            "unclassified": sum(row["method"] == "unclassified" for row in tags),
        },
        "gate_errors": sorted(set(errors)),
        "independent_legal_signoff": False,
    }
    write_json(TAGGING_DIR / "domain_tagging_metrics.json", metrics)
    write_csv(
        TAGGING_DIR / "domain_tagging_mismatches.csv",
        mismatches,
        ["node_id", "split", "expected", "predicted"],
    )
    run["status"] = status
    run["validation"] = {
        "split": split,
        "status": status,
        "metrics_path": str(TAGGING_DIR / "domain_tagging_metrics.json"),
    }
    write_json(TAGGING_DIR / "domain_tagging_run.json", run)
    _write_report(metrics, run)
    if errors and raise_on_failure:
        raise DomainTaggingValidationError("; ".join(sorted(set(errors))[:16]))
    return metrics


def _write_report(metrics: dict[str, Any], run: dict[str, Any]) -> None:
    lines = [
        "# Phase 4 completion report",
        "",
        f"- Status: `{metrics['status']}`",
        "- Claim ceiling: `TECHNICAL_PASS`",
        f"- PhienBan tagged: `{metrics['tag_coverage']['tagged_or_unclassified']}`",
        f"- Macro-F1: `{metrics['macro_f1']:.4f}`",
        f"- Repeatability: `{metrics['repeatability_exact_agreement']:.4f}`",
        f"- Live/replay deterministic: `{run['live_replay']['content_hash_match']}`",
        f"- Cross-domain power: `{metrics['cross_domain']['power']}`",
        "",
        "No Qwen prediction may remove reviewed inherited labels without review.",
        "Independent Vietnamese-law review is required for LEGAL_REVIEWED_PASS.",
        "",
    ]
    payload = "\n".join(lines)
    write_text(TAGGING_DIR / "phase4-completion-report.md", payload)
    write_text(PROJECT_ROOT / "document" / "phase4-completion-report.md", payload)


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    with path.open("r", encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def _read_object(path: Path) -> dict[str, Any]:
    if not path.exists():
        raise DomainTaggingValidationError(f"Required object is missing: {path}")
    with path.open("r", encoding="utf-8") as handle:
        value = json.load(handle)
    if not isinstance(value, dict):
        raise DomainTaggingValidationError(f"Expected object: {path}")
    return value
