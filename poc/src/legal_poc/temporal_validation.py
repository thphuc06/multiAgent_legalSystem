"""NetworkX integrity and bounded-fixture validation for Phase 3."""

from __future__ import annotations

import csv
import hashlib
import json
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path
from typing import Any, Literal

import networkx as nx

from legal_poc.errors import TemporalValidationError
from legal_poc.io_utils import (
    load_json,
    sha256_file,
    utc_now_iso,
    write_csv,
    write_json,
    write_text,
)
from legal_poc.models import RelationContexts, TemporalExpected, TemporalRules
from legal_poc.paths import (
    HIERARCHY_DIR,
    PROJECT_ROOT,
    RELATION_DIR,
    RELATION_GOLD_MANIFEST_PATH,
    TEMPORAL_DIR,
    TEMPORAL_GOLD_MANIFEST_PATH,
    TEMPORAL_SOURCE_CACHE_DIR,
    TEMPORAL_SOURCES_PATH,
)
from legal_poc.temporal import EDGE_ORDER, evaluate_query

Split = Literal["dev", "test", "all"]
NODE_TYPES = {"VanBan", "Dieu", "Khoan", "Diem", "KhaiNiem", "PhienBan"}
RELATION_TYPES = set(EDGE_ORDER)


def validate_temporal(
    rules: TemporalRules,
    expected: TemporalExpected,
    contexts: RelationContexts,
    *,
    split: Split,
    raise_on_failure: bool = True,
) -> dict[str, Any]:
    """Validate all structural gates and the selected sealed fixture split."""

    run = _required_object(TEMPORAL_DIR / "temporal_run.json")
    if run.get("stage") != "full":
        raise TemporalValidationError("Temporal validation requires a full build")
    if run.get("rule_version") != rules.rule_version:
        raise TemporalValidationError("Temporal run rule version differs from config")
    nodes = _read_jsonl(TEMPORAL_DIR / "nodes.temporal.jsonl")
    edges = _read_jsonl(TEMPORAL_DIR / "edges.temporal.jsonl")
    versions = _read_jsonl(TEMPORAL_DIR / "nodes.versions.jsonl")
    transitions = _read_jsonl(TEMPORAL_DIR / "edges.transitions.jsonl")
    support_nodes = _read_jsonl(TEMPORAL_DIR / "nodes.support.jsonl")
    source_manifest = _required_object(TEMPORAL_DIR / "official_source_manifest.json")

    errors, stats = _validate_integrity(
        rules=rules,
        run=run,
        nodes=nodes,
        edges=edges,
        versions=versions,
        transitions=transitions,
        support_nodes=support_nodes,
        source_manifest=source_manifest,
        contexts=contexts,
    )
    selected = [
        fixture
        for fixture in expected.fixtures
        if split == "all" or fixture.split == split
    ]
    fixture_rows: list[dict[str, Any]] = []
    mismatches: list[dict[str, Any]] = []
    for fixture in selected:
        actual = evaluate_query(fixture.query, versions, transitions, rules)
        matches = all(actual.get(key) == value for key, value in fixture.expected.items())
        fixture_rows.append(
            {
                "fixture_id": fixture.fixture_id,
                "pair": fixture.pair,
                "split": fixture.split,
                "status": "PASS" if matches else "FAIL",
                "expected": fixture.expected,
                "actual": actual,
            }
        )
        if not matches:
            mismatches.append(
                {
                    "fixture_id": fixture.fixture_id,
                    "pair": fixture.pair,
                    "split": fixture.split,
                    "expected": json.dumps(fixture.expected, ensure_ascii=False, sort_keys=True),
                    "actual": json.dumps(actual, ensure_ascii=False, sort_keys=True),
                }
            )
    fixture_pass = len(selected) - len(mismatches)
    if mismatches:
        errors.append(f"{len(mismatches)} temporal fixtures failed")
    if not run.get("offline_rerun", {}).get("content_hash_match"):
        errors.append("Full temporal build has not passed deterministic offline rerun")
    status = "FAIL" if errors else "TECHNICAL_PASS"
    metrics = {
        "schema_version": "1.0",
        "generated_at": utc_now_iso(),
        "status": status,
        "split": split,
        "claim": status,
        "independent_legal_signoff": False,
        "integrity": {
            "status": "PASS" if not errors else "FAIL",
            "errors": _dedupe(errors),
            **stats,
        },
        "fixtures": {
            "selected": len(selected),
            "passed": fixture_pass,
            "failed": len(mismatches),
            "by_pair": {
                pair: {
                    "selected": sum(row["pair"] == pair for row in fixture_rows),
                    "passed": sum(
                        row["pair"] == pair and row["status"] == "PASS"
                        for row in fixture_rows
                    ),
                }
                for pair in ("dat_dai", "giao_thong", "lao_dong")
            },
            "rows": fixture_rows,
        },
        "gate_errors": _dedupe(errors),
        "limitations": [
            (
                f"The {expected.minimum_fixture_count} minimum fixtures are "
                "Codex-assisted regression fixtures."
            ),
            "Queries outside temporal_coverage.json deliberately return OUT_OF_COVERAGE.",
            "LEGAL_REVIEWED_PASS requires an independent Vietnamese-law reviewer.",
        ],
    }
    write_json(TEMPORAL_DIR / "temporal_metrics.json", metrics)
    write_csv(
        TEMPORAL_DIR / "temporal_mismatches.csv",
        mismatches,
        ["fixture_id", "pair", "split", "expected", "actual"],
    )
    run["validation"] = {
        "status": status,
        "split": split,
        "metrics_path": str(TEMPORAL_DIR / "temporal_metrics.json"),
        "fixture_passed": fixture_pass,
        "fixture_selected": len(selected),
        "independent_legal_signoff": False,
    }
    run["status"] = status
    write_json(TEMPORAL_DIR / "temporal_run.json", run)
    _write_completion_report(metrics, run)
    if errors and raise_on_failure:
        raise TemporalValidationError("; ".join(_dedupe(errors)[:16]))
    return metrics


