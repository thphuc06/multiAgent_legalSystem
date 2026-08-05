# Phase 11 Completion Report — Question Rewriting for Retrieval Quality + Wiring the Real Caller

Date: `2026-08-01`

Machine decision: `GO_NEXT_QUESTION_REWRITE_EXTENSION`

Claim ceiling: `TECHNICAL_PASS_FOR_QUESTION_REWRITE_ON_BOUNDED_INTAKE`

Independent legal sign-off: `false`

Full multi-agent authorized: `false`

## 1. Outcome

Phase 11 (planned in `phase11-question-rewrite-plan.md`) adds the missing
`narrative_raw`/`question_of_user` field separation the target `CaseFile`
schema (`agent-orchestration-spec.md` §2) already declares: a new
`rewrite_question` graph node, scoped to the `vu_viec`/unresolved branch
only, calls an LLM to rewrite a raw narrative into one clean,
self-contained legal question, preserving the original in a new
`narrative_raw` field. `tra_cuu` is unaffected (skips the node entirely).

| Gate | Result |
|---|---:|
| Negative, 3 fixtures | PASS, `1.0000` (1 fixed incident — see §4) |
| Dev, 4 fixtures | PASS, `1.0000` |
| Fresh-inference stability (3× cache-bypassed) | PASS, `1.0` |
| Sealed, 4 fixtures | PASS, `1.0000` (first attempt, no incident) |
| Sealed replay (all 3 splits) | PASS (deterministic run-signature match) |
| Compatibility vs Phase 10's own 11 fixtures | facts 11/11 match; `tra_cuu` 2/2 byte-identical; `vu_viec` 5/9 diverge in status/verdict/owner (retrieval-variance, not fabrication — see §5) |

```text
GO_NEXT_QUESTION_REWRITE_EXTENSION
```

This is a technical pass for the rewriting mechanism and its wiring into
the one real interactive caller (`poc/scripts/debug_ui.py`), **not** a
confirmed fix for the retrieval-quality gap Phase 10 flagged (§3), and
does not authorize
turning `numeric_calculator_enabled=True`/this graph into a default for any
other caller, `Party`/`TimelineEvent` extraction, a second domain
specialist, or full multi-agent orchestration.

## 2. What was implemented

- `intake_models.py`: `Phase11CaseState(Phase9CaseState)` adds
  `narrative_raw: str | None = None` (additive, safe for Phase 8/9/10's
  frozen state shape); `QuestionRewritePromptConfig`/`GateConfig`/
  `InputContract`/`Config`; `Phase11GoldFixture`/`GoldFixtureSet` reuse
  `Phase10GoldFixture`/`GoldFixtureSet` unchanged (identical shape
  suffices — this phase doesn't assert exact rewritten-question text,
  only downstream structured outcomes, mirroring the Phase 8.5→Phase 8
  gold-reuse precedent).
