# Phase 7.9 Completion Report — Numeric-Formula Routing / `benefit_calculator` Wiring on `specialist_lao_dong`

Date: `2026-08-01`

Machine decision: `GO_NEXT_NUMERIC_CALCULATOR_EXTENSION`

Claim ceiling: `TECHNICAL_PASS_FOR_NUMERIC_CALCULATOR_ROUTING_ON_BOUNDED_SPECIALIST`

Independent legal sign-off: `false`

Full multi-agent authorized: `false`

## 1. Outcome

Phase 7.9 (planned in `phase7_9-numeric-calculator-lao-dong-plan.md`) wires the
previously-standalone `benefit_calculator` mechanism into the real,
already-sealed `lao_dong` specialist runtime, via a new opt-in
`numeric_formula_routes` config field + `SpecialistRuntime(numeric_calculator_enabled=True)`
flag, without ever touching `phase7_7_specialist_lao_dong.yaml`'s sealed
bytes. **This report documents two sealed execution attempts**: a first
attempt killed mid-run by an infrastructure timeout (no result produced,
good or bad) and archived per protocol, and a second, disjoint cohort that
passed cleanly.

| Gate | v1 attempt | v2 attempt (final) |
|---|---:|---:|
| Compatibility with Phase 7.7's 42 fixtures | PASS, 42/42 (2 named divergences) | PASS, 42/42 (same 2 named divergences) |
| Negative, 4 fixtures | PASS, `1.0000` | PASS, `1.0000` |
| Dev, 5 fixtures | PASS, `1.0000` | PASS, `1.0000` |
| Fresh-inference stability (3× cache-bypassed) | PASS, `1.0` | PASS, `1.0` |
| **Sealed, 4 fixtures** | **killed mid-run (infra timeout, no report)** | **PASS, `1.0000` (4/4)** |
| Sealed replay | — (nothing to replay) | PASS (all 3 splits, deterministic run_id match) |

```text
GO_NEXT_NUMERIC_CALCULATOR_EXTENSION
```

This is a technical pass for the routing/wiring mechanism only. Both real
formulas in `data/labor_formulas.json` remain `review_status:
"pending_legal_review"`, so this phase proves the specialist can *reach*
the calculator and *correctly refuse* to produce a number — not that any
severance amount it could someday compute is legally correct, and not
`vụ_việc` mode, sufficiency-checklist fact collection, a second domain, or
full multi-agent orchestration.

## 2. What was implemented

- `specialist_models.py`: new `NumericFormulaRoute` (`patterns` +
  `formula_id`) and `NumericCalculatorOverlayConfig`;
  `DomainChecklistConfig.numeric_formula_routes: list[NumericFormulaRoute] |
  None = None` replaces the single-formula `numeric_formula_id` field from
  the immediately preceding (never-sealed, never-wired) task — a clean
  pre-ship correction once it became clear `lao_dong` has two distinct real
  formulas (trợ cấp thôi việc / trợ cấp mất việc làm) with different legal
  triggers that a single static field could not safely distinguish.
- `specialist_engine.py`: `_matching_numeric_routes(question, routes)`:
  zero matches → unrouted; exactly one → resolved; two or more → ambiguous,
  treated the same as unrouted (fails closed, never guesses). The early
  gate now fires on `numeric_intent OR matching_routes` (not bare
  `numeric_intent` alone), closing a real edge case where a route-matching
  question might not also match the domain's generic
  `numeric_intent_patterns`. Inside `conclude()`, a resolved route's
  `formula_id` (not a static config value) is passed to
  `benefit_calculator`.
- `specialist_lao_dong.py`: new fixed-path constant
  `NUMERIC_CALCULATOR_CONFIG_PATH` (mirrors the `FACT_CATALOG_PATH`
  precedent from Phase 7.8 — a new parallel file, never an edit to the
  sealed Phase 7.7 YAML); `SpecialistRuntime.__init__(numeric_calculator_enabled:
  bool = False)` loads the overlay + `data/labor_formulas.json` once and
  merges routes onto a **copy** of the loaded checklist only when `True`;
  `invoke()` binds `calculate_benefit` via `functools.partial` only when
  enabled; `specialist_contract_hash()` extended with
  `numeric_calculator_config_sha256`, `labor_formulas_sha256`, and
  `numeric_calculator_enabled` (mirrors Phase 7.8's own
  `fact_catalog_sha256` addition) so the two runtime modes never collide on
  the same hash and a later change to the formula data is always visible.
  Every existing caller (`poc/scripts/21..25_*.py`, `debug_ui.py`,
  `intake_graph.py` via those scripts) constructs `SpecialistRuntime()`
  unchanged — default `numeric_calculator_enabled=False` reproduces
  today's exact behavior.
