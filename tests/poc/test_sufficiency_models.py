"""WP1 unit tests: Phase 13 state/config/catalog models and the pure
deterministic scoring/question-selection functions (no LLM, no I/O)."""

from __future__ import annotations

import pytest
from legal_poc.sufficiency_models import (
    DependsOn,
    IntakeFactEvidence,
    SufficiencyChecklist,
    SufficiencyChecklistCatalog,
    SufficiencyChecklistItem,
    applicable_items,
    compute_sufficiency_score,
    derive_sufficiency_status,
    drop_inapplicable_dependent_items,
    expand_selected_checklists_for_shared_facts,
    narrow_selected_checklists_by_resolved_facts,
    select_question_candidates,
    shared_blocking_fact_groups,
)
from pydantic import ValidationError


def _item(
    fact_key: str,
    *,
    weight: float = 1,
    blocking: bool = True,
    askable: bool = True,
    priority: int = 10,
    value_type: str = "categorical",
    allowed_values: list[str] | None = None,
    applicable_values: list[str] | None = None,
    depends_on: DependsOn | None = None,
) -> SufficiencyChecklistItem:
    resolved_allowed = allowed_values if allowed_values is not None else ["a", "b"]
    return SufficiencyChecklistItem(
        fact_key=fact_key,
        value_type=value_type,
        allowed_values=resolved_allowed,
        value_labels=(
            {value: value for value in resolved_allowed}
            if len(resolved_allowed) > 2
            else {}
        ),
        applicable_values=applicable_values,
        depends_on=depends_on,
        weight=weight,
        blocking=blocking,
        askable=askable,
        priority=priority,
        cau_hoi="Câu hỏi?",
        vi_sao_hoi="Vì lý do.",
        owner_ids=["khoan:dieu:139264:main:34:1"],
        provenance="test provenance",
        review_status="approved",
    )


def _known(fact_key: str, value: str = "a") -> IntakeFactEvidence:
    return IntakeFactEvidence(
        fact_key=fact_key, value=value, resolution="known", origin="user_answer"
    )


def _unknown(fact_key: str) -> IntakeFactEvidence:
    return IntakeFactEvidence(
        fact_key=fact_key, value=None, resolution="explicit_unknown", origin="user_answer"
    )


# ---------- IntakeFactEvidence ----------


def test_known_evidence_requires_value() -> None:
    with pytest.raises(ValidationError):
        IntakeFactEvidence(
            fact_key="foo", value=None, resolution="known", origin="user_answer"
        )


def test_explicit_unknown_evidence_forbids_value() -> None:
    with pytest.raises(ValidationError):
        IntakeFactEvidence(
            fact_key="foo", value="bar", resolution="explicit_unknown", origin="user_answer"
        )


# ---------- SufficiencyChecklistItem/Catalog validation ----------


def test_categorical_item_requires_allowed_values() -> None:
    with pytest.raises(ValidationError):
        _item("foo", allowed_values=[])


def test_askable_item_requires_provenance_and_owner_ids() -> None:
    with pytest.raises(ValidationError):
        SufficiencyChecklistItem(
            fact_key="foo",
            value_type="categorical",
            allowed_values=["a", "b"],
            weight=1,
            blocking=True,
            askable=True,
            priority=10,
            cau_hoi="Câu hỏi?",
            vi_sao_hoi="Vì lý do.",
            owner_ids=[],
            provenance="",
            review_status="approved",
        )


def test_invalid_owner_id_shape_rejected() -> None:
    with pytest.raises(ValidationError):
        SufficiencyChecklistItem(
            fact_key="foo",
            value_type="categorical",
            allowed_values=["a", "b"],
            weight=1,
            blocking=True,
            askable=True,
            priority=10,
            cau_hoi="Câu hỏi?",
            vi_sao_hoi="Vì lý do.",
            owner_ids=["not-a-real-owner-id"],
            provenance="test",
            review_status="approved",
        )


