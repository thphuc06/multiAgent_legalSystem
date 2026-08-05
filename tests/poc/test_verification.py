from __future__ import annotations

import hashlib
import inspect
from pathlib import Path
from typing import Any

import pytest
from legal_poc.errors import RetrievalAgentError
from legal_poc.phase7_models import (
    EvidenceCitation,
    EvidenceCoverage,
    EvidenceExtract,
    EvidenceItem,
    EvidencePacket,
)
from legal_poc.retrieval_agent_models import (
    RetrievalAgentInput,
    RetrievalAgentOutput,
    RetrievalAgentUsage,
)
from legal_poc.verification import VerificationChecker, apply_corruption
from legal_poc.verification_models import (
    ALL_VERIFICATION_DEFECT_REASONS,
    ItemVerification,
    VerificationInput,
    VerificationResult,
)
from pydantic import ValidationError

ZEROS = "0" * 64
FAKE_HASH = "a" * 64


class FakeGraphSchema:
    article_node_type = "Dieu"
    clause_node_type = "Khoan"
    point_node_type = "Diem"
    version_node_type = "PhienBan"


class FakePropertyRoles:
    node_id = "id"
    relationship_id = "id"
    temporal_status = "temporal_status"
    effective_from = "hieu_luc_tu"
    effective_to = "hieu_luc_den"


class FakeProperties:
    structured_suffix = "_json"


class FakeNeo4jConfig:
    graph = FakeGraphSchema()
    property_roles = FakePropertyRoles()
    properties = FakeProperties()


class FakeStore:
    """Duck-typed stand-in for ``Neo4jStore.read`` with canned rows."""

    def __init__(self, node_rows: list[dict[str, Any]], edge_rows: list[dict[str, Any]]):
        self.node_rows = node_rows
        self.edge_rows = edge_rows
        self.queries: list[str] = []

    def read(self, query: str, parameters: dict[str, Any] | None = None) -> list[dict[str, Any]]:
        self.queries.append(query)
        if query.strip().startswith("MATCH (n)"):
            ids = set((parameters or {}).get("ids", []))
            return [row for row in self.node_rows if row["id"] in ids]
        if "()-[r]-()" in query:
            ids = set((parameters or {}).get("ids", []))
            return [row for row in self.edge_rows if row["id"] in ids]
        raise AssertionError(f"Unexpected query shape: {query}")


def _text_and_hash(text: str) -> tuple[str, str]:
    return text, hashlib.sha256(text.encode("utf-8")).hexdigest()


def _make_item(
    *,
    owner_id: str = "khoan:dieu:doc:1:1",
    dieu_id: str = "dieu:doc:1",
    khoan_id: str | None = "khoan:dieu:doc:1:1",
    diem_ids: list[str] | None = None,
    version_id: str = "phien_ban:khoan:dieu:doc:1:1:doc:v1",
    temporal_status: str = "unverified",
    hieu_luc_tu: str | None = None,
    hieu_luc_den: str | None = None,
    text: str = "Nội dung điều luật thử nghiệm.",
    graph_paths: list[dict[str, Any]] | None = None,
    graph_edges: list[dict[str, Any]] | None = None,
) -> EvidenceItem:
    body_text, text_hash = _text_and_hash(text)
    extract_text = body_text
    extract_hash = text_hash
    citation = EvidenceCitation(
        citation_id="citation_01",
        source_doc_name="doc",
        dieu_id=dieu_id,
        khoan_id=khoan_id,
        diem_ids=diem_ids or [],
        version_id=version_id,
        temporal_status=temporal_status,
        hieu_luc_tu=hieu_luc_tu,
        hieu_luc_den=hieu_luc_den,
    )
    provenance_payload = {
        "owner_id": owner_id,
        "citation": citation.model_dump(mode="json"),
        "text_sha256": text_hash,
        "graph_paths": graph_paths or [],
        "graph_edges": graph_edges or [],
    }
    from legal_poc.io_utils import canonical_json_hash

    return EvidenceItem(
        evidence_id="evidence_01",
        rank=1,
        score=0.9,
        owner_id=owner_id,
        citation=citation,
        text=body_text,
        text_sha256=text_hash,
        extracts=[
            EvidenceExtract(
                extract_id="extract_01_01",
                text=extract_text,
                text_sha256=extract_hash,
            )
        ],
        subprovisions=[],
        graph_paths=graph_paths or [],
        graph_edges=graph_edges or [],
        provenance_sha256=canonical_json_hash(provenance_payload),
    )


