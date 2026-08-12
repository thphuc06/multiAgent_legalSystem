"""Read-only, redacted G0/G1 audit for Round-18 generalization research.

This module does not alter retrieval, expansion, verification, or sealed state.  It
replays the preregistered query through the Phase-15 compatibility runtimes and
attributes aggregate temporal ambiguities to individual retrieval seeds.  Raw
queries, legal identifiers, source names, and evidence text never enter the report.
"""

from __future__ import annotations

import hashlib
import os
import re
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any, Literal

from pydantic import Field, model_validator

from legal_poc.io_utils import canonical_json_hash, load_json, sha256_file
from legal_poc.models import Neo4jArtifactSpec, StrictModel
from legal_poc.neo4j_phase import ExpansionResult
from legal_poc.paths import POC_ROOT, PROJECT_ROOT
from legal_poc.retrieval import RetrievalHit

GENERALIZATION_PREREGISTRATION_PATH = (
    POC_ROOT / "config" / "phase15_round18_generalization_preregistration.json"
)

_PROFILES = ("baseline_r2", "round18_experimental")
_AUTHORIZED_STAGES = ("G0", "G1")
_AMBIGUITY_KINDS = {"gap", "overlap", "undated_multi"}
_HASH = re.compile(r"^[0-9a-f]{64}$")
_SAFE_CODE = re.compile(r"^[A-Z][A-Z0-9_]{0,63}$")

ProfileName = Literal["baseline_r2", "round18_experimental"]
AmbiguityKind = Literal["gap", "overlap", "undated_multi"]
OwnerRole = Literal["seed", "support"]
SupportRequirement = Literal["required", "not_encoded"]
AttributionBasis = Literal[
    "exact_seed_owner",
    "exact_path_node",
    "provision_family",
    "expansion_owner_unmapped",
]
AuditOutcome = Literal[
    "AUDIT_COMPLETE",
    "AUDIT_COMPLETE_SUPPORT_REQUIREMENT_NOT_ENCODED",
    "INCOMPLETE_UNATTRIBUTED_AMBIGUITY",
]


class AmbiguityAudit(StrictModel):
    fingerprint_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    owner_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    ambiguity_kind: AmbiguityKind
    owner_role: OwnerRole
    support_requirement: SupportRequirement
    attribution_basis: AttributionBasis
    candidate_ranks: list[int]
    path_kind_codes: list[str]
    relation_type_codes: list[str]
    direction_codes: list[str]

    @model_validator(mode="after")
    def consistent_role_and_codes(self) -> AmbiguityAudit:
        if self.owner_role == "seed" and self.support_requirement != "required":
            raise ValueError("seed ambiguity must be required")
        if self.owner_role == "support" and self.support_requirement != "not_encoded":
            raise ValueError("support requirement must remain not_encoded")
        if len(set(self.candidate_ranks)) != len(self.candidate_ranks):
            raise ValueError("candidate ranks must be unique")
        if any(rank < 1 for rank in self.candidate_ranks):
            raise ValueError("candidate ranks must be positive")
        for value in [
            *self.path_kind_codes,
            *self.relation_type_codes,
            *self.direction_codes,
        ]:
            if not _SAFE_CODE.fullmatch(value):
                raise ValueError("audit contains an unsafe relation code")
        return self


class SeedTemporalAudit(StrictModel):
    rank: int = Field(ge=1)
    dieu_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    owner_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    version_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    source_document_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    path_count: int = Field(ge=0)
    node_count: int = Field(ge=0)
    edge_count: int = Field(ge=0)
    resolved_version_count: int = Field(ge=0)
    overflow: bool
    ambiguities: list[AmbiguityAudit]


class Round18SelectionAudit(StrictModel):
    selection_reason_code: str
    baseline_ranked_dieu_sha256: list[str]
    final_ranked_dieu_sha256: list[str]
    body_nominee_dieu_sha256: str
    title_colbert_nominee_dieu_sha256: str | None
    title_bm25_nominee_dieu_sha256: str | None
    authority_evidence_guard: bool
    triple_consensus: bool
    swapped: bool
    top5_set_invariant: bool

    @model_validator(mode="after")
    def safe_trace(self) -> Round18SelectionAudit:
        if not _SAFE_CODE.fullmatch(self.selection_reason_code):
            raise ValueError("Round-18 selection reason is not a safe code")
        values = [
            *self.baseline_ranked_dieu_sha256,
            *self.final_ranked_dieu_sha256,
            self.body_nominee_dieu_sha256,
        ]
        values.extend(
            value
            for value in (
                self.title_colbert_nominee_dieu_sha256,
                self.title_bm25_nominee_dieu_sha256,
            )
            if value is not None
        )
        if any(not _HASH.fullmatch(value) for value in values):
            raise ValueError("Round-18 trace contains a non-hash identifier")
        return self


