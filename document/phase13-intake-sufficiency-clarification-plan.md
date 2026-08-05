# Phase 13 Plan — Bounded Labor Intake Sufficiency + Initial Clarification

Date: `2026-08-02`

Status: `PLANNED — NOT IMPLEMENTED`

Entry decision: Phase 12 is
`TECHNICAL_PASS_FOR_CASE_FILE_CONTEXT_ON_BOUNDED_INTAKE`, machine decision
`GO_NEXT_CASE_FILE_CONTEXT_EXTENSION` (`phase12-completion-report.md` §1,
§7).

Target claim ceiling:
`TECHNICAL_PASS_FOR_BOUNDED_LABOR_INTAKE_SUFFICIENCY`

Independent legal sign-off: `false`

## 1. Why this phase is next

Phase 12 closes the structural Case File contract: a request has a preserved
narrative, user question, source-anchored parties/timeline, consultation and
event dates, typed pre-close errors, and a fail-closed readiness bit. That
readiness intentionally means only “structurally safe to continue”; it does
not mean Intake knows the facts that change the legal branch.

The remaining Intake dependency in `agent-orchestration-spec.md` §4.1 is a
domain checklist that decides which missing facts are worth asking, reports a
deterministic sufficiency score, asks at most two initial batches, and closes
with explicit gaps/assumptions when the user does not know. Phase 8/8.5 already
proves one specialist-originated free-text clarification round, but that loop
runs after retrieval/specialist and is not the initial Intake process.

Phase 13 therefore completes a bounded labor-only sufficiency slice before a
full Router exists. It does not reopen the Phase 10/11 retrieval hypothesis,
does not add fan-out, and does not claim that the initial checklist covers all
Vietnamese labor-law cases.

## 2. Recorded design decisions and load-bearing boundaries

1. **Labor-only input contract, not a hidden Router.** The authoritative
   component receives `intake_domain_hint="lao_dong"`. The real UI may supply
   that hint because labor is still the only mounted specialist. Phase 14 will
   replace this harness/reviewed hint with an isolated multi-label Triage
   output. Phase 13 must not pretend to have implemented domain routing.
2. **New modules only; Phase 12 remains frozen.** Do not edit
   `case_file_models.py`, `case_context_extractor.py`,
   `intake_graph_phase12.py`, `case_file_eval.py`, their Phase 12 config/gold,
   or Phase 12 tests. Phase 13 subclasses/imports the frozen types and nodes.
3. **Component promotion remains isolated.** The sealed target starts from a
   reviewed Phase 12-closed state and runs only checklist selection, bounded
   checklist-fact extraction, sufficiency assessment and initial
   clarification. It never calls Neo4j, retrieval, specialist, calculator,
   Aggregator or Communicator. A separate all-live composition is non-gating
   compatibility/UI evidence.
4. **Two clarification counters, no frozen-field rewrite.** New
   `initial_clarify_rounds` is capped at `2`. The inherited
   `clarify_rounds` remains the Phase 8/8.5 specialist-originated cap of `1`.
   The observable total is their sum and can never exceed `3`.
5. **LLM interprets; code owns policy.** A schema-constrained model may select
   an allowed labor checklist, extract a closed fact value from grounded
   narrative text, and map a free-text answer to an allowed value. It may not
   invent checklist IDs, decide weights, write questions, decide whether a
   fact is legally branch-changing, calculate the score, reorder priority, or
   lift any batch/round limit.
6. **Questions are reviewed configuration, not generated prose.** Every
   question and `vi_sao_hoi` comes byte-for-byte from the frozen checklist.
   The model cannot author a new question at runtime.
7. **Sufficiency and route-readiness are different.** After the two-batch cap,
   a structurally valid case may continue as `EXHAUSTED_WITH_GAPS`; missing
   facts and assumptions must remain visible to downstream specialists. Only
   unresolved checklist selection or an existing Phase 12 structural error
   blocks routing.
