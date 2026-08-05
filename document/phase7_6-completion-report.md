# Phase 7.6 Completion Report — Deterministic Verification Component

Date: `2026-07-30`

Machine decision: `GO_NEXT_LEGAL_SPECIALIST_COMPOSITION`

Claim ceiling: `TECHNICAL_PASS_FOR_RETRIEVAL_EVIDENCE_TO_VERIFICATION_COMPOSITION`

Independent legal sign-off: `false`

Full multi-agent authorized: `false`

Next composition authorized:
`Retrieval/Evidence Subagent → Verification → one bounded, legal-text-only
domain specialist`

## 1. Outcome

The Phase 7.6 deterministic Verification component, planned in
`phase7_6-verification-plan.md`, passed every frozen gate on the first
implementation:

- deterministic negative safety: `17/17`, zero model calls;
- dev cohort: `24/24`, zero model calls;
- three cache-bypassed fresh dev runs: `24/24` each, byte-identical
  substantive signatures;
- replacement sealed cohort: `12/12`, executed exactly once, never used for
  tuning;
- deterministic sealed replay: identical expected and actual run-ID hashes.

The authoritative outcome is:

```text
GO_NEXT_LEGAL_SPECIALIST_COMPOSITION
```

This is a technical pass for one isolated, model-free verification
component. It does not authorize a Legal Specialist, Aggregator,
Communicator, LegalOpinion generation or full multi-agent orchestration, and
it is not independent legal validation.

## 2. Implemented component

`VerificationChecker` (`poc/src/legal_poc/verification.py`) takes a Phase 7.5
R4 `RetrievalAgentOutput` and independently re-derives, using only direct
Neo4j reads, whether its evidence is still valid:

- **existence** — every cited owner/Dieu/Khoan/Diem/PhienBan ID is resolved
  against the live graph by label, not trusted from the packet;
- **temporal applicability** — the citation's recorded status is compared
  against the live `PhienBan` node's current status, and eligibility at
  `as_of_date` is independently recomputed from the citation's own
  hieu_luc_tu/hieu_luc_den using the locked Phase 6/7 dated/undated policy
  values (not a reimplementation of that policy — the values themselves are
  read from the frozen `Neo4jConfig`/`Phase7Config`);
- **quote/extract exactness** — the item's `text_sha256` and every extract's
  `text_sha256` are recomputed against a fresh read of the live source text,
  and every extract is re-checked for literal substring membership;
- **provenance-hash integrity** — the packet's own recorded
  owner/citation/text-hash/graph-paths/graph-edges are rehashed and compared
  to `provenance_sha256`, and every recorded graph edge ID is independently
  confirmed to still resolve live in Neo4j.

The component holds only a `Neo4jStore` for direct reads. It never imports or
calls `LocalExactRetriever.retrieve` or `Neo4jRetriever.expand`, and it makes
zero model calls — this is enforced by tests, not just documentation
(`tests/poc/test_verification.py::test_verification_checker_never_calls_retrieval_or_expansion`,
`::test_verification_module_never_imports_a_model_client`). It never widens a
rejection into a pass: any unexpected exception during checking is itself a
recorded defect (`MALFORMED_INPUT_STATE`), never a silent skip.

`ABSTAIN` inputs are passed through unchanged only after their own envelope
is confirmed well-formed; a corrupted abstention (e.g. an emptied
`abstention_reasons`) is rejected, not passed through.

## 3. Scoping decisions made during implementation

Two decisions were made while implementing that narrow or clarify the plan
without changing any locked upstream contract:

1. **No separate `seen_regression` cohort for this first version.** Phase
   7.6 R1 has no prior sealed history of its own to recover (unlike Phase
   7.5, which existed specifically to recover an exposed Phase 7 miss).
   Running all 36 Phase 7.5 R4 questions — including the 12 already reserved
   for Phase 7.6's own sealed cohort — before freeze would have executed the
   sealed questions during tuning, which is exactly what the sealed protocol
   forbids. The dev cohort (24 fixtures, all three domains) already exercises
   every clean acceptance path; a `seen_regression` cohort becomes meaningful
   starting with any future Phase 7.6 remediation, exactly as it only started
   to matter for Phase 7.5 once Phase 7 existed as prior history.
