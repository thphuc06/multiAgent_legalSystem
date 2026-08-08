# Legal retrieval research journal

Updated: `2026-08-08` (Asia/Saigon)

This is an ignored, research-only trace. It records hypotheses, preregistration,
measurements, and stop/go decisions. It is not a runtime or sealed artifact.

## Safety boundary

- No runtime, config, gold fixture, sealed state, or sealed report is changed here.
- Candidate selection uses rankable `dev` records only.
- The 19 `test` records stay unopened unless a candidate passes all preregistered
  dev and latency gates and is frozen first.
- The exposed Phase 7 probation case may confirm a frozen design one-way; it may
  not choose a mechanism, prompt, threshold, weight, or candidate.
- No BM25/RRF weight sweep is allowed. Current controls retain RRF `k=60` and
  lexical weight `0.2`.

## Stable benchmark basis

The direct-retrieval inventory used from Round 2 onward contains 77 rankable dev
queries and 19 unopened test queries. The stable controls are:

| Control | Exact top-1 | Điều@5 | MRR Điều | Dated failures |
|---|---:|---:|---:|---:|
| dense-only | 61/77 | 74/77 | 0.876443 | 0 |
| current global BM25/RRF | 60/77 | 74/77 | 0.866790 | 0 |

These numbers do not mean dense-only is already approved as a replacement. The
acceptance rule protects every dev query that either control currently gets
right, so a new mechanism must arbitrate their complementary wins without a new
regression.

## Round ledger

