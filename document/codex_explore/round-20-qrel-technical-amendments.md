# Round 20 qrel technical amendments

## Amendment 1 — annotation context feasibility

- Qrel annotation freeze v1 ID:
  `62b2cabfc64e5393b69fdcd1e977fd316dade874d4d40939f11b7bad7a62cea1`.
- The first assessor-A request timed out after 300 seconds; no assessor row was
  written and no legal label was returned.
- Contract v2 reduces only the deterministic candidate representation and model
  context/output budgets, raises the transport timeout and catches HTTP timeout
  errors. See `round-20-qrel-annotation-contract-v2.md`.
- The v1 private freeze manifest and zero-byte assessor file are retained.
- Retrieval pool, queries, qrels, scores, model, seeds, legal grading and
  acceptance criteria are unchanged.

This file is deliberately outside the already-frozen retrieval bundle dependency
set. The original bundle dependency `round-20-technical-amendments.md` was
restored byte-for-byte before continuing; the evaluator's hash check verifies
that claim.

## Amendment 2 — structured-output separation

- Qrel annotation freeze v2 ID:
  `5bc43b082aa173b433618a7eece2ae6dc6115cbed4c1b610d8230243fa38162b`.
- Three identical assessor-A responses were truncated at the 1,024-token output
  limit and none parsed as JSON; the assessor file remained zero bytes.
- V3 freezes minimal independent assessor grades and moves evidence/rationale
  writing to an adjudicator run for every query. It also uses smaller,
  deterministic excerpts documented in the v3 contract.
- No query, pool, model, legal label, qrel, retrieval score or acceptance rule
  changed or existed at amendment time.

## Amendment 3 — assessor output transport ceiling

- Qrel annotation freeze v3 ID:
  `8bb95a3218284fdac680e03dcf188f082417a7de83ba6fb5b48d53c5f8f1acb0`.
- The first v3 request produced invalid/truncated JSON three times at the
  512-token ceiling; none parsed and the assessor file remained zero bytes.
- V4 changes only the assessor output ceiling from 512 to 1,024 tokens. The
  prompt, schema, candidate representation, model, seeds and all evaluation
  semantics remain unchanged.

## Amendment 4 — candidate identifier constraint

- Qrel annotation freeze v4 ID:
  `9eb74511ec7e31dd78ee00474409a8cb4732d76d85a3f18e8bbc46e84ee6a3ba`.
- The first v4 response parsed but contained an unknown candidate identifier;
  validation rejected it and the assessor file remained zero bytes.
- V5 adds the supplied candidate IDs as a request-local JSON Schema enum. This
  changes identifier copying only; it neither selects candidates nor constrains
  their possible grades.