def _validate_integrity(
    *,
    rules: TemporalRules,
    run: dict[str, Any],
    nodes: list[dict[str, Any]],
    edges: list[dict[str, Any]],
    versions: list[dict[str, Any]],
    transitions: list[dict[str, Any]],
    support_nodes: list[dict[str, Any]],
    source_manifest: dict[str, Any],
    contexts: RelationContexts,
) -> tuple[list[str], dict[str, Any]]:
    errors: list[str] = []
    nodes_by_id: dict[str, dict[str, Any]] = {}
    for node in nodes:
        node_id = str(node.get("id") or "")
        if not node_id or node_id in nodes_by_id:
            errors.append(f"Missing or duplicate node ID: {node_id!r}")
        nodes_by_id[node_id] = node
    actual_node_types = {node.get("node_type") for node in nodes}
    if actual_node_types != NODE_TYPES:
        errors.append(f"Temporal graph node types differ from locked six: {actual_node_types}")
    if (
        sum(node.get("node_type") == "VanBan" for node in nodes)
        != rules.expected_total_documents
    ):
        errors.append("Temporal graph VanBan count differs from config")

    expected_support = {
        spec.doc_name: spec.article_numbers for spec in rules.support_documents
    }
    for doc_name, article_numbers in expected_support.items():
        actual = [
            str(node["so"])
            for node in support_nodes
            if node.get("doc_name") == doc_name and node.get("node_type") == "Dieu"
        ]
        if actual != article_numbers:
            errors.append(f"Support top-level article sequence mismatch: {doc_name}")
    base_node_ids = {
        row["id"] for row in _read_jsonl(HIERARCHY_DIR / "nodes.base.jsonl")
    }
    duplicate_overlay = base_node_ids & {row["id"] for row in support_nodes}
    if duplicate_overlay:
        errors.append(f"Support overlay duplicates base IDs: {sorted(duplicate_overlay)[:5]}")

    graph = nx.MultiDiGraph()
    for node in nodes:
        graph.add_node(node["id"], node_type=node["node_type"])
    edge_ids: set[str] = set()
    relation_counts: Counter[str] = Counter()
    thuoc_parents: Counter[str] = Counter()
    incoming_versions: Counter[str] = Counter()
    owner_versions: Counter[str] = Counter()
    for edge in edges:
        edge_id = str(edge.get("id") or "")
        relation = str(edge.get("type") or "")
        from_id = str(edge.get("from_id") or "")
        to_id = str(edge.get("to_id") or "")
        if not edge_id or edge_id in edge_ids:
            errors.append(f"Missing or duplicate edge ID: {edge_id!r}")
        edge_ids.add(edge_id)
        if relation not in RELATION_TYPES:
            errors.append(f"Unsupported temporal relation: {relation!r}")
        if from_id not in nodes_by_id or to_id not in nodes_by_id:
            errors.append(f"Dangling temporal edge: {edge_id}")
            continue
        from_type = nodes_by_id[from_id]["node_type"]
        to_type = nodes_by_id[to_id]["node_type"]
        if relation == "THUOC":
            thuoc_parents[from_id] += 1
        elif relation == "CO_PHIEN_BAN":
            if from_type not in {"Dieu", "Khoan"} or to_type != "PhienBan":
                errors.append(f"CO_PHIEN_BAN endpoint violation: {edge_id}")
            incoming_versions[to_id] += 1
            owner_versions[from_id] += 1
            if nodes_by_id[to_id].get("owner_id") != from_id:
                errors.append(f"CO_PHIEN_BAN owner mismatch: {edge_id}")
        elif relation == "CHUYEN_TIEP" and (
            from_type not in {"Dieu", "Khoan"}
            or to_type not in {"VanBan", "Dieu", "Khoan"}
        ):
            errors.append(f"CHUYEN_TIEP endpoint violation: {edge_id}")
        graph.add_edge(from_id, to_id, key=edge_id, relation_type=relation)
        relation_counts[relation] += 1
    if set(relation_counts) != RELATION_TYPES:
        errors.append(f"Temporal graph does not contain all nine relations: {relation_counts}")
    if any(count != 1 for count in thuoc_parents.values()):
        errors.append("Hierarchy node has multiple THUOC parents")
    hierarchy_graph = nx.DiGraph(
        (edge["from_id"], edge["to_id"]) for edge in edges if edge["type"] == "THUOC"
    )
    if not nx.is_directed_acyclic_graph(hierarchy_graph):
        errors.append("Hierarchy contains a cycle")

    version_ids = {version["id"] for version in versions}
    if version_ids != {
        node_id for node_id, node in nodes_by_id.items() if node["node_type"] == "PhienBan"
    }:
        errors.append("nodes.versions.jsonl differs from consolidated PhienBan nodes")
    for version in versions:
        if incoming_versions[version["id"]] != 1:
            errors.append(
                f"PhienBan must have exactly one incoming CO_PHIEN_BAN: {version['id']}"
            )
        owner = nodes_by_id.get(version.get("owner_id"))
        if owner is None or owner.get("node_type") not in {"Dieu", "Khoan"}:
            errors.append(f"PhienBan owner is invalid: {version['id']}")
        if version.get("source_doc_id") not in nodes_by_id:
            errors.append(f"PhienBan source_doc_id is missing: {version['id']}")
    owners = {
        node["id"] for node in nodes if node.get("version_owner") is True
    }
    missing_baseline = owners - set(owner_versions)
    if missing_baseline:
        errors.append(f"Version owners without baseline: {sorted(missing_baseline)[:5]}")
    if len(owners) != run.get("counts", {}).get("version_owners"):
        errors.append("Version owner count differs from temporal_run.json")

    errors.extend(_interval_errors(versions))
    errors.extend(_version_provenance_errors(versions, nodes_by_id, source_manifest))
    errors.extend(_transition_errors(rules, transitions, nodes_by_id, source_manifest))
    errors.extend(_special_coverage_errors(rules, versions, transitions))
    errors.extend(_remediation_errors(contexts, edges, nodes_by_id))
    errors.extend(_input_hash_errors(run))
    errors.extend(_source_manifest_errors(source_manifest))
    errors.extend(_review_and_conflict_errors())

    unknown_query = evaluate_query(
        {
            "kind": "version_at",
            "owner_id": "dieu:outside:main:1",
            "date": date.min.isoformat(),
        },
        versions,
        transitions,
        rules,
    )
    if unknown_query.get("status") != "OUT_OF_COVERAGE":
        errors.append("Unknown temporal owner did not abstain")
    missing_facts = evaluate_query(
        {
            "kind": "transition",
            "rule_id": rules.transitions[0].rule_id,
            "facts": {},
        },
        versions,
        transitions,
        rules,
    )
    if missing_facts.get("status") != "ABSTAIN_MISSING_FACTS":
        errors.append("Transition query with missing facts did not abstain")
    if len(transitions) != len(rules.transitions):
        errors.append("Materialized transition count differs from locked rules")

    return _dedupe(errors), {
        "networkx_node_count": graph.number_of_nodes(),
        "networkx_edge_count": graph.number_of_edges(),
        "node_type_counts": dict(
            sorted(Counter(node["node_type"] for node in nodes).items())
        ),
        "relation_type_counts": dict(sorted(relation_counts.items())),
        "version_owner_count": len(owners),
        "version_count": len(versions),
        "transition_count": len(transitions),
        "official_source_count": len(source_manifest.get("sources", [])),
        "support_article_count": sum(
            node["node_type"] == "Dieu" for node in support_nodes
        ),
    }


