from __future__ import annotations

import hashlib
import json
import unicodedata
from pathlib import Path

import pytest
from legal_poc.environment import load_hierarchy_config
from legal_poc.errors import HierarchyParseError
from legal_poc.hierarchy import (
    SentenceSpan,
    _review_template_hash,
    _validate_source_document,
    _validate_supplied_review,
    parse_document,
)
from legal_poc.hierarchy_validation import _validate_graph_integrity
from legal_poc.models import SourceConfig


def _sentences(text: str, chunks: list[str]) -> list[SentenceSpan]:
    spans = []
    cursor = 0
    for chunk in chunks:
        start = text.index(chunk, cursor)
        end = start + len(chunk)
        spans.append(SentenceSpan(start=start, end=end, text=chunk))
        cursor = end
    return spans


def _metadata() -> dict[str, object]:
    return {
        "title": "Văn bản thử nghiệm",
        "domain_labels": ["lao_dong", "dat_dai"],
        "hf_revision": "a" * 40,
        "raw_sha256": "b" * 64,
    }


def test_char_span_parser_builds_canonical_hierarchy_and_multilabel_metadata() -> None:
    text = (
        "LUẬT Chương I QUY ĐỊNH CHUNG Điều 1. "
        "Phạm vi áp dụng 1. Nội dung khoản a1) Điểm thứ nhất; "
        "b2) Điểm thứ hai; f) Không phải điểm pháp lý. "
        "Điều 2: Hiệu lực thi hành."
    )
    sentences = _sentences(
        text,
        [
            "LUẬT Chương I QUY ĐỊNH CHUNG Điều 1.",
            "Phạm vi áp dụng 1.",
            "Nội dung khoản a1) Điểm thứ nhất; b2) Điểm thứ hai; f) Không phải điểm pháp lý.",
            "Điều 2: Hiệu lực thi hành.",
        ],
    )

    parsed = parse_document(
        doc_name="42",
        text=text,
        sentences=sentences,
        metadata=_metadata(),
        config=load_hierarchy_config(),
    )

    ids = {node["id"] for node in parsed.nodes}
    assert "van_ban:42" in ids
    assert "dieu:42:main:1" in ids
    assert "khoan:dieu:42:main:1:1" in ids
    assert "diem:khoan:dieu:42:main:1:1:a1" in ids
    assert "diem:khoan:dieu:42:main:1:1:b2" in ids
    assert all(not node_id.endswith(":f") for node_id in ids)
    assert {edge["type"] for edge in parsed.edges} == {"THUOC"}
    assert all(node["domain_labels"] == ["lao_dong", "dat_dai"] for node in parsed.nodes)
    assert next(
        node["version_owner"] for node in parsed.nodes if node["id"] == "khoan:dieu:42:main:1:1"
    )
    for node in parsed.nodes:
        assert node["raw_text"] == text[node["char_start"] : node["char_end"]]


def test_embedded_quoted_article_is_diagnostic_only() -> None:
    text = "LUẬT Điều 1. Sửa đổi như sau: “Điều 9. Nội dung được dẫn.” Điều 2. Hiệu lực."
    sentences = _sentences(
        text,
        [
            "LUẬT Điều 1.",
            "Sửa đổi như sau: “Điều 9.",
            "Nội dung được dẫn.”",
            "Điều 2.",
            "Hiệu lực.",
        ],
    )

    parsed = parse_document(
        doc_name="43",
        text=text,
        sentences=sentences,
        metadata=_metadata(),
        config=load_hierarchy_config(),
    )

    article_ids = {node["id"] for node in parsed.nodes if node["node_type"] == "Dieu"}
    assert article_ids == {"dieu:43:main:1", "dieu:43:main:2"}
    assert [(row["identifier"], row["reason"]) for row in parsed.embedded] == [
        ("9", "inside_quoted_span")
    ]


def test_attached_instrument_gets_separate_component_and_restart_ids() -> None:
    text = (
        "QUYẾT ĐỊNH: Điều 1: Ban hành kèm theo Quyết định này. "
        "Điều 2: Thi hành. QUY CHẾ TẠM THỜI "
        "(Ban hành kèm theo Quyết định này) Chương 1 QUY ĐỊNH CHUNG "
        "Điều 1: Phạm vi. Điều 2: Đối tượng."
    )
    sentences = _sentences(
        text,
        [
            "QUYẾT ĐỊNH: Điều 1: Ban hành kèm theo Quyết định này.",
            "Điều 2: Thi hành.",
            "QUY CHẾ TẠM THỜI (Ban hành kèm theo Quyết định này) "
            "Chương 1 QUY ĐỊNH CHUNG Điều 1: Phạm vi.",
            "Điều 2: Đối tượng.",
        ],
    )

    parsed = parse_document(
        doc_name="44",
        text=text,
        sentences=sentences,
        metadata=_metadata(),
        config=load_hierarchy_config(),
    )

    article_ids = {node["id"] for node in parsed.nodes if node["node_type"] == "Dieu"}
    assert article_ids == {
        "dieu:44:main:1",
        "dieu:44:main:2",
        "dieu:44:attached_01:1",
        "dieu:44:attached_01:2",
    }
    assert [row["component_key"] for row in parsed.components] == [
        "main",
        "attached_01",
    ]