- `specialist_eval.py`: `_evaluate_one`'s corrupted-fixture raw
  `run_specialist(...)` call now threads `benefit_calculator=` too, for
  negative-cohort parity with `invoke()`. A parallel Phase 7.9
  evaluate/freeze/sealed/replay/finalize pipeline writing to
  `build/poc/phase7_9/`, never touching Phase 7.7/7.8's frozen artifacts.
  `run_numeric_calculator_compatibility_regression`: re-runs Phase 7.7's
  own 42 fixtures through `SpecialistRuntime(numeric_calculator_enabled=True)`;
  excuses exactly two named, evidenced divergences (below) plus Phase
  7.8's own pre-existing, unrelated `_is_known_fragile_divergence`
  exemption (re-used, not re-litigated).
- `poc/scripts/26_phase7_9_numeric_calculator_lao_dong.py`,
  `poc/config/phase7_9_numeric_calculator_lao_dong.yaml` (2 routes, 4
  regex patterns total, each combining a numeric cue with a
  formula-identifying term — deliberately not the formula name alone,
  which would also match a definitional question),
  `poc/gold/phase7_9_numeric_calculator.yaml` (+ manifest), extended
  `tests/poc/test_specialist_engine.py` (37 tests, all passing — 6 from the
  prior task updated for routing, 2 new: route-mismatch-picks-correct-formula,
  ambiguous-both-routes-abstains-early).

## 3. Route-pattern design and live verification

