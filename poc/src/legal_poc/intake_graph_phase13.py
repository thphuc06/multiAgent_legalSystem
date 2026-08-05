"""Phase 13 Case File sufficiency + bounded initial clarification graphs.

``build_phase13_sufficiency_graph`` is the isolated promotion target: a
reviewed Phase 12-closed state plus ``intake_domain_hint="lao_dong"`` enters
checklist selection, source-grounded fact extraction, deterministic
sufficiency assessment, and up to two initial clarification batches, then
END. It never calls Neo4j, retrieval, specialist, calculator, Aggregator or
Communicator (plan §2 point 3).

``build_phase13_full_graph`` is non-gating composition evidence: it wires
the frozen Phase 9-12 nodes and the existing specialist/clarification loop
around the same Phase 13 nodes without editing any upstream module.
"""

from __future__ import annotations

from typing import Any, Literal

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, StateGraph
from langgraph.types import interrupt

from legal_poc.case_context_extractor import CaseContextExtractionRuntime
from legal_poc.intake_classifier import IntakeClassifierRuntime
from legal_poc.intake_graph import _gather_route, _make_intake_clarify, _make_specialist_call
from legal_poc.intake_graph_phase10 import _make_extract_narrative_facts
from legal_poc.intake_graph_phase11 import _make_rewrite_question
from legal_poc.intake_graph_phase12 import _make_extract_case_context, _make_pre_close_case_file
from legal_poc.narrative_fact_extractor import NarrativeFactExtractionRuntime
from legal_poc.question_rewriter import QuestionRewriteRuntime
from legal_poc.specialist_lao_dong import SpecialistRuntime
from legal_poc.sufficiency_models import (
    InitialQuestion,
    IntakeFactEvidence,
    Phase13CaseState,
    applicable_items,
    compute_sufficiency_score,
    derive_sufficiency_status,
    expand_selected_checklists_for_shared_facts,
    narrow_selected_checklists_by_resolved_facts,
    select_question_candidates,
)
from legal_poc.sufficiency_runtime import SufficiencyRuntime


def _as_fact_evidence_map(
    raw: dict[str, Any],
) -> dict[str, IntakeFactEvidence]:
    """Defensive normalization: a LangGraph Pydantic state schema usually
    re-hydrates nested models between supersteps, but the checkpoint
    serializer boundary is not something this module should trust blindly
    (same caution `IntakeCaseState.latest_output`'s own docstring gives for
    plain-dict-vs-model state channels)."""

    result: dict[str, IntakeFactEvidence] = {}
    for key, value in raw.items():
        result[key] = (
            value
            if isinstance(value, IntakeFactEvidence)
            else IntakeFactEvidence.model_validate(value)
        )
    return result


def _make_select_checklists(runtime: SufficiencyRuntime, *, cache_mode: str):
    def select_checklists(state: Phase13CaseState) -> dict[str, Any]:
        selected_ids, resolved = runtime.select_checklists(
            question_of_user=state.question_of_user,
            narrative=state.narrative_raw or state.question_of_user,
            cache_mode=cache_mode,
        )
        # Code, not the model, owns whether a not-yet-known fact value
        # routes to checklist A or B (plan §2 point 5): whenever the model
        # picks one checklist of a shared-decisive-fact group, union in the
        # rest of that group so the shared fact still gets asked/extracted
        # regardless of which specific member the model happened to name.
        # narrow_selected_checklists_by_resolved_facts (assess_sufficiency)
        # deterministically drops whichever member turns out inapplicable
        # once that fact resolves.
        selected_ids = expand_selected_checklists_for_shared_facts(
            runtime.catalog, selected_ids
        )
        warnings = list(state.sufficiency_warnings)
        if not resolved:
            warnings.append("checklist_selection_unresolved")
        return {
            "selected_checklist_ids": selected_ids,
            "sufficiency_warnings": warnings,
            "audit_log": [
                {
                    "node": "select_checklists",
                    "selected_checklist_ids": selected_ids,
                    "resolved": resolved,
                }
            ],
        }

    return select_checklists


