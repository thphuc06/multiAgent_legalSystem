# Phase 15 — Round 18 G1 candidate-local temporal audit report

Date: 2026-08-09

Status: `G1_COMPLETE_ROOT_CAUSE_REFINED_BY_G1_1`

Protocol ID:
`e81b93e7943c19a99c608db102756f623215c9fa58522665fa5ff3888846d3ae`

Report ID:
`e3aaf0009bb1412353c50b2ac50bbb939f4165b4294ea36a23c6b9c8bf378da2`

Machine-readable report:
`build/poc/experiments/phase15_round18_generalization/g1_temporal_audit.json`.

## 1. Outcome

The preregistered G0/G1 work completed with outcome:

`AUDIT_COMPLETE_SUPPORT_REQUIREMENT_NOT_ENCODED`

This is a successful diagnostic execution and a planned stop, not a retrieval
pass. All aggregate temporal ambiguities were attributed to one or more ranked
candidates and were reproduced by at least one per-seed expansion. However,
`ExpansionResult` and the current graph relations do not encode whether a
support path is required or optional. The audit therefore reports
`not_encoded` and does not guess a remediation policy.

No retrieval, ranking, expansion, packet, verification, corpus, database,
sealed state, frozen Round-18 implementation, or Round-22 candidate set was
changed.

## 2. Execution contract

- Profiles: `baseline_r2`, then `round18_experimental`.
- Runs: exactly one cache-bypassed run per profile.
- Domain/date: the preregistered labor-domain query at `2026-08-09`.
- Runtime boundary: `build_phase15_specialist_runtime(...)`, which constructs
  the Phase-15 compatibility runtime rather than the drifted direct sealed
  `SpecialistRuntime()` path.
- Live operations: direct `retrieve`, aggregate `expand`, then one `expand`
  per ranked seed.
- Persistence: query text, evidence text, legal IDs, version IDs, source names,
  and document titles were not persisted. Only one-way hashes, counts, roles,
  and safe path/relation codes were written.
- Backend: Qwen/Ollama compatibility stack only; no DeepSeek call and no prompt
  call were made by this audit.

G0 validated the self-hashed preregistration and all nine protected artifact
hashes before G1 execution.

## 3. Results

| Measure | baseline R2 | Round 18 |
|---|---:|---:|
| Ranked seeds | 5 | 5 |
| Candidate articles shared by both profiles | 3 | 3 |
| Aggregate expansion paths | 49 | 12 |
| Aggregate nodes | 79 | 109 |
| Aggregate edges | 44 | 12 |
| Resolved versions | 34 | 0 |
| Aggregate temporal gaps | 5 | 85 |
| Direct seed gaps | 0 | 5 |
| Support gaps | 5 | 80 |
| Unattributed aggregate gaps | 0 | 0 |
| Aggregate gaps absent from all per-seed runs | 0 | 0 |
| Per-seed-only unique gaps | 2 | 0 |
| Expansion overflow | false | false |

All observed ambiguities were `gap`; no `overlap` was observed.

Baseline's five aggregate gaps were all exact support path nodes connected by
`DAN_CHIEU`. They were attributable only to ranks 3 and 5. Candidate-local
expansion produced two additional unique gaps that the combined expansion did
not report, demonstrating that multi-seed expansion is not a simple set union
of isolated expansions.

Round 18 produced five exact seed-owner gaps—one for every ranked seed—and 80
support gaps. Eleven support gaps matched exact path nodes and 69 matched the
same provision-family containment semantics used by the current expansion
code. Candidate rank 5 accounted for 64 of the aggregate gaps; the remaining
gaps were distributed across the other candidates, with one support owner
shared by ranks 1 and 4. The Round-18 selection trace remained
`SAME_NOMINEE`, with no triple consensus and no swap.

## 4. Interpretation

### Post-G1 correction: Round-18 date adapter

A later two-query live diagnostic found a deterministic adapter defect that G1
had measured but not isolated. Baseline `Phase6RetrievalTools.expand` converts
the ISO consultation-date string to `datetime.date` before calling the Neo4j
graph. Frozen `Round18OnDemandRetrievalTools.expand` passes the string through
unchanged. The graph therefore resolved zero versions and reported a direct
gap on every Round-18 seed.

