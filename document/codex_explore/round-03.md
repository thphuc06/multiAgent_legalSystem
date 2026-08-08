# Document-aware hybrid retrieval research — Round 3

Research-only; test split remains unopened. No tracked/runtime/gold/sealed file changed.

Design hash: `1b63880cedd7b46dfc20089dcfb8152ce94d32b7dce3183147fa81f5d79139a9`. Inventory: 77 dev, 19 unopened test.

| Mechanism | Exact | Điều@5 | MRR | Regressions |
|---|---:|---:|---:|---:|
| dense_only | 61/77 | 74/77 | 0.876443 | — |
| global_rrf | 60/77 | 74/77 | 0.866790 | — |
| doc_dense_k1 | 1/77 | 13/77 | 0.106429 | 65 |
| doc_dense_k3 | 5/77 | 7/77 | 0.094136 | 61 |
| doc_dense_k5 | 7/77 | 10/77 | 0.118082 | 59 |
| doc_dense_k10 | 14/77 | 19/77 | 0.214624 | 53 |
| doc_sparse_k1 | 1/77 | 13/77 | 0.106429 | 65 |
| doc_sparse_k3 | 6/77 | 7/77 | 0.104108 | 61 |
| doc_sparse_k5 | 8/77 | 10/77 | 0.128054 | 59 |
| doc_sparse_k10 | 16/77 | 19/77 | 0.231739 | 52 |
| citation_doc_sparse_k1 | 4/77 | 14/77 | 0.138784 | 62 |
| citation_doc_sparse_k3 | 6/77 | 7/77 | 0.104108 | 61 |
| citation_doc_sparse_k5 | 8/77 | 10/77 | 0.128054 | 59 |
| citation_doc_sparse_k10 | 16/77 | 19/77 | 0.231739 | 52 |

Decision: **NO_ELIGIBLE_CANDIDATE**.

No test action exists in this runner; implementation still requires user approval after a qualifying design is found.
