# Phase 8 Completion Report — Bounded Intake/`intake_clarify` Loop

Date: `2026-07-31`

Machine decision: `GO_NEXT_FREE_TEXT_FACT_MAPPING`

Claim ceiling: `TECHNICAL_PASS_FOR_BOUNDED_INTAKE_CLARIFY_LOOP`

Independent legal sign-off: `false`

Full multi-agent authorized: `false`

## 1. Outcome

Phase 8 closes the round-trip Phase 7.8 deliberately left open: a real pause
for a fact the specialist doesn't know, a real answer, a real re-invocation.
This is the **first compiled LangGraph graph in the project** — everything
through Phase 7.8 was isolated Python modules tested standalone, with no
`interrupt()`, no checkpointer, no compiled graph.

| Gate | Result |
|---|---:|
| Negative (deterministic safety), 4 fixtures | PASS, `1.0000` |
| Dev, 6 fixtures | PASS, `1.0000` |
| Fresh-inference stability (3× cache-bypassed) | PASS, `1.0` |
| Sealed, 4 fixtures | PASS, `1.0000` |
| Sealed replay (determinism) | PASS |

```text
GO_NEXT_FREE_TEXT_FACT_MAPPING
```

Unlike Phase 7.8 (which failed its first sealed attempt and required a
diagnosed fix plus a new cohort), Phase 8 passed cleanly on the first sealed
execution — all 14 gold fixtures (dev+negative+sealed combined) passed on
their first live run during authoring, with no retuning needed.

This does not authorize free-text-to-fact-value mapping (still harness/gold
supplied as the exact token — §5), `vụ_việc` mode, a second domain,
Aggregator, Communicator, Router, or full multi-agent orchestration.

## 2. What was implemented

- **`intake_models.py`**: `IntakeCaseState` — a narrow, strict subset of the
  target `CaseFile` (`agent-orchestration-spec.md` §2): `case_id`, `question`,
  `domain`, `as_of_date`, `facts`, `clarify_rounds` (capped `0..1`),
  `latest_output` (plain dict, not the raw `SpecialistOutput` object — see
  §4), `audit_log` (append-only, `operator.add`, matching the target
  `CaseFile.audit_log` reducer convention). Also `Phase8Config`,
  `Phase8GoldFixture`, `Phase8GoldFixtureSet` for the eval harness.
- **`intake_graph.py`**: the first compiled `StateGraph` —
  `specialist_call → gather → (conditional) → intake_clarify → specialist_call
  → END`. `specialist_call` wraps the real, unmodified Phase 7.7/7.8
  `SpecialistRuntime.invoke()`. `gather` is pure code (no LLM): routes to
  `intake_clarify` only when `open_question` is present and
  `clarify_rounds < 1`. `intake_clarify` contains nothing but payload
  construction before its single `interrupt()` call, per
  `agent-orchestration-spec.md` §3's re-execution-on-resume rule.
- **`intake_eval.py`**: freeze/sealed/replay/finalize orchestration for this
  phase's own gold cohort, writing to `build/poc/phase8/`.
- **`poc/scripts/23_phase8_intake_clarify.py`**: entrypoint mirroring scripts
  21/22.
- **`poc/config/phase8_intake_clarify.yaml`**, **`poc/gold/phase8_intake_clarify.yaml`**
  (+ manifest): 14 fixtures (dev 6 / negative 4 / sealed 4).
- **`tests/poc/test_intake_graph.py`**: 5 unit tests — no-pause single-shot
  routing, pause-then-resume routing, clarify-round-cap enforcement (scripted
  runtime, no Neo4j/Ollama needed), and two static contracts (exactly one
  `interrupt` call site in this phase's module; nothing but pure payload
  construction precedes it).

## 3. Scope, confirmed before implementation

