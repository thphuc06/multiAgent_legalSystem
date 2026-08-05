"""Deterministic Unicode char-span hierarchy parser for the Phase 1 corpus."""

from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

import polars as pl
import yaml

from legal_poc.errors import HierarchyParseError
from legal_poc.io_utils import (
    canonical_json_hash,
    load_json,
    load_yaml,
    read_csv,
    sha256_file,
    stable_hash,
    utc_now_iso,
    write_csv,
    write_json,
    write_jsonl,
    write_text,
)
from legal_poc.models import HierarchyConfig, SourceConfig
from legal_poc.paths import (
    HIERARCHY_CONFIG_PATH,
    HIERARCHY_DIR,
    HIERARCHY_GOLD_MANIFEST_PATH,
    HIERARCHY_GOLD_PATH,
    POC_ROOT,
    RAW_POC_DIR,
)
from legal_poc.sources import source_file_path

NodeKind = Literal["Dieu", "Khoan", "Diem"]

ARTICLE_RE = re.compile(
    r"(?<![\w])Điều\s+(?P<identifier>\d{1,3}(?:[a-zđ])?)\s*(?P<delimiter>[.:])",
    re.IGNORECASE,
)
CLAUSE_RE = re.compile(
    r"(?<![\w/])(?P<identifier>\d{1,2}(?:[a-z])?)\.(?=\s)",
    re.IGNORECASE,
)
POINT_RE = re.compile(
    r"(?<![\w])(?P<identifier>[a-zđ](?:\d+)?)[.)](?=\s)",
    re.IGNORECASE,
)
HEADING_RE = re.compile(
    r"\b(?P<kind>Chương|Mục)\s+(?P<number>[IVXLCDM]+|\d+[A-Z]?)\b",
    re.IGNORECASE,
)
QUOTE_PAIRS = (("“", "”"), ("„", "”"), ("«", "»"))


@dataclass(frozen=True)
class SentenceSpan:
    start: int
    end: int
    text: str


@dataclass
class Candidate:
    kind: NodeKind
    identifier: str
    start: int
    end: int
    marker: str
    confidence: str
    reason: str
    parent_id: str | None = None
    component_key: str | None = None
    accepted: bool = False
    sample_id: str = ""


@dataclass
class SelectedArticle:
    identifier: str
    marker_start: int
    marker_end: int
    component_key: str
    component_start: int
    delimiter: str


@dataclass
class ParseDocumentResult:
    nodes: list[dict[str, Any]] = field(default_factory=list)
    edges: list[dict[str, Any]] = field(default_factory=list)
    components: list[dict[str, Any]] = field(default_factory=list)
    embedded: list[dict[str, Any]] = field(default_factory=list)
    unparsed: list[dict[str, Any]] = field(default_factory=list)
    review: list[dict[str, Any]] = field(default_factory=list)
    status: str = ""
    diagnostics: dict[str, Any] = field(default_factory=dict)


def load_hierarchy_config() -> HierarchyConfig:
    return HierarchyConfig.model_validate(load_yaml(HIERARCHY_CONFIG_PATH))


def parse_hierarchy(
    source_config: SourceConfig,
    config: HierarchyConfig,
    *,
    stage: Literal["dev", "full"],
    review_path: Path | None = None,
) -> dict[str, Any]:
    """Validate the Phase 0 corpus, parse it, and materialize deterministic outputs."""

    metadata = _load_phase0_metadata(config)
    selected_ids = _stage_document_ids(config, metadata, stage)
    source_rows = _load_source_rows(source_config, selected_ids)
    raw_decisions, supplied_template_hash = _load_review_decisions(review_path)
    baseline_review: list[dict[str, Any]] | None = None
    if review_path is not None:
        baseline_review = []
        for doc_name in sorted(selected_ids, key=_doc_sort_key):
            metadata_row = metadata[doc_name]
            source_row = source_rows[doc_name]
            sentences, _ = _validate_source_document(
                metadata_row,
                source_row,
                source_config,
            )
            baseline = parse_document(
                doc_name=doc_name,
                text=source_row["markdown"],
                sentences=sentences,
                metadata=metadata_row,
                config=config,
                review_decisions={},
                extracted_json=source_row["extracted_json"],
            )
            baseline_review.extend(baseline.review)
        baseline_review.sort(
            key=lambda row: (
                _doc_sort_key(row["doc_name"]),
                row["start"],
                row["kind"],
            )
        )
        _validate_supplied_review(
            review_path=review_path,
            decisions=raw_decisions,
            supplied_template_hash=supplied_template_hash,
            expected_template_hash=_review_template_hash(baseline_review),
            review_rows=baseline_review,
        )

    all_nodes: list[dict[str, Any]] = []
    all_edges: list[dict[str, Any]] = []
    all_components: list[dict[str, Any]] = []
    all_embedded: list[dict[str, Any]] = []
    all_unparsed: list[dict[str, Any]] = []
    all_review: list[dict[str, Any]] = []
    document_statuses: list[dict[str, Any]] = []
    input_checks: list[dict[str, Any]] = []

    for doc_name in sorted(selected_ids, key=_doc_sort_key):
        metadata_row = metadata[doc_name]
        source_row = source_rows[doc_name]
        sentences, input_check = _validate_source_document(
            metadata_row,
            source_row,
            source_config,
        )
        input_checks.append(input_check)
        parsed = parse_document(
            doc_name=doc_name,
            text=source_row["markdown"],
            sentences=sentences,
            metadata=metadata_row,
            config=config,
            review_decisions=raw_decisions,
            extracted_json=source_row["extracted_json"],
        )
        all_nodes.extend(parsed.nodes)
        all_edges.extend(parsed.edges)
        all_components.extend(parsed.components)
        all_embedded.extend(parsed.embedded)
        all_unparsed.extend(parsed.unparsed)
        if baseline_review is None:
            all_review.extend(parsed.review)
        document_statuses.append(
            {
                "doc_name": doc_name,
                "hierarchy_status": parsed.status,
                "node_counts": {
                    kind: sum(node["node_type"] == kind for node in parsed.nodes)
                    for kind in ("VanBan", "Dieu", "Khoan", "Diem")
                },
                "component_count": len(parsed.components),
                "embedded_candidate_count": len(parsed.embedded),
                "abstention_count": len(parsed.review),
                "diagnostics": parsed.diagnostics,
            }
        )

    all_nodes.sort(key=_node_sort_key)
    all_edges.sort(key=lambda row: (row["from_id"], row["to_id"]))
    all_components.sort(key=lambda row: (_doc_sort_key(row["doc_name"]), row["start"]))
    all_embedded.sort(key=lambda row: (_doc_sort_key(row["doc_name"]), row["start"]))
    all_unparsed.sort(key=lambda row: (_doc_sort_key(row["doc_name"]), row["start"], row["kind"]))
    if baseline_review is not None:
        all_review = baseline_review
    else:
        all_review.sort(key=lambda row: (_doc_sort_key(row["doc_name"]), row["start"], row["kind"]))

    review_template_hash = _review_template_hash(all_review)
    if review_path is None:
        _validate_supplied_review(
            review_path=review_path,
            decisions=raw_decisions,
            supplied_template_hash=supplied_template_hash,
            expected_template_hash=review_template_hash,
            review_rows=all_review,
        )
    for row in all_review:
        decision = raw_decisions.get(row["sample_id"], {})
        row["review_status"] = decision.get("status", "pending")
        row["reviewer"] = decision.get("reviewer", "")
        row["review_notes"] = decision.get("notes", "")

    output_paths = _write_hierarchy_outputs(
        nodes=all_nodes,
        edges=all_edges,
        components=all_components,
        embedded=all_embedded,
        unparsed=all_unparsed,
        review=all_review,
        document_statuses=document_statuses,
        review_template_hash=review_template_hash,
    )
    content_hashes = {
        name: sha256_file(path)
        for name, path in output_paths.items()
        if name not in {"review_yaml"}
    }
    deterministic_hash = canonical_json_hash(content_hashes)
    prior_run = _load_prior_run()
    offline_rerun_match = bool(
        prior_run
        and prior_run.get("stage") == stage
        and prior_run.get("deterministic_output_hash") == deterministic_hash
    )
    run = {
        "schema_version": "1.0",
        "generated_at": utc_now_iso(),
        "stage": stage,
        "status": "PARSE_COMPLETE",
        "rule_version": config.rule_version,
        "source_revision": source_config.sources["vbpl"].revision,
        "document_count": len(document_statuses),
        "expected_document_count": (
            config.expected_document_count if stage == "full" else len(selected_ids)
        ),
        "document_statuses": document_statuses,
        "input_validation": {
            "status": "PASS",
            "document_count": len(input_checks),
            "sentence_count": sum(row["sentence_count"] for row in input_checks),
            "nfc_exact_count": sum(row["nfc_exact"] for row in input_checks),
            "raw_hash_match_count": sum(row["raw_hash_match"] for row in input_checks),
            "sentence_span_exact_count": sum(row["sentence_spans_exact"] for row in input_checks),
        },
        "counts": {
            "nodes": len(all_nodes),
            "edges": len(all_edges),
            "components": len(all_components),
            "embedded_provision_candidates": len(all_embedded),
            "unparsed_spans": len(all_unparsed),
            "review_candidates": len(all_review),
            "review_pending": sum(row["review_status"] == "pending" for row in all_review),
            "unstructured_documents": sum(
                row["hierarchy_status"] == "unstructured_no_article" for row in document_statuses
            ),
        },
        "review": {
            "template_sha256": review_template_hash,
            "imported_from": str(review_path) if review_path else None,
            "decision_count": len(raw_decisions),
        },
        "output_files": {name: str(path) for name, path in output_paths.items()},
        "output_sha256": content_hashes,
        "deterministic_output_hash": deterministic_hash,
        "offline_rerun": {
            "comparable_prior_run": prior_run is not None and prior_run.get("stage") == stage,
            "content_hash_match": offline_rerun_match,
        },
        "limitations": [
            "structure_json.sentences is used only for lexical char spans",
            "structure_json metadata/sections and extracted_json entities are not hierarchy",
            "ambiguous candidates are abstained unless a hash-bound YAML decision accepts them",
        ],
    }
    write_json(HIERARCHY_DIR / "hierarchy_run.json", run)
    _write_phase1_parse_report(run)
    return run


