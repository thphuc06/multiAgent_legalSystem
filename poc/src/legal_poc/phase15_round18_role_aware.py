"""Non-sealed Round-18 demo successor with bounded relation safeguards.

This module does not edit the frozen Round-18 ranker or Phase-6/7 retrieval
code.  It composes two narrow, auditable corrections on top of the ISO-date
successor:

* incoming reference-only context is not treated as a temporal dependency of
  the selected provision; amendment/replacement and outgoing relationships
  remain fail-closed;
* when a canonical labor question and provision titles expose an unambiguous
  actor-role inversion, the matching article already present in Round-18's
  top five may be promoted and represented by the best phrase-matching owner
  from that same article.

The successor is intended only as the debug-UI POC profile.  It is not sealed,
blind-validated, legally validated, or production-ready.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from pydantic import Field, model_validator

from legal_poc.io_utils import canonical_json_hash, load_json, sha256_file
from legal_poc.models import Neo4jArtifactSpec, StrictModel
from legal_poc.neo4j_phase import ExpansionResult
from legal_poc.paths import POC_ROOT, PROJECT_ROOT
from legal_poc.phase7_models import EvidenceItem
from legal_poc.phase15_round18 import _HIGH_TYPES, _LOW_TYPES, _temporal_eligible
from legal_poc.phase15_round18_date_compatibility import (
    ROUND18_DATE_COMPATIBLE_PROFILE,
    build_phase15_experimental_specialist_runtime,
)
from legal_poc.retrieval import RetrievalHit
from legal_poc.retrieval_agent import RetrievalEvidenceSubgraph
from legal_poc.specialist_lao_dong import specialist_contract_hash
from legal_poc.verification import verification_contract_hash

ROUND18_ROLE_AWARE_PROFILE_PATH = (
    POC_ROOT / "config" / "phase15_round18_role_aware.json"
)
ROUND18_ROLE_AWARE_PROFILE = "round18_role_aware"
DEMO_RETRIEVAL_PROFILES = (
    "baseline_r2",
    "round18_experimental",
    ROUND18_DATE_COMPATIBLE_PROFILE,
    ROUND18_ROLE_AWARE_PROFILE,
)

DemoRetrievalProfile = Literal[
    "baseline_r2",
    "round18_experimental",
    "round18_date_compatible",
    "round18_role_aware",
]

_PROHIBITED_CLAIMS = {
    "BLIND_VALIDATION_PASS",
    "LEGAL_VALIDATION",
    "PRODUCTION_READY",
    "ROUND18_FROZEN_EQUIVALENCE",
}


class Round18RoleAwareProfile(StrictModel):
    schema_version: Literal["1.0"]
    profile_id: str = Field(pattern=r"^[0-9a-f]{64}$")
    state: Literal["NON_SEALED_DEMO_SUCCESSOR"]
    rule_version: Literal["2026-08-09.2"]
    retrieval_profile: Literal["round18_role_aware"]
    base_retrieval_profile: Literal["round18_date_compatible"]
    cache_mode: Literal["bypass"]
    ui_demo_default_allowed: Literal[True]
    frozen_round18_modified: Literal[False]
    role_aliases: dict[str, list[str]] = Field(min_length=2)
    obligation_owner_markers: list[str] = Field(min_length=1)
    obligation_query_markers: list[str] = Field(min_length=1)
    incoming_non_dependency_edge_types: list[str] = Field(min_length=1)
    conclude_observation_policy: Literal["mask_uncited_article_locators"]
    phrase_ngram_min: int = Field(ge=2, le=3)
    phrase_ngram_max: int = Field(ge=3, le=5)
    protected_artifacts: dict[str, Neo4jArtifactSpec] = Field(min_length=4)
    prohibited_claims: list[str]

    @model_validator(mode="after")
    def exact_boundary(self) -> Round18RoleAwareProfile:
        if self.phrase_ngram_min > self.phrase_ngram_max:
            raise ValueError("role-aware n-gram range is inverted")
        if len(self.role_aliases) != len(set(self.role_aliases)):
            raise ValueError("role-aware role IDs must be unique")
        normalized_aliases = [
            alias.casefold().strip()
            for aliases in self.role_aliases.values()
            for alias in aliases
        ]
        if any(not alias for alias in normalized_aliases):
            raise ValueError("role-aware aliases cannot be blank")
        if len(normalized_aliases) != len(set(normalized_aliases)):
            raise ValueError("role-aware aliases must be globally unique")
        normalized_markers = [
            _normalize(marker) for marker in self.obligation_query_markers
        ]
        if any(not marker for marker in normalized_markers):
            raise ValueError("role-aware query markers cannot be blank")
        if len(normalized_markers) != len(set(normalized_markers)):
            raise ValueError("role-aware query markers must be unique")
        if set(self.prohibited_claims) != _PROHIBITED_CLAIMS:
            raise ValueError("role-aware prohibited claims drifted")
        return self


@dataclass(frozen=True)
class RoleAwareTrace:
    applied: bool
    reason: str
    question_role: str | None
    original_top_role: str | None
    promoted_role: str | None
    original_top_dieu_id: str | None
    promoted_dieu_id: str | None
    original_owner_id: str | None
    promoted_owner_id: str | None
    filtered_incoming_temporal_ambiguities: tuple[str, ...]


def _profile_hash(profile: Round18RoleAwareProfile) -> str:
    return canonical_json_hash(profile.model_dump(mode="json", exclude={"profile_id"}))


def _project_path(relative_path: str) -> Path:
    path = (PROJECT_ROOT / relative_path).resolve()
    try:
        path.relative_to(PROJECT_ROOT.resolve())
    except ValueError as error:
        raise ValueError(f"role-aware artifact escapes project root: {relative_path}") from error
    return path


def load_round18_role_aware_profile(
    path: Path = ROUND18_ROLE_AWARE_PROFILE_PATH,
) -> Round18RoleAwareProfile:
    return Round18RoleAwareProfile.model_validate(load_json(path))


def validate_round18_role_aware_profile(
    profile: Round18RoleAwareProfile,
) -> dict[str, str]:
    if profile.profile_id != _profile_hash(profile):
        raise ValueError("Round-18 role-aware profile hash mismatch")
    hashes: dict[str, str] = {}
    for name, artifact in sorted(profile.protected_artifacts.items()):
        path = _project_path(artifact.path)
        if not path.is_file():
            raise ValueError(f"role-aware protected artifact missing: {name}")
        actual = sha256_file(path)
        hashes[name] = actual
        if actual != artifact.sha256:
            raise ValueError(f"role-aware protected artifact drift: {name}")
    return hashes


def validate_demo_retrieval_profile(value: str) -> DemoRetrievalProfile:
    if value not in DEMO_RETRIEVAL_PROFILES:
        raise ValueError(f"Unsupported Phase 15 demo retrieval profile: {value}")
    return value  # type: ignore[return-value]


def _normalize(value: str) -> str:
    return " ".join(value.casefold().split())


def _role_mentions(
    text: str,
    role_aliases: Mapping[str, Sequence[str]],
    *,
    start: int = 0,
) -> list[tuple[int, int, str]]:
    normalized = _normalize(text)
    mentions: list[tuple[int, int, str]] = []
    for role, aliases in role_aliases.items():
        for alias in aliases:
            normalized_alias = _normalize(alias)
            position = normalized.find(normalized_alias, start)
            if position >= 0:
                mentions.append((position, -len(normalized_alias), role))
    return sorted(mentions)


def infer_question_role(
    question: str,
    role_aliases: Mapping[str, Sequence[str]],
) -> str | None:
    mentions = _role_mentions(question, role_aliases)
    return mentions[0][2] if mentions else None


def infer_title_obligation_role(
    title: str,
    role_aliases: Mapping[str, Sequence[str]],
    obligation_owner_markers: Sequence[str],
) -> str | None:
    normalized = _normalize(title)
    marker_positions = [
        normalized.find(_normalize(marker))
        for marker in obligation_owner_markers
        if normalized.find(_normalize(marker)) >= 0
    ]
    if not marker_positions:
        return None
    marker_position = min(marker_positions)
    mentions = _role_mentions(normalized, role_aliases, start=marker_position)
    return mentions[0][2] if mentions else None


def contains_obligation_query_marker(
    question: str,
    markers: Sequence[str],
) -> bool:
    normalized = _normalize(question)
    return any(_normalize(marker) in normalized for marker in markers)


def _word_tokens(value: str) -> list[str]:
    normalized = _normalize(value)
    return [token.strip(".,;:!?()[]{}\"'“”‘’-/") for token in normalized.split() if token]


def phrase_overlap_score(
    question: str,
    candidate_text: str,
    *,
    minimum: int,
    maximum: int,
) -> tuple[int, int, int]:
    query_tokens = _word_tokens(question)
    candidate_tokens = _word_tokens(candidate_text)
    candidate_ngrams = {
        tuple(candidate_tokens[index : index + size])
        for size in range(minimum, maximum + 1)
        for index in range(0, max(0, len(candidate_tokens) - size + 1))
    }
    weighted = 0
    matched = 0
    for size in range(minimum, maximum + 1):
        for index in range(0, max(0, len(query_tokens) - size + 1)):
            phrase = tuple(query_tokens[index : index + size])
            if phrase in candidate_ngrams:
                matched += 1
                weighted += size * size
    unigram_overlap = len(set(query_tokens) & set(candidate_tokens))
    return weighted, matched, unigram_overlap


_ARTICLE_LOCATOR_PATTERN = re.compile(
    r"(?:(?:theo|quy\s+định)\s+)?"
    r"(?:tại\s+)?"
    r"(?:(?:khoản)\s+\d+\s+)?"
    r"(?:điều)\s+(?P<article>\d{1,3})"
    r"(?:\s+của\s+(?:bộ\s+luật|luật|nghị\s+định)\s+này)?",
    flags=re.IGNORECASE,
)


def mask_uncited_article_locators(text: str, *, allowed_articles: set[str]) -> str:
    """Hide only numeric locators the downstream guard would reject.

    The legal sentence remains visible to the model, but an unselected
    cross-reference cannot be copied into generated prose.  The original
    EvidenceItem and verified packet are never mutated.
    """

    return _ARTICLE_LOCATOR_PATTERN.sub(
        lambda match: (
            match.group(0)
            if match.group("article") in allowed_articles
            else "theo quy định pháp luật có liên quan"
        ),
        text,
    )


def grounded_conclude_observation_text(
    item_text: str,
    *,
    article_title: str,
    allowed_articles: set[str],
) -> str:
    """Preserve a provision's indexed heading when a child clause is fragmentary."""

    normalized_title = _normalize(article_title)
    normalized_text = _normalize(item_text)
    contextualized = (
        f"{article_title.strip()}. {item_text}"
        if normalized_title and normalized_title not in normalized_text
        else item_text
    )
    return mask_uncited_article_locators(
        contextualized,
        allowed_articles=allowed_articles,
    )


