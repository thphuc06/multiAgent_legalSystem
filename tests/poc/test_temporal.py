from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest
import yaml
from legal_poc.environment import (
    load_source_config,
    load_temporal_expected,
    load_temporal_rules,
    load_temporal_sources,
)
from legal_poc.errors import TemporalBuildError
from legal_poc.hierarchy import _load_source_rows
from legal_poc.models import TemporalCondition, TemporalPatchRule
from legal_poc.temporal import (
    _amended_version,
    _evaluate_condition,
    _load_temporal_review,
    _validate_official_payload,
    evaluate_query,
    parse_support_overlay,
)
from legal_poc.temporal_validation import _interval_errors


def _version(
    *,
    version_id: str,
    owner_id: str = "khoan:dieu:1:main:1:1",
    source_doc_name: str = "1",
    start: str | None = None,
    end: str | None = None,
    status: str = "verified",
    exceptions: list[dict[str, object]] | None = None,
) -> dict[str, object]:
    return {
        "id": version_id,
        "node_type": "PhienBan",
        "owner_id": owner_id,
        "source_doc_name": source_doc_name,
        "hieu_luc_tu": start,
        "hieu_luc_den": end,
        "temporal_status": status,
        "effective_exceptions": exceptions or [],
    }


def test_temporal_configs_lock_three_overlays_and_twenty_fixtures() -> None:
    rules = load_temporal_rules()
    expected = load_temporal_expected()
    sources = load_temporal_sources()

    assert rules.expected_total_documents == 155
    assert [len(row.article_numbers) for row in rules.support_documents] == [31, 6, 5]
    assert len(expected.fixtures) == 32
    assert sum(row.split == "test" for row in expected.fixtures) == 13
    assert all("uts" not in source.source_id.casefold() for source in sources.sources)


def test_support_overlay_uses_locked_offsets_and_promotes_no_quoted_articles() -> None:
    rules = load_temporal_rules()
    source_config = load_source_config()
    selected = {row.doc_name for row in rules.support_documents}
    source_rows = _load_source_rows(source_config, selected)

    nodes, edges = parse_support_overlay(
        rules,
        load_temporal_sources(),
        source_rows,
        source_revision=source_config.sources["vbpl"].revision,
    )

    assert sum(row["node_type"] == "VanBan" for row in nodes) == 3
    assert sum(row["node_type"] == "Dieu" for row in nodes) == 42
    assert len(edges) == 42
    law_35 = [
        row["so"]
        for row in nodes
        if row["doc_name"] == "132982" and row["node_type"] == "Dieu"
    ]
    assert law_35 == [str(value) for value in range(1, 32)]


def test_half_open_boundaries_select_exactly_one_version() -> None:
    versions = [
        _version(version_id="old", start="2020-01-01", end="2022-01-01"),
        _version(
            version_id="new",
            source_doc_name="2",
            start="2022-01-01",
            end="2025-01-01",
        ),
    ]
    before = evaluate_query(
        {"kind": "version_at", "owner_id": versions[0]["owner_id"], "date": "2021-12-31"},
        versions,  # type: ignore[arg-type]
        [],
    )
    boundary = evaluate_query(
        {"kind": "version_at", "owner_id": versions[0]["owner_id"], "date": "2022-01-01"},
        versions,  # type: ignore[arg-type]
        [],
    )
    assert before["version_id"] == "old"
    assert boundary["version_id"] == "new"


def test_never_effective_version_is_not_selected() -> None:
    versions = [
        _version(version_id="scheduled", status="never_effective"),
        _version(
            version_id="amended",
            source_doc_name="2",
            start="2024-08-01",
        ),
    ]
    result = evaluate_query(
        {"kind": "version_at", "owner_id": versions[0]["owner_id"], "date": "2024-08-01"},
        versions,  # type: ignore[arg-type]
        [],
    )
    assert result["version_id"] == "amended"
    assert result["also_status"] == "never_effective"


def test_point_exception_wins_over_owner_interval() -> None:
    point_id = "diem:khoan:dieu:1:main:1:1:m"
    versions = [
        _version(
            version_id="owner",
            start="2025-01-01",
            exceptions=[
                {
                    "point_id": point_id,
                    "hieu_luc_tu": "2026-01-01",
                    "temporal_status": "verified",
                }
            ],
        )
    ]
    result = evaluate_query(
        {
            "kind": "point_at",
            "owner_id": versions[0]["owner_id"],
            "point_id": point_id,
            "date": "2025-12-31",
        },
        versions,  # type: ignore[arg-type]
        [],
    )
    assert result["status"] == "NOT_YET_EFFECTIVE"


def test_external_dependency_and_unknown_owner_abstain() -> None:
    point_id = "diem:khoan:dieu:1:main:1:1:b"
    versions = [
        _version(
            version_id="owner",
            start="2025-01-01",
            exceptions=[
                {
                    "point_id": point_id,
                    "hieu_luc_tu": None,
                    "temporal_status": "external_dependency",
                }
            ],
        )
    ]
    external = evaluate_query(
        {
            "kind": "point_at",
            "owner_id": versions[0]["owner_id"],
            "point_id": point_id,
            "date": "2026-01-01",
        },
        versions,  # type: ignore[arg-type]
        [],
    )
    unknown = evaluate_query(
        {"kind": "version_at", "owner_id": "outside", "date": "2026-01-01"},
        versions,  # type: ignore[arg-type]
        [],
    )
    assert external == {
        "status": "OUT_OF_COVERAGE",
        "temporal_status": "external_dependency",
    }
    assert unknown == {"status": "OUT_OF_COVERAGE"}