def _interval_errors(versions: list[dict[str, Any]]) -> list[str]:
    errors: list[str] = []
    by_owner: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for version in versions:
        start_raw = version.get("hieu_luc_tu")
        end_raw = version.get("hieu_luc_den")
        start = date.fromisoformat(start_raw) if start_raw else None
        end = date.fromisoformat(end_raw) if end_raw else None
        if start and end and end <= start:
            errors.append(f"Negative/empty half-open interval: {version['id']}")
        if version.get("temporal_status") == "never_effective" and (start or end):
            errors.append(f"never_effective version contains interval dates: {version['id']}")
        if version.get("temporal_status") == "verified":
            if start is None:
                errors.append(f"Verified version lacks hieu_luc_tu: {version['id']}")
            by_owner[version["owner_id"]].append(version)
        for exception in version.get("effective_exceptions", []):
            if exception.get("point_id", "").split(":")[0] != "diem":
                errors.append(f"Effective exception is not point-scoped: {version['id']}")
            if exception.get("precedence") != "point_over_owner":
                errors.append(f"Point exception lacks precedence marker: {version['id']}")
    for owner_id, rows in by_owner.items():
        ordered = sorted(rows, key=lambda row: row["hieu_luc_tu"])
        for previous, current in zip(ordered, ordered[1:], strict=False):
            previous_end = previous.get("hieu_luc_den")
            if previous_end is None or current["hieu_luc_tu"] < previous_end:
                errors.append(
                    f"Verified intervals overlap for {owner_id}: "
                    f"{previous['id']} / {current['id']}"
                )
    return errors


