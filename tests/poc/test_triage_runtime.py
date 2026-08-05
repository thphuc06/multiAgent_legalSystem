"""Pure unit tests for Phase 14 runtime and emergency detector (WP2)."""

from __future__ import annotations

import json
from typing import Any

from legal_poc.triage_runtime import (
    OllamaTriageRouter,
    detect_emergency,
    load_emergency_catalog,
    load_phase14_config,
)


class _ScriptedClient:
    def __init__(self, decision: dict[str, Any] | str) -> None:
        self._content = decision if isinstance(decision, str) else json.dumps(decision)
        self.calls = 0

    def chat(self, **kwargs: Any):
        self.calls += 1

        class _Message:
            def __init__(self, content: str) -> None:
                self.content = content

        class _Response:
            def __init__(self, content: str) -> None:
                self.message = _Message(content)

        return _Response(self._content)


def test_detect_emergency_domestic_violence() -> None:
    catalog = load_emergency_catalog()
    text = "Tôi đang bị chồng bạo hành gia đình dã dượi tại nhà."
    match = detect_emergency(text, catalog)
    assert match is not None
    assert match.category_id == "domestic_violence"
    assert match.emergency_level == "HIGH"
    assert any(h.number == "111" for h in match.hotlines)


def test_detect_emergency_self_harm() -> None:
    catalog = load_emergency_catalog()
    text = "Tôi cảm thấy mệt mỏi và muốn tự sát ngay."
    match = detect_emergency(text, catalog)
    assert match is not None
    assert match.category_id == "self_harm_crisis"
    assert match.emergency_level == "CRITICAL"
    assert any(h.number == "096 306 1414" for h in match.hotlines)


def test_detect_emergency_illegal_detention() -> None:
    catalog = load_emergency_catalog()
    text = "Tôi đang bị nhốt trái phép trong phòng không cho đi đâu."
    match = detect_emergency(text, catalog)
    assert match is not None
    assert match.category_id == "illegal_detention"
    assert match.emergency_level == "CRITICAL"


def test_detect_emergency_normal_text_returns_none() -> None:
    catalog = load_emergency_catalog()
    text = "Tôi muốn hỏi về thời hạn báo trước khi nghỉ việc."
    match = detect_emergency(text, catalog)
    assert match is None


def test_router_maps_known_domains() -> None:
    config = load_phase14_config()
    client = _ScriptedClient(
        {
            "routing": [
                {
                    "domain": "lao_dong",
                    "muc_lien_quan": "cao",
                    "khia_canh": "Trợ cấp thôi việc",
                }
            ]
        }
    )
    router = OllamaTriageRouter(config, client=client)
    entries, resolved = router.route(
        question_of_user="q", narrative_raw="n", cache_mode="bypass"
    )
    assert resolved is True
    assert len(entries) == 1
    assert entries[0].domain == "lao_dong"
    assert entries[0].muc_lien_quan == "cao"


def test_router_maps_unknown_domain_to_generalist() -> None:
    config = load_phase14_config()
    client = _ScriptedClient(
        {
            "routing": [
                {
                    "domain": "hinh_su",
                    "muc_lien_quan": "cao",
                    "khia_canh": "Trộm cắp tài sản",
                }
            ]
        }
    )
    router = OllamaTriageRouter(config, client=client)
    entries, resolved = router.route(
        question_of_user="q", narrative_raw="n", cache_mode="bypass"
    )
    assert resolved is True
    assert len(entries) == 1
    assert entries[0].domain == "generalist"
    assert entries[0].khia_canh == "[hinh_su] Trộm cắp tài sản"
