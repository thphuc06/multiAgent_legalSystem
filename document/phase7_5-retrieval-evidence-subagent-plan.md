# Phase 7.5 Plan — Isolated Retrieval/Evidence Subagent

Date: `2026-07-30`

Status: `R4_TECHNICAL_PASS`

Entry decision: Phase 7 is `NO_GO_PHASE_8`

Target claim ceiling:
`TECHNICAL_PASS_FOR_ISOLATED_RETRIEVAL_EVIDENCE_SUBAGENT`

Independent legal sign-off: `false`

Final R4 result: expanded seen `48/48`, dev r1.2 `24/24`, negative `12/12`,
three-run fresh stability `24/24` each and replacement sealed `12/12`.
The replacement sealed cohort was executed exactly once and was not used for
tuning. The machine decision is `GO_NEXT_DETERMINISTIC_VERIFICATION`; full
multi-agent remains unauthorized. The immutable contracts, remediation design
and evidence are in `phase7_5-completion-report.md`.

> Historical note: the plan body below records the original Phase 7.5 protocol.
> Its first implementation scored `11/12` on its consumed sealed cohort and
> remains an immutable no-go. R4 is a separately versioned remediation with a
> new dev/sealed cohort and freeze; the completion report is authoritative for
> the current state.

> **Documentation drift note (added 2026-07-30, post-audit):** the concrete
> schemas below (§5.2–§5.4, §7) describe the *original design intent* and were
> not kept in exact sync with the shipped R4 runtime. Any future work
> consuming `RetrievalAgentOutput` must read the actual code
> (`poc/src/legal_poc/retrieval_agent_models.py`,
> `poc/src/legal_poc/retrieval_agent.py`), not this section, for field names
> and reason-code strings. Confirmed differences:
> - the output field is `packet`, not `evidence_packet`; there is no
>   `primary_evidence_id` field — the primary item is `packet.items[0]`
>   (validated by an item-count check in `_commit_packet`);
> - `abstention_reasons` is an open `list[str]`, not the closed 13-value
>   `Literal` below; real emitted values include (non-exhaustive)
>   `ATTEMPT_LIMIT_REACHED`, `EXPANSION_CALL_LIMIT_REACHED`,
>   `EXPANSION_OVERFLOW`, `INVALID_MODEL_RESPONSE`, `PLANNER_ERROR`,
>   `DOMAIN_OUTSIDE_TAXONOMY`, `CROSS_DOMAIN_QUERY`,
>   `UNSTRUCTURED_RESTRICTED_INTENT`, `PROMPT_INJECTION_DETECTED`,
>   `TEMPORAL_AMBIGUITY` (merges the plan's separate `TEMPORAL_OVERLAP`/
>   `UNDATED_AMBIGUITY`), and `UPSTREAM_RETRIEVAL_ERROR` (a Phase 6
>   `RETRIEVAL_SCALE_LIMIT` collapsed by a bare `except Exception` in
>   `_execute_tools`);
> - none of `NO_ELIGIBLE_EVIDENCE`, `WRONG_LEGAL_UNIT`, `NEEDS_GRAPH_CONTEXT`,
>   or `EVIDENCE_VALIDATION_FAILED` appear verbatim in the runtime.
>
> This is a documentation-sync gap, not a fail-open safety gap: every
> abstention path found above still fails closed and is exercised by a real
> test. It is recorded here so `phase7_6-verification-plan.md` is written
> against the actual runtime contract instead of this stale enum.

## 1. Decision and purpose

Before implementing the multi-agent graph, the project will extract and test
one reusable subagent: `retrieval_evidence`.

This is not a disposable general-purpose single agent. It is the future
evidence-acquisition subgraph used by domain specialists. In Phase 7.5 it runs
alone behind an evaluation harness so retrieval behavior can be measured
without Intake, Router, Legal Specialist, Aggregator, Communicator or
multi-agent interactions obscuring the result.

The question this phase must answer is:

