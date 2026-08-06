from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest
from legal_poc import curation
from legal_poc.curation import (
    AUDIT_FIELDS,
    CANDIDATE_FIELDS,
    apply_filter,
    build_audit_sample,
    evaluate_filter_review,
    import_audit_review_decisions,
    import_final_review_decisions,
    import_thin_review_decisions,
    resolve_core_documents,
    select_balanced,
)
from legal_poc.environment import load_core_config, load_filter_config
from legal_poc.io_utils import sha256_file, write_csv


def _record(
    doc_name: str,
    *,
    title: str,
    legal_area: str = "Chưa phân loại",
    authority: str = "Chính phủ",
    numbers: list[str] | None = None,
    scope: str = "trung_uong",
    has_markdown: bool = True,
) -> dict:
    return {
        "doc_name": doc_name,
        "title": title,
        "scope": scope,
        "source": "vbpl.vn",
        "source_url": f"https://example.test/{doc_name}",
        "api_url": f"https://example.test/api/{doc_name}",
        "doc_type": "nghi_dinh",
        "legal_type": "Nghị định",
        "legal_area": legal_area,
        "doc_number": numbers,
        "doc_number_list": numbers or [],
        "issue_date": "2024-01-01",
        "issuing_authority": authority,
        "text_hash": "abc",
        "body_source": "body_html",
        "has_markdown": has_markdown,
        "source_file": "documents-00000-of-00032.parquet",
        "eligible": has_markdown and scope == "trung_uong",
        "domain_labels": [],
        "selection_layers": [],
        "selection_rules": [],
        "core_keys": [],
        "core_roles": [],
        "is_core": False,
        "excluded_reason": "",
    }


def test_core_resolution_matches_membership_in_multi_number_list() -> None:
    records = [
        _record(
            "labor",
            title="Quy định chi tiết Bộ luật Lao động",
            numbers=["999/2020/NĐ-CP", "145/2020/NĐ-CP"],
        )
    ]
    records[0]["issue_date"] = "2020-12-14"
    core = load_core_config()
    core.documents = [item for item in core.documents if item.key == "nghi_dinh_145_2020"]

    result = resolve_core_documents(records, core)

    assert result["counts"] == {"resolved_with_body": 1}
    assert records[0]["is_core"] is True
    assert records[0]["domain_labels"] == ["lao_dong"]


def test_core_resolution_disambiguates_translation_by_expected_metadata() -> None:
    vietnamese = _record(
        "152668",
        title="Quy định chi tiết Bộ luật Lao động",
        numbers=["145/2020/NĐ-CP"],
    )
    vietnamese["issue_date"] = "2020-12-14"
    translation = _record(
        "vbpqta_11137",
        title="Decree 145/2020/ND-CP",
        numbers=["145/2020/ND-CP"],
    )
    translation["doc_type"] = "ban_dich_van_ban"
    translation["issue_date"] = "2020-12-14"
    core = load_core_config()
    core.documents = [item for item in core.documents if item.key == "nghi_dinh_145_2020"]

    result = resolve_core_documents([vietnamese, translation], core)
    resolved = result["documents"][0]

    assert resolved["status"] == "resolved_with_body"
    assert resolved["resolved_doc_name"] == "152668"
    assert resolved["match_doc_names"] == ["152668", "vbpqta_11137"]
    assert resolved["qualified_match_doc_names"] == ["152668"]


def test_core_resolution_reports_missing_and_bodyless_documents() -> None:
    bodyless = _record(
        "152668",
        title="Quy định chi tiết Bộ luật Lao động",
        numbers=["145/2020/NĐ-CP"],
        has_markdown=False,
    )
    bodyless["issue_date"] = "2020-12-14"
    core = load_core_config()
    core.documents = [
        item
        for item in core.documents
        if item.key in {"nghi_dinh_145_2020", "luat_dat_dai_2024"}
    ]

    result = resolve_core_documents([bodyless], core)

    assert result["counts"] == {"resolved_bodyless": 1, "not_found": 1}


