# Round 20 synthetic qrel annotation contract — execution v4

This contract supersedes v3 with zero assessor rows and no valid model response.
V1–v3 freeze manifests remain private audit artifacts.

## Reason

The first v3 assessor request reached structured generation but all three
identical responses ended with invalid JSON at about character 1,014. The
512-token output ceiling was insufficient. No response parsed and no row was
written, so this amendment contains no relevance-derived change.

## Frozen execution

V4 is byte-for-byte equivalent in judgment design to v3, except for one
transport budget:

- assessor output ceiling: 1,024 tokens (was 512).

Unchanged from v3: two-stage legal judgment, model/digest, seeds, prompts,
response schemas, query/pool hashes, deterministic candidate ordering,
candidate excerpts, 8,192-token assessor context, 16,384/2,048 adjudicator
budgets, grade semantics, omitted-item grade 0, timeout/retry policy,
legal/temporal/novelty validation, retrieval mechanisms and acceptance rules.

This excerpt-based LLM annotation remains a disclosed POC limitation, not
expert-human ground truth.
