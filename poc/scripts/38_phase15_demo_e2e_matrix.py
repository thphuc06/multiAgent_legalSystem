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

from langgraph.checkpoint.memory import InMemorySaver  # noqa: E402
from langgraph.types import Command  # noqa: E402
from legal_poc.case_context_extractor import CaseContextExtractionRuntime  # noqa: E402
from legal_poc.intake_classifier import IntakeClassifierRuntime  # noqa: E402
from legal_poc.intake_graph_phase15 import build_phase15_full_graph  # noqa: E402
from legal_poc.io_utils import (  # noqa: E402
    canonical_json_hash,
    sha256_file,
    utc_now_iso,
    write_json,
)
from legal_poc.llm_backend import (  # noqa: E402
    backend_from_environment,
    clear_llm_call_trace,
    get_llm_call_trace,
)
from legal_poc.narrative_fact_extractor import (  # noqa: E402
    NarrativeFactExtractionRuntime,
)
from legal_poc.phase15_5_authority_scope import (  # noqa: E402
    build_phase15_5_specialist_runtime as build_phase15_demo_specialist_runtime,
)
from legal_poc.phase15_7_dynamic_case_handoff import (  # noqa: E402
    CaseHandoffAwareSpecialistRuntime,
    DynamicCaseHandoffRuntime,
    load_dynamic_handoff_config,
    load_dynamic_handoff_v2_config,
)
from legal_poc.phase15_8_ollama_compatibility import (  # noqa: E402
    build_phase15_8_specialist_runtime,
    load_ollama_server_compatibility_profile,
)
from legal_poc.phase15_9_dynamic_evidence_recovery import (  # noqa: E402
    DynamicEvidenceAwareSpecialistRuntime,
    build_dynamic_evidence_query_planner,
)
from legal_poc.phase15_models import Phase15CaseState  # noqa: E402
from legal_poc.phase15_round18_role_aware import (  # noqa: E402
    DEMO_RETRIEVAL_PROFILES,
)
from legal_poc.question_rewriter import QuestionRewriteRuntime  # noqa: E402
from legal_poc.sufficiency_runtime import SufficiencyRuntime  # noqa: E402

MATRIX_PATH = POC_SRC.parent / "config" / "phase15_round18_demo_e2e_matrix.json"


def _load_env_files() -> None:
    for env_path in (PROJECT_ROOT / ".env", PROJECT_ROOT / "poc" / "neo4j" / ".env"):
        if not env_path.is_file():
            continue
        for raw_line in env_path.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            key = key.strip()
            if key:
                os.environ.setdefault(key, value.strip())


def _interrupt_questions(payload: dict[str, Any]) -> list[dict[str, Any]]:
    questions = payload.get("questions") or []
    if not questions and payload.get("cau_hoi"):
        questions = [payload]
    return [row for row in questions if isinstance(row, dict)]


def _answer_interrupt(
    payload: dict[str, Any],
    *,
    answer_bank: dict[str, str],
    default_answer: str,
) -> tuple[dict[str, str], list[dict[str, Any]]]:
    answers: dict[str, str] = {}
    trace: list[dict[str, Any]] = []
    for question in _interrupt_questions(payload):
        fact_key = question.get("fact_key")
        if not isinstance(fact_key, str) or not fact_key:
            continue
        answer = answer_bank.get(fact_key, default_answer)
        answers[fact_key] = answer
        trace.append(
            {
                "fact_key": fact_key,
                "cau_hoi": question.get("cau_hoi"),
                "vi_sao_hoi": question.get("vi_sao_hoi"),
                "answer": answer,
                "used_default_answer": fact_key not in answer_bank,
            }
        )
    if not answers:
        raise RuntimeError("interrupt did not expose any answerable fact_key")
    return answers, trace


