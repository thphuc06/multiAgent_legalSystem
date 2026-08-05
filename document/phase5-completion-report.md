# Phase 5 completion report

Date: `2026-07-29`

Status: `TECHNICAL_PASS`

Independent legal sign-off: `false`

Phase 6 / Neo4j migration: `TECHNICAL_PASS`

## Current canonical migration — 29/07/2026

Phase 5 now uses
`BAAI/bge-m3@5617a9f61b028005a4858fdac845db406aefb181` as the canonical
dense embedding model. The 28/07/2026 HaLong result below remains immutable
historical baseline evidence; it is no longer the runtime default.

The current contract is 1024 dimensions, native model context 8192 and
effective policy 512 tokens including special tokens. Text remains bare
NFC/LF, original case, without metadata, `query:`/`passage:` prefix,
`truncate_dim` or remote code. The pinned 30-file snapshot content hash is
`1637162046b3e20b78f8c5002b1740ee22f12bd4c104950a8b22bcfb69045cb7`.

Model selection used 30 new Codex-assisted paraphrases frozen before either
model was scored: 18 dev and 12 one-shot sealed, balanced across the current
taxonomy. Results:

| Split / metric | HaLong | BGE-M3 |
|---|---:|---:|
| Dev top-1 | 9/18 | 13/18 |
| Dev top-5 | 16/18 | 17/18 |
| Sealed top-1 | 9/12 | 11/12 |
| Sealed top-5 | 12/12 | 12/12 |
| BGE-M3 dated accuracy | — | 1.0 |

The sealed split ran once and was not used for tuning. BGE-M3's MRR@5 delta
was `+0.1712962963` on dev and `+0.1180555556` on sealed. Two canonical
latest-runtime full builds are byte-identical with deterministic hash
`41fa8e94e9aea8512e608213b9036f89229d28642dfc8a1bbd4326a935bf5a2a`.
The promoted node artefact hash is
`51b93e8893209c7b005d9a2593b93fce9c2c27eef9a54b1141d94381e8f11cb1`.
Original exposed retrieval regression is 15/15, 5/5 per taxonomy label, with
zero dated-version failures.

Three measured CUDA full-corpus runs took `2.7963`, `3.0252` and `2.8440`
minutes; peak VRAM was `2,407,216,640` bytes. The baseline environment passes
offline CPU model conformance. Its pinned Torch 2.3.1 cannot execute CUDA on
the reference RTX architecture, while projected CPU full-corpus execution
exceeds the practical comparison budget. Full-corpus cross-runtime parity is
therefore explicitly `BLOCKED_ENVIRONMENT`; it is not claimed as passed.

Machine evidence is under
`build/poc/embedding_candidates/baai__bge_m3/`,
`build/poc/embedding/`, and `build/poc/reports/embedding_*.json`.

## Historical Phase 5 result — 28/07/2026

## Scope completed

Phase 5 builds deterministic local embeddings and exact cosine retrieval before
any Neo4j work. It adds:

- strict config for the model, bare-text policy, windowing, temporal/domain
  filtering, parity, retrieval, and performance gates;
- independent baseline/latest Python environments and hash-locked dependency
  files;
- one pinned local model snapshot with offline verification;
- embeddings only on `PhienBan`, plus full window metadata and manifests;
- 15 Codex-assisted retrieval queries: 9 dev and 6 sealed test, 5 per current
  taxonomy label;
- exact local retrieval with dynamic domain filtering, half-open temporal
  filtering, Điều-level deduplication, and stable tie-breaking;
- model smoke, full build, comparison/promotion, validation, retrieval, and
  performance CLI actions.

No Neo4j instance, vector index, Cypher smoke query, Q&A behavior, agent, LoRA,
or LangGraph workflow was created.

## Locked contracts

- Model:
  `contextboxai/halong_embedding@b57776031035f70ed2030d2e35ecc533eb0f8f71`
- Historical alias recorded only as provenance: `hiieu/halong_embedding`
- Dimension: `768`
- Maximum input: `512` tokenizer tokens including special tokens
- Input: bare NFC/LF text, original casing, no metadata and no
  `query:`/`passage:` prefix
- `trust_remote_code=False`
- `truncate_dim=None`
- Pooling: normalize each window, mean, normalize again as `window_mean_v1`
- Long-text split: paragraph → sentence → token fallback, overlap `64` tokens
- Required Phase 3 hash:
  `db6194a4212bd8d00b29877bf10592a8a129fcdddaca408a78ef30ba9814e097`

The 11-file model inventory records local SHA-256, remote blob identifier, and
LFS SHA-256/size where available. Offline validation now checks the complete
snapshot content hash, including non-LFS files.

## Runtime conformance

| Runtime | sentence-transformers | Transformers | Torch | NumPy | Device |
|---|---:|---:|---:|---:|---|
| baseline | 3.0.1 | 4.41.2 | 2.3.1 | 1.26.4 | CPU |
| latest | 5.6.1 | 5.14.1 | 2.13.0+cu130 | 2.5.1 | CUDA |

Both environments use Python `3.12.13`; `uv pip check` passes for both. Runtime
assertions pass for dimension, maximum length, fast tokenizer, empty effective
prompts, no default prompt, no truncation dimension, and no remote code.
Boundary fixtures accept 511 and 512 tokens and reject direct encode at 513
tokens before model execution.

## Embedding artefacts

| Metric | Result |
|---|---:|
| Total nodes preserved | 34,315 |
| Embedded `PhienBan` | 10,350 |
| Embeddings on other node types | 0 |
| Windows | 11,037 |
| Multi-window versions | 303 |
| Maximum window tokens | 512 |
| Non-finite vectors | 0 |
| Vector norm outside `[0.999, 1.001]` | 0 |