def test_non_positive_weight_rejected() -> None:
    with pytest.raises(ValidationError):
        _item("foo", weight=0)


def test_duplicate_fact_key_within_one_checklist_rejected() -> None:
    with pytest.raises(ValidationError):
        SufficiencyChecklist(
            checklist_id="c1",
            issue_description="desc",
            scope_note="scope",
            items=[_item("foo"), _item("foo")],
        )


def test_conflicting_shared_fact_key_across_checklists_rejected() -> None:
    item_a = _item("shared", priority=10)
    item_b = _item("shared", priority=20)  # differs -> not byte-identical
    with pytest.raises(ValidationError):
        SufficiencyChecklistCatalog(
            schema_version="1.0",
            catalog_version="v1",
            domain="lao_dong",
            independent_legal_signoff=False,
            review_method="test",
            checklists=[
                SufficiencyChecklist(
                    checklist_id="c1", issue_description="d", scope_note="s", items=[item_a]
                ),
                SufficiencyChecklist(
                    checklist_id="c2", issue_description="d", scope_note="s", items=[item_b]
                ),
            ],
        )


def test_identical_shared_fact_key_across_checklists_allowed() -> None:
    item = _item("shared")
    catalog = SufficiencyChecklistCatalog(
        schema_version="1.0",
        catalog_version="v1",
        domain="lao_dong",
        independent_legal_signoff=False,
        review_method="test",
        checklists=[
            SufficiencyChecklist(
                checklist_id="c1", issue_description="d", scope_note="s", items=[item]
            ),
            SufficiencyChecklist(
                checklist_id="c2", issue_description="d", scope_note="s", items=[item]
            ),
        ],
    )
    assert catalog.all_checklist_ids() == ["c1", "c2"]


# ---------- applicable_items / compute_sufficiency_score ----------


def _catalog() -> SufficiencyChecklistCatalog:
    return SufficiencyChecklistCatalog(
        schema_version="1.0",
        catalog_version="v1",
        domain="lao_dong",
        independent_legal_signoff=False,
        review_method="test",
        checklists=[
            SufficiencyChecklist(
                checklist_id="c1",
                issue_description="d",
                scope_note="s",
                items=[
                    _item("blocking_high", weight=3, blocking=True, priority=5),
                    _item("optional_low", weight=1, blocking=False, priority=20),
                ],
            ),
            SufficiencyChecklist(
                checklist_id="c2",
                issue_description="d",
                scope_note="s",
                items=[_item("other_blocking", weight=1, blocking=True, priority=10)],
            ),
        ],
    )


def test_applicable_items_only_selected_checklists() -> None:
    items = applicable_items(_catalog(), ["c1"])
    assert set(items) == {"blocking_high", "optional_low"}


def test_score_all_missing_is_zero_and_blocking_unsatisfied() -> None:
    items = applicable_items(_catalog(), ["c1"])
    score, blocking_ok = compute_sufficiency_score(items, {})
    assert score == 0.0
    assert blocking_ok is False


def test_score_all_known_is_one_and_blocking_satisfied() -> None:
    items = applicable_items(_catalog(), ["c1"])
    evidence = {"blocking_high": _known("blocking_high"), "optional_low": _known("optional_low")}
    score, blocking_ok = compute_sufficiency_score(items, evidence)
    assert score == 1.0
    assert blocking_ok is True


def test_score_partial_known_weighted_correctly() -> None:
    items = applicable_items(_catalog(), ["c1"])  # weights 3 + 1 = 4
    evidence = {"optional_low": _known("optional_low")}  # only weight-1 item known
    score, blocking_ok = compute_sufficiency_score(items, evidence)
    assert score == pytest.approx(0.25)
    assert blocking_ok is False  # blocking_high still missing


