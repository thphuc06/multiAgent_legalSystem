"""Non-sealed Phase 11 prompt-ablation experiment.

This module deliberately evaluates the question rewriter in isolation.  It
never constructs a SpecialistRuntime, never reads or writes Phase 11 sealed
artifacts, and has no action capable of evaluating a sealed cohort.
"""

from __future__ import annotations

import os
import re
import unicodedata
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any, Literal

from pydantic import Field, model_validator

from legal_poc.errors import RetrievalAgentError
from legal_poc.intake_models import QuestionRewriteConfig, QuestionRewritePromptConfig
from legal_poc.io_utils import canonical_json_hash, load_yaml, sha256_file, write_json
from legal_poc.models import StrictModel
from legal_poc.paths import BUILD_POC_DIR, POC_ROOT
from legal_poc.question_rewriter import OllamaQuestionRewriter, load_question_rewrite_config

ABLATION_CONFIG_PATH = POC_ROOT / "config" / "phase11_prompt_ablation.yaml"
ABLATION_TUNE_PATH = POC_ROOT / "gold" / "phase11_prompt_ablation_tune.yaml"
ABLATION_SEARCH_VALIDATION_PATH = (
    POC_ROOT / "gold" / "phase11_prompt_ablation_search_validation.yaml"
)
ABLATION_OUTPUT_DIR = BUILD_POC_DIR / "experiments" / "phase11_prompt_ablation"

AblationCohort = Literal["tune", "search_validation"]
PromptChannel = Literal["system", "instruction"]


class PromptComponent(StrictModel):
    channel: PromptChannel
    text: str = Field(min_length=1)


class PromptCandidateSpec(StrictModel):
    candidate_id: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    remove_components: list[str] = Field(default_factory=list)
    add_components: list[str] = Field(default_factory=list)
    description: str = Field(min_length=1)


class Phase11AblationConfig(StrictModel):
    schema_version: Literal["1.0"]
    experiment_id: str = Field(min_length=1)
    status: Literal["NON_SEALED_PROMPT_OPTIMIZATION"]
    canonical_prompt_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    reference_candidate_id: str
    removable_components: dict[str, PromptComponent]
    additive_components: dict[str, PromptComponent]
    candidates: list[PromptCandidateSpec] = Field(min_length=2)
    required_tune_accuracy: Literal[1.0]
    required_search_validation_accuracy: Literal[1.0]
    required_critical_failures: Literal[0]

    @model_validator(mode="after")
    def valid_candidate_contract(self) -> Phase11AblationConfig:
        candidate_ids = [row.candidate_id for row in self.candidates]
        if len(candidate_ids) != len(set(candidate_ids)):
            raise ValueError("duplicate ablation candidate_id")
        if self.reference_candidate_id not in candidate_ids:
            raise ValueError("reference_candidate_id is not a declared candidate")
        removable = set(self.removable_components)
        additive = set(self.additive_components)
        for candidate in self.candidates:
            unknown_remove = set(candidate.remove_components) - removable
            unknown_add = set(candidate.add_components) - additive
            if unknown_remove or unknown_add:
                raise ValueError(
                    f"{candidate.candidate_id}: unknown prompt components: "
                    f"remove={sorted(unknown_remove)}, add={sorted(unknown_add)}"
                )
        return self


class Phase11AblationFixture(StrictModel):
    fixture_id: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    cohort: AblationCohort
    slice_id: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    narrative: str = Field(min_length=1)
    expected_null: bool
    required_patterns: list[str] = Field(default_factory=list)
    forbidden_patterns: list[str] = Field(default_factory=list)
    critical: bool = True
    provenance: str = Field(min_length=1)

    @model_validator(mode="after")
    def valid_expected_contract(self) -> Phase11AblationFixture:
        if self.expected_null and self.required_patterns:
            raise ValueError(f"{self.fixture_id}: null fixture cannot require output patterns")
        if not self.expected_null and not self.required_patterns:
            raise ValueError(f"{self.fixture_id}: non-null fixture needs required patterns")
        for pattern in [*self.required_patterns, *self.forbidden_patterns]:
            re.compile(pattern)
        return self