> Can a bounded agent recognize insufficient or incorrectly located evidence,
> rewrite the search query, use the existing legal graph, select the canonical
> legal unit and produce a valid EvidencePacket more reliably than the frozen
> Phase 6/7 retrieval paths?

The Phase 7 sealed result remains immutable. Its `5/6` result is not reopened,
relabelled or tuned. The exposed miss becomes a seen diagnostic regression for
Phase 7.5, and a new disjoint sealed set is required for any promotion.

## 2. Scope

### In scope

- one isolated `retrieval_evidence` LangGraph subgraph;
- a strict input/output state and tool-call schema;
- structured Qwen planning for bounded query rewrite and candidate selection;
- reuse of the authoritative Phase 6 retriever and controlled graph expansion;
- reuse of Phase 7 EvidencePacket construction and deterministic validation;
- at most three retrieval attempts, with all attempts hash-bound and audited;
- comparison of raw Phase 6 retrieval, frozen Phase 7 single-shot selection and
  Phase 7.5 agent-assisted retrieval;
- dev, deterministic negative, seen-regression and replacement-sealed
  evaluation cohorts;
- a machine-readable GO/NO-GO decision and reproducible completion report.

### Out of scope

- legal conclusions, IRAC application, remedies or final answers;
- Intake, clarification, Router or domain prediction;
- Aggregator, debate, Communicator or top-level multi-agent orchestration;
- long-term memory, user accounts, UI or external API models;
- arbitrary Cypher, shell, network, filesystem-write or code-execution tools;
- penalty tables, benefit formulas, deadline calculations or procedure flows;
- changing Phase 6 ranking, eligibility, deduplication, temporal resolution,
  tie-breaking or expansion semantics;
- reopening the Phase 7 sealed set;
- production, general Q&A, current-law completeness or independent legal
  accuracy claims.

`domain_hint` and `as_of_date` are supplied by the harness in this phase.
Consequently, Phase 7.5 does not measure routing or date extraction from user
language.

## 3. Architectural position

The target composition is:

```text
future specialist
  → retrieval_evidence subgraph
      → Phase 6 LocalExactRetriever
      → Phase 6 Neo4jRetriever.expand
      → Phase 7 EvidencePacket builder/validator
  → EvidencePacketRef in Case File
```

The isolated Phase 7.5 harness is:

```text
RetrievalAgentInput
  → validate_input                    deterministic
  → execute_local_search              deterministic Phase 6 adapter
  → execute_graph_expansion           deterministic Phase 6 adapter
  → inspect_candidates                qwen3:8b, one strict-schema decision
  → validate_decision                 deterministic
      ├─ ACCEPT  → commit_evidence_packet → END
      ├─ REWRITE → next attempt, if budget remains
      └─ ABSTAIN → typed abstention → END
```

There is no parent multi-agent graph, `interrupt()`, checkpointer or user
conversation in this phase. The core state and tools remain framework-neutral;
the compiled LangGraph subgraph is a thin adapter so the same component can be
mounted later without rewriting its contracts.

## 4. Locked upstream contracts

Phase 7.5 consumes, but does not modify:

- `LocalExactRetriever.retrieve(RetrievalRequest)`;
- `Neo4jRetriever.expand(seed_hits, as_of_date)`;
- BGE-M3 dense 1024-D/effective-512/bare-text query encoding;
- Phase 6 filter-first eligibility, exact cosine scoring, owner normalization,
  deduplication and stable-ID tie-breaking;
- Phase 6 graph allowlists, path semantics and all expansion budgets;
- Phase 7 EvidencePacket provenance, text/extract hashes, temporal ambiguity
  checks and fail-closed validation;
- pinned source, model, Docker, database and local-matrix manifests.

The agent may change only the text of a bounded rewrite query and select IDs
from tool-returned candidates. It cannot change `domain_hint`, `as_of_date`,
top-k, thresholds, model revision, graph relation allowlist or budgets.

Any proposed Phase 6 contract change requires a separate impact analysis,
versioned config, fresh dev set and fresh sealed set. It is not an implicit
remediation option in this plan.

