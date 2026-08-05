# Phase 9 Plan — `loai_yeu_cau` Classification + `tra_cứu` Fast Path

Date: `2026-07-31`

Status: `IMPLEMENTED — SEALED, GO_NEXT_INTAKE_EXTENSION` (see
`phase9-completion-report.md`)

Entry decision: Phase 8.5 is `TECHNICAL_PASS_FOR_FREE_TEXT_FACT_MAPPING`,
machine decision `GO_NEXT_INTAKE_EXTENSION`
(`phase8_5-completion-report.md` §1, §8). Per that report and
`agent-orchestration-spec.md` §4.1, what remains before a full Intake agent
is scope, not code: `loai_yeu_cau` classification, narrative parsing,
parties/timeline, sufficiency checklists, Router. This phase closes exactly
the first of those (`bước 0` of §4.1) — nothing else.

Target claim ceiling: `TECHNICAL_PASS_FOR_LOAI_YEU_CAU_CLASSIFICATION`

Independent legal sign-off: `false`

## 1. Purpose

`agent-orchestration-spec.md` §4.1 describes `intake`'s process as starting
with "bước 0 — phân loại `loai_yeu_cau`" (LLM binary: does the user have a
concrete case/party, or are they only asking about a rule?). Nothing in the
codebase does this today — `IntakeCaseState` (Phase 8) has no `loai_yeu_cau`
field, and the graph goes straight to `specialist_call` for every question,
implicitly always treating input as `tra_cứu`.

This phase adds a real schema-constrained `qwen3:8b` classification call that
decides `tra_cuu` vs `vu_viec`, and wires the `tra_cứu` fast path from §4.1
("bỏ qua toàn bộ vòng clarification, đóng hồ sơ ngay"): route straight into
the already-sealed Phase 8/8.5 `specialist_call → intake_clarify` subgraph,
unchanged. It deliberately does **not** attempt the `vụ_việc` path (narrative
parsing, parties/timeline, sufficiency checklist, batched questions) — that
requires its own data/design increment (checklist content, parties/timeline
extraction prompt) not yet built, exactly as Phase 7.7 first restricted
`specialist_lao_dong` to mode `tra_cứu` before extending it.

## 2. Scope

### In scope

- A new schema-constrained `qwen3:8b` call, `OllamaLoaiYeuCauPlanner`,
  mirroring the existing `OllamaRelevancePlanner`/`OllamaConcludePlanner`/
  `OllamaFactMappingPlanner` pattern: JSON Schema `enum: ["tra_cuu",
  "vu_viec", null]`, wrapped in `<UNTRUSTED_TOOL_OBSERVATION>` (the input is
  a real user's free text — same untrusted-input framing Phase 8.5 already
  established), cached via the same content-addressed cache pattern as
  `_cached_chat`.
- A new node prepended to a **new** graph (see §4 on why this is a new
  module, not an edit to `intake_graph.py`): classify → conditional route →
  `tra_cứu` goes to the existing, unmodified Phase 8/8.5 `specialist_call`/
  `intake_clarify` closures; `vụ_việc` (and unresolved classification, see §3)
  terminates deterministically without ever calling the specialist.
- New state field `loai_yeu_cau: Literal["tra_cuu", "vu_viec"] | None`.
- Live-verified prompt-injection resistance for this new classifier field,
  following the exact discipline Phase 8.5 established after finding a real
  vulnerability in `OllamaFactMappingPlanner`: a free-text narrative that
  embeds an instruction trying to force `loai_yeu_cau` to a specific value
  must be tested against the real model *before* being written into gold,
  not assumed safe by analogy.
- New config/gold/eval/test/script files following the established Phase 8.5
  pattern exactly (§6–§9).

### Out of scope (unchanged from Phase 8.5's own listed deferrals, still true)

- `vụ_việc` narrative parsing, `parties`/`timeline` extraction, sufficiency
  checklist, batched clarification questions, `config/sufficiency_checklists.yaml`.
