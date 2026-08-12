# Phase 15.6-R1 — deterministic mechanics report

Date: 2026-08-09  
Status: `IMPLEMENTED_OFFLINE_SHADOW_GATE_H_OPEN`  
Claim scope: `NON_SEALED_DETERMINISTIC_MECHANICS_ONLY`

## Outcome

R1 is implemented as an offline, typed decomposition contract. It can validate
an already-produced issue inventory, execution plans, applicability decisions,
claim ledger and evidence-read trace. It does not yet extract issues from raw
text, call DeepSeek, retrieve evidence, generate an answer, or alter E2E
behavior.

This implementation was explicitly authorized before Gate H so engineering
could proceed in shadow. Gate H still blocks model comparison, prompt tuning,
search-validation and runtime promotion.

No runtime, Debug UI, active graph, prompt, database, sealed artifact or frozen
Phase 6/7/11/12/13/Round-18 state changed.

## Implemented contracts

`phase15_6_models.py` defines strict models for:

- `IssueInventory` with exact narrative spans, open role/action IDs, controlled
  event status, local entity/event links and separate question/remedy spans;
- `IssueExecutionPlanSet` with complete issue ownership, checklist coverage,
  visible residual issues, missing facts and bounded retrieval intents;
- `EvidencePacket` and deterministically derived `ApplicabilityPacket`;
- `ClaimLedger` with exact answer spans, one issue per claim, minimal evidence
  groups and explicit answered/unresolved issue resolutions;
- `EvidenceReadTrace` enforcing retrieve → verify → read → synthesize order;
- `SemanticVerification` with `PASS`, `FAIL` and `INCOMPLETE`, always carrying
  `runtime_authorization=false` and `sealed_actions_available=false`.

## Deterministic safety properties

The R1 mechanics reject:

- invented, shifted or reversed source offsets;
- duplicate or dangling issue/entity/event/claim/evidence links;
- an issue silently omitted from the execution plan or answer resolution;
- an unmatched static-checklist issue not marked as residual;
- an `applicable` verdict when any required attribution axis is unknown or
  contradicted;
- evidence attached to another issue without two-sided reviewed sharing;
- a supported claim whose evidence was not retrieved, verified and read;
- a supported claim backed by non-applicable evidence;
- an answered issue without a supported application claim;
- an unresolved issue represented only by fully supported claims;
- missing, duplicate or overlapping declared legal-claim spans;
- a resolution that points at another issue or does not contain its claims;
- injection-tainted legal claims receiving a semantic pass;
- configured issue/entity/event/remedy/claim/evidence-group limit overflow.

Role IDs and action IDs intentionally remain open normalized identifiers. The
mechanics therefore do not depend on a hardcoded list such as only employer and
employee.

## Files

- `poc/config/phase15_6_semantic_grounding.yaml`
- `poc/src/legal_poc/phase15_6_models.py`
- `poc/src/legal_poc/phase15_issue_inventory.py`
- `poc/src/legal_poc/phase15_applicability.py`
- `poc/src/legal_poc/phase15_claim_ledger.py`
- `poc/src/legal_poc/phase15_6_semantic_verifier.py`
- `tests/poc/test_phase15_6_r1.py`

## Verification

- R1 tests: `13 passed`;
- combined Phase 11 rubric + R0 + R1 focused tests: `24 passed`;
- Ruff over all new R1 source/tests: `PASS`;
- generated metamorphic test: 1,000 single-axis mutations using previously
  unseen normalized role/action IDs, all accepted without adding literals to
  runtime/config;
- full `tests/poc`: exactly the five known baseline failures and no new
  failure—two Phase 12 frozen-contract drift failures, the pre-existing Neo4j
  total-expansion-budget failure, and two Phase 13 frozen/manifest drift
  failures.

## What R1 does not prove

R1 validates typed artifacts; it does not prove that an LLM can populate them
correctly or that their legal interpretation is correct. In particular,
claim-span completeness is checked against a declared claim-span inventory;
the future extractor that creates that inventory remains an R2/R4 evaluation
problem.

No decomposition result should be exposed to users or used to block an answer
until human calibration and the later tune/validation gates pass.

## Next admissible work

The scientific next step remains completing Gate H with two independent human
assessors. R2 DeepSeek extraction may be implemented only after a fresh user
decision, and must remain shadow-only until Gate I and the later retrieval,
applicability and claim gates pass.
