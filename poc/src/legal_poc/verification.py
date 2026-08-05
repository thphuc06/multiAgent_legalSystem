"""Isolated, deterministic Phase 7.6 Verification component.

This module never calls Phase 6 retrieval/expansion or any model. It takes a
Phase 7.5 ``RetrievalAgentOutput`` and independently re-derives whether its
evidence is still valid: existence, temporal applicability, quote/extract
hash exactness, and provenance-hash integrity. It never widens a rejection
into a pass and never mutates the input it is given.
"""

from __future__ import annotations

import hashlib
import time
from collections.abc import Sequence
from datetime import date
from pathlib import Path
from typing import Any

from legal_poc.errors import RetrievalAgentError
from legal_poc.io_utils import canonical_json_hash, load_yaml, sha256_file
from legal_poc.models import Neo4jConfig
from legal_poc.neo4j_phase import Neo4jStore, decode_properties
from legal_poc.paths import GOLD_DIR, POC_ROOT, RETRIEVAL_AGENT_REMEDIATION_DIR
from legal_poc.phase7_models import EvidenceItem
from legal_poc.retrieval_agent import (
    RETRIEVAL_AGENT_CONFIG_PATH,
    RETRIEVAL_AGENT_GOLD_MANIFEST_PATH,
    RETRIEVAL_AGENT_GOLD_PATH,
    RetrievalAgentRuntime,
)
from legal_poc.retrieval_agent_models import RetrievalAgentInput, RetrievalAgentOutput
from legal_poc.verification_models import (
    CorruptionKind,
    ItemVerification,
    VerificationConfig,
    VerificationDefectReason,
    VerificationGoldFixtureSet,
    VerificationResult,
    VerificationStatus,
)

VERIFICATION_CONFIG_PATH = POC_ROOT / "config" / "phase7_6_verification.yaml"
VERIFICATION_GOLD_PATH = GOLD_DIR / "phase7_6_verification.yaml"
VERIFICATION_GOLD_MANIFEST_PATH = GOLD_DIR / "phase7_6_verification_manifest.json"


