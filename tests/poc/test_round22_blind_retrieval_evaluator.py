from __future__ import annotations

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "poc" / "scripts" / "round22_blind_retrieval_evaluator.py"


def _load_module():
    spec = importlib.util.spec_from_file_location("round22_test_module", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_round22_uses_new_manifest_without_changing_frozen_candidate() -> None:
    module = _load_module()
    assert module.base.BUNDLE_MANIFEST.name == (
        "round22_blind_retrieval_evaluator_manifest.json"
    )
    assert module.base.PROTOCOL_PATH.name == (
        "round-22-human-blind-validation-protocol.json"
    )
    assert module.base.ROUND18_DESIGN_HASH == (
        "17dd217907e5529f26220c10bd4789bdedd7a1d0c3a5f107d21a1c969b6ee234"
    )
    assert module.base.CANDIDATE == "body_title_colbert_bm25_consensus_swap"
    assert module.base.PARENT == "round16_authority_unique_dieu_colbert"


def test_round22_bundle_inventory_contains_wrapper_and_report() -> None:
    module = _load_module()
    paths = {path.resolve() for path in module.bundle_dependency_paths()}
    assert SCRIPT.resolve() in paths
    assert module.ROUND22_PROTOCOL.resolve() in paths
    assert module.ROUND22_REPORT.resolve() in paths
