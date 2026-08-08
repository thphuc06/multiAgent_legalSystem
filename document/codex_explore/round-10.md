# Authority-status/hierarchy arbitration — Round 10

Research-only; no runtime/gold/config/sealed changes.

Design hash: `c7d98aaf89d800961ff0c762eb62f9b920bd08ab286c6e2e77a126e28d1ea097`. Inventory: {'dev': 77, 'test': 19}.

| Mechanism | Exact | Điều@5 | MRR | Regressions |
|---|---:|---:|---:|---:|
| dense_only | 61/77 | 74/77 | 0.876443 | — |
| global_rrf | 60/77 | 74/77 | 0.866790 | — |
| status_hierarchy_dense_tail | 65/77 | 74/77 | 0.902417 | 1 |
| identity_status_hierarchy_dense_tail | 71/77 | 75/77 | 0.945707 | 0 |
| identity_status_hierarchy_global_tail | 71/77 | 75/77 | 0.943630 | 0 |
| identity_status_hierarchy_rrf_tail | 71/77 | 75/77 | 0.945707 | 0 |

p95 0.0861s vs control 0.0727s.

Decision: **NO_ELIGIBLE_CANDIDATE**; winner: `None`.

Test remained closed without a qualifying dev winner.

## Diagnosis

- `identity_status_hierarchy_dense_tail` and its two tail variants achieved
  71/77 exact with zero regression on every query protected by either control.
  This validates the authority-verification top-1 mechanism independently of
  tail retrieval.
- All 26/26 land queries became exact. Remaining exact errors are six
  semantically/lexically difficult traffic and labor paraphrases; four are still
  present within top five.
- The two Điều@5 misses are bounded: speed 5–<10 km/h is dense rank 8, and
  overtime factor phrased as “ca tăng giờ” is dense rank 9. Round 5's
  cross-encoder moved both to rank 1 but violated regression and latency gates.
- p95 exceeded the relative latency gate by roughly 6 ms. The ranking gate also
  failed, so optimizing metadata lookup alone would not create a winner.

## Decision

Preserve the Round 10 top-1 design as the leading core. Research tail recall
separately using BGE-M3 native ColBERT late interaction with top-1 locked.
