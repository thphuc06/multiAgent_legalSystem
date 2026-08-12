"""Non-mutating health and isolation checks for the active Phase-15.5 demo."""

from __future__ import annotations

import ast
import importlib
import json
import os
import urllib.request
from collections.abc import Callable
from pathlib import Path
from typing import Literal

from pydantic import Field, model_validator

from legal_poc.environment import load_neo4j_config
from legal_poc.errors import RetrievalAgentError
from legal_poc.io_utils import load_json, load_yaml, sha256_file
from legal_poc.llm_backend import backend_from_environment
from legal_poc.models import StrictModel
from legal_poc.neo4j_phase import Neo4jStore
from legal_poc.paths import PROJECT_ROOT

DEMO_DEFERRAL_PROFILE_PATH = PROJECT_ROOT / "poc" / "config" / "phase15_6_post_gate_h_deferral.json"
RETRIEVAL_AGENT_CONFIG_PATH = PROJECT_ROOT / "poc" / "config" / "phase7_5_retrieval_agent_r2.yaml"
ROUND18_CONFIG_PATH = PROJECT_ROOT / "poc" / "config" / "phase15_1_round18_on_demand.yaml"
EMBEDDING_MODEL_MANIFEST_PATH = PROJECT_ROOT / "build" / "poc" / "manifests" / "model_manifest.json"
_ALLOWED_CLAIMS = {
    "LOCAL_TECHNICAL_DEMO",
    "FAIL_CLOSED_ENGINEERING_EVIDENCE",
}
_FORBIDDEN_CLAIMS = {
    "SEMANTIC_GENERALIZATION_PASS",
    "LEGAL_ACCURACY",
    "LEGAL_REVIEWED",
    "PRODUCTION_READY",
}


class DemoDeferralProfile(StrictModel):
    schema_version: Literal["1.0"]
    profile_id: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    status: Literal["OWNER_AUTHORIZED_TECHNICAL_DEMO_CLOSEOUT"]
    gate_h_status: Literal["DEFERRED_BY_OWNER"]
    active_demo_stack: Literal["phase15_5_deepseek_primary"]
    active_graph_builder: Literal["legal_poc.intake_graph_phase15.build_phase15_full_graph"]
    active_ui: Literal["poc/scripts/debug_ui.py"]
    runtime_authorization: Literal[False]
    search_validation_authorized: Literal[False]
    allowed_claims: list[str]
    forbidden_claims: list[str]
    prohibited_runtime_modules: list[str] = Field(min_length=1)
    runtime_isolation_sources: list[str] = Field(min_length=1)
    required_paths: list[str] = Field(min_length=1)
    required_python_modules: list[str] = Field(min_length=1)
    frozen_r2_2_artifacts: dict[str, str] = Field(min_length=1)

    @model_validator(mode="after")
    def exact_claim_and_path_sets(self) -> DemoDeferralProfile:
        if set(self.allowed_claims) != _ALLOWED_CLAIMS:
            raise ValueError("demo allowed claims differ from the closeout boundary")
        if set(self.forbidden_claims) != _FORBIDDEN_CLAIMS:
            raise ValueError("demo forbidden claims differ from the closeout boundary")
        collections = (
            self.prohibited_runtime_modules,
            self.runtime_isolation_sources,
            self.required_paths,
            self.required_python_modules,
        )
        if any(len(rows) != len(set(rows)) for rows in collections):
            raise ValueError("demo closeout profile lists must be unique")
        if any(len(value) != 64 for value in self.frozen_r2_2_artifacts.values()):
            raise ValueError("frozen R2.2 artifact hashes must be SHA-256 values")
        return self


class DemoHealthCheck(StrictModel):
    check_id: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    status: Literal["PASS", "WARN", "FAIL", "SKIP"]
    code: str = Field(pattern=r"^[A-Z][A-Z0-9_]*$")
    detail: str = Field(min_length=1)


class DemoHealthReport(StrictModel):
    schema_version: Literal["1.0"] = "1.0"
    status: Literal["READY", "DEGRADED", "BLOCKED"]
    profile_id: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    active_demo_stack: Literal["phase15_5_deepseek_primary"]
    mode: Literal["demo", "regression"] = "demo"
    selected_backend: Literal["deepseek", "ollama"] | None = None
    checks: list[DemoHealthCheck] = Field(min_length=1)
    runtime_authorization: Literal[False] = False
    search_validation_consumed: Literal[False] = False


DependencyProbe = Callable[[str], bool]
PathProbe = Callable[[Path], bool]
BackendProbe = Callable[[], Literal["deepseek", "ollama"]]
CredentialProbe = Callable[[Literal["deepseek", "ollama"]], bool]
Neo4jProbe = Callable[[], bool]
CudaProbe = Callable[[], bool]
EmbeddingCacheProbe = Callable[[], bool]
RuntimeBuildProbe = Callable[[], bool]


