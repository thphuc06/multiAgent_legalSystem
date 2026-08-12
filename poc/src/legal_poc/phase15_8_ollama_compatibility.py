"""Non-sealed Phase-15 successor for one pinned Ollama server-version drift.

The frozen Phase-7 config is validated unchanged first. The successor then
creates an in-memory effective config whose only difference is the explicitly
pinned Ollama server version. Model identity and every other generator field
remain fail-closed through the existing ``inspect_generator`` contract.
"""

from __future__ import annotations

import os
from typing import Any, Literal

from pydantic import Field, model_validator

from legal_poc.benefit_calculator import load_labor_formulas
from legal_poc.errors import Phase7Error, RetrievalAgentError
from legal_poc.io_utils import canonical_json_hash, load_json, sha256_file
from legal_poc.llm_backend import llm_backend_contract_hash
from legal_poc.models import Neo4jArtifactSpec, StrictModel
from legal_poc.neo4j_phase import (
    Neo4jRetriever,
    Neo4jStore,
    database_content_hash,
    validate_phase6_inputs,
)
from legal_poc.paths import POC_ROOT, PROJECT_ROOT
from legal_poc.phase7 import (
    Phase7Runtime,
    inspect_generator,
    load_domain_taxonomy,
    load_embedding_config,
    load_embedding_model,
    load_neo4j_config,
    load_neo4j_graph_gold,
    load_phase7_config,
    load_phase7_gold,
    load_retrieval_gold,
    validate_phase7_contracts,
)
from legal_poc.phase15_4_deepseek_runtime import install_phase15_4_provider_successor
from legal_poc.phase15_5_authority_scope import install_phase15_5_authority_scope_guard
from legal_poc.phase15_compatibility import (
    Phase15CompatibilityProfile,
    _load_document_titles,
    _resolve_project_path,
    _validate_effective_config_against_phase7,
    build_effective_retrieval_config,
    load_phase15_compatibility_profile,
    validate_phase15_compatibility_profile,
)
from legal_poc.phase15_round18 import (
    Phase15Round18Profile,
    Phase15Round18RetrievalRuntime,
    Phase15Round18SpecialistRuntime,
    Phase15Round18VerificationRuntime,
    Round18OnDemandRetrievalTools,
    load_phase15_round18_profile,
    validate_phase15_round18_profile,
)
from legal_poc.phase15_round18_date_compatibility import (
    _install_date_compatibility_successor,
    load_round18_date_compatibility_profile,
    validate_round18_date_compatibility_profile,
)
from legal_poc.phase15_round18_role_aware import (
    ROUND18_ROLE_AWARE_PROFILE,
    _install_role_aware_successor,
    load_round18_role_aware_profile,
    validate_round18_role_aware_profile,
)
from legal_poc.retrieval import LocalExactRetriever
from legal_poc.retrieval_agent import (
    OllamaRetrievalPlanner,
    RetrievalEvidenceSubgraph,
    load_retrieval_agent_gold,
    load_source_descriptors,
    retrieval_contract_hash,
)
from legal_poc.specialist_lao_dong import (
    SPECIALIST_NAME,
    OllamaConcludePlanner,
    OllamaFactMappingPlanner,
    OllamaRelevancePlanner,
    load_fact_catalog,
    load_numeric_calculator_overlay,
    load_specialist_config,
    load_specialist_gold,
    specialist_contract_hash,
    validate_fact_catalog_against_graph,
)
from legal_poc.verification import (
    VerificationChecker,
    load_verification_config,
    load_verification_gold,
    verification_contract_hash,
)

PROFILE_PATH = POC_ROOT / "config" / "phase15_8_ollama_server_compatibility.json"

_PROHIBITED_CLAIMS = {
    "SEALED_EQUIVALENCE",
    "LEGAL_VALIDATION",
    "PRODUCTION_READY",
    "DEFAULT_PROMOTION",
}