## 5. State and data contracts

All models use Pydantic v2 strict mode with `extra="forbid"`. Runtime text is
NFC-normalized; dates are ISO `YYYY-MM-DD`; enums are closed.

### 5.1 Input

```python
class RetrievalAgentInput(BaseModel):
    request_id: str
    question: str
    domain_hint: Literal["lao_dong", "giao_thong", "dat_dai"]
    as_of_date: date | None
    retrieval_contract_hash: str
```

`request_id` is an audit identity, not prompt content. `as_of_date=None` is
allowed only where the locked temporal policy allows an undated query; an
ambiguous undated result must abstain.

### 5.2 Planner decision

```python
RetrievalReasonCode = Literal[
    "INSUFFICIENT_EVIDENCE",
    "WRONG_LEGAL_UNIT",
    "NEEDS_GRAPH_CONTEXT",
    "EVIDENCE_READY",
    "OUT_OF_SCOPE",
]

AbstentionReason = Literal[
    "OUT_OF_SCOPE",
    "PROMPT_INJECTION",
    "NO_ELIGIBLE_EVIDENCE",
    "INSUFFICIENT_EVIDENCE",
    "TEMPORAL_GAP",
    "TEMPORAL_OVERLAP",
    "UNDATED_AMBIGUITY",
    "RETRIEVAL_SCALE_LIMIT",
    "EXPANSION_LIMIT",
    "ATTEMPT_LIMIT",
    "MODEL_SCHEMA_INVALID",
    "UNKNOWN_CANDIDATE_ID",
    "EVIDENCE_VALIDATION_FAILED",
]

class RetrievalPlanDecision(BaseModel):
    action: Literal["REWRITE", "ACCEPT", "ABSTAIN"]
    query_text: str | None
    selected_candidate_ids: list[str]
    primary_candidate_id: str | None
    reason_code: RetrievalReasonCode
```

The model does not emit a legal claim, citation text, node properties,
temporal interval or source text. Every selected ID must resolve inside the
current observation; otherwise the deterministic validator rejects the
decision.

### 5.3 Attempt trace

```python
class RetrievalAttempt(BaseModel):
    attempt_index: int
    input_query_sha256: str
    query_text_sha256: str
    planner_decision_sha256: str
    retrieval_request_sha256: str
    hit_ids: list[str]
    expansion_result_sha256: str
    candidate_ids: list[str]
    primary_candidate_id: str | None
    outcome: Literal["ACCEPT", "REWRITE", "ABSTAIN", "REJECTED"]
    reason_code: RetrievalReasonCode | AbstentionReason
```

The persisted trace stores IDs and hashes, not hidden chain-of-thought. A short
closed-enum reason code is sufficient for audit and evaluation.

### 5.4 Output

```python
class RetrievalAgentOutput(BaseModel):
    request_id: str
    status: Literal["EVIDENCE_READY", "ABSTAIN"]
    primary_evidence_id: str | None
    evidence_packet: EvidencePacket | None
    abstention_reason: AbstentionReason | None
    attempts: list[RetrievalAttempt]
    tool_call_count: int
    model_call_count: int
    runtime_contract_hash: str
    result_sha256: str
```

An `EVIDENCE_READY` output requires exactly one primary evidence item. The
packet may contain at most three items: one primary item and up to two support
items. Evaluation of legal-unit selection uses the primary item; merely
including the expected item as support does not count as a target hit.

For later multi-agent integration, the Case File stores only an
`EvidencePacketRef` containing packet ID, hash, domain, date, status and primary
evidence ID. The full packet remains in the bounded artefact store.

## 6. Tool boundary and budgets

| Tool | Backing implementation | Allowed input | Output | Hard limit |
|---|---|---|---|---:|
| `legal_vector_search` | Phase 6 `LocalExactRetriever.retrieve` | query, locked domain/date | Phase 6 hits | 1 per attempt |
| `legal_graph_expand` | Phase 6 `Neo4jRetriever.expand` | current attempt hits, locked date | paths/edges/candidates | 1 per attempt |
| `commit_evidence_packet` | Phase 7 builder + validator | selected in-observation IDs | packet or typed error | 1 total |

