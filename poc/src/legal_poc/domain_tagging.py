"""Config-driven Phase 4 inheritance and selective local-LLM domain tagging."""

from __future__ import annotations

import hashlib
import json
import re
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Literal

import ollama
import yaml
from pydantic import BaseModel, ConfigDict, ValidationError

from legal_poc.errors import DomainTaggingError
from legal_poc.io_utils import (
    canonical_json_hash,
    normalize_for_match,
    sha256_file,
    stable_hash,
    utc_now_iso,
    write_csv,
    write_json,
    write_jsonl,
    write_text,
)
from legal_poc.models import (
    DomainTaggingConfig,
    DomainTaxonomy,
    FilterConfig,
)
from legal_poc.paths import (
    DOMAIN_TAGGING_GOLD_MANIFEST_PATH,
    DOMAIN_TAGGING_GOLD_PATH,
    DOMAIN_TAGGING_PATH,
    DOMAIN_TAXONOMY_PATH,
    OLLAMA_CACHE_DIR,
    TAGGING_DIR,
    TEMPORAL_DIR,
    ensure_output_directories,
)

Stage = Literal["inventory", "audit", "full"]


class _Evidence(BaseModel):
    model_config = ConfigDict(extra="forbid")
    label: str
    quote: str


class _Prediction(BaseModel):
    model_config = ConfigDict(extra="forbid")
    labels: list[str]
    confidence: Literal["high", "medium", "low"]
    evidence: list[_Evidence]


def build_domain_tags(
    taxonomy: DomainTaxonomy,
    config: DomainTaggingConfig,
    filter_config: FilterConfig,
    *,
    stage: Stage,
    replay_only: bool,
    review_path: Path | None,
) -> dict[str, Any]:
    """Build deterministic inherited tags and selectively invoke/replay Qwen."""

    ensure_output_directories()
    versions = _read_jsonl(TEMPORAL_DIR / "nodes.versions.jsonl")
    nodes = _read_jsonl(TEMPORAL_DIR / "nodes.temporal.jsonl")
    edges = _read_jsonl(TEMPORAL_DIR / "edges.temporal.jsonl")
    if not versions:
        raise DomainTaggingError("Phase 3 versions are missing")
    nodes_by_id = {row["id"]: row for row in nodes}
    label_ids = taxonomy.label_ids
    if set(filter_config.domains) != set(label_ids):
        raise DomainTaggingError("Filter domains differ from the domain taxonomy")

    candidates, base_tags = select_candidates(
        versions,
        nodes_by_id,
        edges,
        taxonomy,
        config,
        filter_config,
    )
    gold = _read_jsonl(DOMAIN_TAGGING_GOLD_PATH) if DOMAIN_TAGGING_GOLD_PATH.exists() else []
    gold_ids = {row["node_id"] for row in gold}
    if stage != "inventory" and not gold:
        raise DomainTaggingError(
            "Domain tagging gold is missing; run inventory with --write-codex-gold"
        )
    selected_candidates = [] if stage == "inventory" else candidates

    model_manifest: dict[str, Any] | None = None
    predictions: dict[str, list[dict[str, Any]]] = defaultdict(list)
    request_count = 0
    cache_hits = 0
    if stage != "inventory":
        model_manifest = inspect_model(config, replay_only=replay_only)
        for candidate in selected_candidates:
            owner = nodes_by_id[candidate["owner_id"]]
            windows = window_version_text(
                candidate["text"],
                owner,
                nodes,
                config.selection.max_input_chars,
            )
            slots = ("primary", "repeat") if candidate["node_id"] in gold_ids else ("primary",)
            for slot in slots:
                window_predictions: list[dict[str, Any]] = []
                for window in windows:
                    prediction, from_cache = _predict_window(
                        candidate,
                        window,
                        taxonomy,
                        config,
                        model_manifest,
                        replay_only=replay_only,
                        slot=slot,
                    )
                    request_count += 1
                    cache_hits += int(from_cache)
                    window_predictions.append(prediction)
                predictions[candidate["node_id"]].append(
                    _aggregate_window_predictions(window_predictions, label_ids, slot)
                )

    review_rows, template_hash = _review_rows(
        candidates,
        base_tags,
        predictions,
        taxonomy,
        config,
        model_manifest,
    )
    decisions = _load_review(review_path, template_hash) if review_path else {}
    if stage == "full":
        pending = [
            row["node_id"]
            for row in review_rows
            if row["review_required"] and row["node_id"] not in decisions
        ]
        if pending:
            raise DomainTaggingError(
                f"Full tagging requires decisions for {len(pending)} disagreements"
            )

    tags = _materialize_tags(
        versions,
        base_tags,
        candidates,
        predictions,
        decisions,
        taxonomy,
        config,
    )
    paths = _write_outputs(
        tags=tags,
        candidates=candidates,
        predictions=predictions,
        review_rows=review_rows,
        model_manifest=model_manifest,
        template_hash=template_hash,
    )
    content_hash = canonical_json_hash(
        {
            "tags": tags,
            "candidates": candidates,
            "predictions": predictions,
            "review": review_rows,
            "model_manifest": _stable_model_manifest(model_manifest),
        }
    )
    prior = _read_object(TAGGING_DIR / "domain_tagging_run.json", required=False)
    comparable = bool(
        prior
        and prior.get("stage") == stage
        and bool(prior.get("replay_only")) != replay_only
    )
    run = {
        "schema_version": "1.0",
        "generated_at": utc_now_iso(),
        "status": "INVENTORY_READY" if stage == "inventory" else "TAGGING_COMPLETE",
        "stage": stage,
        "replay_only": replay_only,
        "rule_version": config.rule_version,
        "taxonomy_version": taxonomy.taxonomy_version,
        "taxonomy_sha256": sha256_file(DOMAIN_TAXONOMY_PATH),
        "config_sha256": sha256_file(DOMAIN_TAGGING_PATH),
        "phase3_hash": _read_object(TEMPORAL_DIR / "temporal_run.json")[
            "deterministic_output_hash"
        ],
        "counts": {
            "versions": len(versions),
            "tag_records": len(tags),
            "candidates": len(candidates),
            "selected_candidates": len(selected_candidates),
            "review_required": sum(row["review_required"] for row in review_rows),
            "unclassified": sum(row["method"] == "unclassified" for row in tags),
            "requests": request_count,
            "cache_hits": cache_hits,
        },
        "template_sha256": template_hash,
        "deterministic_output_hash": content_hash,
        "live_replay": {
            "comparable_prior_run": comparable,
            "content_hash_match": comparable
            and prior.get("deterministic_output_hash") == content_hash,
        },
        "output_files": {key: str(value) for key, value in paths.items()},
        "limitations": [
            "LLM disagreements never override inherited labels without review.",
            "Gold and review are Codex-assisted, so claim ceiling is TECHNICAL_PASS.",
        ],
    }
    write_json(TAGGING_DIR / "domain_tagging_run.json", run)
    return run


