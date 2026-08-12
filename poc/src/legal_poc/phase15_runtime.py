"""Bounded Phase 15 composition runtimes.

No function in this module performs retrieval on its own.  The capture wrapper
records the retrieval/verification pair already used by ``run_specialist`` so
downstream composition never needs to retrieve again.
"""

from __future__ import annotations

import functools
import hashlib
import json
import re
from collections.abc import Mapping

from pydantic import Field

from legal_poc.benefit_calculator import calculate_benefit
from legal_poc.io_utils import canonical_json_hash
from legal_poc.models import StrictModel
from legal_poc.phase7_models import EvidenceExtract, EvidencePacket
from legal_poc.phase15_models import (
    AggregatedOpinion,
    CommunicatorOutput,
    FinalVerification,
    LegalOpinion,
    OpinionEvidence,
)
from legal_poc.retrieval_agent_models import RetrievalAgentOutput
from legal_poc.specialist_engine import run_specialist
from legal_poc.specialist_lao_dong import (
    SPECIALIST_NAME,
    SpecialistRuntime,
    VerificationBackedTools,
)
from legal_poc.specialist_models import SpecialistInput, SpecialistOutput
from legal_poc.verification import VerificationRuntime
from legal_poc.verification_models import VerificationResult

# TODO: risk-compliance.md chưa viết. This is deliberately a visible POC
# placeholder, not an approved legal disclaimer.
POC_DISCLAIMER = (
    "Thông báo POC chưa được phê duyệt pháp chế: nội dung này chỉ phục vụ thử "
    "nghiệm kỹ thuật, không thay thế tư vấn của luật sư và không phải ý kiến "
    "pháp lý chính thức."
)


class CapturedSpecialistAttempt(StrictModel):
    retrieval_output: RetrievalAgentOutput
    verification_result: VerificationResult


class Phase15SpecialistExecution(StrictModel):
    output: SpecialistOutput
    trace: list[CapturedSpecialistAttempt] = Field(max_length=3)

    def supporting_attempt(self) -> CapturedSpecialistAttempt | None:
        accepted = next(
            (attempt for attempt in reversed(self.output.attempts) if attempt.outcome == "ACCEPT"),
            None,
        )
        if accepted is None:
            return None
        return next(
            (
                row
                for row in self.trace
                if row.verification_result.run_id == accepted.verification_run_id
                and row.retrieval_output.run_id == accepted.retrieval_run_id
            ),
            None,
        )


class _CapturingTools:
    def __init__(self, inner: VerificationBackedTools) -> None:
        self._inner = inner
        self.trace: list[CapturedSpecialistAttempt] = []

    def retrieve_and_verify(
        self,
        query: str,
        *,
        domain: str,
        as_of_date: str | None,
    ) -> tuple[RetrievalAgentOutput, VerificationResult]:
        output, result = self._inner.retrieve_and_verify(
            query,
            domain=domain,
            as_of_date=as_of_date,
        )
        self.trace.append(
            CapturedSpecialistAttempt(
                retrieval_output=output,
                verification_result=result,
            )
        )
        return output, result

    def describe_document(self, doc_name: str) -> str | None:
        return self._inner.describe_document(doc_name)


class Phase15SpecialistRuntime:
    """Add evidence capture while preserving the existing specialist engine."""

    def __init__(self, specialist_runtime: SpecialistRuntime) -> None:
        self._runtime = specialist_runtime
        self.runtime_contract_hash = specialist_runtime.runtime_contract_hash

    @property
    def verification_runtime(self) -> VerificationRuntime:
        # Phase 13.3's dynamic sufficiency fallback needs the same
        # retrieval/verification stack the specialist itself uses, without
        # duplicating construction (document/phase13-3-grounded-dynamic-
        # sufficiency-plan.md).
        return self._runtime.verification_runtime

    @property
    def document_titles(self) -> Mapping[str, str]:
        # doc_name -> tieu_de, for citation display (see format_citation).
        return self._runtime.verification_runtime.retrieval_runtime.document_titles

    def invoke(
        self,
        value: SpecialistInput,
        *,
        cache_mode: str = "read_write",
    ) -> Phase15SpecialistExecution:
        tools = _CapturingTools(
            VerificationBackedTools(
                self._runtime.verification_runtime,
                request_prefix=value.request_id,
                cache_mode=cache_mode,
            )
        )
        self._runtime.relevance_planner.cache_mode = cache_mode
        self._runtime.conclude_planner.cache_mode = cache_mode
        benefit_calculator = (
            functools.partial(
                calculate_benefit,
                formulas=self._runtime.labor_formulas,
            )
            if self._runtime.labor_formulas is not None
            else None
        )
        output = run_specialist(
            value,
            tools=tools,
            relevance_planner=self._runtime.relevance_planner,
            conclude_planner=self._runtime.conclude_planner,
            checklist_config=self._runtime.config.checklist,
            budgets=self._runtime.config.budgets,
            specialist_contract_hash=self._runtime.runtime_contract_hash,
            specialist_name=SPECIALIST_NAME,
            fact_catalog=self._runtime.fact_catalog.entries,
            benefit_calculator=benefit_calculator,
        )
        return Phase15SpecialistExecution(output=output, trace=tools.trace)

    def classify_fact_value(
        self,
        *,
        fact_key: str,
        raw_answer: str,
        cache_mode: str = "read_write",
    ) -> str | None:
        return self._runtime.classify_fact_value(
            fact_key=fact_key,
            raw_answer=raw_answer,
            cache_mode=cache_mode,
        )


