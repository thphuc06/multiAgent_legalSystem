# Contextualized-provision retrieval research — Round 4

Research-only; test remains unopened. No tracked/runtime/gold/sealed file changed.

Design hash: `cd79dbf76acc8fb04da249e5d4e7f2eb2539364fdcbdd6ab2bb1967c97ce7ebf`. Inventory: 77 dev, 19 unopened test.

| Mechanism | Exact | Điều@5 | MRR | Regressions |
|---|---:|---:|---:|---:|
| dense_only | 61/77 | 74/77 | 0.876443 | — |
| global_rrf | 60/77 | 74/77 | 0.866790 | — |
| context_dense_global | 54/77 | 70/77 | 0.820512 | 15 |
| context_sparse_rrf_global | 55/77 | 74/77 | 0.836064 | 15 |
| context_dense_rerank_k10 | 54/77 | 75/77 | 0.838796 | 15 |
| context_dense_rerank_k20 | 54/77 | 74/77 | 0.834091 | 15 |
| context_dense_rerank_k50 | 54/77 | 74/77 | 0.826242 | 15 |
| context_sparse_rrf_rerank_k10 | 56/77 | 75/77 | 0.848536 | 14 |
| context_sparse_rrf_rerank_k20 | 57/77 | 75/77 | 0.854886 | 13 |
| context_sparse_rrf_rerank_k50 | 57/77 | 75/77 | 0.851422 | 13 |

Decision: **NO_ELIGIBLE_CANDIDATE**.

A qualifying dev winner would still require warm latency verification before one-way test access and user approval before runtime implementation.