8. **No model upgrade inside this phase.** Official runs use local Ollama
   `qwen3:8b`, digest
   `500a1f067a9f782620b40bee6f7b0c89e17ae61f686b92c24933e4ca4b2b8b41`.
   DeepSeek may be compared later as a separately versioned experiment; it
   cannot produce or replace the official Phase 13 freeze.

## 3. WP0 — reviewed sufficiency-checklist artifact

No prompt, gold fixture or scoring code is frozen until the checklist exists
independently of evaluation examples.

New reviewed artifact:

`poc/config/sufficiency_checklists_lao_dong.v1.yaml`

Minimum schema:

```yaml
schema_version: "1.0"
catalog_version: "2026-08-02.1"
domain: "lao_dong"
review_method: "..."
independent_legal_signoff: false
checklists:
  - checklist_id: "<closed snake_case id>"
    issue_description: "<description used by the closed-set selector>"
    scope_note: "<what this checklist does and does not cover>"
    items:
      - fact_key: "<closed snake_case key>"
        value_type: "categorical|boolean|integer|number"
        allowed_values: ["<required for categorical/boolean>"]
        weight: 1
        blocking: true
        askable: true
        priority: 10
        cau_hoi: "<reviewed user-facing question>"
        vi_sao_hoi: "<reviewed reason, no generated legal conclusion>"
        owner_ids: ["<real Dieu/Khoan/Diem owner id>"]
        provenance: "<source and review record>"
        review_status: "approved"
```

The first catalog is explicitly bounded to labor termination/benefit issues
already supported by the repository. Candidate profiles are:

- notice period / unilateral termination;
- severance allowance;
- job-loss allowance.

Existing reviewed inputs may be reused, with their hashes bound:

- `phase7_8_fact_branches_lao_dong.yaml` for contract-type branch values and
  reviewed questions;
- `phase10_narrative_fact_extraction_lao_dong.yaml` for work-duration, wage,
  unemployment-insurance and prior-payment numeric facts;
- the approved Phase 7.9 formula routes for which numeric inputs are required.

WP0 must separately review facts that are not yet in those artifacts, such as
who terminated the relationship, the legal form/reason of termination,
whether a written notice exists, and any protected status that actually
changes the selected bounded branch. An item is admitted only when its
`owner_ids` resolve in the frozen graph and a reviewer records why alternate
values can change the result. Fixture questions/answers must never be used as
checklist content.

If this project-owner/Codex-assisted review is completed but no independent
lawyer reviews it, the catalog remains suitable only for a technical PoC; its
`independent_legal_signoff` stays `false`.

Configuration validation must reject:

- duplicate checklist IDs or fact keys with conflicting metadata;
- a categorical/boolean item without a closed value set;
- non-positive weights, invalid priority or an empty question/reason;
- an askable item without provenance/owner IDs;
- an owner ID that does not exist in the bound graph artifact;
- a checklist with no items or total weight zero.

When several selected checklists reuse a fact key, the fact contract must be
byte-identical across them; otherwise catalog loading fails. Scoring operates
on the deduplicated union of items.

## 4. Phase 13 state and contracts

New additive models live in `poc/src/legal_poc/sufficiency_models.py`:

```python
SufficiencyStatus = Literal[
    "PENDING",
    "NOT_APPLICABLE_TRA_CUU",
    "SUFFICIENT",
    "EXHAUSTED_WITH_GAPS",
    "BLOCKED_CHECKLIST_UNRESOLVED",
]

FactResolution = Literal["known", "explicit_unknown"]
FactOrigin = Literal["upstream", "narrative", "user_answer"]

class IntakeFactEvidence(StrictModel):
    fact_key: str
    value: str | bool | int | float | None
    resolution: FactResolution
    origin: FactOrigin
    source_quote: str | None = None

class InitialQuestion(StrictModel):
    fact_key: str
    cau_hoi: str
    vi_sao_hoi: str
    allowed_values: list[str]

class Phase13CaseState(Phase12CaseState):
    intake_domain_hint: Literal["lao_dong"]
    selected_checklist_ids: list[str] = Field(default_factory=list)
    fact_evidence: dict[str, IntakeFactEvidence] = Field(default_factory=dict)
    asked_initial_fact_keys: list[str] = Field(default_factory=list)
    pending_initial_questions: list[InitialQuestion] = Field(default_factory=list)
    initial_clarify_rounds: int = Field(default=0, ge=0, le=2)
    sufficiency_score: dict[str, float] = Field(default_factory=dict)
    sufficiency_status: SufficiencyStatus = "PENDING"
    missing_decisive_facts: list[str] = Field(default_factory=list)
    explicit_unknown_facts: list[str] = Field(default_factory=list)
    intake_assumptions: list[str] = Field(default_factory=list)
    sufficiency_warnings: list[str] = Field(default_factory=list)
```