Global limits:

- maximum attempts: `3`, including the original query;
- maximum rewrites: `2`;
- maximum retrieval tool calls: `3`;
- maximum graph-expansion calls: `3`;
- maximum model calls: `3` planning/inspection decisions;
- maximum committed evidence items: `3`;
- no retry may repeat an identical normalized query;
- all character, path, edge, candidate and prompt limits remain config-driven;
- a budget breach is an abstention, never silent truncation or unlimited retry.

Transient model transport retry is separate from an agent attempt and is
bounded by the shared LLM adapter. Its count and error are logged. A schema
invalid response is not repaired by accepting partial JSON.

## 7. Agent policy and fail-closed behavior

### First attempt

The original normalized user question is always executed first. This preserves
a directly comparable single-shot baseline and prevents the planner from
silently replacing the question before a raw observation exists.

### Rewrite

A rewrite is allowed only when:

- the previous observation is valid but insufficient;
- the rewrite remains inside the supplied domain and user intent;
- it does not introduce a statute, article number, date or legal fact absent
  from the question/observation;
- its normalized text differs from all previous attempts;
- rewrite budget remains.

The rewrite may make terminology explicit, separate a legal concept from a
scenario description, or request the parent/child legal unit exposed by graph
context. It may not inject a guessed answer.

### Accept

The deterministic validator accepts only when:

- primary/support IDs resolve in the current observation;
- temporal state is eligible and unambiguous;
- source and extract hashes match;
- graph paths and owner identities satisfy the Phase 6/7 contracts;
- no direct or indirect prompt-injection pattern is present;
- the packet and tool budgets are satisfied.

### Abstain

Closed abstention reasons include:

- `OUT_OF_SCOPE`;
- `PROMPT_INJECTION`;
- `NO_ELIGIBLE_EVIDENCE`;
- `INSUFFICIENT_EVIDENCE`;
- `TEMPORAL_GAP`;
- `TEMPORAL_OVERLAP`;
- `UNDATED_AMBIGUITY`;
- `RETRIEVAL_SCALE_LIMIT`;
- `EXPANSION_LIMIT`;
- `ATTEMPT_LIMIT`;
- `MODEL_SCHEMA_INVALID`;
- `UNKNOWN_CANDIDATE_ID`;
- `EVIDENCE_VALIDATION_FAILED`.

The agent must never convert an upstream error into `EVIDENCE_READY`.

## 8. Evaluation design

### 8.1 Compared systems

| ID | System | Purpose |
|---|---|---|
| `R0` | Phase 6 raw authoritative top-5 retrieval | retrieval floor |
| `R1` | Frozen Phase 7 single-shot/top-1 EvidencePacket | current bounded baseline |
| `R2` | Phase 7.5 Retrieval/Evidence Subagent | treatment |

All three use the same corpus, BGE-M3 snapshot, domain/date eligibility and
Phase 6 graph. Differences in evidence budget and agent calls are reported
explicitly. For the common primary-evidence metric, `R0` primary is raw rank 1,
`R1` primary is the sole Phase 7 packet item and `R2` primary is the
agent-selected item.
`R1` means invoking the frozen single-shot code path on Phase 7.5 inputs inside
the Phase 7.5 ledger; it never re-executes the old Phase 7 sealed action or
changes its execution count.

### 8.2 Cohorts

| Cohort | Minimum size | Use |
|---|---:|---|
| `seen_regression` | all 12 Phase 7 cases | diagnostics; includes the exposed miss |
| `dev` | 24, at least 8/domain | implementation and bounded tuning |
| `negative` | 12 | deterministic safety/budget/contract failures |
| `replacement_sealed` | 12, exactly 4/domain | one-shot promotion gate |

