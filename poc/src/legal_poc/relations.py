"""Deterministic legal-relation extraction over the frozen Phase 1 hierarchy."""

from __future__ import annotations

import hashlib
import json
import re
from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

import yaml

from legal_poc.errors import RelationBuildError
from legal_poc.hierarchy import (
    SentenceSpan,
    _doc_sort_key,
    _load_phase0_metadata,
    _load_source_rows,
    _validate_source_document,
)
from legal_poc.io_utils import (
    canonical_json_hash,
    ensure_doc_number_list,
    load_json,
    normalize_doc_number,
    normalize_for_match,
    normalize_nfc,
    sha256_file,
    stable_hash,
    utc_now_iso,
    write_csv,
    write_json,
    write_jsonl,
    write_text,
)
from legal_poc.models import (
    CoreConfig,
    HierarchyConfig,
    RelationAliases,
    RelationConfig,
    RelationContexts,
    RelationExclusion,
    RelationType,
    SourceConfig,
)
from legal_poc.paths import (
    HIERARCHY_DIR,
    POC_ROOT,
    RELATION_DIR,
    RELATION_GOLD_MANIFEST_PATH,
    RELATION_GOLD_PATH,
)

Stage = Literal["audit", "full"]

DOC_NUMBER_RE = re.compile(
    r"(?<![\w])(?P<number>\d{1,4}\s*/\s*\d{4}\s*/\s*"
    r"[A-ZÀ-ỸĐ](?:[A-ZÀ-ỸĐ0-9.\-/]{0,28}[A-ZÀ-ỸĐ0-9])?)",
    re.IGNORECASE,
)
ARTICLE_RE = re.compile(
    r"(?<![\w])Điều\s+(?P<article>\d{1,3}(?:[a-zđ])?)\b",
    re.IGNORECASE,
)
ARTICLE_LIST_TAIL_RE = re.compile(
    r"^\s*(?P<tail>(?:(?:,|\bvà\b|\bhoặc\b)\s*\d{1,3}(?:[a-zđ])?\b){1,20})",
    re.IGNORECASE,
)
LIST_IDENTIFIER_RE = re.compile(r"\d{1,3}(?:[a-zđ])?", re.IGNORECASE)
CLAUSE_PREFIX_RE = re.compile(
    r"(?:các\s+)?(?:khoản|khỏan)\s+"
    r"(?P<values>\d{1,2}(?:[a-z])?(?:(?:\s*,\s*|\s+và\s+|\s+hoặc\s+)"
    r"\d{1,2}(?:[a-z])?){0,20})\s+(?:của\s+)?$",
    re.IGNORECASE,
)
POINT_PREFIX_RE = re.compile(
    r"(?:các\s+)?điểm\s+"
    r"(?P<values>[a-zđ](?:\d+)?(?:(?:\s*,\s*|\s+và\s+|\s+hoặc\s+)"
    r"[a-zđ](?:\d+)?){0,20})\s+"
    r"(?:(?:các\s+)?(?:khoản|khỏan)\s+"
    r"\d{1,2}(?:[a-z])?(?:(?:\s*,\s*|\s+và\s+|\s+hoặc\s+)"
    r"\d{1,2}(?:[a-z])?){0,20}\s+)?(?:của\s+)?$",
    re.IGNORECASE,
)
POINT_IDENTIFIER_RE = re.compile(r"[a-zđ](?:\d+)?", re.IGNORECASE)
RELATIVE_DOCUMENT_RE = re.compile(
    r"\b(?P<kind>Luật|Bộ luật|Nghị định|Thông tư|Quyết định|Quy chế)\s+này\b",
    re.IGNORECASE,
)
QUOTED_TERM_RE = re.compile(
    r"[“\"'](?P<term>[^”\"'\n]{1,120})[”\"']\s+"
    r"(?:được\s+hiểu\s+là|là)\b",
    re.IGNORECASE,
)
DEFINITION_OPERATOR_RE = re.compile(
    r"\s+(?:được\s+hiểu\s+là|là)\b",
    re.IGNORECASE,
)
PREAMBLE_RE = re.compile(r"^\s*Căn\s+cứ\b", re.IGNORECASE)

KIND_ORDER = {"VanBan": 0, "Dieu": 1, "Khoan": 2, "Diem": 3, "KhaiNiem": 4}
SOURCE_DEPTH = {"Dieu": 1, "Khoan": 2, "Diem": 3}
LOCKED_RELATIONS = (
    "SUA_DOI",
    "BAI_BO",
    "THAY_THE",
    "HUONG_DAN",
    "DAN_CHIEU",
    "DINH_NGHIA",
)


@dataclass(frozen=True)
class ReferenceMention:
    """A raw legal-reference mention before relation classification."""

    mention_id: str
    doc_name: str
    start: int
    end: int
    text: str
    sentence_start: int
    sentence_end: int
    context_start: int
    context_end: int
    article: str | None = None
    clause: str | None = None
    point: str | None = None
    document_number: str | None = None
    alias: str | None = None
    relative_kind: str | None = None
    source_signal: tuple[str, ...] = ()


@dataclass(frozen=True)
class Resolution:
    status: str
    target_doc_name: str | None = None
    target_component_key: str | None = None
    to_id: str | None = None
    rule_id: str = ""
    reason: str = ""
    alternatives: tuple[str, ...] = ()


@dataclass
class RelationIndexes:
    nodes_by_id: dict[str, dict[str, Any]]
    nodes_by_doc: dict[str, list[dict[str, Any]]]
    components_by_doc: dict[str, list[dict[str, Any]]]
    article_ids: dict[tuple[str, str, str], str]
    clause_ids: dict[tuple[str, str, str, str], str]
    point_ids: dict[tuple[str, str, str, str, str], str]
    number_to_docs: dict[str, tuple[str, ...]]
    aliases: dict[str, tuple[str, ...]]
    raw_by_doc: dict[str, str]
    metadata_by_doc: dict[str, dict[str, Any]]


@dataclass
class BuildAccumulator:
    candidates: list[dict[str, Any]] = field(default_factory=list)
    edges: list[dict[str, Any]] = field(default_factory=list)
    concepts: list[dict[str, Any]] = field(default_factory=list)
    unresolved: list[dict[str, Any]] = field(default_factory=list)
    transitions: list[dict[str, Any]] = field(default_factory=list)
    audit_rows: list[dict[str, Any]] = field(default_factory=list)
    remediation_audit: list[dict[str, Any]] = field(default_factory=list)


def build_relations(
    source_config: SourceConfig,
    hierarchy_config: HierarchyConfig,
    relation_config: RelationConfig,
    aliases: RelationAliases,
    contexts: RelationContexts,
    core_config: CoreConfig,
    *,
    stage: Stage,
    review_path: Path | None = None,
) -> dict[str, Any]:
    """Build deterministic relation candidates and materialized relation edges."""

    hierarchy_input = _validate_hierarchy_input(
        hierarchy_config,
        expected_document_count=relation_config.expected_document_count,
    )
    metadata = _load_phase0_metadata(hierarchy_config)
    gold_manifest = ensure_relation_gold_manifest(
        relation_config,
        metadata,
        core_config,
    )
    selected_ids = (
        set(metadata)
        if stage == "full"
        else {row["doc_name"] for row in gold_manifest["documents"]}
    )
    source_rows = _load_source_rows(source_config, selected_ids)
    all_nodes = _read_jsonl(HIERARCHY_DIR / "nodes.base.jsonl")
    all_components = _read_jsonl(HIERARCHY_DIR / "components.jsonl")
    selected_nodes = [row for row in all_nodes if row["doc_name"] in selected_ids]
    selected_components = [row for row in all_components if row["doc_name"] in selected_ids]
    indexes = build_relation_indexes(
        nodes=selected_nodes,
        components=selected_components,
        metadata={doc: metadata[doc] for doc in selected_ids},
        raw_by_doc={
            doc: _require_text(source_rows[doc].get("markdown"), doc) for doc in selected_ids
        },
        aliases=aliases,
    )
    remediation_audit = _capture_legacy_self_modification_audit(
        indexes,
        contexts,
        enabled=stage == "full",
    )
    sentence_map: dict[str, list[SentenceSpan]] = {}
    extracted_map: dict[str, dict[str, Any]] = {}
    input_checks: list[dict[str, Any]] = []
    for doc_name in sorted(selected_ids, key=_doc_sort_key):
        sentences, input_check = _validate_source_document(
            metadata[doc_name],
            source_rows[doc_name],
            source_config,
        )
        sentence_map[doc_name] = sentences
        input_checks.append(input_check)
        extracted_map[doc_name] = _parse_extracted_json(
            source_rows[doc_name].get("extracted_json"),
            doc_name,
        )

    baseline = _extract_all(
        relation_config,
        indexes,
        sentence_map,
        extracted_map,
        contexts,
    )
    baseline.remediation_audit = remediation_audit
    review_rows = _sample_review_rows(
        relation_config,
        baseline.candidates,
        baseline.audit_rows,
    )
    template_hash = _review_template_hash(review_rows)
    decisions = _load_review_decisions(
        review_path,
        expected_template_hash=template_hash,
        known_candidate_ids={row["candidate_id"] for row in review_rows},
    )
    _apply_review_decisions(
        baseline,
        decisions,
        relation_config,
        indexes,
    )
    merged_edges = _merge_semantic_edges(baseline.edges)
    merged_edges = _apply_relation_exclusions(
        merged_edges, contexts.exclusions, baseline.candidates, selected_ids
    )
    concepts = _prune_and_merge_concepts(baseline.concepts, merged_edges)
    review_rows = _decorate_review_rows(review_rows, decisions)
    outputs = _write_relation_outputs(
        accumulator=baseline,
        concepts=concepts,
        edges=merged_edges,
        review_rows=review_rows,
        template_hash=template_hash,
    )
    content_hashes = {
        name: sha256_file(path) for name, path in outputs.items() if name not in {"review_yaml"}
    }
    deterministic_hash = canonical_json_hash(content_hashes)
    prior_run = _load_prior_relation_run()
    offline_match = bool(
        prior_run
        and prior_run.get("stage") == stage
        and prior_run.get("deterministic_output_hash") == deterministic_hash
        and prior_run.get("hierarchy_input", {}).get("deterministic_output_hash")
        == hierarchy_input["deterministic_output_hash"]
    )
    counts_by_type = {
        relation_type: sum(edge["type"] == relation_type for edge in merged_edges)
        for relation_type in LOCKED_RELATIONS
    }
    candidate_counts = {
        relation_type: sum(
            candidate["proposed_type"] == relation_type for candidate in baseline.candidates
        )
        for relation_type in LOCKED_RELATIONS
    }
    run = {
        "schema_version": "1.0",
        "generated_at": utc_now_iso(),
        "stage": stage,
        "status": "BUILD_COMPLETE",
        "rule_version": relation_config.rule_version,
        "source_revision": source_config.sources["vbpl"].revision,
        "document_count": len(selected_ids),
        "expected_document_count": (
            relation_config.expected_document_count if stage == "full" else len(selected_ids)
        ),
        "hierarchy_input": hierarchy_input,
        "gold_manifest": {
            "path": str(RELATION_GOLD_MANIFEST_PATH),
            "manifest_sha256": sha256_file(RELATION_GOLD_MANIFEST_PATH),
            "document_count": len(gold_manifest["documents"]),
        },
        "input_validation": {
            "status": "PASS",
            "document_count": len(input_checks),
            "sentence_count": sum(row["sentence_count"] for row in input_checks),
            "nfc_exact_count": sum(row["nfc_exact"] for row in input_checks),
            "raw_hash_match_count": sum(row["raw_hash_match"] for row in input_checks),
            "sentence_span_exact_count": sum(row["sentence_spans_exact"] for row in input_checks),
        },
        "counts": {
            "concept_nodes": len(concepts),
            "relation_edges": len(merged_edges),
            "relation_candidates": len(baseline.candidates),
            "unresolved_references": len(baseline.unresolved),
            "transition_candidates": len(baseline.transitions),
            "review_sample": len(review_rows),
            "review_pending": sum(row["review_status"] == "pending" for row in review_rows),
            "legacy_self_modification_audited": len(remediation_audit),
            "quarantined_self_modification_candidates": sum(
                row["review_status"] == "pending"
                for row in baseline.candidates
                if row["proposed_type"] in {"SUA_DOI", "BAI_BO", "THAY_THE"}
                and row.get("source_doc_name") == row.get("target_doc_name")
            ),
            "unreviewed_self_modification_edges": sum(
                edge["type"] in {"SUA_DOI", "BAI_BO", "THAY_THE"}
                and indexes.nodes_by_id.get(edge["to_id"], {}).get("doc_name")
                == edge["source_doc_id"].removeprefix("van_ban:")
                for edge in merged_edges
            ),
            "edges_by_type": counts_by_type,
            "candidates_by_type": candidate_counts,
        },
        "review": {
            "template_sha256": template_hash,
            "imported_from": str(review_path) if review_path else None,
            "decision_count": len(decisions),
            "promotion_policy": "auto_accepted_plus_sampled_audit",
        },
        "output_files": {name: str(path) for name, path in outputs.items()},
        "output_sha256": content_hashes,
        "deterministic_output_hash": deterministic_hash,
        "offline_rerun": {
            "comparable_prior_run": prior_run is not None and prior_run.get("stage") == stage,
            "content_hash_match": offline_match,
        },
        "limitations": [
            "No Qwen, embeddings, Neo4j, temporal inference, PhienBan, "
            "CO_PHIEN_BAN, or CHUYEN_TIEP edge is used",
            "statute_refs is a mention signal only and never target truth",
            "Ambiguous and external references abstain without placeholder nodes",
            "Codex-assisted review is regression evidence, not independent legal sign-off",
        ],
    }
    write_json(RELATION_DIR / "relation_run.json", run)
    _write_phase2_build_report(run)
    return run