class OllamaServerCompatibilityProfile(StrictModel):
    schema_version: Literal["1.0"]
    profile_id: str = Field(pattern=r"^[0-9a-f]{64}$")
    status: Literal["NON_SEALED_LIVE_E2E_SUCCESSOR"]
    rule_version: Literal["2026-08-11.1"]
    base_phase7_config: Neo4jArtifactSpec
    frozen_ollama_server_version: Literal["0.32.6"]
    compatible_ollama_server_version: Literal["0.32.7"]
    allowed_drift: Literal["ollama_server_version_only"]
    generator_model: Literal["qwen3:8b"]
    generator_digest: Literal[
        "500a1f067a9f782620b40bee6f7b0c89e17ae61f686b92c24933e4ca4b2b8b41"
    ]
    cache_mode: Literal["bypass"]
    persistence: Literal["in_memory_only"]
    historical_artifacts_modified: Literal[False]
    v2_consume_pilot_authorized: Literal[True]
    default_promotion_allowed: Literal[False]
    prohibited_claims: list[str]

    @model_validator(mode="after")
    def exact_safety_boundary(self) -> OllamaServerCompatibilityProfile:
        if set(self.prohibited_claims) != _PROHIBITED_CLAIMS:
            raise ValueError("Ollama compatibility prohibited claims drifted")
        return self


def _profile_hash(profile: OllamaServerCompatibilityProfile) -> str:
    return canonical_json_hash(profile.model_dump(mode="json", exclude={"profile_id"}))


def load_ollama_server_compatibility_profile() -> OllamaServerCompatibilityProfile:
    profile = OllamaServerCompatibilityProfile.model_validate(load_json(PROFILE_PATH))
    if profile.profile_id != _profile_hash(profile):
        raise RetrievalAgentError("Ollama compatibility profile_id mismatch")
    return profile


def validate_ollama_server_compatibility_profile(
    profile: OllamaServerCompatibilityProfile,
) -> None:
    if profile.profile_id != _profile_hash(profile):
        raise RetrievalAgentError("Ollama compatibility profile_id mismatch")
    expected_path = "poc/config/phase7_smoke_qa.yaml"
    if profile.base_phase7_config.path != expected_path:
        raise RetrievalAgentError("Ollama compatibility base Phase-7 path drifted")
    path = PROJECT_ROOT / profile.base_phase7_config.path
    if sha256_file(path) != profile.base_phase7_config.sha256:
        raise RetrievalAgentError("Ollama compatibility frozen Phase-7 hash drifted")

    base = load_phase7_config()
    if base.generator.name != profile.generator_model:
        raise RetrievalAgentError("Ollama compatibility generator model drifted")
    if base.generator.digest != profile.generator_digest:
        raise RetrievalAgentError("Ollama compatibility generator digest drifted")
    if (
        base.generator.ollama_server_version
        != profile.frozen_ollama_server_version
    ):
        raise RetrievalAgentError("Ollama compatibility frozen version drifted")


def effective_phase7_config(profile: OllamaServerCompatibilityProfile) -> Any:
    """Return a copy differing from frozen Phase 7 in one declared field."""

    validate_ollama_server_compatibility_profile(profile)
    base = load_phase7_config()
    generator = type(base.generator).model_validate(
        {
            **base.generator.model_dump(mode="json"),
            "ollama_server_version": profile.compatible_ollama_server_version,
        }
    )
    effective = type(base).model_validate(
        {
            **base.model_dump(mode="json"),
            "generator": generator.model_dump(mode="json"),
        }
    )
    base_payload = base.generator.model_dump(mode="json")
    effective_payload = effective.generator.model_dump(mode="json")
    changed = {
        key
        for key in base_payload
        if base_payload.get(key) != effective_payload.get(key)
    }
    if changed != {"ollama_server_version"}:
        raise RetrievalAgentError(
            f"Ollama compatibility changed unauthorized generator fields: {sorted(changed)}"
        )
    return effective