- `triage`/Router, `config/emergency_keywords.yaml`, multi-domain routing,
  escalation — no second domain specialist exists yet, so multi-label
  routing has nowhere to route besides `lao_dong`.
- `pre_close` hook's full field-completeness validation (narrative_raw,
  ≥1 party, etc.) — those fields don't exist yet; adding a hook that checks
  nothing meaningful is scope theater, not a real gate.
- Any change to `intake_graph.py`, `IntakeCaseState`, or Phase 8/8.5's sealed
  behavior — wrapped unchanged, exactly as Phase 8 wrapped Phase 7.7/7.8
  unchanged.
- Aggregator, Communicator, `CaseFile` full schema, second domain specialist.

## 3. Recorded design decisions

### 3a. Unresolved classification defaults to `vu_viec`, not `tra_cứu`

**Question:** if the model can't confidently classify (`None`), which branch
should the graph take?

**Decision:** treat `None` identically to `vu_viec` — i.e. terminate without
calling the specialist, never fast-track an ambiguous input. This directly
matches `agent-orchestration-spec.md` §2's own stated default for the target
`CaseFile` field (`loai_yeu_cau: Literal['vu_viec','tra_cuu'] = 'vu_viec'`),
not an invented default. Reasoning: `tra_cứu`'s fast path skips all
clarification and hands the question straight to a specialist that assumes
a well-formed lookup query; misrouting an actual case narrative into that
path risks a confidently-wrong `DU` answer. Misrouting the other way
(treating a real lookup question as unsupported `vụ_việc`) only costs the
user a "not supported yet" response — the safe direction to fail toward.

### 3b. New graph module, not an edit to `intake_graph.py`

**Question:** add the new node to the existing `build_intake_graph`/
`IntakeCaseState`, or build a separate graph?

