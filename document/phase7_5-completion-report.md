# Phase 7.5 R4 Completion Report — Isolated Retrieval/Evidence Subagent

Date: `2026-07-30`

Machine decision: `GO_NEXT_DETERMINISTIC_VERIFICATION`

Claim ceiling: `TECHNICAL_PASS_FOR_ISOLATED_RETRIEVAL_EVIDENCE_SUBAGENT`

Independent legal sign-off: `false`

Full multi-agent authorized: `false`

Next composition authorized:
`Retrieval/Evidence Subagent → deterministic Verification`

## 1. Outcome

The separately versioned Phase 7.5 R4 remediation passed every frozen
component gate:

- deterministic negative safety: `12/12`;
- expanded seen regression: `48/48`;
- new dev cohort r1.2: `24/24`;
- three cache-bypassed fresh dev runs: `24/24` each, with identical substantive
  output signatures;
- new replacement sealed cohort: `12/12`, executed exactly once and never used
  for tuning;
- deterministic sealed replay: identical expected and actual run-ID hashes.

The authoritative outcome is:

```text
GO_NEXT_DETERMINISTIC_VERIFICATION
```

This is a technical pass for one isolated evidence-acquisition component. It
does not authorize a Legal Specialist, a final-answer generator or full
multi-agent orchestration, and it is not independent legal validation.

The original Phase 7.5 result remains immutable: its consumed sealed cohort
scored `11/12` and remains a historical `NO_GO_AGENT_COMPOSITION`. That exposed
failure was converted to seen regression input for this new version; it was
not retried or relabelled.

## 2. Implemented remediation

The compiled LangGraph component now follows:

```text
START
  → validate_input
  → execute_tools
  → selection_policy
      ├─ deterministic decision → apply_decision
      └─ planner required       → planner_decision → apply_decision
  → apply_decision
      ├─ REWRITE → execute_tools
      ├─ ACCEPT  → commit_packet
      └─ ABSTAIN → finalize
  → finalize
  → END
```

The deterministic selection policy recognizes only general evidence signals:

- a strong primary match based on discriminative query coverage;
- a structural locator such as an unambiguous Điều/Khoản question;
- a unique exact legal-source identifier match.

Everything outside those safe fast paths is delegated to the bounded planner.
A post-planner guard can reject an unjustified promotion away from stronger
evidence. The runtime separately records the planner-proposed and
deterministically applied reason codes, so a correct ID cannot hide an
incorrect reason.

The model remains a planner only. Pinned local `qwen3:8b` can select only
tool-issued candidate IDs, request a bounded rewrite or abstain. It cannot emit
a legal answer, arbitrary citation, Cypher, shell command or network request.
Deterministic code still owns validation, retrieval, temporal/source filtering,
budgets, EvidencePacket construction, provenance and final hashing.

## 3. No-hardcode and benchmark controls

The remediation does not contain query IDs, expected targets, source answers
or provision IDs copied from gold. The policy derives its decision from the
request and current candidate observations. A unit test scans the runtime
source and fails if gold target IDs are embedded there.

The dev benchmark was replaced before freeze where a case was not retrievable
within the authoritative top five or was legally/temporally ambiguous. Each
replacement was:

1. chosen from frozen corpus versions;
2. checked with the real retriever for target feasibility;
3. kept disjoint from the replacement sealed cohort;
4. balanced across labor, traffic and land domains;
5. frozen with the runtime before sealed execution.

The final gold version is `2026-07-30.r1.2`: 24 dev and 12 sealed cases, with
8/4 cases per domain. The sealed questions and targets are disjoint from dev,
Phase 7 and the prior Phase 7.5 promotion cohort. The sealed set was not
modified after freeze.

This prevents test leakage; it does not imply universal legal coverage. The
measured claim remains limited to the curated three-domain corpus and the
frozen evaluation contract.

## 4. Frozen contracts

The final freeze hash is:

`f2786cdc343cc66d9cc47f9d37dff9bee881aef9d27f7b36897d7f557932195a`.

Key frozen hashes:

| Contract | SHA-256 |
|---|---|
| Phase 7.5 R1 config | `e4efe5e94377193295f5289bcbff54ac674b4b211b62069de87b66b26867dade` |
| Phase 7.5 R1 gold | `f0d1786c8c06ea4c95265b26647b619306216a97c34e3d57f516be68183284f2` |
| Runtime contract | `f8d948a18462443b56127de32fb2fa5e3131a95f98bef24c82caed726b7611dd` |
| Runtime source | `3442f6ce12ed9f6998e20f6c8306075902edb9d15dd93dacd7ea75ba1ca0e0a7` |
| Locked requirements | `8a8b3bd885e716d1130f5d186f83673642d4f9dbf7ed0b794781fe2686b7862a` |

The freeze also includes the Phase 7 contracts, prior Phase 7.5 immutable
records, entrypoint/evaluator/model source, `pyproject.toml`, `uv.lock` and all
pre-sealed reports. Runtime, config, gold, manifests and dependency contracts
were not changed after this freeze.

## 5. Evaluation results

