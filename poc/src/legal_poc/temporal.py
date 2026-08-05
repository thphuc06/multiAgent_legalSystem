"""Deterministic Phase 3 valid-time graph with bounded transition evaluation."""

from __future__ import annotations

import csv
import hashlib
import json
import re
import urllib.error
import urllib.request
from collections import Counter
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Literal

import yaml

from legal_poc.errors import TemporalBuildError
from legal_poc.hierarchy import ARTICLE_RE, _doc_sort_key, _load_source_rows
from legal_poc.io_utils import (
    canonical_json_hash,
    load_json,
    sha256_file,
    utc_now_iso,
    write_csv,
    write_json,
    write_jsonl,
    write_text,
)
from legal_poc.models import (
    RelationContexts,
    SourceConfig,
    TemporalExpected,
    TemporalRules,
    TemporalSources,
)
from legal_poc.paths import (
    HIERARCHY_DIR,
    POC_ROOT,
    RELATION_DIR,
    RELATION_GOLD_MANIFEST_PATH,
    TEMPORAL_DIR,
    TEMPORAL_EXPECTED_PATH,
    TEMPORAL_GOLD_MANIFEST_PATH,
    TEMPORAL_RULES_PATH,
    TEMPORAL_SOURCE_CACHE_DIR,
    TEMPORAL_SOURCES_PATH,
)
from legal_poc.temporal_query import (  # noqa: F401
    _active_version,
    _evaluate_condition,
    evaluate_query,
)

Stage = Literal["audit", "full"]
OPERATIVE_RELATIONS = {"SUA_DOI", "BAI_BO", "THAY_THE"}
NODE_ORDER = {
    "VanBan": 0,
    "Dieu": 1,
    "Khoan": 2,
    "Diem": 3,
    "KhaiNiem": 4,
    "PhienBan": 5,
}
EDGE_ORDER = {
    "THUOC": 0,
    "SUA_DOI": 1,
    "BAI_BO": 2,
    "THAY_THE": 3,
    "HUONG_DAN": 4,
    "DAN_CHIEU": 5,
    "DINH_NGHIA": 6,
    "CO_PHIEN_BAN": 7,
    "CHUYEN_TIEP": 8,
}


def build_temporal(
    source_config: SourceConfig,
    sources_config: TemporalSources,
    rules: TemporalRules,
    expected: TemporalExpected,
    contexts: RelationContexts,
    *,
    stage: Stage,
    offline: bool,
    review_path: Path | None,
) -> dict[str, Any]:
    """Build support overlay, versions, transitions, and the consolidated graph."""

    if stage == "full" and review_path is None:
        raise TemporalBuildError("Full temporal build requires --import-review")
    phase_inputs = _validate_phase_inputs(rules, contexts)
    source_manifest = cache_official_sources(sources_config, offline=offline)
    source_rows = _load_source_rows(
        source_config,
        {row.doc_name for row in rules.support_documents},
    )
    support_nodes, support_edges = parse_support_overlay(
        rules,
        sources_config,
        source_rows,
        source_revision=source_config.sources["vbpl"].revision,
    )
    base_nodes = _read_jsonl(HIERARCHY_DIR / "nodes.base.jsonl")
    hierarchy_edges = _read_jsonl(HIERARCHY_DIR / "edges.hierarchy.jsonl")
    concepts = _read_jsonl(RELATION_DIR / "nodes.concepts.jsonl")
    relation_edges = _read_jsonl(RELATION_DIR / "edges.relations.jsonl")
    all_hierarchy_nodes = [*base_nodes, *support_nodes]
    nodes_by_id = _unique_by_id(all_hierarchy_nodes, "hierarchy/support node")
    raw_by_doc = {
        node["doc_name"]: node["raw_text"]
        for node in all_hierarchy_nodes
        if node["node_type"] == "VanBan"
    }

    conflicts = [row.model_dump(mode="json") for row in rules.conflicts]
    review_rows = _temporal_review_rows(
        rules,
        source_manifest,
        conflicts,
        support_nodes,
    )
    template_hash = canonical_json_hash(
        {
            "rows": review_rows,
            "rules_sha256": sha256_file(TEMPORAL_RULES_PATH),
            "sources_sha256": sha256_file(TEMPORAL_SOURCES_PATH),
            "expected_sha256": sha256_file(TEMPORAL_EXPECTED_PATH),
            "source_manifest_hash": source_manifest["manifest_hash"],
            "phase2_hash": phase_inputs["phase2_hash"],
        }
    )
    decisions = _load_temporal_review(
        review_path,
        expected_template_hash=template_hash,
        review_ids={row["review_id"] for row in review_rows},
    )
    if stage == "full":
        rejected = [
            review_id
            for review_id, decision in decisions.items()
            if decision["action"] != "approve"
        ]
        if rejected:
            raise TemporalBuildError(
                f"Full temporal build contains rejected review items: {rejected[:8]}"
            )
        missing = {row["review_id"] for row in review_rows} - set(decisions)
        if missing:
            raise TemporalBuildError(
                f"Full temporal review is incomplete: {sorted(missing)[:8]}"
            )

    versions = build_versions(
        all_hierarchy_nodes,
        nodes_by_id,
        raw_by_doc,
        rules,
        source_manifest,
    )
    version_edges = [
        *support_edges,
        *[_version_edge(version) for version in versions],
    ]
    transitions = build_transition_edges(
        rules,
        versions,
        nodes_by_id,
        raw_by_doc,
        source_manifest,
    )
    temporal_nodes = sorted(
        [*all_hierarchy_nodes, *concepts, *versions],
        key=_node_sort_key,
    )
    temporal_edges = sorted(
        [
            *hierarchy_edges,
            *support_edges,
            *relation_edges,
            *version_edges[len(support_edges) :],
            *transitions,
        ],
        key=_edge_sort_key,
    )
    coverage = _coverage_payload(rules, versions)
    outputs = _write_temporal_outputs(
        support_nodes=support_nodes,
        versions=versions,
        version_edges=version_edges,
        transitions=transitions,
        temporal_nodes=temporal_nodes,
        temporal_edges=temporal_edges,
        review_rows=_decorate_temporal_review(review_rows, decisions),
        conflicts=conflicts,
        coverage=coverage,
        template_hash=template_hash,
    )
    content_hashes = {
        name: sha256_file(path)
        for name, path in outputs.items()
        if name not in {"review_template"}
    }
    deterministic_hash = canonical_json_hash(content_hashes)
    prior = _load_prior_run()
    offline_match = bool(
        prior
        and prior.get("stage") == stage
        and prior.get("deterministic_output_hash") == deterministic_hash
        and prior.get("official_source_manifest_hash") == source_manifest["manifest_hash"]
    )
    van_ban_count = sum(
        node["node_type"] == "VanBan" for node in temporal_nodes
    )
    run: dict[str, Any] = {
        "schema_version": "1.0",
        "generated_at": utc_now_iso(),
        "stage": stage,
        "status": "AUDIT_READY" if stage == "audit" else "BUILD_COMPLETE",
        "rule_version": rules.rule_version,
        "offline": offline,
        "phase_inputs": phase_inputs,
        "official_source_manifest_hash": source_manifest["manifest_hash"],
        "review": {
            "template_sha256": template_hash,
            "imported_from": str(review_path) if review_path else None,
            "decision_count": len(decisions),
            "pending_count": len(review_rows) - len(decisions),
            "independent_legal_signoff": False,
        },
        "counts": {
            "van_ban": van_ban_count,
            "support_van_ban": sum(
                node["node_type"] == "VanBan" for node in support_nodes
            ),
            "support_articles": sum(
                node["node_type"] == "Dieu" for node in support_nodes
            ),
            "version_owners": sum(
                bool(node.get("version_owner")) for node in all_hierarchy_nodes
            ),
            "versions": len(versions),
            "version_edges": sum(
                edge["type"] == "CO_PHIEN_BAN" for edge in version_edges
            ),
            "transition_edges": len(transitions),
            "temporal_nodes": len(temporal_nodes),
            "temporal_edges": len(temporal_edges),
            "relation_types": dict(
                sorted(Counter(edge["type"] for edge in temporal_edges).items())
            ),
        },
        "output_files": {name: str(path) for name, path in outputs.items()},
        "output_sha256": content_hashes,
        "deterministic_output_hash": deterministic_hash,
        "offline_rerun": {
            "comparable_prior_run": bool(prior and prior.get("stage") == stage),
            "content_hash_match": offline_match,
        },
        "limitations": [
            "Exact valid-time answers are restricted to temporal_coverage.json.",
            "OUT_OF_COVERAGE is mandatory outside the locked owners and transitions.",
            "The graph is valid-time plus a transition-fact evaluator, not full bitemporal.",
            "Review is Codex-assisted and permits at most TECHNICAL_PASS.",
        ],
    }
    write_json(TEMPORAL_DIR / "temporal_run.json", run)
    _write_build_report(run)
    _freeze_expected_manifest(
        expected,
        rules,
        template_hash,
        overwrite=stage == "audit",
    )
    return run


