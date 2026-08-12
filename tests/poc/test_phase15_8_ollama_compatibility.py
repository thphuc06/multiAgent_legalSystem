from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest
from legal_poc.errors import RetrievalAgentError
from legal_poc.io_utils import canonical_json_hash
from legal_poc.phase7 import load_phase7_config
from legal_poc.phase15_8_ollama_compatibility import (
    build_phase15_8_specialist_runtime,
    effective_phase7_config,
    load_ollama_server_compatibility_profile,
    validate_ollama_server_compatibility_profile,
)


def test_profile_pins_one_non_sealed_server_version_drift() -> None:
    profile = load_ollama_server_compatibility_profile()
    assert profile.v2_consume_pilot_authorized is True

    assert profile.status == "NON_SEALED_LIVE_E2E_SUCCESSOR"
    assert profile.allowed_drift == "ollama_server_version_only"
    assert profile.frozen_ollama_server_version == "0.32.6"
    assert profile.compatible_ollama_server_version == "0.32.7"
    assert profile.historical_artifacts_modified is False
    assert profile.default_promotion_allowed is False


def test_effective_config_changes_only_ollama_server_version() -> None:
    profile = load_ollama_server_compatibility_profile()
    frozen = load_phase7_config()
    effective = effective_phase7_config(profile)
    frozen_generator = frozen.generator.model_dump(mode="json")
    effective_generator = effective.generator.model_dump(mode="json")

    changed = {
        key
        for key in frozen_generator
        if frozen_generator[key] != effective_generator[key]
    }
    assert changed == {"ollama_server_version"}
    assert effective.generator.ollama_server_version == "0.32.7"
    assert effective.generator.digest == frozen.generator.digest
    assert effective.input_contract == frozen.input_contract


def test_profile_hash_or_phase7_hash_drift_fails_closed() -> None:
    profile = load_ollama_server_compatibility_profile()
    with pytest.raises(RetrievalAgentError, match="profile_id mismatch"):
        validate_ollama_server_compatibility_profile(
            profile.model_copy(update={"profile_id": "0" * 64})
        )

    changed_base = profile.base_phase7_config.model_copy(
        update={"sha256": "0" * 64}
    )
    changed_profile = profile.model_copy(
        update={"base_phase7_config": changed_base}
    )
    changed_profile = changed_profile.model_copy(
        update={
            "profile_id": canonical_json_hash(
                changed_profile.model_dump(mode="json", exclude={"profile_id"})
            )
        }
    )
    with pytest.raises(RetrievalAgentError, match="frozen Phase-7 hash drifted"):
        validate_ollama_server_compatibility_profile(changed_profile)


def test_successor_builder_composes_without_changing_protected_builders(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict[str, Any] = {}
    runtime = SimpleNamespace(
        runtime_contract_hash="runtime_hash",
        experimental_stack_id="base_stack",
    )

    def fake_base(*, numeric_calculator_enabled: bool) -> Any:
        captured["numeric_calculator_enabled"] = numeric_calculator_enabled
        return runtime

    monkeypatch.setattr(
        "legal_poc.phase15_8_ollama_compatibility._build_phase15_8_round18_base",
        fake_base,
    )
    monkeypatch.setattr(
        "legal_poc.phase15_8_ollama_compatibility._install_date_compatibility_successor",
        lambda value, _profile: value,
    )
    monkeypatch.setattr(
        "legal_poc.phase15_8_ollama_compatibility._install_role_aware_successor",
        lambda value, _profile: value,
    )
    monkeypatch.setattr(
        "legal_poc.phase15_8_ollama_compatibility.install_phase15_4_provider_successor",
        lambda value: value,
    )
    monkeypatch.setattr(
        "legal_poc.phase15_8_ollama_compatibility.install_phase15_5_authority_scope_guard",
        lambda value: value,
    )
    result = build_phase15_8_specialist_runtime(
        "round18_role_aware",
        numeric_calculator_enabled=True,
    )

    assert result is runtime
    assert captured["numeric_calculator_enabled"] is True
    assert result.ollama_server_compatibility_profile.default_promotion_allowed is False
    assert result.experimental_stack_id != "base_stack"
