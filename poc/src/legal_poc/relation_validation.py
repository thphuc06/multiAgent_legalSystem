"""Integrity and Codex-assisted regression validation for Phase 2 relations."""

from __future__ import annotations

import csv
import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Literal

import networkx as nx

from legal_poc.errors import RelationValidationError
from legal_poc.io_utils import (
    canonical_json_hash,
    load_json,
    normalize_for_match,
    sha256_file,
    utc_now_iso,
    write_csv,
    write_json,
    write_text,
)
from legal_poc.models import RelationConfig, RelationContexts
from legal_poc.paths import (
    HIERARCHY_DIR,
    RELATION_DIR,
    RELATION_GOLD_MANIFEST_PATH,
    RELATION_GOLD_PATH,
)

Split = Literal["dev", "test", "all"]
RELATION_TYPES = (
    "SUA_DOI",
    "BAI_BO",
    "THAY_THE",
    "HUONG_DAN",
    "DAN_CHIEU",
    "DINH_NGHIA",
)


def validate_relations(
    config: RelationConfig,
    contexts: RelationContexts,
    *,
    split: Split,
    raise_on_failure: bool = True,
) -> dict[str, Any]:
    """Validate graph integrity, deterministic provenance, and frozen regression gold."""

    run = _read_required_object(RELATION_DIR / "relation_run.json")
    if run.get("stage") != "full":
        raise RelationValidationError("Relation validation requires a full Phase 2 build")
    if run.get("document_count") != config.expected_document_count:
        raise RelationValidationError(
            "Full relation build does not contain the config-sized document set"
        )
    if run.get("rule_version") != config.rule_version:
        raise RelationValidationError(
            "Relation build rule version differs from relation_rules.yaml"
        )
    nodes = _read_required_jsonl(HIERARCHY_DIR / "nodes.base.jsonl")
    hierarchy_edges = _read_required_jsonl(HIERARCHY_DIR / "edges.hierarchy.jsonl")
    concepts = _read_required_jsonl(RELATION_DIR / "nodes.concepts.jsonl")
    relation_edges = _read_required_jsonl(RELATION_DIR / "edges.relations.jsonl")
    candidates = _read_required_jsonl(RELATION_DIR / "relation_candidates.jsonl")
    transitions = _read_required_jsonl(RELATION_DIR / "transition_candidates.jsonl")
    manifest, gold = _load_and_verify_gold()
    selected_docs = _selected_documents(manifest, split)

    integrity_errors, integrity_stats = _validate_graph_integrity(
        config=config,
        contexts=contexts,
        run=run,
        hierarchy_nodes=nodes,
        hierarchy_edges=hierarchy_edges,
        concepts=concepts,
        relation_edges=relation_edges,
        transitions=transitions,
    )
    mismatches, evaluation = _evaluate_gold(
        relation_edges=relation_edges,
        concepts=concepts,
        gold=gold,
        manifest=manifest,
        selected_docs=selected_docs,
        split=split,
    )
    review_stats = _review_power_stats(
        candidates,
        _read_review_csv(RELATION_DIR / "relation_review.csv"),
    )
    gate_errors, relation_statuses = _threshold_errors(
        config,
        evaluation,
        review_stats,
    )
    if not run.get("offline_rerun", {}).get("content_hash_match"):
        gate_errors.append("Full relation build has not passed an offline deterministic rerun")
    if integrity_errors:
        gate_errors.extend(integrity_errors)

    status = "FAIL" if gate_errors else "TECHNICAL_PASS"
    metrics: dict[str, Any] = {
        "schema_version": "1.0",
        "generated_at": utc_now_iso(),
        "status": status,
        "split": split,
        "rule_version": config.rule_version,
        "claim": "TECHNICAL_PASS" if status != "FAIL" else "FAIL",
        "independent_accuracy_evaluation": False,
        "evaluation_scope": ("Codex-assisted frozen regression plus deterministic graph integrity"),
        "integrity": {
            "status": "PASS" if not integrity_errors else "FAIL",
            "errors": integrity_errors,
            **integrity_stats,
        },
        "evaluation": evaluation,
        "review_power": review_stats,
        "relation_statuses": relation_statuses,
        "gate_errors": _deduplicate(gate_errors),
        "limitations": [
            "Gold is Codex-assisted and self-frozen after sampled audit",
            "Precision/recall values are regression metrics, not independent legal accuracy",
            "Relations with insufficient positives are INCONCLUSIVE, not promoted to PASS",
        ],
    }
    write_json(RELATION_DIR / "relation_metrics.json", metrics)
    write_csv(
        RELATION_DIR / "relation_mismatches.csv",
        mismatches,
        [
            "split",
            "doc_name",
            "record_type",
            "relation_type",
            "mismatch",
            "id",
            "from_id",
            "to_id",
        ],
    )
    _update_run_with_validation(run, metrics)
    _write_phase2_validation_report(metrics)
    if gate_errors and raise_on_failure:
        raise RelationValidationError("; ".join(_deduplicate(gate_errors)[:12]))
    return metrics


