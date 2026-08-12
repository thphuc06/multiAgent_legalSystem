"""Explicit non-sealed compatibility stack for Phase 15 live E2E tests.

The frozen Phase 7.5/7.6/7.7 constructors remain untouched.  This module
derives an effective retrieval-agent config by taking the fully pinned Phase
7.5 R2 behavior config and replacing only its stale ``input_contract`` with a
separately pinned description of the current Phase 5-7 snapshot.

This profile is deliberately bypass-cache and in-memory-only.  It is not a
sealed evaluation path and cannot authorize a retrieval promotion.
"""

from __future__ import annotations

import json
import os
from collections.abc import Mapping
from pathlib import Path
from typing import Any, Literal

from pydantic import Field, model_validator

from legal_poc.benefit_calculator import load_labor_formulas
from legal_poc.errors import RetrievalAgentError
from legal_poc.io_utils import canonical_json_hash, load_yaml, sha256_file
from legal_poc.llm_backend import llm_backend_contract_hash
from legal_poc.models import Neo4jArtifactSpec, StrictModel
from legal_poc.paths import POC_ROOT, PROJECT_ROOT
from legal_poc.phase7 import Phase7Runtime
from legal_poc.phase15_deepseek_primary import build_phase15_retrieval_planner
from legal_poc.retrieval_agent import (
    Phase6RetrievalTools,
    RetrievalAgentRuntime,
    RetrievalEvidenceSubgraph,
    load_retrieval_agent_config,
    load_retrieval_agent_gold,
    load_source_descriptors,
    retrieval_contract_hash,
)
from legal_poc.retrieval_agent_models import (
    CacheMode,
    RetrievalAgentConfig,
    RetrievalAgentInput,
    RetrievalAgentInputContract,
    RetrievalAgentOutput,
)
from legal_poc.specialist_lao_dong import (
    SPECIALIST_NAME,
    OllamaConcludePlanner,
    OllamaFactMappingPlanner,
    OllamaRelevancePlanner,
    SpecialistRuntime,
    load_fact_catalog,
    load_numeric_calculator_overlay,
    load_specialist_config,
    load_specialist_gold,
    specialist_contract_hash,
    validate_fact_catalog_against_graph,
)
from legal_poc.specialist_models import SpecialistInput, SpecialistOutput
from legal_poc.verification import (
    VerificationChecker,
    VerificationRuntime,
    load_verification_config,
    load_verification_gold,
    verification_contract_hash,
)

PHASE15_COMPATIBILITY_PROFILE_PATH = (
    POC_ROOT / "config" / "phase15_current_snapshot_compatibility.yaml"
)

_REQUIRED_RUNTIME_ARTIFACTS = frozenset(
    {
        "phase7_config",
        "phase7_gold",
        "phase7_runtime_manifest",
        "retrieval_gold",
        "retrieval_gold_manifest",
        "verification_config",
        "verification_gold",
        "verification_gold_manifest",
        "specialist_config",
        "specialist_gold",
        "specialist_gold_manifest",
        "fact_catalog",
        "numeric_overlay",
        "labor_formulas",
    }
)


class Phase15CompatibilityProfile(StrictModel):
    schema_version: Literal["1.0"]
    profile_id: str = Field(pattern=r"^[0-9a-f]{64}$")
    status: Literal["NON_SEALED_POC_ONLY"]
    claim_scope: Literal["TECHNICAL_LIVE_E2E_COMPATIBILITY_ONLY"]
    # Historical compatibility substrate identity. The active provider is
    # bound separately through llm_backend_contract_hash().
    llm_backend: Literal["ollama"]
    cache_mode: Literal["bypass"]
    persistence: Literal["in_memory_only"]
    output_namespace: str = Field(min_length=1)
    base_retrieval_config: Neo4jArtifactSpec
    effective_input_contract: RetrievalAgentInputContract
    runtime_artifacts: dict[str, Neo4jArtifactSpec]
    prohibited_claims: list[
        Literal[
            "SEALED_PASS",
            "LEGAL_VALIDATION",
            "ROUND18_AUTHORIZATION",
            "PRODUCTION_READY",
        ]
    ]

    @model_validator(mode="after")
    def exact_safety_contract(self) -> Phase15CompatibilityProfile:
        if set(self.runtime_artifacts) != _REQUIRED_RUNTIME_ARTIFACTS:
            raise ValueError("compatibility runtime artifact set is incomplete or excessive")
        if set(self.prohibited_claims) != {
            "SEALED_PASS",
            "LEGAL_VALIDATION",
            "ROUND18_AUTHORIZATION",
            "PRODUCTION_READY",
        }:
            raise ValueError("compatibility prohibited claims must be exact")
        return self