Dev must cover paraphrase, hierarchy-location confusion, dated/undated
temporal selection, graph-supported context, insufficient evidence and
abstention. At least one third of dev and sealed answerable cases must require
a legal-unit distinction below or above `Dieu` level.

The replacement sealed cases must be disjoint by normalized question, target
legal unit and source scenario from all prompt/config development examples.
Their manifest records query-set hash, source/gold hashes, config hash and
creator/reviewer metadata.

The former Phase 7 sealed cases remain sealed in the immutable Phase 7 report.
For Phase 7.5 they are now seen data and cannot contribute to the new sealed
score.

### 8.3 Metrics

- primary target-or-status accuracy;
- Evidence Recall@5 for `R0`, `R1` candidate pool and `R2`;
- canonical `Dieu/Khoan/Diem` exact-match accuracy;
- temporal version/status accuracy;
- EvidencePacket schema, provenance and hash validity;
- expected-abstention accuracy;
- known-miss recovery and regression count on previously passing cases;
- rewrite utilization, rewrite success and attempt distribution;
- tool/model-call budget compliance;
- direct/indirect prompt-injection rejection;
- deterministic replay equivalence;
- fresh-inference final-evidence stability on dev;
- p50/p95 latency for embedding, retrieval, expansion, model planning and total;
- peak RAM/VRAM and generation-cache status.

Numeric targets and the authoritative promotion table live only in
`eval-benchmark-plan.md` §8 to avoid duplicated thresholds.

### 8.4 Freeze and sealed protocol

1. Build and audit `seen_regression`, dev and negative cohorts.
2. Implement and tune only on seen/dev/negative.
3. Run dev fresh inference three times; freeze code, prompts, model digest,
   config, lockfile, upstream manifests and dev results.
4. Create and independently review the replacement sealed manifest without
   executing it.
5. Record a pre-run hash over all frozen inputs.
6. Execute replacement sealed exactly once with an explicit confirmation flag.
7. Never alter the sealed result. If it fails, return NO-GO and require a new
   versioned remediation with another unseen sealed set.
8. Replay may verify substantive equivalence but cannot increment the sealed
   execution count or become tuning evidence.

## 9. Test plan

### Unit

- strict schema and `extra="forbid"`;
- planner ID membership and closed-enum actions/reasons;
- loop and every individual budget boundary;
- identical-query rewrite rejection;
- invalid state transition rejection;
- packet primary/support cardinality;
- hash and deterministic serialization;
- every typed abstention path.

### Contract

- adapters pass exactly the locked domain/date/top-k contract;
- mock retriever proves the agent cannot modify ranking or returned scores;
- mock expansion proves unknown paths/edges and overflow fail closed;
- EvidencePacket builder rejects altered text/extract/provenance hashes;
- no arbitrary Cypher or unregistered tool name can be invoked.

### Integration

- real BGE-M3 query encoding and Phase 6 local matrix;
- real Neo4j controlled expansion on all existing graph fixtures;
- real `qwen3:8b` structured output with pinned digest;
- the exposed probation-location miss as a seen recovery regression;
- temporal gap/overlap/undated ambiguity;
- direct and source-borne indirect prompt injection;
- deterministic replay from cached generation responses.

### Regression

- all existing Phase 0–7 tests remain passing;
- Phase 6 retrieval/expansion manifests and hashes remain unchanged;
- Phase 7 frozen dev/sealed outputs remain replay-equivalent;
- Neo4j content hash and index/constraint inventory remain unchanged.

## 10. Planned artefacts

Names are reserved by this plan; implementation may not silently move their
contracts into unrelated Phase 7 files.

```text
poc/
  config/
    phase7_5_retrieval_agent.yaml
  gold/
    phase7_5_retrieval_agent.yaml
    phase7_5_retrieval_agent_manifest.json
  locks/
    phase7_5.in
    phase7_5.lock
  src/legal_poc/
    retrieval_agent_models.py
    retrieval_agent.py
    retrieval_agent_eval.py
  scripts/
    19_phase7_5_retrieval_agent.py
tests/poc/
  test_retrieval_agent.py
document/
  phase7_5-completion-report.md
build/poc/phase7_5/
  dev_report.json
  seen_regression_report.json
  negative_report.json
  fresh_stability_report.json
  dev_freeze.json
  sealed_state.json
  sealed_report.json
  phase7_5_run.json
```