class OllamaRuntimeObservation(StrictModel):
    server_version: str = Field(min_length=1)
    model: str = Field(min_length=1)
    digest: str = Field(min_length=1)


OllamaProbe = Callable[[], OllamaRuntimeObservation]


def load_demo_deferral_profile(
    path: Path = DEMO_DEFERRAL_PROFILE_PATH,
) -> DemoDeferralProfile:
    return DemoDeferralProfile.model_validate(load_json(path))


def _resolve_repo_path(relative_path: str) -> Path:
    candidate = (PROJECT_ROOT / relative_path).resolve()
    try:
        candidate.relative_to(PROJECT_ROOT.resolve())
    except ValueError as error:
        raise RetrievalAgentError("demo profile path escapes the repository") from error
    return candidate


def _imported_modules(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    modules: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            modules.add(node.module)
    return modules


def validate_demo_deferral_profile(profile: DemoDeferralProfile) -> dict[str, str]:
    hashes: dict[str, str] = {}
    for relative_path in profile.required_paths:
        if not _resolve_repo_path(relative_path).is_file():
            raise RetrievalAgentError("required active demo path is missing")
    for relative_path, expected_hash in profile.frozen_r2_2_artifacts.items():
        path = _resolve_repo_path(relative_path)
        if not path.is_file():
            raise RetrievalAgentError("frozen R2.2 artifact is missing")
        actual_hash = sha256_file(path)
        if actual_hash != expected_hash:
            raise RetrievalAgentError("frozen R2.2 artifact hash drift")
        hashes[relative_path] = actual_hash
    prohibited = set(profile.prohibited_runtime_modules)
    for relative_path in profile.runtime_isolation_sources:
        imported = _imported_modules(_resolve_repo_path(relative_path))
        if imported & prohibited:
            raise RetrievalAgentError("active runtime imports a Phase-15.6 extractor")
    return hashes


def _default_dependency_probe(module: str) -> bool:
    try:
        importlib.import_module(module)
    except Exception:
        return False
    return True


def _default_credential_probe(backend: Literal["deepseek", "ollama"]) -> bool:
    if backend == "deepseek":
        return bool(os.environ.get("DEEPSEEK_API_KEY", "").strip())
    return True


def _default_neo4j_probe() -> bool:
    with Neo4jStore(load_neo4j_config()) as store:
        return store.read("RETURN 1 AS ok") == [{"ok": 1}]


def _default_cuda_probe() -> bool:
    import torch

    return bool(torch.cuda.is_available())


def _default_ollama_probe() -> OllamaRuntimeObservation:
    import ollama

    expected = load_yaml(RETRIEVAL_AGENT_CONFIG_PATH)["generator"]
    with urllib.request.urlopen(  # noqa: S310 - locked loopback endpoint
        "http://127.0.0.1:11434/api/version",
        timeout=10,
    ) as response:
        server = json.load(response)
    listed_response = ollama.Client(host="http://127.0.0.1:11434").list()
    listed = (
        listed_response.model_dump(mode="json")
        if hasattr(listed_response, "model_dump")
        else listed_response
    )
    row = next(
        (item for item in listed.get("models", []) if item.get("model") == expected["name"]),
        None,
    )
    if row is None:
        raise RetrievalAgentError("required locked Ollama model is missing")
    return OllamaRuntimeObservation(
        server_version=str(server.get("version") or ""),
        model=str(row.get("model") or ""),
        digest=str(row.get("digest") or ""),
    )


def _default_embedding_cache_probe() -> bool:
    expected = load_yaml(ROUND18_CONFIG_PATH)["model"]
    model_folder = "models--" + str(expected["canonical_id"]).replace("/", "--")
    revision = str(expected["revision"])
    candidates: list[Path] = []
    if os.environ.get("HF_HUB_CACHE"):
        candidates.append(Path(os.environ["HF_HUB_CACHE"]))
    if os.environ.get("HF_HOME"):
        candidates.append(Path(os.environ["HF_HOME"]) / "hub")
    candidates.append(Path.home() / ".cache" / "huggingface" / "hub")
    if EMBEDDING_MODEL_MANIFEST_PATH.is_file():
        manifest = load_json(EMBEDDING_MODEL_MANIFEST_PATH)
        if manifest.get("revision") == revision and manifest.get("cache_path"):
            snapshot = Path(str(manifest["cache_path"]))
            candidates.append(snapshot.parents[2] if len(snapshot.parents) >= 3 else snapshot)
    required = ("config.json", "colbert_linear.pt")
    for cache_root in candidates:
        snapshot = cache_root / model_folder / "snapshots" / revision
        if cache_root.name == revision:
            snapshot = cache_root
        if all((snapshot / filename).is_file() for filename in required) and any(
            (snapshot / filename).is_file()
            for filename in ("model.safetensors", "pytorch_model.bin")
        ):
            return True
    return False


def _default_runtime_build_probe() -> bool:
    from legal_poc.phase15_5_authority_scope import (
        build_phase15_5_specialist_runtime,
    )

    runtime = build_phase15_5_specialist_runtime(
        "round18_role_aware",
        numeric_calculator_enabled=True,
    )
    try:
        return bool(runtime.runtime_contract_hash)
    finally:
        runtime.close()


def _check(
    check_id: str,
    status: Literal["PASS", "WARN", "FAIL", "SKIP"],
    code: str,
    detail: str,
) -> DemoHealthCheck:
    return DemoHealthCheck(
        check_id=check_id,
        status=status,
        code=code,
        detail=detail,
    )


def run_demo_health(
    profile: DemoDeferralProfile | None = None,
    *,
    dependency_probe: DependencyProbe = _default_dependency_probe,
    path_probe: PathProbe = Path.is_file,
    backend_probe: BackendProbe = backend_from_environment,
    credential_probe: CredentialProbe = _default_credential_probe,
    neo4j_probe: Neo4jProbe = _default_neo4j_probe,
    cuda_probe: CudaProbe = _default_cuda_probe,
    ollama_probe: OllamaProbe = _default_ollama_probe,
    embedding_cache_probe: EmbeddingCacheProbe = _default_embedding_cache_probe,
    runtime_build_probe: RuntimeBuildProbe = _default_runtime_build_probe,
    mode: Literal["demo", "regression"] = "demo",
    skip_neo4j: bool = False,
) -> DemoHealthReport:
    selected = profile or load_demo_deferral_profile()
    checks: list[DemoHealthCheck] = []
    try:
        validate_demo_deferral_profile(selected)
    except (RetrievalAgentError, ValueError, SyntaxError):
        checks.append(
            _check(
                "profile_integrity",
                "FAIL",
                "PROFILE_INTEGRITY_INVALID",
                "Owner deferral, frozen hashes, or runtime isolation failed.",
            )
        )
    else:
        checks.append(
            _check(
                "profile_integrity",
                "PASS",
                "PROFILE_INTEGRITY_VALID",
                "Owner deferral, frozen R2.2 hashes, and runtime isolation passed.",
            )
        )

    missing_modules = [
        module for module in selected.required_python_modules if not dependency_probe(module)
    ]
    checks.append(
        _check(
            "python_dependencies",
            "FAIL" if missing_modules else "PASS",
            "PYTHON_DEPENDENCIES_MISSING" if missing_modules else "PYTHON_DEPENDENCIES_READY",
            (
                f"Required modules that could not be imported: {', '.join(missing_modules)}."
                if missing_modules
                else "All required Python modules imported successfully."
            ),
        )
    )

    if mode == "regression":
        checks.append(
            _check(
                "execution_contract",
                "PASS",
                "REGRESSION_MODE_READY",
                "Offline regression mode does not require credentials, CUDA, "
                "Ollama, Neo4j, or live runtime construction.",
            )
        )
        overall: Literal["READY", "DEGRADED", "BLOCKED"] = (
            "BLOCKED" if any(row.status == "FAIL" for row in checks) else "READY"
        )
        return DemoHealthReport(
            status=overall,
            profile_id=selected.profile_id,
            active_demo_stack=selected.active_demo_stack,
            mode=mode,
            checks=checks,
        )

    env_paths = [PROJECT_ROOT / ".env", PROJECT_ROOT / "poc" / "neo4j" / ".env"]
    missing_env_count = sum(not path_probe(path) for path in env_paths)
    checks.append(
        _check(
            "local_env_files",
            "FAIL" if missing_env_count else "PASS",
            "LOCAL_ENV_FILES_MISSING" if missing_env_count else "LOCAL_ENV_FILES_READY",
            (
                f"Missing local environment file count: {missing_env_count}."
                if missing_env_count
                else "Both local environment files are present."
            ),
        )
    )

    backend: Literal["deepseek", "ollama"] | None = None
    try:
        backend = backend_probe()
    except RetrievalAgentError:
        checks.append(
            _check(
                "backend_contract",
                "FAIL",
                "BACKEND_CONFIGURATION_INVALID",
                "The selected LLM backend is outside the typed provider contract.",
            )
        )
    else:
        backend_code = (
            "DEEPSEEK_PRIMARY_SELECTED" if backend == "deepseek" else "OLLAMA_ROLLBACK_SELECTED"
        )
        checks.append(
            _check(
                "backend_contract",
                "PASS" if backend == "deepseek" else "WARN",
                backend_code,
                (
                    "DeepSeek primary is selected."
                    if backend == "deepseek"
                    else "Explicit Ollama rollback is selected instead of the active demo primary."
                ),
            )
        )
        has_credential = credential_probe(backend)
        checks.append(
            _check(
                "backend_credential",
                "PASS" if has_credential else "FAIL",
                "BACKEND_CREDENTIAL_READY" if has_credential else "BACKEND_CREDENTIAL_MISSING",
                (
                    "Required backend credential/configuration is present."
                    if has_credential
                    else "Required backend credential/configuration is missing."
                ),
            )
        )

    try:
        cuda_ready = cuda_probe()
    except Exception:
        cuda_ready = False
    checks.append(
        _check(
            "cuda_runtime",
            "PASS" if cuda_ready else "FAIL",
            "CUDA_RUNTIME_READY" if cuda_ready else "CUDA_RUNTIME_UNAVAILABLE",
            (
                "CUDA is available for the canonical Round-18 retrieval profile."
                if cuda_ready
                else "CUDA is unavailable for the canonical Round-18 retrieval profile."
            ),
        )
    )

    try:
        cache_ready = embedding_cache_probe()
    except Exception:
        cache_ready = False
    checks.append(
        _check(
            "embedding_model_cache",
            "PASS" if cache_ready else "FAIL",
            "EMBEDDING_MODEL_CACHE_READY" if cache_ready else "EMBEDDING_MODEL_CACHE_MISSING",
            (
                "The locked BGE-M3 revision and ColBERT head are available locally."
                if cache_ready
                else "The locked BGE-M3 revision or ColBERT head is unavailable locally."
            ),
        )
    )

    try:
        expected_generator = load_yaml(RETRIEVAL_AGENT_CONFIG_PATH)["generator"]
        observed_ollama = ollama_probe()
        ollama_ready = (
            observed_ollama.server_version == str(expected_generator["ollama_server_version"])
            and observed_ollama.model == str(expected_generator["name"])
            and observed_ollama.digest == str(expected_generator["digest"])
        )
    except Exception:
        ollama_ready = False
    checks.append(
        _check(
            "ollama_runtime",
            "PASS" if ollama_ready else "FAIL",
            "OLLAMA_RUNTIME_LOCK_READY" if ollama_ready else "OLLAMA_RUNTIME_LOCK_MISMATCH",
            (
                "Ollama server, qwen3:8b model, and digest match the locked runtime."
                if ollama_ready
                else "Ollama server, qwen3:8b model, or digest differs from the locked runtime."
            ),
        )
    )

    if skip_neo4j:
        checks.append(
            _check(
                "neo4j_read",
                "SKIP",
                "NEO4J_READ_SKIPPED",
                "Neo4j read-only connectivity was explicitly skipped.",
            )
        )
    else:
        try:
            neo4j_ready = neo4j_probe()
        except Exception:
            neo4j_ready = False
        checks.append(
            _check(
                "neo4j_read",
                "PASS" if neo4j_ready else "FAIL",
                "NEO4J_READ_READY" if neo4j_ready else "NEO4J_READ_UNAVAILABLE",
                (
                    "Neo4j connectivity and read-only query passed."
                    if neo4j_ready
                    else "Neo4j connectivity or read-only query failed."
                ),
            )
        )

    if any(row.status in {"FAIL", "SKIP"} for row in checks):
        checks.append(
            _check(
                "live_runtime_build",
                "SKIP",
                "LIVE_RUNTIME_BUILD_PREREQUISITE_FAILED",
                "Live runtime construction was not attempted because a prerequisite did not pass.",
            )
        )
    else:
        try:
            runtime_ready = runtime_build_probe()
        except Exception:
            runtime_ready = False
        checks.append(
            _check(
                "live_runtime_build",
                "PASS" if runtime_ready else "FAIL",
                "LIVE_RUNTIME_BUILD_READY" if runtime_ready else "LIVE_RUNTIME_BUILD_FAILED",
                (
                    "The active Phase-15.5 runtime constructed and closed without inference."
                    if runtime_ready
                    else "The active Phase-15.5 runtime could not be constructed safely."
                ),
            )
        )

    statuses = {row.status for row in checks}
    overall: Literal["READY", "DEGRADED", "BLOCKED"]
    if "FAIL" in statuses:
        overall = "BLOCKED"
    elif statuses & {"WARN", "SKIP"}:
        overall = "DEGRADED"
    else:
        overall = "READY"
    return DemoHealthReport(
        status=overall,
        profile_id=selected.profile_id,
        active_demo_stack=selected.active_demo_stack,
        mode=mode,
        selected_backend=backend,
        checks=checks,
    )
