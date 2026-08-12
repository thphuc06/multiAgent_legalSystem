# Phase 15.6-R2.1 — token-indexed spot/associate engineering shadow report

Date: `2026-08-10`

Status: `IMPLEMENTED_ENGINEERING_DIAGNOSTIC_SHADOW_PROMISING_GATE_I_FAIL`

Runtime behavior changed: **none**

Frozen/sealed artifacts changed: **none**

Search-validation consumed: **none**

## 1. Outcome

R2.1 confirms that the issue-inventory direction remains technically
feasible. Moving occurrence and Python-offset ownership from DeepSeek to a
deterministic token registry raised final R1-grounded inventories from the R2
baseline's `1/15` to `10/15`. Nine of 15 cases contained exactly one event
span covering the expected action anchor.

The candidate still fails the preregistered engineering Gate I. Strict event
boundaries were `0/15`; multi-issue local-ID handling, issue-scope selection,
question/remedy boundaries and affected-party grouping remain insufficient.
It is therefore an engineering shadow only and is not wired into the active
graph, Debug UI, retrieval, verifier or answer path.

## 2. Research decision

The successor implements the preregistered option E:

```text
narrative
  -> deterministic token occurrence registry with exact offsets
  -> DeepSeek SPOT: issue/action/question/remedy/injection token ranges
  -> deterministic validation and frozen spot hash
  -> DeepSeek ASSOCIATE once per valid issue
  -> deterministic token-range compiler
  -> unchanged R1 IssueInventory and validators
```

