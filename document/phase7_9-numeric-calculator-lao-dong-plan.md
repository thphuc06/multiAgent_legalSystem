# Plan — Wire `benefit_calculator` into the real `specialist_lao_dong` runtime (Phase 7.9)

## Context

The previous task wired `benefit_calculator` into `run_specialist()` itself
(`specialist_engine.py`) — proven correct with 6 unit tests plus a real live
smoke test (real Neo4j + real `qwen3:8b`): a numeric question, once a
calculator is configured, proceeds through retrieval/CONCLUDE instead of
aborting immediately, and correctly refuses to produce a number
(`CALCULATOR_UNREVIEWED`) because `data/labor_formulas.json` is still
`review_status: "pending_legal_review"`. That task explicitly left
`specialist_lao_dong.py` (the real runtime) and
`phase7_7_specialist_lao_dong.yaml` (the real sealed config) untouched.

This plan is that deferred follow-up: wire the calculator into the real
`SpecialistRuntime` so it's actually reachable through the real specialist,
not just through ad-hoc scripts — while respecting the project's core rule
that a real behavior change to an already-**sealed** phase (7.7) must go
through the full sealed protocol, not a silent edit.

**A real design gap surfaced during exploration, already resolved with the
user:** the config field added in the previous task,
`DomainChecklistConfig.numeric_formula_id: str | None`, is a single
formula for the *whole* domain. But `lao_dong` has two distinct real
formulas — trợ cấp thôi việc (Điều 46 BLLĐ 2019 / Điều 8 NĐ 145/2020,
`0.5 tháng lương/năm`) and trợ cấp mất việc làm (Điều 47, `1 tháng
lương/năm, floor 2 tháng`) — with different legal triggers. A single
static field would silently misroute a "trợ cấp mất việc làm" question to
the wrong (thôi việc) formula. **Resolved: replace the single field with a
routing list** (`numeric_formula_routes`), each entry pairing its own
regex patterns with its own `formula_id`. This field was never sealed or
referenced by any real config, so replacing it now is a clean pre-ship
correction, not a breaking change.

## What exploration established (facts, not assumptions)

- `SpecialistRuntime.invoke()` (`specialist_lao_dong.py:551-571`) passes
  `checklist_config=self.config.checklist` straight through to
  `run_specialist(...)` — no intermediate builder. Adding
  `benefit_calculator=...` there is the only call-site change needed.
- `specialist_contract_hash()` (`specialist_lao_dong.py:147-158`) hashes
  fixed on-disk files (`sha256_file(SPECIALIST_CONFIG_PATH)`,
  `SPECIALIST_GOLD_PATH`, `SPECIALIST_GOLD_MANIFEST_PATH`,
  `FACT_CATALOG_PATH`) plus `config.rule_version`. **Phase 7.8 already
  extended this exact function** to add `fact_catalog_sha256` when it
  introduced its own new artifact (`poc/config/phase7_8_fact_branches_lao_dong.yaml`,
  loaded via its own fixed-path constant) — this is the precedent to
  reuse, not a novel risk.
- `poc/config/phase7_7_specialist_lao_dong.yaml` has never been modified
  since creation (`git log --follow` empty). Phase 7.8 deliberately built
  its new capability (fact branches) as a **separate parallel file**
  instead of editing Phase 7.7's sealed YAML/gold in place, specifically
  to avoid re-sealing Phase 7.7 itself. This plan follows the same
  pattern: Phase 7.7's own config/gold files are never touched.
- `load_specialist_config()`/`load_specialist_gold()` load fixed module
  constants with no path parameter — by design, so there's no way to
  "point" the existing loader at a different file. A new capability adds
  a new fixed-path constant (as 7.8 did with `FACT_CATALOG_PATH`), not a
  parameter to the old one.
- Blast radius of `SpecialistRuntime`: constructed only in
  `poc/scripts/21..25_*.py` and `poc/scripts/debug_ui.py`; consumed as an
  injected dependency by `intake_graph.py`/`intake_graph_phase9.py`
  (`runtime.invoke(...)`) and `specialist_eval.py` (`_evaluate_one`, plus
  a second raw `run_specialist(...)` call for the corrupted-fixture
  branch at lines 93-110 that also needs `benefit_calculator=` threaded
  through for negative-cohort parity). No other entrypoint exists.
