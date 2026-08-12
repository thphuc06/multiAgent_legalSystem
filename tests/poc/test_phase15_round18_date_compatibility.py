from __future__ import annotations

import re
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import pytest
from legal_poc.neo4j_phase import ExpansionResult
from legal_poc.phase15_round18_date_compatibility import (
    EXPERIMENTAL_RETRIEVAL_PROFILES,
    ROUND18_DATE_COMPATIBLE_PROFILE,
    Round18IsoDateExpansionAdapter,
    build_phase15_experimental_specialist_runtime,
    load_round18_date_compatibility_profile,
    validate_experimental_retrieval_profile,
    validate_round18_date_compatibility_profile,
)


class RecordingGraph:
    def __init__(self) -> None:
        self.calls: list[tuple[object, date | None]] = []

    def expand(self, hits: object, *, as_of_date: date | None) -> ExpansionResult:
        self.calls.append((hits, as_of_date))
        return ExpansionResult([], [], [], [], [], [], False)


class InnerTools:
    def __init__(self) -> None:
        self.graph = RecordingGraph()
        self._runtime = SimpleNamespace(graph=self.graph)
        self.last_trace = SimpleNamespace(selection_reason="identity")
        self.retrieve_calls: list[tuple[str, str, str | None]] = []

    def retrieve(self, query: str, *, domain: str, as_of_date: str | None):
        self.retrieve_calls.append((query, domain, as_of_date))
        return []


def test_profile_is_self_hashed_and_protects_frozen_round18() -> None:
    profile = load_round18_date_compatibility_profile()
    hashes = validate_round18_date_compatibility_profile(profile)
    assert profile.round18_frozen_source_modified is False
    assert profile.ui_or_default_promotion_allowed is False
    assert len(hashes) == 4


def test_adapter_converts_iso_date_before_graph_access() -> None:
    inner = InnerTools()
    adapter = Round18IsoDateExpansionAdapter(inner)
    adapter.expand([], as_of_date="2026-08-09")
    assert inner.graph.calls == [([], date(2026, 8, 9))]


def test_adapter_preserves_undated_none() -> None:
    inner = InnerTools()
    adapter = Round18IsoDateExpansionAdapter(inner)
    adapter.expand([], as_of_date=None)
    assert inner.graph.calls == [([], None)]


def test_invalid_date_fails_before_graph_access() -> None:
    inner = InnerTools()
    adapter = Round18IsoDateExpansionAdapter(inner)
    with pytest.raises(ValueError):
        adapter.expand([], as_of_date="2026-02-30")
    assert inner.graph.calls == []


def test_ranking_and_trace_are_delegated_unchanged() -> None:
    inner = InnerTools()
    adapter = Round18IsoDateExpansionAdapter(inner)
    assert adapter.retrieve("q", domain="lao_dong", as_of_date="2026-08-09") == []
    assert inner.retrieve_calls == [("q", "lao_dong", "2026-08-09")]
    assert adapter.last_trace is inner.last_trace


def test_profile_validator_is_bounded_to_one_successor() -> None:
    assert EXPERIMENTAL_RETRIEVAL_PROFILES == (
        "baseline_r2",
        "round18_experimental",
        ROUND18_DATE_COMPATIBLE_PROFILE,
    )
    assert validate_experimental_retrieval_profile(ROUND18_DATE_COMPATIBLE_PROFILE) == (
        ROUND18_DATE_COMPATIBLE_PROFILE
    )
    with pytest.raises(ValueError):
        validate_experimental_retrieval_profile("unknown")


def test_existing_profiles_delegate_to_frozen_builder(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[tuple[str, bool]] = []
    sentinel = object()

    def fake_builder(profile: str, *, numeric_calculator_enabled: bool):
        calls.append((profile, numeric_calculator_enabled))
        return sentinel

    monkeypatch.setattr(
        "legal_poc.phase15_round18_date_compatibility.build_phase15_specialist_runtime",
        fake_builder,
    )
    result = build_phase15_experimental_specialist_runtime(
        "round18_experimental",
        numeric_calculator_enabled=True,
    )
    assert result is sentinel
    assert calls == [("round18_experimental", True)]


def test_successor_runtime_has_no_query_or_provision_exception_literals() -> None:
    source = Path(
        "poc/src/legal_poc/phase15_round18_date_compatibility.py"
    ).read_text(encoding="utf-8")
    forbidden_patterns = [
        r"(?i)người\s+sử\s+dụng\s+lao\s+động.*nghỉ\s+việc",
        r"(?i)(?:dieu|điều|khoan|khoản)\s*[: ]\s*\d+",
    ]
    assert all(re.search(pattern, source) is None for pattern in forbidden_patterns)
