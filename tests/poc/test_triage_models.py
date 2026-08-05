"""Pure unit tests for Phase 14 triage models and contracts (WP1)."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from legal_poc.triage_models import (
    EmergencyCategory,
    EmergencyHotline,
    EmergencyMatch,
    Phase14CaseState,
    Phase14GoldFixture,
    TriageRoutingEntry,
)


def test_triage_routing_entry_valid() -> None:
    entry = TriageRoutingEntry(
        domain="lao_dong",
        muc_lien_quan="cao",
        khia_canh="Trợ cấp thôi việc",
    )
    assert entry.domain == "lao_dong"
    assert entry.muc_lien_quan == "cao"


def test_triage_routing_entry_invalid_muc_lien_quan() -> None:
    with pytest.raises(ValidationError):
        TriageRoutingEntry(
            domain="lao_dong",
            muc_lien_quan="rat_cao",  # not in enum
            khia_canh="Trợ cấp thôi việc",
        )


def test_emergency_match_valid() -> None:
    match = EmergencyMatch(
        category_id="domestic_violence",
        display_name="Bạo lực gia đình",
        emergency_level="HIGH",
        matched_keyword="bạo hành gia đình",
        hotlines=[EmergencyHotline(number="111", label="Tổng đài 111")],
    )
    assert match.category_id == "domestic_violence"
    assert match.hotlines[0].number == "111"


def test_phase14_case_state_inheritance() -> None:
    state = Phase14CaseState(
        case_id="case1",
        question="Tôi muốn hỏi luật",
        domain="lao_dong",
        consultation_date="2026-08-03",
        loai_yeu_cau="vu_viec",
        intake_domain_hint="lao_dong",
    )
    assert state.routing == []
    assert state.escalation is None
    assert state.emergency_details is None


def test_phase14_gold_fixture_emergency_validation() -> None:
    with pytest.raises(ValidationError):
        Phase14GoldFixture(
            fixture_id="f1",
            split="dev",
            question="Cứu tôi với",
            expected_emergency_detected=True,
            expected_emergency_category_id=None,  # Invalid: requires category_id
            expected_escalation="EMERGENCY_DETECTED",
            provenance="test",
        )