def test_core_resolution_deduplicates_same_doc_name() -> None:
    first = _record(
        "152668",
        title="Quy định chi tiết Bộ luật Lao động",
        numbers=["145/2020/NĐ-CP"],
    )
    first["issue_date"] = "2020-12-14"
    duplicate = copy.deepcopy(first)
    core = load_core_config()
    core.documents = [item for item in core.documents if item.key == "nghi_dinh_145_2020"]

    result = resolve_core_documents([first, duplicate], core)

    assert result["documents"][0]["qualified_match_doc_names"] == ["152668"]
    assert result["documents"][0]["status"] == "resolved_with_body"


def test_filter_is_multilabel_and_attributes_rules() -> None:
    records = [
        _record(
            "cross",
            title="Bồi thường đất cho người lao động",
        ),
        _record(
            "outside",
            title="Kế hoạch hành chính",
            legal_area="Hành chính",
        ),
        _record(
            "bodyless",
            title="Luật Đất đai",
            legal_area="Đất đai",
            has_markdown=False,
        ),
    ]
    candidates, excluded = apply_filter(records, {}, load_filter_config())

    assert candidates[0]["domain_labels"] == ["dat_dai", "lao_dong"]
    assert candidates[0]["selection_layers"] == ["layer1", "layer3"]
    assert {row["excluded_reason"] for row in excluded} == {
        "labeled_outside_allowlist",
        "bodyless",
    }


def test_title_override_reroutes_observed_bad_legal_area() -> None:
    records = [
        _record(
            "rerouted",
            title="Cơ chế tháo gỡ vướng mắc trong tổ chức thi hành Luật Đất đai",
            legal_area="Lao động, tiền lương, tiền công",
        )
    ]

    candidates, excluded = apply_filter(records, {}, load_filter_config())

    assert not excluded
    assert candidates[0]["domain_labels"] == ["dat_dai"]
    assert any(
        rule.startswith("layer2_override:dat_dai")
        for rule in candidates[0]["selection_rules"]
    )


def test_noisy_labor_label_requires_title_confirmation() -> None:
    records = [
        _record(
            "confirmed",
            title="Quy định mức lương đối với người lao động",
            legal_area="Lao động, tiền lương, tiền công",
        ),
        _record(
            "noise",
            title="Ban hành quy chế quản lý nội bộ chuyên ngành",
            legal_area="Lao động, tiền lương, tiền công",
        ),
    ]

    candidates, excluded = apply_filter(records, {}, load_filter_config())

    assert [row["doc_name"] for row in candidates] == ["confirmed"]
    assert candidates[0]["domain_labels"] == ["lao_dong"]
    assert excluded[0]["excluded_reason"] == "label_unconfirmed"


def test_balanced_selection_is_stable_and_keeps_core() -> None:
    candidates = []
    for domain in ("lao_dong", "giao_thong", "dat_dai"):
        for index in range(5):
            row = _record(f"{domain}-{index}", title=domain)
            row["domain_labels"] = [domain]
            row["selection_layers"] = ["layer1"]
            row["selection_rules"] = [f"layer1:{domain}"]
            row["is_core"] = index == 0
            candidates.append(row)

    first = select_balanced(candidates, per_domain=3, seed=7, minimum=9, maximum=9)
    second = select_balanced(copy.deepcopy(candidates), per_domain=3, seed=7, minimum=9, maximum=9)

    assert [row["doc_name"] for row in first] == [row["doc_name"] for row in second]
    assert len(first) == 9
    assert all(
        any(row["doc_name"] == f"{domain}-0" for row in first)
        for domain in ("lao_dong", "giao_thong", "dat_dai")
    )