def test_explicit_unknown_does_not_count_as_known() -> None:
    items = applicable_items(_catalog(), ["c1"])
    evidence = {"blocking_high": _unknown("blocking_high"), "optional_low": _known("optional_low")}
    score, blocking_ok = compute_sufficiency_score(items, evidence)
    assert score == pytest.approx(0.25)
    assert blocking_ok is False


# ---------- select_question_candidates ----------


def test_candidates_sorted_blocking_first_then_priority_then_order() -> None:
    catalog = SufficiencyChecklistCatalog(
        schema_version="1.0",
        catalog_version="v1",
        domain="lao_dong",
        independent_legal_signoff=False,
        review_method="test",
        checklists=[
            SufficiencyChecklist(
                checklist_id="c1",
                issue_description="d",
                scope_note="s",
                items=[
                    _item("low_priority_optional", weight=1, blocking=False, priority=5),
                    _item("high_priority_blocking", weight=1, blocking=True, priority=50),
                    _item("mid_priority_blocking", weight=1, blocking=True, priority=10),
                ],
            )
        ],
    )
    items = applicable_items(catalog, ["c1"])
    candidates = select_question_candidates(items, {}, [], batch_size=3)
    assert [item.fact_key for item in candidates] == [
        "mid_priority_blocking",
        "high_priority_blocking",
        "low_priority_optional",
    ]


def test_candidates_exclude_known_explicit_unknown_and_asked() -> None:
    items = applicable_items(_catalog(), ["c1", "c2"])
    evidence = {"blocking_high": _known("blocking_high")}
    candidates = select_question_candidates(
        items, evidence, ["other_blocking"], batch_size=3
    )
    assert [item.fact_key for item in candidates] == ["optional_low"]


def test_candidates_respect_batch_size() -> None:
    items = applicable_items(_catalog(), ["c1", "c2"])
    candidates = select_question_candidates(items, {}, [], batch_size=1)
    assert len(candidates) == 1


def test_non_askable_item_never_a_candidate() -> None:
    catalog = SufficiencyChecklistCatalog(
        schema_version="1.0",
        catalog_version="v1",
        domain="lao_dong",
        independent_legal_signoff=False,
        review_method="test",
        checklists=[
            SufficiencyChecklist(
                checklist_id="c1",
                issue_description="d",
                scope_note="s",
                items=[_item("not_askable", askable=False)],
            )
        ],
    )
    items = applicable_items(catalog, ["c1"])
    assert select_question_candidates(items, {}, [], batch_size=3) == []


# ---------- derive_sufficiency_status ----------


def test_status_unresolved_checklist_selection() -> None:
    status = derive_sufficiency_status(
        checklist_selection_resolved=False,
        score=0.0,
        blocking_satisfied=False,
        threshold=0.7,
        has_remaining_candidates=True,
        can_ask_more=True,
    )
    assert status == "BLOCKED_CHECKLIST_UNRESOLVED"


def test_status_sufficient() -> None:
    status = derive_sufficiency_status(
        checklist_selection_resolved=True,
        score=0.9,
        blocking_satisfied=True,
        threshold=0.7,
        has_remaining_candidates=False,
        can_ask_more=False,
    )
    assert status == "SUFFICIENT"


def test_status_below_threshold_but_all_blocking_satisfied_is_not_sufficient() -> None:
    # score below threshold still blocks SUFFICIENT even if blocking items
    # are all known -- both conditions are required (plan §6).
    status = derive_sufficiency_status(
        checklist_selection_resolved=True,
        score=0.5,
        blocking_satisfied=True,
        threshold=0.7,
        has_remaining_candidates=False,
        can_ask_more=False,
    )
    assert status == "EXHAUSTED_WITH_GAPS"


def test_status_pending_when_candidates_and_rounds_remain() -> None:
    status = derive_sufficiency_status(
        checklist_selection_resolved=True,
        score=0.3,
        blocking_satisfied=False,
        threshold=0.7,
        has_remaining_candidates=True,
        can_ask_more=True,
    )
    assert status == "PENDING"


