# Phase 8 Plan — Bounded Intake / `intake_clarify` Loop
### (closing the real ask → real answer → re-invoke round-trip Phase 7.8 left open)

Date: `2026-07-31`

Status: `PLANNED — NOT IMPLEMENTED`

Entry decision: Phase 7.8 is `TECHNICAL_PASS_FOR_FACT_BRANCH_DETECTION_ON_BOUNDED_SPECIALIST`,
machine decision `GO_NEXT_FACT_BRANCH_EXTENSION`
(`phase7_8-completion-report.md` §1, §12).

Target claim ceiling:
`TECHNICAL_PASS_FOR_BOUNDED_INTAKE_CLARIFY_LOOP`

Independent legal sign-off: `false`

## 1. Decision and purpose

Phase 7.8 proved `specialist_lao_dong` can detect a missing scenario fact and
emit a well-formed `OpenQuestion`, but explicitly stopped there: *"resolving
that open question by actually asking the user and re-running the specialist
with the answer... genuinely requires Intake"* (`phase7_8-fact-branch-open-question-plan.md`
§1). This phase builds exactly that closing step — the smallest version of
Intake that can prove the round-trip, not the full Intake agent from
`agent-orchestration-spec.md` §4.1.

This is also the **first LangGraph code in the project**. Everything through
Phase 7.8 was isolated Python modules, tested standalone, with no compiled
graph, no `interrupt()`, no checkpointer. LangGraph 1.2.9 is already an
installed dependency (`pyproject.toml`); the `interrupt()`/`Command(resume=...)`/
`SqliteSaver` API was verified against current docs on 2026-07-31 (not assumed
from training knowledge — see references at the end of this plan) before
committing to this design.

## 2. Scope

### In scope

- A new, minimal LangGraph graph: `specialist_call → gather → (conditional) →
  intake_clarify → specialist_call → END`.
- Exercises only `specialist_lao_dong` (mode `tra_cứu`, already sealed
  Phase 7.7/7.8) and only the one catalog entry Phase 7.8 could reliably
  exercise (`termination_notice_by_contract_type_employer`, Điều 36 Khoản 2).
- A new, narrow `IntakeCaseState` (Pydantic model), **not** the full `CaseFile`
  from `agent-orchestration-spec.md` §2 — only the fields this bounded loop
  actually reads or writes.
- `SqliteSaver` checkpointer, `thread_id = case_id`, matching
  `agent-orchestration-spec.md` §3's checkpointer requirement.
- Exactly one `interrupt()` call site (`intake_clarify`), with nothing before
  it in the node body — per the spec's own re-execution rule (§3): *"LangGraph
  rerun node từ đầu khi resume... KHÔNG đặt side-effect... TRƯỚC lệnh
  interrupt() trong cùng node."*
- The resume value is the **harness-supplied exact `fact_value` token**
  (e.g. `"khong_xac_dinh_thoi_han"`), not free natural-language text mapped to
  a token — matching the same "harness supplies what a not-yet-built upstream
  component would eventually supply" pattern already used for `domain`/
  `as_of_date` in Phase 7.5–7.8. Mapping a real user's free-text answer to a
  catalog's closed `fact_values` set is new scope, explicitly deferred (§8).
- Exactly one clarify round (`clarify_rounds` capped at `1`) — the catalog
  only ever asks about one fact per request by design (Phase 7.8 §7), so a
  second round is never legitimately needed yet; the cap exists to fail
  closed if that assumption is ever violated, not because more rounds were
  considered and cut.

### Out of scope (explicitly, confirmed with the user before starting)

- `loai_yeu_cau` classification (`tra_cứu` vs `vụ_việc`), narrative parsing,
  `parties`, `timeline`, `evidence_available`/`evidence_missing`,
  `sufficiency_score`, `config/sufficiency_checklists.yaml`.
- Router/Triage, multi-domain fan-out, Aggregator, Communicator.
- Mapping a real user's free-text clarification answer to a closed
  `fact_values` token (§8).
