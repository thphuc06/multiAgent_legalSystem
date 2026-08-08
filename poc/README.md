# Local PoC — Phase 0–7 results; Phase 7.5 R4 technical component pass

Phase 0 pins the Python environment and source revisions, verifies the complete
source fingerprint, resolves the eight core documents, and prepares human-review
checkpoints. Later phases now cover deterministic parsing, relations, bounded
temporal versioning, domain tagging, exact local embedding retrieval, and a
local Neo4j import/ANN/controlled-expansion layer. The original Phase 6 ANN
gate failed; the approved remediation direction is vectorized exact-local
retrieval followed by Neo4j controlled expansion, with ANN retained only as a
shadow diagnostic. Phase 6 v1.3 is `TECHNICAL_PASS`. Phase 7 implements only a
bounded single-turn EvidencePacket/extract-selection smoke path; its dev gate
passed but its one-shot sealed gate failed. Phase 7.5 then implemented an
isolated LangGraph `retrieval_evidence` subgraph. Its first version remains an
immutable no-go after a replacement sealed score of `11/12`. The separately
frozen R4 remediation passed negative `12/12`, expanded seen `48/48`, dev r1.2
`24/24` in three fresh runs and its new one-shot sealed cohort `12/12`. The
current machine decision is `GO_NEXT_DETERMINISTIC_VERIFICATION`. General Q&A,
Legal Specialist and full multi-agent orchestration remain unimplemented and
unauthorized.

## Current result

The local Phase 0 run is `TECHNICAL_PASS`: 146 approved documents were
materialized (47 labor, 50 road-traffic, 49 land/housing), all eight core
documents and both temporal pairs are present, and an offline rerun produced
identical curation/corpus hashes.

The 600-row audit was reviewed through the same Codex-assisted workflow that
tuned the rules. Its precision/recall values are therefore diagnostic and the
independent filter-quality result remains `INCONCLUSIVE`. This does not block
using the manually reviewed corpus in Phase 1, but it does block claims that the
automatic filter generalizes to the full dataset.

Phase 1 is also `TECHNICAL_PASS`. The offline deterministic parser processed
all 146 approved documents and produced 23,714 nodes
(`VanBan=146`, `Dieu=2,708`, `Khoan=9,910`, `Diem=10,950`) plus 23,568
`THUOC` edges. All eight core documents have Articles, 109 documents are
structured, and 37 intentionally remain `VanBan`-only with
`hierarchy_status=unstructured_no_article`.

The 30-document gold is a Codex-assisted baseline freeze, not an independent
accuracy set. Its 1.0 metrics demonstrate deterministic regression and graph
integrity only. An independent legal annotation round is still required before
claiming parser precision/recall in production.

Phase 2 remediation is `TECHNICAL_PASS` on the same 146 documents. Its
governing-target audit covers all 314 legacy self-modification edges; the
materialized graph now has zero unreviewed self-modification edges. The
deterministic full build materializes 4,300 relation edges and 206 `KhaiNiem`
nodes: `SUA_DOI=75`, `BAI_BO=125`, `THAY_THE=6`, `HUONG_DAN=100`,
`DAN_CHIEU=3,747`, and `DINH_NGHIA=247`. It retains 5,135 unresolved
references outside the graph and 17 `CHUYEN_TIEP` candidates for Phase 3.
NĐ 168 Article 52 resolves all 64 materialized operative edges to NĐ 100
(`SUA_DOI=23`, `BAI_BO=41`), with no whole-document `THAY_THE`.

The relation audit contains 577 reviewed rows: at least 30 predicted positives
and 30 hard negatives for every relation where the pool supports it, 200
`DAN_CHIEU` mentions, and 100 probability-sampled sentences. All decisions are
Codex-assisted and hash-bound. The relation gold freezes 45 documents
(15/domain, 27 dev and 18 test, including all eight core documents). Therefore
the current 1.0 precision/recall values are regression metrics only.
`THAY_THE` has only two gold positives and remains `INCONCLUSIVE`; all graph
integrity, provenance, split, and offline-idempotency gates pass.

Phase 3 is `TECHNICAL_PASS`. The three hash/offset-locked support documents add
42 top-level Articles and bring the graph to 149 `VanBan`. All 10,348
`version_owner` nodes have a baseline; the graph contains 10,350 `PhienBan`,
10,350 `CO_PHIEN_BAN`, and seven reviewed `CHUYEN_TIEP` edges. Transition
edges follow the locked schema `Dieu|Khoan → VanBan|Dieu|Khoan`; their
`boundary_version_ids` and conditionally selected version remain provenance,
not graph endpoints. A beneficial-rule comparison never guesses a selected
version.

The official-source cache rejects HTTP error pages, locks content type, size
and SHA-256, and reruns fully offline with the same content hash. NetworkX
validates all six node types and nine relation types. Dev is 12/12, sealed test
is 8/8, and all is 20/20 on the bounded fixtures. Outside the locked coverage,
the evaluator returns `OUT_OF_COVERAGE`. This remains Codex-assisted technical
evidence, not independent Vietnamese-law sign-off.

