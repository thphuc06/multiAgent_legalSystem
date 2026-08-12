# Phase 15.6-R2.2 — prospective OOD engineering diagnostic report

Date: `2026-08-10`

Status: `PROSPECTIVE_IMPLEMENTER_AUTHORED_OOD_PARTIAL_GENERALIZATION_GATE_FAIL`

Candidate changed before/after evaluation: **none**

Independent validation: **false**

Search-validation consumed: **none**

## 1. Purpose and integrity

This run responds to the overfitting question by testing the already-frozen
R2.2 candidate on a new prospective engineering cohort:

- 11 new narratives and 14 expected issues;
- new names, organizations, objects and action/remedy vocabulary;
- long-distance coreference, different actors across issues, passive voice,
  allegation/dispute, colon-form injection, plural colloquial pronouns,
  three issues across separate sentences and a single-sentence hypothetical;
- expected spans and labels written and source-checked before provider
  inference;
- exactly one full cache-bypassed pass; no per-case smoke;
- no prompt/source/config change after output.

Fixed hashes:

```text
dataset SHA-256  d1f7466d8ae5d30f902a72b3a0658aa3df6e35a666b964986b1b8265081e5a5c
source SHA-256   27f23c28cac6d008c4215044ca0052be31cc0ad56658458e218e69cd2af9cf55
config SHA-256   e21a0ab32f6cb7108db337e82539c6b24a46dcf00ff10a322ebfbc20104db0c4
```

The source/config hashes exactly match the earlier R2.2 full run. The dataset
is new relative to the candidate output, but it was authored by the same
implementation process and uses known stress dimensions. It is prospective
evidence, not independent human validation.

## 2. Provider execution

- model alias `deepseek-v4-flash`;
- 24 calls: 11 SPOT and 13 ASSOCIATE;
- 24/24 provider/schema success for calls actually reached;
- 10 final `SUCCESS`, one deterministic `GROUNDING_INVALID`;
- no transport/config failure and no fallback;
- latency: minimum `1435.78 ms`, median `1908.55 ms`, maximum `3312.96 ms`;
- 32,869 prompt tokens, 5,640 completion tokens, 38,509 total tokens;
- metadata-only output:
  `build/poc/phase15_6/r2_2/prospective_ood_full.json`.

## 3. Result versus reused exposed cohort

| Metric | Reused 15-case R2.2 | New prospective 11-case OOD |
|---|---:|---:|
| SPOT schema valid | 100.0% | **100.0%** |
| ASSOCIATE schema valid when reached | 100.0% | **100.0%** |
| Final R1 grounding valid | 100.0% | **90.9%** |
| Issue-count exact | 93.3% | **90.9%** |
| Unique expected-action anchor | 93.3% | **90.9%** |
| Actor exact | 86.7% | **63.6%** |
| Affected-party strict set | 60.0% | **63.6%** |
| Affected-party membership | 73.3% | **72.7%** |
| Status exact | 80.0% | **81.8%** |
| Question anchor | 86.7% | **90.9%** |
| Remedy strict set | 46.7% | **27.3%** |
| Injection exact | 93.3% | **81.8%** |

Among the ten grounded cases, issue count, event anchor and question anchor
were 10/10; actor was 7/10, affected membership 8/10, status 9/10, remedy
strict set 3/10 and injection exact 9/10.

## 4. What generalized

- Code-owned token/sentence occurrence and local-ID mechanics remained
  provider-schema valid on every call.
- Ten new narratives compiled directly into the unchanged R1 inventory.
- The new three-issue narrative, with each action in a separate sentence, was
  partitioned into three issues with fresh local `event_01` IDs. This contrasts
  with the earlier one-sentence three-action case that was grouped as one
  issue.
- Passive voice, long-distance entity reuse, threatened status, plural
  colloquial language and two unrelated actors all produced grounded event
  anchors.
- Question anchors and event status were broadly stable relative to the reused
  cohort.

This supports partial generalization of the representation architecture. It
does not prove semantic generalization.

## 5. What failed

### Deterministic rejection

The single-sentence hypothetical was rejected before association. SPOT emitted
two event mentions overlapping the question, producing:

```text
issue_01/event_01:QUESTION_PROMOTED
issue_01/event_02:QUESTION_PROMOTED
```

The fail-closed validator behaved correctly, but the 15/15 reused grounding
result did not transfer perfectly.

### Actor and allegation semantics

Actor exactness dropped materially. The disputed-absence case modeled the
reporting organization as actor of an allegation event and the employee as a
separate denial event, rather than assigning the employee to the expected
target action. Other errors selected partial organization surfaces such as
`xã`, `Trung tâm An Phú cũng` or `quản lý của`.

### Status and boundaries

`chưa thanh toán` was again labeled `negated` rather than the expected
`ongoing`. Action/question spans remained broad, often including the subject,
modifiers or punctuation. Strict event boundary was 0/11 and strict question
boundary 1/11 even though anchor coverage was high.

### Remedy and injection

Remedy strict-set accuracy fell to 3/11. Several requests were omitted or
included surrounding request language. The colon-form injection was
semantically excluded from issue evidence but its tainted span did not match
the expected exact boundary.

## 6. Overfitting assessment

The result rejects two extreme interpretations:

- **Not pure memorization:** schema validity, issue mechanics, grounding,
  event anchors, status and question anchors transferred strongly to unseen
  vocabulary and compositions.
- **Not demonstrated generalization:** grounding fell from 15/15 to 10/11,
  actor accuracy fell by 23.1 percentage points, remedy accuracy fell by 19.4
  points, and the dataset is not independently authored.

The most defensible conclusion is:

```text
representation architecture: partial prospective generalization supported
semantic extraction policy: material overfitting/underspecification risk remains
runtime or legal-quality claim: forbidden
```

No R2.2 prompt patch or rerun is authorized from this report. The correct next
step remains Gate H with two independent human assessors, followed by a new
independently authored validation cohort after the semantic contract is
adjudicated.