def test_transition_missing_facts_abstains() -> None:
    transition = {
        "rule_id": "r1",
        "required_facts": ["conduct_completed", "detection_date"],
        "effect": "use_law_at_detection_time",
    }
    result = evaluate_query(
        {"kind": "transition", "rule_id": "r1", "facts": {"conduct_completed": False}},
        [],
        [transition],
    )
    assert result["status"] == "ABSTAIN_MISSING_FACTS"
    assert result["missing_facts"] == ["detection_date"]


def test_configured_date_condition_rejects_boundary_date() -> None:
    transition = {
        "rule_id": "generic_completed_before_boundary",
        "required_facts": ["conduct_completed", "conduct_end_date", "detection_date"],
        "effect": "use_law_at_conduct_time",
        "effective_boundary": "2025-01-01",
        "condition": {
            "kind": "all",
            "clauses": [
                {
                    "kind": "predicate",
                    "fact": "conduct_completed",
                    "operator": "bool_eq",
                    "value": True,
                },
                {
                    "kind": "predicate",
                    "fact": "conduct_end_date",
                    "operator": "date_lt_boundary",
                },
            ],
        },
    }
    result = evaluate_query(
        {
            "kind": "transition",
            "rule_id": transition["rule_id"],
            "facts": {
                "conduct_completed": True,
                "conduct_end_date": "2025-01-01",
                "detection_date": "2025-01-02",
            },
        },
        [],
        [transition],
    )
    assert result["status"] == "ABSTAIN_CONDITION_NOT_MET"


def test_generic_patch_engine_supports_owner_and_subprovision_replacement() -> None:
    owner_text = "Mở cũ đóng"
    owner = {
        "id": "dieu:target:main:1",
        "doc_name": "target",
        "raw_text": owner_text,
        "char_start": 100,
        "char_end": 100 + len(owner_text),
    }
    point_id = "diem:khoan:dieu:target:main:1:1:a"
    nodes = {
        point_id: {
            "id": point_id,
            "node_type": "Diem",
            "char_start": 103,
            "char_end": 105,
        }
    }
    source_raw = "Trích <body>mới</body>."
    common = {
        "owner_id": owner["id"],
        "source_doc_name": "source",
        "source_provision_id": "dieu:source:main:1",
        "extract_pattern": r"<body>(?P<body>.*?)</body>",
        "extract_group": "body",
        "expected_output_markers": ["mới"],
    }
    replace_owner = TemporalPatchRule(
        patch_id="replace-owner",
        mode="replace_owner",
        **common,
    )
    replace_point = TemporalPatchRule(
        patch_id="replace-point",
        mode="replace_subprovision",
        target_provision_id=point_id,
        **common,
    )

    owner_version = _amended_version(
        replace_owner, owner, nodes, {"source": source_raw}
    )
    point_version = _amended_version(
        replace_point, owner, nodes, {"source": source_raw}
    )

    assert owner_version["text"] == "mới"
    assert point_version["text"] == "Mở mới đóng"
    assert len(point_version["source_segments"]) == 3


def test_condition_ast_supports_any_not_and_missing_facts_without_eval() -> None:
    condition = TemporalCondition.model_validate(
        {
            "kind": "all",
            "clauses": [
                {
                    "kind": "any",
                    "clauses": [
                        {
                            "kind": "predicate",
                            "fact": "requested_new_law",
                            "operator": "bool_eq",
                            "value": True,
                        },
                        {
                            "kind": "predicate",
                            "fact": "file_date",
                            "operator": "date_gte_boundary",
                        },
                    ],
                },
                {
                    "kind": "not",
                    "clauses": [
                        {
                            "kind": "predicate",
                            "fact": "blocked",
                            "operator": "bool_eq",
                            "value": True,
                        }
                    ],
                },
            ],
        }
    )

    assert _evaluate_condition(
        condition,
        {"requested_new_law": True, "blocked": False},
        date(2025, 1, 1),
    )
    assert not _evaluate_condition(
        condition,
        {"blocked": False},
        date(2025, 1, 1),
    )


def test_interval_validator_rejects_overlap_and_negative_interval() -> None:
    versions = [
        _version(version_id="a", start="2020-01-01", end="2022-01-01"),
        _version(version_id="b", start="2021-12-31", end="2025-01-01"),
        _version(version_id="c", owner_id="owner:2", start="2025-01-01", end="2025-01-01"),
    ]
    errors = _interval_errors(versions)  # type: ignore[arg-type]
    assert any("overlap" in error for error in errors)
    assert any("Negative/empty" in error for error in errors)


def test_stale_temporal_review_hash_is_hard_fail(tmp_path: Path) -> None:
    path = tmp_path / "review.yaml"
    path.write_text(
        yaml.safe_dump(
            {
                "schema_version": "1.0",
                "template_sha256": "stale",
                "decisions": {},
            }
        ),
        encoding="utf-8",
    )
    with pytest.raises(TemporalBuildError, match="stale"):
        _load_temporal_review(
            path,
            expected_template_hash="current",
            review_ids=set(),
        )


def test_official_html_error_page_is_hard_fail() -> None:
    payload = (
        b"<html><body><a href='/Errors/500/Rock_files/style.css'>"
        b"server unavailable</a></body></html>"
    )
    with pytest.raises(TemporalBuildError, match="error page"):
        _validate_official_payload(
            payload,
            content_type="text/html",
            expected_content_type="text/html",
            expected_markers=["45/2013/QH13"],
            url="https://official.example.test",
        )