def test_status_exhausted_when_no_more_candidates() -> None:
    status = derive_sufficiency_status(
        checklist_selection_resolved=True,
        score=0.3,
        blocking_satisfied=False,
        threshold=0.7,
        has_remaining_candidates=False,
        can_ask_more=True,
    )
    assert status == "EXHAUSTED_WITH_GAPS"


def test_status_exhausted_when_rounds_used_up() -> None:
    status = derive_sufficiency_status(
        checklist_selection_resolved=True,
        score=0.3,
        blocking_satisfied=False,
        threshold=0.7,
        has_remaining_candidates=True,
        can_ask_more=False,
    )
    assert status == "EXHAUSTED_WITH_GAPS"


# ---------- applicable_values validation ----------


def test_applicable_values_must_be_subset_of_allowed_values() -> None:
    with pytest.raises(ValidationError):
        SufficiencyChecklistItem(
            fact_key="ground",
            value_type="categorical",
            allowed_values=["v1", "v2", "v3"],
            value_labels={"v1": "l1", "v2": "l2", "v3": "l3"},
            applicable_values=["v1", "not_allowed"],
            weight=1,
            blocking=True,
            askable=True,
            priority=10,
            cau_hoi="Câu hỏi?",
            vi_sao_hoi="Vì lý do.",
            owner_ids=["khoan:dieu:139264:main:34:1"],
            provenance="test",
            review_status="approved",
        )


def test_applicable_values_must_be_non_empty_when_set() -> None:
    with pytest.raises(ValidationError):
        _item("ground", allowed_values=["v1", "v2"], applicable_values=[])


def test_applicable_values_none_means_unrestricted() -> None:
    item = _item("ground", allowed_values=["v1", "v2"])
    assert item.applicable_values is None


def test_shared_fact_key_differing_only_in_applicable_values_is_allowed() -> None:
    """The byte-identical shared-contract rule must not block the exact
    mechanism it exists to support: two checklists sharing one decisive
    fact, each narrowing it to a different, disjoint subset of values."""

    item_a = _item(
        "ground", allowed_values=["v1", "v2", "v3"], applicable_values=["v1", "v2"]
    )
    item_b = _item(
        "ground", allowed_values=["v1", "v2", "v3"], applicable_values=["v3"]
    )
    catalog = SufficiencyChecklistCatalog(
        schema_version="1.0",
        catalog_version="v1",
        domain="lao_dong",
        independent_legal_signoff=False,
        review_method="test",
        checklists=[
            SufficiencyChecklist(
                checklist_id="severance", issue_description="d", scope_note="s", items=[item_a]
            ),
            SufficiencyChecklist(
                checklist_id="jobloss", issue_description="d", scope_note="s", items=[item_b]
            ),
        ],
    )
    assert catalog.all_checklist_ids() == ["severance", "jobloss"]


# ---------- shared-fact expand/narrow (plan §2 point 5: code owns policy) ----------


def _shared_fact_catalog() -> SufficiencyChecklistCatalog:
    ground_a = _item(
        "ground", allowed_values=["v1", "v2", "v3"], applicable_values=["v1", "v2"]
    )
    ground_b = _item(
        "ground", allowed_values=["v1", "v2", "v3"], applicable_values=["v3"]
    )
    return SufficiencyChecklistCatalog(
        schema_version="1.0",
        catalog_version="v1",
        domain="lao_dong",
        independent_legal_signoff=False,
        review_method="test",
        checklists=[
            SufficiencyChecklist(
                checklist_id="severance",
                issue_description="d",
                scope_note="s",
                items=[ground_a],
            ),
            SufficiencyChecklist(
                checklist_id="jobloss",
                issue_description="d",
                scope_note="s",
                items=[ground_b],
            ),
            SufficiencyChecklist(
                checklist_id="notice",
                issue_description="d",
                scope_note="s",
                items=[_item("unrelated_fact")],
            ),
        ],
    )