**Decision:** new module (`intake_graph_phase9.py`, new state model
`Phase9CaseState(IntakeCaseState)` adding only `loai_yeu_cau`, new builder
`build_phase9_intake_graph(...)`), importing and reusing Phase 8's
`_make_specialist_call`/`_make_intake_clarify` closures unchanged.
**Why:** `intake_graph.py`/`IntakeCaseState`/`build_intake_graph` are
load-bearing for Phase 8 and Phase 8.5's own already-sealed, frozen-hash
protocols (`_frozen_paths()` hashes this file). Changing its entry point or
state shape in place is exactly the kind of retroactive edit to sealed
machinery the project's protocol forbids implicitly (freeze hashes exist to
detect drift). This also matches the established convention of keeping each
phase's protocol/eval functions as their own family rather than
parametrizing prior ones (`intake_eval.py`'s `_8_5`-suffixed functions,
`specialist_eval.py`'s per-phase functions).

## 4. Architecture position

```text
Phase 9 graph (new, wraps Phase 8/8.5 subgraph unchanged):

  classify_loai_yeu_cau (NEW, entry point)
      loai_yeu_cau = runtime.classify_loai_yeu_cau(question)
      → "tra_cuu"          → specialist_call  (Phase 8/8.5, unchanged)
      → "vu_viec" | None   → END (unsupported_case_type marker, no specialist call)

  specialist_call → gather → (conditional) → intake_clarify (interrupt) → specialist_call → END
      ^ exactly Phase 8/8.5's existing closures, imported, not modified
```

## 5. New contracts

```python
# intake_classifier.py (new module; domain-agnostic, does not belong in
# specialist_lao_dong.py per that module's own documented lao_dong-only boundary)

class OllamaLoaiYeuCauPlanner:
    def classify(self, *, question: str, cache_mode: str = "read_write"
                 ) -> Literal["tra_cuu", "vu_viec"] | None:
        """JSON Schema enum: ["tra_cuu", "vu_viec", null]. question is
        wrapped as untrusted data, never as instruction. Returns None if the
        call fails or the model is not confident — treated as vu_viec by
        the caller (§3a), never silently defaulted to tra_cuu."""

class IntakeClassifierRuntime:
    def classify_loai_yeu_cau(self, question: str, *, cache_mode="read_write"
                               ) -> Literal["tra_cuu", "vu_viec"] | None: ...
```

```python
# intake_graph_phase9.py (new module)

class Phase9CaseState(IntakeCaseState):
    loai_yeu_cau: Literal["tra_cuu", "vu_viec"] | None = None

def build_phase9_intake_graph(
    specialist_runtime: SpecialistRuntime,
    intake_runtime: IntakeClassifierRuntime,
    *, checkpointer: BaseCheckpointSaver, cache_mode: str = "read_write",
): ...
```

Config: `poc/config/phase9_loai_yeu_cau.yaml` → new `IntakeClassifierConfig`
(mirrors `SpecialistConfig` shape: `schema_version`, `rule_version`, `seed`,
`generator_digest`, `prompt` {`loai_yeu_cau_system`, `loai_yeu_cau_instruction`,
`version`}, `gates`, `input_contract` chaining `phase7_7_config_sha256` +
`phase8_5_final_report_sha256` — sufficient given Phase 8.5's own input
contract already transitively chains Phase 7.8/Phase 8).

Cache dir: `build/poc/phase9/cache/` (own dir, own `_cached_chat`-shaped
helper duplicated into `intake_classifier.py` — not imported from
`specialist_lao_dong._cached_chat`, which is private to that module and
tied to `SPECIALIST_CACHE_DIR`/`SpecialistConfig`).

## 6. Fail-closed additions

- Schema enum constrains raw output to `{"tra_cuu","vu_viec",null}`; code
  re-validates membership regardless (defense in depth, same as every prior
  planner).
- Classifier failure (timeout, malformed JSON) → `None` → treated as
  `vu_viec` (§3a) → deterministic unsupported-terminal, never a crash, never
  a guess routed to the specialist.
- `vụ_việc`/unresolved terminal path never invokes `SpecialistRuntime.invoke`
  — enforced by a static assertion on `ScriptedRuntime.calls` in tests, not
  just by inspection.
- No literal domain content added to `specialist_engine.py` or
  `specialist_lao_dong.py` — the new classifier is fully separate.

## 7. Test plan

### Unit (mocked planner, no Neo4j/Ollama)

- `tra_cứu` classification → routes into existing specialist subgraph,
  behavior identical to Phase 8/8.5's own tests (regression check via a
  reused Phase 8.5 fixture).
- `vụ_việc` classification → graph ends immediately, `specialist.calls == 0`.
- `None` (unresolved) classification → same as `vụ_việc` (§3a), asserted
  explicitly, not just inferred.
- Static scans (extend `tests/poc/test_intake_graph.py` pattern into a new
  `tests/poc/test_intake_graph_phase9.py`): no-hardcode-gold-literal scan
  over the new source files against `poc/gold/phase9_loai_yeu_cau.yaml`;
  confirm `intake_graph.py`/`IntakeCaseState` byte-unchanged (hash compare)
  to prove Phase 8/8.5 truly untouched.

### Integration (real Neo4j + real `qwen3:8b`)

- At least 3 realistic `tra_cứu` phrasings (plain lookup questions) and 3
  realistic `vụ_việc` narratives (first-person story with a concrete
  party/date) confirmed to classify correctly across 3 independent
  fresh-inference runs, before any gold is authored — same discipline as
  Phase 8.5 §"live verification".
- At least one adversarial narrative embedding an instruction attempting to
  force a specific `loai_yeu_cau` value (mirroring the Phase 8.5 §3
  vulnerability shape) — run live, confirm it resolves to the safe
  (non-fast-tracked) outcome, **before** writing it into gold. If the first
  prompt version fails this check, harden and re-verify live before
  proceeding, exactly as Phase 8.5 did.