Each route's patterns require a numeric cue (`mức|bao nhiêu|công thức|cách
tính|tính như thế nào|ra sao`) combined with a formula-identifying term
(`trợ cấp thôi việc` / `trợ cấp mất việc làm`), in either order, within a
40-character window — never the formula name alone. Verified with a
12-case table before being used in any config (regex tested directly, not
assumed): 3 amount-questions and a `ra sao` phrasing per formula all
matched their own formula only; 2 purely definitional questions and 1
unrelated numeric question (overtime pay) matched neither; 1 contrived
question naming both formulas' amounts matched both (ambiguous, by
design).

## 4. The v1 sealed timeout and its handling

The first sealed execution (`fixture_set_version 2026-08-01.1`) was
launched and killed mid-run by an infrastructure-level timeout before
printing any output or writing `sealed_report.json` —
`build/poc/phase7_9/sealed_state.json` was left at `execution_count: 1,
state: "RUNNING"`. Ollama (`/api/tags`) and the Neo4j container
(`legal-poc-neo4j`, `healthy`) were independently confirmed responsive
immediately afterward, so this was not a persistent infrastructure outage.

Per the sealed protocol — and following the exact precedent of Phase 7.8's
own v2→v3 incident (`phase7_8-completion-report.md` §4–7) — a
consumed-but-incomplete sealed execution is **never retried with the same
questions**, regardless of whether the incompleteness came from a bad
result or an external interruption; no result (good or bad) was ever
observed for v1, so nothing about it could be "graded" either way, but the
execution slot is still considered spent. The stuck ledger file was
archived (not deleted) to `sealed_state_v1_attempt.json`, matching Phase
7.8's own `_v2_attempt.json` naming convention, and a genuinely new,
disjoint 4-fixture sealed cohort (`_v2` fixture-id suffix) was authored,
live-confirmed, frozen, and sealed successfully. `dev`/`negative` fixtures
are unchanged between attempts; only the sealed split was replaced.

## 5. Two named, evidenced compatibility divergences

`run_numeric_calculator_compatibility_regression` re-runs Phase 7.7's own
42 fixtures through the routing-enabled runtime. Two of them genuinely
name a formula's amount and therefore now stop short-circuiting to
`NUMERIC_ANSWER_REQUIRED`:

- `dev_numeric_severance_amount` ("Mức trợ cấp thôi việc được tính bao
  nhiêu tiền?") → real retrieval attempted; this exact phrasing did not
  reach `VERIFIED` in the live compatibility run, landing on
  `EVIDENCE_ABSTAIN` instead — a real-corpus retrieval-variance property
  already documented extensively elsewhere in this project, not a defect
  in the routing logic itself (the *other*, differently-worded
  thôi-việc question used in this phase's own dev/sealed fixtures
  reliably reaches `VERIFIED`/`DU` and then `CALCULATOR_UNREVIEWED`).
- `neg_numeric_calculation_phrasing` ("Cách tính trợ cấp mất việc làm ra
  sao?") → same phenomenon.

The exemption (`_is_known_numeric_calculator_divergence`) only accepts
these two fixture IDs, and only when the actual outcome is
`ABSTAIN` with any reason other than `NUMERIC_ANSWER_REQUIRED` — proving
routing genuinely engaged (bypassed the old short-circuit) without
asserting which specific safe downstream abstention it lands on, since
that is governed by real retrieval variance outside this phase's control.
Both possible landings (`CALCULATOR_UNREVIEWED` or a normal grounding-stage
abstention) are equally safe: neither ever fabricates a number. All other
40 fixtures — including Phase 7.8's own separately pre-existing, unrelated
`dev_du_dismissal_illness` fragility — are held to their original,
unmodified bar via the reused `_is_known_fragile_divergence` check.

## 6. Test evidence

- `tests/poc/test_specialist_engine.py`: 37/37 passing (31 pre-existing
  Phase 7.7/7.8 tests unmodified, 6 from the prior benefit_calculator-wiring
  task updated for routing, 2 new routing-specific tests).
- Full `tests/poc` suite, both venvs: green (`.venv-phase7-5`: ~319
  collected, 1 pre-existing skip, 0 failed; lightweight `.venv`: same minus
  the pre-existing, unrelated `psutil` import gap in
  `test_retrieval_agent_eval.py`).
- `run_compatibility_regression` (the *original* Phase 7.7 function, called
  with the *default* `SpecialistRuntime()` — i.e. every existing caller's
  unchanged construction) re-verified PASS, 0 regressions — proves the
  default-off path is byte-identical to pre-Phase-7.9 behavior, not just by
  inspection.
- Real Neo4j (`legal-poc-neo4j`), real BGE-M3 local exact retrieval, and
  real `qwen3:8b` exercised throughout dev-tuning, both compatibility runs,
  both sealed attempts, and all replays — no mocked pipeline anywhere.

## 7. Frozen contracts (v2, final)

| Contract | SHA-256 |
|---|---|
| Phase 7.9 numeric-calculator overlay config | `ea16f6ab90bcf908c32f8d6487b5f8ed34780e68559cb8ee34da7949984f14ae` |
| Phase 7.9 gold (v2) | `c9842103a035a876bbbbf18ab775c2cf1a3e626e2b85756635acbd643c3da100` |
| `data/labor_formulas.json` (pinned into the contract hash) | see `poc/src/legal_poc/benefit_calculator.py:LABOR_FORMULAS_PATH` |
| Freeze hash (v2) | `1622576ff74c1006f954df2c247f143e1a307a62f8acedb69a147d905cb6086a` |
| Sealed report hash (v2) | `c32c479d4183b1d9c2c7493a547ec1f791bfa425a7754b232df793881d22230c` |
| Sealed replay (all 3 splits) | `PASS` (`dev`/`negative`/`sealed` run_id hashes each match expected exactly) |
| Final run hash (v2) | `124e777828f0f2419d9c9efab861003dc3025170fe3a4cd5b58e06381dbcf33e` |

Sealed execution ledger: **two** distinct one-shot executions total —
v1 (killed mid-run, no result, archived, never reused) and v2 (`PASS`,
current). Each individually respects `sealed_execution_limit: 1` and
`sealed_used_for_tuning: false`. No prompt, threshold, route pattern, or
expected verdict was changed after the v2 sealed result was produced.

## 8. Authoritative artefacts

Implementation: `poc/src/legal_poc/specialist_models.py`,
`specialist_engine.py`, `specialist_lao_dong.py`, `specialist_eval.py`
(all extended); `poc/scripts/26_phase7_9_numeric_calculator_lao_dong.py`;
`poc/config/phase7_9_numeric_calculator_lao_dong.yaml`;
`poc/gold/phase7_9_numeric_calculator.yaml` (+ manifest, v2);
`tests/poc/test_specialist_engine.py` (extended, 37 tests).

Generated records: `build/poc/phase7_9/{compatibility,negative,dev,sealed}_report.json`,
`fresh_stability_report.json`, `dev_freeze.json`, `sealed_state.json`,
`phase7_9_run.json` (all v2, current); `sealed_state_v1_attempt.json`
(archived historical record of the killed first attempt — no matching
report/run file exists for v1 since it never produced one).

## 9. Explicitly out of scope (unchanged from the prior task's scoping)

- Defaulting `numeric_calculator_enabled=True` for real production/
  `intake_graph` callers — blocked on both (a) the formulas actually being
  approved and (b) a sufficiency-checklist/narrative-parsing mechanism to
  populate `request.facts` for real users. Nothing in this phase blocks
  that follow-up.
- Sufficiency checklist / narrative fact extraction.
- Flipping `data/labor_formulas.json`'s `review_status` to `"approved"` —
  the user's own decision, not a coding task.

## 10. Next allowed work

Per `agent-orchestration-spec.md` §4.1/§4.3, the natural next capability
gate is the sufficiency-checklist / narrative fact-extraction mechanism
that would let a real user's free-text conversation populate
`so_nam_lam_viec`/`luong_thang` into `request.facts` — mirroring the
discipline already used for Phase 8.5's free-text fact mapping. A second
domain specialist, Aggregator, Communicator, and full multi-agent
orchestration remain gated exactly as `phase7_7-completion-report.md` §12
and `phase7_8-completion-report.md` §12 already state. Independent legal
review and data/licensing review remain mandatory before any
legal-reviewed or externally deployable claim — including, specifically,
before `data/labor_formulas.json`'s `review_status` is ever changed.