def parse_document(
    *,
    doc_name: str,
    text: str,
    sentences: list[SentenceSpan],
    metadata: dict[str, Any],
    config: HierarchyConfig,
    review_decisions: dict[str, dict[str, Any]] | None = None,
    extracted_json: str | None = None,
) -> ParseDocumentResult:
    """Parse one document without reading any dataset hierarchy annotations."""

    decisions = review_decisions or {}
    result = ParseDocumentResult()
    quote_intervals = _quote_intervals(text)
    articles = _select_articles(
        doc_name,
        text,
        sentences,
        quote_intervals,
        config,
        decisions,
        result,
    )
    component_boundaries = _component_boundaries(text, articles)
    article_nodes: list[dict[str, Any]] = []
    article_by_id: dict[str, dict[str, Any]] = {}

    hierarchy_status = "parsed" if articles else "unstructured_no_article"
    van_ban_id = f"van_ban:{doc_name}"
    van_ban_node = {
        "id": van_ban_id,
        "node_type": "VanBan",
        "doc_name": doc_name,
        "component_key": None,
        "so": None,
        "tieu_de": metadata.get("title"),
        "char_start": 0,
        "char_end": len(text),
        "marker_start": None,
        "marker_end": None,
        "heading_path": [],
        "raw_text": text,
        "hierarchy_status": hierarchy_status,
        "version_owner": False,
        "domain_labels": metadata.get("domain_labels", []),
        "source_revision": metadata.get("hf_revision"),
        "raw_sha256": metadata.get("raw_sha256"),
    }
    result.nodes.append(van_ban_node)

    for index, article in enumerate(articles):
        component_end = component_boundaries[article.component_key]["end"]
        next_article_start = component_end
        for later in articles[index + 1 :]:
            if later.component_key == article.component_key:
                next_article_start = later.marker_start
                break
            if later.component_start >= component_end:
                break
        article_id = _article_id(doc_name, article.component_key, article.identifier)
        article_text = text[article.marker_start : next_article_start]
        heading_path = _heading_path(
            text,
            article.marker_start,
            component_boundaries[article.component_key]["start"],
        )
        article_node = {
            "id": article_id,
            "node_type": "Dieu",
            "doc_name": doc_name,
            "component_key": article.component_key,
            "so": article.identifier,
            "tieu_de": None,
            "char_start": article.marker_start,
            "char_end": next_article_start,
            "marker_start": article.marker_start,
            "marker_end": article.marker_end,
            "heading_path": heading_path,
            "raw_text": article_text,
            "hierarchy_status": None,
            "version_owner": False,
            "domain_labels": metadata.get("domain_labels", []),
            "source_revision": metadata.get("hf_revision"),
            "raw_sha256": metadata.get("raw_sha256"),
        }
        article_nodes.append(article_node)
        article_by_id[article_id] = article_node
        result.edges.append(_edge(article_id, van_ban_id))

    for article_node in article_nodes:
        _parse_article_children(
            doc_name=doc_name,
            text=text,
            sentences=sentences,
            article_node=article_node,
            quote_intervals=quote_intervals,
            config=config,
            decisions=decisions,
            result=result,
        )
        article_clauses = [
            node
            for node in result.nodes
            if node["node_type"] == "Khoan"
            and node["id"].startswith(f"khoan:{article_node['id']}:")
        ]
        article_node["tieu_de"] = _extract_article_title(
            text,
            sentences,
            article_node,
            article_clauses,
        )
        article_node["version_owner"] = not article_clauses
    result.nodes.extend(article_nodes)
    result.nodes.sort(key=_node_sort_key)

    for component_key, bounds in component_boundaries.items():
        component_articles = [
            article for article in articles if article.component_key == component_key
        ]
        result.components.append(
            {
                "doc_name": doc_name,
                "component_key": component_key,
                "start": bounds["start"],
                "end": bounds["end"],
                "title": _component_title(text, bounds["start"], component_articles),
                "article_count": len(component_articles),
                "detection_rule": (
                    "document_root"
                    if component_key == "main"
                    else "numbering_restart_after_attached_heading"
                ),
            }
        )
    if not articles:
        result.components = [
            {
                "doc_name": doc_name,
                "component_key": "main",
                "start": 0,
                "end": len(text),
                "title": metadata.get("title"),
                "article_count": 0,
                "detection_rule": "document_root",
            }
        ]
    result.status = hierarchy_status

    extracted_entity_count = None
    if extracted_json:
        try:
            diagnostic = json.loads(extracted_json)
            entities = diagnostic.get("entities", []) if isinstance(diagnostic, dict) else []
            extracted_entity_count = len(entities) if isinstance(entities, list) else None
        except json.JSONDecodeError:
            extracted_entity_count = None
    result.diagnostics = {
        "sentence_count": len(sentences),
        "quote_interval_count": len(quote_intervals),
        "extracted_entity_count_diagnostic_only": extracted_entity_count,
    }
    return result


