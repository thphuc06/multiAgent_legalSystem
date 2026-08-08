# Điều-diversified candidate generation — Round 15

## Boundary and preregistration

Research-only; no runtime, gold, config or sealed artifact was changed. The 19
test records remained unscored because no dev candidate cleared every frozen
gate.

- Design hash: `2c0de896ed56af4b2f3d10385cca1368a2a73a3912cca5700f833ce4d1987ad5`
- Inventory: 77 dev, 19 unopened test
- Fixed pool size: 10
- New cutoff unit: first 10 unique `dieu_id` representatives, not first 10
  owner/Khoản rows
- Round-10 authority/status/hierarchy top-1 was locked
- No K, weight, threshold, model, or post-hoc candidate sweep

## Dev result

| Mechanism | Exact | Điều@5 | MRR | Protected regressions | p95 |
|---|---:|---:|---:|---:|---:|
| dense-only control | 61/77 | 74/77 | 0.876443 | — | — |
| global-RRF control | 60/77 | 74/77 | 0.866790 | — | 0.1755 s |
| authority dense tail | 71/77 | 75/77 | 0.945707 | — | — |
| authority + unique-Điều dense | 71/77 | 75/77 | 0.945707 | 0 | 0.1920 s |
| authority + unique-Điều ColBERT | 71/77 | **77/77** | **0.957792** | 0 | 0.1971 s |
| authority + unique-Điều ColBERT + numeric | 71/77 | **77/77** | **0.957792** | 0 | 0.1971 s |

All candidates had zero dated-version and deterministic-invariant failures.
The ColBERT variants repaired both prior tail misses:

- `traffic_dev_speeding_old_version_compressed`: expected Điều 5 moved from
  rank 8 to rank 2.
- `labor_dev_overtime_pay_compressed`: expected Điều 98 moved from rank 9 to
  rank 2.

The six remaining top-1 misses all had their expected Điều inside the ten-Điều
pool (five at rank 2 and one at rank 4). Candidate coverage is therefore no
longer the blocker for this dev set.

## Gate decision

Decision: **STOP_NO_ELIGIBLE_CANDIDATE**; winner: none.

The two ColBERT variants passed every ranking gate but failed the preregistered
relative latency gate: p95 was 0.1971 s versus 0.1755 s for the same-run
global-RRF control, a ratio of **1.1233x** against the maximum **1.10x**. They
still passed the absolute Phase-6 ceiling of 0.25 s. The dense-only
unique-Điều variant passed latency at 1.0940x but failed quality at 75/77
Điều@5. Numeric refinement was behaviorally identical on this dev inventory.

Because there was no eligible winner, determinism verification and test scoring
were not run. No runtime design is approved from Round 15.

## Interpretation and next falsifiable direction

Changing the cutoff unit fixed the row-crowding failure predicted by Round 14:
repeated sibling Khoản no longer consume all ten reranking slots. The remaining
failure is execution overhead, not relevance quality. A fresh round may test a
ranking-equivalent, batched/padded GPU MaxSim implementation that replaces ten
per-passage reduction launches with one batched reduction. This is a new
implementation mechanism, not a relaxed latency threshold; it must be
preregistered and benchmarked from scratch before test can open.

Primary research basis: DHR uses document-first then passage-level retrieval
(<https://aclanthology.org/2021.findings-emnlp.19/>); G-DSR formulates legal
retrieval at statutory-article level
(<https://aclanthology.org/2023.eacl-main.203/>); STARD documents the difficulty
of non-professional statute queries
(<https://aclanthology.org/2024.findings-emnlp.625/>); JPR demonstrates the value
of avoiding redundant passage coverage
(<https://aclanthology.org/2021.emnlp-main.560/>). The exact unique-Điều cutoff
is a repo-specific inference.

Machine-readable evidence is stored alongside this report in
`dev_metrics.json`, `dev_selection.json`, `dev_rank_trace.jsonl`,
`input_hashes.json`, `preregistered_design.json`, and
`mechanism_selftest.json`.