Phase 3.1/4 is `TECHNICAL_PASS`. Legal/corpus-specific temporal facts were
moved out of runtime Python into schema-validated config, while Phase 3 keeps
the locked deterministic hash
`db6194a4212bd8d00b29877bf10592a8a129fcdddaca408a78ef30ba9814e097`. Domain
tagging now covers all 10,350 `PhienBan`: 503 selective Qwen candidates, 165
Codex-assisted review rows, 696 cached requests with live/replay hash match, and
zero unclassified records. On the 180-item Codex-assisted gold, macro-F1 is
1.0000, per-domain recall is 1.0000, exact label-set repeatability is 0.9944,
and 123 promoted Qwen outputs are schema-valid. Cross-domain positive power is
still `INCONCLUSIVE`; no multi-label positives were fabricated to satisfy a
metric.

Phase 5 is `TECHNICAL_PASS` after the 29/07/2026 model migration. The pinned
canonical model is
`BAAI/bge-m3@5617a9f61b028005a4858fdac845db406aefb181`; its 30-file snapshot
runs offline with `trust_remote_code=False`. Dense retrieval uses 1024-D
vectors, native model context 8192 and the matched effective Phase 5 policy of
512 tokens. Inputs remain bare NFC/LF text with no query/passage prefix and no
`truncate_dim`. All 10,350 `PhienBan` are embedded; no other node type is.
Windowing still produces 11,037 windows over 303 multi-window versions.

BGE-M3 was selected on a new Codex-assisted comparison frozen before scoring.
On dev, top-1 improved from 9/18 to 13/18 and top-5 from 16/18 to 17/18. On
the single sealed execution, top-1 improved from 9/12 to 11/12, top-5 remained
12/12, dated accuracy remained 1.0 and the sealed split was not used for
tuning. Two canonical latest-runtime full builds are byte-identical. Exact
local retrieval on the original exposed regression is 15/15 and 5/5 per
taxonomy label. Three measured CUDA runs take 2.7963, 3.0252 and 2.8440
minutes. The pinned baseline runtime passes offline CPU smoke, but its Torch
build cannot execute CUDA on the reference RTX architecture; full-corpus
cross-runtime parity is therefore recorded as `BLOCKED_ENVIRONMENT`, not
misreported as a pass.

These results are reproducibility and retrieval-conformance evidence only.
They are not an independent legal review, a generalization claim, or evidence
that Q&A is ready.

Phase 6 v1.3 is `TECHNICAL_PASS`. It preserves the pinned Neo4j Community
import/index/integrity path and replaces the failed v1.1 ANN-authoritative path
with `local_exact_vectorized` retrieval over a hash-locked little-endian
float32 matrix. Eligibility is resolved before scoring; `neo4j_exact` is the
conformance oracle and `neo4j_ann` is a non-promotable shadow diagnostic.
Neo4j remains the only graph database and expands only the authoritative Điều
seeds.

The current matrix contains 10,350 rows × 1024 columns (`42,393,600` bytes),
is C-contiguous and memory-mapped, and has SHA-256
`769fb6f07ba681c02fbbfadcbf622a885cc09d92bf030e2b48de5b7735e521a0`.
The vector index was migrated from 768 to 1024 dimensions by dropping only the
configured `idx_phienban`; node/edge identity checks passed first and the
Neo4j volume was not reset. Two imports retain database content hash
`3cb41472151cd8e375f035e500a65e8b32cb30775edc78ccba75915e4a13670e`.
Dev retrieval is 9/9. The original 15 queries are now exposed regression and
remain 15/15 with minimum parity `1.0` against Phase 5 exact and Neo4j exact.
The original Phase 6 sealed split was not reopened; fresh one-shot selection
evidence is the separate 12-query BGE-M3 comparison above.

Controlled expansion uses `seed_source=local_exact_vectorized`, retains the
correct seed/version on 15/15 queries, and passes all seven path-aware legal
relation fixtures plus cycle, fan-out, second-hop and individual budget
negative tests. All 20 temporal fixtures still pass. A 300-run dev-only warm
benchmark reports retrieval p95 `0.0096` seconds and combined
retrieval-plus-expansion p95 `0.2947` seconds. The v1.1 ANN failure remains
recorded as historical evidence; Phase 6 v1.3 does not claim ANN pass,
Q&A-readiness, current-law accuracy, or independent legal review.

Phase 7 is implemented but remains `NO_GO_PHASE_8`. Its strict path is
Question → pinned BGE-M3 query embedding → authoritative Phase 6 local exact
retrieval → controlled Neo4j expansion → EvidencePacket → `qwen3:8b`
structured extract-ID selection → deterministic verifier. Qwen cannot author
legal text or citations; it selects one pre-hashed exact extract, and the
renderer constructs the citation from the packet.