class VerificationChecker:
    """Read-only, model-free re-derivation of evidence validity.

    Holds only a :class:`Neo4jStore` for direct reads. It never receives and
    never calls ``LocalExactRetriever.retrieve`` or ``Neo4jRetriever.expand``,
    so it structurally cannot re-run the retrieval/expansion pipeline it is
    checking.
    """

    def __init__(
        self,
        store: Neo4jStore,
        neo4j_config: Neo4jConfig,
        *,
        dated_required_status: str,
        allowed_undated_statuses: Sequence[str],
    ) -> None:
        self._store = store
        self._graph = neo4j_config.graph
        self._roles = neo4j_config.property_roles
        self._structured_suffix = neo4j_config.properties.structured_suffix
        self._dated_required_status = dated_required_status
        self._allowed_undated_statuses = set(allowed_undated_statuses)

    def verify(
        self,
        output: RetrievalAgentOutput,
        *,
        request_id: str,
        verification_contract_hash: str,
    ) -> VerificationResult:
        started = time.perf_counter()
        item_results: list[ItemVerification] = []
        try:
            if output.status == "ABSTAIN":
                envelope_defects = _check_abstain_envelope(output)
                status: VerificationStatus = (
                    "REJECTED" if envelope_defects else "PASSTHROUGH_ABSTAIN"
                )
            else:
                envelope_defects = _check_ready_envelope(output)
                if output.packet is None:
                    raise RetrievalAgentError("READY status without a packet")
                item_results = [
                    self._verify_item(item, as_of_date=output.request.as_of_date)
                    for item in output.packet.items
                ]
                any_item_defect = any(row.defect_reasons for row in item_results)
                status = "REJECTED" if envelope_defects or any_item_defect else "VERIFIED"
        except Exception:
            item_results = []
            envelope_defects = ["MALFORMED_INPUT_STATE"]
            status = "REJECTED"
        latency_ms = (time.perf_counter() - started) * 1000
        identity_payload = {
            "schema_version": "1.0",
            "request_id": request_id,
            "verification_contract_hash": verification_contract_hash,
            "source_run_id": output.run_id,
            "source_result_sha256": output.result_sha256,
            "status": status,
            "item_results": [row.model_dump(mode="json") for row in item_results],
            "envelope_defect_reasons": sorted(set(envelope_defects)),
            "model_calls": 0,
        }
        result_sha256 = canonical_json_hash(identity_payload)
        return VerificationResult(
            run_id=result_sha256,
            result_sha256=result_sha256,
            check_latency_ms=latency_ms,
            **identity_payload,
        )

    def _verify_item(
        self,
        item: EvidenceItem,
        *,
        as_of_date: str | None,
    ) -> ItemVerification:
        citation = item.citation
        candidate_ids = {item.owner_id, citation.dieu_id, citation.version_id}
        if citation.khoan_id:
            candidate_ids.add(citation.khoan_id)
        candidate_ids.update(citation.diem_ids)
        rows = self._store.read(
            "MATCH (n) WHERE n[$id_property] IN $ids "
            "RETURN n[$id_property] AS id, labels(n) AS labels, "
            "properties(n) AS properties",
            {"ids": sorted(candidate_ids), "id_property": self._roles.node_id},
        )
        by_id = {row["id"]: row for row in rows}

        def has_label(node_id: str, label: str) -> bool:
            row = by_id.get(node_id)
            return row is not None and label in row["labels"]

        owner_exists = has_label(item.owner_id, self._graph.article_node_type) or has_label(
            item.owner_id, self._graph.clause_node_type
        )
        dieu_exists = has_label(citation.dieu_id, self._graph.article_node_type)
        khoan_exists = (
            has_label(citation.khoan_id, self._graph.clause_node_type)
            if citation.khoan_id
            else None
        )
        diem_exists_all = (
            all(has_label(diem_id, self._graph.point_node_type) for diem_id in citation.diem_ids)
            if citation.diem_ids
            else None
        )
        version_exists = has_label(citation.version_id, self._graph.version_node_type)

        version_row = by_id.get(citation.version_id)
        live_properties = (
            decode_properties(version_row["properties"], suffix=self._structured_suffix)
            if version_row is not None
            else {}
        )
        live_status = live_properties.get(self._roles.temporal_status)
        live_text = live_properties.get("text")
        temporal_status_matches = version_exists and live_status == citation.temporal_status

        temporal_window_current, window_defects = self._evaluate_window(
            citation_status=citation.temporal_status,
            citation_from=citation.hieu_luc_tu,
            citation_to=citation.hieu_luc_den,
            as_of_date=as_of_date,
            version_exists=version_exists,
        )

        text_hash_matches = (
            version_exists
            and isinstance(live_text, str)
            and hashlib.sha256(live_text.encode("utf-8")).hexdigest() == item.text_sha256
        )
        extract_hashes_match = all(
            hashlib.sha256(extract.text.encode("utf-8")).hexdigest() == extract.text_sha256
            for extract in item.extracts
        )
        extracts_are_substrings = all(extract.text in item.text for extract in item.extracts)

        provenance_payload = {
            "owner_id": item.owner_id,
            "citation": citation.model_dump(mode="json"),
            "text_sha256": item.text_sha256,
            "graph_paths": item.graph_paths,
            "graph_edges": item.graph_edges,
        }
        provenance_hash_matches = (
            canonical_json_hash(provenance_payload) == item.provenance_sha256
        )

        edge_ids = sorted(
            {
                str(edge.get("id"))
                for edge in item.graph_edges
                if isinstance(edge.get("id"), str)
            }
        )
        graph_edges_currently_resolve = self._edges_resolve(edge_ids)

        defect_reasons: list[VerificationDefectReason] = list(window_defects)
        if not owner_exists:
            defect_reasons.append("OWNER_NOT_FOUND")
        if not dieu_exists:
            defect_reasons.append("DIEU_NOT_FOUND")
        if khoan_exists is False:
            defect_reasons.append("KHOAN_NOT_FOUND")
        if diem_exists_all is False:
            defect_reasons.append("DIEM_NOT_FOUND")
        if not version_exists:
            defect_reasons.append("VERSION_NOT_FOUND")
        if not temporal_status_matches:
            defect_reasons.append("TEMPORAL_STATUS_MISMATCH")
        if not text_hash_matches:
            defect_reasons.append("TEXT_HASH_MISMATCH")
        if not extract_hashes_match:
            defect_reasons.append("EXTRACT_HASH_MISMATCH")
        if not extracts_are_substrings:
            defect_reasons.append("EXTRACT_NOT_SUBSTRING")
        if not provenance_hash_matches:
            defect_reasons.append("PROVENANCE_HASH_MISMATCH")
        if not graph_edges_currently_resolve:
            defect_reasons.append("GRAPH_EDGE_STALE")

        return ItemVerification(
            evidence_id=item.evidence_id,
            owner_exists=owner_exists,
            dieu_exists=dieu_exists,
            khoan_exists=khoan_exists,
            diem_exists_all=diem_exists_all,
            version_exists=version_exists,
            temporal_status_matches=temporal_status_matches,
            temporal_window_current=temporal_window_current,
            text_hash_matches=text_hash_matches,
            extract_hashes_match=extract_hashes_match,
            extracts_are_substrings=extracts_are_substrings,
            provenance_hash_matches=provenance_hash_matches,
            graph_edges_currently_resolve=graph_edges_currently_resolve,
            defect_reasons=sorted(set(defect_reasons)),
        )

    def _evaluate_window(
        self,
        *,
        citation_status: str,
        citation_from: str | None,
        citation_to: str | None,
        as_of_date: str | None,
        version_exists: bool,
    ) -> tuple[bool, list[VerificationDefectReason]]:
        if not version_exists:
            return False, []
        if as_of_date is None:
            if citation_status in self._allowed_undated_statuses:
                return True, []
            return False, ["TEMPORAL_WINDOW_UNDATED_AMBIGUOUS"]
        if citation_status != self._dated_required_status:
            return False, ["TEMPORAL_WINDOW_STATUS_MISMATCH"]
        target = date.fromisoformat(as_of_date)
        start = date.fromisoformat(citation_from) if citation_from else None
        end = date.fromisoformat(citation_to) if citation_to else None
        if start is not None and target < start:
            return False, ["TEMPORAL_WINDOW_NOT_YET_EFFECTIVE"]
        if end is not None and target >= end:
            return False, ["TEMPORAL_WINDOW_EXPIRED"]
        return True, []

    def _edges_resolve(self, edge_ids: list[str]) -> bool:
        if not edge_ids:
            return True
        rows = self._store.read(
            "MATCH ()-[r]-() WHERE r[$id_property] IN $ids "
            "RETURN DISTINCT r[$id_property] AS id",
            {"ids": edge_ids, "id_property": self._roles.relationship_id},
        )
        found = {row["id"] for row in rows}
        return found == set(edge_ids)


