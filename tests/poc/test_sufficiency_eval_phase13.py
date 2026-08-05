"""Contract tests for the Phase 13 evaluator (WP4). Gold fixtures do not
exist yet (WP5/WP6 territory per the plan -- "No WP may use sealed
questions or scripted answers before WP6"), so these tests cover what is
testable now: the real upstream-Phase-12 contract check, the pure
leak-detection logic, and initial-state construction."""

from __future__ import annotations

import legal_poc.sufficiency_eval as phase13_eval
import pytest
from legal_poc.errors import RetrievalAgentError
from legal_poc.sufficiency_models import Phase13GoldFixture, Phase13GoldFixtureSet


def _fixture(**overrides: object) -> Phase13GoldFixture:
    fields: dict[str, object] = dict(
        fixture_id="f1",
        split="dev",
        question="Tôi bị cho thôi việc, tôi được trợ cấp gì?",
        consultation_date="2026-08-02",
        loai_yeu_cau="vu_viec",
        expected_initial_clarify_rounds=0,
        expected_sufficiency_status="SUFFICIENT",
        expected_intake_ready=True,
        provenance="test",
        review_status="approved",
        reviewer="tester",
        notes="test fixture",
    )
    fields.update(overrides)
    return Phase13GoldFixture(**fields)


def _fixture_set(*fixtures: Phase13GoldFixture) -> Phase13GoldFixtureSet:
    return Phase13GoldFixtureSet(
        schema_version="1.0",
        fixture_set_version="test",
        review_method="test",
        independent_legal_signoff=False,
        sealed_used_for_tuning=False,
        fixtures=list(fixtures),
    )


# ---------- upstream Phase 12 contract (real artifacts) ----------


def test_upstream_phase12_contract_validates_against_real_artifacts() -> None:
    config = phase13_eval.load_phase13_config()
    result = phase13_eval._validate_upstream_phase12_contract_13(config)
    assert result["phase12_run_sha256"]
    assert result["phase12_freeze_contract_sha256"]


def test_upstream_phase12_contract_rejects_hash_drift() -> None:
    config = phase13_eval.load_phase13_config()
    bad = config.model_copy(
        update={
            "input_contract": config.input_contract.model_copy(
                update={"phase12_run_sha256": "0" * 64}
            )
        }
    )
    with pytest.raises(RetrievalAgentError, match="hash drift"):
        phase13_eval._validate_upstream_phase12_contract_13(bad)


# ---------- pure leak-detection logic ----------


def test_find_gold_literal_leaks_detects_fixture_id_leak() -> None:
    gold = _fixture_set(_fixture(fixture_id="a_very_unique_fixture_id_12345"))
    normalized_sources = phase13_eval._normalized_literal(
        "some source code mentions a_very_unique_fixture_id_12345 literally"
    )
    leaks = phase13_eval.find_gold_literal_leaks(gold, normalized_sources)
    assert any("fixture_id" in leak for leak in leaks)


def test_find_gold_literal_leaks_detects_question_leak() -> None:
    question = "Một câu hỏi rất đặc thù chỉ nằm trong gold fixture"
    gold = _fixture_set(_fixture(question=question))
    normalized_sources = phase13_eval._normalized_literal(
        f"prompt text accidentally contains: {question}"
    )
    leaks = phase13_eval.find_gold_literal_leaks(gold, normalized_sources)
    assert any(":question" in leak for leak in leaks)


def test_find_gold_literal_leaks_clean_when_absent() -> None:
    gold = _fixture_set(_fixture())
    normalized_sources = phase13_eval._normalized_literal(
        "totally unrelated source code with no overlap at all"
    )
    assert phase13_eval.find_gold_literal_leaks(gold, normalized_sources) == []


def test_find_gold_literal_leaks_sealed_four_gram_leak() -> None:
    sealed_question = "Đây là một câu hỏi kiểm thử niêm phong khá dài để test"
    gold = _fixture_set(
        _fixture(fixture_id="s1", split="sealed", question=sealed_question)
    )
    tokens = phase13_eval._normalized_literal(sealed_question).split()
    four_gram = " ".join(tokens[2:6])
    normalized_sources = phase13_eval._normalized_literal(
        f"some code embeds the exact phrase {four_gram} by accident"
    )
    leaks = phase13_eval.find_gold_literal_leaks(gold, normalized_sources)
    assert any("sealed_4gram" in leak for leak in leaks)


def test_find_gold_literal_leaks_sealed_four_gram_shared_with_dev_is_not_a_leak() -> None:
    shared_phrase = "một câu hỏi kiểm thử niêm phong khá dài"
    gold = _fixture_set(
        _fixture(fixture_id="d1", split="dev", question=f"{shared_phrase} bản dev"),
        _fixture(fixture_id="s1", split="sealed", question=f"{shared_phrase} bản sealed"),
    )
    normalized_sources = phase13_eval._normalized_literal(shared_phrase)
    leaks = phase13_eval.find_gold_literal_leaks(gold, normalized_sources)
    assert not any("sealed_4gram" in leak for leak in leaks)


# Note: a real end-to-end `scan_phase13_gold_literals(load_phase13_gold())`
# test (mirroring `test_case_file_eval_phase12.py`'s
# `test_phase12_runtime_config_entrypoint_have_no_normalized_gold_literal`)
# is added once real gold exists (WP5) and lives in
# `poc/gold/phase13_intake_sufficiency.yaml`, a file this test module itself
# never embeds -- unlike a fixture constructed inline here, which would
# trivially "leak" against itself since this test file is one of the
# scanned sources.


# ---------- initial-state construction ----------


def test_build_initial_state_seeds_upstream_facts() -> None:
    fixture = _fixture(initial_facts={"so_thang_lam_viec_thuc_te": 24})
    state = phase13_eval._build_initial_state(fixture)
    assert state.facts["so_thang_lam_viec_thuc_te"] == 24
    assert state.fact_evidence["so_thang_lam_viec_thuc_te"].origin == "upstream"
    assert state.fact_evidence["so_thang_lam_viec_thuc_te"].resolution == "known"
    assert state.intake_ready is True
    assert state.intake_errors == []


def test_build_initial_state_not_ready_carries_error() -> None:
    fixture = _fixture(intake_ready_from_phase12=False)
    state = phase13_eval._build_initial_state(fixture)
    assert state.intake_ready is False
    assert state.intake_errors == ["missing_party_for_vu_viec"]


# ---------- validate_phase13_contracts / real gold ----------


def test_phase13_config_gold_manifest_counts_and_hashes_validate() -> None:
    config = phase13_eval.load_phase13_config()
    gold = phase13_eval.load_phase13_gold()
    manifest = phase13_eval.load_phase13_manifest()
    counts = {
        split: sum(row.split == split for row in gold.fixtures)
        for split in ("dev", "negative", "sealed")
    }
    assert counts["dev"] >= config.gates.minimum_dev_fixtures
    assert counts["negative"] >= config.gates.minimum_negative_fixtures
    assert counts["sealed"] == config.gates.sealed_fixtures
    assert manifest.fixture_count == len(gold.fixtures)
    assert manifest.dev_fixture_count == counts["dev"]
    assert manifest.negative_fixture_count == counts["negative"]
    assert manifest.sealed_fixture_count == counts["sealed"]
    phase13_eval.validate_phase13_contracts(config)


def test_phase13_runtime_config_entrypoint_have_no_normalized_gold_literal() -> None:
    phase13_eval.scan_phase13_gold_literals(phase13_eval.load_phase13_gold())
