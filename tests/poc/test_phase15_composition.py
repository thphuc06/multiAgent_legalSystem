from __future__ import annotations

import hashlib
from typing import Any

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command
from legal_poc.case_file_models import CaseContextExtraction, Party
from legal_poc.intake_graph_phase15 import build_phase15_full_graph
from legal_poc.io_utils import canonical_json_hash
from legal_poc.phase7_models import EvidenceExtract
from legal_poc.phase15_models import Phase15CaseState
from legal_poc.phase15_runtime import (
    CapturedSpecialistAttempt,
    Phase15SpecialistExecution,
    _opinion_evidence,
    aggregate_single_domain,
    build_legal_opinion,
    communicate,
    format_citation,
    verify_final_aggregate,
)
from legal_poc.specialist_models import (
    SpecialistAttempt,
    SpecialistInput,
    SpecialistIssue,
    SpecialistOutput,
)
from test_intake_graph_phase9 import ScriptedIntakeClassifierRuntime
from test_intake_graph_phase10 import ScriptedNarrativeFactExtractionRuntime
from test_intake_graph_phase11 import ScriptedQuestionRewriteRuntime
from test_intake_graph_phase12 import ScriptedCaseContextRuntime
from test_intake_graph_phase13 import ScriptedSufficiencyRuntime
from test_specialist_engine import (
    CONTRACT_HASH,
    _make_item,
    _make_ready_output,
    _verified_result,
)

SPECIALIST_RUN = "c" * 64


def test_opinion_evidence_selects_the_quote_most_relevant_to_the_answer() -> None:
    item = _make_item(
        owner_id="khoan:dieu:139264:main:41:1",
        dieu_id="dieu:139264:main:41",
        source_doc_name="Bộ luật Lao động 2019",
        text="Phải nhận người lao động trở lại làm việc theo hợp đồng lao động.",
    )
    remedy_text = "Phải trả tiền lương và một khoản tiền tương ứng với tiền lương."
    remedy_extract = EvidenceExtract(
        extract_id="extract_02_01",
        text=remedy_text,
        text_sha256=hashlib.sha256(remedy_text.encode("utf-8")).hexdigest(),
    )
    item = item.model_copy(update={"extracts": [*item.extracts, remedy_extract]})
    packet = _make_ready_output([item]).packet
    assert packet is not None

    evidence = _opinion_evidence(
        packet,
        [item.evidence_id],
        support_context="Có phải trả khoản tiền tương ứng và bồi thường tiền lương không?",
    )

    assert evidence[0].supporting_quote == remedy_text


def _answered_execution(
    *,
    request_id: str = "phase15",
    question: str = "Thời gian thử việc tối đa là bao lâu?",
) -> Phase15SpecialistExecution:
    item = _make_item(
        owner_id="khoan:dieu:139264:main:25:1",
        dieu_id="dieu:139264:main:25",
        source_doc_name="Bộ luật Lao động 2019",
        text="Thời gian thử việc do hai bên thỏa thuận theo tính chất công việc.",
    )
    retrieval = _make_ready_output([item], request_id=request_id)
    verification = _verified_result()
    verification = verification.model_copy(
        update={
            "request_id": request_id,
            "source_run_id": retrieval.run_id,
            "source_result_sha256": retrieval.result_sha256,
        }
    )
    request = SpecialistInput(
        request_id=request_id,
        question=question,
        domain="lao_dong",
        as_of_date=None,
        facts={},
        specialist_contract_hash=CONTRACT_HASH,
    )
    issue = SpecialistIssue(
        issue="Thời gian thử việc",
        citations=[item.evidence_id],
        owner_ids=[item.owner_id],
        application="Quy định về thử việc được đối chiếu trực tiếp với câu hỏi.",
        conclusion="Thời gian thử việc phụ thuộc vào nhóm công việc theo luật.",
        confidence=0.8,
        assumptions=["Chưa xét thỏa ước lao động tập thể riêng."],
    )
    output = SpecialistOutput(
        schema_version="1.0",
        run_id=SPECIALIST_RUN,
        result_sha256=SPECIALIST_RUN,
        specialist_contract_hash=CONTRACT_HASH,
        request=request,
        status="ANSWERED",
        issue=issue,
        abstention_reason=None,
        verdict_trace=["DU"],
        open_question=None,
        attempts=[
            SpecialistAttempt(
                attempt=1,
                query=question,
                retrieval_run_id=retrieval.run_id,
                verification_run_id=verification.run_id,
                verification_status="VERIFIED",
                verdict="DU",
                checklist=None,
                outcome="ACCEPT",
                reason_code="DU",
            )
        ],
        model_calls=2,
        tool_calls=1,
        budget_compliant=True,
        total_latency_ms=1,
    )
    return Phase15SpecialistExecution(
        output=output,
        trace=[
            CapturedSpecialistAttempt(
                retrieval_output=retrieval,
                verification_result=verification,
            )
        ],
    )