def _resolve_project_path(relative_path: str) -> Path:
    candidate = (PROJECT_ROOT / relative_path).resolve()
    try:
        candidate.relative_to(PROJECT_ROOT.resolve())
    except ValueError as error:
        raise RetrievalAgentError(
            f"Phase 15 compatibility path escapes project root: {relative_path}"
        ) from error
    return candidate


def _profile_hash(profile: Phase15CompatibilityProfile) -> str:
    return canonical_json_hash(profile.model_dump(mode="json", exclude={"profile_id"}))


def load_phase15_compatibility_profile(
    path: Path = PHASE15_COMPATIBILITY_PROFILE_PATH,
) -> Phase15CompatibilityProfile:
    profile = Phase15CompatibilityProfile.model_validate(load_yaml(path))
    if profile.profile_id != _profile_hash(profile):
        raise RetrievalAgentError("Phase 15 compatibility profile_id mismatch")
    return profile


def _validate_artifact(name: str, spec: Neo4jArtifactSpec) -> str:
    path = _resolve_project_path(spec.path)
    if not path.is_file():
        raise RetrievalAgentError(f"Phase 15 compatibility artifact missing: {name}")
    actual = sha256_file(path)
    if actual != spec.sha256:
        raise RetrievalAgentError(f"Phase 15 compatibility artifact drift: {name}")
    return actual


def validate_phase15_compatibility_profile(
    profile: Phase15CompatibilityProfile,
) -> dict[str, str]:
    """Validate static artifacts without constructing a model/database runtime."""

    if profile.profile_id != _profile_hash(profile):
        raise RetrievalAgentError("Phase 15 compatibility profile_id mismatch")
    output_path = _resolve_project_path(profile.output_namespace)
    required_root = (PROJECT_ROOT / "build" / "poc" / "phase15_compatibility").resolve()
    try:
        output_path.relative_to(required_root)
    except ValueError as error:
        raise RetrievalAgentError(
            "Phase 15 compatibility output namespace is outside its private build root"
        ) from error

    hashes = {
        "base_retrieval_config": _validate_artifact(
            "base_retrieval_config", profile.base_retrieval_config
        )
    }
    for name, spec in sorted(profile.runtime_artifacts.items()):
        hashes[name] = _validate_artifact(name, spec)
    for name, spec in sorted(profile.effective_input_contract.artifacts.items()):
        hashes[f"retrieval_input:{name}"] = _validate_artifact(name, spec)
    return hashes


def build_effective_retrieval_config(
    profile: Phase15CompatibilityProfile,
) -> RetrievalAgentConfig:
    base = load_retrieval_agent_config()
    configured_path = _resolve_project_path(profile.base_retrieval_config.path)
    expected_path = (POC_ROOT / "config" / "phase7_5_retrieval_agent_r2.yaml").resolve()
    if configured_path != expected_path:
        raise RetrievalAgentError("Phase 15 compatibility base config path is not R2")
    return base.model_copy(update={"input_contract": profile.effective_input_contract})


def _validate_effective_config_against_phase7(
    config: RetrievalAgentConfig,
    phase7: Phase7Runtime,
) -> dict[str, str]:
    errors: list[str] = []
    if config.generator != phase7.config.generator:
        errors.append("compatibility generator differs from current Phase 7")
    if config.retrieval_top_k != phase7.config.retrieval_top_k:
        errors.append("compatibility top_k differs from current Phase 7")
    if config.embedding_device != phase7.config.embedding_device:
        errors.append("compatibility embedding device differs from current Phase 7")

    expected_input = phase7.config.input_contract
    if config.input_contract.phase6_input_manifest_hash != (
        expected_input.phase6_input_manifest_hash
    ):
        errors.append("compatibility Phase 6 input manifest mismatch")
    if config.input_contract.phase6_local_manifest_hash != (
        expected_input.phase6_local_manifest_hash
    ):
        errors.append("compatibility Phase 6 local manifest mismatch")
    if config.input_contract.database_content_hash != expected_input.database_content_hash:
        errors.append("compatibility database content hash mismatch")

    direct = {
        "phase7_config_sha256": sha256_file(POC_ROOT / "config" / "phase7_smoke_qa.yaml"),
        "phase7_gold_sha256": sha256_file(POC_ROOT / "gold" / "phase7_smoke_qa.yaml"),
        "phase7_sealed_report_sha256": sha256_file(
            PROJECT_ROOT / "build" / "poc" / "phase7" / "sealed_report.json"
        ),
    }
    for field, actual in direct.items():
        if getattr(config.input_contract, field) != actual:
            errors.append(f"compatibility current input hash drift: {field}")

    artifact_hashes: dict[str, str] = {}
    if config.source_descriptor_artifact not in config.input_contract.artifacts:
        errors.append("compatibility source descriptor is not configured")
    for name, spec in sorted(config.input_contract.artifacts.items()):
        path = _resolve_project_path(spec.path)
        if not path.is_file():
            errors.append(f"compatibility retrieval input missing: {name}")
            continue
        actual = sha256_file(path)
        artifact_hashes[name] = actual
        if actual != spec.sha256:
            errors.append(f"compatibility retrieval input drift: {name}")
    if errors:
        raise RetrievalAgentError("; ".join(errors))
    return artifact_hashes


