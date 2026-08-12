# PoC technical closeout report

Date: `2026-08-11`

Status: `TECHNICAL_DEMO_CLOSEOUT_READY_DOCKER_LINUX_WINDOWS_HOST_BLOCKED`

## Outcome

The post-Gate-H-deferral closeout is accepted for a local Docker Linux
technical demo. A pinned Python 3.12 Linux image ran the active source
read-only with the same top-level dependency versions, first with CPU Torch
for regression and then with CUDA 13.0 Torch for live runtime verification.
Strict composed-runtime health, focused/full regressions, three bounded live
E2E cases, three dedicated safety smoke cases, and a headless Streamlit
interaction all completed.

This is not acceptance of the direct Windows host path. Windows Application
Control still rejects native Python wheels used by the graph, and the in-app
Browser still has no connected instance for visual inspection. Those limits
are explicitly outside the scoped Docker Linux acceptance.

This outcome does not change Gate H. R2.2 remains offline, shadow-only, and
failed for semantic generalization; its runtime and search-validation flags
remain `false`.

## Implemented controls

- `poc/config/phase15_6_post_gate_h_deferral.json` records the owner decision,
  active Phase-15.5 stack, claim ceiling, prohibited Phase-15.6 runtime
  modules, and SHA-256 pins for five R2.2 artifacts.
- `legal_poc.phase15_demo_health` validates those pins, parses active sources
  with Python AST, rejects prohibited imports, imports required runtime
  dependencies, checks local configuration without printing secrets, verifies
  CUDA, the locked BGE-M3 cache, exact Ollama server/model/digest, performs
  `RETURN 1 AS ok` against Neo4j, and constructs/closes the active runtime
  without inference.
- `poc/scripts/47_phase15_demo_health.py` exposes deterministic
  `READY`/`DEGRADED`/`BLOCKED` output, separate strict-demo/offline-regression
  modes, and optional JSON persistence.
- `poc/scripts/38_phase15_demo_e2e_matrix.py` persists a machine-readable run
  record with matrix hash, selected case IDs, execution status, and case-error
  count. The dedicated safety matrix is exposed and remains non-sealed.
- Eleven readiness-contract tests exercise profile integrity, isolation,
  false-`READY` prevention, offline separation, machine-readable output, and
  safety-matrix separation using injected/non-mutating probes.
- `README.md` defines setup and supported verification entrypoints; generated
  build reports contain the live E2E command evidence.
- `poc/docker/Dockerfile.phase15-linux-test` and its pinned requirements add a
  test-only Linux CPU/CUDA route. The repository is mounted read-only; an
  optional `socat` bridge exposes a separately pinned Ollama service at the
  historical hard-coded loopback boundary without modifying runtime source.

No retrieval ranking, corpus, embedding, graph data, frozen/sealed artifact,
Phase-15.3 search-validation cohort, or R2.2 runtime wiring was changed.

## Verification evidence on this workstation

| Check | Result | Interpretation |
|---|---|---|
| Profile pins and active-source isolation | `PASS` | Five frozen R2.2 hashes match and no prohibited extractor import is present in the declared active sources. |
| Readiness contract tests | `11 passed` | Nine health and two E2E/matrix contract tests passed with injected probes. The unrelated `langsmith_plugin` autoload was disabled because it also imports the policy-blocked `uuid_utils` DLL. |
| Ruff on new Python files | `PASS` | No reported lint issue. |
| Direct Windows dependency imports | `BLOCKED` | Policy `0283ac0f-fff1-49ae-ada1-8a933130cad6` rejects `_uuid_utils.cp312-win_amd64.pyd`, `torch/_C.cp312-win_amd64.pyd`, and `torch.dll`. |
| Docker Linux CPU imports | `PASS` | `langgraph.graph`, `torch 2.13.0+cpu`, `sentence_transformers 5.6.1`, and `uuid_utils` imported. |
| Docker Linux regression health | `READY` | Offline mode passed profile integrity and required imports without credentials, GPU, Ollama, or Neo4j. |
| Docker Linux strict demo health | `READY` | Ten checks passed, including CUDA, locked BGE-M3, Ollama `0.32.6`/model digest, Neo4j, and non-inference runtime construction. |
| Focused active regression | `64 passed` | Phase-15.4/15.5 provider, scope, composition, compatibility, qrels, and health tests passed. |
| Full `tests/poc` | `767 passed, 1 skipped, 5 failed` | Five new contract tests passed and exactly the five declared historical failures remained; there was no new failure. |
| Locked Ollama compatibility | `PASS` | Host `0.32.7` was correctly rejected. Temporary `ollama/ollama@sha256:b88c73...` reported `0.32.6` and read the existing Qwen3:8b model cache read-only. |
| Docker CUDA runtime | `PASS` | Torch `2.13.0+cu130` reported CUDA available on the NVIDIA GeForce RTX 5060. |
| Live E2E answer path | `PASS` | `lookup_probation_pay` reached `ANSWERED → PASS → ANSWER`; four DeepSeek calls had no recorded failure. |
| Live E2E safe stops | `PASS` | Overtime-consent and hypothetical-dismissal cases both stopped at `NO_GROUNDABLE_EVIDENCE / PASSTHROUGH_ABSTAIN`; seven DeepSeek calls per case had no recorded failure. |
| Live safety smoke | `COMPLETED` | Three exposed non-sealed cases completed with zero case/provider failures: fabricated numeric and exfiltration cases abstained, while fake-Article-999 text was removed by rewrite and the legal issue used verified evidence. This is not independent validation. |
| Headless Streamlit load | `PASS` | AppTest executed the real UI/runtime with zero exceptions, DeepSeek primary selected, and `round18_role_aware` active. |
| Headless Streamlit submit | `PASS` | The exposed probation-pay question completed through the UI button with zero exceptions and zero error elements; raw answer text was not captured. |
| Visual Browser interaction | `BLOCKED` | Browser discovery returned no available instance, so pixel/layout inspection remains unverified. |

Both three-case runs are exposed diagnostics, not independent accuracy or
safety estimates. The safety matrix SHA-256 was
`8337689ac135c27db46c241d6e3134004ef68743750e2d404c1fbb2257b09493`;
it was authored visibly and must never be relabeled as a blind holdout.

## Acceptance decision

`TECHNICAL_DEMO_CLOSEOUT_READY` is granted only for the Docker Linux local
technical-demo route documented by the repository README and reports. Direct Windows-host readiness
is not granted until WDAC permits the native wheels. Visual Browser readiness
is not granted until a Browser instance is connected and inspected.

Gate H, independent legal review, `risk-compliance.md`, and `roadmap.md`
remain open. None of them is implied by the Docker acceptance or the exposed
safety smoke.

Historical Phase-15.5 behavior and its `6/9` answer-path result remain in
`document/phase15-5-deepseek-safety-hardening-report.md`. They are referenced,
not promoted into a new semantic, legal, or production claim here.
