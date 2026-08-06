from __future__ import annotations

import hashlib
from pathlib import Path

import pytest
import yaml
from legal_poc.environment import load_relation_config
from legal_poc.errors import RelationBuildError
from legal_poc.hierarchy import SentenceSpan
from legal_poc.models import RelationAliases, RelationContexts, RelationExclusion
from legal_poc.relation_validation import _evidence_errors, _expected_edge_id
from legal_poc.relations import (
    ReferenceMention,
    _apply_relation_exclusions,
    _candidate_endpoint_error,
    _edge_from_candidate,
    _load_review_decisions,
    _merge_semantic_edges,
    _relation_scope,
    _self_relation_error,
    build_relation_indexes,
    classify_relation,
    deepest_source_node,
    detect_reference_mentions,
    normalize_alias,
    resolve_reference,
)


def _mention(**overrides: object) -> ReferenceMention:
    values = {
        "mention_id": "mention:1:abc",
        "doc_name": "1",
        "start": 20,
        "end": 26,
        "text": "Điều 5",
        "sentence_start": 0,
        "sentence_end": 80,
        "context_start": 0,
        "context_end": 80,
        "article": "5",
        "clause": None,
        "point": None,
        "document_number": None,
        "alias": None,
        "relative_kind": None,
        "source_signal": ("regex_provision",),
    }
    values.update(overrides)
    return ReferenceMention(**values)  # type: ignore[arg-type]


def _indexes() -> object:
    text_1 = "x" * 200
    text_2 = "y" * 200
    nodes = [
        {
            "id": "van_ban:1",
            "node_type": "VanBan",
            "doc_name": "1",
            "component_key": None,
            "so": None,
            "char_start": 0,
            "char_end": 200,
            "raw_text": text_1,
        },
        {
            "id": "dieu:1:main:5",
            "node_type": "Dieu",
            "doc_name": "1",
            "component_key": "main",
            "so": "5",
            "char_start": 10,
            "char_end": 90,
            "raw_text": text_1[10:90],
        },
        {
            "id": "khoan:dieu:1:main:5:1a",
            "node_type": "Khoan",
            "doc_name": "1",
            "component_key": "main",
            "so": "1a",
            "char_start": 20,
            "char_end": 80,
            "raw_text": text_1[20:80],
        },
        {
            "id": "diem:khoan:dieu:1:main:5:1a:b2",
            "node_type": "Diem",
            "doc_name": "1",
            "component_key": "main",
            "so": "b2",
            "char_start": 30,
            "char_end": 60,
            "raw_text": text_1[30:60],
        },
        {
            "id": "dieu:1:attached_01:1",
            "node_type": "Dieu",
            "doc_name": "1",
            "component_key": "attached_01",
            "so": "1",
            "char_start": 120,
            "char_end": 180,
            "raw_text": text_1[120:180],
        },
        {
            "id": "van_ban:2",
            "node_type": "VanBan",
            "doc_name": "2",
            "component_key": None,
            "so": None,
            "char_start": 0,
            "char_end": 200,
            "raw_text": text_2,
        },
        {
            "id": "dieu:2:main:5",
            "node_type": "Dieu",
            "doc_name": "2",
            "component_key": "main",
            "so": "5",
            "char_start": 10,
            "char_end": 90,
            "raw_text": text_2[10:90],
        },
    ]
    return build_relation_indexes(
        nodes=nodes,
        components=[
            {
                "doc_name": "1",
                "component_key": "main",
                "start": 0,
                "end": 100,
            },
            {
                "doc_name": "1",
                "component_key": "attached_01",
                "start": 100,
                "end": 200,
            },
            {
                "doc_name": "2",
                "component_key": "main",
                "start": 0,
                "end": 200,
            },
        ],
        metadata={
            "1": {"doc_number_list": ["01/2024/NĐ-CP"]},
            "2": {"doc_number_list": ["02/2024/NĐ-CP"]},
        },
        raw_by_doc={"1": text_1, "2": text_2},
        aliases=RelationAliases(
            schema_version="1.0",
            aliases={
                "Luật thử nghiệm": ["2"],
                "Luật mơ hồ": ["1", "2"],
            },
        ),
    )


