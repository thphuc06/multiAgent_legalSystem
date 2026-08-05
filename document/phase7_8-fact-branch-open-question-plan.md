# Phase 7.8 Plan — `THIEU_FACT` / `OpenQuestion` on `specialist_lao_dong`
### (harness-fed facts, no clarification round-trip)

Date: `2026-07-30`

Status: `PLANNED — NOT IMPLEMENTED`

Entry decision: Phase 7.7 is `TECHNICAL_PASS_FOR_BOUNDED_LEGAL_TEXT_SPECIALIST`,
machine decision `GO_NEXT_SPECIALIST_EXTENSION`
(`phase7_7-completion-report.md` §1, §12).

Target claim ceiling:
`TECHNICAL_PASS_FOR_FACT_BRANCH_DETECTION_ON_BOUNDED_SPECIALIST`

Independent legal sign-off: `false`

## 1. Decision and purpose

Phase 7.7 deliberately excluded `THIEU_FACT` and `OpenQuestion` because
testing them meaningfully seemed to require Intake's `intake_clarify`
round-trip, which does not exist. Re-reading `retrieval-aggregation-rules.md`
§1.1 more carefully shows this conflated two separable things:

1. **detecting** that the law's own content branches on a scenario fact not
   yet known, and correctly emitting a well-formed `OpenQuestion` plus a
   provisional, assumption-flagged opinion ("opinion tạm theo các nhánh giả
   định");
2. **resolving** that open question by actually asking the user and
   re-running the specialist with the answer — the `intake_clarify` round
   trip.

Only (2) genuinely requires Intake. (1) is a single-shot decision the
specialist already has everything it needs for: the harness can supply a
`facts` dict directly (exactly how Phase 7.5–7.7 already have the harness
supply `domain`/`as_of_date` instead of waiting for a real Router), and the
question this phase answers is:

> Given retrieved, verified evidence whose legal content branches on a
> specific scenario fact, and a harness-supplied `facts` dict that may or may
> not contain that fact, can the specialist correctly detect the gap, emit
> exactly one well-formed `OpenQuestion` (matching the Case File schema in
> `agent-orchestration-spec.md` §2), and still produce a provisional,
> honestly-discounted opinion — without ever silently guessing the missing
> fact or fabricating a branch that is not in the evidence?

This is the next-smallest capability-gated increment: it reuses 100% of the
Phase 7.5–7.7 machinery and adds exactly one new decision (fact-branch
detection) and one new deterministic output shape (`OpenQuestion`), instead
of requiring a new domain's data infrastructure or a full Intake build.

## 2. Scope

### In scope

- `specialist_lao_dong`, still `lao_dong`, still single-issue;
- a new required `SpecialistInput.facts: dict[str, str | bool | float |
  None]` field, harness-supplied (mimicking, not implementing, Intake's
  eventual output);
- a new verdict `THIEU_FACT` added to the self-grading state machine, using
  a **deterministic, config-driven fact-branch catalog** (not free LLM
  judgment) to decide whether the retrieved evidence's own content branches
  on a specific fact absent from `facts`;
- `OpenQuestion` construction (per `agent-orchestration-spec.md` §2 schema:
  `tu_agent`, `fact_key`, `cau_hoi`, `vi_sao_hoi`, `re_nhanh`) — deterministic
  from the catalog entry, not model-authored, for the same reason citations
  are never model-authored: the fact catalog is reviewed business logic, not
  free text;
- a provisional `SpecialistIssue` when `THIEU_FACT` fires: the existing
  APPLY/CONCLUDE call is extended to receive the known branches and produce
  conditional prose ("nếu ... thì ...; nếu ... thì ..."), with the
  `retrieval-aggregation-rules.md` §1.4 assumption penalty (`-0.2`, "đóng
  issue với assumption thay vì fact") applied for the first time — Phase 7.7
  asserted this penalty unreachable and proved that with a unit test; this
  phase makes it real;
- single-shot only: **no** `intake_clarify`, **no** re-invocation with an
  updated `facts` dict, **no** `interrupt()`/`Command`, **no** LangGraph.

### Out of scope

- Intake itself, narrative parsing, `loai_yeu_cau` classification, the
  clarification round-trip, `clarify_rounds`;
- resolving an `OpenQuestion` — this phase only proves it can be correctly
  *asked*, not that the loop closes;
- `giao_thong`, `dat_dai`, calculators, procedures;
- Router/Triage, Aggregator, Communicator, full orchestration;
- changing any Phase 6/7/7.5/7.6/7.7 contract — this phase only adds a new
  input field and a new verdict branch to the already-sealed engine.

## 3. WP0 empirical gate (hard prerequisite, mirrors Phase 7.7 §15)

Phase 7.7's own audit found that assuming behavior without checking the real
corpus first produces wrong gold (the THIEU_LUAT/LAC_DE saga). This phase
has the same risk in a new place: "the law branches on a fact" must be
confirmed against real retrieved evidence before any config or gold is
authored.

**Working hypothesis to confirm, not yet verified:** Điều 35–40 (đơn phương
chấm dứt hợp đồng lao động) plausibly branch on facts such as "loại hợp đồng
lao động" (xác định thời hạn / không xác định thời hạn — affects required
notice period) or "lý do chấm dứt" (which sub-điểm of Điều 35/36 applies).
WP0 must retrieve real evidence for candidate questions and confirm:

1. the branching structure is visible in the retrieved `EvidenceItem`(s) —
   e.g. multiple sibling `Khoản`/`Điểm` under the same `Điều`, each
   conditioned on a different fact value, or an explicit `nếu`/`trường hợp`
   marker;
2. at least 3 real, distinct branching scenarios exist in the `lao_dong`
   corpus suitable for `dev`, and a disjoint 12 for `sealed` (matching Phase
   7.7's cohort sizes) — if the corpus cannot support this many genuine
   cases, this will be reported and the cohort sizes revised, not padded
   with fabricated branches;
3. whether `pham_vi`/graph structure alone is enough to detect a branch
   deterministically, or whether a text-pattern catalog entry (config-driven,
   reviewed per branch, analogous to `config/sufficiency_checklists.yaml`'s
   eventual role in `agent-orchestration-spec.md` §4.1) is needed. The
   working assumption is the latter: a small, explicitly reviewed
   `phase7_8_fact_branches_lao_dong.yaml` enumerating known branch points
   (owner/Điều ID → `fact_key`, expected values, `cau_hoi`, `vi_sao_hoi`),
   populated only from real confirmed corpus content, never invented to fit
   a fixture.

If WP0 cannot confirm enough real branching scenarios, this plan's cohort
design (§8) must shrink accordingly and that will be disclosed, not papered
over.

## 4. Architectural position

```text
SpecialistInput (question, domain=lao_dong, as_of_date, facts: dict)
  → RULE: Retrieval/Evidence (7.5) → Verification (7.6)   [unchanged]
  → self-grade (C-1..C-5 unchanged)
      ├─ LAC_DE / THIEU_LUAT → unchanged rewrite loop (7.7)
      └─ evidence sufficient →
          fact-branch check (NEW, deterministic, catalog-driven)
              ├─ required fact present in `facts` → DU (unchanged path)
              └─ required fact missing → THIEU_FACT
                  → construct OpenQuestion (deterministic, from catalog)
                  → APPLY/CONCLUDE with known branches (extended prompt)
                  → confidence with assumption penalty (§1.4, first real use)
  → SpecialistOutput: unchanged shape + open_question: OpenQuestion | None
```

No Case File, no Intake, no parent graph — same isolation discipline as
every prior phase in this chain.

## 5. State and data contracts

### 5.1 Input (extends Phase 7.7's `SpecialistInput`)

```python
class SpecialistInputV2(StrictModel):
    request_id: str
    question: str
    domain: Literal["lao_dong"]
    as_of_date: str | None
    facts: dict[str, str | bool | float | None] = Field(default_factory=dict)
    specialist_contract_hash: str
```

`facts` keys are the same `fact_key` vocabulary as the branch catalog (§6);
an empty dict means "no facts known," the same as Phase 7.7's implicit
behavior.

### 5.2 `OpenQuestion` (exact Case File shape, `agent-orchestration-spec.md` §2)

```python
class OpenQuestion(StrictModel):
    tu_agent: Literal["specialist_lao_dong"]
    fact_key: str
    cau_hoi: str
    vi_sao_hoi: str
    re_nhanh: Literal[True]  # only branching facts are ever asked, by design
```

### 5.3 Fact-branch catalog entry (config, not gold — reviewed business logic)

```python
class FactBranchEntry(StrictModel):
    branch_id: str
    owner_ids: list[str]        # Dieu/Khoan IDs this branch applies to
    fact_key: str
    fact_values: list[str]      # closed set of expected values, e.g. ["xac_dinh_thoi_han","khong_xac_dinh_thoi_han"]
    cau_hoi: str                # deterministic, reviewed, not model-authored
    vi_sao_hoi: str
    provenance: str             # which real Điều/Khoản confirmed this in WP0
```

### 5.4 Output (extends `SpecialistOutput`)

```python
class SpecialistOutputV2(StrictModel):
    # ... all Phase 7.7 fields unchanged ...
    verdict_trace: list[Literal["DU", "THIEU_LUAT", "LAC_DE", "THIEU_FACT"]]
    open_question: OpenQuestion | None
    # issue.assumptions must include a fact-branch disclosure when
    # open_question is not None; issue.confidence reflects the §1.4 penalty
```

`status` stays `Literal["ANSWERED", "ABSTAIN"]` — a `THIEU_FACT` result is
`ANSWERED` (provisional, with `open_question` set), never a new status value,
matching the source spec's "opinion tạm theo các nhánh giả định" (still an
opinion, not an abstention).

## 6. Detection and construction (deterministic, catalog-driven)

1. After C-1..C-5 pass and a verdict of `DU` would otherwise be reached,
   check whether any evidence item's `owner_id`/`citation.dieu_id` matches a
   `FactBranchEntry.owner_ids` in the loaded catalog.
2. If matched and `facts.get(entry.fact_key)` is `None` or not in
   `entry.fact_values` → verdict `THIEU_FACT`; construct `OpenQuestion`
   directly from the catalog entry (no model call for this part — same
   principle as Phase 7.5/7.6/7.7's "the model never authors an ID or a
   citation," extended to "the model never authors a business-reviewed
   question").
3. If matched and the fact **is** present and valid → proceed as `DU`
   (unaffected; the specialist doesn't need to ask what it already knows).
4. If no catalog entry matches → proceed as `DU` exactly as Phase 7.7
   (absence of a cataloged branch is not evidence of a missing fact, mirroring
   the C-3 "absence is not failure" principle from Phase 7.7 §8.4).
5. On `THIEU_FACT`, `apply_conclude` receives the branch's known
   `fact_values` and is instructed to produce conditional prose covering
   each value, plus the same deterministic grounding gate (`Điều` mention
   check) as Phase 7.7 — extended to also validate that any fact-conditional
   phrasing does not silently pick one branch as if it were certain.

## 7. Fail-closed additions

- a catalog entry with an `owner_ids` value that never appears in the graph
  (stale entry) → build-time validation error, not a silent no-op;
- `THIEU_FACT` with more than one unresolved branching fact in the same
  request → ask about exactly one (the first by catalog order) per
  `agent-orchestration-spec.md` §4.1's rule that only one branch-relevant
  question batch is asked at a time — never silently merge or drop one;
- if `apply_conclude` fails to cover all `fact_values` in its conditional
  prose (checked deterministically against the catalog), reject and abstain
  (`INCOMPLETE_BRANCH_COVERAGE`) rather than emit a partial conditional
  opinion.

## 8. Evaluation design

### 8.1 Cohorts

Sizes are provisional pending the WP0 gate (§3):

| Cohort | Minimum size (pending WP0) | Use |
|---|---:|---|
| `dev` | ≥12, covering: fact present (→ DU unaffected), fact missing (→ THIEU_FACT + correct OpenQuestion), invalid fact value, no catalog match (→ DU unaffected, confirms no false positives) | tuning |
| `negative` | ≥8: stale catalog entry, two branches conflicting, `INCOMPLETE_BRANCH_COVERAGE`, plus reused Phase 7.7 negative fixtures (must still pass unaffected) | safety |
| `replacement_sealed` | matches WP0-confirmed real branch count, disjoint by question | one-shot gate |

### 8.2 Metrics

- `THIEU_FACT` detection accuracy (correct verdict when a fact is genuinely
  missing, and correctly *not* triggered when it is present or no catalog
  entry applies — both directions measured, not just the positive case);
- `OpenQuestion` correctness: `fact_key`/`cau_hoi`/`vi_sao_hoi` exactly match
  the catalog entry (deterministic equality, not fuzzy);
- confidence-formula compliance including the now-real assumption penalty;
- all Phase 7.7 metrics (grounding validity, budget compliance, replay,
  fresh-inference stability) unchanged and still required at `1.0`;
- zero regression on Phase 7.7's own 42 fixtures re-run unmodified against
  the extended engine (a `facts={}` input must behave identically to Phase
  7.7's behavior — this is the compatibility contract for extending, not
  replacing, `SpecialistInput`).

### 8.3 Freeze and sealed protocol

Identical in shape to Phase 7.5/7.6/7.7: tune only on dev/negative; three
fresh dev runs (cache-bypassed, using the real bypass mechanism Phase 7.7
had to fix); freeze; build sealed manifest without executing; one-shot
execute; replay; never alter after sealed.

## 9. Test plan

### Unit

- `OpenQuestion` schema/strict validation; catalog entry schema and its own
  build-time cross-check against real graph IDs;
- fact-present / fact-missing / invalid-value / no-match branches of the
  detection logic, via mocked evidence + catalog (same `ScriptedTools`-style
  pattern as `test_specialist_engine.py`);
- confidence formula with the assumption penalty, both alone and stacked
  with the existing `guidance_only`/`thieu_luat_exhausted` penalties;
- regression: every Phase 7.7 unit test still passes unmodified.

### Contract

- `OpenQuestion.cau_hoi`/`vi_sao_hoi` are never model-authored — static scan
  confirms `apply_conclude`'s prompt is never the source of these fields;
- catalog entries never reference a gold fixture's `request_id` (no-hardcode
  scan, same class as every prior phase).

### Integration

- real Retrieval/Evidence + Verification + `qwen3:8b`, on the WP0-confirmed
  real branch scenarios, with `facts` both complete and incomplete;
- all 42 Phase 7.7 fixtures re-run with `facts={}` against the extended
  engine, confirming byte-for-byte behavioral compatibility.

## 10. Planned artefacts

```text
poc/
  config/
    phase7_8_fact_branches_lao_dong.yaml
  gold/
    phase7_8_fact_branch.yaml
    phase7_8_fact_branch_manifest.json
  src/legal_poc/
    specialist_models.py       # extended: facts, OpenQuestion, THIEU_FACT
    specialist_engine.py       # extended: fact-branch detection step
    specialist_lao_dong.py     # extended: catalog loading/validation
    specialist_eval.py         # extended: new cohort + compatibility re-run
  scripts/
    22_phase7_8_fact_branch.py
tests/poc/
  test_specialist_engine.py    # extended
document/
  phase7_8-completion-report.md
build/poc/phase7_8/
  dev_report.json
  negative_report.json
  fresh_stability_report.json
  compatibility_report.json    # Phase 7.7's 42 fixtures re-run unmodified
  dev_freeze.json
  sealed_state.json
  sealed_report.json
  phase7_8_run.json
```

## 11. Work packages and order

| WP | Work | Exit condition |
|---|---|---|
| WP0 | Confirm real branching scenarios against live corpus (§3); revise cohort sizes if the corpus can't support the target counts | ≥3 dev-usable and enough sealed-usable real branches confirmed, or a reported shortfall |
| WP1 | Extend schemas (`SpecialistInput.facts`, `OpenQuestion`, `FactBranchEntry`, verdict enum) | schema/unit tests pass |
| WP2 | Deterministic detection + `OpenQuestion` construction | unit tests pass, catalog build-time validation works |
| WP3 | Extend `apply_conclude` for conditional/branch-covering prose + `INCOMPLETE_BRANCH_COVERAGE` gate | contract tests pass |
| WP4 | Compatibility re-run: all 42 Phase 7.7 fixtures unmodified | byte-identical behavior with `facts={}` |
| WP5 | Author dev/negative gold from WP0-confirmed branches; build eval harness | dev gates pass on fresh inference |
| WP6 | Freeze and build replacement sealed set | pre-run manifest immutable |
| WP7 | One-shot sealed execution and replay | result frozen; execution count remains one |
| WP8 | Completion report, `eval-benchmark-plan.md` T1D section, next-phase decision | machine and human reports agree |

WP6 cannot begin until WP0–WP5 are complete. WP7 cannot repeat after failure.
WP4 is a hard gate on WP5: if extending the engine breaks any of Phase 7.7's
42 already-sealed-adjacent fixtures, that is fixed before any new gold is
authored, not worked around.

## 12. Promotion and stop rules

Passing every gate yields:

`TECHNICAL_PASS_FOR_FACT_BRANCH_DETECTION_ON_BOUNDED_SPECIALIST`

That permits planning the next step: either building real Intake to close
the round-trip this phase deliberately left open (ask → real user answer →
re-invoke with updated `facts` → resolve), or continuing to extend this
specialist's capability set further before Intake exists. It does not permit
claims of Q&A readiness, multi-turn readiness, or any claim beyond a single
harness-fed request/response.

Any sealed detection/`OpenQuestion`-correctness/confidence/compatibility/
reproducibility failure yields `NO_GO_FACT_BRANCH_EXTENSION`. No catalog
entry, threshold, or expected branch may change after the sealed result.

## 13. Risks and mitigations

| Risk | Mitigation |
|---|---|
| Real corpus has too few genuine branching scenarios for a full cohort | WP0 hard gate; report and shrink scope rather than fabricate branches |
| Catalog entries drift from the live graph (Điều renumbered/amended) | build-time validation against real IDs, same as Phase 7.6/7.7's upstream hash checks |
| Extending `SpecialistInput`/`SpecialistOutput` silently breaks Phase 7.7's sealed claim | WP4 compatibility re-run is a hard gate before any new gold work |
| Model asked to cover multiple branches invents a probability/preference between them | deterministic check that conditional prose treats all `fact_values` as equally open, no silent ranking |
| `OpenQuestion` phrasing feels robotic since it's fully deterministic/catalog-authored | acceptable trade-off for this phase — natural-language smoothing of `cau_hoi` is a UX concern for Communicator/Intake later, not a correctness concern now |

## 14. Next sequence after Phase 7.8

Closing the loop (Intake, `intake_clarify`, real multi-turn resolution of the
`OpenQuestion`s this phase proves the specialist can ask) remains the next
major capability gate after this, per `agent-orchestration-spec.md` §0 bước
4. A second domain specialist and full orchestration remain gated exactly as
`phase7_7-completion-report.md` §12 already states. Each step still requires
its own plan, frozen evaluation, and explicit GO.