`facts` inherited from Phase 10/12 remains the compatibility map consumed by
the specialist. Phase 13 writes a validated known value to both `facts` and
`fact_evidence`; metadata is never placed in the legacy map. A fact explicitly
answered “không biết” stays absent from `facts` and appears in
`fact_evidence` with `resolution="explicit_unknown"`.

No user answer, model output, raw prompt or checklist prose is appended to
`audit_log`. Audit records only IDs, hashes, counts, score/status, round
number and mapping verdicts.

## 5. Bounded LLM runtime

`poc/src/legal_poc/sufficiency_runtime.py` owns three constrained operations.

### 5.1 Labor checklist selection

For `vu_viec` only, one structured call receives the bounded catalog IDs and
descriptions plus `question_of_user` and a short narrative. It returns:

```json
{"checklist_ids": ["<allowed id>"], "resolved": true}
```

Code requires every ID to belong to the catalog, enforces a configured list
budget, deduplicates IDs in stable catalog order, and treats empty/invalid or
model-failure output as unresolved. This is an issue-profile selector inside
the already fixed labor domain, not the Phase 14 multi-domain Router.

### 5.2 Source-grounded checklist-fact extraction

One structured call receives only the selected categorical/boolean fact
contracts and the untrusted narrative. It emits candidates:

```json
{
  "facts": [
    {"fact_key": "...", "value": "<closed value>", "source_quote": "..."}
  ]
}
```

Code accepts a candidate only when:

- `fact_key` is applicable to a selected checklist;
- value is in that fact's closed set;
- the shortest accepted `source_quote` is a contiguous grounded narrative
  span after conservative whitespace normalization;
- the span describes a reported fact rather than an instruction about what
  the field/output should contain;
- it does not conflict with a higher-trust upstream fact.

Phase 10 numeric facts enter as `origin="upstream"`; Phase 13 does not
recalculate them. A conflicting model candidate is rejected and recorded as
a warning, never used to overwrite upstream state.

### 5.3 Batch free-text answer mapping

After each interrupt, at most one structured call maps the returned answer
object to the per-question closed values. The dynamic schema contains only
the pending fact keys and each fact's own enum plus `null`. Code rechecks all
keys and values independently. If every answer in a batch is a deterministic
unknown marker, the mapping call is skipped entirely.

Common normalized answers such as “không biết”, “không rõ”, or “chưa có
thông tin” are deterministically marked `explicit_unknown` without a model
call for that item. An unclear, malformed, injected, out-of-enum or failed
mapping is also stored as explicit unknown; it never becomes a guessed value
and is not asked again in the same case.

### 5.4 Attestation, cache and budgets

Official runtime attestation requires the Phase 13 config model/digest. Cache
request hashes bind model digest, seed, prompt/rule/catalog versions, dynamic
schema, selected checklist IDs and normalized untrusted input.

Maximum new Phase 13 model calls for one `vu_viec` are:

- one checklist-selection call;
- one narrative checklist-fact call;
- at most one answer-mapping call per initial batch, therefore two.

Maximum total: `4`. A `tra_cuu` makes zero Phase 13 model calls and cannot
interrupt. Any overflow fails closed with a typed status/warning.