Dev passed `6/6` with citation validity, exact grounding and expected
abstention all `1.0`. The sealed split ran once and scored `5/6`: its labor
location query retrieved a different top-1 evidence owner than the frozen
target. All verifier and abstention gates still passed, but target accuracy
`0.8333` is below the required `1.0`. No post-sealed tuning is permitted.
Nine negative fixtures cover unresolved claims/extracts, hallucinated
citations, direct/indirect prompt injection, temporal gap/ambiguity, expansion
overflow, cross-domain requests and restricted formulas. This result is not
Q&A readiness or legal sign-off; see
`document/phase7-completion-report.md`.

Round 21 research did not change that status. A separately preregistered
`API_ASSISTED_SYNTHETIC_PILOT` used `deepseek-v4-flash` and short-key grade maps
over the frozen Round-20 pool. Its 42-candidate non-legal transport smoke passed,
but assessor A stopped after 44/120 valid rows when one request exhausted three
frozen schema-validation attempts. Final status is
`ANNOTATION_EXECUTION_FAILURE`; no assessor B, adjudication, qrels, final
ranking or score exists, and Round 18 remains unauthorized for implementation.
See `document/codex_explore/round-21.md`.

## Reproduce

```powershell
uv python install 3.12.13
uv sync --frozen
uv run python poc/scripts/00_environment_smoke.py
uv run python poc/scripts/01_profile_dataset.py --online-acquire
uv run python poc/scripts/01_profile_dataset.py --offline
uv run python poc/scripts/02_curate_corpus.py --stage thin
uv run python poc/scripts/02_curate_corpus.py --stage final
uv run python poc/scripts/03_parse_hierarchy.py --stage dev
uv run python poc/scripts/03_parse_hierarchy.py --stage full `
  --import-review poc/review/hierarchy_decisions.yaml
uv run python poc/scripts/04_validate_hierarchy.py --split all
uv run python poc/scripts/05_build_relations.py --stage audit
uv run python poc/scripts/05_build_relations.py --stage full `
  --import-review poc/reviews/relation_review_codex_assisted.yaml
uv run python poc/scripts/06_validate_relations.py --split dev
uv run python poc/scripts/06_validate_relations.py --split test
uv run python poc/scripts/06_validate_relations.py --split all
uv run python poc/scripts/07_build_temporal.py --stage audit `
  --write-codex-review poc/reviews/temporal_decisions.yaml
uv run python poc/scripts/07_build_temporal.py --stage full `
  --import-review poc/reviews/temporal_decisions.yaml
uv run python poc/scripts/07_build_temporal.py --stage full --offline `
  --import-review poc/reviews/temporal_decisions.yaml
uv run python poc/scripts/08_validate_temporal.py --split dev
uv run python poc/scripts/08_validate_temporal.py --split test
uv run python poc/scripts/08_validate_temporal.py --split all
uv run python poc/scripts/09_tag_domains.py --stage inventory --write-codex-gold
uv run python poc/scripts/09_tag_domains.py --stage audit `
  --write-codex-review poc/reviews/domain_tagging_codex_assisted.yaml
uv run python poc/scripts/09_tag_domains.py --stage full `
  --import-review poc/reviews/domain_tagging_codex_assisted.yaml
uv run python poc/scripts/09_tag_domains.py --stage full --replay-only `
  --import-review poc/reviews/domain_tagging_codex_assisted.yaml
uv run python poc/scripts/10_evaluate_tags.py --split dev
uv run python poc/scripts/10_evaluate_tags.py --split test
uv run python poc/scripts/10_evaluate_tags.py --split all
```

On this Windows machine, Application Control blocks `uv run`; invoke the
environment interpreters directly for execution. Create the isolated embedding
environments and sync their hash-locked dependencies with:

```powershell
uv venv --python 3.12.13 .venv-embed-baseline
uv pip sync --python .venv-embed-baseline\Scripts\python.exe `
  --require-hashes poc/locks/embed-baseline.lock
uv venv --python 3.12.13 .venv-embed-latest
uv pip sync --python .venv-embed-latest\Scripts\python.exe `
  --require-hashes poc/locks/embed-latest.lock
uv pip check --python .venv-embed-baseline\Scripts\python.exe
uv pip check --python .venv-embed-latest\Scripts\python.exe
```

Acquire the exact model commit once, then omit `--online-acquire` for every
later probe:

```powershell
.\.venv-embed-baseline\Scripts\python.exe poc\scripts\11_embedding_smoke.py `
  --runtime baseline --device cpu --online-acquire --write-token-fixture
.\.venv-embed-baseline\Scripts\python.exe poc\scripts\11_embedding_smoke.py `
  --runtime baseline --device cpu
.\.venv-embed-latest\Scripts\python.exe poc\scripts\11_embedding_smoke.py `
  --runtime latest --device cuda

