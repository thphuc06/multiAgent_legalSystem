from __future__ import annotations

import inspect

import pytest
from legal_poc.errors import RetrievalAgentError
from legal_poc.phase15_compatibility import (
    Phase15CompatibilityRetrievalRuntime,
    Phase15CompatibilitySpecialistRuntime,
    _profile_hash,
    build_effective_retrieval_config,
    load_phase15_compatibility_profile,
    validate_phase15_compatibility_profile,
)
from legal_poc.retrieval_agent import RetrievalAgentRuntime, load_retrieval_agent_config
from legal_poc.specialist_models import SpecialistInput


def _rehash(profile):
    return profile.model_copy(update={"profile_id": _profile_hash(profile)})


def test_profile_is_self_hashed_non_sealed_bypass_only() -> None:
    profile = load_phase15_compatibility_profile()
    hashes = validate_phase15_compatibility_profile(profile)
    assert profile.profile_id == _profile_hash(profile)
    assert profile.status == "NON_SEALED_POC_ONLY"
    assert profile.llm_backend == "ollama"
    assert profile.cache_mode == "bypass"
    assert profile.persistence == "in_memory_only"
    assert len(hashes) == 22
    assert set(profile.prohibited_claims) == {
        "SEALED_PASS",
        "LEGAL_VALIDATION",
        "ROUND18_AUTHORIZATION",
        "PRODUCTION_READY",
    }


def test_effective_config_changes_only_the_stale_input_contract() -> None:
    profile = load_phase15_compatibility_profile()
    base = load_retrieval_agent_config()
    effective = build_effective_retrieval_config(profile)
    assert effective.model_dump(exclude={"input_contract"}) == base.model_dump(
        exclude={"input_contract"}
    )
    assert effective.input_contract == profile.effective_input_contract
    assert effective.input_contract != base.input_contract


def test_runtime_artifact_drift_fails_closed() -> None:
    profile = load_phase15_compatibility_profile()
    changed = dict(profile.runtime_artifacts)
    changed["phase7_config"] = changed["phase7_config"].model_copy(update={"sha256": "0" * 64})
    tampered = _rehash(profile.model_copy(update={"runtime_artifacts": changed}))
    with pytest.raises(
        RetrievalAgentError,
        match="compatibility artifact drift: phase7_config",
    ):
        validate_phase15_compatibility_profile(tampered)


def test_output_namespace_cannot_escape_private_build_root() -> None:
    profile = load_phase15_compatibility_profile()
    tampered = _rehash(profile.model_copy(update={"output_namespace": "build/poc/phase7_5_r2"}))
    with pytest.raises(RetrievalAgentError, match="output namespace"):
        validate_phase15_compatibility_profile(tampered)


def test_compatibility_runtime_rejects_all_non_bypass_cache_modes() -> None:
    for mode in ("read_write", "replay"):
        with pytest.raises(RetrievalAgentError, match="requires cache_mode=bypass"):
            Phase15CompatibilityRetrievalRuntime._require_bypass(mode)  # type: ignore[arg-type]


def test_compatibility_specialist_rejects_cache_before_any_runtime_use() -> None:
    runtime = Phase15CompatibilitySpecialistRuntime.__new__(Phase15CompatibilitySpecialistRuntime)
    request = SpecialistInput(
        request_id="compat-test",
        question="Câu hỏi thử nghiệm",
        domain="lao_dong",
        as_of_date=None,
        facts={},
        specialist_contract_hash="a" * 64,
    )
    with pytest.raises(RetrievalAgentError, match="requires cache_mode=bypass"):
        runtime.invoke(request, cache_mode="read_write")


def test_frozen_default_runtime_constructor_remains_unchanged() -> None:
    assert list(inspect.signature(RetrievalAgentRuntime).parameters) == []
    assert issubclass(Phase15CompatibilityRetrievalRuntime, RetrievalAgentRuntime)
