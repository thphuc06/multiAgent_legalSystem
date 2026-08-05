# DeepSeek v4-flash Backend — Experimental Wiring Note

Date: `2026-07-31`

Status: this is **not a graded phase** — no gold, no sealed protocol, no
`eval-benchmark-plan.md`/`agent-orchestration-spec.md` status-block changes.
It is infrastructure for the user's own separate DeepSeek experimentation
track (noted earlier as intentionally kept out of phase work unless
explicitly requested — it was, for this specific wiring).

## 1. Purpose

Wire `deepseek-v4-flash` in as an opt-in, config-gated alternative backend
for classifier-style planner calls, with automatic silent fallback to the
existing sealed `qwen3:8b` path on any failure. Default (opted-out) behavior
must be provably unchanged — no existing sealed phase's claim, hash, or gold
is touched or needs re-running.

## 2. Findings that shaped the design (live-verified, not assumed)

- **Thinking mode is ON by default** (official DeepSeek docs) and empirically
  wastes both completion tokens (`reasoning_content`) and prompt tokens
  (~90 vs ~11 for a trivial call) unless a top-level
  `"thinking": {"type": "disabled"}` field is set in the raw request body —
  confirmed live.
- **`response_format: {"type": "json_object"}`** reliably returns valid JSON
  (confirmed live) but does not grammar-constrain to an enum, unlike Ollama's
  `format=schema`. The beta strict tool-calling endpoint can give enum-level
  constraint (confirmed live, worked once for a trivial schema) but costs
  ~4x the prompt tokens and has a documented upstream bug report for more
  complex schemas. Since every planner already re-validates the closed set
  in code regardless of model output (same defense-in-depth principle as the
  Phase 7.8 citation-pattern fix and the Phase 8.5/Phase 9 injection fixes),
  plain `json_object` mode is used — the code-level check is the real safety
  net.
- **Determinism at temperature=0 is not guaranteed** by DeepSeek (official
  docs decline to promise it). A bounded enum-style classification prompt
  returned byte-identical output across 3 live calls — low-entropy/
  constrained tasks are naturally lower-risk than open-ended generation.
  This is the basis for excluding `apply_conclude` (free-text legal
  reasoning generation) from this wiring entirely.
- Cost is negligible (`$0.14`/`$0.28` per 1M input/output token for
  v4-flash) — not a design constraint.

## 3. Scope

**In:** `OllamaRelevancePlanner`, `OllamaFactMappingPlanner` (both in
`specialist_lao_dong.py`), `OllamaLoaiYeuCauPlanner` (`intake_classifier.py`).

**Out, permanently, regardless of any environment toggle:**
`OllamaConcludePlanner`/`apply_conclude` — the free-text legal
application/conclusion generator, excluded by a `cache_kind` allowlist
(`{"relevance", "fact_mapping"}`) in `specialist_lao_dong.py`'s `_cached_chat`,
not by anything DeepSeek-side. `deepseek-v4-pro` is never called — the model
name is a locked constant, not configurable via environment.

## 4. Design

New module `poc/src/legal_poc/llm_backend.py`: `backend_from_environment()`
(reads `LLM_BACKEND`, anything but exactly `"deepseek"` → `"ollama"`) and
`deepseek_cached_chat(...)` (own cache dir `build/poc/llm_experiments/deepseek/cache/`,
own hash contract tagged `"provider": "deepseek"` — no `generator_digest`/
`seed`, so it can never collide with or be read by any sealed phase's
Ollama-keyed cache). Returns `None` on any failure (missing key, network/
auth/balance error, malformed JSON) after 2 attempts — never raises for
ordinary failure modes.

`specialist_lao_dong.py`'s and `intake_classifier.py`'s existing
`_cached_chat` functions each gain a small branch at the top: if the
call's `cache_kind` is DeepSeek-eligible and the backend is opted in, try
DeepSeek first; on `None`, fall through to the pre-existing, byte-unchanged
Ollama logic below. Environment variables (`LLM_BACKEND`, `DEEPSEEK_API_KEY`)
are documented in `.env.example`; the key is never logged, cached, or placed
in any YAML config.

## 5. Verification

- Default-path regression (`LLM_BACKEND` unset): Phase 7.7 compatibility
  regression and Phase 9 negative/dev splits re-run, confirming zero change
  from the already-recorded results.
- Live opt-in smoke test: real `DEEPSEEK_API_KEY`, direct call to
  `OllamaLoaiYeuCauPlanner.classify`, confirms a cache file appears under
  the DeepSeek cache dir and the classification is correct.
- Fallback smoke test: deliberately invalid key, confirms the call still
  succeeds via silent fallback to qwen3:8b and no DeepSeek cache file is
  written.
- Exclusion check: confirms `apply_conclude`'s `cache_kind` values never
  match the DeepSeek-eligible allowlist.

## 6. Verification results (all run 2026-07-31, after implementation)

- **Default-path regression** (`LLM_BACKEND` unset): Phase 7.7 compatibility
  regression `PASS` (42/42, unchanged); Phase 9 `negative`/`dev`/fresh-stability
  all `PASS`/`1.0`, identical to the already-recorded sealed results. Full
  `tests/poc` suite green under `.venv-phase7-5`, ruff clean.
- **Live opt-in smoke test:** direct call to `llm_backend.deepseek_cached_chat`
  with a real `DEEPSEEK_API_KEY` and `cache_mode="read_write"` returned
  `{"loai_yeu_cau": "tra_cuu"}` (correct) and wrote exactly one cache file
  under `build/poc/llm_experiments/deepseek/cache/` tagged
  `"served_by": "deepseek"`. A second call with the same
  `(system, user, schema, cache_kind)` but a deliberately invalid key still
  returned the correct cached decision — confirms cache-read precedes any
  live network call, as designed.
- **Fallback smoke test:** `IntakeClassifierRuntime.classify_loai_yeu_cau`
  with `LLM_BACKEND=deepseek` and a deliberately invalid key, on an uncached
  question, `cache_mode="bypass"` (so cache could not mask the result):
  still returned the correct classification — proving the fallback to
  qwen3:8b is real, not just structurally present. Isolated calls directly
  against `deepseek_cached_chat` confirmed the precise failure contract: an
  invalid key returns `None` after live network attempts; a missing key
  returns `None` immediately with no network call at all.
- **Exclusion check:** `apply_conclude`'s only two `cache_kind` values in
  `specialist_lao_dong.py` are `"conclude"`/`"conclude_branch"` (grep-
  confirmed), disjoint from `_DEEPSEEK_ELIGIBLE_CACHE_KINDS =
  frozenset({"relevance", "fact_mapping"})` — structurally incapable of
  reaching DeepSeek regardless of environment.

All checks passed on the first implementation; no fixes were required.