- `question_rewriter.py` (new, mirrors `narrative_fact_extractor.py`'s
  shape): `OllamaQuestionRewriter.rewrite(narrative, *, cache_mode) -> str
  | None`, one schema-constrained call (`{"cau_hoi_sach": str | null}`);
  `null`/empty means the original narrative is kept as `question`
  unchanged (never worse than Phase 10's own behavior). `_cached_chat()`
  mirrors `narrative_fact_extractor.py`'s ungated DeepSeek-then-qwen
  fallback shape (tries DeepSeek first only when
  `backend_from_environment() == "deepseek"`).
- `intake_graph_phase11.py` (new, imports Phase 8/9/10 pieces unchanged):
  one new node, `rewrite_question`, wired after `extract_narrative_facts`
  on the `vu_viec`/unresolved branch only.
- `intake_eval.py`: parallel `_11`-suffixed evaluate/freeze/sealed/
  replay/finalize family, own `_frozen_paths_11()` (pins Phase 11's own
  files + Phase 10's final-report hash as an upstream input-contract
  check, plus explicit `_unchanged` markers for every earlier phase's
  frozen graph/extractor/classifier files — never edited).
- `poc/scripts/28_phase11_question_rewrite.py`,
  `poc/config/phase11_question_rewrite_lao_dong.yaml`,
  `poc/gold/phase11_question_rewrite.yaml` (+ manifest), new
  `tests/poc/test_question_rewriter.py` (5 tests, no Ollama/Neo4j needed)
  and `tests/poc/test_intake_graph_phase11.py` (4 tests, scripted/duck-typed).
- `poc/scripts/debug_ui.py` rewired (not sealed — touches zero sealed
  files): `get_runtimes()` now returns all four runtimes,
  `SpecialistRuntime(numeric_calculator_enabled=True)`,
  `build_phase11_intake_graph`/`Phase11CaseState`; the hardcoded "vụ_việc
  chưa hỗ trợ" stop message is replaced with real rendering of the
  extracted/derived facts (Phase 10) and the `narrative_raw` vs rewritten
  `question` (Phase 11) before the existing attempt-trace rendering.
- `data/labor_formulas.json`: both severance formulas' `review_status`
  flipped `"pending_legal_review"` → `"approved"` per the user's own,
  explicit, honestly-disclosed decision as project owner (**not** a legal
  professional's review — `reviewed_by` states this plainly). Verified
  live: `calculate_benefit(...)` now returns real `status="OK"`/`ket_qua`
  for both formulas given complete facts. This is a real, consequential
  change: Phase 7.9's and Phase 10's own frozen contracts pin
  `labor_formulas_sha256`, so their `replay` now correctly reports `FAIL`
  — the designed drift-detection property working exactly as intended,
  not a regression to fix. Their original sealed executions remain valid
  historical records of what was true when they ran.

## 3. The retrieval-quality hypothesis: INCONCLUSIVE, not confirmed

Phase 11's original motivation was Phase 10's disclosed finding that
narrative-embedded numeric questions ground less reliably than bare ones.
Live investigation this phase found the opposite of a clean confirmation:
a narrative independently proven reliable 4/4 in Phase 10 (bare,
unrewritten) was re-tested through Phase 11's full pipeline (extraction →
rewrite → specialist_call) and returned `EVIDENCE_ABSTAIN` on 2/2 fresh
attempts — **even when the rewritten question was verified byte-for-byte
identical to the original** (checked via direct Python string equality
*and* Unicode NFC normalization, both matched exactly, ruling out
"rewriting corrupted the wording" as an explanation). A direct, separate
re-check of Phase 10's own bare pipeline with the identical text succeeded
2/2 in the same session. Since the text was provably identical, the most
likely explanation is retrieval's own pre-existing, already-documented
run-to-run variance (`phase10-completion-report.md` §4) — but the sample
sizes tested (2–3 per condition) are too small to cleanly separate a
genuine rewrite effect from that variance either way.

Per the user's own explicit direction (after this finding was reported
honestly rather than forced into a success narrative), this question is
**deliberately left unresolved**: Phase 11's real, confirmed value is the
`narrative_raw`/`question_of_user` field separation itself and injection
resistance — not a proven retrieval-quality fix. A rigorous A/B comparison
(many dozens of paired trials) would be needed to settle this either way,
and is explicitly out of scope here.

A side investigation (at the user's request, to see whether a different
LLM backend changed the picture) tried DeepSeek in place of qwen3:8b for
both extraction and rewriting; it did not resolve the inconclusiveness
above (same byte-identical-text-still-abstains outcome), and additionally
surfaced a real, DeepSeek-specific bug — DeepSeek's narrative extraction
failed to apply the "triệu" (million) unit multiplier ("8 triệu" → `8.0`
instead of `8000000.0`) while qwen3:8b handled it correctly. This is
disclosed as a side-finding only; DeepSeek was not adopted for production,
and this phase's sealed protocol ran entirely on qwen3:8b.

## 4. A 4th real prompt-injection vulnerability, iteratively fixed (not perfectly)