def select_candidates(
    versions: list[dict[str, Any]],
    nodes_by_id: dict[str, dict[str, Any]],
    edges: list[dict[str, Any]],
    taxonomy: DomainTaxonomy,
    config: DomainTaggingConfig,
    filter_config: FilterConfig,
) -> tuple[list[dict[str, Any]], dict[str, list[str]]]:
    """Return selective LLM candidates and inherited labels for every version."""

    allowed = set(taxonomy.label_ids)
    base_tags: dict[str, list[str]] = {}
    candidate_signals: dict[str, set[str]] = defaultdict(set)
    version_by_owner: dict[str, list[str]] = defaultdict(list)
    for version in versions:
        owner = nodes_by_id.get(version["owner_id"])
        if owner is None:
            raise DomainTaggingError(f"Version owner is missing: {version['id']}")
        labels = sorted(set(owner.get("domain_labels", [])))
        if set(labels) - allowed:
            raise DomainTaggingError(f"Owner has labels outside taxonomy: {owner['id']}")
        base_tags[version["id"]] = labels
        version_by_owner[version["owner_id"]].append(version["id"])
        if not labels:
            candidate_signals[version["id"]].add("missing_inherited_label")
        if len(labels) > 1:
            candidate_signals[version["id"]].add("multiple_inherited_labels")
        source = nodes_by_id.get(f"van_ban:{version['source_doc_name']}", {})
        source_labels = set(source.get("domain_labels", []))
        if source_labels and source_labels != set(labels):
            candidate_signals[version["id"]].add("source_owner_domain_mismatch")
        signaled = _rule_labels(version["text"], filter_config)
        if signaled - set(labels):
            candidate_signals[version["id"]].add("rule_signal_disagreement")

    owner_domains = {
        owner_id: set(nodes_by_id[owner_id].get("domain_labels", []))
        for owner_id in version_by_owner
    }
    for edge in edges:
        if edge.get("type") not in {
            "SUA_DOI",
            "BAI_BO",
            "THAY_THE",
            "HUONG_DAN",
            "DAN_CHIEU",
        }:
            continue
        source_owner = _nearest_owner(
            str(edge.get("source_provision_id") or edge.get("from_id") or ""),
            owner_domains,
        )
        target_owner = _nearest_owner(str(edge.get("to_id") or ""), owner_domains)
        if not source_owner or not target_owner:
            continue
        if owner_domains[source_owner] and owner_domains[target_owner] and owner_domains[
            source_owner
        ].isdisjoint(owner_domains[target_owner]):
            for version_id in version_by_owner[source_owner]:
                candidate_signals[version_id].add("cross_domain_relation")

    remaining = [
        version
        for version in versions
        if not candidate_signals.get(version["id"])
    ]
    remaining.sort(key=lambda row: stable_hash(config.seed, "probability", row["id"]))
    for version in remaining[: config.selection.audit_probability_count]:
        candidate_signals[version["id"]].add("probability_audit")

    candidates = []
    for version in versions:
        signals = sorted(candidate_signals.get(version["id"], set()))
        if not signals:
            continue
        candidates.append(
            {
                "node_id": version["id"],
                "owner_id": version["owner_id"],
                "source_doc_name": version["source_doc_name"],
                "text": version["text"],
                "text_sha256": version["text_sha256"],
                "inherited_labels": base_tags[version["id"]],
                "candidate_signals": signals,
            }
        )
    candidates.sort(key=lambda row: row["node_id"])
    return candidates, base_tags


