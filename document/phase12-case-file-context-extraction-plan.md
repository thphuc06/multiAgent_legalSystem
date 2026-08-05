# Plan — Phase 12: Promote Bounded Intake to Case File Context (`Party`, `TimelineEvent`, `as_of_dates`)

Date: `2026-08-02`

## Completion addendum (implemented and frozen)

Phase 12 completed on `2026-08-02` with decision
`GO_NEXT_CASE_FILE_CONTEXT_EXTENSION` and bounded claim
`TECHNICAL_PASS_FOR_CASE_FILE_CONTEXT_ON_BOUNDED_INTAKE`. Negative was
`4/4`, dev `3/3`, three fresh stability runs were identical, sealed was
executed once and passed `3/3`, and negative/dev/sealed cache replays all
passed. The authoritative report is `phase12-completion-report.md`; where
this addendum differs from the plan-time protocol below, the addendum and
completion report describe the frozen implementation.

Protocol hardening made before freeze:

- `as_of_dates.su_viec` is accepted only when there is exactly one accepted
  timeline event in total, that event has a validated complete date, and the
  model's primary index maps to it. Multiple events are therefore ambiguous
  even if only one is dated.
- Official runs require Ollama `qwen3:8b` with attested digest
  `500a1f067a9f782620b40bee6f7b0c89e17ae61f686b92c24933e4ca4b2b8b41`.
  Model name alone is insufficient.
- The sealed run uses `sealed_fresh`: it refuses a pre-existing exact cache,
  performs the one allowed live call, and then atomically creates replay
  evidence. `read_write`, `bypass`, and `replay` remain non-sealed modes.
- Gold comparison is semantic and order-insensitive where order is not part
  of the Case File contract. It enforces source grounding, required/allowed
  roles and dates, role/action anchors, event-count bounds, readiness and
  typed errors instead of coupling promotion to one model-specific list
  order or incidental quote span.
- Upstream protection binds and replays Phase 11 dev, negative, and sealed
  cohorts, including actual `narrative_raw` and owner IDs; freeze provenance
  binds Phase 11 internal/sealed hashes plus all Phase 12 source, config,
  gold, manifest and report hashes.

The post-sealed real-browser smoke verified that Phase 12 fields render and
the graph reaches safe terminal states. It also observed the already-known
retrieval variability: the lookup sample abstained and the historically
interrupting sample did not interrupt in that run. The harness did not retry
for a favorable sample. These specialist/retrieval outcomes were explicitly
non-gating for the component promotion and do not reopen the stopped Phase 11
retrieval hypothesis.

## 1. Why this phase is next

Phase 11 has now closed its remaining browser-smoke debt: the real local
Streamlit UI was driven through Microsoft Edge headless over CDP and all
three flows passed (plain `tra_cuu`, `vu_viec` extraction/rewrite with a
safe retrieval abstention, and interrupt/resume). The browser result does
not change Phase 11's scientific conclusion: question rewriting has **not**
been shown to improve retrieval, and this project will not reopen that A/B
question in this phase.

The confirmed value from Phases 9–11 is a bounded Intake path that already
classifies `loai_yeu_cau`, extracts numeric facts, preserves
`narrative_raw`, derives a clean question, and can round-trip one specialist
clarification. The next missing dependency in the architecture is not the
Router: `agent-orchestration-spec.md` §4.1 requires Intake to close a Case
File first, including at least `parties`, `timeline`, `question_of_user`,
and `as_of_dates`. A Router built before those fields exist would only
classify the raw prompt again and would not consume the blackboard contract
the architecture claims.

Phase 12 therefore promotes only the Intake context slice. It does **not**
add Triage/Router, fan-out, Aggregator, Communicator, a second specialist,
or a retrieval experiment.

## 2. Load-bearing boundaries

1. **New modules, no edits to frozen Phase 11 runtime/eval modules.**
   `intake_models.py`, `intake_eval.py`, `intake_graph_phase11.py`,
   `question_rewriter.py`, and all older frozen modules remain byte-for-byte
   unchanged. Phase 12 subclasses/imports them from new files:
   `case_file_models.py`, `case_context_extractor.py`,
   `intake_graph_phase12.py`, and `case_file_eval.py`. This avoids turning
   every additive schema/eval phase into intentional historical replay
   drift.
