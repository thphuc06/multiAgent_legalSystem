# Authority-locked pure-BM25 document-slot tail — Round 13

Research-only; no runtime, gold, config or sealed artifact was changed.

Design hash: `8014fbda8c97f53e6597667800066b4fada429c4ed424c862cc23728f358bf56`. Inventory: {'dev': 77, 'test': 19}.

| Mechanism | Exact | Điều@5 | MRR | Regressions |
|---|---:|---:|---:|---:|
| dense_only | 61/77 | 74/77 | 0.876443 | — |
| global_rrf | 60/77 | 74/77 | 0.866790 | — |
| authority_dense_tail | 71/77 | 75/77 | 0.945707 | — |
| authority_pure_bm25_document_slot_tail | 71/77 | 74/77 | 0.938596 | 0 |

Same-run warm p95: candidate 0.0847s; global RRF 0.0785s; ratio 1.0785; Phase-6 ceiling 0.25s.

Dev decision: **NO_ELIGIBLE_CANDIDATE**; winner: `None`.

## Interpretation

The candidate again passed structural and latency gates (0.0847 seconds p95,
1.0785x same-run global RRF, zero protected top-1 regressions, zero dated or
slot failures), but quality fell to 74/77 Điều@5. Pure lexical ordering caused
two severe tail displacements: the colloquial overtime-factor target moved
from rank 9 to 65 and the driver-document target from rank 2 to 33. The numeric
speed target improved only from rank 8 to 7.

This rejects unconditional pure BM25 even inside document slots. The final
research direction will combine signals only where each has demonstrated a
distinct role: authority arbitration locks top-1; ColBERT supplies semantic
tail recall; typed numeric containment may reorder only slots of the selected
document for queries that contain both numeric anchors and a recognized unit.
ColBERT MaxSim will be evaluated on GPU and its query head in the same BGE-M3
forward as dense encoding. If that preregistered composite still misses the
quality or latency gate, research stops without opening test.
