"""Round-22 wrapper for a new human-authored blind evaluation bundle.

It reuses the frozen Round-18 mechanism and unchanged retrieval artifacts but
creates a new bundle manifest instead of overwriting the unreproducible
Round-19/20 manifests.  Private query and qrel actions remain those of the
original evaluator and must be run only by the independent evaluator role.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
BASE_EVALUATOR = Path(__file__).with_name("blind_retrieval_evaluator.py")
ROUND22_MANIFEST = Path(__file__).with_name("round22_blind_retrieval_evaluator_manifest.json")
ROUND22_PROTOCOL = (
    ROOT / "document/codex_explore/round-22-human-blind-validation-protocol.json"
)
ROUND22_REPORT = ROOT / "document/codex_explore/round-22.md"


def _import_file(name: str, path: Path) -> Any:
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot import {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


base = _import_file("round22_base_blind_evaluator", BASE_EVALUATOR)
_base_bundle_dependency_paths = base.bundle_dependency_paths


def bundle_dependency_paths() -> list[Path]:
    paths = _base_bundle_dependency_paths()
    return [*paths, Path(__file__).resolve(), ROUND22_REPORT]


base.BUNDLE_MANIFEST = ROUND22_MANIFEST
base.PROTOCOL_PATH = ROUND22_PROTOCOL
base.bundle_dependency_paths = bundle_dependency_paths


if __name__ == "__main__":
    raise SystemExit(base.main())