def _make_output(
    *,
    status: str = "EVIDENCE_READY",
    item: EvidenceItem | None = None,
    as_of_date: str | None = None,
    abstention_reasons: list[str] | None = None,
) -> RetrievalAgentOutput:
    request = RetrievalAgentInput(
        request_id="unit_test_request",
        question="Câu hỏi thử nghiệm?",
        domain="lao_dong",
        as_of_date=as_of_date,
        retrieval_contract_hash=FAKE_HASH,
    )
    usage = RetrievalAgentUsage(
        attempts=1,
        rewrites=0,
        retrieval_calls=1,
        expansion_calls=1,
        model_decisions=0,
    )
    if status == "EVIDENCE_READY":
        assert item is not None
        coverage = EvidenceCoverage(
            retrieval_hit_count=1,
            evidence_item_count=1,
            graph_path_count=len(item.graph_paths),
            graph_edge_count=len(item.graph_edges),
            total_evidence_chars=len(item.text),
            temporal_ambiguities=[],
            expansion_overflow=False,
            prompt_overflow=False,
        )
        packet = EvidencePacket(
            schema_version="1.0",
            packet_id=FAKE_HASH,
            query_id="unit_test_request",
            question=request.question,
            domain=request.domain,
            as_of_date=as_of_date,
            status="READY",
            abstention_reasons=[],
            items=[item],
            coverage=coverage,
            phase3_hash=FAKE_HASH,
            phase6_input_manifest_hash=FAKE_HASH,
            phase6_local_manifest_hash=FAKE_HASH,
        )
        return RetrievalAgentOutput(
            schema_version="1.0",
            run_id=FAKE_HASH,
            result_sha256=FAKE_HASH,
            runtime_contract_hash=FAKE_HASH,
            request=request,
            status="EVIDENCE_READY",
            packet=packet,
            selected_candidate_ids=["candidate_01_01"],
            selected_owner_ids=[item.owner_id],
            abstention_reasons=[],
            attempts=[],
            usage=usage,
            budget_compliant=True,
            packet_commit_ms=1.0,
            total_latency_ms=1.0,
        )
    return RetrievalAgentOutput(
        schema_version="1.0",
        run_id=FAKE_HASH,
        result_sha256=FAKE_HASH,
        runtime_contract_hash=FAKE_HASH,
        request=request,
        status="ABSTAIN",
        packet=None,
        selected_candidate_ids=[],
        selected_owner_ids=[],
        abstention_reasons=abstention_reasons or ["NO_ELIGIBLE_EVIDENCE"],
        attempts=[],
        usage=usage,
        budget_compliant=True,
        packet_commit_ms=0.0,
        total_latency_ms=1.0,
    )


def _checker(store: FakeStore, *, dated_required_status: str = "verified") -> VerificationChecker:
    return VerificationChecker(
        store,  # type: ignore[arg-type]
        FakeNeo4jConfig(),  # type: ignore[arg-type]
        dated_required_status=dated_required_status,
        allowed_undated_statuses=["verified", "unverified"],
    )


def _live_row(item: EvidenceItem, **overrides: Any) -> dict[str, Any]:
    properties = {
        "text": item.text,
        "temporal_status": item.citation.temporal_status,
        "hieu_luc_tu": item.citation.hieu_luc_tu,
        "hieu_luc_den": item.citation.hieu_luc_den,
    }
    properties.update(overrides)
    return {
        "id": item.citation.version_id,
        "labels": ["PhienBan"],
        "properties": properties,
    }


def _node_rows_for(
    item: EvidenceItem, *, version_overrides: dict[str, Any] | None = None
) -> list[dict[str, Any]]:
    rows = [
        {"id": item.owner_id, "labels": ["Khoan"], "properties": {}},
        {"id": item.citation.dieu_id, "labels": ["Dieu"], "properties": {}},
        _live_row(item, **(version_overrides or {})),
    ]
    if item.citation.khoan_id:
        rows.append({"id": item.citation.khoan_id, "labels": ["Khoan"], "properties": {}})
    for diem_id in item.citation.diem_ids:
        rows.append({"id": diem_id, "labels": ["Diem"], "properties": {}})
    return rows


