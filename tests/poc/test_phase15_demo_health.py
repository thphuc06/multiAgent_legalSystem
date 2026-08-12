from __future__ import annotations

from pathlib import Path
from typing import Any

from legal_poc.errors import RetrievalAgentError
from legal_poc.phase15_demo_health import (
    OllamaRuntimeObservation,
    load_demo_deferral_profile,
    run_demo_health,
    validate_demo_deferral_profile,
)


def _always_true(*_args: object) -> bool:
    return True


def _locked_ollama() -> OllamaRuntimeObservation:
    return OllamaRuntimeObservation(
        server_version="0.32.6",
        model="qwen3:8b",
        digest="500a1f067a9f782620b40bee6f7b0c89e17ae61f686b92c24933e4ca4b2b8b41",
    )


def _run_health(**overrides: Any):  # type: ignore[no-untyped-def]
    probes: dict[str, Any] = {
        "dependency_probe": _always_true,
        "path_probe": lambda _path: True,
        "backend_probe": lambda: "deepseek",
        "credential_probe": lambda _backend: True,
        "neo4j_probe": lambda: True,
        "cuda_probe": lambda: True,
        "ollama_probe": _locked_ollama,
        "embedding_cache_probe": lambda: True,
        "runtime_build_probe": lambda: True,
    }
    probes.update(overrides)
    return run_demo_health(**probes)


def test_profile_freezes_r2_2_and_proves_active_runtime_isolation() -> None:
    profile = load_demo_deferral_profile()
    hashes = validate_demo_deferral_profile(profile)
    assert profile.gate_h_status == "DEFERRED_BY_OWNER"
    assert profile.runtime_authorization is False
    assert profile.search_validation_authorized is False
    assert len(hashes) == 5
    assert all(value == profile.frozen_r2_2_artifacts[path] for path, value in hashes.items())


def test_ready_health_report_uses_only_injected_non_mutating_probes() -> None:
    report = _run_health()
    assert report.status == "READY"
    assert report.mode == "demo"
    assert report.selected_backend == "deepseek"
    assert all(row.status == "PASS" for row in report.checks)
    assert report.runtime_authorization is False


def test_missing_dependency_or_credential_blocks_without_secret_output() -> None:
    report = _run_health(
        dependency_probe=lambda module: module != "torch",
        credential_probe=lambda _backend: False,
    )
    assert report.status == "BLOCKED"
    payload = report.model_dump_json()
    assert "PYTHON_DEPENDENCIES_MISSING" in payload
    assert "torch" in payload
    assert "BACKEND_CREDENTIAL_MISSING" in payload
    assert "DEEPSEEK_API_KEY" not in payload


def test_explicit_ollama_or_skipped_neo4j_is_degraded() -> None:
    report = _run_health(
        backend_probe=lambda: "ollama",
        skip_neo4j=True,
    )
    assert report.status == "DEGRADED"
    assert {row.code for row in report.checks} >= {
        "OLLAMA_ROLLBACK_SELECTED",
        "NEO4J_READ_SKIPPED",
    }


def test_invalid_backend_and_neo4j_failure_are_typed_blockers() -> None:
    def invalid_backend() -> str:
        raise RetrievalAgentError("invalid backend")

    report = _run_health(
        backend_probe=invalid_backend,  # type: ignore[arg-type]
        neo4j_probe=lambda: False,
    )
    assert report.status == "BLOCKED"
    assert {row.code for row in report.checks} >= {
        "BACKEND_CONFIGURATION_INVALID",
        "NEO4J_READ_UNAVAILABLE",
    }


def test_real_env_path_probe_can_report_missing_files_without_reading_them() -> None:
    observed: list[Path] = []

    def missing(path: Path) -> bool:
        observed.append(path)
        return False

    report = _run_health(
        path_probe=missing,
    )
    assert report.status == "BLOCKED"
    assert len(observed) == 2
    assert all(row.name == ".env" for row in observed)


def test_demo_mode_blocks_false_ready_when_live_prerequisites_drift() -> None:
    runtime_build_calls = 0

    def runtime_build() -> bool:
        nonlocal runtime_build_calls
        runtime_build_calls += 1
        return True

    report = _run_health(
        cuda_probe=lambda: False,
        ollama_probe=lambda: OllamaRuntimeObservation(
            server_version="0.32.7",
            model="qwen3:8b",
            digest="500a1f067a9f782620b40bee6f7b0c89e17ae61f686b92c24933e4ca4b2b8b41",
        ),
        runtime_build_probe=runtime_build,
    )
    assert report.status == "BLOCKED"
    assert runtime_build_calls == 0
    assert {row.code for row in report.checks} >= {
        "CUDA_RUNTIME_UNAVAILABLE",
        "OLLAMA_RUNTIME_LOCK_MISMATCH",
        "LIVE_RUNTIME_BUILD_PREREQUISITE_FAILED",
    }


def test_live_runtime_construction_failure_blocks_demo() -> None:
    report = _run_health(runtime_build_probe=lambda: False)
    assert report.status == "BLOCKED"
    assert "LIVE_RUNTIME_BUILD_FAILED" in {row.code for row in report.checks}


def test_regression_mode_does_not_touch_live_dependencies() -> None:
    def forbidden() -> bool:
        raise AssertionError("live probe must not run in regression mode")

    report = _run_health(
        mode="regression",
        path_probe=lambda _path: forbidden(),
        backend_probe=lambda: forbidden(),  # type: ignore[arg-type]
        credential_probe=lambda _backend: forbidden(),
        neo4j_probe=forbidden,
        cuda_probe=forbidden,
        ollama_probe=lambda: forbidden(),  # type: ignore[arg-type]
        embedding_cache_probe=forbidden,
        runtime_build_probe=forbidden,
    )
    assert report.status == "READY"
    assert report.mode == "regression"
    assert {row.code for row in report.checks} >= {"REGRESSION_MODE_READY"}
