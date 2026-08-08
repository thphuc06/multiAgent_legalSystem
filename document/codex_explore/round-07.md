# Hierarchical article-first legal retrieval — Round 7

Research-only. No runtime, config, gold, sealed state, or sealed report was changed.

Design hash: `ed99bf1f8e8f1ad40c46faf4060fe0c18934d1233a91cc9b3eeea34ac7dc7c59`. Inventory: 77 dev, 19 test.

| Mechanism | Exact | Điều@5 | MRR | Regressions | p95 s | CE invoke |
|---|---:|---:|---:|---:|---:|---:|
| dense_only | 61/77 | 74/77 | 0.876443 | — | 0.0727 | 0.0% |
| global_rrf | 60/77 | 74/77 | 0.866790 | — | 0.0727 | 0.0% |
| article_slot_scoped_rrf | 61/77 | 74/77 | 0.876443 | 5 | 0.0978 | 0.0% |
| article_title_dense_rrf | 34/77 | 49/77 | 0.536920 | 36 | 0.0978 | 0.0% |
| article_scope_dense_rrf | 35/77 | 48/77 | 0.533498 | 35 | 0.0978 | 0.0% |
| article_scope_hybrid_rrf | 33/77 | 48/77 | 0.518312 | 37 | 0.0978 | 0.0% |
| article_scope_ce_nominees | 58/77 | 75/77 | 0.836570 | 11 | 0.1191 | 61.0% |
| article_scope_ce_union3 | 60/77 | 73/77 | 0.867347 | 13 | 0.1794 | 100.0% |

Decision: **NO_ELIGIBLE_CANDIDATE**.

Test was opened only if the preregistered dev and latency gates produced a frozen winner.