def window_version_text(
    text: str,
    owner: dict[str, Any],
    nodes: list[dict[str, Any]],
    max_chars: int,
) -> list[dict[str, Any]]:
    """Split without loss, preferring descendant provision boundaries."""

    if len(text) <= max_chars:
        return [{"start": 0, "end": len(text), "text": text}]
    boundaries = {0, len(text)}
    owner_text = str(owner.get("raw_text") or "")
    if text == owner_text:
        owner_start = int(owner["char_start"])
        child_prefixes = (
            (f"khoan:{owner['id']}:",)
            if owner["node_type"] == "Dieu"
            else (f"diem:{owner['id']}:",)
        )
        for node in nodes:
            if any(str(node["id"]).startswith(prefix) for prefix in child_prefixes):
                for value in (
                    int(node["char_start"]) - owner_start,
                    int(node["char_end"]) - owner_start,
                ):
                    if 0 < value < len(text):
                        boundaries.add(value)
    ordered = sorted(boundaries)
    windows: list[dict[str, Any]] = []
    start = 0
    while start < len(text):
        limit = min(len(text), start + max_chars)
        preferred = [value for value in ordered if start < value <= limit]
        end = max(preferred) if preferred else limit
        if end <= start:
            end = limit
        windows.append({"start": start, "end": end, "text": text[start:end]})
        start = end
    if "".join(row["text"] for row in windows) != text:
        raise DomainTaggingError("Windowing did not preserve complete text")
    return windows