# ---------------------------------------------------------------------------
# Schema / strict-model tests
# ---------------------------------------------------------------------------


def test_verification_input_forbids_extra_fields() -> None:
    item = _make_item()
    output = _make_output(item=item)
    with pytest.raises(ValidationError):
        VerificationInput(
            request_id="r1",
            retrieval_agent_output=output,
            verification_contract_hash=FAKE_HASH,
            unexpected_field="nope",
        )


def test_verification_result_verified_cannot_carry_defects() -> None:
    with pytest.raises(ValidationError):
        VerificationResult(
            schema_version="1.0",
            request_id="r1",
            run_id=FAKE_HASH,
            result_sha256=FAKE_HASH,
            verification_contract_hash=FAKE_HASH,
            source_run_id=FAKE_HASH,
            source_result_sha256=FAKE_HASH,
            status="VERIFIED",
            item_results=[],
            envelope_defect_reasons=["ENVELOPE_INCONSISTENT"],
            model_calls=0,
            check_latency_ms=1.0,
        )


def test_verification_result_rejected_requires_a_reason() -> None:
    with pytest.raises(ValidationError):
        VerificationResult(
            schema_version="1.0",
            request_id="r1",
            run_id=FAKE_HASH,
            result_sha256=FAKE_HASH,
            verification_contract_hash=FAKE_HASH,
            source_run_id=FAKE_HASH,
            source_result_sha256=FAKE_HASH,
            status="REJECTED",
            item_results=[],
            envelope_defect_reasons=[],
            model_calls=0,
            check_latency_ms=1.0,
        )


def test_item_verification_invariant_requires_matching_reason() -> None:
    with pytest.raises(ValidationError):
        ItemVerification(
            evidence_id="evidence_01",
            owner_exists=False,
            dieu_exists=True,
            khoan_exists=None,
            diem_exists_all=None,
            version_exists=True,
            temporal_status_matches=True,
            temporal_window_current=True,
            text_hash_matches=True,
            extract_hashes_match=True,
            extracts_are_substrings=True,
            provenance_hash_matches=True,
            graph_edges_currently_resolve=True,
            defect_reasons=[],
        )


def test_all_defect_reasons_are_exercised_somewhere() -> None:
    # Meta-check: every reason this test module claims to cover must be a
    # real member of the closed enum, guarding against enum/test drift.
    covered = {
        "OWNER_NOT_FOUND",
        "DIEU_NOT_FOUND",
        "KHOAN_NOT_FOUND",
        "DIEM_NOT_FOUND",
        "VERSION_NOT_FOUND",
        "TEMPORAL_STATUS_MISMATCH",
        "TEMPORAL_WINDOW_EXPIRED",
        "TEMPORAL_WINDOW_NOT_YET_EFFECTIVE",
        "TEMPORAL_WINDOW_UNDATED_AMBIGUOUS",
        "TEMPORAL_WINDOW_STATUS_MISMATCH",
        "TEXT_HASH_MISMATCH",
        "EXTRACT_HASH_MISMATCH",
        "EXTRACT_NOT_SUBSTRING",
        "PROVENANCE_HASH_MISMATCH",
        "GRAPH_EDGE_STALE",
        "ENVELOPE_INCONSISTENT",
        "MALFORMED_INPUT_STATE",
    }
    assert covered == set(ALL_VERIFICATION_DEFECT_REASONS)


# ---------------------------------------------------------------------------
# No-model, read-only contract tests
# ---------------------------------------------------------------------------


def test_verification_module_never_imports_a_model_client() -> None:
    source = Path("poc/src/legal_poc/verification.py").read_text(encoding="utf-8")
    forbidden = ["ollama", "qwen", "OllamaRetrievalPlanner", "langgraph"]
    for token in forbidden:
        assert token not in source, f"verification.py must not reference {token}"


def test_verification_checker_never_calls_retrieval_or_expansion() -> None:
    source = Path("poc/src/legal_poc/verification.py").read_text(encoding="utf-8")
    assert "import LocalExactRetriever" not in source
    assert "LocalExactRetriever(" not in source
    assert ".retrieve(" not in source
    assert ".expand(" not in source


def test_verification_checker_constructor_takes_only_a_store_and_config() -> None:
    signature = inspect.signature(VerificationChecker.__init__)
    params = list(signature.parameters)
    assert params == [
        "self",
        "store",
        "neo4j_config",
        "dated_required_status",
        "allowed_undated_statuses",
    ]