| Round | Mechanism class | Best observed dev result | Decision and lesson |
|---:|---|---|---|
| 1 | Dense control, global RRF, document-slot RRF, cosine near-tie block rerank | Near-tie `0.05`: 83/101 exact, 97/101 Điều@5, 5 regressions | Rejected. Restricting lexical movement fixes the causal shape but a cosine threshold still trades wins and losses. |
| 2 | Citation routing and BGE-M3 learned sparse retrieval | Sparse RRF: 65/77 exact, 75/77 Điều@5, 2 regressions | Rejected. Learned sparse improves aggregate retrieval but is not a safe arbitration rule. |
| 3 | Hard document-first routing | Best: 16/77 exact, 19/77 Điều@5 | Rejected. Document preambles are too weak/generic to be a hard gate. |
| 4 | Contextualized provision index (document header + parent Điều lead + owner text) | Best: 57/77 exact, 75/77 Điều@5, 13 regressions | Rejected. Added context dilutes precise provision evidence. |
| 5 | BGE reranker full rerank | Context CE: 66/77 exact, 76/77 Điều@5, 9 regressions, p95 0.6444 s | Rejected. Strong aggregate gain, but unconstrained semantic reranking moves correct evidence and is too slow. |
| 6 | Conditional cross-encoder arbitration | Top-1 vote: 65/77 exact, 74/77 Điều@5, 2 regressions, p95 0.2433 s | Rejected. Gating cuts regressions and calls, but does not eliminate them or repair recall. |
| 7 | Hierarchical Điều-first retrieval and within-Điều rerank | Scoped RRF preserved aggregate controls but had 5 owner regressions; CE nominees reached 75/77 Điều@5 with 11 regressions | Rejected. Titles/scope fields are insufficient as global ranking evidence; hierarchy is useful as an invariant, not as a standalone scorer. |
| 8 | Zero-shot clean/facet/hypothetical query views, multi-view arbitration, structural lexical-anchor gate | Clean+dense RRF: 66/77 exact, 75/77 Điều@5, 3 regressions; rewrite p95 2.3498 s; citation dropped in 8 clean outputs | Rejected. It matched but did not exceed the 66/77 dense/global oracle union, violated citation preservation, and failed latency. Generated views may be recall hints only, never authority selectors. |
| 9 | Authoritative instrument/title identity plus scoped numeric normalization | Identity: 67/77 exact, 75/77 Điều@5, MRR 0.919733, 4 regressions | Rejected as a complete design, but strongest signal so far. Exact identity added five answers beyond the control oracle; unresolved cases require authority-status/hierarchy arbitration. Numeric normalization did not repair two remaining recall misses. |
| 10 | Exact identity + verified-status + coarse legal-hierarchy nominee verifier | 71/77 exact, 75/77 Điều@5, MRR 0.945707, **0 regressions**; p95 0.0861 s | Top-1 mechanism validated but full candidate rejected: two targets remain below top five and latency is slightly above the strict relative gate. Preserve this core and research tail recall independently. |
| 11 | Round-10 authority lock + BGE-M3 ColBERT late-interaction tail rerank | 71/77 exact, 76/77 Điều@5, MRR 0.952922, **0 regressions**; p95 0.1429 s | Rejected. ColBERT repaired the colloquial overtime miss but left the exact speed-range target rank 8 and exceeded the relative latency gate. Test stayed closed. |
| 12 | Round-10 authority lock + weighted-RRF document-slot tail | 71/77 exact, 75/77 Điều@5, MRR 0.945733, **0 regressions**; p95 0.0871 s (1.0788x control) | Rejected on quality only. The source-document invariant and latency passed, but lexical weight 0.2 remained too weak inside a document to repair either tail miss. Test stayed closed. |
| 13 | Round-10 authority lock + pure-BM25 document-slot tail | 71/77 exact, 74/77 Điều@5, MRR 0.938596, **0 regressions**; p95 0.0847 s (1.0785x control) | Rejected. Pure lexical ordering caused tail flooding: overtime 9→65 and driver documents 2→33, while speed improved only 8→7. Test stayed closed. |
| 14 | Authority lock + GPU BGE-M3 ColBERT top-10 tail + typed numeric constraint in selected-document slots | 71/77 exact, 76/77 Điều@5, MRR 0.952922, **0 regressions**; p95 0.1010 s (1.0993x full-query control) | Rejected by the 100% Điều@5 gate; latency/invariants passed. The last target sits outside the fixed row top-10 because repeated Khoản of one wrong Điều consume pool slots, then surfaces only after Điều deduplication. Stop rule fired; test stayed closed. |
| 15 | Authority lock + ten unique-Điều representatives + GPU BGE-M3 ColBERT | 71/77 exact, **77/77 Điều@5**, MRR 0.957792, **0 regressions**; p95 0.1971 s (1.1233x full-query control) | Quality/invariants passed, but rejected by the frozen 1.10x relative latency gate. Diversifying before cutoff repaired both tail misses; execution overhead is now the only dev blocker. Test stayed closed. |
| 16 | Exact Round-15 MaxSim with one GPU→host transfer | Dev: 71/77 exact, **77/77 Điều@5**, **0 regressions**, p95 0.1865 s (1.0455x control), three-run determinism pass | Frozen dev winner, then one-way test rejected: full 83/96 exact, 92/96 Điều@5, two dated failures; known labor case still wrong top-1. No retuning; 19 test records are now exposed. |
| 17 | Evidence-guarded Điều ranking + top-five owner/Khoản expansion | Best: 68/77 exact, 75/77 Điều@5, 6 regressions; representative p95 1.1410x and owner p95 1.2582x control | Rejected on quality and latency. Unlocked article ColBERT repaired three misses but regressed six protected queries; owner/numeric expansion added no top-1 win. No dev winner, so exposed test stayed closed. |
| 18 | Boolean body-ColBERT + title-ColBERT + title-BM25 consensus, top-five-preserving swap | Dev: 71/77 exact, 77/77 Điều@5, 0 regressions, p95 1.0217x control; deterministic but no-op on all dev | Exposed regression still failed overall, but the only changed query was the original labor mis-citation and it was corrected exactly (Điều 7→26), raising exposed exact 12→13/19 with no regression. Stop tuning; blind holdout required. |
| 19 | Independent blind-holdout and legal-qrels methodology | No retrieval candidate/query run; label-free corpus inventory: 118 documents, 3,022 Điều IDs, 11,398 owners, 81.64% title coverage | Method frozen. Preregister 120 hidden queries, independent topic/assessment/evaluator roles, graded evidence qrels, exact McNemar and paired randomization gates. Await independent construction/execution; no implementation yet. |
| 20 | Synthetic frozen POC holdout execution | 120 sealed queries, 4,397 hidden pooled items; qrel annotation stopped after 1/120 assessor-A rows | `INCONCLUSIVE_ANNOTATION_EXECUTION_FAILURE`. No qrel seal, final run or score; Round 18 remains unaccepted. |
| 21 | DeepSeek V4 Flash short-key grade-map qrel pilot | Non-legal 42-candidate smoke passed; assessor A wrote 44/120 valid rows before one request exhausted three schema-validation attempts | `ANNOTATION_EXECUTION_FAILURE`. Frozen execution was not changed; no assessor B, adjudication, qrels, final run or score. |