class Phase15OllamaCompatiblePhase7Runtime(Phase7Runtime):
    """Phase-7 runtime with one code-audited, in-memory version successor."""

    def __init__(self, *, replay_only: bool) -> None:
        profile = load_ollama_server_compatibility_profile()
        validate_ollama_server_compatibility_profile(profile)
        frozen_config = load_phase7_config()
        self.config = frozen_config
        self.gold = load_phase7_gold()
        self.taxonomy = load_domain_taxonomy()
        self.embedding_config = load_embedding_config()
        self.neo4j_config = load_neo4j_config()
        self.replay_only = replay_only
        self.artifact_hashes = validate_phase7_contracts(
            frozen_config,
            self.gold,
            self.taxonomy,
            self.neo4j_config,
        )

        self.config = effective_phase7_config(profile)
        retrieval_gold = load_retrieval_gold()
        graph_gold = load_neo4j_graph_gold()
        self.preflight = validate_phase6_inputs(
            self.neo4j_config,
            self.embedding_config,
            self.taxonomy,
            retrieval_gold,
            graph_gold,
        )
        if (
            self.preflight.manifest_hash
            != self.config.input_contract.phase6_input_manifest_hash
        ):
            raise Phase7Error("Phase 6 input manifest hash drift")
        self.local = LocalExactRetriever(
            self.neo4j_config,
            self.embedding_config,
            self.taxonomy,
        )
        if (
            self.local.validation["manifest_hash"]
            != self.config.input_contract.phase6_local_manifest_hash
        ):
            raise Phase7Error("Phase 6 local retrieval manifest hash drift")

        self.generator_manifest = inspect_generator(self.config)
        self.non_sealed_generator_compatibility = {
            "profile_id": profile.profile_id,
            "allowed_drift": profile.allowed_drift,
            "frozen_ollama_server_version": profile.frozen_ollama_server_version,
            "compatible_ollama_server_version": (
                profile.compatible_ollama_server_version
            ),
            "generator_manifest_sha256": canonical_json_hash(
                self.generator_manifest
            ),
        }
        self.embedding_model, self.embedding_model_manifest = load_embedding_model(
            self.embedding_config,
            device=self.config.embedding_device,
        )
        self.store = Neo4jStore(self.neo4j_config)
        actual_database_hash = database_content_hash(self.neo4j_config, self.store)
        if actual_database_hash != self.config.input_contract.database_content_hash:
            self.store.close()
            raise Phase7Error("Phase 7 database content hash drift")
        self.database_hash = actual_database_hash
        self.graph = Neo4jRetriever(
            self.neo4j_config,
            self.embedding_config,
            self.taxonomy,
            self.preflight,
            self.store,
        )


class Phase15OllamaCompatibleRound18RetrievalRuntime(
    Phase15Round18RetrievalRuntime
):
    """Round-18 retrieval over the explicit compatible Phase-7 runtime."""

    def __init__(
        self,
        compatibility_profile: Phase15CompatibilityProfile | None = None,
        round18_profile: Phase15Round18Profile | None = None,
    ) -> None:
        self.compatibility_profile = (
            compatibility_profile or load_phase15_compatibility_profile()
        )
        validate_phase15_compatibility_profile(self.compatibility_profile)
        self.config = build_effective_retrieval_config(self.compatibility_profile)
        self.gold = load_retrieval_agent_gold()
        replay_only = os.getenv("PHASE7_REPLAY_ONLY", "false").lower() in {
            "true",
            "1",
        }
        self.phase7 = Phase15OllamaCompatiblePhase7Runtime(
            replay_only=replay_only
        )
        self.config = type(self.config).model_validate(
            {
                **self.config.model_dump(mode="json"),
                "generator": self.phase7.config.generator.model_dump(mode="json"),
            }
        )
        self.artifact_hashes = _validate_effective_config_against_phase7(
            self.config,
            self.phase7,
        )
        base_retrieval_runtime_contract_hash = canonical_json_hash(
            {
                "base_retrieval_contract_hash": retrieval_contract_hash(
                    self.config,
                    self.artifact_hashes,
                ),
                "llm_backend_contract_hash": llm_backend_contract_hash(),
                "ollama_server_compatibility_profile_id": (
                    self.phase7.non_sealed_generator_compatibility["profile_id"]
                ),
            }
        )
        self.round18_profile = round18_profile or load_phase15_round18_profile()
        validate_phase15_round18_profile(self.round18_profile)
        self.tools = Round18OnDemandRetrievalTools(
            self.phase7,
            self.round18_profile,
        )
        self.runtime_contract_hash = canonical_json_hash(
            {
                "base_retrieval_runtime_contract_hash": (
                    base_retrieval_runtime_contract_hash
                ),
                "round18_profile_id": self.round18_profile.profile_id,
                "retrieval_profile": "round18_experimental",
            }
        )
        self.planner = OllamaRetrievalPlanner(self.config)
        source_spec = self.config.input_contract.artifacts[
            self.config.source_descriptor_artifact
        ]
        source_path = _resolve_project_path(source_spec.path)
        self.source_descriptors = load_source_descriptors(
            source_path,
            self.config.budgets.max_source_descriptor_chars,
        )
        self.document_titles = _load_document_titles(source_path)
        self.subgraph = RetrievalEvidenceSubgraph(
            self.config,
            self.phase7.config,
            self.tools,
            self.planner,
            runtime_contract_hash=self.runtime_contract_hash,
            source_descriptors=self.source_descriptors,
        )
        self.experimental_stack_id = canonical_json_hash(
            {
                "compatibility_profile_id": self.compatibility_profile.profile_id,
                "round18_profile_id": self.round18_profile.profile_id,
                "retrieval_runtime_contract_hash": self.runtime_contract_hash,
            }
        )


