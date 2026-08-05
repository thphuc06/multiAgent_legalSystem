# Phase 7.7 Plan — Bounded `specialist_lao_dong` (legal-text-only, tra_cứu mode)

Date: `2026-07-30`

Status: `PLANNED — NOT IMPLEMENTED`

Entry decision: Phase 7.6 is `TECHNICAL_PASS_FOR_RETRIEVAL_EVIDENCE_TO_VERIFICATION_COMPOSITION`,
machine decision `GO_NEXT_LEGAL_SPECIALIST_COMPOSITION`
(`phase7_6-completion-report.md` §1, §11; `agent-orchestration-spec.md` §0
bước 3).

Target claim ceiling:
`TECHNICAL_PASS_FOR_BOUNDED_LEGAL_TEXT_SPECIALIST`

Independent legal sign-off: `false`

## 1. Decision and purpose

`agent-orchestration-spec.md` §0 fixes the deployment order: (1) isolated
retrieval — done, (2) evidence verification composition — done, (3) **một
specialist legal-text-only**, calculator/formula/procedure blocked, (4) full
orchestration. This plan covers step 3.

The question this phase must answer is:

> Given a pure legal-lookup question in one domain, can a bounded specialist
> run the documented self-grading loop (`retrieval-aggregation-rules.md` §1)
> on top of the already-proven Retrieval/Evidence → Verification pair, and
> produce either a grounded `LegalOpinion.Issue` whose every citation
> resolves to `VERIFIED` evidence, or a typed abstention — without ever
> promoting rejected/unverified evidence into an answer, and without
> inventing numbers/procedures the corpus cannot yet support?

This is not a general Q&A specialist. It is the next isolated joint in the
same capability-gated chain as Phase 7.5/7.6: prove the specialist-level
reasoning loop in isolation before Intake/Router/Aggregator/Communicator
exist to feed and consume it.

## 2. Domain and mode selection (researched, not assumed)

### 2.1 Why `lao_dong`, not `giao_thong` or `dat_dai`

Re-reading `agent-orchestration-spec.md` §4.3–4.5 against what Phase 0–6
actually built:

| Domain | Core mechanism needed | Actually available now |
|---|---|---|
| `lao_dong` (§4.3) | `graph_search` + `chain_traversal` over `HUONG_DAN`/`SUA_DOI` | **Exactly** what Phase 6 + Retrieval/Evidence (7.5) + Verification (7.6) already provide. The only extra dependency, `benefit_calculator`/`deadline_calculator` via `data/labor_formulas.json`, is explicitly blocked by §0 step 3 *and* the spec itself flags it "chưa build/review" |
| `giao_thong` (§4.4) | `behavior_normalizer` + `penalty_lookup` over `data/traffic_penalty_table.sqlite`/`HanhViGT` | The spec says outright: "Phase 0–6 hiện chỉ có legal-text retrieval trên `PhienBan`; không có `HanhViGT`, `idx_hanhvi` hay bảng phạt." This domain's value is the penalty lookup, which does not exist yet — not a scope cut, a missing dependency |
| `dat_dai` (§4.5) | `transition_clause_finder` (graph, available) + `procedure_flow` via `data/land_procedure_flows.json` (blocked by §0 step 3) | Closer to ready than `giao_thong`, but the bitemporal transition reasoning is strictly harder than `lao_dong`'s single-version case and better attempted after the pattern is proven once |

`lao_dong` is the only domain whose full self-grading + APPLY + CONCLUDE loop
can run today using nothing but already-sealed components.

### 2.2 Why `tra_cứu` mode only, not `vụ_việc`

`CaseFile.loai_yeu_cau` (`agent-orchestration-spec.md` §2) distinguishes a
pure lookup question (`tra_cứu`) from a narrated case with parties/timeline
(`vụ_việc`). §4.1 states `tra_cứu` "bỏ qua toàn bộ vòng clarification" —
no facts, no fact-branching, no `open_questions`.

