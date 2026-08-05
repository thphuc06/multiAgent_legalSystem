from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from legal_poc import retrieval_agent_eval as evaluation
from legal_poc.errors import RetrievalAgentError
from legal_poc.io_utils import load_json, write_json


def _pass_report(**updates: Any) -> dict[str, Any]:
    value: dict[str, Any] = {
        "schema_version": "1.0",
        "status": "PASS",
        "metrics": {
            "overall": 1.0,
            "packet_validity": 1.0,
            "temporal_validity": 1.0,
            "source_validity": 1.0,
            "expected_abstention_accuracy": 1.0,
            "budget_compliance": 1.0,
        },
        "performance": {},
        "run_performance": [],
    }
    value.update(updates)
    return value


def _patch_report_paths(monkeypatch: pytest.MonkeyPatch, root: Path) -> None:
    values = {
        "NEGATIVE_REPORT_PATH": root / "negative.json",
        "SEEN_REPORT_PATH": root / "seen.json",
        "DEV_REPORT_PATH": root / "dev.json",
        "STABILITY_REPORT_PATH": root / "stability.json",
        "DEV_FREEZE_PATH": root / "freeze.json",
        "SEALED_STATE_PATH": root / "sealed_state.json",
        "SEALED_REPORT_PATH": root / "sealed.json",
        "FINAL_REPORT_PATH": root / "final.json",
    }
    for name, path in values.items():
        monkeypatch.setattr(evaluation, name, path)


def test_freeze_hash_detects_any_report_drift(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    _patch_report_paths(monkeypatch, tmp_path)
    write_json(evaluation.NEGATIVE_REPORT_PATH, _pass_report())
    write_json(
        evaluation.SEEN_REPORT_PATH,
        _pass_report(
            known_phase7_miss_recovered=True,
            known_prior_sealed_failure_recovered=True,
        ),
    )
    write_json(evaluation.DEV_REPORT_PATH, _pass_report())
    write_json(
        evaluation.STABILITY_REPORT_PATH,
        _pass_report(fresh_stability=1.0),
    )
    frozen = evaluation.freeze_dev()
    assert frozen["state"] == "FROZEN_FOR_SEALED"
    assert frozen["sealed_executions"] == 0
    assert evaluation._validate_freeze()["freeze_sha256"] == frozen["freeze_sha256"]

    write_json(evaluation.DEV_REPORT_PATH, _pass_report(extra="drift"))
    with pytest.raises(RetrievalAgentError, match="frozen artifact drift"):
        evaluation._validate_freeze()


def test_freeze_hash_detects_runtime_source_drift(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    _patch_report_paths(monkeypatch, tmp_path)
    write_json(evaluation.NEGATIVE_REPORT_PATH, _pass_report())
    write_json(
        evaluation.SEEN_REPORT_PATH,
        _pass_report(
            known_phase7_miss_recovered=True,
            known_prior_sealed_failure_recovered=True,
        ),
    )
    write_json(evaluation.DEV_REPORT_PATH, _pass_report())
    write_json(
        evaluation.STABILITY_REPORT_PATH,
        _pass_report(fresh_stability=1.0),
    )
    runtime_source = tmp_path / "retrieval_agent.py"
    runtime_source.write_text("version = 1\n", encoding="utf-8")
    frozen_paths = {
        "negative_report": evaluation.NEGATIVE_REPORT_PATH,
        "seen_regression_report": evaluation.SEEN_REPORT_PATH,
        "dev_report": evaluation.DEV_REPORT_PATH,
        "fresh_stability_report": evaluation.STABILITY_REPORT_PATH,
        "runtime_source": runtime_source,
    }
    monkeypatch.setattr(evaluation, "_frozen_paths", lambda: frozen_paths)
    evaluation.freeze_dev()

    runtime_source.write_text("version = 2\n", encoding="utf-8")
    with pytest.raises(RetrievalAgentError, match="runtime_source"):
        evaluation._validate_freeze()


def test_sealed_ledger_is_written_before_execution_and_runs_once(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    _patch_report_paths(monkeypatch, tmp_path)
    write_json(evaluation.DEV_FREEZE_PATH, {"state": "fixture"})
    monkeypatch.setattr(
        evaluation,
        "_validate_freeze",
        lambda: {"freeze_sha256": "a" * 64},
    )
    calls: list[str] = []

    def fake_evaluate(*_: Any, **__: Any) -> dict[str, Any]:
        state = load_json(evaluation.SEALED_STATE_PATH)
        assert state["state"] == "RUNNING"
        assert state["execution_count"] == 1
        calls.append("sealed")
        return _pass_report(split="sealed", results=[])

    monkeypatch.setattr(evaluation, "evaluate_split", fake_evaluate)
    runtime = SimpleNamespace()
    first = evaluation.execute_sealed_once(runtime, confirmed=True)
    second = evaluation.execute_sealed_once(runtime, confirmed=True)
    assert first == second
    assert calls == ["sealed"]
    state = load_json(evaluation.SEALED_STATE_PATH)
    assert state["state"] == "COMPLETED"
    assert state["execution_count"] == 1


def test_incomplete_sealed_execution_can_never_be_retried(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    _patch_report_paths(monkeypatch, tmp_path)
    write_json(
        evaluation.SEALED_STATE_PATH,
        {
            "state": "RUNNING",
            "execution_count": 1,
        },
    )
    with pytest.raises(RetrievalAgentError, match="already consumed"):
        evaluation.execute_sealed_once(SimpleNamespace(), confirmed=True)


def test_finalize_authorizes_only_deterministic_verification(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    _patch_report_paths(monkeypatch, tmp_path)
    write_json(
        evaluation.NEGATIVE_REPORT_PATH,
        _pass_report(safety_accuracy=1.0),
    )
    write_json(
        evaluation.SEEN_REPORT_PATH,
        _pass_report(
            known_phase7_miss_recovered=True,
            known_prior_sealed_failure_recovered=True,
        ),
    )
    write_json(evaluation.DEV_REPORT_PATH, _pass_report())
    write_json(
        evaluation.STABILITY_REPORT_PATH,
        _pass_report(fresh_stability=1.0),
    )
    write_json(evaluation.DEV_FREEZE_PATH, {"state": "FROZEN_FOR_SEALED"})
    write_json(evaluation.SEALED_REPORT_PATH, _pass_report())
    write_json(
        evaluation.SEALED_STATE_PATH,
        {
            "state": "COMPLETED",
            "execution_count": 1,
            "sealed_used_for_tuning": False,
        },
    )
    final = evaluation.finalize_phase7_5()
    assert final["status"] == "GO_NEXT_DETERMINISTIC_VERIFICATION"
    assert final["full_multiagent_authorized"] is False
    assert (
        final["claim_ceiling"]
        == "TECHNICAL_PASS_FOR_ISOLATED_RETRIEVAL_EVIDENCE_SUBAGENT"
    )