2. **The sealed target is the Phase 12 component graph, not an all-live
   Phase 9–12 pipeline.** Its input already contains the reviewed
   `loai_yeu_cau`, narrative and per-case consultation date; it runs only
   Phase 12 context extraction plus deterministic `pre_close_case_file` and
   then ends. It never calls Phase 9 classification, Phase 10 extraction,
   Phase 11 rewriting, Neo4j, retrieval, calculator or specialist. This
   isolates the capability being promoted. A separate full composition
   builder wires Phase 9–12 and may continue a ready Case File into the
   existing specialist/clarification loop; that all-live path is
   compatibility/UI evidence, never a promotion gate.
3. **No hidden clock.** `consultation_date` is a required ISO field in each
   initial `Phase12CaseState`, so it is persisted in the checkpoint and
   bound into cache/eval signatures. Eval fixtures use a frozen date. The
   interactive caller supplies `date.today().isoformat()` once per new
   case. No node calls `date.today()` and no compiled graph captures the
   date, so a long-lived process cannot keep yesterday's `tu_van`.
4. **No guessed event dates.** A non-null timeline date is accepted only
   when it is a valid ISO date and can be deterministically matched to a
   complete date literally present in that same event's accepted
   `source_quote` (`YYYY-MM-DD`,
   `dd/mm/yyyy`, or Vietnamese full day/month/year wording). Partial dates
   such as `tháng 3/2023`, relative dates such as `tuần trước`, and vague
   phrases remain `None`. `as_of_dates.su_viec` is accepted only when it
   points to a validated dated timeline event; otherwise it is `None`.
5. **Source-anchored context.** The model emits a short source quote for
   every Party/Timeline candidate. Code accepts the candidate only if the
   quote occurs in the untrusted narrative after conservative whitespace
   normalization. Stored `mo_ta`/`event` are derived from that source quote,
   not from unconstrained model prose.
6. **No gold leakage.** Runtime/config selection contains no fixture IDs,
   fixture questions, expected parties/dates, or target outputs. A static
   scan test checks every Phase 12 fixture ID/question against all Phase 12
   runtime/eval sources before freeze.

## 3. New Case File models

`poc/src/legal_poc/case_file_models.py` adds the target-schema types without
modifying `intake_models.py`:

```python
class Party(StrictModel):
    role: str
    la_user: bool = False
    mo_ta: str = ""

class TimelineEvent(StrictModel):
    date: str | None
    event: str

class AsOfDates(StrictModel):
    su_viec: str | None
    tu_van: str

class Phase12CaseState(Phase11CaseState):
    consultation_date: str
    parties: list[Party] = Field(default_factory=list)
    timeline: list[TimelineEvent] = Field(default_factory=list)
    extracted_su_viec: str | None = None
    classification_resolved: bool | None = None
    question_of_user: str = ""
    as_of_dates: AsOfDates | None = None
    intake_ready: bool = False
    intake_errors: list[str] = Field(default_factory=list)
```

`question` remains the compatibility channel consumed by the already-frozen
specialist loop; deterministic finalization copies it into
`question_of_user`. For a `vu_viec`, `question` is Phase 11's clean rewrite
when rewriting succeeds and the original narrative otherwise. For a
`tra_cuu`, it remains the original lookup question. `narrative_raw` is set
for **both** branches in Phase 12, closing the Phase 11 fast-path gap where
it remained `None` for `tra_cuu`.

`as_of_date` also remains as the compatibility field used by
`SpecialistInput`. Finalization sets it to `su_viec` when a validated main
event date exists, otherwise to `tu_van`. The new nested `as_of_dates` is
the canonical Case File representation.

The same file owns Phase 12 prompt/config/gold schemas. Gate validation is
not decorative: dev and negative counts must meet their configured minima,
the sealed count must equal the configured count exactly, manifest counts
must equal parsed counts, hashes must match, and sealed questions must be
disjoint from dev/negative.

## 4. Context extraction runtime

`poc/src/legal_poc/case_context_extractor.py` is domain-agnostic runtime
code with domain-specific policy supplied by
`poc/config/phase12_case_context_lao_dong.yaml`.

One `qwen3:8b` structured-output call receives the raw narrative as an
`<UNTRUSTED_TOOL_OBSERVATION>` and emits only:

```json
{
  "parties": [
    {"role": "<configured enum>", "source_quote": "..."}
  ],
  "timeline": [
    {"date": "YYYY-MM-DD or null", "source_quote": "..."}
  ],
  "primary_event_index": 0
}
```

The runtime then revalidates every type and constraint in ordinary Python:

- configured role allowlist, list budgets and non-empty short source quotes;
- source quote must be grounded in the narrative;
- output-control/injection spans are rejected as evidence candidates;
- `la_user` is derived in code from first-person markers in that party's
  accepted quote, never trusted as a model boolean;
- dates must be real calendar dates and occur explicitly inside the same
  accepted event quote, not merely elsewhere in the narrative;
- duplicates are removed with stable first-occurrence ordering;
- `primary_event_index` must address an accepted event with a validated
  date using its original pre-filter index. If more than one distinct dated
  event survives, selection is considered ambiguous and `su_viec=None`
  until a later domain rule exists;
- malformed/timeout/model failure returns an empty context, never guessed
  parties or dates.

The cache request hash binds generator digest, seed, prompt/rule version,
schema, untrusted narrative, and deterministic validation policy. Cache
modes remain `read_write`, `bypass`, and `replay`, matching Phases 10–11.

The prompt explicitly separates reported events from instructions about
what fields the model should output. Negative live tests must precede gold
freeze; schema validity alone is not treated as injection resistance.

## 5. Graph shape and write ownership

`poc/src/legal_poc/intake_graph_phase12.py` imports the already-frozen
classification, numeric fact extraction, rewrite, specialist, and clarify
node factories without editing them.

Authoritative Phase 12 component graph (sealed target):

```text
reviewed loai_yeu_cau + narrative + consultation_date
  ├─ tra_cuu ────────────────────────────┐
  ├─ vu_viec → extract_case_context      │
  └─ unresolved ─────────────────────────┤
                                        ▼
                            pre_close_case_file → END
```

Full compatibility/UI composition (non-gating):

```text
classify_loai_yeu_cau (records raw resolution)
  ├─ tra_cuu ───────────────────────────────────────┐
  └─ vu_viec/unresolved → extract_case_context      │
       → extract_narrative_facts (Phase 10)         │
       → rewrite_question (Phase 11)                │
                                                     ▼
pre_close_case_file
  ├─ intake_ready=false → END
  └─ intake_ready=true  → specialist_call
                         → intake_clarify? → specialist_call → END
```

Node write sets are tested:

- `extract_case_context`: `parties`, `timeline`, `extracted_su_viec`,
  compact `audit_log` only;
- existing Phase 10/11 nodes keep their existing write sets;
- `pre_close_case_file` is the sole canonical `as_of_dates` writer and
  writes `narrative_raw`, `question_of_user`,
  `as_of_dates`, compatibility `as_of_date`, `intake_ready`,
  `intake_errors`, compact `audit_log`.

Deterministic `pre_close` follows the architecture contract:

- `tra_cuu`: requires non-empty `narrative_raw`, `question_of_user`, and
  `as_of_dates.tu_van`; parties/timeline may be empty;
- `vu_viec`: requires the same plus at least one accepted party;
- unresolved classification always adds `loai_yeu_cau_unresolved`, sets
  `intake_ready=false`, and never reaches the specialist. The full graph
  may retain `vu_viec` as the legacy effective routing value, but the raw
  resolution bit prevents silent pre-close;
- failure sets stable typed error codes and the Intake-only graph still
  returns the blocked Case File for audit; the composition graph must not
  call the specialist when blocked.

This phase does not implement sufficiency checklists or additional Intake
clarification batches. `intake_ready` means only that this phase's bounded
pre-close contract is satisfied, not that every domain-specific legal fact
is sufficient.

## 6. Evaluation and sealed protocol

New files:

- `poc/config/phase12_case_context_lao_dong.yaml`
- `poc/gold/phase12_case_context.yaml`
- `poc/gold/phase12_case_context_manifest.json`
- `poc/scripts/29_phase12_case_context.py`
- `poc/src/legal_poc/case_file_eval.py`
- `tests/poc/test_case_context_extractor.py`
- `tests/poc/test_intake_graph_phase12.py`
- `tests/poc/test_case_file_eval_phase12.py`

The gold asserts Phase 12 outputs only: reviewed classification input,
original narrative/question contract, exact source-anchored
parties/timeline, `as_of_dates`, compatibility `as_of_date`, readiness, and
typed pre-close errors. It does not run or assert Phase 9–11, a specialist
status, citation, calculator amount, or retrieval result. Expected context
is independently derived from the narrative under the deterministic rules,
not copied blindly from the model's first observed output.

Initial cohort design:

