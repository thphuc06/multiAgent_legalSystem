"""Phase 13 bounded labor Intake sufficiency + initial clarification models.

Additive on top of Phase 12's frozen ``case_file_models.py`` state contract
(``phase13-intake-sufficiency-clarification-plan.md`` §4). Never edits
Phase 8/9/10/11/12 modules.

The checklist catalog models below validate the WP0 reviewed artifact
(``poc/config/sufficiency_checklists_lao_dong.v1.yaml``). Owner IDs are only
shape-validated here (same ``_OWNER_ID_PATTERN`` grammar as
``specialist_models.FactBranchEntry``); WP0's "resolves in the frozen graph"
requirement is a one-time manual research check recorded in each item's
``provenance`` field, not a runtime/test dependency on the large gitignored
``build/poc/nodes.embedded.jsonl`` artifact -- this mirrors
``FactBranchEntry``'s own shape-only validation exactly.
"""

from __future__ import annotations

import re
from typing import Literal

from pydantic import Field, model_validator

from legal_poc.case_file_models import Phase12CaseState
from legal_poc.models import StrictModel

SufficiencyStatus = Literal[
    "PENDING",
    "NOT_APPLICABLE_TRA_CUU",
    "SUFFICIENT",
    "EXHAUSTED_WITH_GAPS",
    "BLOCKED_CHECKLIST_UNRESOLVED",
    # Phase 13.3 grounded dynamic fallback (only reachable when static
    # checklist selection resolves empty -- document/phase13-3-grounded-
    # dynamic-sufficiency-plan.md):
    "PENDING_DYNAMIC",
    "SUFFICIENT_DYNAMIC",
    "NO_GROUNDABLE_EVIDENCE",
]

# Phase 13.3 preliminary-evidence grading verdict (plan Section 3.2).
DynamicGradeOutcome = Literal["CORRECT", "AMBIGUOUS", "INCORRECT"]

FactResolution = Literal["known", "explicit_unknown"]
FactOrigin = Literal["upstream", "narrative", "user_answer"]
SufficiencyValueType = Literal["categorical", "boolean", "integer", "number"]

_FACT_KEY_PATTERN = r"^[a-z][a-z0-9_]*$"
_CHECKLIST_ID_PATTERN = r"^[a-z][a-z0-9_]*$"
_OWNER_ID_PATTERN = (
    r"^(dieu|khoan:dieu|diem:khoan:dieu):[a-z0-9đ_]+:[a-z0-9đ_]+:"
    r"[0-9]+[a-zđ]?(:[0-9]+[a-zđ]?)?(:[a-zđ])?$"
)


# ---------- state (Phase13CaseState) ----------


class IntakeFactEvidence(StrictModel):
    fact_key: str = Field(pattern=_FACT_KEY_PATTERN)
    value: str | bool | int | float | None
    resolution: FactResolution
    origin: FactOrigin
    source_quote: str | None = None

    @model_validator(mode="after")
    def valid_resolution_contract(self) -> IntakeFactEvidence:
        if self.resolution == "explicit_unknown" and self.value is not None:
            raise ValueError("explicit_unknown evidence cannot carry a value")
        if self.resolution == "known" and self.value is None:
            raise ValueError("known evidence requires a non-null value")
        return self


class InitialQuestion(StrictModel):
    fact_key: str = Field(pattern=_FACT_KEY_PATTERN)
    cau_hoi: str = Field(min_length=1)
    vi_sao_hoi: str = Field(min_length=1)
    allowed_values: list[str] = Field(default_factory=list)
    # Internal control data for the answer-mapping call only (plan §5.3) --
    # never part of the interrupt() payload shown to the user, which stays
    # exactly {fact_key, cau_hoi, vi_sao_hoi}.
    value_labels: dict[str, str] = Field(default_factory=dict)


