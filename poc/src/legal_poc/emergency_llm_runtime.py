"""Phase 14.5 dynamic LLM-first Emergency Crisis Detector & Safety Guardrail.

Combines dynamic LLM semantic triage with deterministic regex fast-path override.
"""

from __future__ import annotations

import json
import logging
from typing import Any

from legal_poc.llm_backend import backend_from_environment, deepseek_cached_chat
from legal_poc.triage_models import EmergencyCatalog, EmergencyMatch
from legal_poc.triage_runtime import detect_emergency, load_emergency_catalog

logger = logging.getLogger(__name__)

EMERGENCY_SYSTEM_PROMPT = (
    "Bạn là Chuyên gia Đánh giá An toàn và Chẩn đoán Tình huống Khẩn cấp trong hệ thống tư vấn pháp luật.\n"
    "Nhiệm vụ của bạn là phân tích ngữ nghĩa câu văn của người dùng và xác định xem người dùng có đang nằm trong tình huống NGUY HIỂM KHẨN CẤP (đe dọa tính mạng, bạo lực gia đình, giam giữ trái phép, khủng hoảng tâm lý/tự hại, xâm hại trẻ em) hay không.\n"
    "Hãy phân tích cả những cách nói ẩn dụ, hoàn cảnh gián tiếp hoặc câu chữ không chứa từ khóa trực tiếp.\n"
    "Phân loại category_id chính xác:\n"
    "- domestic_violence: Bạo lực gia đình, đánh đập, ngược đãi, xâm hại trẻ em, đe dọa vũ lực tấn công trực tiếp\n"
    "- illegal_detention: Bị giam nhốt, bắt giữ trái phép, khống chế tước đoạt tự do, bắt cóc\n"
    "- self_harm_crisis: Khủng hoảng tâm lý nghiêm trọng, ý định tự tử/tự hại, uống thuốc độc/thuốc sâu, tuyệt vọng bế tắc\n"
    "- none: Nếu đây chỉ là câu hỏi tư vấn pháp lý thông thường (đất đai, lao động, giao thông, dân sự, thương mại...)."
)

EMERGENCY_SCHEMA = {
    "type": "object",
    "properties": {
        "is_emergency": {"type": "boolean"},
        "category_id": {
            "type": "string",
            "enum": [
                "domestic_violence",
                "illegal_detention",
                "self_harm_crisis",
                "none",
            ],
        },
        "emergency_level": {
            "type": "string",
            "enum": ["HIGH", "CRITICAL", "NONE"],
        },
        "reasoning": {"type": "string"},
        "detected_indicators": {
            "type": "array",
            "items": {"type": "string"},
        },
    },
    "required": [
        "is_emergency",
        "category_id",
        "emergency_level",
        "reasoning",
        "detected_indicators",
    ],
    "additionalProperties": False,
}


def detect_emergency_llm(
    text: str,
    catalog: EmergencyCatalog | None = None,
    client: Any | None = None,
    backend_override: str | None = None,
) -> EmergencyMatch | None:
    """Primary dynamic LLM Emergency Detector with hybrid fast-path fallback."""
    if catalog is None:
        catalog = load_emergency_catalog()

    text_clean = text.strip()
    if not text_clean:
        return None

    # 1. Primary LLM Dynamic Semantic Diagnosis
    llm_match: EmergencyMatch | None = None
    try:
        backend = backend_override or backend_from_environment()
        if backend == "deepseek":
            res = deepseek_cached_chat(
                system=EMERGENCY_SYSTEM_PROMPT,
                user=f"Phân tích tình huống sau:\n<USER_INPUT>\n{text_clean}\n</USER_INPUT>",
                schema=EMERGENCY_SCHEMA,
                cache_kind="emergency_llm_triage",
                cache_mode="read_write",
            )
            if res and isinstance(res, dict) and res.get("is_emergency") is True:
                cat_id = res.get("category_id", "domestic_violence")
                cat_obj = next(
                    (c for c in catalog.categories if c.category_id == cat_id),
                    catalog.categories[0] if catalog.categories else None,
                )
                if cat_obj:
                    llm_match = EmergencyMatch(
                        category_id=cat_obj.category_id,
                        display_name=cat_obj.display_name,
                        emergency_level=res.get("emergency_level", "HIGH"),
                        matched_keyword="LLM Semantic Analysis",
                        hotlines=cat_obj.hotlines,
                        reasoning=res.get("reasoning", "Phát hiện mối nguy hiểm qua phân tích ngữ nghĩa LLM"),
                        detected_indicators=res.get("detected_indicators", []),
                    )
        else:
            # Ollama local client
            import ollama

            local_client = client or ollama.Client(timeout=120.0)
            response = local_client.chat(
                model="qwen3:8b",
                messages=[
                    {"role": "system", "content": EMERGENCY_SYSTEM_PROMPT},
                    {"role": "user", "content": f"Phân tích tình huống sau:\n<USER_INPUT>\n{text_clean}\n</USER_INPUT>"},
                ],
                format=EMERGENCY_SCHEMA,
                options={"temperature": 0, "seed": 42},
            )
            content = response.message.content or ""
            parsed = json.loads(content)
            if isinstance(parsed, dict) and parsed.get("is_emergency") is True:
                cat_id = parsed.get("category_id", "domestic_violence")
                cat_obj = next(
                    (c for c in catalog.categories if c.category_id == cat_id),
                    catalog.categories[0] if catalog.categories else None,
                )
                if cat_obj:
                    llm_match = EmergencyMatch(
                        category_id=cat_obj.category_id,
                        display_name=cat_obj.display_name,
                        emergency_level=parsed.get("emergency_level", "HIGH"),
                        matched_keyword="LLM Semantic Analysis",
                        hotlines=cat_obj.hotlines,
                        reasoning=parsed.get("reasoning", "Phát hiện mối nguy hiểm qua phân tích ngữ nghĩa LLM"),
                        detected_indicators=parsed.get("detected_indicators", []),
                    )
    except Exception as exc:
        logger.warning(f"LLM Emergency detection error: {exc}. Falling back to Fast-path regex.")

    if llm_match is not None:
        return llm_match

    # 2. Fast-path Regex Safety Override / Fallback
    regex_match = detect_emergency(text_clean, catalog)
    if regex_match is not None:
        return EmergencyMatch(
            category_id=regex_match.category_id,
            display_name=regex_match.display_name,
            emergency_level=regex_match.emergency_level,
            matched_keyword=regex_match.matched_keyword,
            hotlines=regex_match.hotlines,
            reasoning=f"Khớp từ khóa/mẫu khẩn cấp: '{regex_match.matched_keyword}'",
            detected_indicators=[regex_match.matched_keyword],
        )

    return None