def _version_provenance_errors(
    versions: list[dict[str, Any]],
    nodes_by_id: dict[str, dict[str, Any]],
    source_manifest: dict[str, Any],
) -> list[str]:
    errors: list[str] = []
    official = {row["source_id"]: row for row in source_manifest["sources"]}
    raw_by_doc = {
        node["doc_name"]: node["raw_text"]
        for node in nodes_by_id.values()
        if node["node_type"] == "VanBan"
    }
    for version in versions:
        segment_texts: list[str] = []
        for segment in version.get("source_segments", []):
            doc_name = str(segment.get("source_doc_id") or "").removeprefix("van_ban:")
            raw = raw_by_doc.get(doc_name)
            start = segment.get("start")
            end = segment.get("end")
            if (
                raw is None
                or not isinstance(start, int)
                or not isinstance(end, int)
                or start < 0
                or end < start
                or end > len(raw)
            ):
                errors.append(f"Invalid source segment: {version['id']}")
                continue
            actual = raw[start:end]
            if hashlib.sha256(actual.encode()).hexdigest() != segment.get("text_sha256"):
                errors.append(f"Source segment hash mismatch: {version['id']}")
            segment_texts.append(actual)
        if "".join(segment_texts) != version.get("text"):
            errors.append(f"Version text is not exactly reconstructed by segments: {version['id']}")
        if hashlib.sha256(str(version.get("text")).encode()).hexdigest() != version.get(
            "text_sha256"
        ):
            errors.append(f"Version text hash mismatch: {version['id']}")
        if version.get("temporal_status") in {
            "verified",
            "never_effective",
            "external_dependency",
        }:
            refs = version.get("source_refs")
            if not isinstance(refs, list) or not refs:
                errors.append(f"Verified version lacks official source_refs: {version['id']}")
            for ref in refs or []:
                source = official.get(ref.get("source_id"))
                if source is None or source.get("sha256") != ref.get("sha256"):
                    errors.append(f"Verified version source lock mismatch: {version['id']}")
            if version.get("review_status") != "approved":
                errors.append(f"Verified version is not approved: {version['id']}")
    return errors


