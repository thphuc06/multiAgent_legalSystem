"""Deterministic three-layer filtering, review sampling, and corpus promotion."""

from __future__ import annotations

import json
import re
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

import polars as pl

from legal_poc.errors import CurationGateError
from legal_poc.io_utils import (
    canonical_json_hash,
    ensure_doc_number_list,
    load_yaml,
    normalize_doc_number,
    normalize_for_match,
    normalize_nfc,
    read_csv,
    sha256_file,
    stable_hash,
    utc_now_iso,
    write_csv,
    write_json,
    write_jsonl,
    write_text,
)
from legal_poc.models import CoreConfig, DomainTaxonomy, FilterConfig, SourceConfig
from legal_poc.paths import (
    DOMAIN_TAXONOMY_PATH,
    MANIFEST_DIR,
    RAW_POC_DIR,
    REPORT_DIR,
    ensure_output_directories,
)
from legal_poc.sources import source_file_path

CANDIDATE_FIELDS = [
    "doc_name",
    "title",
    "doc_number_list",
    "doc_type",
    "legal_type",
    "legal_area",
    "scope",
    "issuing_authority",
    "issue_date",
    "domain_labels",
    "selection_layers",
    "selection_rules",
    "is_core",
    "core_keys",
    "source_url",
    "api_url",
    "source_file",
    "proposed_thin",
    "proposed_final",
    "review_status",
    "reviewer",
    "reviewed_at",
    "review_notes",
]

AUDIT_FIELDS = [
    "sample_id",
    "sample_stratum",
    "sample_split",
    "inclusion_probability",
    "sample_weight",
    "doc_name",
    "title",
    "doc_number_list",
    "doc_type",
    "legal_area",
    "scope",
    "issuing_authority",
    "issue_date",
    "candidate_selected",
    "predicted_domains",
    "selection_layers",
    "selection_rules",
    "excluded_reason",
    "source_url",
    "relevant_label",
    "domain_labels_gold",
    "reviewer",
    "reviewed_at",
    "review_notes",
]


def curate_corpus(
    source_config: SourceConfig,
    core_config: CoreConfig,
    filter_config: FilterConfig,
    *,
    stage: str,
    regenerate_review: bool = False,
    raise_on_failure: bool = True,
) -> dict[str, Any]:
    if stage not in {"thin", "final"}:
        raise ValueError("stage must be 'thin' or 'final'")
    ensure_output_directories()
    previous_report = _load_json_object(REPORT_DIR / "curation_report.json")

    records = load_metadata(source_config)
    core_resolution = resolve_core_documents(records, core_config)
    candidates, excluded = apply_filter(records, core_resolution, filter_config)
    thin = select_balanced(
        candidates,
        per_domain=filter_config.review.thin_per_domain,
        seed=filter_config.seed,
        minimum=30,
        maximum=45,
    )
    previously_approved_path = REPORT_DIR / "final_corpus_review.csv"
    previously_approved: frozenset[str] = frozenset()
    if previously_approved_path.exists():
        previously_approved = frozenset(
            row["doc_name"]
            for row in read_csv(previously_approved_path)
            if row.get("review_status") == "approved"
        )
    final_proposal = select_balanced(
        candidates,
        per_domain=filter_config.review.final_per_domain,
        seed=filter_config.seed,
        minimum=filter_config.review.final_min_documents,
        maximum=filter_config.review.final_max_documents,
        must_keep=previously_approved,
    )
    thin_ids = {row["doc_name"] for row in thin}
    final_ids = {row["doc_name"] for row in final_proposal}

    candidate_rows = [
        _candidate_csv_row(
            row,
            proposed_thin=row["doc_name"] in thin_ids,
            proposed_final=row["doc_name"] in final_ids,
        )
        for row in candidates
    ]
    write_csv(REPORT_DIR / "filter_candidates.csv", candidate_rows, CANDIDATE_FIELDS)
    write_csv(
        REPORT_DIR / "filter_near_misses.csv",
        [_near_miss_csv_row(row) for row in _near_misses(excluded, filter_config.seed)],
        [
            "doc_name",
            "title",
            "doc_number_list",
            "doc_type",
            "legal_area",
            "scope",
            "issuing_authority",
            "issue_date",
            "excluded_reason",
            "source_url",
        ],
    )
    thin_path = REPORT_DIR / "thin_slice_review.csv"
    if (regenerate_review and stage == "thin") or not thin_path.exists():
        write_csv(
            thin_path,
            [_candidate_csv_row(row, proposed_thin=True, proposed_final=False) for row in thin],
            CANDIDATE_FIELDS,
        )

    errors = _core_resolution_errors(core_resolution)
    report: dict[str, Any] = {
        "schema_version": "1.0",
        "generated_at": utc_now_iso(),
        "rule_version": filter_config.rule_version,
        "stage": stage,
        "source_rows": len(records),
        "eligible_rows": sum(1 for row in records if row["eligible"]),
        "candidate_rows": len(candidates),
        "excluded_reasons": dict(Counter(row["excluded_reason"] for row in excluded)),
        "candidate_domain_counts": _domain_counts(candidates),
        "thin_slice": {
            "count": len(thin),
            "domain_counts": _domain_counts(thin),
            "review_file": str(thin_path),
        },
        "final_proposal": {
            "count": len(final_proposal),
            "domain_counts": _domain_counts(final_proposal),
        },
        "core_resolution": core_resolution,
        "errors": errors,
    }
    report["content_hash"] = canonical_json_hash(
        {
            "rule_version": filter_config.rule_version,
            "candidate_rows": [
                {
                    "doc_name": row["doc_name"],
                    "domains": row["domain_labels"],
                    "layers": row["selection_layers"],
                    "rules": row["selection_rules"],
                }
                for row in candidates
            ],
            "excluded_rows": [
                {
                    "doc_name": row["doc_name"],
                    "reason": row["excluded_reason"],
                }
                for row in excluded
            ],
            "thin_ids": sorted(thin_ids),
            "final_ids": sorted(final_ids),
            "core_resolution": core_resolution,
        }
    )

    if stage == "thin":
        report["status"] = "AWAITING_THIN_REVIEW" if not errors else "FAIL"
        report["filter_metrics"] = _inconclusive_metrics("thin review not imported")
        write_json(REPORT_DIR / "filter_metrics.json", report["filter_metrics"])
        write_json(REPORT_DIR / "curation_report.json", report)
        _write_phase0_report(report)
        if errors and raise_on_failure:
            raise CurationGateError("; ".join(errors))
        return report

    audit_path = REPORT_DIR / "filter_review.csv"
    final_review_path = REPORT_DIR / "final_corpus_review.csv"
    if regenerate_review or not audit_path.exists():
        audit_rows = build_audit_sample(records, candidates, excluded, filter_config)
        write_csv(audit_path, audit_rows, AUDIT_FIELDS)
    if regenerate_review or not final_review_path.exists():
        write_csv(
            final_review_path,
            [
                _candidate_csv_row(row, proposed_thin=False, proposed_final=True)
                for row in final_proposal
            ],
            CANDIDATE_FIELDS,
        )

    metrics = evaluate_filter_review(audit_path)
    report["filter_metrics"] = metrics
    report["audit_review"] = _load_review_metadata(
        REPORT_DIR / "filter_review_metadata.json",
        audit_path,
    )
    final_review = read_csv(final_review_path)
    report["final_review"] = _load_review_metadata(
        REPORT_DIR / "final_review_metadata.json",
        final_review_path,
    )
    final_review_by_id = {row["doc_name"]: row for row in final_review}
    approved_ids = {
        row["doc_name"] for row in final_review if row.get("review_status") == "approved"
    }
    final_by_id = {row["doc_name"]: row for row in final_proposal}
    approved = [
        {
            **final_by_id[doc_name],
            "reviewer": final_review_by_id[doc_name].get("reviewer", ""),
            "reviewed_at": final_review_by_id[doc_name].get("reviewed_at", ""),
            "review_notes": final_review_by_id[doc_name].get("review_notes", ""),
        }
        for doc_name in sorted(approved_ids)
        if doc_name in final_by_id
    ]
    promotion_errors = _promotion_errors(
        approved=approved,
        final_review=final_review,
        core_resolution=core_resolution,
        filter_config=filter_config,
    )
    errors.extend(promotion_errors)
    if not promotion_errors:
        materialization = materialize_approved(source_config, approved)
        report["materialization"] = materialization
        report["status"] = "PASS" if metrics["status"] == "PASS" else "TECHNICAL_PASS"
        previous_materialization = (
            previous_report.get("materialization", {})
            if previous_report is not None
            and previous_report.get("stage") == "final"
            else {}
        )
        idempotency = {
            "schema_version": "1.0",
            "generated_at": utc_now_iso(),
            "compared_to_previous_final_run": bool(previous_materialization),
            "curation_content_hash_match": (
                previous_report.get("content_hash") == report["content_hash"]
                if previous_materialization
                else None
            ),
            "corpus_content_hash_match": (
                previous_materialization.get("content_hash")
                == materialization["content_hash"]
                if previous_materialization
                else None
            ),
            "current_curation_content_hash": report["content_hash"],
            "current_corpus_content_hash": materialization["content_hash"],
            "metadata_sha256": sha256_file(Path(materialization["metadata_path"])),
            "markdown_file_count": len(list((RAW_POC_DIR / "vbpl").glob("*.md"))),
        }
        report["offline_rerun"] = idempotency
        write_json(REPORT_DIR / "idempotency_report.json", idempotency)
    else:
        report["status"] = "AWAITING_FINAL_REVIEW" if not approved_ids else "FAIL"
    report["errors"] = errors
    write_json(REPORT_DIR / "curation_report.json", report)
    _write_phase0_report(report)
    if errors and raise_on_failure:
        raise CurationGateError("; ".join(errors))
    return report


