# Phase 6 completion report

Date: `2026-07-29`

Status: `TECHNICAL_PASS` (Phase 6 v1.3)

Historical v1.1 status: `NO_GO_PHASE_7`

Claim ceiling: `TECHNICAL_PASS`

Independent legal sign-off: `false`

Q&A / agent readiness: `false`

## Current Phase 6 v1.3 — BGE-M3 migration

Phase 6 now consumes the promoted
`BAAI/bge-m3@5617a9f61b028005a4858fdac845db406aefb181` Phase 5 artefact.
The local exact matrix has 10,350 rows × 1024 float32 columns
(`42,393,600` bytes), SHA-256
`769fb6f07ba681c02fbbfadcbf622a885cc09d92bf030e2b48de5b7735e521a0`
and manifest hash
`be04288d8e5a0a89c5fe9fd7960f3a8dc9404663872b61ded2667baa4bc7ae64`.
All vectors are finite and normalized.

Migration was fail-closed and did not reset the Neo4j volume:

1. preflight verified every configured upstream hash, global node/edge IDs,
   endpoint types, Phase 5 status and 1024-D vector contract;
2. existing database identities matched the source exactly;
3. only the configured `idx_phienban` was dropped after its sole contract drift
   was proven to be dimension 768→1024;
4. the same nodes and relationships were re-imported, the 1024-D cosine index
   was created and reached `ONLINE`/100% population;
5. a second import retained database content hash
   `3cb41472151cd8e375f035e500a65e8b32cb30775edc78ccba75915e4a13670e`.

Import plus index validation took `132.7820` seconds. The database contains
exactly one vector index, dimension 1024, cosine, quantization disabled,
HNSW `m=16`, `ef_construction=100`; its negative dimension probe passes.

Post-promotion integration results:

| Gate | Result |
|---|---:|
| Dev authoritative retrieval | 9/9 |
| Exposed all-query regression | 15/15 |
| Per taxonomy label | 5/5 |
| Dated version failures | 0 |
| Minimum parity with Phase 5 exact | 1.0 |
| Minimum parity with Neo4j exact | 1.0 |
| Expansion seed/version retained | 15/15 |
| Graph fixtures | 7/7 |
| Temporal fixtures | 20/20 |

The 300-run dev benchmark reports retrieval p95 `0.0096` seconds and combined
retrieval-plus-expansion p95 `0.2947` seconds. The 200-run CUDA query embedding
benchmark reports p95 `0.0161` seconds. ANN remains shadow diagnostic and is
not a promotion gate or fallback.

The original Phase 6 sealed split was not reopened. All original 15 queries
are explicitly labeled exposed post-promotion regression. Fresh model-selection
evidence comes from the separately frozen 12-query BGE-M3 sealed comparison,
which ran once and was not used for tuning. Machine decision:
`build/poc/neo4j/phase6_embedding_migration_run.json`.

The runtime-parity limitation from Phase 5 remains explicit: baseline Torch
cannot use the reference RTX architecture and no full baseline CPU parity pass
is claimed. This does not change the evidence ceiling: Codex-assisted
`TECHNICAL_PASS`, not independent legal sign-off or Q&A readiness.

## Historical Phase 6 v1.2 — 28/07/2026

This report records the accepted Phase 6 v1.2 remediation and preserves the
original ANN-authoritative v1.1 result as historical evidence. The v1.2 result
does not reinterpret the failed ANN gate: ANN remains shadow-only. The sealed
v1.2 retrieval split ran exactly once after the dev contract was frozen.

## Historical Phase 6 v1.2 result

The accepted runtime is:

1. `local_exact_vectorized` authoritative retrieval over the hash-locked
   promoted Phase 5 vectors;
2. `neo4j_exact` as a conformance oracle;
3. `neo4j_ann` as a shadow diagnostic that is not promotion-eligible and
   cannot change authoritative results;
4. Neo4j controlled expansion from the authoritative Điều seeds.

No additional vector database was added. Schema property roles, graph types,
relation allowlists, traversal budgets, scale limits and all upstream hashes
come from strict YAML rather than corpus-specific Python literals.

The local matrix is C-contiguous little-endian float32 with 10,350 rows and
768 columns (`31,795,200` bytes). Two builds produced byte-identical
matrix/index/metadata/manifest hashes. The matrix SHA-256 is
`22b3d883d70a8ae10455dd1584fa9ddb8b67fd72cab07367a688facb619dcfdb`;
the retrieval manifest hash is
`b443891c700d5cf30d59e60301643cbaf060828decb7dd93c6317200a55c687b`.
Every vector is finite and normalized; memory-mapped validation loads the
matrix in milliseconds and fails closed on configured scale limits.