def _transition_errors(
    rules: TemporalRules,
    transitions: list[dict[str, Any]],
    nodes_by_id: dict[str, dict[str, Any]],
    source_manifest: dict[str, Any],
) -> list[str]:
    errors: list[str] = []
    official = {row["source_id"]: row for row in source_manifest["sources"]}
    raw_by_doc = {
        node["doc_name"]: node["raw_text"]
        for node in nodes_by_id.values()
        if node["node_type"] == "VanBan"
    }
    seen_semantic: set[tuple[str, str, str]] = set()
    configured = {row.rule_id: row for row in rules.transitions}
    for edge in transitions:
        semantic = (edge["from_id"], edge["to_id"], edge["rule_id"])
        if semantic in seen_semantic:
            errors.append(f"Duplicate semantic transition: {edge['id']}")
        seen_semantic.add(semantic)
        if not edge.get("required_facts") or not edge.get("condition_code"):
            errors.append(f"Transition lacks fact contract: {edge['id']}")
        boundary_versions = edge.get("boundary_version_ids")
        if not isinstance(boundary_versions, list) or len(boundary_versions) != 2:
            errors.append(f"Transition boundary version pair is invalid: {edge['id']}")
            boundary_versions = []
        for version_id in boundary_versions:
            if (
                version_id not in nodes_by_id
                or nodes_by_id[version_id].get("node_type") != "PhienBan"
            ):
                errors.append(
                    f"Transition boundary version provenance is invalid: {edge['id']}"
                )
        selected_version_id = edge.get("selected_version_id")
        if selected_version_id is not None and (
            selected_version_id not in nodes_by_id
            or nodes_by_id[selected_version_id].get("node_type") != "PhienBan"
        ):
            errors.append(f"Transition selected version is invalid: {edge['id']}")
        rule = configured.get(edge["rule_id"])
        if rule is None:
            errors.append(f"Transition has no configured rule: {edge['id']}")
        elif rule.selected_side == "none":
            if selected_version_id is not None:
                errors.append(
                    f"Transition with selected_side=none guessed a version: {edge['id']}"
                )
        elif selected_version_id not in boundary_versions:
            errors.append(
                f"Transition selected version is outside boundary pair: {edge['id']}"
            )
        if edge.get("review_status") != "approved":
            errors.append(f"Transition is not approved: {edge['id']}")
        for ref in edge.get("source_refs", []):
            source = official.get(ref.get("source_id"))
            if source is None or source.get("sha256") != ref.get("sha256"):
                errors.append(f"Transition source lock mismatch: {edge['id']}")
        doc_name = str(edge["source_doc_id"]).removeprefix("van_ban:")
        raw = raw_by_doc.get(doc_name, "")
        for evidence in edge.get("evidence_spans", []):
            start, end = evidence.get("start"), evidence.get("end")
            if not isinstance(start, int) or not isinstance(end, int):
                errors.append(f"Transition evidence span invalid: {edge['id']}")
                continue
            actual = raw[start:end]
            if actual != evidence.get("text") or hashlib.sha256(
                actual.encode()
            ).hexdigest() != evidence.get("text_sha256"):
                errors.append(f"Transition evidence differs from raw: {edge['id']}")
    return errors


