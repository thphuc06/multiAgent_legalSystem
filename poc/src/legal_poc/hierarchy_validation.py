"""NetworkX integrity checks and Codex-assisted gold evaluation for Phase 1."""

from __future__ import annotations

import json
import re
from collections import Counter
from pathlib import Path
from typing import Any, Literal

import networkx as nx

from legal_poc.errors import HierarchyValidationError
from legal_poc.hierarchy import _read_jsonl
from legal_poc.io_utils import (
    load_json,
    sha256_file,
    utc_now_iso,
    write_csv,
    write_json,
    write_text,
)
from legal_poc.models import HierarchyConfig
from legal_poc.paths import (
    HIERARCHY_CONFIG_PATH,
    HIERARCHY_DIR,
    HIERARCHY_GOLD_MANIFEST_PATH,
    HIERARCHY_GOLD_PATH,
    REPORT_DIR,
)

NODE_TYPES = ("VanBan", "Dieu", "Khoan", "Diem")
EVALUATED_NODE_TYPES = ("Dieu", "Khoan", "Diem")


def validate_hierarchy(
    config: HierarchyConfig,
    *,
    split: Literal["dev", "test", "all"],
    raise_on_failure: bool = True,
) -> dict[str, Any]:
    nodes = _read_required_jsonl(HIERARCHY_DIR / "nodes.base.jsonl")
    edges = _read_required_jsonl(HIERARCHY_DIR / "edges.hierarchy.jsonl")
    components = _read_required_jsonl(HIERARCHY_DIR / "components.jsonl")
    embedded = _read_required_jsonl(HIERARCHY_DIR / "embedded_provision_candidates.jsonl")
    statuses = _read_required_jsonl(HIERARCHY_DIR / "document_statuses.jsonl")
    run = _read_required_object(HIERARCHY_DIR / "hierarchy_run.json")
    gold, gold_manifest = _load_and_verify_gold(config)

    integrity_errors, integrity_metrics = _validate_graph_integrity(
        nodes=nodes,
        edges=edges,
        components=components,
        embedded=embedded,
        statuses=statuses,
    )
    evaluation, mismatch_rows = _evaluate_gold(
        nodes=nodes,
        edges=edges,
        components=components,
        statuses=statuses,
        gold=gold,
        split=split,
    )
    gate_errors = list(integrity_errors)
    gate_errors.extend(_threshold_errors(config, evaluation))

    if split == "all":
        if run.get("stage") != "full":
            gate_errors.append("all-split validation requires a full parse run")
        if len(statuses) != config.expected_document_count:
            gate_errors.append(
                f"expected {config.expected_document_count} terminal document statuses; "
                f"found {len(statuses)}"
            )
        if not run.get("offline_rerun", {}).get("content_hash_match"):
            gate_errors.append("offline deterministic rerun has not produced a matching hash")
        gate_errors.extend(_core_document_errors(nodes))

    status = "TECHNICAL_PASS" if not gate_errors else "FAIL"
    metrics = {
        "schema_version": "1.0",
        "generated_at": utc_now_iso(),
        "status": status,
        "maximum_claim": "TECHNICAL_PASS",
        "split": split,
        "rule_version": config.rule_version,
        "gold": {
            "manifest_hash": gold_manifest["manifest_hash"],
            "gold_sha256": gold_manifest["gold_sha256"],
            "review_method": gold_manifest["review_method"],
            "independent_legal_signoff": False,
            "document_count": evaluation["document_count"],
        },
        "integrity": integrity_metrics,
        "evaluation": evaluation,
        "gate_errors": gate_errors,
        "limitations": [
            "The 30-document gold was frozen through Codex-assisted review.",
            "The reported metrics are technical diagnostics, not independent legal accuracy.",
            "No business, temporal, embedding, Qwen, or Neo4j relation is evaluated here.",
        ],
    }
    write_json(HIERARCHY_DIR / "parse_metrics.json", metrics)
    write_csv(
        HIERARCHY_DIR / "parse_mismatches.csv",
        mismatch_rows,
        [
            "split",
            "doc_name",
            "node_type",
            "id",
            "mismatch_type",
            "expected",
            "actual",
        ],
    )
    _update_run_with_validation(run, metrics)
    _write_phase1_validation_report(metrics)
    if gate_errors and raise_on_failure:
        raise HierarchyValidationError("; ".join(gate_errors))
    return metrics