class ProfileTemporalAudit(StrictModel):
    profile: ProfileName
    retrieval_runtime_contract_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    hit_count: int = Field(ge=0)
    aggregate_path_count: int = Field(ge=0)
    aggregate_node_count: int = Field(ge=0)
    aggregate_edge_count: int = Field(ge=0)
    aggregate_resolved_version_count: int = Field(ge=0)
    aggregate_overflow: bool
    aggregate_ambiguities: list[AmbiguityAudit]
    seeds: list[SeedTemporalAudit]
    unique_per_seed_ambiguity_count: int = Field(ge=0)
    aggregate_unattributed_fingerprints: list[str]
    aggregate_not_reproduced_per_seed_fingerprints: list[str]
    per_seed_only_fingerprints: list[str]
    round18_selection: Round18SelectionAudit | None
    outcome: AuditOutcome

    @model_validator(mode="after")
    def consistent_profile_outcome(self) -> ProfileTemporalAudit:
        if self.hit_count != len(self.seeds):
            raise ValueError("profile hit count differs from per-seed audit count")
        if self.profile == "baseline_r2" and self.round18_selection is not None:
            raise ValueError("baseline audit cannot carry a Round-18 trace")
        if self.profile == "round18_experimental" and self.round18_selection is None:
            raise ValueError("Round-18 audit requires a selection trace")
        hash_lists = [
            self.aggregate_unattributed_fingerprints,
            self.aggregate_not_reproduced_per_seed_fingerprints,
            self.per_seed_only_fingerprints,
        ]
        if any(not _HASH.fullmatch(value) for values in hash_lists for value in values):
            raise ValueError("profile reconciliation contains a non-hash identifier")
        expected = _profile_outcome(
            self.aggregate_ambiguities,
            self.seeds,
            self.aggregate_unattributed_fingerprints,
            self.aggregate_not_reproduced_per_seed_fingerprints,
        )
        if self.outcome != expected:
            raise ValueError("profile audit outcome is inconsistent")
        return self


class TemporalGeneralizationAuditReport(StrictModel):
    schema_version: Literal["1.0"]
    report_id: str = Field(pattern=r"^[0-9a-f]{64}$")
    protocol_id: str = Field(pattern=r"^[0-9a-f]{64}$")
    scientific_label: Literal["NON_SEALED_ROUND18_SUCCESSOR_GENERALIZATION_RESEARCH"]
    query_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    query_text_persisted: Literal[False]
    domain: Literal["lao_dong"]
    as_of_date: str
    cache_mode: Literal["bypass"]
    runs_per_profile: Literal[1]
    protected_artifact_hashes: dict[str, str]
    retrieval_or_verification_mechanism_changed: Literal[False]
    sealed_or_frozen_state_changed: Literal[False]
    profiles: list[ProfileTemporalAudit]
    outcome: AuditOutcome

    @model_validator(mode="after")
    def consistent_identity_and_outcome(self) -> TemporalGeneralizationAuditReport:
        if tuple(row.profile for row in self.profiles) != _PROFILES:
            raise ValueError("report profiles must preserve the preregistered order")
        if any(not _HASH.fullmatch(value) for value in self.protected_artifact_hashes.values()):
            raise ValueError("protected inventory contains a non-hash value")
        expected = _report_outcome(self.profiles)
        if self.outcome != expected:
            raise ValueError("report outcome is inconsistent")
        payload = self.model_dump(mode="json", exclude={"report_id"})
        if self.report_id != canonical_json_hash(payload):
            raise ValueError("report_id does not match redacted payload")
        return self