.\.venv-embed-latest\Scripts\python.exe poc\scripts\12_embed_nodes.py `
  --action build --runtime latest --slot primary --device cuda
.\.venv-embed-latest\Scripts\python.exe poc\scripts\12_embed_nodes.py `
  --action build --runtime latest --slot repeat --device cuda
.\.venv-embed-latest\Scripts\python.exe poc\scripts\12_embed_nodes.py `
  --action build --runtime latest --slot perf2 --device cuda
.\.venv-embed-latest\Scripts\python.exe poc\scripts\12_embed_nodes.py `
  --action build --runtime latest --slot perf3 --device cuda

.\.venv-embed-latest\Scripts\python.exe poc\scripts\12_embed_nodes.py `
  --action promote-selected-model
.\.venv\Scripts\python.exe poc\scripts\12_embed_nodes.py --action validate
.\.venv-embed-latest\Scripts\python.exe poc\scripts\12_embed_nodes.py `
  --action performance `
  --runtime latest --performance-slots repeat perf2 perf3
```

The pinned baseline Torch runtime is kept for offline CPU conformance only:
it cannot execute CUDA on the reference RTX architecture, and its full-corpus
CPU projection is outside the accepted comparison budget. Promotion therefore
uses the already-frozen one-shot model-comparison evidence plus deterministic
latest-runtime builds; `embedding_parity.json` records the missing full
cross-runtime parity as `BLOCKED_ENVIRONMENT`.

Create the isolated Neo4j driver environment, set a local password in the
gitignored `poc/neo4j/.env`, and start the immutable local image:

```powershell
uv venv --python 3.12.13 .venv-neo4j
uv pip sync --python .venv-neo4j\Scripts\python.exe `
  --require-hashes poc/locks/neo4j.lock
uv pip check --python .venv-neo4j\Scripts\python.exe
Copy-Item poc/neo4j/.env.example poc/neo4j/.env
docker compose --env-file poc/neo4j/.env `
  -p legal-poc-neo4j -f poc/neo4j/docker-compose.poc.yml up -d
```

Load the four `NEO4J_*` connection values from that local environment file,
then run:

```powershell
.\.venv-neo4j\Scripts\python.exe poc\scripts\13_import_neo4j.py `
  --action preflight --offline
.\.venv-neo4j\Scripts\python.exe poc\scripts\13_import_neo4j.py `
  --action all --offline --rebuild-vector-index --confirm-model-migration
.\.venv-neo4j\Scripts\python.exe poc\scripts\14_smoke_neo4j.py `
  --action all --offline
.\.venv-neo4j\Scripts\python.exe poc\scripts\15_remediate_phase6.py `
  --action validate
.\.venv-neo4j\Scripts\python.exe poc\scripts\15_remediate_phase6.py `
  --action all-dev --offline
.\.venv-neo4j\Scripts\python.exe poc\scripts\15_remediate_phase6.py `
  --action benchmark --offline
.\.venv-neo4j\Scripts\python.exe poc\scripts\17_validate_embedding_migration.py `
  --offline
```

Create the isolated Phase 7 runtime from its compiled lock, load the four
`NEO4J_*` values from `poc/neo4j/.env`, then run:

```powershell
uv venv --python 3.12.13 .venv-phase7
uv pip sync poc/locks/phase7.lock `
  --require-hashes `
  --python .venv-phase7\Scripts\python.exe
uv pip check --python .venv-phase7\Scripts\python.exe
.\.venv-phase7\Scripts\pytest.exe tests\poc\test_phase7.py
.\.venv-phase7\Scripts\python.exe poc\scripts\18_phase7_smoke.py `
  --action negative
.\.venv-phase7\Scripts\python.exe poc\scripts\18_phase7_smoke.py `
  --action dev
.\.venv-phase7\Scripts\python.exe poc\scripts\18_phase7_smoke.py `
  --action sealed --confirm-sealed
.\.venv-phase7\Scripts\python.exe poc\scripts\18_phase7_smoke.py `
  --action replay --split dev
.\.venv-phase7\Scripts\python.exe poc\scripts\18_phase7_smoke.py `
  --action finalize
```

The sealed action is idempotent after its first execution and returns the
frozen report. It must not be deleted or rerun for tuning. The current frozen
sealed result is `NO_GO_PHASE_8`.

Script 14 preserves the historical v1.1 ANN-authoritative result and returns
`NO_GO_PHASE_7`. Script 15 preserves the v1.2 acceptance path. After model
migration, do not reopen its old sealed split; script 17 combines the separately
frozen one-shot model-selection evidence with exposed Phase 6 regression.
`docker compose down` keeps the named volume. Volume
reset is available only through
`13_import_neo4j.py --action reset --confirm-reset`, which validates the
Compose project and volume labels first.

The current remediation reports are separate from the immutable historical
v1.1 reports. Do not represent the v1.2 result as ANN promotion, edit the
sealed set, or rerun sealed retrieval for tuning.