2. **Four defect reasons are unit-tested with synthetic inputs rather than
   exercised through the corrupted-`RetrievalAgentOutput` integration
   harness:** `MALFORMED_INPUT_STATE` (no real packet can trigger it; it is
   the fail-closed handler for an unexpected exception), and
   `TEMPORAL_WINDOW_UNDATED_AMBIGUOUS` / `TEMPORAL_WINDOW_NOT_YET_EFFECTIVE` /
   `TEMPORAL_WINDOW_EXPIRED`. The real Phase 7.5 R4 gold corpus used here has
   `temporal_status="unverified"` and unbounded (`null`) `hieu_luc_tu`/
   `hieu_luc_den` on every citation, so no real, honestly-constructed packet
   in this corpus can exhibit a bounded dated window; fabricating one would
   require corrupting multiple fields into an unrealistic combination rather
   than one clean field mutation. These four reasons are instead each given a
   dedicated exercising unit test with a synthetic `EvidenceItem`
   (`tests/poc/test_verification.py`), and the closed-enum-coverage meta-test
   (`test_all_defect_reasons_are_exercised_somewhere`) keeps the enum and the
   test suite from drifting apart the way the Phase 7.5 audit found the plan
   and runtime had drifted.

Neither decision touches Phase 6/7/7.5 contracts, ranking, filters, or
budgets, and both are recorded here rather than silently implemented.

## 4. No-hardcode and benchmark controls

The gold fixtures reuse Phase 7.5 R4's already-vetted question text verbatim
— dev/negative fixtures reuse the Phase 7.5 R4 **dev**-split questions (24)
and Phase 7.5 R1 negative-fixture questions; the sealed cohort reuses only
the Phase 7.5 R4 **sealed**-split questions (12), which are disjoint by
question from every dev/negative fixture. No new legal targets, provision
IDs, or expected citations were authored — a corrupted fixture's "expected
defect" is a property of the corruption generator (e.g. "rename this ID"),
not a hand-picked legal answer, and the generator itself is a pure,
single-field mutation of a real, live-verified `RetrievalAgentOutput`.

Since Phase 7.6 measures classification (does verification correctly accept
or reject), not retrieval quality, reusing Phase 7.5's already-frozen and
already-scored questions does not leak retrieval-quality test coverage; it
only reuses them as a substrate to build known-valid and known-corrupted
`RetrievalAgentOutput` objects.

## 5. Frozen contracts

The final freeze hash is:

`7d4d1e7a69598e7687529828bdd7a6eed05b2f96b3153bf5488df3337db569e8`.

Key frozen hashes:

| Contract | SHA-256 |
|---|---|
| Phase 7.6 config | `ae7656fb8842f4b43a7b4f6a9e01f033640f8d2bc321f8f9a895d5c119d28478` |
| Phase 7.6 gold | `4180518fd59d0c802a26632b1f96f11fc350851d634b2051fe018623b12a3a73` |
| Phase 7.6 gold manifest | `7af9cac30f8cda5094c6fbd50136eddd2dfe5e3c561c07d7cab6c15a01475f79` |
| Phase 7.6 runtime source (`verification.py`) | `0bc9ee5852284a59874cacfedacbcffa930cbb8758337773fe7a4e0b6dfc5570` |
| Phase 7.6 models source | `be78c71ac51032d56ceaa598dc5350358b32091e731b27c01e39c14a777f2a65` |
| Phase 7.5 R1 config (consumed, unmodified) | `e4efe5e94377193295f5289bcbff54ac674b4b211b62069de87b66b26867dade` |
| Phase 7.5 R1 gold (consumed, unmodified) | `f0d1786c8c06ea4c95265b26647b619306216a97c34e3d57f516be68183284f2` |
| Phase 7.5 R1 sealed report (consumed, unmodified) | `4bb53175038b6a04e4fcfe8a9158b582305f919179a4271d176e4d262397c10d` |
| Phase 7.5 R1 final report (consumed, unmodified) | `507d24273aea1d6d2e898df4b82fc6c32e7de67fecc8c835be3173d08863f9fa` |

The freeze also includes `pyproject.toml`, `uv.lock`, and every generated
Phase 7.6 report existing before the sealed run. Runtime, config, gold,
manifests, and dependency contracts were not changed after this freeze.

`validate_verification_contracts` re-checks all five Phase 7.5 R1 hashes,
fixture-count/domain-coverage minimums, and sealed/dev-negative question
disjointness on every `VerificationRuntime` construction — this is a runtime
gate, not just a documented invariant.

## 6. Evaluation results

| Cohort | Size | Accuracy | Zero model calls | Result |
|---|---:|---:|---|---|
| Negative (deterministic safety) | 17 | `1.0000` | `true` | PASS |
| Dev | 24 | `1.0000` | `true` | PASS |
| Replacement sealed | 12 | `1.0000` | `true` | PASS |