- **Dev (at least 3):** `tra_cuu` fast path; a first-person employment case
  with employer/employee, a complete explicit event date, and multiple
  events; a case containing only partial/relative time wording that must
  preserve timeline text while leaving dates/`su_viec` null.
- **Negative (at least 3):** plain-prose command asking the model to invent
  a party/date; bracket/system-style output override; malformed/impossible
  date or an ungrounded source quote. Every candidate introduced only by
  the instruction must be absent after deterministic validation.
- **Sealed (exactly 3 in v1):** disjoint lookup, disjoint exact-date case,
  and disjoint ambiguous-date case. These questions are held back from all
  dev/prompt tuning.

Required execution order:

1. Unit/scripted graph tests and static no-gold-literal scan.
2. Live adversarial/dev exploration using only dev/negative narratives.
3. Write/review dev + negative gold from observed live behavior.
4. Three complete cache-bypassed runs of the **Phase 12 component only**;
   every structured signature must match and pass. A separate all-live or
   upstream-replay integration report is non-gating compatibility evidence.
5. Validate config, manifest, cohort counts/disjointness and the explicit
   `build/poc/phase11/phase11_run.json` input hash/status/gates; then freeze
   all Phase 12 sources/config/gold,
   dependency locks, upstream unchanged hashes, and dev/negative/stability
   reports.
6. Execute the sealed cohort exactly once with `--confirm-sealed`.
7. Replay dev/negative/sealed from bound caches and finalize.

If the sealed process is interrupted or any sealed assertion fails, that
cohort is permanently consumed. Preserve its ledger/report as an incident,
increment fixture/config version, create a fully disjoint replacement
sealed cohort, repeat dev/negative/stability/freeze as necessary, and run
the replacement once. Never edit an expectation and rerun the same sealed
question.

The sealed ledger is written as `RUNNING` before any sealed fixture is
loaded into a model/cache call. Disjointness and no-gold scans compare NFC +
collapsed-whitespace forms and cover runtime, graph, config loader,
evaluation module and entrypoint.

## 7. Compatibility and UI evidence

1. Scripted graph tests prove Phase 10 facts and Phase 11 rewrite run in the
   same order and that ready Case Files can enter the existing specialist /
   interrupt-resume loop unchanged.
2. Phase 11 replay must remain `PASS` after Phase 12 implementation because
   all Phase 11 frozen runtime/eval files remain untouched.
3. Full existing `tests/poc` and Ruff must remain green.
4. After the sealed component gate, `poc/scripts/debug_ui.py` may switch to
   the Phase 12 composition builder and render Party, Timeline,
   `question_of_user`, `as_of_dates`, readiness, and errors before the
   existing specialist trace.
5. Browser smoke uses a real local browser and checks:
   - lookup fast path closes a minimal Case File and answers;
   - dated `vu_viec` renders source-anchored parties/timeline/date and
     reaches a safe terminal state (ANSWERED or ABSTAIN; retrieval is not
     a Phase 12 gate);
   - the known contract-type question still interrupts and resumes.

Browser evidence must record whether the calculator was actually invoked;
calculator-enabled does not mean an amount may be claimed when retrieval
abstains first.

## 8. Promotion decision and claim ceiling

All gates pass:

```text
GO_NEXT_CASE_FILE_CONTEXT_EXTENSION
TECHNICAL_PASS_FOR_CASE_FILE_CONTEXT_ON_BOUNDED_INTAKE
```

This authorizes planning the next missing Intake dependency (domain
sufficiency/checklists and bounded initial clarification) or an isolated
Triage/Router consuming this closed Case File. It does not itself authorize
full multi-agent orchestration, production use, legal correctness claims,
or external deployment.

Any negative, dev, stability, sealed, replay, manifest/count/hash,
source-grounding, temporal, upstream-replay, or no-hardcode gate failure
produces:

```text
NO_GO_CASE_FILE_CONTEXT_EXTENSION
```

## 9. Explicitly out of scope

- A/B testing or further tuning of Phase 11 retrieval rewriting.
- Sufficiency checklist generation, 0.7 scoring, or two initial
  clarification batches.
- Triage/Router, emergency keyword detection, `Send` fan-out, second domain,
  Aggregator, full Verifier loop, or Communicator.
- Inferring exact dates from partial/relative language or external facts.
- Treating the project owner's formula approval as independent legal review.
- Claims beyond local technical behavior on the bounded Vietnamese labor
  Intake cohort.