def _make_extract_checklist_facts(runtime: SufficiencyRuntime, *, cache_mode: str):
    def extract_checklist_facts(state: Phase13CaseState) -> dict[str, Any]:
        items = applicable_items(runtime.catalog, state.selected_checklist_ids)
        contracts = {
            key: item
            for key, item in items.items()
            if item.value_type in ("categorical", "boolean")
        }
        existing_evidence = _as_fact_evidence_map(state.fact_evidence)
        accepted, extraction_warnings = runtime.extract_checklist_facts(
            narrative=state.narrative_raw or state.question_of_user,
            contracts=contracts,
            existing_fact_evidence=existing_evidence,
            cache_mode=cache_mode,
        )
        updated_evidence = {**existing_evidence, **accepted}
        updated_facts = dict(state.facts)
        for key, evidence in accepted.items():
            updated_facts[key] = evidence.value
        warnings = list(state.sufficiency_warnings) + extraction_warnings
        return {
            "fact_evidence": {
                key: value.model_dump(mode="json")
                for key, value in updated_evidence.items()
            },
            "facts": updated_facts,
            "sufficiency_warnings": warnings,
            "audit_log": [
                {
                    "node": "extract_checklist_facts",
                    "accepted_fact_keys": sorted(accepted),
                    "warning_count": len(extraction_warnings),
                }
            ],
        }

    return extract_checklist_facts


def _make_assess_sufficiency(
    catalog_holder: SufficiencyRuntime,
    *,
    threshold: float,
    batch_size: int,
    max_rounds: int,
):
    def assess_sufficiency(state: Phase13CaseState) -> dict[str, Any]:
        fact_evidence = _as_fact_evidence_map(state.fact_evidence)
        # Deterministic code-level narrowing (plan §2 point 5): once a
        # shared decisive fact resolves to a *known* value outside a
        # selected checklist's own applicable_values, that checklist is no
        # longer legally in play and is dropped here -- every subsequent
        # entry into this node (including after each clarify-batch resume)
        # re-derives the narrowed set from the latest fact_evidence, so the
        # narrowing can only ever get more precise as more facts resolve.
        # A checklist whose gating fact is still unresolved is never
        # dropped: staying selected under genuine uncertainty is correct,
        # not a bug (plan-approved: see narrow_selected_checklists_by_
        # resolved_facts docstring).
        selected_checklist_ids = narrow_selected_checklists_by_resolved_facts(
            catalog_holder.catalog, state.selected_checklist_ids, fact_evidence
        )
        items = applicable_items(catalog_holder.catalog, selected_checklist_ids)
        score, blocking_satisfied = compute_sufficiency_score(items, fact_evidence)
        candidates = select_question_candidates(
            items, fact_evidence, state.asked_initial_fact_keys, batch_size=batch_size
        )
        checklist_selection_resolved = bool(selected_checklist_ids)
        can_ask_more = state.initial_clarify_rounds < max_rounds
        status = derive_sufficiency_status(
            checklist_selection_resolved=checklist_selection_resolved,
            score=score,
            blocking_satisfied=blocking_satisfied,
            threshold=threshold,
            has_remaining_candidates=bool(candidates),
            can_ask_more=can_ask_more,
        )
        missing_decisive = sorted(
            key
            for key, item in items.items()
            if item.blocking
            and (
                fact_evidence.get(key) is None
                or fact_evidence[key].resolution != "known"
            )
        )
        explicit_unknowns = sorted(
            key
            for key, evidence in fact_evidence.items()
            if key in items and evidence.resolution == "explicit_unknown"
        )
        assumptions: list[str] = []
        if status == "EXHAUSTED_WITH_GAPS":
            for key in missing_decisive:
                assumptions.append(f"Chưa xác định: {items[key].cau_hoi}")
            for key in explicit_unknowns:
                assumptions.append(f"Người dùng không biết: {items[key].cau_hoi}")
        return {
            "selected_checklist_ids": selected_checklist_ids,
            "sufficiency_score": {state.intake_domain_hint: score},
            "sufficiency_status": status,
            "missing_decisive_facts": missing_decisive,
            "explicit_unknown_facts": explicit_unknowns,
            "intake_assumptions": assumptions,
            "audit_log": [
                {
                    "node": "assess_sufficiency",
                    "selected_checklist_ids": selected_checklist_ids,
                    "score": score,
                    "blocking_satisfied": blocking_satisfied,
                    "status": status,
                    "candidate_count": len(candidates),
                }
            ],
        }

    return assess_sufficiency


