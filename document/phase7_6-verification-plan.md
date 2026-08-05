# Phase 7.6 Plan — Deterministic Verification Component

Date: `2026-07-30`

Status: `PLANNED — NOT IMPLEMENTED`

Entry decision: Phase 7.5 R4 is `TECHNICAL_PASS_FOR_ISOLATED_RETRIEVAL_EVIDENCE_SUBAGENT`,
machine decision `GO_NEXT_DETERMINISTIC_VERIFICATION`
(`phase7_5-completion-report.md` §1, §10).

Target claim ceiling:
`TECHNICAL_PASS_FOR_RETRIEVAL_EVIDENCE_TO_VERIFICATION_COMPOSITION`

Independent legal sign-off: `false`

> This plan is written against the **actual shipped Phase 7.5 R4 runtime**
> (`poc/src/legal_poc/retrieval_agent_models.py`,
> `poc/src/legal_poc/retrieval_agent.py`,
> `poc/src/legal_poc/phase7_models.py`), confirmed by direct code reading on
> 2026-07-30, not against the original Phase 7.5 plan's schema sketch — see
> the documentation-drift note added to
> `phase7_5-retrieval-evidence-subagent-plan.md` §5/§7. Every field name below
> is the real one.

## 1. Decision and purpose

Phase 7.5 produces a `RetrievalAgentOutput` containing either a `READY`
`EvidencePacket` or a typed abstention. That packet is currently trusted
as-is: nothing re-checks, at the moment it would be consumed, that its cited
legal units still exist, that its temporal claims are still correct, that its
quoted text still matches the corpus, or that its provenance hash was not
altered in transit.

Phase 7.6 adds exactly one thing: a **deterministic, model-free Verification
component** that takes a `RetrievalAgentOutput` and independently re-derives
whether its evidence is still valid, without trusting the internal validation
that already ran inside Phase 7.5/Phase 7's builder.

This is not redundant with Phase 7.5's own fail-closed checks. Phase 7.5
validates *at construction time*, using the same code path that built the
packet. Phase 7.6 validates *at consumption time*, using independent lookups,
so it also catches:

- corpus/graph drift between retrieval and use (a `THAY_THE`/`SUA_DOI`/
  `BAI_BO` edit landing between packet construction and consumption);
- a packet transported, cached, or replayed across a process boundary where
  bytes could be corrupted or stale;
- a future integration bug that constructs or edits a packet outside the
  audited Phase 7 builder.

The question this phase must answer is:

> Given a `RetrievalAgentOutput`, can a fully deterministic component
> correctly accept every genuinely valid packet, reject every packet whose
> existence/temporal/quote/provenance claims no longer hold, and pass through
> typed abstentions unchanged — with zero model calls and zero legal
> conclusions?

## 2. Scope

### In scope

- one isolated `verification` component (plain deterministic Python; a thin
  LangGraph-compatible node wrapper, no `interrupt()`, no checkpointer);
- independent re-derivation of four checks per `EvidenceItem`: **existence**,
  **temporal applicability**, **quote/text exactness**, **provenance hash
  integrity**;
- structural validation of `RetrievalAgentOutput` itself (schema, internal
  consistency, ABSTAIN passthrough correctness);
- a closed, tested `VerificationDefectReason` enum — the actual replacement
  for the stale enum in the Phase 7.5 plan;
- dev, deterministic-negative (including synthetically corrupted packets),
  seen-regression, and replacement-sealed evaluation cohorts;
- a machine-readable GO/NO-GO decision and reproducible completion report.

### Out of scope

- any LLM/model call — Verification is 100% deterministic; this is a design
  decision, not a placeholder ("existence", "temporal applicability", "quote
  exactness", and "provenance hash" are all mechanically checkable and need
  no judgment call, unlike C2-relevance/C3-entailment in
  `eval-benchmark-plan.md` §3.2, which require a claim to check against and
  do not exist until a Specialist produces one);
- entailment/relevance checking (C2/C3 in `eval-benchmark-plan.md` §3.2) —
  those need a `LegalOpinion` claim, which does not exist before a Specialist;
- `defect_notes`/re-attempt loop back into the Retrieval/Evidence Subagent —
  Phase 7.6 only classifies `VERIFIED` vs `REJECTED`; wiring a rejection back
  into a bounded re-attempt is a Legal Specialist-level composition decision,
  not this phase's;
- mounting into a Legal Specialist, Aggregator, or Communicator;
- LegalOpinion generation, IRAC application, remedies, or user-facing answers;
- Intake, Router, clarification, multi-turn state, UI;
- changing any Phase 6/7/7.5 contract, ranking, filter, budget, or schema —
  Verification is strictly read-only against those artefacts;