def freeze_codex_assisted_gold(
    config: HierarchyConfig,
    *,
    overwrite: bool = False,
) -> dict[str, Any]:
    """Freeze the current full parse as a clearly non-independent reviewed gold set."""

    if HIERARCHY_GOLD_PATH.exists() and not overwrite:
        raise HierarchyParseError(
            f"Gold already exists at {HIERARCHY_GOLD_PATH}; refuse to overwrite"
        )
    run_path = HIERARCHY_DIR / "hierarchy_run.json"
    if not run_path.exists():
        raise HierarchyParseError("Run the full hierarchy parser before freezing gold")
    run = load_json(run_path)
    if (
        run.get("stage") != "full"
        or run.get("document_count") != config.expected_document_count
    ):
        raise HierarchyParseError(
            "Gold can only be frozen from a complete config-sized document run"
        )

    gold_docs = {
        document.doc_name: {
            "domain": document.domain,
            "split": document.split,
        }
        for document in config.gold_documents
    }
    nodes = _read_jsonl(HIERARCHY_DIR / "nodes.base.jsonl")
    edges = _read_jsonl(HIERARCHY_DIR / "edges.hierarchy.jsonl")
    components = _read_jsonl(HIERARCHY_DIR / "components.jsonl")
    statuses = _read_jsonl(HIERARCHY_DIR / "document_statuses.jsonl")
    records: list[dict[str, Any]] = []
    for status in statuses:
        doc_name = status["doc_name"]
        if doc_name in gold_docs:
            records.append(
                {
                    "record_type": "document",
                    "doc_name": doc_name,
                    "domain": gold_docs[doc_name]["domain"],
                    "split": gold_docs[doc_name]["split"],
                    "hierarchy_status": status["hierarchy_status"],
                }
            )
    for component in components:
        doc_name = component["doc_name"]
        if doc_name in gold_docs:
            records.append(
                {
                    "record_type": "component",
                    "doc_name": doc_name,
                    "domain": gold_docs[doc_name]["domain"],
                    "split": gold_docs[doc_name]["split"],
                    "component_key": component["component_key"],
                    "start": component["start"],
                    "end": component["end"],
                    "article_count": component["article_count"],
                }
            )
    edge_parent = {edge["from_id"]: edge["to_id"] for edge in edges}
    for node in nodes:
        doc_name = node["doc_name"]
        if doc_name not in gold_docs or node["node_type"] == "VanBan":
            continue
        records.append(
            {
                "record_type": "node",
                "doc_name": doc_name,
                "domain": gold_docs[doc_name]["domain"],
                "split": gold_docs[doc_name]["split"],
                "node_type": node["node_type"],
                "id": node["id"],
                "parent_id": edge_parent.get(node["id"]),
                "component_key": node["component_key"],
                "so": node["so"],
                "char_start": node["char_start"],
                "char_end": node["char_end"],
                "marker_start": node["marker_start"],
                "marker_end": node["marker_end"],
            }
        )
    records.sort(key=_gold_sort_key)
    write_jsonl(HIERARCHY_GOLD_PATH, records)
    manifest = {
        "schema_version": "1.0",
        "created_at": utc_now_iso(),
        "review_method": (
            "Codex-assisted deterministic baseline freeze with targeted span spot checks"
        ),
        "independent_legal_signoff": False,
        "independent_accuracy_evaluation": False,
        "evaluation_scope": "regression_and_integrity_only",
        "sealed_test_independence": False,
        "maximum_claim": "TECHNICAL_PASS",
        "seed": config.seed,
        "rule_version_at_freeze": config.rule_version,
        "document_count": len(gold_docs),
        "dev_document_count": sum(row["split"] == "dev" for row in gold_docs.values()),
        "test_document_count": sum(row["split"] == "test" for row in gold_docs.values()),
        "gold_record_count": len(records),
        "gold_sha256": sha256_file(HIERARCHY_GOLD_PATH),
        "config_sha256": sha256_file(HIERARCHY_CONFIG_PATH),
        "source_run_hash": run["deterministic_output_hash"],
        "documents": [
            {
                "doc_name": document.doc_name,
                "domain": document.domain,
                "split": document.split,
            }
            for document in config.gold_documents
        ],
        "limitations": [
            "Gold records were frozen from the deterministic parser output.",
            "The test split is useful for regression but is not an independent accuracy set.",
            "A separate legal annotator is required before claiming extraction accuracy.",
        ],
    }
    manifest["manifest_hash"] = canonical_json_hash(
        {key: value for key, value in manifest.items() if key != "created_at"}
    )
    write_json(HIERARCHY_GOLD_MANIFEST_PATH, manifest)
    return manifest


def write_codex_assisted_abstention_review(
    output_path: Path | None = None,
) -> dict[str, Any]:
    """Conservatively reject every current ambiguous candidate and preserve abstention."""

    review_csv = HIERARCHY_DIR / "hierarchy_review.csv"
    template_path = HIERARCHY_DIR / "hierarchy_review.template.yaml"
    if not review_csv.exists() or not template_path.exists():
        raise HierarchyParseError("Run the full hierarchy parser before creating review")
    template = load_yaml(template_path)
    rows = read_csv(review_csv)
    expected_ids = {row["sample_id"] for row in rows}
    template_ids = set(template.get("decisions", {}))
    if expected_ids != template_ids:
        raise HierarchyParseError("Review CSV and YAML template candidate IDs differ")
    target = output_path or POC_ROOT / "review" / "hierarchy_decisions.yaml"
    payload = {
        "schema_version": "1.0",
        "template_sha256": template["template_sha256"],
        "review_method": "Codex-assisted conservative abstention review",
        "independent_legal_signoff": False,
        "decisions": {
            row["sample_id"]: {
                "status": "reject",
                "reviewer": "Codex-assisted",
                "notes": (
                    "Ambiguous deterministic candidate; retained only in review diagnostics."
                ),
            }
            for row in rows
        },
    }
    write_text(
        target,
        yaml.safe_dump(payload, allow_unicode=True, sort_keys=False),
    )
    return {
        "path": str(target),
        "decision_count": len(rows),
        "template_sha256": template["template_sha256"],
        "review_method": payload["review_method"],
    }