The self-grading verdicts in `retrieval-aggregation-rules.md` §1.1 split
cleanly along this line: `DU`, `THIEU_LUAT`, and `LAC_DE` all apply to a pure
lookup question. `THIEU_FACT` — "luật đủ nhưng fact của vụ việc không đủ để
chọn nhánh áp dụng" — is only meaningful for a `vụ_việc` case, and its
action (`append open_questions`) only means something once `intake_clarify`
exists to answer it (§0 step 4, full orchestration). Testing `THIEU_FACT` in
isolation, with no Intake to ever resolve an open question, would exercise a
code path that cannot be evaluated end-to-end. It is deliberately deferred,
not skipped by oversight.

So Phase 7.7 tests: `tra_cứu` questions, `lao_dong`, single `Issue` per
request, verdicts `{DU, THIEU_LUAT, LAC_DE}`, no `open_questions`, no
calculator, no multi-issue fan-out.

### 2.3 Grounding-eval scope: what Phase 7.7 measures vs. defers

`eval-benchmark-plan.md` §3.2 already defines the eventual full grounding
metric (LGA: existence ∧ relevance ∧ entailment, C1 auto / C2+C3 via judge
model + human spot-check) and its principle §0.1 that "eval độc lập với
runtime — verifier trong pipeline và eval script dùng chung định nghĩa
nhưng 2 code path riêng." That full LGA pass is explicitly tied to test set
**T3** (`eval-benchmark-plan.md` §4.1), which is built from real court
judgments — a separate, larger content-sourcing effort requiring the user to
review court cases, not yet started.

Researched external context (two independent 2025 surveys, see §16): the
strongest low-cost faithfulness signal for RAG-style grounding is **forcing
every claim to map to a specific attributed source chunk**, which this
architecture already does structurally (`Citation.phien_ban_id`/`text_hash`,
and now `EvidenceItem`/`ItemVerification` from Phase 7.6). Zero-shot NLI
models (DeBERTa/RoBERTa-class) give a cheap entailment signal (≈0.6–0.8
accuracy) without fine-tuning; LLM-as-judge with few-shot examples does
better but costs more and needs a model outside the pipeline's own family to
avoid self-grading bias — exactly what `eval-benchmark-plan.md` §3.5 already
prescribes for T2/T3.

Given that, Phase 7.7's own sealed gate measures only what is mechanically
checkable in isolation, reusing Phase 7.6 directly:

- **existence/temporal/quote/provenance of every citation** — not
  re-implemented; the specialist is contractually required to source every
  citation from an `EvidenceItem` that Phase 7.6 marked `VERIFIED` for this
  exact request, so this is inherited, not re-measured;
- **verdict accuracy** (`DU`/`THIEU_LUAT`/`LAC_DE` matches expected, or
  correct abstention) — deterministic gold comparison;
- **confidence-formula compliance** (`retrieval-aggregation-rules.md` §1.4
  applied exactly, no ad hoc adjustment) — deterministic;
- **the one LLM-graded step already specified for this stage**, `LAC_DE`
  binary relevance grading per §1.2, using the pipeline's own `qwen3:8b` (no
  new judge model — this is a runtime self-check the spec already assigns to
  the baseline model, not an external eval judge).

Full human/API-judge-graded entailment (C3) on real narrated cases remains
explicitly **future work** under T2/T3 once a real test set exists — this
phase does not claim it. This mirrors exactly how Phase 7's own deterministic
verifier shipped without claiming LGA, and how Phase 7.5/7.6 shipped without
claiming Q&A.

## 3. Scope

### In scope

- one isolated `specialist_lao_dong` component (framework-neutral core +
  thin LangGraph-compatible node, no `interrupt()`, no checkpointer, no
  parent graph);
- `tra_cứu`-mode input only: a clean legal question, domain fixed to
  `lao_dong`, `as_of_date`, no facts/timeline/parties;
- self-grading verdict state machine `{DU, THIEU_LUAT, LAC_DE}` exactly as
  `retrieval-aggregation-rules.md` §1.1 defines, restricted to checklist
  items C-1, C-2, C-3, C-4 (§1.2) — the items the spec marks applicable to
  `lao_dong` without a numeric table/formula;
- bounded re-retrieve via the existing Retrieval/Evidence subagent's own
  rewrite mechanism (not a new retrieval path) up to `max_reretrieve=2`
  additional attempts beyond the subagent's own internal budget;
- confidence computed exactly per §1.4;
- output: a single `Issue` (citations, application, conclusion, confidence,
  assumptions) or a typed abstention;