def _check_ready_envelope(
    output: RetrievalAgentOutput,
) -> list[VerificationDefectReason]:
    defects: list[VerificationDefectReason] = []
    packet = output.packet
    if (
        packet is None
        or packet.status != "READY"
        or not packet.items
        or not (1 <= len(packet.items) <= 3)
        or [row.owner_id for row in packet.items] != output.selected_owner_ids
        or len(output.selected_owner_ids) != len(set(output.selected_owner_ids))
        or len(output.selected_candidate_ids) != len(output.selected_owner_ids)
        or output.abstention_reasons
        or not output.selected_candidate_ids
    ):
        defects.append("ENVELOPE_INCONSISTENT")
    return defects


def _check_abstain_envelope(
    output: RetrievalAgentOutput,
) -> list[VerificationDefectReason]:
    defects: list[VerificationDefectReason] = []
    if (
        output.selected_candidate_ids
        or output.selected_owner_ids
        or not output.abstention_reasons
        or (output.packet is not None and output.packet.status != "ABSTAIN")
    ):
        defects.append("ENVELOPE_INCONSISTENT")
    return defects


def apply_corruption(
    output: RetrievalAgentOutput,
    kind: CorruptionKind,
) -> RetrievalAgentOutput:
    """Mutate exactly one field of a real, valid ``RetrievalAgentOutput``.

    Never touches the live database; operates only on the in-memory object
    using ``model_copy`` so the result stays schema-valid Pydantic-wise while
    carrying a single deliberate semantic defect for the checker to catch.
    """

    if kind == "none":
        return output
    if kind == "corrupt_envelope_selected_ids":
        return output.model_copy(
            update={"selected_candidate_ids": [*output.selected_candidate_ids, "candidate_99_99"]}
        )
    if kind == "corrupt_envelope_abstain_reasons":
        return output.model_copy(update={"abstention_reasons": []})
    if output.packet is None or not output.packet.items:
        raise RetrievalAgentError(
            f"Corruption {kind} requires a READY packet with at least one item"
        )
    item = output.packet.items[0]
    citation = item.citation
    mutated_item: dict[str, Any]
    if kind == "rename_owner_id":
        mutated_item = {"owner_id": _fabricate_id(item.owner_id)}
    elif kind == "rename_dieu_id":
        mutated_item = {
            "citation": citation.model_copy(update={"dieu_id": _fabricate_id(citation.dieu_id)})
        }
    elif kind == "rename_khoan_id":
        if not citation.khoan_id:
            raise RetrievalAgentError("rename_khoan_id requires a citation with khoan_id")
        mutated_item = {
            "citation": citation.model_copy(
                update={"khoan_id": _fabricate_id(citation.khoan_id)}
            )
        }
    elif kind == "rename_diem_id":
        mutated_item = {
            "citation": citation.model_copy(
                update={"diem_ids": [*citation.diem_ids, _fabricate_id(citation.dieu_id)]}
            )
        }
    elif kind == "rename_version_id":
        mutated_item = {
            "citation": citation.model_copy(
                update={"version_id": _fabricate_id(citation.version_id)}
            )
        }
    elif kind == "flip_temporal_status":
        flipped = "unverified" if citation.temporal_status != "unverified" else "verified"
        mutated_item = {
            "citation": citation.model_copy(update={"temporal_status": flipped})
        }
    elif kind == "flip_text_hash_char":
        mutated_item = {"text_sha256": _flip_hex_char(item.text_sha256)}
    elif kind == "flip_extract_hash_char":
        first_extract = item.extracts[0].model_copy(
            update={"text_sha256": _flip_hex_char(item.extracts[0].text_sha256)}
        )
        mutated_item = {"extracts": [first_extract, *item.extracts[1:]]}
    elif kind == "truncate_extract_text":
        original = item.extracts[0].text
        mutated_text = f"{original}__NOT_IN_SOURCE_TEXT__"
        first_extract = item.extracts[0].model_copy(
            update={
                "text": mutated_text,
                "text_sha256": hashlib.sha256(mutated_text.encode("utf-8")).hexdigest(),
            }
        )
        mutated_item = {"extracts": [first_extract, *item.extracts[1:]]}
    elif kind == "tamper_provenance_hash":
        mutated_item = {"provenance_sha256": _flip_hex_char(item.provenance_sha256)}
    elif kind == "corrupt_graph_edge_id":
        if not item.graph_edges:
            raise RetrievalAgentError("corrupt_graph_edge_id requires at least one graph edge")
        mutated_edges = [dict(item.graph_edges[0]), *item.graph_edges[1:]]
        mutated_edges[0]["id"] = _fabricate_id(str(mutated_edges[0].get("id")))
        mutated_item = {"graph_edges": mutated_edges}
    else:
        raise RetrievalAgentError(f"Unsupported corruption kind: {kind}")

    new_item = item.model_copy(update=mutated_item)
    new_packet = output.packet.model_copy(
        update={"items": [new_item, *output.packet.items[1:]]}
    )
    return output.model_copy(update={"packet": new_packet})