def _special_coverage_errors(
    rules: TemporalRules,
    versions: list[dict[str, Any]],
    transitions: list[dict[str, Any]],
) -> list[str]:
    errors: list[str] = []
    by_coverage = {
        version.get("coverage_id"): version
        for version in versions
        if version.get("coverage_id")
    }
    expected_coverage = {row.coverage_id for row in rules.coverage}
    if set(by_coverage) != expected_coverage:
        errors.append("Materialized verified coverage differs from temporal_rules.yaml")
        return errors
    patches = {row.patch_id: row for row in rules.patches}
    for coverage in rules.coverage:
        version = by_coverage[coverage.coverage_id]
        expected_values = {
            "owner_id": coverage.owner_id,
            "source_doc_name": coverage.source_doc_name,
            "hieu_luc_tu": coverage.hieu_luc_tu,
            "hieu_luc_den": coverage.hieu_luc_den,
            "temporal_status": coverage.temporal_status,
        }
        if any(version.get(key) != value for key, value in expected_values.items()):
            errors.append(f"Coverage differs from config: {coverage.coverage_id}")
        if coverage.patch_id:
            patch = patches[coverage.patch_id]
            if any(marker not in version["text"] for marker in patch.expected_output_markers):
                errors.append(f"Patch output marker missing: {patch.patch_id}")
    for row in rules.effective_exceptions:
        expected = {
            "point_id": row.point_id,
            "hieu_luc_tu": row.hieu_luc_tu,
            "hieu_luc_den": row.hieu_luc_den,
            "temporal_status": row.temporal_status,
        }
        if row.trigger_code is not None:
            expected["trigger_code"] = row.trigger_code
        expected["source_ids"] = row.source_ids
        expected["precedence"] = row.precedence
        actual_rows = by_coverage[row.coverage_id].get("effective_exceptions", [])
        if expected not in actual_rows:
            errors.append(f"Effective exception differs from config: {row.exception_id}")
    configured_transitions = {row.rule_id: row for row in rules.transitions}
    for edge in transitions:
        configured = configured_transitions.get(edge["rule_id"])
        if configured is None or edge.get("effect") != configured.effect:
            errors.append(f"Transition differs from config: {edge.get('rule_id')}")
    if any("issue_date" in version for version in versions):
        errors.append("A PhienBan contains forbidden issue_date temporal inference")
    if any(
        "uts" in str(ref.get("source_id", "")).casefold()
        for version in versions
        for ref in version.get("source_refs", [])
    ):
        errors.append("UTS was used as a temporal source")
    return errors


def _review_and_conflict_errors() -> list[str]:
    errors: list[str] = []
    review_path = TEMPORAL_DIR / "temporal_review.csv"
    conflicts_path = TEMPORAL_DIR / "temporal_conflicts.jsonl"
    if not review_path.exists():
        return ["Temporal review audit is missing"]
    review = _read_csv(review_path)
    if not review or any(row.get("review_status") != "approved" for row in review):
        errors.append("Temporal review is incomplete or contains rejected items")
    conflicts = _read_jsonl(conflicts_path)
    if not conflicts or any(
        not str(row.get("status", "")).startswith("resolved_") for row in conflicts
    ):
        errors.append("Official-source conflict remains unresolved")
    return errors


def _remediation_errors(
    contexts: RelationContexts,
    edges: list[dict[str, Any]],
    nodes_by_id: dict[str, dict[str, Any]],
) -> list[str]:
    errors: list[str] = []
    operative = [edge for edge in edges if edge["type"] in {"SUA_DOI", "BAI_BO", "THAY_THE"}]
    self_edges = [
        edge
        for edge in operative
        if nodes_by_id.get(edge["to_id"], {}).get("doc_name")
        == str(edge.get("source_doc_id")).removeprefix("van_ban:")
    ]
    if self_edges:
        errors.append(f"Temporal graph contains {len(self_edges)} self-modification edges")
    for context in contexts.contexts:
        if not context.require_operative_edges and not context.forbidden_relations:
            continue
        article_parts = [
            "dieu",
            context.source_doc_name,
            context.component_key,
            context.article,
        ]
        article_prefix = ":".join(article_parts)
        scoped = [
            edge
            for edge in operative
            if edge.get("source_doc_id") == f"van_ban:{context.source_doc_name}"
            and any(
                str(edge.get("source_provision_id")).split(":")[index : index + 4]
                == article_parts
                for index in range(
                    max(
                        0,
                        len(str(edge.get("source_provision_id")).split(":")) - 3,
                    )
                )
            )
        ]
        if context.require_operative_edges and not scoped:
            errors.append(f"Governing context has no operative edges: {article_prefix}")
        wrong = [
            edge
            for edge in scoped
            if nodes_by_id.get(edge["to_id"], {}).get("doc_name")
            != context.target_doc_name
        ]
        if wrong:
            errors.append(
                f"Governing context has {len(wrong)} wrong-target edges: {article_prefix}"
            )
        forbidden = [
            edge for edge in scoped if edge["type"] in context.forbidden_relations
        ]
        if forbidden:
            errors.append(
                f"Governing context contains forbidden relations: {article_prefix}"
            )
    audit_path = RELATION_DIR / "relation_context_audit.csv"
    if (
        not audit_path.exists()
        or len(_read_csv(audit_path)) != contexts.legacy_audit_expected_count
    ):
        errors.append("Phase 2 self-modification audit count differs from config")
    return errors


