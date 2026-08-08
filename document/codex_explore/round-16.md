# Exact MaxSim execution optimization — Round 16

## Boundary and preregistration

Research-only; runtime, gold, config and sealed artifacts were not changed. No
sealed command was invoked.

- Design hash: `61c74d346eefb867f579079fecf8c07bf940dd8bdad3e70cc1015f9b07be756a`
- Frozen input-set hash: `5dcbc8880e62d4f0865297109551269fb56b240f32c0b5b780ee7f2da99a38ec`
- Inventory: 77 dev and 19 test
- Retrieval semantics were frozen to Round 15: authority lock, ten unique Điều,
  BGE-M3 token vectors and exact ColBERT MaxSim
- No approximation, pruning, K/weight/threshold/model sweep or gate relaxation

The two candidates changed only how ten exact MaxSim scalars move from GPU to
host. The reference synchronized once per passage; candidate A retained the
same reductions and transferred the stacked scalars once; candidate B used a
padded batched reduction. Full-order parity with the Round-15 reference was a
mandatory dev invariant.

## Dev selection

| Mechanism | Exact | Điều@5 | MRR | Full-order parity failures | p95 | Ratio to global RRF |
|---|---:|---:|---:|---:|---:|---:|
| Round-15 per-passage-sync reference | 71/77 | 77/77 | 0.957792 | — | — | — |
| single host transfer, exact MaxSim | 71/77 | **77/77** | 0.957792 | **0** | **0.1865 s** | **1.0455x** |
| padded batched exact MaxSim | 71/77 | 77/77 | 0.957792 | 2 | 0.1952 s | 1.0942x |

Same-run global-RRF p95 was 0.1784 s. Candidate A passed the relative 1.10x and
absolute 0.25 s gates, with zero protected regression, dated-version failure or
structural invariant failure. Candidate B was rejected despite acceptable
latency because two dev full orders differed from the reference numerical path.

Dev winner: **`single_host_transfer_exact_maxsim`**. Three independent ranking
runs produced the same hash:
`5fdc9a132115ab20373933b533cb15728fa0d97fbbebb78380b55e136b89573d`.

## One-way test result

After the winner and determinism hash were frozen, the runner built the test
token cache and scored winner+dense/global once. It has a guard that refuses a
second final run after `final_decision.json` exists.

Decision: **TEST_REJECTED_NO_RETUNING**.

| Scope | Exact owner/version top-1 | Điều top-1 | Điều@5 | MRR Điều | Dated failures | Invariant failures |
|---|---:|---:|---:|---:|---:|---:|
| dev | 71/77 | 71/77 | 77/77 | 0.957792 | 0 | 0 |
| test | 12/19 | 13/19 | 15/19 | 0.756203 | 2 | 0 |
| all | 83/96 | 84/96 | 92/96 | 0.917894 | 2 | 0 |

There were no regressions on queries protected by dense/global controls, but
the absolute acceptance conditions failed:

| Failure class | Evidence |
|---|---|
| Original labor mis-citation | `phase7_test_labor_probation_location` returned Điều 7/document 37366 at top-1; expected Điều 26/document 139264 was rank 2. |
| Candidate recall | Three Land Law effective-date formulations placed expected Điều 252 at ranks 6, 7 and 10; the colloquial 2025 speeding query placed expected Điều 6 at rank 8. |
| Owner/version selection | Two 2025 speeding formulations had dated-version failure. One selected wrong Điều 21; the other selected correct Điều 6 but Khoản 10 instead of expected Khoản 3. |

Required regression checks were mixed: all three vehicle-paint formulations
were exact top-1; `land_dev_new_scope` variants remained exact; old-version
speed targets remained within top-5. The new-version speed owner/version
contract did not pass.

## Root-cause interpretation

Round 16 proves that Round 15's latency failure was implementation overhead:
removing nine host synchronizations reduced the candidate/control p95 ratio
from 1.1233x to 1.0455x without changing any dev rank.

It also proves the retrieval design itself is not sufficient. For the known
labor case, dense and global RRF nominate the same wrong document, so the
Round-10 authority invariant locks that row at top-1 before ColBERT can act.
The correct Điều actually has the higher ColBERT score (0.6987 versus 0.6953)
and reaches rank 2, but the invariant forbids it from winning. This is not
repairable by another BM25/RRF weight or a latency change.

The speeding version mismatch exposes a second hierarchy loss: selecting only
one representative per Điều improves article coverage but discards competing
Khoản inside the selected Điều. A complete design needs a staged contract:
select document/Điều with provenance and applicability constraints, then expand
and rerank owners/Khoản inside the selected Điều, with temporal/amendment edges
handled explicitly.

## Scientific status and next direction

The 19-record test set has now been scored and its failures inspected. It must
be treated as an **exposed regression set**, not as a blind sealed set in a
future round. No post-test parameter or mechanism adjustment was made here.

A fresh research class may investigate hierarchical Điều→owner expansion and
typed query intent (localization, numeric sanction, effective-date/amendment),
but selection must use dev only. Before implementation acceptance or resealing,
a new unseen holdout is required; otherwise a claimed test pass would be tuning
on observed evidence.

ColBERTv2 establishes the offline-token/online-MaxSim decomposition
(<https://aclanthology.org/2022.naacl-main.272/>), while PLAID shows that
late-interaction execution can be optimized without quality loss
(<https://arxiv.org/abs/2205.09707>). Round 16 uses neither PLAID pruning nor an
approximate score; the single-transfer optimization is repo-specific.

## Machine-readable evidence

- `rank_trace.jsonl`: SHA-256 `6859649c3c615f7b7e5484b4ed11f7c477ded033d316bcb3bccf26dab2eaf46c`
- `metrics.json`: SHA-256 `b4d3005ca18f204a700f91cb328477998e994647568a373b6b26bc963e06eead`
- `final_decision.json`: SHA-256 `6b064bfc52fa8ab5fe7afd6ca38da4f6f9732e57aecb253bbddf216dad7c86c1`
- Supporting artifacts: `input_hashes.json`, `query_inventory.json`,
  `preregistered_design.json`, `mechanism_selftest.json`, `dev_metrics.json`,
  `dev_selection.json`, `dev_rank_trace.jsonl`, `frozen_winner.json`, and
  `verification.json`
