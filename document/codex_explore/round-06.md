# Conditional cross-encoder arbitration — Round 6

Research-only; test remains unopened. No tracked/runtime/gold/sealed file changed.

Design hash: `07109206e6087f4073d6264e59be6569f499b1ee51a7419d784545131fe722ed`. Inventory: 77 dev, 19 unopened test.

| Mechanism | Exact | Điều@5 | MRR | Regressions | p95 s | CE invoke |
|---|---:|---:|---:|---:|---:|---:|
| dense_only | 61/77 | 74/77 | 0.876443 | — | — | — |
| global_rrf | 60/77 | 74/77 | 0.866790 | — | — | — |
| context_ce_dense_sparse_pair | 66/77 | 74/77 | 0.909993 | 6 | 0.2559 | 100.0% |
| context_ce_top1_vote | 65/77 | 74/77 | 0.904582 | 2 | 0.2433 | 10.4% |
| context_ce_union3_k3 | 64/77 | 74/77 | 0.903211 | 8 | 0.3063 | 100.0% |
| context_ce_union3_k5 | 64/77 | 73/77 | 0.899810 | 8 | 0.3587 | 100.0% |
| context_ce_vote_gated_union3_k5 | 65/77 | 73/77 | 0.902515 | 2 | 0.2855 | 10.4% |

Decision: **NO_ELIGIBLE_CANDIDATE**.

No test action exists in this runner; runtime implementation still requires explicit user approval after all hard gates pass.