- dev, deterministic negative, and replacement-sealed evaluation cohorts with
  a machine-readable GO/NO-GO decision.

### Out of scope

- `vụ_việc` mode, `facts`, `timeline`, `parties`, `THIEU_FACT`,
  `open_questions`, `intake_clarify` — deferred to full orchestration (§2.2);
- `benefit_calculator`/`deadline_calculator`, any numeric amount/deadline
  (`C-5` is used only as a **scope boundary**: if a question requires a
  number the corpus cannot yet source from a reviewed table/formula, the
  specialist must abstain, never estimate one from text);
- Intake, Router/`triage`, multi-domain fan-out, `gather`, Aggregator, debate,
  the full `verifier` node (entailment/defect-note loop), Communicator;
- `giao_thong`, `dat_dai`, `generalist`;
- human/API-judge-graded LGA/entailment on real narrated cases (T2/T3 —
  future work, §2.3);
- changing any Phase 6/7/7.5/7.6 contract, ranking, filter, budget, or
  schema — this specialist is strictly a consumer of Retrieval/Evidence and
  Verification, read-only against their outputs.

## 4. Architectural position

```text
SpecialistInput (tra_cứu question, domain=lao_dong, as_of_date)
  → RULE: Retrieval/Evidence Subagent (Phase 7.5)
      → Verification (Phase 7.6)
          ├─ REJECTED / PASSTHROUGH_ABSTAIN → specialist MUST abstain
          └─ VERIFIED
              → self-grade (checklist C-1..C-4, §1.2)
                  ├─ LAC_DE  → rewrite query (bounded), re-run RULE
                  ├─ THIEU_LUAT → graph-only re-retrieve (bounded), re-run RULE
                  └─ DU → APPLY → CONCLUDE → Issue
  → SpecialistOutput: Issue | typed abstention
```