def _input_hash_errors(run: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    hierarchy_run = _required_object(HIERARCHY_DIR / "hierarchy_run.json")
    relation_run = _required_object(RELATION_DIR / "relation_run.json")
    relation_metrics = _required_object(RELATION_DIR / "relation_metrics.json")
    if run.get("phase_inputs", {}).get("phase1_hash") != hierarchy_run.get(
        "deterministic_output_hash"
    ):
        errors.append("Phase 1 hash changed after Phase 3 build")
    if run.get("phase_inputs", {}).get("phase2_hash") != relation_run.get(
        "deterministic_output_hash"
    ):
        errors.append("Phase 2 hash changed after Phase 3 build")
    if relation_metrics.get("status") != "TECHNICAL_PASS":
        errors.append("Phase 2 remediation no longer has TECHNICAL_PASS")
    if run.get("phase_inputs", {}).get(
        "phase2_gold_manifest_sha256"
    ) != sha256_file(RELATION_GOLD_MANIFEST_PATH):
        errors.append("Phase 2 frozen gold manifest changed after Phase 3 build")
    gold = _required_object(TEMPORAL_GOLD_MANIFEST_PATH)
    if not isinstance(gold.get("fixture_count"), int) or gold["fixture_count"] < 1:
        errors.append("Temporal gold manifest fixture count is invalid")
    return errors


def _source_manifest_errors(source_manifest: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    if source_manifest.get("source_config_sha256") != sha256_file(TEMPORAL_SOURCES_PATH):
        errors.append("Official source manifest uses stale config")
    for row in source_manifest.get("sources", []):
        path = TEMPORAL_SOURCE_CACHE_DIR / row["filename"]
        if not path.exists() or sha256_file(path) != row.get("sha256"):
            errors.append(f"Official source cache hash mismatch: {row.get('source_id')}")
    return errors


def _write_completion_report(metrics: dict[str, Any], run: dict[str, Any]) -> None:
    counts = metrics["integrity"]
    lines = [
        "# Phase 3 completion report",
        "",
        f"- Status: `{metrics['status']}`",
        "- Claim ceiling: `TECHNICAL_PASS`",
        f"- Temporal graph hash: `{run['deterministic_output_hash']}`",
        f"- VanBan: `{counts['node_type_counts'].get('VanBan', 0)}`",
        f"- PhienBan: `{counts['version_count']}`",
        f"- CHUYEN_TIEP: `{counts['transition_count']}`",
        (
            f"- Fixtures: `{metrics['fixtures']['passed']}/"
            f"{metrics['fixtures']['selected']}` on `{metrics['split']}`"
        ),
        f"- Offline deterministic rerun: `{run['offline_rerun']['content_hash_match']}`",
        "",
        "Exact temporal answers are deny-by-default outside the locked coverage.",
        "Independent Vietnamese-law review is still required for LEGAL_REVIEWED_PASS.",
    ]
    payload = "\n".join(lines) + "\n"
    write_text(TEMPORAL_DIR / "phase3-completion-report.md", payload)
    write_text(PROJECT_ROOT / "document" / "phase3-completion-report.md", payload)


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        raise TemporalValidationError(f"Required JSONL is missing: {path}")
    rows: list[dict[str, Any]] = []
    for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            value = json.loads(line)
        except json.JSONDecodeError as error:
            raise TemporalValidationError(f"Invalid JSONL {path}:{line_number}") from error
        if not isinstance(value, dict):
            raise TemporalValidationError(f"JSONL row is not an object: {path}:{line_number}")
        rows.append(value)
    return rows


def _required_object(path: Path) -> dict[str, Any]:
    if not path.exists():
        raise TemporalValidationError(f"Required JSON is missing: {path}")
    value = load_json(path)
    if not isinstance(value, dict):
        raise TemporalValidationError(f"Required JSON is not an object: {path}")
    return value


def _read_csv(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def _dedupe(values: list[str]) -> list[str]:
    return list(dict.fromkeys(values))