Per explicit agreement before coding (a design fork surfaced and resolved,
matching the project's established practice of asking rather than assuming):
this phase builds only the smallest loop that proves the mechanism, not the
full Intake agent from `agent-orchestration-spec.md` §4.1. Explicitly
deferred: `loai_yeu_cau` classification, narrative parsing, `parties`,
`timeline`, `sufficiency_score`, Router, Aggregator, Communicator, and —
critically — mapping a real user's free-text clarification answer to the
catalog's closed `fact_values` set. The resume value in every fixture here is
still the exact internal token (e.g. `"khong_xac_dinh_thoi_han"`), not
natural-language text a real person would type — the same "harness supplies
what a not-yet-built upstream component would eventually supply" pattern
already used for `domain`/`as_of_date` in Phase 7.5–7.8.

## 4. A real design finding during implementation: don't store custom Pydantic objects in graph state

The first implementation stored `latest_output: SpecialistOutput | None`
directly. Running it against `InMemorySaver` produced a real warning:

```text
Deserializing unregistered type legal_poc.specialist_models.SpecialistOutput
from checkpoint. This will be blocked in a future version.
```

Fixed by storing `latest_output: dict[str, Any] | None`
(`SpecialistOutput.model_dump(mode="json")`) instead — the state channel now
only ever carries plain JSON-serializable data, which is both the safer and
the more future-proof choice regardless of which checkpointer backend is
used. Found by running the code and reading the real warning, not by
anticipating it in the plan.

## 5. Real, live-confirmed end-to-end proof (not just unit tests)

Before authoring any gold fixture, the core mechanism was proven against the
real pipeline (real Neo4j, real `qwen3:8b`, real compiled graph):

1. A `THIEU_FACT`-triggering question genuinely paused at `intake_clarify`
   with the correct `OpenQuestion` payload.
2. **The Python process was closed and a brand-new process (new
   `SpecialistRuntime`, new `SqliteSaver` connection) resumed the same
   `thread_id`** — proving the checkpoint really persists across process
   boundaries, not just within one process's memory. This is the actual
   point of choosing `SqliteSaver` over `MemorySaver`; it was demonstrated,
   not assumed.
3. Resuming with the real fact value re-invoked the real specialist and
   produced a clean `DU` with the correct citation.
4. A no-catalog-match question completed in a single `invoke()` call, never
   pausing.

`langgraph-checkpoint-sqlite` was not yet a declared dependency; version
`3.1.1` was confirmed via PyPI (compatible with the installed
`langgraph-checkpoint==4.1.1`) before pinning it in `poc/locks/phase7_5.in`
and resyncing `.venv-phase7-5` — not guessed.

## 6. Gold cohort design

All 14 fixtures reuse questions already live-confirmed correct in Phase
7.7/7.8 (same unchanged specialist), now driven through the new graph layer
instead of calling the specialist directly — appropriate since this phase
tests orchestration mechanics, not new legal content. Every fixture passed on
its first live run during authoring (no retuning needed):

- **dev (6)**: two distinct pause→resume round trips (different questions,
  different resume values), one "fact already known from the start never
  pauses" case, three no-catalog-match single-shot controls.
- **negative (4)**: an out-of-set resume value is treated as missing and the
  clarify-round cap correctly prevents a second pause (tested with the real
  engine, not scripted); three reused Phase 7.5/7.7/7.8 upstream-abstain
  fixtures (numeric gate, prompt injection, cross-domain) confirming none of
  them ever pauses the graph.
- **sealed (4)**: one new pause→resume round trip plus three new
  no-catalog-match controls, disjoint by question from dev/negative.

## 7. Test evidence

- `tests/poc/test_intake_graph.py`: 5/5 passing.
- Full `tests/poc` suite (excluding the pre-existing, unrelated `psutil`
  gap in `test_retrieval_agent_eval.py`): all green.
- Ruff over all new/modified files: PASS.
- Real Neo4j (`legal-poc-neo4j`), real BGE-M3, real `qwen3:8b`, and a real
  compiled LangGraph graph exercised throughout — no mocked pipeline in any
  integration cohort or the sealed run (only the fast unit tests in §2 use a
  scripted runtime, matching the same unit/integration split every prior
  phase has used).

## 8. Frozen contracts

| Contract | SHA-256 |
|---|---|
| Phase 8 config | `080cc1fb9b7974ea7ccbda29838d4646b25c68d4248c5410df500f2b3f423d22` |
| Phase 8 gold | `5e89e67c5268f02bb4f24926e9dbaca51b2cbcac07d264263d400a4bd58053af` |
| Freeze hash | `e012f8d7679944cf2cd4ee84caa8957ed475144685f881a18b18c8376c199914` |
| Sealed report hash | `8d7997e2225832bc8c75b154ebc923d333646e8b575bf2ead648520dda19dadb` |
| Sealed replay | `PASS` (`0d3649395b41ff362251611f36a574bf9282d40cde5c9039039a56b7b458d0ff` both sides) |
| Final run hash | `670dcc46c9d4a1b44d4801932ebaa4edeca54c325219eb68766b0ad861946520` |

Sealed execution ledger: exactly one execution, `sealed_used_for_tuning=false`,
`state=COMPLETED`. No prompt, threshold, fixture, or expected value was
changed after the sealed result.

## 9. Authoritative artefacts

Implementation: `poc/src/legal_poc/intake_models.py`, `intake_graph.py`,
`intake_eval.py`; `poc/scripts/23_phase8_intake_clarify.py`;
`poc/config/phase8_intake_clarify.yaml`;
`poc/gold/phase8_intake_clarify.yaml` (+ manifest);
`tests/poc/test_intake_graph.py`.

Generated records: `build/poc/phase8/{negative,dev,sealed}_report.json`,
`fresh_stability_report.json`, `dev_freeze.json`, `sealed_state.json`,
`phase8_run.json`.

New dependency: `langgraph-checkpoint-sqlite==3.1.1` added to
`poc/locks/phase7_5.in`/`.lock` (version confirmed via PyPI before pinning).

## 10. Next allowed work

Per this phase's own machine decision: mapping a real user's free-text
clarification answer to the catalog's closed `fact_values` set (the next
smallest gap before a real human can actually type an answer). After that,
full Intake (`loai_yeu_cau` classification, sufficiency checklists, Router,
Aggregator, Communicator) remains gated behind either `vụ_việc`-mode data
(reviewed labor formulas) or a second domain specialist's own data
dependency — both external data-collection blockers, not code. Independent
legal review and data/licensing review remain mandatory before any
legal-reviewed or externally deployable claim.
