# Authority-locked document-slot tail — Round 12

Research-only; no runtime, gold, config or sealed artifact was changed.

Design hash: `3d357bd591dbb2663ccb794021cb830303393fdaf68f94f12e1b8190e5e10f67`. Inventory: {'dev': 77, 'test': 19}.

| Mechanism | Exact | Điều@5 | MRR | Regressions |
|---|---:|---:|---:|---:|
| dense_only | 61/77 | 74/77 | 0.876443 | — |
| global_rrf | 60/77 | 74/77 | 0.866790 | — |
| authority_dense_tail | 71/77 | 75/77 | 0.945707 | — |
| authority_document_slot_tail | 71/77 | 75/77 | 0.945733 | 0 |

Same-run warm p95: candidate 0.0871s; global RRF 0.0808s; ratio 1.0788; Phase-6 ceiling 0.25s.

Dev decision: **NO_ELIGIBLE_CANDIDATE**; winner: `None`.

## Interpretation

The candidate passed every structural and latency constraint: no protected
top-1 regression, no dated-version failure, no document-slot violation, p95
0.0871 seconds (1.0788x the same-run global RRF p95 and below the 0.25-second
Phase-6 ceiling). It failed only the 100% Điều@5 gate, remaining at 75/77.

The failure isolates the remaining issue more precisely. Cross-document lexical
movement is no longer possible, but weighted RRF with the frozen 0.2 lexical
weight still lets dense ranks dominate inside a document. For the remaining
speed-range target, BM25 already contains strong exact numeric evidence, yet the
within-document weighted fusion does not move it into the top five.

Round 13 may therefore test a genuinely different, parameter-free local
mechanism: after the same authority top-1 lock, use pure BM25 order only within
each immutable document slot. This is not a weight adjustment; lexical evidence
still cannot change source-document order. Test remains closed until that new
candidate independently passes all dev gates.