class Phase13CaseState(Phase12CaseState):
    intake_domain_hint: Literal["lao_dong"]
    selected_checklist_ids: list[str] = Field(default_factory=list)
    fact_evidence: dict[str, IntakeFactEvidence] = Field(default_factory=dict)
    asked_initial_fact_keys: list[str] = Field(default_factory=list)
    pending_initial_questions: list[InitialQuestion] = Field(default_factory=list)
    initial_clarify_rounds: int = Field(default=0, ge=0, le=2)
    sufficiency_score: dict[str, float] = Field(default_factory=dict)
    sufficiency_status: SufficiencyStatus = "PENDING"
    missing_decisive_facts: list[str] = Field(default_factory=list)
    explicit_unknown_facts: list[str] = Field(default_factory=list)
    intake_assumptions: list[str] = Field(default_factory=list)
    sufficiency_warnings: list[str] = Field(default_factory=list)

    # Phase 13.3 grounded dynamic fallback state (additive; only populated
    # when static checklist selection resolved empty). Evidence/fact
    # payloads are kept as plain JSON-safe dicts across the interrupt/resume
    # checkpoint boundary, same caution as `latest_output` elsewhere in this
    # state contract.
    dynamic_grade_outcome: DynamicGradeOutcome | None = None
    dynamic_evidence: list[dict] = Field(default_factory=list)
    dynamic_ambiguous_topics: list[str] = Field(default_factory=list)
    dynamic_pending_decisive_facts: list[dict] = Field(default_factory=list)
    dynamic_rounds: int = Field(default=0, ge=0)
    dynamic_retrieval_run_id: str | None = None


# ---------- WP0 reviewed checklist catalog ----------


class DependsOn(StrictModel):
    """This item is only relevant/askable once ``fact_key`` resolves
    (known) to one of ``values``. Structured form of dependency information
    already present as approved, cited prose in this catalog's own
    ``vi_sao_hoi`` fields -- not new legal research (see
    document/phase13-3-grounded-dynamic-sufficiency-plan.md's related
    fallback work, and the catalog's own item comments for provenance)."""

    fact_key: str = Field(pattern=_FACT_KEY_PATTERN)
    values: list[str] = Field(min_length=1)