def _hash_payload(model: StrictModel, *, id_field: str) -> str:
    payload = model.model_dump(mode="json", exclude={id_field})
    return canonical_json_hash(payload)


def _opinion_evidence(
    packet: EvidencePacket,
    evidence_ids: list[str],
    *,
    document_titles: Mapping[str, str] | None = None,
    support_context: str = "",
) -> list[OpinionEvidence]:
    by_id = {item.evidence_id: item for item in packet.items}
    titles = document_titles or {}
    context_tokens = re.findall(r"\w+", support_context.casefold(), flags=re.UNICODE)
    context_unigrams = set(context_tokens)
    context_bigrams = set(zip(context_tokens, context_tokens[1:], strict=False))
    result: list[OpinionEvidence] = []
    for evidence_id in evidence_ids:
        item = by_id.get(evidence_id)
        if item is None:
            continue

        def quote_score(
            index_and_extract: tuple[int, EvidenceExtract],
        ) -> tuple[int, int, int]:
            index, extract = index_and_extract
            text = extract.text
            tokens = re.findall(r"\w+", text.casefold(), flags=re.UNICODE)
            bigrams = set(zip(tokens, tokens[1:], strict=False))
            return (
                len(context_bigrams & bigrams),
                len(context_unigrams & set(tokens)),
                -index,
            )

        quote = max(enumerate(item.extracts), key=quote_score)[1]
        doc_name = item.citation.source_doc_name
        result.append(
            OpinionEvidence(
                evidence_id=item.evidence_id,
                owner_id=item.owner_id,
                citation=item.citation,
                text_sha256=item.text_sha256,
                provenance_sha256=item.provenance_sha256,
                supporting_quote=quote.text,
                supporting_quote_sha256=quote.text_sha256,
                source_doc_title=titles.get(doc_name),
            )
        )
    return result


def build_legal_opinion(
    execution: Phase15SpecialistExecution,
    *,
    document_titles: Mapping[str, str] | None = None,
) -> LegalOpinion:
    output = execution.output
    supporting = execution.supporting_attempt()
    if output.status == "ABSTAIN":
        draft = LegalOpinion(
            opinion_id="0" * 64,
            source_specialist="specialist_lao_dong",
            source_specialist_run_id=output.run_id,
            domain="lao_dong",
            status="ABSTAIN",
            issue=None,
            evidence=[],
            evidence_verification_status=(
                supporting.verification_result.status if supporting else "MISSING"
            ),
            source_retrieval_run_id=(supporting.retrieval_output.run_id if supporting else None),
            source_verification_run_id=(
                supporting.verification_result.run_id if supporting else None
            ),
            abstention_reason=output.abstention_reason or "SPECIALIST_ABSTAIN",
        )
    else:
        assert output.issue is not None
        packet = supporting.retrieval_output.packet if supporting else None
        evidence = (
            _opinion_evidence(
                packet,
                output.issue.citations,
                document_titles=document_titles,
                support_context=" ".join(
                    (
                        output.request.question,
                        output.issue.application,
                        output.issue.conclusion,
                    )
                ),
            )
            if packet
            else []
        )
        draft = LegalOpinion(
            opinion_id="0" * 64,
            source_specialist="specialist_lao_dong",
            source_specialist_run_id=output.run_id,
            domain="lao_dong",
            status="ANSWERED",
            issue=output.issue,
            evidence=evidence,
            evidence_verification_status=(
                supporting.verification_result.status if supporting else "MISSING"
            ),
            source_retrieval_run_id=(supporting.retrieval_output.run_id if supporting else None),
            source_verification_run_id=(
                supporting.verification_result.run_id if supporting else None
            ),
            abstention_reason=None,
        )
    return draft.model_copy(update={"opinion_id": _hash_payload(draft, id_field="opinion_id")})


