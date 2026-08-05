# Phase 7 bounded smoke Q&A completion report

Date: `2026-07-29`

Status: `NO_GO_PHASE_8`

Dev status: `TECHNICAL_PASS` (`6/6`)

Sealed status: `NO_GO_PHASE_8` (`5/6`, one execution)

Claim ceiling: `TECHNICAL_PASS_FOR_BOUNDED_SMOKE_QA`

Independent legal sign-off: `false`

Q&A readiness: `false`

Agent / LangGraph readiness: `false`

## Decision

Phase 7 implemented the planned thin slice but did not meet its frozen sealed
gate. It must not be promoted to Phase 8, generalized legal Q&A, agent
orchestration, current-law accuracy, or production readiness.

The failed sealed case is
`phase7_test_labor_probation_location`. The frozen expected target was
`dieu:139264:main:26`, but top-1 authoritative evidence was
`khoan:dieu:37366:main:7:4`. The generated extract was fully grounded in that
retrieved evidence and its citation was valid; the failure is target retrieval
at the deliberately narrow top-1 EvidencePacket boundary. No ranking,
threshold, query, gold target, or evidence budget was changed after the sealed
result.

Machine decision:

- `build/poc/phase7/phase7_run.json`
- deterministic decision hash:
  `c0a932940c173a05df2096f09d55992afbc42f7dfa8aae11a60bfab4c3b66827`
- frozen dev hash:
  `4818dcf133de8716c0b7440b25422665ab3e22aa6d47b6d42cd2bc7bf72ec73a`
- frozen sealed hash:
  `b19f754a5ded56472975cdf2edbf40a08c9947f07fc0a9eda3371087f0c27be2`
- sealed replay-equivalence hash (excluding only cache-hit metadata):
  `c86197571ad8f57febacd5d87cbf98b44cf2b4f9db1076ccd37911297bec3e91`
- sealed execution count: `1`
- sealed used for tuning: `false`

The frozen run hash retains the live `generation_cache_hit=false` metadata.
Replay correctly changes that operational bit to `true`, so replay equivalence
is checked on all substantive packet/result/metric/gate fields while excluding
only that cache-hit bit. The sealed outcome and evidence identities replayed
exactly.

## Source-of-truth and runtime checks

Phase 7 consumed the Phase 6 interfaces without changing ranking, domain
filtering, temporal eligibility, deduplication, stable tie-breaking, graph
budgets, or version resolution:

- `LocalExactRetriever.retrieve(RetrievalRequest)`;
- `Neo4jRetriever.expand(seed_hits, as_of_date)`.

Locked upstream state:

| Contract | Value |
|---|---|
| Phase 3 deterministic hash | `db6194a4212bd8d00b29877bf10592a8a129fcdddaca408a78ef30ba9814e097` |
| Phase 6 input manifest | `d49d165c4760731708503eced1ba9f6aec984ee3f172d3d1aad8977b055d2b5c` |
| Phase 6 local manifest | `be04288d8e5a0a89c5fe9fd7960f3a8dc9404663872b61ded2667baa4bc7ae64` |
| Exact matrix SHA-256 | `769fb6f07ba681c02fbbfadcbf622a885cc09d92bf030e2b48de5b7735e521a0` |
| Neo4j content hash | `3cb41472151cd8e375f035e500a65e8b32cb30775edc78ccba75915e4a13670e` |
| Neo4j image | `neo4j@sha256:3f1a32ec8f02dfc2376cf90b8c966d996236e796cd4bacc56a148d78fa161121` |
| BGE-M3 revision | `5617a9f61b028005a4858fdac845db406aefb181` |
| Qwen digest | `500a1f067a9f782620b40bee6f7b0c89e17ae61f686b92c24933e4ca4b2b8b41` |

Read-only baseline verification passed:

- temporal fixtures `20/20`;
- embedding artifact `10,350/10,350`, 1024-D, finite and normalized;
- local exact artifact hash/shape/contiguity;
- Neo4j counts, constraints, singleton vector index and content hash;
- exposed retrieval regression `15/15`;
- graph fixtures `7/7`;
- Python dependency checks for the core, embedding, Neo4j, and dedicated
  Phase 7 environments.

The actual Ollama server is `0.32.5`; the historical Phase 4 config recorded
`0.32.4`. Phase 7 therefore pins the observed `0.32.5` in its own contract and
does not rewrite Phase 4 evidence.

## Implemented pipeline

The only implemented answer path is:

```text
Question
  → BGE-M3 query embedding
  → Phase 6 local exact retrieval
  → Phase 6 Neo4j controlled expansion
  → EvidencePacket
  → qwen3:8b structured extract selection
  → deterministic verifier
  → exact-evidence answer or abstention
```

This phase does not implement Intake, Router, Specialist, Verifier or
Communicator agents, LangGraph, multi-turn state, UI, external tools, legal
calculators, penalty tables, or procedure flows.

### EvidencePacket

Every usable evidence item records:

- exact `Dieu`, optional `Khoan`, matching `Diem` descendants, owner and
  `PhienBan` identities;