def test_shared_blocking_fact_groups_finds_the_pair() -> None:
    groups = shared_blocking_fact_groups(_shared_fact_catalog())
    assert groups == {"ground": ["severance", "jobloss"]}


def test_shared_blocking_fact_groups_empty_when_no_sharing() -> None:
    catalog = SufficiencyChecklistCatalog(
        schema_version="1.0",
        catalog_version="v1",
        domain="lao_dong",
        independent_legal_signoff=False,
        review_method="test",
        checklists=[
            SufficiencyChecklist(
                checklist_id="c1", issue_description="d", scope_note="s", items=[_item("a")]
            ),
        ],
    )
    assert shared_blocking_fact_groups(catalog) == {}


def test_expand_adds_sibling_when_one_member_selected() -> None:
    catalog = _shared_fact_catalog()
    expanded = expand_selected_checklists_for_shared_facts(catalog, ["severance"])
    assert set(expanded) == {"severance", "jobloss"}


def test_expand_is_noop_for_unrelated_checklist() -> None:
    catalog = _shared_fact_catalog()
    expanded = expand_selected_checklists_for_shared_facts(catalog, ["notice"])
    assert expanded == ["notice"]


def test_expand_does_not_duplicate_already_selected_members() -> None:
    catalog = _shared_fact_catalog()
    expanded = expand_selected_checklists_for_shared_facts(
        catalog, ["severance", "jobloss"]
    )
    assert expanded == ["severance", "jobloss"]


def test_narrow_keeps_both_when_ground_unresolved() -> None:
    catalog = _shared_fact_catalog()
    narrowed = narrow_selected_checklists_by_resolved_facts(
        catalog, ["severance", "jobloss"], {}
    )
    assert set(narrowed) == {"severance", "jobloss"}


def test_narrow_keeps_both_when_ground_explicit_unknown() -> None:
    catalog = _shared_fact_catalog()
    narrowed = narrow_selected_checklists_by_resolved_facts(
        catalog, ["severance", "jobloss"], {"ground": _unknown("ground")}
    )
    assert set(narrowed) == {"severance", "jobloss"}


def test_narrow_drops_jobloss_when_ground_resolves_to_severance_value() -> None:
    """This is the confirmed live bug this mechanism fixes: a ground value
    outside job-loss's applicable_values (e.g. disciplinary dismissal) must
    no longer leave job-loss selected once the ground is known."""

    catalog = _shared_fact_catalog()
    narrowed = narrow_selected_checklists_by_resolved_facts(
        catalog, ["severance", "jobloss"], {"ground": _known("ground", "v1")}
    )
    assert narrowed == ["severance"]


def test_narrow_drops_severance_when_ground_resolves_to_jobloss_value() -> None:
    catalog = _shared_fact_catalog()
    narrowed = narrow_selected_checklists_by_resolved_facts(
        catalog, ["severance", "jobloss"], {"ground": _known("ground", "v3")}
    )
    assert narrowed == ["jobloss"]


def test_narrow_leaves_unrestricted_checklist_untouched() -> None:
    catalog = _shared_fact_catalog()
    narrowed = narrow_selected_checklists_by_resolved_facts(
        catalog, ["notice"], {"ground": _known("ground", "v1")}
    )
    assert narrowed == ["notice"]


# ---------- depends_on (conditional questioning, live bug fix 2026-08-09)
# ("Sếp em kêu nghỉ việc ngang không báo trước..." batched 3 questions in
# one round even though 2 of them only made sense after the 1st was
# answered) ----------


def test_depends_on_rejects_self_reference() -> None:
    with pytest.raises(ValidationError):
        _item(
            "b",
            depends_on=DependsOn(fact_key="b", values=["x"]),
        )