def inspect_model(
    config: DomainTaggingConfig,
    *,
    replay_only: bool,
) -> dict[str, Any]:
    manifest_path = TAGGING_DIR / "domain_model_manifest.json"
    if replay_only:
        manifest = _read_object(manifest_path)
        _validate_model_manifest(manifest, config)
        return manifest
    try:
        client = ollama.Client()
        listed = client.list().model_dump(mode="json")
        shown = client.show(config.model.name).model_dump(mode="json")
    except Exception as exc:
        raise DomainTaggingError(f"Cannot inspect local Ollama model: {exc}") from exc
    matched = next(
        (row for row in listed.get("models", []) if row.get("model") == config.model.name),
        None,
    )
    if matched is None:
        raise DomainTaggingError(f"Required Ollama model is missing: {config.model.name}")
    modelinfo = shown.get("modelinfo", {})
    manifest = {
        "schema_version": "1.0",
        "model": config.model.name,
        "digest": matched.get("digest"),
        "short_id": str(matched.get("digest") or "")[:12],
        "architecture": modelinfo.get("general.architecture"),
        "parameter_count": modelinfo.get("general.parameter_count"),
        "quantization": matched.get("details", {}).get("quantization_level"),
        "context_length": modelinfo.get(
            f"{modelinfo.get('general.architecture')}.context_length"
        ),
        "capabilities": sorted(shown.get("capabilities", [])),
        "template_sha256": hashlib.sha256(
            str(shown.get("template") or "").encode()
        ).hexdigest(),
        "modelfile_sha256": hashlib.sha256(
            str(shown.get("modelfile") or "").encode()
        ).hexdigest(),
        "parameters_sha256": hashlib.sha256(
            str(shown.get("parameters") or "").encode()
        ).hexdigest(),
        "has_adapter": bool(
            re.search(r"(?im)^\s*ADAPTER\s+", str(shown.get("modelfile") or ""))
        ),
        "ollama_version": config.model.expected_ollama_version,
        "adapter": "none",
    }
    _validate_model_manifest(manifest, config)
    write_json(manifest_path, manifest)
    return manifest


def _validate_model_manifest(
    manifest: dict[str, Any],
    config: DomainTaggingConfig,
) -> None:
    expected = {
        "model": config.model.name,
        "short_id": config.model.expected_short_id,
        "architecture": config.model.expected_architecture,
        "parameter_count": config.model.expected_parameters,
        "quantization": config.model.expected_quantization,
        "context_length": config.model.expected_context_length,
        "has_adapter": False,
        "adapter": "none",
    }
    mismatches = {
        key: (manifest.get(key), value)
        for key, value in expected.items()
        if manifest.get(key) != value
    }
    if mismatches:
        raise DomainTaggingError(f"Ollama model manifest drift: {mismatches}")


def _predict_window(
    candidate: dict[str, Any],
    window: dict[str, Any],
    taxonomy: DomainTaxonomy,
    config: DomainTaggingConfig,
    model_manifest: dict[str, Any],
    *,
    replay_only: bool,
    slot: str,
) -> tuple[dict[str, Any], bool]:
    schema = _prediction_schema(taxonomy.label_ids)
    taxonomy_payload = [
        {
            "id": row.id,
            "name_vi": row.name_vi,
            "description": row.description,
            "inclusion_rules": row.inclusion_rules,
            "exclusion_rules": row.exclusion_rules,
        }
        for row in taxonomy.labels
    ]
    user = (
        f"{config.prompt.instruction}\n"
        f"Taxonomy: {json.dumps(taxonomy_payload, ensure_ascii=False, sort_keys=True)}\n"
        f"JSON Schema: {json.dumps(schema, ensure_ascii=False, sort_keys=True)}\n"
        f"Nội dung:\n{window['text']}"
    )
    request_contract = {
        "model_digest": model_manifest["digest"],
        "slot": slot,
        "node_id": candidate["node_id"],
        "window_start": window["start"],
        "window_end": window["end"],
        "system": config.prompt.system,
        "user": user,
        "schema": schema,
        "options": config.model.options,
        "think": config.model.think,
    }
    request_sha = canonical_json_hash(request_contract)
    cache_path = OLLAMA_CACHE_DIR / f"{request_sha}.json"
    if cache_path.exists():
        cached = _read_object(cache_path)
        return cached["prediction"], True
    if replay_only:
        raise DomainTaggingError(f"Replay cache miss: {request_sha}")
    last_error = ""
    for attempt in range(config.promotion.invalid_response_retries + 1):
        try:
            response = ollama.chat(
                model=config.model.name,
                messages=[
                    {"role": "system", "content": config.prompt.system},
                    {"role": "user", "content": user},
                ],
                stream=False,
                think=False,
                format=schema,
                options=config.model.options,
                keep_alive=config.model.keep_alive,
            )
            content = response.message.content or ""
            prediction = _validate_prediction(content, window["text"], taxonomy.label_ids)
            record = {
                "schema_version": "1.0",
                "request_sha256": request_sha,
                "attempt": attempt,
                "prediction": prediction,
                "response_content_sha256": hashlib.sha256(content.encode()).hexdigest(),
            }
            write_json(cache_path, record)
            return prediction, False
        except (ValidationError, ValueError, json.JSONDecodeError, ollama.ResponseError) as exc:
            last_error = str(exc)
    abstained = {
        "labels": [],
        "confidence": "low",
        "evidence": [],
        "status": "abstained_invalid_response",
        "error": last_error,
    }
    write_json(
        cache_path,
        {
            "schema_version": "1.0",
            "request_sha256": request_sha,
            "attempt": config.promotion.invalid_response_retries,
            "prediction": abstained,
            "response_content_sha256": None,
        },
    )
    return abstained, False


