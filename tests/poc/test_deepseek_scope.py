"""DeepSeek-primary scope and Qwen availability-fallback regression."""

from __future__ import annotations

import json
from typing import Any

import pytest
from legal_poc import (
    intake_classifier,
    narrative_fact_extractor,
    question_rewriter,
    specialist_lao_dong,
    sufficiency_runtime,
)


class _ScriptedClient:
    def __init__(self, decision: dict[str, Any]) -> None:
        self._content = json.dumps(decision, ensure_ascii=False)
        self.calls = 0

    def chat(self, **_kwargs: Any) -> Any:
        self.calls += 1

        class _Message:
            def __init__(self, content: str) -> None:
                self.content = content

        class _Response:
            def __init__(self, content: str) -> None:
                self.message = _Message(content)

        return _Response(self._content)


@pytest.mark.parametrize(
    ("module", "config", "cache_kind", "decision"),
    [
        (
            intake_classifier,
            intake_classifier.load_intake_classifier_config(),
            "loai_yeu_cau",
            {"loai_yeu_cau": "tra_cuu"},
        ),
        (
            narrative_fact_extractor,
            narrative_fact_extractor.load_narrative_extraction_config(),
            "narrative_extraction",
            {},
        ),
        (
            question_rewriter,
            question_rewriter.load_question_rewrite_config(),
            "question_rewrite",
            {"cau_hoi_sach": None},
        ),
        (
            sufficiency_runtime,
            sufficiency_runtime.load_phase13_config(),
            "checklist_selection",
            {"checklist_ids": [], "resolved": False},
        ),
        (
            sufficiency_runtime,
            sufficiency_runtime.load_phase13_config(),
            "checklist_fact_extraction",
            {"facts": []},
        ),
        (
            sufficiency_runtime,
            sufficiency_runtime.load_phase13_config(),
            "answer_mapping",
            {"matched_value": None},
        ),
        (
            specialist_lao_dong,
            specialist_lao_dong.load_specialist_config(),
            "relevance",
            {},
        ),
        (
            specialist_lao_dong,
            specialist_lao_dong.load_specialist_config(),
            "fact_mapping",
            {},
        ),
        (
            specialist_lao_dong,
            specialist_lao_dong.load_specialist_config(),
            "conclude",
            {},
        ),
        (
            specialist_lao_dong,
            specialist_lao_dong.load_specialist_config(),
            "conclude_branch",
            {},
        ),
    ],
)
def test_active_planner_uses_deepseek_primary(
    monkeypatch: pytest.MonkeyPatch,
    module: Any,
    config: Any,
    cache_kind: str,
    decision: dict[str, Any],
) -> None:
    monkeypatch.setenv("LLM_BACKEND", "deepseek")

    calls: list[str] = []

    def _deepseek(**kwargs: Any) -> dict[str, Any]:
        calls.append(kwargs["cache_kind"])
        return decision

    monkeypatch.setattr(module, "deepseek_cached_chat", _deepseek)
    client = _ScriptedClient(decision)
    result = module._cached_chat(
        client,
        config=config,
        system="test system",
        user="test user",
        schema={"type": "object"},
        cache_kind=cache_kind,
        cache_mode="bypass",
    )

    assert result == decision
    assert client.calls == 0
    assert calls == [cache_kind]
    assert cache_kind in module._DEEPSEEK_ELIGIBLE_CACHE_KINDS


def test_active_planner_falls_back_to_qwen_when_deepseek_is_unavailable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("LLM_BACKEND", raising=False)
    monkeypatch.setattr(
        intake_classifier,
        "deepseek_cached_chat",
        lambda **_kwargs: None,
    )
    decision = {"loai_yeu_cau": "tra_cuu"}
    client = _ScriptedClient(decision)

    result = intake_classifier._cached_chat(
        client,
        config=intake_classifier.load_intake_classifier_config(),
        system="test system",
        user="test user",
        schema={"type": "object"},
        cache_kind="loai_yeu_cau",
        cache_mode="bypass",
    )

    assert result == decision
    assert client.calls == 1