def test_detects_ocr_suffix_and_multi_reference_with_exact_spans() -> None:
    text = "Theo điểm a1, b2 khỏan 1a, 2 Điều 5, 6 Nghị định số 02/2024/NĐ-CP."
    mentions = detect_reference_mentions(
        doc_name="1",
        text=text,
        sentences=[SentenceSpan(0, len(text), text)],
        extracted_json={"statute_refs": []},
        aliases=RelationAliases(schema_version="1.0", aliases={}),
    )

    provision_mentions = [mention for mention in mentions if mention.article]
    assert {(row.article, row.clause, row.point) for row in provision_mentions} == {
        ("5", "1a", "a1"),
        ("5", "1a", "b2"),
        ("5", "2", "a1"),
        ("5", "2", "b2"),
        ("6", "1a", "a1"),
        ("6", "1a", "b2"),
        ("6", "2", "a1"),
        ("6", "2", "b2"),
    }
    assert all(text[row.start : row.end] == row.text for row in mentions)
    assert all(row.document_number == "02/2024/NĐ-CP" for row in provision_mentions)
    assert not any(row.article is None and row.document_number for row in mentions)


def test_statute_ref_is_signal_not_heading_or_target_truth() -> None:
    text = "Điều 5. Nội dung viện dẫn Điều 6."
    second = text.rindex("Điều 6")
    mentions = detect_reference_mentions(
        doc_name="1",
        text=text,
        sentences=[SentenceSpan(0, len(text), text)],
        extracted_json={
            "statute_refs": [
                {"article": "5", "span": [0, len("Điều 5")]},
                {"article": "999", "span": [second, second + len("Điều 6")]},
            ]
        },
        aliases=RelationAliases(schema_version="1.0", aliases={}),
        heading_starts={0},
    )

    assert len(mentions) == 1
    assert mentions[0].article == "6"
    assert set(mentions[0].source_signal) == {"regex_provision", "statute_refs"}


def test_bound_alias_and_relative_document_do_not_create_shallower_duplicates() -> None:
    aliases = RelationAliases(
        schema_version="1.0",
        aliases={"Luật thử nghiệm": ["2"]},
    )
    for text in (
        "Theo Điều 5 Luật thử nghiệm.",
        "Theo Điều 5 của Luật này.",
    ):
        mentions = detect_reference_mentions(
            doc_name="1",
            text=text,
            sentences=[SentenceSpan(0, len(text), text)],
            extracted_json={"statute_refs": []},
            aliases=aliases,
        )
        assert len(mentions) == 1
        assert mentions[0].article == "5"


def test_resolution_order_alias_component_relative_and_external() -> None:
    indexes = _indexes()

    by_number = resolve_reference(
        _mention(document_number="02/2024/ND-CP"),
        indexes,  # type: ignore[arg-type]
    )
    assert by_number.to_id == "dieu:2:main:5"
    assert by_number.rule_id == "resolve:document_number"

    by_alias = resolve_reference(
        _mention(alias="Luật thử nghiệm"),
        indexes,  # type: ignore[arg-type]
    )
    assert by_alias.to_id == "dieu:2:main:5"

    component = resolve_reference(
        _mention(
            start=130,
            end=139,
            text="Điều 1",
            article="1",
            relative_kind="Quy chế",
        ),
        indexes,  # type: ignore[arg-type]
    )
    assert component.to_id == "dieu:1:attached_01:1"

    component_document = resolve_reference(
        _mention(
            start=130,
            end=141,
            text="Quy chế này",
            article=None,
            relative_kind="Quy chế",
        ),
        indexes,  # type: ignore[arg-type]
    )
    assert component_document.to_id == "van_ban:1"
    assert (
        _relation_scope(
            _mention(
                start=130,
                end=141,
                text="Quy chế này",
                article=None,
                relative_kind="Quy chế",
            ),
            component_document,
        )
        == "component:attached_01"
    )

    current_document_main = resolve_reference(
        _mention(
            start=130,
            end=146,
            text="Điều 5 Luật này",
            article="5",
            relative_kind="Luật",
        ),
        indexes,  # type: ignore[arg-type]
    )
    assert current_document_main.to_id == "dieu:1:main:5"

    ambiguous = resolve_reference(
        _mention(alias="Luật mơ hồ"),
        indexes,  # type: ignore[arg-type]
    )
    assert ambiguous.status == "ambiguous"
    assert ambiguous.to_id is None

    external = resolve_reference(
        _mention(document_number="99/2099/NĐ-CP"),
        indexes,  # type: ignore[arg-type]
    )
    assert external.status == "unresolved_external"
    assert external.to_id is None


