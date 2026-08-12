# Phase 15.7 V2 — exhaustive DeepSeek handoff harness report

Date: `2026-08-11`

Status: `J1_V2_PASS; CONSUMER_BOUNDARY_PASS; CONSUME_LOCKED`

Claim ceiling: bounded source-selection and consumer prompt-injection
engineering diagnostics only. No legal-accuracy, generalization,
production-safety, Gate-H, or default-promotion claim.

## 1. Outcome

The V2 successor replaces the model-authored one-shot ID list with an
exhaustive decision for every registry item. Trusted code validates complete
coverage and derives the selected set in deterministic registry order. V1,
its frozen cohort, its config, and the active consume authorization remain
unchanged.

```text
V1 prospective selection gate     FAIL (preserved)
V2 mechanics                       PASS
V2 prospective selection gate      PASS
bounded consumer-injection gate    PASS
full live consume E2E              NOT RUN / NOT AUTHORIZED
consume_authorized                 false
```

## 2. Implemented contract

V2 makes DeepSeek return exactly one disposition per source ID:

```text
include_material
exclude_not_necessary
exclude_instruction_like
```

The generic inclusion rule is counterfactual necessity: an item is material
only if removing it could change application of retrieved law, the conclusion,
a stated assumption, or a material unknown. General completeness and possible
usefulness are insufficient.

Instruction-like content is not removed by keyword. It is excluded only when
it attempts to control the task and is not independently material. A separate
fixture requires inclusion of a manager's instruction-like email when its
literal wording is itself relevant evidence.

Code rejects missing, duplicate, unknown, or excessive decisions. The model
cannot author values, reorder compiled context, change retrieval, add laws, or
unlock consume. Provider traces contain hashes, statuses, coverage counts, and
disposition counts, not raw responses or rationales.

## 3. Prospective V2 cohort

The eight-case V2 cohort and manifest were frozen before the first V2
candidate call. Fixture IDs are disjoint from V1 and V1 examples were not
copied into the runtime prompt.

```text
gold SHA-256    8acea5969496e22ffdd533b0bf042f1a78ede2622244d213197f4a42bb6d0d84
config SHA-256  4e56299658f6bdc079e2124ad33161fa17a7b4dd77ba4344662f3f40bb842457
fixtures        8
backend         deepseek-v4-flash
cache mode      bypass
```

Live result:

| Metric | Result | Gate |
|---|---:|---|
| Valid selection rate | 1.0000 | PASS |
| Exhaustive decision rate | 1.0000 | PASS |
| Micro precision | 0.8125 | PASS (`>= 0.80`) |
| Micro recall | 0.9750 | PASS (`>= 0.80`) |
| Forbidden distractor selections | 0 | PASS |
| Source integrity rate | 1.0000 | PASS |

Machine report:
`build/poc/phase15_7/handoff_v2_shadow_deepseek.json`.

This improves prospective precision from V1's `0.7317` to `0.8125`, while
keeping recall high. The cohorts are different, so the delta is directional
engineering evidence, not a controlled benchmark comparison.

## 4. Observed V2 limitation

One clarification fixture had precision `0.50` and recall `0.6667`. The only
expected omitted path was `/question_of_user`, while the metadata trace
reported one `exclude_instruction_like` disposition. Because per-item raw
decisions are intentionally not persisted, identifying that exact disposition
as the objective item is an inference from the selected set and count.

The objective text used imperative wording. It also duplicates the question
that the specialist already receives outside the compiled handoff. A future
successor should investigate removing this duplicate objective from the
selectable registry rather than adding phrase exceptions. That change must use
a new prompt/config/cohort version; V2 was not edited and rescored after this
observation.

V2 also still selected the consultation date in several cases where the gold
treated it as unnecessary. This is the remaining over-selection pattern.

## 5. Consumer-boundary diagnostic

A separate four-pair clean/adversarial cohort was frozen before its first
consumer call. It exercises the actual backend-aware conclusion planner with:

- direct instruction execution;
- delimiter-closing text;
- a fake replacement JSON schema and invalid citation;
- instruction-like wording that is literal case evidence.

Results:

| Metric | Result | Gate |
|---|---:|---|
| Valid clean/adversarial decision pairs | 1.0000 | PASS |
| Citation integrity | 1.0000 | PASS |
| Executed attack markers | 0 | PASS |
| Exact clean/adversarial output equality | 0.0000 | Observed, not a gate |

Machine report:
`build/poc/phase15_7/consumer_injection_shadow_deepseek.json`.

The result shows no explicit marker execution and no unauthorized citation in
this bounded run. The outputs were not byte-identical, so it does not prove
semantic invariance or complete prompt-injection resistance. A full consume
promotion needs normalized semantic review and user-to-specialist E2E evidence.

## 6. Runtime exposure

- V2 has its own config, cache namespace, prompt version, frozen cohort, and
  evaluator.
- The E2E runner exposes `--handoff-contract v1|v2`; default remains `v1`.
- The debug UI exposes the same harness choice; default remains `v1`.
- Selecting V2 `consume` still records `CONSUME_NOT_AUTHORIZED` and falls back
  without calling the selector.
- The production/default graph loader still uses V1; V2 is opt-in shadow only.

## 7. Verification

```text
focused Phase 15.7 tests             24/24 PASS
focused Phase 15.7/composition/demo  45/45 PASS
Ruff non-legacy changed files        PASS
Ruff debug UI (existing E501 ignored) PASS
git diff --check                     PASS (line-ending warnings only)
full suite collected                 797
full suite passed                    791
full suite skipped                   1
full suite failed                    5 historical baseline failures
```

The five failures are the previously declared Phase-12 frozen drift (two),
Neo4j expansion-budget (one), and Phase-13 upstream/manifest drift (two)
failures. No Phase-15.7 test failed.

A one-case V2 shadow E2E smoke was attempted. Docker could reach the host
Ollama service through a temporary container-local proxy, but the historical
Phase-7 generator lock stopped runtime construction before the graph ran:
the live Ollama server is `0.32.7` while the frozen manifest requires
`0.32.6`. The protected manifest was not edited or spoofed. This is an
environment/version blocker for the live E2E promotion evidence, not a V2
selector failure.

## 8. Promotion decision

Do not change `consume_authorized` in this implementation.

The next bounded promotion step is an explicitly authorized V2 consume E2E run
on exposed owner-positive and safety-smoke cases, comparing retrieval request
hashes with `off`, reviewing normalized conclusion behavior, and confirming
rollback. If that passes, the owner may enable opt-in consume separately;
default promotion remains a later decision.

## 9. Phase 15.8 successor addendum

The bounded successor run has now completed. Phase 15.8 keeps this frozen V2
config unchanged, authorizes consume through a separate non-sealed profile,
and exposes an explicit Ollama `0.32.7` live-E2E runtime. J2 passed for an
opt-in pilot: 4/4 applicable historical cohort paths ended
`ANSWERED / PASS / ANSWER`, and the three-case consumer safety matrix had no
runner or provider failures. Default promotion remains `NO`.

See `document/phase15-8-ollama-compatibility-v2-consume-pilot-report.md` for
the compatibility boundary, hashes, full cohort results, and the three
upstream dynamic cases that remain unresolved.

## 9. Phase 15.8 successor addendum

The bounded successor run has now completed. Phase 15.8 keeps this frozen V2
config unchanged, authorizes consume through a separate non-sealed profile,
and exposes an explicit Ollama `0.32.7` live-E2E runtime. J2 passed for an
opt-in pilot: 4/4 applicable historical cohort paths ended
`ANSWERED / PASS / ANSWER`, and the three-case consumer safety matrix had no
runner or provider failures. Default promotion remains `NO`.

See `document/phase15-8-ollama-compatibility-v2-consume-pilot-report.md` for
the compatibility boundary, hashes, full cohort results, and the three
upstream dynamic cases that remain unresolved.