- The employee-side catalog entry (Điều 35 Khoản 1) — still not reliably
  retrievable (Phase 7.8 §7), unaffected by this phase.
- Any change to Phase 7.5/7.6/7.7/7.8's sealed contracts.

## 3. Architecture position

```text
IntakeCaseState (case_id, question, domain="lao_dong", as_of_date, facts, clarify_rounds=0)
  → specialist_call (SpecialistRuntime.invoke, real Phase 7.7/7.8 engine, unchanged)
      → gather (pure code, no LLM)
          ├─ no open_question, or clarify_rounds >= 1 → END
          └─ open_question present and clarify_rounds < 1 → intake_clarify
                → interrupt({fact_key, cau_hoi, vi_sao_hoi})   # pauses here
                → (resume with Command(resume=<fact_value token>))
                → facts[fact_key] = resume_value; clarify_rounds += 1
                → back to specialist_call (2nd, real re-invocation with updated facts)
                → gather → END
```

No Router, no Aggregator, no Communicator, no other specialist. `specialist_call`
calls the exact same `SpecialistRuntime.invoke()` Phase 7.7/7.8 already sealed —
this phase adds no new specialist-engine code, only the orchestration wrapper
around it.

## 4. State schema

```python
class IntakeCaseState(BaseModel):
    case_id: str
    question: str
    domain: Literal["lao_dong"]
    as_of_date: str | None = None
    facts: dict[str, str | bool | float | None] = Field(default_factory=dict)
    clarify_rounds: int = 0
    latest_output: SpecialistOutput | None = None
    audit_log: Annotated[list[dict], operator.add] = Field(default_factory=list)
```