def _load_document_titles(path: Path) -> dict[str, str]:
    """doc_name -> tieu_de, untruncated. Reads the same frozen hierarchy
    artifact `load_source_descriptors` uses, but independently -- that
    function's `maximum_chars` bound applies to its *whole* combined output
    (title + raw-text header), not just the header, so it cannot be reused
    with `maximum_chars=0` to get an untruncated title alone (confirmed live:
    it silently returns empty strings). For citation display only (see
    `phase15_runtime.py::format_citation`); never used for grounding.
    """

    titles: dict[str, str] = {}
    with path.open("r", encoding="utf-8") as handle:
        for line in handle:
            row = json.loads(line)
            if row.get("node_type") != "VanBan":
                continue
            doc_name = row.get("doc_name")
            title = row.get("tieu_de")
            if isinstance(doc_name, str) and isinstance(title, str) and title.strip():
                titles[doc_name] = title.strip()
    return titles


class Phase15CompatibilityRetrievalRuntime(RetrievalAgentRuntime):
    """Same retrieval agent behavior, explicit current-snapshot input contract."""

    def __init__(
        self,
        profile: Phase15CompatibilityProfile | None = None,
    ) -> None:
        self.compatibility_profile = profile or load_phase15_compatibility_profile()
        validate_phase15_compatibility_profile(self.compatibility_profile)
        self.config = build_effective_retrieval_config(self.compatibility_profile)
        self.gold = load_retrieval_agent_gold()
        replay_only = os.getenv("PHASE7_REPLAY_ONLY", "false").lower() in ("true", "1")
        self.phase7 = Phase7Runtime(replay_only=replay_only)
        self.artifact_hashes = _validate_effective_config_against_phase7(self.config, self.phase7)
        self.runtime_contract_hash = canonical_json_hash(
            {
                "base_retrieval_contract_hash": retrieval_contract_hash(
                    self.config,
                    self.artifact_hashes,
                ),
                "llm_backend_contract_hash": llm_backend_contract_hash(),
            }
        )
        self.tools = Phase6RetrievalTools(self.phase7)
        self.planner = build_phase15_retrieval_planner(self.config)
        source_spec = self.config.input_contract.artifacts[self.config.source_descriptor_artifact]
        self.source_descriptors = load_source_descriptors(
            _resolve_project_path(source_spec.path),
            self.config.budgets.max_source_descriptor_chars,
        )
        # Title-only lookup for citation display -- fixes format_citation
        # showing the raw internal doc_name instead of the real document
        # title (document/phase13-3-grounded-dynamic-sufficiency-plan.md's
        # live E2E pass surfaced this).
        self.document_titles = _load_document_titles(_resolve_project_path(source_spec.path))
        self.subgraph = RetrievalEvidenceSubgraph(
            self.config,
            self.phase7.config,
            self.tools,
            self.planner,
            runtime_contract_hash=self.runtime_contract_hash,
            source_descriptors=self.source_descriptors,
        )
        self.compatibility_stack_id = canonical_json_hash(
            {
                "profile_id": self.compatibility_profile.profile_id,
                "retrieval_runtime_contract_hash": self.runtime_contract_hash,
            }
        )

    @staticmethod
    def _require_bypass(cache_mode: CacheMode) -> None:
        if cache_mode != "bypass":
            raise RetrievalAgentError("Phase 15 compatibility runtime requires cache_mode=bypass")

    def invoke(
        self,
        value: RetrievalAgentInput | Mapping[str, Any],
        *,
        cache_mode: CacheMode = "bypass",
    ) -> RetrievalAgentOutput:
        self._require_bypass(cache_mode)
        return self.subgraph.invoke(value, cache_mode="bypass")

    async def ainvoke(
        self,
        value: RetrievalAgentInput | Mapping[str, Any],
        *,
        cache_mode: CacheMode = "bypass",
    ) -> RetrievalAgentOutput:
        self._require_bypass(cache_mode)
        return await self.subgraph.ainvoke(value, cache_mode="bypass")