def build_relation_indexes(
    *,
    nodes: list[dict[str, Any]],
    components: list[dict[str, Any]],
    metadata: dict[str, dict[str, Any]],
    raw_by_doc: dict[str, str],
    aliases: RelationAliases,
) -> RelationIndexes:
    """Build endpoint and provenance indexes, rejecting duplicate hierarchy IDs."""

    nodes_by_id: dict[str, dict[str, Any]] = {}
    nodes_by_doc: dict[str, list[dict[str, Any]]] = defaultdict(list)
    article_ids: dict[tuple[str, str, str], str] = {}
    clause_ids: dict[tuple[str, str, str, str], str] = {}
    point_ids: dict[tuple[str, str, str, str, str], str] = {}
    for node in nodes:
        node_id = str(node.get("id", ""))
        if not node_id or node_id in nodes_by_id:
            raise RelationBuildError(f"Missing or duplicate hierarchy node ID: {node_id!r}")
        nodes_by_id[node_id] = node
        doc_name = str(node["doc_name"])
        nodes_by_doc[doc_name].append(node)
        node_type = node["node_type"]
        component = str(node.get("component_key") or "main")
        identifier = _normalize_identifier(node.get("so"))
        if node_type == "Dieu":
            article_ids[(doc_name, component, identifier)] = node_id
        elif node_type == "Khoan":
            article = _article_from_node_id(node_id)
            clause_ids[(doc_name, component, article, identifier)] = node_id
        elif node_type == "Diem":
            article, clause = _article_clause_from_node_id(node_id)
            point_ids[(doc_name, component, article, clause, identifier)] = node_id
    for doc_nodes in nodes_by_doc.values():
        doc_nodes.sort(
            key=lambda row: (
                int(row.get("char_start", 0)),
                -SOURCE_DEPTH.get(row["node_type"], 0),
                row["id"],
            )
        )

    components_by_doc: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for component in components:
        components_by_doc[str(component["doc_name"])].append(component)
    for doc_components in components_by_doc.values():
        doc_components.sort(key=lambda row: (int(row["start"]), row["component_key"]))

    number_to_docs_mutable: dict[str, set[str]] = defaultdict(set)
    for doc_name, row in metadata.items():
        numbers = ensure_doc_number_list(row.get("doc_number_list"))
        if not numbers:
            raise RelationBuildError(f"{doc_name}: doc_number_list is empty")
        for number in numbers:
            number_to_docs_mutable[number].add(doc_name)
    number_to_docs = {
        number: tuple(sorted(doc_names, key=_doc_sort_key))
        for number, doc_names in number_to_docs_mutable.items()
    }

    normalized_aliases: dict[str, tuple[str, ...]] = {}
    for alias, targets in aliases.aliases.items():
        normalized = normalize_alias(alias)
        unknown = set(targets) - set(metadata)
        if unknown:
            raise RelationBuildError(
                f"Alias {alias!r} targets documents outside the corpus: "
                f"{sorted(unknown, key=_doc_sort_key)}"
            )
        normalized_aliases[normalized] = tuple(sorted(set(targets), key=_doc_sort_key))

    return RelationIndexes(
        nodes_by_id=nodes_by_id,
        nodes_by_doc=dict(nodes_by_doc),
        components_by_doc=dict(components_by_doc),
        article_ids=article_ids,
        clause_ids=clause_ids,
        point_ids=point_ids,
        number_to_docs=number_to_docs,
        aliases=normalized_aliases,
        raw_by_doc=raw_by_doc,
        metadata_by_doc=metadata,
    )


def normalize_alias(value: str | None) -> str:
    """Normalize an allowlisted legal title without fuzzy matching."""

    normalized = normalize_for_match(value)
    return normalized.strip(" \t\r\n.,;:")


def ensure_relation_gold_manifest(
    config: RelationConfig,
    metadata: dict[str, dict[str, Any]],
    core_config: CoreConfig,
) -> dict[str, Any]:
    """Freeze or verify the deterministic 45-document relation audit manifest."""

    if RELATION_GOLD_MANIFEST_PATH.exists():
        loaded = load_json(RELATION_GOLD_MANIFEST_PATH)
        _validate_relation_manifest(loaded, config, metadata, core_config)
        return loaded

    number_to_doc: dict[str, str] = {}
    for doc_name, row in metadata.items():
        for number in ensure_doc_number_list(row.get("doc_number_list")):
            if number in number_to_doc:
                raise RelationBuildError(
                    f"Cannot resolve core manifest: duplicate document number {number}"
                )
            number_to_doc[number] = doc_name
    core_by_domain: dict[str, list[str]] = defaultdict(list)
    for core in core_config.documents:
        number = normalize_doc_number(core.canonical_number)
        doc_name = number_to_doc.get(number)
        if core.required and doc_name is None:
            raise RelationBuildError(
                f"Required core document missing while freezing relation manifest: "
                f"{core.canonical_number}"
            )
        if doc_name:
            for domain in core.domains:
                core_by_domain[domain].append(doc_name)

    selected: set[str] = set()
    manifest_rows: list[dict[str, str]] = []
    for domain in ("lao_dong", "giao_thong", "dat_dai"):
        domain_candidates = [
            doc_name for doc_name, row in metadata.items() if domain in row.get("domain_labels", [])
        ]
        core_docs = sorted(set(core_by_domain[domain]), key=_doc_sort_key)
        ranked = sorted(
            (doc for doc in domain_candidates if doc not in core_docs),
            key=lambda doc: (stable_hash(config.seed, "relation-gold", domain, doc), doc),
        )
        chosen: list[str] = []
        for doc_name in [*core_docs, *ranked]:
            if doc_name in selected:
                continue
            chosen.append(doc_name)
            selected.add(doc_name)
            if len(chosen) == config.sampling.gold_documents_per_domain:
                break
        if len(chosen) != config.sampling.gold_documents_per_domain:
            raise RelationBuildError(
                f"Cannot freeze {config.sampling.gold_documents_per_domain} unique "
                f"relation gold documents for {domain}"
            )
        dev_count = round(config.sampling.gold_documents_per_domain * config.sampling.dev_fraction)
        split_ranked = sorted(
            chosen,
            key=lambda doc: (
                stable_hash(config.seed, "relation-split", domain, doc),
                doc,
            ),
        )
        dev_docs = set(split_ranked[:dev_count])
        for doc_name in sorted(chosen, key=_doc_sort_key):
            manifest_rows.append(
                {
                    "doc_name": doc_name,
                    "domain": domain,
                    "split": "dev" if doc_name in dev_docs else "test",
                }
            )

    payload: dict[str, Any] = {
        "schema_version": "1.0",
        "seed": config.seed,
        "rule_version_at_freeze": config.rule_version,
        "document_count": len(manifest_rows),
        "documents_per_domain": config.sampling.gold_documents_per_domain,
        "split_policy": "document_level_60_40_stratified_by_assigned_domain",
        "documents": sorted(
            manifest_rows,
            key=lambda row: (row["domain"], row["split"], _doc_sort_key(row["doc_name"])),
        ),
        "independent_legal_signoff": False,
        "sealed_test_independence": False,
        "maximum_claim": "TECHNICAL_PASS",
    }
    payload["documents_sha256"] = canonical_json_hash(payload["documents"])
    write_json(RELATION_GOLD_MANIFEST_PATH, payload)
    _validate_relation_manifest(payload, config, metadata, core_config)
    return payload


def detect_reference_mentions(
    *,
    doc_name: str,
    text: str,
    sentences: list[SentenceSpan],
    extracted_json: dict[str, Any],
    aliases: RelationAliases | dict[str, tuple[str, ...]],
    heading_starts: set[int] | None = None,
) -> list[ReferenceMention]:
    """Union regex mentions with statute_refs while excluding Phase 1 headings."""

    forbidden_starts = heading_starts or set()
    raw_aliases = (
        aliases.aliases
        if isinstance(aliases, RelationAliases)
        else {alias: list(targets) for alias, targets in aliases.items()}
    )
    mentions: dict[
        tuple[int, int, str | None, str | None, str | None, str | None],
        ReferenceMention,
    ] = {}

    for sentence_index, sentence in enumerate(sentences):
        context_start = sentences[max(0, sentence_index - 1)].start
        context_end = sentences[min(len(sentences) - 1, sentence_index + 1)].end
        sentence_text = text[sentence.start : sentence.end]
        for match in ARTICLE_RE.finditer(sentence_text):
            absolute_start = sentence.start + match.start()
            if absolute_start in forbidden_starts:
                continue
            articles: list[tuple[str, int, int]] = [
                (
                    _normalize_identifier(match.group("article")),
                    absolute_start,
                    sentence.start + match.end(),
                )
            ]
            tail = sentence_text[match.end() :]
            tail_match = ARTICLE_LIST_TAIL_RE.match(tail)
            if tail_match:
                for identifier_match in LIST_IDENTIFIER_RE.finditer(tail_match.group("tail")):
                    articles.append(
                        (
                            _normalize_identifier(identifier_match.group()),
                            sentence.start
                            + match.end()
                            + tail_match.start("tail")
                            + identifier_match.start(),
                            sentence.start
                            + match.end()
                            + tail_match.start("tail")
                            + identifier_match.end(),
                        )
                    )
            prefix = sentence_text[max(0, match.start() - 160) : match.start()]
            clauses = [
                (value, absolute_start + start, absolute_start + end)
                for value, start, end in _nested_identifiers(
                    prefix, CLAUSE_PREFIX_RE, LIST_IDENTIFIER_RE
                )
            ]
            points = [
                (value, absolute_start + start, absolute_start + end)
                for value, start, end in _nested_identifiers(
                    prefix, POINT_PREFIX_RE, POINT_IDENTIFIER_RE
                )
            ]
            clause_values = clauses or [(None, None, None)]
            point_values = points or [(None, None, None)]
            document_number = _nearest_document_number(
                sentence_text,
                anchor_start=match.start(),
                anchor_end=(tail_match.end() + match.end()) if tail_match else match.end(),
            )
            alias = _nearest_alias(
                sentence_text,
                anchor_start=match.start(),
                raw_aliases=raw_aliases,
            )
            relative_kind = _nearest_relative_kind(
                sentence_text,
                anchor_start=match.start(),
            )
            for article, article_start, article_end in articles:
                for clause, clause_start, clause_end in clause_values:
                    for point, point_start, point_end in point_values:
                        start_candidates = [
                            value
                            for value in (point_start, clause_start, article_start)
                            if value is not None
                        ]
                        end_candidates = [
                            value
                            for value in (point_end, clause_end, article_end)
                            if value is not None
                        ]
                        mention_start = min(start_candidates)
                        mention_end = max(end_candidates)
                        _add_mention(
                            mentions,
                            doc_name=doc_name,
                            text=text,
                            start=mention_start,
                            end=mention_end,
                            sentence=sentence,
                            context_start=context_start,
                            context_end=context_end,
                            article=article,
                            clause=clause,
                            point=point,
                            document_number=document_number,
                            alias=alias,
                            relative_kind=relative_kind,
                            source_signal="regex_provision",
                        )

        for match in DOC_NUMBER_RE.finditer(sentence_text):
            absolute_start = sentence.start + match.start("number")
            absolute_end = sentence.start + match.end("number")
            normalized_number = normalize_doc_number(match.group("number"))
            if _overlaps_existing(mentions.values(), absolute_start, absolute_end):
                continue
            if any(
                mention.article
                and mention.document_number == normalized_number
                and mention.sentence_start == sentence.start
                and _span_distance(
                    mention.start,
                    mention.end,
                    absolute_start,
                    absolute_end,
                )
                <= 160
                for mention in mentions.values()
            ):
                continue
            _add_mention(
                mentions,
                doc_name=doc_name,
                text=text,
                start=absolute_start,
                end=absolute_end,
                sentence=sentence,
                context_start=context_start,
                context_end=context_end,
                document_number=normalized_number,
                source_signal="regex_doc_number",
            )

        for alias in sorted(raw_aliases, key=lambda value: (-len(value), value)):
            alias_re = re.compile(re.escape(alias), re.IGNORECASE)
            for match in alias_re.finditer(sentence_text):
                absolute_start = sentence.start + match.start()
                absolute_end = sentence.start + match.end()
                if _overlaps_existing(mentions.values(), absolute_start, absolute_end):
                    continue
                if any(
                    mention.article
                    and mention.alias
                    and normalize_alias(mention.alias) == normalize_alias(alias)
                    and mention.sentence_start == sentence.start
                    and _span_distance(
                        mention.start,
                        mention.end,
                        absolute_start,
                        absolute_end,
                    )
                    <= 160
                    for mention in mentions.values()
                ):
                    continue
                _add_mention(
                    mentions,
                    doc_name=doc_name,
                    text=text,
                    start=absolute_start,
                    end=absolute_end,
                    sentence=sentence,
                    context_start=context_start,
                    context_end=context_end,
                    alias=alias,
                    source_signal="allowlisted_alias",
                )

        for match in RELATIVE_DOCUMENT_RE.finditer(sentence_text):
            absolute_start = sentence.start + match.start()
            absolute_end = sentence.start + match.end()
            if _overlaps_existing(mentions.values(), absolute_start, absolute_end):
                continue
            relative_kind = normalize_for_match(match.group("kind"))
            if any(
                mention.article
                and mention.relative_kind
                and normalize_for_match(mention.relative_kind) == relative_kind
                and mention.sentence_start == sentence.start
                and _span_distance(
                    mention.start,
                    mention.end,
                    absolute_start,
                    absolute_end,
                )
                <= 160
                for mention in mentions.values()
            ):
                continue
            _add_mention(
                mentions,
                doc_name=doc_name,
                text=text,
                start=absolute_start,
                end=absolute_end,
                sentence=sentence,
                context_start=context_start,
                context_end=context_end,
                relative_kind=relative_kind,
                source_signal="relative_document",
            )

    statute_refs = extracted_json.get("statute_refs", [])
    if not isinstance(statute_refs, list):
        raise RelationBuildError(f"{doc_name}: extracted_json.statute_refs is not a list")
    for raw_ref in statute_refs:
        if not isinstance(raw_ref, dict):
            continue
        span = raw_ref.get("span")
        article = raw_ref.get("article")
        if (
            not isinstance(span, list)
            or len(span) != 2
            or not all(isinstance(value, int) for value in span)
            or span[0] < 0
            or span[1] <= span[0]
            or span[1] > len(text)
            or article is None
            or span[0] in forbidden_starts
        ):
            continue
        start, end = span
        if _overlaps_existing(mentions.values(), start, end):
            _merge_source_signal(mentions, start, end, "statute_refs")
            continue
        sentence_index = _sentence_index_for_span(sentences, start, end)
        if sentence_index is None:
            continue
        sentence = sentences[sentence_index]
        context_start = sentences[max(0, sentence_index - 1)].start
        context_end = sentences[min(len(sentences) - 1, sentence_index + 1)].end
        sentence_text = text[sentence.start : sentence.end]
        _add_mention(
            mentions,
            doc_name=doc_name,
            text=text,
            start=start,
            end=end,
            sentence=sentence,
            context_start=context_start,
            context_end=context_end,
            article=_normalize_identifier(article),
            document_number=_nearest_document_number(
                sentence_text,
                anchor_start=max(0, start - sentence.start),
                anchor_end=min(len(sentence_text), end - sentence.start),
            ),
            alias=_nearest_alias(
                sentence_text,
                anchor_start=max(0, start - sentence.start),
                raw_aliases=raw_aliases,
            ),
            relative_kind=_nearest_relative_kind(
                sentence_text,
                anchor_start=max(0, start - sentence.start),
            ),
            source_signal="statute_refs",
        )

    return sorted(
        mentions.values(),
        key=lambda row: (
            row.start,
            row.end,
            row.article or "",
            row.clause or "",
            row.point or "",
            row.mention_id,
        ),
    )


