# Phase 3 lao_dong temporal coverage + full-pipeline re-seal — completion report

Date: `2026-08-07`

Status: `TECHNICAL_PASS` (Phase 3), sealed results Phase 4-14.5 preserved
unchanged and re-validated for reproducibility, one real bug still open (see
§6)

Independent legal sign-off: `false`

## 1. What this covers

This session (continuing prior work already recorded in earlier commits)
had two goals:

1. **WP0-WP3** (already landed before this session's visible transcript,
   commit `0794fa1`): give Bo luat Lao dong 45/2019/QH14 (`139264`) real
   temporal coverage — `hieu_luc_tu`/`hieu_luc_den`/`temporal_status` on
   specific Dieu/Khoan owners — instead of leaving the whole document
   `unverified`, so a dated lao_dong question has a chance of returning
   `ANSWERED` instead of unconditionally abstaining.
2. **WP4**: re-validate every downstream phase (4 through 14.5) still
   reproduces cleanly against the resulting 152-document corpus, without
   reopening any already-sealed one-shot result.
3. **WP5** (this report): live-verify the actual end-to-end behavior, and
   record what was found — including two real bugs fixed, and one real bug
   found but deliberately left unfixed pending its own review cycle.

## 2. Phase 6 bugs found and fixed (commits `a159be4`, `1072d79`)

Both were found by direct empirical diagnosis (raw Neo4j queries, direct
Python calls to the retrieval/expansion functions), not by inspection alone,
per the project's verification-over-assumption rule.

### 2.1 `_temporal_eligible()` missing a positive status check

`poc/src/legal_poc/retrieval.py::LocalExactRetriever._temporal_eligible()`
only *excluded* statuses in `undated_excluded_statuses` for dated
(`as_of_date` not `None`) queries, instead of requiring
`status == dated_required_status` the way the Neo4j exact-oracle Cypher
already did. Consequence: `PhienBan` rows with `temporal_status="unverified"`
and no `hieu_luc_tu` leaked into the candidate pool for dated queries and
occasionally outranked the correct, properly-dated candidate. Root-caused by
comparing `LocalExactRetriever` output against a live Neo4j
`vector.similarity.cosine()` oracle call; the oracle/local score gap
initially looked suspicious but turned out to be Neo4j's own
`(cosine+1)/2` normalization (confirmed against the public Neo4j
documentation via web search), not a bug — the real defect was the wrong
candidates ranking at all.

Fixed to mirror the oracle exactly: require `status == dated_required_status`,
`hieu_luc_tu` present and `<= as_of_date`, and `hieu_luc_den` absent or
`> as_of_date`.

### 2.2 `expand()`'s per-owner gap detection was too broad, then too narrow, then correct

