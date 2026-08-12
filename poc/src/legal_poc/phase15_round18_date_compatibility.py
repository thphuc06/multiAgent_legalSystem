"""Opt-in ISO-date compatibility successor for the frozen Round-18 stack.

The original ``round18_experimental`` implementation is left byte-for-byte
unchanged.  This module wraps only its expansion boundary so the graph receives
the same ``datetime.date`` type used by the baseline Phase-6 adapter.  It is a
non-sealed diagnostic successor and is deliberately not registered in the UI.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date
from pathlib import Path
from typing import Any, Literal

from pydantic import Field, model_validator

from legal_poc.io_utils import canonical_json_hash, load_json, sha256_file
from legal_poc.models import Neo4jArtifactSpec, StrictModel
from legal_poc.neo4j_phase import ExpansionResult
from legal_poc.paths import POC_ROOT, PROJECT_ROOT
from legal_poc.phase15_round18 import (
    RETRIEVAL_PROFILES,
    build_phase15_specialist_runtime,
)
from legal_poc.retrieval import RetrievalHit
from legal_poc.retrieval_agent import RetrievalEvidenceSubgraph
from legal_poc.specialist_lao_dong import specialist_contract_hash
from legal_poc.verification import verification_contract_hash

ROUND18_DATE_COMPATIBILITY_PROFILE_PATH = (
    POC_ROOT / "config" / "phase15_round18_date_compatibility.json"
)
ROUND18_DATE_COMPATIBLE_PROFILE = "round18_date_compatible"
EXPERIMENTAL_RETRIEVAL_PROFILES = (
    *RETRIEVAL_PROFILES,
    ROUND18_DATE_COMPATIBLE_PROFILE,
)

ExperimentalRetrievalProfile = Literal[
    "baseline_r2",
    "round18_experimental",
    "round18_date_compatible",
]

_PROHIBITED_CLAIMS = {
    "BLIND_VALIDATION_PASS",
    "DEFAULT_RETRIEVER_PROMOTION",
    "LEGAL_VALIDATION",
    "PRODUCTION_READY",
    "ROUND18_FROZEN_EQUIVALENCE",
}


class Round18DateCompatibilityProfile(StrictModel):
    schema_version: Literal["1.0"]
    profile_id: str = Field(pattern=r"^[0-9a-f]{64}$")
    state: Literal["NON_SEALED_DIAGNOSTIC_SUCCESSOR"]
    rule_version: Literal["2026-08-09.1"]
    retrieval_profile: Literal["round18_date_compatible"]
    base_retrieval_profile: Literal["round18_experimental"]
    cache_mode: Literal["bypass"]
    date_adapter: Literal["iso_8601_string_to_python_date"]
    invalid_date_policy: Literal["fail_before_graph_access"]
    round18_frozen_source_modified: Literal[False]
    ui_or_default_promotion_allowed: Literal[False]
    protected_artifacts: dict[str, Neo4jArtifactSpec]
    prohibited_claims: list[str]

    @model_validator(mode="after")
    def exact_boundary(self) -> Round18DateCompatibilityProfile:
        if set(self.prohibited_claims) != _PROHIBITED_CLAIMS:
            raise ValueError("date-compatibility prohibited claims drifted")
        if len(self.protected_artifacts) != 4:
            raise ValueError("date-compatibility protected inventory drifted")
        return self


def _profile_hash(profile: Round18DateCompatibilityProfile) -> str:
    return canonical_json_hash(profile.model_dump(mode="json", exclude={"profile_id"}))


def _project_path(relative_path: str) -> Path:
    path = (PROJECT_ROOT / relative_path).resolve()
    try:
        path.relative_to(PROJECT_ROOT.resolve())
    except ValueError as error:
        raise ValueError(
            f"date-compatibility artifact escapes project root: {relative_path}"
        ) from error
    return path


def load_round18_date_compatibility_profile(
    path: Path = ROUND18_DATE_COMPATIBILITY_PROFILE_PATH,
) -> Round18DateCompatibilityProfile:
    return Round18DateCompatibilityProfile.model_validate(load_json(path))


def validate_round18_date_compatibility_profile(
    profile: Round18DateCompatibilityProfile,
) -> dict[str, str]:
    if profile.profile_id != _profile_hash(profile):
        raise ValueError("Round-18 date-compatibility profile hash mismatch")
    hashes: dict[str, str] = {}
    for name, artifact in sorted(profile.protected_artifacts.items()):
        path = _project_path(artifact.path)
        if not path.is_file():
            raise ValueError(f"date-compatibility protected artifact missing: {name}")
        actual = sha256_file(path)
        hashes[name] = actual
        if actual != artifact.sha256:
            raise ValueError(f"date-compatibility protected artifact drift: {name}")
    return hashes


class Round18IsoDateExpansionAdapter:
    """Delegate ranking unchanged and normalize only the graph date boundary."""

    def __init__(self, inner: Any) -> None:
        self._inner = inner

    @property
    def last_trace(self) -> Any | None:
        return self._inner.last_trace

    def retrieve(
        self,
        query: str,
        *,
        domain: str,
        as_of_date: str | None,
    ) -> list[RetrievalHit]:
        return self._inner.retrieve(query, domain=domain, as_of_date=as_of_date)

    def expand(
        self,
        hits: Sequence[RetrievalHit],
        *,
        as_of_date: str | None,
    ) -> ExpansionResult:
        parsed_date = date.fromisoformat(as_of_date) if as_of_date else None
        return self._inner._runtime.graph.expand(hits, as_of_date=parsed_date)


def validate_experimental_retrieval_profile(value: str) -> ExperimentalRetrievalProfile:
    if value not in EXPERIMENTAL_RETRIEVAL_PROFILES:
        raise ValueError(f"Unsupported Phase 15 experimental retrieval profile: {value}")
    return value  # type: ignore[return-value]


def _install_date_compatibility_successor(
    runtime: Any,
    profile: Round18DateCompatibilityProfile,
) -> Any:
    verification_runtime = runtime.verification_runtime
    retrieval_runtime = verification_runtime.retrieval_runtime
    base_retrieval_contract_hash = retrieval_runtime.runtime_contract_hash
    base_stack_id = retrieval_runtime.experimental_stack_id
    wrapped_tools = Round18IsoDateExpansionAdapter(retrieval_runtime.tools)
    successor_retrieval_contract_hash = canonical_json_hash(
        {
            "schema_version": "1.0",
            "base_retrieval_contract_hash": base_retrieval_contract_hash,
            "date_compatibility_profile_id": profile.profile_id,
            "retrieval_profile": profile.retrieval_profile,
        }
    )
    retrieval_runtime.tools = wrapped_tools
    retrieval_runtime.runtime_contract_hash = successor_retrieval_contract_hash
    retrieval_runtime.subgraph = RetrievalEvidenceSubgraph(
        retrieval_runtime.config,
        retrieval_runtime.phase7.config,
        wrapped_tools,
        retrieval_runtime.planner,
        runtime_contract_hash=successor_retrieval_contract_hash,
        source_descriptors=retrieval_runtime.source_descriptors,
    )
    retrieval_runtime.experimental_stack_id = canonical_json_hash(
        {
            "base_stack_id": base_stack_id,
            "date_compatibility_profile_id": profile.profile_id,
            "retrieval_runtime_contract_hash": successor_retrieval_contract_hash,
        }
    )
    verification_runtime.runtime_contract_hash = verification_contract_hash(
        verification_runtime.config,
        retrieval_runtime_contract_hash=successor_retrieval_contract_hash,
    )
    runtime.runtime_contract_hash = specialist_contract_hash(
        runtime.config,
        verification_contract_hash=verification_runtime.runtime_contract_hash,
        numeric_calculator_enabled=runtime.numeric_calculator_enabled,
    )
    runtime.experimental_stack_id = canonical_json_hash(
        {
            "retrieval_stack_id": retrieval_runtime.experimental_stack_id,
            "specialist_runtime_contract_hash": runtime.runtime_contract_hash,
            "date_compatibility_profile_id": profile.profile_id,
        }
    )
    return runtime


def build_phase15_experimental_specialist_runtime(
    retrieval_profile: str = "baseline_r2",
    *,
    numeric_calculator_enabled: bool = False,
) -> Any:
    """Build old profiles unchanged or the opt-in date-compatible successor."""

    selected = validate_experimental_retrieval_profile(retrieval_profile)
    if selected != ROUND18_DATE_COMPATIBLE_PROFILE:
        return build_phase15_specialist_runtime(
            selected,
            numeric_calculator_enabled=numeric_calculator_enabled,
        )
    profile = load_round18_date_compatibility_profile()
    validate_round18_date_compatibility_profile(profile)
    runtime = build_phase15_specialist_runtime(
        profile.base_retrieval_profile,
        numeric_calculator_enabled=numeric_calculator_enabled,
    )
    return _install_date_compatibility_successor(runtime, profile)