Authoritative dev retrieval passed 9/9 before the sealed split was opened.
The single sealed execution then produced:

| Gate | Result |
|---|---:|
| Combined expected Điều in top-5 | 15/15 |
| Per taxonomy label | 5/5 each |
| Dated Điều/PhienBan failures | 0 |
| Minimum top-5 parity with Phase 5 exact | 1.0 |
| Minimum top-5 parity with `neo4j_exact` | 1.0 |
| Sealed executions | 1 |
| Sealed used for tuning | false |

Expansion uses `seed_source=local_exact_vectorized`: 15/15 query seeds and
versions are retained, with no temporal-invalid result, unrestricted document
fan-out or overflow. Seven path-aware legal-relation fixtures pass. Negative
tests cover cycles, second legal hops, document fan-out and each hierarchy,
direct-legal, document-bridge and total-node budget; overflow returns
`EXPANSION_LIMIT` instead of truncating silently. All 20 database-backed
temporal fixtures remain green.

The historical v1.2 Phase 6 input manifest is
`69f4203ac27d99b5ea35cd182126fbf72ea18dbf11e17b0f4b39205d4dde8b88`.
Two imports retain database content hash
`66c061f0196c19c191ab609b491de4d949c38a4408156443d0bb225d39350acf`;
import plus index validation takes `209.75` seconds. For 300 warm dev-only
authoritative retrieval-plus-expansion runs, retrieval p95 is `0.0206`
seconds and combined p95 is `0.4076` seconds. The separate 200-run CUDA query
embedding benchmark remains `PASS` with p95 `0.0315` seconds.

The final machine-generated decision is
`build/poc/neo4j/phase6_remediation_run.json`: every input/import/index/
database/retrieval/temporal/graph/expansion/performance gate passes, the
Phase 3 hash remains
`db6194a4212bd8d00b29877bf10592a8a129fcdddaca408a78ef30ba9814e097`,
and `sealed_test_execution_count=1`.

This is Codex-assisted technical evidence only. It is not legal sign-off,
Q&A-readiness, agent readiness, current-law accuracy, production readiness or
permission to publish the raw/local artefacts.

## Historical v1.1 record

## Scope completed

Phase 6 adds a local, authenticated Neo4j Community deployment, idempotent
online import, one vector index, ANN retrieval evaluation, temporal Cypher
validation, and bounded graph expansion. It does not generate legal answers,
implement agents, or add LangGraph.

The runtime takes graph types, relation allowlists, budgets, hashes, index
settings and date-property conversion rules from
`poc/config/neo4j_import.yaml`. Corpus IDs, legal dates, taxonomy labels,
counts, and the locked Phase 3 hash are absent from runtime Python. Dynamic
Cypher identifiers pass both regex validation and strict config allowlists.
The later code audit found that retrieval/expansion Cypher still spells several
schema property roles directly (`id`, `domain_labels`, `temporal_status`,
`hieu_luc_tu`, `hieu_luc_den`, `source_doc_name`); moving those roles into
strict config remains part of remediation.

## Locked environment and inputs

- Neo4j Community: `5.26.28`
- Image: `neo4j@sha256:3f1a32ec8f02dfc2376cf90b8c966d996236e796cd4bacc56a148d78fa161121`
- Platform: `linux/amd64`
- Python: `3.12.13`
- Python driver: `neo4j==6.2.0`
- Phase 3 hash:
  `db6194a4212bd8d00b29877bf10592a8a129fcdddaca408a78ef30ba9814e097`
- Final Phase 6 input manifest:
  `1f62dc8e7f2049db5fb011a1181a11f474aee3fe8a1d81ef52a0501ba37910a6`

The Compose deployment binds only to `127.0.0.1`, requires authentication,
uses a named volume, and does not delete that volume on normal shutdown.
Credentials stay in the gitignored local `.env`. Offline preflight rejects a
missing/mismatched image or any stale locked input.

## Import and index

The import uses parameterized `UNWIND` plus `MERGE`, with validated dynamic
labels/types and a configured batch size of 750. Scalar and homogeneous
primitive-list properties remain native. Nested or mixed values become
canonical `<field>_json`; configured date fields become Neo4j `DATE`; nulls
are omitted.

| Gate | Result |
|---|---:|
| Node labels | 6/6 exact |
| Relationship types | 9/9 exact |
| Duplicate/dangling IDs | 0 |
| Uniqueness constraints | 15 exact |
| Vector indexes | only `idx_phienban` |
| Index state/population | `ONLINE` / 100% |
| Dimension/similarity | 768 / cosine |
| Quantization | disabled |
| HNSW | `m=16`, `ef_construction=100` |
| DB vector 767 / 768 probes | reject / succeed |
| Import rerun | idempotent |