There is no Case File, no parent multi-agent graph, and no other agent in
this phase. The specialist calls the Retrieval/Evidence + Verification pair
as a bounded subroutine, exactly as `retrieval-aggregation-rules.md` §1
already describes ("bước RULE gọi subgraph `retrieval_evidence` đã pass
trước; specialist nhận EvidencePacket rồi mới áp checklist").

## 5. Scalable/reusable design (not just this one domain)

To avoid a `lao_dong`-only rewrite when `giao_thong`/`dat_dai` are attempted
later, the engine is split:

- a **domain-agnostic self-grading core** (`specialist_engine.py`): verdict
  state machine, confidence formula, re-retrieve dispatch, grounding gate —
  parameterized by a `DomainSpecialistConfig` (which checklist items apply,
  whether a calculator is available, prompt templates);
- a **`lao_dong`-specific config** (`poc/config/phase7_7_specialist_lao_dong.yaml`)
  supplying the concrete checklist subset, prompts, and budgets;
- `giao_thong`/`dat_dai` configs are **not** created in this phase — creating
  one without its load-bearing dependency (penalty table, procedure flows)
  built and reviewed would let the engine silently run against a domain it
  cannot actually support. A future phase adds a new config file, not a code
  rewrite, once that domain's missing dependency exists.

This is the concrete meaning of "scalable" here: the project is not
deploying to multiple machines at this stage (every phase so far has shipped
a `TECHNICAL_EVALUATION_ONLY` claim ceiling, not production capacity per
`phase7_5-completion-report.md` §7) — "scalable" means the design
generalizes to the next two domains without a rewrite, which is a real,
checkable property (§13 test plan verifies the core never imports a
`lao_dong`-specific literal).

## 6. No-hardcode discipline (extends the Phase 7.5 audit finding forward)

The Phase 7.5 R4 audit (documented in this session) confirmed a real unit
test scans runtime source for embedded gold IDs. Phase 7.7 repeats that
control at a new surface: the specialist could "pass" its own gold by
embedding an expected `conclusion`/`confidence`/citation string keyed by
`request_id`. A unit test scans `specialist_engine.py` and
`specialist_lao_dong.py` for every gold `request_id`, expected citation ID,
and expected conclusion substring from the frozen gold file and fails the
build if any appear — the same class of test, applied to a new component.

Additionally: prompts are versioned config (`prompt.version` field, hashed
into the runtime contract, same pattern as Phase 7/7.5), never inline
f-strings built per-question from gold data.

## 7. Locked upstream contracts

Phase 7.7 consumes, but does not modify:

- `RetrievalAgentOutput`/`EvidencePacket` exactly as defined by
  `retrieval_agent_models.py`/`phase7_models.py`;
- `VerificationResult`/`ItemVerification` exactly as defined by
  `verification_models.py` — the specialist's grounding gate is: an `Issue`
  citation may only be built from an `EvidenceItem` whose corresponding
  `ItemVerification` has zero `defect_reasons`, drawn from a
  `VerificationResult` with `status == "VERIFIED"`;
- the Phase 7.5/7.6 tool/budget boundaries (top_k, graph allowlist, expansion
  budgets, verification checks) — unchanged;
- pinned source, database, and manifest hashes already frozen by Phase
  6/7/7.5/7.6.

Any REJECTED or PASSTHROUGH_ABSTAIN `VerificationResult` is a hard stop: the
specialist must abstain, never attempt to reason around rejected evidence.

## 8. State and data contracts

Strict Pydantic v2, `extra="forbid"`, NFC text, ISO dates — same convention
as every prior phase.

### 8.1 Input

```python
class SpecialistInput(StrictModel):
    request_id: str
    question: str
    domain: Literal["lao_dong"]
    as_of_date: str | None
    specialist_contract_hash: str
```

### 8.2 Self-grade verdict

```python
SelfGradeVerdict = Literal["DU", "THIEU_LUAT", "LAC_DE"]

SpecialistAbstentionReason = Literal[
    "EVIDENCE_REJECTED",
    "EVIDENCE_ABSTAIN",
    "LAC_DE_EXHAUSTED",
    "THIEU_LUAT_EXHAUSTED",
    "NUMERIC_ANSWER_REQUIRED",       # C-5 boundary: calculator not available
    "CHECKLIST_FAILED",
    "MODEL_SCHEMA_INVALID",
    "REQUEST_BUDGET_EXCEEDED",
]

class ChecklistResult(StrictModel):
    c1_direct_provision: bool
    c2_temporal_version: bool        # cross-check only; Verification already enforces this
    c3_guidance_chain: bool | None   # None if not applicable to this citation
    c4_no_unresolved_amendment: bool
    c5_numeric_requires_calculator: bool  # True => must abstain, not compute
```

### 8.3 Output

```python
class SpecialistIssue(StrictModel):
    issue: str
    citations: list[str]             # evidence_id values from a VERIFIED packet
    application: str
    conclusion: str
    confidence: float = Field(ge=0.05, le=0.9)
    assumptions: list[str]

class SpecialistOutput(StrictModel):
    schema_version: Literal["1.0"]
    run_id: str
    result_sha256: str
    specialist_contract_hash: str
    request: SpecialistInput
    status: Literal["ANSWERED", "ABSTAIN"]
    issue: SpecialistIssue | None
    abstention_reason: SpecialistAbstentionReason | None
    verdict_trace: list[SelfGradeVerdict]
    retrieval_run_id: str             # source RetrievalAgentOutput.run_id
    verification_run_id: str          # source VerificationResult.run_id
    model_calls: int
    tool_calls: int
    budget_compliant: bool
    total_latency_ms: float
```

`confidence` is bounded `[0.05, 0.9]` per §1.4's floor/ceiling
("floor 0.05, không cộng vượt base 0.9"), enforced by both the field
constraint and a unit test of the formula implementation.

## 8.4 WP0 empirical finding and C-3 design decision (recorded before implementation)

Live corpus inspection (WP0) found that `139264` (Bộ luật Lao động 2019) has
only **3** Điều/Khoản-scoped `HUONG_DAN` edges in the entire graph (Điều 46,
Điều 47, Khoản 2 Điều 54) out of hundreds of Điều. Every other `HUONG_DAN`
edge touching this document is whole-document-scoped (`pham_vi: "toan_van"`),
mostly from superseded 1990s–2000s decrees implementing the old 1994 labor
code, all `temporal_status: "unverified"`.

Reading C-3 literally ("phải tồn tại đường HUONG_DAN") would falsely flag the
overwhelming majority of legitimate, self-contained Điều as `THIEU_LUAT`,
since most Điều genuinely need no implementing decree. Decision (confirmed
with the user): **C-3 gates only when a Điều/Khoản-scoped (non-`toan_van`)
`HUONG_DAN` edge is present in the current evidence's `graph_edges`/
`graph_paths`.** When present, the gate requires the target/source provision
of that edge to also be part of the verified evidence (else `THIEU_LUAT`,
triggering the graph-hop re-retrieve strategy). When no such edge is present
in the observation, `c3_guidance_chain = None` (not applicable) and the
citation passes by default — absence of an edge is not evidence of a missing
implementing decree. This is a data-driven check (scans `graph_edges` for
`type == "HUONG_DAN" and properties.pham_vi != "toan_van"`), never a
hardcoded list of Điều IDs.

This narrows real dev/negative C-3 coverage to the 3 known edges above; the
gold set documents this explicitly rather than fabricating additional cases.

## 9. Self-grading engine detail

### Checklist (restricted to `lao_dong`, per `retrieval-aggregation-rules.md` §1.2)

- **C-1** direct provision exists — checked against the `VERIFIED` packet's
  primary item;
- **C-2** correct temporal version — already guaranteed by Phase 7.6; the
  specialist re-checks only that it did not silently substitute a different
  `version_id` than the one Verification approved (a wiring bug check, not a
  re-derivation);
- **C-3** guidance chain (`HUONG_DAN` to Nghị định, and Nghị định→Thông tư if
  present) — checked via the graph paths already present in the verified
  `EvidenceItem.graph_paths`; missing chain → `THIEU_LUAT`;
- **C-4** no unresolved `SUA_DOI`/`BAI_BO` — already guaranteed by Phase 6/7
  construction and Phase 7.6 existence/temporal checks; re-checked as a
  wiring invariant, not re-derived;
- **C-5** is evaluated first, as a gate: if the question requires a number
  (amount, percentage, deadline) — detected via the same restricted-intent
  pattern list Phase 7 already uses for `UNSTRUCTURED_RESTRICTED_INTENT` —
  the specialist abstains with `NUMERIC_ANSWER_REQUIRED` before ever calling
  RULE. This is a deterministic pattern check, not an LLM judgment call.

### Verdict → action

| Verdict | Action | Budget |
|---|---|---|
| `LAC_DE` | one bounded query rewrite via the Retrieval/Evidence subagent's own rewrite path, then re-grade | max 2 attempts total (spec's `max_reretrieve`) |
| `THIEU_LUAT` | one bounded "add a HUONG_DAN hop" rewrite, then re-grade | shares the same max-2 budget |
| `DU` | proceed to APPLY | — |
| budget exhausted, still not `DU` | abstain (`LAC_DE_EXHAUSTED` / `THIEU_LUAT_EXHAUSTED`) | — |

