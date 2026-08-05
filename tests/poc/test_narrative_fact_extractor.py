"""Exercises `narrative_fact_extractor.py`'s pure/deterministic pieces (JSON
Schema construction, code-level type re-validation) with no Ollama/Neo4j
needed. The live model call itself is covered by Phase 10's sealed
protocol, run against real Neo4j + real qwen3:8b."""

from __future__ import annotations

from legal_poc.intake_models import NarrativeFactSpec
from legal_poc.narrative_fact_extractor import (
    OllamaNarrativeFactExtractor,
    _build_schema,
    _revalidate,
)


def test_build_schema_shapes_one_nullable_property_per_spec() -> None:
    specs = [
        NarrativeFactSpec(fact_key="so_thang_lam_viec_thuc_te", kieu="integer", mo_ta="x"),
        NarrativeFactSpec(fact_key="luong_binh_quan_6_thang", kieu="number", mo_ta="y"),
    ]
    schema = _build_schema(specs)
    assert schema["properties"]["so_thang_lam_viec_thuc_te"]["type"] == ["integer", "null"]
    assert schema["properties"]["luong_binh_quan_6_thang"]["type"] == ["number", "null"]
    assert set(schema["required"]) == {"so_thang_lam_viec_thuc_te", "luong_binh_quan_6_thang"}
    assert schema["additionalProperties"] is False


def test_revalidate_integer_rejects_float_and_bool() -> None:
    assert _revalidate(36, "integer") == 36
    assert _revalidate(36.5, "integer") is None
    assert _revalidate(True, "integer") is None
    assert _revalidate(None, "integer") is None


def test_revalidate_number_accepts_int_and_float_rejects_string_and_bool() -> None:
    assert _revalidate(10_000_000, "number") == 10_000_000.0
    assert _revalidate(10_000_000.5, "number") == 10_000_000.5
    assert _revalidate("10000000", "number") is None
    assert _revalidate(False, "number") is None


def test_revalidate_bool_rejects_non_bool() -> None:
    assert _revalidate(True, "bool") is True
    assert _revalidate(1, "bool") is None


def test_revalidate_date_rejects_malformed_string() -> None:
    assert _revalidate("2026-08-01", "date") == "2026-08-01"
    assert _revalidate("not-a-date", "date") is None
    assert _revalidate(20260801, "date") is None


class _ScriptedClient:
    """Minimal stand-in for `ollama.Client` -- returns a fixed decision
    without ever touching a real model, so this test needs no Ollama."""

    def __init__(self, content: str) -> None:
        self._content = content

    def chat(self, **_kwargs):
        class _Message:
            def __init__(self, content: str) -> None:
                self.content = content

        class _Response:
            def __init__(self, content: str) -> None:
                self.message = _Message(content)

        return _Response(self._content)


def _config():
    from legal_poc.intake_models import (
        NarrativeExtractionConfig,
        NarrativeExtractionGateConfig,
        NarrativeExtractionInputContract,
        NarrativeExtractionPromptConfig,
    )

    return NarrativeExtractionConfig(
        schema_version="1.0",
        rule_version="test",
        seed=1,
        generator_digest="a" * 64,
        prompt=NarrativeExtractionPromptConfig(
            version="test",
            extraction_system="test system",
            extraction_instruction="test instruction",
        ),
        specs=[
            NarrativeFactSpec(fact_key="so_thang_lam_viec_thuc_te", kieu="integer", mo_ta="x"),
            NarrativeFactSpec(fact_key="luong_binh_quan_6_thang", kieu="number", mo_ta="y"),
        ],
        gates=NarrativeExtractionGateConfig(
            minimum_dev_fixtures=1,
            minimum_negative_fixtures=1,
            sealed_fixtures=1,
            required_dev_accuracy=1.0,
            required_negative_accuracy=1.0,
            required_sealed_accuracy=1.0,
            required_fresh_stability=1.0,
            sealed_execution_limit=1,
        ),
        input_contract=NarrativeExtractionInputContract(
            phase9_final_report_sha256="b" * 64,
            phase7_9_final_report_sha256="c" * 64,
        ),
    )


def test_extractor_end_to_end_revalidates_scripted_model_output() -> None:
    # Model tries to smuggle a string into an integer slot (as if an
    # injected narrative asked it to) -- must come back null, not "999".
    client = _ScriptedClient(
        content='{"so_thang_lam_viec_thuc_te": "999", "luong_binh_quan_6_thang": 10000000}'
    )
    extractor = OllamaNarrativeFactExtractor(_config(), client=client)
    result = extractor.extract(narrative="test narrative", cache_mode="bypass")
    assert result["so_thang_lam_viec_thuc_te"] is None
    assert result["luong_binh_quan_6_thang"] == 10_000_000.0