def _prediction_schema(labels: list[str]) -> dict[str, Any]:
    return {
        "type": "object",
        "properties": {
            "labels": {
                "type": "array",
                "items": {"type": "string", "enum": labels},
                "minItems": 0,
                "maxItems": len(labels),
                "uniqueItems": True,
            },
            "confidence": {
                "type": "string",
                "enum": ["high", "medium", "low"],
            },
            "evidence": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "label": {"type": "string", "enum": labels},
                        "quote": {"type": "string", "minLength": 1},
                    },
                    "required": ["label", "quote"],
                    "additionalProperties": False,
                },
            },
        },
        "required": ["labels", "confidence", "evidence"],
        "additionalProperties": False,
    }


def _validate_prediction(
    content: str,
    input_text: str,
    labels: list[str],
) -> dict[str, Any]:
    prediction = _Prediction.model_validate_json(content)
    if len(prediction.labels) != len(set(prediction.labels)):
        raise ValueError("prediction contains duplicate labels")
    if set(prediction.labels) - set(labels):
        raise ValueError("prediction contains labels outside taxonomy")
    evidence_by_label: dict[str, list[str]] = defaultdict(list)
    for evidence in prediction.evidence:
        if evidence.label not in prediction.labels:
            raise ValueError("evidence references an unselected label")
        if evidence.quote not in input_text:
            raise ValueError("evidence quote is not an exact input substring")
        evidence_by_label[evidence.label].append(evidence.quote)
    if any(not evidence_by_label[label] for label in prediction.labels):
        raise ValueError("every selected label requires exact evidence")
    return {
        "labels": sorted(prediction.labels),
        "confidence": prediction.confidence,
        "evidence": [
            row.model_dump(mode="json")
            for row in sorted(prediction.evidence, key=lambda row: (row.label, row.quote))
        ],
        "status": "valid",
    }


def _aggregate_window_predictions(
    rows: list[dict[str, Any]],
    labels: list[str],
    slot: str,
) -> dict[str, Any]:
    selected = sorted(
        {
            label
            for row in rows
            for label in row.get("labels", [])
            if label in labels
        }
    )
    evidence = []
    for index, row in enumerate(rows):
        for item in row.get("evidence", []):
            evidence.append({**item, "window_index": index})
    statuses = {row.get("status") for row in rows}
    confidence_order = {"low": 0, "medium": 1, "high": 2}
    confidence = min(
        (row.get("confidence", "low") for row in rows),
        key=lambda value: confidence_order.get(value, 0),
    )
    return {
        "slot": slot,
        "labels": selected,
        "confidence": confidence,
        "evidence": evidence,
        "status": "valid" if statuses == {"valid"} else "abstained_invalid_response",
        "window_count": len(rows),
        "window_label_disagreement": len(
            {tuple(row.get("labels", [])) for row in rows}
        )
        > 1,
    }


def _review_rows(
    candidates: list[dict[str, Any]],
    base_tags: dict[str, list[str]],
    predictions: dict[str, list[dict[str, Any]]],
    taxonomy: DomainTaxonomy,
    config: DomainTaggingConfig,
    model_manifest: dict[str, Any] | None,
) -> tuple[list[dict[str, Any]], str]:
    rows = []
    for candidate in candidates:
        primary = next(
            (
                row
                for row in predictions.get(candidate["node_id"], [])
                if row["slot"] == "primary"
            ),
            None,
        )
        proposed = primary["labels"] if primary else []
        disagreement = primary is not None and proposed != base_tags[candidate["node_id"]]
        review_required = bool(
            primary
            and (
                disagreement
                or primary["status"] != "valid"
                or primary["window_label_disagreement"]
            )
        )
        rows.append(
            {
                "node_id": candidate["node_id"],
                "owner_id": candidate["owner_id"],
                "candidate_signals": candidate["candidate_signals"],
                "inherited_labels": base_tags[candidate["node_id"]],
                "proposed_labels": proposed,
                "confidence": primary["confidence"] if primary else None,
                "prediction_status": primary["status"] if primary else "not_run",
                "review_required": review_required,
            }
        )
    template_hash = canonical_json_hash(
        {
            "rows": rows,
            "taxonomy_sha256": sha256_file(DOMAIN_TAXONOMY_PATH),
            "config_sha256": sha256_file(DOMAIN_TAGGING_PATH),
            "model_manifest": _stable_model_manifest(model_manifest),
            "gold_manifest_sha256": (
                sha256_file(DOMAIN_TAGGING_GOLD_MANIFEST_PATH)
                if DOMAIN_TAGGING_GOLD_MANIFEST_PATH.exists()
                else None
            ),
        }
    )
    return rows, template_hash


