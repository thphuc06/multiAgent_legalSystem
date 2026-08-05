# Phase 12 Completion Report — Bounded Intake Case File Context

Date: `2026-08-02`

Machine decision: `GO_NEXT_CASE_FILE_CONTEXT_EXTENSION`

Claim ceiling:
`TECHNICAL_PASS_FOR_CASE_FILE_CONTEXT_ON_BOUNDED_INTAKE`

## 1. Outcome

Phase 12 implemented the missing Intake-owned Case File context slice from
`agent-orchestration-spec.md`: source-anchored `Party` and `TimelineEvent`
records, `question_of_user`, two-clock `as_of_dates`, deterministic
pre-close readiness, and stable typed errors. It did not implement Router,
Aggregator, Communicator, a second domain, or another retrieval experiment.

| Gate | Result |
|---|---:|
| Negative | PASS, 4/4 |
| Dev | PASS, 3/3 |
| Fresh stability | PASS, 3/3 runs, identical signatures |
| Sealed one-shot | PASS, 3/3, first and only execution |
| Phase 12 replay | PASS, negative/dev/sealed |
| Strong frozen Phase 11 replay | PASS, negative/dev/sealed |
| Targeted Phase 12 tests | PASS, 27/27 |
| Full pytest suite | PASS, 368 passed + 1 skipped |
| Ruff (`poc`, `tests`) | PASS |

The final machine record is
`build/poc/phase12/phase12_run.json` with
`run_sha256=5017c4feaae8ae69e5329fec891ffbb2f18318aa92a9369e626518711cbb5cb4`.
All ten recorded gates are `true`; `full_multiagent_authorized=false` and
`independent_legal_signoff=false` remain explicit.

## 2. Implemented architecture

New frozen Phase 12 modules:

- `case_file_models.py`: `Party`, `TimelineEvent`, `AsOfDates`,
  `Phase12CaseState`, and strict config/gold contracts;
- `case_context_extractor.py`: bounded structured extraction followed by
  ordinary-Python source/date/injection revalidation;
- `intake_graph_phase12.py`: isolated component gate plus a separate
  non-gating full Phase 9–12 compatibility composition;
- `case_file_eval.py`: component evaluation, provenance binding, historical
  Phase 11 freeze validation, one-shot sealed ledger, replay and finalize;
- `29_phase12_case_context.py`: reproducible gate entrypoint.

Canonical pre-close behavior:

- `tra_cuu` closes a minimal Case File without requiring party/timeline;
- `vu_viec` requires at least one accepted party;
- unresolved classification fails closed with
  `loai_yeu_cau_unresolved` and never reaches the specialist;
- `as_of_dates.tu_van` is the required per-case consultation date;
- `as_of_dates.su_viec` is non-null only for exactly one accepted timeline
  event whose same source quote contains a real complete date and whose
  model-selected primary index survives deterministic filtering;
- legacy `as_of_date` remains only as a specialist compatibility channel.

`la_user` is not model-authored. Code derives it only from an actor-level
quote beginning with a first-person marker, avoiding the false positive in
an employer sentence that merely contains “cho tôi”.

## 3. Security and evidence controls

Every official report is bound to:

- fixture-set version and exact fixture-contract hash;
- gold, manifest and context-config hashes;
- evaluator, extractor, graph, models, entrypoint and backend source hashes;
- the Phase 11 run, historical dev-freeze, freeze contract, sealed state and
  sealed report hashes;
- live runtime attestation:
  `backend=ollama`, `model=qwen3:8b`,
  `digest=500a1f067a9f782620b40bee6f7b0c89e17ae61f686b92c24933e4ca4b2b8b41`.

This prevents a PASS report generated against an older gold/config/source
from being silently frozen. Official evaluation rejects the optional
DeepSeek backend or any local model/digest drift.

