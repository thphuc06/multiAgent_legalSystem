# Phase 15.6-R2.2 — memoryless-subagent authored stress report

Date: `2026-08-11`

Status: `MEMORYLESS_AI_AUTHORED_STRESS_FAIL_SEMANTIC_GENERALIZATION`

Candidate changed before/after inference: **none**

Independent human validation: **false**

Search-validation consumed: **none**

## 1. Provenance

At the owner's explicit request, one subagent was spawned with
`fork_turns="none"`. It did not inherit the root conversation and was forbidden
from reading Phase-15.6 datasets, reports, tests, extractors or candidate
outputs. It authored and mechanically validated one new cohort without calling
the provider:

```text
path              poc/gold/phase15_6_r2_2_memoryless_subagent_diagnostic.yaml
cases             12
expected issues   26
dataset SHA-256   d82df92b793bdbbd841248d7a1d7be38c1b68976dd5acd8c033190451749ce96
authoring context fork_turns_none_no_candidate_context
```

The root agent independently rechecked YAML structure, unique IDs, status
enums and exact-substring grounding without editing the artifact. The
candidate remained frozen:

```text
source SHA-256  27f23c28cac6d008c4215044ca0052be31cc0ad56658458e218e69cd2af9cf55
config SHA-256  e21a0ab32f6cb7108db337e82539c6b24a46dcf00ff10a322ebfbc20104db0c4
```

This is stronger separation than root-agent-authored fixtures, but it is not
independent human validation. The subagent was required to read root
`AGENT.md`, which contains a short R2.2 status summary, and it is still an AI
author following a schema supplied by the root task.

## 2. Execution

- exactly one full cache-bypassed pass;
- no per-case smoke, gold edit, candidate edit or rerun;
- provider alias `deepseek-v4-flash`;
- 25 calls: 12 SPOT and 13 ASSOCIATE;
- all 13 reached ASSOCIATE calls succeeded;
- latency: minimum `1381.36 ms`, median `3075.81 ms`, maximum `7903.00 ms`;
- 48,556 prompt tokens, 9,843 completion tokens, 58,399 total tokens;
- report:
  `build/poc/phase15_6/r2_2/memoryless_subagent_full.json`.

## 3. Case-level result

The runner's semantic metrics are strict all-or-nothing per case: one missed
issue makes that case fail the corresponding metric.

| Metric | Result |
|---|---:|
| SPOT schema valid | 10/12 (`0.8333`) |
| ASSOCIATE schema valid, all cases | 9/12 (`0.7500`) |
| ASSOCIATE schema valid, calls reached | 13/13 (`1.0000`) |
| Final R1 grounding valid | 9/12 (`0.7500`) |
| Issue-count exact | 5/12 (`0.4167`) |
| Unique expected-action anchors for every issue | 4/12 (`0.3333`) |
| Actor exact for every issue | 3/12 (`0.2500`) |
| Affected-party strict/membership for every issue | 0/12 (`0.0000`) |
| Status exact for every issue | 3/12 (`0.2500`) |
| Question anchor for every issue | 2/12 (`0.1667`) |
| Remedy strict set for every issue | 0/12 (`0.0000`) |
| Remedy anchor for every issue | 4/12 (`0.3333`) |
| Injection exact | 9/12 (`0.7500`) |

Of 26 expected atomic issues, offline micro-analysis found:

- 12/26 had one covering event anchor;
- 9/26 had both a covering anchor and exact actor surface;
- 3/26 had both a covering anchor and all expected affected-party surfaces;
- 10/26 had both a covering anchor and expected status;
- 6/26 had both a covering anchor and question anchor;
- 11/26 had both a covering anchor and remedy-anchor agreement.

Among the nine grounded cases, the gold contained 19 atomic issues while the
compiler exposed only 13 issues. Several outputs retained multiple events but
grouped them under one broader issue.

## 4. Hard failures

Two SPOT calls remained schema-invalid after the provider boundary's two
attempts:

- delayed/defective delivery: `$/issues/1/question_range`;
- marketplace goods/funds/parcel: `$/issues/2`.

One additional SPOT object was schema-valid but deterministically rejected:

```text
issue_01/event_04:REMEDY_PROMOTED
issue_01/event_05:REMEDY_PROMOTED
```

The validator correctly prevented two requested-remedy mentions from being
accepted as narrated events.

## 5. Semantic failure pattern

The harder cohort stresses multiple atomic issues inside longer narratives.
The main failures were:

- **under-partitioning:** collision, lost income and threatened vehicle sale
  were grouped into one issue; overtime and threatened retaliation were also
  grouped; absence, wage deduction and confirmation refusal were grouped;
- **over-extraction:** requests, denials, confirmations, installation purpose
  and feared consequences were emitted as narrated events;
- **speech/target confusion:** allegation or denial acts competed with the
  underlying target action;
- **broad/partial spans:** no strict event or question boundary matched at the
  case level;
- **entity direction/surface:** actor and especially affected-party ownership
  did not transfer reliably;
- **remedy separation:** no case achieved the complete strict remedy set.

## 6. Comparison and conclusion

| Metric | Reused 15 cases | Root prospective 11 | Memoryless-subagent 12 |
|---|---:|---:|---:|
| Grounding valid | 100.0% | 90.9% | **75.0%** |
| Issue-count exact | 93.3% | 90.9% | **41.7%** |
| Event-anchor complete | 93.3% | 90.9% | **33.3%** |
| Actor complete | 86.7% | 63.6% | **25.0%** |
| Status complete | 80.0% | 81.8% | **25.0%** |
| Remedy strict complete | 46.7% | 27.3% | **0.0%** |

The cohorts are not difficulty-matched: this new set averages 2.17 expected
issues per case and uses strict all-issues-complete scoring. The drop must not
be interpreted as a calibrated accuracy estimate.

It nevertheless falsifies the stronger generalization claim. Code-owned
identity and grounding mechanics still helped nine complex cases compile, but
semantic partition, actor/affected direction, speech/event separation and
remedy extraction are not robust outside the original authored distribution.

The defensible state remains:

```text
representation mechanics: useful but not universally valid
semantic generalization: failed this AI-authored stress test
Gate I / Gate H / runtime authorization: fail / open / forbidden
```

Do not patch R2.2 against this cohort and rerun it as validation. It is now
exposed diagnostic/tune evidence. Human semantic calibration remains the
correct next decision point.