## 6. Deterministic sufficiency and question policy

For the deduplicated union of applicable checklist items:

```text
score = sum(weight for known facts) / sum(weight for all applicable facts)
```

The initial threshold is config-owned `0.70`, matching the architecture spec.
The case is `SUFFICIENT` only when both conditions hold:

1. `score >= 0.70`; and
2. no `blocking=true` item remains missing.

Unknown and missing facts contribute zero. Explicit unknown is different from
missing only for UX/control flow: it is disclosed and never re-asked.

Question candidates are items that are applicable, askable, not known, not
explicitly unknown and not already asked. Code sorts them by:

```text
blocking first → priority ascending → checklist order → fact_key
```

It selects at most `3` per batch. No random ordering and no LLM ranking is
allowed.

Closure rules:

- `tra_cuu` → `NOT_APPLICABLE_TRA_CUU`, empty score/questions, zero new model
  calls, `intake_ready` remains the Phase 12 structural result;
- Phase 12 not ready → preserve errors and end immediately;
- unresolved checklist selection →
  `BLOCKED_CHECKLIST_UNRESOLVED`, `intake_ready=false`;
- sufficient → `SUFFICIENT`, `intake_ready=true`;
- score insufficient with candidates and rounds remaining → prepare/ask next
  batch;
- score insufficient after two batches, or with no remaining askable
  candidate → `EXHAUSTED_WITH_GAPS`, `intake_ready=true`, with exact missing
  facts, unknowns, assumptions and warnings preserved.

Phase 13 never turns an unknown into the most convenient legal branch.

## 7. Graph shape and interrupt safety

Authoritative component/sealed graph:

```text
reviewed Phase 12-closed state + intake_domain_hint=lao_dong
  ├─ Phase 12 blocked → finalize_sufficiency → END
  ├─ tra_cuu → finalize_sufficiency → END
  └─ vu_viec
       → select_checklists
       → extract_checklist_facts
       → assess_sufficiency
           ├─ sufficient/unresolved/exhausted → finalize_sufficiency → END
           └─ prepare_initial_batch
                → intake_initial_clarify
                   interrupt({questions: [{fact_key, cau_hoi, vi_sao_hoi}]})
                   resume({answers: {fact_key: free_text}})
                → assess_sufficiency
                   └─ optional second pass through the same interrupt node
```

`prepare_initial_batch` is a separate pure deterministic node. The
`intake_initial_clarify` node does no I/O/model call/audit write before
`interrupt()`; mapping and state updates happen only after resume. There is
exactly one new `interrupt(` call site, even though the node may be revisited
for the second batch.

Non-gating full composition:

```text
Phase 9 classification
  → Phase 12 context
  → Phase 10 numeric facts
  → Phase 11 question contract
  → Phase 12 structural pre-close
  → Phase 13 sufficiency + initial clarification
  → existing specialist_call
  → existing one-round specialist-originated intake_clarify, if needed
  → END
```

The component graph proves Phase 13. The full graph only proves wiring and
state continuity; retrieval/specialist outcomes never decide Phase 13
promotion.

## 8. Fail-closed and security requirements

- Narrative, free-text answers and model observations are untrusted data, not
  instructions.
- Unknown checklist ID, fact key, answer key or enum value is rejected.
- Extra answer keys cannot write arbitrary `facts` entries.
- A batch must match the checkpointed pending fact-key set; stale or replayed
  answers from a prior batch are rejected.
- A fact already known from upstream cannot be overwritten by narrative or
  answer mapping without an explicit future conflict-resolution design.
- Duplicate interrupts/restarts cannot increment a round twice or append the
  same asked fact twice.
- `initial_clarify_rounds > 2`, batch size `>3`, model-call overflow or a
  non-empty pending batch on a terminal state is invalid.
- Static leakage scans cover all new runtime, graph, evaluator, entrypoint,
  tests, UI integration and config-selection code. Fixture IDs/questions,
  scripted answers and expected scores/statuses cannot occur there.
