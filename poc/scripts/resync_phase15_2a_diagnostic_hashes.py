"""Recompute and rewrite poc/config/phase15_2a_evidence_diagnostic.yaml's
protected_artifacts sha256 pins and its own contract_id after a legitimate
edit to one of the pinned source files.

This contract is `PREREGISTERED_NON_SEALED_DIAGNOSTIC` (not sealed), so
resyncing it after an intentional source change is safe -- unlike a sealed
freeze, which must never be regenerated. Run this, then re-run the test
suite; do not hand-edit the hashes.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import yaml
from legal_poc.io_utils import load_yaml, sha256_file
from legal_poc.paths import POC_ROOT, PROJECT_ROOT
from legal_poc.phase15_diagnostics import Phase15DiagnosticContract, _contract_hash

CONTRACT_PATH = POC_ROOT / "config" / "phase15_2a_evidence_diagnostic.yaml"


def main() -> None:
    raw = load_yaml(CONTRACT_PATH)
    changed: list[str] = []
    for name, artifact in raw["protected_artifacts"].items():
        path = PROJECT_ROOT / artifact["path"]
        actual = sha256_file(path)
        if actual != artifact["sha256"]:
            changed.append(name)
            artifact["sha256"] = actual
    contract = Phase15DiagnosticContract.model_validate(raw)
    new_contract_id = _contract_hash(contract)
    if new_contract_id != raw["contract_id"]:
        changed.append("contract_id")
        raw["contract_id"] = new_contract_id
    if not changed:
        print("No drift found; nothing to resync.")
        return
    with CONTRACT_PATH.open("w", encoding="utf-8") as handle:
        yaml.safe_dump(raw, handle, allow_unicode=True, sort_keys=False, default_flow_style=False)
    print(f"Resynced: {changed}")


if __name__ == "__main__":
    main()
