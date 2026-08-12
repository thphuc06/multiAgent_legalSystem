"""Operate the non-sealed Phase 15.3 R2.2 atomic-event shadow cycle."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
sys.stderr.reconfigure(encoding="utf-8")

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT / "poc" / "src"))

from legal_poc.errors import RetrievalAgentError  # noqa: E402
from legal_poc.io_utils import write_json  # noqa: E402
from legal_poc.llm_backend import backend_from_environment  # noqa: E402
from legal_poc.phase15_atomic_event_extractor import (  # noqa: E402
    ATOMIC_OUTPUT_DIR,
    AtomicPipelineRuntime,
    freeze_atomic_candidate_manifest,
    freeze_atomic_dataset_manifest,
    load_atomic_config,
    load_atomic_tune,
    load_atomic_validation,
    render_atomic_prompt,
    run_atomic_ablation,
    run_atomic_dataset,
    run_atomic_stability,
    verify_atomic_candidate_manifest,
    verify_atomic_dataset_manifest,
)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--action",
        required=True,
        choices=[
            "validate",
            "freeze-datasets",
            "run-tune",
            "run-ablation",
            "freeze-candidate",
            "run-validation",
            "run-stability",
        ],
    )
    parser.add_argument("--output-dir", type=Path, default=ATOMIC_OUTPUT_DIR)
    parser.add_argument(
        "--cache-mode",
        choices=["read_write", "replay", "bypass"],
        default="read_write",
    )
    parser.add_argument("--stability-runs", type=int, default=3)
    return parser


def main() -> int:
    args = _parser().parse_args()
    backend = backend_from_environment()
    tune_report_path = args.output_dir / f"{backend}_tune_report.json"
    ablation_report_path = args.output_dir / f"{backend}_ablation_report.json"
    candidate_manifest_path = args.output_dir / f"{backend}_candidate_manifest.json"
    try:
        if args.action == "validate":
            config = load_atomic_config()
            tune = load_atomic_tune()
            validation = load_atomic_validation()
            prompt, rules = render_atomic_prompt(config)
            result = {
                "schema_version": "1.0",
                "status": "VALID",
                "rule_version": config.rule_version,
                "active_rule_ids": rules,
                "prompt_characters": len(prompt),
                "tune_cases": len(tune.cases),
                "validation_cases": len(validation.cases),
                "runtime_authorization": False,
            }
        elif args.action == "freeze-datasets":
            result = freeze_atomic_dataset_manifest()
        elif args.action == "run-tune":
            verify_atomic_dataset_manifest()
            result = run_atomic_dataset(
                AtomicPipelineRuntime(),
                load_atomic_tune(),
                cache_mode=args.cache_mode,
            )
            write_json(tune_report_path, result)
        elif args.action == "run-ablation":
            verify_atomic_dataset_manifest()
            result = run_atomic_ablation(
                AtomicPipelineRuntime(),
                load_atomic_tune(),
                cache_mode=args.cache_mode,
            )
            write_json(ablation_report_path, result)
        elif args.action == "freeze-candidate":
            result = freeze_atomic_candidate_manifest(
                manifest_path=candidate_manifest_path,
                tune_report_path=tune_report_path,
                ablation_report_path=ablation_report_path,
            )
        elif args.action == "run-validation":
            verify_atomic_candidate_manifest(
                manifest_path=candidate_manifest_path,
                tune_report_path=tune_report_path,
                ablation_report_path=ablation_report_path,
            )
            result = run_atomic_dataset(
                AtomicPipelineRuntime(),
                load_atomic_validation(),
                cache_mode=args.cache_mode,
            )
            write_json(
                args.output_dir / f"{backend}_search_validation_report.json",
                result,
            )
        else:
            verify_atomic_candidate_manifest(
                manifest_path=candidate_manifest_path,
                tune_report_path=tune_report_path,
                ablation_report_path=ablation_report_path,
            )
            result = run_atomic_stability(
                AtomicPipelineRuntime(),
                load_atomic_validation(),
                runs_per_case=args.stability_runs,
            )
            write_json(args.output_dir / f"{backend}_stability_report.json", result)
        print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
        return 0
    except (RetrievalAgentError, ValueError, FileNotFoundError) as error:
        print(f"PHASE15_3_ATOMIC_FAIL: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
