# Proposal: blind validation gate for the Phase-7 retrieval fix

## Decision requested after evaluation

This proposal does not approve a runtime change. It defines the single blind
experiment that can make the frozen Round-18 mechanism eligible for a later
implementation review.

The candidate keeps the current legal Điều/Khoản chunks and promoted dense
embeddings. Starting from the Round-16 authority + unique-Điều ColBERT ranking,
it may swap top-1 only with an article already in top-5 when body ColBERT,
title-only ColBERT and positive title-only BM25 all nominate the same Điều.
Identity, verified-status and hierarchy selections are protected. The unordered
Điều@5 set cannot change.

Round 18 passed the 77-query dev safety and latency gates, but was a no-op on
dev. It corrected the known Điều 26 mis-citation only after that test case was
already exposed. That is a plausible causal fix, not blind evidence.

## Why the next gate is external

The current development session knows all 77 dev and 19 exposed test records.
It cannot author new questions/qrels and still claim an unbiased result. The
private package must live outside this repository and be controlled by separate
topic-author, legal-assessor, adjudicator and evaluator roles.

The repository contains only the frozen evaluator and public protocol. It never
contains the private question text or qrels.

## Fixed holdout design

Use exactly 120 questions, 40 for each of `dat_dai`, `giao_thong` and
`lao_dong`:

- 72 naturalistic-core questions, 24/domain. At least 36 must originate from
  independent de-identified consultations; the remainder may be written by
  non-professionals from neutral fact sheets without statute wording.
- 48 diagnostic questions, 16/domain. Per domain: four repeated-phrase cases
  where the title provision governs; four body-governs negative controls; two
  precise numeric Khoản cases; two date/version cases; two missing/duplicate
  title fallbacks; and two generic-scope controls.

All grade-3 owner/version pairs must be absent from the existing 96 retrieval
gold records. At least half of primary target documents in each domain must
also be new. Exact duplicates, shared eight-token spans and manual scenario
near-duplicates are rejected before retrieval is run.

## Qrels

Two legally trained assessors independently apply: top-down legal recall,
everyday-fact to legal-fact decomposition, and filtering to the smallest
comprehensive provision set. A third legal role resolves every disagreement.

The assessor pool is deduplicated and randomized, with rank, score and system
identity hidden. It combines top-20 from BM25, dense BGE-M3, global RRF,
Round 16, Round 18 and a graph/hierarchy run. Assessors must additionally do
manual authoritative research.

Grades are: 3 primary governing authority, 2 jointly necessary/direct support,
1 context, 0 nonrelevant. Multiple grade-3 items are allowed. Every positive
qrel includes exact owner/Điều/version/document, a minimal quote or source hash,
effective-date reasoning, two annotator IDs and resolved adjudication state.

## Frozen evaluator workflow

The public harness is
`poc/scripts/blind_retrieval_evaluator.py`. Its dependency manifest is generated
only after all public proposal files are final.

```powershell
& '.\.venv-phase7\Scripts\python.exe' poc\scripts\blind_retrieval_evaluator.py --action verify-bundle
& '.\.venv-phase7\Scripts\python.exe' poc\scripts\blind_retrieval_evaluator.py --action validate-queries --private-dir D:\private_phase7_holdout
& '.\.venv-phase7\Scripts\python.exe' poc\scripts\blind_retrieval_evaluator.py --action seal-queries --private-dir D:\private_phase7_holdout
& '.\.venv-phase7\Scripts\python.exe' poc\scripts\blind_retrieval_evaluator.py --action prepare-private-cache --private-dir D:\private_phase7_holdout --device cuda
& '.\.venv-phase7\Scripts\python.exe' poc\scripts\blind_retrieval_evaluator.py --action prepare-assessment-pool --private-dir D:\private_phase7_holdout --device cuda
& '.\.venv-phase7\Scripts\python.exe' poc\scripts\blind_retrieval_evaluator.py --action validate-private --private-dir D:\private_phase7_holdout
& '.\.venv-phase7\Scripts\python.exe' poc\scripts\blind_retrieval_evaluator.py --action seal-private --private-dir D:\private_phase7_holdout
& '.\.venv-phase7\Scripts\python.exe' poc\scripts\blind_retrieval_evaluator.py --action run-private --private-dir D:\private_phase7_holdout --device cuda
& '.\.venv-phase7\Scripts\python.exe' poc\scripts\blind_retrieval_evaluator.py --action score-private --private-dir D:\private_phase7_holdout
```

`prepare-private-cache` encodes new query, body and title ColBERT vectors at the
evaluator site. This is necessary because the Round-18 research cache covered
only the 96 old queries. It is offline evaluation preparation and does not
change runtime chunking or dense embeddings.

The two seals resolve the assessment-pool dependency without leaking labels.
Queries and role metadata are immutable before any retrieval output exists;
then the harness creates the randomized, system-hidden pool. Qrels are authored
only after that pool and are sealed before the three final ranking repetitions.
Retrieval actions never parse `qrels.jsonl`. The scoring action refuses to run
twice. Exact schemas are in
[the authoring guide](phase7-blind-holdout-authoring-guide.md).

## Acceptance contract

Primary correctness is top-1 membership in any grade-3 owner/version valid on
the requested date. Pass requires all of the following:

1. Bundle/private/cache hashes and role-separation certificate pass.
2. All 120 queries are double-judged and all top-5 results are judged.
3. Zero Round-16-correct → Round-18-wrong exact top-1 regression.
4. Zero new dated-version failure and zero unordered Điều@5 change.
5. At least six candidate-only exact wins, including one naturalistic win, with
   two-sided exact McNemar `p <= 0.05`.
6. Positive mean MRR delta with 100,000-flip paired-randomization `p <= 0.05`;
   Recall@5 cannot decrease.
7. Three identical ranking hashes.
8. Candidate warm p95 is within 0.25 seconds and no more than 1.10x same-run
   global RRF.

Safety failure produces `BLIND_FAIL_NEW_MECHANISM_CLASS_REQUIRED`. Insufficient
benefit produces `INCONCLUSIVE_NO_DEMONSTRATED_BENEFIT`. Only
`BLIND_PASS_ELIGIBLE_FOR_USER_IMPLEMENTATION_REVIEW` permits a later user
decision about runtime integration.

After final scoring, the holdout is exposed. A modified candidate requires a
new private holdout; it may not be rescored on this one.

## Blast radius after a future pass

A pass still does not modify files automatically. The subsequent implementation
phase would update the three authoritative retrieval paths (local exact, Neo4j
exact and Phase-5 exact), add offline title/token artifacts and parity tests,
update the stale Phase-7 vehicle-paint fixture using verified IDs, then re-seal
Phase 7 through 14.5 under the full protocol. No rechunking is proposed.