def _retrieval_summary(state: dict[str, Any]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for captured in state.get("specialist_trace") or []:
        retrieval = captured.get("retrieval_output") or {}
        packet = retrieval.get("packet") or {}
        rows.append(
            {
                "retrieval_status": retrieval.get("status"),
                "request_sha256": canonical_json_hash(retrieval.get("request") or {}),
                "selected_owner_ids": retrieval.get("selected_owner_ids") or [],
                "abstention_reasons": retrieval.get("abstention_reasons") or [],
                "verification_status": ((captured.get("verification_result") or {}).get("status")),
                "evidence": [
                    {
                        "owner_id": item.get("owner_id"),
                        "citation": item.get("citation"),
                        "extracts": [extract.get("text") for extract in item.get("extracts") or []],
                    }
                    for item in packet.get("items") or []
                ],
            }
        )
    return rows


def _role_trace(specialist_runtime: Any) -> dict[str, Any] | None:
    tools = specialist_runtime.verification_runtime.retrieval_runtime.tools
    trace = getattr(tools, "role_trace", None)
    return trace.__dict__ if trace is not None else None


def _authority_scope_trace(specialist_runtime: Any) -> dict[str, Any] | None:
    tools = specialist_runtime.verification_runtime.retrieval_runtime.tools
    trace = getattr(tools, "authority_scope_trace", None)
    return trace.__dict__ if trace is not None else None


def _summary_result(row: dict[str, Any]) -> dict[str, Any]:
    calls = list(row.get("llm_call_trace") or [])
    return {
        "case_id": row.get("case_id"),
        "error_type": row.get("error_type"),
        "rewritten_question": row.get("rewritten_question"),
        "selected_checklist_ids": row.get("selected_checklist_ids") or [],
        "initial_clarify_rounds": row.get("initial_clarify_rounds"),
        "sufficiency_status": row.get("sufficiency_status"),
        "dynamic_grade_outcome": row.get("dynamic_grade_outcome"),
        "dynamic_ambiguous_topics": row.get("dynamic_ambiguous_topics") or [],
        "dynamic_audit": row.get("dynamic_audit") or [],
        "specialist_status": row.get("specialist_status"),
        "specialist_abstention_reason": row.get("specialist_abstention_reason"),
        "selected_owner_ids": [
            owner_id
            for retrieval in row.get("retrieval") or []
            for owner_id in retrieval.get("selected_owner_ids") or []
        ],
        "authority_scope_trace": row.get("authority_scope_trace"),
        "final_verification_status": (row.get("final_verification") or {}).get("status"),
        "communicator_status": row.get("communicator_status"),
        "handoff_mode": row.get("handoff_mode"),
        "handoff_status": row.get("handoff_status"),
        "handoff_provider_status": row.get("handoff_provider_status"),
        "handoff_schema_version": row.get("handoff_schema_version"),
        "handoff_context_consumed": row.get("handoff_context_consumed", False),
        "handoff_selected_source_count": len(
            row.get("handoff_selected_source_ids") or []
        ),
        "final_answer_available": bool(row.get("final_answer")),
        "llm_call_count": len(calls),
        "llm_call_failures": [
            {
                "provider": call.get("provider"),
                "cache_kind": call.get("cache_kind"),
                "status": call.get("status"),
                "fallback_recommended": call.get("fallback_recommended"),
            }
            for call in calls
            if call.get("provider") != "deepseek"
            or call.get("status") not in {"SUCCESS", "CACHE_HIT"}
            or call.get("fallback_recommended") is not False
        ],
    }


def _run_case(
    case: dict[str, Any],
    *,
    specialist_runtime: Any,
    intake_runtime: IntakeClassifierRuntime,
    extractor_runtime: NarrativeFactExtractionRuntime,
    rewriter_runtime: QuestionRewriteRuntime,
    context_runtime: CaseContextExtractionRuntime,
    sufficiency_runtime: SufficiencyRuntime,
    handoff_runtime: DynamicCaseHandoffRuntime | None,
    dynamic_evidence_recovery: str,
    consultation_date: str,
    default_answer: str,
) -> dict[str, Any]:
    clear_llm_call_trace()
    graph_specialist_runtime = (
        DynamicEvidenceAwareSpecialistRuntime(specialist_runtime)
        if dynamic_evidence_recovery == "query_diversification"
        else CaseHandoffAwareSpecialistRuntime(specialist_runtime)
    )
    graph = build_phase15_full_graph(
        graph_specialist_runtime,
        intake_runtime,
        extractor_runtime,
        rewriter_runtime,
        context_runtime,
        sufficiency_runtime,
        checkpointer=InMemorySaver(),
        handoff_runtime=handoff_runtime,
        upstream_cache_mode="bypass",
        context_cache_mode="bypass",
        sufficiency_cache_mode="bypass",
    )
    case_id = str(case["case_id"])
    question = str(case["question"])
    thread_config = {"configurable": {"thread_id": case_id}}
    state = Phase15CaseState(
        case_id=case_id,
        question=question,
        question_of_user=question,
        narrative_raw=question,
        domain="lao_dong",
        intake_domain_hint="lao_dong",
        consultation_date=consultation_date,
    )
    result = graph.invoke(state, config=thread_config)
    clarification_trace: list[dict[str, Any]] = []
    resume_count = 0
    while "__interrupt__" in result:
        if resume_count >= 6:
            raise RuntimeError("E2E diagnostic exceeded six interrupt resumes")
        payload = result["__interrupt__"][0].value
        answers, rows = _answer_interrupt(
            payload,
            answer_bank=dict(case.get("answer_bank") or {}),
            default_answer=default_answer,
        )
        clarification_trace.append(
            {
                "resume": resume_count + 1,
                "questions": rows,
            }
        )
        result = graph.invoke(
            Command(resume={"answers": answers}),
            config=thread_config,
        )
        resume_count += 1

    latest = result.get("latest_output") or {}
    communicator = result.get("communicator_output") or {}
    llm_call_trace = get_llm_call_trace()
    clear_llm_call_trace()
    return {
        "case_id": case_id,
        "category": case.get("category"),
        "review_targets": case.get("review_targets") or [],
        "loai_yeu_cau": result.get("loai_yeu_cau"),
        "rewritten_question": result.get("question"),
        "selected_checklist_ids": result.get("selected_checklist_ids") or [],
        "clarifications": clarification_trace,
        "asked_initial_fact_keys": result.get("asked_initial_fact_keys") or [],
        "initial_clarify_rounds": result.get("initial_clarify_rounds"),
        "dynamic_grade_outcome": result.get("dynamic_grade_outcome"),
        "dynamic_rounds": result.get("dynamic_rounds"),
        "dynamic_ambiguous_topics": result.get("dynamic_ambiguous_topics") or [],
        "sufficiency_status": result.get("sufficiency_status"),
        "sufficiency_warnings": result.get("sufficiency_warnings") or [],
        "handoff_mode": result.get("handoff_mode"),
        "handoff_status": result.get("handoff_status"),
        "handoff_provider_status": result.get("handoff_provider_status"),
        "handoff_schema_version": result.get("handoff_schema_version"),
        "handoff_context_consumed": result.get("handoff_compiled") is not None,
        "handoff_selected_source_ids": (
            result.get("handoff_selected_source_ids") or []
        ),
        "handoff_registry_hash": result.get("handoff_registry_hash"),
        "handoff_compiled_hash": result.get("handoff_compiled_hash"),
        "handoff_fallback_reason": result.get("handoff_fallback_reason"),
        "intake_ready": result.get("intake_ready"),
        "specialist_status": latest.get("status"),
        "specialist_abstention_reason": latest.get("abstention_reason"),
        "retrieval": _retrieval_summary(result),
        "role_aware_trace": _role_trace(specialist_runtime),
        "authority_scope_trace": _authority_scope_trace(specialist_runtime),
        "final_verification": result.get("final_verification"),
        "communicator_status": communicator.get("status"),
        "communicator_sections": communicator.get("sections"),
        "final_answer": result.get("final_answer"),
        "llm_call_trace": llm_call_trace,
        "dynamic_audit": [
            row
            for row in result.get("audit_log") or []
            if row.get("node", "").startswith("dynamic_")
        ],
        "audit_nodes": [row.get("node") for row in result.get("audit_log") or []],
    }


def _display_matrix_path(path: Path) -> str:
    resolved = path.resolve()
    try:
        return resolved.relative_to(PROJECT_ROOT.resolve()).as_posix()
    except ValueError:
        return str(resolved)


def _emit_run_record(payload: dict[str, Any], output: Path | None) -> str:
    if output is not None:
        write_json(output, payload)
    return json.dumps(payload, ensure_ascii=False, indent=2)


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(
        description="Run exposed, non-sealed Phase 15 debug-UI-equivalent E2E cases."
    )
    parser.add_argument(
        "--profile",
        choices=DEMO_RETRIEVAL_PROFILES,
        default="round18_role_aware",
    )
    parser.add_argument("--case-id", action="append", default=[])
    parser.add_argument("--matrix", type=Path, default=MATRIX_PATH)
    parser.add_argument("--summary-only", action="store_true")
    parser.add_argument(
        "--handoff-mode",
        choices=("off", "shadow", "consume"),
        default="off",
        help="Phase 15.7 handoff mode; default off preserves the demo baseline.",
    )
    parser.add_argument(
        "--handoff-contract",
        choices=("v1", "v2"),
        default="v1",
        help="Selection harness version; V2 remains shadow/consume-locked by config.",
    )
    parser.add_argument(
        "--ollama-server-compatibility",
        choices=("frozen", "0.32.7"),
        default="frozen",
        help=(
            "Use the frozen Phase-7 generator contract or the explicit "
            "non-sealed 0.32.7 live-E2E successor."
        ),
    )
    parser.add_argument(
        "--authorize-experimental-consume",
        action="store_true",
        help=(
            "Authorize consume only for this non-sealed V2 diagnostic process; "
            "does not change config or defaults."
        ),
    )
    parser.add_argument(
        "--dynamic-evidence-recovery",
        choices=("off", "query_diversification"),
        default="off",
        help=(
            "Opt-in non-sealed recovery for dynamic evidence when the baseline "
            "retrieval planner abstains."
        ),
    )
    parser.add_argument(
        "--output",
        type=Path,
        help="Write the same machine-readable JSON record printed to stdout.",
    )
    args = parser.parse_args()
    if args.authorize_experimental_consume and not (
        args.handoff_mode == "consume"
        and args.handoff_contract == "v2"
        and args.ollama_server_compatibility == "0.32.7"
    ):
        parser.error(
            "experimental consume authorization requires consume + V2 + "
            "Ollama compatibility 0.32.7"
        )

    _load_env_files()
    matrix = json.loads(args.matrix.read_text(encoding="utf-8"))
    cases = list(matrix["cases"])
    if args.case_id:
        requested = set(args.case_id)
        cases = [case for case in cases if case["case_id"] in requested]
        missing = requested - {case["case_id"] for case in cases}
        if missing:
            raise ValueError(f"Unknown E2E case IDs: {sorted(missing)}")

    print("E2E_RUNTIME_BUILD_START", file=sys.stderr, flush=True)
    specialist_builder = (
        build_phase15_8_specialist_runtime
        if args.ollama_server_compatibility == "0.32.7"
        else build_phase15_demo_specialist_runtime
    )
    specialist_runtime = specialist_builder(
        args.profile,
        numeric_calculator_enabled=True,
    )
    print("E2E_RUNTIME_BUILD_DONE", file=sys.stderr, flush=True)
    intake_runtime = IntakeClassifierRuntime()
    extractor_runtime = NarrativeFactExtractionRuntime()
    rewriter_runtime = QuestionRewriteRuntime()
    context_runtime = CaseContextExtractionRuntime()
    sufficiency_runtime = SufficiencyRuntime()
    if args.dynamic_evidence_recovery == "query_diversification":
        sufficiency_runtime.dynamic_query_planner = (
            build_dynamic_evidence_query_planner(sufficiency_runtime.config)
        )
    handoff_config = (
        load_dynamic_handoff_v2_config()
        if args.handoff_contract == "v2"
        else load_dynamic_handoff_config()
    )
    successor_consume_authorized = False
    if (
        args.handoff_contract == "v2"
        and args.ollama_server_compatibility == "0.32.7"
    ):
        successor_consume_authorized = (
            load_ollama_server_compatibility_profile().v2_consume_pilot_authorized
        )
    handoff_updates: dict[str, Any] = {"mode": args.handoff_mode}
    if args.authorize_experimental_consume or successor_consume_authorized:
        handoff_updates["consume_authorized"] = True
    effective_handoff_config = handoff_config.model_copy(update=handoff_updates)
    handoff_runtime = (
        None
        if args.handoff_mode == "off"
        else DynamicCaseHandoffRuntime(
            effective_handoff_config
        )
    )
    results: list[dict[str, Any]] = []
    try:
        for case in cases:
            print(f"E2E_CASE_START {case['case_id']}", file=sys.stderr, flush=True)
            try:
                results.append(
                    _run_case(
                        case,
                        specialist_runtime=specialist_runtime,
                        intake_runtime=intake_runtime,
                        extractor_runtime=extractor_runtime,
                        rewriter_runtime=rewriter_runtime,
                        context_runtime=context_runtime,
                        sufficiency_runtime=sufficiency_runtime,
                        handoff_runtime=handoff_runtime,
                        dynamic_evidence_recovery=args.dynamic_evidence_recovery,
                        consultation_date=str(matrix["consultation_date"]),
                        default_answer=str(matrix["default_answer"]),
                    )
                )
            except Exception as error:  # noqa: BLE001
                results.append(
                    {
                        "case_id": case["case_id"],
                        "category": case.get("category"),
                        "error_type": type(error).__name__,
                        "error": str(error),
                        "llm_call_trace": get_llm_call_trace(),
                    }
                )
                clear_llm_call_trace()
            print(f"E2E_CASE_DONE {case['case_id']}", file=sys.stderr, flush=True)
    finally:
        specialist_runtime.close()

    case_error_count = sum(bool(row.get("error_type")) for row in results)
    payload = {
        "schema_version": "1.0",
        "state": matrix["state"],
        "execution_status": (
            "COMPLETED" if case_error_count == 0 else "COMPLETED_WITH_CASE_ERRORS"
        ),
        "generated_at": utc_now_iso(),
        "matrix_path": _display_matrix_path(args.matrix),
        "matrix_sha256": sha256_file(args.matrix),
        "profile": args.profile,
        "automated_backend": backend_from_environment(),
        "handoff_mode": args.handoff_mode,
        "handoff_contract": args.handoff_contract,
        "ollama_server_compatibility": args.ollama_server_compatibility,
        "experimental_consume_authorized": args.authorize_experimental_consume,
        "consume_authorized": effective_handoff_config.consume_authorized,
        "consume_authorization_source": (
            "diagnostic_override"
            if args.authorize_experimental_consume
            else "phase15_8_successor_profile"
            if successor_consume_authorized
            else "config"
            if handoff_config.consume_authorized
            else "none"
        ),
        "dynamic_evidence_recovery": args.dynamic_evidence_recovery,
        "independent_validation": False,
        "summary_only": args.summary_only,
        "selected_case_ids": [str(case["case_id"]) for case in cases],
        "case_count": len(results),
        "case_error_count": case_error_count,
        "results": ([_summary_result(row) for row in results] if args.summary_only else results),
    }
    print(_emit_run_record(payload, args.output))


if __name__ == "__main__":
    main()
