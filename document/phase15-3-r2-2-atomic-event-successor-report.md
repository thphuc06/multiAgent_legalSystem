# Phase 15.3 R2.2 atomic-event successor report

Date: 2026-08-09  
State: `IMPLEMENTED_TUNE_GATE_FAIL_VALIDATION_UNTOUCHED`  
Automated backend: local `qwen3:8b`  
Runtime behavior changed: **none**

## 1. Outcome

The atomic-event successor and its safety/test infrastructure are fully
implemented in shadow mode. The candidate failed the tune gate, so the
pre-frozen search-validation set was deliberately not executed, no candidate
manifest was created, stability was not run, and no Debug UI/E2E wiring was
allowed.

This is the intended scientific outcome of the gate, not an incomplete test:

```text
tune FAIL
  -> freeze-candidate command rejects the candidate
  -> search-validation remains unconsumed
  -> runtime wiring remains impossible
```

R2.2 shows that atomic representation is structurally better than the R2
single-event frame, but the current Qwen candidate still does not extract the
relations accurately enough.

## 2. Implementation

- `poc/src/legal_poc/phase15_atomic_event_extractor.py`
  - atomic multi-event issue graph;
  - separate narrated events, user question, and requested remedies;
  - speech-act/target-action links assembled deterministically;
  - open entity IDs plus stable relationship `role_class`;
  - two-pass Qwen pipeline: issue/span segmentation, then independent event
    extraction for each selected span;
  - exact source-span, local-link, issue/event-limit, and injection-leakage
    validation;
  - distinct `SCHEMA_INVALID`, `GROUNDING_INVALID`, and `NO_OUTPUT` states;
  - Qwen cache contract binds task, model digest, prompt/rules, schema,
    content, seed, and decoding options;
  - automated DeepSeek selection rejected;
  - candidate freeze requires passing, hash-current tune and ablation
    reports.
- `poc/config/phase15_3_atomic_event_extraction.yaml`
  - definition-only prompts and five independently ablatable rule families;
  - no few-shot narrative, known failure text, legal article, or gold JSON;
  - prompt ceiling `4,800` characters; full rendered prompt `2,919`.
- `poc/gold/phase15_3_atomic_event_tune.yaml`
  - 10 exposed tune-only cases.
- `poc/gold/phase15_3_atomic_event_search_validation.yaml`
  - 16 different search-validation cases, 15 critical;
  - never sent to Qwen in this cycle.
- `poc/gold/phase15_3_atomic_event_dataset_manifest.json`
  - written before the first tune inference;
  - tune SHA-256
    `9dceabf816ca2b0dfbc98d421365b9c750b917e096be48506eae07987ebfd146`;
  - validation SHA-256
    `35d4b5550618dd82a7b2cadfc556d02c25e5b684b1be60374eaee0eda807c646`.
- `poc/scripts/41_phase15_3_atomic_event_shadow.py`
  - validate, dataset freeze, tune, ablation, candidate freeze, validation,
    and stability actions;
  - validation/stability require a valid candidate manifest.
- `tests/poc/test_phase15_atomic_event_extractor.py`
  - 25 unit, negative, generative, cache, manifest, scoring, and pipeline
    tests.

R2's frozen extractor/config/pilot/manifest were not edited. No sealed or
frozen Phase 6/7/13 or Round-18 artifact was edited or re-sealed.

## 3. What the new structure solves mechanically

The code can represent the earlier failure without collapsing three
predicates into one tuple:

```text
event 1: employer -> retrieve card -> employee       occurred
event 2: employer -> explain action -> employee      negated
question: employee asks procedure                    targets event 1
remedy: reissue card                                 targets event 1
```

Deterministic tests prove that:

- predicate-local negation does not overwrite another event's status;
- a speech act and target action have separate actors/statuses;
- the user question is not required to be a narrated event;
- cross-issue, missing, self, duplicate, and wrong-role links fail closed;
- actor, affected party, event status, question, remedy, event count, and
  speech-target mutations each cause their registered score to fail;
- 128 generated unseen role/action IDs remain schema-valid;
- source-span, issue-count, and event-count limits are enforced;
- an instruction selected as an event is rejected before the second model
  call;
- every result remains non-authoritative.

This is a real architectural improvement even though live perception did not
pass.

## 4. Tune protocol and results

The tune and validation files were both frozen before the first Qwen call.
Only the 10 tune cases were used for diagnostics and prompt/schema changes.

Final full-rule candidate contract:

- config SHA-256:
  `e0c49b43da2231085a8b95ceac686a9be5b904636b2d1734f30a92991998d199`;
- source SHA-256:
  `2b890d85bd78e56f4214be7bd2732a3a426b21394f4bd4a2b851f21d47672b07`;
