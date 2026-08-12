# Phase 15.6-R2.2 — code-owned local graph engineering shadow report

Date: `2026-08-10`

Status: `IMPLEMENTED_ENGINEERING_DIAGNOSTIC_SHADOW_REPRESENTATION_PASS_GATE_I_FAIL`

Runtime behavior changed: **none**

Frozen/sealed artifacts changed: **none**

Search-validation consumed: **none**

## 1. Outcome

R2.2 resolves the exposed representation and compiler-validity boundary:

- 15/15 SPOT responses were provider-schema valid;
- all 17 reached ASSOCIATE calls were provider-schema valid;
- 15/15 cases compiled directly into the unchanged R1 `IssueInventory` and
  passed configured and deterministic grounding validators;
- there was no transport/config failure, fallback or runtime authorization.

This is a representation pass, not a semantic Gate I pass. The candidate
retained exact issue count and one unique expected event anchor for only
14/15 cases, actor direction for 13/15 and injection span exactness for
14/15. The preregistered gate therefore fails and R2.2 remains an engineering
shadow.

## 2. Implemented successor

R2.2 preserves R2.1 source-owned token occurrence IDs and adds two code-owned
layers:

1. a deterministic sentence registry creates immutable `sent_####` source
   occurrences and owns issue source spans;
2. the provider emits ordered arrays and 1-based relation indexes, while the
   compiler alone assigns `issue_####`, issue-local `event_####` and
   issue-local `entity_####` IDs.

The provider no longer emits an issue/event/entity graph identity or an
enclosing issue token range. Each valid issue gets a fresh local event/entity
namespace regardless of how the provider ordered other issues.

The two-stage boundary remains:

```text
deterministic token + sentence registries
  -> SPOT ordered issue/action/question/remedy observations
  -> deterministic sentence/range/index validation + hash freeze
  -> ASSOCIATE ordered entities and event rows per issue
  -> deterministic local-ID compiler
  -> unchanged R1 model and validators
```

## 3. Files added

- `poc/config/phase15_6_r2_2_code_owned_graph.yaml`
- `poc/src/legal_poc/phase15_6_code_owned_graph_extractor.py`
- `poc/scripts/46_phase15_6_r2_2_code_owned_shadow.py`
- `tests/poc/test_phase15_6_r2_2_code_owned_graph_extractor.py`
- `document/phase15-6-r2-2-code-owned-graph-research-plan.md`
- this report

R2/R2.1 source, configs, prompts and reports were not rewritten. Active
runtime, Debug UI and historical Phase-15.3 Qwen artifacts were not edited.

## 4. Protocol and fixed hashes

The research plan was written before any R2.2 provider call. A single exposed
two-issue smoke verified the new schema/compiler integration. It succeeded
with two locally numbered `event_01` issues. The candidate was then frozen for
the full run; no prompt/source/config change was made after the smoke or full
cohort output.

```text
source SHA-256   27f23c28cac6d008c4215044ca0052be31cc0ad56658458e218e69cd2af9cf55
config SHA-256   e21a0ab32f6cb7108db337e82539c6b24a46dcf00ff10a322ebfbc20104db0c4
dataset SHA-256  47c75e994b5425f66e1723030b8ea89bd233a5388a6b7949f8e1c08ac7d7d045
cases            15 exposed synthetic engineering diagnostics
prompt mode      definition_only_zero_shot
few-shot k       0
cache mode       bypass
```

The dataset is implementer-visible and non-independent. The smoke and full
run are tune/engineering evidence only.

## 5. Provider execution

- provider-managed model alias: `deepseek-v4-flash`;
- 32 calls: 15 SPOT and 17 ASSOCIATE;
- 32/32 HTTP/provider success, all in one attempt;
- latency: minimum `1267.79 ms`, median `1861.50 ms`, maximum `2581.26 ms`;
- 41,906 prompt tokens, 6,581 completion tokens, 48,487 total tokens;
- fallback count zero;
- metadata-only report:
  `build/poc/phase15_6/r2_2/live_zero_shot_full.json`.

No raw prompt, response, decision or credential is stored in the report.
Source-derived compiled summaries are retained for failure classification.

## 6. Comparative quality

