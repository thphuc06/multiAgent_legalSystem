# Phase 15.2a — Evidence-readiness diagnostic report

Date: 2026-08-08

Outcome: `DIAGNOSTIC_COMPLETE`; remediation state:
`PROTOCOL_CHANGE_REQUIRED`.

## 1. Claim boundary

This subphase explains the live `EVIDENCE_ABSTAIN`. It does not change or
validate retrieval, relax temporal safety, establish legal correctness, or
advance the proposal's multi-domain Phase 15.2.

- Diagnostic contract ID:
  `c824a9578a9493fdef8e6e82341f17c08caa9a311ca798d2c67139b9f259d31f`.
- Implementation freeze ID:
  `03ee8d0d638eb8bc2aa75b5918ea8af32570e38340bff95a020d58bcf3944524`.
- Query SHA-256:
  `c4a1427074c825da1090cfd84b67cbaa04d2cdc650fc02805fb291f83b85f02e`.

The serializer, tests, plan, and protected-input inventory were frozen before
either live run. Each profile ran once with cache bypass. No request, evidence,
candidate identifier, model response, or rewritten query was persisted.

## 2. Implementation verification

- Focused new and upstream tests: `87/87 passed`.
- New runtime/test Ruff checks: passed.
- Redaction and tamper-detection tests: passed.
- Phase 15.1 frozen hashes: unchanged.
- Protected retrieval source files: unchanged.

`phase15_diagnostics.py` serializes only hashes, counts, booleans, timings, and
bounded reason codes from the already captured specialist execution. It does
not replay retrieval.

## 3. Live comparison

| Observation | `baseline_r2` | `round18_experimental` |
|---|---:|---:|
| Retrieval hits | 5 | 5 |
| Expanded paths / edges | 11 / 11 | 12 / 12 |
| Temporal ambiguities | 18 | 22 |
| Candidate observations built | 0 | 0 |
| Retrieval status | `ABSTAIN` | `ABSTAIN` |
| Retrieval reason | `TEMPORAL_AMBIGUITY` | `TEMPORAL_AMBIGUITY` |
| Planner time / decisions | 0 / none | 0 / none |
| Verification | `PASSTHROUGH_ABSTAIN` | `PASSTHROUGH_ABSTAIN` |
| Specialist model calls | 0 | 0 |
| Relevance / conclude reached | no / no | no / no |
| Root stage | `RETRIEVAL_AGENT_ABSTAIN` | `RETRIEVAL_AGENT_ABSTAIN` |

Diagnostic IDs:

- baseline: `c9d7f03acf00403d2da7bc6864925b9ba83de18f3ad18108c21224a368fa9987`;
- Round 18: `35097e1f82c5351c2c509ed7f17262421c8419583af0d5bff3393ea6820eaa05`.

Round 18 additionally reported `selection_reason=identity`, authority guard
enabled, no triple consensus, no swap, and the top-five-set invariant intact.

## 4. Root cause

The failure is not in specialist relevance grading, legal synthesis, final
verification, or communication. Those stages never receive a ready evidence
packet.

Neo4j expansion resolves active `PhienBan` records for provision owners reached
from the five seed hits and graph paths. It reports a temporal ambiguity when a
relevant owner has zero or multiple matching active versions for the requested
date. The current Phase 7 packet builder treats **any** ambiguity in the whole
expansion as a global blocker:

```text
one or more expansion temporal ambiguities
  -> add TEMPORAL_AMBIGUITY
  -> skip construction of every evidence item
  -> zero candidates
  -> retrieval-agent ABSTAIN
  -> verifier pass-through
  -> specialist EVIDENCE_ABSTAIN
```

Round 18 only changes the ordered seed set inside its frozen top-five
invariant. It does not and should not override temporal safety, so it cannot
solve this failure.

## 5. Why remediation stops here

Two materially different explanations remain:

1. the graph has incomplete or overlapping active-version coverage for owners
   reached by these expansions; or
2. the packet-level gate is intentionally safe but too broad because an
   ambiguous non-seed/support owner invalidates otherwise unambiguous seed
   evidence.

Choosing between them requires a new, preregistered temporal audit that may
inspect redacted owner-type/relation-role categories and distinguish
`gap`/`overlap` for seed versus support owners. Re-running the frozen two-run
diagnostic or silently changing the global temporal rule would violate this
subphase contract.

Possible later remediations are data repair if the audit proves graph drift, or
a separately tested partial-packet policy that excludes ambiguous support paths
while retaining only independently current seed evidence. The latter changes a
safety gate and must not be implemented without explicit approval and targeted
negative tests.

The honest handoff is therefore `PROTOCOL_CHANGE_REQUIRED`, not a retrieval
failure verdict and not permission to weaken temporal validation.
