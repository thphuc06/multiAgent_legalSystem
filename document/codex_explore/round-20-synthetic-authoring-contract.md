# Round 20 synthetic topic-author contract

This contract was fixed when three isolated topic-author tasks were launched,
before their output files existed. It is a POC fallback to Round 19, not a claim
that generated questions came from real consultations.

## Isolation

Each author owns exactly one domain: `dat_dai`, `giao_thong`, or `lao_dong`.
Authors receive this contract only. They must not read the repository, old gold,
research reports, retrieval output, statutes, or the Internet. They do not know
the Round-16 or Round-18 mechanism and must not write answers or citations.

## Candidate batch per domain

Each author writes 64 Vietnamese questions:

- 36 `naturalistic_core` questions in everyday language;
- 6 `cross_document_repeated_phrase_title_governs`;
- 6 `cross_document_repeated_phrase_body_governs_negative_control`;
- 4 `same_document_precise_numeric_khoan`;
- 4 `dated_or_version_sensitive`;
- 4 `missing_or_duplicate_title_fallback`;
- 4 `generic_scope_negative_control`.

Every row has `source_type: synthetic_isolated_author`. Naturalistic questions
must vary subject, event, condition and requested outcome. Diagnostic questions
must express the intended ambiguity in ordinary language without naming a legal
document, Điều, Khoản, Điểm, provision title or expected authority. Rewording one
scenario does not create another scenario.

## Deterministic selection

After all three 64-row files are immutable, the preparation script rejects:

- exact normalized duplicates;
- any shared contiguous span of at least eight tokens after citation stripping;
- cosine similarity at or above 0.92 to any of the 96 exposed rankable queries,
  using the pinned normalized BGE-M3 embedding;
- cosine similarity at or above 0.94 to an already selected question in the
  same domain, using the same embedding.

Within each domain/cell, remaining rows are ordered by SHA-256 of the fixed seed,
domain, author-local ID and normalized text. It selects 24 naturalistic and the
diagnostic quota 4/4/2/2/2/2. Thresholds, seed and quota may not be changed after
author outputs are opened. If a quota is short, the entire affected author batch
must be regenerated under the same rules; no threshold relaxation is allowed.

## Scientific label

The selected 120 questions form a `SYNTHETIC_FROZEN_POC_HOLDOUT`. They can
support a POC integration decision because the candidate was frozen first and
cannot be tuned after query generation. They do not establish production
generalization to real user consultations.