def _load_phase0_metadata(config: HierarchyConfig) -> dict[str, dict[str, Any]]:
    metadata_path = RAW_POC_DIR / "metadata.jsonl"
    if not metadata_path.exists():
        raise HierarchyParseError(
            "Phase 0 metadata.jsonl is missing; complete Phase 0 materialization first"
        )
    rows = _read_jsonl(metadata_path)
    if len(rows) != config.expected_document_count:
        raise HierarchyParseError(
            f"Expected {config.expected_document_count} Phase 0 documents; found {len(rows)}"
        )
    result: dict[str, dict[str, Any]] = {}
    for row in rows:
        doc_name = str(row.get("doc_name", ""))
        if not doc_name or doc_name in result:
            raise HierarchyParseError(f"Missing or duplicate Phase 0 doc_name: {doc_name!r}")
        if row.get("review_status") != "approved":
            raise HierarchyParseError(f"Phase 1 input is not approved: {doc_name}")
        result[doc_name] = row
    missing_gold = sorted(
        {document.doc_name for document in config.gold_documents} - set(result),
        key=_doc_sort_key,
    )
    if missing_gold:
        raise HierarchyParseError(f"Gold documents missing from Phase 0 corpus: {missing_gold}")
    return result


def _stage_document_ids(
    config: HierarchyConfig,
    metadata: dict[str, dict[str, Any]],
    stage: str,
) -> set[str]:
    if stage == "full":
        return set(metadata)
    return {document.doc_name for document in config.gold_documents if document.split == "dev"}


def _load_source_rows(
    source_config: SourceConfig,
    selected_ids: set[str],
) -> dict[str, dict[str, Any]]:
    source = source_config.sources["vbpl"]
    paths = [
        source_file_path(source, file.filename)
        for file in source.files
        if file.filename.startswith("documents-") and file.filename.endswith(".parquet")
    ]
    frame = (
        pl.scan_parquet(
            [str(path) for path in paths],
            include_file_paths="_source_file_path",
        )
        .with_columns(pl.col("doc_name").cast(pl.String))
        .filter(pl.col("doc_name").is_in(sorted(selected_ids)))
        .select(
            "doc_name",
            "markdown",
            "structure_json",
            "extracted_json",
            "num_sentences",
            "char_len",
            "text_hash",
            "_source_file_path",
        )
        .collect(engine="streaming")
    )
    rows = {str(row["doc_name"]): row for row in frame.iter_rows(named=True)}
    missing = sorted(selected_ids - set(rows), key=_doc_sort_key)
    if missing:
        raise HierarchyParseError(f"Phase 1 source rows missing: {missing}")
    if frame.height != len(rows):
        raise HierarchyParseError("Duplicate doc_name rows found in the pinned Parquet source")
    return rows


def _validate_source_document(
    metadata: dict[str, Any],
    source_row: dict[str, Any],
    source_config: SourceConfig,
) -> tuple[list[SentenceSpan], dict[str, Any]]:
    doc_name = str(metadata["doc_name"])
    text = source_row.get("markdown")
    if not isinstance(text, str) or not text:
        raise HierarchyParseError(f"{doc_name}: markdown is null or empty")
    if unicodedata.normalize("NFC", text) != text:
        raise HierarchyParseError(f"{doc_name}: markdown is not Unicode NFC")
    text_hash = hashlib.sha256(text.encode("utf-8")).hexdigest()
    if text_hash != metadata.get("raw_sha256"):
        raise HierarchyParseError(f"{doc_name}: raw_sha256 differs from Phase 0 metadata")
    source = source_config.sources["vbpl"]
    if metadata.get("hf_revision") != source.revision:
        raise HierarchyParseError(f"{doc_name}: source revision differs from pinned revision")
    actual_source_file = Path(source_row["_source_file_path"]).name
    if actual_source_file != metadata.get("source_file"):
        raise HierarchyParseError(f"{doc_name}: Parquet shard differs from Phase 0 provenance")
    source_spec = next(
        (file for file in source.files if file.filename == actual_source_file),
        None,
    )
    if source_spec is None:
        raise HierarchyParseError(f"{doc_name}: source shard is not allowlisted")
    if metadata.get("source_file_sha256") != source_spec.sha256:
        raise HierarchyParseError(f"{doc_name}: shard hash provenance mismatch")

    structure_raw = source_row.get("structure_json")
    if not isinstance(structure_raw, str):
        raise HierarchyParseError(f"{doc_name}: structure_json is null")
    try:
        structure = json.loads(structure_raw)
    except json.JSONDecodeError as error:
        raise HierarchyParseError(f"{doc_name}: invalid structure_json: {error}") from error
    if not isinstance(structure, dict) or str(structure.get("doc_id")) != doc_name:
        raise HierarchyParseError(f"{doc_name}: structure_json doc_id mismatch")
    raw_sentences = structure.get("sentences")
    if not isinstance(raw_sentences, list):
        raise HierarchyParseError(f"{doc_name}: structure_json.sentences is not a list")
    if len(raw_sentences) != source_row.get("num_sentences"):
        raise HierarchyParseError(f"{doc_name}: sentence count mismatch")
    if source_row.get("char_len") != len(text):
        raise HierarchyParseError(f"{doc_name}: source char_len mismatch")
    stats = structure.get("stats")
    if isinstance(stats, dict) and stats.get("char_len") != len(text):
        raise HierarchyParseError(f"{doc_name}: structure stats.char_len mismatch")

    sentences: list[SentenceSpan] = []
    previous_end = 0
    for index, raw in enumerate(raw_sentences):
        if not isinstance(raw, dict):
            raise HierarchyParseError(f"{doc_name}: invalid sentence at index {index}")
        start = raw.get("char_start")
        end = raw.get("char_end")
        sentence_text = raw.get("text")
        if (
            not isinstance(start, int)
            or not isinstance(end, int)
            or not isinstance(sentence_text, str)
            or start < previous_end
            or end <= start
            or end > len(text)
        ):
            raise HierarchyParseError(f"{doc_name}: invalid sentence span at index {index}")
        if text[start:end] != sentence_text:
            raise HierarchyParseError(f"{doc_name}: sentence span text mismatch at index {index}")
        if text[previous_end:start].strip():
            raise HierarchyParseError(
                f"{doc_name}: uncovered non-whitespace before sentence {index}"
            )
        sentences.append(SentenceSpan(start=start, end=end, text=sentence_text))
        previous_end = end
    if text[previous_end:].strip():
        raise HierarchyParseError(f"{doc_name}: uncovered non-whitespace after last sentence")
    return sentences, {
        "doc_name": doc_name,
        "sentence_count": len(sentences),
        "nfc_exact": 1,
        "raw_hash_match": 1,
        "sentence_spans_exact": 1,
    }


