"""Provider-aware installer for the active Phase-15.4 demo stack.

The Round-18 source is protected by several preregistered hash inventories.
This successor composes a DeepSeek-primary retrieval planner after those
historical runtimes are constructed, preserving their files and evidence.
"""

from __future__ import annotations

from typing import Any

from legal_poc.io_utils import canonical_json_hash
from legal_poc.llm_backend import llm_backend_contract_hash
from legal_poc.phase15_deepseek_primary import (
    Phase15PrimaryRetrievalPlanner,
    build_phase15_retrieval_planner,
)
from legal_poc.phase15_round18_role_aware import (
    ROUND18_ROLE_AWARE_PROFILE,
)
from legal_poc.phase15_round18_role_aware import (
    build_phase15_demo_specialist_runtime as build_historical_demo_runtime,
)
from legal_poc.retrieval_agent import RetrievalEvidenceSubgraph
from legal_poc.specialist_lao_dong import specialist_contract_hash
from legal_poc.verification import verification_contract_hash


def install_phase15_4_provider_successor(runtime: Any) -> Any:
    verification_runtime = runtime.verification_runtime
    retrieval_runtime = verification_runtime.retrieval_runtime
    if isinstance(retrieval_runtime.planner, Phase15PrimaryRetrievalPlanner):
        return runtime

    base_retrieval_contract_hash = retrieval_runtime.runtime_contract_hash
    provider_contract_hash = llm_backend_contract_hash()
    successor_retrieval_contract_hash = canonical_json_hash(
        {
            "schema_version": "1.0",
            "base_retrieval_contract_hash": base_retrieval_contract_hash,
            "llm_backend_contract_hash": provider_contract_hash,
            "successor": "phase15_4_deepseek_primary",
        }
    )
    retrieval_runtime.planner = build_phase15_retrieval_planner(
        retrieval_runtime.config
    )
    retrieval_runtime.runtime_contract_hash = successor_retrieval_contract_hash
    retrieval_runtime.subgraph = RetrievalEvidenceSubgraph(
        retrieval_runtime.config,
        retrieval_runtime.phase7.config,
        retrieval_runtime.tools,
        retrieval_runtime.planner,
        runtime_contract_hash=successor_retrieval_contract_hash,
        source_descriptors=retrieval_runtime.source_descriptors,
    )

    for attribute in ("compatibility_stack_id", "experimental_stack_id"):
        if hasattr(retrieval_runtime, attribute):
            setattr(
                retrieval_runtime,
                attribute,
                canonical_json_hash(
                    {
                        "base_stack_id": getattr(retrieval_runtime, attribute),
                        "retrieval_runtime_contract_hash": (
                            successor_retrieval_contract_hash
                        ),
                        "llm_backend_contract_hash": provider_contract_hash,
                    }
                ),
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
    for attribute in ("compatibility_stack_id", "experimental_stack_id"):
        if hasattr(runtime, attribute):
            setattr(
                runtime,
                attribute,
                canonical_json_hash(
                    {
                        "base_stack_id": getattr(runtime, attribute),
                        "specialist_runtime_contract_hash": (
                            runtime.runtime_contract_hash
                        ),
                        "llm_backend_contract_hash": provider_contract_hash,
                    }
                ),
            )
    return runtime


def build_phase15_4_specialist_runtime(
    retrieval_profile: str = ROUND18_ROLE_AWARE_PROFILE,
    *,
    numeric_calculator_enabled: bool = False,
) -> Any:
    runtime = build_historical_demo_runtime(
        retrieval_profile,
        numeric_calculator_enabled=numeric_calculator_enabled,
    )
    return install_phase15_4_provider_successor(runtime)
