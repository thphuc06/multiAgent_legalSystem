# Legal query-view retrieval research — Round 8

Research-only. No runtime, config, gold, sealed state/report was changed.

Design hash: `ec5b20ecf48ea7a779de1d5e62c119ef393bce7e92ecddab5d0b23005e5f8df9`. Inventory: {'dev': 77, 'test': 19}.

## Result

| Mechanism | Exact | Điều@5 | MRR | Regressions | Retrieval p95 | Rewrite p95 | E2E p95 |
|---|---:|---:|---:|---:|---:|---:|---:|
| dense_only | 61/77 | 74/77 | 0.876443 | — | — | — | — |
| global_rrf | 60/77 | 74/77 | 0.866790 | — | — | — | — |
| anchor_gated_rrf | 61/77 | 74/77 | 0.878839 | 5 | 0.0729 | 0.0000 | 0.0729 |
| clean_dense_rrf | 66/77 | 75/77 | 0.907684 | 3 | 0.1179 | 2.3498 | 2.4678 |
| facet_dense_rrf | 60/77 | 73/77 | 0.858333 | 8 | 0.1179 | 2.3498 | 2.4678 |
| hypothetical_dense_rrf | 65/77 | 75/77 | 0.895996 | 5 | 0.1179 | 2.3498 | 2.4678 |
| multiview_dense_rrf | 65/77 | 74/77 | 0.896444 | 5 | 0.1179 | 2.3498 | 2.4678 |
| baseline_nominee_consensus | 63/77 | 74/77 | 0.891826 | 3 | 0.1179 | 2.3498 | 2.4678 |
| consensus_multiview_tail | 63/77 | 74/77 | 0.880860 | 3 | 0.1179 | 2.3498 | 2.4678 |

Decision: **NO_ELIGIBLE_CANDIDATE**; winner: `None`.

Generated views are zero-shot Query2Doc/HyDE-style experiments, not GuRE: GuRE trains its generator on query-target pairs.
Test remains closed unless an eligible dev winner was frozen first.

## Diagnosis

- The dense/global oracle union is 66/77 exact. `clean_dense_rrf` also reached
  66/77, but with three improvements and three protected regressions: it
  exchanged errors rather than solving arbitration.
- `clean_dense_rrf` improved one of three baseline Điều@5 misses (new-land-law
  scope, rank 6 → 4). `hypothetical_dense_rrf` improved two (the same land case
  and speed 5–<10 km/h, rank 8 → 4). No view repaired the overtime-pay-factor
  miss (rank 9 remained rank 8–10).
- Rewrite median/p95/max generation latency was 1.8066/2.3498/13.2537 seconds.
  The generated-view end-to-end p95 was 2.4670 seconds versus the pinned
  global-RRF control p95 0.0727 seconds. The anchor-only comparator was fast
  enough at 0.0729 seconds, but failed the ranking gates.
- Citation audit found 8/77 `clean_query` outputs and 9/77 hypothetical outputs
  dropped an explicit instrument citation despite the locked prompt invariant.
  One clean-view headline improvement dropped `31/2024/QH15`; this is query
  drift, not an admissible retrieval gain.
- The cheap structural anchor gate was also rejected: 61/77 exact, 74/77
  Điều@5, five protected regressions, and no beyond-control improvement.

## Recommendation

Do not implement any Round 8 candidate. The next preregistered class should be
typed authority/constraint parsing plus provenance-verified candidate expansion:
original-query dense ordering controls cross-document authority; explicit
citation/date constraints resolve against authoritative metadata; lexical or
generated views may add recall candidates but cannot independently change the
source/version without verifier agreement.
