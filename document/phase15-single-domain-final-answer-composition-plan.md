# Phase 15 — Single-domain final-answer composition

**Status:** implemented and unit/integration tested, non-sealed  
**Scope:** `lao_dong` single-domain E2E composition  
**Target claim:** `TECHNICAL_PASS_FOR_SINGLE_DOMAIN_COMPOSITION`  
**Not a legal-quality claim:** no independent lawyer sign-off; no production-readiness claim

## 1. Why this phase exists

The target architecture in `document/agent-orchestration-spec.md` is:

```text
intake → triage → specialist_* → gather → aggregator → verifier
       → communicator → END
```

The current executable path stops after `specialist_lao_dong`. The specialist
already retrieves evidence, asks for missing decisive facts, applies the law,
and returns an `application` and `conclusion`. The debug UI renders those fields
directly. Consequently, the repository can test the specialist slice but cannot
yet test the proposed final-answer composition.

There is also an evidence-boundary problem. Phase 7.6 verifies the retrieval
packet before the specialist reasons over it, but `SpecialistOutput` preserves
only `evidence_id` and `owner_id`. A downstream communicator cannot safely
reconstruct a human-readable legal citation from those IDs alone. Re-running
retrieval would make the final answer depend on a second, possibly different,
retrieval result.

Phase 15 closes that orchestration gap without changing retrieval.

## 2. Research basis and design choices

### 2.1 Repository source of truth

- `document/agent-orchestration-spec.md` separates specialist opinions,
  aggregation, verification, and communication.
- `document/project-overview.md` describes the same multi-agent direction.
- `poc/src/legal_poc/specialist_engine.py` already bounds specialist tool/model
  calls and enforces evidence-ID membership.
- `poc/src/legal_poc/verification_runtime.py` already checks existence,
  temporal validity, quote integrity, and provenance for each retrieval packet.
- Phase 13 already owns intake sufficiency and interrupt/resume. Phase 15 must
  extend it additively rather than edit its frozen behavior.

### 2.2 LangGraph execution constraints

LangGraph checkpoints graph state at super-step boundaries. A node containing an
`interrupt()` restarts from the beginning on resume, so side effects before the
interrupt must be absent or idempotent. Phase 15 therefore keeps the existing
intake clarification nodes unchanged and places all new composition nodes after
the final specialist call.

References:

- <https://docs.langchain.com/oss/python/langgraph/interrupts>
- <https://docs.langchain.com/oss/python/langgraph/persistence>
- <https://docs.langchain.com/oss/python/langgraph/graph-api>

### 2.3 Bounded Phase 15 choice

For a single selected domain, `Aggregator` is a deterministic pass-through. It
does not debate with itself and does not generate new legal claims.

`Verifier` is deterministic in this phase. It checks that:

1. the specialist answer is backed by the exact retrieval packet captured from
   that specialist execution;
2. that packet passed the frozen Phase 7.6 verifier;
3. every cited evidence and owner pair still matches;
4. evidence text hashes are intact;
5. aggregation preserved the specialist's application, conclusion, assumptions,
   confidence, and calculation payload exactly.

`Communicator` is also deterministic. It reorganizes already-produced content
into the required five-section answer and does not ask an LLM to invent or
paraphrase additional legal propositions.

This is intentionally narrower than the eventual multi-domain Aggregator and
semantic claim-entailment Verifier.

## 3. Phase split

### Phase 15.0 — implement now

Deliver a real single-domain E2E path:

```text
Phase 14.5 emergency check (UI boundary)
  → Phase 14 triage (UI boundary)
  → Phase 9–13 intake/sufficiency
  → specialist_lao_dong + existing retrieval/Phase 7.6 verification
  → LegalOpinion adapter
  → Aggregator pass-through
  → final Verifier
  → Communicator
  → final_answer
```

The current dense + BM25 RRF retrieval stays unchanged.

### Phase 15.1 — shared retrieval upgrade, separate decision and experiment

Port the Round 18 top-five-preserving triple consensus into a reusable retrieval
component only after choosing and preregistering one live representation mode:

- **on-demand ColBERT:** lower artifact-management burden, higher request
  latency; or
- **precomputed full-corpus token cache:** lower request latency, but creates a
  new versioned model/corpus artifact that must be built, validated, and pinned.

Round 18 is not a drop-in re-ranker over the current top five. Its exact method
depends on the Round 10/15/16 candidate path, body ColBERT, title ColBERT, and
title BM25 consensus. Copying only the final swap would not reproduce the tested
candidate. Therefore Phase 15.1 must not be silently approximated.