def _select_articles(
    doc_name: str,
    text: str,
    sentences: list[SentenceSpan],
    quote_intervals: list[tuple[int, int]],
    config: HierarchyConfig,
    decisions: dict[str, dict[str, Any]],
    result: ParseDocumentResult,
) -> list[SelectedArticle]:
    sentence_starts = {sentence.start for sentence in sentences}
    sentence_ends = {sentence.end for sentence in sentences}
    selected: list[SelectedArticle] = []
    component_index = 0
    current_component = "main"
    component_start = 0
    previous_identifier: str | None = None

    for match in ARTICLE_RE.finditer(text):
        identifier = match.group("identifier").casefold()
        sample_id = _sample_id(config.seed, doc_name, "Dieu", match.start(), match.end())
        in_quote = _containing_interval(match.start(), quote_intervals)
        prefix = text[max(0, match.start() - 100) : match.start()]
        amendment_context = _direct_amendment_context(
            text[max(0, match.start() - 120) : match.start()],
            config.amendment_trigger_patterns,
        )
        reference_context = _matches_any(
            prefix[-60:],
            config.reference_prefix_patterns,
            ignore_case=True,
        )
        starts_sentence = match.start() in sentence_starts
        ends_sentence = match.end() in sentence_ends
        heading_context = _has_heading_context(text, match.start())
        strong_boundary = starts_sentence or heading_context
        if in_quote or amendment_context:
            result.embedded.append(
                {
                    "candidate_id": sample_id,
                    "doc_name": doc_name,
                    "kind": "Dieu",
                    "identifier": identifier,
                    "start": match.start(),
                    "end": match.end(),
                    "marker": match.group(0),
                    "quote_start": in_quote[0] if in_quote else None,
                    "quote_end": in_quote[1] if in_quote else None,
                    "reason": (
                        "inside_quoted_span" if in_quote else "amendment_or_reference_context"
                    ),
                    "diagnostic_only": True,
                }
            )
            continue
        if reference_context:
            result.unparsed.append(
                _unparsed_row(
                    doc_name,
                    "Dieu",
                    identifier,
                    match.start(),
                    match.end(),
                    match.group(0),
                    "clear_reference_context",
                )
            )
            continue

        restart = False
        restart_start = None
        if selected and _identifier_parts(identifier)[0] == 1:
            restart_start = _attached_component_start(
                text,
                selected[-1].marker_end,
                match.start(),
                config.component_heading_patterns,
            )
            restart = restart_start is not None
        if restart:
            component_index += 1
            current_component = f"attached_{component_index:02d}"
            component_start = int(restart_start)
            previous_identifier = None

        accepted_by_rule = False
        reason = ""
        if previous_identifier is None:
            accepted_by_rule = _identifier_parts(identifier)[0] == 1 and (
                strong_boundary
                or _has_document_opening_context(text, match.start())
                or current_component != "main"
            )
            reason = (
                "component_first_article"
                if accepted_by_rule
                else "component_does_not_start_at_article_1"
            )
        elif strong_boundary and _identifier_key(identifier) > _identifier_key(previous_identifier):
            accepted_by_rule = True
            reason = "monotonic_article_sequence"
        elif ends_sentence and _next_numeric_identifier(
            previous_identifier,
            identifier,
        ):
            accepted_by_rule = True
            reason = "sequential_article_at_sentence_end"
        elif _next_numeric_identifier(previous_identifier, identifier):
            accepted_by_rule = True
            reason = "sequential_article_after_reference_exclusion"
        elif not strong_boundary:
            reason = "not_sentence_or_heading_boundary"
        else:
            reason = "non_monotonic_article_sequence"

        decision = decisions.get(sample_id, {})
        decision_status = decision.get("status")
        accepted = accepted_by_rule or decision_status == "accept"
        if decision_status == "reject":
            accepted = False
        if accepted:
            selected.append(
                SelectedArticle(
                    identifier=identifier,
                    marker_start=match.start(),
                    marker_end=match.end(),
                    component_key=current_component,
                    component_start=component_start,
                    delimiter=match.group("delimiter"),
                )
            )
            previous_identifier = identifier
            continue

        is_ambiguous = strong_boundary and reason in {
            "component_does_not_start_at_article_1",
            "non_monotonic_article_sequence",
        }
        if is_ambiguous:
            result.review.append(
                _review_row(
                    sample_id=sample_id,
                    doc_name=doc_name,
                    kind="Dieu",
                    identifier=identifier,
                    start=match.start(),
                    end=match.end(),
                    marker=match.group(0),
                    parent_id=None,
                    component_key=current_component,
                    reason=reason,
                    text=text,
                )
            )
        else:
            result.unparsed.append(
                _unparsed_row(
                    doc_name,
                    "Dieu",
                    identifier,
                    match.start(),
                    match.end(),
                    match.group(0),
                    reason,
                )
            )
    return selected


def _component_boundaries(
    text: str,
    articles: list[SelectedArticle],
) -> dict[str, dict[str, int]]:
    starts: dict[str, int] = {"main": 0}
    for article in articles:
        starts.setdefault(article.component_key, article.component_start)
    ordered = sorted(starts.items(), key=lambda item: item[1])
    result: dict[str, dict[str, int]] = {}
    for index, (key, start) in enumerate(ordered):
        end = ordered[index + 1][1] if index + 1 < len(ordered) else len(text)
        result[key] = {"start": start, "end": end}
    return result


def _parse_article_children(
    *,
    doc_name: str,
    text: str,
    sentences: list[SentenceSpan],
    article_node: dict[str, Any],
    quote_intervals: list[tuple[int, int]],
    config: HierarchyConfig,
    decisions: dict[str, dict[str, Any]],
    result: ParseDocumentResult,
) -> None:
    article_start = int(article_node["marker_end"])
    article_end = int(article_node["char_end"])
    sentence_ends = {sentence.end for sentence in sentences}
    clause_candidates: list[Candidate] = []
    previous_identifier: str | None = None

    for match in CLAUSE_RE.finditer(text, article_start, article_end):
        if _containing_interval(match.start(), quote_intervals):
            continue
        identifier = match.group("identifier").casefold()
        if _numeric_marker_is_reference(text, match.start()):
            continue
        sample_id = _sample_id(config.seed, doc_name, "Khoan", match.start(), match.end())
        strong = match.end() in sentence_ends
        accepted_by_rule = False
        reason = ""
        if previous_identifier is None:
            accepted_by_rule = _identifier_parts(identifier)[0] == 1 and strong
            reason = "first_clause" if accepted_by_rule else "clause_does_not_start_at_1"
        elif strong and _next_numeric_identifier(previous_identifier, identifier):
            accepted_by_rule = True
            reason = "sequential_clause"
        elif not strong:
            reason = "clause_marker_not_sentence_boundary"
        else:
            reason = "non_sequential_clause"
        decision = decisions.get(sample_id, {})
        accepted = accepted_by_rule or decision.get("status") == "accept"
        if decision.get("status") == "reject":
            accepted = False
        candidate = Candidate(
            kind="Khoan",
            identifier=identifier,
            start=match.start(),
            end=match.end(),
            marker=match.group(0),
            confidence="high" if accepted_by_rule else "ambiguous",
            reason=reason,
            parent_id=article_node["id"],
            component_key=article_node["component_key"],
            accepted=accepted,
            sample_id=sample_id,
        )
        if accepted:
            clause_candidates.append(candidate)
            previous_identifier = identifier
        elif strong:
            result.review.append(
                _review_row(
                    sample_id=sample_id,
                    doc_name=doc_name,
                    kind="Khoan",
                    identifier=identifier,
                    start=match.start(),
                    end=match.end(),
                    marker=match.group(0),
                    parent_id=article_node["id"],
                    component_key=article_node["component_key"],
                    reason=reason,
                    text=text,
                )
            )
        else:
            result.unparsed.append(
                _unparsed_row(
                    doc_name,
                    "Khoan",
                    identifier,
                    match.start(),
                    match.end(),
                    match.group(0),
                    reason,
                    article_node["id"],
                )
            )

    for index, clause in enumerate(clause_candidates):
        clause_end = (
            clause_candidates[index + 1].start
            if index + 1 < len(clause_candidates)
            else article_end
        )
        clause_id = _clause_id(article_node["id"], clause.identifier)
        clause_node = {
            "id": clause_id,
            "node_type": "Khoan",
            "doc_name": doc_name,
            "component_key": article_node["component_key"],
            "so": clause.identifier,
            "tieu_de": None,
            "char_start": clause.start,
            "char_end": clause_end,
            "marker_start": clause.start,
            "marker_end": clause.end,
            "heading_path": article_node["heading_path"],
            "raw_text": text[clause.start : clause_end],
            "hierarchy_status": None,
            "version_owner": True,
            "domain_labels": article_node["domain_labels"],
            "source_revision": article_node["source_revision"],
            "raw_sha256": article_node["raw_sha256"],
        }
        result.nodes.append(clause_node)
        result.edges.append(_edge(clause_id, article_node["id"]))
        _parse_points(
            doc_name=doc_name,
            text=text,
            clause_node=clause_node,
            quote_intervals=quote_intervals,
            config=config,
            decisions=decisions,
            result=result,
        )