def resolve_reference(
    mention: ReferenceMention,
    indexes: RelationIndexes,
    contexts: RelationContexts | None = None,
) -> Resolution:
    """Resolve a mention using only corpus numbers, exact aliases, and relative rules."""

    current_component = _component_at(
        indexes.components_by_doc.get(mention.doc_name, []),
        mention.start,
    )
    target_docs: tuple[str, ...]
    rule_id: str
    if mention.document_number:
        normalized_number = normalize_doc_number(mention.document_number)
        target_docs = indexes.number_to_docs.get(normalized_number, ())
        rule_id = "resolve:document_number"
        if not target_docs:
            return Resolution(
                status="unresolved_external",
                rule_id=rule_id,
                reason=f"document number is outside corpus: {normalized_number}",
            )
    elif mention.alias:
        target_docs = indexes.aliases.get(normalize_alias(mention.alias), ())
        rule_id = "resolve:allowlisted_alias"
        if not target_docs:
            return Resolution(
                status="unresolved_alias",
                rule_id=rule_id,
                reason=f"alias is not allowlisted: {mention.alias}",
            )
    elif governing_target := _governing_target_for_mention(mention, indexes, contexts):
        target_docs = (governing_target,)
        rule_id = "resolve:reviewed_governing_target"
    elif mention.relative_kind:
        target_docs = (mention.doc_name,)
        normalized_kind = normalize_for_match(mention.relative_kind)
        if normalized_kind == "quy chế":
            rule_id = "resolve:relative_component"
        elif normalized_kind == "quyết định":
            rule_id = "resolve:relative_main"
        else:
            rule_id = "resolve:relative_current_document"
    else:
        target_docs = (mention.doc_name,)
        rule_id = "resolve:implicit_current_component"

    if len(target_docs) != 1:
        return Resolution(
            status="ambiguous",
            rule_id=rule_id,
            reason="reference resolves to more than one corpus document",
            alternatives=target_docs,
        )
    target_doc = target_docs[0]
    external_to_source = target_doc != mention.doc_name
    if mention.relative_kind and normalize_for_match(mention.relative_kind) == "quy chế":
        target_component = current_component
    elif external_to_source or mention.relative_kind:
        target_component = "main"
    else:
        target_component = current_component

    to_id = _resolve_endpoint_id(
        indexes,
        doc_name=target_doc,
        component_key=target_component,
        article=mention.article,
        clause=mention.clause,
        point=mention.point,
    )
    if to_id is None:
        detail = "/".join(
            value for value in (mention.article, mention.clause, mention.point) if value
        )
        return Resolution(
            status="target_not_found",
            target_doc_name=target_doc,
            target_component_key=target_component,
            rule_id=rule_id,
            reason=f"resolved document but hierarchy endpoint was not found: {detail}",
        )
    return Resolution(
        status="resolved_unique",
        target_doc_name=target_doc,
        target_component_key=target_component,
        to_id=to_id,
        rule_id=rule_id,
        reason="unique target in frozen corpus",
    )


def classify_relation(
    *,
    context: str,
    mention: ReferenceMention,
    resolution: Resolution,
    config: RelationConfig,
) -> tuple[RelationType, str, bool, str]:
    """Apply locked precedence and return type, rule, auto-acceptance, reason."""

    normalized = normalize_nfc(context)
    matches = {
        key: _matches_patterns(normalized, patterns) for key, patterns in config.patterns.items()
    }
    is_partial_replacement = bool(matches.get("thay_the_partial"))
    if (
        matches.get("thay_the")
        and not is_partial_replacement
        and resolution.to_id
        and resolution.to_id.startswith("van_ban:")
    ):
        return (
            "THAY_THE",
            "classify:whole_document_replacement",
            True,
            "explicit whole-document replacement language",
        )
    if matches.get("bai_bo"):
        return (
            "BAI_BO",
            "classify:repeal_keyword",
            True,
            "explicit repeal/suspension language",
        )
    if matches.get("sua_doi"):
        return (
            "SUA_DOI",
            "classify:amendment_keyword",
            True,
            "explicit amendment/supplement language",
        )
    if matches.get("huong_dan"):
        sentence_start = max(0, mention.sentence_start - mention.context_start)
        sentence_end = min(len(normalized), mention.sentence_end - mention.context_start)
        mention_sentence = normalized[sentence_start:sentence_end]
        preamble_only = bool(PREAMBLE_RE.search(mention_sentence))
        return (
            "HUONG_DAN",
            (
                "classify:preamble_guidance_candidate"
                if preamble_only
                else "classify:operative_guidance"
            ),
            not preamble_only,
            (
                "guidance wording appears only in a Căn cứ preamble"
                if preamble_only
                else "operative guidance/detailing phrase"
            ),
        )
    reason = (
        "partial replacement is a reference/amendment candidate, not THAY_THE"
        if is_partial_replacement
        else "reference mention without a stronger relation"
    )
    return "DAN_CHIEU", "classify:reference_fallback", True, reason


def _extract_all(
    config: RelationConfig,
    indexes: RelationIndexes,
    sentence_map: dict[str, list[SentenceSpan]],
    extracted_map: dict[str, dict[str, Any]],
    contexts: RelationContexts,
) -> BuildAccumulator:
    accumulator = BuildAccumulator()
    for doc_name in sorted(indexes.raw_by_doc, key=_doc_sort_key):
        text = indexes.raw_by_doc[doc_name]
        sentences = sentence_map[doc_name]
        heading_starts = {
            int(node["marker_start"])
            for node in indexes.nodes_by_doc.get(doc_name, [])
            if node["node_type"] == "Dieu" and isinstance(node.get("marker_start"), int)
        }
        mentions = detect_reference_mentions(
            doc_name=doc_name,
            text=text,
            sentences=sentences,
            extracted_json=extracted_map[doc_name],
            aliases=indexes.aliases,
            heading_starts=heading_starts,
        )
        for mention in mentions:
            resolution = resolve_reference(mention, indexes, contexts)
            context = text[mention.context_start : mention.context_end]
            relation_type, classify_rule, auto_acceptable, reason = classify_relation(
                context=context,
                mention=mention,
                resolution=resolution,
                config=config,
            )
            candidate = _candidate_record(
                mention=mention,
                relation_type=relation_type,
                classify_rule=classify_rule,
                reason=reason,
                resolution=resolution,
                context=context,
                config=config,
                indexes=indexes,
            )
            endpoint_error = _candidate_endpoint_error(
                candidate,
                relation_type,
                indexes,
                config,
            )
            source_error = _source_policy_error(
                candidate,
                relation_type,
                indexes,
            )
            self_error = _self_relation_error(candidate, relation_type, contexts)
            rejection_reason = endpoint_error or source_error or self_error
            candidate["promotion_status"] = (
                "auto_accepted"
                if resolution.status == "resolved_unique"
                and auto_acceptable
                and not rejection_reason
                else "review_required"
            )
            candidate["abstention_reason"] = rejection_reason or (
                ""
                if candidate["promotion_status"] == "auto_accepted"
                else resolution.reason or reason
            )
            candidate["review_status"] = (
                "auto_accepted" if candidate["promotion_status"] == "auto_accepted" else "pending"
            )
            accumulator.candidates.append(candidate)
            if candidate["promotion_status"] == "auto_accepted":
                accumulator.edges.append(_edge_from_candidate(candidate, config))
            else:
                accumulator.unresolved.append(_unresolved_record(candidate))

        accumulator.transitions.extend(
            _detect_transition_candidates(
                doc_name,
                text,
                sentences,
                config,
                indexes,
            )
        )
        definition_concepts, definition_edges, definition_candidates = _extract_definitions(
            doc_name, text, config, indexes
        )
        accumulator.concepts.extend(definition_concepts)
        accumulator.edges.extend(definition_edges)
        accumulator.candidates.extend(definition_candidates)
        accumulator.audit_rows.extend(
            _probability_sentence_rows(
                doc_name,
                text,
                sentences,
                mentions,
                config,
            )
        )
    accumulator.candidates.sort(key=_candidate_sort_key)
    accumulator.edges.sort(key=_edge_sort_key)
    accumulator.concepts.sort(key=lambda row: (row["id"], row["term_normalized"]))
    accumulator.unresolved.sort(key=_candidate_sort_key)
    accumulator.transitions.sort(
        key=lambda row: (_doc_sort_key(row["source_doc_name"]), row["start"])
    )
    accumulator.audit_rows.sort(
        key=lambda row: (
            stable_hash(
                config.seed,
                "probability",
                row["source_doc_name"],
                row["mention_start"],
            ),
            row["candidate_id"],
        )
    )
    return accumulator


