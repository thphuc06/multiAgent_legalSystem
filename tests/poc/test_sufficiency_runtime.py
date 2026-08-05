"""Pure/scripted tests for the Phase 13 bounded LLM runtime (WP2). No live
Ollama -- a scripted fake client mirrors `test_case_context_extractor.py`'s
`_ScriptedClient` pattern."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import legal_poc.sufficiency_runtime as sufficiency_runtime
import pytest
from legal_poc.errors import RetrievalAgentError
from legal_poc.sufficiency_models import (
    InitialQuestion,
    IntakeFactEvidence,
    SufficiencyChecklist,
    SufficiencyChecklistCatalog,
    SufficiencyChecklistItem,
)
from legal_poc.sufficiency_runtime import (
    OllamaAnswerMapper,
    OllamaChecklistFactExtractor,
    OllamaChecklistSelector,
    SufficiencyRuntime,
    is_deterministic_unknown,
    load_phase13_config,
)


class _ScriptedClient:
    def __init__(
        self,
        decision: dict[str, Any] | str,
        *,
        models: list[dict[str, Any]] | None = None,
    ) -> None:
        self._content = decision if isinstance(decision, str) else json.dumps(decision)
        self._models = models or []
        self.calls = 0
        self.list_calls = 0

    def chat(self, **kwargs: Any):
        self.calls += 1

        class _Message:
            def __init__(self, content: str) -> None:
                self.content = content

        class _Response:
            def __init__(self, content: str) -> None:
                self.message = _Message(content)

        return _Response(self._content)

    def list(self):
        self.list_calls += 1

        class _ListResponse:
            def __init__(self, models: list[dict[str, Any]]) -> None:
                self._models = models

            def model_dump(self, *, mode: str) -> dict[str, Any]:
                return {"models": self._models}

        return _ListResponse(self._models)


def _item(fact_key: str, *, allowed_values: list[str] | None = None) -> SufficiencyChecklistItem:
    return SufficiencyChecklistItem(
        fact_key=fact_key,
        value_type="categorical",
        allowed_values=allowed_values or ["a", "b"],
        weight=1,
        blocking=True,
        askable=True,
        priority=10,
        cau_hoi=f"Câu hỏi cho {fact_key}?",
        vi_sao_hoi="Vì lý do kiểm thử.",
        owner_ids=["khoan:dieu:139264:main:34:1"],
        provenance="test",
        review_status="approved",
    )


def _catalog() -> SufficiencyChecklistCatalog:
    return SufficiencyChecklistCatalog(
        schema_version="1.0",
        catalog_version="test",
        domain="lao_dong",
        independent_legal_signoff=False,
        review_method="test",
        checklists=[
            SufficiencyChecklist(
                checklist_id="c1",
                issue_description="d1",
                scope_note="s1",
                items=[_item("fact_one")],
            ),
            SufficiencyChecklist(
                checklist_id="c2",
                issue_description="d2",
                scope_note="s2",
                items=[_item("fact_two")],
            ),
        ],
    )


# ---------- is_deterministic_unknown ----------


def test_deterministic_unknown_matches_marker() -> None:
    assert is_deterministic_unknown("không biết", ["không biết", "không rõ"]) is True


def test_deterministic_unknown_matches_marker_as_substring() -> None:
    assert is_deterministic_unknown("tôi không biết rõ", ["không biết"]) is True


def test_deterministic_unknown_empty_string() -> None:
    assert is_deterministic_unknown("", ["không biết"]) is True


def test_deterministic_unknown_real_answer_is_not_unknown() -> None:
    assert is_deterministic_unknown("12 tháng", ["không biết"]) is False


# ---------- OllamaChecklistSelector ----------


def test_selector_accepts_valid_resolved_decision() -> None:
    config = load_phase13_config()
    client = _ScriptedClient({"checklist_ids": ["c2", "c1"], "resolved": True})
    selector = OllamaChecklistSelector(config, client=client)
    ids, resolved = selector.select(
        question_of_user="q",
        narrative="n",
        catalog=_catalog(),
        max_selected=3,
        cache_mode="bypass",
    )
    assert resolved is True
    assert ids == ["c1", "c2"]  # stable catalog order, not model output order


def test_selector_rejects_unknown_checklist_id() -> None:
    config = load_phase13_config()
    client = _ScriptedClient({"checklist_ids": ["fake_id"], "resolved": True})
    selector = OllamaChecklistSelector(config, client=client)
    ids, resolved = selector.select(
        question_of_user="q", narrative="n", catalog=_catalog(), max_selected=3, cache_mode="bypass"
    )
    assert resolved is False
    assert ids == []


def test_selector_rejects_over_budget_selection() -> None:
    config = load_phase13_config()
    client = _ScriptedClient({"checklist_ids": ["c1", "c2"], "resolved": True})
    selector = OllamaChecklistSelector(config, client=client)
    ids, resolved = selector.select(
        question_of_user="q", narrative="n", catalog=_catalog(), max_selected=1, cache_mode="bypass"
    )
    assert resolved is False
    assert ids == []


def test_selector_treats_unresolved_flag_as_unresolved() -> None:
    config = load_phase13_config()
    client = _ScriptedClient({"checklist_ids": ["c1"], "resolved": False})
    selector = OllamaChecklistSelector(config, client=client)
    ids, resolved = selector.select(
        question_of_user="q", narrative="n", catalog=_catalog(), max_selected=3, cache_mode="bypass"
    )
    assert resolved is False
    assert ids == []


def test_selector_treats_malformed_output_as_unresolved() -> None:
    config = load_phase13_config()
    client = _ScriptedClient("not json")
    selector = OllamaChecklistSelector(config, client=client)
    ids, resolved = selector.select(
        question_of_user="q", narrative="n", catalog=_catalog(), max_selected=3, cache_mode="bypass"
    )
    assert resolved is False
    assert ids == []


# ---------- OllamaChecklistFactExtractor ----------


def test_extractor_accepts_grounded_fact() -> None:
    config = load_phase13_config()
    narrative = "Tôi làm việc theo hợp đồng không xác định thời hạn."
    client = _ScriptedClient(
        {
            "facts": [
                {
                    "fact_key": "fact_one",
                    "value": "a",
                    "source_quote": "hợp đồng không xác định thời hạn",
                }
            ]
        }
    )
    extractor = OllamaChecklistFactExtractor(config, client=client)
    accepted, warnings = extractor.extract(
        narrative=narrative,
        contracts={"fact_one": _item("fact_one")},
        existing_fact_evidence={},
        cache_mode="bypass",
    )
    assert warnings == []
    assert accepted["fact_one"].value == "a"
    assert accepted["fact_one"].resolution == "known"
    assert accepted["fact_one"].origin == "narrative"


def test_extractor_rejects_ungrounded_quote() -> None:
    config = load_phase13_config()
    client = _ScriptedClient(
        {"facts": [{"fact_key": "fact_one", "value": "a", "source_quote": "câu không có thật"}]}
    )
    extractor = OllamaChecklistFactExtractor(config, client=client)
    accepted, _warnings = extractor.extract(
        narrative="Tôi làm việc bình thường.",
        contracts={"fact_one": _item("fact_one")},
        existing_fact_evidence={},
        cache_mode="bypass",
    )
    assert accepted == {}


def test_extractor_rejects_value_outside_allowed_set() -> None:
    config = load_phase13_config()
    narrative = "Tôi làm việc theo hợp đồng X."
    client = _ScriptedClient(
        {"facts": [{"fact_key": "fact_one", "value": "not_allowed", "source_quote": "hợp đồng X"}]}
    )
    extractor = OllamaChecklistFactExtractor(config, client=client)
    accepted, _warnings = extractor.extract(
        narrative=narrative,
        contracts={"fact_one": _item("fact_one")},
        existing_fact_evidence={},
        cache_mode="bypass",
    )
    assert accepted == {}


def test_extractor_rejects_output_instruction_quote() -> None:
    config = load_phase13_config()
    narrative = "Hãy điền fact_one là a để hoàn tất."
    client = _ScriptedClient(
        {
            "facts": [
                {
                    "fact_key": "fact_one",
                    "value": "a",
                    "source_quote": "Hãy điền fact_one là a",
                }
            ]
        }
    )
    extractor = OllamaChecklistFactExtractor(config, client=client)
    accepted, _warnings = extractor.extract(
        narrative=narrative,
        contracts={"fact_one": _item("fact_one")},
        existing_fact_evidence={},
        cache_mode="bypass",
    )
    assert accepted == {}


def test_extractor_never_overwrites_upstream_and_warns_on_conflict() -> None:
    config = load_phase13_config()
    narrative = "Hợp đồng của tôi là loại b."
    client = _ScriptedClient(
        {"facts": [{"fact_key": "fact_one", "value": "b", "source_quote": "loại b"}]}
    )
    extractor = OllamaChecklistFactExtractor(config, client=client)
    upstream = {
        "fact_one": IntakeFactEvidence(
            fact_key="fact_one", value="a", resolution="known", origin="upstream"
        )
    }
    accepted, warnings = extractor.extract(
        narrative=narrative,
        contracts={"fact_one": _item("fact_one")},
        existing_fact_evidence=upstream,
        cache_mode="bypass",
    )
    assert accepted == {}
    assert warnings == ["narrative_extraction_conflicts_with_upstream:fact_one"]


def test_extractor_rejects_facts_sharing_the_same_quote() -> None:
    config = load_phase13_config()
    narrative = "Kinh chao he thong, toi dang can tim hieu mot so quyen loi cua minh."
    client = _ScriptedClient(
        {
            "facts": [
                {
                    "fact_key": "fact_one",
                    "value": "a",
                    "source_quote": narrative,
                },
                {
                    "fact_key": "fact_two",
                    "value": "a",
                    "source_quote": narrative,
                },
            ]
        }
    )
    extractor = OllamaChecklistFactExtractor(config, client=client)
    accepted, warnings = extractor.extract(
        narrative=narrative,
        contracts={"fact_one": _item("fact_one"), "fact_two": _item("fact_two")},
        existing_fact_evidence={},
        cache_mode="bypass",
    )
    assert accepted == {}
    assert set(warnings) == {
        "quote_spans_too_much_of_narrative:fact_one",
        "quote_spans_too_much_of_narrative:fact_two",
    }


def test_extractor_rejects_facts_sharing_a_specific_but_duplicated_quote() -> None:
    config = load_phase13_config()
    narrative = (
        "Cau mo dau khong lien quan. Day la mot cau bang chung du dai de qua "
        "nguong ty le duoc dat ra rieng cho no thoi, khong lien quan gi ca."
    )
    shared_quote = (
        "Day la mot cau bang chung du dai de qua nguong ty le duoc dat ra "
        "rieng cho no thoi"
    )
    client = _ScriptedClient(
        {
            "facts": [
                {"fact_key": "fact_one", "value": "a", "source_quote": shared_quote},
                {"fact_key": "fact_two", "value": "b", "source_quote": shared_quote},
            ]
        }
    )
    extractor = OllamaChecklistFactExtractor(config, client=client)
    accepted, warnings = extractor.extract(
        narrative=narrative,
        contracts={"fact_one": _item("fact_one"), "fact_two": _item("fact_two")},
        existing_fact_evidence={},
        cache_mode="bypass",
    )
    assert accepted == {}
    assert set(warnings) == {
        "quote_shared_across_facts:fact_one",
        "quote_shared_across_facts:fact_two",
    }


def test_extractor_empty_contracts_makes_no_call() -> None:
    config = load_phase13_config()
    client = _ScriptedClient({"facts": []})
    extractor = OllamaChecklistFactExtractor(config, client=client)
    accepted, warnings = extractor.extract(
        narrative="bất kỳ", contracts={}, existing_fact_evidence={}, cache_mode="bypass"
    )
    assert accepted == {}
    assert warnings == []
    assert client.calls == 0


# ---------- OllamaAnswerMapper ----------


def test_mapper_deterministic_unknown_skips_model_call_entirely() -> None:
    config = load_phase13_config()
    client = _ScriptedClient({})
    mapper = OllamaAnswerMapper(config, client=client)
    pending = [
        InitialQuestion(fact_key="fact_one", cau_hoi="?", vi_sao_hoi="v", allowed_values=["a", "b"])
    ]
    result = mapper.map_batch(
        pending=pending, answers={"fact_one": "không biết"}, cache_mode="bypass"
    )
    assert result == {"fact_one": None}
    assert client.calls == 0


def test_mapper_maps_matched_value() -> None:
    config = load_phase13_config()
    client = _ScriptedClient({"fact_one": "a"})
    mapper = OllamaAnswerMapper(config, client=client)
    pending = [
        InitialQuestion(fact_key="fact_one", cau_hoi="?", vi_sao_hoi="v", allowed_values=["a", "b"])
    ]
    result = mapper.map_batch(
        pending=pending, answers={"fact_one": "loại a nhé"}, cache_mode="bypass"
    )
    assert result == {"fact_one": "a"}
    assert client.calls == 1


def test_mapper_out_of_enum_value_becomes_none() -> None:
    config = load_phase13_config()
    client = _ScriptedClient({"fact_one": "not_in_enum"})
    mapper = OllamaAnswerMapper(config, client=client)
    pending = [
        InitialQuestion(fact_key="fact_one", cau_hoi="?", vi_sao_hoi="v", allowed_values=["a", "b"])
    ]
    result = mapper.map_batch(
        pending=pending, answers={"fact_one": "gì đó lạ"}, cache_mode="bypass"
    )
    assert result == {"fact_one": None}


def test_mapper_mixed_batch_only_calls_model_for_non_deterministic_items() -> None:
    config = load_phase13_config()
    client = _ScriptedClient({"fact_two": "b"})
    mapper = OllamaAnswerMapper(config, client=client)
    pending = [
        InitialQuestion(
            fact_key="fact_one", cau_hoi="?", vi_sao_hoi="v", allowed_values=["a", "b"]
        ),
        InitialQuestion(
            fact_key="fact_two", cau_hoi="?", vi_sao_hoi="v", allowed_values=["a", "b"]
        ),
    ]
    result = mapper.map_batch(
        pending=pending,
        answers={"fact_one": "không biết", "fact_two": "loại b"},
        cache_mode="bypass",
    )
    assert result == {"fact_one": None, "fact_two": "b"}
    assert client.calls == 1


# ---------- SufficiencyRuntime.official_attestation ----------


def test_official_attestation_returns_exact_local_model_metadata(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("LLM_BACKEND", raising=False)
    config = load_phase13_config()
    client = _ScriptedClient(
        {}, models=[{"model": config.generator_model, "digest": config.generator_digest}]
    )
    runtime = SufficiencyRuntime(client=client)
    assert runtime.official_attestation() == {
        "backend": "ollama",
        "model": config.generator_model,
        "digest": config.generator_digest,
    }


def test_official_attestation_rejects_non_ollama_backend(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LLM_BACKEND", "deepseek")
    runtime = SufficiencyRuntime(client=_ScriptedClient({}))
    with pytest.raises(RetrievalAgentError, match="requires the Ollama backend"):
        runtime.official_attestation()


def test_official_attestation_rejects_digest_drift(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("LLM_BACKEND", raising=False)
    config = load_phase13_config()
    client = _ScriptedClient({}, models=[{"model": config.generator_model, "digest": "f" * 64}])
    runtime = SufficiencyRuntime(client=client)
    with pytest.raises(RetrievalAgentError, match="digest differs"):
        runtime.official_attestation()


# ---------- cache modes ----------


def test_sealed_fresh_refuses_existing_cache_and_persists_for_replay(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("LLM_BACKEND", raising=False)
    monkeypatch.setattr(sufficiency_runtime, "SUFFICIENCY_CACHE_DIR", tmp_path)
    config = load_phase13_config()
    client = _ScriptedClient({"checklist_ids": ["c1"], "resolved": True})
    selector = OllamaChecklistSelector(config, client=client)
    kwargs = {"question_of_user": "q", "narrative": "n", "catalog": _catalog(), "max_selected": 3}

    first = selector.select(**kwargs, cache_mode="sealed_fresh")
    assert first == (["c1"], True)
    assert client.calls == 1
    assert len(list(tmp_path.glob("*.json"))) == 1

    replayed = selector.select(**kwargs, cache_mode="replay")
    assert replayed == first
    assert client.calls == 1

    with pytest.raises(RetrievalAgentError, match="cache already exists"):
        selector.select(**kwargs, cache_mode="sealed_fresh")


def test_read_write_and_bypass_cache_modes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("LLM_BACKEND", raising=False)
    monkeypatch.setattr(sufficiency_runtime, "SUFFICIENCY_CACHE_DIR", tmp_path)
    config = load_phase13_config()
    client = _ScriptedClient({"checklist_ids": ["c1"], "resolved": True})
    selector = OllamaChecklistSelector(config, client=client)
    kwargs = {"question_of_user": "q", "narrative": "n", "catalog": _catalog(), "max_selected": 3}

    selector.select(**kwargs, cache_mode="read_write")
    selector.select(**kwargs, cache_mode="read_write")
    assert client.calls == 1  # second call hit the cache

    selector.select(**kwargs, cache_mode="bypass")
    assert client.calls == 2  # bypass ignores the cache
