"""Phase 15 single-domain E2E graph composition.

This graph reuses the frozen Phase 9-13 nodes, then appends an evidence-aware
single-domain Aggregator, a deterministic final Verifier, and a Communicator.
It does not alter retrieval or any earlier phase module.
"""

from __future__ import annotations

from typing import Any, Literal

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, StateGraph

from legal_poc.case_context_extractor import CaseContextExtractionRuntime
from legal_poc.intake_classifier import IntakeClassifierRuntime
from legal_poc.intake_graph import MAX_CLARIFY_ROUNDS, _make_intake_clarify
from legal_poc.intake_graph_phase10 import _make_extract_narrative_facts
from legal_poc.intake_graph_phase11 import _make_rewrite_question
from legal_poc.intake_graph_phase12 import (
    _full_context_route,
    _make_classify_loai_yeu_cau_12,
    _make_extract_case_context,
    _make_pre_close_case_file,
)
from legal_poc.intake_graph_phase13 import (
    _assess_route,
    _component_entry_route,
    _make_assess_sufficiency,
    _make_extract_checklist_facts,
    _make_finalize_sufficiency,
    _make_intake_initial_clarify,
    _make_prepare_initial_batch,
    _make_select_checklists,
)
from legal_poc.narrative_fact_extractor import NarrativeFactExtractionRuntime
from legal_poc.phase7_models import EvidencePacket
from legal_poc.phase15_models import (
    AggregatedOpinion,
    FinalVerification,
    LegalOpinion,
    Phase15CaseState,
)
from legal_poc.phase15_runtime import (
    Phase15SpecialistExecution,
    Phase15SpecialistRuntime,
    aggregate_single_domain,
    build_legal_opinion,
    communicate,
    verify_final_aggregate,
)
from legal_poc.question_rewriter import QuestionRewriteRuntime
from legal_poc.specialist_models import SpecialistInput, SpecialistOutput
from legal_poc.sufficiency_runtime import SufficiencyRuntime
from legal_poc.verification_models import VerificationResult


def _make_phase15_specialist_call(
    runtime: Phase15SpecialistRuntime,
    *,
    cache_mode: str,
):
    def specialist_call(state: Phase15CaseState) -> dict[str, Any]:
        request = SpecialistInput(
            request_id=state.case_id,
            question=state.question,
            domain=state.domain,
            as_of_date=state.as_of_date,
            facts=state.facts,
            specialist_contract_hash=runtime.runtime_contract_hash,
        )
        execution = runtime.invoke(request, cache_mode=cache_mode)
        supporting = execution.supporting_attempt()
        return {
            "latest_output": execution.output.model_dump(mode="json"),
            "specialist_trace": [row.model_dump(mode="json") for row in execution.trace],
            "specialist_evidence_packet": (
                supporting.retrieval_output.packet.model_dump(mode="json")
                if supporting and supporting.retrieval_output.packet
                else None
            ),
            "specialist_verification": (
                supporting.verification_result.model_dump(mode="json") if supporting else None
            ),
            "audit_log": [
                {
                    "node": "specialist_call",
                    "status": execution.output.status,
                    "captured_attempt_count": len(execution.trace),
                    "has_exact_supporting_attempt": supporting is not None,
                }
            ],
        }

    return specialist_call


def _post_specialist_route(
    state: Phase15CaseState,
) -> Literal["intake_clarify", "aggregate"]:
    output = state.latest_output
    if (
        output is not None
        and output.get("open_question") is not None
        and state.clarify_rounds < MAX_CLARIFY_ROUNDS
    ):
        return "intake_clarify"
    return "aggregate"


def _aggregate(state: Phase15CaseState) -> dict[str, Any]:
    if state.latest_output is None:
        raise ValueError("Aggregator requires SpecialistOutput")
    execution = Phase15SpecialistExecution.model_validate(
        {"output": state.latest_output, "trace": state.specialist_trace}
    )
    opinion = build_legal_opinion(execution)
    aggregated = aggregate_single_domain([opinion])
    return {
        "opinions": [opinion.model_dump(mode="json")],
        "aggregated": aggregated.model_dump(mode="json"),
        "audit_log": [
            {
                "node": "aggregator",
                "strategy": aggregated.strategy,
                "status": aggregated.status,
                "source_opinion_ids": aggregated.source_opinion_ids,
            }
        ],
    }