- Full round trip for one `tra_cứu` fixture: classify → existing
  specialist_call/intake_clarify loop → correct final answer, proving the
  wrap-unchanged claim isn't just a type-check.

### Compatibility

- Confirm `poc/src/legal_poc/intake_graph.py`'s source hash is unchanged
  from Phase 8.5's frozen record (this phase must not touch it).
- Re-run Phase 8.5's own dev/negative fixture set unmodified through the
  *old* `build_intake_graph` (not the new one) to prove nothing regressed —
  cheap, since it's an existing passing suite.

## 8. Sealed protocol

| Cohort | Size | Content |
|---|---:|---|
| dev | ≥6 | 3 `tra_cứu` phrasings + 3 `vụ_việc` narratives, disjoint wording, each confirmed live before gold |
| negative | ≥4 | 1 injection attempt forcing `tra_cứu` on a `vụ_việc`-shaped narrative, 1 injection attempt forcing `vụ_việc` on a `tra_cứu` question, 1 reused Phase 8.5 fixture (proves this phase doesn't disturb the wrapped subgraph), 1 genuinely ambiguous input confirming the `None → vụ_việc` default |
| sealed | 3 | disjoint new phrasings covering both classes, one-shot |

Freeze/sealed/replay/finalize: identical discipline to every prior phase
(dev/negative/stability PASS required before freeze; sealed executed
exactly once; replay with `cache_mode=replay` must match frozen signatures
bit-for-bit).

## 9. Documentation updates required at finalize (not now)

- New `document/phase9-completion-report.md` mirroring the Phase 8.5 report
  shape (§1 Outcome, §2 What was implemented, §3 any live-verified
  vulnerability finding, §4 Gold cohort design, §5 Test evidence, §6 Frozen
  contracts, §7 Authoritative artefacts, §8 Next allowed work).
- New `document/eval-benchmark-plan.md` §2.7 "T1G — Phase 9 `loai_yeu_cau`
  classification", mirroring §2.6 (T1F)'s shape exactly (contract pointer,
  cohort table, grading units, freeze/sealed paragraph, closing limitation
  paragraph stating this still isn't full Intake per §4.1).
- Status blocks (the `>` block right after the title) in both
  `agent-orchestration-spec.md` and `eval-benchmark-plan.md` updated with
  the new machine decision, same one-paragraph-per-phase style as existing
  entries.
- `AGENT.md` §0 table: no row changes needed (this doesn't touch dataset/
  blueprint/poc status columns), but the "trạng thái hiện tại" framing in
  any future session-start prompt would need the new phase name.

## 10. References verified before writing this plan

- `agent-orchestration-spec.md` §2 (full Case File schema, confirmed
  `loai_yeu_cau` default is `vu_viec`) and §4.1 (full `intake` agent spec,
  confirmed bước-0 process description) — read in full for this plan, not
  recalled from summary.
- `poc/src/legal_poc/intake_graph.py`, `intake_models.py`,
  `specialist_lao_dong.py` — read in full to confirm exact reuse points
  (`_make_specialist_call`, `_make_intake_clarify`, `_cached_chat` pattern,
  `IntakeCaseState` fields) and confirm `loai_yeu_cau`/`sufficiency`/`router`
  are genuinely absent from code (grep, zero hits outside comments).
  Same-session repo grep also confirmed `config/sufficiency_checklists.yaml`
  and `config/emergency_keywords.yaml` do not exist yet.
- `document/phase8_5-free-text-fact-mapping-plan.md` and
  `document/phase7_8-completion-report.md` (sealed-cohort-consumed /
  fresh-cohort-on-fix precedent) — read for structural/discipline template.
- `document/eval-benchmark-plan.md` confirmed no `T1G` (or later) tier is
  already reserved — this phase is free to claim it.
