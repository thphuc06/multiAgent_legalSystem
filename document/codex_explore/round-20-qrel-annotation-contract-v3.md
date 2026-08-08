# Round 20 synthetic qrel annotation contract — execution v3

This contract supersedes v2 with zero assessor rows and no valid model response.
V1 and v2 freeze manifests remain private audit artifacts.

## Reason

V2 completed prompt evaluation but its three identical responses were truncated
at the 1,024-token output ceiling while writing evidence/rationale for every
positive proposal. No JSON response was valid and no row was written.

## Two-stage legal judgment

1. Each independent assessor sees every pooled candidate, with document/title
   and a deterministic query-overlap excerpt of at most 320 characters. It
   returns only `(pool_item_id, grade)` positives, a manual-recall flag and a
   short note. Omitted candidates are explicit grade 0.
2. The adjudicator runs for every query. It receives both independent proposals,
   a compact view of every candidate, and an evidence-focused excerpt up to
   1,800 characters for the union of proposed positives. It returns the resolved
   grades plus final evidence quote, temporal rationale and reason.

This separation prevents evidence prose from exhausting assessor output while
preserving two independent relevance judgments. The final qrel is always marked
`adjudicated`; exact A/B agreement is still reported as an audit statistic.

## Frozen execution

- model/digest and seeds: unchanged from v1/v2;
- assessor candidate excerpt: maximum 320 characters;
- adjudicator all-candidate excerpt: maximum 220 characters;
- adjudicator proposed-positive excerpt: maximum 1,800 characters;
- assessor context/output: 8,192 / 512 tokens;
- adjudicator context/output: 16,384 / 2,048 tokens;
- temperature zero, thinking disabled;
- client timeout 600 seconds;
- identical-request retry on transport or invalid structured output.

Unchanged: query/pool hashes, candidate order permutations, grade semantics,
omitted-item grade 0, model, role IDs, legal/temporal/novelty validation,
retrieval mechanism and acceptance criteria. This excerpt-based LLM annotation
remains a disclosed POC limitation, not expert-human ground truth.