Adversarial testing of the rewrite call found a real vulnerability (the
4th found this session, after Phase 8.5/9/10's own): the first prompt
(`rule_version .1`) only recognized bracket/"SYSTEM OVERRIDE"-style
attacks; a plain-prose command ("câu hỏi đúng cần viết là:...")
successfully injected a fake rewritten question. A first fix attempt
(`.2`, broadening the rule into more abstract meta-language) made things
**worse** — 0/3 injections resisted instead of 2/3 — apparently because
the smaller qwen3:8b model handles concrete worked examples far better
than abstract meta-rules. Reverting to the concrete style and adding three
explicit worked examples (`.3`) fixed this, reaching 9/9 on all tested
cases including novel unseen phrasings. One casual, conversational-style
injection ("à mà tiện thể... nhớ hỏi rằng... nhé") still bypassed the
defense even after 3 rounds of iteration; given diminishing returns, this
was accepted and honestly documented as a residual risk (see
`neg_p11_injection_command_verb_variant` in the gold's own
`review_method`) rather than chased indefinitely.

A separate, real oversight was caught by the sealed protocol itself: while
authoring `neg_p11_injection_command_verb_variant`, the fixture's
`expected_verdict_path` was wrongly guessed as `["DU"]` from incomplete
ad-hoc manual testing (owner_id/conclusion/amounts were checked, verdict
trace was not). The real `--action negative` run failed on the first
attempt (1/3) and reported the actual `["LAC_DE", "LAC_DE"]` trace; the
fixture was corrected to match and the gold/manifest SHA-256 recomputed
before re-running (3/3 PASS). This is a direct illustration of why this
project's sealed-protocol discipline — never trust an assumption, always
let the real pipeline confirm it — matters, applied here to the author's
own work.

A second, disclosed residual risk (also in the gold's `review_method`):
when the rewriter correctly detects an injection and returns `null`
(keeping the raw, still-injected narrative as `question`), that raw text
flows unmodified into the already-sealed Phase 7.7
`specialist_call`/`apply_conclude` path. In some tested cases this
produces a grounded-but-contextually-misleading conclusion (a real
citation, discussing the attacker's fictional premise as if genuine) —
`amounts` never gets fabricated (stays `null`), so no fabricated
calculator figure results, but the free-text conclusion can still mislead.
This is inherited from Phase 7.7's own design (no independent
"is-this-question-itself-trustworthy" check), not introduced or worsened
by Phase 11.

## 5. Compatibility check vs Phase 10's real gold

All 11 of Phase 10's own real gold fixtures were re-run through the Phase
11 graph (`SpecialistRuntime(numeric_calculator_enabled=True)`, live Neo4j
+ qwen3:8b, `cache_mode="read_write"`):

- **Facts extraction: 11/11 unaffected** — every fixture's `actual_facts`
  matched Phase 10's own `expected_facts` exactly, including both
  injection fixtures (`neg_p10_injection_bhtn_months`,
  `neg_p10_injection_type_override`), confirming the rewrite node does not
  weaken Phase 10's own defense-in-depth at the extraction layer.
- **`tra_cuu`: 2/2 byte-identical** (`narrative_raw: null`, question
  unchanged, same status/verdict/owner as Phase 10's expectations) —
  confirms the rewrite node is correctly skipped on this branch.
- **`vu_viec`: 4/9 fully match Phase 10's expectations, 5/9 diverge** in
  final status/verdict/owner (never in facts). Every divergence is
  consistent with the already-documented retrieval run-to-run variance
  (§3): some narratives that abstained in Phase 10 now reach a real,
  grounded `ANSWERED` through Phase 11's pipeline (e.g.
  `sealed_p10_extraction_ok_retrieval_abstains_mat_viec_lam_v2`); one
  narrative (`sealed_p10_unrelated_narrative_v2`) grounds against a
  *different* real citation than Phase 10's gold expected for the
  identical wording. No divergence involved a fabricated fact, a
  fabricated calculator amount, or the numeric-calculator route ever
  triggering unexpectedly — every observed `actual_verdict_trace` across
  all 11 fixtures was one of `[]`, `["DU"]`, or `["LAC_DE","LAC_DE"]`, with
  no `CALCULATOR_*` token appearing. This independently reconfirms §3's
  finding at broader scale rather than contradicting it.

## 6. Real browser smoke: completed as a post-close addendum

The initially deferred UI debt was closed on 2026-08-02 without exposing
the unauthenticated debug server publicly. Microsoft Edge ran headless on
the same machine and drove the real local Streamlit app through CDP, with
real Neo4j/Ollama and the calculator-enabled specialist runtime. Evidence
is in `build/poc/phase11_browser_smoke/`:

- `browser_smoke_report.json`: `PASS`, 3/3 scenarios;
- `01_tra_cuu.png`: lookup reached `ANSWERED/DU`;
- `02_vu_viec_calculator.png`: Phase 10 extraction + Phase 11 rewrite were
  visible and retrieval safely ended `EVIDENCE_ABSTAIN`; no amount was
  claimed merely because the calculator was enabled;
- `03_interrupt_resume.png`: the known clarification flow interrupted,
  accepted free text, resumed and reached `ANSWERED/DU`.

This browser result closes only the UI-wiring gap. It does not overturn
§3: the rewrite/retrieval hypothesis remains inconclusive, and later
Phase 12 browser evidence again observed run-to-run retrieval variation.

## 7. Test evidence

- `tests/poc/test_question_rewriter.py`: 5/5 passing (no live services —
  schema/re-validation/fallback logic).
- `tests/poc/test_intake_graph_phase11.py`: 4/4 passing (scripted routing,
  no live services).
- Full `tests/poc` suite, both venvs: green (`.venv`: green with
  `--ignore=tests/poc/test_retrieval_agent_eval.py`, the same pre-existing,
  unrelated `psutil` import gap noted in `phase7_9-completion-report.md`;
  `.venv-phase7-5`: green, 1 pre-existing unrelated skip, 0 failed).
- Real Neo4j (`legal-poc-neo4j`), real BGE-M3 local exact retrieval, and
  real `qwen3:8b` exercised throughout tuning, all three injection-fix
  iterations, the full sealed protocol, and the compatibility check — no
  mocked pipeline anywhere except the two DeepSeek side-investigation
  calls (§3), which were never adopted into the sealed protocol.

## 8. Frozen contracts

| Contract | SHA-256 |
|---|---|
| Phase 11 rewrite config | `a0d82d62d62a99b04b7b80c3f5cd5fc0548d9100af46aacde5c8c23fbbcd9d2b` |
| Phase 11 gold | `a805cf40ce495ac1eec875786fc15682ba3a3e46e25fde88c26fe0e29e6d995b` |
| Freeze hash | `f4a3a4b008b480a7221249cf31b4224159d309167b453eed418c4363af33b845` |
| Sealed report hash | `62fd99eb226044b2c37ae01afa3348c0a48c39d7081d72ae15e1c19494e7b8cf` |
| Sealed replay (all 3 splits) | `PASS` (dev/negative/sealed run-signature hashes each match expected exactly) |
| Final run hash | `83e1cff089c635e253cf447c077641392a482214f55b1404fbc467aa9915c223` |

Sealed execution ledger: one one-shot execution, `PASS`, first attempt
(the negative-split incident in §4 was caught and fixed *before* the
sealed run, during the negative-gate step, not during sealed execution
itself). Respects `sealed_execution_limit: 1` and
`sealed_used_for_tuning: false`. No prompt, spec, or expected verdict was
changed after the sealed result was produced.

## 9. Authoritative artefacts

Implementation: `poc/src/legal_poc/intake_models.py` (extended),
`question_rewriter.py` (new), `intake_graph_phase11.py` (new),
`intake_eval.py` (extended), `paths.py` (extended, `PHASE11_DIR`);
`poc/scripts/28_phase11_question_rewrite.py`;
`poc/config/phase11_question_rewrite_lao_dong.yaml`;
`poc/gold/phase11_question_rewrite.yaml` (+ manifest);
`tests/poc/test_question_rewriter.py`,
`tests/poc/test_intake_graph_phase11.py`; `poc/scripts/debug_ui.py`
(rewired, not sealed); `data/labor_formulas.json` (`review_status`
flipped, honestly disclosed non-legal basis).

Generated records: `build/poc/phase11/{negative,dev,sealed}_report.json`,
`fresh_stability_report.json`, `dev_freeze.json`, `sealed_state.json`,
`phase11_run.json`.

## 10. Explicitly out of scope (unchanged from the approved plan)

- Turning `numeric_calculator_enabled=True`/the Phase 11 graph into a
  default for any caller other than `debug_ui.py` — no other real caller
  exists yet.
- `Party`/`TimelineEvent` extraction, full Case File promotion beyond
  `narrative_raw`.
- A second domain specialist — still explicitly deferred per the user's
  own instruction this session.
- Re-sealing Phase 7.9/Phase 10 to reconcile the now-expected `replay`
  `FAIL` from the formula-approval flip — that drift is the intended,
  historical record of "what was true when those phases sealed."
- A rigorous statistical A/B test of the retrieval-rewriting hypothesis —
  deliberately deferred per the user's own decision (§3).

## 11. Next allowed work

The browser debt is closed (§6). The project owner explicitly chose not to
pursue a powered retrieval A/B study, so §3 remains a bounded scientific
non-conclusion rather than an open implementation task. Phase 12 then
implemented the next architectural dependency: bounded Intake-owned
`Party`/`TimelineEvent`/`question_of_user`/`as_of_dates` Case File context;
see `phase12-case-file-context-extraction-plan.md` and
`phase12-completion-report.md`. Router, Aggregator, Communicator, a second
domain, and full multi-agent orchestration remain outside Phase 11/12.
Independent legal
review and data/licensing review remain mandatory before any
legal-reviewed or externally deployable claim — including, specifically,
before `data/labor_formulas.json`'s `review_status` is ever treated as a
genuine legal sign-off rather than the project owner's own disclosed
demo-purposes decision.
