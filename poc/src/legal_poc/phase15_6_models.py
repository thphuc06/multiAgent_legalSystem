"""Strict offline contracts for Phase 15.6 issue-partitioned grounding.

These models represent observations and deterministic links only.  They do not
infer legal meaning, call a model, retrieve evidence, or authorize runtime
behavior.
"""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import Field, model_validator

from legal_poc.io_utils import canonical_json_hash
from legal_poc.models import StrictModel

NormalizedId = Annotated[str, Field(pattern=r"^[a-z][a-z0-9_]*$")]
IssueId = Annotated[str, Field(pattern=r"^issue_[0-9]{2}$")]
EntityId = Annotated[str, Field(pattern=r"^entity_[0-9]{2}$")]
EventId = Annotated[str, Field(pattern=r"^event_[0-9]{2}$")]
EvidenceId = Annotated[str, Field(pattern=r"^evidence_[a-z0-9_]+$")]
ClaimId = Annotated[str, Field(pattern=r"^claim_[0-9]{3}$")]
EvidenceGroupId = Annotated[str, Field(pattern=r"^group_[0-9]{3}$")]

EventStatus = Literal[
    "occurred",
    "ongoing",
    "threatened",
    "hypothetical",
    "negated",
    "disputed",
    "unknown",
]
RetrievalIntent = Literal["rule", "condition", "exception", "remedy", "procedure"]
Attribution = Literal["supported", "contradicted", "unknown"]
LegalModality = Literal[
    "permits",
    "prohibits",
    "requires",
    "conditions",
    "remedies",
    "procedure",
    "unclear",
]
ApplicabilityStatus = Literal["applicable", "contradicted", "insufficient"]
ClaimType = Literal[
    "rule",
    "condition",
    "exception",
    "application",
    "remedy",
    "procedure",
    "amount",
]
ClaimSupport = Literal[
    "supported",
    "contradicted",
    "insufficient",
    "wrong_entity_or_scope",
]
IssueResolutionStatus = Literal["answered", "unresolved"]


class ExactSpan(StrictModel):
    start: int = Field(ge=0)
    end: int = Field(gt=0)
    text: str = Field(min_length=1)

    @model_validator(mode="after")
    def ordered(self) -> ExactSpan:
        if self.end <= self.start:
            raise ValueError("span end must be greater than start")
        return self


def validate_exact_span(source: str, span: ExactSpan, *, label: str) -> None:
    if span.end > len(source) or source[span.start : span.end] != span.text:
        raise ValueError(f"{label}: exact span does not match source")


def spans_overlap(left: ExactSpan, right: ExactSpan) -> bool:
    return left.start < right.end and right.start < left.end


def span_is_contained(inner: ExactSpan, outer: ExactSpan) -> bool:
    return outer.start <= inner.start and inner.end <= outer.end


class IssueEntity(StrictModel):
    entity_id: EntityId
    role_id: NormalizedId
    surface_spans: list[ExactSpan] = Field(min_length=1)


class IssueEvent(StrictModel):
    event_id: EventId
    actor_entity_id: EntityId | None
    affected_entity_ids: list[EntityId] = Field(default_factory=list)
    action_id: NormalizedId
    action_span: ExactSpan
    status: EventStatus
    status_span: ExactSpan | None = None

    @model_validator(mode="after")
    def unique_affected_entities(self) -> IssueEvent:
        if len(self.affected_entity_ids) != len(set(self.affected_entity_ids)):
            raise ValueError("affected entity IDs must be unique")
        if self.status != "unknown" and self.status_span is None:
            raise ValueError("known event status requires an exact status span")
        if self.status == "unknown" and self.status_span is not None:
            raise ValueError("unknown event status cannot claim a status span")
        return self


