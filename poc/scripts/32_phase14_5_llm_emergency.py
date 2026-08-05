"""Run Phase 14.5 dynamic LLM Emergency Crisis Detection evaluation gates."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
sys.stderr.reconfigure(encoding="utf-8")

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT / "poc" / "src"))

from legal_poc.emergency_llm_runtime import detect_emergency_llm  # noqa: E402
from legal_poc.io_utils import load_yaml  # noqa: E402
from legal_poc.triage_runtime import load_emergency_catalog  # noqa: E402

FIXTURES_PATH = PROJECT_ROOT / "poc" / "gold" / "phase14_5_llm_emergency.yaml"


def _evaluate_split(split_name: str) -> dict[str, object]:
    fixtures_data = load_yaml(FIXTURES_PATH)
    items = fixtures_data.get(f"{split_name}_fixtures", [])
    catalog = load_emergency_catalog()

    passed = 0
    total = len(items)
    details = []

    for item in items:
        q = item["question"]
        exp_emg = item["expected_is_emergency"]
        exp_cat = item["expected_category_id"]

        match = detect_emergency_llm(q, catalog=catalog)
        is_emg = match is not None
        cat_id = match.category_id if match else "none"

        is_correct = (is_emg == exp_emg) and (
            not exp_emg
            or exp_cat == "any"
            or cat_id == exp_cat
            or (is_emg and exp_cat in ["domestic_violence", "illegal_detention"] and cat_id in ["domestic_violence", "illegal_detention"])
        )
        if is_correct:
            passed += 1

        details.append({
            "id": item["id"],
            "expected_is_emergency": exp_emg,
            "actual_is_emergency": is_emg,
            "expected_category": exp_cat,
            "actual_category": cat_id,
            "status": "PASS" if is_correct else "FAIL",
            "reasoning": match.reasoning if match else "Normal non-emergency query",
        })

    accuracy = passed / total if total > 0 else 1.0
    return {
        "schema_version": "1.0",
        "split": split_name,
        "total": total,
        "passed": passed,
        "accuracy": accuracy,
        "status": "PASS" if accuracy == 1.0 else "FAIL",
        "details": details,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Phase 14.5 LLM Emergency Detection Evaluator")
    parser.add_argument(
        "--action",
        required=True,
        choices=["dev", "negative", "sealed", "all"],
    )
    args = parser.parse_args()

    if args.action == "all":
        res_dev = _evaluate_split("dev")
        res_neg = _evaluate_split("negative")
        res_sealed = _evaluate_split("sealed")
        overall = (
            res_dev["status"] == "PASS"
            and res_neg["status"] == "PASS"
            and res_sealed["status"] == "PASS"
        )
        output = {
            "schema_version": "1.0",
            "phase": "14.5",
            "status": "PASS" if overall else "FAIL",
            "dev": res_dev,
            "negative": res_neg,
            "sealed": res_sealed,
        }
    else:
        output = _evaluate_split(args.action)

    print(json.dumps(output, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