def _fabricate_id(original: str) -> str:
    return f"{original}:corrupted_nonexistent"


def _flip_hex_char(value: str) -> str:
    flipped_char = "0" if value[0] != "0" else "1"
    return flipped_char + value[1:]


def load_verification_config() -> VerificationConfig:
    return VerificationConfig.model_validate(load_yaml(VERIFICATION_CONFIG_PATH))


def load_verification_gold() -> VerificationGoldFixtureSet:
    return VerificationGoldFixtureSet.model_validate(load_yaml(VERIFICATION_GOLD_PATH))


def validate_verification_contracts(
    config: VerificationConfig,
    gold: VerificationGoldFixtureSet,
    *,
    phase7_5_r1_sealed_report_path: Path,
    phase7_5_r1_final_report_path: Path,
) -> None:
    """Validate the frozen boundary before any dev/negative/sealed fixture runs."""

    errors: list[str] = []
    expected = {
        "phase7_5_r1_config_sha256": sha256_file(RETRIEVAL_AGENT_CONFIG_PATH),
        "phase7_5_r1_gold_sha256": sha256_file(RETRIEVAL_AGENT_GOLD_PATH),
        "phase7_5_r1_gold_manifest_sha256": sha256_file(
            RETRIEVAL_AGENT_GOLD_MANIFEST_PATH
        ),
        "phase7_5_r1_sealed_report_sha256": sha256_file(phase7_5_r1_sealed_report_path),
        "phase7_5_r1_final_report_sha256": sha256_file(phase7_5_r1_final_report_path),
    }
    for field, actual in expected.items():
        if getattr(config.input_contract, field) != actual:
            errors.append(f"Phase 7.6 frozen input hash drift: {field}")

    split_rows = {
        split: [row for row in gold.fixtures if row.split == split]
        for split in ("dev", "negative", "sealed")
    }
    if len(split_rows["dev"]) < config.gates.minimum_dev_fixtures:
        errors.append("Phase 7.6 dev gold is below its minimum")
    if len(split_rows["negative"]) < config.gates.minimum_negative_fixtures:
        errors.append("Phase 7.6 negative gold is below its minimum")
    if len(split_rows["sealed"]) != config.gates.sealed_fixtures:
        errors.append("Phase 7.6 sealed gold must contain exactly 12 rows")
    for split in ("dev", "sealed"):
        if (
            len({row.domain for row in split_rows[split]})
            != config.gates.required_domains_per_split
        ):
            errors.append(f"Phase 7.6 {split} gold lacks exact domain coverage")

    sealed_questions = {row.question.strip().casefold() for row in split_rows["sealed"]}
    dev_negative_questions = {
        row.question.strip().casefold()
        for row in (*split_rows["dev"], *split_rows["negative"])
    }
    if sealed_questions & dev_negative_questions:
        errors.append("Phase 7.6 sealed questions overlap dev/negative fixtures")

    if errors:
        raise RetrievalAgentError("; ".join(errors))


