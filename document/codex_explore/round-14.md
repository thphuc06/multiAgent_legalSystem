# Authority + GPU ColBERT + typed numeric slots — Round 14

Research-only; no runtime, gold, config or sealed artifact was changed.

Design hash: `c1336f65a57d8293ff650ee047933db5ae268996c768990f11d608bffe4dbe39`. Inventory: {'dev': 77, 'test': 19}.

| Mechanism | Exact | Điều@5 | MRR | Regressions |
|---|---:|---:|---:|---:|
| dense_only | 61/77 | 74/77 | 0.876443 | — |
| global_rrf | 60/77 | 74/77 | 0.866790 | — |
| authority_dense_tail | 71/77 | 75/77 | 0.945707 | — |
| authority_colbert_numeric_slot_tail10 | 71/77 | 76/77 | 0.952922 | 0 |

Alternating full-query warm p95: candidate 0.1010s; global RRF 0.0919s; ratio 1.0993; Phase-6 ceiling 0.25s.

Dev decision: **STOP_NO_ELIGIBLE_CANDIDATE**; winner: `None`.

## Outcome and stop decision

The candidate reached 71/77 exact top-1 and 76/77 Điều@5 with zero protected
regressions, zero dated-version failures and zero numeric-slot violations.
Latency passed narrowly but legitimately: 0.1010 seconds p95 versus 0.0919 for
the alternating full-query global control (1.0993x, within the 1.10x limit) and
well below the 0.25-second Phase-6 ceiling.

The sole remaining miss is the non-professional speed-range query. Its expected
Điều 5/Khoản 3 remains rank 8. Numeric parsing correctly extracted anchors
`5`, `10` and unit `km/h`, but the target row was not in the fixed dense top-10
row pool: that pool contains several Khoản from the same wrong Điều. The target
appears in the displayed top-10 only after downstream Điều-level deduplication
pulls deeper rows upward. Therefore a numeric constraint restricted to the
preregistered row pool cannot act on it.

This is not evidence for increasing the pool after seeing the miss. Doing so
would violate the round's fixed `POOL_K=10` and stop rule. It instead identifies
a future, genuinely new research class: retrieve/diversify at Điều level before
Khoản-level reranking, or train/evaluate a legal retriever on colloquial numeric
queries. That requires a fresh preregistration and likely a stronger benchmark,
not another heuristic patch in this session.

**Research stops here. Test remained unscored and no winner was frozen.** No
runtime, gold fixture, config, sealed state/report, or Phase 7 command changed.
