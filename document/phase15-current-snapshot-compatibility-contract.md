# Phase 15 current-snapshot compatibility contract

Date: 2026-08-08

## 1. Purpose and status

This contract permits one additive live-E2E path over the current Neo4j/build
snapshot after the frozen Phase 7.5 runtime correctly rejected that snapshot as
different from the one it originally sealed.

The path is explicitly `NON_SEALED_POC_ONLY`, with claim scope
`TECHNICAL_LIVE_E2E_COMPATIBILITY_ONLY`. It cannot produce or imply
`SEALED_PASS`, legal validation, Round-18 authorization, or production
readiness.

## 2. What is pinned

The machine-readable source of truth is
`poc/config/phase15_current_snapshot_compatibility.yaml`, profile ID:

`d0219ae41f03a4204f938b4103366ef5a522b18d6f630391a85f0317370eeda3`

The profile self-hashes its complete canonical content excluding only the
`profile_id` field. It pins the complete Phase 7.5 R2 retrieval behavior config,
the current Phase 7 input contract, and every downstream retrieval,
verification, specialist, fact-catalog, formula, config, gold, manifest, and
report artifact consumed by this stack. Validation currently covers 22 file
hash entries.

Any content change, missing artifact, path escape, or profile edit without a
new self-hash fails closed before the legal request is processed.

## 3. Allowed compatibility transformation

The effective retrieval config is derived as follows:

1. Load the pinned `phase7_5_retrieval_agent_r2.yaml` file.
2. Preserve every retrieval behavior field unchanged.
3. Replace only its stale `input_contract` with the separately pinned current
   Phase 5–7 snapshot contract.
4. Revalidate generator, `top_k`, embedding device, manifests, database content
   hash, and all artifact hashes against the constructed Phase 7 runtime.

This is not a retrieval modification. In particular, no ranking weight,
threshold, query rewrite rule, candidate generation rule, index, corpus, or
embedding is changed.

## 4. Execution restrictions

- Backend is Ollama with the already pinned Qwen generator digest.
- Cache mode is always `bypass`; replay/read-write modes are rejected.
- Compatibility state is in-memory only. The live test writes no question,
  retrieved evidence, or answer trace to disk.
- Any future output must remain under the dedicated
  `build/poc/phase15_compatibility` namespace.
- Frozen Phase 7.5/7.6/7.7 constructors and sealed artifacts remain unchanged.
- No `--action sealed` operation is allowed.

## 5. Live result

A real backend run used Neo4j and Ollama for the user-style question “Thời gian
thử việc tối đa là bao lâu theo Bộ luật Lao động?”. The graph completed without
an interrupt:

```text
triage(lao_dong)
  -> intake/rewrite/sufficiency
  -> specialist_lao_dong
  -> single-domain aggregator
  -> final structural verifier
  -> communicator
```

Transport and orchestration succeeded, final structural verification passed,
and the communicator rendered all five required sections. The specialist
returned `EVIDENCE_ABSTAIN`, so the final answer correctly refused to invent a
legal conclusion. This is a successful fail-closed E2E execution, but not a
successful retrieval-grounded answer and not evidence of legal quality.

The live compatibility stack ID was
`e4bcd71c9b7ca65394006da5217c5072029ed60016eabbcb4e7010943e5e8f21`.
It identifies this exact compatibility profile plus runtime contracts; it is
not a sealed evaluation ID.

## 6. What is preserved and what is not claimed

The old sealed snapshot and its reproducibility record are preserved exactly.
The current snapshot is not retroactively declared equivalent to it. Therefore
nothing is lost from the audit history, but official sealed comparability is
intentionally not gained by this path.

Round 18 remains unintegrated. The observed abstention must not be used to tune
retrieval, queries, thresholds, or acceptance gates. Improving answer quality
requires a separately authorized retrieval decision/evaluation or better
grounded specialist behavior under a new preregistered phase.