def _validate_graph_integrity(
    *,
    nodes: list[dict[str, Any]],
    edges: list[dict[str, Any]],
    components: list[dict[str, Any]],
    embedded: list[dict[str, Any]],
    statuses: list[dict[str, Any]],
) -> tuple[list[str], dict[str, Any]]:
    errors: list[str] = []
    node_ids = [node.get("id") for node in nodes]
    duplicate_node_ids = sorted(
        node_id for node_id, count in Counter(node_ids).items() if count > 1
    )
    if duplicate_node_ids:
        errors.append(f"duplicate node IDs: {duplicate_node_ids[:5]}")
    nodes_by_id = {str(node["id"]): node for node in nodes if isinstance(node.get("id"), str)}
    if len(nodes_by_id) != len(nodes):
        errors.append("one or more nodes have a missing/non-string ID")

    graph = nx.MultiDiGraph()
    for node in nodes:
        graph.add_node(node["id"], **node)
        errors.extend(_node_contract_errors(node))
    edge_ids: list[str] = []
    for edge in edges:
        edge_ids.append(str(edge.get("id")))
        if edge.get("type") != "THUOC":
            errors.append(f"non-THUOC edge found: {edge.get('id')}")
        child = edge.get("from_id")
        parent = edge.get("to_id")
        if child not in nodes_by_id or parent not in nodes_by_id:
            errors.append(f"orphan edge: {edge.get('id')}")
            continue
        graph.add_edge(child, parent, key=edge.get("id"), **edge)
        errors.extend(_parent_type_errors(nodes_by_id[child], nodes_by_id[parent]))
        child_node = nodes_by_id[child]
        parent_node = nodes_by_id[parent]
        if not (
            int(parent_node["char_start"])
            <= int(child_node["char_start"])
            < int(child_node["char_end"])
            <= int(parent_node["char_end"])
        ):
            errors.append(f"child span lies outside parent: {child} -> {parent}")
    duplicate_edge_ids = sorted(
        edge_id for edge_id, count in Counter(edge_ids).items() if count > 1
    )
    if duplicate_edge_ids:
        errors.append(f"duplicate edge IDs: {duplicate_edge_ids[:5]}")
    if not nx.is_directed_acyclic_graph(graph):
        errors.append("hierarchy graph contains a cycle")

    multiple_parent_nodes: list[str] = []
    orphan_nodes: list[str] = []
    for node_id, node in nodes_by_id.items():
        parent_count = graph.out_degree(node_id)
        if node["node_type"] == "VanBan":
            if parent_count:
                errors.append(f"VanBan has a parent: {node_id}")
        elif parent_count == 0:
            orphan_nodes.append(node_id)
        elif parent_count > 1:
            multiple_parent_nodes.append(node_id)
        expected_owner = node["node_type"] == "Khoan" or (
            node["node_type"] == "Dieu"
            and not any(
                nodes_by_id[child]["node_type"] == "Khoan" for child in graph.predecessors(node_id)
            )
        )
        if node.get("version_owner") is not expected_owner:
            errors.append(f"invalid version_owner assignment: {node_id}")
    if orphan_nodes:
        errors.append(f"non-root orphan nodes: {orphan_nodes[:5]}")
    if multiple_parent_nodes:
        errors.append(f"nodes with multiple parents: {multiple_parent_nodes[:5]}")

    status_ids = [str(row.get("doc_name")) for row in statuses]
    if len(status_ids) != len(set(status_ids)):
        errors.append("duplicate document statuses")
    van_ban_ids = {str(node["doc_name"]) for node in nodes if node["node_type"] == "VanBan"}
    if set(status_ids) != van_ban_ids:
        errors.append("document status set differs from VanBan set")
    valid_statuses = {"parsed", "unstructured_no_article"}
    invalid_statuses = sorted(
        {
            str(row.get("hierarchy_status"))
            for row in statuses
            if row.get("hierarchy_status") not in valid_statuses
        }
    )
    if invalid_statuses:
        errors.append(f"invalid hierarchy statuses: {invalid_statuses}")

    component_keys = {(str(row["doc_name"]), str(row["component_key"])) for row in components}
    for node in nodes:
        if (
            node["node_type"] != "VanBan"
            and (
                str(node["doc_name"]),
                str(node["component_key"]),
            )
            not in component_keys
        ):
            errors.append(f"node references a missing component: {node['id']}")
    errors.extend(_component_contract_errors(components, nodes_by_id))
    promoted_embedded = _promoted_embedded_articles(nodes, embedded)
    if promoted_embedded:
        errors.append(f"embedded Article candidates promoted top-level: {promoted_embedded[:5]}")

    metrics = {
        "status": "PASS" if not errors else "FAIL",
        "node_count": len(nodes),
        "node_counts": dict(sorted(Counter(node["node_type"] for node in nodes).items())),
        "edge_count": len(edges),
        "component_count": len(components),
        "document_status_count": len(statuses),
        "duplicate_node_id_count": len(duplicate_node_ids),
        "duplicate_edge_id_count": len(duplicate_edge_ids),
        "orphan_count": len(orphan_nodes),
        "multiple_parent_count": len(multiple_parent_nodes),
        "cycle_count": 0 if nx.is_directed_acyclic_graph(graph) else 1,
        "non_thuoc_edge_count": sum(edge.get("type") != "THUOC" for edge in edges),
        "embedded_promoted_count": len(promoted_embedded),
    }
    return _deduplicate(errors), metrics


