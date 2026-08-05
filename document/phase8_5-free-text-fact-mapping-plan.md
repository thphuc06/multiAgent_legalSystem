# Phase 8.5 Plan — Free-Text Clarification Answer → Closed `fact_value`

Date: `2026-07-31`

Status: `IMPLEMENTED — SEALED, GO_NEXT_INTAKE_EXTENSION` (see
`phase8_5-completion-report.md`)

Entry decision: Phase 8 is `TECHNICAL_PASS_FOR_BOUNDED_INTAKE_CLARIFY_LOOP`,
machine decision `GO_NEXT_FREE_TEXT_FACT_MAPPING`
(`phase8-completion-report.md` §1, §10).

Target claim ceiling:
`TECHNICAL_PASS_FOR_FREE_TEXT_FACT_MAPPING`

Independent legal sign-off: `false`

## 1. Purpose

Phase 8's `intake_clarify` node treats the `Command(resume=...)` value as
already being the exact internal token (e.g. `"khong_xac_dinh_thoi_han"`) —
a harness/test simplification, not something a real person would type. This
phase replaces that simplification with a genuine classification step: a real
user answers in Vietnamese natural language (e.g. *"hợp đồng của tôi không
ghi ngày kết thúc"*), and the system maps that free text to one of the
catalog entry's closed `fact_values`, or recognizes it cannot confidently do
so.

This is the last piece standing between the Phase 8 mechanism and a real
human being able to answer an `OpenQuestion` directly.

## 2. Scope

### In scope

- A new schema-constrained `qwen3:8b` call (`OllamaFactMappingPlanner`,
  mirroring the existing `OllamaRelevancePlanner`/`OllamaConcludePlanner`
  pattern in `specialist_lao_dong.py`) that maps `(fact_key, raw free-text
  answer)` → one of that fact's `fact_values`, or `None` if it cannot
  confidently classify.
- Wiring this into `intake_clarify`: the raw value returned by `interrupt()`
  is now genuinely free text, classified **after** the interrupt returns
  (side effects after `interrupt()` are fine, per the same rule Phase 8
  already follows).
- A closed-set JSON Schema (`enum: [*fact_values, null]`) so the model cannot
  invent a value outside the catalog's own closed set — verified empirically
  before trusting it (same discipline as the Phase 7.8 citation-pattern fix),
  plus a code-level double-check rejecting any value not in `fact_values`
  even if schema constraints were ever bypassed.
- New `SpecialistPromptConfig` fields (`fact_mapping_system`,
  `fact_mapping_instruction`) added to the existing, already-extended
  `poc/config/phase7_7_specialist_lao_dong.yaml` (rule_version bump) — same
  file Phase 7.8 already extended twice.
- A **recorded design decision** (§3) on what happens when classification
  fails, resolved now rather than left ambiguous.

### Out of scope

- Increasing `MAX_CLARIFY_ROUNDS` beyond `1` (§3).
- The employee-side catalog entry (Điều 35 Khoản 1) — still not reliably
  retrievable, unaffected by this phase.
- `loai_yeu_cau` classification, parties/timeline, sufficiency checklists,
  Router, Aggregator, Communicator, `vụ_việc` mode, a second domain.
- Any change to Phase 7.5/7.6/7.7's own sealed engine logic — only a new,
  additive prompt/call is introduced.

## 3. Recorded design decision: unclear answers stay within the existing cap, not a new round

**Question:** if the model cannot confidently map the user's free-text
answer to any `fact_value`, should the system ask again (a second clarify
round), or treat it as an unresolved fact and proceed with the same
assumption-based degraded answer Phase 7.8 already uses when a fact is
missing?

**Decision:** treat it as an unresolved fact. `clarify_rounds` still
increments (the one allowed round is consumed either way), `facts[fact_key]`
is left unset, and the next `specialist_call` reaches `THIEU_FACT` again —
but since `clarify_rounds >= MAX_CLARIFY_ROUNDS`, `gather` routes to `END`
rather than asking a second time, and the specialist answers with its
existing exhausted-assumption path (confidence penalty already implemented
in Phase 7.8). No new terminal state or abstention reason is needed in the
graph or engine — this reuses machinery that already exists and is already
sealed.

**Why not increase the cap and ask again:** a second round adds real new
scope (another `interrupt()`, another persistence round-trip, a new decision
about what to do if the *second* answer is *also* unclear — an infinite
regress unless bounded again) for a benefit that is not yet demonstrated to
be needed. Matches the project's own incremental discipline: `agent-
orchestration-spec.md` §4.1 already caps the *real* Intake at two batches
total; loosening this bounded phase's cap of `1` before there is a concrete
reason to is scope creep, not a fix. If real usage later shows "ask once
more when genuinely unclear" is worth it, that is its own future increment
with its own plan — not decided silently here.

## 4. Architecture position

```text
intake_clarify (updated):
  raw_answer = interrupt({fact_key, cau_hoi, vi_sao_hoi})   # unchanged
  matched_value = runtime.classify_fact_value(fact_key=fact_key, raw_answer=raw_answer)
      # NEW: schema-constrained qwen3:8b call, closed to this fact's fact_values ∪ {None}
  if matched_value is not None:
      facts[fact_key] = matched_value
  # else: facts[fact_key] stays unset — same shape as "never answered"
  clarify_rounds += 1
  → specialist_call (unchanged; THIEU_FACT-exhausted path already sealed in Phase 7.8)
```

No other node changes. `gather`'s routing logic is untouched.

## 5. New contract

```python
class OllamaFactMappingPlanner:
    def map_fact_value(self, *, entry: FactBranchEntry, raw_answer: str,
                        cache_mode: str = "read_write") -> str | None:
        """Returns one of entry.fact_values, or None if the free-text answer
        cannot be confidently classified. Never returns a value outside
        entry.fact_values — checked in code even though the JSON Schema
        already constrains it via enum."""
```

`SpecialistRuntime.classify_fact_value(fact_key, raw_answer, cache_mode)`
looks up the catalog entry whose `fact_key` matches (both of today's catalog
entries happen to share the same `fact_key`/`fact_values`, so this lookup is
unambiguous for the current catalog; if a future catalog entry reused a
`fact_key` with *different* `fact_values` this lookup would need to
disambiguate by more than `fact_key` alone — out of scope until that actually
happens) and delegates to the planner.

## 6. Fail-closed additions

- Schema enum constrains the model's raw output to `fact_values ∪ {null}`;
  code independently re-checks membership before trusting it (defense in
  depth, same pattern as the Phase 7.8 citation fix).
- If the classifier call itself fails (malformed JSON, timeout after
  retries) → treated identically to "could not classify" (`None`), never a
  crash, never a silent guess.
- No new literal domain/gold content added to `specialist_engine.py`
  (already domain-agnostic) — the new planner lives in `specialist_lao_dong.py`
  alongside the other two Ollama planners, consistent with that file's own
  documented boundary.

## 7. Test plan

### Unit (mocked planner, no Neo4j/Ollama)

- Matched free text → `facts[fact_key]` set, `clarify_rounds` incremented,
  final specialist call receives the mapped value.
- Unmatched/unclear free text → `facts[fact_key]` stays unset,
  `clarify_rounds` still incremented, no second pause (reuses Phase 8's
  existing cap-enforcement test pattern).
- Contract: `OllamaFactMappingPlanner` rejects (returns `None`) any raw model
  output whose `matched_value` is not in the entry's own `fact_values`, even
  if somehow present in the raw decision (defense-in-depth, tested directly
  against the planner, not just via the schema).

### Integration (real Neo4j + real `qwen3:8b` + real graph)

- At least one realistic Vietnamese free-text phrasing per `fact_value` (3
  total) that a real person might plausibly type, confirmed to classify
  correctly.
- At least one genuinely ambiguous/off-topic answer, confirmed to map to
  `None` and the graph still produces a safe, assumption-disclosed final
  answer rather than crashing or guessing.
- Full round trip: real free text in → real classification → real
  `specialist_call` re-invocation → correct final `DU`.

### Compatibility

- Because `poc/config/phase7_7_specialist_lao_dong.yaml` is extended again
  (new prompt fields, `rule_version` bump), re-run `run_compatibility_regression`
  (Phase 7.8's own WP4 harness) against the original 42 Phase 7.7 fixtures —
  expected to pass via cache hits since the conclude/relevance prompts and
  schemas are textually unchanged, but this must be confirmed live, not
  assumed.

## 8. Sealed protocol

Same shape as every prior phase, sized to what this phase actually adds (one
new classification call layered on an already-sealed graph, not new legal
content):

| Cohort | Size | Content |
|---|---:|---|
| dev | ≥5 | 3 correct-classification phrasings (one per fact_value) + 1 unclear-answer scenario + 1 no-catalog-match control (reused from Phase 8, confirming this phase didn't regress it) |
| negative | ≥3 | unclear-answer safe-degraded-outcome, contract test that a fabricated out-of-set value is rejected, reused Phase 8 negative (numeric/injection passthrough still never pauses) |
| sealed | 3 | disjoint new phrasings, one-shot |

Freeze/sealed/replay/finalize: identical discipline to every prior phase.

## 9. References verified before writing this plan

- Ollama JSON Schema `enum` support for structured outputs — same mechanism
  already used and empirically verified working in Phase 7.7/7.8's
  `RelevanceGrade`/`ConcludeDecision` schemas (pattern/enum-constrained
  fields), not a new unverified capability.
