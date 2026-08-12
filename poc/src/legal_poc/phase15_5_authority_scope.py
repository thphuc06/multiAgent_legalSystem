"""Non-sealed authority/scope guard for the active Phase-15.5 demo stack.

The frozen Round-18 ranker and its protected role-aware successor remain
unchanged.  This module performs one bounded arbitration over the candidates
they already returned: for a general obligation query, a same-role candidate
from a strictly higher authority band may replace the first candidate.
Explicit instrument-identity selections remain untouched.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from pydantic import Field, model_validator

from legal_poc.io_utils import canonical_json_hash, load_json, sha256_file
from legal_poc.models import Neo4jArtifactSpec, StrictModel
from legal_poc.neo4j_phase import ExpansionResult
from legal_poc.paths import POC_ROOT, PROJECT_ROOT
from legal_poc.phase15_4_deepseek_runtime import (
    build_phase15_4_specialist_runtime,
)
from legal_poc.phase15_round18_role_aware import (
    ROUND18_ROLE_AWARE_PROFILE,
    Round18RoleAwareProfile,
    Round18RoleAwareRetrievalAdapter,
    _unwrap_round18_tools,
    contains_obligation_query_marker,
    infer_question_role,
    infer_title_obligation_role,
    load_round18_role_aware_profile,
    phrase_overlap_score,
)
from legal_poc.retrieval import RetrievalHit
from legal_poc.retrieval_agent import RetrievalEvidenceSubgraph
from legal_poc.specialist_lao_dong import specialist_contract_hash
from legal_poc.verification import verification_contract_hash

PHASE15_5_AUTHORITY_SCOPE_PROFILE_PATH = (
    POC_ROOT / "config" / "phase15_5_authority_scope_guard.json"
)

_PROHIBITED_CLAIMS = {
    "BLIND_VALIDATION_PASS",
    "LEGAL_VALIDATION",
    "PRODUCTION_READY",
    "ROUND18_FROZEN_EQUIVALENCE",
}


class Phase15AuthorityScopeProfile(StrictModel):
    schema_version: Literal["1.0"]
    profile_id: str = Field(pattern=r"^[0-9a-f]{64}$")
    state: Literal["NON_SEALED_DEMO_SUCCESSOR"]
    rule_version: Literal["2026-08-09.1"]
    retrieval_profile: Literal["round18_role_aware"]
    base_runtime: Literal["phase15_4_deepseek_primary"]
    candidate_window_max: int = Field(ge=2, le=5)
    minimum_authority_gain: int = Field(ge=1, le=2)
    identity_selection_reasons: list[str] = Field(min_length=1)
    frozen_predecessors_modified: Literal[False]
    protected_artifacts: dict[str, Neo4jArtifactSpec] = Field(min_length=4)
    prohibited_claims: list[str]

    @model_validator(mode="after")
    def exact_boundary(self) -> Phase15AuthorityScopeProfile:
        reasons = [reason.casefold().strip() for reason in self.identity_selection_reasons]
        if any(not reason for reason in reasons):
            raise ValueError("authority/scope identity reasons cannot be blank")
        if len(reasons) != len(set(reasons)):
            raise ValueError("authority/scope identity reasons must be unique")
        if set(self.prohibited_claims) != _PROHIBITED_CLAIMS:
            raise ValueError("authority/scope prohibited claims drifted")
        return self


@dataclass(frozen=True)
class AuthorityScopeTrace:
    applied: bool
    reason: str
    selection_reason: str | None
    question_role: str | None
    original_top_role: str | None
    promoted_role: str | None
    original_authority_band: int | None
    promoted_authority_band: int | None
    original_top_dieu_id: str | None
    promoted_dieu_id: str | None
    original_owner_id: str | None
    promoted_owner_id: str | None
    candidate_window_size: int
    top_article_set_invariant: bool


def _profile_hash(profile: Phase15AuthorityScopeProfile) -> str:
    return canonical_json_hash(profile.model_dump(mode="json", exclude={"profile_id"}))


def _project_path(relative_path: str) -> Path:
    path = (PROJECT_ROOT / relative_path).resolve()
    try:
        path.relative_to(PROJECT_ROOT.resolve())
    except ValueError as error:
        raise ValueError(
            f"authority/scope artifact escapes project root: {relative_path}"
        ) from error
    return path


def load_phase15_authority_scope_profile(
    path: Path = PHASE15_5_AUTHORITY_SCOPE_PROFILE_PATH,
) -> Phase15AuthorityScopeProfile:
    return Phase15AuthorityScopeProfile.model_validate(load_json(path))


def validate_phase15_authority_scope_profile(
    profile: Phase15AuthorityScopeProfile,
) -> dict[str, str]:
    if profile.profile_id != _profile_hash(profile):
        raise ValueError("Phase-15.5 authority/scope profile hash mismatch")
    hashes: dict[str, str] = {}
    for name, artifact in sorted(profile.protected_artifacts.items()):
        path = _project_path(artifact.path)
        if not path.is_file():
            raise ValueError(f"authority/scope protected artifact missing: {name}")
        actual = sha256_file(path)
        hashes[name] = actual
        if actual != artifact.sha256:
            raise ValueError(f"authority/scope protected artifact drift: {name}")
    return hashes


def _find_role_adapter(tools: Any) -> Round18RoleAwareRetrievalAdapter:
    current = tools
    visited: set[int] = set()
    while id(current) not in visited:
        visited.add(id(current))
        if isinstance(current, Round18RoleAwareRetrievalAdapter):
            return current
        inner = getattr(current, "_inner", None)
        if inner is None:
            break
        current = inner
    raise ValueError("authority/scope guard requires the role-aware predecessor")


def _selection_reason(base_tools: Any) -> str | None:
    trace = getattr(base_tools, "last_trace", None)
    value = getattr(trace, "selection_reason", None)
    return str(value).casefold().strip() if value is not None else None


class AuthorityScopeRetrievalAdapter:
    """Prefer a same-role, higher-authority member of the existing top five."""

    def __init__(
        self,
        inner: Any,
        profile: Phase15AuthorityScopeProfile,
        role_profile: Round18RoleAwareProfile,
    ) -> None:
        self._inner = inner
        self._profile = profile
        self._role_profile = role_profile
        self._role_adapter = _find_role_adapter(inner)
        self.authority_scope_trace = self._empty_trace("not_run")

    @property
    def last_trace(self) -> Any | None:
        return self._inner.last_trace

    @property
    def role_trace(self) -> Any | None:
        return getattr(self._inner, "role_trace", None)

    def _empty_trace(
        self,
        reason: str,
        *,
        selection_reason: str | None = None,
        question_role: str | None = None,
        original: RetrievalHit | None = None,
        original_role: str | None = None,
        original_authority_band: int | None = None,
        promoted: RetrievalHit | None = None,
        promoted_role: str | None = None,
        promoted_authority_band: int | None = None,
        candidate_window_size: int = 0,
    ) -> AuthorityScopeTrace:
        return AuthorityScopeTrace(
            applied=False,
            reason=reason,
            selection_reason=selection_reason,
            question_role=question_role,
            original_top_role=original_role,
            promoted_role=promoted_role,
            original_authority_band=original_authority_band,
            promoted_authority_band=promoted_authority_band,
            original_top_dieu_id=original.dieu_id if original is not None else None,
            promoted_dieu_id=promoted.dieu_id if promoted is not None else None,
            original_owner_id=original.owner_id if original is not None else None,
            promoted_owner_id=promoted.owner_id if promoted is not None else None,
            candidate_window_size=candidate_window_size,
            top_article_set_invariant=True,
        )

    def retrieve(
        self,
        query: str,
        *,
        domain: str,
        as_of_date: str | None,
    ) -> list[RetrievalHit]:
        hits = self._inner.retrieve(query, domain=domain, as_of_date=as_of_date)
        if not hits:
            self.authority_scope_trace = self._empty_trace("no_candidates")
            return hits

        window = hits[: self._profile.candidate_window_max]
        base_tools = _unwrap_round18_tools(self._inner)
        selection_reason = _selection_reason(base_tools)
        original = hits[0]
        original_authority = self._role_adapter._authority_band(base_tools, original)
        question_role = infer_question_role(query, self._role_profile.role_aliases)
        original_role = infer_title_obligation_role(
            str(base_tools.titles.get(original.dieu_id, "")),
            self._role_profile.role_aliases,
            self._role_profile.obligation_owner_markers,
        )
        relation_exposed = contains_obligation_query_marker(
            query,
            self._role_profile.obligation_query_markers,
        )

        if selection_reason in {
            reason.casefold().strip()
            for reason in self._profile.identity_selection_reasons
        }:
            self.authority_scope_trace = self._empty_trace(
                "explicit_instrument_identity_preserved",
                selection_reason=selection_reason,
                question_role=question_role,
                original=original,
                original_role=original_role,
                original_authority_band=original_authority,
                candidate_window_size=len(window),
            )
            return hits
        if question_role is None or not relation_exposed:
            self.authority_scope_trace = self._empty_trace(
                "relation_gate_not_satisfied",
                selection_reason=selection_reason,
                question_role=question_role,
                original=original,
                original_role=original_role,
                original_authority_band=original_authority,
                candidate_window_size=len(window),
            )
            return hits

        candidates: list[
            tuple[int, tuple[int, int, int], float, int, RetrievalHit]
        ] = []
        for position, hit in enumerate(window):
            title_role = infer_title_obligation_role(
                str(base_tools.titles.get(hit.dieu_id, "")),
                self._role_profile.role_aliases,
                self._role_profile.obligation_owner_markers,
            )
            if title_role != question_role:
                continue
            representative = self._role_adapter._best_owner(
                base_tools=base_tools,
                article_hit=hit,
                question=query,
                as_of_date=as_of_date,
            )
            candidates.append(
                (
                    self._role_adapter._authority_band(base_tools, representative),
                    phrase_overlap_score(
                        query,
                        str(base_tools.raw_text.get(representative.owner_id, "")),
                        minimum=self._role_profile.phrase_ngram_min,
                        maximum=self._role_profile.phrase_ngram_max,
                    ),
                    hit.score,
                    -position,
                    representative,
                )
            )

        selected = max(candidates, default=None, key=lambda item: item[:-1])
        promoted = selected[-1] if selected is not None else None
        promoted_authority = selected[0] if selected is not None else None
        promoted_position = next(
            (
                index
                for index, hit in enumerate(hits)
                if promoted is not None and hit.dieu_id == promoted.dieu_id
            ),
            None,
        )
        should_promote = (
            promoted is not None
            and promoted_position is not None
            and promoted_authority is not None
            and promoted_authority - original_authority
            >= self._profile.minimum_authority_gain
        )
        if not should_promote:
            self.authority_scope_trace = self._empty_trace(
                "no_strictly_higher_authority_candidate",
                selection_reason=selection_reason,
                question_role=question_role,
                original=original,
                original_role=original_role,
                original_authority_band=original_authority,
                promoted=promoted,
                promoted_role=question_role if promoted is not None else None,
                promoted_authority_band=promoted_authority,
                candidate_window_size=len(window),
            )
            return hits

        assert promoted is not None and promoted_position is not None
        reordered = [
            promoted,
            *hits[:promoted_position],
            *hits[promoted_position + 1 :],
        ]
        before_articles = {hit.dieu_id for hit in hits}
        after_articles = {hit.dieu_id for hit in reordered}
        self.authority_scope_trace = AuthorityScopeTrace(
            applied=True,
            reason="same_role_higher_authority_recovery",
            selection_reason=selection_reason,
            question_role=question_role,
            original_top_role=original_role,
            promoted_role=question_role,
            original_authority_band=original_authority,
            promoted_authority_band=promoted_authority,
            original_top_dieu_id=original.dieu_id,
            promoted_dieu_id=promoted.dieu_id,
            original_owner_id=original.owner_id,
            promoted_owner_id=promoted.owner_id,
            candidate_window_size=len(window),
            top_article_set_invariant=before_articles == after_articles,
        )
        return reordered

    def expand(
        self,
        hits: Sequence[RetrievalHit],
        *,
        as_of_date: str | None,
    ) -> ExpansionResult:
        return self._inner.expand(hits, as_of_date=as_of_date)


def install_phase15_5_authority_scope_guard(runtime: Any) -> Any:
    profile = load_phase15_authority_scope_profile()
    validate_phase15_authority_scope_profile(profile)
    role_profile = load_round18_role_aware_profile()
    verification_runtime = runtime.verification_runtime
    retrieval_runtime = verification_runtime.retrieval_runtime
    if isinstance(retrieval_runtime.tools, AuthorityScopeRetrievalAdapter):
        return runtime

    base_retrieval_contract_hash = retrieval_runtime.runtime_contract_hash
    wrapped_tools = AuthorityScopeRetrievalAdapter(
        retrieval_runtime.tools,
        profile,
        role_profile,
    )
    successor_retrieval_contract_hash = canonical_json_hash(
        {
            "schema_version": "1.0",
            "base_retrieval_contract_hash": base_retrieval_contract_hash,
            "authority_scope_profile_id": profile.profile_id,
            "successor": "phase15_5_authority_scope_guard",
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
                        "authority_scope_profile_id": profile.profile_id,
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
                        "specialist_runtime_contract_hash": runtime.runtime_contract_hash,
                        "authority_scope_profile_id": profile.profile_id,
                    }
                ),
            )
    return runtime


def build_phase15_5_specialist_runtime(
    retrieval_profile: str = ROUND18_ROLE_AWARE_PROFILE,
    *,
    numeric_calculator_enabled: bool = False,
) -> Any:
    runtime = build_phase15_4_specialist_runtime(
        retrieval_profile,
        numeric_calculator_enabled=numeric_calculator_enabled,
    )
    if retrieval_profile != ROUND18_ROLE_AWARE_PROFILE:
        return runtime
    return install_phase15_5_authority_scope_guard(runtime)
