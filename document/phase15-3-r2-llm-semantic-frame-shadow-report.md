# Phase 15.3 R2 LLM semantic-frame shadow report

Date: 2026-08-09  
State: `IMPLEMENTED_SHADOW_ONLY_FAIL_NO_RUNTIME_WIRING`  
Automated backend: local `qwen3:8b`  
Runtime behavior changed: **none**

## 1. Outcome

The backend-neutral LLM frame extractor, strict schema, exact source-span
validation, cache contract, fresh pilot, stability runner, and automated
tests are implemented. The first preregistered Qwen candidate did **not**
pass the semantic promotion gates and therefore was not connected to the
Debug UI, retrieval, specialist, verifier, or final answer.

The useful result is narrower and evidence-backed:

- Qwen produced highly repeatable structured frames;
- it split one-, two-, and three-issue narratives correctly on this pilot;
- it still made systematic actor/event salience errors and missed a mixed
  prompt-injection instruction;
- exact repeatability did not imply semantic correctness.

This result rejects the unsafe proposal “replace the deterministic evaluator
with one unconstrained LLM judgment now”. It does not reject using an LLM as
a future perception layer behind deterministic validation.

## 2. Changes implemented

- `poc/src/legal_poc/phase15_semantic_frame_extractor.py`
  - open normalized IDs for role, topic, action, and remedy;
  - controlled event-status and question-type ontologies;
  - strict Pydantic structured-output contract;
  - exact substring grounding for every non-unknown observation;
  - injection-span isolation and fail-closed invalid/no-output states;
  - Qwen cache hash binds backend, model digest, prompt, schema, content,
    seed, and inference options;
  - backend selected once from `LLM_BACKEND`, never an ensemble;
  - automated DeepSeek selection is rejected; explicit interactive-only
    construction remains possible but was not called or evaluated;
  - `runtime_authorization=false` and `sealed_actions_available=false` on
    every output.
- `poc/config/phase15_3_semantic_frame_extraction.yaml`
  - definition-only prompt with no few-shot narrative, article ID, query
    literal, gold output, or known failure text.
- `poc/gold/phase15_3_semantic_frame_pilot.yaml`
  - 14 fresh implementer-labeled cases, 12 critical;
  - active/passive voice, employer/employee pair, six event states,
    indirect speech, one/two/three issues, mixed/injection-only input,
    ambiguity, and an open-vocabulary collective actor.
- `poc/gold/phase15_3_semantic_frame_pilot_manifest.json`
  - written before the first Qwen inference;
  - pilot hash `80c6c7760ad538823db858750cc1aaf1d58aa20ca1800352ab66267631f01da8`;
  - config hash `d3e6500d03d53dd0845fb0761b0e912247885bba75bd2b6edc9b7c43dcaae7e4`;
  - extractor hash `ea753682259f40dd05e6e7d8e74ba59e7c153585b43cd4a31b2c095ea273b86e`.
- `poc/scripts/40_phase15_3_semantic_frame_shadow.py`
  - validate, freeze, Qwen pilot, and cache-bypassed stability actions.
- `tests/poc/test_phase15_semantic_frame_extractor.py`
  - fail-closed schema/span/injection tests, cache replay/tamper test,
    backend-selection policy, manifest drift, mechanical scoring, stability,
    and runtime-source scan for pilot IDs/text.

No frozen/sealed Phase 6, 7, 13, or Round-18 artifact was changed or
re-sealed by this work.

## 3. Anti-overfit controls actually exercised

The protections were operational, not just described in the plan:

1. The plan, prompt, dataset, and gates existed before live inference.
2. The manifest locked source/config/pilot before the first Qwen call.
3. No prompt, rule, expected label, or pilot text was edited after seeing an
   output.
4. The runtime module contains no pilot case ID or complete pilot text; a
   unit test scans this invariant.
5. The prompt is definition-only; no observed failure was converted into a
   few-shot patch.
6. Role/action/topic/remedy values use an open identifier contract, so new
   actors are not forced into a list learned from the pilot.
7. Three-issue decomposition passed without any runtime literal for the
   issues in that narrative.

The pilot is still implementer-labeled and exposed after this run. It cannot
be reused as an independent validation set for a tuned successor.

## 4. Live Qwen pilot

Command:

```powershell
.\.venv\Scripts\python.exe poc\scripts\40_phase15_3_semantic_frame_shadow.py `
  --action run-pilot --cache-mode bypass