class SufficiencyChecklistItem(StrictModel):
    fact_key: str = Field(pattern=_FACT_KEY_PATTERN)
    value_type: SufficiencyValueType
    allowed_values: list[str] = Field(default_factory=list)
    # Plain-language gloss per allowed_value, shown to the model during
    # extraction/answer-mapping so it does not have to guess the meaning of
    # a bare snake_case token (empirically necessary: live dev testing
    # showed the model confusing "employee resigns" vs "employer
    # terminates" tokens without this). Required whenever len(allowed_values)
    # > 2 -- a plain boolean true/false pair is unambiguous from cau_hoi
    # alone.
    value_labels: dict[str, str] = Field(default_factory=dict)
    # Reviewed, per-checklist narrowing of a *shared* fact_key's
    # allowed_values (plan §2 point 5: code, not the model, owns whether a
    # fact is legally branch-changing). None means "every allowed_value
    # keeps this checklist applicable" (the common case). When two
    # checklists share one decisive fact_key -- e.g. severance vs job-loss
    # allowance both gate on can_cu_cham_dut_hop_dong_dieu_34 -- each
    # checklist declares which of that fact's values it legally applies to;
    # narrow_selected_checklists_by_resolved_facts() then drops a checklist
    # deterministically once the shared fact resolves outside its
    # applicable_values, instead of asking the checklist-selection model to
    # infer that exclusion from prose (empirically unreliable: verified live
    # to misroute an untested ground -- disciplinary dismissal, Dieu 34
    # Khoan 8 -- into the job-loss checklist, which per Dieu 34 Khoan 11
    # only covers organizational-decision terminations).
    applicable_values: list[str] | None = None
    # Only relevant/askable once depends_on.fact_key resolves to one of
    # depends_on.values (None means always relevant, the common case).
    # Prevents batching a downstream-conditional question together with the
    # very fact it depends on -- see drop_inapplicable_dependent_items and
    # select_question_candidates.
    depends_on: DependsOn | None = None
    weight: float = Field(gt=0)
    blocking: bool
    askable: bool
    priority: int = Field(gt=0)
    cau_hoi: str = Field(min_length=1)
    vi_sao_hoi: str = Field(min_length=1)
    owner_ids: list[str] = Field(default_factory=list)
    provenance: str = Field(min_length=1)
    review_status: Literal["approved"]

    @model_validator(mode="after")
    def valid_item_contract(self) -> SufficiencyChecklistItem:
        if self.value_type in ("categorical", "boolean") and not self.allowed_values:
            raise ValueError(
                f"{self.fact_key}: categorical/boolean item requires allowed_values"
            )
        if len(self.allowed_values) != len(set(self.allowed_values)):
            raise ValueError(f"{self.fact_key}: allowed_values must be unique")
        if self.askable and (not self.provenance.strip() or not self.owner_ids):
            raise ValueError(
                f"{self.fact_key}: askable item requires provenance and owner_ids"
            )
        if len(self.owner_ids) != len(set(self.owner_ids)):
            raise ValueError(f"{self.fact_key}: owner_ids must be unique")
        for owner_id in self.owner_ids:
            if not re.match(_OWNER_ID_PATTERN, owner_id):
                raise ValueError(f"{self.fact_key}: invalid owner_id shape: {owner_id}")
        if self.value_labels and set(self.value_labels) != set(self.allowed_values):
            raise ValueError(
                f"{self.fact_key}: value_labels keys must exactly match allowed_values"
            )
        if len(self.allowed_values) > 2 and not self.value_labels:
            raise ValueError(
                f"{self.fact_key}: a >2-value enum requires value_labels for each value"
            )
        if self.applicable_values is not None:
            if not self.applicable_values:
                raise ValueError(
                    f"{self.fact_key}: applicable_values, if set, must be non-empty"
                )
            if len(self.applicable_values) != len(set(self.applicable_values)):
                raise ValueError(f"{self.fact_key}: applicable_values must be unique")
            if not set(self.applicable_values) <= set(self.allowed_values):
                raise ValueError(
                    f"{self.fact_key}: applicable_values must be a subset of allowed_values"
                )
        if self.depends_on is not None:
            if self.depends_on.fact_key == self.fact_key:
                raise ValueError(f"{self.fact_key}: cannot depend on itself")
            if len(self.depends_on.values) != len(set(self.depends_on.values)):
                raise ValueError(f"{self.fact_key}: depends_on.values must be unique")
        return self


class SufficiencyChecklist(StrictModel):
    checklist_id: str = Field(pattern=_CHECKLIST_ID_PATTERN)
    issue_description: str = Field(min_length=1)
    scope_note: str = Field(min_length=1)
    items: list[SufficiencyChecklistItem] = Field(min_length=1)

    @model_validator(mode="after")
    def valid_checklist_contract(self) -> SufficiencyChecklist:
        keys = [item.fact_key for item in self.items]
        if len(keys) != len(set(keys)):
            raise ValueError(
                f"{self.checklist_id}: duplicate fact_key within one checklist"
            )
        if sum(item.weight for item in self.items) <= 0:
            raise ValueError(f"{self.checklist_id}: total weight must be positive")
        return self


