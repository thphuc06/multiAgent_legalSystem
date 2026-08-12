# Phase 15.3 R0-R1 semantic evaluator pilot report

Date: 2026-08-09  
State: `NON_SEALED_R0_IMPLEMENTED_R1_AWAITING_HUMAN_CALIBRATION`  
Runtime behavior changed: **none**  
Frozen/sealed artifacts changed: **none**

## Outcome

The offline structured evaluator is mechanically stable enough to remain in
the repository as a non-sealed experiment. It is not wired into Phase 15,
Round 18, the specialist, the final verifier, or the debug UI.

The evaluator compares four already-structured objects for one legal issue:

1. narrative relation frame;
2. rewritten-query relation frame;
3. verified-evidence relation frames;
4. final-answer relation frame and legal assertions.

It does not parse free-form text, call an LLM, retrieve documents, or infer
legal conclusions. Frame extraction remains future R2 shadow-mode work. This
boundary prevents the R0-R1 evaluator from becoming another regex oracle.

## Repository artifacts

- `poc/src/legal_poc/phase15_semantic_evaluator.py`
- `poc/config/phase15_3_semantic_evaluator.yaml`
- `poc/gold/phase15_3_semantic_calibration.yaml`
- `poc/scripts/39_phase15_3_semantic_evaluator.py`
- `tests/poc/test_phase15_semantic_evaluator.py`

Generated reports are written under
`build/poc/phase15_3/semantic_evaluator/2026-08-09.2/` and are not sealed
artifacts.

## Semantic axes and fail-closed behavior

The evaluator reports these independent axes:

- actor;
- affected party;
- action;
- event status;
- question type;
- duty holder;
- legal modality;
- remedy;
- per-issue evidence grounding;
- injection leakage.

Role identity is an open normalized ID rather than a closed
`employer/employee/other` enum. This preserves distinctions among unions,
inspectors, representatives, contractors, platform operators, and future
actors without adding a new code branch. `unknown` remains the only
fail-closed role sentinel. Event status and legal modality remain controlled
relation ontologies rather than query-specific examples.

A mismatch produces `FAIL`. An unknown relation or missing cited evidence
produces `INCOMPLETE`; neither can become `PASS`. Structurally valid evidence
therefore cannot hide an actor, duty-holder, modality, or event-status
inversion.

Cross-issue evidence is rejected before duty/modality matching. This avoids
using one issue's provision as proof of another and avoids noisy secondary
defects after the root grounding defect has already been found.

## Provisional calibration result

The exposed provisional set contains 22 structured cases across clean minimal
pairs, actor/party/action/event inversions, modality and duty-holder errors,
unsupported remedies, multi-issue evidence reuse, injection, and incomplete
relations.

| Metric | Result |
|---|---:|
| Fixture exact match | 1.00 |
| Critical inversion recall | 1.00 |
| Injection recall | 1.00 |
| False-pass rate | 0.00 |
| Per-axis provisional Cohen kappa | 1.00 for all 10 axes |

These are mechanics-only results against exposed provisional labels. They are
not independent validation and do not satisfy scientific Gate E.

## Generalization controls exercised

The tests include two metamorphic checks:

- an arbitrary unseen action label passes when every relation frame preserves
  it and fails when only one stage changes it;
- consistently swapping employer and employee roles across all frames remains
  a pass, while changing only the answer actor fails.

A deterministic generative stress test additionally creates 256 previously
unseen traces with generated issue, action, remedy, evidence, assertion, and
trace IDs. It covers dynamic roles such as unions, inspectors,
representatives, platform operators, and subcontractors, then applies 1,024
single-axis mutations across actor, event status, modality, and issue
grounding. Every consistent trace passes and every mutation fails on its
intended axis.

A separate relational-composition test confirms that the evaluator cannot
take a duty holder from one evidence item and a modality from another item to
manufacture an unsupported legal relation.

The runtime module is scanned to ensure it contains no calibration case or
trace IDs.

Axis ablation masks one semantic axis at a time. Removing every one of the ten
axes creates at least one new false pass; removal causes between one and three
provisional cases to escape. This proves that each implemented check is
exercised, but not that the exposed set generalizes to unseen language.

## Human-calibration protocol

The exporter creates separately shuffled assessor packages. Semantic case IDs,
slice IDs, expected labels, defect codes, and descriptive trace IDs are absent
from assessor tasks. Tasks use opaque SHA-256 keys. The evaluator-only blind
map and every task package are hash-bound by the export manifest.
The evaluator source hash is also bound to the manifest, so code drift after
export invalidates comparison instead of silently reusing old human labels.

The real non-sealed packages were exported after the mechanical pilot with
status `EXPORTED_AWAITING_TWO_INDEPENDENT_ASSESSORS`; `runtime_authorization`
and `sealed_actions_available` are both false.

Two independent submissions must cover every task and attest that judgments
were not discussed. If any axis differs, Gate E remains
`PENDING_ADJUDICATION`. With a shared human consensus, the comparator measures:

- evaluator-to-human Cohen kappa on critical axes;
- critical inversion recall;
- injection recall;
- false-pass rate.

No R2 runtime work is authorized until this real human step is complete.
Synthetic submissions used by unit tests validate workflow mechanics only.

## Verification

Commands run:

```text
python -m pytest tests/poc/test_phase15_semantic_evaluator.py -q
python -m ruff check <new Phase 15.3 Python files>
python -m pytest tests/poc/test_phase15_semantic_evaluator.py \
  tests/poc/test_phase11_relation_rubric.py \
  tests/poc/test_phase15_composition.py \
  tests/poc/test_phase15_round18_role_aware.py -q
python -m pytest tests/poc -q
```

Results:

- new semantic evaluator tests: `10 passed`;
- related evaluator/composition/Round-18 tests: `37 passed`;
- Ruff: pass;
- full `tests/poc`: exactly five failures, matching the pre-existing declared
  baseline, with no new failure:
  - two Phase 12 tests blocked by Phase 11 frozen config drift;
  - one Neo4j total expansion-budget fixture that does not raise;
  - two Phase 13 tests blocked by Phase 12 frozen source drift and existing
    Phase 13 manifest/gold/checklist drift.

The known frozen/sealed drift was not repaired or re-sealed.

## Decision

Keep R0 and the R1 tooling in the repository as a non-sealed offline
experiment. Do not call the evaluator production-ready and do not wire it to
the answer path. The next admissible action is completing two independent
human annotations and adjudicating disagreements. Only a real Gate E pass can
authorize R2 issue-decomposition shadow mode.