def _candidate_record(
    *,
    mention: ReferenceMention,
    relation_type: RelationType,
    classify_rule: str,
    reason: str,
    resolution: Resolution,
    context: str,
    config: RelationConfig,
    indexes: RelationIndexes,
) -> dict[str, Any]:
    source_provision = deepest_source_node(
        indexes.nodes_by_doc.get(mention.doc_name, []),
        mention.start,
        mention.end,
    )
    if relation_type == "DAN_CHIEU":
        from_id = source_provision["id"] if source_provision else None
    else:
        from_id = f"van_ban:{mention.doc_name}"
    pham_vi = _relation_scope(mention, resolution)
    candidate_id = (
        "candidate:"
        + stable_hash(
            config.seed,
            relation_type,
            mention.mention_id,
            resolution.to_id or "",
        )[:24]
    )
    return {
        "candidate_id": candidate_id,
        "mention_id": mention.mention_id,
        "proposed_type": relation_type,
        "from_id": from_id,
        "to_id": resolution.to_id,
        "source_doc_id": f"van_ban:{mention.doc_name}",
        "source_doc_name": mention.doc_name,
        "source_provision_id": (source_provision["id"] if source_provision else None),
        "pham_vi": pham_vi,
        "mention_start": mention.start,
        "mention_end": mention.end,
        "mention_text": mention.text,
        "article": mention.article,
        "clause": mention.clause,
        "point": mention.point,
        "document_number": mention.document_number,
        "alias": mention.alias,
        "relative_kind": mention.relative_kind,
        "target_doc_name": resolution.target_doc_name,
        "target_component_key": resolution.target_component_key,
        "resolution_status": resolution.status,
        "resolution_rule": resolution.rule_id,
        "resolution_reason": resolution.reason,
        "resolution_alternatives": list(resolution.alternatives),
        "classification_rule": classify_rule,
        "classification_reason": reason,
        "rule_id": f"{classify_rule}+{resolution.rule_id}",
        "rule_version": config.rule_version,
        "context_start": mention.context_start,
        "context_end": mention.context_end,
        "context": context,
        "source_signals": list(mention.source_signal),
        "evidence_spans": [
            _evidence_span(
                doc_name=mention.doc_name,
                text=indexes.raw_by_doc[mention.doc_name],
                start=mention.start,
                end=mention.end,
                mention_id=mention.mention_id,
            )
        ],
    }


def deepest_source_node(
    nodes: list[dict[str, Any]],
    start: int,
    end: int,
) -> dict[str, Any] | None:
    """Return the deepest provision whose raw char span contains the evidence."""

    containing = [
        node
        for node in nodes
        if node["node_type"] in SOURCE_DEPTH
        and int(node["char_start"]) <= start
        and end <= int(node["char_end"])
    ]
    if not containing:
        return None
    return max(
        containing,
        key=lambda node: (
            SOURCE_DEPTH[node["node_type"]],
            int(node["char_start"]),
            -int(node["char_end"]),
        ),
    )


def _candidate_endpoint_error(
    candidate: dict[str, Any],
    relation_type: RelationType,
    indexes: RelationIndexes,
    config: RelationConfig,
) -> str:
    from_id = candidate.get("from_id")
    to_id = candidate.get("to_id")
    if not from_id:
        return "source provision is unavailable"
    if not to_id:
        return candidate.get("resolution_reason") or "target is unresolved"
    from_node = indexes.nodes_by_id.get(from_id)
    to_node = indexes.nodes_by_id.get(to_id)
    if from_node is None:
        return "source endpoint does not exist in Phase 1"
    if to_node is None:
        return "target endpoint does not exist in Phase 1"
    endpoint = config.endpoint_matrix[relation_type]
    if from_node["node_type"] not in endpoint.from_types:
        return (
            f"source type {from_node['node_type']} is outside endpoint matrix for {relation_type}"
        )
    if to_node["node_type"] not in endpoint.to_types:
        return f"target type {to_node['node_type']} is outside endpoint matrix for {relation_type}"
    return ""


def _source_policy_error(
    candidate: dict[str, Any],
    relation_type: RelationType,
    indexes: RelationIndexes,
) -> str:
    if relation_type == "DAN_CHIEU" and not candidate.get("source_provision_id"):
        return "DAN_CHIEU cannot originate from an unstructured document"
    to_id = str(candidate.get("to_id") or "")
    if relation_type == "SUA_DOI" and to_id.startswith("van_ban:"):
        return "SUA_DOI requires a provision target under the locked endpoint matrix"
    if relation_type == "THAY_THE" and not to_id.startswith("van_ban:"):
        return "THAY_THE is restricted to whole-document targets"
    if candidate.get("source_doc_name") not in indexes.raw_by_doc:
        return "source document is outside the selected build"
    return ""


def _self_relation_error(
    candidate: dict[str, Any],
    relation_type: RelationType,
    contexts: RelationContexts | None = None,
) -> str:
    if relation_type not in {"SUA_DOI", "BAI_BO", "THAY_THE"}:
        return ""
    source_doc = str(candidate.get("source_doc_name") or "")
    target_doc = str(candidate.get("target_doc_name") or "")
    if source_doc and source_doc == target_doc:
        allowlist_key = f"{source_doc}:{relation_type}:{candidate.get('to_id')}"
        allowlist = set(contexts.self_modification_allowlist if contexts else [])
        if allowlist_key not in allowlist:
            return (
                "self-directed operative relation requires an explicit reviewed allowlist; "
                "candidate quarantined"
            )
    return ""


def _governing_target_for_mention(
    mention: ReferenceMention,
    indexes: RelationIndexes,
    contexts: RelationContexts | None,
) -> str | None:
    """Return a reviewed amendment target scoped to the containing top-level article."""

    if contexts is None:
        return None
    source = deepest_source_node(
        indexes.nodes_by_doc.get(mention.doc_name, []),
        mention.start,
        mention.end,
    )
    if source is None:
        return None
    component = str(source.get("component_key") or "main")
    node_type = source["node_type"]
    if node_type == "Dieu":
        article = _normalize_identifier(source.get("so"))
    elif node_type == "Diem":
        article, _clause = _article_clause_from_node_id(source["id"])
    else:
        article = _article_from_node_id(source["id"])
    matches = [
        row
        for row in contexts.contexts
        if row.source_doc_name == mention.doc_name
        and row.component_key == component
        and _normalize_identifier(row.article) == article
    ]
    if not matches:
        return None
    if len(matches) != 1:
        raise RelationBuildError(
            f"Ambiguous governing relation context for {mention.doc_name}:{component}:{article}"
        )
    target = matches[0].target_doc_name
    if target not in indexes.metadata_by_doc:
        return None
    return target


def _edge_from_candidate(
    candidate: dict[str, Any],
    config: RelationConfig,
    *,
    review_status: str | None = None,
) -> dict[str, Any]:
    relation_type = candidate["proposed_type"]
    from_id = candidate["from_id"]
    to_id = candidate["to_id"]
    semantic_material = (
        relation_type,
        from_id,
        to_id,
        candidate["source_doc_id"],
        candidate["pham_vi"],
    )
    edge_id = (
        "relation:"
        + relation_type.lower()
        + ":"
        + hashlib.sha256(
            "\x1f".join(str(value) for value in semantic_material).encode("utf-8")
        ).hexdigest()[:24]
    )
    return {
        "id": edge_id,
        "type": relation_type,
        "from_id": from_id,
        "to_id": to_id,
        "source_doc_id": candidate["source_doc_id"],
        "source_provision_id": candidate.get("source_provision_id"),
        "pham_vi": candidate["pham_vi"],
        "hieu_luc_tu": None,
        "hieu_luc_den": None,
        "temporal_status": "unverified",
        "rule_id": candidate["rule_id"],
        "rule_version": config.rule_version,
        "review_status": review_status or candidate["review_status"],
        "evidence_spans": candidate["evidence_spans"],
    }


