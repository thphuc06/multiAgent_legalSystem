# Round 21 DeepSeek qrel annotation contract

Date: `2026-08-08`

Scientific label: `API_ASSISTED_SYNTHETIC_PILOT`

This is a new annotation execution over the already frozen Round-20 synthetic
queries and assessment pool. It is not expert-human ground truth, official
blind validation, legal advice, or authorization to implement Round 18. The
Round-20 v1-v5 manifests and the single valid Qwen assessor row remain immutable
audit artifacts and are not inputs to this execution.

## 1. Frozen inputs and stop boundary

- Synthetic evaluator bundle:
  `34d72c481a34e2afe6ab266c2a6d07b5fae79dfacc4a30ebd72e3ec0401a80b4`.
- Query package:
  `7706bdc94f3e0ba22ecc576212af6a8996f0d06a458ef23aaca0771d86bcc631`.
- `queries.jsonl` SHA-256:
  `91401f45e35619692ad85ad13b9d9e2b7cedb1850ccef12dda4c5f0ba83c2a9e`.
- Assessment pool:
  `7be9c395f41f5dfe529a19b977352bf8c2d801103c52f935a729d610bd93da4f`.
- `assessment_pool.jsonl` SHA-256:
  `9672af7e243ad638f0eaf96a7bf0e6674d817fdca426ca695c1064ab26386099`.

The transport smoke test and unit tests must pass before the runner may read
`assessment_pool.jsonl` or create the Round-21 freeze manifest. If smoke fails,
the execution stops. After any real assessor or adjudicator row exists, the
script, prompts, schema, timeout, retry policy, role IDs, candidate-order seeds,
short-key mapping and token budgets are immutable. Any drift fails closed.

## 2. Backend contract

- Provider: DeepSeek API, OpenAI-compatible Chat Completions endpoint
  `https://api.deepseek.com/v1/chat/completions`.
- Model: exactly `deepseek-v4-flash`; no Qwen/Ollama call exists in the Round-21
  runner.
- Required process environment: `LLM_BACKEND=deepseek` and a nonempty
  `DEEPSEEK_API_KEY`. The key is never printed, logged, hashed or persisted.
- Every request sets `thinking={"type":"disabled"}`,
  `response_format={"type":"json_object"}`, `temperature=0`, and `stream=false`.
- The runner makes direct fail-closed API calls. It does not call the default
  DeepSeek cache; no request or response is written under
  `build/poc/llm_experiments/deepseek/cache`.
- DeepSeek exposes neither a pinnable model digest nor a request seed and does
  not promise determinism. The manifest must record both limitations and must
  not contain a fabricated `generator_digest`, seed, or official sealed
  reproducibility claim.

Frozen transport limits: 180-second HTTP timeout, at most three total identical
attempts for one request hash across all resumes, assessor `max_tokens=2048`,
adjudicator `max_tokens=4096`. Non-200 status, model-name mismatch, missing
choice/content, `finish_reason != "stop"`, invalid JSON or invalid semantic
schema is a failed attempt. There is no fallback. The private failure ledger
records only request hash, role, query key, attempt number, failure category,
HTTP status when available and response-content hash when available; it never
stores the API key or invalid response text.

## 3. Candidate transport and independent roles

Execution identities and deterministic candidate-order seeds are:

| Role ID | Seed |
|---|---:|
| `round21_deepseek_assessor_a` | `202608082101` |
| `round21_deepseek_assessor_b` | `202608082102` |
| `round21_deepseek_adjudicator` | `202608082103` |

For each `(role, query_key)`, candidates are shuffled with the role seed XOR the
first 64 bits of `query_key`, then numbered `c001`, `c002`, ... . The mapping
from short key to `pool_item_id` is recomputed only inside the private execution
process and is never placed in a prompt, model response or public artifact.
Assessors A and B therefore receive independent candidate orders and never read
one another's output.

Each assessor sees source document, Điều title and a deterministic query-focused
excerpt of at most 320 characters for every candidate. It returns one JSON
object:

```json
{
  "grades": {"c003": 3, "c017": 1},
  "manual_research_needed": false,
  "assessment_note": "brief note"
}
```

Omitted keys are grade 0. JSON object keys are unique by construction. The
validator rejects missing or additional top-level fields, an unknown/malformed
key, a non-integer or out-of-range grade, any raw 64-hex identifier anywhere in
the response, or absence of grade 3 when `manual_research_needed=false`.

## 4. Adjudication

The adjudicator runs for every query, even when assessors agree. Assessor maps
are translated in memory into the adjudicator's independent short-key order.
The adjudicator receives both maps, a compact at-most-220-character view of the
whole pool, and an at-most-1,800-character evidence view only for the union of
assessor positives. Its positive-only object is keyed by the adjudicator short
key:

```json
{
  "grades": {
    "c003": {
      "grade": 3,
      "minimal_evidence_quote": "exact quote",
      "effective_date_rationale": "temporal rationale",
      "reason": "why this provision governs"
    }
  },
  "manual_research_needed": false,
  "assessment_note": "brief note"
}
```

Every evidence/rationale/reason field must be nonempty, and the normalized
minimal quote must occur in the corresponding full candidate text. Unknown
keys, raw UUID-like hashes, invalid grades and a missing grade 3 under a false
manual flag are rejected. Omitted candidates are grade 0.

## 5. Persistence, resume and qrels

All machine-readable Round-21 artifacts stay in the external private directory:

- `round21_deepseek_transport_smoke.json`;
- `round21_deepseek_annotation_manifest.json`;
- `round21_deepseek_failure_ledger.jsonl`;
- `round21_deepseek_assessor_a.jsonl` and `_manifest.json`;
- `round21_deepseek_assessor_b.jsonl` and `_manifest.json`;
- `round21_deepseek_adjudicated.jsonl` and `_manifest.json`;
- `round21_deepseek_qrel_build_summary.json`;
- the frozen evaluator's `qrels.jsonl` and subsequent private seal/run outputs.

Each accepted row stores its request hash, response-content hash and mapping
hash. Resume recomputes and validates those values before skipping a row;
duplicate query rows, altered rows, request drift or more than three recorded
failures for a request fail closed. A completed manifest hash-locks its output.
No Round-20 assessor output is read, changed, deleted or appended.

Qrels use the assessor/adjudicator role slots already declared in the sealed
Round-20 query package solely to satisfy its immutable schema. The Round-21
manifest records the explicit one-to-one mapping from those frozen slots to the
new DeepSeek execution identities; no claim is made that Round-20 Qwen roles
performed these judgments.

After qrel construction, run only the frozen evaluator's read-only
`validate-private`. If it rejects missing grade 3, temporal eligibility,
evidence, novelty or any other invariant, retain all artifacts unchanged and
stop. Do not repair labels. On validation success only: `seal-private`, then
one `run-private` action (which internally executes exactly three repetitions
of global RRF, Round 16 and Round 18), then exactly one `score-private` action.

## 6. Interpretation

The final public status must be exactly one of `POC_SIGNAL_PASS`,
`POC_SIGNAL_INCONCLUSIVE`, `POC_SIGNAL_FAIL`, or
`ANNOTATION_EXECUTION_FAILURE`. Even if every frozen retrieval gate passes, the
result is only a POC signal because both queries and qrels are synthetic and a
single API model family supplies the qrels. Human legal validation is required
before implementation or resealing.
