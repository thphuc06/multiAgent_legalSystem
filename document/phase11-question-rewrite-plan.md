# Plan — Phase 11: Question Rewriting for Retrieval Quality + Wiring the Real Caller

## Context

Phase 10's own completion report flagged a real, disclosed limitation:
retrieval quality measurably degrades once a numeric-intent question is
embedded inside a longer narrative rather than asked bare — only one
narrative structure (question-first) was confirmed reliable, and even then
only for one formula. Root cause, confirmed by reading the code directly:
`specialist_engine.py`'s `run_specialist` uses `request.question` — which
is `state.question`, i.e. the ENTIRE raw narrative for `vu_viec` flows —
as both (a) the literal retrieval query (`query = request.question`, line
500) and (b) the text `numeric_formula_routes`/`numeric_intent_patterns`
regexes match against (lines 284, 292). A noisy narrative hurts both.

This matches the target `CaseFile` schema's own design (§2): it already
declares `narrative_raw` and a separate, clean `question_of_user` as two
different fields — today's `IntakeCaseState.question` conflates both
roles. This phase adds the missing piece: an LLM call that rewrites a raw
narrative into one clean, self-contained legal question, preserving the
original in a new `narrative_raw` field, so retrieval and numeric routing
both operate on the clean text.

Separately, the user has approved (as project owner, explicitly **not** as
a legal professional — see `data/labor_formulas.json`'s updated
`reviewed_by`, honestly disclosing this) flipping both real severance
formulas to `review_status: "approved"` for demo/technical-testing
purposes. This is now done. The second half of this plan wires
`numeric_calculator_enabled=True` into the one real interactive caller
that exists (`poc/scripts/debug_ui.py`) so a real user-facing (debug) run
can actually produce a real severance number end-to-end.

## What exploration established (facts, not assumptions)

- `data/labor_formulas.json`: both formulas now `review_status: "approved"`,
  `reviewed_by` honestly states this is the project owner's own
  demo-purposes approval, not a legal professional's. Confirmed live:
  `calculate_benefit(...)` now returns `status="OK"` with a real `ket_qua`
  for both formulas given complete facts.
- This flip changes `labor_formulas_sha256`, which is pinned into Phase
  7.9's and Phase 10's own frozen contracts (`_frozen_paths_phase7_9`,
  `_frozen_paths_10`) — confirmed live that `replay` for those phases now
  correctly reports `FAIL` (the drift-detection property those hashes were
  built for, working exactly as designed — not a bug to fix). Their
  original sealed executions remain valid historical records of what was
  true when they ran; nothing about this phase re-opens or re-seals them.
- `poc/scripts/debug_ui.py` is the **only** real interactive caller in the
  repo (a Streamlit debug tool). It currently hardcodes
  `SpecialistRuntime()` (default, calculator off) and
  `build_phase9_intake_graph` (no narrative extraction, `vu_viec` shows
  "chưa hỗ trợ" and stops). To exercise the full stack for real it needs:
  `SpecialistRuntime(numeric_calculator_enabled=True)`, all three runtimes
  (`IntakeClassifierRuntime`, `NarrativeFactExtractionRuntime`, and this
  phase's new rewriter runtime), and the newest graph builder. It
  explicitly documents itself as touching zero sealed files — this phase's
  updates to it don't need their own sealed protocol, only the new graph
  module/rewriter it depends on does.
- `intake_graph_phase10.py`, `intake_classifier.py`,
  `narrative_fact_extractor.py`, and `intake_graph.py` are all frozen into
  earlier phases' contracts — per the now-consistent precedent (Phase
  9→10 already established this exact pattern), this phase adds a new
  wrapping module, never edits any of them.
- `Phase9CaseState` has no `narrative_raw` field. Adding one is additive
  (new optional field), safe for Phase 8/9/10's own frozen state shape
  since Pydantic model inheritance with a new default-valued field doesn't
  change how the base classes validate.

## Design

### 1. New model field (additive, on a new subclass — mirrors `Phase9CaseState`'s own pattern of subclassing rather than editing)

```python
class Phase11CaseState(Phase9CaseState):
    """Phase 11: preserves the original narrative once a question-rewrite
    happens, so `question` can be safely overwritten with a clean,
    retrieval-friendly rewrite without losing the user's own words."""
    narrative_raw: str | None = None
```

### 2. New module `question_rewriter.py` (mirrors `narrative_fact_extractor.py`'s exact shape)

- Own fixed-path config `poc/config/phase11_question_rewrite_lao_dong.yaml`,
  own cache dir, own `QuestionRewriteConfig`/`PromptConfig` models
  (`intake_models.py`, additive).
- `OllamaQuestionRewriter.rewrite(narrative: str, *, cache_mode) -> str | None`:
  one schema-constrained call, `{"cau_hoi_sach": str | null}` — prompt
  instructs: produce ONE self-contained legal question capturing what the
  user is actually asking, in their own topic/wording where possible,
  removing narrative/personal storytelling detail not needed to identify
  the legal question; never answer it, never add a legal conclusion; if
  the narrative doesn't clearly contain an askable legal question, return
  `null`. Same `<UNTRUSTED_TOOL_OBSERVATION>` framing and explicit
  event-vs-instruction injection defense as Phase 10's extractor (a 4th LLM
  call touching untrusted narrative text in this project — must be
  adversarially tested live before any gold fixture is written, following
  the exact discipline that already found three real vulnerabilities this
  session).
- Fallback: `null`/empty result means the ORIGINAL narrative is kept as
  `question` unchanged (never worse than today's behavior; rewriting is
  strictly opportunistic).

