"""Domain-agnostic self-grading core for a bounded legal-text specialist.

Implements the verdict state machine of `retrieval-aggregation-rules.md` §1
(`DU`/`THIEU_LUAT`/`LAC_DE`) on top of the already-sealed Retrieval/Evidence
(Phase 7.5) and Verification (Phase 7.6) pair. A domain binds this core with
a `DomainChecklistConfig` and concrete tool/planner implementations
(`specialist_lao_dong.py`); this module contains no domain-specific literal.
"""

from __future__ import annotations

import re
import time
import unicodedata
from collections.abc import Mapping, Sequence
from typing import Protocol

from legal_poc.benefit_calculator import BenefitCalculatorFn
from legal_poc.io_utils import canonical_json_hash
from legal_poc.phase7_models import EvidenceItem
from legal_poc.retrieval_agent_models import RetrievalAgentOutput
from legal_poc.specialist_models import (
    ChecklistResult,
    ConcludeDecision,
    DomainChecklistConfig,
    FactBranchEntry,
    NumericFormulaRoute,
    OpenQuestion,
    RelevanceGrade,
    SelfGradeVerdict,
    SpecialistAttempt,
    SpecialistBudgets,
    SpecialistInput,
    SpecialistIssue,
    SpecialistOutput,
)
from legal_poc.verification_models import VerificationResult

_ARTICLE_MENTION_PATTERN = re.compile(r"[Đđ]i[ềê]u\s+(\d{1,3})")


class SpecialistTools(Protocol):
    """Only the locked Phase 7.5 + Phase 7.6 surfaces, plus a title lookup
    used solely to build a bounded, fact-constrained rewrite query."""

    def retrieve_and_verify(
        self,
        query: str,
        *,
        domain: str,
        as_of_date: str | None,
    ) -> tuple[RetrievalAgentOutput, VerificationResult]: ...

    def describe_document(self, doc_name: str) -> str | None: ...


class RelevancePlanner(Protocol):
    def grade_relevance(
        self,
        question: str,
        items: Sequence[EvidenceItem],
    ) -> list[RelevanceGrade] | None:
        """Returns None on any invalid/failed model response. The engine
        treats None as a hard MODEL_SCHEMA_INVALID abstention — it must
        never be repaired by a silent default grade."""
        ...


class ConcludePlanner(Protocol):
    def apply_conclude(
        self,
        question: str,
        items: Sequence[EvidenceItem],
        *,
        fact_branch: FactBranchEntry | None = None,
    ) -> ConcludeDecision | None:
        """Returns None on any invalid/failed model response. The engine
        treats None as a hard MODEL_SCHEMA_INVALID abstention. When
        `fact_branch` is set the returned decision must populate
        `branch_conclusions` for every value in `fact_branch.fact_values`;
        the engine checks this deterministically and never trusts it blindly."""
        ...


def _normalize(value: str) -> str:
    return " ".join(unicodedata.normalize("NFC", value).casefold().split())


def _matches_any(value: str, patterns: Sequence[str]) -> bool:
    return any(re.search(pattern, value, flags=re.IGNORECASE) for pattern in patterns)


def _matching_numeric_routes(
    question: str, routes: Sequence[NumericFormulaRoute] | None
) -> list[NumericFormulaRoute]:
    if not routes:
        return []
    return [route for route in routes if _matches_any(question, route.patterns)]


def _extract_doc_name(node_id: str) -> str | None:
    parts = node_id.split(":")
    if not parts:
        return None
    if parts[0] == "van_ban" and len(parts) >= 2:
        return parts[1]
    if parts[0] in {"dieu", "khoan", "diem", "phien_ban"} and len(parts) >= 2:
        return parts[1]
    return None


def _edge_touches(edge: Mapping[str, object], *node_ids: str | None) -> bool:
    targets = {value for value in node_ids if value}
    return str(edge.get("from_id")) in targets or str(edge.get("to_id")) in targets


def _other_side(edge: Mapping[str, object], *node_ids: str | None) -> str | None:
    targets = {value for value in node_ids if value}
    from_id = str(edge.get("from_id"))
    to_id = str(edge.get("to_id"))
    if from_id not in targets:
        return from_id
    if to_id not in targets:
        return to_id
    return None