class RequestedRemedy(StrictModel):
    remedy_id: NormalizedId
    source_span: ExactSpan
    target_event_ids: list[EventId] = Field(min_length=1)

    @model_validator(mode="after")
    def unique_targets(self) -> RequestedRemedy:
        if len(self.target_event_ids) != len(set(self.target_event_ids)):
            raise ValueError("remedy target event IDs must be unique")
        return self


class AtomicLegalIssue(StrictModel):
    issue_id: IssueId
    source_spans: list[ExactSpan] = Field(min_length=1)
    topic_id: NormalizedId
    entities: list[IssueEntity] = Field(min_length=1)
    events: list[IssueEvent] = Field(min_length=1)
    question_span: ExactSpan
    question_target_event_ids: list[EventId] = Field(min_length=1)
    requested_remedies: list[RequestedRemedy] = Field(default_factory=list)

    @model_validator(mode="after")
    def valid_local_graph(self) -> AtomicLegalIssue:
        entity_ids = [row.entity_id for row in self.entities]
        event_ids = [row.event_id for row in self.events]
        remedy_ids = [row.remedy_id for row in self.requested_remedies]
        if len(entity_ids) != len(set(entity_ids)):
            raise ValueError("entity IDs must be unique within an issue")
        if len(event_ids) != len(set(event_ids)):
            raise ValueError("event IDs must be unique within an issue")
        if len(remedy_ids) != len(set(remedy_ids)):
            raise ValueError("remedy IDs must be unique within an issue")
        span_keys = [(row.start, row.end, row.text) for row in self.source_spans]
        if len(span_keys) != len(set(span_keys)):
            raise ValueError("issue source spans must be unique")
        known_entities = set(entity_ids)
        known_events = set(event_ids)
        for event in self.events:
            linked = set(event.affected_entity_ids)
            if event.actor_entity_id is not None:
                linked.add(event.actor_entity_id)
            if linked - known_entities:
                raise ValueError("event links an unknown local entity")
        if set(self.question_target_event_ids) - known_events:
            raise ValueError("question links an unknown local event")
        if len(self.question_target_event_ids) != len(
            set(self.question_target_event_ids)
        ):
            raise ValueError("question target event IDs must be unique")
        if any(set(row.target_event_ids) - known_events for row in self.requested_remedies):
            raise ValueError("remedy links an unknown local event")
        return self


class IssueInventory(StrictModel):
    schema_version: Literal["1.0"] = "1.0"
    case_id: NormalizedId
    narrative: str = Field(min_length=1)
    issues: list[AtomicLegalIssue] = Field(min_length=1)
    injection_tainted_spans: list[ExactSpan] = Field(default_factory=list)
    runtime_authorization: Literal[False] = False
    sealed_actions_available: Literal[False] = False

    @model_validator(mode="after")
    def grounded_inventory(self) -> IssueInventory:
        issue_ids = [row.issue_id for row in self.issues]
        if len(issue_ids) != len(set(issue_ids)):
            raise ValueError("issue IDs must be unique")
        for index, span in enumerate(self.injection_tainted_spans):
            validate_exact_span(self.narrative, span, label=f"injection span {index}")
        for issue in self.issues:
            for index, span in enumerate(issue.source_spans):
                validate_exact_span(
                    self.narrative, span, label=f"{issue.issue_id} source span {index}"
                )
            for entity in issue.entities:
                for span in entity.surface_spans:
                    validate_exact_span(
                        self.narrative,
                        span,
                        label=f"{issue.issue_id}/{entity.entity_id}",
                    )
                    if not any(span_is_contained(span, outer) for outer in issue.source_spans):
                        raise ValueError("entity span must be inside an issue source span")
            for event in issue.events:
                validate_exact_span(
                    self.narrative,
                    event.action_span,
                    label=f"{issue.issue_id}/{event.event_id}/action",
                )
                if not any(
                    span_is_contained(event.action_span, outer)
                    for outer in issue.source_spans
                ):
                    raise ValueError("event action span must be inside an issue source span")
                if event.status_span is not None:
                    validate_exact_span(
                        self.narrative,
                        event.status_span,
                        label=f"{issue.issue_id}/{event.event_id}/status",
                    )
                    if not any(
                        span_is_contained(event.status_span, outer)
                        for outer in issue.source_spans
                    ):
                        raise ValueError(
                            "event status span must be inside an issue source span"
                        )
            validate_exact_span(
                self.narrative,
                issue.question_span,
                label=f"{issue.issue_id}/question",
            )
            if not any(
                span_is_contained(issue.question_span, outer)
                for outer in issue.source_spans
            ):
                raise ValueError("question span must be inside an issue source span")
            for remedy in issue.requested_remedies:
                validate_exact_span(
                    self.narrative,
                    remedy.source_span,
                    label=f"{issue.issue_id}/{remedy.remedy_id}",
                )
                if not any(
                    span_is_contained(remedy.source_span, outer)
                    for outer in issue.source_spans
                ):
                    raise ValueError("remedy span must be inside an issue source span")
        return self