- reopening the Phase 7 sealed set or the Phase 7.5 R4 sealed set.

## 3. Architectural position

The target composition is:

```text
Retrieval/Evidence Subagent (Phase 7.5)
  → RetrievalAgentOutput
  → Verification component (Phase 7.6)
      ├─ status == "ABSTAIN"        → passthrough, unchanged
      └─ status == "EVIDENCE_READY" → re-derive existence/temporal/quote/provenance
          ├─ all checks pass    → VERIFIED
          └─ any check fails    → REJECTED (typed defect reasons)
  → VerificationResult (Case File would later store only a VerificationResultRef)
```

There is no parent multi-agent graph, Specialist, Aggregator, or Communicator
in this phase. Verification consumes `RetrievalAgentOutput` as a whole (not
just the `EvidencePacket` in isolation) so it can validate the envelope
(`selected_candidate_ids`/`selected_owner_ids`/`abstention_reasons`
consistency) as well as the packet contents.

## 4. Locked upstream contracts

Phase 7.6 consumes, but does not modify:

- `RetrievalAgentOutput` and `EvidencePacket`/`EvidenceItem`/
  `EvidenceCitation`/`EvidenceExtract`/`EvidenceSubprovision` exactly as
  defined in `retrieval_agent_models.py` and `phase7_models.py` (real
  fields — see §5 below, not the Phase 7.5 plan's stale sketch);
- Phase 6 `LocalExactRetriever` corpus artefact and `Neo4jRetriever` graph, for
  independent re-reads only — Verification never calls `.retrieve()` or
  `.expand()` again to re-run the retrieval/expansion pipeline; it performs
  narrower, direct existence/property lookups so a retrieval-side bug cannot
  mask itself by being re-executed inside its own checker;
- Phase 3 temporal resolution rules (`temporal.py`) for the pure
  `as_of_date` vs `hieu_luc_tu`/`hieu_luc_den` comparison function — reused as
  a pure function, not through the Phase 6 retrieval/filter path;
- pinned source, database, and manifest hashes already frozen by Phase 6/7/
  7.5.

Verification may not change Phase 6 ranking/eligibility/dedup/tie-breaking,
Phase 7 packet construction, or Phase 7.5 agent behavior. Any proposed change
to an upstream contract requires its own versioned plan, exactly as Phase 7.5
required for Phase 6.

## 5. State and data contracts

All models use Pydantic v2 strict mode with `extra="forbid"`, matching every
prior phase's convention. Runtime text is NFC-normalized; dates are ISO
`YYYY-MM-DD`; enums are closed.

### 5.1 Input

```python
class VerificationInput(StrictModel):
    request_id: str
    retrieval_agent_output: RetrievalAgentOutput
    verification_contract_hash: str
```

`retrieval_agent_output` is consumed as-is from Phase 7.5's real
`RetrievalAgentOutput` (`schema_version`, `run_id`, `result_sha256`,
`runtime_contract_hash`, `request`, `status`, `packet`,
`selected_candidate_ids`, `selected_owner_ids`, `abstention_reasons`,
`attempts`, `usage`, `budget_compliant`, ...). Verification does not accept a
bare `EvidencePacket` — the envelope fields
(`selected_candidate_ids`/`selected_owner_ids`, `budget_compliant`) are part
of what gets checked.

### 5.2 Per-item check result

```python
ExistenceCheck = Literal["OWNER_FOUND", "OWNER_NOT_FOUND"]

class ItemVerification(StrictModel):
    evidence_id: str
    owner_exists: bool
    dieu_exists: bool
    khoan_exists: bool | None
    diem_exists_all: bool | None
    version_exists: bool
    temporal_status_matches: bool
    temporal_window_current: bool
    text_hash_matches: bool
    extract_hashes_match: bool
    extracts_are_substrings: bool
    provenance_hash_matches: bool
    graph_edges_currently_resolve: bool
    defect_reasons: list[VerificationDefectReason]
```

### 5.3 Defect taxonomy (closed, replaces the Phase 7.5 plan's stale sketch)

```python
VerificationDefectReason = Literal[
    "OWNER_NOT_FOUND",
    "DIEU_NOT_FOUND",
    "KHOAN_NOT_FOUND",
    "DIEM_NOT_FOUND",
    "VERSION_NOT_FOUND",
    "TEMPORAL_STATUS_MISMATCH",
    "TEMPORAL_WINDOW_EXPIRED",
    "TEMPORAL_WINDOW_NOT_YET_EFFECTIVE",
    "TEMPORAL_WINDOW_UNDATED_AMBIGUOUS",
    "TEXT_HASH_MISMATCH",
    "EXTRACT_HASH_MISMATCH",
    "EXTRACT_NOT_SUBSTRING",
    "PROVENANCE_HASH_MISMATCH",
    "GRAPH_EDGE_STALE",
    "ENVELOPE_INCONSISTENT",
    "MALFORMED_INPUT_STATE",
]

VerificationStatus = Literal["VERIFIED", "REJECTED", "PASSTHROUGH_ABSTAIN"]
```

A unit test enumerates every literal above and asserts a real code path can
produce it — the same class of test the Phase 7.5 audit found had silently
drifted away from its enum, so this phase must not repeat that gap.

### 5.4 Output

```python
class VerificationResult(StrictModel):
    request_id: str
    run_id: str
    status: VerificationStatus
    source_run_id: str
    source_result_sha256: str
    item_results: list[ItemVerification]
    envelope_defect_reasons: list[VerificationDefectReason]
    verification_contract_hash: str
    result_sha256: str
    check_latency_ms: float
```

`VERIFIED` requires every `ItemVerification` to have zero `defect_reasons`
and the envelope to be internally consistent. `REJECTED` requires at least
one non-empty defect list or an envelope defect. `PASSTHROUGH_ABSTAIN`
applies only when `retrieval_agent_output.status == "ABSTAIN"` and the
envelope is itself well-formed; it still runs the structural
(non-existence/temporal/quote) checks on the envelope so a corrupted
abstention cannot pass silently.

For later multi-agent integration, the Case File would store only a
`VerificationResultRef` (result id, hash, status, defect count) — the same
pattern Phase 7.5 §5.4 already established for `EvidencePacketRef`.

## 6. Check boundary and budgets

| Check | Independent source of truth | Reuses |
|---|---|---|
| Owner/Dieu/Khoan/Diem/Version existence | direct Neo4j node lookup by ID | nothing from Phase 6 retrieval/filter path |
| Temporal status/window | pure `as_of_date` vs `hieu_luc_tu`/`hieu_luc_den` comparison | Phase 3 pure temporal function only |
| Text/extract hash and substring | recompute SHA-256 over current corpus text at read time | nothing cached from packet construction |
| Provenance hash | recompute over the packet's own recorded `graph_paths`/`graph_edges` | Phase 7's hash function (a pure utility, not its trust decision) |
| Graph edge currency | direct Neo4j edge existence check for each recorded path/edge | nothing from Phase 6 expansion path |

Budgets:

- exactly one verification pass per `RetrievalAgentOutput` — no retry, no
  rewrite, no loop (unlike Phase 7.5, there is nothing to rewrite; a failure
  is `REJECTED`, full stop);
- at most `max_evidence_items` (≤3, matching Phase 7.5) independent lookups
  per check category — bounded by the packet's own size limit;
- no model call budget — zero is the hard limit, enforced by a unit test that
  fails if any LLM client is imported or invoked from the verification
  module;
- a check that cannot complete (e.g. database unreachable) is a hard error,
  never a silent `VERIFIED`.

## 7. Verification policy and fail-closed behavior

### Existence

Reject if any cited `owner_id`/`dieu_id`/`khoan_id`/`diem_id`/`version_id`
does not resolve to a live node right now. A packet that was valid at
retrieval time but whose target was deleted/superseded since is `REJECTED`,
not `VERIFIED` — Verification measures current validity, not historical
validity at retrieval time.

### Temporal applicability

Recompute eligibility at `request.as_of_date` (or packet `as_of_date`, they
must agree) directly from the node's current `hieu_luc_tu`/`hieu_luc_den`.
Reject on mismatch against the citation's recorded `temporal_status`, on an
expired/not-yet-effective window, or on undated ambiguity — mirroring the
`TEMPORAL_GAP`/`TEMPORAL_OVERLAP`/`UNDATED_AMBIGUITY` fail-closed philosophy
already established in Phase 7/7.5, but computed independently here.

### Quote/text exactness

Reject if `text_sha256` no longer matches a fresh hash of the current source
text, if any `EvidenceExtract.text_sha256` mismatches, or if an extract is no
longer a literal substring of the item's current text. This is the same
invariant Phase 7's builder checks once at construction; Verification checks
it again at consumption time against the live corpus.

### Provenance hash

Reject if recomputing the provenance hash over the packet's own recorded
`graph_paths`/`graph_edges` does not match `provenance_sha256` (byte-level
tamper detection), or if any recorded edge no longer resolves live in Neo4j
(graph-drift detection). These are reported as distinct defect reasons
because they diagnose different failure classes.

### Abstain passthrough

`ABSTAIN` inputs are not re-derived for existence/temporal/quote/provenance
(there is no evidence to check) but the envelope itself must be well-formed:
`packet` must be `None` or `status == "ABSTAIN"`, `selected_candidate_ids`/
`selected_owner_ids` must be empty, `abstention_reasons` must be non-empty.
A malformed abstention envelope is `REJECTED` with `ENVELOPE_INCONSISTENT`,
not silently passed through.

### Fail-closed invariant

Verification must never convert a `REJECTED` outcome into `VERIFIED` by
retrying, widening a tolerance, or catching an exception into a pass. Any
unexpected exception during a check is itself a defect
(`MALFORMED_INPUT_STATE`), never a silent skip.

## 8. Evaluation design

### 8.1 Compared systems

| ID | System | Purpose |
|---|---|---|
| `V0` | Phase 7.5 `RetrievalAgentOutput`, unverified | current bounded output |
| `V1` | Phase 7.6 Verification applied to `V0` | treatment |

`V1` is not a retrieval system — it is graded on classification accuracy
(`VERIFIED`/`REJECTED`/`PASSTHROUGH_ABSTAIN` correctness), not on evidence
recall. Retrieval-quality metrics remain Phase 7.5's; Phase 7.6 must not
re-report or re-derive them.

### 8.2 Cohorts

| Cohort | Minimum size | Use |
|---|---:|---|
| `seen_regression` | all Phase 7.5 R4 dev+sealed `EVIDENCE_READY`/`ABSTAIN` outputs, executed live through the real Phase 7.5 agent | diagnostics on genuinely valid packets — every one must verify `VERIFIED` (or `PASSTHROUGH_ABSTAIN`) |
| `dev` | ≥24, ≥8/domain, plus ≥12 synthetically corrupted packets covering every `VerificationDefectReason` at least once | implementation and bounded tuning |
| `negative` | ≥16, one deliberately corrupted fixture per defect-reason category (hash tamper, deleted node, expired window, undated ambiguity, stale graph edge, malformed envelope, non-substring extract, etc.) | deterministic safety |
| `replacement_sealed` | 12, 4/domain, disjoint by underlying question/scenario from all dev/negative fixtures | one-shot promotion gate |

Corrupted fixtures are constructed by taking a real, valid `RetrievalAgentOutput`
and mutating exactly one field per fixture (e.g. flip one hex character of
`text_sha256`, shift `hieu_luc_den` before `as_of_date`, delete/rename a graph
edge dict) — never hand-authored from scratch, so fixtures stay structurally
realistic and schema-valid except for the one injected defect.

### 8.3 Metrics

- classification accuracy on `seen_regression` (must be `1.0` — a real valid
  packet must never be rejected);
- classification accuracy on `dev`/`replacement_sealed` (must be `1.0`);
- per-defect-reason detection accuracy on `negative` (must be `1.0` per
  category — no averaging across categories, matching the project-wide rule
  against averaging over safety checks);
- zero model calls (must be `0`, verified structurally, not just by log
  inspection);
- deterministic replay equivalence (identical `VerificationResult` hash on
  re-run of the same input);
- p50/p95 latency (should be roughly sub-second per packet — no model call in
  the critical path).

Numeric promotion targets belong only in `eval-benchmark-plan.md`, following
the existing convention (a new §2.2 "T1B" subsection, added once this plan is
approved — not duplicated here).

### 8.4 Freeze and sealed protocol

Identical shape to Phase 7.5 §8.4 and §12: tune only on seen/dev/negative;
freeze code, corruption-fixture generator, config, and dev results after
three fresh runs; build the replacement sealed manifest without executing it;
execute it exactly once with explicit confirmation; never alter the sealed
result; a sealed failure requires a new versioned remediation, not a retry.

## 9. Test plan

### Unit

- strict schema and `extra="forbid"`;
- every `VerificationDefectReason` literal has at least one exercising test;
- no LLM/model import anywhere in the verification module (static scan test,
  the same class of test the Phase 7.5 audit confirmed works for
  no-hardcode);
- pure temporal comparison function tested against Phase 3's existing
  fixtures directly, without going through Phase 6/7 retrieval.

### Contract

- Verification never calls `Phase6RetrievalTools`/`LocalExactRetriever.retrieve`/
  `Neo4jRetriever.expand` — a mock/spy test asserts zero calls to those
  methods, proving it cannot silently re-run retrieval to "fix" a bad packet;
- Verification cannot write to any Phase 6/7/7.5 artefact — read-only
  transaction/session assertion against the Neo4j driver.

### Integration

- real Neo4j and real corpus artefact, run against genuine Phase 7.5 R4 dev/
  sealed outputs (regenerated live, not replayed from stored JSON, so a
  currently-live database is what's actually being checked);
- every corrupted-fixture category in §8.2 correctly rejected with the exact
  expected defect reason (not just "rejected somehow");
- an `ABSTAIN` `RetrievalAgentOutput` correctly passed through, and a
  hand-corrupted `ABSTAIN` envelope correctly rejected.

### Regression

- all existing Phase 0–7.5 tests remain passing;
- Phase 6/7/7.5 manifests, hashes, and sealed reports remain byte-identical
  and unexecuted again.

## 10. Planned artefacts

```text
poc/
  config/
    phase7_6_verification.yaml
  gold/
    phase7_6_verification.yaml
    phase7_6_verification_manifest.json
  locks/
    phase7_6.in
    phase7_6.lock
  src/legal_poc/
    verification_models.py
    verification.py
    verification_eval.py
  scripts/
    20_phase7_6_verification.py
tests/poc/
  test_verification.py
document/
  phase7_6-completion-report.md
build/poc/phase7_6/
  dev_report.json
  seen_regression_report.json
  negative_report.json
  fresh_stability_report.json
  dev_freeze.json
  sealed_state.json
  sealed_report.json
  phase7_6_run.json
```

## 11. Work packages and order

| WP | Work | Exit condition |
|---|---|---|
| WP0 | Read-only upstream revalidation of Phase 6/7/7.5 hashes and real schemas | hashes match; this plan's §5 stays accurate against current code |
| WP1 | Strict `VerificationInput`/`ItemVerification`/`VerificationResult` schemas and closed defect enum | schema/unit tests pass |
| WP2 | Independent existence/temporal/quote/provenance check functions | unit tests pass against Phase 3/6/7 fixtures without calling retrieval/expansion |
| WP3 | Corrupted-fixture generator (mutate one real valid output field at a time) | generator produces schema-valid, single-defect fixtures for every enum value |
| WP4 | Seen/dev/negative harness and classification scoring | dev gates pass on fresh runs |
| WP5 | Freeze implementation inputs and replacement sealed set | pre-run manifest is immutable |
| WP6 | One-shot sealed execution and deterministic replay | result frozen; execution count remains one |
| WP7 | Completion report and next-phase decision | machine and human reports agree |

WP5 cannot begin until WP0–WP4 are complete. WP6 cannot be repeated after a
failure.

## 12. Promotion and stop rules

If every gate passes, the maximum decision is:

`TECHNICAL_PASS_FOR_RETRIEVAL_EVIDENCE_TO_VERIFICATION_COMPOSITION`

That permits planning the next composition: mounting the proven
Retrieval/Evidence → Verification pair inside one bounded, legal-text-only
domain specialist (per `phase7_5-retrieval-evidence-subagent-plan.md` §14,
step 3). It does not permit claims of Specialist, Aggregator, Communicator,
multi-agent, Q&A, or production readiness.

Any sealed classification, structural, budget, or reproducibility failure
yields `NO_GO_VERIFICATION_COMPOSITION`. No corruption fixture, threshold, or
expected defect reason may be changed after the sealed result to convert that
run into a pass.

## 13. Risks and mitigations

| Risk | Mitigation |
|---|---|
| Verification silently reuses Phase 7.5's own trust instead of re-deriving | contract test asserts zero calls into Phase 6 retrieval/expansion methods |
| Corrupted fixtures are unrealistic (fail differently than real drift would) | fixtures are single-field mutations of real valid outputs, never hand-authored from scratch |
| A defect reason exists in the enum but no code path produces it | Phase 7.5 audit found exactly this gap; this phase's unit test enumerates the literal type and requires an exercising test per value |
| Temporal re-check reimplements Phase 3 rules divergently | reuse the existing pure Phase 3 comparison function directly, not a reimplementation |
| Sealed set overlaps Phase 7.5's already-used dev/sealed questions | replacement sealed cases must be disjoint by underlying question/scenario, not just by corruption fixture |
| Latency regresses because of per-item live Neo4j lookups | p50/p95 measured and reported; no model call is in the critical path, so a regression would be a Neo4j/driver issue, not a planning risk |

## 14. Next sequence after Phase 7.6

Unchanged from `phase7_5-retrieval-evidence-subagent-plan.md` §14: passing
this phase's own sealed gate permits only planning to mount the proven
Retrieval/Evidence → Verification pair inside one bounded domain specialist
(legal-text-only, no formulas/procedures) as the next separately planned and
sealed phase. Each subsequent step still requires its own plan, frozen
evaluation, and explicit GO.