- combined candidate contract:
  `d5690894929cde807f96d0a908db261aa358265493f752823bcf7bf4c77fbce5`.

Report:
`build/poc/phase15_3/atomic_event/2026-08-09.1/qwen_tune_report.json`

| Tune metric | Result | Gate |
|---|---:|---:|
| raw schema validity | 0.90 | 1.00 |
| deterministic grounding validity | 0.70 | 1.00 |
| issue-count exact | 0.70 | 1.00 |
| event-count exact | 0.40 | 1.00 |
| relation tuple exact | 0.10 | 1.00 |
| question separation exact | 0.40 | 1.00 |
| remedy-count exact | 0.50 | 1.00 |
| speech-target link exact | 0.40 | 1.00 |
| injection exact | 0.70 | 1.00 |

Only the simple passive employee-action case passed every axis. General
failure patterns remained:

- event segmentation sometimes included question/remedy text;
- event extraction then emitted the user's question or desired outcome as an
  additional narrated event;
- speech acts were sometimes emitted without their target action;
- local negation and disputed claims still received wrong actor/status;
- exact-span validation correctly rejected out-of-segment observations;
- the mixed-injection tune case failed segmentation schema validation.

The two-pass pipeline and `role_class` improved some mechanics, but not enough
to support a promotion claim.

## 5. Real ablation and length regularization

Report:
`build/poc/phase15_3/atomic_event/2026-08-09.1/qwen_ablation_report.json`

Each rule was removed only on its preregistered tune slices. Cache contracts
included the active rule list, so ablated calls could not replay a full-prompt
decision.

| Removed rule | Protected metric regression | Necessary on tune |
|---|---:|---|
| `atomic_predicates` | +0.20 event/question/remedy | yes |
| `grammatical_roles` | 0.00 relation | no |
| `local_scope` | 0.00 relation | no |
| `speech_target` | 0.00 event/link/relation | no |
| `untrusted_source` | 0.00 injection | no |

A slim one-rule candidate reduced the prompt from `2,919` to `1,653`
characters. It improved schema validity from `0.90` to `1.00` and relation
tuple accuracy from `0.10` to `0.20`, but degraded grounding, issue/event
count, question, remedy, link, and injection metrics. Its report is:

`build/poc/phase15_3/atomic_event/2026-08-09.1/qwen_tune_slim_report.json`

Therefore neither the full nor slim candidate passed. The ablation gate is
`LENGTH_REGULARIZATION_REQUIRED`; the no-op rules were not declared useful
merely because they sound linguistically plausible.

## 6. Validation was intentionally not consumed

The command below was tested and rejected:

```powershell
.\.venv\Scripts\python.exe poc\scripts\41_phase15_3_atomic_event_shadow.py `
  --action freeze-candidate
```

Result:

```text
PHASE15_3_ATOMIC_FAIL: atomic candidate tune gate has not passed
```

Consequently:

- `phase15_3_atomic_event_candidate_manifest.json` does not exist;
- `run-validation` remains blocked;
- `run-stability` remains blocked;
- the 16 search-validation inputs remain inference-unconsumed;
- no failed validation item was available to prompt-patch.

This preserves the only useful independent search-validation signal for a
future candidate.

## 7. Tests and regression

- R2.2 atomic tests: `25 passed`;
- combined Phase-15.3 deterministic evaluator + R2 + R2.2: `45 passed`;
- Ruff on new source/script/tests: PASS;
- full `tests/poc`: exactly the same five known baseline failures and no new
  failure:
  - two Phase-12 tests blocked by Phase-11 frozen config drift;
  - one Neo4j total expansion-budget fixture;
  - two Phase-13 tests blocked by the existing upstream/hash updates.

The known Phase-7.5 drift was not investigated or modified.

## 8. Decision

The R2.2 code is suitable as a reusable offline research harness and a tested
atomic relation contract. The current Qwen extractor is **not** suitable for
the Debug UI, specialist, retrieval, verifier, or final-answer path.

The evidence does not support a simple conclusion that only the prompt is
wrong or only Qwen is weak. Three factors remain entangled:

1. some event-status labels require human ontology adjudication, especially
   non-payment as a negated action versus an ongoing unpaid state;
2. Qwen 8B still mixes user intent with narrated predicates even after
   independent segmentation and event calls;
3. four natural-language rules were empirically no-op on their protected
   tune slices, confirming the over-prompting concern.

The next defensible experiment is not another prompt patch. First obtain
human adjudication for the predicate/status ontology, then compare the same
hash-locked tune task across model capacity or a specialized semantic-role
labeler. Only a candidate that passes tune and ablation may consume the
preserved search-validation set.
