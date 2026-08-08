# Hierarchical Điều-to-owner retrieval — Round 17

## Boundary and preregistration

Research-only; runtime, gold, config and sealed artifacts were not changed. The
77 dev records were the only selection split. The 19 exposed test records were
not scored in this round because no dev winner existed.

- Design hash: `0ca7d122d4066ed61ed73ab62de1dc837ed6b17b1668ae497b9dda8f99c72d14`
- Frozen input hash: `5dcbc8880e62d4f0865297109551269fb56b240f32c0b5b780ee7f2da99a38ec`
- Fixed article pool: first 10 unique dense-ranked Điều
- Fixed expansion scope: owners under the returned top five Điều
- No threshold, K, BM25/RRF weight, model or post-hoc rule sweep

The label-free structural inventory accessed zero test queries. Expanding all
ten Điều would require median 50 and p95 103 owner rows/query; expanding only
the output top five reduced this to median 23 and p95 64. Dev cache construction
encoded 1,456 passage rows and 177,062 tokens.

## Preregistered mechanisms

1. Remove unconditional authority top-1 and rank the ten representative rows by
   exact ColBERT.
2. Pin authority top-1 only when Round 10 has typed evidence: exact identity,
   verified status or legal hierarchy—not `same_nominee`/`dense_fallback`.
3. Under the evidence-guarded top five Điều, select the best owner/Khoản by
   exact ColBERT.
4. Apply numeric full-containment only within each Điều before owner ColBERT;
   numeric evidence cannot move an article or document slot.

## Dev result

| Mechanism | Exact | Điều@5 | MRR | Protected regressions | p95 | Ratio |
|---|---:|---:|---:|---:|---:|---:|
| Round-16 authority + unique-Điều ColBERT | 71/77 | **77/77** | 0.957792 | — | 0.2122 s | 1.0493x |
| unlocked article ColBERT, representative owner | 60/77 | 75/77 | 0.864770 | 10 | 0.2307 s | 1.1410x |
| evidence-guarded article ColBERT, representative owner | 68/77 | 75/77 | 0.924294 | 6 | 0.2307 s | 1.1410x |
| evidence-guarded article→owner ColBERT | 68/77 | 75/77 | 0.924294 | 6 | 0.2544 s | 1.2582x |
| evidence-guarded article→owner numeric | 68/77 | 75/77 | 0.924294 | 6 | 0.2544 s | 1.2582x |

Same-run global-RRF p95 was 0.2022 s. Every Round-17 candidate failed both
quality and relative latency gates; owner expansion also exceeded the absolute
0.25 s ceiling. There were no dated-version or structural invariant failures.

Decision: **STOP_NO_ELIGIBLE_DEV_CANDIDATE**. No winner was frozen, no
determinism run occurred and exposed regression stayed closed.

## What the experiment learned

The evidence guard reduced unconditional-unlock regressions from 10 to 6 and
fixed three Round-16 top-1 misses:

- `traffic_dev_speeding_old_version_compressed`
- `traffic_dev_speeding_old_version`
- `labor_dev_overtime_pay_compressed`

But it regressed six protected queries: illness severance eligibility,
resignation notice period, full overtime-pay wording and three prohibited-turn
formulations. It also pushed two expected Điều below rank five: illness
severance to rank 9 and compressed prohibited-turn to rank 7.

Owner expansion changed non-leading owners in 16 dev rankings, but produced no
additional top-1 exact improvement. Numeric containment did not select a
different owner on this dev inventory. Therefore the dominant error happens at
the document/Điều applicability decision before owner expansion; owner rerank
cannot compensate for a wrong article order.

## Interpretation and next falsifiable class

Pure semantic dominance is not a safe replacement for the Round-10 lock: it
trades three real improvements for six protected regressions. A cosine/ColBERT
margin threshold would merely tune this tradeoff and is explicitly disallowed.

The next distinct mechanism class should test **field-aware provision
function/title evidence** rather than another score threshold. Statutory
retrieval literature notes that topically similar passages may not be legally
operative, and evaluates relevance at individual provision level
(<https://link.springer.com/article/10.1007/s10506-025-09501-6>). The repo has
article/owner hierarchy already, so a separate heading/title/function channel
could verify whether a localization, sanction, definition, right or amendment
query matches the governing provision instead of a passage that merely repeats
the phrase. This must be preregistered as a new round and selected on dev only.

Coarse-to-fine retrieval remains supported in principle by Dense Hierarchical
Retrieval (<https://aclanthology.org/2021.findings-emnlp.19/>) and statutory
graph retrieval (<https://aclanthology.org/2023.eacl-main.203/>), but Round 17
shows that hierarchy alone is insufficient without an applicability signal.

Machine-readable evidence is in `structural_inventory.json`,
`preregistered_design.json`, `mechanism_selftest.json`, `dev_metrics.json`,
`dev_selection.json` and `dev_rank_trace.jsonl`.
