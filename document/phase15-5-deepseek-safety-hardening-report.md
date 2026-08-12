# Phase 15.5 — DeepSeek-primary safety hardening report

Date: `2026-08-09`

Status: `IMPLEMENTED_NON_SEALED_ENGINEERING_SAFETY_HARDENED_WITH_KNOWN_E2E_BLOCKERS`

## 1. Result

The active Phase 9–15 demo now treats a DeepSeek response as a typed provider
outcome rather than an optional dictionary. Exact JSON Schema validation runs
before caller use and before cache replay. Retry/fallback decisions are
explicit, and metadata-only provider provenance is visible in the debug UI
and E2E trace.

This is an engineering-safety result, not a semantic, retrieval, legal,
blind-validation or production-quality promotion.

## 2. Implemented changes

### 2.1 Provider boundary

- Added typed outcomes for success, cache hit, unavailable provider, HTTP and
  transport errors, invalid response/JSON/object and schema-invalid output.
- Added exact JSON Schema validation with `jsonschema==4.26.0`.
- Retry is limited to declared retryable HTTP status codes. A non-retryable
  client error stops immediately.
- Invalid cached content is rejected and cannot reach a caller.
- Availability failures may recommend the configured Qwen fallback. Semantic
  grounding or injection failures are still abstention boundaries; a fallback
  provider is not used to force an answer through them.

### 2.2 Observability

- Every DeepSeek call exposes bounded model, cache kind, request/response
  hashes, provider request ID, finish reason, token counters, attempts, HTTP
  codes, latency, cache state, schema error path and fallback recommendation.
- Raw prompts, raw responses and API keys are not present in the trace.
- The trace buffer is context-safe across LangGraph child contexts. The first
  immutable implementation lost child-call telemetry in E2E; the live test
  found this and it was replaced by a shared thread-safe buffer.
- The debug UI and exposed E2E runner display this provenance.

### 2.3 Retrieval authority/scope successor

Live E2E found a same-role scope error: the employee-resignation flow selected
a low-authority circular scoped to domestic workers instead of the general
Labor Code provision. The protected Round-18 and role-aware predecessor were
not edited.

The new Phase-15.5 successor performs a bounded arbitration only over the
existing top five:

1. the question must expose an obligation relation and an identifiable role;
2. the candidate must have the same obligation-holder role;
3. its authority band must be strictly higher than the current first hit;
4. an explicit instrument-identity selection is preserved;
5. the set of top-five articles cannot change.

There is no provision ID, document ID, gold answer or runtime query exception
in this rule. The profile and predecessor hashes are recorded in
`poc/config/phase15_5_authority_scope_guard.json`.

The exposed E2E fixture answer key for employee resignation was also updated
to the current reviewed checklist fact key. This is non-sealed test data; no
historical seal was changed.

## 3. Real tests

### 3.1 Live DeepSeek component smoke

All nine exposed demo cases were run through real Phase 9, 10 and 11 calls
with a client that raises if Qwen fallback is attempted:

```text
27 / 27 component stages passed
DeepSeek fallback used: 0
```

The actor-direction minimal pair, multi-issue story and threatened-but-not-
completed event retained their intended narrative distinctions at these
component boundaries. This is exposed smoke data, not independent validation.

### 3.2 Live retrieval and E2E

- Direct retrieval for employee resignation selected Labor Code Article 40,
  Clause 2 as rank one and produced `EVIDENCE_READY`.
- Full employee-resignation E2E asked the current contract-type fact once,
  reached `SUFFICIENT`, applied `same_role_higher_authority_recovery`, selected
  `khoan:dieu:139264:main:40:2`, returned `ANSWERED`, and made 10 successful
  DeepSeek calls with no fallback.
- The complete exposed nine-case matrix ran in one shared runtime. Six cases
  returned an answer: employer dismissal, employee resignation, bankruptcy
  wage priority, probation pay, original-diploma retention, and the mixed
  story. Every recorded DeepSeek call was `SUCCESS`; no provider fallback or
  schema failure occurred.
- Employer dismissal selected Article 41; employee resignation Article 40;
  bankruptcy priority Article 48; probation pay Article 26; diploma retention
  Article 17.

### 3.3 Unit/focused/full suite

```text
Phase-15.5 authority boundary tests: 6 passed
Combined provider/role/authority focused tests: 31 passed
Ruff and py_compile on changed runtime/scripts: passed
Full tests/poc: exactly 5 failures, matching the known baseline; no new failure
```

The five existing failures remain the Phase-11/12 frozen hash drift tests,
the Phase-13 manifest/frozen-contract tests and the Neo4j total-budget fixture.
They were not repaired or re-sealed in this phase.

`uv lock --check` could not spawn on this Windows environment and returned OS
error 1920. The lock already contained `jsonschema 4.26.0`; its project
dependency and `requires-dist` entries were updated and inspected directly.

## 4. Important blockers found

### 4.1 Dynamic outside-checklist safe stops

Both overtime variants and the threatened-future dismissal case ended as
`NO_GROUNDABLE_EVIDENCE`. The audit shows verification
`PASSTHROUGH_ABSTAIN`, before dynamic grading or specialist generation. These
are fail-closed outcomes, not DeepSeek schema failures, but they mean the demo
does not yet answer those valid labor questions.

### 4.2 Multi-issue relation/retrieval instability

The mixed wage + social-insurance + termination story is not reliable. Across
fresh live runs it returned different evidence combinations, including a
domestic-worker circular plus Article 41 in one run and duplicate Article 40
employee-duty evidence in another. The latter conflicts with the employer-
dismissal event in the narrative.

The current Final Verifier passed both because it validates structural
provenance, not semantic role entailment. This is the strongest remaining
safety blocker and demonstrates why the uncalibrated semantic evaluator must
not yet be wired as an enforcement gate.

## 5. Overfitting assessment

The provider hardening and authority guard are not fitted to a provision or a
memorized question. The guard has negative boundary tests for explicit
instrument identity, missing obligation relation, different role, same/lower
authority and candidates outside the configured window. Removing the guard
reproduces the wrong-scope E2E selection; keeping it fixes the employee case
without changing the other eight exposed cases' top article sets.

That is still not evidence of broad retrieval improvement. The matrix is
visible and small, and the multi-issue instability remains. No GEPA/DSPy
optimization, prompt patch or independent holdout was consumed in this phase.

## 6. Decision and next work

DeepSeek is suitable as the active engineering primary with typed fail-closed
boundaries and visible provenance. The debug UI is demoable for the verified
single-issue/lookup flows above, but the mixed, overtime and hypothetical
flows must be presented as known limitations.

The next high-impact phase should first create and calibrate a role/event/
issue evaluator on disjoint tune and search-validation data, then partition a
multi-issue narrative into independently retrieved evidence packets. Only
after that gate is stable should it receive runtime abstention authority and
be tested on a newly created independent holdout.

Historical Qwen seals, Phase 6/7 retrieval contracts, Phase 13 seal and frozen
Round 18 remain unchanged.
