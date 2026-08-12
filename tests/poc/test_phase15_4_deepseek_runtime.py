from __future__ import annotations

from types import SimpleNamespace

from legal_poc import phase15_4_deepseek_runtime as module


def test_provider_successor_rebuilds_retrieval_and_upstream_contracts(
    monkeypatch,
) -> None:
    original_planner = object()
    selected_planner = object()
    retrieval_runtime = SimpleNamespace(
        config=object(),
        phase7=SimpleNamespace(config=object()),
        tools=object(),
        planner=original_planner,
        runtime_contract_hash="a" * 64,
        source_descriptors={},
        subgraph=object(),
        experimental_stack_id="b" * 64,
    )
    verification_runtime = SimpleNamespace(
        config=object(),
        retrieval_runtime=retrieval_runtime,
        runtime_contract_hash="c" * 64,
    )
    runtime = SimpleNamespace(
        config=object(),
        verification_runtime=verification_runtime,
        numeric_calculator_enabled=True,
        runtime_contract_hash="d" * 64,
        experimental_stack_id="e" * 64,
    )
    monkeypatch.setattr(
        module,
        "build_phase15_retrieval_planner",
        lambda _config: selected_planner,
    )
    monkeypatch.setattr(
        module,
        "RetrievalEvidenceSubgraph",
        lambda *_args, **kwargs: SimpleNamespace(contract=kwargs),
    )
    monkeypatch.setattr(module, "llm_backend_contract_hash", lambda: "f" * 64)
    monkeypatch.setattr(
        module,
        "verification_contract_hash",
        lambda *_args, **_kwargs: "1" * 64,
    )
    monkeypatch.setattr(
        module,
        "specialist_contract_hash",
        lambda *_args, **_kwargs: "2" * 64,
    )

    result = module.install_phase15_4_provider_successor(runtime)

    assert result is runtime
    assert retrieval_runtime.planner is selected_planner
    assert retrieval_runtime.runtime_contract_hash != "a" * 64
    assert retrieval_runtime.subgraph.contract["runtime_contract_hash"] == (
        retrieval_runtime.runtime_contract_hash
    )
    assert verification_runtime.runtime_contract_hash == "1" * 64
    assert runtime.runtime_contract_hash == "2" * 64
    assert runtime.experimental_stack_id != "e" * 64


def test_builder_composes_historical_runtime_without_mutating_source(
    monkeypatch,
) -> None:
    historical = object()
    installed = object()
    calls: list[tuple[str, bool]] = []

    def _build(profile: str, *, numeric_calculator_enabled: bool):
        calls.append((profile, numeric_calculator_enabled))
        return historical

    monkeypatch.setattr(module, "build_historical_demo_runtime", _build)
    monkeypatch.setattr(
        module,
        "install_phase15_4_provider_successor",
        lambda runtime: installed if runtime is historical else None,
    )

    result = module.build_phase15_4_specialist_runtime(
        "baseline_r2",
        numeric_calculator_enabled=True,
    )

    assert result is installed
    assert calls == [("baseline_r2", True)]