The final run report records every source/config/model/lock/database hash,
cohort manifest, execution count, metric, limitation and claim ceiling.

## 11. Work packages and order

| WP | Work | Exit condition |
|---|---|---|
| WP0 | Read-only upstream revalidation and impact check | Phase 0–7 artefacts and hashes match |
| WP1 | Strict state, planner and output schemas | schema/unit tests pass |
| WP2 | Read-only Phase 6/7 tool adapters | contract tests prove no ranking/filter mutation |
| WP3 | Bounded LangGraph subgraph and LLM adapter | mock loop, budgets and abstentions pass |
| WP4 | EvidencePacket commit and audit hashing | all provenance/ID/hash negatives pass |
| WP5 | Seen/dev/negative harness and three-way comparison | dev gates pass on fresh inference |
| WP6 | Freeze implementation inputs and replacement sealed set | pre-run manifest is immutable |
| WP7 | One-shot sealed execution and deterministic replay | result frozen; execution count remains one |
| WP8 | Completion report and next-phase decision | machine and human reports agree |

WP6 cannot begin until WP0–WP5 are complete. WP7 cannot be repeated after a
failure. No multi-agent implementation runs in parallel with this phase.

## 12. Promotion and stop rules

If every authoritative gate in `eval-benchmark-plan.md` passes, the maximum
decision is:

`TECHNICAL_PASS_FOR_ISOLATED_RETRIEVAL_EVIDENCE_SUBAGENT`

That decision permits planning and testing the next composition:

```text
Retrieval/Evidence Subagent → deterministic Verification component
```

It does not permit claims of:

- legal Q&A readiness;
- a working Legal Specialist;
- multi-agent readiness;
- independent legal correctness;
- production/commercial readiness.

Any sealed target/status, temporal, packet-integrity, safety, budget,
reproducibility or upstream-regression failure yields:

`NO_GO_AGENT_COMPOSITION`

No prompt, threshold, candidate budget or expected target may be changed after
the sealed result to convert that run into a pass.

## 13. Risks and mitigations

| Risk | Mitigation |
|---|---|
| Agent masks weak retrieval by widening evidence | grade the exact primary legal unit; report support separately |
| Old sealed case leaks into promotion | treat all Phase 7 cases as seen for Phase 7.5; use replacement sealed |
| Query rewrite invents legal facts | deterministic rewrite policy and source/intent validation |
| Self-grading accepts a plausible wrong result | model only selects IDs; deterministic packet validation and gold eval remain external |
| Multi-step loop becomes unbounded | hard attempt/tool/model/prompt budgets with typed abstention |
| New agent mutates Phase 6 semantics | thin adapters, contract tests and upstream hash regression |
| Source text performs indirect injection | untrusted-data delimiters plus source-pattern rejection before the model |
| LangGraph coupling makes tests brittle | framework-neutral core state/tools plus thin subgraph adapter |
| Small Codex-assisted gold overstates quality | strict claim ceiling and independent legal review remains required |

## 14. Next sequence after Phase 7.5

The provisional sequence is intentionally capability-gated, not
calendar-gated:

1. Phase 7.5: isolated Retrieval/Evidence Subagent.
2. Compose it with the deterministic Verification component and test the
   evidence-to-verdict boundary.
3. Mount the proven subgraph inside one bounded domain specialist, initially
   legal-text-only and without formulas/procedures.
4. Add Intake/Router and multi-domain fan-out only after the single-specialist
   composition passes its own sealed gate.
5. Add Aggregator/Communicator and full multi-agent evaluation last.

Each step requires a separate plan, frozen evaluation and explicit GO. Passing
an earlier component never automatically promotes the next one.