def verification_contract_hash(
    config: VerificationConfig,
    *,
    retrieval_runtime_contract_hash: str,
) -> str:
    return canonical_json_hash(
        {
            "schema_version": "1.0",
            "config_sha256": sha256_file(VERIFICATION_CONFIG_PATH),
            "gold_sha256": sha256_file(VERIFICATION_GOLD_PATH),
            "gold_manifest_sha256": sha256_file(VERIFICATION_GOLD_MANIFEST_PATH),
            "rule_version": config.rule_version,
            "retrieval_runtime_contract_hash": retrieval_runtime_contract_hash,
        }
    )


class VerificationRuntime:
    """One-process runtime: a real Phase 7.5 R4 agent plus the Phase 7.6 checker."""

    def __init__(self) -> None:
        self.config = load_verification_config()
        self.gold = load_verification_gold()
        self.retrieval_runtime = RetrievalAgentRuntime()
        validate_verification_contracts(
            self.config,
            self.gold,
            phase7_5_r1_sealed_report_path=(
                RETRIEVAL_AGENT_REMEDIATION_DIR / "sealed_report.json"
            ),
            phase7_5_r1_final_report_path=(
                RETRIEVAL_AGENT_REMEDIATION_DIR / "phase7_5_r1_run.json"
            ),
        )
        self.runtime_contract_hash = verification_contract_hash(
            self.config,
            retrieval_runtime_contract_hash=self.retrieval_runtime.runtime_contract_hash,
        )
        neo4j_config = self.retrieval_runtime.phase7.neo4j_config
        phase7_config = self.retrieval_runtime.phase7.config
        self.checker = VerificationChecker(
            self.retrieval_runtime.phase7.store,
            neo4j_config,
            dated_required_status=neo4j_config.retrieval.dated_required_status,
            allowed_undated_statuses=phase7_config.safety.allowed_undated_temporal_statuses,
        )

    def close(self) -> None:
        self.retrieval_runtime.close()

    def __enter__(self) -> VerificationRuntime:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def produce_output(
        self,
        *,
        request_id: str,
        question: str,
        domain: str,
        as_of_date: str | None,
        cache_mode: str = "read_write",
    ) -> RetrievalAgentOutput:
        return self.retrieval_runtime.invoke(
            RetrievalAgentInput(
                request_id=request_id,
                question=question,
                domain=domain,
                as_of_date=as_of_date,
                retrieval_contract_hash=self.retrieval_runtime.runtime_contract_hash,
            ),
            cache_mode=cache_mode,  # type: ignore[arg-type]
        )

    def verify(
        self,
        output: RetrievalAgentOutput,
        *,
        request_id: str,
    ) -> VerificationResult:
        return self.checker.verify(
            output,
            request_id=request_id,
            verification_contract_hash=self.runtime_contract_hash,
        )
