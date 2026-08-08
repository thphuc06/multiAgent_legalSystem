# Hybrid retrieval mechanism research report

Date: `2026-08-07`

Status: `NO_ELIGIBLE_DEV_CANDIDATE`; baseline parity: `PASS`.
Mechanism invariant self-test: `PASS`.

No runtime/config/gold/sealed file was modified or executed by this experiment.

## 1. Frozen inputs and protocol

- Input set hash: `09a728fa90d4a888aaaec286d1caa63d024034e08032d174a81ef0f452d29e75`.
- Rankable inventory: 120 unique records (101 dev, 19 test).
- Excluded as non-rankable: 77 records; exact reasons are in `query_inventory.json`.
- Candidate mechanisms and deltas were written to `preregistered_design.json` before scoring.
- Candidate selection used dev only; no experimental candidate was run on test because dev produced no winner.
- No BM25/RRF weight sweep was performed.

## 2. Research basis

- [Robertson & Zaragoza, BM25 and Beyond](https://doi.org/10.1561/1500000019) describes the probabilistic lexical ranking family.
- [Cormack et al., RRF](https://cormack.uwaterloo.ca/cormacksigir09-rrf.pdf) combines reciprocal rank positions; cosine score margins do not enter its formula.
- [Bruch et al., fusion analysis](https://arxiv.org/abs/2210.11934) reports parameter sensitivity and pitfalls for RRF in hybrid retrieval.
- [Zhang et al., hybrid reranking](https://aclanthology.org/2023.findings-acl.880/) frames reranking as refinement of an upstream candidate list.

Repo-specific inference: global BM25+RRF lets exact lexical overlap change cross-document order even when the dense candidates are not near-ties. This explains the observed mis-citation class; it is not a claim made by the cited papers.

## 3. Results

Dev-selected winner: `None`.

| Mechanism | Exact top-1 | Điều@5 | MRR Điều | Dated failures |
|---|---:|---:|---:|---:|
| dense_only | 82/101 | 97/101 | 0.886133 | 0 |
| global_rrf | 76/101 | 97/101 | 0.847796 | 0 |

- No candidate passed the preregistered dev hard gates.
- Highest dev exact-top-1 candidate was `near_tie_0.05` at 83/101, but it introduced 5 regression(s) and reached Điều@5 97/101.
- No experimental candidate was run on test. Baseline parity only rechecked the already-exposed Phase 5/6 query set and did not influence candidate selection.

## 4. Recommendation and stop point

Do not implement any candidate. The research acceptance or baseline parity gate failed; a genuinely new preregistered mechanism is required.

The stale Phase 7 vehicle-paint fixture was not edited. No Phase 7 sealed command or downstream reseal was run.