## Phase 15.0: single-domain composition (not a retrieval round)

Phase 15.0 implemented the proposal's missing terminal path without changing
retrieval: the exact verified packet used by `specialist_lao_dong` is captured,
converted with its answer into a `LegalOpinion`, passed unchanged through a
single-domain Aggregator, checked by a deterministic final structural Verifier,
and rendered by a five-section Communicator. Focused and upstream regression
tests passed `60/60`, including interrupt/resume and deliberate tampering.

This is `TECHNICAL_PASS_FOR_SINGLE_DOMAIN_COMPOSITION`, not retrieval evidence
and not legal validation. Round 18 remains unintegrated. The separate Phase 15.1
decision must choose on-demand ColBERT versus a versioned full-corpus token
cache before implementation; this journal records no preference from final
answer behavior.

A first live attempt found Neo4j and Ollama healthy but stopped before retrieval
because the Phase 7.5 frozen contract and current build belong to different
snapshots. The frozen guard was not bypassed or rewritten. With explicit user
authorization, Phase 15 then added a separate self-hashed
`NON_SEALED_POC_ONLY` compatibility profile. It preserves all R2 behavior,
replaces only the stale input contract, pins 22 artifact hashes, forces cache
bypass, and keeps the live trace in memory.

The compatibility run completed triage, specialist, Aggregator, final Verifier,
and Communicator against live Neo4j and Ollama. The specialist returned
`EVIDENCE_ABSTAIN`, and the final answer safely abstained. This resolves the
technical snapshot blocker and demonstrates fail-closed E2E connectivity; it
does not show that retrieval found sufficient evidence, does not validate the
legal answer, and supplies no evidence for Round 18 integration.

Phase 15.1 subsequently ported the complete Round 10/15/16 prerequisite path
and Round-18 triple consensus behind an opt-in `round18_experimental` profile.
It uses on-demand token encoding, keeps baseline R2 as default, and creates no
persistent token cache. The implementation was frozen after `78/78` tests and
reference-function parity. One live run completed with the top-five invariant
intact, used about 3.44 GB process RSS, and did not swap because explicit
“Bộ luật Lao động” language activated the frozen identity guard. The specialist
again abstained. Status is `EXPERIMENTAL_E2E_READY`, not validation evidence or
default-retriever promotion.

Phase 15.2a then froze a redacted evidence-readiness diagnostic and ran
baseline and Round 18 once each. Both profiles returned five retrieval hits,
but graph expansion produced 18/22 temporal ambiguities, respectively. Phase 7
treats any expansion ambiguity as a packet-wide blocker, so it built zero
candidates; planner, relevance, and conclude were never called. The root stage
is `RETRIEVAL_AGENT_ABSTAIN`, not synthesis failure. Tests passed `87/87`.
Remediation is `PROTOCOL_CHANGE_REQUIRED`: first audit seed-versus-support
owner gaps/overlaps, then choose data repair or a separately evaluated partial
packet temporal policy. No retrieval or temporal gate was changed.

Phase 15.2b isolated the concrete adapter defect behind that signal. Neo4j
effective dates are native `DATE`, but `Phase6RetrievalTools.expand` passed the
ISO string directly into `Neo4jRetriever.expand`; its sibling retrieve method
already parsed the date correctly. A one-line boundary conversion was frozen
after `3/3` adapter and `169/169` focused tests. The single live baseline run
then produced zero temporal ambiguities, five candidates per call, verified
evidence, `SpecialistOutput=ANSWERED`, final verification `PASS`, and a
five-section `ANSWER`. The specialist still reported `LAC_DE` twice before its
bounded exhausted conclusion, which remains a separate quality diagnostic.

## Round 21: DeepSeek qrel execution