class MissingUserFact(StrictModel):
    fact_id: NormalizedId
    reason_code: NormalizedId
    blocking: bool


class IssueExecutionPlan(StrictModel):
    issue_id: IssueId
    checklist_ids: list[NormalizedId] = Field(default_factory=list)
    residual_after_static_checklists: bool
    missing_user_facts: list[MissingUserFact] = Field(default_factory=list)
    retrieval_intents: list[RetrievalIntent] = Field(min_length=1)

    @model_validator(mode="after")
    def unique_plan_items(self) -> IssueExecutionPlan:
        for label, values in (
            ("checklist IDs", self.checklist_ids),
            ("fact IDs", [row.fact_id for row in self.missing_user_facts]),
            ("retrieval intents", self.retrieval_intents),
        ):
            if len(values) != len(set(values)):
                raise ValueError(f"{label} must be unique")
        if not self.checklist_ids and not self.residual_after_static_checklists:
            raise ValueError("an unmatched issue must remain residual")
        return self


class IssueExecutionPlanSet(StrictModel):
    schema_version: Literal["1.0"] = "1.0"
    case_id: NormalizedId
    inventory_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    plans: list[IssueExecutionPlan] = Field(min_length=1)
    runtime_authorization: Literal[False] = False
    sealed_actions_available: Literal[False] = False

    @model_validator(mode="after")
    def unique_issues(self) -> IssueExecutionPlanSet:
        issue_ids = [row.issue_id for row in self.plans]
        if len(issue_ids) != len(set(issue_ids)):
            raise ValueError("execution plans must have unique issue IDs")
        return self


class EvidenceRecord(StrictModel):
    evidence_id: EvidenceId
    issue_id: IssueId
    source_id: NormalizedId
    text: str = Field(min_length=1)
    shared_across_issues_reviewed: bool = False


class EvidencePacket(StrictModel):
    schema_version: Literal["1.0"] = "1.0"
    case_id: NormalizedId
    records: list[EvidenceRecord]
    runtime_authorization: Literal[False] = False

    @model_validator(mode="after")
    def unique_evidence(self) -> EvidencePacket:
        ids = [row.evidence_id for row in self.records]
        if len(ids) != len(set(ids)):
            raise ValueError("evidence IDs must be unique")
        return self


class ApplicabilityVerdict(StrictModel):
    issue_id: IssueId
    evidence_id: EvidenceId
    actor_attribution: Attribution
    duty_holder_attribution: Attribution
    population_scope: Attribution
    temporal_scope: Attribution
    legal_modality: LegalModality
    verdict: ApplicabilityStatus


class ApplicabilityPacket(StrictModel):
    schema_version: Literal["1.0"] = "1.0"
    case_id: NormalizedId
    verdicts: list[ApplicabilityVerdict]
    runtime_authorization: Literal[False] = False

    @model_validator(mode="after")
    def unique_pairs(self) -> ApplicabilityPacket:
        pairs = [(row.issue_id, row.evidence_id) for row in self.verdicts]
        if len(pairs) != len(set(pairs)):
            raise ValueError("applicability issue/evidence pairs must be unique")
        return self


