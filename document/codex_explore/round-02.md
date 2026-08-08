# Hybrid retrieval mechanism research — Round 2

## Boundary

Research-only. No runtime, config, gold, sealed state/report, or test split was modified or opened.

## Preregistered design

- Design hash: `f220bd2b990e35caf78a2e0721b49c8bc7144fcce194c1598eb7b0bd91338193`
- Direct retrieval inventory: 77 dev; 19 unopened test.
- Fixed RRF: k=60, lexical weight=0.2; no weight sweep.
- Candidates: citation routing, BGE-M3 learned sparse RRF, and citation-aware BGE-M3 sparse RRF.

## Dev results

| Mechanism | Exact top-1 | Điều@5 | MRR | Dated failures |
|---|---:|---:|---:|---:|
| dense_only | 61/77 | 74/77 | 0.876443 | 0 |
| global_rrf | 60/77 | 74/77 | 0.866790 | 0 |
| citation_dense | 62/77 | 74/77 | 0.882937 | 0 |
| bge_m3_sparse_rrf | 65/77 | 75/77 | 0.903912 | 0 |
| citation_bge_m3_sparse_rrf | 65/77 | 75/77 | 0.903912 | 0 |

## Decision

**NO_ELIGIBLE_CANDIDATE**.
No candidate satisfies every preregistered hard gate; test remains unopened and implementation is not justified.

## Candidate regressions

- `citation_dense`: eligible=false, regressions=4.
- `bge_m3_sparse_rrf`: eligible=false, regressions=2.
- `citation_bge_m3_sparse_rrf`: eligible=false, regressions=2.
