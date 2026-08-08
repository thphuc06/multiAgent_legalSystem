# Phase 15.1 — Round 18 experimental retrieval integration

Date: 2026-08-08

## 1. Decision and claim boundary

Phase 15.1 ports the frozen Round-18 triple-consensus candidate into an
explicitly opt-in live runtime. The selected representation mode is
**on-demand ColBERT** because the machine currently has about 13 GB free RAM
and 6.3 GB free VRAM, while a full-corpus token cache would introduce a large
new persistent artifact and a separate build lifecycle.

The implementation status is `NON_SEALED_EXPERIMENTAL`. It is for technical
E2E comparison only. It cannot imply blind-validation success, legal quality,
production readiness, a reseal, or permission to replace baseline R2.

## 2. Exact mechanism to port

The integration must reproduce the complete tested candidate path, not apply a
standalone top-one swap to current R2 output:

```text
current pinned corpus + current domain/as-of eligibility
  -> full-corpus dense score + corpus-wide BM25
  -> Round-10 identity/status/hierarchy arbitration
  -> Round-15 ten unique-Điều representatives
  -> Round-16 exact body ColBERT MaxSim
  -> Round-16 baseline unique-Điều order
  -> Round-18 title ColBERT + positive title BM25
  -> top-five-preserving swap only on three-way agreement
```

Frozen constants:

- article pool: 10 unique Điều representatives;
- output: first 5 hits;
- RRF constant: 60;
- lexical weight: 0.2;
- title field: `Dieu.tieu_de` from `nodes.base.jsonl`;
- body field: the same owner raw text used by the research runner;
- BGE-M3 revision: `5617a9f61b028005a4858fdac845db406aefb181`;
- ColBERT head SHA-256:
  `19bfbae397c2b7524158c919d0e9b19393c5639d098f0a66932c91ed8f5f9abb`;
- authority guard reasons: `identity`, `verified_dense`, `verified_global`,
  `hierarchy_dense`, `hierarchy_global`;
- no learned score, threshold, query literal, or tuning sweep.

The unordered five-Điều set must be identical to the Round-16 baseline. The
experimental verifier can only swap top one with an already-present baseline
top-five candidate. It cannot change version/as-of eligibility.

## 3. Runtime architecture

- Add a new experimental module; do not modify `lexical.py`, `retrieval.py`,
  `neo4j_phase.py`, or `embedding.py`.
- Reuse the already-loaded Phase 7 SentenceTransformer backbone for dense and
  ColBERT encoding; load only the pinned ColBERT linear head.
- Encode the query and at most ten candidate bodies plus ten titles on demand.
  Do not create a full-corpus token-vector cache.
- Expose two profiles: `baseline_r2` and `round18_experimental`.
- Default is always `baseline_r2`; experimental activation must be explicit.
- Both profiles retain compatibility cache mode `bypass` and in-memory-only
  request state.
- Expansion, verification, specialist, Aggregator, final Verifier, and
  Communicator remain unchanged after the ranked hit list.

## 4. Freeze and fail-closed rules

The preregistration source of truth is
`poc/config/phase15_1_round18_on_demand.yaml`. Before model construction it
must validate its self-hash and every pinned corpus/model/research artifact.
Any drift, missing title/body, unavailable CUDA/model/head, empty eligible
candidate set, duplicate Điều, candidate membership failure, or top-five-set
violation stops the experimental request. There is no fallback from the
experimental profile to baseline inside the same request.

Baseline requests must not load ColBERT or validate experimental-only model
state.

## 5. Preregistered tests

1. Contract self-hash and artifact-drift rejection.
2. Feature flag defaults to baseline and rejects unknown modes.
3. Synthetic unit tests for unique-Điều selection, positive-title BM25,
   authority guard, triple agreement, missing title, deterministic ties,
   membership, and exact top-five-set preservation.
4. Pure-function parity against the frozen Round-18 reference code on fixed
   stored inputs without changing expected outputs.
5. On-demand encoder validation: no persistent token-cache file is created and
   the pinned ColBERT head is used.
6. Retrieval-tool contract: output remains `RetrievalHit`, expansion delegates
   to the unchanged Phase 7 graph expander, and non-bypass cache modes fail.
7. Existing Phase 15 and upstream regression suites remain green.
8. One live experimental E2E run after all preceding checks pass. Its result is
   observational only and cannot change this contract or retrieval constants.

## 6. Stop conditions

Stop and report `EXPERIMENTAL_INTEGRATION_FAILURE` without tuning if:

- the port cannot reproduce the frozen pure-function behavior;
- the current corpus/model artifacts do not satisfy the pinned contract;
- CUDA memory is insufficient for on-demand execution;
- any invariant fails;
- the live graph crashes or silently falls back to baseline.

If the live graph completes, report `EXPERIMENTAL_E2E_READY` only as an
engineering status. Whether the specialist answers or abstains is reported
separately and is not an acceptance gate.

## 7. Explicitly out of scope

- modifying queries, gold, corpus, chunking, embeddings, weights, thresholds,
  or acceptance gates;
- running a sealed action or resealing any prior phase;
- treating the exposed probation query as validation evidence;
- promoting Round 18 to the default retriever;
- adding other legal-domain specialists or multi-domain fan-out/fan-in.

## 8. Implementation result

Implemented and frozen on 2026-08-08. New/focused regressions passed `78/78`,
pure-function behavior matched the frozen Round-18 reference, and one live
Neo4j + Ollama execution completed without OOM or invariant failure. The live
question activated the frozen `identity` authority guard, so triple consensus
did not swap the ranking; the specialist remained `EVIDENCE_ABSTAIN` and the
Communicator refused safely.

Final engineering status is `EXPERIMENTAL_E2E_READY`, with baseline R2 still
the default. See
`document/phase15-1-round18-experimental-integration-report.md` for hashes,
memory observations, trace, and claim limitations.