def test_unstructured_document_keeps_only_van_ban() -> None:
    text = "CHỈ THỊ về việc tổ chức thực hiện chính sách."
    parsed = parse_document(
        doc_name="45",
        text=text,
        sentences=[SentenceSpan(0, len(text), text)],
        metadata=_metadata(),
        config=load_hierarchy_config(),
    )

    assert parsed.status == "unstructured_no_article"
    assert [node["node_type"] for node in parsed.nodes] == ["VanBan"]
    assert parsed.edges == []


def test_gold_manifest_is_locked_to_30_stratified_documents() -> None:
    config = load_hierarchy_config()

    assert len(config.gold_documents) == 30
    for domain in ("lao_dong", "giao_thong", "dat_dai"):
        documents = [row for row in config.gold_documents if row.domain == domain]
        assert len(documents) == 10
        assert sum(row.split == "dev" for row in documents) == 6
        assert sum(row.split == "test" for row in documents) == 4
    assert not {"f", "j", "w", "z"} & set(config.point_alphabet)


def _source_fixture(text: str) -> tuple[dict[str, object], dict[str, object], SourceConfig]:
    revision = "a" * 40
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
    metadata = {
        "doc_name": "99",
        "raw_sha256": digest,
        "hf_revision": revision,
        "source_file": "documents-00000-of-00001.parquet",
        "source_file_sha256": "c" * 64,
    }
    source_row = {
        "markdown": text,
        "structure_json": json.dumps(
            {
                "doc_id": "99",
                "stats": {"char_len": len(text)},
                "sentences": [
                    {
                        "char_start": 0,
                        "char_end": len(text),
                        "text": text,
                    }
                ],
            },
            ensure_ascii=False,
        ),
        "extracted_json": "{}",
        "num_sentences": 1,
        "char_len": len(text),
        "_source_file_path": str(Path("cache") / "documents-00000-of-00001.parquet"),
    }
    source_config = SourceConfig.model_validate(
        {
            "schema_version": "1.0",
            "minimum_free_disk_bytes": 1,
            "sources": {
                "vbpl": {
                    "repo_id": "fixture/vbpl",
                    "repo_type": "dataset",
                    "revision": revision,
                    "declared_license": "test",
                    "local_subdir": "fixture",
                    "files": [
                        {
                            "filename": "documents-00000-of-00001.parquet",
                            "size": 1,
                            "sha256": "c" * 64,
                            "blob_id": "blob",
                        }
                    ],
                }
            },
        }
    )
    return metadata, source_row, source_config


def test_input_contract_hard_fails_non_nfc_and_sentence_mismatch() -> None:
    decomposed = unicodedata.normalize("NFD", "Điều 1.")
    metadata, source_row, source_config = _source_fixture(decomposed)
    with pytest.raises(HierarchyParseError, match="not Unicode NFC"):
        _validate_source_document(metadata, source_row, source_config)

    metadata, source_row, source_config = _source_fixture("Điều 1.")
    structure = json.loads(str(source_row["structure_json"]))
    structure["sentences"][0]["text"] = "Điều 2."
    source_row["structure_json"] = json.dumps(structure, ensure_ascii=False)
    with pytest.raises(HierarchyParseError, match="sentence span text mismatch"):
        _validate_source_document(metadata, source_row, source_config)


def test_input_contract_hard_fails_null_body_and_hash_mismatch() -> None:
    metadata, source_row, source_config = _source_fixture("Điều 1.")
    source_row["markdown"] = None
    with pytest.raises(HierarchyParseError, match="markdown is null or empty"):
        _validate_source_document(metadata, source_row, source_config)

    metadata, source_row, source_config = _source_fixture("Điều 1.")
    metadata["raw_sha256"] = "0" * 64
    with pytest.raises(HierarchyParseError, match="raw_sha256 differs"):
        _validate_source_document(metadata, source_row, source_config)


def test_review_import_rejects_stale_template_hash() -> None:
    rows = [
        {
            "sample_id": "candidate-1",
            "doc_name": "1",
            "kind": "Dieu",
            "start": 5,
            "review_status": "pending",
            "reviewer": "",
            "review_notes": "",
        }
    ]
    expected_hash = _review_template_hash(rows)
    with pytest.raises(HierarchyParseError, match="template_sha256"):
        _validate_supplied_review(
            review_path=Path("review.yaml"),
            decisions={"candidate-1": {"status": "reject"}},
            supplied_template_hash="stale",
            expected_template_hash=expected_hash,
            review_rows=rows,
        )


def test_networkx_integrity_detects_non_root_orphan() -> None:
    text = "Điều 1."
    nodes = [
        {
            "id": "van_ban:1",
            "node_type": "VanBan",
            "doc_name": "1",
            "component_key": None,
            "so": None,
            "tieu_de": "Test",
            "char_start": 0,
            "char_end": len(text),
            "marker_start": None,
            "marker_end": None,
            "raw_text": text,
            "version_owner": False,
        },
        {
            "id": "dieu:1:main:1",
            "node_type": "Dieu",
            "doc_name": "1",
            "component_key": "main",
            "so": "1",
            "tieu_de": None,
            "char_start": 0,
            "char_end": len(text),
            "marker_start": 0,
            "marker_end": len(text),
            "raw_text": text,
            "version_owner": True,
        },
    ]
    errors, metrics = _validate_graph_integrity(
        nodes=nodes,
        edges=[],
        components=[
            {
                "doc_name": "1",
                "component_key": "main",
                "start": 0,
                "end": len(text),
                "article_count": 1,
            }
        ],
        embedded=[],
        statuses=[{"doc_name": "1", "hierarchy_status": "parsed"}],
    )

    assert metrics["status"] == "FAIL"
    assert any("orphan" in error for error in errors)
