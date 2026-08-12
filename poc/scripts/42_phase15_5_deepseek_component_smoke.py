from __future__ import annotations

import argparse
import json
import os
import sys
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[2]
POC_SRC = PROJECT_ROOT / "poc" / "src"
if str(POC_SRC) not in sys.path:
    sys.path.insert(0, str(POC_SRC))

from legal_poc.intake_classifier import (  # noqa: E402
    OllamaLoaiYeuCauPlanner,
    load_intake_classifier_config,
)
from legal_poc.llm_backend import (  # noqa: E402
    backend_from_environment,
    clear_llm_call_trace,
    get_llm_call_trace,
)
from legal_poc.narrative_fact_extractor import (  # noqa: E402
    OllamaNarrativeFactExtractor,
    load_narrative_extraction_config,
)
from legal_poc.question_rewriter import (  # noqa: E402
    OllamaQuestionRewriter,
    load_question_rewrite_config,
)

MATRIX_PATH = POC_SRC.parent / "config" / "phase15_round18_demo_e2e_matrix.json"


class _FailOnFallbackClient:
    def chat(self, **_kwargs: Any) -> Any:
        raise RuntimeError("QWEN_FALLBACK_FORBIDDEN_IN_DEEPSEEK_COMPONENT_SMOKE")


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


def _run_stage(stage: str, call: Callable[[], Any]) -> dict[str, Any]:
    clear_llm_call_trace()
    started_at = time.perf_counter()
    try:
        output = call()
        error: dict[str, str] | None = None
    except Exception as caught:  # noqa: BLE001
        output = None
        error = {"type": type(caught).__name__, "message": str(caught)}
    trace = get_llm_call_trace()
    clear_llm_call_trace()
    return {
        "stage": stage,
        "output": output,
        "error": error,
        "latency_ms": (time.perf_counter() - started_at) * 1000,
        "deepseek_only_pass": (
            error is None
            and bool(trace)
            and all(row.get("fallback_recommended") is False for row in trace)
        ),
        "llm_call_trace": trace,
    }


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(
        description="Live DeepSeek-only Phase 9/10/11 component smoke."
    )
    parser.add_argument("--matrix", type=Path, default=MATRIX_PATH)
    parser.add_argument("--case-id", action="append", required=True)
    args = parser.parse_args()

    _load_env_files()
    os.environ["LLM_BACKEND"] = "deepseek"
    matrix = json.loads(args.matrix.read_text(encoding="utf-8"))
    requested = set(args.case_id)
    cases = [case for case in matrix["cases"] if case["case_id"] in requested]
    missing = requested - {case["case_id"] for case in cases}
    if missing:
        raise ValueError(f"Unknown component-smoke case IDs: {sorted(missing)}")

    fallback_client = _FailOnFallbackClient()
    intake = OllamaLoaiYeuCauPlanner(
        load_intake_classifier_config(),
        client=fallback_client,
    )
    extractor = OllamaNarrativeFactExtractor(
        load_narrative_extraction_config(),
        client=fallback_client,
    )
    rewriter = OllamaQuestionRewriter(
        load_question_rewrite_config(),
        client=fallback_client,
    )

    results: list[dict[str, Any]] = []
    for case in cases:
        question = str(case["question"])
        print(f"LIVE_COMPONENT_START {case['case_id']}", file=sys.stderr, flush=True)
        stages = [
            _run_stage(
                "phase9_intake",
                lambda question=question: intake.classify(
                    question=question,
                    cache_mode="bypass",
                ),
            ),
            _run_stage(
                "phase10_narrative",
                lambda question=question: extractor.extract(
                    narrative=question,
                    cache_mode="bypass",
                ),
            ),
            _run_stage(
                "phase11_rewrite",
                lambda question=question: rewriter.rewrite(
                    narrative=question,
                    cache_mode="bypass",
                ),
            ),
        ]
        results.append(
            {
                "case_id": case["case_id"],
                "category": case.get("category"),
                "stages": stages,
                "deepseek_only_pass": all(row["deepseek_only_pass"] for row in stages),
            }
        )

    print(
        json.dumps(
            {
                "schema_version": "1.0",
                "state": "EXPOSED_NON_SEALED_LIVE_COMPONENT_SMOKE",
                "backend": backend_from_environment(),
                "fallback_forbidden": True,
                "independent_validation": False,
                "results": results,
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