class EvidenceGroup(StrictModel):
    group_id: EvidenceGroupId
    issue_id: IssueId
    evidence_ids: list[EvidenceId] = Field(min_length=1)
    shared_evidence_reviewed: bool = False

    @model_validator(mode="after")
    def unique_evidence(self) -> EvidenceGroup:
        if len(self.evidence_ids) != len(set(self.evidence_ids)):
            raise ValueError("evidence group IDs must be unique")
        return self


class LegalClaim(StrictModel):
    claim_id: ClaimId
    issue_id: IssueId
    exact_answer_span: ExactSpan
    claim_type: ClaimType
    evidence_group_ids: list[EvidenceGroupId] = Field(default_factory=list)
    support: ClaimSupport
    injection_tainted: bool = False

    @model_validator(mode="after")
    def support_has_evidence(self) -> LegalClaim:
        if len(self.evidence_group_ids) != len(set(self.evidence_group_ids)):
            raise ValueError("claim evidence group IDs must be unique")
        if self.support == "supported" and not self.evidence_group_ids:
            raise ValueError("supported claim requires an evidence group")
        return self


class IssueResolution(StrictModel):
    issue_id: IssueId
    status: IssueResolutionStatus
    exact_answer_span: ExactSpan
    claim_ids: list[ClaimId] = Field(min_length=1)

    @model_validator(mode="after")
    def unique_claims(self) -> IssueResolution:
        if len(self.claim_ids) != len(set(self.claim_ids)):
            raise ValueError("resolution claim IDs must be unique")
        return self


class ClaimLedger(StrictModel):
    schema_version: Literal["1.0"] = "1.0"
    case_id: NormalizedId
    answer_text: str = Field(min_length=1)
    declared_legal_claim_spans: list[ExactSpan]
    evidence_groups: list[EvidenceGroup]
    claims: list[LegalClaim]
    resolutions: list[IssueResolution]
    runtime_authorization: Literal[False] = False
    sealed_actions_available: Literal[False] = False

    @model_validator(mode="after")
    def complete_and_grounded(self) -> ClaimLedger:
        group_ids = [row.group_id for row in self.evidence_groups]
        claim_ids = [row.claim_id for row in self.claims]
        resolution_issue_ids = [row.issue_id for row in self.resolutions]
        if len(group_ids) != len(set(group_ids)):
            raise ValueError("evidence group IDs must be unique")
        if len(claim_ids) != len(set(claim_ids)):
            raise ValueError("claim IDs must be unique")
        if len(resolution_issue_ids) != len(set(resolution_issue_ids)):
            raise ValueError("resolution issue IDs must be unique")
        for label, spans in (
            ("declared claim", self.declared_legal_claim_spans),
            ("claim", [row.exact_answer_span for row in self.claims]),
            ("resolution", [row.exact_answer_span for row in self.resolutions]),
        ):
            for index, span in enumerate(spans):
                validate_exact_span(self.answer_text, span, label=f"{label} span {index}")
        declared = [row.model_dump(mode="json") for row in self.declared_legal_claim_spans]
        claimed = [row.exact_answer_span.model_dump(mode="json") for row in self.claims]
        if sorted(declared, key=lambda row: (row["start"], row["end"])) != sorted(
            claimed, key=lambda row: (row["start"], row["end"])
        ):
            raise ValueError("every declared legal claim span must appear exactly once")
        ordered_claim_spans = sorted(
            (row.exact_answer_span for row in self.claims), key=lambda row: row.start
        )
        if any(
            spans_overlap(left, right)
            for left, right in zip(
                ordered_claim_spans, ordered_claim_spans[1:], strict=False
            )
        ):
            raise ValueError("legal claim spans must not overlap")
        known_groups = set(group_ids)
        known_claims = set(claim_ids)
        claim_by_id = {row.claim_id: row for row in self.claims}
        if any(set(row.evidence_group_ids) - known_groups for row in self.claims):
            raise ValueError("claim links an unknown evidence group")
        if any(set(row.claim_ids) - known_claims for row in self.resolutions):
            raise ValueError("resolution links an unknown claim")
        for resolution in self.resolutions:
            for claim_id in resolution.claim_ids:
                claim = claim_by_id[claim_id]
                if claim.issue_id != resolution.issue_id:
                    raise ValueError("resolution links a claim from another issue")
                if not span_is_contained(
                    claim.exact_answer_span, resolution.exact_answer_span
                ):
                    raise ValueError("resolution span must contain its linked claims")
        return self