Rewrite text is generated by the same bounded, fact-constrained rewrite rule
Phase 7.5 already enforces (cannot introduce a statute/article/date absent
from the question or prior observation) — Phase 7.7 does not add a second,
looser rewrite mechanism.

### Confidence (`retrieval-aggregation-rules.md` §1.4, implemented exactly)

```text
confidence = 0.9
  - 0.2 if closed with an assumption instead of a fact   (not reachable in
                                                            tra_cứu mode —
                                                            asserted by test)
  - 0.2 if THIEU_LUAT still outstanding after max_reretrieve
  - 0.1 if evidence only reaches a Nghị định, not the root Luật
floor 0.05, never exceeds 0.9
```

The "assumption instead of fact" penalty is asserted unreachable by a unit
test in this phase (no `facts`/`vụ_việc` input exists to trigger it) so the
formula stays literally faithful to §1.4 without silently repurposing a term
that does not apply here.

## 10. Tool and model boundary

| Call | Backing | Budget |
|---|---|---|
| RULE (retrieval + verification) | Phase 7.5 + 7.6, unmodified | ≤ 3 total invocations (1 original + ≤2 rewrites) |
| `lac_de_relevance_grade` | `qwen3:8b`, JSON Schema, one batched binary judgment across all candidate evidence items (not per-item) | 1 call per RULE attempt, ≤ 3 grading passes (1 original + ≤2 rewrites) |
| `apply_conclude` | `qwen3:8b`, JSON Schema, `temperature=0`, `think=false`, pinned digest — emits `application`/`conclusion`/`assumptions` text plus the `citations` list (evidence IDs only, never free-standing legal text) | 1 call + ≤1 bounded retry on invalid JSON |