| Cohort | Size | R0 raw | R1 Phase 7 path | R2 agent | Result |
|---|---:|---:|---:|---:|---|
| Expanded seen regression | 48 | 0.8542 | 0.8958 | **1.0000** | PASS |
| Dev r1.2 | 24 | 0.9583 | 0.9583 | **1.0000** | PASS |
| Replacement sealed | 12 | 1.0000 | 1.0000 | **1.0000** | PASS |

Across the evaluated cohorts:

- Evidence Recall@5 / candidate Recall@5: `1.0000`;
- canonical owner exact accuracy: `1.0000`;
- packet, source and temporal validity: `1.0000`;
- budget compliance: `1.0000`;
- expected abstention accuracy: `1.0000`;
- both the known Phase 7 miss and the prior Phase 7.5 sealed failure were
  recovered.

The deterministic fast path handled 37.50% of seen, 29.17% of dev and 58.33%
of sealed queries. Planner invocation was therefore limited to 45.83%, 70.83%
and 41.67% respectively, excluding typed abstention paths where applicable.

## 6. Stability and sealed integrity

All three fresh dev runs bypassed the planner cache and returned the same final
evidence signature:

`1516145ef966d56f7d870012695321ca09d2e9c6181214dd91037e9a6ef84c88`.

The replacement sealed execution ledger records exactly one execution and
`sealed_test_used_for_tuning=false`. The sealed report passed `12/12`.
Post-run deterministic replay produced the same expected and actual run-ID
hash:

`f48c88d059ba64c5a4c0910a11b770b89ed06cc2d2171a7229397fc258c98c26`.

No prompt, threshold, target, candidate budget or runtime rule was changed
after the sealed result.

## 7. Performance and scale

The deterministic policy reduces unnecessary model work without hard-locking
all queries to rank one. Fresh dev planner invocation was 70.83%; the first
cold run had total p50/p95 latency of approximately 50.88/59.33 seconds, while
the following warm runs were approximately 11.70–12.11/13.06–13.14 seconds.

The sealed run, with a 58.33% fast-path rate, had total mean latency of 26.42
seconds and p95 of 67.94 seconds. Its slowest planner call was 69.33 seconds.
Planning remains the dominant bottleneck; embedding, exact retrieval and graph
expansion remain sub-second for these cohorts.

Planner HTTP calls have a configured 120-second timeout and one bounded retry.
The content-addressed cache includes the prompt, model, options, retry count and
timeout contract. One runtime safely reuses the embedding model, Neo4j
connection, source index and compiled graph. A practical deployment on the
tested GPU remains one bounded worker per GPU behind a queue; horizontal scale
requires more workers or a separately evaluated faster planner.

This is evidence of component-level feasibility, not production capacity.

## 8. Test evidence

- full `tests/poc` suite: `210 passed, 1 skipped`;
- Phase 7.5 focused suite: `41 passed`;
- Ruff over PoC source and tests: PASS;
- `uv lock --check`: PASS;
- exact 78-package environment and `uv pip check`: PASS;
- real BGE-M3, Neo4j and Qwen exercised in seen/dev/stability/sealed runs.

Tests cover strict schemas, graph routing, general selection-policy rules,
planner reason canonicalization, unjustified promotion guards, source and
temporal validity, loop/tool/model budgets, rewrite guards, injection,
expansion overflow, packet ordering, async invocation, cache keys, freeze
drift, one-shot ledger enforcement and authorization boundaries.

## 9. Authoritative artefacts

Implementation:

- `poc/src/legal_poc/retrieval_agent_models.py`;
- `poc/src/legal_poc/retrieval_agent.py`;
- `poc/src/legal_poc/retrieval_agent_eval.py`;
- `poc/scripts/19_phase7_5_retrieval_agent.py`;
- `poc/config/phase7_5_retrieval_agent_r1.yaml`;
- `poc/gold/phase7_5_retrieval_agent_r1.yaml`;
- `poc/gold/phase7_5_retrieval_agent_r1_manifest.json`;
- `poc/locks/phase7_5.in`;
- `poc/locks/phase7_5.lock`.

Generated records are under `build/poc/phase7_5_r1/`:

- `negative_report.json`;
- `seen_regression_report.json`;
- `dev_report.json`;
- `fresh_stability_report.json`;
- `dev_freeze.json`;
- `sealed_state.json`;
- `sealed_report.json`;
- `phase7_5_r1_run.json`.

The final machine run hash is:

`3f7b6ae67700b045d63be092c875e67bbb0efa0792730369a1f002f7f3fa582c`.

## 10. Next allowed work

The next step is to design and test only this composition:

```text
Retrieval/Evidence Subagent → deterministic Verification component
```

Verification must validate existence, version/temporal applicability, quote
and provenance hashes without generating a LegalOpinion or user-facing legal
answer. It needs its own contracts, negative tests, dev cohort and promotion
gate.

Still blocked:

- mounting the subgraph into a Legal Specialist;
- Aggregator or Communicator implementation;
- final-answer generation;
- full multi-agent orchestration;
- claims of legal correctness or production readiness.

Independent legal review and data/licensing review remain mandatory before any
legal-reviewed or externally deployable claim.
