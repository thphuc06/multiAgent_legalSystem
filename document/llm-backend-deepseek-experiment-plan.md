# DeepSeek v4-flash Backend — Experimental Wiring Note

Date: `2026-07-31`

Status: this is **not a graded phase** — no gold, no sealed protocol, no
`eval-benchmark-plan.md`/`agent-orchestration-spec.md` status-block changes.
It is infrastructure for the user's own separate DeepSeek experimentation
track (noted earlier as intentionally kept out of phase work unless
explicitly requested — it was, for this specific wiring).

> Superseded for the active Phase 9–15 runtime on `2026-08-09`: the repository
> owner explicitly promoted DeepSeek to the primary non-sealed demo backend.
> Historical observations in this document remain evidence; current policy,
> scope and migration gates are defined in
> `document/phase15-4-deepseek-primary-migration-plan.md` and
> `poc/config/llm_backend_primary.yaml`.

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

## 7. 2026-08-08 update: `apply_conclude` opt-in for interactive comparison

At the user's explicit request, `apply_conclude`'s `"conclude"`/
`"conclude_branch"` cache kinds were added to
`_DEEPSEEK_ELIGIBLE_CACHE_KINDS` in `specialist_lao_dong.py`, and the debug UI
(`poc/scripts/debug_ui.py`) sidebar's LLM-backend radio (previously locked to
qwen3:8b-only during Phase 15 compatibility work) was restored so a live human
operator can opt into DeepSeek for this step too, to compare open-ended legal
reasoning quality against the pinned qwen3:8b path -- §2's exclusion rationale
(no guaranteed determinism at temperature=0 for open-ended generation) still
applies and is now a documented risk the operator accepts per-session, not a
structural block.

This choice is for a live human operator only. Automated agent/dev tooling
(Claude Code, Codex, CI, test suites, sealed/CLI eval scripts) must never set
`LLM_BACKEND=deepseek`; nothing that can reach this path runs a sealed action,
so it still cannot produce or replace a sealed/frozen report. §3's "Out,
permanently" line for `apply_conclude` is superseded by this update; the
`OllamaLoaiYeuCauPlanner`/`OllamaRelevancePlanner`/`OllamaFactMappingPlanner`
scope from §3 is unaffected.

## 8. 2026-08-09 update: narrow untuned Phase 9-13 planner scope

Status: `NON_SEALED_RUNTIME_SAFETY_UPDATE`. No frozen config, gold manifest,
freeze, or sealed state was regenerated.

Live-E2E audit found that four modules tried DeepSeek for every local cache
kind whenever the UI-level environment toggle was set, unlike
`specialist_lao_dong.py`'s explicit allowlist. That made one user choice for
the tuned/interactive specialist silently replace unrelated Phase 9-13
planners. The prior evidence is not enough to justify that blast radius:

- `intake_classifier.py` had one direct DeepSeek smoke classification, but no
  DeepSeek negative/dev/fresh-stability promotion;
- `narrative_fact_extractor.py` has a confirmed DeepSeek-specific unit-scaling
  defect (`"8 triệu"` was extracted as `8.0` instead of `8000000.0`);
- `question_rewriter.py` was tried only as a side investigation, did not make
  the retrieval experiment conclusive, and the later subject-inversion prompt
  fix was verified on qwen3:8b;
- the three `sufficiency_runtime.py` calls were never tuned on DeepSeek, while
  the Phase 13.3 dynamic fallback was explicitly designed qwen-only.

Therefore each of those four modules now has an explicit, currently empty
`_DEEPSEEK_ELIGIBLE_CACHE_KINDS`. `LLM_BACKEND=deepseek` still reaches the
interactive specialist kinds (`relevance`, `fact_mapping`, `conclude`,
`conclude_branch`) but falls through to qwen3:8b for Phase 9 classification,
Phase 10 extraction, Phase 11 rewriting, and Phase 13 static sufficiency.
Focused tests patch the DeepSeek call to raise and prove every excluded kind
still executes the qwen path.

### Required tune/promotion cycle per excluded step

Do not enable a kind merely because a smoke call succeeds. Promote one kind at
a time with its own DeepSeek prompt/config file; never share a prompt version
with qwen after the first backend-specific patch.

1. Freeze a backend-neutral fixture inventory before prompt tuning: existing
   phase dev/negative cases plus new naturalistic/adversarial cases targeting
   that step's known failure modes (role direction for rewrite, Vietnamese
   units for extraction, multi-issue selection and conditional dependencies
   for sufficiency, injection/lookup-vs-case boundaries for classification).
2. Run user-operated, non-sealed DeepSeek dev exploration only. Record raw
   structured decisions and errors in the separate DeepSeek experiment tree;
   never write an official phase report or consume a sealed action.
3. Patch only the DeepSeek prompt/config, bump its own `rule_version`, rerun
   negative safety, then require three fresh calls per dev case. Since the API
   has no pinnable digest/seed, call this `fresh-agreement`, not deterministic
   replay or official stability.
4. Freeze a disjoint comparison cohort before its first run. Compare DeepSeek
   against qwen on exact structured fields, injection rejection, fallback
   rate, latency, and the step-specific error slices. Any regression in a
   safety/grounding field blocks promotion even if average accuracy improves.
5. A human operator reviews the result and explicitly approves adding exactly
   that cache kind to its module allowlist. Official qwen configs, gold,
   manifests, freezes, and seals remain historical and unchanged.

Per root `AGENT.md`, Codex/Claude/CI/CLI eval tooling must not perform step 2
or set `LLM_BACKEND=deepseek`; this document defines the human-operated
experiment rather than pretending the required live evidence was collected in
this session.