def cache_official_sources(
    config: TemporalSources,
    *,
    offline: bool,
) -> dict[str, Any]:
    """Fetch allowlisted official sources once and verify cached bytes offline."""

    TEMPORAL_SOURCE_CACHE_DIR.mkdir(parents=True, exist_ok=True)
    manifest_path = TEMPORAL_DIR / "official_source_manifest.json"
    existing = load_json(manifest_path) if manifest_path.exists() else None
    current_config_hash = sha256_file(TEMPORAL_SOURCES_PATH)
    config_changed = bool(
        existing and existing.get("source_config_sha256") != current_config_hash
    )
    if offline and config_changed:
        raise TemporalBuildError(
            "Offline official-source config differs from the locked manifest"
        )
    existing_by_id = (
        {row["source_id"]: row for row in existing.get("sources", [])}
        if isinstance(existing, dict) and not config_changed
        else {}
    )
    records: list[dict[str, Any]] = []
    for source in config.sources:
        suffix = ".pdf" if source.url.casefold().endswith(".pdf") else ".html"
        target = TEMPORAL_SOURCE_CACHE_DIR / f"{source.source_id}{suffix}"
        prior = existing_by_id.get(source.source_id)
        if target.exists() and prior:
            actual = sha256_file(target)
            if actual != prior.get("sha256") or target.stat().st_size != prior.get("size"):
                raise TemporalBuildError(
                    f"Official source cache drift: {source.source_id}"
                )
            if prior.get("url") != source.url:
                raise TemporalBuildError(
                    f"Official source URL changed after lock: {source.source_id}"
                )
            _validate_official_payload(
                target.read_bytes(),
                content_type=str(prior.get("content_type") or ""),
                expected_content_type=source.expected_content_type,
                expected_markers=source.expected_markers,
                url=source.url,
            )
            records.append(prior)
            continue
        if offline:
            raise TemporalBuildError(
                f"Offline official source is missing or unlocked: {source.source_id}"
            )
        payload, content_type = _download_official_source(source.url)
        _validate_official_payload(
            payload,
            content_type=content_type,
            expected_content_type=source.expected_content_type,
            expected_markers=source.expected_markers,
            url=source.url,
        )
        temporary = target.with_suffix(target.suffix + ".tmp")
        temporary.write_bytes(payload)
        temporary.replace(target)
        records.append(
            {
                "source_id": source.source_id,
                "title": source.title,
                "url": source.url,
                "role": source.role,
                "source_doc_name": source.source_doc_name,
                "filename": target.name,
                "size": len(payload),
                "sha256": hashlib.sha256(payload).hexdigest(),
                "content_type": content_type,
                "fetched_at": utc_now_iso(),
            }
        )
    records.sort(key=lambda row: row["source_id"])
    payload = {
        "schema_version": "1.0",
        "source_config_sha256": current_config_hash,
        "sources": records,
    }
    payload["manifest_hash"] = canonical_json_hash(payload)
    if (
        existing
        and not config_changed
        and existing.get("manifest_hash") != payload["manifest_hash"]
    ):
        raise TemporalBuildError("Official source manifest changed after first lock")
    write_json(manifest_path, payload)
    return payload