def complete_document_display_titles(
    titles: Mapping[str, str],
    authority_by_document: Mapping[str, Mapping[str, Any]],
) -> dict[str, str]:
    """Complete mechanically truncated ``... số`` titles from source metadata."""

    completed = dict(titles)
    for document_id, title in titles.items():
        if not _normalize(title).endswith(" số"):
            continue
        numbers = authority_by_document.get(document_id, {}).get(
            "doc_number_list", []
        )
        if isinstance(numbers, list) and numbers and str(numbers[0]).strip():
            completed[document_id] = f"{title.strip()} {str(numbers[0]).strip()}"
    return completed


class CitationBoundConcludePlanner:
    """Minimize conclude observations without weakening the output guard."""

    def __init__(
        self,
        inner: Any,
        *,
        article_titles: Mapping[str, str] | None = None,
    ) -> None:
        self._inner = inner
        self._article_titles = article_titles or {}

    @property
    def cache_mode(self) -> str:
        return self._inner.cache_mode

    @cache_mode.setter
    def cache_mode(self, value: str) -> None:
        self._inner.cache_mode = value

    def apply_conclude(
        self,
        question: str,
        items: Sequence[EvidenceItem],
        *,
        fact_branch: Any | None = None,
    ) -> Any | None:
        allowed_articles = {
            item.citation.dieu_id.split(":")[-1] for item in items
        }
        minimized = [
            item.model_copy(
                update={
                    "text": grounded_conclude_observation_text(
                        item.text,
                        article_title=str(
                            self._article_titles.get(item.citation.dieu_id, "")
                        ),
                        allowed_articles=allowed_articles,
                    ),
                }
            )
            for item in items
        ]
        return self._inner.apply_conclude(
            question,
            minimized,
            fact_branch=fact_branch,
        )


