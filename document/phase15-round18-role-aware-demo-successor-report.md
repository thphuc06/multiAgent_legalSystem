# Phase 15 Round-18 role-aware demo successor report

Date: 2026-08-09  
State: `NON_SEALED_DEMO_SUCCESSOR`  
Profile: `round18_role_aware`

## Outcome

`round18_role_aware` is now the default retrieval profile in
`poc/scripts/debug_ui.py`. The UI still exposes `baseline_r2`, frozen
`round18_experimental`, and `round18_date_compatible` for comparison. This is
only the debug-UI POC default. It is not a blind-validation pass, legal
validation, or production approval.

No Phase 6/7 or Phase 13 sealed/frozen state was edited or regenerated.

## Root cause of the subject inversion

For the rewritten employer-dismissal question, frozen Round 18 already had
Article 41 in its top five, but Article 40 was top-1. Article 41 was then made
unusable because expansion treated an incoming reference from an older source
as a required temporal dependency. The retrieval planner consequently saw a
high-overlap Article 40 packet and selected the employee's duty instead of the
employer's duty. The verifier checks structure, temporal integrity, quote and
provenance; it does not independently score duty-holder semantics.

## General successor rules

The successor does not contain query or provision exceptions.

1. Incoming `DAN_CHIEU` paths are treated as context rather than temporal
   dependencies. Seed gaps, amendments/replacements and outgoing dependencies
   remain fail-closed.
2. For an explicit obligation/responsibility question, candidate article
   titles expose the duty holder. A matching article may be promoted only if it
   is already in Round 18's top five. Existing authority metadata prefers a
   `bo_luat`/`luat` candidate over a `thong_tu`; phrase overlap chooses the best
   owner inside the article.
3. The conclude planner sees the indexed article heading together with a child
   clause. This prevents polarity loss such as reading a clause under “Những
   hành vi ... không được làm” as permission. The verified packet is not
   mutated.
4. Uncited numeric article locators are hidden only from the conclude model's
   observation; the original packet and output guard remain unchanged.
5. User-facing citation quotes are selected by overlap with the question and
   answer instead of always using the first extract. A mechanically truncated
   document title ending in `số` is completed from its source number metadata.

## Live exposed E2E matrix

All automated runs used the official Qwen/Ollama path and the Phase 15
compatibility runtime. The matrix is visible tune/debug data, not an independent
holdout.

| Case | Result | Finding |
|---|---|---|
| Employer dismisses without notice | `ANSWER`, verifier `PASS` | Article 41(1); employer remains actor; one checklist round |
| Employee resigns without notice | `ANSWER`, verifier `PASS` | Minimal pair selects Article 40(2), not employer duty |
| Bankruptcy wage priority | `ANSWER`, verifier `PASS` | Article 48(2); previous Round-18 abstention is removed |
| Probation pay | `ANSWER`, verifier `PASS` | Article 26; 85%; no clarification |
| Original diploma retention | `ANSWER`, verifier `PASS` | Article 17(1); heading context corrected a live polarity inversion |
| Overtime with “cách tính” in a background clause | safe abstention | Sealed Phase-7 regex treats any `cách tính` mention as restricted intent |
| Overtime consent-only wording | `ANSWER`, verifier `PASS` | Dynamic path runs, but asks tautological facts and final evidence is Article 105 rather than the more direct Article 107 |
| Wage + social insurance + termination | `ANSWER`, verifier `PASS` | Dynamic path covers all topics in prose, but asks answer-seeking questions and Article 41 alone does not ground every pre-existing debt claim |
| Threatened future dismissal | safe abstention | Rewrite preserves “threatened/not yet happened”; retrieval is not direct enough to answer |

## Remaining blockers and demo guidance

- Do not use the overtime cases as a positive demo yet. One wording hits the
  sealed restricted-intent regex; the other exposes weak dynamic evidence and
  question generation.
- The multi-issue selector can return no static checklist and let dynamic
  fallback ask for legal conclusions rather than missing facts. Multi-checklist
  coverage still needs a separate non-sealed design and evaluation.
- The employee-resignation selector still reports an extra employer checklist
  ID, although `depends_on` prevents an extra employer-side question in the
  observed run.
- The final verifier remains structural. Heading preservation fixes one broad
  class of polarity loss; it is not a semantic legal verifier.
- Recommended live demo cases are employer dismissal, employee resignation,
  bankruptcy priority, probation pay, and original-document retention.

## DeepSeek boundary

Automated scripts intentionally reject `LLM_BACKEND=deepseek` because the repo
contract allows DeepSeek only in human-operated debug UI and in explicitly
eligible specialist steps. Phase 9-13 automated evaluation therefore used Qwen.
The UI retains its DeepSeek selector for manual comparison.

## Verification

- Focused regression gate: `49 passed` across role-aware/date-compatible,
  composition, dynamic sufficiency and DeepSeek-scope tests.
- Phase 15 diagnostics after non-sealed contract resync: `9 passed`.
- Full `tests/poc`: exactly the known baseline `5 failed`, with no new failures.
- Debug UI and both diagnostic scripts pass Python compile checks.
- Successor and diagnostic scripts pass Ruff. `debug_ui.py` still has existing
  line-length findings outside this patch; it was not bulk-reformatted.

