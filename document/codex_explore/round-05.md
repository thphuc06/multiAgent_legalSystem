# Cross-encoder retrieval research — Round 5

Research-only; test remains unopened. No tracked/runtime/gold/sealed file changed.

Design hash: `d8bd85c336b304c6d90c4493158d8a39c9937134cb329c34a4c477c1d75fa047`. Model: `BAAI/bge-reranker-v2-m3@953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e`. Inventory: 77 dev, 19 unopened test.

| Mechanism | Exact | Điều@5 | MRR | Regressions | p95 seconds |
|---|---:|---:|---:|---:|---:|
| dense_only | 61/77 | 74/77 | 0.876443 | — | — |
| global_rrf | 60/77 | 74/77 | 0.866790 | — | — |
| raw_cross_encoder_k5 | 57/77 | 73/77 | 0.836189 | 14 | 0.6333 |
| raw_cross_encoder_k10 | 60/77 | 75/77 | 0.867100 | 14 | 0.6333 |
| raw_cross_encoder_k20 | 60/77 | 75/77 | 0.865512 | 14 | 0.6333 |
| context_cross_encoder_k5 | 64/77 | 73/77 | 0.900042 | 8 | 0.6444 |
| context_cross_encoder_k10 | 66/77 | 76/77 | 0.927588 | 9 | 0.6444 |
| context_cross_encoder_k20 | 66/77 | 76/77 | 0.927489 | 9 | 0.6444 |

Decision: **NO_ELIGIBLE_CANDIDATE**.

No test action exists in this runner; implementation requires a qualifying design and explicit user approval.