def _unwrap_round18_tools(tools: Any) -> Any:
    current = tools
    visited: set[int] = set()
    while id(current) not in visited:
        visited.add(id(current))
        if all(hasattr(current, field) for field in ("metadata", "raw_text", "titles")):
            return current
        inner = getattr(current, "_inner", None)
        if inner is None:
            break
        current = inner
    raise ValueError("role-aware adapter cannot locate Round-18 tool metadata")


def _ambiguity_owner(value: str) -> str:
    return value.rsplit(":", 1)[0]


def filter_incoming_reference_ambiguities(
    expansion: ExpansionResult,
    *,
    non_dependency_edge_types: Sequence[str],
) -> tuple[ExpansionResult, tuple[str, ...]]:
    allowed_types = set(non_dependency_edge_types)
    seed_ids = {
        identifier
        for hit in expansion.seed_hits
        for identifier in (hit.owner_id, hit.dieu_id)
    }
    kept: list[str] = []
    filtered: list[str] = []
    for ambiguity in expansion.temporal_ambiguities:
        owner_id = _ambiguity_owner(ambiguity)
        if owner_id in seed_ids:
            kept.append(ambiguity)
            continue
        touching_paths = [
            path for path in expansion.paths if owner_id in path.get("node_ids", [])
        ]
        incoming_reference_only = bool(touching_paths) and all(
            path.get("kind") == "direct_legal"
            and path.get("direction") == "incoming"
            and path.get("edge_type") in allowed_types
            for path in touching_paths
        )
        if incoming_reference_only:
            filtered.append(ambiguity)
        else:
            kept.append(ambiguity)
    if not filtered:
        return expansion, ()
    return (
        ExpansionResult(
            seed_hits=expansion.seed_hits,
            paths=expansion.paths,
            nodes=expansion.nodes,
            edges=expansion.edges,
            resolved_versions=expansion.resolved_versions,
            temporal_ambiguities=kept,
            overflow=expansion.overflow,
        ),
        tuple(filtered),
    )