def _validate_graph_integrity(
    *,
    config: RelationConfig,
    contexts: RelationContexts,
    run: dict[str, Any],
    hierarchy_nodes: list[dict[str, Any]],
    hierarchy_edges: list[dict[str, Any]],
    concepts: list[dict[str, Any]],
    relation_edges: list[dict[str, Any]],
    transitions: list[dict[str, Any]],
) -> tuple[list[str], dict[str, Any]]:
    errors: list[str] = []
    hierarchy_by_id: dict[str, dict[str, Any]] = {}
    for node in hierarchy_nodes:
        node_id = str(node.get("id", ""))
        if not node_id or node_id in hierarchy_by_id:
            errors.append(f"Missing or duplicate hierarchy node ID: {node_id!r}")
        hierarchy_by_id[node_id] = node
    concept_by_id: dict[str, dict[str, Any]] = {}
    for concept in concepts:
        concept_id = str(concept.get("id", ""))
        if not concept_id or concept_id in hierarchy_by_id or concept_id in concept_by_id:
            errors.append(f"Missing or duplicate concept node ID: {concept_id!r}")
        concept_by_id[concept_id] = concept
        if concept.get("node_type") != "KhaiNiem":
            errors.append(f"Concept has invalid node_type: {concept_id}")
        normalized = normalize_for_match(str(concept.get("term_normalized", "")))
        if not normalized or normalized != concept.get("term_normalized"):
            errors.append(f"Concept has non-canonical term_normalized: {concept_id}")
    all_nodes = {**hierarchy_by_id, **concept_by_id}

    graph = nx.MultiDiGraph()
    for node_id, node in all_nodes.items():
        graph.add_node(node_id, node_type=node["node_type"])
    for edge in hierarchy_edges:
        if edge.get("type") != "THUOC":
            errors.append(f"Phase 1 edge is not THUOC: {edge.get('id')}")
            continue
        if edge.get("from_id") not in hierarchy_by_id or edge.get("to_id") not in hierarchy_by_id:
            errors.append(f"Dangling Phase 1 edge: {edge.get('id')}")
            continue
        graph.add_edge(
            edge["from_id"],
            edge["to_id"],
            key=edge["id"],
            relation_type="THUOC",
        )

    edge_ids: set[str] = set()
    semantic_keys: set[tuple[str, str, str, str, str]] = set()
    incoming_definition: Counter[str] = Counter()
    raw_by_doc = {
        node["doc_name"]: str(node.get("raw_text") or "")
        for node in hierarchy_nodes
        if node["node_type"] == "VanBan"
    }
    for edge in relation_edges:
        edge_id = str(edge.get("id", ""))
        relation_type = edge.get("type")
        from_id = edge.get("from_id")
        to_id = edge.get("to_id")
        if not edge_id or edge_id in edge_ids:
            errors.append(f"Missing or duplicate relation edge ID: {edge_id!r}")
        edge_ids.add(edge_id)
        if relation_type not in RELATION_TYPES:
            errors.append(f"Unsupported Phase 2 relation type: {relation_type!r}")
            continue
        if from_id not in all_nodes or to_id not in all_nodes:
            errors.append(f"Dangling relation edge: {edge_id}")
            continue
        endpoint = config.endpoint_matrix[relation_type]
        from_type = all_nodes[from_id]["node_type"]
        to_type = all_nodes[to_id]["node_type"]
        if from_type not in endpoint.from_types or to_type not in endpoint.to_types:
            errors.append(f"Endpoint matrix violation {edge_id}: {from_type}->{to_type}")
        semantic = (
            relation_type,
            from_id,
            to_id,
            edge.get("source_doc_id"),
            edge.get("pham_vi"),
        )
        if semantic in semantic_keys:
            errors.append(f"Duplicate semantic relation edge: {edge_id}")
        semantic_keys.add(semantic)
        expected_id = _expected_edge_id(edge)
        if edge_id != expected_id:
            errors.append(f"Relation edge identity is not stable-contract hash: {edge_id}")
        if edge.get("hieu_luc_tu") is not None or edge.get("hieu_luc_den") is not None:
            errors.append(f"Phase 2 edge contains inferred temporal date: {edge_id}")
        if edge.get("temporal_status") != "unverified":
            errors.append(f"Phase 2 edge temporal_status is not unverified: {edge_id}")
        if edge.get("rule_version") != config.rule_version or not edge.get("rule_id"):
            errors.append(f"Relation edge lacks rule provenance: {edge_id}")
        if edge.get("review_status") not in {"auto_accepted", "approved"}:
            errors.append(f"Materialized edge has invalid review_status: {edge_id}")
        source_doc_id = edge.get("source_doc_id")
        if source_doc_id not in hierarchy_by_id or not str(source_doc_id).startswith("van_ban:"):
            errors.append(f"Relation edge has invalid source_doc_id: {edge_id}")
        source_provision_id = edge.get("source_provision_id")
        if source_provision_id is not None and source_provision_id not in hierarchy_by_id:
            errors.append(f"Relation edge has dangling source_provision_id: {edge_id}")
        evidence = edge.get("evidence_spans")
        if not isinstance(evidence, list) or not evidence:
            errors.append(f"Relation edge lacks evidence_spans: {edge_id}")
        else:
            errors.extend(
                _evidence_errors(
                    edge_id=edge_id,
                    source_doc_id=source_doc_id,
                    evidence=evidence,
                    raw_by_doc=raw_by_doc,
                )
            )
        if relation_type == "DINH_NGHIA":
            incoming_definition[to_id] += 1
        graph.add_edge(
            from_id,
            to_id,
            key=edge_id,
            relation_type=relation_type,
        )

    for concept_id in concept_by_id:
        if incoming_definition[concept_id] == 0:
            errors.append(f"KhaiNiem has no incoming DINH_NGHIA: {concept_id}")
    for context in contexts.contexts:
        for forbidden in context.forbidden_relations:
            if any(
                edge["type"] == forbidden
                and edge["from_id"] == f"van_ban:{context.source_doc_name}"
                and edge["to_id"] == f"van_ban:{context.target_doc_name}"
                for edge in relation_edges
            ):
                errors.append(
                    "Config-forbidden whole-document relation exists: "
                    f"{context.source_doc_name} -[{forbidden}]-> "
                    f"{context.target_doc_name}"
                )
    if any(edge.get("type") == "CHUYEN_TIEP" for edge in relation_edges):
        errors.append("CHUYEN_TIEP was materialized during Phase 2")
    if any(row.get("materialized") is not False for row in transitions):
        errors.append("A transition candidate is marked as materialized")

    errors.extend(_hierarchy_hash_errors(run))
    return _deduplicate(errors), {
        "networkx_node_count": graph.number_of_nodes(),
        "networkx_edge_count": graph.number_of_edges(),
        "hierarchy_node_count": len(hierarchy_nodes),
        "hierarchy_edge_count": len(hierarchy_edges),
        "concept_node_count": len(concepts),
        "relation_edge_count": len(relation_edges),
        "relation_edge_counts": dict(
            sorted(Counter(edge["type"] for edge in relation_edges).items())
        ),
        "transition_candidate_count": len(transitions),
        "duplicate_relation_id_count": len(relation_edges) - len(edge_ids),
        "duplicate_semantic_edge_count": len(relation_edges) - len(semantic_keys),
    }