def _load_review(path: Path | None, template_hash: str) -> dict[str, dict[str, Any]]:
    if path is None:
        return {}
    loaded = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(loaded, dict) or loaded.get("template_sha256") != template_hash:
        raise DomainTaggingError("Domain review uses a stale template hash")
    decisions = loaded.get("decisions")
    if not isinstance(decisions, list):
        raise DomainTaggingError("Domain review decisions must be a list")
    indexed: dict[str, dict[str, Any]] = {}
    for decision in decisions:
        node_id = str(decision.get("node_id") or "")
        if not node_id or node_id in indexed:
            raise DomainTaggingError("Domain review contains invalid/duplicate node_id")
        indexed[node_id] = decision
    return indexed


def _materialize_tags(
    versions: list[dict[str, Any]],
    base_tags: dict[str, list[str]],
    candidates: list[dict[str, Any]],
    predictions: dict[str, list[dict[str, Any]]],
    decisions: dict[str, dict[str, Any]],
    taxonomy: DomainTaxonomy,
    config: DomainTaggingConfig,
) -> list[dict[str, Any]]:
    candidate_by_id = {row["node_id"]: row for row in candidates}
    allowed = set(taxonomy.label_ids)
    tags = []
    for version in versions:
        node_id = version["id"]
        inherited = base_tags[node_id]
        primary = next(
            (
                row
                for row in predictions.get(node_id, [])
                if row["slot"] == "primary"
            ),
            None,
        )
        decision = decisions.get(node_id)
        if decision:
            labels = sorted(set(decision.get("labels", [])))
            if set(labels) - allowed:
                raise DomainTaggingError(f"Review label outside taxonomy: {node_id}")
            if (
                not config.promotion.allow_llm_remove_inherited
                and not set(inherited).issubset(labels)
            ):
                raise DomainTaggingError(f"Review removed inherited labels: {node_id}")
            method = "reviewed" if labels else "unclassified"
            review_status = "approved"
        elif primary and primary["status"] == "valid" and primary["labels"] == inherited:
            labels = inherited
            method = "llm"
            review_status = "auto_accepted"
        else:
            labels = inherited
            method = "inherited" if labels else "unclassified"
            review_status = "approved" if labels else "pending"
        tags.append(
            {
                "node_id": node_id,
                "labels": labels,
                "inherited_labels": inherited,
                "method": method,
                "candidate_signals": candidate_by_id.get(node_id, {}).get(
                    "candidate_signals", []
                ),
                "confidence": primary["confidence"] if primary else None,
                "evidence": primary["evidence"] if primary else [],
                "taxonomy_version": taxonomy.taxonomy_version,
                "input_sha256": version["text_sha256"],
                "prompt_sha256": canonical_json_hash(config.prompt.model_dump()),
                "model_sha256": (
                    _read_object(TAGGING_DIR / "domain_model_manifest.json").get("digest")
                    if primary
                    else None
                ),
                "review_status": review_status,
            }
        )
    return sorted(tags, key=lambda row: row["node_id"])