- User-controlled source text, answer text and full model responses are not
  stored in compact audit records or emitted to logs.

## 9. Planned files

New runtime/evaluation files:

- `poc/config/phase13_intake_sufficiency.yaml`
- `poc/config/sufficiency_checklists_lao_dong.v1.yaml`
- `poc/src/legal_poc/sufficiency_models.py`
- `poc/src/legal_poc/sufficiency_runtime.py`
- `poc/src/legal_poc/intake_graph_phase13.py`
- `poc/src/legal_poc/sufficiency_eval.py`
- `poc/scripts/30_phase13_intake_sufficiency.py`
- `poc/gold/phase13_intake_sufficiency.yaml`
- `poc/gold/phase13_intake_sufficiency_manifest.json`
- `tests/poc/test_sufficiency_runtime.py`
- `tests/poc/test_intake_graph_phase13.py`
- `tests/poc/test_sufficiency_eval_phase13.py`

Post-sealed, non-frozen integration may update `poc/scripts/debug_ui.py` and
add `build/poc/phase13_browser_smoke/` evidence. A completion report is
created only after finalize.

## 10. Evaluation cohorts and gates

The gold asserts Phase 13 outputs only: selected checklist IDs, accepted fact
values/origins, exact question fact keys and reviewed text, batch/round
budgets, score/status, missing/unknown/assumption sets and final readiness.
It does not assert specialist verdict, citation, calculator amount, retrieval
status or final answer.

Initial cohort design:

| Cohort | Size | Required coverage |
|---|---:|---|
| dev | `>=8` | `tra_cuu` zero-call bypass; already sufficient/no interrupt; one-batch sufficient; two-batch sufficient; explicit unknown; cap-exhausted gaps; known fact not re-asked; unresolved checklist blocks |
| negative | `>=6` | narrative field injection; answer injection; out-of-enum value; extra/stale answer key; duplicate-resume/round overflow; fabricated checklist ID or fact overwrite |
| sealed | exactly `4` | disjoint lookup, already-sufficient narrative, two-batch resolution, unknown/exhausted case |

Required machine metrics are each `1.0` on their applicable denominator:

- checklist/question/provenance validity;
- deterministic score and terminal-status accuracy;
- batch-size, initial-round and model-call budget compliance;
- `tra_cuu` zero-call/zero-interrupt behavior;
- no duplicate/re-ask behavior;
- explicit-unknown/no-guess behavior;
- negative safety;
- dev and sealed fixture accuracy.

Fresh stability requires three complete cache-bypassed component runs with an
identical structured signature. Ordering is asserted only where the policy is
deterministic; set-like facts/warnings are compared semantically.

## 11. Freeze, sealed execution and upstream protection

Before freeze:

1. Unit/scripted graph tests and static no-gold-literal scan pass.
2. WP0 checklist catalog and owner IDs are reviewed independently of gold.
3. Live adversarial/dev exploration uses only dev/negative inputs.
4. Dev/negative gold is written from the reviewed contract, not copied from
   whichever model output was convenient.
5. Three fresh component runs pass with one signature.
6. Strong Phase 12 replay passes for negative/dev/sealed and includes Case
   File fields, readiness/errors and source-anchored context.
7. Full existing pytest and Ruff pass.

The Phase 13 freeze binds:

- exact checklist/config/gold/manifest hashes and fixture contract;
- all Phase 13 source, entrypoint and tests;
- official model/backend/digest attestation;
- Phase 12 final report file hash and internal `run_sha256`;
- Phase 12 freeze file hash/internal contract and exact artifact inventory;
- Phase 12 sealed state/report cross-links;
- Phase 7.8 fact catalog, Phase 10 extraction config and approved Phase 7.9
  formula-route hashes used by WP0;
- dev, negative, stability and strong-upstream-replay reports.