def _check_guidance_chain(
    primary: EvidenceItem,
    items: Sequence[EvidenceItem],
) -> tuple[bool | None, str | None]:
    """Returns (result, missing_target_node_id). None = not applicable."""

    citation = primary.citation
    own_ids = (primary.owner_id, citation.dieu_id, citation.khoan_id)
    scoped_edges = [
        edge
        for edge in primary.graph_edges
        if edge.get("type") == "HUONG_DAN"
        and isinstance(edge.get("properties"), dict)
        and edge["properties"].get("pham_vi") not in (None, "toan_van")
        and _edge_touches(edge, *own_ids)
    ]
    if not scoped_edges:
        return None, None
    covered_ids = {item.owner_id for item in items} | {
        item.citation.dieu_id for item in items
    }
    for edge in scoped_edges:
        other = _other_side(edge, *own_ids)
        if other is not None and other not in covered_ids:
            return False, other
    return True, None


def _run_checklist(
    primary: EvidenceItem,
    items: Sequence[EvidenceItem],
) -> tuple[ChecklistResult, str | None]:
    guidance_ok, missing_target = _check_guidance_chain(primary, items)
    checklist = ChecklistResult(
        c1_direct_provision=True,
        c2_temporal_version=True,
        c3_guidance_chain=guidance_ok,
        c4_no_unresolved_amendment=True,
        c5_numeric_requires_calculator=False,
    )
    return checklist, missing_target


def _article_numbers(text: str) -> set[str]:
    return {match.group(1) for match in _ARTICLE_MENTION_PATTERN.finditer(text)}


def _branch_candidate_ids(item: EvidenceItem) -> set[str]:
    ids = {item.owner_id, item.citation.dieu_id}
    if item.citation.khoan_id:
        ids.add(item.citation.khoan_id)
    ids.update(row.provision_id for row in item.subprovisions)
    return ids


def _find_fact_branch(
    items: Sequence[EvidenceItem],
    catalog: Sequence[FactBranchEntry],
) -> FactBranchEntry | None:
    """First catalog entry (author-controlled order, per
    `agent-orchestration-spec.md` §4.1's "ask about exactly one" rule) whose
    `owner_ids` intersects any evidence item's own id or any of its
    Khoản/Điểm subprovisions. Absence of a match is not evidence of a
    missing fact — it means this content simply never branches."""

    for entry in catalog:
        owner_id_set = set(entry.owner_ids)
        for item in items:
            if owner_id_set & _branch_candidate_ids(item):
                return entry
    return None


def _cited_article_numbers(items: Sequence[EvidenceItem], evidence_ids: Sequence[str]) -> set[str]:
    by_id = {item.evidence_id: item for item in items}
    numbers: set[str] = set()
    for evidence_id in evidence_ids:
        item = by_id.get(evidence_id)
        if item is None:
            continue
        doc_number = item.citation.dieu_id.split(":")[-1]
        numbers.add(doc_number)
    return numbers


