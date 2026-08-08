# Typed authority and numeric retrieval — Round 9

Research-only; test remained closed unless a dev winner was frozen.

Design hash: `fb97bbc34ac7470d4ea558b44cabe718211ab750296ab15093996eee175edddc`. Inventory: {'dev': 77, 'test': 19}.

| Mechanism | Exact | Điều@5 | MRR | Regressions |
|---|---:|---:|---:|---:|
| dense_only | 61/77 | 74/77 | 0.876443 | — |
| global_rrf | 60/77 | 74/77 | 0.866790 | — |
| identity_dense | 67/77 | 75/77 | 0.919733 | 4 |
| identity_global_scoped | 67/77 | 75/77 | 0.919733 | 4 |
| numeric_document_slot | 61/77 | 74/77 | 0.876443 | 5 |
| identity_numeric_scoped | 67/77 | 75/77 | 0.919733 | 4 |
| metadata_nominee_verifier | 63/77 | 74/77 | 0.889430 | 3 |

Shared p95: 0.2379s; control p95: 0.0727s.

Decision: **NO_ELIGIBLE_CANDIDATE**; winner: `None`.

No test action was taken without a qualifying frozen winner.

## Diagnosis

- Identity routing produced five exact improvements beyond the 66/77
  dense/global oracle union, but lost four global-only queries that lacked a
  resolvable identity.
- Those four failures have structured authority evidence: two dense nominees
  are `unverified` while the global nominees are `verified`; the other two pit a
  `Thông tư` dense nominee against a `Luật/Bộ luật` global nominee. Conversely,
  the protected dense-only set shows why a blanket “higher type always wins” is
  unsafe, especially for `Nghị định` versus `Luật` topical relevance.
- Numeric normalization was re-run after fixing a mechanical nested-unit bug
  (`<unit:<unit:km/h>>`) and canonicalizing `05 → 5`. Results were unchanged:
  numeric lexical evidence alone did not move the target into top five.
- The remaining recall misses are speed 5–<10 km/h (rank 7) and colloquial
  overtime-pay factor (rank 9). Cross-encoder Round 5 put both at rank 1, but its
  latency/regression profile prevents reuse as an unconditional ranker.

## Decision

Do not implement Round 9 directly. Proceed to a separately preregistered
authority-status/hierarchy verifier for top-1 arbitration; keep tail-recall work
as a distinct later mechanism so the two hypotheses are not conflated.
