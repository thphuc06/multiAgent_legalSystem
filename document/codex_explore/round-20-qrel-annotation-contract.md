# Round 20 synthetic qrel annotation contract

This contract is frozen after the system-hidden assessment-pool hash exists and
before any assessor opens its content. It does not change retrieval or select a
candidate.

## Evidence and roles

Two independent deterministic Qwen3 8B runs inspect the same query and the same
deduplicated pool, with different fixed seeds and candidate permutations. They
see document identity, Điều title and provision text, but never retriever name,
rank or score. Each returns only positive judgments; every omitted pool item is
an explicit grade-0 judgment.

Grades:

- 3: primary governing authority that directly resolves the question;
- 2: jointly necessary or direct supporting authority;
- 1: useful legal context but not sufficient/direct;
- 0: nonrelevant, merely lexical, wrong subject or wrong legal consequence.

The assessor must prefer the smallest comprehensive provision set, distinguish
similar wording across different instruments and avoid treating lexical overlap
as authority. It may return no grade 3 and request manual recall rather than
inventing an answer.

## Adjudication

If both assessors return the same positive `(pool_item_id, grade)` set and at
least one grade 3, the query is `agreed`. Otherwise a third deterministic Qwen3
run receives the query, blinded candidates and both proposals, and resolves the
complete positive set. The adjudicator may still return no grade 3; that causes
the immutable benchmark to fail validation rather than changing the query.

Every final positive qrel carries a minimal evidence quote, a SHA-256 evidence
marker and an effective-date rationale. Every pooled item receives a final qrel;
items absent from the resolved positive set receive grade 0. Target novelty and
temporal validity are checked later by the already-frozen evaluator, not used to
steer the legal judgment.

## Frozen execution

- model: `qwen3:8b`;
- digest: `500a1f067a9f782620b40bee6f7b0c89e17ae61f686b92c24933e4ca4b2b8b41`;
- assessor A seed: 2026080821;
- assessor B seed: 2026080822;
- adjudicator seed: 2026080823;
- temperature: 0;
- thinking: disabled;
- maximum candidate provision representation: 2,600 characters, using the full
  text when short and deterministic query-overlap sentence extraction when long;
- output: strict JSON schema;
- retries: none for a valid model response; an invalid/transport response may be
  retried with the identical request hash only.

After an assessor output row exists, it is immutable. The second assessor never
reads the first output. Adjudication starts only after both complete.