The online command first performs a Hugging Face dry-run inventory. It then
downloads only the files in `config/source_files.yaml` and verifies their size,
LFS SHA-256 and Git blob identifier. All later commands use the local snapshot.

## Review workflow

1. Open `build/poc/reports/thin_slice_review.csv`.
2. For every row, change `review_status` from `pending` to `approved` or
   `rejected`; fill `reviewer`, `reviewed_at`, and `review_notes` where useful.
3. Use rejected rows and missed documents to revise the versioned
   `config/filter_rules.yaml`.
4. Regenerate the thin slice only before review starts:

   ```powershell
   uv run python poc/scripts/02_curate_corpus.py --stage thin --regenerate-review
   ```

   A reproducible YAML decision set can instead be imported with
   `--import-thin-review path/to/decisions.yaml`; the importer requires one
   valid decision for every thin-slice row.

5. Once thin-slice rules are accepted, run the final stage to create the sealed
   600-row audit and the 100–150-row final review proposal:

   ```powershell
   uv run python poc/scripts/02_curate_corpus.py --stage final --no-fail
   ```

   Reproducible audit and final decisions can be imported together:

   ```powershell
   uv run python poc/scripts/02_curate_corpus.py --stage final `
     --import-audit-review poc/review/audit_decisions.yaml `
     --import-final-review poc/review/final_corpus_decisions.yaml
   ```

The importers verify the SHA-256 of each untouched review template. The final
stage materializes Markdown and `metadata.jsonl` only for rows marked `approved`
and only after corpus-size, per-domain, core, and temporal gates pass.

Generated data and review files stay local under `data/` and `build/`. They are
gitignored. The corpus output license remains unset until the separate
`risk-compliance.md` review is complete.

## Phase 1 contract

- Raw Markdown is never reflowed. Every hierarchy span is a Unicode code-point
  interval `[start, end)` into the exact NFC source.
- Only `structure_json.sentences` is used to validate lexical spans.
  `structure_json.meta/sections` never creates hierarchy;
  `extracted_json` is diagnostic only.
- Components use `main`, `attached_01`, ... without adding a graph node type.
- Canonical IDs include `component_key`, so an attached instrument may restart
  at Article 1 without colliding with the issuing Decision.
- Quoted/amendment Articles are written to
  `embedded_provision_candidates.jsonl`, not promoted top-level.
- Ambiguous markers are abstained. The committed review YAML is hash-bound and
  conservatively rejects 1,133 such candidates while preserving the evidence.
- NetworkX validates the `MultiDiGraph` before Neo4j: only `THUOC`, no duplicate,
  orphan, cycle, multiple parent, cross-document parent, or out-of-parent span.

Generated Phase 1 outputs are under `build/poc/hierarchy/`. The frozen
Codex-assisted baseline and manifest are under `poc/gold/`.

## Phase 2 contract

- Mention detection is the union of regex and `extracted_json.statute_refs`;
  the latter is a span/article signal only, never target truth.
- Resolution order is normalized document number, allowlisted title alias,
  current document/component relative reference, then abstention. References
  outside the 146-document corpus never create placeholder nodes.
- `DAN_CHIEU` starts at the deepest real provision containing its evidence.
  Unstructured documents cannot receive fake source provisions.
- `SUA_DOI`, `BAI_BO`, `THAY_THE`, and `HUONG_DAN` start at `VanBan` while
  retaining `source_provision_id` when available. Specific relations take
  precedence over `DAN_CHIEU` for the same mention and target.
- `THAY_THE` is whole-document only; partial replacement stays a candidate or
  resolves to `SUA_DOI`/`BAI_BO`. Preamble-only guidance also stays a
  candidate.
- `KhaiNiem` IDs hash exact NFC/casefold/whitespace-normalized terms. There is
  no fuzzy merge, and every concept has an incoming `DINH_NGHIA`.
- Every edge has stable identity, endpoint/source provenance, exact evidence
  spans, `rule_version`, and `temporal_status=unverified`; temporal dates stay
  null. Semantic duplicates merge their evidence.
- Phase 2 does not create `PhienBan`, `CO_PHIEN_BAN`, or `CHUYEN_TIEP` edges.
  NetworkX validates the combined hierarchy/relation `MultiDiGraph` before any
  Neo4j work.

Generated Phase 2 outputs are under `build/poc/relations/`. Frozen relation
gold and its document-level split manifest are under `poc/gold/`; the current
Codex-assisted sampled decisions are under `poc/reviews/`.

## Phase 3 contract

- Support overlay Articles are selected by exact raw SHA-256 and reviewed
  marker offsets. Embedded quoted Articles are never promoted.
- `PhienBan` identity excludes effective dates. Intervals are half-open
  `[hieu_luc_tu, hieu_luc_den)`.
- Dates are never inferred from `issue_date`; UTS_VLC is not a temporal
  authority.
- Verified versions require official locked sources and exact local source
  segments. Unverified baselines are excluded from as-of correctness claims.