def load_metadata(source_config: SourceConfig) -> list[dict[str, Any]]:
    source = source_config.sources["vbpl"]
    paths = [
        source_file_path(source, file.filename)
        for file in source.files
        if file.filename.startswith("documents-") and file.filename.endswith(".parquet")
    ]
    lazy = pl.scan_parquet(
        [str(path) for path in paths],
        include_file_paths="_source_file",
    )
    required = [
        "doc_name",
        "scope",
        "source",
        "source_url",
        "api_url",
        "title",
        "doc_type",
        "legal_type",
        "legal_area",
        "doc_number",
        "issue_date",
        "issuing_authority",
        "text_hash",
        "body_source",
    ]
    schema_names = set(lazy.collect_schema().names())
    missing = sorted(set(required + ["markdown"]) - schema_names)
    if missing:
        raise CurationGateError(f"Missing metadata columns: {missing}")
    frame = (
        lazy.select(
            *required,
            pl.col("markdown").is_not_null().alias("has_markdown"),
            pl.col("_source_file"),
        )
        .collect(engine="streaming")
        .sort("doc_name")
    )
    records = []
    for raw in frame.iter_rows(named=True):
        doc_name = str(raw["doc_name"])
        scope = raw["scope"] or ""
        records.append(
            {
                **raw,
                "doc_name": doc_name,
                "title": normalize_nfc(raw["title"]),
                "scope": scope,
                "legal_area": normalize_nfc(raw["legal_area"]),
                "issuing_authority": normalize_nfc(raw["issuing_authority"]),
                "doc_number_list": ensure_doc_number_list(raw["doc_number"]),
                "source_file": Path(raw["_source_file"]).name,
                "eligible": bool(raw["has_markdown"] and scope == "trung_uong"),
                "domain_labels": [],
                "selection_layers": [],
                "selection_rules": [],
                "core_keys": [],
                "core_roles": [],
                "is_core": False,
                "excluded_reason": "",
            }
        )
    return records


def resolve_core_documents(
    records: list[dict[str, Any]],
    core_config: CoreConfig,
) -> dict[str, Any]:
    by_number: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in records:
        for number in row["doc_number_list"]:
            by_number[normalize_doc_number(number)].append(row)

    results = []
    for document in core_config.documents:
        numbers = {
            normalize_doc_number(document.canonical_number),
            *(normalize_doc_number(alias) for alias in document.aliases),
        }
        matches_by_id = {
            row["doc_name"]: row
            for number in numbers
            for row in by_number.get(number, [])
        }
        matches = list(matches_by_id.values())
        qualified = [
            row
            for row in matches
            if (
                document.expected_doc_type is None
                or row["doc_type"] == document.expected_doc_type
            )
            and (
                document.expected_scope is None
                or row["scope"] == document.expected_scope
            )
            and (
                document.expected_issue_date is None
                or row["issue_date"] == document.expected_issue_date
            )
            and (
                document.expected_doc_name is None
                or row["doc_name"] == document.expected_doc_name
            )
        ]
        with_body = [row for row in qualified if row["has_markdown"]]
        if len(with_body) == 1:
            status = "resolved_with_body"
            resolved = with_body[0]
            resolved["is_core"] = True
            resolved["core_keys"].append(document.key)
            resolved["core_roles"].extend(document.roles)
            resolved["domain_labels"] = sorted(
                set([*resolved["domain_labels"], *document.domains])
            )
            resolved["selection_layers"].append("core")
            resolved["selection_rules"].append(f"core:{document.key}")
            doc_name = resolved["doc_name"]
        elif not with_body and qualified:
            status = "resolved_bodyless"
            doc_name = None
        elif not qualified:
            status = "not_found"
            doc_name = None
        else:
            status = "ambiguous"
            doc_name = None
        results.append(
            {
                "key": document.key,
                "canonical_number": document.canonical_number,
                "status": status,
                "resolved_doc_name": doc_name,
                "match_doc_names": sorted(row["doc_name"] for row in matches),
                "qualified_match_doc_names": sorted(
                    row["doc_name"] for row in qualified
                ),
                "with_body_doc_names": sorted(row["doc_name"] for row in with_body),
                "disambiguation": {
                    "expected_doc_type": document.expected_doc_type,
                    "expected_scope": document.expected_scope,
                    "expected_issue_date": document.expected_issue_date,
                },
                "domains": document.domains,
                "roles": document.roles,
                "required": document.required,
            }
        )
    return {
        "counts": dict(Counter(result["status"] for result in results)),
        "documents": results,
    }