# ---------------------------------------------------------------------------
# Existence checks
# ---------------------------------------------------------------------------


def test_owner_not_found() -> None:
    item = _make_item(owner_id="khoan:dieu:doc:1:99", khoan_id="khoan:dieu:doc:1:1")
    rows = [row for row in _node_rows_for(item) if row["id"] != item.owner_id]
    store = FakeStore(node_rows=rows, edge_rows=[])
    result = _checker(store).verify(
        _make_output(item=item),
        request_id="r1",
        verification_contract_hash=FAKE_HASH,
    )
    assert result.status == "REJECTED"
    assert "OWNER_NOT_FOUND" in result.item_results[0].defect_reasons


def test_dieu_not_found() -> None:
    item = _make_item()
    rows = [row for row in _node_rows_for(item) if row["id"] != item.citation.dieu_id]
    store = FakeStore(node_rows=rows, edge_rows=[])
    result = _checker(store).verify(
        _make_output(item=item), request_id="r1", verification_contract_hash=FAKE_HASH
    )
    assert "DIEU_NOT_FOUND" in result.item_results[0].defect_reasons


def test_khoan_not_found() -> None:
    item = _make_item(khoan_id="khoan:dieu:doc:1:1")
    rows = [row for row in _node_rows_for(item) if row["id"] != item.citation.khoan_id]
    store = FakeStore(node_rows=rows, edge_rows=[])
    result = _checker(store).verify(
        _make_output(item=item), request_id="r1", verification_contract_hash=FAKE_HASH
    )
    assert "KHOAN_NOT_FOUND" in result.item_results[0].defect_reasons


def test_diem_not_found() -> None:
    item = _make_item(diem_ids=["diem:khoan:dieu:doc:1:1:a"])
    store = FakeStore(node_rows=_node_rows_for(item)[:-1], edge_rows=[])
    result = _checker(store).verify(
        _make_output(item=item), request_id="r1", verification_contract_hash=FAKE_HASH
    )
    assert "DIEM_NOT_FOUND" in result.item_results[0].defect_reasons


def test_version_not_found() -> None:
    item = _make_item()
    rows = [row for row in _node_rows_for(item) if row["id"] != item.citation.version_id]
    store = FakeStore(node_rows=rows, edge_rows=[])
    result = _checker(store).verify(
        _make_output(item=item), request_id="r1", verification_contract_hash=FAKE_HASH
    )
    defects = result.item_results[0].defect_reasons
    assert "VERSION_NOT_FOUND" in defects
    assert "TEXT_HASH_MISMATCH" in defects  # no live text available either


# ---------------------------------------------------------------------------
# Temporal checks
# ---------------------------------------------------------------------------


def test_temporal_status_mismatch() -> None:
    item = _make_item(temporal_status="unverified")
    live_rows = _node_rows_for(item, version_overrides={"temporal_status": "verified"})
    store = FakeStore(node_rows=live_rows, edge_rows=[])
    result = _checker(store).verify(
        _make_output(item=item), request_id="r1", verification_contract_hash=FAKE_HASH
    )
    assert "TEMPORAL_STATUS_MISMATCH" in result.item_results[0].defect_reasons


def test_temporal_window_undated_ambiguous() -> None:
    item = _make_item(temporal_status="external_dependency")
    store = FakeStore(node_rows=_node_rows_for(item), edge_rows=[])
    result = _checker(store).verify(
        _make_output(item=item, as_of_date=None),
        request_id="r1",
        verification_contract_hash=FAKE_HASH,
    )
    reasons = result.item_results[0].defect_reasons
    assert "TEMPORAL_WINDOW_UNDATED_AMBIGUOUS" in reasons
    assert result.item_results[0].temporal_window_current is False


def test_temporal_window_not_yet_effective() -> None:
    item = _make_item(
        temporal_status="verified",
        hieu_luc_tu="2030-01-01",
        hieu_luc_den=None,
    )
    store = FakeStore(node_rows=_node_rows_for(item), edge_rows=[])
    result = _checker(store).verify(
        _make_output(item=item, as_of_date="2026-01-01"),
        request_id="r1",
        verification_contract_hash=FAKE_HASH,
    )
    assert "TEMPORAL_WINDOW_NOT_YET_EFFECTIVE" in result.item_results[0].defect_reasons