Round 21 opened a separately preregistered `API_ASSISTED_SYNTHETIC_PILOT`
without reading or reusing the Round-20 Qwen row. The transport deterministically
shuffled each role's pool and exposed only `cNNN` keys; model responses used a
positive-only grade-map, so duplicate IDs were impossible by construction.
Validator and resume tests passed, as did a live 42-candidate non-legal smoke.

The frozen annotation manifest ID is
`23471b1da871ddd80fc843f5eb9bd1efa45f71e3a65f30619f94120b0f5a0ecd`.
It pins `deepseek-v4-flash`, thinking disabled, JSON object mode, temperature
zero, prompts/schemas, three role seeds, 180-second timeout, three total
identical attempts and the unchanged query/pool hashes. It explicitly records
that there is no pinnable model digest or request seed and makes no official
reproducibility claim.

Assessor A wrote 44 valid self-hashed rows. The next request returned three
HTTP-200 responses that all failed the frozen semantic validator; their content
hashes differ, and raw invalid text was deliberately not persisted. Because the
request exhausted its cross-resume budget after real rows existed, the run
stopped without protocol amendment. No labels were inspected for retrieval
tuning. Detailed audit: [round-21.md](round-21.md).

## Round 20: synthetic holdout execution

Three isolated synthetic topic authors produced 192 candidates outside the
repository. A frozen deterministic selector retained 120 with exact domain,
naturalistic and diagnostic quotas, then sealed `queries.jsonl` at SHA-256
`91401f45e35619692ad85ad13b9d9e2b7cedb1850ccef12dda4c5f0ba83c2a9e`.
The six preregistered systems generated one randomized, system-hidden pool of
4,397 items (`assessment_pool_id=7be9c395…da4f`).

Automated legal annotation with pinned Qwen3 8B failed operationally. Four
pre-label execution contracts addressed timeout, truncation and invalid ID
copying without using relevance. V5 froze exact candidate-ID enums and wrote
one valid row, then failed repeatedly on query two. The protocol was not changed
after that first row. No assessor B, adjudication, qrel seal, final ranking or
score exists. The outcome is therefore inconclusive and cannot justify retrieval
integration. Full trace: [round-20.md](round-20.md).

## Round 19: blind evaluation methodology

Internet research and a read-only corpus inventory were used to preregister the
next acceptance experiment. LegalBench-RAG motivates exact minimal evidence;
STARD supplies naturalistic non-professional queries and a recall → legal-fact
decomposition → filtering annotation workflow; COLIEE supplies the critical
rule that a system cannot be materially modified after test-query inspection;
TREC/NIST supplies expert pooling plus the warning that shallow homogeneous
pools can favor lexical title-word matches.

The resulting design contains 120 hidden questions, 40 per domain: 72
naturalistic and 48 diagnostic. The diagnostic cells balance cross-document
title-governs positives against body-governs controls and retain numeric,
temporal, missing/duplicate-title and generic-scope cases. All primary
owner/version targets must be absent from existing gold, and at least half of
target documents per domain must also be new.

Two legal assessors independently produce graded qrels and a third adjudicates.
The frozen Round-18 candidate passes only with zero parent-correct regressions,
zero new temporal failure, invariant Điều@5, at least six exact candidate-only
wins including a naturalistic win, exact McNemar `p <= 0.05`, positive paired
MRR, three deterministic hashes and the existing latency gate.

This Codex session cannot author that private package and still claim blindness.
The package must live outside the shared repo and be executed by an independent
evaluator. Round 19 therefore ends at
`METHOD_READY_AWAITING_INDEPENDENT_HOLDOUT`, with no runtime/gold/config/sealed
change and no retrieval execution.

The operational handoff now has a frozen Python evaluator and a two-seal state
machine. `query_manifest.json` freezes questions before any retrieval pool is
visible. The evaluator then creates a randomized top-20 union of BM25, dense,
global RRF, Round-10 hierarchy, Round-16 parent and Round-18 candidate with
per-item rank/score/system identity removed. Only after independent assessment
does `private_manifest.json` freeze qrels. Final ranking runs three times and
the scorer accepts exactly one invocation. Synthetic pass/fail paths and seal
integrity tests pass; no genuine private record has been created or opened.
The final public bundle ID is
`38e036964e8070d3ce28d9d0cdd63ea9da190005323d8550d1d4dc3080ec4b14`.