The negative cohort covers one deliberately corrupted scenario per defect
category (`OWNER_NOT_FOUND` ×3, `TEMPORAL_STATUS_MISMATCH` ×2,
`GRAPH_EDGE_STALE` ×2, `ENVELOPE_INCONSISTENT` ×2 — one on a READY envelope,
one on an ABSTAIN envelope — and one fixture each for `DIEU_NOT_FOUND`,
`KHOAN_NOT_FOUND`, `DIEM_NOT_FOUND`, `VERSION_NOT_FOUND`,
`TEXT_HASH_MISMATCH`, `EXTRACT_HASH_MISMATCH`, `EXTRACT_NOT_SUBSTRING`,
`PROVENANCE_HASH_MISMATCH`), 17 fixtures total, every one correctly rejected
with its expected reason present.

The dev cohort (8/domain × 3 domains) mixes real clean `VERIFIED` outputs,
real clean `PASSTHROUGH_ABSTAIN` outputs (reused Phase 7.5 R1 negative
fixtures that abstain before any retrieval call), and a further sample of
corrupted fixtures, all classified correctly.

## 7. Stability and sealed integrity

All three fresh dev runs bypassed the retrieval cache and returned the same
final verification signature:

`8779e32f5ac560aacee632035819ecd4d980d7a4898efee1f5dfa98bcdda7085`
(fresh-stability report hash; `fresh_stability: 1.0`, `run_passes: [true,
true, true]`).

The sealed execution ledger records exactly one execution and
`sealed_used_for_tuning=false`. The sealed report passed `12/12`.
Post-run deterministic replay produced identical expected and actual run-ID
hashes:

`7fc0bef42883ccdda4458b40e38df0a44a112b88d0ae5bcbe4bc60798ec6d1c9`.

No corruption fixture, threshold, expected defect reason, or budget was
changed after the sealed result.

## 8. Performance

Since there is no model call in the critical path, Verification's own check
latency is sub-second across every cohort:

| Cohort | n | p50 (ms) | p95 (ms) | max (ms) |
|---|---:|---:|---:|---:|
| Negative | 17 | 43.5 | 121.2 | 121.2 |
| Dev | 24 | 35.6 | 41.9 | 233.5 |
| Sealed | 12 | 37.3 | 44.3 | 44.3 |

These figures measure `VerificationChecker.verify` only. Total wall time per
fixture also includes producing the underlying `RetrievalAgentOutput`
through the real Phase 7.5 R4 agent (planner-bound, per
`phase7_5-completion-report.md` §7); Verification adds negligible latency on
top of that.

## 9. Test evidence

- full `tests/poc` suite: `245 passed, 1 skipped` (210 prior + 35 new Phase
  7.6 tests);
- `tests/poc/test_verification.py`: `35 passed` — schema/strict-model
  invariants, no-model/no-retrieval-call static contract checks, per-reason
  existence/temporal/quote/provenance/envelope unit tests against a
  duck-typed fake Neo4j store, fail-closed exception handling, and
  structural corruption-generator tests;
- Ruff over `poc/src/legal_poc/verification*.py`,
  `poc/scripts/20_phase7_6_verification.py`, and the new test file: PASS;
- `uv lock --check`: PASS; `uv pip check` (78 packages): PASS;
- real Neo4j (`legal-poc-neo4j`, same content-hash-locked database as
  Phase 6/7/7.5) exercised in every negative/dev/stability/sealed run — no
  mocked database in the integration cohorts.

## 10. Authoritative artefacts

Implementation:

- `poc/src/legal_poc/verification_models.py`;
- `poc/src/legal_poc/verification.py`;
- `poc/src/legal_poc/verification_eval.py`;
- `poc/scripts/20_phase7_6_verification.py`;
- `poc/config/phase7_6_verification.yaml`;
- `poc/gold/phase7_6_verification.yaml`;
- `poc/gold/phase7_6_verification_manifest.json`;
- `tests/poc/test_verification.py`.

Generated records are under `build/poc/phase7_6/`:

- `negative_report.json`;
- `dev_report.json`;
- `fresh_stability_report.json`;
- `dev_freeze.json`;
- `sealed_state.json`;
- `sealed_report.json`;
- `phase7_6_run.json`.

The final machine run hash is:

`d53f89b223f6606746c2d7d01ce8427245d0fd535749f9067a7fe667faf95f8e`.

## 11. Next allowed work

Per `phase7_5-retrieval-evidence-subagent-plan.md` §14 step 3, the next step
is to design and test mounting the proven
`Retrieval/Evidence Subagent → Verification` pair inside **one bounded
domain specialist**, initially legal-text-only and without formulas,
procedures, or penalty tables. That composition needs its own contracts,
negative tests, dev cohort, and promotion gate, following the same
freeze/sealed protocol used here and in every prior phase.

Still blocked:

- LegalOpinion generation or any user-facing legal answer;
- Aggregator, Communicator, or Router/Intake;
- full multi-agent orchestration;
- claims of legal correctness or production readiness.

Independent legal review and data/licensing review remain mandatory before
any legal-reviewed or externally deployable claim.
