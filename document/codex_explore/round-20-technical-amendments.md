# Round 20 technical amendments

## Amendment 1 — embedding provenance field

- Previous bundle ID:
  `3bb59907696caab5e03cbc45ccbfdc7a0baa47f39656d76ae9b90a9b3a2eb9bd`
- Trigger: the first selection invocation encoded all texts, then stopped before
  filtering or writing any query output because SentenceTransformers 5.6.1 does
  not expose `SentenceTransformer.name_or_path`.
- Change: the manifest-only provenance string now comes from the already-pinned
  `embedding_config.model.canonical_id` and `embedding_config.model.revision`.
- Unchanged: author files, texts, seed, exact/shared-span rules, cosine
  thresholds, quota, selection order, candidate, retrieval and acceptance gates.
- Data state at amendment: no `queries.jsonl`, `package_metadata.json`,
  `generation_manifest.json`, retrieval pool, qrel or ranking output existed.

This is an incidental compatibility correction, not a post-result adjustment.