def test_reviewed_governing_target_is_article_scoped_and_does_not_leak() -> None:
    indexes = _indexes()
    contexts = RelationContexts.model_validate(
        {
            "schema_version": "1.0",
            "rule_version": "test",
            "contexts": [
                {
                    "source_doc_name": "1",
                    "component_key": "main",
                    "article": "5",
                    "target_doc_name": "2",
                    "target_document_number": "02/2024/NĐ-CP",
                    "review_status": "approved",
                    "evidence": "test fixture",
                }
            ],
            "self_modification_allowlist": [],
        }
    )
    governed = resolve_reference(
        _mention(start=20, end=26),
        indexes,  # type: ignore[arg-type]
        contexts,
    )
    assert governed.to_id == "dieu:2:main:5"
    assert governed.rule_id == "resolve:reviewed_governing_target"

    outside_scope = resolve_reference(
        _mention(start=130, end=136, article="1"),
        indexes,  # type: ignore[arg-type]
        contexts,
    )
    assert outside_scope.to_id == "dieu:1:attached_01:1"
    assert outside_scope.rule_id == "resolve:implicit_current_component"


def test_unallowlisted_self_modification_is_quarantined() -> None:
    contexts = RelationContexts(
        schema_version="1.0",
        rule_version="test",
        contexts=[],
        self_modification_allowlist=[],
    )
    candidate = {
        "source_doc_name": "1",
        "target_doc_name": "1",
        "to_id": "dieu:1:main:5",
    }
    assert "requires an explicit reviewed allowlist" in _self_relation_error(
        candidate,
        "SUA_DOI",
        contexts,
    )


def test_precedence_partial_replacement_and_preamble_guidance() -> None:
    config = load_relation_config()
    indexes = _indexes()
    resolution = resolve_reference(
        _mention(document_number="02/2024/NĐ-CP", article=None),
        indexes,  # type: ignore[arg-type]
    )

    relation = classify_relation(
        context="Bãi bỏ và thay thế toàn bộ Nghị định số 02/2024/NĐ-CP.",
        mention=_mention(article=None),
        resolution=resolution,
        config=config,
    )
    assert relation[:3] == (
        "THAY_THE",
        "classify:whole_document_replacement",
        True,
    )

    partial = classify_relation(
        context="Thay thế cụm từ tại Điều 5 Nghị định số 02/2024/NĐ-CP.",
        mention=_mention(),
        resolution=resolve_reference(
            _mention(document_number="02/2024/NĐ-CP"),
            indexes,  # type: ignore[arg-type]
        ),
        config=config,
    )
    assert partial[0] == "DAN_CHIEU"

    preamble = classify_relation(
        context="Căn cứ Nghị định quy định chi tiết thi hành Luật này;",
        mention=_mention(article=None),
        resolution=resolution,
        config=config,
    )
    assert preamble[0] == "HUONG_DAN"
    assert preamble[2] is False

    preamble_with_previous_context = classify_relation(
        context=("Câu trước. Căn cứ Nghị định quy định chi tiết thi hành Luật này;"),
        mention=_mention(
            article=None,
            sentence_start=len("Câu trước. "),
            sentence_end=len("Câu trước. Căn cứ Nghị định quy định chi tiết thi hành Luật này;"),
        ),
        resolution=resolution,
        config=config,
    )
    assert preamble_with_previous_context[2] is False


def test_deepest_source_and_unstructured_abstention_behavior() -> None:
    indexes = _indexes()
    assert (
        deepest_source_node(indexes.nodes_by_doc["1"], 35, 40)["id"]  # type: ignore[union-attr]
        == "diem:khoan:dieu:1:main:5:1a:b2"
    )
    assert deepest_source_node([indexes.nodes_by_id["van_ban:1"]], 35, 40) is None


def test_edge_identity_ignores_temporal_fields_and_deduplicates_evidence() -> None:
    config = load_relation_config()
    candidate = {
        "proposed_type": "DAN_CHIEU",
        "from_id": "dieu:1:main:5",
        "to_id": "dieu:2:main:5",
        "source_doc_id": "van_ban:1",
        "source_provision_id": "dieu:1:main:5",
        "pham_vi": "dieu",
        "rule_id": "rule",
        "review_status": "auto_accepted",
        "evidence_spans": [
            {
                "mention_id": "mention:1:x",
                "source_doc_id": "van_ban:1",
                "start": 20,
                "end": 26,
                "text": "xxxxxx",
                "text_sha256": hashlib.sha256(b"xxxxxx").hexdigest(),
            }
        ],
    }
    first = _edge_from_candidate(candidate, config)
    second = {**first, "hieu_luc_tu": "2099-01-01"}
    assert first["id"] == second["id"]
    merged = _merge_semantic_edges([first, first])
    assert len(merged) == 1
    assert len(merged[0]["evidence_spans"]) == 1
    assert _expected_edge_id(first) == first["id"]


