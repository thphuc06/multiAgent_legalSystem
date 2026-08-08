# Phase 15.1 — Round 18 experimental integration report

Date: 2026-08-08

## Outcome

Status: `EXPERIMENTAL_E2E_READY`.

Round 18 is now wired into an opt-in `round18_experimental` runtime using
on-demand ColBERT. Baseline `baseline_r2` remains the default. This status says
that the experimental engineering path can execute end to end; it is not a
retrieval-quality pass, blind-validation pass, legal validation, default
promotion, or production claim.

## Frozen contracts

- Preregistration profile ID:
  `9fb7ea64b22d344cefba48fb4f9226beacc8a4ef9b82881bf74fb8aa0d231479`.
- Implementation freeze ID:
  `895ec1222d9bb2c7f64c6803664eedc358921a4cf05ccaded8dc5c3e16a0037a`.
- Live experimental stack ID:
  `454490a3be264be0d680dcf11f7c6b0ec81265b0ef7e45f8a39ff69b5f4937ab`.
- Frozen Round-18 research design:
  `17dd217907e5529f26220c10bd4789bdedd7a1d0c3a5f107d21a1c969b6ee234`.

The implementation manifest was frozen after lint, compile, `78/78` focused
tests, and reference-function parity, and before the live retrieval execution.
No algorithm, query, weight, threshold, pool size, or invariant was changed
after the live result.

## Implementation

The new `phase15_round18.py` module recreates the full prerequisite path:

```text
full-corpus dense + BM25
  -> Round-10 authority arbitration
  -> Round-15 ten unique-Điều candidates
  -> Round-16 exact body ColBERT baseline
  -> Round-18 title ColBERT + positive title BM25 consensus
```

It reuses the already-loaded Phase 7 BGE-M3 transformer backbone and loads only
the pinned ColBERT linear head. Query, ten candidate bodies, and ten titles are
encoded per request. No token-vector cache or request trace is written.

The debug UI exposes `baseline_r2` and `round18_experimental`; baseline is
first/default. Switching closes the previous specialist runtime before loading
the next profile, preventing two BGE-M3 stacks from being intentionally held at
once. The experimental path never silently falls back to baseline.

## Verification

- New and regression tests: `78/78 passed`.
- Ruff for new runtime/tests: passed.
- Python compile for runtime and debug UI: passed.
- Frozen reference pure-function parity: passed for unique-Điều selection,
  unique tail, title BM25, and top-one swap.
- Protected retrieval files changed: none.
- Persistent experimental cache/output files created: none.

One initial launcher attempt stopped before runtime construction because the
shell process had not loaded the Neo4j variables from `.env`. It made no
retrieval call. The same frozen code and question were then invoked after
loading the existing variables without logging their values.

## Live observation

Question: “Thời gian thử việc tối đa là bao lâu theo Bộ luật Lao động?”

```text
emergency: NONE
triage: lao_dong
sufficiency: NOT_APPLICABLE_TRA_CUU
specialist: ABSTAIN / EVIDENCE_ABSTAIN
final structural verification: PASS
communicator: ABSTAIN
Round-18 top-five-set invariant: PASS
```

Round-18 trace:

- selection reason: `identity`;
- triple consensus: false;
- swap performed: false;
- baseline and final five-Điều sets/orders were identical;
- observed process RSS after initialization: about 1.58 GB;
- observed process RSS after the complete run: about 3.44 GB;
- observed RSS delta: about 3.34 GB;
- wall time: 125.4 seconds.

The explicit phrase “Bộ luật Lao động” activated the frozen authority identity
guard. Under the Round-18 contract, title/body consensus is not permitted to
override an identity decision, so no swap occurred. The specialist then
abstained, and the Communicator produced the standard five-section safe
refusal. This run demonstrates the intended guard and fail-closed pipeline; it
does not demonstrate improved answer quality.

## Boundaries and next decision

The current E2E application can now compare baseline and Round 18 without
changing the default retriever. Round 18 still lacks independent blind evidence
and therefore remains experimental. The observed abstention must not be used to
weaken the authority guard or tune retrieval against this exposed question.

The next planned work remains Phase 15.2 (additional specialist and
multi-domain fan-out/fan-in) or a separately approved quality-diagnostic phase
that observes why verified evidence becomes `EVIDENCE_ABSTAIN` without changing
the frozen retrieval contract.