class SufficiencyChecklistCatalog(StrictModel):
    schema_version: Literal["1.0"]
    catalog_version: str = Field(min_length=1)
    domain: Literal["lao_dong"]
    independent_legal_signoff: Literal[False]
    review_method: str = Field(min_length=1)
    checklists: list[SufficiencyChecklist] = Field(min_length=1)

    @model_validator(mode="after")
    def valid_catalog_contract(self) -> SufficiencyChecklistCatalog:
        checklist_ids = [row.checklist_id for row in self.checklists]
        if len(checklist_ids) != len(set(checklist_ids)):
            raise ValueError("duplicate checklist_id in catalog")
        # A fact_key reused across checklists must carry byte-identical
        # metadata (plan §3's dedup requirement); Pydantic model equality
        # compares all fields, so this is a real byte-for-byte check --
        # except applicable_values, which is deliberately allowed to differ
        # per checklist: it expresses *which checklist* a given shared
        # fact's value routes to (a per-checklist membership annotation),
        # not part of the fact's own type/allowed_values/question contract.
        seen: dict[str, SufficiencyChecklistItem] = {}
        for checklist in self.checklists:
            for item in checklist.items:
                prior = seen.get(item.fact_key)
                comparable = item.model_copy(update={"applicable_values": None})
                if prior is not None:
                    prior_comparable = prior.model_copy(update={"applicable_values": None})
                    if prior_comparable != comparable:
                        raise ValueError(
                            f"conflicting metadata for shared fact_key: {item.fact_key}"
                        )
                seen[item.fact_key] = item
        return self

    def checklist_by_id(self) -> dict[str, SufficiencyChecklist]:
        return {row.checklist_id: row for row in self.checklists}

    def all_checklist_ids(self) -> list[str]:
        return [row.checklist_id for row in self.checklists]


# ---------- deterministic scoring / question policy (pure, unit-testable) ----------

DependencyResolution = Literal["always", "pending", "triggered", "excluded"]


def _dependency_resolution(
    item: SufficiencyChecklistItem, fact_evidence: dict[str, IntakeFactEvidence]
) -> DependencyResolution:
    if item.depends_on is None:
        return "always"
    evidence = fact_evidence.get(item.depends_on.fact_key)
    if evidence is None or evidence.resolution != "known":
        return "pending"
    return "triggered" if evidence.value in item.depends_on.values else "excluded"


def drop_inapplicable_dependent_items(
    items: dict[str, SufficiencyChecklistItem],
    fact_evidence: dict[str, IntakeFactEvidence],
) -> dict[str, SufficiencyChecklistItem]:
    """Once an item's ``depends_on`` anchor fact is known and resolves
    outside ``depends_on.values``, the item is definitively inapplicable --
    drop it from scoring so it can never hold sufficiency below 1.0 for a
    condition provably not in play. An anchor that is still unresolved
    (``pending``) never drops the item here -- only
    ``select_question_candidates`` withholds it from the current batch."""

    return {
        key: item
        for key, item in items.items()
        if _dependency_resolution(item, fact_evidence) != "excluded"
    }


def applicable_items(
    catalog: SufficiencyChecklistCatalog, selected_checklist_ids: list[str]
) -> dict[str, SufficiencyChecklistItem]:
    """Deduplicated union of items belonging to the selected checklists, in
    stable catalog order (first occurrence wins the dict position)."""

    by_id = catalog.checklist_by_id()
    result: dict[str, SufficiencyChecklistItem] = {}
    for checklist_id in selected_checklist_ids:
        checklist = by_id.get(checklist_id)
        if checklist is None:
            continue
        for item in checklist.items:
            if item.fact_key not in result:
                result[item.fact_key] = item
    return result


def shared_blocking_fact_groups(
    catalog: SufficiencyChecklistCatalog,
) -> dict[str, list[str]]:
    """``fact_key -> checklist_ids`` for every *blocking* fact declared by
    more than one checklist, in stable catalog order. Derived purely from
    catalog structure -- not specific to any named checklist pair -- so any
    future checklist added to the catalog that shares a decisive fact with
    an existing one is covered automatically."""

    groups: dict[str, list[str]] = {}
    for checklist in catalog.checklists:
        for item in checklist.items:
            if not item.blocking:
                continue
            groups.setdefault(item.fact_key, []).append(checklist.checklist_id)
    return {key: ids for key, ids in groups.items() if len(ids) > 1}