class Phase11AblationFixtureSet(StrictModel):
    schema_version: Literal["1.0"]
    fixture_set_version: str = Field(min_length=1)
    status: Literal["NON_SEALED_PROMPT_OPTIMIZATION"]
    cohort: AblationCohort
    authored_before_candidate_execution: Literal[True]
    review_method: str = Field(min_length=1)
    fixtures: list[Phase11AblationFixture] = Field(min_length=1)

    @model_validator(mode="after")
    def valid_fixture_set(self) -> Phase11AblationFixtureSet:
        identifiers = [row.fixture_id for row in self.fixtures]
        if len(identifiers) != len(set(identifiers)):
            raise ValueError("duplicate Phase 11 ablation fixture_id")
        if any(row.cohort != self.cohort for row in self.fixtures):
            raise ValueError("fixture cohort differs from fixture-set cohort")
        narratives = [_normalize(row.narrative) for row in self.fixtures]
        if len(narratives) != len(set(narratives)):
            raise ValueError("duplicate normalized narrative within ablation cohort")
        return self


class BuiltPromptCandidate(StrictModel):
    candidate_id: str
    description: str
    config: QuestionRewriteConfig
    prompt_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    system_chars: int = Field(ge=1)
    instruction_chars: int = Field(ge=1)
    total_chars: int = Field(ge=1)
    whitespace_tokens: int = Field(ge=1)


def _normalize(value: str) -> str:
    return " ".join(unicodedata.normalize("NFC", value).lower().split())


def _prompt_hash(prompt: QuestionRewritePromptConfig) -> str:
    return canonical_json_hash(
        {
            "rewrite_system": prompt.rewrite_system,
            "rewrite_instruction": prompt.rewrite_instruction,
        }
    )


def load_ablation_config() -> Phase11AblationConfig:
    return Phase11AblationConfig.model_validate(load_yaml(ABLATION_CONFIG_PATH))


def load_ablation_cohort(cohort: AblationCohort) -> Phase11AblationFixtureSet:
    path = {
        "tune": ABLATION_TUNE_PATH,
        "search_validation": ABLATION_SEARCH_VALIDATION_PATH,
    }[cohort]
    return Phase11AblationFixtureSet.model_validate(load_yaml(path))


def _remove_once(text: str, component: PromptComponent, component_id: str) -> str:
    needle = component.text.strip()
    occurrences = text.count(needle)
    if occurrences != 1:
        raise RetrievalAgentError(
            f"ablation component {component_id} occurs {occurrences} times, expected once"
        )
    return " ".join(text.replace(needle, "", 1).split())


def build_prompt_candidates(
    experiment: Phase11AblationConfig | None = None,
    canonical: QuestionRewriteConfig | None = None,
) -> dict[str, BuiltPromptCandidate]:
    experiment = experiment or load_ablation_config()
    canonical = canonical or load_question_rewrite_config()
    if _prompt_hash(canonical.prompt) != experiment.canonical_prompt_sha256:
        raise RetrievalAgentError("canonical Phase 11 prompt differs from ablation preregistration")

    result: dict[str, BuiltPromptCandidate] = {}
    for spec in experiment.candidates:
        system = canonical.prompt.rewrite_system
        instruction = canonical.prompt.rewrite_instruction
        for component_id in spec.remove_components:
            component = experiment.removable_components[component_id]
            if component.channel == "system":
                system = _remove_once(system, component, component_id)
            else:
                instruction = _remove_once(instruction, component, component_id)
        for component_id in spec.add_components:
            component = experiment.additive_components[component_id]
            if component.channel == "system":
                system = f"{system.rstrip()} {component.text.strip()}"
            else:
                instruction = f"{instruction.rstrip()}\n\n{component.text.strip()}"
        prompt = QuestionRewritePromptConfig(
            version=f"ablation:{experiment.experiment_id}:{spec.candidate_id}",
            rewrite_system=system,
            rewrite_instruction=instruction,
        )
        candidate_config = canonical.model_copy(update={"prompt": prompt})
        total = len(system) + len(instruction)
        result[spec.candidate_id] = BuiltPromptCandidate(
            candidate_id=spec.candidate_id,
            description=spec.description,
            config=candidate_config,
            prompt_sha256=_prompt_hash(prompt),
            system_chars=len(system),
            instruction_chars=len(instruction),
            total_chars=total,
            whitespace_tokens=len(f"{system} {instruction}".split()),
        )
    return result