- Point-level exceptions override their owner interval. Unknown emissions
  triggers retain `external_dependency` and force abstention.
- `CHUYEN_TIEP` starts from the reviewed transition Điều/Khoản and targets a
  legal identity; required facts and effects remain edge properties.
- The evaluator is deny-by-default outside `temporal_coverage.json`.

Generated Phase 3 outputs and reports are under `build/poc/temporal/`. The
review decisions and frozen fixture manifest are under `poc/reviews/` and
`poc/gold/`.

## Phase 4 contract

- Valid labels come from `poc/config/domain_taxonomy.yaml`; runtime Python does
  not know that the current taxonomy has exactly three domains.
- Every `PhienBan` inherits labels from its owner first. Qwen is called only for
  missing/multiple labels, source-owner mismatch, rule-signal disagreement,
  cross-domain neighborhood signals, and stable probability audit samples.
- Qwen runs through local Ollama `qwen3:8b` with digest
  `500a1f067a9f...`, `Q4_K_M`, context 40960, no adapter, JSON Schema output,
  `temperature=0`, `top_k=1`, and request/response cache by SHA-256.
- Long text is windowed without truncation. The final labels are a union with
  provenance; disagreement or invalid output goes to review or falls back to
  inherited labels.
- Qwen may auto-accept only when its valid prediction equals the inherited set.
  It may not remove reviewed inherited labels without review.
- Phase 4 does not create embeddings, Neo4j indexes, Q&A behavior, LoRA, or a
  legal sign-off. It only makes domain tagging reproducible and extensible.

Generated Phase 4 outputs and reports are under `build/poc/tagging/`. The
review decisions and frozen gold manifest are under `poc/reviews/` and
`poc/gold/`; the concise report is also mirrored to
`document/phase4-completion-report.md`.

## Phase 5 contract

- The current canonical model is
  `BAAI/bge-m3@5617a9f61b028005a4858fdac845db406aefb181`, dense 1024-D,
  native context 8192 and effective policy 512 tokens. The former HaLong
  contract is retained at
  `poc/config/embedding_baseline_halong_2026-07-28.yaml` as historical
  comparison evidence, not as the runtime default.
- The embedding contract comes from
  `poc/config/embedding_text_policy.yaml`; model revision, Phase 3 hash,
  dimension, token limit, windowing, retrieval filters, and gates are not
  corpus-specific Python literals.
- Inputs are bare NFC/LF source text with original casing. No metadata,
  lowercase conversion, `query:`/`passage:` prefix, `truncate_dim`, or silent
  truncation is allowed.
- Text over 512 tokens is split paragraph → sentence → token with 64-token
  overlap. Windows are normalized before `window_mean_v1` pooling and the
  pooled vector is normalized again; full source text and window offsets remain
  available.
- Exact cosine retrieval scores the broad candidate set before dynamic taxonomy
  filtering. Dated queries accept only `verified` half-open intervals; undated
  queries may use `unverified` versions but exclude `never_effective`.
  `Khoan`/`PhienBan` results are mapped to `Dieu`, deduplicated by maximum
  score, then ordered with a stable-ID tie-break.
- The retrieval gold has 15 Codex-assisted queries (9 dev, 6 sealed test).
  This is a technical regression set, not independent legal ground truth.
- Generated outputs are under `build/poc/embedding/`,
  `build/poc/manifests/`, `build/poc/reports/`, and
  `build/poc/nodes.embedded.jsonl`. The concise report is
  `document/phase5-completion-report.md`.
- Phase 5 creates no Neo4j index, Cypher smoke query, Q&A behavior, agent, or
  LangGraph workflow. A remediated Phase 6 pass is necessary but not sufficient
  for any future Q&A-readiness claim; Q&A/import smoke belongs to a later phase.

## Phase 6 contract and remediation direction

- The completed import contract remains pinned to Neo4j Community `5.26.28`,
  the immutable image digest in `poc/config/neo4j_import.yaml`, six graph node
  types, nine relation types, exact constraints, one `idx_phienban`, native
  dates, idempotent import and a canonical database content hash.
- The original `db.index.vector.queryNodes()` path postfilters domain and
  temporal eligibility. Its dev sweep failed, no candidate was promoted and
  the sealed ANN test was not run. That historical result remains
  `NO_GO_PHASE_7`.
- Remediation must build a deterministic, hash-locked, C-contiguous float32
  matrix and stable ID index from the already promoted Phase 5 vectors. The
  matrix is a local artefact, not a new vector database or service.
- Retrieval resolves dynamic domain and temporal eligibility before vectorized
  exact cosine scoring, maps owners to `Dieu`, deduplicates by maximum score and
  uses the existing stable-ID tie-break.
- Backend roles are explicit:
  `local_exact_vectorized=authoritative`,
  `neo4j_exact=conformance_oracle`,
  `neo4j_ann=shadow_diagnostic`.
  Shadow ANN cannot alter results or act as a silent fallback.
