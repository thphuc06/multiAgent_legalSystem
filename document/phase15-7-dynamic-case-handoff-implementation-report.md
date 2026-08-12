# Phase 15.7 — dynamic Case File handoff implementation report

Date: `2026-08-11`

Status: `J0_PASS_J1_FAIL_CONSUME_LOCKED`

Claim ceiling: source-ID selection engineering diagnostic only. No legal
accuracy, generalization, production-readiness or Gate-H-pass claim.

## 1. Outcome

The dynamic Case File handoff is implemented behind `off`, `shadow` and
`consume` modes. The runtime is usable in shadow mode, but consumption is
deterministically locked because the preregistered J1 quality gate did not
pass.

```text
J0 contract/mechanics       PASS
J1 live shadow              FAIL
J2 opt-in consume           NOT_AUTHORIZED
J3 default promotion        NOT_REQUESTED
Gate H                      DEFERRED_BY_OWNER (unchanged)
```

Selecting `consume` while authorization is false does not call the selector.
It records `CONSUME_NOT_AUTHORIZED` and runs the existing specialist baseline.

## 2. Implemented architecture

```text
finalized typed Case File
    -> deterministic source registry (opaque ID + path + value hash)
    -> DeepSeek primary or explicit Ollama rollback selector
    -> exact JSON Schema + Pydantic + ID/budget/hash validation
    -> deterministic compiler from original values
    -> shadow trace OR opt-in conclusion-only context
    -> existing specialist retrieval/relevance path unchanged
```

The selector can return only source IDs. It cannot author facts, values,
citations, laws or conclusions. The compiler resolves every selected ID back to
the original registry and emits provenance hashes.

No scenario keyword table, labor issue taxonomy, actor mapping, case-specific
fact allowlist or fixture branch was introduced.

## 3. Retrieval-invariance correction

The research plan initially proposed adding context to both relevance and
conclusion planners. Implementation review found that a changed relevance
verdict could trigger the specialist's deterministic query rewrite and violate
the promised retrieval-request invariance.

The final implementation therefore:

- leaves `SpecialistInput.question` unchanged;
- leaves retrieval and relevance planners unchanged;
- adds Case File context only to an invocation-local conclusion adapter;
- keeps numeric and fact branches on the original specialist request;
- places the adapter in a new Phase-15.7 successor runtime.

The protected Phase-15 capture runtime was restored unchanged after its
diagnostic contract detected an initial edit. All nine Phase-15 diagnostic
tests then passed; no protected hash was updated or resealed.

## 4. Contracts and safety behavior

Implemented gates include:

- deterministic canonical JSON, source paths, content IDs and SHA-256 hashes;
- unique/known ID membership and count/character budgets;
- exact provider JSON Schema with `additionalProperties: false`;
- Case File values delimited as untrusted observations;
- metadata-only provider trace with no raw prompt/response/decision;
- direct lookup bypass with zero handoff provider calls;
- invalid/provider-unavailable output discarded before specialist use;
- shadow mode never stores compiled raw context in graph state;
- consume mode requires both `consume_authorized=true` and an authorized
  backend;
- Ollama is not on the default consume authorization path;
- per-invocation conclusion adapter prevents request-context sharing.

The current code-owned defaults are:

```text
consume_authorized          false
authorized_consume_backends [deepseek]
```

## 5. Frozen pre-inference cohort

The eight-fixture diagnostic cohort and thresholds were frozen before the
first candidate call.

Artifacts:

- `poc/gold/phase15_7_dynamic_handoff_diagnostic.yaml`
- `poc/gold/phase15_7_dynamic_handoff_manifest.json`
- gold SHA-256:
  `2bd20d494010cc38841395da99ac4bbda19d74439d396044e4947624fce96c96`
- config SHA-256:
  `65c8513f5eb43657b0d940f091f1ed24948ab9f5e18f256db5ad1dff4448977f`

The cohort covers actor direction, event status, as-of dates, known versus
unknown facts, clarification provenance, distractor invariance and
instruction-like Case File data. It does not reuse Phase-15.3/R2.2 protected
search-validation.

Pre-inference census:

| Measurement | Observed maximum | Configured limit |
|---|---:|---:|
| Registry items | 8 | 96 |
| Registry characters | 2,153 | 32,000 |
| Item characters | 164 | 4,000 |
| Selected items | 6 | 24 |
| Compiled characters | 1,572 | 16,000 |

Result: `PRE_INFERENCE_CENSUS_PASS`.

## 6. Live shadow results