def test_relation_exclusion_drops_edge_and_marks_candidate() -> None:
    edge = {
        "id": "relation:bai_bo:fake",
        "type": "BAI_BO",
        "from_id": "van_ban:1",
        "to_id": "van_ban:2",
        "source_doc_id": "van_ban:1",
        "pham_vi": "toan_van",
        "evidence_spans": [],
    }
    other_edge = {**edge, "id": "relation:bai_bo:other", "to_id": "van_ban:3"}
    candidate = {
        "candidate_id": "candidate:fake",
        "proposed_type": "BAI_BO",
        "from_id": "van_ban:1",
        "to_id": "van_ban:2",
        "source_doc_id": "van_ban:1",
        "pham_vi": "toan_van",
        "review_status": "auto_accepted",
        "promotion_status": "auto_accepted",
    }
    exclusion = RelationExclusion(
        type="BAI_BO",
        from_id="van_ban:1",
        to_id="van_ban:2",
        source_doc_id="van_ban:1",
        pham_vi="toan_van",
        reviewer="test",
        evidence="unit test fixture",
    )
    kept = _apply_relation_exclusions([edge, other_edge], [exclusion], [candidate], {"1"})
    assert kept == [other_edge]
    assert candidate["review_status"] == "rejected"
    assert candidate["promotion_status"] == "context_excluded"


def test_stale_relation_exclusion_hard_fails() -> None:
    stale = RelationExclusion(
        type="BAI_BO",
        from_id="van_ban:1",
        to_id="van_ban:2",
        source_doc_id="van_ban:1",
        pham_vi="toan_van",
        reviewer="test",
        evidence="unit test fixture",
    )
    with pytest.raises(RelationBuildError, match="stale"):
        _apply_relation_exclusions([], [stale], [], {"1"})


def test_relation_exclusion_outside_corpus_is_skipped_not_stale() -> None:
    exclusion = RelationExclusion(
        type="BAI_BO",
        from_id="van_ban:1",
        to_id="van_ban:2",
        source_doc_id="van_ban:1",
        pham_vi="toan_van",
        reviewer="test",
        evidence="unit test fixture",
    )
    kept = _apply_relation_exclusions([], [exclusion], [], set())
    assert kept == []


def test_endpoint_matrix_rejects_partial_replacement_target() -> None:
    config = load_relation_config()
    indexes = _indexes()
    candidate = {
        "from_id": "van_ban:1",
        "to_id": "dieu:2:main:5",
    }
    error = _candidate_endpoint_error(
        candidate,
        "THAY_THE",
        indexes,  # type: ignore[arg-type]
        config,
    )
    assert "target type Dieu" in error


def test_evidence_must_match_raw_exactly() -> None:
    raw = "Nội dung Điều 5."
    start = raw.index("Điều")
    end = start + len("Điều 5")
    evidence = {
        "mention_id": (
            "mention:1:" + hashlib.sha256(f"1\x1f{start}\x1f{end}".encode()).hexdigest()[:20]
        ),
        "source_doc_id": "van_ban:1",
        "start": start,
        "end": end,
        "text": raw[start:end],
        "text_sha256": hashlib.sha256(raw[start:end].encode()).hexdigest(),
    }
    assert not _evidence_errors(
        edge_id="edge",
        source_doc_id="van_ban:1",
        evidence=[evidence],
        raw_by_doc={"1": raw},
    )
    bad = {**evidence, "text": "Điều 6"}
    assert (
        "Evidence text differs"
        in _evidence_errors(
            edge_id="edge",
            source_doc_id="van_ban:1",
            evidence=[bad],
            raw_by_doc={"1": raw},
        )[0]
    )


def test_stale_review_hash_hard_fails(tmp_path: Path) -> None:
    review = tmp_path / "review.yaml"
    review.write_text(
        yaml.safe_dump(
            {
                "schema_version": "1.0",
                "template_sha256": "stale",
                "decisions": {},
            }
        ),
        encoding="utf-8",
    )
    with pytest.raises(RelationBuildError, match="stale"):
        _load_review_decisions(
            review,
            expected_template_hash="current",
            known_candidate_ids=set(),
        )


def test_alias_normalization_is_nfc_casefold_without_fuzzy_merge() -> None:
    assert normalize_alias("  LUẬT ĐẤT ĐAI. ") == "luật đất đai"
    assert normalize_alias("Luật đất-đai") != normalize_alias("Luật đất đai")
