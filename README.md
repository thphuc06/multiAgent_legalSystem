# Multi-Agent Legal GraphRAG PoC

PoC này xây một pipeline hỏi đáp pháp luật Việt Nam bằng nhiều lớp kiểm soát:
intake, specialist theo domain, retrieval hybrid/graph, verifier, rồi
communicator sinh câu trả lời tiếng Việt tự nhiên.

Trạng thái hiện tại là demo kỹ thuật single-domain `lao_dong`. Active Phase
9–15 UI dùng DeepSeek primary theo provider contract; Ollama `qwen3:8b` chỉ là
rollback tường minh. Phase-15.6 R2.2 không được nối runtime sau khi Gate H được
owner hoãn. Docker Linux verification hiện đạt health `READY`, focused `64/64`,
full `767 passed, 1 skipped, 5` lỗi lịch sử, ba live E2E case và ba exposed
safety smoke case không lỗi thực thi/provider. Strict health hiện kiểm tra cả
CUDA, BGE-M3 cache, Ollama/model digest và dựng runtime không inference;
`--mode regression` là đường CPU offline riêng. Windows-host runtime vẫn bị
Application Control chặn. Kết quả `ANSWER` chỉ là tín hiệu kỹ thuật, không phải
tư vấn pháp lý đã được luật sư xác nhận.

## Current Architecture

```text
User question
  -> intake / triage / fact extraction
  -> specialist_lao_dong
  -> Phase 7.6 retrieval evidence
       -> BGE-M3 local exact vector retrieval
       -> Neo4j controlled graph expansion
       -> optional Round 18 experimental selector
  -> LegalOpinion
  -> Aggregator pass-through
  -> final structural Verifier
  -> Communicator five-section Vietnamese answer
```

Only the labor specialist is implemented deeply. Non-labor routes stop safely
instead of being silently answered by the wrong specialist.

## Repository Map

- `AGENT.md` - source-of-truth map for agents working in this repo.
- `CLAUDE.md` - compatibility handoff; read `AGENT.md` first.
- `document/` - proposal, phase plans, reports, research journal, and contracts.
- `poc/src/legal_poc/` - PoC runtime modules.
- `poc/scripts/` - build, validation, migration, experiment, and UI scripts.
- `poc/docker/` - test-only Linux CPU/CUDA verification image; not production.
- `poc/config/` - locked configs and runtime profiles.
- `poc/locks/` - pinned dependency locks for phase/runtime environments.
- `tests/` - focused regression and composition tests.
- `data/` and `build/` - local generated/private artefacts; intentionally ignored.

## Quick Start: Current UI

Reference environment: Windows, Python 3.12.13, `uv`, Docker, Neo4j container,
DeepSeek API access, and an NVIDIA/CUDA setup compatible with the pinned Torch
CUDA wheel. Windows Application Control must permit the pinned native wheels.

Create one working environment named `.venv`:

```powershell
uv python install 3.12.13
uv venv --python 3.12.13 .venv
uv pip sync poc\locks\phase7_5.lock `
  --require-hashes `
  --python .venv\Scripts\python.exe
uv pip install --python .venv\Scripts\python.exe streamlit==1.59.1
uv pip check --python .venv\Scripts\python.exe
```

The old `.venv-phase7-5` folder is not required by name. It was the local
runtime used during exploration; keep it only if you want a fallback before
deleting old environments.

Prepare local env files:

```powershell
Copy-Item .env.example .env
Copy-Item poc\neo4j\.env.example poc\neo4j\.env
```

Edit only local secrets/passwords in `.env` and `poc\neo4j\.env`. These files
are gitignored and must not be committed.

Start services:

```powershell
docker compose --env-file poc\neo4j\.env `
  -p legal-poc-neo4j -f poc\neo4j\docker-compose.poc.yml up -d
```

Run the non-mutating preflight before the UI:

```powershell
.\.venv\Scripts\python.exe poc\scripts\47_phase15_demo_health.py `
  --output build\poc\phase15_demo_closeout\health.json
```

Continue only on `READY`. `BLOCKED` identifies missing/import-rejected Python
modules, local configuration, provider contract/credential, profile integrity,
or Neo4j read connectivity without printing secrets or changing services.

If Windows Application Control blocks native wheels, use the scoped Docker
Linux verification route documented in the Phase 15 technical reports. This
route does not claim direct Windows-host readiness.

Run the UI:

```powershell
$env:PYTHONPATH = "poc/src"
.\.venv\Scripts\python.exe -m streamlit run poc\scripts\debug_ui.py
```

## Useful Checks

```powershell
.\.venv\Scripts\python.exe -c "import streamlit, torch, sentence_transformers, neo4j; print(streamlit.__version__, torch.__version__, sentence_transformers.__version__, neo4j.__version__)"
.\.venv\Scripts\python.exe -m pytest -q tests\poc\test_phase15_demo_health.py
.\.venv\Scripts\python.exe -m pytest -q tests\poc\test_phase15_composition.py tests\poc\test_phase15_compatibility.py tests\poc\test_phase15_round18.py tests\poc\test_retrieval_agent.py tests\poc\test_specialist_engine.py
```

To run the full non-live test suite:

```powershell
.\.venv\Scripts\python.exe -m pytest -q tests\poc\
```

5 tests are expected to fail after the suite collects normally, and this is
not a setup problem. Import/DLL policy errors before collection are separate
environment blockers and are not part of these five:

- `test_case_file_eval_phase12.py::test_phase12_config_gold_manifest_counts_and_hashes_validate`,
  `test_case_file_eval_phase12.py::test_phase12_report_contract_rejects_stale_source_or_gold_hash`,
  `test_sufficiency_eval_phase13.py::test_upstream_phase12_contract_validates_against_real_artifacts`,
  `test_sufficiency_eval_phase13.py::test_phase13_config_gold_manifest_counts_and_hashes_validate` —
  Phase 12 sealed on 2026-08-02 and froze a hash of `pyproject.toml` at that
  point. Phase 5-7's later hybrid-retrieval re-seal legitimately changed
  `pyproject.toml` again. Phase 12 cannot be re-frozen after sealing (the code
  enforces this), so this drift check will fail permanently going forward.
  Only offline eval tooling (`poc/scripts/30_phase13_intake_sufficiency.py`
  and this test file) reads this check; the live UI/runtime path never calls
  it.
- `test_neo4j_phase.py::test_every_expansion_budget_fails_closed[total]` —
  a known, documented gap in one direct Neo4j total-budget fixture; see
  `document/phase15-2a-evidence-readiness-diagnostic-report.md`.

Do not run sealed actions casually. Historical sealed/frozen evidence is
documented under `document/` and `poc/README.md`.

## Commit Hygiene

Commit source, configs, tests, locks, and docs. Keep these local only:

- `.env`, `poc/neo4j/.env`
- `.venv/`, `.venv-*/`
- `.claude/skills/`
- `data/`, `build/`
- caches such as `.pytest_cache/`, `.ruff_cache/`, `.codegraph/`

Before pushing, a useful dry run is:

```powershell
git add --dry-run --all
git diff --check
```

## Deeper Documentation

Start with `AGENT.md`, then read `document/poc-final-technical-report.md` for
closeout evidence and `poc/README.md` for phase history.