def _assess_route(
    state: Phase13CaseState,
) -> Literal["prepare_initial_batch", "finalize_sufficiency"]:
    return (
        "prepare_initial_batch"
        if state.sufficiency_status == "PENDING"
        else "finalize_sufficiency"
    )


def _make_prepare_initial_batch(
    catalog_holder: SufficiencyRuntime, *, batch_size: int
):
    def prepare_initial_batch(state: Phase13CaseState) -> dict[str, Any]:
        items = applicable_items(catalog_holder.catalog, state.selected_checklist_ids)
        fact_evidence = _as_fact_evidence_map(state.fact_evidence)
        candidates = select_question_candidates(
            items, fact_evidence, state.asked_initial_fact_keys, batch_size=batch_size
        )
        questions = [
            InitialQuestion(
                fact_key=item.fact_key,
                cau_hoi=item.cau_hoi,
                vi_sao_hoi=item.vi_sao_hoi,
                allowed_values=item.allowed_values,
                value_labels=item.value_labels,
            )
            for item in candidates
        ]
        return {
            "pending_initial_questions": [
                question.model_dump(mode="json") for question in questions
            ],
            "audit_log": [
                {
                    "node": "prepare_initial_batch",
                    "fact_keys": [question.fact_key for question in questions],
                }
            ],
        }

    return prepare_initial_batch


def _make_intake_initial_clarify(runtime: SufficiencyRuntime, *, cache_mode: str):
    def intake_initial_clarify(state: Phase13CaseState) -> dict[str, Any]:
        questions = [
            question
            if isinstance(question, InitialQuestion)
            else InitialQuestion.model_validate(question)
            for question in state.pending_initial_questions
        ]
        assert questions, "prepare_initial_batch guarantees a non-empty batch"
        # Nothing above this line has any side effect: LangGraph re-executes
        # this node from the start on resume, so only pure payload
        # construction may precede the interrupt call (agent-orchestration-
        # spec.md §3's rule, already followed by Phase 8's intake_clarify).
        raw_resume = interrupt(
            {
                "questions": [
                    {
                        "fact_key": question.fact_key,
                        "cau_hoi": question.cau_hoi,
                        "vi_sao_hoi": question.vi_sao_hoi,
                    }
                    for question in questions
                ]
            }
        )
        resume_payload = raw_resume if isinstance(raw_resume, dict) else {}
        raw_answer_map = resume_payload.get("answers")
        if not isinstance(raw_answer_map, dict):
            raw_answer_map = {}
        # A batch must match the checkpointed pending fact-key set; extra or
        # stale keys are simply never read (plan §8) -- only the current
        # pending `questions` set is ever iterated below.
        answers = {
            question.fact_key: (
                raw_answer_map[question.fact_key]
                if isinstance(raw_answer_map.get(question.fact_key), str)
                else ""
            )
            for question in questions
        }
        mapped = runtime.map_answer_batch(
            pending=questions, answers=answers, cache_mode=cache_mode
        )
        existing_evidence = _as_fact_evidence_map(state.fact_evidence)
        for question in questions:
            matched = mapped.get(question.fact_key)
            existing_evidence[question.fact_key] = IntakeFactEvidence(
                fact_key=question.fact_key,
                value=matched,
                resolution="known" if matched is not None else "explicit_unknown",
                origin="user_answer",
            )
        updated_facts = dict(state.facts)
        for question in questions:
            evidence = existing_evidence[question.fact_key]
            if evidence.resolution == "known":
                updated_facts[question.fact_key] = evidence.value
        return {
            "fact_evidence": {
                key: value.model_dump(mode="json")
                for key, value in existing_evidence.items()
            },
            "facts": updated_facts,
            "asked_initial_fact_keys": [
                *state.asked_initial_fact_keys,
                *(question.fact_key for question in questions),
            ],
            "pending_initial_questions": [],
            "initial_clarify_rounds": state.initial_clarify_rounds + 1,
            "audit_log": [
                {
                    "node": "intake_initial_clarify",
                    "asked_fact_keys": [question.fact_key for question in questions],
                    "resumed": True,
                    # Enum verdict only (known/explicit_unknown), never the
                    # raw answer text or matched value (plan §8: audit
                    # records only IDs/counts/mapping verdicts).
                    "resolutions": {
                        question.fact_key: existing_evidence[question.fact_key].resolution
                        for question in questions
                    },
                }
            ],
        }

    return intake_initial_clarify