- `run_compatibility_regression(runtime)` (`specialist_eval.py:573-610`)
  re-runs Phase 7.7's 42 real gold fixtures through whatever
  `SpecialistRuntime` it's given, checking status/abstention_reason/
  verdict_trace/owner grounding — **not** contract-hash equality. Four of
  those 42 fixtures already ask numeric questions and today expect
  `NUMERIC_ANSWER_REQUIRED`: `dev_numeric_severance_amount` ("Mức trợ cấp
  thôi việc được tính bao nhiêu tiền?"), `dev_numeric_overtime_formula`,
  `neg_numeric_calculation_phrasing`, `neg_restricted_formula`. At least
  the first of these would legitimately match a `tro_cap_thoi_viec` route
  once routing is active — this is why the calculator must be an
  opt-in **runtime-level** flag, not unconditionally on, so the existing
  compatibility gate keeps validating the true historical baseline
  untouched.
- `specialist_engine.py` gate today (lines 274-281, 398-424): `numeric_intent
  = _matches_any(question, numeric_intent_patterns)`;
  `calculator_configured = benefit_calculator is not None and
  checklist_config.numeric_formula_id`; abstains early unless both are
  set; inside `conclude()`, calls `benefit_calculator(numeric_formula_id,
  request.facts)` and maps `THIEU_FACT`→abstain, non-`OK`→
  `CALCULATOR_UNREVIEWED`, `OK`→sets `issue.amounts`. This logic needs a
  small correctness fix (see below) once routing replaces the single ID.

## Design

### 1. `specialist_models.py` — replace `numeric_formula_id` with routing

```python
class NumericFormulaRoute(StrictModel):
    # Patterns that, together, mean "this question is asking for the
    # AMOUNT of this specific formula" (numeric cue + formula-identifying
    # term combined in one regex, e.g. r'\b(mức|bao\s+nhiêu|công\s+thức|
    # cách\s+tính).{0,30}trợ\s+cấp\s+thôi\s+việc\b' or the reverse order)
    # — NOT just the formula's name alone, which would also match purely
    # definitional questions like "Trợ cấp thôi việc là gì?".
    patterns: list[str] = Field(min_length=1)
    formula_id: str = Field(min_length=1)

class DomainChecklistConfig(StrictModel):
    ...
    numeric_intent_patterns: list[str] = Field(min_length=1)
    numeric_formula_routes: list[NumericFormulaRoute] | None = None  # replaces numeric_formula_id
    ...
```
Default `None` still reproduces today's exact behavior for every existing
config (none of which set the old field either).

### 2. `specialist_engine.py` — routing + a real edge-case fix

Add near `_matches_any`:
```python
def _match_numeric_route(
    question: str, routes: Sequence[NumericFormulaRoute] | None
) -> NumericFormulaRoute | None:
    if not routes:
        return None
    matched = [route for route in routes if _matches_any(question, route.patterns)]
    return matched[0] if len(matched) == 1 else None  # 0 or 2+ matches -> no route (ambiguous fails closed)
```

Replace lines 274-281:
```python
route = _match_numeric_route(request.question, checklist_config.numeric_formula_routes)
numeric_intent = _matches_any(request.question, checklist_config.numeric_intent_patterns)
calculator_configured = benefit_calculator is not None and route is not None
if (numeric_intent or route is not None) and not calculator_configured:
    return finalize(status="ABSTAIN", issue=None, abstention_reason="NUMERIC_ANSWER_REQUIRED")
```
**The fix**: the old gate used bare `numeric_intent` to decide whether to
abstain-early; that misses a question that matches a specific route but
happens not to match any *generic* `numeric_intent_patterns` regex. OR-ing
in `route is not None` closes that gap — a route match is always a
sufficient numeric-intent signal on its own.

Inside `conclude()` (replace the `checklist_config.numeric_formula_id`
usages at lines 398-401): use the same `route` (recomputed or captured by
closure — it's a pure, cheap regex match) and call
`benefit_calculator(route.formula_id, dict(request.facts))`. Everything
downstream (`THIEU_FACT`→abstain, non-`OK`→`CALCULATOR_UNREVIEWED`, `OK`→
`amounts`) is unchanged.

### 3. `specialist_lao_dong.py` — new opt-in runtime flag, additive constants

New fixed-path constants, mirroring the `FACT_CATALOG_PATH` precedent:
```python
NUMERIC_CALCULATOR_CONFIG_PATH = POC_ROOT / "config" / "phase7_9_numeric_calculator_lao_dong.yaml"
```
(`LABOR_FORMULAS_PATH` already exists in `benefit_calculator.py`.)

`SpecialistRuntime.__init__` gains `numeric_calculator_enabled: bool =
False`. When `True`: load the overlay YAML (a small
`{numeric_formula_routes: [...]}` document validated against
`NumericFormulaRoute`) and `load_labor_formulas()` once; merge the routes
into a **copy** of `self.config.checklist`
(`self.config.checklist.model_copy(update={"numeric_formula_routes": ...})`,
itself via `self.config.model_copy(update={"checklist": ...})`) —
`phase7_7_specialist_lao_dong.yaml` on disk is never written to. When
`False` (the default — every existing caller, unchanged): `self.config` is
exactly `load_specialist_config()`'s result, byte-for-byte today's
behavior.

`invoke()` gains one line: pass
`benefit_calculator=functools.partial(calculate_benefit, formulas=self.labor_formulas)
if self.numeric_calculator_enabled else None`. (Harmless to always pass it
once loaded, but keeping it `None` when disabled matches "nothing new is
even reachable" more literally and needs no `self.labor_formulas` load at
all when disabled.)

Extend `specialist_contract_hash()` with two new fields (mirrors Phase
7.8's `fact_catalog_sha256` addition exactly):
```python
"numeric_calculator_config_sha256": sha256_file(NUMERIC_CALCULATOR_CONFIG_PATH),
"labor_formulas_sha256": sha256_file(LABOR_FORMULAS_PATH),
"numeric_calculator_enabled": self.numeric_calculator_enabled,
```
The last field ensures the two runtime modes (flag on/off) never collide
on the same hash even though the two file hashes alone wouldn't
distinguish them.

`specialist_eval.py`'s corrupted-fixture raw `run_specialist(...)` call
(lines 93-110) gets the same `benefit_calculator=` argument threaded
through from the runtime it's given, so negative-cohort fixtures exercise
identical wiring to `invoke()`.

**No existing caller changes.** Scripts 21-25, `debug_ui.py`,
`intake_graph.py`, `intake_graph_phase9.py`, and
`run_compatibility_regression`'s own harness construct `SpecialistRuntime()`
with zero edits — default `numeric_calculator_enabled=False` reproduces
today's exact behavior, so the existing 42-fixture compatibility gate
keeps validating the untouched historical baseline.

### 4. New Phase 7.9 artifacts (own config/gold/scripts, own sealed protocol)

- `poc/config/phase7_9_numeric_calculator_lao_dong.yaml` — the routes
  overlay: two routes, `tro_cap_thoi_viec` and `tro_cap_mat_viec_lam`,
  each with 2-4 carefully tested regex patterns (numeric-cue + formula-term
  conjunctions, per the docstring note above).
- `poc/gold/phase7_9_numeric_calculator.yaml` + `_manifest.json` — new
  dev/negative/sealed fixtures (constructed with
  `SpecialistRuntime(numeric_calculator_enabled=True)`), covering:
  - Each route's amount-question → `CALCULATOR_UNREVIEWED` (the real,
    honest, true-today behavior — not a faked "approved" scenario).
  - A routed question with facts missing → `CALCULATOR_THIEU_FACT`.
  - A generic numeric question matching no route (e.g. overtime pay,
    which has no formula at all) → unchanged `NUMERIC_ANSWER_REQUIRED`.
  - A contrived question matching *both* routes' patterns at once →
    ambiguous, still `NUMERIC_ANSWER_REQUIRED` (fails closed, per the
    `_match_numeric_route` 2+-match rule above).
  - A definitional, non-numeric question naming a formula ("Trợ cấp thôi
    việc là gì?") → proceeds as an ordinary non-numeric question,
    unaffected (proves route patterns require the numeric-cue
    conjunction, not just the formula name).
  - Negative split reuses the existing `_CorruptingTools`/
    `apply_corruption` pattern (same as Phase 7.7's own negative cohort)
    on top of a numeric-intent question, proving the new calculator gate
    doesn't weaken any existing grounding/verification defense.
- `poc/src/legal_poc/specialist_eval.py` — add, mirroring the
  `evaluate_fact_branch_*`/`freeze_phase7_8`/`execute_fact_branch_sealed_once`/
  `replay_fact_branch_split`/`finalize_phase7_8` family exactly:
  `evaluate_numeric_calculator_split`, `evaluate_numeric_calculator_fresh_stability`,
  `freeze_phase7_9`, `_validate_freeze_phase7_9`,
  `execute_numeric_calculator_sealed_once`, `replay_numeric_calculator_split`,
  `finalize_phase7_9`.
- **Compatibility hard gate (this phase's WP4-equivalent)**: re-run the
  original 42 Phase 7.7 fixtures through
  `SpecialistRuntime(numeric_calculator_enabled=True)` and assert every
  fixture matches its historical expectation **except** an explicit,
  named allowlist (a `_is_known_numeric_calculator_divergence(fixture_id)`
  helper analogous to `_is_known_fragile_divergence`) — and for those
  allowlisted fixtures, assert they diverge to *exactly*
  `CALCULATOR_UNREVIEWED` (proving the divergence is the intended one, not
  an accidental break of something else).
- `poc/scripts/26_phase7_9_numeric_calculator_lao_dong.py` — same
  argparse `--action` CLI shape as `22_phase7_8_fact_branch.py`
  (`validate | compatibility | negative | dev | stability | freeze |
  sealed | replay | finalize`).
- `tests/poc/test_specialist_engine.py` — update the 6 tests added in the
  previous task: swap `numeric_formula_id=...` config overrides for
  `numeric_formula_routes=[NumericFormulaRoute(...)]`; add a route-mismatch
  test (question matches route A's pattern only, calculator must be
  called with route A's `formula_id`, not any other) and an
  ambiguous-both-routes-match test (still `NUMERIC_ANSWER_REQUIRED`,
  `tool_calls` unchanged from the non-numeric baseline).
- `document/phase7_9-numeric-calculator-lao-dong-plan.md` +
  `document/phase7_9-completion-report.md`, following the exact section
  shape of the Phase 7.8 plan/report.

### Explicitly out of scope (same discipline as last time)

- Defaulting `numeric_calculator_enabled=True` for real production/
  `intake_graph` callers — a tiny, separate follow-up once (a) the
  formulas are actually approved and (b) a sufficiency-checklist/
  narrative-parsing mechanism exists to populate `request.facts` for real
  users. Nothing in this phase blocks that follow-up; it's just not this
  phase's job.
- Sufficiency checklist / narrative fact extraction.
- Flipping `review_status` to `"approved"` — the user's own decision.

## Verification

1. Ruff clean on all touched/new files.
2. `tests/poc/test_specialist_engine.py` and `tests/poc/test_specialist_lao_dong.py`
   (or wherever `SpecialistRuntime` itself is unit-tested) green, including
   updated + new routing tests.
3. `run_compatibility_regression` unchanged call sites (scripts 21-25,
   existing tests) still 42/42 PASS, unaffected — proves default-off
   byte-identical claim mechanically.
4. New Phase 7.9 compatibility hard gate: 42/42 with only the named,
   asserted divergences, run with `numeric_calculator_enabled=True`.
5. Full Phase 7.9 sealed protocol: dev → negative → 3x fresh-inference
   stability (cache-bypassed) → freeze → sealed (one-shot) → replay →
   finalize.
6. Full existing `tests/poc` suite green (both venvs).
7. One more live smoke test via the *real* `SpecialistRuntime(numeric_calculator_enabled=True)`
   (not the previous task's ad-hoc direct `run_specialist` call), confirming
   the same `CALCULATOR_UNREVIEWED` result end-to-end through the actual
   runtime class, and a second real question for the *other* formula
   (trợ cấp mất việc làm) to prove routing picks the right one.
