# Phase 15.2b — Temporal date adapter bugfix report

Date: 2026-08-08

Outcome: `TECHNICAL_PASS_FOR_TEMPORAL_DATE_ADAPTER`.

This is an engineering bugfix result. It is not retrieval-quality validation,
legal validation, a sealed pass, or a production-readiness claim.

## Root cause and fix

Neo4j stores `PhienBan.hieu_luc_tu` and `hieu_luc_den` as native `DATE` values.
`Neo4jRetriever.expand` already accepts `date | None`, but
`Phase6RetrievalTools.expand` forwarded the retrieval-agent ISO string without
parsing it. The neighboring `retrieve` adapter already performed the required
conversion.

The only runtime change is:

```python
parsed_date = date.fromisoformat(as_of_date) if as_of_date else None
return self._runtime.graph.expand(hits, as_of_date=parsed_date)
```

No Cypher, rank, candidate rule, threshold, graph data, corpus, embedding,
temporal eligibility rule, or sealed artifact was changed. Genuinely
`unverified` versions remain ineligible for dated queries.

Implementation freeze ID:
`2506671318649a40cb16a2c0e91d384c6d501cd8066a57c8fa70e49e7172975d`.

## Dataset observation

The live graph contains 11,400 versions:

- 8,428 `verified`, all with `hieu_luc_tu`;
- 2,971 `unverified`, all missing both effective dates;
- 1 `never_effective`.

The five seed Điều observed in the earlier demonstration were all backed by
verified, dated versions. A direct read-only comparison found zero active rows
when the Neo4j `DATE` property was compared with a string, but 8,425 active
rows when compared with `date('2026-08-08')`.

## Tests

The regression test failed before the fix by observing the raw string at the
graph boundary. After the fix:

- adapter regression: `3/3 passed`;
- focused retrieval/Phase 7/verification/specialist/Phase 15 regression:
  `169/169 passed`;
- new-code lint with the file's two pre-existing unused-import findings
  excluded: passed;
- Python compilation: passed.

The broader `test_neo4j_phase.py` run retains one independent failure:
`test_every_expansion_budget_fails_closed[total]`. It calls
`Neo4jRetriever.expand` directly, does not traverse the changed adapter, and
`neo4j_phase.py` was not modified. It remains openly recorded for separate
repair.

## Frozen live result

The already exposed demonstration query ran once with `baseline_r2`, current
Neo4j and Ollama, and cache bypass.

| Signal | Before fix | After fix |
|---|---:|---:|
| Temporal ambiguities | 18 | 0 in both specialist retrieval calls |
| Candidate count | 0 | 5 per call |
| Retrieval status | `ABSTAIN` | `EVIDENCE_READY` |
| Packet | none | `READY`, one selected item |
| Upstream verification | `PASSTHROUGH_ABSTAIN` | `VERIFIED` |
| Specialist model calls | 0 | 3 |
| Specialist status | `ABSTAIN` | `ANSWERED` |
| Final structural verification | `PASS` over abstention | `PASS` over answer |
| Communicator | `ABSTAIN` | `ANSWER`, five sections |

The specialist performed two retrieval calls, each accepted the primary
candidate with `PRIMARY_MATCH`. Its verdict trace was `LAC_DE, LAC_DE`; after
the bounded rewrite/exhaustion path it produced an answer with one grounded
citation. This proves the temporal adapter no longer causes the false
abstention. The repeated relevance verdict remains a separate quality signal
and must not be tuned against this exposed query.

Measured specialist-to-communicator time was about 90.8 seconds; total process
time including model/runtime initialization was about 132.7 seconds.