def run_specialist(
    request: SpecialistInput,
    *,
    tools: SpecialistTools,
    relevance_planner: RelevancePlanner,
    conclude_planner: ConcludePlanner,
    checklist_config: DomainChecklistConfig,
    budgets: SpecialistBudgets,
    specialist_contract_hash: str,
    specialist_name: str = "",
    fact_catalog: Sequence[FactBranchEntry] = (),
    benefit_calculator: BenefitCalculatorFn | None = None,
) -> SpecialistOutput:
    """`specialist_name` and `fact_catalog` are threaded in by the domain
    wiring (e.g. `specialist_lao_dong.py`), never hardcoded here — this
    module stays domain-agnostic. An empty `fact_catalog` reproduces Phase
    7.7 behavior exactly (no THIEU_FACT branch can ever be reached).

    `benefit_calculator` is likewise optional and defaults to `None`: unless
    a caller passes both this *and* sets `checklist_config.numeric_formula_id`,
    a numeric-intent question still hits the original, unchanged
    `NUMERIC_ANSWER_REQUIRED` abstention below -- adding this parameter does
    not alter behavior for any existing caller that doesn't opt in."""

    started = time.perf_counter()
    model_calls = 0
    tool_calls = 0
    attempts: list[SpecialistAttempt] = []
    verdict_trace: list[SelfGradeVerdict] = []

    def finalize(
        *,
        status: str,
        issue: SpecialistIssue | None,
        abstention_reason: str | None,
        open_question: OpenQuestion | None = None,
    ) -> SpecialistOutput:
        budget_compliant = (
            model_calls <= budgets.max_model_calls
            and tool_calls <= budgets.max_reretrieve + 1
        )
        payload = {
            "schema_version": "1.0",
            "specialist_contract_hash": specialist_contract_hash,
            "request": request.model_dump(mode="json"),
            "status": status if budget_compliant else "ABSTAIN",
            "issue": issue.model_dump(mode="json") if issue and budget_compliant else None,
            "abstention_reason": (
                abstention_reason
                if budget_compliant
                else "REQUEST_BUDGET_EXCEEDED"
            ),
            "verdict_trace": list(verdict_trace),
            "open_question": (
                open_question.model_dump(mode="json")
                if open_question and budget_compliant
                else None
            ),
            "attempts": [row.model_dump(mode="json") for row in attempts],
            "model_calls": model_calls,
            "tool_calls": tool_calls,
            "budget_compliant": budget_compliant,
            "total_latency_ms": (time.perf_counter() - started) * 1000,
        }
        identity_payload = {
            key: value for key, value in payload.items() if key != "total_latency_ms"
        }
        result_sha256 = canonical_json_hash(identity_payload)
        return SpecialistOutput(run_id=result_sha256, result_sha256=result_sha256, **payload)

    matching_routes = _matching_numeric_routes(
        request.question, checklist_config.numeric_formula_routes
    )
    # Exactly one match resolves to that formula; zero or 2+ matches (the
    # question is ambiguous between formulas) both leave `numeric_route`
    # unresolved -- but `matching_routes` being non-empty still means the
    # question clearly names at least one formula-amount, so it must not
    # silently fall through to the ordinary non-numeric path either way.
    numeric_route = matching_routes[0] if len(matching_routes) == 1 else None
    numeric_intent = _matches_any(request.question, checklist_config.numeric_intent_patterns)
    calculator_configured = benefit_calculator is not None and numeric_route is not None
    if (numeric_intent or matching_routes) and not calculator_configured:
        return finalize(
            status="ABSTAIN",
            issue=None,
            abstention_reason="NUMERIC_ANSWER_REQUIRED",
        )

    def conclude(
        *,
        items: Sequence[EvidenceItem],
        known_ids: set[str],
        attempt_index: int,
        query: str,
        retrieval_output: RetrievalAgentOutput,
        verification_result: VerificationResult,
        checklist: ChecklistResult,
        exhausted_kind: SelfGradeVerdict | None,
        fact_branch: FactBranchEntry | None = None,
    ) -> SpecialistOutput:
        nonlocal model_calls, tool_calls
        verdict_label: SelfGradeVerdict = exhausted_kind or ("THIEU_FACT" if fact_branch else "DU")
        if model_calls >= budgets.max_model_calls:
            return finalize(
                status="ABSTAIN", issue=None, abstention_reason="REQUEST_BUDGET_EXCEEDED"
            )
        decision = conclude_planner.apply_conclude(
            request.question, items, fact_branch=fact_branch
        )
        model_calls += 1
        if decision is None:
            attempts.append(
                SpecialistAttempt(
                    attempt=attempt_index,
                    query=query,
                    retrieval_run_id=retrieval_output.run_id,
                    verification_run_id=verification_result.run_id,
                    verification_status=verification_result.status,
                    verdict=verdict_label,
                    checklist=checklist,
                    outcome="ABSTAIN",
                    reason_code="MODEL_SCHEMA_INVALID",
                )
            )
            return finalize(
                status="ABSTAIN", issue=None, abstention_reason="MODEL_SCHEMA_INVALID"
            )
        if any(evidence_id not in known_ids for evidence_id in decision.citations):
            attempts.append(
                SpecialistAttempt(
                    attempt=attempt_index,
                    query=query,
                    retrieval_run_id=retrieval_output.run_id,
                    verification_run_id=verification_result.run_id,
                    verification_status=verification_result.status,
                    verdict=verdict_label,
                    checklist=checklist,
                    outcome="ABSTAIN",
                    reason_code="UNKNOWN_CANDIDATE_ID",
                )
            )
            return finalize(
                status="ABSTAIN", issue=None, abstention_reason="UNKNOWN_CANDIDATE_ID"
            )
        if fact_branch is not None and set(decision.branch_conclusions or {}) != set(
            fact_branch.fact_values
        ):
            attempts.append(
                SpecialistAttempt(
                    attempt=attempt_index,
                    query=query,
                    retrieval_run_id=retrieval_output.run_id,
                    verification_run_id=verification_result.run_id,
                    verification_status=verification_result.status,
                    verdict=verdict_label,
                    checklist=checklist,
                    outcome="ABSTAIN",
                    reason_code="INCOMPLETE_BRANCH_COVERAGE",
                )
            )
            return finalize(
                status="ABSTAIN", issue=None, abstention_reason="INCOMPLETE_BRANCH_COVERAGE"
            )
        cited_numbers = _cited_article_numbers(items, decision.citations)
        mentioned_numbers = (
            _article_numbers(decision.application)
            | _article_numbers(decision.conclusion)
            | {
                number
                for text in (decision.branch_conclusions or {}).values()
                for number in _article_numbers(text)
            }
        )
        if mentioned_numbers - cited_numbers:
            attempts.append(
                SpecialistAttempt(
                    attempt=attempt_index,
                    query=query,
                    retrieval_run_id=retrieval_output.run_id,
                    verification_run_id=verification_result.run_id,
                    verification_status=verification_result.status,
                    verdict=verdict_label,
                    checklist=checklist,
                    outcome="ABSTAIN",
                    reason_code="UNGROUNDED_ARTICLE_MENTION",
                )
            )
            return finalize(
                status="ABSTAIN", issue=None, abstention_reason="UNGROUNDED_ARTICLE_MENTION"
            )
        attempts.append(
            SpecialistAttempt(
                attempt=attempt_index,
                query=query,
                retrieval_run_id=retrieval_output.run_id,
                verification_run_id=verification_result.run_id,
                verification_status=verification_result.status,
                verdict=verdict_label,
                checklist=checklist,
                outcome="ACCEPT",
                reason_code=verdict_label,
            )
        )
        if calculator_configured:
            assert benefit_calculator is not None and numeric_route is not None
            calc_result = benefit_calculator(numeric_route.formula_id, dict(request.facts))
            tool_calls += 1
            if calc_result.status == "THIEU_FACT":
                return finalize(
                    status="ABSTAIN",
                    issue=None,
                    abstention_reason="CALCULATOR_THIEU_FACT",
                )
            if calc_result.status != "OK":
                # REVIEW_PENDING / UNKNOWN_FORMULA / ERROR -- the calculator
                # itself already explains why in `dien_giai`; the engine
                # never guesses a number on its behalf.
                return finalize(
                    status="ABSTAIN",
                    issue=None,
                    abstention_reason="CALCULATOR_UNREVIEWED",
                )
            amounts = {
                "tool": "benefit_calculator",
                "formula_id": calc_result.formula_id,
                "inputs": dict(request.facts),
                "ket_qua": calc_result.ket_qua,
            }
        else:
            amounts = None
        assumptions = list(decision.assumptions)
        if exhausted_kind == "THIEU_LUAT":
            assumptions.append(checklist_config.thieu_luat_exhausted_assumption_text)
        elif exhausted_kind == "LAC_DE":
            assumptions.append(checklist_config.lac_de_exhausted_assumption_text)
        open_question: OpenQuestion | None = None
        conclusion_text = decision.conclusion
        if fact_branch is not None:
            # Deterministic composition, fixed catalog order — the model
            # never chooses which branch reads first, so no branch is
            # silently favored (retrieval-aggregation-rules.md §1.1's
            # "opinion tạm theo các nhánh giả định").
            ordered = "; ".join(
                f"Nếu {value}: {decision.branch_conclusions[value].strip()}"
                for value in fact_branch.fact_values
            )
            conclusion_text = f"{decision.conclusion.strip()} {ordered}."
            assumptions.append(
                f"Câu trả lời trên giả định theo từng khả năng của "
                f"'{fact_branch.fact_key}' vì thông tin này chưa được xác nhận "
                f"trong yêu cầu — đóng issue với assumption thay vì fact. "
                f"{fact_branch.vi_sao_hoi}"
            )
            open_question = OpenQuestion(
                tu_agent=specialist_name,
                fact_key=fact_branch.fact_key,
                cau_hoi=fact_branch.cau_hoi,
                vi_sao_hoi=fact_branch.vi_sao_hoi,
                re_nhanh=True,
            )
        by_id = {item.evidence_id: item for item in items}
        cited_items = [by_id[eid] for eid in decision.citations if eid in by_id]
        guidance_only = bool(cited_items) and all(
            item.citation.source_doc_name != checklist_config.root_doc_name
            for item in cited_items
        )
        confidence = _compute_confidence(
            checklist_config,
            thieu_luat_exhausted=exhausted_kind == "THIEU_LUAT",
            lac_de_exhausted=exhausted_kind == "LAC_DE",
            guidance_only=guidance_only,
            assumption_instead_of_fact=fact_branch is not None,
        )
        issue = SpecialistIssue(
            issue=request.question,
            citations=decision.citations,
            owner_ids=[by_id[eid].owner_id for eid in decision.citations],
            application=decision.application,
            conclusion=conclusion_text,
            confidence=confidence,
            assumptions=assumptions,
            amounts=amounts,
        )
        return finalize(
            status="ANSWERED", issue=issue, abstention_reason=None, open_question=open_question
        )

    query = request.question
    tried_queries = {_normalize(query)}
    max_attempts = budgets.max_reretrieve + 1

    for attempt_index in range(1, max_attempts + 1):
        retrieval_output, verification_result = tools.retrieve_and_verify(
            query, domain=request.domain, as_of_date=request.as_of_date
        )
        tool_calls += 1

        if verification_result.status != "VERIFIED":
            reason = (
                "EVIDENCE_REJECTED"
                if verification_result.status == "REJECTED"
                else "EVIDENCE_ABSTAIN"
            )
            attempts.append(
                SpecialistAttempt(
                    attempt=attempt_index,
                    query=query,
                    retrieval_run_id=retrieval_output.run_id,
                    verification_run_id=verification_result.run_id,
                    verification_status=verification_result.status,
                    verdict=None,
                    checklist=None,
                    outcome="ABSTAIN",
                    reason_code=reason,
                )
            )
            return finalize(status="ABSTAIN", issue=None, abstention_reason=reason)

        assert retrieval_output.packet is not None
        items = retrieval_output.packet.items
        primary = items[0]
        known_ids = {item.evidence_id for item in items}

        if model_calls >= budgets.max_relevance_grading_calls:
            return finalize(
                status="ABSTAIN", issue=None, abstention_reason="REQUEST_BUDGET_EXCEEDED"
            )
        grades = relevance_planner.grade_relevance(request.question, items)
        model_calls += 1
        if grades is None:
            attempts.append(
                SpecialistAttempt(
                    attempt=attempt_index,
                    query=query,
                    retrieval_run_id=retrieval_output.run_id,
                    verification_run_id=verification_result.run_id,
                    verification_status=verification_result.status,
                    verdict=None,
                    checklist=None,
                    outcome="ABSTAIN",
                    reason_code="MODEL_SCHEMA_INVALID",
                )
            )
            return finalize(
                status="ABSTAIN", issue=None, abstention_reason="MODEL_SCHEMA_INVALID"
            )
        if any(grade.evidence_id not in known_ids for grade in grades):
            return finalize(
                status="ABSTAIN", issue=None, abstention_reason="UNKNOWN_CANDIDATE_ID"
            )
        relevant_count = sum(1 for grade in grades if grade.relevant)
        relevance_ratio = relevant_count / len(grades) if grades else 0.0

        checklist, missing_target = _run_checklist(primary, items)

        if relevance_ratio <= checklist_config.relevance_threshold:
            verdict: SelfGradeVerdict = "LAC_DE"
        elif checklist.c3_guidance_chain is False:
            verdict = "THIEU_LUAT"
        else:
            verdict = "DU"

        fact_branch: FactBranchEntry | None = None
        if verdict == "DU" and fact_catalog:
            matched = _find_fact_branch(items, fact_catalog)
            if matched is not None:
                fact_value = request.facts.get(matched.fact_key)
                if fact_value is None or str(fact_value) not in matched.fact_values:
                    fact_branch = matched
                    verdict = "THIEU_FACT"
                # else: fact already known and valid — proceed as plain DU,
                # the specialist doesn't need to ask what it already knows.

        verdict_trace.append(verdict)

        if verdict in ("DU", "THIEU_FACT"):
            return conclude(
                items=items,
                known_ids=known_ids,
                attempt_index=attempt_index,
                query=query,
                retrieval_output=retrieval_output,
                verification_result=verification_result,
                checklist=checklist,
                exhausted_kind=None,
                fact_branch=fact_branch,
            )

        is_last_attempt = attempt_index >= max_attempts
        new_query = (
            None
            if is_last_attempt
            else _build_rewrite(verdict, query, missing_target, checklist_config, tools)
        )
        if new_query is None or _normalize(new_query) in tried_queries:
            # Budget exhausted, or no fact-constrained rewrite is possible:
            # per retrieval-aggregation-rules.md §1.1, this still proceeds to
            # APPLY/CONCLUDE with a mandatory assumption and confidence
            # penalty, it is not a clean abstention. `conclude()` records the
            # attempt itself (outcome ACCEPT/ABSTAIN as appropriate); do not
            # double-append here.
            return conclude(
                items=items,
                known_ids=known_ids,
                attempt_index=attempt_index,
                query=query,
                retrieval_output=retrieval_output,
                verification_result=verification_result,
                checklist=checklist,
                exhausted_kind=verdict,
            )

        attempts.append(
            SpecialistAttempt(
                attempt=attempt_index,
                query=query,
                retrieval_run_id=retrieval_output.run_id,
                verification_run_id=verification_result.run_id,
                verification_status=verification_result.status,
                verdict=verdict,
                checklist=checklist,
                outcome="REWRITE",
                reason_code=verdict,
            )
        )
        tried_queries.add(_normalize(new_query))
        query = new_query

    return finalize(
        status="ABSTAIN", issue=None, abstention_reason="REQUEST_BUDGET_EXCEEDED"
    )