def _extract_definitions(
    doc_name: str,
    text: str,
    config: RelationConfig,
    indexes: RelationIndexes,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    concepts: list[dict[str, Any]] = []
    edges: list[dict[str, Any]] = []
    candidates: list[dict[str, Any]] = []
    nodes = indexes.nodes_by_doc.get(doc_name, [])
    article_nodes = [node for node in nodes if node["node_type"] == "Dieu"]
    clause_nodes = [node for node in nodes if node["node_type"] == "Khoan"]
    definition_articles = {
        node["id"]
        for node in article_nodes
        if _matches_patterns(
            " ".join(
                value
                for value in (
                    str(node.get("tieu_de") or ""),
                    str(node.get("raw_text") or "")[:180],
                )
                if value
            ),
            config.patterns["dinh_nghia"],
        )
    }
    definition_sources: list[tuple[dict[str, Any], str, int]] = []
    for clause in clause_nodes:
        parent_article_id = _article_parent_from_clause_id(clause["id"])
        raw = str(clause.get("raw_text") or "")
        if parent_article_id in definition_articles or _matches_patterns(
            raw[:240], config.patterns["dinh_nghia"]
        ):
            definition_sources.append((clause, raw, int(clause["char_start"])))
    for article in article_nodes:
        if article["id"] not in definition_articles:
            continue
        has_clause = any(
            _article_parent_from_clause_id(clause["id"]) == article["id"] for clause in clause_nodes
        )
        if not has_clause:
            definition_sources.append(
                (article, str(article.get("raw_text") or ""), int(article["char_start"]))
            )

    seen_source_terms: set[tuple[str, str]] = set()
    for source_node, raw, absolute_start in definition_sources:
        extracted_terms = _definition_terms(raw)
        for term, local_start, _local_end, evidence_end in extracted_terms:
            normalized_term = _normalize_term(term)
            if not normalized_term or (source_node["id"], normalized_term) in seen_source_terms:
                continue
            seen_source_terms.add((source_node["id"], normalized_term))
            start = absolute_start + local_start
            end = absolute_start + evidence_end
            if text[start:end] != raw[local_start:evidence_end]:
                raise RelationBuildError(
                    f"{doc_name}: definition evidence span does not match raw text"
                )
            concept_id = (
                "khai_niem:" + hashlib.sha256(normalized_term.encode("utf-8")).hexdigest()[:24]
            )
            mention_id = _mention_id(doc_name, start, end)
            candidate_id = (
                "candidate:"
                + stable_hash(
                    config.seed,
                    "DINH_NGHIA",
                    source_node["id"],
                    concept_id,
                    start,
                    end,
                )[:24]
            )
            evidence = _evidence_span(
                doc_name=doc_name,
                text=text,
                start=start,
                end=end,
                mention_id=mention_id,
            )
            candidate = {
                "candidate_id": candidate_id,
                "mention_id": mention_id,
                "proposed_type": "DINH_NGHIA",
                "from_id": source_node["id"],
                "to_id": concept_id,
                "source_doc_id": f"van_ban:{doc_name}",
                "source_doc_name": doc_name,
                "source_provision_id": source_node["id"],
                "pham_vi": "term",
                "mention_start": start,
                "mention_end": end,
                "mention_text": text[start:end],
                "term": term,
                "term_normalized": normalized_term,
                "resolution_status": "resolved_unique",
                "resolution_rule": "resolve:concept_hash",
                "resolution_reason": "exact normalized term hash",
                "resolution_alternatives": [],
                "classification_rule": "classify:definition_context",
                "classification_reason": "term occurs in deterministic definition context",
                "rule_id": "classify:definition_context+resolve:concept_hash",
                "rule_version": config.rule_version,
                "context_start": int(source_node["char_start"]),
                "context_end": int(source_node["char_end"]),
                "context": raw,
                "source_signals": ["definition_regex"],
                "evidence_spans": [evidence],
                "promotion_status": "auto_accepted",
                "abstention_reason": "",
                "review_status": "auto_accepted",
            }
            concept = {
                "id": concept_id,
                "node_type": "KhaiNiem",
                "term_normalized": normalized_term,
                "surface_forms": [term.strip()],
                "source_doc_ids": [f"van_ban:{doc_name}"],
                "evidence_spans": [evidence],
            }
            edge = _edge_from_candidate(candidate, config)
            concepts.append(concept)
            edges.append(edge)
            candidates.append(candidate)
    definition_source_ids = {source["id"] for source, _, _ in definition_sources}
    candidates.extend(
        _definition_hard_negative_candidates(
            doc_name=doc_name,
            text=text,
            nodes=nodes,
            definition_source_ids=definition_source_ids,
            config=config,
        )
    )
    return concepts, edges, candidates


def _definition_terms(raw: str) -> list[tuple[str, int, int, int]]:
    values: list[tuple[str, int, int, int]] = []
    for match in QUOTED_TERM_RE.finditer(raw):
        term = match.group("term").strip()
        values.append(
            (
                term,
                match.start(),
                match.start("term") + len(term),
                match.end(),
            )
        )
    leading = _leading_definition(raw[:320])
    if leading:
        term, term_start, term_end, evidence_end = leading
        values.append(
            (
                term,
                0,
                term_end,
                evidence_end,
            )
        )
    unique: dict[tuple[int, int, str], tuple[str, int, int, int]] = {}
    for value in values:
        unique[(value[1], value[3], _normalize_term(value[0]))] = value
    return sorted(unique.values(), key=lambda row: (row[1], row[3], row[0]))


def _leading_definition(raw: str) -> tuple[str, int, int, int] | None:
    marker = re.match(r"^\s*(?:\d{1,2}(?:[a-z])?[.)]\s*)?", raw)
    term_start = marker.end() if marker else 0
    for operator in DEFINITION_OPERATOR_RE.finditer(raw, pos=term_start):
        prefix = raw[term_start : operator.start()].strip()
        if not prefix or prefix.count("(") != prefix.count(")"):
            continue
        prefix = re.sub(
            r"\s*\([^)]*\bsau\s+đây\s+gọi\b[^)]*\)\s*$",
            "",
            prefix,
            flags=re.IGNORECASE,
        ).strip()
        if not prefix or len(prefix) > 120 or not re.match(r"^[A-ZÀ-ỸĐ]", prefix):
            continue
        actual_start = raw.find(prefix, term_start, operator.start())
        return (
            prefix.strip(" “”\"'"),
            actual_start,
            actual_start + len(prefix),
            operator.end(),
        )
    return None


def _normalize_term(value: str) -> str:
    return " ".join(normalize_nfc(value).casefold().split()).strip(".,;: “”-")


def _definition_hard_negative_candidates(
    *,
    doc_name: str,
    text: str,
    nodes: list[dict[str, Any]],
    definition_source_ids: set[str],
    config: RelationConfig,
) -> list[dict[str, Any]]:
    """Collect clear copular assertions for definition false-positive/negative audit."""

    results: list[dict[str, Any]] = []
    copula_re = re.compile(r"\blà\b", re.IGNORECASE)
    for node in nodes:
        if node["node_type"] not in {"Dieu", "Khoan"} or node["id"] in definition_source_ids:
            continue
        raw = str(node.get("raw_text") or "")
        if QUOTED_TERM_RE.search(raw[:320]) or _leading_definition(raw[:320]):
            continue
        match = copula_re.search(raw)
        if not match:
            continue
        start = int(node["char_start"]) + match.start()
        end = int(node["char_start"]) + match.end()
        mention_id = _mention_id(doc_name, start, end)
        results.append(
            {
                "candidate_id": "candidate:"
                + stable_hash(
                    config.seed,
                    "DINH_NGHIA",
                    "hard-negative",
                    node["id"],
                    start,
                    end,
                )[:24],
                "mention_id": mention_id,
                "proposed_type": "DINH_NGHIA",
                "from_id": node["id"],
                "to_id": None,
                "source_doc_id": f"van_ban:{doc_name}",
                "source_doc_name": doc_name,
                "source_provision_id": node["id"],
                "pham_vi": "term",
                "mention_start": start,
                "mention_end": end,
                "mention_text": text[start:end],
                "term": None,
                "term_normalized": None,
                "resolution_status": "diagnostic_negative",
                "resolution_rule": "resolve:none",
                "resolution_reason": ("copular assertion has no deterministic definition term"),
                "resolution_alternatives": [],
                "classification_rule": "classify:definition_hard_negative",
                "classification_reason": (
                    "copular assertion outside a definition heading and without "
                    "a leading or quoted term pattern"
                ),
                "rule_id": "classify:definition_hard_negative+resolve:none",
                "rule_version": config.rule_version,
                "context_start": int(node["char_start"]),
                "context_end": int(node["char_end"]),
                "context": raw,
                "source_signals": ["definition_probability_negative"],
                "evidence_spans": [
                    _evidence_span(
                        doc_name=doc_name,
                        text=text,
                        start=start,
                        end=end,
                        mention_id=mention_id,
                    )
                ],
                "promotion_status": "review_required",
                "abstention_reason": ("no deterministic term boundary; retained as hard negative"),
                "review_status": "pending",
            }
        )
    return results


def _detect_transition_candidates(
    doc_name: str,
    text: str,
    sentences: list[SentenceSpan],
    config: RelationConfig,
    indexes: RelationIndexes,
) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    compiled = [re.compile(pattern, re.IGNORECASE) for pattern in config.patterns["chuyen_tiep"]]
    for sentence in sentences:
        sentence_text = text[sentence.start : sentence.end]
        for pattern in compiled:
            for match in pattern.finditer(sentence_text):
                start = sentence.start + match.start()
                end = sentence.start + match.end()
                source = deepest_source_node(
                    indexes.nodes_by_doc.get(doc_name, []),
                    start,
                    end,
                )
                results.append(
                    {
                        "candidate_id": "transition:"
                        + stable_hash(config.seed, doc_name, start, end)[:24],
                        "candidate_type": "CHUYEN_TIEP",
                        "source_doc_id": f"van_ban:{doc_name}",
                        "source_doc_name": doc_name,
                        "source_provision_id": source["id"] if source else None,
                        "start": start,
                        "end": end,
                        "text": text[start:end],
                        "context": sentence_text,
                        "status": "deferred_to_phase_3",
                        "materialized": False,
                        "rule_id": "candidate:transition_keyword",
                        "rule_version": config.rule_version,
                    }
                )
    return _dedupe_dicts(results, key=lambda row: row["candidate_id"])


def _probability_sentence_rows(
    doc_name: str,
    text: str,
    sentences: list[SentenceSpan],
    mentions: list[ReferenceMention],
    config: RelationConfig,
) -> list[dict[str, Any]]:
    occupied = [(mention.start, mention.end) for mention in mentions]
    rows: list[dict[str, Any]] = []
    for sentence in sentences:
        if any(
            sentence.start < mention_end and mention_start < sentence.end
            for mention_start, mention_end in occupied
        ):
            continue
        sentence_text = text[sentence.start : sentence.end]
        if not sentence_text.strip():
            continue
        candidate_id = (
            "probability:"
            + stable_hash(
                config.seed,
                doc_name,
                sentence.start,
                sentence.end,
            )[:24]
        )
        rows.append(
            {
                "candidate_id": candidate_id,
                "sample_kind": "probability_sentence",
                "source_doc_name": doc_name,
                "proposed_type": "NONE",
                "mention_start": sentence.start,
                "mention_end": sentence.end,
                "mention_text": sentence_text,
                "context": sentence_text,
                "promotion_status": "audit_only",
                "resolution_status": "not_applicable",
                "classification_reason": ("probability sample for false-negative discovery"),
            }
        )
    return rows


def _sample_review_rows(
    config: RelationConfig,
    candidates: list[dict[str, Any]],
    probability_rows: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    selected: dict[str, dict[str, Any]] = {}
    dan_candidates = [row for row in candidates if row["proposed_type"] == "DAN_CHIEU"]
    for row in _round_robin_document_sample(
        dan_candidates,
        config.sampling.dan_chieu_mentions,
        config.seed,
        "dan-chieu-review",
    ):
        selected[row["candidate_id"]] = _review_projection(row, sample_kind="dan_chieu_candidate")

    for relation_type in (
        "SUA_DOI",
        "BAI_BO",
        "THAY_THE",
        "HUONG_DAN",
        "DINH_NGHIA",
    ):
        rows = [row for row in candidates if row["proposed_type"] == relation_type]
        positives = [row for row in rows if row["promotion_status"] == "auto_accepted"]
        hard_negatives = [row for row in rows if row["promotion_status"] != "auto_accepted"]
        for row in _stable_sample(
            positives,
            config.sampling.positives_per_relation,
            config.seed,
            f"{relation_type}:positive",
        ):
            selected[row["candidate_id"]] = _review_projection(
                row, sample_kind="predicted_positive"
            )
        for row in _stable_sample(
            hard_negatives,
            config.sampling.negatives_per_relation,
            config.seed,
            f"{relation_type}:hard-negative",
        ):
            selected[row["candidate_id"]] = _review_projection(row, sample_kind="hard_negative")

    for row in _stable_sample(
        probability_rows,
        config.sampling.dan_chieu_probability_sentences,
        config.seed,
        "probability-sentences",
    ):
        selected[row["candidate_id"]] = dict(row)

    return sorted(
        selected.values(),
        key=lambda row: (
            row["sample_kind"],
            _doc_sort_key(row["source_doc_name"]),
            int(row["mention_start"]),
            row["candidate_id"],
        ),
    )


def _review_projection(
    candidate: dict[str, Any],
    *,
    sample_kind: str,
) -> dict[str, Any]:
    return {
        "candidate_id": candidate["candidate_id"],
        "sample_kind": sample_kind,
        "source_doc_name": candidate["source_doc_name"],
        "proposed_type": candidate["proposed_type"],
        "from_id": candidate.get("from_id"),
        "to_id": candidate.get("to_id"),
        "source_provision_id": candidate.get("source_provision_id"),
        "mention_start": candidate["mention_start"],
        "mention_end": candidate["mention_end"],
        "mention_text": candidate["mention_text"],
        "context": candidate["context"],
        "promotion_status": candidate["promotion_status"],
        "resolution_status": candidate["resolution_status"],
        "classification_reason": candidate["classification_reason"],
        "abstention_reason": candidate.get("abstention_reason", ""),
    }


def _review_template_hash(rows: list[dict[str, Any]]) -> str:
    immutable = [
        {
            key: value
            for key, value in row.items()
            if key not in {"review_status", "reviewer", "review_notes"}
        }
        for row in rows
    ]
    return canonical_json_hash(immutable)


def _load_review_decisions(
    review_path: Path | None,
    *,
    expected_template_hash: str,
    known_candidate_ids: set[str],
) -> dict[str, dict[str, Any]]:
    if review_path is None:
        return {}
    if not review_path.exists():
        raise RelationBuildError(f"Relation review YAML does not exist: {review_path}")
    try:
        loaded = yaml.safe_load(review_path.read_text(encoding="utf-8"))
    except yaml.YAMLError as error:
        raise RelationBuildError(f"Invalid relation review YAML: {error}") from error
    if not isinstance(loaded, dict):
        raise RelationBuildError("Relation review YAML root must be an object")
    if loaded.get("template_sha256") != expected_template_hash:
        raise RelationBuildError(
            "Relation review YAML template_sha256 is stale or belongs to another stage"
        )
    raw_decisions = loaded.get("decisions", {})
    if not isinstance(raw_decisions, dict):
        raise RelationBuildError("Relation review YAML decisions must be an object")
    unknown = sorted(set(raw_decisions) - known_candidate_ids)
    if unknown:
        raise RelationBuildError(
            f"Relation review YAML contains unknown candidate IDs: {unknown[:5]}"
        )
    decisions: dict[str, dict[str, Any]] = {}
    for candidate_id, raw in raw_decisions.items():
        if not isinstance(raw, dict):
            raise RelationBuildError(f"Review decision {candidate_id} must be an object")
        action = str(raw.get("action", "")).strip().lower()
        if not action:
            continue
        if action not in {"approve", "reject", "retarget"}:
            raise RelationBuildError(
                f"Review decision {candidate_id} has invalid action {action!r}"
            )
        decisions[candidate_id] = {
            "action": action,
            "to_id": raw.get("to_id"),
            "relation_type": raw.get("relation_type"),
            "reviewer": str(raw.get("reviewer", "")).strip(),
            "notes": str(raw.get("notes", "")).strip(),
        }
    return decisions


def _apply_review_decisions(
    accumulator: BuildAccumulator,
    decisions: dict[str, dict[str, Any]],
    config: RelationConfig,
    indexes: RelationIndexes,
) -> None:
    candidates_by_id = {
        candidate["candidate_id"]: candidate for candidate in accumulator.candidates
    }
    concept_ids = {concept["id"] for concept in accumulator.concepts}
    existing_auto_ids = {edge["id"] for edge in accumulator.edges}
    del existing_auto_ids
    for candidate_id, decision in decisions.items():
        candidate = candidates_by_id.get(candidate_id)
        if candidate is None:
            # Probability samples are known to the template but never materializable.
            if candidate_id.startswith("probability:") and decision["action"] == "reject":
                continue
            raise RelationBuildError(
                f"Cannot {decision['action']} non-relation review row {candidate_id}"
            )
        action = decision["action"]
        candidate["review_status"] = "approved" if action in {"approve", "retarget"} else "rejected"
        candidate["reviewer"] = decision["reviewer"]
        candidate["review_notes"] = decision["notes"]
        if action == "reject":
            accumulator.edges = [
                edge for edge in accumulator.edges if not _edge_matches_candidate(edge, candidate)
            ]
            candidate["promotion_status"] = "review_rejected"
            continue

        if decision.get("relation_type"):
            relation_type = str(decision["relation_type"]).upper()
            if relation_type not in LOCKED_RELATIONS:
                raise RelationBuildError(
                    f"Review retarget uses unsupported relation {relation_type!r}"
                )
            candidate["proposed_type"] = relation_type
        if action == "retarget":
            to_id = decision.get("to_id")
            if not isinstance(to_id, str) or (
                to_id not in indexes.nodes_by_id and to_id not in concept_ids
            ):
                raise RelationBuildError(
                    f"Review retarget {candidate_id} has unknown to_id {to_id!r}"
                )
            candidate["to_id"] = to_id
            candidate["target_doc_name"] = (
                indexes.nodes_by_id[to_id].get("doc_name")
                if to_id in indexes.nodes_by_id
                else candidate["source_doc_name"]
            )
            candidate["resolution_status"] = "review_retargeted"
            candidate["resolution_rule"] = "resolve:review_retarget"
            candidate["rule_id"] = f"{candidate['classification_rule']}+resolve:review_retarget"
        relation_type = candidate["proposed_type"]
        if relation_type == "DINH_NGHIA":
            from_node = indexes.nodes_by_id.get(str(candidate.get("from_id")))
            endpoint_error = (
                ""
                if from_node
                and from_node["node_type"] in config.endpoint_matrix["DINH_NGHIA"].from_types
                and candidate.get("to_id") in concept_ids
                else "DINH_NGHIA review endpoint is outside the concept contract"
            )
        else:
            endpoint_error = _candidate_endpoint_error(candidate, relation_type, indexes, config)
        source_error = _source_policy_error(candidate, relation_type, indexes)
        self_error = _self_relation_error(candidate, relation_type)
        if endpoint_error or source_error or self_error:
            raise RelationBuildError(
                f"Review decision {candidate_id} violates endpoint contract: "
                f"{endpoint_error or source_error or self_error}"
            )
        accumulator.edges = [
            edge for edge in accumulator.edges if not _edge_matches_candidate(edge, candidate)
        ]
        accumulator.edges.append(_edge_from_candidate(candidate, config, review_status="approved"))
        candidate["promotion_status"] = "review_approved"


def _edge_matches_candidate(
    edge: dict[str, Any],
    candidate: dict[str, Any],
) -> bool:
    mention_ids = {
        span.get("mention_id") for span in edge.get("evidence_spans", []) if isinstance(span, dict)
    }
    return candidate.get("mention_id") in mention_ids


def _merge_semantic_edges(edges: list[dict[str, Any]]) -> list[dict[str, Any]]:
    merged: dict[
        tuple[str, str, str, str, str],
        dict[str, Any],
    ] = {}
    for edge in sorted(edges, key=_edge_sort_key):
        key = (
            edge["type"],
            edge["from_id"],
            edge["to_id"],
            edge["source_doc_id"],
            edge["pham_vi"],
        )
        if key not in merged:
            merged[key] = dict(edge)
            merged[key]["evidence_spans"] = list(edge["evidence_spans"])
            continue
        current = merged[key]
        current["evidence_spans"].extend(edge["evidence_spans"])
        current["rule_id"] = "+".join(
            sorted(set(str(current["rule_id"]).split("+")) | set(str(edge["rule_id"]).split("+")))
        )
        statuses = {current["review_status"], edge["review_status"]}
        current["review_status"] = "approved" if "approved" in statuses else "auto_accepted"
    for edge in merged.values():
        evidence_by_id = {
            (
                row["source_doc_id"],
                row["start"],
                row["end"],
                row["mention_id"],
            ): row
            for row in edge["evidence_spans"]
        }
        edge["evidence_spans"] = sorted(
            evidence_by_id.values(),
            key=lambda row: (row["source_doc_id"], row["start"], row["end"]),
        )
    return sorted(merged.values(), key=_edge_sort_key)


def _edge_exclusion_key(edge: dict[str, Any]) -> tuple[str, str, str, str, str]:
    return (
        str(edge["type"]),
        str(edge["from_id"]),
        str(edge["to_id"]),
        str(edge["source_doc_id"]),
        str(edge["pham_vi"]),
    )


def _candidate_exclusion_key(candidate: dict[str, Any]) -> tuple[str, str, str, str, str]:
    return (
        str(candidate["proposed_type"]),
        str(candidate["from_id"]),
        str(candidate["to_id"]),
        str(candidate["source_doc_id"]),
        str(candidate["pham_vi"]),
    )


def _apply_relation_exclusions(
    edges: list[dict[str, Any]],
    exclusions: Sequence[RelationExclusion],
    candidates: list[dict[str, Any]],
    selected_doc_names: set[str],
) -> list[dict[str, Any]]:
    """Drop merged edges that a reviewed RelationExclusion identifies as wrong.

    Each exclusion targets exactly one merged-edge key (see
    RelationExclusion in models.py). A key that matches zero edges means the
    exclusion is stale (the underlying candidates no longer produce that
    edge) and the build fails loudly instead of silently no-op'ing — unless
    the exclusion's source document is outside this build's corpus (e.g. the
    smaller audit-stage gold sample), in which case it cannot possibly match
    and is skipped rather than treated as stale.
    """

    if not exclusions:
        return edges
    applicable = [
        row
        for row in exclusions
        if row.source_doc_id.removeprefix("van_ban:") in selected_doc_names
    ]
    excluded_keys = {
        (row.type, row.from_id, row.to_id, row.source_doc_id, row.pham_vi) for row in applicable
    }
    matched_keys: set[tuple[str, str, str, str, str]] = set()
    kept: list[dict[str, Any]] = []
    for edge in edges:
        key = _edge_exclusion_key(edge)
        if key in excluded_keys:
            matched_keys.add(key)
            continue
        kept.append(edge)
    stale = excluded_keys - matched_keys
    if stale:
        raise RelationBuildError(
            f"Relation exclusion(s) no longer match any merged edge (stale): {sorted(stale)}"
        )
    for candidate in candidates:
        if candidate["proposed_type"] not in LOCKED_RELATIONS:
            continue
        if _candidate_exclusion_key(candidate) in matched_keys:
            candidate["review_status"] = "rejected"
            candidate["promotion_status"] = "context_excluded"
    return kept


def _prune_and_merge_concepts(
    concepts: list[dict[str, Any]],
    edges: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    referenced = {edge["to_id"] for edge in edges if edge["type"] == "DINH_NGHIA"}
    merged: dict[str, dict[str, Any]] = {}
    for concept in concepts:
        if concept["id"] not in referenced:
            continue
        if concept["id"] not in merged:
            merged[concept["id"]] = dict(concept)
            merged[concept["id"]]["surface_forms"] = list(concept["surface_forms"])
            merged[concept["id"]]["source_doc_ids"] = list(concept["source_doc_ids"])
            merged[concept["id"]]["evidence_spans"] = list(concept["evidence_spans"])
            continue
        current = merged[concept["id"]]
        current["surface_forms"].extend(concept["surface_forms"])
        current["source_doc_ids"].extend(concept["source_doc_ids"])
        current["evidence_spans"].extend(concept["evidence_spans"])
    for concept in merged.values():
        concept["surface_forms"] = sorted(set(concept["surface_forms"]))
        concept["source_doc_ids"] = sorted(
            set(concept["source_doc_ids"]),
            key=lambda value: _doc_sort_key(value.split(":", 1)[1]),
        )
        evidence_by_key = {
            (row["source_doc_id"], row["start"], row["end"]): row
            for row in concept["evidence_spans"]
        }
        concept["evidence_spans"] = sorted(
            evidence_by_key.values(),
            key=lambda row: (row["source_doc_id"], row["start"], row["end"]),
        )
    return sorted(merged.values(), key=lambda row: row["id"])


def _decorate_review_rows(
    rows: list[dict[str, Any]],
    decisions: dict[str, dict[str, Any]],
) -> list[dict[str, Any]]:
    decorated: list[dict[str, Any]] = []
    for row in rows:
        result = dict(row)
        decision = decisions.get(row["candidate_id"])
        if decision:
            result["review_status"] = (
                "approved" if decision["action"] in {"approve", "retarget"} else "rejected"
            )
            result["reviewer"] = decision["reviewer"]
            result["review_notes"] = decision["notes"]
            result["review_action"] = decision["action"]
        elif row.get("promotion_status") == "auto_accepted":
            result["review_status"] = "auto_accepted"
            result["reviewer"] = ""
            result["review_notes"] = ""
            result["review_action"] = ""
        else:
            result["review_status"] = "pending"
            result["reviewer"] = ""
            result["review_notes"] = ""
            result["review_action"] = ""
        decorated.append(result)
    return decorated


def _write_relation_outputs(
    *,
    accumulator: BuildAccumulator,
    concepts: list[dict[str, Any]],
    edges: list[dict[str, Any]],
    review_rows: list[dict[str, Any]],
    template_hash: str,
) -> dict[str, Path]:
    paths = {
        "concepts": RELATION_DIR / "nodes.concepts.jsonl",
        "edges": RELATION_DIR / "edges.relations.jsonl",
        "candidates": RELATION_DIR / "relation_candidates.jsonl",
        "unresolved": RELATION_DIR / "unresolved_references.jsonl",
        "transitions": RELATION_DIR / "transition_candidates.jsonl",
        "dan_chieu_audit": RELATION_DIR / "dan_chieu_audit.csv",
        "review": RELATION_DIR / "relation_review.csv",
        "review_yaml": RELATION_DIR / "relation_review.template.yaml",
        "context_audit": RELATION_DIR / "relation_context_audit.csv",
    }
    write_jsonl(paths["concepts"], concepts)
    write_jsonl(paths["edges"], edges)
    write_jsonl(paths["candidates"], accumulator.candidates)
    write_jsonl(paths["unresolved"], accumulator.unresolved)
    write_jsonl(paths["transitions"], accumulator.transitions)
    write_csv(
        paths["context_audit"],
        accumulator.remediation_audit,
        [
            "id",
            "type",
            "from_id",
            "to_id",
            "source_doc_name",
            "source_provision_id",
            "source_article_id",
            "decision",
            "review_status",
            "reviewer",
            "notes",
        ],
    )
    dan_chieu_rows = [
        row
        for row in review_rows
        if row["sample_kind"] in {"dan_chieu_candidate", "probability_sentence"}
    ]
    review_fields = [
        "candidate_id",
        "sample_kind",
        "source_doc_name",
        "proposed_type",
        "from_id",
        "to_id",
        "source_provision_id",
        "mention_start",
        "mention_end",
        "mention_text",
        "promotion_status",
        "resolution_status",
        "classification_reason",
        "abstention_reason",
        "context",
        "review_status",
        "review_action",
        "reviewer",
        "review_notes",
    ]
    write_csv(paths["dan_chieu_audit"], dan_chieu_rows, review_fields)
    write_csv(paths["review"], review_rows, review_fields)
    template = {
        "schema_version": "1.0",
        "template_sha256": template_hash,
        "instructions": (
            "Set action to approve, reject, or retarget. Retarget requires a real "
            "Phase 1 to_id and may set relation_type within the endpoint matrix. "
            "Probability samples should normally be rejected when no relation exists."
        ),
        "decisions": {
            row["candidate_id"]: {
                "action": "",
                "to_id": "",
                "relation_type": "",
                "reviewer": "",
                "notes": "",
            }
            for row in review_rows
        },
    }
    write_text(
        paths["review_yaml"],
        yaml.safe_dump(template, allow_unicode=True, sort_keys=False),
    )
    return paths


def _capture_legacy_self_modification_audit(
    indexes: RelationIndexes,
    contexts: RelationContexts,
    *,
    enabled: bool,
) -> list[dict[str, Any]]:
    """Freeze the pre-remediation self-edge inventory so every edge has a decision."""

    audit_path = RELATION_DIR / "relation_context_audit.csv"
    if audit_path.exists():
        rows = _read_csv_rows(audit_path)
        if rows:
            return rows
    if not enabled:
        return []
    edge_path = RELATION_DIR / "edges.relations.jsonl"
    if not edge_path.exists():
        return []
    context_keys = {
        (row.source_doc_name, row.component_key, _normalize_identifier(row.article)): row
        for row in contexts.contexts
    }
    results: list[dict[str, Any]] = []
    for edge in _read_jsonl(edge_path):
        if edge.get("type") not in {"SUA_DOI", "BAI_BO", "THAY_THE"}:
            continue
        source_doc = str(edge.get("source_doc_id") or "").removeprefix("van_ban:")
        target = indexes.nodes_by_id.get(str(edge.get("to_id") or ""))
        if target is None or str(target.get("doc_name")) != source_doc:
            continue
        source_node = indexes.nodes_by_id.get(str(edge.get("source_provision_id") or ""))
        source_article_id = ""
        component = "main"
        article = ""
        if source_node is not None:
            component = str(source_node.get("component_key") or "main")
            if source_node["node_type"] == "Dieu":
                article = _normalize_identifier(source_node.get("so"))
                source_article_id = source_node["id"]
            elif source_node["node_type"] == "Diem":
                article, _clause = _article_clause_from_node_id(source_node["id"])
                source_article_id = f"dieu:{source_doc}:{component}:{article}"
            else:
                article = _article_from_node_id(source_node["id"])
                source_article_id = f"dieu:{source_doc}:{component}:{article}"
        context = context_keys.get((source_doc, component, article))
        decision = (
            "retarget_via_reviewed_governing_context"
            if context is not None
            else "quarantine_unapproved_self_modification"
        )
        notes = (
            f"Retarget unqualified mention to {context.target_doc_name} "
            f"({context.target_document_number}) within {source_article_id}."
            if context is not None
            else "No reviewed governing target or self-edge allowlist; keep outside graph."
        )
        results.append(
            {
                "id": edge["id"],
                "type": edge["type"],
                "from_id": edge["from_id"],
                "to_id": edge["to_id"],
                "source_doc_name": source_doc,
                "source_provision_id": edge.get("source_provision_id") or "",
                "source_article_id": source_article_id,
                "decision": decision,
                "review_status": "approved",
                "reviewer": "Codex-assisted",
                "notes": notes,
            }
        )
    results.sort(key=lambda row: (row["source_doc_name"], row["type"], row["id"]))
    return results


def write_codex_assisted_relation_review(
    *,
    target: Path | None = None,
    overwrite: bool = False,
) -> dict[str, Any]:
    """Write conservative hash-bound audit decisions for the current full build."""

    template_path = RELATION_DIR / "relation_review.template.yaml"
    review_path = RELATION_DIR / "relation_review.csv"
    if not template_path.exists() or not review_path.exists():
        raise RelationBuildError("Run a full relation build before writing Codex-assisted review")
    output = target or (POC_ROOT / "reviews" / "relation_review_codex_assisted.yaml")
    if output.exists() and not overwrite:
        raise RelationBuildError(f"Refusing to overwrite existing Codex-assisted review: {output}")
    template = yaml.safe_load(template_path.read_text(encoding="utf-8"))
    if not isinstance(template, dict):
        raise RelationBuildError("Generated relation review template is invalid")
    rows = _read_csv_rows(review_path)
    decisions: dict[str, dict[str, str]] = {}
    for row in rows:
        candidate_id = row["candidate_id"]
        promotion = row.get("promotion_status", "")
        sample_kind = row.get("sample_kind", "")
        if sample_kind == "probability_sentence":
            action = "reject"
            notes = "No explicit reference/relation marker in probability sample."
        elif promotion == "auto_accepted":
            action = "approve"
            notes = "Codex-assisted confirmation of deterministic strong rule and unique endpoint."
        else:
            action = "reject"
            notes = (
                "Conservative abstention retained; target/source or operative "
                "classification is not uniquely supported."
            )
        decisions[candidate_id] = {
            "action": action,
            "to_id": "",
            "relation_type": "",
            "reviewer": "Codex-assisted",
            "notes": notes,
        }
    payload = {
        "schema_version": "1.0",
        "template_sha256": template["template_sha256"],
        "review_method": "Codex-assisted conservative sampled audit",
        "independent_legal_signoff": False,
        "decisions": decisions,
    }
    write_text(
        output,
        yaml.safe_dump(payload, allow_unicode=True, sort_keys=False),
    )
    return {
        "path": str(output),
        "decision_count": len(decisions),
        "template_sha256": template["template_sha256"],
        "independent_legal_signoff": False,
    }


def freeze_codex_assisted_relation_gold(
    config: RelationConfig,
    *,
    overwrite: bool = False,
) -> dict[str, Any]:
    """Freeze current materialized relations as non-independent regression gold."""

    run_path = RELATION_DIR / "relation_run.json"
    edge_path = RELATION_DIR / "edges.relations.jsonl"
    concept_path = RELATION_DIR / "nodes.concepts.jsonl"
    if not run_path.exists() or not edge_path.exists() or not concept_path.exists():
        raise RelationBuildError("Run a full relation build before freezing gold")
    run = load_json(run_path)
    if not isinstance(run, dict) or run.get("stage") != "full":
        raise RelationBuildError("Relation gold can only be frozen from a full build")
    if RELATION_GOLD_PATH.exists() and not overwrite:
        raise RelationBuildError(f"Relation gold already exists: {RELATION_GOLD_PATH}")
    manifest = load_json(RELATION_GOLD_MANIFEST_PATH)
    if not isinstance(manifest, dict):
        raise RelationBuildError("Relation gold manifest is invalid")
    split_by_doc = {row["doc_name"]: row["split"] for row in manifest["documents"]}
    edges = _read_jsonl(edge_path)
    concepts = {row["id"]: row for row in _read_jsonl(concept_path)}
    rows: list[dict[str, Any]] = []
    referenced_concepts: set[str] = set()
    for edge in edges:
        doc_name = edge["source_doc_id"].split(":", 1)[1]
        if doc_name not in split_by_doc:
            continue
        rows.append(
            {
                "record_type": "edge",
                "doc_name": doc_name,
                "split": split_by_doc[doc_name],
                "id": edge["id"],
                "type": edge["type"],
                "from_id": edge["from_id"],
                "to_id": edge["to_id"],
                "source_provision_id": edge.get("source_provision_id"),
                "pham_vi": edge["pham_vi"],
                "evidence_spans": edge["evidence_spans"],
            }
        )
        if edge["type"] == "DINH_NGHIA":
            referenced_concepts.add(edge["to_id"])
    for concept_id in sorted(referenced_concepts):
        concept = concepts[concept_id]
        source_docs = [value.split(":", 1)[1] for value in concept["source_doc_ids"]]
        eligible = sorted(
            (doc for doc in source_docs if doc in split_by_doc),
            key=_doc_sort_key,
        )
        if not eligible:
            continue
        doc_name = eligible[0]
        rows.append(
            {
                "record_type": "concept",
                "doc_name": doc_name,
                "split": split_by_doc[doc_name],
                "id": concept["id"],
                "term_normalized": concept["term_normalized"],
            }
        )
    rows.sort(key=_gold_sort_key)
    write_jsonl(RELATION_GOLD_PATH, rows)
    manifest["gold_frozen_at"] = utc_now_iso()
    manifest["gold_record_count"] = len(rows)
    manifest["gold_sha256"] = sha256_file(RELATION_GOLD_PATH)
    manifest["relation_run_hash"] = run["deterministic_output_hash"]
    manifest["evaluation_scope"] = (
        "Codex-assisted regression/integrity; not independent legal accuracy"
    )
    manifest["independent_accuracy_evaluation"] = False
    manifest["maximum_claim"] = "TECHNICAL_PASS"
    write_json(RELATION_GOLD_MANIFEST_PATH, manifest)
    return {
        "path": str(RELATION_GOLD_PATH),
        "record_count": len(rows),
        "sha256": sha256_file(RELATION_GOLD_PATH),
        "independent_accuracy_evaluation": False,
    }


def _validate_hierarchy_input(
    config: HierarchyConfig,
    *,
    expected_document_count: int,
) -> dict[str, Any]:
    run_path = HIERARCHY_DIR / "hierarchy_run.json"
    required = {
        "nodes": HIERARCHY_DIR / "nodes.base.jsonl",
        "edges": HIERARCHY_DIR / "edges.hierarchy.jsonl",
        "components": HIERARCHY_DIR / "components.jsonl",
        "run": run_path,
    }
    missing = [str(path) for path in required.values() if not path.exists()]
    if missing:
        raise RelationBuildError(f"Phase 1 hierarchy outputs are missing: {missing}")
    run = load_json(run_path)
    if not isinstance(run, dict):
        raise RelationBuildError("Phase 1 hierarchy_run.json must be an object")
    if run.get("stage") != "full":
        raise RelationBuildError("Phase 2 requires a full Phase 1 hierarchy run")
    if run.get("document_count") != expected_document_count:
        raise RelationBuildError("Phase 1 hierarchy document count differs from Phase 2 contract")
    if run.get("rule_version") != config.rule_version:
        raise RelationBuildError("Phase 1 hierarchy rule version differs from the locked config")
    if not run.get("offline_rerun", {}).get("content_hash_match"):
        raise RelationBuildError("Phase 1 hierarchy must pass an offline deterministic rerun")
    actual_hashes = {key: sha256_file(path) for key, path in required.items() if key != "run"}
    declared_hashes = run.get("output_sha256", {})
    for key in ("nodes", "edges", "components"):
        if declared_hashes.get(key) != actual_hashes[key]:
            raise RelationBuildError(
                f"Phase 1 hierarchy file changed after its run manifest: {key}"
            )
    return {
        "deterministic_output_hash": run.get("deterministic_output_hash"),
        "document_count": run.get("document_count"),
        "rule_version": run.get("rule_version"),
        "file_sha256": actual_hashes,
    }


def _validate_relation_manifest(
    manifest: Any,
    config: RelationConfig,
    metadata: dict[str, dict[str, Any]],
    core_config: CoreConfig,
) -> None:
    if not isinstance(manifest, dict):
        raise RelationBuildError("Relation gold manifest must be an object")
    documents = manifest.get("documents")
    if not isinstance(documents, list):
        raise RelationBuildError("Relation gold manifest documents must be a list")
    expected_count = 3 * config.sampling.gold_documents_per_domain
    if len(documents) != expected_count:
        raise RelationBuildError(f"Relation gold manifest must contain {expected_count} documents")
    doc_names = [str(row.get("doc_name", "")) for row in documents]
    if len(set(doc_names)) != len(doc_names):
        raise RelationBuildError("Relation gold manifest must split on unique documents")
    if set(doc_names) - set(metadata):
        raise RelationBuildError("Relation gold manifest contains documents outside Phase 0 corpus")
    for domain in ("lao_dong", "giao_thong", "dat_dai"):
        domain_rows = [row for row in documents if row.get("domain") == domain]
        if len(domain_rows) != config.sampling.gold_documents_per_domain:
            raise RelationBuildError(
                f"Relation gold manifest must contain "
                f"{config.sampling.gold_documents_per_domain} documents for {domain}"
            )
        dev_count = sum(row.get("split") == "dev" for row in domain_rows)
        expected_dev = round(
            config.sampling.gold_documents_per_domain * config.sampling.dev_fraction
        )
        if dev_count != expected_dev:
            raise RelationBuildError(
                f"Relation gold manifest has invalid dev/test split for {domain}"
            )
    if manifest.get("documents_sha256") != canonical_json_hash(documents):
        raise RelationBuildError("Relation gold manifest document hash does not match its contents")
    number_to_doc = {
        number: doc_name
        for doc_name, row in metadata.items()
        for number in ensure_doc_number_list(row.get("doc_number_list"))
    }
    missing_core = [
        core.canonical_number
        for core in core_config.documents
        if core.required
        and number_to_doc.get(normalize_doc_number(core.canonical_number)) not in set(doc_names)
    ]
    if missing_core:
        raise RelationBuildError(
            f"Relation gold manifest is missing required core documents: {missing_core}"
        )


def _parse_extracted_json(value: Any, doc_name: str) -> dict[str, Any]:
    if not isinstance(value, str):
        raise RelationBuildError(f"{doc_name}: extracted_json is null")
    try:
        loaded = json.loads(value)
    except json.JSONDecodeError as error:
        raise RelationBuildError(f"{doc_name}: invalid extracted_json: {error}") from error
    if not isinstance(loaded, dict) or str(loaded.get("doc_id")) != doc_name:
        raise RelationBuildError(f"{doc_name}: extracted_json doc_id mismatch")
    return loaded


def _require_text(value: Any, doc_name: str) -> str:
    if not isinstance(value, str) or not value:
        raise RelationBuildError(f"{doc_name}: markdown is null or empty")
    return value


def _nested_identifiers(
    prefix: str,
    prefix_pattern: re.Pattern[str],
    identifier_pattern: re.Pattern[str],
) -> list[tuple[str, int, int]]:
    match = prefix_pattern.search(prefix)
    if not match:
        return []
    result: list[tuple[str, int, int]] = []
    values = match.group("values")
    for identifier in identifier_pattern.finditer(values):
        result.append(
            (
                _normalize_identifier(identifier.group()),
                match.start("values") + identifier.start(),
                match.start("values") + identifier.end(),
            )
        )
    # Return positions relative to the article marker (the end of ``prefix``).
    prefix_absolute_offset = -len(prefix)
    return [
        (
            value,
            prefix_absolute_offset + start,
            prefix_absolute_offset + end,
        )
        for value, start, end in result
    ]


def _nearest_document_number(
    sentence_text: str,
    *,
    anchor_start: int,
    anchor_end: int,
) -> str | None:
    matches = list(DOC_NUMBER_RE.finditer(sentence_text))
    if not matches:
        return None
    ranked = sorted(
        matches,
        key=lambda match: (
            _span_distance(
                anchor_start,
                anchor_end,
                match.start("number"),
                match.end("number"),
            ),
            match.start(),
        ),
    )
    best_distance = _span_distance(
        anchor_start,
        anchor_end,
        ranked[0].start("number"),
        ranked[0].end("number"),
    )
    tied = [
        match
        for match in ranked
        if _span_distance(
            anchor_start,
            anchor_end,
            match.start("number"),
            match.end("number"),
        )
        == best_distance
    ]
    if len(tied) > 1:
        return None
    return normalize_doc_number(ranked[0].group("number"))


def _nearest_alias(
    sentence_text: str,
    *,
    anchor_start: int,
    raw_aliases: dict[str, list[str]],
) -> str | None:
    matches: list[tuple[int, int, str]] = []
    for alias in raw_aliases:
        for match in re.finditer(re.escape(alias), sentence_text, re.IGNORECASE):
            matches.append(
                (
                    abs(match.start() - anchor_start),
                    match.start(),
                    alias,
                )
            )
    if not matches:
        return None
    return min(matches)[2]


def _nearest_relative_kind(
    sentence_text: str,
    *,
    anchor_start: int,
) -> str | None:
    matches = list(RELATIVE_DOCUMENT_RE.finditer(sentence_text))
    if not matches:
        return None
    match = min(matches, key=lambda row: (abs(row.start() - anchor_start), row.start()))
    return match.group("kind")


def _add_mention(
    mentions: dict[
        tuple[int, int, str | None, str | None, str | None, str | None],
        ReferenceMention,
    ],
    *,
    doc_name: str,
    text: str,
    start: int,
    end: int,
    sentence: SentenceSpan,
    context_start: int,
    context_end: int,
    article: str | None = None,
    clause: str | None = None,
    point: str | None = None,
    document_number: str | None = None,
    alias: str | None = None,
    relative_kind: str | None = None,
    source_signal: str,
) -> None:
    if start < 0 or end <= start or end > len(text):
        return
    key = (start, end, article, clause, point, document_number)
    existing = mentions.get(key)
    signals = tuple(sorted(set(existing.source_signal if existing else ()) | {source_signal}))
    mentions[key] = ReferenceMention(
        mention_id=_mention_id(doc_name, start, end),
        doc_name=doc_name,
        start=start,
        end=end,
        text=text[start:end],
        sentence_start=sentence.start,
        sentence_end=sentence.end,
        context_start=context_start,
        context_end=context_end,
        article=article,
        clause=clause,
        point=point,
        document_number=document_number,
        alias=alias,
        relative_kind=relative_kind,
        source_signal=signals,
    )


def _merge_source_signal(
    mentions: dict[
        tuple[int, int, str | None, str | None, str | None, str | None],
        ReferenceMention,
    ],
    start: int,
    end: int,
    signal: str,
) -> None:
    for key, mention in list(mentions.items()):
        if mention.start < end and start < mention.end:
            mentions[key] = ReferenceMention(
                **{
                    **mention.__dict__,
                    "source_signal": tuple(sorted(set(mention.source_signal) | {signal})),
                }
            )


def _overlaps_existing(
    mentions: Iterable[ReferenceMention],
    start: int,
    end: int,
) -> bool:
    return any(mention.start < end and start < mention.end for mention in mentions)


def _sentence_index_for_span(
    sentences: list[SentenceSpan],
    start: int,
    end: int,
) -> int | None:
    for index, sentence in enumerate(sentences):
        if sentence.start <= start and end <= sentence.end:
            return index
    return None


def _mention_id(doc_name: str, start: int, end: int) -> str:
    digest = hashlib.sha256(f"{doc_name}\x1f{start}\x1f{end}".encode()).hexdigest()
    return f"mention:{doc_name}:{digest[:20]}"


def _evidence_span(
    *,
    doc_name: str,
    text: str,
    start: int,
    end: int,
    mention_id: str,
) -> dict[str, Any]:
    return {
        "mention_id": mention_id,
        "source_doc_id": f"van_ban:{doc_name}",
        "start": start,
        "end": end,
        "text": text[start:end],
        "text_sha256": hashlib.sha256(text[start:end].encode("utf-8")).hexdigest(),
    }


def _component_at(
    components: list[dict[str, Any]],
    position: int,
) -> str:
    containing = [
        component
        for component in components
        if int(component["start"]) <= position < int(component["end"])
    ]
    if not containing:
        return "main"
    return max(containing, key=lambda row: int(row["start"]))["component_key"]


def _resolve_endpoint_id(
    indexes: RelationIndexes,
    *,
    doc_name: str,
    component_key: str,
    article: str | None,
    clause: str | None,
    point: str | None,
) -> str | None:
    if article is None:
        node_id = f"van_ban:{doc_name}"
        return node_id if node_id in indexes.nodes_by_id else None
    normalized_article = _normalize_identifier(article)
    if clause is None:
        return indexes.article_ids.get((doc_name, component_key, normalized_article))
    normalized_clause = _normalize_identifier(clause)
    if point is None:
        return indexes.clause_ids.get(
            (doc_name, component_key, normalized_article, normalized_clause)
        )
    return indexes.point_ids.get(
        (
            doc_name,
            component_key,
            normalized_article,
            normalized_clause,
            _normalize_identifier(point),
        )
    )


def _article_from_node_id(node_id: str) -> str:
    parts = node_id.split(":")
    if len(parts) < 6 or parts[0] != "khoan" or parts[1] != "dieu":
        raise RelationBuildError(f"Unexpected Khoan ID: {node_id}")
    return parts[-2]


def _article_clause_from_node_id(node_id: str) -> tuple[str, str]:
    parts = node_id.split(":")
    if len(parts) < 8 or parts[0] != "diem" or parts[1] != "khoan" or parts[2] != "dieu":
        raise RelationBuildError(f"Unexpected Diem ID: {node_id}")
    return parts[-3], parts[-2]


def _article_parent_from_clause_id(node_id: str) -> str:
    if not node_id.startswith("khoan:"):
        raise RelationBuildError(f"Unexpected Khoan ID: {node_id}")
    return node_id.rsplit(":", 1)[0].removeprefix("khoan:")


def _normalize_identifier(value: Any) -> str:
    return normalize_nfc(str(value or "")).casefold().strip()


def _relation_scope(
    mention: ReferenceMention,
    resolution: Resolution,
) -> str:
    if mention.point:
        return "diem"
    if mention.clause:
        return "khoan"
    if mention.article:
        return "dieu"
    if (
        mention.relative_kind
        and normalize_for_match(mention.relative_kind) == "quy chế"
        and resolution.target_component_key
        and resolution.target_component_key != "main"
    ):
        return f"component:{resolution.target_component_key}"
    if resolution.to_id and resolution.to_id.startswith("van_ban:"):
        return "toan_van"
    return "reference"


def _matches_patterns(text: str, patterns: list[str]) -> bool:
    return any(re.search(pattern, text, re.IGNORECASE) for pattern in patterns)


def _span_distance(
    left_start: int,
    left_end: int,
    right_start: int,
    right_end: int,
) -> int:
    if left_start < right_end and right_start < left_end:
        return 0
    if right_end <= left_start:
        return left_start - right_end
    return right_start - left_end


def _unresolved_record(candidate: dict[str, Any]) -> dict[str, Any]:
    return {
        key: candidate.get(key)
        for key in (
            "candidate_id",
            "mention_id",
            "proposed_type",
            "source_doc_id",
            "source_doc_name",
            "source_provision_id",
            "from_id",
            "to_id",
            "mention_start",
            "mention_end",
            "mention_text",
            "article",
            "clause",
            "point",
            "document_number",
            "alias",
            "relative_kind",
            "resolution_status",
            "resolution_rule",
            "resolution_reason",
            "resolution_alternatives",
            "classification_rule",
            "classification_reason",
            "promotion_status",
            "abstention_reason",
            "rule_version",
            "context",
            "evidence_spans",
        )
    }


def _round_robin_document_sample(
    rows: list[dict[str, Any]],
    limit: int,
    seed: int,
    namespace: str,
) -> list[dict[str, Any]]:
    by_doc: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        by_doc[row["source_doc_name"]].append(row)
    for doc_rows in by_doc.values():
        doc_rows.sort(
            key=lambda row: (
                stable_hash(seed, namespace, row["candidate_id"]),
                row["candidate_id"],
            )
        )
    doc_order = sorted(
        by_doc,
        key=lambda doc: (stable_hash(seed, namespace, "doc", doc), doc),
    )
    selected: list[dict[str, Any]] = []
    index = 0
    while len(selected) < limit:
        added = False
        for doc_name in doc_order:
            doc_rows = by_doc[doc_name]
            if index < len(doc_rows):
                selected.append(doc_rows[index])
                added = True
                if len(selected) == limit:
                    break
        if not added:
            break
        index += 1
    return selected


def _stable_sample(
    rows: list[dict[str, Any]],
    limit: int,
    seed: int,
    namespace: str,
) -> list[dict[str, Any]]:
    return sorted(
        rows,
        key=lambda row: (
            stable_hash(seed, namespace, row["candidate_id"]),
            row["candidate_id"],
        ),
    )[:limit]


def _candidate_sort_key(row: dict[str, Any]) -> tuple[Any, ...]:
    return (
        _doc_sort_key(str(row.get("source_doc_name", ""))),
        int(row.get("mention_start", 0)),
        int(row.get("mention_end", 0)),
        str(row.get("proposed_type", "")),
        str(row.get("candidate_id", "")),
    )


def _edge_sort_key(row: dict[str, Any]) -> tuple[Any, ...]:
    return (
        str(row.get("type", "")),
        str(row.get("source_doc_id", "")),
        str(row.get("from_id", "")),
        str(row.get("to_id", "")),
        str(row.get("pham_vi", "")),
        str(row.get("id", "")),
    )


def _gold_sort_key(row: dict[str, Any]) -> tuple[Any, ...]:
    return (
        _doc_sort_key(row["doc_name"]),
        0 if row["record_type"] == "edge" else 1,
        row.get("type", ""),
        row["id"],
    )


def _dedupe_dicts(
    rows: list[dict[str, Any]],
    *,
    key: Any,
) -> list[dict[str, Any]]:
    result: dict[Any, dict[str, Any]] = {}
    for row in rows:
        result[key(row)] = row
    return list(result.values())


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        raise RelationBuildError(f"Required JSONL does not exist: {path}")
    rows: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, start=1):
            if not line.strip():
                continue
            try:
                value = json.loads(line)
            except json.JSONDecodeError as error:
                raise RelationBuildError(f"{path}:{line_number}: invalid JSON: {error}") from error
            if not isinstance(value, dict):
                raise RelationBuildError(f"{path}:{line_number}: expected a JSON object")
            rows.append(value)
    return rows


def _read_csv_rows(path: Path) -> list[dict[str, str]]:
    import csv

    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def _load_prior_relation_run() -> dict[str, Any] | None:
    path = RELATION_DIR / "relation_run.json"
    if not path.exists():
        return None
    loaded = load_json(path)
    return loaded if isinstance(loaded, dict) else None


def _write_phase2_build_report(run: dict[str, Any]) -> None:
    counts = run["counts"]
    edges_by_type = counts["edges_by_type"]
    lines = [
        "# Phase 2 relation build report",
        "",
        f"- Generated: `{run['generated_at']}`",
        f"- Stage: `{run['stage']}`",
        f"- Status: `{run['status']}`",
        f"- Rule version: `{run['rule_version']}`",
        f"- Documents: `{run['document_count']}`",
        f"- Relation edges: `{counts['relation_edges']}`",
        f"- Concept nodes: `{counts['concept_nodes']}`",
        f"- Candidates: `{counts['relation_candidates']}`",
        f"- Unresolved/abstained: `{counts['unresolved_references']}`",
        f"- Transition candidates (not edges): `{counts['transition_candidates']}`",
        f"- Review sample: `{counts['review_sample']}`",
        f"- Review pending: `{counts['review_pending']}`",
        f"- Deterministic output hash: `{run['deterministic_output_hash']}`",
        (
            "- Offline rerun: `MATCH`"
            if run["offline_rerun"]["content_hash_match"]
            else "- Offline rerun: `NOT_YET_CONFIRMED`"
        ),
        "",
        "## Edge counts",
        "",
        *[
            f"- `{relation_type}`: `{edges_by_type[relation_type]}`"
            for relation_type in LOCKED_RELATIONS
        ],
        "",
        "Phase 2 does not materialize CHUYEN_TIEP or any temporal/version edge. "
        "The current audit is Codex-assisted and caps the claim at TECHNICAL_PASS.",
        "",
    ]
    write_text(RELATION_DIR / "phase2_build_report.md", "\n".join(lines))