class Round18RoleAwareRetrievalAdapter:
    """Role-gated top-five arbitration plus directional temporal filtering."""

    def __init__(self, inner: Any, profile: Round18RoleAwareProfile) -> None:
        self._inner = inner
        self._profile = profile
        self.role_trace = RoleAwareTrace(
            applied=False,
            reason="not_run",
            question_role=None,
            original_top_role=None,
            promoted_role=None,
            original_top_dieu_id=None,
            promoted_dieu_id=None,
            original_owner_id=None,
            promoted_owner_id=None,
            filtered_incoming_temporal_ambiguities=(),
        )

    @property
    def last_trace(self) -> Any | None:
        return self._inner.last_trace

    def _best_owner(
        self,
        *,
        base_tools: Any,
        article_hit: RetrievalHit,
        question: str,
        as_of_date: str | None,
    ) -> RetrievalHit:
        rows = [
            row
            for row in base_tools.metadata
            if str(row["dieu_id"]) == article_hit.dieu_id
            and str(row["source_doc_name"]) == article_hit.source_doc_name
            and _temporal_eligible(row, as_of_date, base_tools._runtime.neo4j_config)
        ]
        if not rows:
            return article_hit
        scored = []
        for row in rows:
            owner_id = str(row["owner_id"])
            raw_text = str(base_tools.raw_text.get(owner_id, ""))
            score = phrase_overlap_score(
                question,
                raw_text,
                minimum=self._profile.phrase_ngram_min,
                maximum=self._profile.phrase_ngram_max,
            )
            scored.append((score, str(row["version_id"]), row))
        _, _, selected = max(scored, key=lambda item: (item[0], item[1]))
        return RetrievalHit(
            dieu_id=article_hit.dieu_id,
            owner_id=str(selected["owner_id"]),
            version_id=str(selected["version_id"]),
            source_doc_name=str(selected["source_doc_name"]),
            score=article_hit.score,
        )

    @staticmethod
    def _authority_band(base_tools: Any, hit: RetrievalHit) -> int:
        authority = getattr(base_tools, "authority", ({}, {}, {}))
        by_document = authority[0] if authority else {}
        document_type = str(
            by_document.get(hit.source_doc_name, {}).get("doc_type", "")
        )
        if document_type in _HIGH_TYPES:
            return 2
        if document_type in _LOW_TYPES:
            return 0
        return 1

    def retrieve(
        self,
        query: str,
        *,
        domain: str,
        as_of_date: str | None,
    ) -> list[RetrievalHit]:
        hits = self._inner.retrieve(query, domain=domain, as_of_date=as_of_date)
        if not hits:
            return hits
        base_tools = _unwrap_round18_tools(self._inner)
        question_role = infer_question_role(query, self._profile.role_aliases)
        original = hits[0]
        original_title = str(base_tools.titles.get(original.dieu_id, ""))
        original_role = infer_title_obligation_role(
            original_title,
            self._profile.role_aliases,
            self._profile.obligation_owner_markers,
        )
        relation_exposed = contains_obligation_query_marker(
            query,
            self._profile.obligation_query_markers,
        )
        role_candidates: list[
            tuple[int, tuple[int, int, int], float, int, RetrievalHit]
        ] = []
        if question_role is not None and relation_exposed:
            for position, hit in enumerate(hits):
                title_role = infer_title_obligation_role(
                    str(base_tools.titles.get(hit.dieu_id, "")),
                    self._profile.role_aliases,
                    self._profile.obligation_owner_markers,
                )
                if title_role != question_role:
                    continue
                representative = self._best_owner(
                    base_tools=base_tools,
                    article_hit=hit,
                    question=query,
                    as_of_date=as_of_date,
                )
                representative_text = str(
                    base_tools.raw_text.get(representative.owner_id, "")
                )
                role_candidates.append(
                    (
                        self._authority_band(base_tools, representative),
                        phrase_overlap_score(
                            query,
                            representative_text,
                            minimum=self._profile.phrase_ngram_min,
                            maximum=self._profile.phrase_ngram_max,
                        ),
                        hit.score,
                        -position,
                        representative,
                    )
                )
        selected = max(role_candidates, default=None, key=lambda item: item[:-1])
        promoted = selected[-1] if selected is not None else None
        promoted_position = next(
            (
                index
                for index, hit in enumerate(hits)
                if promoted is not None and hit.dieu_id == promoted.dieu_id
            ),
            None,
        )
        should_promote = (
            question_role is not None
            and original_role != question_role
            and relation_exposed
            and promoted is not None
            and promoted_position is not None
        )
        if not should_promote:
            self.role_trace = RoleAwareTrace(
                applied=False,
                reason="role_gate_not_satisfied",
                question_role=question_role,
                original_top_role=original_role,
                promoted_role=question_role if promoted is not None else None,
                original_top_dieu_id=original.dieu_id,
                promoted_dieu_id=promoted.dieu_id if promoted is not None else None,
                original_owner_id=original.owner_id,
                promoted_owner_id=None,
                filtered_incoming_temporal_ambiguities=(),
            )
            return hits
        assert promoted is not None and promoted_position is not None
        reordered = [
            promoted,
            *hits[:promoted_position],
            *hits[promoted_position + 1 :],
        ]
        self.role_trace = RoleAwareTrace(
            applied=True,
            reason="explicit_title_role_recovery",
            question_role=question_role,
            original_top_role=original_role,
            promoted_role=question_role,
            original_top_dieu_id=original.dieu_id,
            promoted_dieu_id=promoted.dieu_id,
            original_owner_id=original.owner_id,
            promoted_owner_id=promoted.owner_id,
            filtered_incoming_temporal_ambiguities=(),
        )
        return reordered

    def expand(
        self,
        hits: Sequence[RetrievalHit],
        *,
        as_of_date: str | None,
    ) -> ExpansionResult:
        expansion = self._inner.expand(hits, as_of_date=as_of_date)
        filtered_expansion, filtered = filter_incoming_reference_ambiguities(
            expansion,
            non_dependency_edge_types=self._profile.incoming_non_dependency_edge_types,
        )
        if filtered:
            self.role_trace = RoleAwareTrace(
                **{
                    **self.role_trace.__dict__,
                    "filtered_incoming_temporal_ambiguities": tuple(
                        dict.fromkeys(
                            [
                                *self.role_trace.filtered_incoming_temporal_ambiguities,
                                *filtered,
                            ]
                        )
                    ),
                }
            )
        return filtered_expansion