- Exact retrieval must have config-driven scale and latency limits. Exceeding a
  validated limit returns `RETRIEVAL_SCALE_LIMIT`; it does not silently
  over-fetch most of the Neo4j index.
- Acceptance expansion must consume authoritative retrieval hits. The current
  `phase5_exact_diagnostic` fallback remains diagnostic only and cannot pass the
  remediated gate.
- Graph fixtures must assert expected paths/edges and version resolution,
  traversal in both directions, `Diem→Khoan→Dieu` normalization, cycles,
  unrestricted document fan-out rejection, second legal-hop rejection, and
  every configured budget overflow.
- Remediation tuning uses only the nine dev queries. After code, config,
  matrix/metadata manifest and expansion fixtures are frozen, the six sealed
  queries may run once. Only then may Phase 6 be reconsidered for
  `TECHNICAL_PASS`.
- No part of this contract adds Q&A, legal-answer generation, agents,
  LangGraph, legal sign-off, publication approval or a license conclusion.

## Phase 7.5 contract and result

Phase 7.5 extracted one reusable `retrieval_evidence` subagent before any
multi-agent orchestration:

- input is a question plus harness-supplied domain and `as_of_date`;
- the first attempt always runs the original query;
- at most three attempts/two rewrites may call the existing Phase 6 local exact
  retrieval and Neo4j controlled expansion;
- Qwen may choose only actions, rewrite text and IDs from the current
  observation;
- deterministic code commits a Phase 7 EvidencePacket or typed abstention;
- the subagent cannot emit a LegalOpinion, citation text or final answer;
- all 12 Phase 7 cases are seen regression data for this new phase;
- promotion used a new disjoint sealed set executed exactly once.

The first replacement sealed set failed one case where raw retrieval and the
Phase 7 path chose the correct rank-one land provision but the agent promoted
rank two. That consumed result remains `NO_GO_AGENT_COMPOSITION` and was not
retried or tuned.

R4 introduced a general deterministic selection policy, a planner-promotion
guard and auditable reason-code canonicalization. It contains no gold target
IDs, and tests scan runtime source for target leakage. The new r1.2 dev cohort
and new sealed cohort were frozen with the runtime; R4 then passed all gates,
including one-shot sealed `12/12` and deterministic replay. Only the next
deterministic Verification composition is authorized.

Run the isolated harness from a shell that has loaded `poc/neo4j/.env`:

```powershell
.\.venv\Scripts\python.exe `
  poc\scripts\19_phase7_5_retrieval_agent.py --action validate
```

The design and stop rules are in
`document/phase7_5-retrieval-evidence-subagent-plan.md`; implementation,
metrics, latency, freeze/sealed hashes and the only allowed next composition
are in `document/phase7_5-completion-report.md`.

## Phase 15 single-domain final-answer composition

Phase 15.0 adds the missing terminal composition for the currently implemented
`lao_dong` specialist without changing retrieval:

```text
Phase 9–13 intake/sufficiency
  → specialist_lao_dong + Phase 7.6 verified evidence
  → LegalOpinion
  → single-domain Aggregator pass-through
  → final structural Verifier
  → deterministic five-section Communicator
```

The capture adapter retains the exact retrieval and verification run used by
the specialist. The final verifier rejects mismatched run IDs, missing or
unknown evidence, owner/citation drift, altered hashes, and any aggregate that
changes the specialist content. The Communicator cannot repair a failed result;
it emits a safe failure instead.

Primary files:

- `poc/src/legal_poc/phase15_models.py`
- `poc/src/legal_poc/phase15_runtime.py`
- `poc/src/legal_poc/phase15_compatibility.py`
- `poc/src/legal_poc/intake_graph_phase15.py`
- `poc/config/phase15_current_snapshot_compatibility.yaml`
- `tests/poc/test_phase15_compatibility.py`
- `tests/poc/test_phase15_composition.py`
- `document/phase15-single-domain-final-answer-composition-plan.md`
- `document/phase15-current-snapshot-compatibility-contract.md`

Run the focused non-live suite:

```powershell
uv run pytest -q tests/poc/test_phase15_composition.py `
  tests/poc/test_phase15_compatibility.py `
  tests/poc/test_intake_graph_phase13.py `
  tests/poc/test_specialist_engine.py
```

This phase establishes only a technical single-domain composition signal. It
does not validate legal correctness. `risk-compliance.md` is still absent, so
the runtime marks its notice as a POC placeholder rather than an approved legal
disclaimer. Round 18 retrieval was integrated later as an opt-in experimental
profile in Phase 15.1; baseline retrieval remains the default. Until another
specialist exists, the debug UI stops explicitly on a non-labor triage result
instead of silently routing it to `specialist_lao_dong`.