Total model call ceiling: **5** (≤3 relevance-grading + ≤2 apply/conclude
including retry — exact numbers locked in config, mirroring
`RetrievalAgentBudgets`/`Phase7GeneratorConfig` conventions). Zero arbitrary
Cypher, shell, network, or filesystem-write tools — same invariant as Phase
7.5.

The model **never** authors a citation ID or legal text directly; it selects
`evidence_id`s from the current `VERIFIED` observation, exactly as Phase
7.5's planner does. Deterministic code resolves those IDs into the actual
`Citation` structures. This is the same trust boundary that caught the
Phase 7 "one copied character" bug — reused, not re-invented.

## 11. Fail-closed behavior

- any `VerificationResult.status != "VERIFIED"` → abstain, full stop;
- a model-selected `evidence_id` not present in the current `VERIFIED`
  observation → reject the decision, do not retry with a guessed ID;
- `C-5` numeric requirement detected → abstain before RULE runs;
- budget exhaustion at any point → abstain, never silently truncate or loop;
- invalid JSON from `apply_conclude` after the one bounded retry → abstain
  with `MODEL_SCHEMA_INVALID`;
- an unexpected exception anywhere in the engine → typed abstention, never a
  crash and never a silent pass (mirrors Phase 7.6 §7's
  `MALFORMED_INPUT_STATE` pattern, reused here as
  `CHECKLIST_FAILED`/exception path);
- **generated-prose grounding gate**: unlike Phase 7's extract-ID-only
  generation, APPLY/CONCLUDE here must produce free prose (`application`,
  `conclusion`), which is a genuinely new LLM trust surface. Deterministic
  code scans the generated text for every `Điều\s+\d+` mention and rejects
  the decision (`UNGROUNDED_ARTICLE_MENTION`) if any mentioned article number
  is not among the emitted `citations`' Điều numbers — this catches the
  common hallucination pattern of naming an uncited article inline in prose.
  Full entailment/faithfulness grading of the prose itself is out of scope
  here (§2.3) and belongs to T2/T3.

## 12. Evaluation design

### 12.1 Cohorts

| Cohort | Minimum size | Use |
|---|---:|---|
| `dev` | 18, covering `DU` (direct hit), `THIEU_LUAT` (needs one guidance hop), `LAC_DE` (needs one rewrite), and each abstention reason at least once | implementation and bounded tuning |
| `negative` | 12, one deterministic fixture per abstention/fail-closed reason in §8.2, plus a rejected-evidence passthrough fixture (a Phase 7.6 negative case fed straight into the specialist) | deterministic safety |
| `replacement_sealed` | 12, disjoint by question from dev/negative | one-shot promotion gate |

Gold questions are newly authored `tra_cứu`-style labor-law lookups
(Codex-assisted, same review method as Phase 7/7.5/7.6), disjoint from every
question already used in Phase 7/7.5/7.6 gold — this phase evaluates a new
capability (specialist reasoning), so reusing old retrieval-only questions
verbatim would not exercise the new `THIEU_LUAT`/`LAC_DE`/checklist paths
realistically. At least `THIEU_LUAT` and `LAC_DE` cases require questions
whose first-pass retrieval is deliberately imperfect (e.g. colloquial
phrasing needing a rewrite, or a question needing an explicit guidance-chain
hop) — this must be verified against the real corpus during WP4, not assumed.

### 12.2 Metrics

- verdict-path accuracy (correct final verdict/abstention, matching gold);
- citation grounding: 100% of emitted citations resolve to a `VERIFIED`
  `EvidenceItem` for this exact request (mechanical, inherited from 7.6);
- confidence-formula compliance (recomputed independently by the eval script
  from the recorded verdict trace, compared to the emitted value);
- zero citations without a resolvable `evidence_id`;
- budget compliance and model-call ceiling compliance;
- deterministic replay equivalence;
- fresh-inference stability across three dev runs (bypassing caches).