def expand_selected_checklists_for_shared_facts(
    catalog: SufficiencyChecklistCatalog, selected_checklist_ids: list[str]
) -> list[str]:
    """If any checklist in a shared-blocking-fact group is selected, union
    in every other checklist of that group. The checklist-selection model
    only has to recognize that a shared, not-yet-resolved fact's topic
    applies -- it never has to pick which specific checklist that fact's
    eventual value will turn out to belong to; narrow_selected_checklists_
    by_resolved_facts() does that deterministically once the fact is
    known."""

    groups = shared_blocking_fact_groups(catalog)
    expanded = list(dict.fromkeys(selected_checklist_ids))
    selected_set = set(expanded)
    for ids in groups.values():
        if selected_set & set(ids):
            for checklist_id in ids:
                if checklist_id not in selected_set:
                    selected_set.add(checklist_id)
                    expanded.append(checklist_id)
    return expanded


def narrow_selected_checklists_by_resolved_facts(
    catalog: SufficiencyChecklistCatalog,
    selected_checklist_ids: list[str],
    fact_evidence: dict[str, IntakeFactEvidence],
) -> list[str]:
    """Drop a selected checklist once a *known* (resolved, not
    explicit_unknown) fact value falls outside that checklist's own
    ``applicable_values`` for that fact. A checklist with no
    ``applicable_values`` restriction, or whose gating fact is still
    unresolved, is never dropped by this function -- staying selected under
    genuine uncertainty is intentional (the case cannot be told it is
    ineligible for a benefit track it never actually ruled out)."""

    by_id = catalog.checklist_by_id()
    kept: list[str] = []
    for checklist_id in selected_checklist_ids:
        checklist = by_id.get(checklist_id)
        if checklist is None:
            continue
        excluded = False
        for item in checklist.items:
            if item.applicable_values is None:
                continue
            evidence = fact_evidence.get(item.fact_key)
            if evidence is None or evidence.resolution != "known":
                continue
            if evidence.value not in item.applicable_values:
                excluded = True
                break
        if not excluded:
            kept.append(checklist_id)
    return kept


def compute_sufficiency_score(
    items: dict[str, SufficiencyChecklistItem],
    fact_evidence: dict[str, IntakeFactEvidence],
) -> tuple[float, bool]:
    """``score = sum(weight known) / sum(weight all applicable)``.

    Returns ``(score, blocking_satisfied)``. Explicit-unknown and missing
    facts both contribute zero weight to the numerator; only their UX/no-
    re-ask handling differs (plan §6)."""

    total_weight = sum(item.weight for item in items.values())
    if total_weight <= 0:
        return 0.0, not any(item.blocking for item in items.values())
    known_weight = sum(
        item.weight
        for key, item in items.items()
        if fact_evidence.get(key) is not None and fact_evidence[key].resolution == "known"
    )
    score = known_weight / total_weight
    blocking_satisfied = all(
        fact_evidence.get(key) is not None and fact_evidence[key].resolution == "known"
        for key, item in items.items()
        if item.blocking
    )
    return score, blocking_satisfied


def select_question_candidates(
    items: dict[str, SufficiencyChecklistItem],
    fact_evidence: dict[str, IntakeFactEvidence],
    asked_fact_keys: list[str],
    *,
    batch_size: int,
) -> list[SufficiencyChecklistItem]:
    """Deterministic batch: applicable, askable, not known, not
    explicit_unknown, not already asked, and not waiting on an unresolved
    ``depends_on`` anchor (a still-``pending`` dependency is withheld from
    this batch rather than asked alongside the fact it depends on -- once
    the anchor resolves, a later round either offers it or
    ``drop_inapplicable_dependent_items`` has already removed it);
    sorted blocking-first, then priority ascending, then checklist/catalog
    order, then fact_key (plan §6). No random ordering, no LLM ranking."""

    asked = set(asked_fact_keys)
    indexed = [
        (index, item)
        for index, (key, item) in enumerate(items.items())
        if item.askable
        and key not in asked
        and _dependency_resolution(item, fact_evidence) != "pending"
        and (
            fact_evidence.get(key) is None
            or fact_evidence[key].resolution not in ("known", "explicit_unknown")
        )
    ]
    ordered = sorted(
        indexed,
        key=lambda row: (
            0 if row[1].blocking else 1,
            row[1].priority,
            row[0],
            row[1].fact_key,
        ),
    )
    return [item for _index, item in ordered[:batch_size]]