def _make_finalize_sufficiency():
    def finalize_sufficiency(state: Phase13CaseState) -> dict[str, Any]:
        if state.loai_yeu_cau == "tra_cuu":
            return {
                "sufficiency_status": "NOT_APPLICABLE_TRA_CUU",
                "sufficiency_score": {},
                "audit_log": [{"node": "finalize_sufficiency", "case": "tra_cuu"}],
            }
        if not state.intake_ready:
            return {
                "audit_log": [
                    {"node": "finalize_sufficiency", "case": "phase12_blocked"}
                ],
            }
        intake_ready = state.sufficiency_status in ("SUFFICIENT", "EXHAUSTED_WITH_GAPS")
        return {
            "intake_ready": intake_ready,
            "audit_log": [
                {
                    "node": "finalize_sufficiency",
                    "case": "vu_viec",
                    "sufficiency_status": state.sufficiency_status,
                }
            ],
        }

    return finalize_sufficiency


def _component_entry_route(
    state: Phase13CaseState,
) -> Literal["select_checklists", "finalize_sufficiency"]:
    if not state.intake_ready or state.loai_yeu_cau == "tra_cuu":
        return "finalize_sufficiency"
    return "select_checklists"


def build_phase13_sufficiency_graph(
    runtime: SufficiencyRuntime,
    *,
    checkpointer: BaseCheckpointSaver,
    cache_mode: str = "read_write",
):
    """Compile the isolated Phase 13 component/sealed promotion target."""

    config = runtime.config
    graph = StateGraph(Phase13CaseState)
    graph.add_node(
        "select_checklists", _make_select_checklists(runtime, cache_mode=cache_mode)
    )
    graph.add_node(
        "extract_checklist_facts",
        _make_extract_checklist_facts(runtime, cache_mode=cache_mode),
    )
    graph.add_node(
        "assess_sufficiency",
        _make_assess_sufficiency(
            runtime,
            threshold=config.sufficiency_threshold,
            batch_size=config.max_batch_size,
            max_rounds=config.max_initial_clarify_rounds,
        ),
    )
    graph.add_node(
        "prepare_initial_batch",
        _make_prepare_initial_batch(runtime, batch_size=config.max_batch_size),
    )
    graph.add_node(
        "intake_initial_clarify",
        _make_intake_initial_clarify(runtime, cache_mode=cache_mode),
    )
    graph.add_node("finalize_sufficiency", _make_finalize_sufficiency())
    # Route from a tiny pure entry node so a blocked/tra_cuu case never
    # calls the model, while vu_viec does (mirrors Phase 12's
    # route_case_context pattern).
    graph.add_node("route_entry", lambda _state: {})
    graph.set_entry_point("route_entry")
    graph.add_conditional_edges(
        "route_entry",
        _component_entry_route,
        {
            "select_checklists": "select_checklists",
            "finalize_sufficiency": "finalize_sufficiency",
        },
    )
    graph.add_edge("select_checklists", "extract_checklist_facts")
    graph.add_edge("extract_checklist_facts", "assess_sufficiency")
    graph.add_conditional_edges(
        "assess_sufficiency",
        _assess_route,
        {
            "prepare_initial_batch": "prepare_initial_batch",
            "finalize_sufficiency": "finalize_sufficiency",
        },
    )
    graph.add_edge("prepare_initial_batch", "intake_initial_clarify")
    graph.add_edge("intake_initial_clarify", "assess_sufficiency")
    graph.add_edge("finalize_sufficiency", END)
    return graph.compile(checkpointer=checkpointer)