def _evidence_errors(
    *,
    edge_id: str,
    source_doc_id: str,
    evidence: list[Any],
    raw_by_doc: dict[str, str],
) -> list[str]:
    errors: list[str] = []
    doc_name = str(source_doc_id).split(":", 1)[1] if ":" in str(source_doc_id) else ""
    raw = raw_by_doc.get(doc_name)
    if raw is None:
        return [f"Evidence source document is unavailable: {edge_id}"]
    seen: set[tuple[int, int, str]] = set()
    for item in evidence:
        if not isinstance(item, dict):
            errors.append(f"Evidence span is not an object: {edge_id}")
            continue
        start = item.get("start")
        end = item.get("end")
        mention_id = item.get("mention_id")
        if (
            item.get("source_doc_id") != source_doc_id
            or not isinstance(start, int)
            or not isinstance(end, int)
            or start < 0
            or end <= start
            or end > len(raw)
            or not isinstance(mention_id, str)
        ):
            errors.append(f"Evidence span contract violation: {edge_id}")
            continue
        actual = raw[start:end]
        if item.get("text") != actual:
            errors.append(f"Evidence text differs from raw span: {edge_id}")
        if item.get("text_sha256") != hashlib.sha256(actual.encode()).hexdigest():
            errors.append(f"Evidence text hash mismatch: {edge_id}")
        expected_mention = _mention_id(doc_name, start, end)
        if mention_id != expected_mention:
            errors.append(f"Evidence mention ID is not span-stable: {edge_id}")
        key = (start, end, mention_id)
        if key in seen:
            errors.append(f"Duplicate evidence span inside edge: {edge_id}")
        seen.add(key)
    return errors