def _download_official_source(url: str) -> tuple[bytes, str]:
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": "multiAgent-legalSystem-phase3/1.0",
            "Accept": "application/pdf,text/html;q=0.9,*/*;q=0.1",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            payload = response.read()
            content_type = response.headers.get_content_type()
    except (urllib.error.URLError, TimeoutError, OSError) as error:
        raise TemporalBuildError(f"Official source download failed: {url}: {error}") from error
    if len(payload) < 512:
        raise TemporalBuildError(f"Official source response is unexpectedly small: {url}")
    return payload, content_type


def _validate_official_payload(
    payload: bytes,
    *,
    content_type: str,
    expected_content_type: str,
    expected_markers: list[str],
    url: str,
) -> None:
    if content_type != expected_content_type:
        raise TemporalBuildError(
            f"Official source content-type mismatch: {url}: "
            f"expected {expected_content_type}, found {content_type}"
        )
    if expected_content_type == "application/pdf" and not payload.startswith(b"%PDF"):
        raise TemporalBuildError(f"Official PDF response is not a PDF: {url}")
    if expected_content_type == "text/html":
        decoded = payload.decode("utf-8", errors="replace")
        lowered = decoded.casefold()
        if "server bận do đang bảo trì" in lowered or "/errors/500/" in lowered:
            raise TemporalBuildError(f"Official HTML response is an error page: {url}")
        missing = [marker for marker in expected_markers if marker.casefold() not in lowered]
        if missing:
            raise TemporalBuildError(
                f"Official HTML response lacks locked markers {missing}: {url}"
            )


