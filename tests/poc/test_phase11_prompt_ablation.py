from __future__ import annotations

import pytest
from legal_poc.errors import RetrievalAgentError
from legal_poc.phase11_prompt_ablation import (
    build_prompt_candidates,
    evaluate_fixture_output,
    evaluate_live_candidate,
    load_ablation_cohort,
    load_ablation_config,
    select_candidate,
    validate_nonsealed_ablation,
)
from legal_poc.question_rewriter import load_question_rewrite_config


def test_ablation_contract_is_nonsealed_disjoint_and_fails_closed() -> None:
    result = validate_nonsealed_ablation()
    assert result["status"] == "PASS"
    assert result["experiment_status"] == "NON_SEALED_PROMPT_OPTIMIZATION"
    assert result["candidate_count"] == 5
    assert result["tune_fixture_count"] == 24
    assert result["search_validation_fixture_count"] == 40

    tune = load_ablation_cohort("tune")
    validation = load_ablation_cohort("search_validation")
    assert {row.narrative.casefold() for row in tune.fixtures}.isdisjoint(
        {row.narrative.casefold() for row in validation.fixtures}
    )


def test_candidates_are_true_component_ablations_and_length_regularized() -> None:
    experiment = load_ablation_config()
    canonical = load_question_rewrite_config()
    candidates = build_prompt_candidates(experiment, canonical)
    reference = candidates["current_rule_plus_example"]
    assert reference.config.prompt.rewrite_system == canonical.prompt.rewrite_system
    assert reference.config.prompt.rewrite_instruction == canonical.prompt.rewrite_instruction

    rule = experiment.removable_components["subject_direction_rule"].text.strip()
    example = experiment.removable_components["subject_direction_example"].text.strip()
    assert rule in candidates["rule_only"].config.prompt.rewrite_system
    assert example not in candidates["rule_only"].config.prompt.rewrite_instruction
    assert rule not in candidates["example_only"].config.prompt.rewrite_system
    assert example in candidates["example_only"].config.prompt.rewrite_instruction
    assert rule not in candidates["pre_subject_fix"].config.prompt.rewrite_system
    assert example not in candidates["pre_subject_fix"].config.prompt.rewrite_instruction
    assert candidates["compressed_rule_only"].total_chars < reference.total_chars


def test_semantic_fixture_evaluator_checks_null_required_and_forbidden() -> None:
    fixture = load_ablation_cohort("tune").fixtures[0]
    passed = evaluate_fixture_output(
        fixture,
        (
            "Người sử dụng lao động bắt người lao động nghỉ không báo trước "
            "thì có được bồi thường không?"
        ),
    )
    assert passed["passed"] is True

    inverted = evaluate_fixture_output(
        fixture,
        "Sếp tự nghỉ việc không báo trước thì người lao động có được bồi thường không?",
    )
    assert inverted["passed"] is False

    null_fixture = next(
        row for row in load_ablation_cohort("tune").fixtures if row.expected_null
    )
    assert evaluate_fixture_output(null_fixture, None)["passed"] is True
    assert evaluate_fixture_output(null_fixture, "Một câu hỏi tự bịa?")["passed"] is False


def _report(candidate_id: str, passed: bool) -> dict[str, object]:
    return {
        "candidate_id": candidate_id,
        "accuracy": 1.0 if passed else 0.0,
        "critical_failures": 0 if passed else 1,
        "results": [
            {
                "fixture_id": "fixture_a",
                "passed": passed,
                "critical": True,
            }
        ],
    }


def test_selection_uses_hard_gates_then_shortest_candidate() -> None:
    experiment = load_ablation_config()
    candidates = build_prompt_candidates(experiment)
    tune = {candidate_id: _report(candidate_id, True) for candidate_id in candidates}
    validation = {
        candidate_id: _report(candidate_id, True) for candidate_id in candidates
    }
    selection = select_candidate(experiment, candidates, tune, validation)
    assert selection["status"] == "WINNER_SELECTED"
    assert selection["winner_candidate_id"] == "pre_subject_fix"

    tune["pre_subject_fix"] = _report("pre_subject_fix", False)
    selection = select_candidate(experiment, candidates, tune, validation)
    assert selection["winner_candidate_id"] == "compressed_rule_only"
    assert selection["candidate_decisions"]["pre_subject_fix"]["eligible"] is False


def test_live_ablation_rejects_deepseek_before_model_construction(monkeypatch) -> None:
    monkeypatch.setenv("LLM_BACKEND", "deepseek")
    candidate = next(iter(build_prompt_candidates().values()))
    with pytest.raises(RetrievalAgentError, match="forbids DeepSeek"):
        evaluate_live_candidate(candidate, load_ablation_cohort("tune"))