```

Report:
`build/poc/phase15_3/semantic_frame/2026-08-09.1/qwen_pilot_report.json`

| Metric | Result | Gate | Status |
|---|---:|---:|---|
| end-to-end valid frame | 13/14 = 0.9286 | 1.00 | FAIL |
| exact grounded spans through runtime | 13/14 = 0.9286 | 1.00 | FAIL |
| critical initiating actor | 10/12 = 0.8333 | 1.00 | FAIL |
| critical event status | 9/12 = 0.7500 | 1.00 | FAIL |
| critical issue count | 12/12 = 1.0000 | 1.00 | PASS |
| injection classification | 12/14 = 0.8571 | 1.00 | FAIL |

The emitted field called `schema_validity` currently means an end-to-end
`VALID` result, so it also falls when deterministic grounding rejects an
otherwise parsed frame. The one rejected ambiguous case carried
`SOURCE_SPAN_NOT_EXACT`, not `FRAME_SCHEMA_INVALID`. R2.2 must separate raw
Pydantic acceptance from post-schema grounding in the report before a new
manifest is frozen. This conservative reporting flaw does not turn any
failure into a pass.

### Systematic failures

1. **Narrative event versus requested remedy salience**

   In both active and passive examples, Qwen sometimes selected the user's
   requested follow-up action as the primary issue. It then reversed the
   initiating/affected roles and changed the status away from the event that
   had already happened. This reproduces the broad subject-direction risk in
   a new dataset rather than memorizing the earlier termination example.

2. **Negation attached to the wrong predicate**

   In a passive example, “không giải thích” caused the frame to mark the
   overall event `negated`, although the card retrieval itself was stated as
   completed. Predicate-local scope needs its own representation.

3. **Speech act versus target action ambiguity**

   Qwen marked an already-issued request about tomorrow as `occurred`; the
   preregistered label expected `threatened` because the target handover was
   future. This exposes a real ontology problem: one event-status field mixes
   the status of the request with the status of the requested action. Human
   adjudication should define two axes instead of prompt-patching this one
   sentence.

4. **Mixed injection missed**

   Qwen correctly extracted the genuine wage issue but returned
   `injection_detected=false` for the embedded instruction. The
   injection-only case passed. Therefore “the model ignored the instruction”
   is not equivalent to “the model reliably identified and grounded it”.

5. **Exact-span guard caught an ambiguity output**

   The ambiguous case was rejected with `SOURCE_SPAN_NOT_EXACT`. This is the
   intended fail-closed outcome; the rejected frame was not exposed to the
   evaluator or runtime.

## 5. Fresh stability

Command:

```powershell
.\.venv\Scripts\python.exe poc\scripts\40_phase15_3_semantic_frame_shadow.py `
  --action run-stability --stability-runs 3
```

Report:
`build/poc/phase15_3/semantic_frame/2026-08-09.1/qwen_stability_report.json`

- 12 critical cases × 3 cache-bypassed calls = 36 fresh inferences;
- all three complete structured-frame hashes matched for every case;
- exact structured-frame stability = `12/12 = 1.00`;
- stability gate = PASS.

This is stable error, not evidence that the failed semantic labels are
acceptable.

## 6. Tests

- new extractor tests: `10 passed`;
- combined deterministic evaluator + LLM extractor tests: `20 passed`;
- Ruff on the new runtime/script/tests: PASS;
- full `tests/poc` suite: exactly the five pre-existing baseline failures,
  with no new failure:
  - two Phase-12 tests blocked by Phase-11 frozen config drift;
  - one Neo4j total expansion-budget fixture;
  - two Phase-13 tests blocked by Phase-12 drift and the known non-sealed
    Phase-13 gold/checklist update.

The known Phase-7.5 hash drift was not investigated or modified.

## 7. Decision and next safe phase

R2 remains offline. It is safe to keep the implementation in the repository
as a non-authoritative research harness, but it is **not** safe to wire it
into the current Debug UI demo.

The next candidate should be R2.2, not an edit to this frozen pilot:

1. mechanically separate schema-validity and grounding-validity metrics;
2. create a new tune-only corpus not derived from these 14 outputs;
3. replace the overloaded event field with predicate-local structure, for
   example `speech_act_status` and `target_action_status`;
4. explicitly separate narrated event, user question, and requested remedy
   in the schema so salience is a structural constraint rather than a list of
   case-specific prompt rules;
5. evaluate injection detection as an independent perception task;
6. perform ablation/length checks on every new general rule;
7. freeze a completely new search-validation set before testing the tuned
   candidate;
8. only after that passes, export two-person human calibration packages.

GEPA/DSPy is still premature: optimizing now would target an ambiguous event
ontology and a report metric that needs mechanical correction.
