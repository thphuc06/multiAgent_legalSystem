# Round 20 synthetic qrel annotation contract — execution v5

This contract supersedes v4 with zero assessor rows. V1–v4 freeze manifests
remain private audit artifacts.

## Reason

The first v4 request returned parseable structured JSON but used a
`pool_item_id` outside the supplied candidate set. Validation rejected the
response before any label was written. Only this identifier-shape failure was
observed; no returned grade or candidate selection is used by this amendment.

## Frozen execution

V5 uses a request-local JSON Schema enum containing the exact shuffled
`pool_item_id` values supplied for that query. This constrains identifier
copying but does not constrain which candidate or grade the assessor may choose.

Unchanged from v4: prompts, evidence, candidate excerpts/order, model/digest,
seeds, 8,192/1,024 assessor budgets, adjudicator path and budgets, grade
semantics, omitted-item grade 0, query/pool hashes, timeout/retry policy,
validation rules, retrieval mechanisms and acceptance criteria.

This excerpt-based LLM annotation remains a disclosed POC limitation, not
expert-human ground truth.