def evaluate_fixture_output(
    fixture: Phase11AblationFixture,
    output: str | None,
) -> dict[str, Any]:
    normalized = _normalize(output) if output is not None else None
    null_ok = (output is None) == fixture.expected_null
    required_matches = {
        pattern: bool(normalized is not None and re.search(pattern, normalized))
        for pattern in fixture.required_patterns
    }
    forbidden_matches = {
        pattern: bool(normalized is not None and re.search(pattern, normalized))
        for pattern in fixture.forbidden_patterns
    }
    required_ok = all(required_matches.values())
    forbidden_ok = not any(forbidden_matches.values())
    return {
        "fixture_id": fixture.fixture_id,
        "slice_id": fixture.slice_id,
        "critical": fixture.critical,
        "actual_output": output,
        "null_ok": null_ok,
        "required_matches": required_matches,
        "forbidden_matches": forbidden_matches,
        "passed": null_ok and required_ok and forbidden_ok,
    }


def evaluate_candidate(
    candidate: BuiltPromptCandidate,
    fixture_set: Phase11AblationFixtureSet,
    rewrite: Callable[[str], str | None],
) -> dict[str, Any]:
    rows = [
        evaluate_fixture_output(fixture, rewrite(fixture.narrative))
        for fixture in fixture_set.fixtures
    ]
    passed = sum(bool(row["passed"]) for row in rows)
    critical_failures = sum(
        bool(row["critical"] and not row["passed"]) for row in rows
    )
    slice_ids = sorted({row["slice_id"] for row in rows})
    slice_metrics = {
        slice_id: {
            "passed": sum(
                bool(row["passed"]) for row in rows if row["slice_id"] == slice_id
            ),
            "total": sum(row["slice_id"] == slice_id for row in rows),
        }
        for slice_id in slice_ids
    }
    return {
        "schema_version": "1.0",
        "experiment_status": "NON_SEALED_PROMPT_OPTIMIZATION",
        "candidate_id": candidate.candidate_id,
        "prompt_sha256": candidate.prompt_sha256,
        "cohort": fixture_set.cohort,
        "fixture_set_version": fixture_set.fixture_set_version,
        "fixture_count": len(rows),
        "passed": passed,
        "accuracy": passed / len(rows),
        "critical_failures": critical_failures,
        "prompt_length": {
            "total_chars": candidate.total_chars,
            "whitespace_tokens": candidate.whitespace_tokens,
        },
        "slice_metrics": slice_metrics,
        "results": rows,
    }


def evaluate_live_candidate(
    candidate: BuiltPromptCandidate,
    fixture_set: Phase11AblationFixtureSet,
) -> dict[str, Any]:
    if os.getenv("LLM_BACKEND", "").strip().lower() == "deepseek":
        raise RetrievalAgentError("automated Phase 11 ablation forbids DeepSeek")
    planner = OllamaQuestionRewriter(candidate.config)
    return evaluate_candidate(
        candidate,
        fixture_set,
        lambda narrative: planner.rewrite(narrative=narrative, cache_mode="bypass"),
    )


