from __future__ import annotations

from pathlib import Path

import pytest
from legal_poc.environment import (
    load_core_config,
    load_filter_config,
    load_hierarchy_config,
    load_relation_aliases,
    load_relation_config,
    load_source_config,
)
from legal_poc.models import SourceFileSpec
from pydantic import ValidationError


def test_committed_configs_validate_and_lock_expected_sources() -> None:
    source = load_source_config()
    core = load_core_config()
    filters = load_filter_config()
    hierarchy = load_hierarchy_config()
    relations = load_relation_config()
    aliases = load_relation_aliases()

    assert source.sources["vbpl"].revision == "11c902856b7a389788853fdd39b4998a5effa490"
    assert len(source.sources["vbpl"].files) == 32
    assert all(file.filename.startswith("documents-") for file in source.sources["vbpl"].files)
    assert {domain for domain in filters.domains} == {
        "lao_dong",
        "giao_thong",
        "dat_dai",
    }
    assert filters.rule_version == "2026-07-27.4"
    assert len(core.documents) == 150
    assert hierarchy.expected_document_count == 151
    assert hierarchy.rule_version == "2026-07-27.1"
    assert set(relations.relation_types) == {
        "SUA_DOI",
        "BAI_BO",
        "THAY_THE",
        "HUONG_DAN",
        "DAN_CHIEU",
        "DINH_NGHIA",
    }
    assert relations.expected_document_count == 151
    assert aliases.aliases["Luật Đất đai"] == ["32833", "177815"]
    assert Path(source.sources["vbpl"].local_subdir).parts[0] == "vbpl-vn"


def test_source_file_requires_an_integrity_reference() -> None:
    with pytest.raises(ValidationError):
        SourceFileSpec(
            filename="documents.parquet",
            size=10,
            blob_id="abc",
        )