def _sha256(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _safe_code(value: object) -> str:
    candidate = str(value).strip().upper()
    if _SAFE_CODE.fullmatch(candidate):
        return candidate
    digest = _sha256(str(value))[:16].upper()
    return f"UNSTRUCTURED_{digest}"


def _project_path(relative_path: str) -> Path:
    path = (PROJECT_ROOT / relative_path).resolve()
    try:
        path.relative_to(PROJECT_ROOT.resolve())
    except ValueError as error:
        raise ValueError(f"protected artifact escapes project root: {relative_path}") from error
    return path


def load_generalization_preregistration(
    path: Path = GENERALIZATION_PREREGISTRATION_PATH,
) -> dict[str, Any]:
    raw = load_json(path)
    if not isinstance(raw, dict):
        raise ValueError("generalization preregistration root must be an object")
    return raw


def _protocol_hash(protocol: Mapping[str, Any]) -> str:
    excluded = protocol.get("protocol_hash_excludes")
    if excluded != ["protocol_id"]:
        raise ValueError("protocol hash exclusions drifted")
    return canonical_json_hash(
        {key: value for key, value in protocol.items() if key not in excluded}
    )


def validate_generalization_preregistration(
    protocol: Mapping[str, Any],
) -> dict[str, str]:
    """Fail closed on protocol or protected-inventory drift."""

    if protocol.get("schema_version") != "1.1":
        raise ValueError("generalization preregistration schema drifted")
    if protocol.get("status") != "PREREGISTERED_BEFORE_IMPLEMENTATION":
        raise ValueError("generalization preregistration is not active")
    protocol_id = protocol.get("protocol_id")
    if not isinstance(protocol_id, str) or not _HASH.fullmatch(protocol_id):
        raise ValueError("generalization protocol_id is invalid")
    if protocol_id != _protocol_hash(protocol):
        raise ValueError("generalization preregistration hash mismatch")
    if tuple(protocol.get("controls", [])) != _PROFILES:
        raise ValueError("generalization control profiles drifted")
    if tuple(protocol.get("immediate_authorized_scope", [])) != _AUTHORIZED_STAGES:
        raise ValueError("generalization authorized scope drifted")

    stages = protocol.get("stages")
    if not isinstance(stages, list):
        raise ValueError("generalization stages are missing")
    authorized = tuple(
        row.get("id")
        for row in stages
        if isinstance(row, dict) and row.get("implementation_authorized_by_this_protocol")
    )
    if authorized != _AUTHORIZED_STAGES:
        raise ValueError("mechanism-change authorization drifted")

    boundary = protocol.get("roadmap_boundary", {})
    if not isinstance(boundary, dict) or any(
        boundary.get(key) is not expected
        for key, expected in {
            "baseline_default_unchanged": True,
            "round18_frozen_unchanged": True,
            "round22_candidate_set_unchanged": True,
            "sealed_phase6_phase7_changes_allowed": False,
            "reseal_allowed": False,
            "default_promotion_allowed": False,
        }.items()
    ):
        raise ValueError("generalization mutation boundary drifted")

    anti_overfit = protocol.get("anti_overfit_contract", {})
    if not isinstance(anti_overfit, dict) or any(
        anti_overfit.get(key) != 0
        for key in (
            "runtime_gold_query_literals",
            "runtime_expected_answer_literals",
            "runtime_target_provision_literals",
            "runtime_case_specific_lexical_exceptions",
            "new_prompt_examples",
        )
    ):
        raise ValueError("anti-overfit zero-literal contract drifted")
    if anti_overfit.get("prompt_optimization_allowed") is not False:
        raise ValueError("prompt optimization must remain disabled")

    temporal = protocol.get("temporal_contract", {})
    if not isinstance(temporal, dict):
        raise ValueError("temporal contract is missing")
    if tuple(temporal.get("owner_roles", [])) != ("seed", "support"):
        raise ValueError("temporal owner roles drifted")
    if tuple(temporal.get("support_requirement_states", [])) != (
        "required",
        "optional",
        "not_encoded",
    ):
        raise ValueError("temporal support states drifted")
    if temporal.get("infer_missing_dates_allowed") is not False:
        raise ValueError("temporal inference must remain disabled")

    diagnostic = protocol.get("g1_live_diagnostic", {})
    if not isinstance(diagnostic, dict):
        raise ValueError("G1 live diagnostic is missing")
    if tuple(diagnostic.get("profiles", [])) != _PROFILES:
        raise ValueError("G1 profiles drifted")
    if diagnostic.get("cache_mode") != "bypass" or diagnostic.get("runs_per_profile") != 1:
        raise ValueError("G1 execution budget drifted")
    if diagnostic.get("question_text_persisted") is not False:
        raise ValueError("G1 query persistence must remain disabled")
    question_sha256 = diagnostic.get("question_sha256")
    if not isinstance(question_sha256, str) or not _HASH.fullmatch(question_sha256):
        raise ValueError("G1 query hash is invalid")

    protected = protocol.get("protected_artifacts")
    if not isinstance(protected, dict) or not protected:
        raise ValueError("generalization protected inventory is missing")
    hashes: dict[str, str] = {}
    for name, raw_artifact in sorted(protected.items()):
        artifact = Neo4jArtifactSpec.model_validate(raw_artifact)
        path = _project_path(artifact.path)
        if not path.is_file():
            raise ValueError(f"generalization protected artifact missing: {name}")
        actual = sha256_file(path)
        hashes[str(name)] = actual
        if actual != artifact.sha256:
            raise ValueError(f"generalization protected artifact drift: {name}")
    return hashes


def _parse_ambiguity(value: str) -> tuple[str, AmbiguityKind]:
    try:
        owner_id, kind = value.rsplit(":", 1)
    except ValueError as error:
        raise ValueError("temporal ambiguity has no kind suffix") from error
    if not owner_id or kind not in _AMBIGUITY_KINDS:
        raise ValueError("temporal ambiguity has an unsupported shape")
    return owner_id, kind  # type: ignore[return-value]


def _same_provision_family(left: str, right: str) -> bool:
    return left == right or left in right or right in left


def _path_node_ids(path: Mapping[str, Any]) -> list[str]:
    raw = path.get("node_ids", [])
    if not isinstance(raw, list):
        return []
    return [str(value) for value in raw]


def _ambiguity_audit(
    value: str,
    hits: Sequence[RetrievalHit],
    expansion: ExpansionResult,
) -> AmbiguityAudit:
    owner_id, kind = _parse_ambiguity(value)
    rank_by_seed = {hit.dieu_id: rank for rank, hit in enumerate(hits, start=1)}
    exact_seed_ranks = [
        rank for rank, hit in enumerate(hits, start=1) if owner_id == hit.owner_id
    ]
    exact_paths = [
        path for path in expansion.paths if owner_id in _path_node_ids(path)
    ]
    family_paths = [
        path
        for path in expansion.paths
        if path not in exact_paths
        and any(_same_provision_family(owner_id, node_id) for node_id in _path_node_ids(path))
    ]
    matching_paths = [*exact_paths, *family_paths]
    path_ranks = {
        rank_by_seed[str(path.get("seed_id"))]
        for path in matching_paths
        if str(path.get("seed_id")) in rank_by_seed
    }
    family_seed_ranks = {
        rank
        for rank, hit in enumerate(hits, start=1)
        if _same_provision_family(owner_id, hit.owner_id)
        or _same_provision_family(owner_id, hit.dieu_id)
    }
    candidate_ranks = sorted(set(exact_seed_ranks) | path_ranks | family_seed_ranks)

    if exact_seed_ranks:
        role: OwnerRole = "seed"
        requirement: SupportRequirement = "required"
        basis: AttributionBasis = "exact_seed_owner"
    elif exact_paths:
        role = "support"
        requirement = "not_encoded"
        basis = "exact_path_node"
    elif family_paths or family_seed_ranks:
        role = "support"
        requirement = "not_encoded"
        basis = "provision_family"
    else:
        role = "support"
        requirement = "not_encoded"
        basis = "expansion_owner_unmapped"

    fingerprint = _sha256(f"{owner_id}\x1f{kind}")
    return AmbiguityAudit(
        fingerprint_sha256=fingerprint,
        owner_sha256=_sha256(owner_id),
        ambiguity_kind=kind,
        owner_role=role,
        support_requirement=requirement,
        attribution_basis=basis,
        candidate_ranks=candidate_ranks,
        path_kind_codes=sorted({_safe_code(path.get("kind", "")) for path in matching_paths}),
        relation_type_codes=sorted(
            {_safe_code(path.get("edge_type", "")) for path in matching_paths}
        ),
        direction_codes=sorted(
            {_safe_code(path.get("direction", "")) for path in matching_paths}
        ),
    )


def _seed_audit(
    rank: int,
    hit: RetrievalHit,
    expansion: ExpansionResult,
) -> SeedTemporalAudit:
    return SeedTemporalAudit(
        rank=rank,
        dieu_sha256=_sha256(hit.dieu_id),
        owner_sha256=_sha256(hit.owner_id),
        version_sha256=_sha256(hit.version_id),
        source_document_sha256=_sha256(hit.source_doc_name),
        path_count=len(expansion.paths),
        node_count=len(expansion.nodes),
        edge_count=len(expansion.edges),
        resolved_version_count=len(expansion.resolved_versions),
        overflow=expansion.overflow,
        ambiguities=[
            _ambiguity_audit(value, [hit], expansion)
            for value in expansion.temporal_ambiguities
        ],
    )


def _round18_selection_audit(trace: Any | None) -> Round18SelectionAudit | None:
    if trace is None:
        return None
    return Round18SelectionAudit(
        selection_reason_code=_safe_code(trace.selection_reason),
        baseline_ranked_dieu_sha256=[_sha256(value) for value in trace.baseline_dieu_ids],
        final_ranked_dieu_sha256=[_sha256(value) for value in trace.final_dieu_ids],
        body_nominee_dieu_sha256=_sha256(trace.body_nominee_dieu_id),
        title_colbert_nominee_dieu_sha256=(
            _sha256(trace.title_colbert_nominee_dieu_id)
            if trace.title_colbert_nominee_dieu_id is not None
            else None
        ),
        title_bm25_nominee_dieu_sha256=(
            _sha256(trace.title_bm25_nominee_dieu_id)
            if trace.title_bm25_nominee_dieu_id is not None
            else None
        ),
        authority_evidence_guard=trace.authority_evidence_guard,
        triple_consensus=trace.triple_consensus,
        swapped=trace.swapped,
        top5_set_invariant=trace.top5_set_invariant,
    )


def _profile_outcome(
    aggregate: Sequence[AmbiguityAudit],
    seeds: Sequence[SeedTemporalAudit],
    unattributed: Sequence[str],
    not_reproduced: Sequence[str],
) -> AuditOutcome:
    if unattributed or not_reproduced:
        return "INCOMPLETE_UNATTRIBUTED_AMBIGUITY"
    all_ambiguities = [*aggregate]
    all_ambiguities.extend(item for seed in seeds for item in seed.ambiguities)
    if any(item.support_requirement == "not_encoded" for item in all_ambiguities):
        return "AUDIT_COMPLETE_SUPPORT_REQUIREMENT_NOT_ENCODED"
    return "AUDIT_COMPLETE"


def build_profile_temporal_audit(
    *,
    profile: ProfileName,
    retrieval_runtime_contract_hash: str,
    hits: Sequence[RetrievalHit],
    aggregate_expansion: ExpansionResult,
    per_seed_expansions: Sequence[ExpansionResult],
    round18_trace: Any | None = None,
) -> ProfileTemporalAudit:
    if len(hits) != len(per_seed_expansions):
        raise ValueError("per-seed expansion count differs from retrieval hits")
    aggregate = [
        _ambiguity_audit(value, hits, aggregate_expansion)
        for value in aggregate_expansion.temporal_ambiguities
    ]
    seeds = [
        _seed_audit(rank, hit, expansion)
        for rank, (hit, expansion) in enumerate(
            zip(hits, per_seed_expansions, strict=True),
            start=1,
        )
    ]
    aggregate_fingerprints = {item.fingerprint_sha256 for item in aggregate}
    per_seed_fingerprints = {
        item.fingerprint_sha256 for seed in seeds for item in seed.ambiguities
    }
    unattributed = sorted(
        item.fingerprint_sha256 for item in aggregate if not item.candidate_ranks
    )
    not_reproduced = sorted(aggregate_fingerprints - per_seed_fingerprints)
    per_seed_only = sorted(per_seed_fingerprints - aggregate_fingerprints)
    outcome = _profile_outcome(aggregate, seeds, unattributed, not_reproduced)
    return ProfileTemporalAudit(
        profile=profile,
        retrieval_runtime_contract_hash=retrieval_runtime_contract_hash,
        hit_count=len(hits),
        aggregate_path_count=len(aggregate_expansion.paths),
        aggregate_node_count=len(aggregate_expansion.nodes),
        aggregate_edge_count=len(aggregate_expansion.edges),
        aggregate_resolved_version_count=len(aggregate_expansion.resolved_versions),
        aggregate_overflow=aggregate_expansion.overflow,
        aggregate_ambiguities=aggregate,
        seeds=seeds,
        unique_per_seed_ambiguity_count=len(per_seed_fingerprints),
        aggregate_unattributed_fingerprints=unattributed,
        aggregate_not_reproduced_per_seed_fingerprints=not_reproduced,
        per_seed_only_fingerprints=per_seed_only,
        round18_selection=_round18_selection_audit(round18_trace),
        outcome=outcome,
    )


def _report_outcome(profiles: Sequence[ProfileTemporalAudit]) -> AuditOutcome:
    if any(row.outcome == "INCOMPLETE_UNATTRIBUTED_AMBIGUITY" for row in profiles):
        return "INCOMPLETE_UNATTRIBUTED_AMBIGUITY"
    if any(
        row.outcome == "AUDIT_COMPLETE_SUPPORT_REQUIREMENT_NOT_ENCODED"
        for row in profiles
    ):
        return "AUDIT_COMPLETE_SUPPORT_REQUIREMENT_NOT_ENCODED"
    return "AUDIT_COMPLETE"


def build_temporal_generalization_report(
    protocol: Mapping[str, Any],
    profiles: Sequence[ProfileTemporalAudit],
) -> TemporalGeneralizationAuditReport:
    protected_hashes = validate_generalization_preregistration(protocol)
    diagnostic = protocol["g1_live_diagnostic"]
    payload = {
        "schema_version": "1.0",
        "protocol_id": protocol["protocol_id"],
        "scientific_label": protocol["scientific_label"],
        "query_sha256": diagnostic["question_sha256"],
        "query_text_persisted": False,
        "domain": diagnostic["domain"],
        "as_of_date": diagnostic["as_of_date"],
        "cache_mode": diagnostic["cache_mode"],
        "runs_per_profile": diagnostic["runs_per_profile"],
        "protected_artifact_hashes": protected_hashes,
        "retrieval_or_verification_mechanism_changed": False,
        "sealed_or_frozen_state_changed": False,
        "profiles": [row.model_dump(mode="json") for row in profiles],
        "outcome": _report_outcome(profiles),
    }
    return TemporalGeneralizationAuditReport(
        report_id=canonical_json_hash(payload),
        **payload,
    )


def run_live_temporal_generalization_audit(
    question: str,
    *,
    protocol_path: Path = GENERALIZATION_PREREGISTRATION_PATH,
) -> TemporalGeneralizationAuditReport:
    """Run each preregistered profile once using compatibility-safe runtimes."""

    protocol = load_generalization_preregistration(protocol_path)
    validate_generalization_preregistration(protocol)
    diagnostic = protocol["g1_live_diagnostic"]
    if _sha256(question) != diagnostic["question_sha256"]:
        raise ValueError("query differs from preregistered G1 diagnostic")
    backend = os.getenv("LLM_BACKEND", "ollama").strip().casefold()
    if backend not in {"", "ollama"}:
        raise ValueError("G1 audit permits only the Qwen/Ollama compatibility stack")

    from legal_poc.phase15_round18 import build_phase15_specialist_runtime

    profile_reports: list[ProfileTemporalAudit] = []
    for profile in diagnostic["profiles"]:
        runtime = build_phase15_specialist_runtime(profile)
        retrieval_runtime = runtime.verification_runtime.retrieval_runtime
        tools = retrieval_runtime.tools
        try:
            hits = tools.retrieve(
                question,
                domain=diagnostic["domain"],
                as_of_date=diagnostic["as_of_date"],
            )
            round18_trace = getattr(tools, "last_trace", None)
            aggregate = tools.expand(hits, as_of_date=diagnostic["as_of_date"])
            per_seed = [
                tools.expand([hit], as_of_date=diagnostic["as_of_date"])
                for hit in hits
            ]
            profile_reports.append(
                build_profile_temporal_audit(
                    profile=profile,
                    retrieval_runtime_contract_hash=retrieval_runtime.runtime_contract_hash,
                    hits=hits,
                    aggregate_expansion=aggregate,
                    per_seed_expansions=per_seed,
                    round18_trace=round18_trace,
                )
            )
        finally:
            runtime.verification_runtime.close()
    return build_temporal_generalization_report(protocol, profile_reports)


def load_temporal_generalization_report(
    path: Path,
) -> TemporalGeneralizationAuditReport:
    return TemporalGeneralizationAuditReport.model_validate(load_json(path))