def _abstain_execution(request_id: str = "phase15abs") -> Phase15SpecialistExecution:
    request = SpecialistInput(
        request_id=request_id,
        question="Câu hỏi ngoài phạm vi bằng chứng",
        domain="lao_dong",
        as_of_date=None,
        facts={},
        specialist_contract_hash=CONTRACT_HASH,
    )
    output = SpecialistOutput(
        schema_version="1.0",
        run_id=SPECIALIST_RUN,
        result_sha256=SPECIALIST_RUN,
        specialist_contract_hash=CONTRACT_HASH,
        request=request,
        status="ABSTAIN",
        issue=None,
        abstention_reason="EVIDENCE_ABSTAIN",
        verdict_trace=[],
        open_question=None,
        attempts=[],
        model_calls=0,
        tool_calls=1,
        budget_compliant=True,
        total_latency_ms=1,
    )
    return Phase15SpecialistExecution(output=output, trace=[])


def _compose(execution: Phase15SpecialistExecution):
    opinion = build_legal_opinion(execution)
    aggregate = aggregate_single_domain([opinion])
    supporting = execution.supporting_attempt()
    result = verify_final_aggregate(
        opinion,
        aggregate,
        specialist_output=execution.output,
        packet=(supporting.retrieval_output.packet if supporting else None),
        verification=(supporting.verification_result if supporting else None),
    )
    return opinion, aggregate, result


def test_answered_composition_preserves_verified_evidence_and_five_sections() -> None:
    opinion, aggregate, result = _compose(_answered_execution())
    assert result.status == "PASS"
    assert result.checked_evidence_ids == ["evidence_01"]
    assert aggregate.issue == opinion.issue
    assert aggregate.evidence == opinion.evidence
    answer = communicate(aggregate, result)
    assert answer.status == "ANSWER"
    assert list(answer.sections) == [
        "ket_luan",
        "vi_sao",
        "ban_nen_lam_gi",
        "gia_dinh_va_gioi_han",
        "disclaimer",
    ]
    assert "Điều 25" in answer.final_answer
    assert "Bộ luật Lao động 2019" in answer.final_answer
    assert answer.final_answer.count("## ") == 5


def test_accepted_attempt_is_linked_by_both_retrieval_and_verification_run_id() -> None:
    execution = _answered_execution()
    wrong = execution.trace[0].model_copy(
        update={
            "verification_result": execution.trace[0].verification_result.model_copy(
                update={"run_id": "d" * 64, "result_sha256": "d" * 64}
            )
        }
    )
    mismatched = execution.model_copy(update={"trace": [wrong]})
    assert mismatched.supporting_attempt() is None
    opinion, _, result = _compose(mismatched)
    assert opinion.evidence_verification_status == "MISSING"
    assert result.status == "FAIL"
    assert "MISSING_VERIFIED_PACKET" in result.defect_codes


def test_tampered_aggregate_fails_closed() -> None:
    execution = _answered_execution()
    opinion = build_legal_opinion(execution)
    aggregate = aggregate_single_domain([opinion])
    assert aggregate.issue is not None
    altered_issue = aggregate.issue.model_copy(update={"conclusion": "Kết luận đã bị đổi."})
    tampered = aggregate.model_copy(update={"issue": altered_issue})
    supporting = execution.supporting_attempt()
    assert supporting is not None and supporting.retrieval_output.packet is not None
    result = verify_final_aggregate(
        opinion,
        tampered,
        specialist_output=execution.output,
        packet=supporting.retrieval_output.packet,
        verification=supporting.verification_result,
    )
    assert result.status == "FAIL"
    assert "PASSTHROUGH_CONTENT_CHANGED" in result.defect_codes
    safe = communicate(tampered, result)
    assert safe.status == "SAFE_FAILURE"
    assert "Kết luận đã bị đổi" not in safe.final_answer


def test_rehashed_tampered_opinion_still_fails_against_raw_specialist_output() -> None:
    execution = _answered_execution()
    opinion = build_legal_opinion(execution)
    assert opinion.issue is not None
    changed_issue = opinion.issue.model_copy(update={"application": "Nội dung bị đổi."})
    tampered = opinion.model_copy(update={"issue": changed_issue, "opinion_id": "0" * 64})
    tampered = tampered.model_copy(
        update={
            "opinion_id": canonical_json_hash(
                tampered.model_dump(mode="json", exclude={"opinion_id"})
            )
        }
    )
    aggregate = aggregate_single_domain([tampered])
    supporting = execution.supporting_attempt()
    assert supporting is not None and supporting.retrieval_output.packet is not None
    result = verify_final_aggregate(
        tampered,
        aggregate,
        specialist_output=execution.output,
        packet=supporting.retrieval_output.packet,
        verification=supporting.verification_result,
    )
    assert result.status == "FAIL"
    assert "SPECIALIST_ISSUE_CHANGED" in result.defect_codes