class Phase15CompatibilityVerificationRuntime(VerificationRuntime):
    """Frozen checker logic over the explicitly compatible retrieval runtime."""

    def __init__(
        self,
        profile: Phase15CompatibilityProfile | None = None,
    ) -> None:
        self.compatibility_profile = profile or load_phase15_compatibility_profile()
        self.config = load_verification_config()
        self.gold = load_verification_gold()
        self.retrieval_runtime = Phase15CompatibilityRetrievalRuntime(self.compatibility_profile)
        self.runtime_contract_hash = verification_contract_hash(
            self.config,
            retrieval_runtime_contract_hash=self.retrieval_runtime.runtime_contract_hash,
        )
        neo4j_config = self.retrieval_runtime.phase7.neo4j_config
        phase7_config = self.retrieval_runtime.phase7.config
        self.checker = VerificationChecker(
            self.retrieval_runtime.phase7.store,
            neo4j_config,
            dated_required_status=neo4j_config.retrieval.dated_required_status,
            allowed_undated_statuses=(phase7_config.safety.allowed_undated_temporal_statuses),
        )


class Phase15CompatibilitySpecialistRuntime(SpecialistRuntime):
    """Labor specialist wired to the non-sealed current-snapshot stack."""

    def __init__(
        self,
        *,
        numeric_calculator_enabled: bool = False,
        profile: Phase15CompatibilityProfile | None = None,
    ) -> None:
        self.compatibility_profile = profile or load_phase15_compatibility_profile()
        configured_backend = os.getenv("LLM_BACKEND", "ollama").strip().casefold()
        if configured_backend not in {"", "ollama", "deepseek"}:
            raise RetrievalAgentError(
                "Phase 15 compatibility profile requires LLM_BACKEND=ollama or deepseek"
            )
        self.numeric_calculator_enabled = numeric_calculator_enabled
        self.config = load_specialist_config()
        self.gold = load_specialist_gold()
        self.fact_catalog = load_fact_catalog()
        self.labor_formulas = None
        if numeric_calculator_enabled:
            overlay = load_numeric_calculator_overlay()
            self.labor_formulas = load_labor_formulas()
            self.config = self.config.model_copy(
                update={
                    "checklist": self.config.checklist.model_copy(
                        update={"numeric_formula_routes": overlay.numeric_formula_routes}
                    )
                }
            )
        self.verification_runtime = Phase15CompatibilityVerificationRuntime(
            self.compatibility_profile
        )
        live_digest = self.verification_runtime.retrieval_runtime.phase7.generator_manifest.get(
            "digest"
        )
        if self.config.generator_digest != live_digest:
            self.verification_runtime.close()
            raise RetrievalAgentError(
                "Phase 15 compatibility generator digest differs from live Ollama"
            )
        validate_fact_catalog_against_graph(
            self.fact_catalog,
            store=self.verification_runtime.retrieval_runtime.phase7.store,
        )
        self.runtime_contract_hash = specialist_contract_hash(
            self.config,
            verification_contract_hash=self.verification_runtime.runtime_contract_hash,
            numeric_calculator_enabled=numeric_calculator_enabled,
        )
        self.compatibility_stack_id = canonical_json_hash(
            {
                "profile_id": self.compatibility_profile.profile_id,
                "specialist_runtime_contract_hash": self.runtime_contract_hash,
                "specialist_name": SPECIALIST_NAME,
            }
        )
        self.relevance_planner = OllamaRelevancePlanner(self.config)
        self.conclude_planner = OllamaConcludePlanner(self.config)
        self.fact_mapping_planner = OllamaFactMappingPlanner(self.config)

    def invoke(
        self,
        value: SpecialistInput,
        *,
        cache_mode: str = "bypass",
    ) -> SpecialistOutput:
        if cache_mode != "bypass":
            raise RetrievalAgentError(
                "Phase 15 compatibility specialist requires cache_mode=bypass"
            )
        return super().invoke(value, cache_mode="bypass")

    def classify_fact_value(
        self,
        *,
        fact_key: str,
        raw_answer: str,
        cache_mode: str = "bypass",
    ) -> str | None:
        if cache_mode != "bypass":
            raise RetrievalAgentError(
                "Phase 15 compatibility specialist requires cache_mode=bypass"
            )
        return super().classify_fact_value(
            fact_key=fact_key,
            raw_answer=raw_answer,
            cache_mode="bypass",
        )
