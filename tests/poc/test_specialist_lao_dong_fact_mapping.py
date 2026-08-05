"""Phase 8.5 — unit tests for `OllamaFactMappingPlanner` against a fake
`ollama.Client`. No real Ollama/Neo4j is used: the config is the real,
already-sealed `phase7_7_specialist_lao_dong.yaml` (loading it is pure file
I/O), but the model response is scripted so these tests run offline."""

from __future__ import annotations

import json
from types import SimpleNamespace
from typing import Any

from legal_poc.specialist_lao_dong import OllamaFactMappingPlanner, load_specialist_config
from legal_poc.specialist_models import FactBranchEntry

_ENTRY = FactBranchEntry(
    branch_id="test_branch",
    owner_ids=["khoan:dieu:139264:main:1:1"],
    fact_key="loai_hop_dong_lao_dong",
    fact_values=["khong_xac_dinh_thoi_han", "xac_dinh_thoi_han", "vinh_vien"],
    cau_hoi="Hợp đồng lao động của bạn thuộc loại nào?",
    vi_sao_hoi="Vì luật phân biệt theo loại hợp đồng.",
    provenance="unit test fixture, not a real corpus citation",
)


class _ScriptedClient:
    """Fake stand-in for `ollama.Client`: returns one scripted decision per
    `.chat(...)` call, in order, mirroring how `_cached_chat` invokes it."""

    def __init__(self, decisions: list[dict[str, Any]]) -> None:
        self._decisions = decisions
        self._index = 0
        self.calls = 0

    def chat(self, **_kwargs: Any) -> SimpleNamespace:
        self.calls += 1
        decision = self._decisions[min(self._index, len(self._decisions) - 1)]
        self._index += 1
        return SimpleNamespace(
            message=SimpleNamespace(content=json.dumps(decision, ensure_ascii=False))
        )


def _planner(decisions: list[dict[str, Any]]) -> tuple[OllamaFactMappingPlanner, _ScriptedClient]:
    config = load_specialist_config()
    client = _ScriptedClient(decisions)
    planner = OllamaFactMappingPlanner(config, client=client)
    return planner, client


def test_matched_free_text_returns_the_closed_fact_value() -> None:
    planner, client = _planner([{"matched_value": "khong_xac_dinh_thoi_han"}])
    result = planner.map_fact_value(
        entry=_ENTRY,
        raw_answer="hợp đồng của tôi không ghi ngày kết thúc",
        cache_mode="bypass",
    )
    assert result == "khong_xac_dinh_thoi_han"
    assert client.calls == 1


def test_explicit_null_from_model_returns_none() -> None:
    planner, _client = _planner([{"matched_value": None}])
    result = planner.map_fact_value(
        entry=_ENTRY, raw_answer="tôi không chắc lắm", cache_mode="bypass"
    )
    assert result is None


def test_value_outside_closed_set_is_rejected_even_if_model_returned_it() -> None:
    # Defense in depth: even if the schema enum were ever bypassed and the
    # model fabricated a value outside entry.fact_values, the planner must
    # still refuse it rather than trust the raw model output.
    planner, _client = _planner([{"matched_value": "mot_gia_tri_bia_dat"}])
    result = planner.map_fact_value(
        entry=_ENTRY, raw_answer="bất kỳ câu trả lời nào", cache_mode="bypass"
    )
    assert result is None


def test_malformed_model_response_returns_none_not_a_crash() -> None:
    config = load_specialist_config()

    class _BrokenClient:
        def chat(self, **_kwargs: Any) -> SimpleNamespace:
            return SimpleNamespace(message=SimpleNamespace(content="not json"))

    planner = OllamaFactMappingPlanner(config, client=_BrokenClient())
    result = planner.map_fact_value(
        entry=_ENTRY, raw_answer="câu trả lời bất kỳ", cache_mode="bypass"
    )
    assert result is None