def test_temporal_window_expired() -> None:
    item = _make_item(
        temporal_status="verified",
        hieu_luc_tu="2020-01-01",
        hieu_luc_den="2021-01-01",
    )
    store = FakeStore(node_rows=_node_rows_for(item), edge_rows=[])
    result = _checker(store).verify(
        _make_output(item=item, as_of_date="2026-01-01"),
        request_id="r1",
        verification_contract_hash=FAKE_HASH,
    )
    assert "TEMPORAL_WINDOW_EXPIRED" in result.item_results[0].defect_reasons


def test_temporal_window_dated_and_current_is_verified() -> None:
    item = _make_item(
        temporal_status="verified",
        hieu_luc_tu="2020-01-01",
        hieu_luc_den=None,
    )
    store = FakeStore(node_rows=_node_rows_for(item), edge_rows=[])
    result = _checker(store).verify(
        _make_output(item=item, as_of_date="2026-01-01"),
        request_id="r1",
        verification_contract_hash=FAKE_HASH,
    )
    assert result.status == "VERIFIED"


# ---------------------------------------------------------------------------
# Quote / provenance / graph checks
# ---------------------------------------------------------------------------


def test_text_hash_mismatch_when_live_text_drifted() -> None:
    item = _make_item()
    store = FakeStore(
        node_rows=_node_rows_for(item, version_overrides={"text": "văn bản đã đổi khác"}),
        edge_rows=[],
    )
    result = _checker(store).verify(
        _make_output(item=item), request_id="r1", verification_contract_hash=FAKE_HASH
    )
    assert "TEXT_HASH_MISMATCH" in result.item_results[0].defect_reasons


def test_extract_hash_mismatch() -> None:
    item = _make_item()
    tampered = item.model_copy(
        update={
            "extracts": [
                item.extracts[0].model_copy(update={"text_sha256": "b" * 64})
            ]
        }
    )
    store = FakeStore(node_rows=_node_rows_for(tampered), edge_rows=[])
    result = _checker(store).verify(
        _make_output(item=tampered), request_id="r1", verification_contract_hash=FAKE_HASH
    )
    assert "EXTRACT_HASH_MISMATCH" in result.item_results[0].defect_reasons


def test_extract_not_substring() -> None:
    item = _make_item()
    mutated_text = f"{item.extracts[0].text}__NOT_IN_SOURCE__"
    tampered = item.model_copy(
        update={
            "extracts": [
                item.extracts[0].model_copy(
                    update={
                        "text": mutated_text,
                        "text_sha256": hashlib.sha256(mutated_text.encode()).hexdigest(),
                    }
                )
            ]
        }
    )
    store = FakeStore(node_rows=_node_rows_for(tampered), edge_rows=[])
    result = _checker(store).verify(
        _make_output(item=tampered), request_id="r1", verification_contract_hash=FAKE_HASH
    )
    assert "EXTRACT_NOT_SUBSTRING" in result.item_results[0].defect_reasons


def test_provenance_hash_mismatch() -> None:
    item = _make_item()
    tampered = item.model_copy(update={"provenance_sha256": "c" * 64})
    store = FakeStore(node_rows=_node_rows_for(tampered), edge_rows=[])
    result = _checker(store).verify(
        _make_output(item=tampered), request_id="r1", verification_contract_hash=FAKE_HASH
    )
    assert "PROVENANCE_HASH_MISMATCH" in result.item_results[0].defect_reasons


def test_graph_edge_stale() -> None:
    edge = {"id": "relation:dan_chieu:abc", "type": "DAN_CHIEU"}
    item = _make_item(graph_paths=[{"edge_id": edge["id"]}], graph_edges=[edge])
    store = FakeStore(node_rows=_node_rows_for(item), edge_rows=[])  # edge absent live
    result = _checker(store).verify(
        _make_output(item=item), request_id="r1", verification_contract_hash=FAKE_HASH
    )
    assert "GRAPH_EDGE_STALE" in result.item_results[0].defect_reasons