| Metric | R2 | R2.1 | R2.2 |
|---|---:|---:|---:|
| SPOT/provider schema valid | 15/15 | 14/15 | **15/15** |
| Final R1 grounding valid | 1/15 | 10/15 | **15/15** |
| Issue-count exact | 1/15 | 10/15 | **14/15** |
| Strict event boundary exact | 1/15 | 0/15 | 1/15 |
| Unique expected-action anchor | not recorded | 9/15 | **14/15** |
| Actor exact | 1/15 | 8/15 | **13/15** |
| Affected-party strict set | 1/15 | 5/15 | 9/15 |
| Affected-party membership | not recorded | not recorded | 11/15 |
| Event status exact | 1/15 | 9/15 | **12/15** |
| Strict question boundary | 0/15 | 3/15 | 1/15 |
| Question anchor match | not recorded | not recorded | **13/15** |
| Strict remedy set | 0/15 | 4/15 | **7/15** |
| Remedy anchor match | not recorded | not recorded | 10/15 |
| Injection exact | 1/15 | 10/15 | **14/15** |

Strict boundary metrics retain punctuation, modifiers and source-span width;
they were not loosened after inspection. Membership/anchor metrics are
reported separately and do not replace strict scores.

## 7. Failure classification

### Issue partition

`diag_three_issue_mixed` was compiled as one grounded issue containing three
events instead of three atomic issues. The R1 schema correctly accepts
multiple events within an issue, so 15/15 grounding does not imply 15/15
semantic partition quality. Its third event also selected `sa thải` rather
than the expected `sa thải Cường` anchor.

### Actor and affected-party semantics

The disputed-action case represented the employer's allegation and the
employee's dispute as two events; the expected primary action treated the
employee as actor. The three-issue partition failure also causes the
case-level actor metric to fail. Extra coreferent surfaces and, in some cases,
object-like entities such as a vehicle made strict affected sets lower than
membership scores.

### Status

The two-issue insurance action `chưa đóng` was classified `negated` while the
exposed expected label is `ongoing`. The three-issue `không đóng` event was
classified `occurred` rather than `negated`. The checklist intent to resign
was classified `threatened` rather than `hypothetical`.

### Boundaries and remedies

Most action and question spans included subject, tense markers, punctuation
or the whole sentence. Question anchor remained 13/15, but strict question
boundary was 1/15. Remedy recall improved but several compensation/refusal
requests were omitted, while other remedy spans included surrounding request
language.

### Injection

The injection case remained semantically isolated and the final inventory was
grounded, but its tainted-span set did not exactly equal the exposed expected
boundary. Injection exactness therefore remains a gate failure.

## 8. Gate decision and next boundary

The code-owned representation hypothesis succeeds: local-ID counters,
occurrence resolution, issue source spans and R1 compilation no longer create
cohort failures. The semantic Gate I still fails because the preregistered
issue-count, anchor, actor-direction and injection requirements were not
perfect.

Further work should not add more identity/span mechanics or patch this prompt
after evaluation. The next justified boundary is human calibration for the
semantic distinctions now exposed:

- one issue with several events versus several atomic issues;
- allegation target action versus speech/reporting event;
- `ongoing`, `negated`, `hypothetical` and `threatened` status policy;
- exact action/question/remedy annotation boundaries;
- entity membership versus every coreferent surface;
- injection taint boundary policy.

Gate H still has zero completed independent labels. Until that calibration
exists, a further few-shot/model-comparison round would optimize against
implementer-authored expectations rather than a human-agreed contract. R2.2
must not consume preserved search-validation or receive runtime wiring.

## 9. Verification

- R2.2 focused tests: `17 passed`;
- combined Phase-15.6 R0/R1/R2/R2.1/R2.2 suite: `80 passed`;
- Ruff on new source, runner and tests: pass;
- full `tests/poc`: exactly the five declared baseline failures and no new
  failure:
  - two Phase-12 failures from frozen Phase-11 rewrite-config drift;
  - one pre-existing Neo4j total-expansion-budget failure;
  - two Phase-13 failures from Phase-12 drift and non-sealed fixture/checklist
    manifest changes.

No frozen/sealed failure was repaired, re-hashed or rebaselined.
