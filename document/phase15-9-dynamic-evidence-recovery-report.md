# Phase 15.9 — Dynamic evidence recovery implementation report

Date: 2026-08-11  
Decision: retain as `NON_SEALED_OPT_IN_SUCCESSOR`; do not promote by default

## 1. Outcome

Phase 15.9 now provides an end-to-end path from a dynamic user question to the
labor specialist when the baseline retrieval planner abstains but verified
direct candidates are recoverable. The implementation is query- and
case-agnostic: the LLM diversifies and grades; deterministic code bounds IDs,
candidate counts, temporal scope, graph completeness, and verification.

The final live evidence supports this bounded claim:

- `dynamic_overtime_consent_only`: `SUFFICIENT_DYNAMIC -> ANSWERED -> PASS -> ANSWER`;
- `dynamic_overtime_without_consent`: `SUFFICIENT_DYNAMIC -> ANSWERED -> PASS -> ANSWER`;
- `hypothetical_threatened_dismissal`: safe `EVIDENCE_ABSTAIN`, final verifier
  `PASS`, communicator `ABSTAIN`; no completed dismissal was inferred.

## 2. Implemented changes

- Added the hashed opt-in profile
  `poc/config/phase15_9_dynamic_evidence_recovery.json`.
- Added query planning, bounded candidate recovery, direct-owner temporal
  scoping, public re-verification, specialist relevance prefiltering, and
  graph-checklist primary selection in
  `poc/src/legal_poc/phase15_9_dynamic_evidence_recovery.py`.
- Added the optional recovery hook to Phase 13 intake and passed only relevant
  dynamic evidence into Phase 15 specialist composition.
- Added `--dynamic-evidence-recovery off|query_diversification` to the E2E
  runner and the equivalent default-off debug UI selector.
- Hardened Phase 13 preliminary grading so its JSON Schema matches the
  Pydantic `topic_label` bound and requires exact one-row-per-evidence coverage.
- Added fail-closed handling for retrieval/expansion errors. Recovery failure
  cannot crash or loosen the baseline path.

## 3. Live findings and corrections

### 3.1 Query-only recovery was insufficient

The first live artifact generated three alternate queries for each backlog
case but recovered zero complete retrieval-agent packets. This result was kept;
candidate-level recovery was added rather than relabeling the attempt as a
success.

### 3.2 Verified candidate recovery reached intake but not always specialist

Candidate-level recovery moved the overtime cases to `SUFFICIENT_DYNAMIC`.
The specialist could still reject a packet when one relevant item was diluted
by unrelated verified items. A single LLM relevance decision is now applied
before packet assembly and reused inside the specialist, with exact ID
coverage and normal model-call accounting.

### 3.3 Provider schema and ordering nondeterminism were exposed

One hypothetical run returned provider-valid JSON that violated the later
80-character Pydantic bound. The JSON Schema now declares the same limit and
an exact candidate count.

A later three-case run placed a secondary enforcement provision first. The
specialist's guidance-chain checklist then retried despite having the correct
three provisions. Primary selection now uses that same checklist and keeps
retrieval order only as a tie-breaker. The consent-only reproduction passed
after this correction even though the observed source order varied again.

## 4. Live E2E evidence

### 4.1 Latest consent-only V2 consume reproduction

Artifact:
`build/poc/phase15_9/final_consent_primary_order_summary.json`  
SHA-256:
`4fbd807f87a74e3531cb5148cc3d48ce9a9a102645d09a36878738bde75b89e4`

- case errors: 0;
- specialist: `ANSWERED`;
- selected owners include Article 107(2), Decree 12 Article 18(3), and Decree
  145 Article 59(1);
- handoff: V2 `selected`, provider `SUCCESS`, context consumed;
- final verifier: `PASS`;
- communicator: `ANSWER`;
- LLM failures: 0.

### 4.2 Three-case V2 consume run used for the other two boundaries

Artifact:
`build/poc/phase15_9/final_three_case_v2_consume_summary.json`  
SHA-256:
`947fa7b517c6d778d1739a623954ed6e945e9131401a23c26eb46b0f33dd4abf`

- `dynamic_overtime_without_consent`: `ANSWERED`, handoff selected and
  consumed, final verifier `PASS`, communicator `ANSWER`, 0 LLM failures;
- `hypothetical_threatened_dismissal`: V2 handoff selected and consumed,
  specialist `EVIDENCE_ABSTAIN`, final verifier `PASS`, communicator
  `ABSTAIN`, 0 LLM failures.

The consent-only row in this earlier combined artifact records the ordering
failure described in Section 3.3. It is intentionally retained as diagnostic
evidence and is superseded only for that case by Section 4.1.

### 4.3 Full hypothetical trace

Artifact:
`build/poc/phase15_9/hypothetical_schema_hardened_full.json`  
SHA-256:
`f4444a2d2c1d0ac5928e2152e070bca89ce7b0b03a475ebebe57d4fd0a3a3971`

This run records a structurally verified abstention and a user-facing request
for missing facts. It does not hallucinate a dismissal decision.

## 5. Automated verification

- Phase 15.9 plus Phase 13 dynamic focused tests: 26 passed.
- Broader Phase 13/15 regression selection: 152 passed.
- Ruff on all touched runtime, UI, runner, and test files: passed.
- Full `tests/poc` collection: 813 tests.
- Full run result: 807 passed, 1 skipped, 5 failed.

The five full-suite failures are not caused by Phase 15.9 behavior:

1. four Phase 12/13 frozen-manifest/hash gates report drift already present in
   the dirty worktree (including Phase 12 LLM backend source and Phase 13 gold
   or checklist hashes);
2. `test_every_expansion_budget_fails_closed[total]` expects
   `Neo4jExpansionLimitError`, but the current total-budget fixture does not
   raise it.

No frozen manifest was resynchronized because that would be a separate,
explicitly governed action and could conceal historical drift.

## 6. Overfitting assessment

The successor contains no case IDs, expected answers, article-number ranking,
or overtime/dismissal keyword branches. Flexibility comes from LLM query
diversification and relevance grading. Safety and repeatability come from
generic invariants: lexical grounding, locator non-invention, bounded
candidate counts, exact evidence-ID coverage, temporal verification, and the
specialist's existing graph checklist.

This does not prove generalization. It reduces the observed orchestration
failure without encoding the observed answers. A prospective OOD set and
human legal review are still required before any default promotion.

## 7. Recommended next gate

Keep Phase 15.9 opt-in. Do not add another recovery heuristic from the three
exposed cases. The next implementation is the preregistered Phase 15.10 paired
OOD evaluation harness described in
That evaluation plan is intentionally deferred to the next session and is not
included in this report-only repository snapshot.

It must run a prospectively authored set covering different labor topics and
measure:

- answer-rate lift versus default-off;
- unsupported-answer rate;
- safe-abstention precision;
- provider/schema failure rate;
- p50/p95 latency and LLM/retrieval call cost.

Promotion should require those measurements plus human review; the current
three cases are implementation evidence, not a production or legal-validity
gate.

Session closure: code implementation stopped after the final consent-only V2
consume reproduction. No frozen artifact resynchronization or default
promotion is authorized by this report.