def test_select_question_candidates_withholds_pending_dependent() -> None:
    anchor = _item("anchor", priority=5)
    dependent = _item(
        "dependent",
        blocking=False,
        priority=20,
        depends_on=DependsOn(fact_key="anchor", values=["x"]),
    )
    items = {"anchor": anchor, "dependent": dependent}
    candidates = select_question_candidates(items, {}, [], batch_size=3)
    assert [item.fact_key for item in candidates] == ["anchor"]


def test_select_question_candidates_offers_dependent_once_triggered() -> None:
    anchor = _item("anchor", priority=5)
    dependent = _item(
        "dependent",
        blocking=False,
        priority=20,
        depends_on=DependsOn(fact_key="anchor", values=["x"]),
    )
    items = {"anchor": anchor, "dependent": dependent}
    candidates = select_question_candidates(
        items, {"anchor": _known("anchor", "x")}, [], batch_size=3
    )
    assert [item.fact_key for item in candidates] == ["dependent"]


def test_select_question_candidates_withholds_dependent_when_anchor_explicit_unknown() -> None:
    anchor = _item("anchor", priority=5)
    dependent = _item(
        "dependent",
        blocking=False,
        priority=20,
        depends_on=DependsOn(fact_key="anchor", values=["x"]),
    )
    items = {"anchor": anchor, "dependent": dependent}
    candidates = select_question_candidates(
        items, {"anchor": _unknown("anchor")}, [], batch_size=3
    )
    assert candidates == []


def test_drop_inapplicable_dependent_items_removes_excluded() -> None:
    anchor = _item("anchor", priority=5)
    dependent = _item(
        "dependent",
        blocking=False,
        priority=20,
        depends_on=DependsOn(fact_key="anchor", values=["x"]),
    )
    items = {"anchor": anchor, "dependent": dependent}
    kept = drop_inapplicable_dependent_items(items, {"anchor": _known("anchor", "y")})
    assert set(kept) == {"anchor"}


def test_drop_inapplicable_dependent_items_keeps_triggered() -> None:
    anchor = _item("anchor", priority=5)
    dependent = _item(
        "dependent",
        blocking=False,
        priority=20,
        depends_on=DependsOn(fact_key="anchor", values=["x"]),
    )
    items = {"anchor": anchor, "dependent": dependent}
    kept = drop_inapplicable_dependent_items(items, {"anchor": _known("anchor", "x")})
    assert set(kept) == {"anchor", "dependent"}


def test_drop_inapplicable_dependent_items_keeps_pending() -> None:
    """Dropping only happens once the anchor is *known* and outside the
    trigger set -- genuine uncertainty must never silently remove an item
    from scoring (same posture as narrow_selected_checklists_by_resolved_
    facts elsewhere in this module)."""

    anchor = _item("anchor", priority=5)
    dependent = _item(
        "dependent",
        blocking=False,
        priority=20,
        depends_on=DependsOn(fact_key="anchor", values=["x"]),
    )
    items = {"anchor": anchor, "dependent": dependent}
    kept = drop_inapplicable_dependent_items(items, {})
    assert set(kept) == {"anchor", "dependent"}


def test_two_round_batching_asks_anchor_then_dependent_not_both_at_once() -> None:
    """End-to-end of the reported bug's fix at the pure-function level: round
    1 offers only the anchor; after it resolves to a triggering value, round
    2 offers the dependent -- never both in the same batch."""

    anchor = _item("anchor", priority=5)
    dependent = _item(
        "dependent",
        blocking=False,
        priority=20,
        depends_on=DependsOn(fact_key="anchor", values=["x"]),
    )
    items = {"anchor": anchor, "dependent": dependent}

    round1 = select_question_candidates(items, {}, [], batch_size=3)
    assert [item.fact_key for item in round1] == ["anchor"]

    fact_evidence = {"anchor": _known("anchor", "x")}
    narrowed_items = drop_inapplicable_dependent_items(items, fact_evidence)
    round2 = select_question_candidates(
        narrowed_items, fact_evidence, ["anchor"], batch_size=3
    )
    assert [item.fact_key for item in round2] == ["dependent"]
