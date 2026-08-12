# Phase 15.6-R0 — human calibration operations report

Date: 2026-08-09  
Status: `OPERATIONAL_TOOLING_READY_AWAITING_TWO_INDEPENDENT_HUMANS`  
Claim scope: `NON_SEALED_R0_OPERATIONS_ONLY`

## Outcome

R0 now has a bounded, crash-safe annotation workflow for the existing 67
blinded relation-rubric tasks. No task was labeled by an LLM or by the coding
agent. Gate H remains open until two real, independent assessors finish their
packages and the preregistered agreement gates pass.

No runtime, Debug UI, retrieval path, prompt, database, sealed state, or frozen
Phase 6/7/13 artifact changed in this work.

## Implemented controls

- one judgment is atomically persisted per opaque task key;
- sessions resume entirely from disk after interruption;
- task packages are copied byte-for-byte and bound to the preregistered SHA-256;
- a judgment cannot be overwritten without an explicit `--replace`;
- task coverage must be 100% before submission export;
- candidate identity, fixture, cohort and slice fields are rejected from an
  assessor package;
- candidate identity and the evaluator-only blind map are unavailable to this
  workflow;
- three human attestations are required at export: independent work, candidate
  identity unknown, and judgments not discussed;
- completion manifests bind the exported submission and every task judgment by
  SHA-256;
- batches are bounded to 1–20 tasks; the current handoff uses 8.

## Integrity result for the real packages

| Assessor | Task-package SHA-256 | Tasks | Batches | Current labels |
|---|---|---:|---:|---:|
| `assessor_a` | `836bbd0b941beaaf9bffe2115ef2846d1c340bed3ca5b71216acb880d28ab203` | 67 | 9 | 0 |
| `assessor_b` | `ae8816ea3c95bab5de2b2d4d16d9c06af93966513ce2875c8388608a2cb479b6` | 67 | 9 | 0 |

Both hashes match the Phase 11 calibration report. The task orders differ as
preregistered. Preparation did not load `blind_map.json`.

Prepared session directories (generated, non-source artifacts):

- `build/poc/phase15_6/human_calibration/assessor_a/`
- `build/poc/phase15_6/human_calibration/assessor_b/`

## Synthetic mechanics pilot

An eight-task synthetic package exercised prepare, bounded batching, one-row
persistence, disk-only resume and final export. Result: `PASS`; median record
latency was about 24 ms and p95 about 32 ms on this workstation.

This pilot makes no claim about rubric quality, human agreement, legal
correctness, or candidate performance. Its report is at
`build/poc/phase15_6/synthetic_mechanics_pilot/synthetic_pilot_report.json`.

## Human operating sequence

Each assessor must work in a separate session and must not see the other
submission, evaluator-only blind map, candidate names, prompt versions, or
agreement output.

1. Run `--action next --session-dir <own-session>` to receive exactly one task,
   the rubric, and an empty judgment template.
2. Save only the completed `judgment_template` object as a JSON file.
3. Run `--action record --session-dir <own-session> --judgment <file>`.
4. Run `--action status --session-dir <own-session>` at any time; interruption
   is safe.
5. Repeat until `remaining_task_count` is zero.
6. Export with all three attestation flags and a new output path.

The command entry point is `poc/scripts/43_phase15_6_human_calibration.py`.

## Gate H stop boundary

After both human exports exist, use the existing Phase 11 blind comparison.
Do not open the blind map or begin Phase 15.6-R1 unless all of these hold:

- task coverage for both assessors: `1.00`;
- derived pass/fail agreement: at least `0.90`;
- Cohen's kappa: at least `0.80`;
- every critical dimension's raw agreement: at least `0.85`;
- every disagreement is resolved by the independent adjudicator.

If the gate fails, revise the ontology/rubric on exposed calibration evidence
and repeat calibration. Do not tune DeepSeek or patch prompts against the
failed judgments.

## Verification

- focused relation-rubric and R0 operations tests: `11 passed`;
- Ruff on the new module, CLI and tests: `PASS`;
- full `tests/poc`: exactly the five known baseline failures, with no new
  failure:
  - two Phase 12 tests blocked by Phase 11 frozen rewrite-config drift;
  - one pre-existing Neo4j total-expansion-budget test;
  - two Phase 13 tests blocked by Phase 12 drift and the intentional non-sealed
    Phase 13 fixture/checklist updates.