Required safeguards:

- feature flag defaults to the current retriever;
- no change to corpus, chunking, embedding, gold fixtures, sealed state, or
  acceptance gate;
- benchmark latency and stability separately;
- label all evidence as POC evidence until human legal validation exists;
- do not claim that the synthetic Round 20/21 work authorizes integration.

### Phase 15.2 — multi-domain fan-out/fan-in

After at least two specialist domains implement the same `LegalOpinion`
contract:

- route to multiple specialists with LangGraph `Send`;
- gather independent opinions;
- aggregate conflicts with an explicit multidimensional matrix;
- add bounded repair routing from Verifier to the responsible specialist or
  Aggregator;
- test partial failure, timeout, and disagreement behavior.

### Phase 15.3 — quality evaluation

- create human-reviewed E2E scenarios distinct from retrieval qrels;
- separately score routing, factual sufficiency, citation preservation,
  answer completeness, abstention, and user-facing clarity;
- require legal review before any legal-quality or production claim.

## 4. Phase 15.0 contracts

### 4.1 Additive graph state

`Phase15CaseState` extends `Phase13CaseState` and carries only JSON-serializable
values:

- `specialist_evidence_packet`
- `specialist_verification`
- `opinions`
- `aggregated`
- `final_verification`
- `final_answer`

The existing `latest_output` remains the raw `SpecialistOutput` for debugging
and backward compatibility.

### 4.2 `LegalOpinion`

For an answered specialist result it includes:

- stable opinion ID and source specialist run ID;
- domain and issue;
- application and conclusion copied verbatim from `SpecialistIssue`;
- confidence, assumptions, and optional deterministic calculation payload;
- up to three cited evidence records containing the citation metadata and
  integrity hashes captured from the verified packet.

For an abstention it carries the original abstention reason and no evidence.

### 4.3 `AggregatedOpinion`

In Phase 15.0 this is a strict one-input transformation:

- one answered opinion → `READY`, exact content preservation;
- one abstention → `ABSTAIN`, no answer claim;
- zero or multiple opinions → fail closed.

### 4.4 `FinalVerification`

Result is `PASS` or `FAIL`, with machine-readable defect codes. A `FAIL` cannot
be repaired by the communicator and cannot produce an affirmative legal answer.

This verifier proves structural grounding and preservation. It does **not** prove
that the specialist's legal interpretation is correct; that remains a human
legal-evaluation requirement.

### 4.5 `Communicator`

The human-readable result has exactly these sections:

1. `Kết luận`
2. `Vì sao` with normalized legal citations
3. `Bạn nên làm gì`
4. `Giả định & giới hạn`
5. `Disclaimer`

Because `document/risk-compliance.md` and `config/disclaimer.txt` do not yet
exist, Phase 15 uses an explicitly marked POC placeholder notice. It must not be
presented as an approved legal disclaimer.

## 5. Runtime invariants

- The evidence packet is captured from the same specialist tool call that
  produced the answer; no retrieval replay is permitted for composition.
- Each assessor/retrieval attempt may produce a packet, but only the verified
  packet containing all final cited evidence may back the opinion.
- No raw Pydantic object is stored in graph state.
- An answered specialist result without a matching verified packet becomes a
  verifier failure, not a best-effort answer.
- Unknown evidence IDs, mismatched owners, altered text hashes, duplicate
  citations, or altered aggregate content fail closed.
- The communicator receives only the validated aggregate and its citations.
- Phase 15 never calls a sealed action and never changes retrieval parameters.

## 6. Implementation work packages

### WP1 — contracts

- Add strict Pydantic models for state, opinions, aggregate, verification, and
  communicator output.
- Validate answered/abstain state combinations and unique evidence IDs.

### WP2 — specialist evidence capture

- Add a wrapper over the existing `VerificationBackedTools` that records each
  retrieval/verification pair.
- Invoke the existing specialist engine with its existing planners, budgets,
  fact catalog, and calculator.
- Preserve `classify_fact_value` so the existing interrupt/resume path remains
  compatible.

### WP3 — aggregation, verification, communication

- Build the single-domain `LegalOpinion`.
- Pass it through the bounded Aggregator.
- Verify exact evidence and content preservation.
- Render the five-section final answer.

### WP4 — graph composition