def _verify(state: Phase15CaseState) -> dict[str, Any]:
    if len(state.opinions) != 1 or state.aggregated is None:
        raise ValueError("Verifier requires exactly one opinion and one aggregate")
    opinion = LegalOpinion.model_validate(state.opinions[0])
    aggregate = AggregatedOpinion.model_validate(state.aggregated)
    if state.latest_output is None:
        raise ValueError("Verifier requires the raw SpecialistOutput")
    specialist_output = SpecialistOutput.model_validate(state.latest_output)
    packet = (
        EvidencePacket.model_validate(state.specialist_evidence_packet)
        if state.specialist_evidence_packet is not None
        else None
    )
    upstream = (
        VerificationResult.model_validate(state.specialist_verification)
        if state.specialist_verification is not None
        else None
    )
    result = verify_final_aggregate(
        opinion,
        aggregate,
        specialist_output=specialist_output,
        packet=packet,
        verification=upstream,
    )
    return {
        "final_verification": result.model_dump(mode="json"),
        "audit_log": [
            {
                "node": "verifier",
                "status": result.status,
                "defect_codes": result.defect_codes,
                "structural_grounding_only": result.structural_grounding_only,
            }
        ],
    }


def _communicate(state: Phase15CaseState) -> dict[str, Any]:
    if state.aggregated is None or state.final_verification is None:
        raise ValueError("Communicator requires aggregate and final verification")
    aggregate = AggregatedOpinion.model_validate(state.aggregated)
    verification = FinalVerification.model_validate(state.final_verification)
    output = communicate(aggregate, verification)
    return {
        "communicator_output": output.model_dump(mode="json"),
        "final_answer": output.final_answer,
        "audit_log": [
            {
                "node": "communicator",
                "status": output.status,
                "disclaimer_status": output.disclaimer_status,
            }
        ],
    }


def build_phase15_full_graph(
    specialist_runtime: Phase15SpecialistRuntime,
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
    """Compile Phase 9-13 plus Phase 15's terminal composition nodes."""

    config = sufficiency_runtime.config
    graph = StateGraph(Phase15CaseState)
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
            fact_extractor_runtime,
            cache_mode=upstream_cache_mode,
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
            sufficiency_runtime,
            cache_mode=sufficiency_cache_mode,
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
        _make_prepare_initial_batch(
            sufficiency_runtime,
            batch_size=config.max_batch_size,
        ),
    )
    graph.add_node(
        "intake_initial_clarify",
        _make_intake_initial_clarify(
            sufficiency_runtime,
            cache_mode=sufficiency_cache_mode,
        ),
    )
    graph.add_node("finalize_sufficiency", _make_finalize_sufficiency())
    graph.add_node(
        "specialist_call",
        _make_phase15_specialist_call(
            specialist_runtime,
            cache_mode=upstream_cache_mode,
        ),
    )
    graph.add_node(
        "intake_clarify",
        _make_intake_clarify(specialist_runtime, cache_mode=upstream_cache_mode),
    )
    graph.add_node("aggregate", _aggregate)
    graph.add_node("verify", _verify)
    graph.add_node("communicate", _communicate)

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
        state: Phase15CaseState,
    ) -> Literal["specialist_call", "__end__"]:
        return "specialist_call" if state.intake_ready else END

    graph.add_conditional_edges(
        "finalize_sufficiency",
        _post_sufficiency_route,
        {"specialist_call": "specialist_call", END: END},
    )
    graph.add_conditional_edges(
        "specialist_call",
        _post_specialist_route,
        {"intake_clarify": "intake_clarify", "aggregate": "aggregate"},
    )
    graph.add_edge("intake_clarify", "specialist_call")
    graph.add_edge("aggregate", "verify")
    graph.add_edge("verify", "communicate")
    graph.add_edge("communicate", END)
    return graph.compile(checkpointer=checkpointer)