def _parse_points(
    *,
    doc_name: str,
    text: str,
    clause_node: dict[str, Any],
    quote_intervals: list[tuple[int, int]],
    config: HierarchyConfig,
    decisions: dict[str, dict[str, Any]],
    result: ParseDocumentResult,
) -> None:
    candidates: list[Candidate] = []
    previous_identifier: str | None = None
    alphabet = config.point_alphabet
    alphabet_index = {letter: index for index, letter in enumerate(alphabet)}
    for match in POINT_RE.finditer(
        text,
        int(clause_node["marker_end"]),
        int(clause_node["char_end"]),
    ):
        if _containing_interval(match.start(), quote_intervals):
            continue
        identifier = match.group("identifier").casefold()
        letter, _ = _point_parts(identifier)
        if letter not in alphabet_index:
            result.unparsed.append(
                _unparsed_row(
                    doc_name,
                    "Diem",
                    identifier,
                    match.start(),
                    match.end(),
                    match.group(0),
                    "forbidden_or_unknown_point_letter",
                    clause_node["id"],
                )
            )
            continue
        sample_id = _sample_id(config.seed, doc_name, "Diem", match.start(), match.end())
        if previous_identifier is None:
            accepted_by_rule = letter == "a"
            reason = "first_point" if accepted_by_rule else "point_does_not_start_at_a"
        else:
            accepted_by_rule = _next_point_identifier(
                previous_identifier,
                identifier,
                alphabet_index,
            )
            reason = "sequential_point" if accepted_by_rule else "non_sequential_point"
        decision = decisions.get(sample_id, {})
        accepted = accepted_by_rule or decision.get("status") == "accept"
        if decision.get("status") == "reject":
            accepted = False
        candidate = Candidate(
            kind="Diem",
            identifier=identifier,
            start=match.start(),
            end=match.end(),
            marker=match.group(0),
            confidence="high" if accepted_by_rule else "ambiguous",
            reason=reason,
            parent_id=clause_node["id"],
            component_key=clause_node["component_key"],
            accepted=accepted,
            sample_id=sample_id,
        )
        if accepted:
            candidates.append(candidate)
            previous_identifier = identifier
        else:
            result.review.append(
                _review_row(
                    sample_id=sample_id,
                    doc_name=doc_name,
                    kind="Diem",
                    identifier=identifier,
                    start=match.start(),
                    end=match.end(),
                    marker=match.group(0),
                    parent_id=clause_node["id"],
                    component_key=clause_node["component_key"],
                    reason=reason,
                    text=text,
                )
            )

    for index, point in enumerate(candidates):
        point_end = (
            candidates[index + 1].start
            if index + 1 < len(candidates)
            else int(clause_node["char_end"])
        )
        point_id = _point_id(clause_node["id"], point.identifier)
        point_node = {
            "id": point_id,
            "node_type": "Diem",
            "doc_name": doc_name,
            "component_key": clause_node["component_key"],
            "so": point.identifier,
            "tieu_de": None,
            "char_start": point.start,
            "char_end": point_end,
            "marker_start": point.start,
            "marker_end": point.end,
            "heading_path": clause_node["heading_path"],
            "raw_text": text[point.start : point_end],
            "hierarchy_status": None,
            "version_owner": False,
            "domain_labels": clause_node["domain_labels"],
            "source_revision": clause_node["source_revision"],
            "raw_sha256": clause_node["raw_sha256"],
        }
        result.nodes.append(point_node)
        result.edges.append(_edge(point_id, clause_node["id"]))


def _quote_intervals(text: str) -> list[tuple[int, int]]:
    raw_intervals: list[tuple[int, int]] = []
    for opening, closing in QUOTE_PAIRS:
        stack: list[int] = []
        for index, char in enumerate(text):
            if char == opening:
                stack.append(index)
            elif char == closing and stack:
                start = stack.pop()
                raw_intervals.append((start, index + 1))
    straight_quotes = [index for index, char in enumerate(text) if char == '"']
    for index in range(0, len(straight_quotes) - 1, 2):
        raw_intervals.append((straight_quotes[index], straight_quotes[index + 1] + 1))
    intervals = [
        interval
        for interval in raw_intervals
        if _is_structural_quote(text, interval[0], interval[1])
    ]
    intervals.sort()
    return intervals


def _is_structural_quote(text: str, start: int, end: int) -> bool:
    prefix = text[max(0, start - 280) : start].casefold()
    opening = text[start + 1 : min(end, start + 120)].lstrip()
    return bool(
        re.match(r"(?:điều|khoản|điểm)\s+\w+", opening, re.IGNORECASE)
        or re.search(
            r"(?:sửa đổi|bổ sung|thay thế|bãi bỏ|như sau|quy định lại)"
            r"[^.;:]{0,180}$",
            prefix,
        )
    )


def _containing_interval(
    position: int,
    intervals: list[tuple[int, int]],
) -> tuple[int, int] | None:
    for start, end in intervals:
        if start <= position < end:
            return start, end
        if start > position:
            break
    return None


def _attached_component_start(
    text: str,
    previous_marker_end: int,
    candidate_start: int,
    patterns: list[str],
) -> int | None:
    window_start = max(previous_marker_end, candidate_start - 6000)
    window = text[window_start:candidate_start]
    matches: list[re.Match[str]] = []
    for pattern in patterns:
        matches.extend(re.finditer(pattern, window))
    if not matches:
        return None
    latest = max(matches, key=lambda match: match.start())
    prefix = window[max(0, latest.start() - 1200) : latest.end() + 300]
    if "ban hành kèm theo" not in prefix.casefold() and "phụ lục" not in latest.group(0).casefold():
        return None
    return window_start + latest.start()