def build_phase13_full_graph(
    specialist_runtime: SpecialistRuntime,
    intake_runtime: IntakeClassifierRuntime,
    fact_extractor_runtime: NarrativeFactExtractionRuntime,
    rewriter_runtime: QuestionRewriteRuntime,
    context_runtime: CaseContextExtractionRuntime,
    sufficiency_runtime: SufficiencyRuntime,
    *,
    checkpointer: BaseCheckpointSaver,
    upstream_cache_mode: str = "read_write",
    context_cache_mode: str = "read_write",
    sufficiency_cache_mode: str = "read_write",
):
    """Compile the non-gating full Phase 9-13 compatibility composition."""

    from legal_poc.intake_graph_phase12 import (
        _classification_is_resolved,  # noqa: F401  (imported for parity/clarity only)
        _full_context_route,
        _make_classify_loai_yeu_cau_12,
    )

    config = sufficiency_runtime.config
    graph = StateGraph(Phase13CaseState)
    graph.add_node(
        "classify_loai_yeu_cau",
        _make_classify_loai_yeu_cau_12(intake_runtime, cache_mode=upstream_cache_mode),
    )
    graph.add_node(
        "extract_case_context",
        _make_extract_case_context(context_runtime, cache_mode=context_cache_mode),
    )
    graph.add_node(
        "extract_narrative_facts",
        _make_extract_narrative_facts(
            fact_extractor_runtime, cache_mode=upstream_cache_mode
        ),
    )
    graph.add_node(
        "rewrite_question",
        _make_rewrite_question(rewriter_runtime, cache_mode=upstream_cache_mode),
    )
    graph.add_node("pre_close_case_file", _make_pre_close_case_file())
    graph.add_node(
        "select_checklists",
        _make_select_checklists(sufficiency_runtime, cache_mode=sufficiency_cache_mode),
    )
    graph.add_node(
        "extract_checklist_facts",
        _make_extract_checklist_facts(
            sufficiency_runtime, cache_mode=sufficiency_cache_mode
        ),
    )
    graph.add_node(
        "assess_sufficiency",
        _make_assess_sufficiency(
            sufficiency_runtime,
            threshold=config.sufficiency_threshold,
            batch_size=config.max_batch_size,
            max_rounds=config.max_initial_clarify_rounds,
        ),
    )
    graph.add_node(
        "prepare_initial_batch",
        _make_prepare_initial_batch(sufficiency_runtime, batch_size=config.max_batch_size),
    )
    graph.add_node(
        "intake_initial_clarify",
        _make_intake_initial_clarify(sufficiency_runtime, cache_mode=sufficiency_cache_mode),
    )
    graph.add_node("finalize_sufficiency", _make_finalize_sufficiency())
    graph.add_node(
        "specialist_call",
        _make_specialist_call(specialist_runtime, cache_mode=upstream_cache_mode),
    )
    graph.add_node(
        "intake_clarify",
        _make_intake_clarify(specialist_runtime, cache_mode=upstream_cache_mode),
    )
    graph.set_entry_point("classify_loai_yeu_cau")
    graph.add_conditional_edges(
        "classify_loai_yeu_cau",
        _full_context_route,
        {
            "extract_case_context": "extract_case_context",
            "pre_close_case_file": "pre_close_case_file",
        },
    )
    graph.add_edge("extract_case_context", "extract_narrative_facts")
    graph.add_edge("extract_narrative_facts", "rewrite_question")
    graph.add_edge("rewrite_question", "pre_close_case_file")
    graph.add_conditional_edges(
        "pre_close_case_file",
        _component_entry_route,
        {
            "select_checklists": "select_checklists",
            "finalize_sufficiency": "finalize_sufficiency",
        },
    )
    graph.add_edge("select_checklists", "extract_checklist_facts")
    graph.add_edge("extract_checklist_facts", "assess_sufficiency")
    graph.add_conditional_edges(
        "assess_sufficiency",
        _assess_route,
        {
            "prepare_initial_batch": "prepare_initial_batch",
            "finalize_sufficiency": "finalize_sufficiency",
        },
    )
    graph.add_edge("prepare_initial_batch", "intake_initial_clarify")
    graph.add_edge("intake_initial_clarify", "assess_sufficiency")

    def _post_sufficiency_route(
        state: Phase13CaseState,
    ) -> Literal["specialist_call", "__end__"]:
        return "specialist_call" if state.intake_ready else END

    graph.add_conditional_edges(
        "finalize_sufficiency",
        _post_sufficiency_route,
        {"specialist_call": "specialist_call", END: END},
    )
    graph.add_conditional_edges(
        "specialist_call",
        _gather_route,
        {"intake_clarify": "intake_clarify", END: END},
    )
    graph.add_edge("intake_clarify", "specialist_call")
    return graph.compile(checkpointer=checkpointer)