def _install_role_aware_successor(
    runtime: Any,
    profile: Round18RoleAwareProfile,
) -> Any:
    verification_runtime = runtime.verification_runtime
    retrieval_runtime = verification_runtime.retrieval_runtime
    base_retrieval_contract_hash = retrieval_runtime.runtime_contract_hash
    base_stack_id = retrieval_runtime.experimental_stack_id
    base_tools = _unwrap_round18_tools(retrieval_runtime.tools)
    authority_by_document = base_tools.authority[0] if base_tools.authority else {}
    retrieval_runtime.document_titles = complete_document_display_titles(
        retrieval_runtime.document_titles,
        authority_by_document,
    )
    wrapped_tools = Round18RoleAwareRetrievalAdapter(retrieval_runtime.tools, profile)
    runtime.conclude_planner = CitationBoundConcludePlanner(
        runtime.conclude_planner,
        article_titles=base_tools.titles,
    )
    successor_retrieval_contract_hash = canonical_json_hash(
        {
            "schema_version": "1.0",
            "base_retrieval_contract_hash": base_retrieval_contract_hash,
            "role_aware_profile_id": profile.profile_id,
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
            "role_aware_profile_id": profile.profile_id,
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
            "role_aware_profile_id": profile.profile_id,
        }
    )
    return runtime


def build_phase15_demo_specialist_runtime(
    retrieval_profile: str = ROUND18_ROLE_AWARE_PROFILE,
    *,
    numeric_calculator_enabled: bool = False,
) -> Any:
    selected = validate_demo_retrieval_profile(retrieval_profile)
    if selected != ROUND18_ROLE_AWARE_PROFILE:
        return build_phase15_experimental_specialist_runtime(
            selected,
            numeric_calculator_enabled=numeric_calculator_enabled,
        )
    profile = load_round18_role_aware_profile()
    validate_round18_role_aware_profile(profile)
    runtime = build_phase15_experimental_specialist_runtime(
        profile.base_retrieval_profile,
        numeric_calculator_enabled=numeric_calculator_enabled,
    )
    return _install_role_aware_successor(runtime, profile)
