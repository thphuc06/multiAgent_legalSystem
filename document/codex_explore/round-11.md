# Authority-locked BGE-M3 ColBERT tail — Round 11

## Outcome

**NO_ELIGIBLE_CANDIDATE.** Test remained closed. BGE-M3 ColBERT improved the
validated Round-10 authority core from 75/77 to 76/77 Điều@5 without a protected
top-1 regression, but one speed-range query remained rank 8 and latency exceeded
the preregistered relative gate.

Design hash: `2cf6f0c9fae8f006d4cbcf48b59003c509ad55cb6229e884619b47610bd157df`.
Inventory: 77 dev / 19 unscored test.

| Mechanism | Exact | Điều@5 | MRR | Regressions |
|---|---:|---:|---:|---:|
| dense_only | 61/77 | 74/77 | 0.876443 | — |
| global_rrf | 60/77 | 74/77 | 0.866790 | — |
| authority_dense_tail | 71/77 | 75/77 | 0.945707 | — |
| authority_colbert_tail10 | 71/77 | 76/77 | 0.952922 | 0 |
| authority_dense_colbert_rrf_tail10 | 71/77 | 76/77 | 0.949026 | 0 |

Cached-tail retrieval p95: 0.1310s; standalone warm ColBERT query encode p95: 0.0119s; summed p95: 0.1429s; control: 0.0727s.

Both candidates had zero dated-version failures and zero protected regressions.
The pure ColBERT tail repaired the colloquial overtime-factor miss (rank 9 under
the Round-10 dense tail). It did not repair the remaining speed query: expected
Điều 5/Khoản 3 stayed rank 8 although it was inside the frozen dense top-10.

The model cache contains 489 unique passages and 81,162 token vectors. Two
passages with empty raw text were represented by an empty token matrix and a
deterministic score of 0. The pinned checkpoint itself established the ColBERT
head dimension as 1024; both pre-scoring cache incidents and their correction
are recorded in `encode_incident.md`.

## Interpretation

Late interaction is a useful tail signal, but it is not the best mechanism for
this POC: it remains a neural online stage, doubles the relative p95 here, and
still misses an exact numeric provision whose lexical score is already strong.
The next preregistered mechanism will compose two independently observed safe
ideas: preserve the Round-10 authority-selected top-1, then apply the Round-1
document-slot invariant only to the remaining dense tail. This lets lexical
evidence disambiguate provisions inside one instrument while forbidding it from
changing cross-document tail slots.

Primary basis: BGE-M3 exposes multi-vector retrieval and ColBERT defines MaxSim
late interaction (<https://aclanthology.org/2024.findings-acl.137/>,
<https://arxiv.org/abs/2004.12832>). Structure-aware statutory retrieval is
supported by the observed value of legislative topology in G-DSR
(<https://aclanthology.org/2023.eacl-main.203/>) and, more recently, by
statute-centric graph-guided retrieval results
(<https://aclanthology.org/2026.acl-long.2112/>). The document-slot composition
is a repo-specific invariant inferred from those principles, not a claim made
verbatim by either paper.

Decision: do not implement Round 11 and do not open test.