def derive_sufficiency_status(
    *,
    checklist_selection_resolved: bool,
    score: float,
    blocking_satisfied: bool,
    threshold: float,
    has_remaining_candidates: bool,
    can_ask_more: bool,
) -> SufficiencyStatus:
    """Pure decision for the ``vu_viec`` + Phase-12-ready branch only; the
    caller (graph node) handles ``tra_cuu`` -> ``NOT_APPLICABLE_TRA_CUU`` and
    a not-ready Phase 12 state short-circuiting before this is ever called
    (plan §6's closure rules)."""

    if not checklist_selection_resolved:
        return "BLOCKED_CHECKLIST_UNRESOLVED"
    if score >= threshold and blocking_satisfied:
        return "SUFFICIENT"
    if has_remaining_candidates and can_ask_more:
        return "PENDING"
    return "EXHAUSTED_WITH_GAPS"


# ---------- Phase 13 runtime config ----------


class Phase13PromptConfig(StrictModel):
    version: str = Field(min_length=1)
    checklist_selection_system: str = Field(min_length=1)
    checklist_selection_instruction: str = Field(min_length=1)
    fact_extraction_system: str = Field(min_length=1)
    fact_extraction_instruction: str = Field(min_length=1)
    answer_mapping_system: str = Field(min_length=1)
    answer_mapping_instruction: str = Field(min_length=1)


class Phase13GateConfig(StrictModel):
    minimum_dev_fixtures: int = Field(ge=8)
    minimum_negative_fixtures: int = Field(ge=6)
    sealed_fixtures: Literal[4]
    required_dev_accuracy: Literal[1.0]
    required_negative_accuracy: Literal[1.0]
    required_sealed_accuracy: Literal[1.0]
    required_fresh_stability: Literal[1.0]
    sealed_execution_limit: Literal[1]


class Phase13InputContract(StrictModel):
    phase12_run_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    phase12_dev_freeze_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


class Phase13Config(StrictModel):
    schema_version: Literal["1.0"]
    rule_version: str = Field(min_length=1)
    seed: int
    generator_model: Literal["qwen3:8b"]
    generator_digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    sufficiency_threshold: float = Field(ge=0, le=1)
    max_batch_size: Literal[3]
    max_initial_clarify_rounds: Literal[2]
    max_selected_checklists: int = Field(ge=1)
    explicit_unknown_markers: list[str] = Field(min_length=1)
    prompt: Phase13PromptConfig
    gates: Phase13GateConfig
    input_contract: Phase13InputContract

    @model_validator(mode="after")
    def valid_markers(self) -> Phase13Config:
        normalized = [marker.strip() for marker in self.explicit_unknown_markers]
        if any(not marker for marker in normalized):
            raise ValueError("explicit_unknown_markers cannot contain blank entries")
        if len(normalized) != len(set(normalized)):
            raise ValueError("explicit_unknown_markers must be unique")
        return self


# ---------- gold fixtures ----------