def _has_heading_context(text: str, position: int) -> bool:
    prefix = text[max(0, position - 240) : position]
    matches = list(HEADING_RE.finditer(prefix))
    if not matches:
        return False
    tail = prefix[matches[-1].end() :].strip(" \t:._-")
    letters = [char for char in tail if char.isalpha()]
    uppercase_ratio = sum(char.isupper() for char in letters) / len(letters) if letters else 0
    return bool(tail and len(tail) <= 180 and uppercase_ratio >= 0.65)


def _has_document_opening_context(text: str, position: int) -> bool:
    if position > 5000:
        return False
    prefix = text[max(0, position - 1200) : position]
    return bool(
        re.search(
            r"(?:NGHỊ ĐỊNH|QUYẾT ĐỊNH|BỘ LUẬT|LUẬT|CHƯƠNG|QUY ĐỊNH|"
            r"THÔNG TƯ|PHÁP LỆNH)\b",
            prefix,
        )
    )


def _heading_path(text: str, article_start: int, component_start: int) -> list[dict[str, str]]:
    window_start = max(component_start, article_start - 800)
    matches = list(HEADING_RE.finditer(text, window_start, article_start))
    latest: dict[str, re.Match[str]] = {}
    for match in matches:
        kind = match.group("kind").casefold()
        latest[kind] = match
    ordered = sorted(latest.values(), key=lambda match: match.start())
    return [
        {
            "kind": match.group("kind").title(),
            "number": match.group("number"),
        }
        for match in ordered
    ]


def _component_title(
    text: str,
    component_start: int,
    articles: list[SelectedArticle],
) -> str | None:
    if not articles:
        return None
    first_article_start = min(article.marker_start for article in articles)
    candidate = " ".join(text[component_start:first_article_start].split())
    if not candidate:
        return None
    return candidate[-300:]


def _extract_article_title(
    text: str,
    sentences: list[SentenceSpan],
    article_node: dict[str, Any],
    clause_nodes: list[dict[str, Any]],
) -> str | None:
    start = int(article_node["marker_end"])
    article_end = int(article_node["char_end"])
    limit = min(article_end, start + 240)
    if clause_nodes:
        limit = min(limit, min(int(node["marker_start"]) for node in clause_nodes))
    candidate = " ".join(text[start:limit].split()).strip(" .:;-")
    if 3 <= len(candidate) <= 180:
        return candidate
    following = next(
        (
            sentence
            for sentence in sentences
            if sentence.start >= start and sentence.end <= article_end
        ),
        None,
    )
    if following:
        candidate = " ".join(following.text.split()).strip(" .:;-")
        if 3 <= len(candidate) <= 180:
            return candidate
    return None


def _numeric_marker_is_reference(text: str, position: int) -> bool:
    prefix = text[max(0, position - 28) : position].casefold()
    return bool(
        re.search(
            r"(?:điều|khoản|điểm|chương|mục|ngày|tháng|năm|số)\s+$",
            prefix,
        )
    )


def _identifier_parts(identifier: str) -> tuple[int, str]:
    match = re.fullmatch(r"(\d+)([a-zđ]?)", identifier.casefold())
    if not match:
        raise ValueError(f"Invalid numeric identifier: {identifier}")
    return int(match.group(1)), match.group(2)


def _identifier_key(identifier: str) -> tuple[int, int]:
    number, suffix = _identifier_parts(identifier)
    suffix_value = 0 if not suffix else ord(suffix.replace("đ", "e")) - ord("a") + 1
    return number, suffix_value


def _next_numeric_identifier(previous: str, current: str) -> bool:
    previous_number, previous_suffix = _identifier_parts(previous)
    current_number, current_suffix = _identifier_parts(current)
    if current_number == previous_number:
        return bool(current_suffix) and _identifier_key(current) > _identifier_key(previous)
    return current_number == previous_number + 1 and not current_suffix


def _point_parts(identifier: str) -> tuple[str, int]:
    match = re.fullmatch(r"([a-zđ])(\d*)", identifier.casefold())
    if not match:
        raise ValueError(f"Invalid point identifier: {identifier}")
    return match.group(1), int(match.group(2) or 0)


def _next_point_identifier(
    previous: str,
    current: str,
    alphabet_index: dict[str, int],
) -> bool:
    previous_letter, previous_suffix = _point_parts(previous)
    current_letter, current_suffix = _point_parts(current)
    if current_letter == previous_letter:
        return current_suffix > previous_suffix and current_suffix != 0
    return alphabet_index[current_letter] == alphabet_index[previous_letter] + 1


def _article_id(doc_name: str, component_key: str, identifier: str) -> str:
    return f"dieu:{doc_name}:{component_key}:{identifier}"


def _clause_id(article_id: str, identifier: str) -> str:
    return f"khoan:{article_id}:{identifier}"


def _point_id(clause_id: str, identifier: str) -> str:
    return f"diem:{clause_id}:{identifier}"


def _edge(child_id: str, parent_id: str) -> dict[str, str]:
    return {
        "id": f"thuoc:{child_id}:{parent_id}",
        "type": "THUOC",
        "from_id": child_id,
        "to_id": parent_id,
    }


def _sample_id(seed: int, doc_name: str, kind: str, start: int, end: int) -> str:
    return stable_hash(seed, "hierarchy-review", doc_name, kind, start, end)[:20]


def _review_row(
    *,
    sample_id: str,
    doc_name: str,
    kind: str,
    identifier: str,
    start: int,
    end: int,
    marker: str,
    parent_id: str | None,
    component_key: str | None,
    reason: str,
    text: str,
) -> dict[str, Any]:
    return {
        "sample_id": sample_id,
        "doc_name": doc_name,
        "kind": kind,
        "identifier": identifier,
        "start": start,
        "end": end,
        "marker": marker,
        "parent_id": parent_id or "",
        "component_key": component_key or "",
        "reason": reason,
        "context": text[max(0, start - 140) : min(len(text), end + 220)],
        "review_status": "pending",
        "reviewer": "",
        "review_notes": "",
    }


def _unparsed_row(
    doc_name: str,
    kind: str,
    identifier: str,
    start: int,
    end: int,
    marker: str,
    reason: str,
    parent_id: str | None = None,
) -> dict[str, Any]:
    return {
        "doc_name": doc_name,
        "kind": kind,
        "identifier": identifier,
        "start": start,
        "end": end,
        "marker": marker,
        "parent_id": parent_id or "",
        "reason": reason,
    }


def _matches_any(text: str, patterns: list[str], *, ignore_case: bool) -> bool:
    flags = re.IGNORECASE if ignore_case else 0
    return any(re.search(pattern, text, flags) for pattern in patterns)


def _direct_amendment_context(text: str, patterns: list[str]) -> bool:
    for pattern in patterns:
        if re.search(
            rf"(?:{pattern})[^.;:]{{0,70}}$",
            text,
            re.IGNORECASE,
        ):
            return True
    return False


