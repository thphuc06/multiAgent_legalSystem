"""Experimental, config-gated LLM backend for classifier-style planner calls
(relevance grading, fact mapping, `loai_yeu_cau` classification). Opt-in via
`LLM_BACKEND=deepseek`; when unset (default) or set to anything else, no code
here ever executes and the existing qwen3:8b-only path is unaffected.

Never used by `apply_conclude` (the free-text legal application/conclusion
generator) -- that call is excluded by its callers' own `cache_kind`
allowlist, not by anything in this module. This module does not touch any
sealed phase's config, gold, generator_digest, or cache directory: DeepSeek
gets its own cache directory and hash contract (no generator_digest/seed --
DeepSeek does not guarantee determinism the way the pinned local Ollama
checkpoint does).

See `document/llm-backend-deepseek-experiment-plan.md` for the full design
rationale (thinking-mode/json-mode findings, why fallback instead of
promotion, why this scope).
"""

from __future__ import annotations

import hashlib
import json
import os
from typing import Any, Literal

import httpx

from legal_poc.errors import RetrievalAgentError
from legal_poc.io_utils import canonical_json_hash, write_json
from legal_poc.paths import BUILD_POC_DIR

DEEPSEEK_MODEL = "deepseek-v4-flash"  # locked -- no env var can select pro
DEEPSEEK_API_URL = "https://api.deepseek.com/v1/chat/completions"
DEEPSEEK_TIMEOUT_SECONDS = 30.0
DEEPSEEK_MAX_ATTEMPTS = 2  # mirrors the existing Ollama retry count
DEEPSEEK_CACHE_DIR = BUILD_POC_DIR / "llm_experiments" / "deepseek" / "cache"


def backend_from_environment() -> Literal["ollama", "deepseek"]:
    """Anything other than exactly "deepseek" resolves to "ollama" -- the
    safe, unset-by-default fallback, matching the same fail-toward-safe
    principle already established in Phase 9 (unresolved classification
    defaults to the more cautious branch, never the fast path)."""

    return "deepseek" if os.environ.get("LLM_BACKEND") == "deepseek" else "ollama"


def deepseek_cached_chat(
    *,
    system: str,
    user: str,
    schema: dict[str, Any],
    cache_kind: str,
    cache_mode: str = "read_write",
) -> dict[str, Any] | None:
    """Returns the parsed decision dict, or `None` if DeepSeek is
    unconfigured (no `DEEPSEEK_API_KEY`), unreachable, returns a non-200
    status, or returns unparseable JSON after `DEEPSEEK_MAX_ATTEMPTS`.
    Callers MUST treat `None` as "fall back to the existing qwen3:8b path",
    never as a final answer -- this function never raises for ordinary
    failure modes (it only raises on an internal cache-integrity error or
    a `cache_mode="replay"` miss, mirroring the existing `_cached_chat`
    contract precisely).

    Always requests thinking disabled and `response_format=json_object`
    (confirmed live before writing this: valid JSON reliably, no wasted
    reasoning tokens/prompt overhead for these short, bounded classifier
    calls). Does not attempt schema-level enum grammar constraint (the beta
    strict tool-calling endpoint can provide that but costs ~4x the prompt
    tokens for a trivial schema and has a documented upstream malformed-JSON
    bug for more complex ones) -- every caller of this function already
    re-validates the closed set in code regardless of what the model
    returns, so the code-level check is the real safety net here, not the
    schema grammar.
    """

    api_key = os.environ.get("DEEPSEEK_API_KEY", "")
    if not api_key:
        return None

    contract = {
        "provider": "deepseek",
        "model": DEEPSEEK_MODEL,
        "thinking": "disabled",
        "cache_kind": cache_kind,
        "system": system,
        "user": user,
        "schema": schema,
        "temperature": 0,
    }
    request_hash = canonical_json_hash(contract)
    cache_path = DEEPSEEK_CACHE_DIR / f"{request_hash}.json"
    if cache_mode != "bypass" and cache_path.is_file():
        cached = json.loads(cache_path.read_text(encoding="utf-8"))
        if cached.get("request_sha256") != request_hash:
            raise RetrievalAgentError("DeepSeek planner cache hash mismatch")
        return cached["decision"]
    if cache_mode == "replay":
        raise RetrievalAgentError(f"DeepSeek planner replay cache miss: {request_hash}")

    decision: dict[str, Any] | None = None
    content = ""
    for _attempt in range(DEEPSEEK_MAX_ATTEMPTS):
        try:
            response = httpx.post(
                DEEPSEEK_API_URL,
                timeout=DEEPSEEK_TIMEOUT_SECONDS,
                headers={
                    "Authorization": f"Bearer {api_key}",
                    "Content-Type": "application/json",
                },
                json={
                    "model": DEEPSEEK_MODEL,
                    "messages": [
                        {"role": "system", "content": system},
                        {"role": "user", "content": user},
                    ],
                    "response_format": {"type": "json_object"},
                    "thinking": {"type": "disabled"},
                    "temperature": 0,
                },
            )
            if response.status_code != 200:
                decision = None
                continue
            content = response.json()["choices"][0]["message"]["content"] or ""
            decision = json.loads(content)
            break
        except (httpx.HTTPError, KeyError, ValueError, json.JSONDecodeError):
            decision = None
            continue
    if decision is None:
        return None
    if cache_mode == "read_write":
        write_json(
            cache_path,
            {
                "schema_version": "1.0",
                "request_sha256": request_hash,
                "decision": decision,
                "served_by": "deepseek",
                "response_content_sha256": hashlib.sha256(
                    content.encode("utf-8")
                ).hexdigest(),
            },
        )
    return decision