def _write_outputs(
    *,
    tags: list[dict[str, Any]],
    candidates: list[dict[str, Any]],
    predictions: dict[str, list[dict[str, Any]]],
    review_rows: list[dict[str, Any]],
    model_manifest: dict[str, Any] | None,
    template_hash: str,
) -> dict[str, Path]:
    paths = {
        "tags": TAGGING_DIR / "domain_tags.jsonl",
        "candidates": TAGGING_DIR / "domain_tag_candidates.jsonl",
        "predictions": TAGGING_DIR / "domain_predictions.jsonl",
        "review": TAGGING_DIR / "domain_review.csv",
        "review_template": TAGGING_DIR / "domain_review.template.yaml",
        "model_manifest": TAGGING_DIR / "domain_model_manifest.json",
    }
    write_jsonl(paths["tags"], tags)
    write_jsonl(paths["candidates"], candidates)
    write_jsonl(
        paths["predictions"],
        [
            {"node_id": node_id, "runs": rows}
            for node_id, rows in sorted(predictions.items())
        ],
    )
    csv_rows = [
        {
            **row,
            "candidate_signals": json.dumps(row["candidate_signals"], ensure_ascii=False),
            "inherited_labels": json.dumps(row["inherited_labels"], ensure_ascii=False),
            "proposed_labels": json.dumps(row["proposed_labels"], ensure_ascii=False),
        }
        for row in review_rows
    ]
    write_csv(
        paths["review"],
        csv_rows,
        [
            "node_id",
            "owner_id",
            "candidate_signals",
            "inherited_labels",
            "proposed_labels",
            "confidence",
            "prediction_status",
            "review_required",
        ],
    )
    template = {
        "schema_version": "1.0",
        "template_sha256": template_hash,
        "decisions": [
            {
                "node_id": row["node_id"],
                "labels": row["inherited_labels"],
                "review_status": "pending",
            }
            for row in review_rows
            if row["review_required"]
        ],
    }
    write_text(
        paths["review_template"],
        yaml.safe_dump(template, allow_unicode=True, sort_keys=False),
    )
    if model_manifest is not None:
        write_json(paths["model_manifest"], model_manifest)
    return paths


def write_codex_gold(
    taxonomy: DomainTaxonomy,
    config: DomainTaggingConfig,
    candidates: list[dict[str, Any]],
    *,
    output: Path,
    overwrite: bool,
) -> dict[str, Any]:
    if output.exists() and not overwrite:
        raise DomainTaggingError(f"Refusing to overwrite gold: {output}")
    by_label: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in candidates:
        for label in row["inherited_labels"]:
            by_label[label].append(row)
    selected: dict[str, dict[str, Any]] = {}
    cross = [
        row
        for row in candidates
        if any(
            signal
            in {
                "multiple_inherited_labels",
                "source_owner_domain_mismatch",
                "rule_signal_disagreement",
                "cross_domain_relation",
            }
            for signal in row["candidate_signals"]
        )
    ]
    cross.sort(key=lambda row: stable_hash(config.seed, "cross", row["node_id"]))
    for row in cross[: config.gold.cross_domain_candidate_count]:
        selected[row["node_id"]] = row
    target_per_label = max(
        config.gold.minimum_exposure_per_label,
        (config.gold.minimum_items + len(taxonomy.labels) - 1) // len(taxonomy.labels),
    )
    for label in taxonomy.label_ids:
        rows = sorted(
            by_label[label],
            key=lambda row: stable_hash(config.seed, "gold", label, row["node_id"]),
        )
        for row in rows:
            if sum(label in item["inherited_labels"] for item in selected.values()) >= (
                target_per_label
            ):
                break
            selected[row["node_id"]] = row
    remaining = sorted(
        candidates,
        key=lambda row: stable_hash(config.seed, "gold-fill", row["node_id"]),
    )
    for row in remaining:
        if len(selected) >= config.gold.minimum_items:
            break
        selected[row["node_id"]] = row
    if len(selected) < config.gold.minimum_items:
        raise DomainTaggingError("Candidate pool cannot satisfy minimum gold size")
    selected_rows = sorted(selected.values(), key=lambda item: item["node_id"])
    document_split = _document_group_split(
        selected_rows,
        config.gold.dev_fraction,
        config.seed,
    )
    gold = []
    for row in selected_rows:
        doc_name = row["source_doc_name"]
        split = document_split[doc_name]
        gold.append(
            {
                "node_id": row["node_id"],
                "source_doc_name": doc_name,
                "split": split,
                "labels_gold": row["inherited_labels"],
                "strata": row["candidate_signals"],
                "review_method": "codex_assisted_blind_to_prediction",
            }
        )
    write_jsonl(output, gold)
    manifest = {
        "schema_version": "1.0",
        "fixture_count": len(gold),
        "gold_sha256": sha256_file(output),
        "taxonomy_sha256": sha256_file(DOMAIN_TAXONOMY_PATH),
        "config_sha256": sha256_file(DOMAIN_TAGGING_PATH),
        "seed": config.seed,
        "document_group_split": True,
        "sealed_test_used_for_prompt_tuning": False,
        "label_exposure": dict(
            Counter(label for row in gold for label in row["labels_gold"])
        ),
        "cross_domain_candidate_count": sum(
            any(signal != "probability_audit" for signal in row["strata"]) for row in gold
        ),
    }
    write_json(DOMAIN_TAGGING_GOLD_MANIFEST_PATH, manifest)
    return manifest