def _build_rewrite(
    verdict: SelfGradeVerdict,
    current_query: str,
    missing_target: str | None,
    checklist_config: DomainChecklistConfig,
    tools: SpecialistTools,
) -> str | None:
    if verdict == "LAC_DE":
        suffix = checklist_config.lac_de_rewrite_suffix
        if suffix.strip().casefold() in current_query.casefold():
            return None
        return f"{current_query} {suffix}"
    if verdict == "THIEU_LUAT":
        if missing_target is None:
            return None
        doc_name = _extract_doc_name(missing_target)
        if doc_name is None:
            return None
        description = tools.describe_document(doc_name)
        if not description:
            return None
        return f"{current_query} {description}"
    return None


def _compute_confidence(
    checklist_config: DomainChecklistConfig,
    *,
    thieu_luat_exhausted: bool,
    lac_de_exhausted: bool,
    guidance_only: bool,
    assumption_instead_of_fact: bool = False,
) -> float:
    confidence = checklist_config.confidence_base
    if thieu_luat_exhausted:
        confidence -= checklist_config.confidence_penalty_thieu_luat_exhausted
    if guidance_only:
        confidence -= checklist_config.confidence_penalty_guidance_only
    if assumption_instead_of_fact:
        confidence -= checklist_config.confidence_penalty_assumption_instead_of_fact
    confidence = max(
        checklist_config.confidence_floor,
        min(confidence, checklist_config.confidence_base),
    )
    if lac_de_exhausted:
        confidence = min(confidence, checklist_config.confidence_cap_lac_de_exhausted)
    return max(checklist_config.confidence_floor, confidence)