def test_missing_or_unknown_evidence_fails_closed() -> None:
    execution = _answered_execution()
    opinion = build_legal_opinion(execution).model_copy(update={"evidence": []})
    aggregate = aggregate_single_domain([opinion])
    supporting = execution.supporting_attempt()
    assert supporting is not None and supporting.retrieval_output.packet is not None
    result = verify_final_aggregate(
        opinion,
        aggregate,
        specialist_output=execution.output,
        packet=supporting.retrieval_output.packet,
        verification=supporting.verification_result,
    )
    assert result.status == "FAIL"
    assert "CITATION_ORDER_OR_MEMBERSHIP_MISMATCH" in result.defect_codes


def test_abstention_remains_an_abstention_without_retrieval_replay() -> None:
    _, aggregate, result = _compose(_abstain_execution())
    assert result.status == "PASS"
    answer = communicate(aggregate, result)
    assert answer.status == "ABSTAIN"
    assert "Chưa đủ căn cứ" in answer.final_answer


def test_citation_formatter_orders_article_paragraph_point_then_source() -> None:
    opinion = build_legal_opinion(_answered_execution())
    evidence = opinion.evidence[0]
    evidence = evidence.model_copy(
        update={
            "citation": evidence.citation.model_copy(
                update={"diem_ids": ["diem:khoan:dieu:139264:main:25:1:a"]}
            )
        }
    )
    assert format_citation(evidence) == "Điều 25 Khoản 1 Điểm a Bộ luật Lao động 2019"


class ScriptedPhase15SpecialistRuntime:
    runtime_contract_hash = CONTRACT_HASH
    document_titles: dict[str, str] = {}

    def __init__(self) -> None:
        self.requests: list[SpecialistInput] = []

    def invoke(
        self,
        request: SpecialistInput,
        *,
        cache_mode: str = "read_write",
    ) -> Phase15SpecialistExecution:
        self.requests.append(request)
        return _answered_execution(request_id=request.request_id, question=request.question)

    def classify_fact_value(
        self,
        *,
        fact_key: str,
        raw_answer: str,
        cache_mode: str = "read_write",
    ) -> str | None:
        return raw_answer if raw_answer in {"a", "b"} else None


def _graph(
    specialist_runtime: ScriptedPhase15SpecialistRuntime,
    sufficiency_runtime: ScriptedSufficiencyRuntime,
    *,
    classification: str,
):
    return build_phase15_full_graph(
        specialist_runtime,  # type: ignore[arg-type]
        ScriptedIntakeClassifierRuntime(decision=classification),  # type: ignore[arg-type]
        ScriptedNarrativeFactExtractionRuntime({}),  # type: ignore[arg-type]
        ScriptedQuestionRewriteRuntime(cleaned=None),  # type: ignore[arg-type]
        ScriptedCaseContextRuntime(
            CaseContextExtraction(parties=[Party(role="nguoi_lao_dong", la_user=True, mo_ta="Tôi")])
        ),  # type: ignore[arg-type]
        sufficiency_runtime,  # type: ignore[arg-type]
        checkpointer=InMemorySaver(),
        upstream_cache_mode="bypass",
        context_cache_mode="bypass",
        sufficiency_cache_mode="bypass",
    )


def _state(case_id: str, question: str) -> Phase15CaseState:
    return Phase15CaseState(
        case_id=case_id,
        question=question,
        question_of_user=question,
        narrative_raw=question,
        domain="lao_dong",
        intake_domain_hint="lao_dong",
        consultation_date="2026-08-08",
    )


def test_full_graph_tra_cuu_reaches_communicator() -> None:
    specialist = ScriptedPhase15SpecialistRuntime()
    sufficiency = ScriptedSufficiencyRuntime(selection_result=([], False))
    graph = _graph(specialist, sufficiency, classification="tra_cuu")
    result = graph.invoke(
        _state("p15tracuu", "Thời gian thử việc tối đa là bao lâu?"),
        config={"configurable": {"thread_id": "p15tracuu"}},
    )
    assert result["final_verification"]["status"] == "PASS"
    assert result["communicator_output"]["status"] == "ANSWER"
    assert "## Kết luận" in result["final_answer"]
    assert [row["node"] for row in result["audit_log"]][-3:] == [
        "aggregator",
        "verifier",
        "communicator",
    ]


def test_full_graph_resumes_intake_then_finishes_final_answer() -> None:
    specialist = ScriptedPhase15SpecialistRuntime()
    sufficiency = ScriptedSufficiencyRuntime(selection_result=(["c2"], True))
    graph = _graph(specialist, sufficiency, classification="vu_viec")
    config: dict[str, Any] = {"configurable": {"thread_id": "p15resume"}}
    paused = graph.invoke(
        _state("p15resume", "Tôi bị cho thôi việc và muốn biết quyền lợi."),
        config=config,
    )
    assert "__interrupt__" in paused
    resumed = graph.invoke(
        Command(resume={"answers": {"fact_three": "a", "fact_four": "a"}}),
        config=config,
    )
    assert resumed["sufficiency_status"] == "SUFFICIENT"
    assert resumed["final_verification"]["status"] == "PASS"
    assert resumed["final_answer"].startswith("## Kết luận")
    assert len(specialist.requests) == 1
