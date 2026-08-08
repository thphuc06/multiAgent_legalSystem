# Phase 15.2b — Temporal date adapter bugfix plan

Date: 2026-08-08

Status: `PREREGISTERED_NON_SEALED_BUGFIX`

## Scope

The current retrieval-agent adapter accepts `as_of_date` as an ISO string.
`Phase6RetrievalTools.retrieve` converts it to `datetime.date`, but
`Phase6RetrievalTools.expand` forwards the string directly to
`Neo4jRetriever.expand`, whose contract requires `date | None`. Neo4j stores
`PhienBan.hieu_luc_tu` as native `DATE`; comparing it with the forwarded string
returns no active versions and creates false `TEMPORAL_AMBIGUITY` results.

The fix is limited to parsing the string at the adapter boundary before graph
expansion. It does not alter Cypher, ranking, candidates, thresholds, corpus,
embeddings, graph data, or the rule that genuinely unverified versions remain
ineligible for dated queries.

## Tests before live execution

- dated expansion receives a Python `date`;
- undated expansion preserves `None`;
- invalid ISO dates fail before graph access;
- existing Phase 6/7/retrieval/specialist/Phase 15 tests pass;
- Phase 15.1 frozen artifacts remain unchanged except that its protected-input
  inventory is expected to detect the deliberate upstream adapter change;
- no sealed action is called.

## Live check

After freezing the bugfix implementation, run the already exposed demonstration
question once with `baseline_r2`, cache bypass, against the current Neo4j and
Ollama services. Record only bounded status/reason/count metadata. If the
specialist still abstains, do not tune retrieval; identify the next reason and
stop. If it answers, run the existing deterministic Phase 15 composition path
and verify the final answer reaches the Communicator with a verified packet.

This is an engineering bugfix signal, not retrieval-quality or legal
validation.
