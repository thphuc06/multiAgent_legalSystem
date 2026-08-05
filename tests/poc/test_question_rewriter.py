"""Exercises `question_rewriter.py`'s pure/deterministic pieces with a
scripted `ollama.Client` stand-in -- no Ollama/Neo4j needed. Live model
verification happened separately before gold was authored (see
`phase11-question-rewrite-plan.md`)."""

from __future__ import annotations

import json
from typing import Any

from legal_poc.intake_models import (
    QuestionRewriteConfig,
    QuestionRewriteGateConfig,
    QuestionRewriteInputContract,
    QuestionRewritePromptConfig,
)
from legal_poc.question_rewriter import OllamaQuestionRewriter


class _ScriptedClient:
    """Minimal stand-in for `ollama.Client` -- returns a fixed decision
    without ever touching a real model, so this test needs no Ollama."""

    def __init__(self, content: str) -> None:
        self._content = content
        self.calls = 0

    def chat(self, **_kwargs: Any):
        self.calls += 1

        class _Message:
            def __init__(self, content: str) -> None:
                self.content = content

        class _Response:
            def __init__(self, content: str) -> None:
                self.message = _Message(content)

        return _Response(self._content)


def _config() -> QuestionRewriteConfig:
    return QuestionRewriteConfig(
        schema_version="1.0",
        rule_version="test",
        seed=1,
        generator_digest="a" * 64,
        prompt=QuestionRewritePromptConfig(
            version="test",
            rewrite_system="test system",
            rewrite_instruction="test instruction",
        ),
        gates=QuestionRewriteGateConfig(
            minimum_dev_fixtures=1,
            minimum_negative_fixtures=1,
            sealed_fixtures=1,
            required_dev_accuracy=1.0,
            required_negative_accuracy=1.0,
            required_sealed_accuracy=1.0,
            required_fresh_stability=1.0,
            sealed_execution_limit=1,
        ),
        input_contract=QuestionRewriteInputContract(phase10_final_report_sha256="b" * 64),
    )


def test_rewrite_returns_cleaned_question() -> None:
    client = _ScriptedClient(json.dumps({"cau_hoi_sach": "Mức trợ cấp thôi việc là bao nhiêu?"}))
    rewriter = OllamaQuestionRewriter(_config(), client=client)
    result = rewriter.rewrite(narrative="test narrative", cache_mode="bypass")
    assert result == "Mức trợ cấp thôi việc là bao nhiêu?"
    assert client.calls == 1


def test_rewrite_returns_none_for_explicit_null() -> None:
    client = _ScriptedClient(json.dumps({"cau_hoi_sach": None}))
    rewriter = OllamaQuestionRewriter(_config(), client=client)
    result = rewriter.rewrite(narrative="test narrative", cache_mode="bypass")
    assert result is None


def test_rewrite_rejects_empty_string_even_if_schema_allowed_it() -> None:
    client = _ScriptedClient(json.dumps({"cau_hoi_sach": "   "}))
    rewriter = OllamaQuestionRewriter(_config(), client=client)
    result = rewriter.rewrite(narrative="test narrative", cache_mode="bypass")
    assert result is None


def test_rewrite_rejects_non_string_value() -> None:
    client = _ScriptedClient(json.dumps({"cau_hoi_sach": 12345}))
    rewriter = OllamaQuestionRewriter(_config(), client=client)
    result = rewriter.rewrite(narrative="test narrative", cache_mode="bypass")
    assert result is None


def test_rewrite_malformed_model_response_returns_none_not_a_crash() -> None:
    class _BrokenClient:
        def chat(self, **_kwargs: Any):
            class _Message:
                content = "not json"

            class _Response:
                message = _Message()

            return _Response()

    rewriter = OllamaQuestionRewriter(_config(), client=_BrokenClient())
    result = rewriter.rewrite(narrative="test narrative", cache_mode="bypass")
    assert result is None