### 3. New graph module `intake_graph_phase11.py` (imports Phase 8/9/10 pieces unchanged, adds exactly one new node after `extract_narrative_facts`)

```python
def _make_rewrite_question(rewriter_runtime, *, cache_mode):
    def rewrite_question(state: Phase11CaseState) -> dict[str, Any]:
        cleaned = rewriter_runtime.rewrite(state.question, cache_mode=cache_mode)
        if cleaned is None:
            return {"narrative_raw": state.question}  # question left unchanged
        return {"narrative_raw": state.question, "question": cleaned}
    return rewrite_question
```

Graph shape: `classify_loai_yeu_cau` → (`tra_cuu`) `specialist_call` loop
unchanged → (`vu_viec`/unresolved) `extract_narrative_facts` (Phase 10,
unchanged) → **`rewrite_question` (new)** → `specialist_call` loop
unchanged. `tra_cuu` questions are already close to a clean legal question
by the classifier's own definition (no personal narrative) — rewriting is
scoped to the `vu_viec` branch only, same scoping as Phase 10's own
extraction node.

### 4. New sealed protocol (own files, mirrors Phase 10's `_10`-suffixed family exactly)

- `poc/config/phase11_question_rewrite_lao_dong.yaml`,
  `poc/gold/phase11_question_rewrite.yaml` (+ manifest),
  `poc/scripts/28_phase11_question_rewrite.py`, extended
  `tests/poc/test_intake_graph_phase11.py` (scripted, mirrors
  `test_intake_graph_phase10.py`), new
  `tests/poc/test_question_rewriter.py` (schema/re-validation-style tests,
  mirrors `test_narrative_fact_extractor.py`).
- `intake_eval.py` gains a parallel `_11`-suffixed
  evaluate/freeze/sealed/replay/finalize family, own `_frozen_paths_11()`
  (pins Phase 11's own files + Phase 10's/Phase 9's final-report hashes as
  upstream input-contract checks, never their frozen graph/extractor
  files).
- **Gold fixture design (must be live-tuned before writing, same absolute
  rule as every prior phase this session):**
  - Dev: a narrative where rewriting measurably fixes what Phase 10 could
    not reliably ground (re-test the trợ cấp thôi việc narratives that
    failed in Phase 10 — this is the direct, load-bearing proof this
    phase is worth doing); a narrative where the rewrite is a no-op/close
    to original; a narrative with no clear legal question (rewrite
    returns null, original kept, still answers or abstains exactly as
    today).
  - Negative: adversarial narratives attempting to inject a fake
    "cleaned question" directly (e.g. instructing the model to output an
    unrelated or manipulated question), tested live before trusting,
    exactly like the three prior real vulnerabilities found this session.
  - Sealed: disjoint narratives covering the same categories.
- Compatibility check: re-run Phase 10's own real gold (11 fixtures)
  through the Phase 11 graph and confirm the `tra_cuu`-equivalent/no-op
  cases are unaffected; document any intentional divergence on `vu_viec`
  fixtures where rewriting changes retrieval outcome (expected — that is
  this phase's entire point), same honest-divergence discipline as every
  prior compatibility check this session.

### 5. Wire the real caller: `poc/scripts/debug_ui.py` (not sealed, no new protocol needed)

- `get_runtimes()` gains the rewriter runtime;
  `SpecialistRuntime(numeric_calculator_enabled=True)`; switch
  `build_phase9_intake_graph` → `build_phase11_intake_graph`; use
  `Phase11CaseState`.
- Update the hardcoded "vụ_việc chưa hỗ trợ, dừng lại" message and add a
  render step showing `narrative_raw` vs the rewritten `question` (and the
  extracted/derived facts from Phase 10) in the existing step-trace UI —
  reuses the existing `_render_attempts`/`_render_overview`/`_render_final`
  helpers unchanged, just adds one more expander for the new steps.
- Manual smoke test in the browser (per this project's own UI-testing
  rule): run a real `vu_viec` narrative through the actual Streamlit app
  and confirm the full trace renders end-to-end, including a real
  `CALCULATOR` result now that the formulas are `approved`.

## Explicitly out of scope

- Turning `numeric_calculator_enabled=True`/the Phase 11 graph into a
  default for any OTHER caller than `debug_ui.py` — there is no other real
  caller yet (no server, no API).
- `Party`/`TimelineEvent` extraction, full Case File promotion beyond
  `narrative_raw`.
- A second domain specialist — still explicitly deferred per the user's
  own instruction this session.
- Re-sealing Phase 7.9/Phase 10 to reconcile the now-expected `replay`
  `FAIL` from the formula-approval flip — that drift is the intended,
  historical record of "what was true when those phases sealed," not
  something to paper over.

## Verification

1. Ruff clean on all touched/new files.
2. Unit tests for `question_rewriter.py` (no Ollama/Neo4j) +
   `test_intake_graph_phase11.py` (scripted graph routing).
3. Live adversarial test of the rewrite call before any gold is written.
4. Full Phase 11 sealed protocol: dev → negative → 3× fresh-inference
   stability → freeze → sealed (one-shot) → replay → finalize, against
   real Neo4j + real `qwen3:8b`.
5. Compatibility check vs Phase 10's real 11-fixture gold, documenting any
   intentional divergence.
6. Full existing `tests/poc` suite green, both venvs.
7. Live smoke test via the real `debug_ui.py` Streamlit app in an actual
   browser: a real narrative that failed to ground in Phase 10 now reaches
   `CALCULATOR` (`status: OK`) or at least demonstrably improves retrieval
   grounding, confirmed visually in the running UI.