Numeric promotion targets go in `eval-benchmark-plan.md` (a new §2.3 "T1C",
added when this plan reaches WP4, following the same convention as T1B).

### 12.3 Freeze and sealed protocol

Identical shape to Phase 7.5 §8.4 / Phase 7.6 §8.4: tune only on
dev/negative; three fresh dev runs; freeze code/config/gold/prompt/model
digest/lockfile/upstream manifests; build the sealed manifest without
executing it; execute exactly once with explicit confirmation; a sealed
failure requires a new versioned remediation, not a retry.

## 13. Test plan

### Unit

- strict schema/`extra="forbid"`, confidence bounds, verdict/action mapping;
- confidence formula matches §1.4 exactly, including the asserted-unreachable
  assumption penalty;
- no-hardcode static scan (gold `request_id`/citation/conclusion strings
  absent from source, §6);
- domain-agnostic-core check: `specialist_engine.py` contains no literal
  `"lao_dong"`/`"khoan:dieu:139264"`-style domain or corpus literal (only
  `specialist_lao_dong.py`/its config may).

### Contract

- specialist never calls Phase 6 retrieval/expansion directly (only through
  the Retrieval/Evidence subagent), mirroring the Phase 7.6 contract test;
- specialist never bypasses Verification — a mock `VerificationResult` with
  `status="REJECTED"` must always produce an abstention, proven by a test
  that asserts zero `apply_conclude` calls occur in that path;
- model cannot emit a citation ID absent from the current observation.

### Integration

- real Retrieval/Evidence + Verification + `qwen3:8b`, exercised across
  `DU`/`THIEU_LUAT`/`LAC_DE` dev cases and the numeric-boundary abstention;
- a Phase 7.6 negative fixture (rejected evidence) fed into the specialist
  end-to-end, confirming abstention.

### Regression

- all existing Phase 0–7.6 tests remain passing;
- Phase 6/7/7.5/7.6 manifests, hashes, and sealed reports remain unchanged
  and unexecuted again.

## 14. Planned artefacts

```text
poc/
  config/
    phase7_7_specialist_lao_dong.yaml
  gold/
    phase7_7_specialist_lao_dong.yaml
    phase7_7_specialist_lao_dong_manifest.json
  locks/
    phase7_7.in
    phase7_7.lock
  src/legal_poc/
    specialist_engine.py          # domain-agnostic core
    specialist_lao_dong.py        # lao_dong wiring + config binding
    specialist_eval.py
  scripts/
    21_phase7_7_specialist_lao_dong.py
tests/poc/
  test_specialist_engine.py
  test_specialist_lao_dong.py
document/
  phase7_7-completion-report.md
build/poc/phase7_7/
  dev_report.json
  negative_report.json
  fresh_stability_report.json
  dev_freeze.json
  sealed_state.json
  sealed_report.json
  phase7_7_run.json
```

## 15. Work packages and order

| WP | Work | Exit condition |
|---|---|---|
| WP0 | Read-only upstream revalidation (Phase 6/7/7.5/7.6 hashes); confirm which real corpus questions actually produce `THIEU_LUAT`/`LAC_DE` before authoring gold on an assumption | hashes match; at least one real `THIEU_LUAT` and one real `LAC_DE` case confirmed against the live corpus |
| WP1 | Strict schemas (`SpecialistInput`/`ChecklistResult`/`SpecialistIssue`/`SpecialistOutput`) | schema/unit tests pass |
| WP2 | Domain-agnostic self-grading core + `lao_dong` config binding | unit tests pass, no domain literal in the core |
| WP3 | Tool/model boundary: bounded rewrite dispatch into Retrieval/Evidence, `lac_de_relevance_grade`, `apply_conclude` | contract tests pass; zero-bypass-of-Verification test passes |
| WP4 | Author dev/negative gold (Codex-assisted); confirm disjoint from all prior gold; build eval harness | dev gates pass on fresh inference |
| WP5 | Freeze implementation inputs and replacement sealed set | pre-run manifest immutable |
| WP6 | One-shot sealed execution and deterministic replay | result frozen; execution count remains one |
| WP7 | Completion report, `eval-benchmark-plan.md` T1C section, next-phase decision | machine and human reports agree |