class Phase13GoldFixture(StrictModel):
    """A fixture's ground truth is what the isolated Phase 13 component
    graph, run against a reviewed Phase-12-closed state, actually and
    reproducibly produces -- selected checklists, accepted facts, exact
    asked questions and their reviewed text, batch/round budgets, score and
    terminal status. It never asserts specialist/calculator/retrieval
    output (plan §10)."""

    fixture_id: str = Field(pattern=r"^[a-z0-9_]+$")
    split: Literal["dev", "negative", "sealed"]
    question: str = Field(min_length=1)
    consultation_date: str
    loai_yeu_cau: Literal["tra_cuu", "vu_viec"]
    intake_ready_from_phase12: bool = True
    initial_facts: dict[str, str | bool | float | None] = Field(default_factory=dict)
    # Scripted resume answers, one dict per initial batch (at most two):
    # {fact_key: free_text_answer}.
    scripted_answers: list[dict[str, str]] = Field(default_factory=list)
    expected_selected_checklist_ids: list[str] = Field(default_factory=list)
    expected_known_facts: dict[str, str | bool | int | float] = Field(
        default_factory=dict
    )
    expected_explicit_unknown_facts: list[str] = Field(default_factory=list)
    expected_asked_fact_keys: list[str] = Field(default_factory=list)
    expected_initial_clarify_rounds: int = Field(ge=0, le=2)
    expected_sufficiency_status: SufficiencyStatus
    expected_intake_ready: bool
    provenance: str = Field(min_length=1)
    review_status: Literal["approved"]
    reviewer: str = Field(min_length=1)
    notes: str = Field(min_length=1)

    @model_validator(mode="after")
    def valid_fixture_contract(self) -> Phase13GoldFixture:
        if len(self.scripted_answers) > 2:
            raise ValueError("scripted_answers cannot exceed two initial batches")
        if self.loai_yeu_cau == "tra_cuu" and (
            self.expected_selected_checklist_ids
            or self.scripted_answers
            or self.expected_asked_fact_keys
            or self.expected_initial_clarify_rounds != 0
            or self.expected_sufficiency_status != "NOT_APPLICABLE_TRA_CUU"
        ):
            raise ValueError("tra_cuu fixtures must not exercise the checklist loop")
        if not self.intake_ready_from_phase12 and (
            self.expected_selected_checklist_ids
            or self.scripted_answers
            or self.expected_asked_fact_keys
        ):
            raise ValueError(
                "a not-ready Phase 12 fixture must short-circuit before the "
                "checklist loop runs"
            )
        if set(self.expected_explicit_unknown_facts) & set(self.expected_known_facts):
            raise ValueError(
                "a fact cannot be both expected known and expected explicit_unknown"
            )
        return self


class Phase13GoldFixtureSet(StrictModel):
    schema_version: Literal["1.0"]
    fixture_set_version: str = Field(min_length=1)
    review_method: str = Field(min_length=1)
    independent_legal_signoff: Literal[False]
    sealed_used_for_tuning: Literal[False]
    fixtures: list[Phase13GoldFixture] = Field(min_length=1)

    @model_validator(mode="after")
    def valid_fixture_set(self) -> Phase13GoldFixtureSet:
        identifiers = [row.fixture_id for row in self.fixtures]
        if len(identifiers) != len(set(identifiers)):
            raise ValueError("Phase 13 fixture_id values must be unique")
        dev_neg = {
            row.question for row in self.fixtures if row.split in ("dev", "negative")
        }
        sealed = {row.question for row in self.fixtures if row.split == "sealed"}
        if dev_neg & sealed:
            raise ValueError("Phase 13 sealed questions overlap dev/negative fixtures")
        return self


class Phase13GoldManifest(StrictModel):
    schema_version: Literal["1.0"]
    fixture_set_version: str = Field(min_length=1)
    gold_path: str = Field(min_length=1)
    gold_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    config_path: str = Field(min_length=1)
    config_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    checklist_catalog_path: str = Field(min_length=1)
    checklist_catalog_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    fixture_count: int = Field(ge=1)
    dev_fixture_count: int = Field(ge=1)
    negative_fixture_count: int = Field(ge=1)
    sealed_fixture_count: int = Field(ge=1)
    domain: Literal["lao_dong"]
    sealed_used_for_tuning: Literal[False]
    sealed_question_overlap_with_dev_or_negative: Literal[0]
    independent_legal_signoff: Literal[False]
    review_method: str = Field(min_length=1)
    claim_ceiling: Literal["TECHNICAL_EVALUATION_ONLY"]