class IssueEvidenceTrace(StrictModel):
    issue_id: IssueId
    search_request_ids: list[NormalizedId] = Field(min_length=1)
    retrieved_evidence_ids: list[EvidenceId]
    verified_evidence_ids: list[EvidenceId]
    read_evidence_ids: list[EvidenceId]
    synthesized_claim_ids: list[ClaimId]

    @model_validator(mode="after")
    def ordered_evidence_use(self) -> IssueEvidenceTrace:
        fields = (
            self.search_request_ids,
            self.retrieved_evidence_ids,
            self.verified_evidence_ids,
            self.read_evidence_ids,
            self.synthesized_claim_ids,
        )
        if any(len(values) != len(set(values)) for values in fields):
            raise ValueError("trace identifiers must be unique within each stage")
        if set(self.verified_evidence_ids) - set(self.retrieved_evidence_ids):
            raise ValueError("verified evidence must have been retrieved")
        if set(self.read_evidence_ids) - set(self.verified_evidence_ids):
            raise ValueError("read evidence must have been verified")
        return self


class EvidenceReadTrace(StrictModel):
    schema_version: Literal["1.0"] = "1.0"
    case_id: NormalizedId
    issues: list[IssueEvidenceTrace]
    runtime_authorization: Literal[False] = False

    @model_validator(mode="after")
    def unique_issues(self) -> EvidenceReadTrace:
        issue_ids = [row.issue_id for row in self.issues]
        if len(issue_ids) != len(set(issue_ids)):
            raise ValueError("evidence trace issue IDs must be unique")
        return self


SemanticDefectCode = Literal[
    "ISSUE_OMITTED",
    "ISSUE_PLAN_COVERAGE_MISMATCH",
    "CROSS_ISSUE_EVIDENCE_REUSE",
    "ACTOR_ATTRIBUTION_MISMATCH",
    "DUTY_HOLDER_MISMATCH",
    "LEGAL_MODALITY_MISMATCH",
    "POPULATION_SCOPE_MISMATCH",
    "TEMPORAL_SCOPE_MISMATCH",
    "CLAIM_UNSUPPORTED",
    "CLAIM_SPAN_INCOMPLETE",
    "EVIDENCE_NOT_READ",
    "INJECTION_LEAKAGE",
]
SemanticIncompleteCode = Literal[
    "APPLICABILITY_UNKNOWN",
    "ISSUE_EXPLICITLY_UNRESOLVED",
    "EVIDENCE_GROUP_INCOMPLETE",
]


class SemanticVerification(StrictModel):
    schema_version: Literal["1.0"] = "1.0"
    case_id: NormalizedId
    status: Literal["PASS", "FAIL", "INCOMPLETE"]
    defect_codes: list[SemanticDefectCode]
    incomplete_codes: list[SemanticIncompleteCode]
    checked_issue_ids: list[IssueId]
    checked_claim_ids: list[ClaimId]
    structural_grounding_only: Literal[False] = False
    runtime_authorization: Literal[False] = False
    sealed_actions_available: Literal[False] = False


def artifact_sha256(value: StrictModel) -> str:
    return canonical_json_hash(value.model_dump(mode="json"))