- Create `build_phase15_full_graph` additively.
- Reuse Phase 9–13 nodes and routes.
- Replace only the terminal specialist edge with:
  `aggregate → verify → communicate → END`.

### WP5 — UI and tests

- Switch the debug UI to Phase 15 state/graph.
- Render `final_answer` while retaining raw specialist diagnostics.
- Unit-test models, citation formatting, pass-through preservation, fail-closed
  tampering, abstention, and evidence capture.
- Graph-test no-clarification and resume paths with scripted runtimes.
- Run focused tests, existing Phase 13 tests, and static compilation.

## 7. Acceptance criteria for Phase 15.0

The phase may report `TECHNICAL_PASS_FOR_SINGLE_DOMAIN_COMPOSITION` only when:

- all new tests pass;
- relevant existing Phase 13/specialist tests still pass;
- an answered result cannot reach `final_answer` unless its exact evidence
  packet was `VERIFIED`;
- tampered evidence or aggregate content yields a safe failure answer;
- the debug UI reads `final_answer` from the graph state;
- retrieval source files and frozen/sealed artifacts are unchanged.

This result means the orchestration is technically connected and bounded. It
does not mean Round 18 is validated, that legal answers are correct, or that the
system is ready for real legal advice.

## 8. Explicit stop conditions

Stop and request a decision before:

- changing retrieval candidate generation, weights, thresholds, or ranking;
- choosing the Phase 15.1 ColBERT representation/cache mode;
- changing corpus, chunking, embeddings, qrels, gold fixtures, or acceptance
  gates;
- adding an official disclaimer without a reviewed risk/compliance source;
- modifying a protocol after a sealed or preregistered evaluation has started.

## 9. Implementation result — 2026-08-08

Implemented additively in:

- `poc/src/legal_poc/phase15_models.py`
- `poc/src/legal_poc/phase15_runtime.py`
- `poc/src/legal_poc/intake_graph_phase15.py`
- `poc/scripts/debug_ui.py`
- `tests/poc/test_phase15_composition.py`

Focused Phase 15 plus Phase 13/specialist regressions passed `60/60`. An
additional compatibility suite brings the focused total to `67/67`. Tests
cover exact retrieval/verification-run linking, evidence preservation, invalid
or missing evidence, aggregate/opinion tampering (including a recomputed
opinion ID), abstention, citation formatting, the direct `tra_cuu` E2E path,
and LangGraph interrupt/resume before final answer.

No retrieval module, runtime retrieval parameter, corpus, embedding, qrel, gold
fixture, sealed state, or Round 20/21 private artifact was changed. The debug UI
now invokes `build_phase15_full_graph` and renders graph-owned `final_answer`.
If triage selects a domain other than `lao_dong`, the current UI stops with an
explicit unsupported-domain message; it never sends that case to the labor
specialist as a fallback.

The result is `TECHNICAL_PASS_FOR_SINGLE_DOMAIN_COMPOSITION`. It is not a
legal-quality result. A live acceptance attempt was made after Neo4j and Ollama
became available, but stopped fail-closed while constructing
`SpecialistRuntime`, before any legal query/retrieval/model call. Phase 7.5's
frozen input contract expects an older Phase 6/database/config snapshot than
the current runtime artifacts. Examples observed read-only:

- expected/current Phase 6 input manifest hash:
  `d49d165c…` / `258faa37…`;
- expected/current database content hash: `3cb41472…` / `240a8593…`;
- expected/current embedding config hash: `abffcd9f…` / `e64ff3c1…`;
- expected/current Neo4j config hash: `65315d01…` / `c547ac3c…`.

No guard was bypassed, no frozen hash was edited, and no sealed action ran.

After explicit authorization, an additive non-sealed compatibility profile was
introduced for the current snapshot. Its contract is documented in
`document/phase15-current-snapshot-compatibility-contract.md`; it pins the base
R2 retrieval behavior and all current runtime inputs, changes only the stale
input contract, requires cache bypass, and keeps execution state in memory.

The subsequent Neo4j + Ollama live run completed the whole graph. Triage routed
the question to `lao_dong`; Aggregator, final Verifier, and Communicator all ran.
The specialist returned `EVIDENCE_ABSTAIN`, so the system emitted a safe
five-section refusal instead of inventing a legal answer. This removes the
snapshot-construction blocker and proves technical fail-closed connectivity,
but it does not establish a successful retrieval-grounded answer or legal
quality. Phase 15.1 remains stopped at the representation/cache decision
described above, and Round 18 remains unintegrated.