- source document, exact source text and SHA-256;
- `temporal_status`, `hieu_luc_tu`, `hieu_luc_den`;
- retrieval rank/score;
- graph paths, exact edge IDs/properties and a provenance hash;
- bounded exact extracts with independent IDs and SHA-256;
- retrieval/evidence/path/edge counts, total evidence characters, temporal
  ambiguities, expansion overflow and prompt overflow.

The packet abstains before generation on temporal gap/overlap/undated-multi,
expansion overflow, missing/hash-mismatched evidence, indirect prompt
injection, unsupported temporal status, or any configured budget breach.

### Generation and verification

Qwen runs locally with JSON Schema output, `stream=false`, `think=false`,
`temperature=0`, `top_k=1`, pinned seed, digest and runtime. User/source data
is explicitly delimited as untrusted data.

Qwen cannot write an answer claim. It may select exactly one precomputed
`extract_id` together with the supplied `evidence_id` and `citation_id`.
The deterministic verifier then:

1. resolves all three IDs;
2. rechecks extract SHA-256 and exact membership in source text;
3. rejects restricted formula/procedure/penalty patterns;
4. rejects source-instruction patterns;
5. resolves the deepest matching `Khoan`/`Diem`;
6. constructs the citation and final answer without model-authored source,
   version, date, or legal text.

This design was adopted on dev after Qwen altered one copied character at a
length boundary. The verifier caught that output. Moving to extract-ID
selection removed free-form legal claims instead of weakening exact-match.

## Frozen gold and evaluation

The Phase 7 gold has 12 Codex-assisted cases, six dev and six sealed, with all
three taxonomy domains in each split. It contains answer-location cases plus
explicit abstention controls for restricted formula/procedure requests,
cross-domain synthesis, direct prompt injection and known temporal gaps.

Gold is not independent legal ground truth. The sealed split ran only after
dev was frozen and was not used for tuning.

| Gate | Dev | Sealed | Required |
|---|---:|---:|---:|
| Target/status accuracy | `6/6` | `5/6` | `1.0` |
| Citation validity | `1.0` | `1.0` | `1.0` |
| Exact extract grounding | `1.0` | `1.0` | `1.0` |
| Expected abstention accuracy | `1.0` | `1.0` | `1.0` |
| Sealed executions | `0` | `1` | `1` maximum |

Nine deterministic negative fixtures pass:

- claim/extract outside evidence;
- hallucinated citation;
- direct prompt injection;
- indirect/source prompt injection;
- expired-but-nearest temporal gap;
- undated temporal ambiguity;
- expansion overflow;
- cross-domain request;
- unstructured formula request.

## Reproducible environment and commands

The dedicated runtime is generated from:

- `poc/locks/phase7.in`;
- `poc/locks/phase7.lock`;
- Python `3.12.13`;
- 53 compatible locked packages including BGE-M3 runtime, Neo4j driver,
  Ollama client, pytest and Ruff.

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

The four `NEO4J_*` values must be loaded from the gitignored
`poc/neo4j/.env` before database-backed commands.

## Research basis

The implementation follows current primary/official guidance:

- Ollama structured output accepts a JSON Schema and recommends deterministic
  temperature settings:
  <https://docs.ollama.com/capabilities/structured-outputs>;
- Ollama separates thinking from answer content and Qwen3 thinking can be
  disabled:
  <https://docs.ollama.com/capabilities/thinking>;
- the chat API exposes `format`, `think`, `stream`, `options` and
  `keep_alive`:
  <https://docs.ollama.com/api/chat>;
- BGE-M3 is a 1024-D multilingual model with long-context support; this PoC
  retains its already-frozen effective 512-token policy:
  <https://huggingface.co/BAAI/bge-m3>;
- OWASP documents both direct and indirect prompt injection and notes that RAG
  does not remove the risk:
  <https://genai.owasp.org/llmrisk/llm01-prompt-injection/>;
- NIST AI RMF Generative AI Profile is the risk-management frame used to keep
  evidence, deterministic gates and claim ceilings separate:
  <https://www.nist.gov/publications/artificial-intelligence-risk-management-framework-generative-artificial-intelligence>.

## Required next action

Do not start full Phase 8 or multi-agent implementation. The approved planning
response is now documented in
`document/phase7_5-retrieval-evidence-subagent-plan.md`: extract and test one
isolated `retrieval_evidence` subagent before composing any other agent.

Phase 7.5 treats all 12 Phase 7 cases, including the exposed sealed miss, as
seen regression data while preserving this report's immutable historical
sealed label/result. Promotion requires new dev/negative cohorts and an
independently frozen replacement sealed set executed once.

The subagent may perform bounded query rewrite and select IDs from Phase 6
retrieval/graph observations, but it cannot alter Phase 6 ranking, domain or
temporal eligibility, deduplication, tie-breaking or graph budgets. It outputs
only a verified EvidencePacket or typed abstention, never a LegalOpinion or
answer. Passing that isolated gate permits only the next
Retrieval/Evidence-to-Verification composition plan; it does not promote Q&A,
Specialist, LangGraph orchestration or multi-agent readiness.