def test_balanced_selection_must_keep_survives_low_rank_and_new_core() -> None:
    candidates = []
    for domain in ("lao_dong", "giao_thong", "dat_dai"):
        for index in range(5):
            row = _record(f"{domain}-{index}", title=domain)
            row["domain_labels"] = [domain]
            row["selection_layers"] = ["layer1"]
            row["selection_rules"] = [f"layer1:{domain}"]
            row["is_core"] = False
            candidates.append(row)
    # A low-ranked, non-core document that a prior run approved.
    kept = _record("lao_dong-low-rank", title="lao_dong")
    kept["domain_labels"] = ["lao_dong"]
    kept["selection_layers"] = ["layer1"]
    kept["selection_rules"] = ["layer1:lao_dong"]
    kept["is_core"] = False
    candidates.append(kept)

    without_keep = select_balanced(candidates, per_domain=1, seed=7, minimum=3, maximum=3)
    assert "lao_dong-low-rank" not in {row["doc_name"] for row in without_keep}

    with_keep = select_balanced(
        candidates,
        per_domain=1,
        seed=7,
        minimum=3,
        maximum=3,
        must_keep=frozenset({"lao_dong-low-rank"}),
    )
    assert "lao_dong-low-rank" in {row["doc_name"] for row in with_keep}


def test_audit_sample_is_stable_and_has_review_contract() -> None:
    config = load_filter_config()
    config.review.audit_probability = 3
    config.review.audit_selected = 3
    config.review.audit_excluded = 3
    candidates = []
    excluded = []
    records = []
    for index in range(20):
        row = _record(str(index), title=f"Văn bản {index}")
        row["domain_labels"] = ["lao_dong"] if index < 10 else []
        row["selection_layers"] = ["layer1"] if index < 10 else []
        row["selection_rules"] = ["layer1:lao_dong"] if index < 10 else []
        row["excluded_reason"] = "" if index < 10 else "unknown_nonhit"
        records.append(row)
        (candidates if index < 10 else excluded).append(row)

    first = build_audit_sample(records, candidates, excluded, config)
    second = build_audit_sample(records, candidates, excluded, config)

    assert [row["sample_id"] for row in first] == [row["sample_id"] for row in second]
    assert len(first) == 9
    assert all(row["relevant_label"] == "" for row in first)
    assert all(json.loads(row["predicted_domains"]) in ([], ["lao_dong"]) for row in first)