def aggregate_single_domain(opinions: list[LegalOpinion]) -> AggregatedOpinion:
    if len(opinions) != 1:
        raise ValueError("Phase 15 single-domain Aggregator requires exactly one opinion")
    opinion = opinions[0]
    draft = AggregatedOpinion(
        aggregate_id="0" * 64,
        source_opinion_ids=[opinion.opinion_id],
        status="READY" if opinion.status == "ANSWERED" else "ABSTAIN",
        domain=opinion.domain,
        issue=opinion.issue,
        evidence=opinion.evidence,
        abstention_reason=opinion.abstention_reason,
    )
    return draft.model_copy(update={"aggregate_id": _hash_payload(draft, id_field="aggregate_id")})


def verify_final_aggregate(
    opinion: LegalOpinion,
    aggregate: AggregatedOpinion,
    *,
    specialist_output: SpecialistOutput,
    packet: EvidencePacket | None,
    verification: VerificationResult | None,
) -> FinalVerification:
    defects: list[str] = []
    if opinion.opinion_id != _hash_payload(opinion, id_field="opinion_id"):
        defects.append("OPINION_ID_MISMATCH")
    if aggregate.aggregate_id != _hash_payload(aggregate, id_field="aggregate_id"):
        defects.append("AGGREGATE_ID_MISMATCH")
    if aggregate.source_opinion_ids != [opinion.opinion_id]:
        defects.append("SOURCE_OPINION_MISMATCH")
    if opinion.source_specialist_run_id != specialist_output.run_id:
        defects.append("SOURCE_SPECIALIST_RUN_MISMATCH")
    if opinion.status != specialist_output.status:
        defects.append("SPECIALIST_STATUS_CHANGED")
    if opinion.issue != specialist_output.issue:
        defects.append("SPECIALIST_ISSUE_CHANGED")
    if opinion.abstention_reason != specialist_output.abstention_reason:
        defects.append("SPECIALIST_ABSTENTION_CHANGED")
    if aggregate.domain != opinion.domain:
        defects.append("DOMAIN_MISMATCH")
    if aggregate.issue != opinion.issue or aggregate.evidence != opinion.evidence:
        defects.append("PASSTHROUGH_CONTENT_CHANGED")

    checked_ids: list[str] = []
    if opinion.status == "ABSTAIN":
        if (
            aggregate.status != "ABSTAIN"
            or aggregate.abstention_reason != opinion.abstention_reason
        ):
            defects.append("ABSTENTION_NOT_PRESERVED")
    else:
        if aggregate.status != "READY":
            defects.append("ANSWER_NOT_READY")
        if packet is None or verification is None:
            defects.append("MISSING_VERIFIED_PACKET")
        else:
            if verification.status != "VERIFIED":
                defects.append("UPSTREAM_VERIFICATION_NOT_VERIFIED")
            if opinion.evidence_verification_status != "VERIFIED":
                defects.append("OPINION_VERIFICATION_STATUS_MISMATCH")
            if opinion.source_retrieval_run_id != verification.source_run_id:
                defects.append("RETRIEVAL_VERIFICATION_LINK_MISMATCH")
            if opinion.source_verification_run_id != verification.run_id:
                defects.append("VERIFICATION_RUN_ID_MISMATCH")
            by_id = {item.evidence_id: item for item in packet.items}
            issue = opinion.issue
            assert issue is not None
            if [row.evidence_id for row in opinion.evidence] != issue.citations:
                defects.append("CITATION_ORDER_OR_MEMBERSHIP_MISMATCH")
            if [row.owner_id for row in opinion.evidence] != issue.owner_ids:
                defects.append("OWNER_ALIGNMENT_MISMATCH")
            for row in opinion.evidence:
                checked_ids.append(row.evidence_id)
                item = by_id.get(row.evidence_id)
                if item is None:
                    defects.append("EVIDENCE_NOT_IN_PACKET")
                    continue
                if item.owner_id != row.owner_id or item.citation != row.citation:
                    defects.append("EVIDENCE_METADATA_MISMATCH")
                if item.text_sha256 != row.text_sha256:
                    defects.append("EVIDENCE_TEXT_HASH_CHANGED")
                if hashlib.sha256(item.text.encode("utf-8")).hexdigest() != item.text_sha256:
                    defects.append("PACKET_TEXT_HASH_INVALID")
                if item.provenance_sha256 != row.provenance_sha256:
                    defects.append("EVIDENCE_PROVENANCE_CHANGED")
                if not any(
                    extract.text == row.supporting_quote
                    and extract.text_sha256 == row.supporting_quote_sha256
                    for extract in item.extracts
                ):
                    defects.append("SUPPORTING_QUOTE_NOT_IN_PACKET")
                if (
                    hashlib.sha256(row.supporting_quote.encode("utf-8")).hexdigest()
                    != row.supporting_quote_sha256
                ):
                    defects.append("SUPPORTING_QUOTE_HASH_INVALID")

    defects = list(dict.fromkeys(defects))
    draft = FinalVerification(
        verification_id="0" * 64,
        status="FAIL" if defects else "PASS",
        aggregate_id=aggregate.aggregate_id,
        defect_codes=defects,
        checked_evidence_ids=checked_ids,
    )
    return draft.model_copy(
        update={"verification_id": _hash_payload(draft, id_field="verification_id")}
    )


