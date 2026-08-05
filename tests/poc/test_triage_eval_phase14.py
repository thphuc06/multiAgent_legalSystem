"""Contract tests for Phase 14 evaluator and anti-hardcode scanner (WP4)."""

from __future__ import annotations

import pytest

import legal_poc.triage_eval as phase14_eval
from legal_poc.errors import RetrievalAgentError
from legal_poc.triage_models import Phase14GoldFixture, Phase14GoldFixtureSet


def _fixture(**overrides: object) -> Phase14GoldFixture:
    fields: dict[str, object] = dict(
        fixture_id="f1",
        split="dev",
        question="Tôi làm việc 3 năm bị công ty cho nghỉ việc.",
        provenance="test",
    )
    fields.update(overrides)
    return Phase14GoldFixture(**fields)


def _fixture_set(*fixtures: Phase14GoldFixture) -> Phase14GoldFixtureSet:
    return Phase14GoldFixtureSet(
        schema_version="1.0",
        fixture_set_version="test",
        review_method="test",
        fixtures=list(fixtures),
    )


def test_upstream_phase13_contract_validates_against_real_artifacts() -> None:
    config = phase14_eval.load_phase14_config()
    result = phase14_eval._validate_upstream_phase13_contract_14(config)
    assert result["phase13_run_sha256"]
    assert result["phase13_dev_freeze_sha256"]


def test_upstream_phase13_contract_rejects_hash_drift() -> None:
    config = phase14_eval.load_phase14_config()
    bad = config.model_copy(
        update={
            "input_contract": config.input_contract.model_copy(
                update={"phase13_run_sha256": "0" * 64}
            )
        }
    )
    with pytest.raises(RetrievalAgentError, match="hash drift"):
        phase14_eval._validate_upstream_phase13_contract_14(bad)


def test_find_gold_literal_leaks_detects_fixture_id_leak() -> None:
    gold = _fixture_set(_fixture(fixture_id="unique_fixture_id_9999"))
    sources = phase14_eval._normalized_literal("code contains unique_fixture_id_9999 literally")
    leaks = phase14_eval.find_gold_literal_leaks_14(gold, sources)
    assert any("fixture_id" in leak for leak in leaks)


def test_find_gold_literal_leaks_detects_question_leak() -> None:
    q = "Câu hỏi đặc thù chỉ có trong gold fixture phase 14"
    gold = _fixture_set(_fixture(question=q))
    sources = phase14_eval._normalized_literal(f"prompt embeds: {q}")
    leaks = phase14_eval.find_gold_literal_leaks_14(gold, sources)
    assert any(":question" in leak for leak in leaks)


def test_find_gold_literal_leaks_sealed_four_gram_leak() -> None:
    sealed_q = "Đây là một câu hỏi niêm phong riêng biệt cho phase 14"
    gold = _fixture_set(_fixture(fixture_id="s1", split="sealed", question=sealed_q))
    tokens = phase14_eval._normalized_literal(sealed_q).split()
    four_gram = " ".join(tokens[2:6])
    sources = phase14_eval._normalized_literal(f"code embeds {four_gram} by mistake")
    leaks = phase14_eval.find_gold_literal_leaks_14(gold, sources)
    assert any("sealed_4gram" in leak for leak in leaks)


def test_phase14_config_gold_manifest_counts_and_hashes_validate() -> None:
    config = phase14_eval.load_phase14_config()
    gold = phase14_eval.load_phase14_gold()
    manifest = phase14_eval.load_phase14_manifest()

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

    phase14_eval.validate_phase14_contracts(config)