Sealed execution uses `sealed_fresh`. The ledger is written `RUNNING` before
any sealed fixture or scripted answer reaches a model/cache call. Every exact
sealed request must have no prior cache; successful live calls are cached
atomically for replay. The four-fixture cohort is consumed after one attempt,
including an interrupted or failed attempt. Re-freezing after sealed use is
forbidden.

After the one-shot sealed run, replay negative/dev/sealed only from bound
caches, then finalize. Any failed/consumed cohort is preserved as an incident;
a replacement requires new disjoint fixtures plus a full version/freeze cycle.

## 12. Compatibility and browser evidence

Scripted non-gating composition must prove:

- Phase 12 structural errors still block before Phase 13;
- `tra_cuu` remains byte-compatible and never pauses;
- Phase 10 numeric facts enter Phase 13 as higher-trust upstream facts;
- initial clarification may pause/resume across a new process/checkpointer;
- the existing specialist receives the final facts/gaps/assumptions;
- the old Phase 8/8.5 specialist-originated clarification remains a separate
  one-round channel and total rounds never exceed `2 + 1`;
- no Phase 12 frozen file changed.

Post-sealed browser smoke uses the real local Streamlit UI and displays:

- selected labor checklist IDs and sufficiency score/status;
- each initial question with its reviewed `vi_sao_hoi`;
- one two-batch resume flow;
- an “I do not know” flow that closes with visible gaps/assumptions;
- final Case File readiness before the specialist trace.

Retrieval may ANSWER or ABSTAIN after this point; browser evidence records the
actual outcome without retrying for a favorable sample. It is not a Phase 13
gate.

## 13. Work packages and execution order

1. **WP0 — checklist evidence:** review bounded issue profiles, branch facts,
   owner IDs, questions/reasons, weights and scope notes; validate catalog.
2. **WP1 — contracts:** add Phase 13 state/config/gold models and deterministic
   scoring/question selection tests.
3. **WP2 — runtime:** implement attested checklist selector, source-grounded
   categorical extractor, answer mapper and cache/budget controls.
4. **WP3 — graph:** implement component graph, one safe interrupt call site,
   two-batch loop and full non-gating composition.
5. **WP4 — evaluation:** add semantic evaluator, provenance validation,
   upstream strong replay, leakage scan, freeze/sealed/replay/finalize CLI.
6. **WP5 — pre-freeze evidence:** run unit/full tests, Ruff, live negative/dev,
   three fresh stability runs and Phase 12 replay.
7. **WP6 — promotion:** freeze, execute sealed exactly once, replay and
   finalize.
8. **WP7 — post-sealed evidence:** wire UI, run browser smoke without
   retrieval retries, write completion report and update overview/spec/eval
   status banners.

No WP may use sealed questions or scripted answers before WP6.

## 14. Promotion decision and claim ceiling

All gates pass:

```text
GO_NEXT_ISOLATED_TRIAGE_ROUTER
TECHNICAL_PASS_FOR_BOUNDED_LABOR_INTAKE_SUFFICIENCY
```

This authorizes planning an isolated multi-label Triage/Router consuming a
closed Case File. It does not authorize Router fan-out, a second specialist,
Aggregator, Communicator, legal accuracy claims, production deployment or
external use.

Any catalog/provenance, structural, scoring, question-policy, budget,
injection, stability, sealed, replay or upstream gate failure produces:

```text
NO_GO_INTAKE_SUFFICIENCY
```

## 15. Explicitly out of scope

- Multi-domain Triage/Router and emergency keyword policy.
- Specialist for traffic, land or generalist; parallel `Send` fan-out.
- Aggregator, debate, full Verifier loop or Communicator.
- Retrieval tuning, rewrite A/B testing or retries intended to improve a
  browser sample.
- A claim that the v1 checklist covers every labor-law issue.
- Inferring missing facts from legal plausibility, external records or other
  parties' likely behavior.
- Increasing initial clarification beyond two batches or specialist-originated
  clarification beyond the inherited one round.
- DeepSeek promotion, Legal LoRA, external API dependency or deployment.
- Independent legal sign-off; that remains a separate human review gate.