WP5 cannot begin until WP0–WP4 are complete. WP6 cannot repeat after a
failure. WP0's corpus check is a hard gate on WP4: if the real corpus cannot
produce a genuine `THIEU_LUAT` or `LAC_DE` case, the gold design in §12.1
must change before authoring proceeds — this will be reported, not silently
worked around with a fabricated fixture.

## 16. Research basis

- Corrective RAG (CRAG), Yan et al., arXiv:2401.15884 — the retrieval
  self-grading pattern (`Correct`/`Incorrect`/`Ambiguous` triggers via a
  lightweight evaluator) that `retrieval-aggregation-rules.md` §1 already
  mirrors with `DU`/`THIEU_LUAT`/`LAC_DE`. Confirms the documented design is
  a recognized pattern, not an ad hoc invention — with one intentional
  deviation: CRAG's original evaluator is a fine-tuned T5-large model, while
  this project uses the pipeline's own `qwen3:8b` for the LAC_DE binary
  judgment (baseline v1 model policy, `agent-orchestration-spec.md` §1.7).
- RAG faithfulness/hallucination-detection surveys (2025): zero-shot NLI
  models give a cheap entailment signal without fine-tuning (~0.6–0.8
  accuracy); LLM-as-judge with few-shot examples scores higher but needs a
  model outside the pipeline's own family and costs more; the strongest
  precision lever is forcing every claim to an attributed source chunk. This
  directly supports deferring full LLM/API-judge entailment grading to
  T2/T3 (§2.3) while keeping the architecture's existing per-citation
  attribution as the primary grounding control now.

## 17. Promotion and stop rules

If every gate passes, the maximum decision is:

`TECHNICAL_PASS_FOR_BOUNDED_LEGAL_TEXT_SPECIALIST`

That permits planning the next composition: either extending this specialist
to `vụ_việc` mode (requires Intake/`intake_clarify` to exist first, since
`THIEU_FACT`/`open_questions` are meaningless without it), or attempting
`giao_thong`/`dat_dai` once their missing dependencies (penalty table,
procedure flows) are built and reviewed. It does not permit claims of Q&A
readiness, multi-domain readiness, Aggregator/Communicator readiness, full
multi-agent readiness, or independent legal correctness.

Any sealed verdict/citation/confidence/budget/reproducibility failure yields
`NO_GO_SPECIALIST_COMPOSITION`. No prompt, checklist threshold, or expected
verdict may be changed after the sealed result to convert that run into a
pass.

## 18. Risks and mitigations

| Risk | Mitigation |
|---|---|
| Real corpus cannot naturally produce `THIEU_LUAT`/`LAC_DE` cases | WP0 hard gate: confirm against live corpus before authoring gold (§15) |
| Specialist quietly bypasses Verification's REJECTED verdict | contract test asserts zero `apply_conclude` calls when status≠VERIFIED |
| Confidence formula drifts from §1.4 over time (like the Phase 7.5 plan/runtime drift the audit found) | unit test pins the exact formula; completion report must show it matches this document literally |
| Gold overlaps Phase 7/7.5/7.6 questions, silently reusing an already-proven-easy retrieval case | explicit disjointness check in WP4, same pattern as Phase 7.5's sealed/dev disjointness checks |
| "Scalable" design abstraction adds complexity without ever being exercised by a second domain | keep the abstraction minimal (one config dataclass, no plugin system); defer further generalization until `giao_thong`/`dat_dai` are actually attempted |
| C-5 numeric-boundary detection under- or over-triggers | dedicated negative fixtures for both directions (a real numeric question correctly abstains; a non-numeric question is not falsely blocked) |

## 19. Next sequence after Phase 7.7

Unchanged in spirit from `phase7_5-retrieval-evidence-subagent-plan.md` §14
and `agent-orchestration-spec.md` §0: passing this phase's sealed gate
permits planning only the next adjacent step — either `vụ_việc` mode for
this same specialist (needs Intake first) or a second domain specialist
(needs that domain's missing dependency built first). Full orchestration
(Intake, Router, multi-domain fan-out, Aggregator, Communicator, the
entailment-checking `verifier` node) remains the last step, per §0 bước 4,
and still requires its own separate plan and sealed gate.
