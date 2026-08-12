from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from legal_poc.neo4j_phase import ExpansionResult
from legal_poc.phase15_round18_generalization_audit import (
    TemporalGeneralizationAuditReport,
    _ambiguity_audit,
    build_profile_temporal_audit,
    build_temporal_generalization_report,
    load_generalization_preregistration,
    validate_generalization_preregistration,
)
from legal_poc.retrieval import RetrievalHit
from pydantic import ValidationError


def _hit(rank: int) -> RetrievalHit:
    return RetrievalHit(
        dieu_id=f"ARTICLE_{rank}",
        owner_id=f"OWNER_{rank}",
        version_id=f"VERSION_{rank}",
        source_doc_name=f"SOURCE_{rank}",
        score=1.0 / rank,
    )


def _expansion(
    hit: RetrievalHit,
    *,
    support: str | None = None,
    ambiguity_owner: str | None = None,
    ambiguity_kind: str = "gap",
) -> ExpansionResult:
    node_ids = [hit.dieu_id]
    paths: list[dict[str, object]] = []
    nodes: list[dict[str, object]] = [{"id": hit.dieu_id}]
    if support is not None:
        node_ids.append(support)
        nodes.append({"id": support})
        paths.append(
            {
                "kind": "direct_legal",
                "seed_id": hit.dieu_id,
                "node_ids": node_ids,
                "edge_id": "EDGE_A",
                "edge_type": "REFERENCES",
                "direction": "outgoing",
            }
        )
    ambiguities = (
        [f"{ambiguity_owner}:{ambiguity_kind}"]
        if ambiguity_owner is not None
        else []
    )
    return ExpansionResult(
        seed_hits=[hit],
        paths=paths,
        nodes=nodes,
        edges=[],
        resolved_versions=[],
        temporal_ambiguities=ambiguities,
        overflow=False,
    )


def _trace(hits: list[RetrievalHit]) -> SimpleNamespace:
    ids = tuple(hit.dieu_id for hit in hits)
    return SimpleNamespace(
        selection_reason="same_nominee",
        baseline_dieu_ids=ids,
        final_dieu_ids=ids,
        body_nominee_dieu_id=ids[0],
        title_colbert_nominee_dieu_id=ids[0],
        title_bm25_nominee_dieu_id=None,
        authority_evidence_guard=False,
        triple_consensus=False,
        swapped=False,
        top5_set_invariant=True,
    )


def _profile(profile: str, *, support: bool = True):
    hits = [_hit(1), _hit(2)]
    support_id = "SUPPORT_A"
    per_seed = [
        _expansion(
            hits[0],
            support=support_id if support else None,
            ambiguity_owner=support_id if support else hits[0].owner_id,
        ),
        _expansion(hits[1]),
    ]
    aggregate = ExpansionResult(
        seed_hits=hits,
        paths=[*per_seed[0].paths, *per_seed[1].paths],
        nodes=[*per_seed[0].nodes, *per_seed[1].nodes],
        edges=[],
        resolved_versions=[],
        temporal_ambiguities=[*per_seed[0].temporal_ambiguities],
        overflow=False,
    )
    return build_profile_temporal_audit(
        profile=profile,  # type: ignore[arg-type]
        retrieval_runtime_contract_hash="a" * 64,
        hits=hits,
        aggregate_expansion=aggregate,
        per_seed_expansions=per_seed,
        round18_trace=_trace(hits) if profile == "round18_experimental" else None,
    )


def test_preregistration_hash_and_protected_inventory_validate() -> None:
    protocol = load_generalization_preregistration()
    hashes = validate_generalization_preregistration(protocol)
    assert protocol["protocol_id"] == (
        "e81b93e7943c19a99c608db102756f623215c9fa58522665fa5ff3888846d3ae"
    )
    assert tuple(protocol["immediate_authorized_scope"]) == ("G0", "G1")
    assert len(hashes) == len(protocol["protected_artifacts"])


def test_support_ambiguity_is_attributed_without_guessing_requiredness() -> None:
    hit = _hit(1)
    expansion = _expansion(hit, support="SUPPORT_A", ambiguity_owner="SUPPORT_A")
    audit = _ambiguity_audit(expansion.temporal_ambiguities[0], [hit], expansion)
    assert audit.owner_role == "support"
    assert audit.support_requirement == "not_encoded"
    assert audit.attribution_basis == "exact_path_node"
    assert audit.candidate_ranks == [1]
    assert audit.relation_type_codes == ["REFERENCES"]


@pytest.mark.parametrize("kind", ["gap", "overlap", "undated_multi"])
def test_supported_temporal_kinds_are_parsed(kind: str) -> None:
    hit = _hit(1)
    expansion = _expansion(hit, ambiguity_owner=hit.owner_id, ambiguity_kind=kind)
    audit = _ambiguity_audit(expansion.temporal_ambiguities[0], [hit], expansion)
    assert audit.ambiguity_kind == kind
    assert audit.owner_role == "seed"
    assert audit.support_requirement == "required"


def test_unmapped_aggregate_ambiguity_fails_closed() -> None:
    hit = _hit(1)
    per_seed = _expansion(hit)
    aggregate = _expansion(hit, ambiguity_owner="UNMAPPED_OWNER")
    report = build_profile_temporal_audit(
        profile="baseline_r2",
        retrieval_runtime_contract_hash="a" * 64,
        hits=[hit],
        aggregate_expansion=aggregate,
        per_seed_expansions=[per_seed],
    )
    assert report.outcome == "INCOMPLETE_UNATTRIBUTED_AMBIGUITY"
    assert len(report.aggregate_unattributed_fingerprints) == 1
    assert len(report.aggregate_not_reproduced_per_seed_fingerprints) == 1


def test_report_is_self_hashed_and_contains_only_redacted_identifiers() -> None:
    protocol = load_generalization_preregistration()
    report = build_temporal_generalization_report(
        protocol,
        [_profile("baseline_r2"), _profile("round18_experimental")],
    )
    assert report.outcome == "AUDIT_COMPLETE_SUPPORT_REQUIREMENT_NOT_ENCODED"
    serialized = json.dumps(report.model_dump(mode="json"), ensure_ascii=False)
    forbidden = [
        "ARTICLE_1",
        "OWNER_1",
        "VERSION_1",
        "SOURCE_1",
        "SUPPORT_A",
        "EDGE_A",
    ]
    assert all(value not in serialized for value in forbidden)
    assert report.query_text_persisted is False

    tampered = report.model_dump(mode="json")
    tampered["profiles"][0]["hit_count"] += 1
    with pytest.raises(ValidationError):
        TemporalGeneralizationAuditReport.model_validate(tampered)


def test_runtime_audit_source_has_no_query_or_provision_exception_literals() -> None:
    source = Path(
        "poc/src/legal_poc/phase15_round18_generalization_audit.py"
    ).read_text(encoding="utf-8")
    forbidden_patterns = [
        r"(?i)người\s+sử\s+dụng\s+lao\s+động.*nghỉ\s+việc",
        r"(?i)(?:dieu|điều|khoan|khoản)\s*[: ]\s*\d+",
    ]
    for pattern in forbidden_patterns:
        assert __import__("re").search(pattern, source) is None