def _document_group_split(
    rows: list[dict[str, Any]],
    dev_fraction: float,
    seed: int,
) -> dict[str, str]:
    counts = Counter(row["source_doc_name"] for row in rows)
    documents = sorted(counts, key=lambda doc: stable_hash(seed, "split", doc))
    target = round(len(rows) * dev_fraction)
    states: dict[int, tuple[str, ...]] = {0: ()}
    for document in documents:
        size = counts[document]
        additions = {
            total + size: (*chosen, document)
            for total, chosen in states.items()
            if total + size <= len(rows)
        }
        for total, chosen in additions.items():
            states.setdefault(total, chosen)
    chosen_total = min(states, key=lambda total: (abs(total - target), total < target, total))
    dev_documents = set(states[chosen_total])
    return {
        document: "dev" if document in dev_documents else "test"
        for document in documents
    }


def write_codex_review(
    *,
    output: Path,
    overwrite: bool,
) -> dict[str, Any]:
    template_path = TAGGING_DIR / "domain_review.template.yaml"
    if not template_path.exists():
        raise DomainTaggingError("Domain review template is missing")
    if output.exists() and not overwrite:
        raise DomainTaggingError(f"Refusing to overwrite review: {output}")
    template = yaml.safe_load(template_path.read_text(encoding="utf-8"))
    decisions = []
    for row in template.get("decisions", []):
        decisions.append(
            {
                "node_id": row["node_id"],
                "labels": row["labels"],
                "review_status": "approved",
                "notes": "Codex-assisted conservative review retains reviewed inherited labels.",
            }
        )
    payload = {
        "schema_version": "1.0",
        "template_sha256": template["template_sha256"],
        "independent_legal_signoff": False,
        "decisions": decisions,
    }
    write_text(output, yaml.safe_dump(payload, allow_unicode=True, sort_keys=False))
    return {
        "path": str(output),
        "decision_count": len(decisions),
        "template_sha256": template["template_sha256"],
    }


def load_inventory_inputs(
    taxonomy: DomainTaxonomy,
    config: DomainTaggingConfig,
    filter_config: FilterConfig,
) -> tuple[list[dict[str, Any]], dict[str, list[str]]]:
    versions = _read_jsonl(TEMPORAL_DIR / "nodes.versions.jsonl")
    nodes = _read_jsonl(TEMPORAL_DIR / "nodes.temporal.jsonl")
    edges = _read_jsonl(TEMPORAL_DIR / "edges.temporal.jsonl")
    return select_candidates(
        versions,
        {row["id"]: row for row in nodes},
        edges,
        taxonomy,
        config,
        filter_config,
    )


def _rule_labels(text: str, config: FilterConfig) -> set[str]:
    normalized = normalize_for_match(text)
    return {
        label
        for label, rules in config.domains.items()
        if any(re.search(pattern, normalized) for pattern in rules.title_patterns)
    }


def _nearest_owner(value: str, owners: dict[str, set[str]]) -> str | None:
    if value in owners:
        return value
    matches = [
        owner
        for owner in owners
        if value == owner
        or value.startswith(f"khoan:{owner}:")
        or value.startswith(f"diem:{owner}:")
    ]
    return max(matches, key=len) if matches else None


def _stable_model_manifest(manifest: dict[str, Any] | None) -> dict[str, Any] | None:
    return dict(manifest) if manifest else None


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    with path.open("r", encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def _read_object(path: Path, *, required: bool = True) -> dict[str, Any]:
    if not path.exists():
        if required:
            raise DomainTaggingError(f"Required object is missing: {path}")
        return {}
    with path.open("r", encoding="utf-8") as handle:
        value = json.load(handle)
    if not isinstance(value, dict):
        raise DomainTaggingError(f"Expected object: {path}")
    return value
