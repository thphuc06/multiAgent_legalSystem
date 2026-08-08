# Phase 15.2a — Evidence-readiness diagnostic plan

Date: 2026-08-08

Status: `PREREGISTERED_NON_SEALED_DIAGNOSTIC`

## 1. Scope

Phase 15.2 in the main proposal remains the multi-domain fan-out/fan-in phase
and still requires at least two implemented specialist domains. This bounded
15.2a subphase diagnoses the current single-domain `EVIDENCE_ABSTAIN` before
that expansion. It does not add a domain, change retrieval, or claim legal
quality.

The observed live path stops here:

```text
retrieval agent output
  -> Phase 7.6 verification is not VERIFIED
  -> specialist returns EVIDENCE_ABSTAIN
  -> relevance grading is not called
  -> conclude/synthesis is not called
  -> downstream composition preserves the abstention
```

## 2. Frozen diagnostic question and profiles

The diagnostic reuses exactly the already exposed demonstration question from
Phase 15.0/15.1. Only its SHA-256 is stored in the machine-readable contract;
the text is not written to diagnostic output.

Two profiles are compared once each:

- `baseline_r2`;
- `round18_experimental`.

Both use the current-snapshot compatibility stack, `cache_mode=bypass`, the
same domain and date, and the existing Neo4j/Ollama services. Round 18 remains
opt-in. There is no silent fallback between profiles.

## 3. Read-only trace contract

The diagnostic derives a compact report from the already captured
`Phase15SpecialistExecution`. It may contain:

- retrieval and verification statuses;
- retrieval/verification run hashes;
- packet status and packet abstention reason codes;
- retrieval-level abstention reason codes;
- per-attempt decision action/origin/reason, guard result, counts, validation
  error codes, temporal ambiguity count, and timing;
- verification envelope/item defect codes;
- specialist status/reason, model/tool call counts, and whether relevance or
  conclude could have been reached;
- Round-18 selection metadata when available.

It must not contain question text, rewritten query text, evidence text,
extracts, titles, source descriptors, model prompts/responses, or raw UUID-like
candidate/owner identifiers. The report stays in memory during live execution;
the repository receives only a redacted aggregate summary with no private
legal content.

## 4. Classification rules

The root stage is deterministic:

1. `retrieval_output.status == ABSTAIN` -> `RETRIEVAL_AGENT_ABSTAIN`.
2. Ready retrieval plus `PASSTHROUGH_ABSTAIN` ->
   `VERIFIER_PASSTHROUGH_INCONSISTENCY` (contract anomaly).
3. `verification.status == REJECTED` -> `VERIFIER_REJECTED_PACKET`.
4. Verified evidence plus specialist model/schema failure ->
   `SPECIALIST_MODEL_OR_SCHEMA_FAILURE`.
5. Verified evidence plus relevance/rewrite exhaustion ->
   `SPECIALIST_RELEVANCE_OR_COVERAGE_LIMIT`.
6. Answered output -> `ANSWER_PATH_REACHED`.

For a retrieval abstention, the diagnostic also reports the terminal retrieval
decision reason and validation errors so that ranking failure, planner failure,
temporal ambiguity, and packet-assembly failure are not conflated.

## 5. Acceptance and stop conditions

`DIAGNOSTIC_COMPLETE` requires:

- unit tests for redaction, classification, ready/rejected/abstain branches,
  and trace cardinality;
- unchanged protected retrieval sources and frozen Phase 15.1 hashes;
- one baseline and one Round-18 run, or an honest infrastructure stop;
- no persisted request/evidence trace;
- a root-cause stage supported by machine-readable reason codes.

If evidence points to ranking, candidate generation, query rewriting,
thresholds, corpus, graph data, or acceptance-gate changes, stop and request
user approval. A non-retrieval wiring/contract defect may be fixed only after
adding a failing regression test. No sealed action is permitted.

Possible outcomes are `DIAGNOSTIC_COMPLETE`, `INFRASTRUCTURE_BLOCKED`, or
`PROTOCOL_CHANGE_REQUIRED`. None is a retrieval or legal-quality PASS.