- **Original code** (pre-session): `is_seed_related` only matched a gap
  owner against the seed's own `dieu_id` by substring, missing gaps on
  provisions reached only via a relation edge (e.g. a `DAN_CHIEU` target
  outside the seed's own hierarchy).
- **First fix**: widened `is_seed_related` to also count every node
  reached via `expansion.paths`. This fixed the `structural_dan_chieu`
  graph-smoke fixture, but a live WP5 test (a dated lao_dong specialist
  query) showed it was **too broad**: it counted `DAN_CHIEU` edges
  originating from *any* Khoan under the seed's Dieu, not just the Khoan
  actually being cited, pulling in unrelated gaps from sibling clauses.
- **Final fix**: narrowed the path-based check to only count a path as
  seed-related when its via-node (resolved through `point_owners` for a
  `Diem` target) is one of the current seed hits' own `owner_id` — not any
  descendant of the seed's `Dieu`.

Verified against both real cases: `structural_dan_chieu` still finds its
`49:3` gap (15 entries after narrowing, down from a spurious 20), and a
`Dieu 34 Khoan 1` dated query dropped from 11 irrelevant cross-Dieu gaps to
5 gaps that are all genuinely cited by `34:1`'s own text.

Phase 6 was re-run through `all-dev` (7/7 gates `PASS`) after each fix. The
already-sealed split (`sealed_report.json`, `TECHNICAL_PASS`, `15/15`,
executed once) was **not** rerun — `retrieve()`/`retrieve_exact()` never
call `expand()`, so it was unaffected by either fix.

## 3. WP4: Phase 4-14.5 hash-cascade re-validation

Every phase from Phase 6 through Phase 14.5 was re-run in its `validate`
(or equivalent read-only) mode against the corpus/Phase-6 state above.
Commits `c161a63` through `347eb3f` fix the resulting stale
`input_contract` hash pins (a recurring, expected pattern throughout this
project: config A's file changes, config B pins A's old hash, B's own
manifest pins B's old hash, and so on down the chain). No phase's own
sealed/frozen result was reopened; only pointer hashes were refreshed and
each phase's own tests were re-run (see individual commit messages for
counts).

Two noteworthy discoveries during that sweep:

- Phase 12's own `dev_freeze.json` had a stale `pyproject.toml`/`uv.lock`
  pin dating to well before this session, unrelated to any of today's
  edits — fixed by refreshing the frozen snapshot to the current,
  git-clean file content.
- Phase 7.8's `--action compatibility` check (re-running Phase 7.7's own
  42 fixtures against the current runtime) found two real, reproducible
  divergences from Phase 7.7's original frozen behavior:
  - `sealed_manager_contract_requirement`: a genuinely close retrieval
    race (0.6656 vs 0.6644, a 0.18% margin) between the correct general
    provision (`139264:13:2`) and a remedial-measures clause in
    `nghi_dinh_28_2020` — one of the six documents added to the corpus
    this session. A real corpus-growth tradeoff, not a bug.
  - `dev_du_dismissal_illness`: retrieval itself is clean (correct
    top-1, `139264:36:1`, with a ~4% score margin) but the specialist's
    own relevance grader rejects it (`LAC_DE`) consistently across three
    independent cache-bypassed runs (ruling out non-determinism). Likely
    explanation: the question is phrased as a *negative* condition ("in
    what cases is termination **not** allowed") while `36:1` states the
    *positive* right to terminate — a polarity confusion BGE-M3 cannot
    resolve from vocabulary overlap alone, and the grader may be
    correctly catching it. Neither traced to any of today's code changes
    (both fixtures use `as_of_date: null`, a code path neither Phase 6
    fix touches).

## 4. Live verification: what actually happens for a dated lao_dong question today

Direct `SpecialistRuntime.invoke()` calls (real Neo4j, real BGE-M3, real
`qwen3:8b`, `cache_mode="bypass"`) against the corpus's temporally-covered
provisions found:

- Retrieval and expansion are correct and precise (post-§2.2 fix) for
  every tested Dieu.
- `build_evidence_packet` (Phase 7, frozen) abstains on **any** non-empty
  `temporal_ambiguities`, with no distinction between a gap in the cited
  provision and a gap in a merely-related one.
- Every one of the seven Dieu that received WP0-WP3 temporal coverage
  (`34`, `46`, `125`, `63`, `51`, `9`, `56`) has **more than one** Khoan,
  and WP0-WP3 only covered specific Khoan, not entire Dieu — so a dated
  query almost always trips at least one sibling-Khoan gap.

### 4.1 Follow-up: Dieu 9 given full coverage (commit `8d5045b`)

`Dieu 9` (viec lam / employment) has exactly two Khoan; `9:1` already had
coverage from WP0-WP3, and this session added `9:2` (same law, same
effective date, no amendment/repeal edge targets it — verified directly
against Neo4j). This makes Dieu 9 the corpus's first fully-covered
multi-Khoan Dieu, with zero internal temporal gaps confirmed by a direct
`expand()` call.

### 4.2 A second, real, unfixed bug found

An informal, unofficial cascade (Phase 3's new hash pushed through Phase
6/7/7.5/7.6/7.7's pointer hashes, plus a direct, temporary Neo4j property
patch for `9:2` — none of this went through any phase's actual sealed
protocol) was built specifically to prove the mechanism live end-to-end.
The result was still `ABSTAIN`, tracing to a **separate, real, previously
unknown bug**:

`poc/src/legal_poc/retrieval_agent.py`, the per-candidate `EvidencePacket`
construction loop (`~line 848`): `hit_expansion = expansion if hit in
expanded_hits else self.tools.expand([hit], ...)` reuses a single
**batch** expansion (computed once, jointly, for all top-`k` retrieval
hits) for every candidate that was part of that batch, instead of each
candidate getting its own individually-scoped `expand()` call. For the
Dieu-9 test query, the top-5 retrieval hits spanned five different Dieu
(9, 10, 13, 30, 117); only Dieu 9 has temporal coverage, so the shared
batch expansion's `temporal_ambiguities` list is polluted with gaps from
the other four uncovered Dieu, and `build_evidence_packet` rejects the
*entire* attempt — including the Dieu-9 candidate, whose own individual
expansion is provably gap-free.

This is the same class of defect already documented and fixed once before
in this codebase (`phase7_5_r2_manifest.json`'s `incident_2_2026-08-05`,
in `_commit_packet`), but in a different call site that the earlier fix
did not cover. **Left unfixed** in this session, per explicit user
decision, given the size of the change (touches Phase 7.5's core
candidate-construction path, which would need its own
dev/negative/stability/sealed re-run to close out properly) relative to
the time already spent this session.

### 4.3 State left after verification

The informal demo cascade (Neo4j property patch, local
`metadata.jsonl`/`retrieval_manifest.json` patches, and every downstream
config hash pin touched only to make that demo loadable) was **fully
reverted** — `git checkout --` on the eight touched tracked files, and a
direct Neo4j `SET` reverting `9:2`'s `PhienBan` properties back to
`unverified`/`null` — specifically so the committed and live state stays
consistent with what is actually sealed. Only the legitimate Phase 3
rebuild (`temporal_rules.yaml`, its build outputs, and the two
auto-generated report/manifest files) was kept and committed (`8d5045b`).

`build/poc/retrieval/metadata.jsonl` and `retrieval_manifest.json` are
untracked local build cache; they were left in a state one write behind
the reverted config pins. This is safe: `LocalExactRetriever`'s own hash
validation will refuse to load them until a real rebuild happens, exactly
as designed — no silent staleness is possible.

## 5. Current corpus/pipeline status

- Phase 3: `TECHNICAL_PASS`, `deterministic_output_hash =
  83ecc66b669cbe8267a2200c490daab8ba22fa50c40e72ac56241ff4be362f4f`,
  32/32 fixtures across all three domain pairs.
- Phase 6: `TECHNICAL_PASS` (dev `all-dev` 7/7, sealed `15/15` executed
  once, benchmark `PASS`, finalize 11/11 gates) — **against the
  pre-Dieu-9-Khoan-2 Phase 3 hash**; the `8d5045b` coverage addition has
  not yet been cascaded through Phase 6+ (see §4.3).
- Phase 7 through 14.5: re-validated for reproducibility against the
  152-document corpus and the §2 Phase 6 fixes; every phase's own
  historical sealed/frozen decision (all `GO_NEXT_*`/`TECHNICAL_PASS`)
  remains untouched.

## 6. What is still open

1. **The retrieval_agent.py shared-expansion bug (§4.2)** — a real,
   reproducible defect affecting any multi-candidate query where not
   every candidate's Dieu has full temporal coverage. Needs its own fix
   plus a proper Phase 7.5 dev/negative/stability/sealed re-run.
2. **The Dieu-9-Khoan-2 coverage addition (§4.1) has not been cascaded**
   through Phase 6-14.5's sealed protocols. It is committed at the Phase
   3 level only.
3. **Broader temporal coverage.** WP0-WP3's Khoan-level (not Dieu-level)
   coverage means most dated lao_dong queries will still trip a
   sibling-Khoan gap even after fixing item 1. Achieving reliable
   `ANSWERED` results for arbitrary dated lao_dong questions needs
   either broader coverage (more Dieu covered end-to-end, the way Dieu 9
   now is) or a design change to how `build_evidence_packet` scopes
   `temporal_ambiguities` — the latter is a Phase 7 architecture
   decision, not something to change unilaterally.
4. **The two Phase 7.8 compatibility divergences (§3)** are documented,
   not fixed — one is an accepted corpus-growth tradeoff, the other is a
   plausible-but-unconfirmed grader behavior needing a native-Vietnamese
   legal reviewer to adjudicate whether `36:1` should or should not
   answer a negatively-phrased question about `34`-adjacent termination
   grounds.

None of the above blocks are hidden — each is either committed with an
explicit note (§4.1, §2), or documented here with its exact failure mode
and location (§4.2, §3) for a future session to pick up without
re-deriving the diagnosis.