def apply_filter(
    records: list[dict[str, Any]],
    core_resolution: dict[str, Any],
    config: FilterConfig,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    del core_resolution  # core annotations are already attached to records.
    compiled = _compile_rules(config)
    candidates = []
    excluded = []
    for row in records:
        if not row["has_markdown"]:
            row["excluded_reason"] = "resolved_bodyless" if row["is_core"] else "bodyless"
            excluded.append(row)
            continue
        if row["scope"] != config.deep_scope:
            row["excluded_reason"] = "scope_excluded"
            excluded.append(row)
            continue

        title = normalize_for_match(row["title"])
        authority = normalize_for_match(row["issuing_authority"])
        if not row["is_core"] and any(
            pattern.search(title) for pattern in compiled["global_exclusions"]
        ):
            row["excluded_reason"] = "title_excluded"
            excluded.append(row)
            continue

        row["selection_layers"].append("layer1")
        row["selection_rules"].extend(
            ["layer1:markdown_non_null", f"layer1:scope:{config.deep_scope}"]
        )
        unconfirmed_labeled_domains = []
        override_domains = []
        for domain, patterns in compiled["title_domain_overrides"].items():
            matches = [
                index for index, pattern in enumerate(patterns) if pattern.search(title)
            ]
            if matches:
                row["domain_labels"].append(domain)
                row["selection_layers"].append("layer2")
                row["selection_rules"].extend(
                    f"layer2_override:{domain}:title:{index}" for index in matches
                )
                override_domains.append(domain)

        if not override_domains:
            for domain, rules in config.domains.items():
                if row["legal_area"] in rules.legal_area_allowlist:
                    confirmation_required = (
                        domain in config.legal_area_requires_confirmation
                    )
                    title_confirmed = any(
                        pattern.search(title)
                        for pattern in compiled["domains"][domain]["title"]
                    )
                    authority_confirmed = any(
                        pattern.search(authority)
                        for pattern in compiled["domains"][domain]["authority"]
                    ) and any(
                        pattern.search(title)
                        for pattern in compiled["domains"][domain]["authority_title"]
                    )
                    if confirmation_required and not (
                        title_confirmed or authority_confirmed
                    ):
                        unconfirmed_labeled_domains.append(domain)
                        continue
                    row["domain_labels"].append(domain)
                    row["selection_layers"].append("layer2")
                    row["selection_rules"].append(
                        f"layer2_confirmed:{domain}:{row['legal_area']}"
                        if confirmation_required
                        else f"layer2:{domain}:{row['legal_area']}"
                    )

        if row["legal_area"] == config.unknown_label and not override_domains:
            for domain, patterns in compiled["domains"].items():
                title_matches = [
                    index
                    for index, pattern in enumerate(patterns["title"])
                    if pattern.search(title)
                ]
                authority_matches = [
                    index
                    for index, pattern in enumerate(patterns["authority"])
                    if pattern.search(authority)
                ]
                authority_title_matches = [
                    index
                    for index, pattern in enumerate(patterns["authority_title"])
                    if pattern.search(title)
                ]
                if title_matches:
                    row["domain_labels"].append(domain)
                    row["selection_layers"].append("layer3")
                    row["selection_rules"].extend(
                        f"layer3:{domain}:title:{index}" for index in title_matches
                    )
                elif authority_matches and authority_title_matches:
                    row["domain_labels"].append(domain)
                    row["selection_layers"].append("layer3")
                    row["selection_rules"].append(f"layer3:{domain}:authority_title")

        row["domain_labels"] = sorted(set(row["domain_labels"]))
        row["selection_layers"] = sorted(set(row["selection_layers"]))
        row["selection_rules"] = sorted(set(row["selection_rules"]))
        if row["domain_labels"]:
            candidates.append(row)
        else:
            if unconfirmed_labeled_domains:
                row["excluded_reason"] = "label_unconfirmed"
            elif row["legal_area"] == config.unknown_label:
                row["excluded_reason"] = "unknown_nonhit"
            else:
                row["excluded_reason"] = "labeled_outside_allowlist"
            excluded.append(row)

    candidates.sort(key=lambda row: _candidate_sort_key(row, config.seed))
    return candidates, excluded


def select_balanced(
    candidates: list[dict[str, Any]],
    *,
    per_domain: int,
    seed: int,
    minimum: int,
    maximum: int,
    must_keep: frozenset[str] = frozenset(),
) -> list[dict[str, Any]]:
    """Rank-select candidates, always including core docs plus `must_keep`.

    `must_keep` guarantees a previously-approved document stays proposed
    even if newly-added core documents would otherwise push it past the
    per-domain ranking cutoff. Unlike `is_core`, membership here does not
    change what counts as a curated core anchor for downstream checks
    (core-document-count validation, gold-manifest core resolution, etc.).
    """

    selected: dict[str, dict[str, Any]] = {
        row["doc_name"]: row
        for row in candidates
        if row["is_core"] or row["doc_name"] in must_keep
    }
    domains = _domain_ids()
    cursors = {domain: 0 for domain in domains}
    by_domain = {
        domain: [row for row in candidates if domain in row["domain_labels"]]
        for domain in domains
    }

    while any(_count_domain(selected.values(), domain) < per_domain for domain in domains):
        progressed = False
        for domain in domains:
            if _count_domain(selected.values(), domain) >= per_domain:
                continue
            rows = by_domain[domain]
            while cursors[domain] < len(rows):
                row = rows[cursors[domain]]
                cursors[domain] += 1
                if row["doc_name"] not in selected:
                    selected[row["doc_name"]] = row
                    progressed = True
                    break
        if not progressed:
            break

    if len(selected) < minimum:
        for row in sorted(candidates, key=lambda item: _candidate_sort_key(item, seed)):
            selected.setdefault(row["doc_name"], row)
            if len(selected) >= minimum:
                break
    rows = sorted(selected.values(), key=lambda row: _candidate_sort_key(row, seed))
    if len(rows) > maximum:
        core = [row for row in rows if row["is_core"]]
        non_core = [row for row in rows if not row["is_core"]]
        rows = [*core, *non_core[: max(0, maximum - len(core))]]
    return rows


def build_audit_sample(
    records: list[dict[str, Any]],
    candidates: list[dict[str, Any]],
    excluded: list[dict[str, Any]],
    config: FilterConfig,
) -> list[dict[str, Any]]:
    review = config.review
    eligible = [row for row in records if row["eligible"]]
    probability = _stable_take(
        eligible,
        review.audit_probability,
        seed=config.seed,
        salt="probability",
    )
    used = {row["doc_name"] for row in probability}

    selected_pool = [row for row in candidates if row["doc_name"] not in used]
    selected = _stable_take(
        selected_pool,
        review.audit_selected,
        seed=config.seed,
        salt="selected",
    )
    used.update(row["doc_name"] for row in selected)

    excluded_pool = [
        row for row in excluded if row["eligible"] and row["doc_name"] not in used
    ]
    excluded_sample = _stratified_excluded_sample(
        excluded_pool,
        review.audit_excluded,
        seed=config.seed,
    )

    candidate_ids = {row["doc_name"] for row in candidates}
    rows = []
    rows.extend(
        _audit_csv_row(
            row,
            stratum="probability",
            pool_size=len(eligible),
            sample_size=len(probability),
            seed=config.seed,
            candidate_ids=candidate_ids,
            dev_fraction=review.dev_fraction,
        )
        for row in probability
    )
    rows.extend(
        _audit_csv_row(
            row,
            stratum="selected",
            pool_size=len(selected_pool),
            sample_size=len(selected),
            seed=config.seed,
            candidate_ids=candidate_ids,
            dev_fraction=review.dev_fraction,
        )
        for row in selected
    )
    excluded_pool_counts = Counter(row["excluded_reason"] for row in excluded_pool)
    excluded_sample_counts = Counter(row["excluded_reason"] for row in excluded_sample)
    rows.extend(
        _audit_csv_row(
            row,
            stratum=f"excluded:{row['excluded_reason']}",
            pool_size=excluded_pool_counts[row["excluded_reason"]],
            sample_size=excluded_sample_counts[row["excluded_reason"]],
            seed=config.seed,
            candidate_ids=candidate_ids,
            dev_fraction=review.dev_fraction,
        )
        for row in excluded_sample
    )
    rows.sort(key=lambda row: (row["sample_stratum"], row["sample_id"]))
    return rows


def evaluate_filter_review(path: Path) -> dict[str, Any]:
    rows = read_csv(path)
    valid_labels = {"relevant", "not_relevant"}
    labeled = [row for row in rows if row.get("relevant_label") in valid_labels]
    test_rows = [row for row in labeled if row.get("sample_split") == "test"]
    if len(labeled) != len(rows):
        metrics = _inconclusive_metrics(
            f"{len(rows) - len(labeled)} of {len(rows)} review rows are unlabeled"
        )
        write_json(REPORT_DIR / "filter_metrics.json", metrics)
        return metrics

    parsed_gold: dict[str, set[str]] = {}
    parsed_predictions: dict[str, set[str]] = {}
    try:
        for row in labeled:
            gold = json.loads(row.get("domain_labels_gold", "[]"))
            predicted = json.loads(row.get("predicted_domains", "[]"))
            if not isinstance(gold, list) or not isinstance(predicted, list):
                raise ValueError("domain labels must be JSON lists")
            if any(domain not in _domain_ids() for domain in [*gold, *predicted]):
                raise ValueError("domain labels contain an unknown domain")
            if row["relevant_label"] == "relevant" and not gold:
                raise ValueError("relevant rows require at least one gold domain")
            parsed_gold[row["sample_id"]] = set(gold)
            parsed_predictions[row["sample_id"]] = set(predicted)
    except (json.JSONDecodeError, TypeError, ValueError) as error:
        metrics = _inconclusive_metrics(f"invalid review domain labels: {error}")
        write_json(REPORT_DIR / "filter_metrics.json", metrics)
        return metrics

    selected_test = [
        row for row in test_rows if row["sample_stratum"] == "selected"
    ]
    probability_test = [
        row for row in test_rows if row["sample_stratum"] == "probability"
    ]
    relevant_selected = sum(row["relevant_label"] == "relevant" for row in selected_test)
    relevant_probability = [
        row for row in probability_test if row["relevant_label"] == "relevant"
    ]
    retrieved_probability = sum(
        row["candidate_selected"].casefold() == "true" for row in relevant_probability
    )
    precision = (
        relevant_selected / len(selected_test) if selected_test else None
    )
    recall = (
        retrieved_probability / len(relevant_probability)
        if relevant_probability
        else None
    )
    per_domain = {}
    for domain in _domain_ids():
        relevant_domain = [
            row
            for row in relevant_probability
            if domain in parsed_gold[row["sample_id"]]
        ]
        retrieved_domain = sum(
            row["candidate_selected"].casefold() == "true"
            and domain in parsed_predictions[row["sample_id"]]
            for row in relevant_domain
        )
        domain_recall = (
            retrieved_domain / len(relevant_domain) if relevant_domain else None
        )
        if len(relevant_domain) < 50:
            domain_status = "INCONCLUSIVE"
        else:
            domain_status = (
                "PASS" if domain_recall is not None and domain_recall >= 0.90 else "FAIL"
            )
        per_domain[domain] = {
            "status": domain_status,
            "value": domain_recall,
            "numerator": retrieved_domain,
            "denominator": len(relevant_domain),
            "threshold": 0.90,
            "minimum_positive_test_labels": 50,
        }
    any_domain_failure = any(
        item["status"] == "FAIL" for item in per_domain.values()
    )
    threshold_status = (
        "PASS"
        if precision is not None
        and recall is not None
        and precision >= 0.85
        and recall >= 0.95
        and not any_domain_failure
        else "FAIL"
    )
    review_metadata = _load_review_metadata(
        REPORT_DIR / "filter_review_metadata.json",
        path,
    )
    independent_review = (
        review_metadata.get("independent_review")
        if review_metadata is not None
        else None
    )
    status = "INCONCLUSIVE" if independent_review is False else threshold_status
    metrics = {
        "schema_version": "1.0",
        "generated_at": utc_now_iso(),
        "status": status,
        "diagnostic_threshold_status": threshold_status,
        "independent_review": independent_review,
        "candidate_precision": {
            "value": precision,
            "numerator": relevant_selected,
            "denominator": len(selected_test),
            "threshold": 0.85,
        },
        "candidate_recall_probability_sample": {
            "value": recall,
            "numerator": retrieved_probability,
            "denominator": len(relevant_probability),
            "threshold": 0.95,
        },
        "per_domain_recall": per_domain,
    }
    if independent_review is False:
        metrics["reason"] = (
            "Audit was completed by the same Codex-assisted workflow that tuned "
            "the rules; values are diagnostic only, not an independent quality claim."
        )
    write_json(REPORT_DIR / "filter_metrics.json", metrics)
    return metrics


def import_audit_review_decisions(
    review_path: Path,
    decisions_path: Path,
) -> dict[str, Any]:
    """Import a complete, reproducible decision policy into the sealed audit."""

    payload = load_yaml(decisions_path)
    decisions_hash = sha256_file(decisions_path)
    expected_hash = str(payload.get("review_template_sha256", "")).casefold()
    metadata_path = REPORT_DIR / "filter_review_metadata.json"
    actual_hash = sha256_file(review_path)
    if expected_hash != actual_hash.casefold():
        existing = _load_json_object(metadata_path)
        if not (
            existing
            and existing.get("source_template_sha256", "").casefold() == expected_hash
            and existing.get("decisions_sha256") == decisions_hash
            and existing.get("review_csv_sha256") == actual_hash
        ):
            raise CurationGateError(
                "audit review template hash mismatch; the sealed sample changed"
            )
        return evaluate_filter_review(review_path)

    rows = read_csv(review_path)
    defaults = payload.get("defaults")
    overrides = payload.get("overrides", {})
    if not isinstance(defaults, dict) or not isinstance(overrides, dict):
        raise CurationGateError("audit decisions require defaults and overrides mappings")
    required_defaults = {"selected", "probability", "excluded"}
    if set(defaults) != required_defaults:
        raise CurationGateError(
            f"audit defaults must be exactly {sorted(required_defaults)}"
        )

    row_ids = {row["doc_name"] for row in rows}
    if len(row_ids) != len(rows):
        raise CurationGateError("audit review contains duplicate doc_name values")
    extra = sorted({str(doc_name) for doc_name in overrides} - row_ids)
    if extra:
        raise CurationGateError(f"audit override IDs not present in sample: {extra}")

    reviewer = str(payload.get("reviewer", "")).strip()
    reviewed_at = str(payload.get("reviewed_at", "")).strip()
    if not reviewer or not reviewed_at:
        raise CurationGateError("audit decisions require reviewer and reviewed_at")

    label_counts: Counter[str] = Counter()
    domain_counts: Counter[str] = Counter()
    override_count = 0
    for row in rows:
        stratum = (
            "excluded"
            if row["sample_stratum"].startswith("excluded:")
            else row["sample_stratum"]
        )
        decision = defaults[stratum]
        if not isinstance(decision, dict):
            raise CurationGateError(f"invalid audit default for {stratum}")
        note = f"default:{stratum}"
        if row["doc_name"] in overrides:
            override = overrides[row["doc_name"]]
            if not isinstance(override, dict):
                raise CurationGateError(
                    f"audit override must be an object: {row['doc_name']}"
                )
            decision = {**decision, **override}
            note = str(override.get("note", "explicit override"))
            override_count += 1

        label = decision.get("label")
        domains_spec = decision.get("domains", [])
        if label not in {"relevant", "not_relevant"}:
            raise CurationGateError(
                f"invalid audit label for {row['doc_name']}: {label!r}"
            )
        if domains_spec == "predicted":
            try:
                domains = json.loads(row["predicted_domains"])
            except json.JSONDecodeError as error:
                raise CurationGateError(
                    f"invalid predicted domains for {row['doc_name']}: {error}"
                ) from error
        else:
            domains = domains_spec
        if not isinstance(domains, list) or any(
            domain not in _domain_ids() for domain in domains
        ):
            raise CurationGateError(
                f"invalid audit domains for {row['doc_name']}: {domains!r}"
            )
        domains = sorted(set(domains))
        if label == "relevant" and not domains:
            raise CurationGateError(
                f"relevant audit row has no gold domain: {row['doc_name']}"
            )
        if label == "not_relevant" and domains:
            raise CurationGateError(
                f"non-relevant audit row has gold domains: {row['doc_name']}"
            )
        row["relevant_label"] = label
        row["domain_labels_gold"] = json.dumps(domains, ensure_ascii=False)
        row["reviewer"] = reviewer
        row["reviewed_at"] = reviewed_at
        row["review_notes"] = note
        label_counts[label] += 1
        domain_counts.update(domains)

    write_csv(review_path, rows, AUDIT_FIELDS)
    metadata = {
        "schema_version": "1.0",
        "reviewer": reviewer,
        "reviewed_at": reviewed_at,
        "independent_review": bool(payload.get("independent_review", False)),
        "review_scope": payload.get("review_scope"),
        "source_template_sha256": expected_hash,
        "decisions_sha256": decisions_hash,
        "review_csv_sha256": sha256_file(review_path),
        "row_count": len(rows),
        "override_count": override_count,
        "label_counts": dict(label_counts),
        "gold_domain_counts": {
            domain: domain_counts[domain] for domain in _domain_ids()
        },
    }
    write_json(metadata_path, metadata)
    return evaluate_filter_review(review_path)


def import_final_review_decisions(
    review_path: Path,
    decisions_path: Path,
) -> dict[str, Any]:
    """Import complete final-corpus approvals with a reproducible default policy."""

    payload = load_yaml(decisions_path)
    decisions_hash = sha256_file(decisions_path)
    expected_hash = str(payload.get("review_template_sha256", "")).casefold()
    metadata_path = REPORT_DIR / "final_review_metadata.json"
    actual_hash = sha256_file(review_path)
    if expected_hash != actual_hash.casefold():
        existing = _load_json_object(metadata_path)
        if not (
            existing
            and existing.get("source_template_sha256", "").casefold() == expected_hash
            and existing.get("decisions_sha256") == decisions_hash
            and existing.get("review_csv_sha256") == actual_hash
        ):
            raise CurationGateError(
                "final review template hash mismatch; the proposal changed"
            )
        return existing

    rows = read_csv(review_path)
    default = payload.get("default")
    overrides = payload.get("overrides", {})
    if not isinstance(default, dict) or not isinstance(overrides, dict):
        raise CurationGateError("final decisions require default and overrides mappings")
    row_ids = {row["doc_name"] for row in rows}
    if len(row_ids) != len(rows):
        raise CurationGateError("final review contains duplicate doc_name values")
    extra = sorted({str(doc_name) for doc_name in overrides} - row_ids)
    if extra:
        raise CurationGateError(f"final override IDs not present in proposal: {extra}")

    reviewer = str(payload.get("reviewer", "")).strip()
    reviewed_at = str(payload.get("reviewed_at", "")).strip()
    if not reviewer or not reviewed_at:
        raise CurationGateError("final decisions require reviewer and reviewed_at")
    status_counts: Counter[str] = Counter()
    domain_counts: Counter[str] = Counter()
    for row in rows:
        decision = default
        note = "reviewed against the Phase 0 corpus scope"
        if row["doc_name"] in overrides:
            override = overrides[row["doc_name"]]
            if not isinstance(override, dict):
                raise CurationGateError(
                    f"final override must be an object: {row['doc_name']}"
                )
            decision = {**default, **override}
            note = str(override.get("note", "explicit override"))
        status = decision.get("status")
        domains_spec = decision.get("domains", "predicted")
        if status not in {"approved", "rejected"}:
            raise CurationGateError(
                f"invalid final status for {row['doc_name']}: {status!r}"
            )
        if domains_spec == "predicted":
            try:
                domains = json.loads(row["domain_labels"])
            except json.JSONDecodeError as error:
                raise CurationGateError(
                    f"invalid proposed domains for {row['doc_name']}: {error}"
                ) from error
        else:
            domains = domains_spec
        if not isinstance(domains, list) or any(
            domain not in _domain_ids() for domain in domains
        ):
            raise CurationGateError(
                f"invalid final domains for {row['doc_name']}: {domains!r}"
            )
        domains = sorted(set(domains))
        if status == "approved" and not domains:
            raise CurationGateError(
                f"approved final row has no domain: {row['doc_name']}"
            )
        if status == "rejected":
            domains = []
        row["review_status"] = status
        row["reviewer"] = reviewer
        row["reviewed_at"] = reviewed_at
        row["review_notes"] = (
            f"domain_gold={json.dumps(domains, ensure_ascii=False)}; {note}"
        )
        status_counts[status] += 1
        domain_counts.update(domains)

    write_csv(review_path, rows, CANDIDATE_FIELDS)
    metadata = {
        "schema_version": "1.0",
        "reviewer": reviewer,
        "reviewed_at": reviewed_at,
        "review_scope": payload.get("review_scope"),
        "source_template_sha256": expected_hash,
        "decisions_sha256": decisions_hash,
        "review_csv_sha256": sha256_file(review_path),
        "row_count": len(rows),
        "status_counts": dict(status_counts),
        "approved_domain_counts": {
            domain: domain_counts[domain] for domain in _domain_ids()
        },
    }
    write_json(metadata_path, metadata)
    return metadata


def import_thin_review_decisions(
    review_path: Path,
    decisions_path: Path,
    report: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Import a reproducible thin-review decision set into the generated CSV."""

    rows = read_csv(review_path)
    payload = load_yaml(decisions_path)
    decisions = payload.get("decisions")
    if not isinstance(decisions, dict):
        raise CurationGateError("thin review decisions must be a mapping")
    row_ids = {row["doc_name"] for row in rows}
    decision_ids = {str(doc_name) for doc_name in decisions}
    missing = sorted(row_ids - decision_ids)
    extra = sorted(decision_ids - row_ids)
    if missing or extra:
        raise CurationGateError(
            f"thin review decision IDs mismatch; missing={missing}, extra={extra}"
        )

    reviewer = str(payload.get("reviewer", "")).strip()
    reviewed_at = str(payload.get("reviewed_at", "")).strip()
    domain_counts: Counter[str] = Counter()
    status_counts: Counter[str] = Counter()
    for row in rows:
        decision = decisions[row["doc_name"]]
        if not isinstance(decision, dict):
            raise CurationGateError(
                f"thin review decision must be an object: {row['doc_name']}"
            )
        status = decision.get("status")
        domains = decision.get("domains")
        if status not in {"approved", "rejected"}:
            raise CurationGateError(
                f"invalid thin review status for {row['doc_name']}: {status!r}"
            )
        if not isinstance(domains, list) or any(
            domain not in _domain_ids() for domain in domains
        ):
            raise CurationGateError(
                f"invalid thin review domains for {row['doc_name']}: {domains!r}"
            )
        if status == "approved" and not domains:
            raise CurationGateError(
                f"approved thin review row has no domain: {row['doc_name']}"
            )
        if status == "rejected" and domains:
            raise CurationGateError(
                f"rejected thin review row has domains: {row['doc_name']}"
            )
        row["review_status"] = status
        row["reviewer"] = reviewer
        row["reviewed_at"] = reviewed_at
        row["review_notes"] = (
            f"domain_gold={json.dumps(domains, ensure_ascii=False)}; "
            f"{decision.get('note', '')}"
        )
        status_counts[status] += 1
        domain_counts.update(domains)

    write_csv(review_path, rows, CANDIDATE_FIELDS)
    approved = status_counts["approved"]
    metrics = {
        "schema_version": "1.0",
        "review_scope": payload.get("review_scope"),
        "reviewer": reviewer,
        "reviewed_at": reviewed_at,
        "status": "COMPLETE",
        "row_count": len(rows),
        "status_counts": dict(status_counts),
        "approved_domain_counts": {
            domain: domain_counts[domain] for domain in _domain_ids()
        },
        "observed_precision": approved / len(rows) if rows else None,
        "note": "Thin tuning sample only; not the sealed filter-quality estimate.",
    }
    write_json(REPORT_DIR / "thin_review_metrics.json", metrics)
    if report is not None:
        report["status"] = "THIN_REVIEW_COMPLETE"
        report["thin_review_metrics"] = metrics
        write_json(REPORT_DIR / "curation_report.json", report)
        _write_phase0_report(report)
    return metrics


def materialize_approved(
    source_config: SourceConfig,
    approved: list[dict[str, Any]],
) -> dict[str, Any]:
    source = source_config.sources["vbpl"]
    source_manifest = _load_json_object(MANIFEST_DIR / "source_manifest.json") or {}
    license_manifest = _load_json_object(MANIFEST_DIR / "license_manifest.json") or {}
    environment_report = _load_json_object(REPORT_DIR / "environment_smoke.json") or {}
    acquisition_retrieved_at = source_manifest.get("retrieved_at")
    source_files = {
        item.get("filename"): item
        for item in source_manifest.get("sources", {}).get("vbpl", {}).get("files", [])
        if isinstance(item, dict)
    }
    license_info = license_manifest.get("sources", {}).get("vbpl", {})
    git_info = environment_report.get("git", {})
    ids = sorted(row["doc_name"] for row in approved)
    paths = [
        source_file_path(source, file.filename)
        for file in source.files
        if file.filename.startswith("documents-") and file.filename.endswith(".parquet")
    ]
    frame = (
        pl.scan_parquet(
            [str(path) for path in paths],
            include_file_paths="_source_file",
        )
        .with_columns(pl.col("doc_name").cast(pl.String))
        .filter(pl.col("doc_name").is_in(ids))
        .select(
            "doc_name",
            "markdown",
            "text_hash",
            pl.col("_source_file"),
        )
        .collect(engine="streaming")
    )
    body_by_id = {str(row["doc_name"]): row for row in frame.iter_rows(named=True)}
    missing = sorted(set(ids) - set(body_by_id))
    if missing:
        raise CurationGateError(f"Approved documents missing during materialization: {missing}")

    metadata_rows = []
    approved_by_id = {row["doc_name"]: row for row in approved}
    vbpl_dir = RAW_POC_DIR / "vbpl"
    vbpl_dir.mkdir(parents=True, exist_ok=True)
    for stale_path in vbpl_dir.glob("*.md"):
        if stale_path.stem not in approved_by_id:
            stale_path.unlink()
    for doc_name in ids:
        body = body_by_id[doc_name]
        source_filename = Path(body["_source_file"]).name
        source_file_manifest = source_files.get(source_filename, {})
        markdown = normalize_nfc(body["markdown"])
        if not markdown:
            raise CurationGateError(f"Approved document has empty markdown: {doc_name}")
        markdown_path = vbpl_dir / f"{doc_name}.md"
        markdown_path.write_text(markdown, encoding="utf-8", newline="\n")
        row = approved_by_id[doc_name]
        metadata_rows.append(
            {
                "doc_name": doc_name,
                "title": row["title"],
                "doc_number_list": row["doc_number_list"],
                "doc_type": row["doc_type"],
                "legal_type": row["legal_type"],
                "legal_area": row["legal_area"],
                "scope": row["scope"],
                "issuing_authority": row["issuing_authority"],
                "issue_date": row["issue_date"],
                "domain_labels": row["domain_labels"],
                "selection_layers": row["selection_layers"],
                "selection_rules": row["selection_rules"],
                "review_status": "approved",
                "reviewer": row.get("reviewer", ""),
                "reviewed_at": row.get("reviewed_at", ""),
                "review_notes": row.get("review_notes", ""),
                "source_url": row["source_url"],
                "api_url": row["api_url"],
                "hf_repo_id": source.repo_id,
                "hf_revision": source.revision,
                "source_file": source_filename,
                "source_file_sha256": source_file_manifest.get("sha256"),
                "source_blob_id": source_file_manifest.get("expected_blob_id"),
                "acquisition_retrieved_at": acquisition_retrieved_at,
                "source_snapshot_date": (
                    str(acquisition_retrieved_at)[:10]
                    if acquisition_retrieved_at
                    else None
                ),
                "declared_license": license_info.get("declared_distribution_license"),
                "output_license": license_info.get("output_license"),
                "underlying_terms_review_status": license_info.get(
                    "underlying_terms_review_status"
                ),
                "transform_git_commit": git_info.get("commit"),
                "transform_worktree_dirty": git_info.get("dirty"),
                "markdown_path": markdown_path.relative_to(RAW_POC_DIR.parent.parent).as_posix(),
                "dataset_text_hash": body["text_hash"],
                "raw_sha256": sha256_file(markdown_path),
            }
        )
    metadata_path = RAW_POC_DIR / "metadata.jsonl"
    write_jsonl(metadata_path, metadata_rows)
    return {
        "document_count": len(metadata_rows),
        "domain_counts": _domain_counts(approved),
        "metadata_path": str(metadata_path),
        "content_hash": canonical_json_hash(metadata_rows),
    }


def _load_json_object(path: Path) -> dict[str, Any] | None:
    if not path.exists():
        return None
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return None
    return payload if isinstance(payload, dict) else None


def _load_review_metadata(
    metadata_path: Path,
    review_path: Path,
) -> dict[str, Any] | None:
    metadata = _load_json_object(metadata_path)
    if metadata is None:
        return None
    if metadata.get("review_csv_sha256") != sha256_file(review_path):
        return None
    return metadata


def _compile_rules(config: FilterConfig) -> dict[str, Any]:
    return {
        "global_exclusions": [
            re.compile(pattern, re.IGNORECASE)
            for pattern in config.global_exclusion_title_patterns
        ],
        "domains": {
            domain: {
                "title": [
                    re.compile(pattern, re.IGNORECASE) for pattern in rules.title_patterns
                ],
                "authority": [
                    re.compile(pattern, re.IGNORECASE)
                    for pattern in rules.authority_patterns
                ],
                "authority_title": [
                    re.compile(pattern, re.IGNORECASE)
                    for pattern in rules.authority_title_patterns
                ],
            }
            for domain, rules in config.domains.items()
        },
        "title_domain_overrides": {
            domain: [
                re.compile(pattern, re.IGNORECASE) for pattern in patterns
            ]
            for domain, patterns in config.title_domain_overrides.items()
        },
    }


def _candidate_sort_key(row: dict[str, Any], seed: int) -> tuple[Any, ...]:
    layer_priority = 0 if "layer2" in row["selection_layers"] else 1
    return (
        0 if row["is_core"] else 1,
        layer_priority,
        -len(row["domain_labels"]),
        stable_hash(seed, "candidate", row["doc_name"]),
    )


def _stable_take(
    rows: list[dict[str, Any]],
    count: int,
    *,
    seed: int,
    salt: str,
) -> list[dict[str, Any]]:
    ordered = sorted(rows, key=lambda row: stable_hash(seed, salt, row["doc_name"]))
    return ordered[: min(count, len(ordered))]


def _stratified_excluded_sample(
    rows: list[dict[str, Any]],
    count: int,
    *,
    seed: int,
) -> list[dict[str, Any]]:
    by_reason: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        by_reason[row["excluded_reason"]].append(row)
    reasons = sorted(by_reason)
    if not reasons:
        return []
    base, remainder = divmod(count, len(reasons))
    selected = []
    for index, reason in enumerate(reasons):
        quota = base + (1 if index < remainder else 0)
        selected.extend(
            _stable_take(
                by_reason[reason],
                quota,
                seed=seed,
                salt=f"excluded:{reason}",
            )
        )
    if len(selected) < count:
        used = {row["doc_name"] for row in selected}
        remainder_pool = [row for row in rows if row["doc_name"] not in used]
        selected.extend(
            _stable_take(
                remainder_pool,
                count - len(selected),
                seed=seed,
                salt="excluded:remainder",
            )
        )
    return selected


def _audit_csv_row(
    row: dict[str, Any],
    *,
    stratum: str,
    pool_size: int,
    sample_size: int,
    seed: int,
    candidate_ids: set[str],
    dev_fraction: float,
) -> dict[str, Any]:
    probability = sample_size / pool_size if pool_size else 0
    split_hash = int(stable_hash(seed, "split", row["doc_name"])[:12], 16)
    split_fraction = split_hash / float(16**12)
    return {
        "sample_id": stable_hash(seed, stratum, row["doc_name"])[:16],
        "sample_stratum": stratum,
        "sample_split": "dev" if split_fraction < dev_fraction else "test",
        "inclusion_probability": f"{probability:.12f}",
        "sample_weight": f"{(1 / probability) if probability else 0:.12f}",
        "doc_name": row["doc_name"],
        "title": row["title"],
        "doc_number_list": json.dumps(row["doc_number_list"], ensure_ascii=False),
        "doc_type": row["doc_type"],
        "legal_area": row["legal_area"],
        "scope": row["scope"],
        "issuing_authority": row["issuing_authority"],
        "issue_date": row["issue_date"],
        "candidate_selected": str(row["doc_name"] in candidate_ids).lower(),
        "predicted_domains": json.dumps(row["domain_labels"], ensure_ascii=False),
        "selection_layers": json.dumps(row["selection_layers"], ensure_ascii=False),
        "selection_rules": json.dumps(row["selection_rules"], ensure_ascii=False),
        "excluded_reason": row["excluded_reason"],
        "source_url": row["source_url"],
        "relevant_label": "",
        "domain_labels_gold": "[]",
        "reviewer": "",
        "reviewed_at": "",
        "review_notes": "",
    }


def _candidate_csv_row(
    row: dict[str, Any],
    *,
    proposed_thin: bool,
    proposed_final: bool,
) -> dict[str, Any]:
    return {
        "doc_name": row["doc_name"],
        "title": row["title"],
        "doc_number_list": json.dumps(row["doc_number_list"], ensure_ascii=False),
        "doc_type": row["doc_type"],
        "legal_type": row["legal_type"],
        "legal_area": row["legal_area"],
        "scope": row["scope"],
        "issuing_authority": row["issuing_authority"],
        "issue_date": row["issue_date"],
        "domain_labels": json.dumps(row["domain_labels"], ensure_ascii=False),
        "selection_layers": json.dumps(row["selection_layers"], ensure_ascii=False),
        "selection_rules": json.dumps(row["selection_rules"], ensure_ascii=False),
        "is_core": str(row["is_core"]).lower(),
        "core_keys": json.dumps(row["core_keys"], ensure_ascii=False),
        "source_url": row["source_url"],
        "api_url": row["api_url"],
        "source_file": row["source_file"],
        "proposed_thin": str(proposed_thin).lower(),
        "proposed_final": str(proposed_final).lower(),
        "review_status": "pending",
        "reviewer": "",
        "reviewed_at": "",
        "review_notes": "",
    }


def _near_miss_csv_row(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "doc_name": row["doc_name"],
        "title": row["title"],
        "doc_number_list": json.dumps(row["doc_number_list"], ensure_ascii=False),
        "doc_type": row["doc_type"],
        "legal_area": row["legal_area"],
        "scope": row["scope"],
        "issuing_authority": row["issuing_authority"],
        "issue_date": row["issue_date"],
        "excluded_reason": row["excluded_reason"],
        "source_url": row["source_url"],
    }


def _near_misses(excluded: list[dict[str, Any]], seed: int) -> list[dict[str, Any]]:
    return _stratified_excluded_sample(excluded, 600, seed=seed)


def _core_resolution_errors(core_resolution: dict[str, Any]) -> list[str]:
    return [
        f"core document {document['key']} is {document['status']}"
        for document in core_resolution["documents"]
        if document["required"] and document["status"] != "resolved_with_body"
    ]


def _promotion_errors(
    *,
    approved: list[dict[str, Any]],
    final_review: list[dict[str, str]],
    core_resolution: dict[str, Any],
    filter_config: FilterConfig,
) -> list[str]:
    errors = []
    if len(approved) < filter_config.review.final_min_documents:
        errors.append(
            f"approved corpus has {len(approved)} documents; "
            f"minimum is {filter_config.review.final_min_documents}"
        )
    if len(approved) > filter_config.review.final_max_documents:
        errors.append(
            f"approved corpus has {len(approved)} documents; "
            f"maximum is {filter_config.review.final_max_documents}"
        )
    domain_counts = _domain_counts(approved)
    for domain in _domain_ids():
        if domain_counts.get(domain, 0) < 30:
            errors.append(f"approved corpus has fewer than 30 documents for {domain}")
    approved_ids = {row["doc_name"] for row in approved}
    for core in core_resolution["documents"]:
        if core["required"] and core["resolved_doc_name"] not in approved_ids:
            errors.append(f"required core document not approved: {core['key']}")
    temporal_domains = set()
    for domain in _domain_ids():
        roles = {
            role
            for core in core_resolution["documents"]
            if core["resolved_doc_name"] in approved_ids and domain in core["domains"]
            for role in core["roles"]
        }
        if {"temporal_demo_old", "temporal_demo_new"} <= roles:
            temporal_domains.add(domain)
    if len(temporal_domains) < 2:
        errors.append(
            "approved corpus does not contain both locked temporal pairs "
            "(giao_thong and dat_dai)"
        )
    invalid_statuses = {
        row.get("review_status", "")
        for row in final_review
        if row.get("review_status", "") not in {"approved", "rejected"}
    }
    if invalid_statuses:
        errors.append("final review contains pending/invalid review_status values")
    return errors


def _domain_counts(rows: Any) -> dict[str, int]:
    counts = Counter()
    for row in rows:
        counts.update(row["domain_labels"])
    return {domain: counts[domain] for domain in _domain_ids()}


def _domain_ids() -> tuple[str, ...]:
    taxonomy = DomainTaxonomy.model_validate(load_yaml(DOMAIN_TAXONOMY_PATH))
    return tuple(taxonomy.label_ids)


def _count_domain(rows: Any, domain: str) -> int:
    return sum(domain in row["domain_labels"] for row in rows)


def _inconclusive_metrics(reason: str) -> dict[str, Any]:
    return {
        "schema_version": "1.0",
        "generated_at": utc_now_iso(),
        "status": "INCONCLUSIVE",
        "reason": reason,
        "candidate_precision": None,
        "candidate_recall_probability_sample": None,
        "per_domain_recall": None,
    }


def _write_phase0_report(report: dict[str, Any]) -> None:
    core_counts = report["core_resolution"]["counts"]
    domain_counts = report["candidate_domain_counts"]
    metrics = report["filter_metrics"]
    errors = report.get("errors", [])
    lines = [
        "# Phase 0 report",
        "",
        f"- Generated: `{report['generated_at']}`",
        f"- Stage: `{report['stage']}`",
        f"- Status: `{report['status']}`",
        f"- Rule version: `{report['rule_version']}`",
        f"- Deterministic content hash: `{report['content_hash']}`",
        f"- Source rows: `{report['source_rows']}`",
        f"- Eligible rows: `{report['eligible_rows']}`",
        f"- Candidate rows: `{report['candidate_rows']}`",
        (
            "- Candidate domains: "
            f"`lao_dong={domain_counts.get('lao_dong', 0)}`, "
            f"`giao_thong={domain_counts.get('giao_thong', 0)}`, "
            f"`dat_dai={domain_counts.get('dat_dai', 0)}`"
        ),
        (
            "- Core resolution: "
            f"`resolved_with_body={core_counts.get('resolved_with_body', 0)}/"
            f"{len(report['core_resolution']['documents'])}`"
        ),
        (
            f"- Thin slice: `{report['thin_slice']['count']}` rows at "
            f"`{report['thin_slice']['review_file']}`"
        ),
        (
            f"- Final proposal: `{report['final_proposal']['count']}` rows"
        ),
        f"- Filter metrics: `{metrics['status']}`",
        "",
        "## Gate state",
        "",
    ]
    if errors:
        lines.extend(f"- FAIL: {error}" for error in errors)
    elif report["status"] == "THIN_REVIEW_COMPLETE":
        thin_metrics = report["thin_review_metrics"]
        lines.extend(
            [
                (
                    "- PASS: pinned source, schema/fingerprint and all "
                    f"{len(report['core_resolution']['documents'])} core documents."
                ),
                (
                    "- COMPLETE: thin review "
                    f"({thin_metrics['status_counts']['approved']} approved, "
                    f"{thin_metrics['status_counts']['rejected']} rejected)."
                ),
                "- NEXT: freeze revised rules, then create the 600-row audit.",
                "- BLOCKED BY DESIGN: final metrics and corpus materialization.",
            ]
        )
    elif report["stage"] == "thin":
        lines.extend(
            [
                (
                    "- PASS: pinned source, schema/fingerprint and all "
                    f"{len(report['core_resolution']['documents'])} core documents."
                ),
                "- WAITING: user labels the thin slice; rules may then be revised.",
                "- BLOCKED BY DESIGN: audit metrics and corpus materialization.",
            ]
        )
    else:
        materialization = report.get("materialization")
        if materialization:
            counts = materialization["domain_counts"]
            lines.extend(
                [
                    "- PASS: pinned local sources, schema/fingerprint, and "
                    f"{len(report['core_resolution']['documents'])}/"
                    f"{len(report['core_resolution']['documents'])} core documents.",
                    (
                        f"- PASS: `{materialization['document_count']}` approved "
                        "documents materialized "
                        f"(`lao_dong={counts.get('lao_dong', 0)}`, "
                        f"`giao_thong={counts.get('giao_thong', 0)}`, "
                        f"`dat_dai={counts.get('dat_dai', 0)}`)."
                    ),
                    "- PASS: both locked temporal pairs are present.",
                    (
                        "- PASS: offline rerun is content-identical."
                        if report.get("offline_rerun", {}).get(
                            "corpus_content_hash_match"
                        )
                        else "- WAITING: a second offline run is needed for the "
                        "idempotency comparison."
                    ),
                ]
            )
        if metrics["status"] == "INCONCLUSIVE":
            precision = metrics.get("candidate_precision", {}).get("value")
            recall = metrics.get(
                "candidate_recall_probability_sample", {}
            ).get("value")
            lines.append(
                "- LIMITATION: independent filter-quality gate remains "
                "`INCONCLUSIVE`; Codex-assisted diagnostics are "
                f"`precision={precision}`, `recall={recall}`."
            )
        lines.append(f"- Final stage status: `{report['status']}`.")
    lines.extend(
        [
            "",
            "No Markdown corpus is materialized unless its final review status is "
            "`approved`.",
            "",
        ]
    )
    write_text(REPORT_DIR / "phase0_report.md", "\n".join(lines))