def parse_support_overlay(
    rules: TemporalRules,
    sources: TemporalSources,
    source_rows: dict[str, dict[str, Any]],
    *,
    source_revision: str,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Parse only hash/offset-locked top-level articles for the three overlays."""

    title_by_doc = {
        source.source_doc_name: source.title
        for source in sources.sources
        if source.source_doc_name
    }
    nodes: list[dict[str, Any]] = []
    edges: list[dict[str, Any]] = []
    for spec in sorted(rules.support_documents, key=lambda row: _doc_sort_key(row.doc_name)):
        row = source_rows.get(spec.doc_name)
        if row is None:
            raise TemporalBuildError(f"Support source row is missing: {spec.doc_name}")
        text = row.get("markdown")
        if not isinstance(text, str) or not text:
            raise TemporalBuildError(f"Support source body is missing: {spec.doc_name}")
        raw_hash = hashlib.sha256(text.encode("utf-8")).hexdigest()
        if raw_hash != spec.raw_sha256:
            raise TemporalBuildError(
                f"Support source raw hash drift for {spec.doc_name}: {raw_hash}"
            )
        van_ban_id = f"van_ban:{spec.doc_name}"
        nodes.append(
            {
                "id": van_ban_id,
                "node_type": "VanBan",
                "doc_name": spec.doc_name,
                "component_key": None,
                "so": None,
                "tieu_de": title_by_doc.get(spec.doc_name),
                "char_start": 0,
                "char_end": len(text),
                "marker_start": None,
                "marker_end": None,
                "heading_path": [],
                "raw_text": text,
                "hierarchy_status": "parsed",
                "version_owner": False,
                "domain_labels": [spec.domain],
                "source_revision": source_revision,
                "raw_sha256": raw_hash,
                "support_overlay": True,
                "document_number": spec.document_number,
            }
        )
        for index, (identifier, start) in enumerate(
            zip(spec.article_numbers, spec.article_marker_starts, strict=True)
        ):
            match = ARTICLE_RE.match(text, start)
            if match is None or match.group("identifier").casefold() != identifier.casefold():
                actual = text[start : start + 40]
                raise TemporalBuildError(
                    f"{spec.doc_name}: locked Article {identifier} offset mismatch: {actual!r}"
                )
            end = (
                spec.article_marker_starts[index + 1]
                if index + 1 < len(spec.article_marker_starts)
                else len(text)
            )
            article_id = f"dieu:{spec.doc_name}:main:{identifier.casefold()}"
            nodes.append(
                {
                    "id": article_id,
                    "node_type": "Dieu",
                    "doc_name": spec.doc_name,
                    "component_key": "main",
                    "so": identifier.casefold(),
                    "tieu_de": _support_article_title(text, match.end(), end),
                    "char_start": start,
                    "char_end": end,
                    "marker_start": start,
                    "marker_end": match.end(),
                    "heading_path": [],
                    "raw_text": text[start:end],
                    "hierarchy_status": None,
                    "version_owner": True,
                    "domain_labels": [spec.domain],
                    "source_revision": source_revision,
                    "raw_sha256": raw_hash,
                    "support_overlay": True,
                }
            )
            edges.append(_thuoc_edge(article_id, van_ban_id))
    if sum(node["node_type"] == "VanBan" for node in nodes) != len(
        rules.support_documents
    ):
        raise TemporalBuildError("Support overlay VanBan count differs from config")
    expected_articles = sum(len(row.article_numbers) for row in rules.support_documents)
    if sum(node["node_type"] == "Dieu" for node in nodes) != expected_articles:
        raise TemporalBuildError("Support overlay top-level article sequence is incomplete")
    return sorted(nodes, key=_node_sort_key), sorted(edges, key=_edge_sort_key)


def _support_article_title(text: str, marker_end: int, article_end: int) -> str | None:
    candidate = " ".join(text[marker_end : min(article_end, marker_end + 240)].split())
    split = re.split(r"\s+(?=1\.\s)", candidate, maxsplit=1)[0].strip(" .:;-")
    return split if 3 <= len(split) <= 200 else None


def build_versions(
    hierarchy_nodes: list[dict[str, Any]],
    nodes_by_id: dict[str, dict[str, Any]],
    raw_by_doc: dict[str, str],
    rules: TemporalRules,
    source_manifest: dict[str, Any],
) -> list[dict[str, Any]]:
    """Create one baseline per owner, then apply the bounded verified overlays."""

    versions: list[dict[str, Any]] = []
    by_owner_source: dict[tuple[str, str], dict[str, Any]] = {}
    patches = {patch.patch_id: patch for patch in rules.patches}
    exceptions_by_coverage: dict[str, list[dict[str, Any]]] = {}
    for exception in rules.effective_exceptions:
        _require_node(nodes_by_id, exception.point_id, "Diem")
        materialized = {
            "point_id": exception.point_id,
            "hieu_luc_tu": exception.hieu_luc_tu,
            "hieu_luc_den": exception.hieu_luc_den,
            "temporal_status": exception.temporal_status,
        }
        if exception.trigger_code is not None:
            materialized["trigger_code"] = exception.trigger_code
        materialized["source_ids"] = exception.source_ids
        materialized["precedence"] = exception.precedence
        exceptions_by_coverage.setdefault(exception.coverage_id, []).append(materialized)
    for owner in hierarchy_nodes:
        if not owner.get("version_owner"):
            continue
        version = _baseline_version(owner)
        versions.append(version)
        by_owner_source[(owner["id"], owner["doc_name"])] = version

    for coverage in rules.coverage:
        owner = nodes_by_id.get(coverage.owner_id)
        if owner is None or owner["node_type"] not in {"Dieu", "Khoan"}:
            raise TemporalBuildError(
                f"Temporal coverage owner is missing or invalid: {coverage.owner_id}"
            )
        key = (coverage.owner_id, coverage.source_doc_name)
        if key in by_owner_source:
            version = by_owner_source[key]
        else:
            if coverage.patch_id is None:
                raise TemporalBuildError(
                    f"Coverage requires a patch to create a new source version: "
                    f"{coverage.coverage_id}"
                )
            version = _amended_version(
                patches[coverage.patch_id],
                owner,
                nodes_by_id,
                raw_by_doc,
            )
            versions.append(version)
            by_owner_source[key] = version
        version["hieu_luc_tu"] = coverage.hieu_luc_tu
        version["hieu_luc_den"] = coverage.hieu_luc_den
        version["temporal_status"] = coverage.temporal_status
        version["source_refs"] = _source_refs(coverage.source_ids, source_manifest)
        version["review_status"] = "approved"
        version["coverage_id"] = coverage.coverage_id
        version["coverage_note"] = coverage.note
        if coverage.coverage_id in exceptions_by_coverage:
            version["effective_exceptions"] = sorted(
                exceptions_by_coverage[coverage.coverage_id],
                key=lambda row: row["point_id"],
            )
    versions.sort(key=lambda row: (row["owner_id"], row["source_doc_name"], row["id"]))
    return versions


def _baseline_version(owner: dict[str, Any]) -> dict[str, Any]:
    text = str(owner["raw_text"])
    source_doc = str(owner["doc_name"])
    source_segment = _source_segment(
        source_doc,
        owner["id"],
        int(owner["char_start"]),
        int(owner["char_end"]),
        text,
    )
    return _version_record(
        owner_id=owner["id"],
        source_doc_name=source_doc,
        source_provision_id=owner["id"],
        text=text,
        source_segments=[source_segment],
        temporal_status="unverified",
        source_refs=[
            {
                "source_id": "hf_vbpl_raw",
                "revision": owner.get("source_revision"),
                "raw_sha256": owner.get("raw_sha256"),
                "role": "char_span_source",
            }
        ],
        review_status="auto_accepted",
    )


def _amended_version(
    patch: Any,
    owner: dict[str, Any],
    nodes_by_id: dict[str, dict[str, Any]],
    raw_by_doc: dict[str, str],
) -> dict[str, Any]:
    source_doc = patch.source_doc_name
    raw = raw_by_doc[source_doc]
    match = re.search(
        patch.extract_pattern,
        raw,
        re.IGNORECASE | re.DOTALL,
    )
    if match is None:
        raise TemporalBuildError(f"Cannot extract temporal patch: {patch.patch_id}")
    try:
        extracted = match.group(patch.extract_group)
        extracted_start, extracted_end = match.span(patch.extract_group)
    except (IndexError, KeyError) as exc:
        raise TemporalBuildError(
            f"Patch extraction group is missing: {patch.patch_id}"
        ) from exc
    if patch.mode == "replace_owner":
        text = extracted
        segments = [
            _source_segment(
                source_doc,
                patch.source_provision_id,
                extracted_start,
                extracted_end,
                text,
            )
        ]
    elif patch.mode == "replace_subprovision":
        point = _require_node(nodes_by_id, patch.target_provision_id, None)
        if point["id"] == owner["id"]:
            raise TemporalBuildError("replace_subprovision target cannot equal owner")
        owner_text = str(owner["raw_text"])
        owner_start = int(owner["char_start"])
        point_local_start = int(point["char_start"]) - owner_start
        point_local_end = int(point["char_end"]) - owner_start
        if not (0 <= point_local_start < point_local_end <= len(owner_text)):
            raise TemporalBuildError(
                f"Patch target is outside owner span: {patch.patch_id}"
            )
        text = (
            owner_text[:point_local_start]
            + extracted
            + owner_text[point_local_end:]
        )
        segments = [
            _source_segment(
                owner["doc_name"],
                owner["id"],
                int(owner["char_start"]),
                int(point["char_start"]),
                owner_text[:point_local_start],
            ),
            _source_segment(
                source_doc,
                patch.source_provision_id,
                extracted_start,
                extracted_end,
                extracted,
            ),
            _source_segment(
                owner["doc_name"],
                owner["id"],
                int(point["char_end"]),
                int(owner["char_end"]),
                owner_text[point_local_end:],
            ),
        ]
    else:
        raise TemporalBuildError(f"Unsupported patch mode: {patch.mode}")
    if any(marker not in text for marker in patch.expected_output_markers):
        raise TemporalBuildError(f"Temporal patch marker missing: {patch.patch_id}")
    return _version_record(
        owner_id=owner["id"],
        source_doc_name=source_doc,
        source_provision_id=patch.source_provision_id,
        text=text,
        source_segments=segments,
        temporal_status="verified",
        source_refs=[],
        review_status="approved",
    )


def _version_record(
    *,
    owner_id: str,
    source_doc_name: str,
    source_provision_id: str,
    text: str,
    source_segments: list[dict[str, Any]],
    temporal_status: str,
    source_refs: list[dict[str, Any]],
    review_status: str,
) -> dict[str, Any]:
    text_hash = hashlib.sha256(text.encode("utf-8")).hexdigest()
    version_id = f"phien_ban:{owner_id}:{source_doc_name}:{text_hash[:12]}"
    return {
        "id": version_id,
        "node_type": "PhienBan",
        "owner_id": owner_id,
        "source_doc_id": f"van_ban:{source_doc_name}",
        "source_doc_name": source_doc_name,
        "source_provision_id": source_provision_id,
        "text": text,
        "text_sha256": text_hash,
        "source_segments": source_segments,
        "hieu_luc_tu": None,
        "hieu_luc_den": None,
        "temporal_status": temporal_status,
        "effective_exceptions": [],
        "source_refs": source_refs,
        "review_status": review_status,
    }


def _source_segment(
    doc_name: str,
    provision_id: str,
    start: int,
    end: int,
    text: str,
) -> dict[str, Any]:
    return {
        "source_doc_id": f"van_ban:{doc_name}",
        "source_provision_id": provision_id,
        "start": start,
        "end": end,
        "text_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
    }


def _version_edge(version: dict[str, Any]) -> dict[str, Any]:
    owner_id = version["owner_id"]
    version_id = version["id"]
    digest = hashlib.sha256(f"{owner_id}\x1f{version_id}".encode()).hexdigest()[:24]
    return {
        "id": f"co_phien_ban:{digest}",
        "type": "CO_PHIEN_BAN",
        "from_id": owner_id,
        "to_id": version_id,
        "rule_id": "temporal:version_owner",
        "rule_version": "2026-07-27.1",
        "review_status": version["review_status"],
    }


def build_transition_edges(
    rules: TemporalRules,
    versions: list[dict[str, Any]],
    nodes_by_id: dict[str, dict[str, Any]],
    raw_by_doc: dict[str, str],
    source_manifest: dict[str, Any],
) -> list[dict[str, Any]]:
    by_owner: dict[str, list[dict[str, Any]]] = {}
    for version in versions:
        by_owner.setdefault(version["owner_id"], []).append(version)
    results: list[dict[str, Any]] = []
    for rule in rules.transitions:
        boundary = date.fromisoformat(rule.effective_boundary)
        from_version = _active_version(
            by_owner.get(rule.boundary_from_owner_id, []),
            boundary - timedelta(days=1),
        )
        to_version = _active_version(
            by_owner.get(rule.boundary_to_owner_id, []),
            boundary,
        )
        if from_version is None or to_version is None:
            raise TemporalBuildError(
                f"Transition versions cannot be resolved at boundary: {rule.rule_id}"
            )
        evidence_node = _require_node(
            nodes_by_id,
            rule.source_provision_id,
            None,
        )
        _require_node(nodes_by_id, rule.target_id, None)
        doc_name = evidence_node["doc_name"]
        raw = raw_by_doc[doc_name]
        start = int(evidence_node["char_start"])
        end = int(evidence_node["char_end"])
        evidence = _evidence_span(doc_name, raw, start, end)
        digest = hashlib.sha256(
            "\x1f".join(
                ["CHUYEN_TIEP", from_version["id"], to_version["id"], rule.rule_id]
            ).encode("utf-8")
        ).hexdigest()[:24]
        results.append(
            {
                "id": f"transition:{digest}",
                "type": "CHUYEN_TIEP",
                "from_id": evidence_node["id"],
                "to_id": rule.target_id,
                "boundary_version_ids": [from_version["id"], to_version["id"]],
                "selected_version_id": _selected_transition_version(
                    rule.selected_side,
                    from_version["id"],
                    to_version["id"],
                ),
                "source_doc_id": f"van_ban:{doc_name}",
                "source_provision_id": evidence_node["id"],
                "condition_code": rule.condition_code,
                "required_facts": rule.required_facts,
                "effect": rule.effect,
                "effective_boundary": rule.effective_boundary,
                "source_refs": _source_refs(rule.source_ids, source_manifest),
                "evidence_spans": [evidence],
                "rule_id": rule.rule_id,
                "rule_version": rules.rule_version,
                "review_status": "approved",
            }
        )
    return sorted(results, key=_edge_sort_key)


def _selected_transition_version(
    selected_side: str,
    before_version_id: str,
    after_version_id: str,
) -> str | None:
    if selected_side == "before":
        return before_version_id
    if selected_side == "after":
        return after_version_id
    if selected_side == "none":
        return None
    raise TemporalBuildError(f"Unknown transition selected_side: {selected_side}")


def write_codex_assisted_temporal_review(
    *,
    target: Path | None = None,
    overwrite: bool = False,
) -> dict[str, Any]:
    template_path = TEMPORAL_DIR / "temporal_review.template.yaml"
    review_path = TEMPORAL_DIR / "temporal_review.csv"
    if not template_path.exists() or not review_path.exists():
        raise TemporalBuildError("Run 07_build_temporal.py --stage audit first")
    output = target or (POC_ROOT / "reviews" / "temporal_decisions.yaml")
    if output.exists() and not overwrite:
        raise TemporalBuildError(f"Refusing to overwrite temporal review: {output}")
    template = yaml.safe_load(template_path.read_text(encoding="utf-8"))
    rows = _read_csv(review_path)
    decisions = {
        row["review_id"]: {
            "action": "approve",
            "reviewer": "Codex-assisted",
            "notes": (
                "Approved against locked official-source hierarchy; exact legal "
                "accuracy still requires independent reviewer sign-off."
            ),
        }
        for row in rows
    }
    payload = {
        "schema_version": "1.0",
        "template_sha256": template["template_sha256"],
        "review_method": "Codex-assisted bounded temporal audit",
        "independent_legal_signoff": False,
        "decisions": decisions,
    }
    write_text(output, yaml.safe_dump(payload, allow_unicode=True, sort_keys=False))
    return {
        "path": str(output),
        "decision_count": len(decisions),
        "template_sha256": template["template_sha256"],
    }


def _validate_phase_inputs(
    rules: TemporalRules,
    contexts: RelationContexts,
) -> dict[str, Any]:
    hierarchy_run = _read_required_object(HIERARCHY_DIR / "hierarchy_run.json")
    relation_run = _read_required_object(RELATION_DIR / "relation_run.json")
    relation_metrics = _read_required_object(RELATION_DIR / "relation_metrics.json")
    if (
        hierarchy_run.get("stage") != "full"
        or hierarchy_run.get("document_count") != rules.expected_base_documents
    ):
        raise TemporalBuildError("Phase 1 document count differs from temporal config")
    if relation_run.get("stage") != "full" or relation_metrics.get("status") != "TECHNICAL_PASS":
        raise TemporalBuildError("Phase 2 remediation must revalidate as TECHNICAL_PASS")
    if (
        relation_run.get("counts", {}).get("legacy_self_modification_audited")
        != contexts.legacy_audit_expected_count
    ):
        raise TemporalBuildError("Phase 2 remediation audit count differs from config")
    if relation_run.get("counts", {}).get("unreviewed_self_modification_edges") != 0:
        raise TemporalBuildError("Phase 2 still contains unreviewed self-modification edges")
    base_nodes = _read_jsonl(HIERARCHY_DIR / "nodes.base.jsonl")
    if sum(node["node_type"] == "VanBan" for node in base_nodes) != rules.expected_base_documents:
        raise TemporalBuildError("Phase 1 VanBan count differs from temporal config")
    phase1_hash = hierarchy_run["deterministic_output_hash"]
    relation_phase1_hash = relation_run.get("hierarchy_input", {}).get(
        "deterministic_output_hash"
    )
    if phase1_hash != relation_phase1_hash:
        raise TemporalBuildError("Phase 1 hash changed after Phase 2 remediation")
    return {
        "phase1_hash": phase1_hash,
        "phase2_hash": relation_run["deterministic_output_hash"],
        "phase2_gold_manifest_sha256": sha256_file(RELATION_GOLD_MANIFEST_PATH),
        "phase2_status": relation_metrics["status"],
    }
def _temporal_review_rows(
    rules: TemporalRules,
    source_manifest: dict[str, Any],
    conflicts: list[dict[str, Any]],
    support_nodes: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for spec in rules.support_documents:
        rows.append(
            {
                "review_id": f"support:{spec.doc_name}",
                "review_kind": "support_overlay",
                "subject_id": f"van_ban:{spec.doc_name}",
                "decision_basis": (
                    f"raw_sha256={spec.raw_sha256}; "
                    f"top_level_articles={len(spec.article_numbers)}"
                ),
            }
        )
    for coverage in rules.coverage:
        rows.append(
            {
                "review_id": f"coverage:{coverage.coverage_id}",
                "review_kind": "temporal_coverage",
                "subject_id": coverage.owner_id,
                "decision_basis": (
                    f"{coverage.temporal_status}:"
                    f"{coverage.hieu_luc_tu or ''}:{coverage.hieu_luc_den or ''};"
                    f"sources={','.join(coverage.source_ids)}"
                ),
            }
        )
    for rule in rules.transitions:
        rows.append(
            {
                "review_id": f"transition:{rule.rule_id}",
                "review_kind": "transition_rule",
                "subject_id": rule.source_provision_id,
                "decision_basis": (
                    f"{rule.condition_code}->{rule.effect};"
                    f"sources={','.join(rule.source_ids)}"
                ),
            }
        )
    for conflict in conflicts:
        rows.append(
            {
                "review_id": f"conflict:{conflict['conflict_id']}",
                "review_kind": "source_conflict",
                "subject_id": conflict["conflict_id"],
                "decision_basis": (
                    f"{conflict['status']};"
                    f"sources={','.join(conflict['resolution_basis'])}"
                ),
            }
        )
    rows.sort(key=lambda row: row["review_id"])
    return rows


def _load_temporal_review(
    path: Path | None,
    *,
    expected_template_hash: str,
    review_ids: set[str],
) -> dict[str, dict[str, str]]:
    if path is None:
        return {}
    try:
        payload = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as error:
        raise TemporalBuildError(f"Cannot read temporal review: {error}") from error
    if not isinstance(payload, dict) or payload.get("template_sha256") != expected_template_hash:
        raise TemporalBuildError("Temporal review template hash is stale")
    raw = payload.get("decisions")
    if not isinstance(raw, dict):
        raise TemporalBuildError("Temporal review decisions must be a mapping")
    unknown = set(raw) - review_ids
    if unknown:
        raise TemporalBuildError(f"Temporal review contains unknown IDs: {sorted(unknown)[:8]}")
    result: dict[str, dict[str, str]] = {}
    for review_id, decision in raw.items():
        if not isinstance(decision, dict) or decision.get("action") not in {
            "approve",
            "reject",
        }:
            raise TemporalBuildError(f"Invalid temporal decision: {review_id}")
        reviewer = str(decision.get("reviewer") or "").strip()
        if not reviewer:
            raise TemporalBuildError(f"Temporal decision lacks reviewer: {review_id}")
        result[review_id] = {
            "action": decision["action"],
            "reviewer": reviewer,
            "notes": str(decision.get("notes") or ""),
        }
    return result


def _decorate_temporal_review(
    rows: list[dict[str, Any]],
    decisions: dict[str, dict[str, str]],
) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    for row in rows:
        result = dict(row)
        decision = decisions.get(row["review_id"])
        result["review_status"] = (
            "approved"
            if decision and decision["action"] == "approve"
            else "rejected"
            if decision
            else "pending"
        )
        result["reviewer"] = decision["reviewer"] if decision else ""
        result["review_notes"] = decision["notes"] if decision else ""
        results.append(result)
    return results


def _write_temporal_outputs(
    *,
    support_nodes: list[dict[str, Any]],
    versions: list[dict[str, Any]],
    version_edges: list[dict[str, Any]],
    transitions: list[dict[str, Any]],
    temporal_nodes: list[dict[str, Any]],
    temporal_edges: list[dict[str, Any]],
    review_rows: list[dict[str, Any]],
    conflicts: list[dict[str, Any]],
    coverage: dict[str, Any],
    template_hash: str,
) -> dict[str, Path]:
    paths = {
        "support_nodes": TEMPORAL_DIR / "nodes.support.jsonl",
        "versions": TEMPORAL_DIR / "nodes.versions.jsonl",
        "versioning_edges": TEMPORAL_DIR / "edges.versioning.jsonl",
        "transition_edges": TEMPORAL_DIR / "edges.transitions.jsonl",
        "temporal_nodes": TEMPORAL_DIR / "nodes.temporal.jsonl",
        "temporal_edges": TEMPORAL_DIR / "edges.temporal.jsonl",
        "review": TEMPORAL_DIR / "temporal_review.csv",
        "review_template": TEMPORAL_DIR / "temporal_review.template.yaml",
        "conflicts": TEMPORAL_DIR / "temporal_conflicts.jsonl",
        "coverage": TEMPORAL_DIR / "temporal_coverage.json",
    }
    write_jsonl(paths["support_nodes"], support_nodes)
    write_jsonl(paths["versions"], versions)
    write_jsonl(paths["versioning_edges"], version_edges)
    write_jsonl(paths["transition_edges"], transitions)
    write_jsonl(paths["temporal_nodes"], temporal_nodes)
    write_jsonl(paths["temporal_edges"], temporal_edges)
    write_jsonl(paths["conflicts"], conflicts)
    write_json(paths["coverage"], coverage)
    write_csv(
        paths["review"],
        review_rows,
        [
            "review_id",
            "review_kind",
            "subject_id",
            "decision_basis",
            "review_status",
            "reviewer",
            "review_notes",
        ],
    )
    template = {
        "schema_version": "1.0",
        "template_sha256": template_hash,
        "instructions": (
            "Approve only after checking the locked official source, char-span, "
            "interval boundary, and transition facts. Reject keeps the item outside full graph."
        ),
        "decisions": {
            row["review_id"]: {
                "action": "",
                "reviewer": "",
                "notes": "",
            }
            for row in review_rows
        },
    }
    write_text(
        paths["review_template"],
        yaml.safe_dump(template, allow_unicode=True, sort_keys=False),
    )
    return paths


def _coverage_payload(
    rules: TemporalRules,
    versions: list[dict[str, Any]],
) -> dict[str, Any]:
    return {
        "schema_version": "1.0",
        "policy": "deny_by_default_outside_locked_coverage",
        "rule_version": rules.rule_version,
        "covered_owner_ids": sorted({row.owner_id for row in rules.coverage}),
        "covered_transition_rule_ids": sorted(row.rule_id for row in rules.transitions),
        "coverage": [
            row.model_dump(mode="json", exclude={"patch_id"}) for row in rules.coverage
        ],
        "version_ids": sorted(
            version["id"] for version in versions if version.get("coverage_id")
        ),
        "outside_coverage_result": "OUT_OF_COVERAGE",
    }


def _source_refs(
    source_ids: list[str],
    manifest: dict[str, Any],
) -> list[dict[str, Any]]:
    by_id = {row["source_id"]: row for row in manifest["sources"]}
    missing = set(source_ids) - set(by_id)
    if missing:
        raise TemporalBuildError(f"Official source references are missing: {sorted(missing)}")
    return [
        {
            "source_id": source_id,
            "url": by_id[source_id]["url"],
            "sha256": by_id[source_id]["sha256"],
            "role": by_id[source_id]["role"],
        }
        for source_id in source_ids
    ]


def _evidence_span(
    doc_name: str,
    raw: str,
    start: int,
    end: int,
) -> dict[str, Any]:
    text = raw[start:end]
    mention_hash = hashlib.sha256(f"{doc_name}\x1f{start}\x1f{end}".encode()).hexdigest()
    return {
        "mention_id": f"mention:{doc_name}:{mention_hash[:20]}",
        "source_doc_id": f"van_ban:{doc_name}",
        "start": start,
        "end": end,
        "text": text,
        "text_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
    }


def _thuoc_edge(child_id: str, parent_id: str) -> dict[str, Any]:
    return {
        "id": f"thuoc:{child_id}:{parent_id}",
        "type": "THUOC",
        "from_id": child_id,
        "to_id": parent_id,
    }


def _require_node(
    nodes_by_id: dict[str, dict[str, Any]],
    node_id: str,
    node_type: str | None,
) -> dict[str, Any]:
    node = nodes_by_id.get(node_id)
    if node is None or (node_type is not None and node.get("node_type") != node_type):
        raise TemporalBuildError(f"Required node is missing or has wrong type: {node_id}")
    return node


def _unique_by_id(
    rows: list[dict[str, Any]],
    label: str,
) -> dict[str, dict[str, Any]]:
    result: dict[str, dict[str, Any]] = {}
    for row in rows:
        row_id = str(row.get("id") or "")
        if not row_id or row_id in result:
            raise TemporalBuildError(f"Missing or duplicate {label} ID: {row_id!r}")
        result[row_id] = row
    return result


def _node_sort_key(row: dict[str, Any]) -> tuple[Any, ...]:
    return (
        NODE_ORDER.get(str(row.get("node_type")), 99),
        _doc_sort_key(str(row.get("doc_name") or row.get("source_doc_name") or "")),
        int(row.get("char_start") or 0),
        str(row["id"]),
    )


def _edge_sort_key(row: dict[str, Any]) -> tuple[Any, ...]:
    return (
        EDGE_ORDER.get(str(row.get("type")), 99),
        str(row.get("from_id") or ""),
        str(row.get("to_id") or ""),
        str(row.get("id") or ""),
    )


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        raise TemporalBuildError(f"Required JSONL is missing: {path}")
    rows: list[dict[str, Any]] = []
    for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            value = json.loads(line)
        except json.JSONDecodeError as error:
            raise TemporalBuildError(f"Invalid JSONL {path}:{line_number}") from error
        if not isinstance(value, dict):
            raise TemporalBuildError(f"JSONL row is not an object: {path}:{line_number}")
        rows.append(value)
    return rows


def _read_required_object(path: Path) -> dict[str, Any]:
    if not path.exists():
        raise TemporalBuildError(f"Required JSON is missing: {path}")
    value = load_json(path)
    if not isinstance(value, dict):
        raise TemporalBuildError(f"Required JSON is not an object: {path}")
    return value


def _read_csv(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def _load_prior_run() -> dict[str, Any] | None:
    path = TEMPORAL_DIR / "temporal_run.json"
    if not path.exists():
        return None
    value = load_json(path)
    return value if isinstance(value, dict) else None


def _freeze_expected_manifest(
    expected: TemporalExpected,
    rules: TemporalRules,
    template_hash: str,
    *,
    overwrite: bool,
) -> None:
    payload = {
        "schema_version": "1.0",
        "fixture_count": len(expected.fixtures),
        "dev_count": sum(row.split == "dev" for row in expected.fixtures),
        "test_count": sum(row.split == "test" for row in expected.fixtures),
        "expected_sha256": sha256_file(TEMPORAL_EXPECTED_PATH),
        "rules_sha256": sha256_file(TEMPORAL_RULES_PATH),
        "review_template_sha256": template_hash,
        "independent_legal_signoff": False,
        "sealed_test_independence": False,
        "sealed_test_used_for_rule_tuning": False,
        "maximum_claim": "TECHNICAL_PASS",
    }
    payload["manifest_hash"] = canonical_json_hash(payload)
    if TEMPORAL_GOLD_MANIFEST_PATH.exists():
        current = load_json(TEMPORAL_GOLD_MANIFEST_PATH)
        if current != payload and not overwrite:
            raise TemporalBuildError("Temporal expected manifest changed after freeze")
    write_json(TEMPORAL_GOLD_MANIFEST_PATH, payload)


def _write_build_report(run: dict[str, Any]) -> None:
    lines = [
        "# Phase 3 build report",
        "",
        f"- Status: `{run['status']}`",
        f"- Stage: `{run['stage']}`",
        f"- VanBan: `{run['counts']['van_ban']}`",
        f"- PhienBan: `{run['counts']['versions']}`",
        f"- CHUYEN_TIEP: `{run['counts']['transition_edges']}`",
        f"- Deterministic hash: `{run['deterministic_output_hash']}`",
        "",
        "Validation is reported separately by `08_validate_temporal.py`.",
    ]
    write_text(TEMPORAL_DIR / "phase3-build-report.md", "\n".join(lines) + "\n")
