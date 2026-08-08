# Field-aware provision title consensus — Round 18

## Boundary and data viability

Research-only; runtime, gold, config and sealed artifacts were not changed. The
77 dev records were used for selection. The 19 previously exposed test records
were run once only after a dev winner and three deterministic hashes were
frozen; their result was not used to alter the mechanism.

- Design hash: `17dd217907e5529f26220c10bd4789bdedd7a1d0c3a5f107d21a1c969b6ee234`
- Frozen input hash: `5dcbc8880e62d4f0865297109551269fb56b240f32c0b5b780ee7f2da99a38ec`
- `nodes.base.jsonl` hash: `cd7e7ce5bde4447c9fb036a736939bb60657cc70cb318723714e87104c13f4dc`
- Nonempty title coverage: 2,433/2,980 Điều globally and 662/770
  candidate occurrences on dev (85.97%)
- Dev title cache: 394 Điều, 340 nonempty titles, 6,001 tokens; encode time
  1.56 seconds
- No score margin, fusion weight, K, model or threshold sweep

## Mechanism

Round 18 keeps the complete Round-16 ranking unless a boolean verifier passes.
An override may only swap top-1 with an article already in the existing top
five; therefore the unordered Điều@5 set cannot change. Authority decisions
supported by identity, verified status or legal hierarchy cannot be overridden.

Three preregistered verifiers were compared:

1. body-ColBERT and title-ColBERT nominate the same article;
2. body-ColBERT, title-ColBERT and positive title-BM25 all nominate the same
   article;
3. dual ColBERT agreement plus deterministic `Điều nào/Điều mấy` localization
   intent.

The title field stays separate from owner/body text. BM25 cannot promote an
article merely because a subordinate passage elsewhere repeats the phrase.

## Dev result

| Mechanism | Exact | Điều@5 | MRR | Protected regressions | p95 | Ratio |
|---|---:|---:|---:|---:|---:|---:|
| Round-16 baseline | 71/77 | **77/77** | 0.957792 | — | 0.1702 s | 1.1090x |
| body/title ColBERT consensus | 71/77 | 77/77 | 0.957792 | 1 | 0.1607 s | 1.0467x |
| body/title ColBERT + title-BM25 consensus | 71/77 | **77/77** | 0.957792 | **0** | **0.1568 s** | **1.0217x** |
| localization + body/title consensus | 71/77 | 77/77 | 0.957792 | 0 | 0.1607 s | 1.0467x |

The dual verifier changed two dev queries: it fixed
`labor_dev_overtime_pay_compressed` but regressed
`traffic_dev_prohibited_turn_patch_colloquial`. The title-BM25 requirement
blocked both changes; the selected winner was therefore a **no-op on all 77 dev
queries**, not a demonstrated dev improvement. Its three determinism hashes
were identical—and identical to Round 16:
`5fdc9a132115ab20373933b533cb15728fa0d97fbbebb78380b55e136b89573d`.

Dev status: **FROZEN_DEV_WINNER_REQUIRES_BLIND_HOLDOUT**. This means the
candidate was safe under the preregistered dev gate, not that its benefit was
validated.

## One-way exposed regression

Decision: **EXPOSED_REGRESSION_FAIL_NO_RETUNING**.

| Scope | Exact owner/version top-1 | Điều top-1 | Điều@5 | MRR Điều | Dated failures |
|---|---:|---:|---:|---:|---:|
| dev | 71/77 | 71/77 | 77/77 | 0.957792 | 0 |
| exposed test | **13/19** | **14/19** | 15/19 | 0.782519 | 2 |
| all | **84/96** | **85/96** | 92/96 | 0.923103 | 2 |

The winner changed exactly one query relative to Round 16:
`phase7_test_labor_probation_location`. All three independent fields nominated
`dieu:139264:main:26`, so the result changed from wrong Điều 7/document 37366
to the exact expected Điều/owner/version 26/document 139264. There were no new
regressions.

However, the four previously exposed Điều@5 misses and two dated owner/version
failures remained. Consequently the design does not satisfy the full regression
contract and cannot be implemented or resealed.

## Interpretation

This is the first tested mechanism that repairs the original BM25
mis-citation without changing any dev result: cross-field agreement distinguishes
a governing provision title from a body clause that repeats the query phrase.
Provision-level statutory research similarly warns that topical similarity is
not equivalent to an operative legal provision
(<https://link.springer.com/article/10.1007/s10506-025-09501-6>).

But the evidence is not an unbiased generalization result. The only observed
behavioral improvement occurs on an already exposed query, while the dev winner
is a no-op. Claiming success or tuning the verifier further on the exposed set
would be overfitting.

## Required next step

Stop retrieval tuning here. Preserve the triple-consensus candidate as a frozen
research proposal, keep the 19 records as an immutable exposed regression set,
and construct a new independently authored blind holdout containing both:

- positive cases where a provision title is the governing source while another
  document repeats the phrase; and
- negative controls where body/title agreement would incorrectly override a
  currently correct authority result.

The mechanism may be considered for runtime implementation only if it passes
that unseen holdout under a predeclared acceptance rule. The other exposed
recall and owner/version failures require separate future mechanism classes and
must not be patched before blind validation of this primary fix.

Statutory graph structure remains relevant
(<https://aclanthology.org/2023.eacl-main.203/>), while ColBERTv2 supplies the
separate token-level semantic channel
(<https://aclanthology.org/2022.naacl-main.272/>). The boolean three-field
consensus is a repo-specific inference, not a claim from those papers.

## Machine-readable evidence

- `rank_trace.jsonl`: SHA-256 `dea94a68da65f6aaed181291196d54b1d7312f664703491cc359722cb9c17721`
- `metrics.json`: SHA-256 `341ada80944367c21ef3e0b5c69916562b54c11983a95c71e10796ef28cef076`
- `exposed_regression_decision.json`: SHA-256 `ec40ad1438d03a438dcc99639bcb0af9698a1f2414bce571afabd280e95a995c`
- Supporting evidence: `title_inventory.json`, `preregistered_design.json`,
  `mechanism_selftest.json`, `dev_metrics.json`, `dev_selection.json`,
  `dev_rank_trace.jsonl`, `frozen_winner.json`, and `verification.json`
