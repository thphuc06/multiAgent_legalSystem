# Phase 15 — Round 18 date-compatibility successor report

Date: 2026-08-09

Status: `DIAGNOSTIC_COMPONENT_PASS_COMBINED_CANDIDATE_BLOCKED`

Profile: `round18_date_compatible`

Profile ID:
`9f029c88a142c434a93e9f44c457b903c4265a3e21ba2e26e341728264c0c6ef`

Live retrieval contract hash:
`7ff231bd2e6bc6e58479065b17f40686a70e2d54f03594bff8ebecc1f5301e1d`

## 1. Decision

The ISO-date adapter component passes its bounded diagnostic contract. The
combined successor does not pass semantic safety and is not registered in
debug UI, promoted to default, or presented as a Round-18 replacement.

Frozen `round18_experimental`, baseline R2, Round 22, and sealed/frozen Phase
6/7 code and state remain unchanged.

## 2. Root cause

`Phase6RetrievalTools.expand` converts an ISO string to `datetime.date` before
calling `Neo4jRetriever.expand`. Frozen `Round18OnDemandRetrievalTools.expand`
passes the string through unchanged. For dated retrieval this caused graph
version matching to return zero resolved versions and classify every Round-18
seed as a temporal gap.

The successor wraps only that boundary:

```text
ISO date string
  -> date.fromisoformat
  -> unchanged Round-18 graph expansion
```

Invalid dates fail before graph access; `None` remains `None`. Ranking,
candidate scores, Round-18 trace, corpus, embeddings, graph, retrieval planner,
verification checker, and specialist prompts are unchanged.

## 3. Reproduction

### Bankruptcy wage-priority query

| Profile | Resolved versions | Temporal gaps | Outcome |
|---|---:|---:|---|
| baseline R2 | 28 | 0 | full E2E `ANSWER` |
| frozen Round 18 | 0 | 33 | `EVIDENCE_ABSTAIN` |
| date-compatible successor | 29 | 1 support gap | `EVIDENCE_READY → VERIFIED` |

The successor selected Article 48. A direct specialist replay reached
`ANSWERED`.

### Employer dismissal without notice

The current full UI classifies this as `vu_viec` and asks three fact questions
before retrieval, for both baseline and Round 18. Direct replay of the rewritten
query isolates the downstream retrieval behavior:

| Profile | Resolved versions | Temporal gaps | Direct seed gaps | Outcome |
|---|---:|---:|---:|---|
| frozen Round 18 | 0 | 83 | 5/5 | `EVIDENCE_ABSTAIN` |
| date-compatible successor | 76 | 3 support gaps | 0/5 | `EVIDENCE_READY → VERIFIED` |

The successor then selected Article 40 Clause 2 as its sole evidence item.
That provision describes the employee's duty when the employee terminates
unlawfully, while the query asks about employer-initiated termination and the
employee's remedy. A direct specialist replay returned `ANSWERED`, demonstrating
why structural verification alone cannot promote this candidate.

## 4. Anti-overfit controls

- No exposed query, expected answer, target article/clause/owner/version ID, or
  case-specific vocabulary appears in runtime source or configuration.
- No prompt, few-shot example, score, weight, threshold, corpus artifact, or
  model was changed.
- The adapter is identical in semantics to the existing baseline boundary.
- The successor receives a separate self-hashed profile and runtime contract.
- Four frozen/current-snapshot inputs are hash-pinned.
- Existing profiles delegate to the existing frozen builder unchanged.
- UI/default promotion is forbidden by the profile contract.

## 5. Files

- `poc/config/phase15_round18_date_compatibility.json`
- `poc/src/legal_poc/phase15_round18_date_compatibility.py`
- `tests/poc/test_phase15_round18_date_compatibility.py`

## 6. Verification and next gate

Verification completed:

- 8/8 successor-specific tests passed: dated conversion, undated preservation,
  invalid-date fail-closed behavior, ranking/trace delegation, protected hashes,
  bounded profile validation, old-profile delegation, and absence of query or
  provision exception literals.
- 30/30 focused successor/date-adapter/frozen-Round-18/generalization tests
  passed.
- Ruff and `git diff --check` passed.
- The live successor used a distinct retrieval contract hash and reached
  `EVIDENCE_READY → VERIFIED` for both exposed queries.
- Full `tests/poc`: `5 failed, 593 passed, 1 skipped`. The five failures are
  exactly the known baseline fingerprint:
  `test_phase12_config_gold_manifest_counts_and_hashes_validate`,
  `test_phase12_report_contract_rejects_stale_source_or_gold_hash`,
  `test_every_expansion_budget_fails_closed[total]`,
  `test_upstream_phase12_contract_validates_against_real_artifacts`, and
  `test_phase13_config_gold_manifest_counts_and_hashes_validate`.

No new failure appeared and no sealed artifact was regenerated.

The next candidate must address relation/duty-holder mismatch through a general
structured relation signal and independent validation. Hardcoding Article 40,
Article 41, either exposed query, or a lexical phrase is forbidden. Until that
candidate passes removal ablation and independent validation, the date-compatible
successor remains diagnostic-only.