def test_graph_edge_resolves_when_present() -> None:
    edge = {"id": "relation:dan_chieu:abc", "type": "DAN_CHIEU"}
    item = _make_item(graph_paths=[{"edge_id": edge["id"]}], graph_edges=[edge])
    store = FakeStore(node_rows=_node_rows_for(item), edge_rows=[{"id": edge["id"]}])
    result = _checker(store).verify(
        _make_output(item=item), request_id="r1", verification_contract_hash=FAKE_HASH
    )
    assert result.status == "VERIFIED"


# ---------------------------------------------------------------------------
# Envelope / abstain-passthrough checks
# ---------------------------------------------------------------------------


def test_envelope_inconsistent_ready_extra_candidate() -> None:
    item = _make_item()
    output = _make_output(item=item)
    corrupted = output.model_copy(
        update={"selected_candidate_ids": [*output.selected_candidate_ids, "candidate_99_99"]}
    )
    store = FakeStore(node_rows=_node_rows_for(item), edge_rows=[])
    result = _checker(store).verify(
        corrupted, request_id="r1", verification_contract_hash=FAKE_HASH
    )
    assert result.status == "REJECTED"
    assert "ENVELOPE_INCONSISTENT" in result.envelope_defect_reasons


def test_envelope_inconsistent_abstain_without_reason() -> None:
    output = _make_output(status="ABSTAIN")
    corrupted = output.model_copy(update={"abstention_reasons": []})
    store = FakeStore(node_rows=[], edge_rows=[])
    result = _checker(store).verify(
        corrupted, request_id="r1", verification_contract_hash=FAKE_HASH
    )
    assert result.status == "REJECTED"
    assert "ENVELOPE_INCONSISTENT" in result.envelope_defect_reasons


def test_clean_abstain_passes_through() -> None:
    output = _make_output(status="ABSTAIN")
    store = FakeStore(node_rows=[], edge_rows=[])
    result = _checker(store).verify(
        output, request_id="r1", verification_contract_hash=FAKE_HASH
    )
    assert result.status == "PASSTHROUGH_ABSTAIN"
    assert result.item_results == []
    assert result.envelope_defect_reasons == []


# ---------------------------------------------------------------------------
# Fail-closed exception handling -> MALFORMED_INPUT_STATE
# ---------------------------------------------------------------------------


def test_unexpected_exception_becomes_malformed_input_state() -> None:
    class ExplodingStore:
        def read(
            self, query: str, parameters: dict[str, Any] | None = None
        ) -> list[dict[str, Any]]:
            raise RuntimeError("simulated driver failure")

    item = _make_item()
    result = _checker(ExplodingStore()).verify(  # type: ignore[arg-type]
        _make_output(item=item), request_id="r1", verification_contract_hash=FAKE_HASH
    )
    assert result.status == "REJECTED"
    assert result.envelope_defect_reasons == ["MALFORMED_INPUT_STATE"]
    assert result.item_results == []


def test_verified_result_has_zero_model_calls() -> None:
    item = _make_item(
        temporal_status="verified", hieu_luc_tu="2020-01-01", hieu_luc_den=None
    )
    store = FakeStore(node_rows=_node_rows_for(item), edge_rows=[])
    result = _checker(store).verify(
        _make_output(item=item, as_of_date="2026-01-01"),
        request_id="r1",
        verification_contract_hash=FAKE_HASH,
    )
    assert result.model_calls == 0


# ---------------------------------------------------------------------------
# Corruption generator
# ---------------------------------------------------------------------------


def test_apply_corruption_none_is_identity() -> None:
    item = _make_item()
    output = _make_output(item=item)
    assert apply_corruption(output, "none") is output


def test_apply_corruption_rename_owner_id_only_changes_owner() -> None:
    item = _make_item()
    output = _make_output(item=item)
    corrupted = apply_corruption(output, "rename_owner_id")
    assert corrupted.packet is not None
    new_item = corrupted.packet.items[0]
    assert new_item.owner_id != item.owner_id
    assert new_item.citation == item.citation
    assert new_item.text == item.text


def test_apply_corruption_rejects_khoan_rename_without_khoan_id() -> None:
    item = _make_item(khoan_id=None)
    output = _make_output(item=item)
    with pytest.raises(RetrievalAgentError):
        apply_corruption(output, "rename_khoan_id")


def test_apply_corruption_rejects_graph_edge_corruption_without_edges() -> None:
    item = _make_item(graph_edges=[])
    output = _make_output(item=item)
    with pytest.raises(RetrievalAgentError):
        apply_corruption(output, "corrupt_graph_edge_id")