class Phase15OllamaCompatibleRound18VerificationRuntime(
    Phase15Round18VerificationRuntime
):
    def __init__(
        self,
        compatibility_profile: Phase15CompatibilityProfile | None = None,
        round18_profile: Phase15Round18Profile | None = None,
    ) -> None:
        self.config = load_verification_config()
        self.gold = load_verification_gold()
        self.retrieval_runtime = Phase15OllamaCompatibleRound18RetrievalRuntime(
            compatibility_profile,
            round18_profile,
        )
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
            allowed_undated_statuses=(
                phase7_config.safety.allowed_undated_temporal_statuses
            ),
        )


class Phase15OllamaCompatibleRound18SpecialistRuntime(
    Phase15Round18SpecialistRuntime
):
    def __init__(self, *, numeric_calculator_enabled: bool = False) -> None:
        configured_backend = os.getenv("LLM_BACKEND", "ollama").strip().casefold()
        if configured_backend not in {"", "ollama", "deepseek"}:
            raise RetrievalAgentError(
                "Phase 15.8 requires LLM_BACKEND=ollama or deepseek"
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
                        update={
                            "numeric_formula_routes": overlay.numeric_formula_routes
                        }
                    )
                }
            )
        self.verification_runtime = (
            Phase15OllamaCompatibleRound18VerificationRuntime()
        )
        live_digest = (
            self.verification_runtime.retrieval_runtime.phase7.generator_manifest.get(
                "digest"
            )
        )
        if self.config.generator_digest != live_digest:
            self.verification_runtime.close()
            raise RetrievalAgentError(
                "Phase 15.8 generator digest differs from live Ollama"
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
        self.experimental_stack_id = canonical_json_hash(
            {
                "retrieval_stack_id": (
                    self.verification_runtime.retrieval_runtime.experimental_stack_id
                ),
                "specialist_runtime_contract_hash": self.runtime_contract_hash,
                "specialist_name": SPECIALIST_NAME,
            }
        )
        self.relevance_planner = OllamaRelevancePlanner(self.config)
        self.conclude_planner = OllamaConcludePlanner(self.config)
        self.fact_mapping_planner = OllamaFactMappingPlanner(self.config)


def _build_phase15_8_round18_base(
    *,
    numeric_calculator_enabled: bool,
) -> Any:
    return Phase15OllamaCompatibleRound18SpecialistRuntime(
        numeric_calculator_enabled=numeric_calculator_enabled
    )


def build_phase15_8_specialist_runtime(
    retrieval_profile: str,
    *,
    numeric_calculator_enabled: bool = False,
) -> Any:
    """Compose existing successors over the pinned compatible Phase-7 base."""

    if retrieval_profile != ROUND18_ROLE_AWARE_PROFILE:
        raise RetrievalAgentError(
            "Phase 15.8 compatibility currently supports round18_role_aware only"
        )
    profile = load_ollama_server_compatibility_profile()
    validate_ollama_server_compatibility_profile(profile)
    runtime = _build_phase15_8_round18_base(
        numeric_calculator_enabled=numeric_calculator_enabled
    )
    date_profile = load_round18_date_compatibility_profile()
    validate_round18_date_compatibility_profile(date_profile)
    runtime = _install_date_compatibility_successor(runtime, date_profile)
    role_profile = load_round18_role_aware_profile()
    validate_round18_role_aware_profile(role_profile)
    runtime = _install_role_aware_successor(runtime, role_profile)
    runtime = install_phase15_4_provider_successor(runtime)
    runtime = install_phase15_5_authority_scope_guard(runtime)
    runtime.ollama_server_compatibility_profile = profile
    for attribute in ("compatibility_stack_id", "experimental_stack_id"):
        if hasattr(runtime, attribute):
            setattr(
                runtime,
                attribute,
                canonical_json_hash(
                    {
                        "base_stack_id": getattr(runtime, attribute),
                        "ollama_server_compatibility_profile_id": profile.profile_id,
                        "runtime_contract_hash": runtime.runtime_contract_hash,
                    }
                ),
            )
    return runtime