Database content hash before and after the second import:

`66c061f0196c19c191ab609b491de4d949c38a4408156443d0bb225d39350acf`

The final measured import, validation, index inspection, second import, and
second content fingerprint took `190.04` seconds, below the 30-minute gate.
Peak sampled container memory was `2,610,266,374` bytes.

## Historical v1.1 ANN retrieval decision

ANN calls `db.index.vector.queryNodes()` and applies configured domain and
half-open temporal eligibility afterward. Candidate selection is dev-only;
the sealed test is permitted exactly once only after a candidate passes dev.

| candidate_k | Dev expected Điều | Mean ANN-vs-exact Recall@5 | Dated failures | Status |
|---:|---:|---:|---:|---|
| 20 | 7/9 | 0.7037 | 2 | FAIL |
| 50 | 7/9 | 0.7037 | 2 | FAIL |
| 100 | 8/9 | 0.8148 | 1 | FAIL |

No configured candidate reaches the required mean Recall@5 `0.95`, and the
best candidate still misses a dated fixture. Consequently:

- `selected_candidate_k=null`;
- `sealed_test_execution_count=0`;
- the 12/15 and 4/5-per-domain sealed gates are not evaluated;
- no candidate is silently promoted;
- Phase 6 v1.1 is `NO_GO_PHASE_7`.

This is consistent with the Neo4j 5.26 behavior observed for the configured
postfilter over ANN candidates. Phase 6 v1.2 resolves the authoritative path
through the separately hash-locked exact-local contract above; it does not
alter or promote this failed ANN result.

## Post-completion retrieval research

On `2026-07-28`, a read-only architecture diagnostic was run against the
existing database and only the nine dev queries. It did not write reports or
artefacts and did not execute any of the six sealed queries.

Increasing global ANN over-fetch fixes the expected Điều/date failure before
it fixes parity:

| candidate_k | Dev expected Điều | Mean ANN-vs-exact Recall@5 | p95 retrieval |
|---:|---:|---:|---:|
| 100 | 8/9 | 0.8148 | 0.0089 s |
| 200 | 9/9 | 0.8519 | 0.0113 s |
| 5,000 | 9/9 | 0.9074 | 0.0982 s |
| 8,000 | 9/9 | 1.0000 | 0.1083 s |

Requiring 8,000 of the 10,350 indexed vectors is near-full over-fetch and is
not accepted as a scalable ANN remediation.

Two exact alternatives were also evaluated on dev:

- Neo4j 5.26 exact cosine after domain/temporal filtering: 9/9, parity 1.0,
  warm retrieval p95 0.0971 s. Ninety warm retrieval-plus-expansion runs had
  p95 0.8848 s.
- A vectorized local float32 matrix over the promoted Phase 5 vectors: 9/9,
  parity 1.0, standalone p95 0.0179 s. Ninety warm
  retrieval-plus-expansion runs had p95 0.8012 s; one-time artefact loading was
  approximately 2.8 s.

These numbers are diagnostic evidence, not acceptance results. They show that
graph expansion, not exact retrieval, dominates latency at current scale.

## Remediation contract implemented by v1.2

The implemented contract is a hybrid with no additional vector database:

1. `local_exact_vectorized` is the authoritative retrieval backend over a
   hash-locked float32 matrix derived from the promoted Phase 5 vectors.
2. Eligibility is resolved before scoring using dynamic taxonomy labels and
   the existing half-open temporal policy.
3. Neo4j remains the only graph database and performs controlled expansion
   from the authoritative Điều seeds.
4. `neo4j_exact` is an independent conformance oracle.
5. `neo4j_ann` is a shadow diagnostic and cannot change authoritative
   results or silently become a fallback.
6. A config-driven exact-scale limit must fail with
   `RETRIEVAL_SCALE_LIMIT`; it may not silently switch to an unvalidated ANN
   backend.

The remediation also strengthens expansion acceptance: actual
authoritative seeds only, expected paths/edges/version resolution, both
traversal directions, `Diem→Khoan→Dieu` normalization, cycles, fan-out,
second-hop rejection, and each individual budget overflow. These dev gates
were frozen before the single sealed execution recorded above.

## Historical v1.1 temporal and graph expansion

- Database-backed temporal fixtures: 20/20 pass.
- Codex-assisted graph relation fixtures: 7/7 pass, covering the configured
  legal relations structurally. `THAY_THE` remains a technical integrity check,
  not an independent legal conclusion.