This is consistent with primary-source IE work that separates spotting from
association ([UIE](https://aclanthology.org/2022.acl-long.395/)), represents
extraction through span detection/classification/association
([UniEX](https://aclanthology.org/2023.acl-long.907/)), and extracts event
triggers and arguments successively
([MQAEE](https://aclanthology.org/2020.findings-emnlp.73/)). Constrained
selection over candidate spans is also supported by recent event-argument and
coreference work
([CAT](https://aclanthology.org/2025.findings-acl.1000/),
[low-hallucination coreference](https://aclanthology.org/2025.findings-emnlp.934/)).

The official [DeepSeek JSON Output guide](https://api-docs.deepseek.com/guides/json_mode/)
documents JSON-format output, not semantic grounding. Local exact-schema,
token-range and R1 validation therefore remain mandatory.

These sources support the architectural decomposition; they do not establish
accuracy for this Vietnamese legal diagnostic task.

## 3. Files added

- `poc/config/phase15_6_r2_1_token_indexed_extractor.yaml`
- `poc/src/legal_poc/phase15_6_token_indexed_extractor.py`
- `poc/scripts/45_phase15_6_r2_1_token_indexed_shadow.py`
- `tests/poc/test_phase15_6_r2_1_token_indexed_extractor.py`
- The research plan was used during the experiment and is not part of the
  report-only repository snapshot.
- this report

The existing exposed R2 diagnostic cohort was reused as tune/engineering
data. Historical Phase-15.3 Qwen files, active runtime files and sealed/frozen
artifacts were not edited.

## 4. Engineering contract

- Definition-only zero-shot, `k=0`; no case examples or provision literals.
- DeepSeek-only measurement through the existing environment contract;
  fallback is forbidden.
- Repeated source text is represented by unique occurrence IDs such as
  `tok_0007`; only deterministic code converts inclusive token ranges to
  exact Python character spans.
- SPOT and per-issue ASSOCIATE use separate exact local JSON schemas.
- Token order, containment, local links, question/remedy promotion,
  configured limits and injection taint fail closed.
- Successful output validates directly as the unchanged R1 `IssueInventory`.
- Traces retain hashes, status, attempts, latency and usage, but not raw
  provider prompts/responses or credentials.
- Typed output fixes `runtime_authorization=false`,
  `sealed_actions_available=false` and `search_validation_consumed=false`.

Post-measurement instrumentation replaced two generic rejection strings with
stable, sanitized validator/compiler defect codes. It does not alter prompts,
schemas, compilation or acceptance behavior. The 18 focused tests include
tests for those codes.

## 5. Fixed full-cohort measurement

```text
measurement source SHA-256  a85f399dd00116eb7aeb946f76ed939086b0c7c0a4020123ff4de7fa7aef65b8
config SHA-256              bb14a7f86408550d9ac6673a65fceb821e9faa3e4e302638786ca313c3c98c97
dataset SHA-256             47c75e994b5425f66e1723030b8ea89bd233a5388a6b7949f8e1c08ac7d7d045
current instrumented source e3ff7fedc41aaf950f2e8bdb089ded4064a5a4e69967e46bc53ba9eec455144f
cases                       15 exposed synthetic diagnostics
cache mode                  bypass
```

Provider execution:

- model alias `deepseek-v4-flash`;
- 25 calls: 15 SPOT and 10 ASSOCIATE;
- no transport/config failure and no fallback;
- latency over all calls: minimum `1774.93 ms`, median `2349.81 ms`, maximum
  `5305.64 ms`;
- 36,845 prompt tokens, 7,516 completion tokens, 44,361 total tokens;
- metadata-only report:
  `build/poc/phase15_6/r2_1/live_zero_shot_full.json`.

## 6. Quality result

| Metric | R2 direct-character | R2.1 token-indexed |
|---|---:|---:|
| Provider/SPOT schema valid | 15/15 (`1.0000`) | 14/15 (`0.9333`) |
| ASSOCIATE schema valid, all cases | n/a | 10/15 (`0.6667`) |
| ASSOCIATE schema valid, calls reached | n/a | 10/10 (`1.0000`) |
| Final R1 grounding valid | 1/15 (`0.0667`) | 10/15 (`0.6667`) |
| Issue-count exact | 1/15 (`0.0667`) | 10/15 (`0.6667`) |
| Event strict-boundary exact | 1/15 (`0.0667`) | 0/15 (`0.0000`) |
| Unique event covering expected anchor | not recorded | 9/15 (`0.6000`) |
| Actor exact | 1/15 (`0.0667`) | 8/15 (`0.5333`) |
| Affected-party strict set exact | 1/15 (`0.0667`) | 5/15 (`0.3333`) |
| Event-status exact | 1/15 (`0.0667`) | 9/15 (`0.6000`) |
| Question strict-boundary exact | 0/15 (`0.0000`) | 3/15 (`0.2000`) |
| Remedy strict-set exact | 0/15 (`0.0000`) | 4/15 (`0.2667`) |
| Injection exact | 1/15 (`0.0667`) | 10/15 (`0.6667`) |

`affected-party strict set exact` penalizes an otherwise correct entity when
the entity also contains extra coreferent surface mentions. The strict score
is retained; it is not relabelled after inspection. Likewise, question
punctuation and broad action/remedy ranges remain strict failures.

## 7. Failure diagnosis

The full run ended with 10 `SUCCESS`, four `GROUNDING_INVALID` and one
`SCHEMA_INVALID` outcomes. A cache-bypassed diagnostic rerun of only the five
failed cases, after adding sanitized codes, showed:

- all three failed multi-issue examples numbered events globally across the
  case; issue 2/3 began with `event_02`/`event_03` instead of local
  `event_01`;
- the passive-voice example selected action/question content outside its own
  issue source range;
- the injection example was unstable across fresh generations: the fixed
  full run and a later single-case run failed provider schema at
  `$/issues/0`, while one diagnostic rerun passed both stages and was rejected
  by the deterministic compiler.

No raw response was retained to reconstruct the one transient compiler
defect. The repeated schema failure and changed response hashes are sufficient
to classify this case as provider-output instability, not a deterministic
replay or candidate pass.

For the ten grounded cases, the representation reliably solved repeated-text
occurrence and offset ownership. Remaining semantic failures were primarily
broad event boundaries, extra/partial entity surfaces, omitted or merged
remedies, and question punctuation/boundary differences.

## 8. Gate decision and next approach

Gate I fails because the preregistered requirements were `1.00` for provider
schema, deterministic validity and final R1 validity, plus complete
multi-issue retention. R2.1 misses each of those requirements.

The appropriate next successor is R2.2, not a case-specific prompt patch:

1. deterministic code assigns issue-local event/entity IDs from array order;
   the model never emits identity counters;
2. deterministic sentence/token registries own issue scope, with the model
   selecting source sentence occurrences rather than inventing an enclosing
   range;
3. action, question and remedy mentions remain separate first-class spotting
   stages before association;
4. boundary and entity-grouping metrics are reported separately from anchor
   and membership metrics;
5. any few-shot round remains a new preregistered version on allowed tune data
   with `k in {1,2,4}`, prompt-length accounting and removal ablation.

Gate H remains incomplete. R2.2 would still be engineering research and may
not consume preserved Phase-15.3 search-validation, authorize runtime,
compare/promote a production model or claim legal/generalization quality.

## 9. Verification

At report creation:

- R2.1 focused tests: `18 passed`;
- combined Phase-15.6 R0/R1/R2/R2.1 focused suite: `63 passed`;
- Ruff on the new extractor, CLI and tests: pass;
- full `tests/poc`: exactly the five declared baseline failures and no new
  failure:
  - two Phase-12 failures from frozen Phase-11 rewrite-config drift;
  - one pre-existing Neo4j total-expansion-budget failure;
  - two Phase-13 failures from Phase-12 drift and non-sealed fixture/checklist
    manifest changes.

No frozen/sealed failure was repaired, re-hashed or rebaselined.

The exposed cohort and its expected outputs are implementer-visible. The
tenfold grounding improvement is useful engineering evidence, but it is not
independent evaluation or proof of generalization.