`audit_log` is append-only (`operator.add` reducer, matching the real
`CaseFile.audit_log` field's reducer convention) even though this phase never
fans out — kept consistent with the target schema so nothing has to change
shape when this graph is later mounted under the real Intake. Every other
field here is a strict subset of `CaseFile`; nothing is renamed or reshaped
relative to the target spec, so promoting this state into the full `CaseFile`
later is additive, not a rewrite.

## 5. Nodes

### `specialist_call`

- Builds `SpecialistInput(request_id=case_id, question, domain, as_of_date,
  facts, specialist_contract_hash=...)`, calls the real
  `SpecialistRuntime.invoke(...)` (Phase 7.7/7.8, unmodified).
- Writes `latest_output` (overwrite, not append — single specialist, no
  fan-out reducer needed here) and appends one `audit_log` entry
  (`{"node": "specialist_call", "verdict_trace": ..., "status": ...}`).
- No `interrupt()` here — pure tool/model call, side effects are fine.

### `gather` (pure code, no LLM, no side effects)

- Conditional edge: `latest_output.open_question is not None and
  clarify_rounds < 1` → `intake_clarify`; otherwise → `END`.

### `intake_clarify`

- **Nothing before `interrupt()`** in this node body except constructing the
  payload from `latest_output.open_question` (pure, no I/O, safe to
  re-execute on resume per the spec's own rule).
- `answer = interrupt({"fact_key": oq.fact_key, "cau_hoi": oq.cau_hoi,
  "vi_sao_hoi": oq.vi_sao_hoi})`.
- After resume: `facts[fact_key] = answer`, `clarify_rounds += 1`, append one
  `audit_log` entry (`{"node": "intake_clarify", "fact_key": ..., "resumed": true}`)
  — this side effect happens **after** `interrupt()` returns, so re-execution
  on resume is safe (it only runs once the real answer is available).
- Routes back to `specialist_call`.

## 6. Fail-closed additions

- `clarify_rounds >= 1` with an `open_question` still present → route to
  `END` without asking again (never loop); this is a defensive cap, not an
  expected path given §2's catalog-shape argument.
- If the resumed value is not a valid string matching one of the catalog's
  `fact_values` (or not a value `SpecialistInput.facts` can hold), the second
  `specialist_call` invocation still runs through the exact same
  invalid-fact-value handling Phase 7.8 already sealed (→ `THIEU_FACT` again,
  capped by `clarify_rounds`, ending at `END` rather than looping) — no new
  validation code needed here, this is inherited for free from the existing
  engine contract.
- `SqliteSaver` checkpoint file path is a build artifact
  (`build/poc/phase8/checkpoints.db`), not committed, matching `build/`'s
  existing `.gitignore` entry.

## 7. Test plan

### Unit (mocked specialist, no Neo4j/Ollama, fast)

- Graph routing: no `open_question` → `END` directly, single invocation.
- Graph routing: `open_question` present, `clarify_rounds < 1` → routes to
  `intake_clarify`.
- Graph routing: `open_question` present, `clarify_rounds >= 1` (scripted) →
  routes to `END`, never asks again.
- Static contract: exactly one `interrupt(` call site in the whole Phase 8
  module (this phase's share of the eventual "exactly 2 call sites total"
  target in `agent-orchestration-spec.md` §8.2 — the other one belongs to the
  not-yet-built full `intake` node).
- Static contract: nothing except payload construction precedes `interrupt()`
  in `intake_clarify`'s source (grep-based, same style as existing
  no-domain-literal scans).

### Integration (real Neo4j + real `qwen3:8b` + real LangGraph graph, no mocks)

- **Primary round-trip**: the Phase 7.8-confirmed `THIEU_FACT` question →
  first `invoke()` call genuinely pauses at `intake_clarify` (confirm via the
  graph's interrupt state, not just "it returned") → resume with
  `Command(resume="khong_xac_dinh_thoi_han")` → second `specialist_call`
  genuinely re-invokes the real engine → final state has `latest_output.status
  == "ANSWERED"`, `verdict_trace == ["DU"]`, correct citation, `open_question
  is None`.
- **No-match single-shot**: a plain `DU` question (no catalog match) completes
  in one `invoke()` call, never pauses.
- **Persistence check**: confirm the checkpoint really persists across the
  pause (new Python process/`SpecialistRuntime` instance resuming the same
  `thread_id` still has the pending interrupt) — this is the actual point of
  using `SqliteSaver` over `MemorySaver` and must be demonstrated, not assumed.

## 8. Explicitly deferred (next work, not this phase)

- Mapping a real user's free-text clarification answer to the catalog's
  closed `fact_values` — needed before a real human can type an answer in
  natural language; this phase's resume value is still harness/test-supplied
  as the exact token.
- `loai_yeu_cau` classification and the full sufficiency-checklist Intake
  flow (`agent-orchestration-spec.md` §4.1) — only needed once `vụ_việc` mode
  or a second specialist exists.
- Router, Aggregator, Communicator, multi-domain fan-out.

## 9. Sealed protocol

Same shape as every prior phase, sized to what this phase actually tests
(orchestration mechanics reusing Phase 7.8's already-sealed legal content, not
new legal-content coverage):

| Cohort | Size | Content |
|---|---:|---|
| dev | ≥6 | mocked-node routing scenarios (3) + real integration scenarios (3): round-trip resolves, no-match single-shot, persistence-across-pause |
| negative | ≥4 | clarify-round cap enforced, invalid resume value handled via existing engine contract, `interrupt()` call-site count contract, no-side-effect-before-interrupt contract |
| sealed | 4 | disjoint real integration scenarios, one-shot |

Freeze/sealed/replay/finalize: identical discipline to Phases 7.5–7.8 — tune
only on dev/negative, freeze, one-shot sealed execution, replay, no
post-sealed edits.

## 10. References verified before writing this plan (not assumed)

- [LangGraph interrupt() reference](https://reference.langchain.com/python/langgraph/types/interrupt)
- [LangGraph interrupts guide](https://docs.langchain.com/oss/python/langgraph/interrupts)
- Installed versions confirmed directly: `langgraph==1.2.9`,
  `langgraph-checkpoint==4.1.1`, `langgraph-prebuilt==1.1.0`,
  `langgraph-sdk==0.4.2`, `langchain-core==1.5.2` (`.venv`, `.venv-phase7-5`).