def _node_contract_errors(node: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    node_id = str(node.get("id"))
    node_type = node.get("node_type")
    if node_type not in NODE_TYPES:
        return [f"invalid node type: {node_type} ({node_id})"]
    start = node.get("char_start")
    end = node.get("char_end")
    raw_text = node.get("raw_text")
    if not isinstance(start, int) or not isinstance(end, int) or start < 0 or end <= start:
        errors.append(f"invalid char span: {node_id}")
    elif not isinstance(raw_text, str) or len(raw_text) != end - start:
        errors.append(f"raw_text length differs from char span: {node_id}")
    expected_id = _expected_node_id(node)
    if expected_id is None:
        errors.append(f"malformed node ID: {node_id}")
    elif node_id != expected_id:
        errors.append(f"non-canonical node ID: {node_id}")
    if node_type != "VanBan":
        marker_start = node.get("marker_start")
        marker_end = node.get("marker_end")
        if (
            not isinstance(marker_start, int)
            or not isinstance(marker_end, int)
            or marker_start != start
            or not start < marker_end <= end
        ):
            errors.append(f"invalid marker span: {node_id}")
    if (
        node_type == "Dieu"
        and node.get("tieu_de") is not None
        and not isinstance(node.get("tieu_de"), str)
    ):
        errors.append(f"invalid Dieu title: {node_id}")
    return errors


def _expected_node_id(node: dict[str, Any]) -> str | None:
    node_type = node.get("node_type")
    doc_name = node.get("doc_name")
    component = node.get("component_key")
    identifier = node.get("so")
    node_id = str(node.get("id"))
    if node_type == "VanBan":
        return f"van_ban:{doc_name}"
    if node_type == "Dieu":
        return f"dieu:{doc_name}:{component}:{identifier}"
    if node_type == "Khoan":
        match = re.fullmatch(r"khoan:(dieu:.+):([^:]+)", node_id)
        return node_id if match and match.group(2) == str(identifier) else None
    if node_type == "Diem":
        match = re.fullmatch(r"diem:(khoan:dieu:.+):([^:]+)", node_id)
        return node_id if match and match.group(2) == str(identifier) else None
    return None


def _parent_type_errors(
    child: dict[str, Any],
    parent: dict[str, Any],
) -> list[str]:
    expected_parent = {
        "Dieu": "VanBan",
        "Khoan": "Dieu",
        "Diem": "Khoan",
    }.get(child["node_type"])
    if expected_parent != parent["node_type"]:
        return [
            f"invalid parent type: {child['id']} -> {parent['id']} (expected {expected_parent})"
        ]
    if child["doc_name"] != parent["doc_name"]:
        return [f"cross-document hierarchy edge: {child['id']} -> {parent['id']}"]
    return []


def _component_contract_errors(
    components: list[dict[str, Any]],
    nodes_by_id: dict[str, dict[str, Any]],
) -> list[str]:
    errors: list[str] = []
    by_doc: dict[str, list[dict[str, Any]]] = {}
    for component in components:
        by_doc.setdefault(str(component["doc_name"]), []).append(component)
    for doc_name, rows in by_doc.items():
        ordered = sorted(rows, key=lambda row: int(row["start"]))
        van_ban = nodes_by_id.get(f"van_ban:{doc_name}")
        if van_ban is None:
            continue
        if not ordered or int(ordered[0]["start"]) != 0:
            errors.append(f"components do not start at zero: {doc_name}")
            continue
        if int(ordered[-1]["end"]) != int(van_ban["char_end"]):
            errors.append(f"components do not cover document end: {doc_name}")
        for index, component in enumerate(ordered):
            if int(component["end"]) <= int(component["start"]):
                errors.append(f"invalid component span: {doc_name}/{component['component_key']}")
            if index and int(ordered[index - 1]["end"]) != int(component["start"]):
                errors.append(f"component gap or overlap: {doc_name}")
            expected_key = "main" if index == 0 else f"attached_{index:02d}"
            if component["component_key"] != expected_key:
                errors.append(
                    f"non-canonical component key: {doc_name}/{component['component_key']}"
                )
    return errors


def _promoted_embedded_articles(
    nodes: list[dict[str, Any]],
    embedded: list[dict[str, Any]],
) -> list[str]:
    article_positions = {
        (str(node["doc_name"]), int(node["marker_start"]))
        for node in nodes
        if node["node_type"] == "Dieu"
    }
    return [
        str(row["candidate_id"])
        for row in embedded
        if (str(row["doc_name"]), int(row["start"])) in article_positions
    ]


def _evaluate_gold(
    *,
    nodes: list[dict[str, Any]],
    edges: list[dict[str, Any]],
    components: list[dict[str, Any]],
    statuses: list[dict[str, Any]],
    gold: list[dict[str, Any]],
    split: str,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    gold_rows = [row for row in gold if split == "all" or row.get("split") == split]
    gold_docs = {str(row["doc_name"]) for row in gold_rows if row["record_type"] == "document"}
    parent_by_child = {
        str(edge["from_id"]): str(edge["to_id"]) for edge in edges if edge.get("type") == "THUOC"
    }
    predicted_nodes = {
        str(node["id"]): node
        for node in nodes
        if str(node["doc_name"]) in gold_docs and node["node_type"] in EVALUATED_NODE_TYPES
    }
    gold_nodes = {str(row["id"]): row for row in gold_rows if row["record_type"] == "node"}
    mismatch_rows: list[dict[str, Any]] = []
    kind_metrics: dict[str, dict[str, Any]] = {}

    for kind in EVALUATED_NODE_TYPES:
        predicted_ids = {
            node_id for node_id, node in predicted_nodes.items() if node["node_type"] == kind
        }
        gold_ids = {node_id for node_id, node in gold_nodes.items() if node["node_type"] == kind}
        true_positive = predicted_ids & gold_ids
        precision = _safe_ratio(len(true_positive), len(predicted_ids))
        recall = _safe_ratio(len(true_positive), len(gold_ids))
        f1 = _f1(precision, recall)
        kind_metrics[kind] = {
            "true_positive": len(true_positive),
            "predicted": len(predicted_ids),
            "expected": len(gold_ids),
            "precision": precision,
            "recall": recall,
            "f1": f1,
        }
        for node_id in sorted(predicted_ids - gold_ids):
            node = predicted_nodes[node_id]
            mismatch_rows.append(_mismatch(split, node, "false_positive", "", node_id))
        for node_id in sorted(gold_ids - predicted_ids):
            node = gold_nodes[node_id]
            mismatch_rows.append(_mismatch(split, node, "false_negative", node_id, ""))

    matched_ids = set(predicted_nodes) & set(gold_nodes)
    exact_span = 0
    correct_parent = 0
    for node_id in sorted(matched_ids):
        predicted = predicted_nodes[node_id]
        expected = gold_nodes[node_id]
        predicted_span = (
            predicted.get("char_start"),
            predicted.get("char_end"),
            predicted.get("marker_start"),
            predicted.get("marker_end"),
        )
        expected_span = (
            expected.get("char_start"),
            expected.get("char_end"),
            expected.get("marker_start"),
            expected.get("marker_end"),
        )
        if predicted_span == expected_span:
            exact_span += 1
        else:
            mismatch_rows.append(
                _mismatch(
                    split,
                    expected,
                    "char_span",
                    json.dumps(expected_span),
                    json.dumps(predicted_span),
                )
            )
        actual_parent = parent_by_child.get(node_id)
        if actual_parent == expected.get("parent_id"):
            correct_parent += 1
        else:
            mismatch_rows.append(
                _mismatch(
                    split,
                    expected,
                    "parent",
                    str(expected.get("parent_id")),
                    str(actual_parent),
                )
            )
    span_denominator = max(len(predicted_nodes), len(gold_nodes))
    char_span_exactness = _safe_ratio(exact_span, span_denominator)
    parent_accuracy = _safe_ratio(correct_parent, len(matched_ids))

    predicted_component_set = {
        (
            str(row["doc_name"]),
            str(row["component_key"]),
            int(row["start"]),
            int(row["end"]),
            int(row["article_count"]),
        )
        for row in components
        if str(row["doc_name"]) in gold_docs
    }
    gold_component_set = {
        (
            str(row["doc_name"]),
            str(row["component_key"]),
            int(row["start"]),
            int(row["end"]),
            int(row["article_count"]),
        )
        for row in gold_rows
        if row["record_type"] == "component"
    }
    component_exact = predicted_component_set == gold_component_set
    status_by_doc = {
        str(row["doc_name"]): str(row["hierarchy_status"])
        for row in statuses
        if str(row["doc_name"]) in gold_docs
    }
    gold_status_by_doc = {
        str(row["doc_name"]): str(row["hierarchy_status"])
        for row in gold_rows
        if row["record_type"] == "document"
    }
    unstructured_exact = status_by_doc == gold_status_by_doc
    if not component_exact:
        mismatch_rows.append(
            {
                "split": split,
                "doc_name": "*",
                "node_type": "Component",
                "id": "*",
                "mismatch_type": "component_boundary",
                "expected": repr(sorted(gold_component_set - predicted_component_set)[:5]),
                "actual": repr(sorted(predicted_component_set - gold_component_set)[:5]),
            }
        )
    if not unstructured_exact:
        mismatch_rows.append(
            {
                "split": split,
                "doc_name": "*",
                "node_type": "VanBan",
                "id": "*",
                "mismatch_type": "unstructured_classification",
                "expected": repr(gold_status_by_doc),
                "actual": repr(status_by_doc),
            }
        )

    return {
        "document_count": len(gold_docs),
        "node_metrics": kind_metrics,
        "parent_accuracy": parent_accuracy,
        "char_span_exactness": char_span_exactness,
        "component_boundary_exact": component_exact,
        "unstructured_classification_exact": unstructured_exact,
    }, mismatch_rows


def _threshold_errors(
    config: HierarchyConfig,
    evaluation: dict[str, Any],
) -> list[str]:
    thresholds = config.thresholds
    metrics = evaluation["node_metrics"]
    errors: list[str] = []
    threshold_by_kind = {
        "Dieu": (
            thresholds.dieu_precision,
            thresholds.dieu_recall,
            thresholds.dieu_f1,
        ),
        "Khoan": (
            thresholds.khoan_precision,
            thresholds.khoan_recall,
            thresholds.khoan_f1,
        ),
        "Diem": (
            thresholds.diem_precision,
            thresholds.diem_recall,
            thresholds.diem_f1,
        ),
    }
    for kind, (precision_min, recall_min, f1_min) in threshold_by_kind.items():
        observed = metrics[kind]
        for name, minimum in (
            ("precision", precision_min),
            ("recall", recall_min),
            ("f1", f1_min),
        ):
            if observed[name] < minimum:
                errors.append(f"{kind} {name} {observed[name]:.6f} is below {minimum:.6f}")
    if evaluation["parent_accuracy"] < thresholds.parent_accuracy:
        errors.append(
            f"parent accuracy {evaluation['parent_accuracy']:.6f} is below "
            f"{thresholds.parent_accuracy:.6f}"
        )
    if evaluation["char_span_exactness"] < thresholds.char_span_exactness:
        errors.append(
            f"char-span exactness {evaluation['char_span_exactness']:.6f} is below "
            f"{thresholds.char_span_exactness:.6f}"
        )
    if not evaluation["component_boundary_exact"]:
        errors.append("component boundaries are not 100% exact on gold")
    if not evaluation["unstructured_classification_exact"]:
        errors.append("unstructured classification is not 100% exact on gold")
    return errors


def _core_document_errors(nodes: list[dict[str, Any]]) -> list[str]:
    report_path = REPORT_DIR / "curation_report.json"
    if not report_path.exists():
        return ["Phase 0 curation_report.json is missing; cannot verify core documents"]
    report = load_json(report_path)
    documents = report.get("core_resolution", {}).get("documents", [])
    required_documents = [document for document in documents if document.get("required")]
    core_ids = {str(document.get("resolved_doc_name")) for document in required_documents}
    if len(core_ids) != len(required_documents):
        return [
            f"Phase 0 core manifest resolves {len(core_ids)} documents "
            f"instead of {len(required_documents)} required core_documents.yaml entries"
        ]
    # Bulk anti-eviction locks (role legacy_frozen_2026_08_06) are not
    # curated anchor documents and are not expected to have an Article
    # structure (many are unstructured circulars/decisions); only the
    # deliberately-designated core anchors must have one.
    anchor_ids = {
        str(document.get("resolved_doc_name"))
        for document in required_documents
        if "legacy_frozen_2026_08_06" not in (document.get("roles") or [])
    }
    parsed_core = {
        str(node["doc_name"]) for node in nodes if node["node_type"] == "Dieu"
    } & anchor_ids
    missing = sorted(anchor_ids - parsed_core)
    return [f"core documents without parsed Articles: {missing}"] if missing else []


def _load_and_verify_gold(
    config: HierarchyConfig,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    if not HIERARCHY_GOLD_PATH.exists() or not HIERARCHY_GOLD_MANIFEST_PATH.exists():
        raise HierarchyValidationError(
            "Frozen hierarchy gold is missing; freeze the Codex-assisted 30-document set"
        )
    manifest = _read_required_object(HIERARCHY_GOLD_MANIFEST_PATH)
    if manifest.get("gold_sha256") != sha256_file(HIERARCHY_GOLD_PATH):
        raise HierarchyValidationError("hierarchy_gold.jsonl hash differs from manifest")
    if manifest.get("config_sha256") != sha256_file(HIERARCHY_CONFIG_PATH):
        raise HierarchyValidationError(
            "hierarchy_rules.yaml changed after gold freeze; review and refreeze required"
        )
    if manifest.get("document_count") != 30:
        raise HierarchyValidationError("gold manifest does not contain 30 documents")
    if manifest.get("independent_legal_signoff") is not False:
        raise HierarchyValidationError("gold manifest overstates independent sign-off")
    gold = _read_jsonl(HIERARCHY_GOLD_PATH)
    configured_ids = {document.doc_name for document in config.gold_documents}
    gold_ids = {str(row["doc_name"]) for row in gold if row.get("record_type") == "document"}
    if gold_ids != configured_ids:
        raise HierarchyValidationError("gold document IDs differ from hierarchy config")
    return gold, manifest


def _update_run_with_validation(
    run: dict[str, Any],
    metrics: dict[str, Any],
) -> None:
    run["validation"] = {
        "status": metrics["status"],
        "split": metrics["split"],
        "metrics_path": str(HIERARCHY_DIR / "parse_metrics.json"),
        "gold_manifest_hash": metrics["gold"]["manifest_hash"],
    }
    if metrics["split"] == "all":
        run["status"] = metrics["status"]
    write_json(HIERARCHY_DIR / "hierarchy_run.json", run)


def _write_phase1_validation_report(metrics: dict[str, Any]) -> None:
    evaluation = metrics["evaluation"]
    lines = [
        "# Phase 1 validation report",
        "",
        f"- Generated: `{metrics['generated_at']}`",
        f"- Status: `{metrics['status']}`",
        f"- Split: `{metrics['split']}`",
        f"- Gold documents: `{evaluation['document_count']}`",
        f"- Graph integrity: `{metrics['integrity']['status']}`",
        f"- Parent accuracy: `{evaluation['parent_accuracy']:.6f}`",
        f"- Char-span exactness: `{evaluation['char_span_exactness']:.6f}`",
        (f"- Component boundary exact: `{str(evaluation['component_boundary_exact']).lower()}`"),
        (
            "- Unstructured classification exact: "
            f"`{str(evaluation['unstructured_classification_exact']).lower()}`"
        ),
        "",
        "## Node metrics",
        "",
    ]
    for kind, values in evaluation["node_metrics"].items():
        lines.append(
            f"- {kind}: precision `{values['precision']:.6f}`, "
            f"recall `{values['recall']:.6f}`, F1 `{values['f1']:.6f}`"
        )
    lines.extend(["", "## Gate", ""])
    if metrics["gate_errors"]:
        lines.extend(f"- FAIL: {error}" for error in metrics["gate_errors"])
    else:
        lines.extend(
            [
                "- TECHNICAL_PASS: all Phase 1 thresholds and integrity gates passed.",
                "- The gold is Codex-assisted; this is not an independent legal-accuracy claim.",
            ]
        )
    lines.append("")
    write_text(HIERARCHY_DIR / "phase1_report.md", "\n".join(lines))


def _mismatch(
    split: str,
    row: dict[str, Any],
    mismatch_type: str,
    expected: str,
    actual: str,
) -> dict[str, Any]:
    return {
        "split": split,
        "doc_name": row.get("doc_name", ""),
        "node_type": row.get("node_type", ""),
        "id": row.get("id", ""),
        "mismatch_type": mismatch_type,
        "expected": expected,
        "actual": actual,
    }


def _safe_ratio(numerator: int, denominator: int) -> float:
    return numerator / denominator if denominator else 1.0


def _f1(precision: float, recall: float) -> float:
    return 2 * precision * recall / (precision + recall) if precision + recall else 0.0


def _deduplicate(values: list[str]) -> list[str]:
    return list(dict.fromkeys(values))


def _read_required_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        raise HierarchyValidationError(f"Required hierarchy output is missing: {path}")
    return _read_jsonl(path)


def _read_required_object(path: Path) -> dict[str, Any]:
    if not path.exists():
        raise HierarchyValidationError(f"Required hierarchy output is missing: {path}")
    value = load_json(path)
    if not isinstance(value, dict):
        raise HierarchyValidationError(f"Expected a JSON object: {path}")
    return value
