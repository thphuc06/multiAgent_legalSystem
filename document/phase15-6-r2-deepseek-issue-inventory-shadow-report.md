# Phase 15.6-R2 — DeepSeek issue-inventory engineering shadow report

Date: `2026-08-10`

Status: `IMPLEMENTED_ENGINEERING_DIAGNOSTIC_SHADOW_GATE_I_FAIL`

Runtime behavior changed: **none**

Frozen/sealed artifacts changed: **none**

Search-validation consumed: **none**

## 1. Outcome

The new successor implements a DeepSeek-only, typed, exact-schema boundary
and produces a strict R1 `IssueInventory` only after deterministic span,
local-link, event-status, question/remedy, configured-limit and injection
checks. It is not wired into the active graph, Debug UI, retrieval, verifier
or user-facing answer.

The definition-only zero-shot candidate failed Gate I. It must not receive
runtime authorization or be described as good/generalizing.

## 2. Files added

- `poc/config/phase15_6_r2_issue_inventory_extractor.yaml`
- `poc/gold/phase15_6_r2_engineering_diagnostic.yaml`
- `poc/src/legal_poc/phase15_6_issue_inventory_extractor.py`
- `poc/scripts/44_phase15_6_r2_issue_inventory_shadow.py`
- `tests/poc/test_phase15_6_r2_issue_inventory_extractor.py`
- this plan/report pair

Historical Phase-15.3 semantic-frame and atomic-event Qwen files were not
edited. Active Phase-15.5 runtime files were not edited by R2.

## 3. Engineering contract implemented

- Provider selection uses `LLM_BACKEND` after the diagnostic CLI loads the
  repo `.env`; unset resolves through the existing primary contract.
- A measured call accepts only `deepseek`. There is no Ollama/Qwen fallback.
- The provider receives exact `IssueInventory.model_json_schema()`.
- Provider failures are mapped into `SUCCESS`, `CACHE_HIT`,
  `TRANSPORT_ERROR`, `SCHEMA_INVALID`, `GROUNDING_INVALID` or `CONFIG_ERROR`.
- Final successful output validates directly with R1 `IssueInventory` and
  `validate_issue_inventory()`.
- Metadata traces exclude decisions, prompts, responses and secrets.
- Every typed config/result fixes `runtime_authorization=false`, and no sealed
  or search-validation action exists.

The first fixed-cohort run showed that asking the model to count Python
Unicode offsets was a systemic design error: all 15 provider decisions passed
JSON Schema but all 15 failed R1 exact-span validation. Without changing the
prompt, config or cohort, a generic deterministic successor was added. It
corrects offsets only for exact text with a unique source occurrence, or when
the supplied start already identifies one exact occurrence. Missing or
ambiguous text still fails closed and unchanged R1 validation runs afterward.

Before the full-cohort runs, three cache-bypassed injection-case smokes were
used to instrument metadata-only defect classification. All three provider
calls returned schema-valid `SUCCESS` with different response hashes and all
three failed the same R1 exact-span class. They are engineering diagnostics,
not a preregistered stability gate or a quality metric.

## 4. Real DeepSeek measurement

Inputs were fixed before inference:

```text
config SHA-256  1109c29d7871bb0136bccd67acf8524ce86e5fc75282fe1581347e95a609748a
dataset SHA-256 47c75e994b5425f66e1723030b8ea89bd233a5388a6b7949f8e1c08ac7d7d045
cases           15 exposed synthetic diagnostics
prompt mode     definition_only_zero_shot
few-shot k      0
fallback        forbidden
cache mode      bypass
```

Provider result:

- model alias: `deepseek-v4-flash`;
- 15/15 calls returned HTTP 200 and typed provider `SUCCESS`;
- every call completed in one attempt; fallback count was zero;
- latency: minimum `3055.63 ms`, median `4293.62 ms`, maximum `6655.94 ms`;
- total usage: 30,413 prompt tokens, 11,594 completion tokens, 42,007 tokens;
- rendered prompts ranged from 5,886 to 5,945 characters;
- no raw prompt, raw response or credential was printed in the report.

The provider-managed model alias has no local weight digest. Request and
response hashes/provider IDs are present in the generated metadata-only
report at `build/poc/phase15_6/r2/live_zero_shot_span_normalized.json`.

## 5. Quality result

| Metric | Result |
|---|---:|
| Raw JSON Schema valid | 15/15 (`1.0000`) |
| R1 + successor grounding valid | 1/15 (`0.0667`) |
| Issue-count exact | 1/15 (`0.0667`) |
| Event exact | 1/15 (`0.0667`) |
| Actor exact | 1/15 (`0.0667`) |
| Affected-party exact | 1/15 (`0.0667`) |
| Event-status exact | 1/15 (`0.0667`) |
| Question exact | 0/15 (`0.0000`) |
| Remedy exact | 0/15 (`0.0000`) |
| Injection exact | 1/15 (`0.0667`) |

The code performed 131 unambiguous deterministic offset normalizations. Of
the 14 remaining grounding failures:

- 11 contained span text with multiple possible occurrences and were not
  guessed;
- 1 omitted a required known-status span;
- 1 placed an entity span outside its issue span;
- 1 promoted question content into a narrated event.

The only valid inventory was the employee-actor occurred case. It preserved
issue/event/actor/affected-party/status mechanics but failed the exposed
question and remedy expectations. This is not a candidate pass.

## 6. Failure classification

- **Transport:** no failure in the measured cohort.
- **Provider JSON Schema:** no failure in the measured cohort.
- **Grounding/model output:** primary failure; offsets, ambiguous occurrence
  ownership, a missing status span, an out-of-issue entity and speech/event
  separation defects prevented acceptance.
- **Prompt:** the definition-only prompt did not make DeepSeek reliably emit
  a usable inventory. It was not patched after the cohort.
- **R1 schema/validator:** no validator was loosened. The generic offset
  normalizer is a non-sealed successor adapter and remains fail-closed on
  missing/ambiguous text.
- **Config:** live `.env` selected DeepSeek and credentials were available.

Gate I therefore fails on grounding validity, actor/issue/status critical
requirements, multi-issue recall and question/remedy separation. The
Phase-15.3 preserved search-validation set remains inference-unconsumed.

## 7. Tests

- R2 extractor tests: `26 passed`;
- combined Phase-15.6 R0/R1/R2 focused suite: `45 passed`;
- related Phase 11/13/15 regression: 117 passed and exactly the two declared
  Phase-13 drift failures;
- Ruff for the new source, CLI and tests: pass;
- full `tests/poc`: exactly the five declared baseline failures and no new
  failure:
  - two Phase-12 failures from frozen Phase-11 rewrite-config drift;
  - one pre-existing Neo4j total-expansion-budget failure;
  - two Phase-13 failures from Phase-12 drift and non-sealed fixture/checklist
    manifest changes.

No failing frozen/sealed test was repaired, re-hashed or re-sealed.

## 8. Overfitting and next boundary

The cohort is small, synthetic, exposed and implementer-authored. The unique
span normalizer was motivated by the exposed baseline's universal offset
failure; although generic and case-literal-free, it is an engineering change
made with exposed feedback and cannot count as independent evidence. The
single accepted inventory provides no generalization signal.

No few-shot round was run. If future work is authorized, it must be a new
version on allowed tune data with `k in {1,2,4}`, prompt-length accounting and
removal ablation. Gate H remains incomplete, so this report cannot authorize
model comparison promotion, search-validation, runtime wiring, user-visible
telemetry or semantic enforcement.