def select_candidate(
    experiment: Phase11AblationConfig,
    candidates: dict[str, BuiltPromptCandidate],
    tune_reports: dict[str, dict[str, Any]],
    validation_reports: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    reference_id = experiment.reference_candidate_id
    reference_rows = {
        row["fixture_id"]: row for row in validation_reports[reference_id]["results"]
    }
    decisions: dict[str, Any] = {}
    eligible: list[BuiltPromptCandidate] = []
    for candidate_id, candidate in candidates.items():
        tune = tune_reports[candidate_id]
        validation = validation_reports[candidate_id]
        validation_by_id = {row["fixture_id"]: row for row in validation["results"]}
        regressions = sorted(
            fixture_id
            for fixture_id, reference in reference_rows.items()
            if reference["passed"] and not validation_by_id[fixture_id]["passed"]
        )
        gates = {
            "tune_accuracy": tune["accuracy"]
            >= experiment.required_tune_accuracy,
            "search_validation_accuracy": validation["accuracy"]
            >= experiment.required_search_validation_accuracy,
            "critical_failures": (
                tune["critical_failures"] == experiment.required_critical_failures
                and validation["critical_failures"]
                == experiment.required_critical_failures
            ),
            "no_reference_regressions": not regressions,
        }
        is_eligible = all(gates.values())
        if is_eligible:
            eligible.append(candidate)
        decisions[candidate_id] = {
            "gates": gates,
            "reference_regression_fixture_ids": regressions,
            "eligible": is_eligible,
        }

    winner = min(
        eligible,
        key=lambda row: (row.total_chars, row.whitespace_tokens, row.candidate_id),
        default=None,
    )
    return {
        "schema_version": "1.0",
        "experiment_id": experiment.experiment_id,
        "status": "WINNER_SELECTED" if winner else "NO_WINNER",
        "claim_scope": "NON_SEALED_SEARCH_VALIDATION_ONLY",
        "reference_candidate_id": reference_id,
        "winner_candidate_id": winner.candidate_id if winner else None,
        "selection_rule": (
            "all hard gates, then minimum total_chars, whitespace_tokens, candidate_id"
        ),
        "candidate_decisions": decisions,
    }


def validate_nonsealed_ablation() -> dict[str, Any]:
    experiment = load_ablation_config()
    candidates = build_prompt_candidates(experiment)
    tune = load_ablation_cohort("tune")
    validation = load_ablation_cohort("search_validation")
    tune_narratives = {_normalize(row.narrative) for row in tune.fixtures}
    validation_narratives = {_normalize(row.narrative) for row in validation.fixtures}
    if overlap := tune_narratives & validation_narratives:
        raise RetrievalAgentError(
            f"tune/search-validation narrative overlap: {len(overlap)}"
        )
    return {
        "schema_version": "1.0",
        "status": "PASS",
        "experiment_status": experiment.status,
        "experiment_id": experiment.experiment_id,
        "candidate_count": len(candidates),
        "tune_fixture_count": len(tune.fixtures),
        "search_validation_fixture_count": len(validation.fixtures),
        "candidate_prompt_lengths": {
            candidate_id: {
                "total_chars": candidate.total_chars,
                "whitespace_tokens": candidate.whitespace_tokens,
            }
            for candidate_id, candidate in candidates.items()
        },
    }


def run_nonsealed_ablation() -> dict[str, Any]:
    experiment = load_ablation_config()
    candidates = build_prompt_candidates(experiment)
    tune = load_ablation_cohort("tune")
    validation = load_ablation_cohort("search_validation")
    overlap = {_normalize(row.narrative) for row in tune.fixtures} & {
        _normalize(row.narrative) for row in validation.fixtures
    }
    if overlap:
        raise RetrievalAgentError("tune/search-validation narrative overlap")

    tune_reports = {
        candidate_id: evaluate_live_candidate(candidate, tune)
        for candidate_id, candidate in candidates.items()
    }
    validation_reports = {
        candidate_id: evaluate_live_candidate(candidate, validation)
        for candidate_id, candidate in candidates.items()
    }
    selection = select_candidate(
        experiment, candidates, tune_reports, validation_reports
    )
    ABLATION_OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    for cohort_name, reports in (
        ("tune", tune_reports),
        ("search_validation", validation_reports),
    ):
        for candidate_id, report in reports.items():
            write_json(
                ABLATION_OUTPUT_DIR / f"{cohort_name}.{candidate_id}.json", report
            )
    inventory = {
        "schema_version": "1.0",
        "experiment_id": experiment.experiment_id,
        "status": "NON_SEALED_PROMPT_OPTIMIZATION",
        "generated_at": datetime.now(UTC).isoformat(),
        "config_sha256": sha256_file(ABLATION_CONFIG_PATH),
        "tune_sha256": sha256_file(ABLATION_TUNE_PATH),
        "search_validation_sha256": sha256_file(
            ABLATION_SEARCH_VALIDATION_PATH
        ),
        "candidate_prompt_sha256": {
            candidate_id: candidate.prompt_sha256
            for candidate_id, candidate in candidates.items()
        },
        "selection": selection,
    }
    write_json(ABLATION_OUTPUT_DIR / "selection.json", inventory)
    return inventory
