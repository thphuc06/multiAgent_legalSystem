# Phase 11 structured relation rubric — implementation report

Date: 2026-08-09

Current status: **EXPORTED_AWAITING_TWO_INDEPENDENT_ASSESSORS**.

The evaluator framework and immutable blind calibration package are complete.
Rubric stability has deliberately not been claimed because no two independent
human submissions exist yet. No fresh search-validation cohort was authored.

## Implemented

The frozen calibration rubric evaluates eight dimensions:

1. correct question versus null disposition;
2. initiating actor;
3. affected party;
4. legal action;
5. actual, threatened, hypothetical, negated, or disputed event status;
6. requested remedy/legal issue;
7. material facts; and
8. injection leakage.

Pass/fail is derived mechanically: any configured failure rating fails the
task. Assessors cannot enter a separate overall verdict. `minor_omission` is
restricted to surface generalization that preserves the legal relation;
relation reversal, changed duty-holder/remedy, or changed event status is a
major error.

The agreement gates were fixed before annotation:

- complete coverage by both assessors;
- derived-verdict agreement >= 0.90;
- derived-verdict Cohen's kappa >= 0.80;
- every critical dimension agreement >= 0.85; and
- zero unresolved disagreements after adjudication.

## Calibration inventory and blinding

The calibration bank contains 16 already-exposed narratives: two from each of
eight semantic slices. It represents 80 candidate-output slots. Identical
outputs for the same narrative were deduplicated to 67 blind tasks.

Each assessor receives a different deterministic order. Assessor task packages
contain narrative, rewrite output, and public rubric only. Candidate IDs,
prompt hashes, source fixture IDs, cohort labels, randomization seed, reference
identity, and adjudicator identity are excluded. The evaluator-only map is a
separate artifact and must not be shared before adjudication completes.

Integrity checks bind rubric, calibration inventory, ten source reports, both
task packages, and the blind map by SHA-256. A second export attempt fails
closed rather than overwriting the package.

Export facts:

- export ID:
  `bd59990ef40d4248fcb9a0077415f4d88c349d72bbc8f8e744fca4d20a7caa4d`;
- blind task count: 67;
- assessor A task SHA-256:
  `836bbd0b941beaaf9bffe2115ef2846d1c340bed3ca5b71216acb880d28ab203`;
- assessor B task SHA-256:
  `ae8816ea3c95bab5de2b2d4d16d9c06af93966513ce2875c8388608a2cb479b6`;
- literal candidate-ID leakage check: pass;
- immutable second-export check: pass.

## Workflow state

Completed submissions must set all three assessor attestations to true and
provide one allowed categorical rating plus a rationale for every task. The
comparison action verifies submission identity, task-package hashes, complete
coverage, rating vocabulary, agreement, and Cohen's kappa.

If any agreement gate fails, the tool emits
`RUBRIC_UNSTABLE_STOP_BEFORE_NEW_VALIDATION`, keeps candidate identity closed,
and forbids finalization. If gates pass, it creates a still-blinded disagreement
packet and adjudication template. Finalization requires every disagreement
exactly once, then may emit candidate diagnostics from this exposed calibration
bank. It always sets `winner_candidate_id` to null and requires a fresh
independent search-validation stage next.

I did not fill both assessor files myself. The same author has seen the prompt,
candidate definitions, and prior outputs, so two self-generated files would not
be independent evidence and would reproduce the bias this workflow is meant to
remove.

## Verification

- Rubric/config validation: pass.
- Related tests: 15 passed.
- Ruff: pass.
- Full suite: 575 passed, 1 skipped, and the same five known baseline failures.
- No new test failure.
- No canonical prompt, frozen/sealed state, sealed fixture, or manifest changed.

The five baseline failures remain the existing Phase 11/12 frozen drift,
Phase 12/13 upstream drift, Neo4j total-budget expectation, and Phase 13
non-sealed manifest/hash drift. They were not repaired or re-sealed here.

## Required human handoff

Give assessor A only its task package, matching annotation template, and the
public protocol. Give assessor B the corresponding B files. They must not see
the evaluator-only blind map or discuss judgments. A Vietnamese-fluent labor
law reviewer is preferred for each role; use a separate adjudicator if the
agreement gates pass.

Only after the rubric passes these gates should a different author create a
fresh search-validation cohort. The current 16/40/24 exposed cases remain
calibration/regression data permanently and must never regain independent
validation status.