def _load_review_decisions(
    path: Path | None,
) -> tuple[dict[str, dict[str, Any]], str | None]:
    if path is None:
        return {}, None
    payload = load_yaml(path)
    template_hash = payload.get("template_sha256")
    raw_decisions = payload.get("decisions")
    if not isinstance(template_hash, str) or not isinstance(raw_decisions, dict):
        raise HierarchyParseError(
            "Review YAML requires template_sha256 and an object named decisions"
        )
    decisions: dict[str, dict[str, Any]] = {}
    for sample_id, raw in raw_decisions.items():
        if not isinstance(sample_id, str) or not isinstance(raw, dict):
            raise HierarchyParseError("Each hierarchy review decision must be an object")
        status = raw.get("status")
        if status not in {"accept", "reject"}:
            raise HierarchyParseError(
                f"Review decision {sample_id} requires status accept or reject"
            )
        decisions[sample_id] = raw
    return decisions, template_hash


def _review_template_hash(rows: list[dict[str, Any]]) -> str:
    stripped = [
        {
            key: value
            for key, value in row.items()
            if key not in {"review_status", "reviewer", "review_notes"}
        }
        for row in rows
    ]
    return canonical_json_hash(stripped)


def _validate_supplied_review(
    *,
    review_path: Path | None,
    decisions: dict[str, dict[str, Any]],
    supplied_template_hash: str | None,
    expected_template_hash: str,
    review_rows: list[dict[str, Any]],
) -> None:
    if review_path is None:
        return
    if supplied_template_hash != expected_template_hash:
        raise HierarchyParseError(
            "Review YAML template_sha256 does not match the current parser candidates"
        )
    expected_ids = {row["sample_id"] for row in review_rows}
    unknown = sorted(set(decisions) - expected_ids)
    if unknown:
        raise HierarchyParseError(f"Review YAML contains unknown candidate IDs: {unknown[:5]}")


def _write_hierarchy_outputs(
    *,
    nodes: list[dict[str, Any]],
    edges: list[dict[str, Any]],
    components: list[dict[str, Any]],
    embedded: list[dict[str, Any]],
    unparsed: list[dict[str, Any]],
    review: list[dict[str, Any]],
    document_statuses: list[dict[str, Any]],
    review_template_hash: str,
) -> dict[str, Path]:
    paths = {
        "nodes": HIERARCHY_DIR / "nodes.base.jsonl",
        "edges": HIERARCHY_DIR / "edges.hierarchy.jsonl",
        "components": HIERARCHY_DIR / "components.jsonl",
        "embedded": HIERARCHY_DIR / "embedded_provision_candidates.jsonl",
        "unstructured": HIERARCHY_DIR / "unstructured_documents.csv",
        "unparsed": HIERARCHY_DIR / "unparsed_spans.csv",
        "review": HIERARCHY_DIR / "hierarchy_review.csv",
        "document_statuses": HIERARCHY_DIR / "document_statuses.jsonl",
        "review_yaml": HIERARCHY_DIR / "hierarchy_review.template.yaml",
    }
    write_jsonl(paths["nodes"], nodes)
    write_jsonl(paths["edges"], edges)
    write_jsonl(paths["components"], components)
    write_jsonl(paths["embedded"], embedded)
    unstructured = [
        {
            "doc_name": row["doc_name"],
            "hierarchy_status": row["hierarchy_status"],
            "reason": "no_top_level_article_detected",
        }
        for row in document_statuses
        if row["hierarchy_status"] == "unstructured_no_article"
    ]
    write_csv(
        paths["unstructured"],
        unstructured,
        ["doc_name", "hierarchy_status", "reason"],
    )
    write_csv(
        paths["unparsed"],
        unparsed,
        [
            "doc_name",
            "kind",
            "identifier",
            "start",
            "end",
            "marker",
            "parent_id",
            "reason",
        ],
    )
    write_csv(
        paths["review"],
        review,
        [
            "sample_id",
            "doc_name",
            "kind",
            "identifier",
            "start",
            "end",
            "marker",
            "parent_id",
            "component_key",
            "reason",
            "context",
            "review_status",
            "reviewer",
            "review_notes",
        ],
    )
    write_jsonl(paths["document_statuses"], document_statuses)
    template = {
        "schema_version": "1.0",
        "template_sha256": review_template_hash,
        "instructions": (
            "Copy this file outside build/, set each decision to accept or reject, "
            "then pass it through --import-review. Do not change template_sha256."
        ),
        "decisions": {
            row["sample_id"]: {
                "status": "",
                "reviewer": "",
                "notes": "",
            }
            for row in review
        },
    }
    write_text(
        paths["review_yaml"],
        yaml.safe_dump(template, allow_unicode=True, sort_keys=False),
    )
    return paths


def _load_prior_run() -> dict[str, Any] | None:
    path = HIERARCHY_DIR / "hierarchy_run.json"
    if not path.exists():
        return None
    loaded = load_json(path)
    return loaded if isinstance(loaded, dict) else None


def _write_phase1_parse_report(run: dict[str, Any]) -> None:
    counts = run["counts"]
    lines = [
        "# Phase 1 parse report",
        "",
        f"- Generated: `{run['generated_at']}`",
        f"- Stage: `{run['stage']}`",
        f"- Status: `{run['status']}`",
        f"- Rule version: `{run['rule_version']}`",
        f"- Documents: `{run['document_count']}`",
        f"- Nodes: `{counts['nodes']}`",
        f"- Edges: `{counts['edges']}` (`THUOC` only)",
        f"- Components: `{counts['components']}`",
        f"- Unstructured: `{counts['unstructured_documents']}`",
        f"- Embedded provision candidates: `{counts['embedded_provision_candidates']}`",
        f"- Review candidates pending: `{counts['review_pending']}`",
        f"- Deterministic output hash: `{run['deterministic_output_hash']}`",
        (
            "- Offline rerun: `MATCH`"
            if run["offline_rerun"]["content_hash_match"]
            else "- Offline rerun: `NOT_YET_CONFIRMED`"
        ),
        "",
        "The parser does not use Qwen, embeddings, Neo4j, structure metadata, "
        "or extracted entities to create hierarchy.",
        "",
    ]
    write_text(HIERARCHY_DIR / "phase1_parse_report.md", "\n".join(lines))


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, start=1):
            if not line.strip():
                continue
            value = json.loads(line)
            if not isinstance(value, dict):
                raise HierarchyParseError(f"{path}:{line_number}: expected a JSON object")
            rows.append(value)
    return rows


def _node_sort_key(node: dict[str, Any]) -> tuple[Any, ...]:
    kind_order = {"VanBan": 0, "Dieu": 1, "Khoan": 2, "Diem": 3}
    return (
        _doc_sort_key(node["doc_name"]),
        int(node["char_start"]),
        kind_order[node["node_type"]],
        node["id"],
    )


def _gold_sort_key(row: dict[str, Any]) -> tuple[Any, ...]:
    record_order = {"document": 0, "component": 1, "node": 2}
    return (
        _doc_sort_key(row["doc_name"]),
        record_order[row["record_type"]],
        row.get("start", row.get("char_start", 0)),
        row.get("id", row.get("component_key", "")),
    )


def _doc_sort_key(doc_name: str) -> tuple[int, str]:
    return (int(doc_name), doc_name) if doc_name.isdigit() else (10**18, doc_name)