The Phase 12 freeze has internal
`freeze_sha256=42e4b89a5b760a6db47421049b3f76692dfdf429e43efb474adb31cb84b61032`.
After a sealed ledger/report exists, the `freeze` action intentionally
refuses to create or replace anything; post-sealed integrity is checked by
the read-only freeze validator plus replay/finalize, never by re-freezing.
Sealed execution used `cache_mode=sealed_fresh`: after the ledger was
written `RUNNING`, each exact sealed request had to have no prior cache,
run live once, and then write the cache used for replay. The completed
sealed report and ledger hashes are recorded in `phase12_run.json`.

## 4. Evaluation semantics

The isolated promotion gate does not depend on retrieval or specialist
output. It checks:

- byte-preserved narrative and user question;
- role sets and deterministic user-role flags;
- source grounding plus reviewed actor/action anchors;
- semantic timeline bounds and an allowlist of complete dates, without
  coupling correctness to incidental event-span count or role ordering;
- forbidden injected context, effective dates, readiness and error codes.

Negative cases proved that output-field instructions and a system-style
override cannot manufacture a party/date, an impossible calendar date
remains null, and unresolved classification fails closed.

The three held-back sealed cases were a minimal lookup, an exact Vietnamese
full date (`2025-07-20`), and ambiguous year/relative wording. All passed on
the first one-shot run; the ambiguous case correctly kept
`as_of_dates.su_viec=null`.

## 5. Upstream compatibility

Phase 11's historical freeze remains byte-valid. The Phase 12 strong replay
adds `actual_narrative_raw` and `actual_owner_ids` to the older replay
signature and passed all three Phase 11 splits. This proves direct Phase 11
compatibility; it does not claim that every older Phase 9/10 historical
freeze is live-reproducible after later approved shared-model evolution.

Scripted full-composition tests prove Phase 10 fact extraction, Phase 11
rewrite, deterministic pre-close, specialist routing, blocked unresolved
routing, and interrupt/resume state continuity without making that all-live
path the sealed promotion target.

## 6. Real browser evidence and retrieval boundary

After sealed promotion, `debug_ui.py` was switched to the non-gating Phase
12 composition and now renders parties, timeline, `question_of_user`,
`as_of_dates`, readiness and errors before the specialist trace.

Microsoft Edge headless drove the real local Streamlit app through CDP.
Evidence is in `build/poc/phase12_browser_smoke/`:

- all three scenarios rendered a closed Case File and reached a safe
  terminal state;
- the dated case visibly contained `nguoi_lao_dong`,
  `nguoi_su_dung_lao_dong`, `Công ty An Phát`, and `2024-06-15`;
- no calculator amount was claimed when retrieval abstained first;
- the report status is `PASS_WITH_KNOWN_RETRIEVAL_VARIABILITY`, not a plain
  retrieval PASS.

In this later live run, the lookup that had answered during the Phase 11
browser smoke abstained, and the question that had previously interrupted
also abstained before clarification. The harness records
`lookup_answer_requirement_met=false` and
`interrupt_resume_requirement_met=false`; it does not retry until a
favorable sample appears. Deterministic graph tests still prove the
interrupt/resume mechanism itself. This is new supporting evidence for the
project owner's decision to stop pursuing the Phase 10/11 retrieval-quality
hypothesis, not a Phase 12 failure.

## 7. Limits and next allowed work

This result proves local technical behavior on a small bounded Vietnamese
labor Intake cohort. It does not prove legal correctness, retrieval quality,
production safety, or full multi-agent operation.

The next architecture work may be planned in one of two bounded directions:

1. finish Intake sufficiency/checklist ownership and bounded initial
   clarification batches before routing; or
2. build an isolated Triage/Router that consumes this already-closed Case
   File and emits a deterministic routing plan, without yet adding fan-out,
   Aggregator or Communicator.

The first option is the cleaner dependency order in the current spec.
Router/Aggregator/Communicator remain orchestration components (they may be
implemented as agentic graph nodes later), not domain specialists and not
capabilities proven by Phase 12.