def format_citation(evidence: OpinionEvidence) -> str:
    citation = evidence.citation
    parts = [f"Điều {citation.dieu_id.split(':')[-1]}"]
    if citation.khoan_id:
        parts.append(f"Khoản {citation.khoan_id.split(':')[-1]}")
    if citation.diem_ids:
        points = ", ".join(value.split(":")[-1] for value in citation.diem_ids)
        parts.append(f"Điểm {points}")
    # Prefer the real document title; fall back to the raw internal
    # doc_name only when no title was captured (lookup miss).
    parts.append(evidence.source_doc_title or citation.source_doc_name)
    return " ".join(parts)


def communicate(
    aggregate: AggregatedOpinion,
    verification: FinalVerification,
) -> CommunicatorOutput:
    if verification.status == "FAIL":
        sections = {
            "ket_luan": "Hệ thống chưa thể đưa ra kết luận an toàn.",
            "vi_sao": (
                "Kiểm tra cuối phát hiện lỗi liên kết hoặc toàn vẹn bằng chứng: "
                + ", ".join(verification.defect_codes)
                + "."
            ),
            "ban_nen_lam_gi": (
                "Vui lòng thử lại hoặc chuyển hồ sơ cho người có chuyên môn kiểm tra."
            ),
            "gia_dinh_va_gioi_han": (
                "Không có nội dung pháp lý nào được phát hành từ lượt chạy lỗi này."
            ),
            "disclaimer": POC_DISCLAIMER,
        }
        status = "SAFE_FAILURE"
    elif aggregate.status == "ABSTAIN":
        sections = {
            "ket_luan": "Chưa đủ căn cứ để trả lời câu hỏi này.",
            "vi_sao": f"Specialist đã dừng an toàn với lý do: {aggregate.abstention_reason}.",
            "ban_nen_lam_gi": (
                "Bổ sung dữ kiện hoặc tài liệu còn thiếu rồi thực hiện lại quy trình."
            ),
            "gia_dinh_va_gioi_han": (
                "Hệ thống không suy đoán nội dung pháp lý khi bằng chứng chưa đủ."
            ),
            "disclaimer": POC_DISCLAIMER,
        }
        status = "ABSTAIN"
    else:
        issue = aggregate.issue
        assert issue is not None
        citations = "\n".join(
            f"- {format_citation(row)} — “{row.supporting_quote}”" for row in aggregate.evidence
        )
        assumptions = (
            "\n".join(f"- {value}" for value in issue.assumptions)
            if issue.assumptions
            else "- Không có giả định bổ sung do specialist khai báo."
        )
        actions = [
            "Đối chiếu kết luận với hợp đồng, quyết định và tài liệu gốc của vụ việc.",
            "Lưu lại các tài liệu và mốc thời gian có liên quan.",
            "Trao đổi với luật sư hoặc cơ quan có thẩm quyền nếu vụ việc có "
            "tranh chấp hoặc rủi ro đáng kể.",
        ]
        if issue.amounts is not None:
            actions.insert(
                0,
                "Kết quả công cụ tính toán đã dùng: "
                + json.dumps(issue.amounts, ensure_ascii=False, sort_keys=True),
            )
        sections = {
            "ket_luan": issue.conclusion,
            "vi_sao": issue.application + "\n\nCăn cứ đã kiểm chứng:\n" + citations,
            "ban_nen_lam_gi": "\n".join(f"- {value}" for value in actions),
            "gia_dinh_va_gioi_han": (
                assumptions + "\n- Verifier Phase 15 chỉ xác nhận liên kết/toàn vẹn bằng chứng; "
                "chưa phải thẩm định pháp lý độc lập."
            ),
            "disclaimer": POC_DISCLAIMER,
        }
        status = "ANSWER"

    labels = [
        ("Kết luận", "ket_luan"),
        ("Vì sao", "vi_sao"),
        ("Bạn nên làm gì", "ban_nen_lam_gi"),
        ("Giả định & giới hạn", "gia_dinh_va_gioi_han"),
        ("Disclaimer", "disclaimer"),
    ]
    final_answer = "\n\n".join(f"## {label}\n{sections[key]}" for label, key in labels)
    return CommunicatorOutput(
        status=status,
        sections=sections,
        final_answer=final_answer,
        disclaimer_status="POC_PLACEHOLDER_PENDING_RISK_COMPLIANCE",
    )