The first live attempt on 2026-08-08 confirmed Neo4j Bolt and Ollama/Qwen were
available, then correctly stopped because the frozen Phase 7.5 input contract
references a different snapshot. After explicit authorization, Phase 15 gained
an additive `NON_SEALED_POC_ONLY` compatibility runtime. It preserves the
pinned R2 retrieval behavior, substitutes only a hash-pinned current input
contract, forces cache bypass, and does not edit any frozen constructor or
sealed artifact.

A subsequent live run completed triage through Communicator. The labor
specialist returned `EVIDENCE_ABSTAIN`; therefore the five-section final answer
was a safe refusal. This proves live fail-closed orchestration, not successful
retrieval grounding or legal correctness. See the compatibility contract for
the exact profile and live stack IDs.

### Phase 15.1 opt-in Round 18 retrieval

Phase 15.1 adds an experimental retrieval selector without replacing baseline:

- `baseline_r2` — default;
- `round18_experimental` — full Round 10/15/16 candidate path followed by the
  Round-18 body-ColBERT + title-ColBERT + positive-title-BM25 verifier.

The experimental profile encodes one query, up to ten bodies, and up to ten
titles on demand using the existing BGE-M3 backbone and pinned ColBERT head. It
does not create a full-corpus token cache. Both profiles require cache bypass.

Primary additions:

- `poc/src/legal_poc/phase15_round18.py`
- `poc/config/phase15_1_round18_on_demand.yaml`
- `poc/config/phase15_1_round18_implementation_manifest.json`
- `tests/poc/test_phase15_round18.py`
- `document/phase15-1-round18-experimental-integration-plan.md`
- `document/phase15-1-round18-experimental-integration-report.md`

The focused total is `78/78 passed`. A live Neo4j + Ollama run completed the
whole graph with the Round-18 profile and preserved the top-five set. The
question triggered the frozen authority identity guard, so no swap occurred and
the specialist still returned `EVIDENCE_ABSTAIN`. Engineering status is
`EXPERIMENTAL_E2E_READY`, not a retrieval-quality or legal-validation pass.

### Phase 15.2a evidence-readiness diagnostic

Phase 15.2a keeps the proposal's multi-domain Phase 15.2 pending and diagnoses
the single-domain abstention without changing retrieval. A frozen redacted
serializer compared baseline and Round 18 exactly once each. Both retrieved
five hits and expanded the graph, but Phase 7 found respectively 18 and 22
temporal ambiguities, built zero candidates, and returned
`TEMPORAL_AMBIGUITY`. The retrieval planner, specialist relevance grader, and
specialist conclude model were never called.

The diagnostic suite brings the focused total to `87/87 passed`. Outcome is
`DIAGNOSTIC_COMPLETE`; remediation is `PROTOCOL_CHANGE_REQUIRED`. A new
temporal graph audit must separate seed-owner gaps/overlaps from support-owner
ambiguities before any data repair or change to the packet-level temporal gate.
See `document/phase15-2a-evidence-readiness-diagnostic-{plan,report}.md`.

### Phase 15.2b temporal date adapter fix

The follow-up audit found that Neo4j effective dates are native `DATE`, while
`Phase6RetrievalTools.expand` forwarded the retrieval-agent ISO string to the
`date | None` graph API. Phase 15.2b now parses that string at the adapter
boundary. Genuine `unverified` rows are still excluded from dated resolution.

The new adapter tests pass `3/3`; the focused retrieval-to-Phase-15 suite passes
`169/169`. One independent direct-expansion total-budget fixture remains
failing and is recorded in the report. In the single frozen live baseline run,
temporal ambiguities dropped from 18 to zero, retrieval became
`EVIDENCE_READY`, verification became `VERIFIED`, the specialist returned
`ANSWERED`, and the five-section Communicator returned `ANSWER`. Status is
`TECHNICAL_PASS_FOR_TEMPORAL_DATE_ADAPTER`, not legal or retrieval-quality
validation. See `document/phase15-2b-temporal-date-adapter-fix-{plan,report}.md`.

### Run the current local UI

Use a normal project environment named `.venv` for the current UI. The historical
`.venv-phase7-5` directory is not required by name; it was only the local
exploration environment retained as a fallback.

From the repository root:

```powershell
uv python install 3.12.13
uv venv --python 3.12.13 .venv
uv pip sync poc\locks\phase7_5.lock `
  --require-hashes `
  --python .venv\Scripts\python.exe
uv pip install --python .venv\Scripts\python.exe streamlit==1.59.1
uv pip check --python .venv\Scripts\python.exe
```

Then start the app:

```powershell
$env:PYTHONPATH = "poc/src"
.\.venv\Scripts\python.exe -m streamlit run poc\scripts\debug_ui.py
```

The app loads `.env` and `poc/neo4j/.env` locally. Those files remain ignored
and must never be committed. Neo4j and Ollama must be running before submitting
a live case. The UI is an end-to-end POC studio; an `ANSWER` demonstrates the
technical pipeline, not validated legal advice.