def _hierarchy_hash_errors(run: dict[str, Any]) -> list[str]:
    hierarchy_input = run.get("hierarchy_input", {})
    declared = hierarchy_input.get("file_sha256", {})
    paths = {
        "nodes": HIERARCHY_DIR / "nodes.base.jsonl",
        "edges": HIERARCHY_DIR / "edges.hierarchy.jsonl",
        "components": HIERARCHY_DIR / "components.jsonl",
    }
    errors: list[str] = []
    for key, path in paths.items():
        if not path.exists() or sha256_file(path) != declared.get(key):
            errors.append(f"Phase 1 hierarchy hash changed during Phase 2: {key}")
    hierarchy_run = _read_required_object(HIERARCHY_DIR / "hierarchy_run.json")
    if hierarchy_run.get("deterministic_output_hash") != hierarchy_input.get(
        "deterministic_output_hash"
    ):
        errors.append("Phase 1 deterministic hierarchy hash changed during Phase 2")
    return errors


def _evaluate_gold(
    *,
    relation_edges: list[dict[str, Any]],
    concepts: list[dict[str, Any]],
    gold: list[dict[str, Any]],
    manifest: dict[str, Any],
    selected_docs: set[str],
    split: Split,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    manifest_by_doc = {row["doc_name"]: row for row in manifest["documents"]}
    predicted_edges = {
        edge["id"]: edge
        for edge in relation_edges
        if edge["source_doc_id"].split(":", 1)[1] in selected_docs
    }
    gold_edges = {
        row["id"]: row
        for row in gold
        if row["record_type"] == "edge" and row["doc_name"] in selected_docs
    }
    predicted_concepts_all = {row["id"]: row for row in concepts}
    relevant_concept_ids = {
        edge["to_id"] for edge in predicted_edges.values() if edge["type"] == "DINH_NGHIA"
    }
    predicted_concepts = {
        concept_id: predicted_concepts_all[concept_id]
        for concept_id in relevant_concept_ids
        if concept_id in predicted_concepts_all
    }
    gold_concepts = {
        row["id"]: row
        for row in gold
        if row["record_type"] == "concept" and row["doc_name"] in selected_docs
    }
    mismatches: list[dict[str, Any]] = []
    by_relation: dict[str, Any] = {}
    for relation_type in RELATION_TYPES:
        predicted = {
            edge_id for edge_id, edge in predicted_edges.items() if edge["type"] == relation_type
        }
        expected = {
            edge_id for edge_id, edge in gold_edges.items() if edge["type"] == relation_type
        }
        true_positive = predicted & expected
        false_positive = predicted - expected
        false_negative = expected - predicted
        for edge_id in sorted(false_positive):
            edge = predicted_edges[edge_id]
            mismatches.append(
                _mismatch(
                    split=split,
                    doc_name=edge["source_doc_id"].split(":", 1)[1],
                    record_type="edge",
                    relation_type=relation_type,
                    mismatch="false_positive",
                    row=edge,
                )
            )
        for edge_id in sorted(false_negative):
            edge = gold_edges[edge_id]
            mismatches.append(
                _mismatch(
                    split=split,
                    doc_name=edge["doc_name"],
                    record_type="edge",
                    relation_type=relation_type,
                    mismatch="false_negative",
                    row=edge,
                )
            )
        precision = _safe_ratio(len(true_positive), len(predicted))
        recall = _safe_ratio(len(true_positive), len(expected))
        by_relation[relation_type] = {
            "true_positive": len(true_positive),
            "false_positive": len(false_positive),
            "false_negative": len(false_negative),
            "predicted_positive": len(predicted),
            "gold_positive": len(expected),
            "precision": precision,
            "recall": recall,
            "f1": _f1(precision, recall),
        }

    missing_concepts = set(gold_concepts) - set(predicted_concepts)
    extra_concepts = set(predicted_concepts) - set(gold_concepts)
    for concept_id in sorted(missing_concepts):
        row = gold_concepts[concept_id]
        mismatches.append(
            _mismatch(
                split=split,
                doc_name=row["doc_name"],
                record_type="concept",
                relation_type="DINH_NGHIA",
                mismatch="missing_concept",
                row=row,
            )
        )
    for concept_id in sorted(extra_concepts):
        row = predicted_concepts[concept_id]
        source_docs = row.get("source_doc_ids", [])
        doc_name = source_docs[0].split(":", 1)[1] if source_docs else ""
        mismatches.append(
            _mismatch(
                split=split,
                doc_name=doc_name,
                record_type="concept",
                relation_type="DINH_NGHIA",
                mismatch="extra_concept",
                row=row,
            )
        )

    domains: dict[str, Any] = {}
    for domain in ("lao_dong", "giao_thong", "dat_dai"):
        domain_docs = {
            doc_name for doc_name in selected_docs if manifest_by_doc[doc_name]["domain"] == domain
        }
        relation_values: dict[str, Any] = {}
        for relation_type in RELATION_TYPES:
            predicted = {
                edge_id
                for edge_id, edge in predicted_edges.items()
                if edge["type"] == relation_type
                and edge["source_doc_id"].split(":", 1)[1] in domain_docs
            }
            expected = {
                edge_id
                for edge_id, edge in gold_edges.items()
                if edge["type"] == relation_type and edge["doc_name"] in domain_docs
            }
            tp = len(predicted & expected)
            precision = _safe_ratio(tp, len(predicted))
            recall = _safe_ratio(tp, len(expected))
            relation_values[relation_type] = {
                "gold_positive": len(expected),
                "predicted_positive": len(predicted),
                "precision": precision,
                "recall": recall,
                "f1": _f1(precision, recall),
                "power_status": ("POWERED" if len(expected) >= 20 else "INCONCLUSIVE"),
            }
        domains[domain] = relation_values

    total_predicted = len(predicted_edges)
    total_gold = len(gold_edges)
    total_tp = len(set(predicted_edges) & set(gold_edges))
    precision = _safe_ratio(total_tp, total_predicted)
    recall = _safe_ratio(total_tp, total_gold)
    return mismatches, {
        "mode": "codex_assisted_frozen_regression",
        "independent": False,
        "selected_document_count": len(selected_docs),
        "gold_edge_count": total_gold,
        "predicted_edge_count": total_predicted,
        "overall": {
            "precision": precision,
            "recall": recall,
            "f1": _f1(precision, recall),
        },
        "by_relation": by_relation,
        "by_domain": domains,
        "concepts": {
            "gold": len(gold_concepts),
            "predicted": len(predicted_concepts),
            "missing": len(missing_concepts),
            "extra": len(extra_concepts),
        },
    }


def _review_power_stats(
    candidates: list[dict[str, Any]],
    review_rows: list[dict[str, str]],
) -> dict[str, Any]:
    candidates_by_type = Counter(row["proposed_type"] for row in candidates)
    auto_by_type = Counter(
        row["proposed_type"]
        for row in candidates
        if row.get("promotion_status") in {"auto_accepted", "review_approved"}
    )
    reviewed_positive = Counter()
    reviewed_negative = Counter()
    reviewed_documents: dict[str, set[str]] = defaultdict(set)
    probability_count = 0
    for row in review_rows:
        relation_type = row.get("proposed_type", "")
        status = row.get("review_status", "")
        if row.get("sample_kind") == "probability_sentence":
            if status == "rejected":
                probability_count += 1
            continue
        if status == "approved":
            reviewed_positive[relation_type] += 1
        elif status == "rejected":
            reviewed_negative[relation_type] += 1
        if status in {"approved", "rejected"}:
            reviewed_documents[relation_type].add(row.get("source_doc_name", ""))
    return {
        relation_type: {
            "candidate_pool": candidates_by_type[relation_type],
            "materializable_candidates": auto_by_type[relation_type],
            "reviewed_positive": reviewed_positive[relation_type],
            "reviewed_negative": reviewed_negative[relation_type],
            "reviewed_document_count": len(reviewed_documents[relation_type]),
        }
        for relation_type in RELATION_TYPES
    } | {
        "dan_chieu_probability_sentences_reviewed": probability_count,
    }


def _threshold_errors(
    config: RelationConfig,
    evaluation: dict[str, Any],
    review_stats: dict[str, Any],
) -> tuple[list[str], dict[str, Any]]:
    errors: list[str] = []
    statuses: dict[str, Any] = {}
    for relation_type in RELATION_TYPES:
        metrics = evaluation["by_relation"][relation_type]
        reviewed = review_stats[relation_type]
        enough_positive = metrics["gold_positive"] >= config.thresholds.minimum_positive_power
        functional_available = reviewed["materializable_candidates"]
        functional_reviewed = reviewed["reviewed_positive"]
        functional_required = min(
            config.thresholds.minimum_functional_positive,
            functional_available,
        )
        functional_ok = functional_reviewed >= functional_required
        if not functional_ok:
            errors.append(
                f"{relation_type}: reviewed functional positives "
                f"{functional_reviewed} < required {functional_required}"
            )
        if not enough_positive:
            statuses[relation_type] = {
                "status": "INCONCLUSIVE",
                "reason": (
                    f"gold positives {metrics['gold_positive']} < "
                    f"{config.thresholds.minimum_positive_power}"
                ),
                "functional_path": "PASS" if functional_ok else "FAIL",
            }
            continue
        precision_threshold = (
            config.thresholds.dan_chieu_precision
            if relation_type == "DAN_CHIEU"
            else config.thresholds.keyword_precision
        )
        recall_threshold = (
            config.thresholds.dan_chieu_recall
            if relation_type == "DAN_CHIEU"
            else config.thresholds.keyword_recall
        )
        relation_errors: list[str] = []
        if metrics["precision"] < precision_threshold:
            relation_errors.append(
                f"precision {metrics['precision']:.4f} < {precision_threshold:.4f}"
            )
        if metrics["recall"] < recall_threshold:
            relation_errors.append(f"recall {metrics['recall']:.4f} < {recall_threshold:.4f}")
        if relation_errors:
            errors.append(f"{relation_type}: " + ", ".join(relation_errors))
            status = "FAIL"
        else:
            status = "TECHNICAL_PASS"
        statuses[relation_type] = {
            "status": status,
            "power": "POWERED",
            "precision_threshold": precision_threshold,
            "recall_threshold": recall_threshold,
            "functional_path": "PASS" if functional_ok else "FAIL",
        }
    return errors, statuses


def _load_and_verify_gold() -> tuple[dict[str, Any], list[dict[str, Any]]]:
    if not RELATION_GOLD_MANIFEST_PATH.exists() or not RELATION_GOLD_PATH.exists():
        raise RelationValidationError(
            "Relation gold is not frozen; run 06_validate_relations.py "
            "--split all --freeze-gold once after reviewed full build"
        )
    manifest = _read_required_object(RELATION_GOLD_MANIFEST_PATH)
    gold = _read_required_jsonl(RELATION_GOLD_PATH)
    if manifest.get("gold_sha256") != sha256_file(RELATION_GOLD_PATH):
        raise RelationValidationError("relations_gold.jsonl hash differs from its frozen manifest")
    if manifest.get("gold_record_count") != len(gold):
        raise RelationValidationError("relations_gold.jsonl count differs from its frozen manifest")
    documents = manifest.get("documents", [])
    if manifest.get("documents_sha256") != canonical_json_hash(documents):
        raise RelationValidationError("Relation gold document manifest hash mismatch")
    if manifest.get("independent_accuracy_evaluation") is not False:
        raise RelationValidationError(
            "Current Phase 2 gold must explicitly disclose non-independent review"
        )
    known_docs = {row["doc_name"] for row in documents}
    for row in gold:
        if row.get("record_type") not in {"edge", "concept"}:
            raise RelationValidationError(
                f"Unsupported relation gold record_type: {row.get('record_type')}"
            )
        if row.get("doc_name") not in known_docs:
            raise RelationValidationError(
                f"Relation gold row is outside frozen manifest: {row.get('id')}"
            )
    return manifest, gold


def _selected_documents(
    manifest: dict[str, Any],
    split: Split,
) -> set[str]:
    return {
        row["doc_name"] for row in manifest["documents"] if split == "all" or row["split"] == split
    }


def _expected_edge_id(edge: dict[str, Any]) -> str:
    semantic_material = (
        edge["type"],
        edge["from_id"],
        edge["to_id"],
        edge["source_doc_id"],
        edge["pham_vi"],
    )
    digest = hashlib.sha256(
        "\x1f".join(str(value) for value in semantic_material).encode("utf-8")
    ).hexdigest()[:24]
    return f"relation:{str(edge['type']).lower()}:{digest}"


def _mention_id(doc_name: str, start: int, end: int) -> str:
    digest = hashlib.sha256(f"{doc_name}\x1f{start}\x1f{end}".encode()).hexdigest()
    return f"mention:{doc_name}:{digest[:20]}"


def _mismatch(
    *,
    split: Split,
    doc_name: str,
    record_type: str,
    relation_type: str,
    mismatch: str,
    row: dict[str, Any],
) -> dict[str, Any]:
    return {
        "split": split,
        "doc_name": doc_name,
        "record_type": record_type,
        "relation_type": relation_type,
        "mismatch": mismatch,
        "id": row.get("id", ""),
        "from_id": row.get("from_id", ""),
        "to_id": row.get("to_id", ""),
    }


def _update_run_with_validation(
    run: dict[str, Any],
    metrics: dict[str, Any],
) -> None:
    run["validation"] = {
        "status": metrics["status"],
        "split": metrics["split"],
        "validated_at": metrics["generated_at"],
        "integrity_status": metrics["integrity"]["status"],
        "relation_statuses": metrics["relation_statuses"],
        "independent_accuracy_evaluation": False,
        "metrics_path": str(RELATION_DIR / "relation_metrics.json"),
    }
    if metrics["split"] == "all":
        run["status"] = metrics["status"]
    write_json(RELATION_DIR / "relation_run.json", run)


def _write_phase2_validation_report(metrics: dict[str, Any]) -> None:
    lines = [
        "# Phase 2 validation report",
        "",
        f"- Generated: `{metrics['generated_at']}`",
        f"- Split: `{metrics['split']}`",
        f"- Status: `{metrics['status']}`",
        f"- Integrity: `{metrics['integrity']['status']}`",
        "- Independent legal accuracy evaluation: `false`",
        "",
        "## Relation status",
        "",
    ]
    for relation_type in RELATION_TYPES:
        status = metrics["relation_statuses"][relation_type]
        relation_metrics = metrics["evaluation"]["by_relation"][relation_type]
        lines.append(
            f"- `{relation_type}`: `{status['status']}`; "
            f"gold positives `{relation_metrics['gold_positive']}`; "
            f"P `{relation_metrics['precision']:.4f}`; "
            f"R `{relation_metrics['recall']:.4f}`"
        )
    lines.extend(
        [
            "",
            "These scores measure repeatability against Codex-assisted frozen gold. "
            "They do not claim independent legal accuracy.",
            "",
        ]
    )
    if metrics["gate_errors"]:
        lines.extend(
            [
                "## Gate errors",
                "",
                *[f"- {error}" for error in metrics["gate_errors"]],
                "",
            ]
        )
    write_text(RELATION_DIR / "phase2_validation_report.md", "\n".join(lines))


def _read_review_csv(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        raise RelationValidationError(f"Required review CSV does not exist: {path}")
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def _read_required_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        raise RelationValidationError(f"Required JSONL does not exist: {path}")
    rows: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, start=1):
            if not line.strip():
                continue
            try:
                value = json.loads(line)
            except json.JSONDecodeError as error:
                raise RelationValidationError(
                    f"{path}:{line_number}: invalid JSON: {error}"
                ) from error
            if not isinstance(value, dict):
                raise RelationValidationError(f"{path}:{line_number}: expected an object")
            rows.append(value)
    return rows


def _read_required_object(path: Path) -> dict[str, Any]:
    if not path.exists():
        raise RelationValidationError(f"Required JSON does not exist: {path}")
    value = load_json(path)
    if not isinstance(value, dict):
        raise RelationValidationError(f"Expected an object in {path}")
    return value


def _safe_ratio(numerator: int, denominator: int) -> float:
    return numerator / denominator if denominator else 1.0


def _f1(precision: float, recall: float) -> float:
    return 2 * precision * recall / (precision + recall) if precision + recall else 0.0


def _deduplicate(values: list[str]) -> list[str]:
    return list(dict.fromkeys(values))