def test_filter_metrics_use_only_sealed_test_and_report_domain_power(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    def reviewed_row(sample_id: str, stratum: str) -> dict[str, str]:
        row = {field: "" for field in AUDIT_FIELDS}
        row.update(
            {
                "sample_id": sample_id,
                "sample_stratum": stratum,
                "sample_split": "test",
                "candidate_selected": "true",
                "predicted_domains": '["lao_dong"]',
                "relevant_label": "relevant",
                "domain_labels_gold": '["lao_dong"]',
            }
        )
        return row

    path = tmp_path / "filter_review.csv"
    write_csv(
        path,
        [
            reviewed_row("selected", "selected"),
            reviewed_row("probability", "probability"),
        ],
        AUDIT_FIELDS,
    )
    monkeypatch.setattr(curation, "REPORT_DIR", tmp_path)

    metrics = evaluate_filter_review(path)

    assert metrics["status"] == "PASS"
    assert metrics["candidate_precision"]["value"] == 1
    assert metrics["candidate_recall_probability_sample"]["value"] == 1
    assert metrics["per_domain_recall"]["lao_dong"]["status"] == "INCONCLUSIVE"
    assert metrics["per_domain_recall"]["lao_dong"]["denominator"] == 1


def test_thin_review_import_requires_complete_reproducible_decisions(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    review_path = tmp_path / "thin.csv"
    rows = []
    for doc_name in ("approved-id", "rejected-id"):
        row = {field: "" for field in CANDIDATE_FIELDS}
        row["doc_name"] = doc_name
        row["review_status"] = "pending"
        rows.append(row)
    write_csv(review_path, rows, CANDIDATE_FIELDS)
    decisions_path = tmp_path / "decisions.yaml"
    decisions_path.write_text(
        """
schema_version: "1.0"
reviewer: Codex-assisted
reviewed_at: "2026-07-27"
decisions:
  approved-id: {status: approved, domains: [lao_dong], note: relevant}
  rejected-id: {status: rejected, domains: [], note: unrelated}
""".lstrip(),
        encoding="utf-8",
    )
    monkeypatch.setattr(curation, "REPORT_DIR", tmp_path)

    metrics = import_thin_review_decisions(review_path, decisions_path)

    reviewed = {row["doc_name"]: row for row in curation.read_csv(review_path)}
    assert metrics["status_counts"] == {"approved": 1, "rejected": 1}
    assert reviewed["approved-id"]["review_status"] == "approved"
    assert reviewed["rejected-id"]["review_status"] == "rejected"


def test_audit_import_applies_defaults_and_marks_same_workflow_inconclusive(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    selected = {field: "" for field in AUDIT_FIELDS}
    selected.update(
        {
            "sample_id": "s1",
            "sample_stratum": "selected",
            "sample_split": "test",
            "doc_name": "selected-id",
            "candidate_selected": "true",
            "predicted_domains": '["lao_dong"]',
        }
    )
    probability = {field: "" for field in AUDIT_FIELDS}
    probability.update(
        {
            "sample_id": "p1",
            "sample_stratum": "probability",
            "sample_split": "test",
            "doc_name": "probability-id",
            "candidate_selected": "true",
            "predicted_domains": '["lao_dong"]',
        }
    )
    review_path = tmp_path / "filter_review.csv"
    write_csv(review_path, [selected, probability], AUDIT_FIELDS)
    decisions_path = tmp_path / "audit.yaml"
    decisions_path.write_text(
        f"""
schema_version: "1.0"
reviewer: Codex-assisted
reviewed_at: "2026-07-27"
independent_review: false
review_template_sha256: "{sha256_file(review_path)}"
defaults:
  selected: {{label: relevant, domains: predicted}}
  probability: {{label: not_relevant, domains: []}}
  excluded: {{label: not_relevant, domains: []}}
overrides:
  probability-id: {{label: relevant, domains: [lao_dong]}}
""".lstrip(),
        encoding="utf-8",
    )
    monkeypatch.setattr(curation, "REPORT_DIR", tmp_path)

    metrics = import_audit_review_decisions(review_path, decisions_path)

    assert metrics["status"] == "INCONCLUSIVE"
    assert metrics["diagnostic_threshold_status"] == "PASS"
    assert metrics["independent_review"] is False
    assert all(
        row["relevant_label"] == "relevant"
        for row in curation.read_csv(review_path)
    )


def test_final_review_import_is_complete_and_idempotent(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    rows = []
    for doc_name in ("approved-id", "rejected-id"):
        row = {field: "" for field in CANDIDATE_FIELDS}
        row["doc_name"] = doc_name
        row["domain_labels"] = '["dat_dai"]'
        row["review_status"] = "pending"
        rows.append(row)
    review_path = tmp_path / "final.csv"
    write_csv(review_path, rows, CANDIDATE_FIELDS)
    decisions_path = tmp_path / "final.yaml"
    decisions_path.write_text(
        f"""
schema_version: "1.0"
reviewer: Codex-assisted
reviewed_at: "2026-07-27"
review_template_sha256: "{sha256_file(review_path)}"
default: {{status: approved, domains: predicted}}
overrides:
  rejected-id: {{status: rejected, domains: [], note: outside scope}}
""".lstrip(),
        encoding="utf-8",
    )
    monkeypatch.setattr(curation, "REPORT_DIR", tmp_path)

    first = import_final_review_decisions(review_path, decisions_path)
    second = import_final_review_decisions(review_path, decisions_path)

    assert first == second
    assert first["status_counts"] == {"approved": 1, "rejected": 1}
    reviewed = {row["doc_name"]: row for row in curation.read_csv(review_path)}
    assert reviewed["approved-id"]["review_status"] == "approved"
    assert reviewed["rejected-id"]["review_status"] == "rejected"