## Research stop after Round 18

Round 18 tested a separate provision-title field without fusing weights. A
top-five-preserving swap required body ColBERT, title ColBERT and positive title
BM25 to nominate the same article, while typed authority decisions remained
locked. It passed every dev gate and latency at 1.0217x control, but was a no-op
on all 77 dev queries; its determinism hash was identical to Round 16.

On the one-way exposed regression, the mechanism changed exactly the known
labor-probation case and corrected the full Điều/owner/version from wrong Điều 7
to expected Điều 26, with no regression. Exposed exact improved 12→13/19, but
four Điều@5 misses and two dated failures remained, so the overall regression
failed and no retuning followed.

This is a plausible primary mis-citation fix, not unbiased evidence of
generalization: its only observed benefit is on an exposed query. Retrieval
tuning stops here. The next required artifact is an independently authored blind
holdout containing both positive title-confusion cases and negative controls.
Runtime implementation, gold changes and resealing remain out of scope until
that unseen evaluation is preregistered and run.

Detailed evidence remains in each round directory under
`build/poc/experiments/hybrid_retrieval_research*/`.

## Evidence from primary literature

- Robertson and Zaragoza, *The Probabilistic Relevance Framework: BM25 and
  Beyond*: lexical term saturation/length normalization explains why exact
  phrase repetition can dominate without knowing legal provenance.
  <https://doi.org/10.1561/1500000019>
- Cormack, Clarke, and Buettcher, *Reciprocal Rank Fusion*: RRF combines rank
  positions, not confidence margins; a weak list can therefore change
  cross-document order. <https://cormack.uwaterloo.ca/cormacksigir09-rrf.pdf>
- Bruch et al., *An Analysis of Fusion Functions for Hybrid Retrieval*: fusion
  behavior and parameter sensitivity require evaluation rather than assuming
  that hybrid always dominates dense retrieval. <https://arxiv.org/abs/2210.11934>
- Louis et al., *LegalBench-RAG*: legal retrieval evaluation benefits from
  minimal, precisely annotated evidence spans rather than broad document
  relevance. <https://arxiv.org/abs/2408.10343>
- Pipitone and Alami, *Legal Document Retrieval for Large Language Models: A
  Comparative Study*: document summaries can reduce boilerplate-driven source
  confusion, while adding BM25 may reduce passage precision/recall in this
  setting. <https://aclanthology.org/2025.nllp-1.3/>
- Rossi et al., *Graph-based Dense Statutory Retrieval*: statutory hierarchy can
  improve candidate recall when graph aggregation is trained for the benchmark;
  it does not establish that generic article titles are safe hard routers.
  <https://arxiv.org/abs/2301.12847>
- Askari et al., *Learning to Rank for Regulatory Text Retrieval*: lexical,
  dense, and graph signals can be complementary when learned from supervised
  relevance judgments. <https://aclanthology.org/2025.nllp-1.10/>
- Guo et al., *GuRE*: legal query rewriting toward target-like legal passages can
  improve retriever-agnostic retrieval, but the reported method trains a
  generator and is not equivalent to an untrained prompt rewrite.
  <https://aclanthology.org/2025.nllp-1.31/>

## Current diagnosis

The failure is not “BM25 is bad”. The unsafe operation is allowing an
unqualified corpus-wide lexical list to alter document ordering. Across seven
rounds, no single score has safely resolved the queries where dense and global
RRF disagree. The next research class must therefore improve the representation
of the *query* and use agreement/invariants to arbitrate candidates, rather than
add another unconditional corpus-wide ranker.

## Round 8 outcome

Round 8 was preregistered at hash
`ec5b20ecf48ea7a779de1d5e62c119ef393bce7e92ecddab5d0b23005e5f8df9`.
All candidates failed dev and/or latency gates; test remained closed. The key
new evidence is that a clean query view can improve aggregate ranking, but an
untrained generator sometimes removes the very citation that carries legal
authority. The next research class should use typed authority constraints and a
deterministic provenance/version verifier, with query expansion restricted to
candidate recall.
