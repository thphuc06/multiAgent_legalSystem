# Phase 15.4 — DeepSeek-primary migration report

Date: `2026-08-09`

Status: `IMPLEMENTED_NON_SEALED_ENGINEERING_PRIMARY`

## Outcome

DeepSeek `deepseek-v4-flash` is now the default provider for the active,
non-sealed Phase 9–15 demo. Qwen `qwen3:8b` remains the explicit rollback and
availability fallback. The retrieval successor also falls back when its exact
decision schema is invalid; other stages retain their existing fail-closed
schema behavior. This is an engineering-default migration, not a claim that
DeepSeek has already won an independent quality evaluation.

Historical sealed/frozen artifacts retain their original Qwen identity. No
historical report was re-labelled, re-hashed or re-sealed.

## Implemented contract

- `poc/config/llm_backend_primary.yaml` owns the provider/model/API/runtime
  parameters and rollback identity.
- Unset `LLM_BACKEND` selects DeepSeek; `LLM_BACKEND=ollama` selects rollback;
  every other value fails closed.
- Provider contract version and request content participate in the DeepSeek
  cache key. API output is accepted only as a JSON object; each caller still
  validates its exact Pydantic/closed-set contract.
- Active Phase 9–15 LLM calls, Phase 13.3 dynamic sufficiency, specialist
  decisions and the Phase-15 retrieval planner try DeepSeek first.
- `phase15_4_deepseek_runtime.py` installs the provider-aware retrieval planner
  after the protected Round-18 historical runtime is constructed. Its provider
  contract hash propagates through retrieval, verification and specialist
  runtime identities.
- Debug UI defaults to DeepSeek and includes backend identity in its runtime
  cache, so a backend switch cannot reuse a runtime built for another provider.
- The Phase-15.3 atomic-event tune tooling records provider-specific reports
  and candidate manifests. Existing Qwen search-validation/sealed evidence is
  not reused as DeepSeek evidence.

## Verification

- Focused backend/dynamic/retrieval/successor tests: `33 passed`.
- Additional affected Phase 9–15, protected-artifact, semantic/atomic and
  relation tests passed during the migration.
- Full `tests/poc`: exactly the five pre-existing failures remained; no new
  failure was introduced. They are the known Phase 11→12 frozen drift pair,
  Neo4j total expansion budget, Phase 12→13 upstream drift, and Phase-13
  manifest/hash drift.
- Targeted Ruff checks passed with pre-existing long-line findings excluded.
- One bounded live DeepSeek smoke for Phase-9 intake classification returned a
  schema-valid `vu_viec` decision and wrote a provider-attributed cache entry.

The frozen semantic-frame and protected Round-18 source inventories were also
exercised. The successor design leaves those historical sources untouched.

## Remaining quality gate

DeepSeek is ready as the demo's technical primary, but prompt quality is not
yet scientifically promoted. Before removing Qwen fallback or claiming that
DeepSeek is better, run provider-specific tune diagnostics, ablate prompt
rules, freeze a disjoint search-validation cohort, then request an independent
sealed audit. Do not tune from the search-validation failures.