- Expansion diagnostic: 15/15 query seeds retained, zero invalid dated
  versions, zero budget overflow, and no unrestricted document fan-out.
- The diagnostic expansion uses `seed_source=phase5_exact_diagnostic` because
  ANN was not promoted. It validates traversal mechanics only.

Expansion enforces two hierarchy hops, one configured legal hop, and only the
configured `VanBan→VanBan` bridges. Every budget query requests `limit+1`;
overflow raises `EXPANSION_LIMIT` rather than truncating silently. Dated
related provisions resolve with the same date; undated ambiguity is reported
instead of selecting a presumed “latest” version.

## Historical v1.1 performance

Reference machine: Intel Core i5-14600KF, 34.1 GB RAM, NVIDIA GeForce RTX 5060
8,151 MiB, Windows 11, concurrency 1.

For 300 warm retrieval-plus-expansion executions:

| Metric | Seconds |
|---|---:|
| p50 | 0.5991 |
| p95 | 0.8034 |
| max | 0.8869 |

The p95 is below the 2-second gate. Peak process RSS was `120,643,584` bytes;
peak sampled Neo4j container memory was `2,609,192,632` bytes.

The separate 200-run CUDA query-embedding benchmark reports p50 `0.0183`
seconds, p95 `0.0315` seconds, max `0.0573` seconds, peak RSS
`2,302,676,992` bytes, and peak VRAM `1,146,924,032` bytes.

## Tests and regression

- Ruff: pass.
- Full default pytest: 145 collected, 144 passed and one opt-in Neo4j
  integration test skipped.
- Authenticated real Neo4j suite: 35/35 pass.
- `uv pip check`: pass for core, Neo4j, embedding baseline, and embedding latest
  environments.
- Phase 2 build is idempotent; dev/test/all validators pass. `THAY_THE` remains
  `INCONCLUSIVE` because it lacks power.
- Phase 3 offline builds are idempotent; dev/test/all validators pass 20/20 and
  the required hash is unchanged.
- Phase 4 live/replay content hashes match using the current generated
  Codex-assisted regression review; dev/test/all validators pass. The 165
  committed decisions were byte-for-byte identical to the regenerated
  decisions; only their stale template hash binding was refreshed.
- Phase 5 offline validation passes; exact retrieval is 15/15 and 5/5 per
  current taxonomy label; performance remains `PASS`. Validation replay is
  read-only for a finalized run and preserves the hash-locked Phase 5 manifest.
- Negative tests cover strict config/hash manifests, credentials/image,
  identifier injection, property conversion, vector shape/norm/finiteness,
  duplicate/dangling/stale DB, temporal boundaries, dedupe/tie-break,
  deterministic matrix/index construction, filter-first retrieval, cycles,
  fan-out, second-hop rejection, every individual expansion budget,
  `EXPANSION_LIMIT`, and runtime static scans.

The warm cached Phase 0–6 regression commands, including validators, Phase 4
live/replay, Phase 5 checks, two Neo4j imports/fingerprints, and 300 Phase 6
smoke runs, accumulated approximately 10.4 minutes of measured command wall
time in this session. Cold downloads and human review were excluded, matching
the gate definition; this is below the four-hour reference-machine limit.

## Decision and limitations

Phase 6 v1.2 import, index, integrity, authoritative retrieval, exact-oracle
parity, temporal, controlled expansion, reproducibility, sealed and performance
gates pass. The permitted overall decision is `TECHNICAL_PASS`.

The historical ANN-authoritative v1.1 result remains `NO_GO_PHASE_7`; v1.2 is a
new, separately hash-locked contract rather than a reinterpretation of that
failed ANN run.

No Q&A, legal-answer generation, agent, or LangGraph behavior exists. The gold
and review remain Codex-assisted and there is no independent legal sign-off.
Raw/local artefacts and the Neo4j volume are not approved for publication.
`risk-compliance.md` is absent, so this report makes no conclusion about
license, output redistribution, production, or commercial compliance.

Technical choices were checked on `2026-07-28` against the official Neo4j
documentation for vector indexes, vector values, Python Driver 6.2, and Docker
deployment:

- https://neo4j.com/docs/cypher-manual/current/indexes/semantic-indexes/vector-indexes/
- https://neo4j.com/docs/cypher-manual/5/functions/vector/
- https://neo4j.com/docs/cypher-manual/current/clauses/search/
- https://neo4j.com/docs/cypher-manual/current/values-and-types/vector/
- https://neo4j.com/docs/api/python-driver/current/
- https://neo4j.com/docs/operations-manual/current/docker/introduction/
