from __future__ import annotations

from datetime import date
from types import SimpleNamespace

import pytest
from legal_poc.neo4j_phase import ExpansionResult
from legal_poc.retrieval_agent import Phase6RetrievalTools


class RecordingGraph:
    def __init__(self) -> None:
        self.calls: list[tuple[object, date | None]] = []

    def expand(self, hits: object, *, as_of_date: date | None) -> ExpansionResult:
        self.calls.append((hits, as_of_date))
        return ExpansionResult([], [], [], [], [], [], False)


def _tools() -> tuple[Phase6RetrievalTools, RecordingGraph]:
    graph = RecordingGraph()
    runtime = SimpleNamespace(graph=graph)
    return Phase6RetrievalTools(runtime), graph  # type: ignore[arg-type]


def test_dated_expansion_converts_iso_string_to_python_date() -> None:
    tools, graph = _tools()
    tools.expand([], as_of_date="2026-08-08")
    assert graph.calls == [([], date(2026, 8, 8))]


def test_undated_expansion_preserves_none() -> None:
    tools, graph = _tools()
    tools.expand([], as_of_date=None)
    assert graph.calls == [([], None)]


def test_invalid_date_fails_before_graph_access() -> None:
    tools, graph = _tools()
    with pytest.raises(ValueError):
        tools.expand([], as_of_date="2026-02-30")
    assert graph.calls == []
