"""Contract tests for Phase 12 manifests, leakage scan and sealed ledger."""

from __future__ import annotations

from pathlib import Path

import legal_poc.case_file_eval as phase12_eval
import pytest
from legal_poc.errors import RetrievalAgentError
from legal_poc.io_utils import load_json


def test_phase12_config_gold_manifest_counts_and_hashes_validate() -> None:
    config = phase12_eval.load_phase12_config()
    gold = phase12_eval.load_phase12_gold()
    manifest = phase12_eval.load_phase12_manifest()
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
    phase12_eval.validate_phase12_contracts(config)


def test_phase12_runtime_config_entrypoint_have_no_normalized_gold_literal() -> None:
    phase12_eval.scan_phase12_gold_literals(phase12_eval.load_phase12_gold())


def test_phase12_report_contract_rejects_stale_source_or_gold_hash() -> None:
    config = phase12_eval.load_phase12_config()
    input_contract = phase12_eval._static_report_input_contract_12("negative")
    input_contract["runtime_attestation"] = {
        "backend": "ollama",
        "model": config.generator_model,
        "digest": config.generator_digest,
    }
    report = {"input_contract": input_contract}
    phase12_eval._validate_report_input_contract_12(report, "negative")
    stale = {**report, "input_contract": {**report["input_contract"]}}
    stale["input_contract"]["gold_sha256"] = "0" * 64
    with pytest.raises(RetrievalAgentError, match="input contract drift"):
        phase12_eval._validate_report_input_contract_12(stale, "negative")


def test_phase12_sealed_ledger_is_consumed_before_model_call(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    state_path = tmp_path / "sealed_state.json"
    report_path = tmp_path / "sealed_report.json"
    freeze_path = tmp_path / "dev_freeze.json"
    freeze_path.write_text("{}", encoding="utf-8")
    monkeypatch.setattr(phase12_eval, "SEALED_STATE_PATH_12", state_path)
    monkeypatch.setattr(phase12_eval, "SEALED_REPORT_PATH_12", report_path)
    monkeypatch.setattr(phase12_eval, "DEV_FREEZE_PATH_12", freeze_path)
    monkeypatch.setattr(
        phase12_eval,
        "_validate_freeze_12",
        lambda: {"freeze_sha256": "a" * 64},
    )

    class AttestedRuntime:
        @staticmethod
        def official_attestation() -> dict[str, str]:
            config = phase12_eval.load_phase12_config()
            return {
                "backend": "ollama",
                "model": config.generator_model,
                "digest": config.generator_digest,
            }

    runtime = AttestedRuntime()

    def fail_after_check(*_args: object, **_kwargs: object) -> dict[str, object]:
        assert load_json(state_path)["state"] == "RUNNING"
        assert _kwargs["cache_mode"] == "sealed_fresh"
        raise RuntimeError("simulated model interruption")

    monkeypatch.setattr(phase12_eval, "evaluate_split_12", fail_after_check)
    with pytest.raises(RuntimeError, match="simulated model interruption"):
        phase12_eval.execute_sealed_once_12(runtime, confirmed=True)  # type: ignore[arg-type]
    ledger = load_json(state_path)
    assert ledger["state"] == "RUNNING"
    assert ledger["execution_count"] == 1

    with pytest.raises(RetrievalAgentError, match="already consumed"):
        phase12_eval.execute_sealed_once_12(runtime, confirmed=True)  # type: ignore[arg-type]


def test_phase12_freeze_cannot_be_replaced_after_sealed_use(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    sealed_state_path = tmp_path / "sealed_state.json"
    sealed_state_path.write_text("{}", encoding="utf-8")
    monkeypatch.setattr(phase12_eval, "SEALED_STATE_PATH_12", sealed_state_path)
    monkeypatch.setattr(
        phase12_eval,
        "SEALED_REPORT_PATH_12",
        tmp_path / "sealed_report.json",
    )
    with pytest.raises(RetrievalAgentError, match="after sealed use"):
        phase12_eval.freeze_dev_12()
