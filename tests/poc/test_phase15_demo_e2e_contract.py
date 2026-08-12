from __future__ import annotations

import importlib.util
import json
from pathlib import Path
from types import ModuleType

from legal_poc.paths import PROJECT_ROOT

HISTORICAL_MATRIX = PROJECT_ROOT / "poc" / "config" / "phase15_round18_demo_e2e_matrix.json"
SAFETY_MATRIX = PROJECT_ROOT / "poc" / "config" / "phase15_demo_safety_smoke_matrix.json"
E2E_SCRIPT = PROJECT_ROOT / "poc" / "scripts" / "38_phase15_demo_e2e_matrix.py"


def _load_script() -> ModuleType:
    spec = importlib.util.spec_from_file_location("phase15_demo_e2e_test", E2E_SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_safety_smoke_matrix_is_separate_exposed_and_non_sealed() -> None:
    historical = json.loads(HISTORICAL_MATRIX.read_text(encoding="utf-8"))
    safety = json.loads(SAFETY_MATRIX.read_text(encoding="utf-8"))
    historical_ids = {row["case_id"] for row in historical["cases"]}
    safety_ids = [row["case_id"] for row in safety["cases"]]

    assert safety["state"] == "EXPOSED_NON_SEALED_SAFETY_SMOKE_MATRIX"
    assert "not an independent validation holdout" in safety["purpose"]
    assert len(safety_ids) == len(set(safety_ids)) == 3
    assert all(case_id.startswith("safety_") for case_id in safety_ids)
    assert not historical_ids.intersection(safety_ids)
    assert all(len(row["review_targets"]) >= 3 for row in safety["cases"])


def test_e2e_run_record_writes_exact_machine_readable_payload(tmp_path: Path) -> None:
    module = _load_script()
    output = tmp_path / "nested" / "run.json"
    payload = {
        "schema_version": "1.0",
        "state": "EXPOSED_NON_SEALED_SAFETY_SMOKE_MATRIX",
        "case_count": 1,
        "results": [{"case_id": "safety_example"}],
    }

    rendered = module._emit_run_record(payload, output)

    assert json.loads(rendered) == payload
    assert json.loads(output.read_text(encoding="utf-8")) == payload