An in-memory and then separately contracted successor replay converted only
that boundary value. Round 18 then resolved 29 versions for the bankruptcy
query and 76 versions for the rewritten dismissal query; all direct seed gaps
disappeared. Retrieval reached `EVIDENCE_READY` and verification reached
`VERIFIED` for both. This supersedes the earlier hypothesis that the 0-version
result primarily indicated database or owner/version data drift.

The original G1 counts remain an accurate description of the frozen buggy
profile and report ID. They must not be used as evidence for a candidate-local
temporal-isolation mechanism without accounting for the adapter defect.

The exposed failure is not only a global-gate problem.

Candidate-local isolation could prevent one candidate's optional support gap
from poisoning unrelated candidates, which may help the baseline profile.
But it would not make this Round-18 run answerable: every Round-18 seed itself
had no uniquely resolved current version in graph expansion, and the aggregate
expansion resolved zero versions. Ignoring or dropping support paths would
still leave all five candidates invalid under the current fail-closed temporal
contract.

Support requiredness remains unencoded, but it is no longer the main cause of
Round 18's all-seed temporal abstention in this diagnostic.

The adapter correction alone is not safe for promotion. On the dismissal
query, the corrected successor reached `VERIFIED` but selected Article 40
Clause 2—the employee-duty provision—while the query asks about the employer's
duty and the employee's remedy. The correction would therefore turn a safe
abstention into a structurally grounded but semantically mismatched answer.
Relation-aware selection remains a separate unresolved problem.

The 69 `provision_family` attributions are diagnostic mappings, not proof that
those paths are legally necessary. They mirror the current expansion family's
identifier-containment behavior so the report can explain the running system;
they must not become training labels or runtime exceptions.

## 5. Anti-overfit assessment

The implemented audit introduces no query literal, target provision literal,
expected answer, case-specific vocabulary rule, prompt example, threshold,
rank weight, or new model. Its synthetic unit fixtures use generic identifiers
and cover seed/support attribution, gap/overlap/undated parsing, unmapped
fail-closed behavior, redaction, and report identity.

The single exposed live query is used only for failure characterization. It
cannot support an acceptance or promotion claim. No G2 candidate has been
implemented, so there is currently nothing tuned to this observation.

## 6. Verification

- New focused tests: `8 passed`.
- Phase-15 audit/Round-18/compatibility/date-adapter focused regression:
  `29 passed`.
- Ruff on the new module, CLI, and tests: pass.
- G0 CLI protocol/inventory validation: pass, 9/9 protected artifacts match.
- Live report model re-validation and self-hash: pass.
- Redaction scan: no query prefix, raw article/clause ID prefix, raw version ID
  prefix, or labor-code document title in the persisted report.
- Full `tests/poc` suite: `5 failed, 585 passed, 1 skipped`. The failures are
  exactly the known baseline fingerprint and no new failure appeared:
  `test_phase12_config_gold_manifest_counts_and_hashes_validate`,
  `test_phase12_report_contract_rejects_stale_source_or_gold_hash`,
  `test_every_expansion_budget_fails_closed[total]`,
  `test_upstream_phase12_contract_validates_against_real_artifacts`, and
  `test_phase13_config_gold_manifest_counts_and_hashes_validate`.

No sealed artifact was regenerated to address those pre-existing failures.

## 7. Decision required before a promoted successor

G2–G5 remain unauthorized. A safe next step requires a policy/data decision,
backed by a broader independent inventory, on all of the following:

1. how a support edge/path is marked required versus optional;
2. whether the marker belongs in curated graph data, relation metadata, or a
   separately reviewed artifact with provenance;
3. how retrieval metadata owner/version eligibility is reconciled with graph
   owner/version resolution;
4. how to validate this across all three deep domains and temporal slices
   without using the exposed query as an acceptance target.

The generic date adapter is now available only through the non-UI,
non-sealed `round18_date_compatible` diagnostic successor documented in
`phase15-round18-date-compatibility-successor-report.md`. It must not be
promoted until relation-aware selection prevents the Article-40 subject
mismatch on independent validation. The frozen Phase 6/7 and Round-18
implementations remain unchanged.