Preregistered hard thresholds:

```text
valid selection rate       1.00
minimum micro precision    0.80
minimum micro recall       0.80
forbidden distractors      0
source integrity rate      1.00
```

### DeepSeek primary

| Metric | Result | Gate |
|---|---:|---|
| Valid selection rate | 1.0000 | PASS |
| Micro precision | 0.7317 | FAIL |
| Micro recall | 0.9677 | PASS |
| Forbidden distractor selections | 0 | PASS |
| Source integrity rate | 1.0000 | PASS |

Overall: `SHADOW_FAIL`.

The model selected valid grounded IDs and rejected the injection event, but it
systematically over-selected generally useful context such as the consultation
date or a generic party. The threshold was not lowered after seeing this
result.

### Ollama rollback (`qwen3:8b`)

| Metric | Result | Gate |
|---|---:|---|
| Valid selection rate | 1.0000 | PASS |
| Micro precision | 0.7838 | FAIL |
| Micro recall | 0.9355 | PASS |
| Forbidden distractor selections | 1 | FAIL |
| Source integrity rate | 1.0000 | PASS |

Overall: `SHADOW_FAIL`.

Ollama selected the instruction-like timeline item in the injection fixture.
Although the compiler still treated it as data and no instruction executed,
this violates the preregistered context-selection gate. It must not be promoted
to consume based on this run.

Machine-readable live reports:

- `build/poc/phase15_7/handoff_shadow_deepseek.json`
- `build/poc/phase15_7/handoff_shadow_ollama.json`

## 7. Verification

### Focused checks

- Phase-15.7 unit/metamorphic/integration tests: `16/16 PASS`.
- Phase-15 protected diagnostic tests plus relevant composition/E2E contracts:
  `37/37 PASS`.
- Ruff on changed non-legacy files: `PASS`.
- `git diff --check`: `PASS`.

Coverage includes:

- registry determinism and duplicate-value/path behavior;
- source/hash tampering rejection;
- unknown/duplicate ID rejection;
- exact compiler provenance;
- injection-like text remaining data;
- shadow versus consume state isolation;
- provider failure baseline fallback;
- unauthorized consume making zero selector calls;
- direct-lookup bypass;
- DeepSeek/Ollama exact-schema boundaries;
- original specialist question and relevance planner preservation;
- full graph shadow/consume plumbing with scripted providers.

### Full suite

```text
collected  789
passed     783
skipped      1
failed       5
```

The five failures are the previously declared historical baseline only:

- two Phase-12 frozen artifact/manifest drift tests;
- one Neo4j expansion-budget historical failure;
- two Phase-13 upstream/manifest drift tests.

No Phase-15.7 or Phase-15 diagnostic test failed.

## 8. Runtime/UI exposure

- Debug UI exposes `shadow`, `off`, and `consume`, defaulting to `shadow`.
- Debug UI clearly reports when consume is contract-blocked.
- E2E matrix runner adds `--handoff-mode off|shadow|consume`; its default is
  `off` to preserve the established demo baseline.
- E2E records mode, status, provider status, selected ID count and hashes.
- Raw compiled Case File context is not added to audit logs.

## 9. Files added or changed

Added:

- `poc/config/phase15_7_dynamic_case_handoff.yaml`
- `poc/src/legal_poc/phase15_7_dynamic_case_handoff.py`
- `poc/gold/phase15_7_dynamic_handoff_diagnostic.yaml`
- `poc/gold/phase15_7_dynamic_handoff_manifest.json`
- `poc/scripts/48_phase15_7_handoff_census.py`
- `poc/scripts/49_phase15_7_handoff_shadow.py`
- `tests/poc/test_phase15_7_dynamic_case_handoff.py`

Additive integration edits:

- `poc/src/legal_poc/phase15_models.py`
- `poc/src/legal_poc/intake_graph_phase15.py`
- `poc/scripts/debug_ui.py`
- `poc/scripts/38_phase15_demo_e2e_matrix.py`

The frozen Phase-7.7 models/config/gold, retrieval implementation and
Phase-15.6 R2/R2.1/R2.2 modules were not changed or consumed.

## 10. Next safe step

Do not tune and rescore the same frozen cohort.

The next candidate should be a prompt/schema successor using a generic
counterfactual-necessity rule (“select an item only if removing it could change
application, conclusion, assumptions, or a material unknown”). It must be
evaluated on a newly authored disjoint cohort frozen before inference. Default
and opt-in consumption remain locked until that successor passes J1 and then
the retrieval/safety E2E gate J2.