Important hashes:

- model manifest:
  `6f05e700a7550ee5c2deb5cb3a85766dce28e356325e32b5551ba9b447b30e59`
- token boundary fixture:
  `b5fdb4f526fec1a072582b5d02669be568d05588cc9de4121a71536137c325f9`
- promoted `nodes.embedded.jsonl`:
  `fcbb28549093e53c3ea116113018c6f1729bdddc551f6266f205e815e5b3874f`
- promoted window metadata:
  `a7697254ee34160877a84acf0eed3dbfa48c783347e35e91eb3ec136a165dd37`

Strict JSON rejects NaN/Infinity, preserves exactly 768 float32 elements on
round-trip, and uses deterministic row/key ordering.

## Reproducibility and parity

The baseline primary/repeat processes both produced:

`f72a4741ac7b20b13c5676596ec5bf5745981bc885de0af9f2d8ffeb62d502e8`

The latest primary/repeat and all measured performance processes produced:

`1e286815c95c66d224e56b2f677110f6fa821f25858154a00a10de85a82570b4`

Latest versus baseline full-corpus parity:

| Metric | Gate | Result |
|---|---:|---:|
| Mean cosine | ≥0.9999 | 1.0000000422991415 |
| Minimum cosine | ≥0.9990 | 0.9999998211860657 |
| p01 cosine | report | 0.9999999403953552 |
| Median cosine | report | 1.0 |
| Top-5 set overlap | ≥0.90 | 1.0 |

Parity status is `PASS`; the latest runtime is promoted. For a temporally
filtered candidate pool smaller than five, overlap uses the actual larger
returned-set size as denominator rather than penalizing missing ineligible
candidates.

## Exact retrieval

Retrieval scores the broad local vector set before applying dynamic taxonomy
and temporal rules. Dated queries accept only `verified` versions active in
`[hieu_luc_tu, hieu_luc_den)`; undated queries may accept `unverified` versions
but exclude `never_effective`. `Khoan`/`PhienBan` candidates map to `Dieu`,
deduplicate by maximum score, and use a stable-ID tie-break.

| Gate | Required | Result |
|---|---:|---:|
| Expected Điều in top-5 | ≥12/15 | 15/15 |
| Per-domain hits | ≥4/5 | 5/5 for every current label |
| Dated expected `PhienBan` | all | all; 0 failures |
| Sealed test used for tuning | false | false |

The gold and review remain Codex-assisted. Recall `1.0` is a bounded regression
result on 15 fixtures, not evidence of retrieval generalization or independent
legal accuracy.

## Performance

Reference machine:

- Windows 11, Intel Core i5-14600KF, 14 physical / 20 logical processors
- 34,137,874,432 bytes RAM
- NVIDIA GeForce RTX 5060, 8,151 MiB, driver 596.49
- latest runtime, CUDA, batch size 32, four CPU threads

After one warm-up, the three full measured runs synchronized CUDA:

| Run | Minutes |
|---|---:|
| repeat | 1.0803045 |
| perf2 | 1.2714719 |
| perf3 | 1.2416629 |

Maximum time is `1.2714719` minutes against the `60` minute gate. Peak measured
RSS is `2,876,657,664` bytes and peak measured VRAM is `1,758,864,896` bytes.
Performance status is `PASS`.

## Regression and negative tests

- Ruff: pass.
- Full pytest suite: `97 passed`.
- Invalid revision, 767 dimensions, max-token drift, prefixes,
  `truncate_dim`, and remote code: rejected.
- 511/512/513 boundaries, CRLF/NFC, paragraphs, sentences, token fallback,
  coverage, offsets, and overlap: covered.
- Wrong shape, zero norm, bad norm, NaN/Infinity, and strict float32 JSON:
  rejected.
- Stale retrieval gold/config/taxonomy manifest and modified offline model
  snapshot: rejected.
- Temporal/domain filtering, expired-nearest adversarial behavior,
  `never_effective`, Điều deduplication, and stable tie-break: covered.
- Runtime Python scan contains no locked model/Phase 3 hash or current
  corpus-count literals.
- Phase 2 validators pass; `THAY_THE` remains `INCONCLUSIVE` because it lacks
  statistical power.
- Phase 3 validators pass 20/20 and the required deterministic hash is
  unchanged.
- Phase 4 validators pass with macro-F1 `1.0`; live/replay content hash matches
  and cross-domain positives remain `INCONCLUSIVE`.
- Phase 2 and Phase 3 offline reruns are idempotent.

## Decision and limitations

Functional, retrieval, reproducibility, and approved-hardware performance gates
all pass, so Phase 5 receives `TECHNICAL_PASS`. Phase 6 is not blocked by a
Phase 5 technical gate.

Phase 6 was implemented after this report and is documented separately in
`document/phase6-completion-report.md`. Its import, index, temporal and
controlled-expansion checks passed, but its original Neo4j 5.26 ANN gate
failed, so the downstream status remains `NO_GO_PHASE_7`.

The approved remediation direction does not alter this Phase 5 result or its
locked embeddings: a vectorized exact-local backend will reuse the promoted
float32 vectors as the authoritative retrieval path, Neo4j will remain the
graph-expansion store, and ANN will remain a shadow diagnostic. That
remediation is not part of this historical completion report and must obtain
its own manifest, dev results, single sealed evaluation, and performance
report before Phase 6 status can change.

Raw/local data and generated embedding artefacts are not approved for
publication. `risk-compliance.md` is still absent, so this report makes no
conclusion about output redistribution, production, or commercial compliance.
