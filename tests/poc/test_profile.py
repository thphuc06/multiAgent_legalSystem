from __future__ import annotations

from pathlib import Path

import polars as pl
import pytest
from legal_poc.errors import DatasetProfileError
from legal_poc.profile import _canonical_uts_type, _compare_expected, _profile_vbpl


def test_profile_mismatch_is_explicit() -> None:
    errors = list(
        _compare_expected(
            "vbpl",
            {"row_count": 10, "markdown_null": 1},
            {"row_count": 11, "markdown_null": 1},
        )
    )

    assert errors == ["vbpl.row_count: expected 11, found 10"]


def test_uts_type_normalization() -> None:
    assert _canonical_uts_type("hien_phap") == "Hiến pháp"
    assert _canonical_uts_type("Bộ luật") == "Bộ luật"
    assert _canonical_uts_type("luat") == "Luật"
    assert _canonical_uts_type("constitution") == "Hiến pháp"
    assert _canonical_uts_type("code") == "Bộ luật"
    assert _canonical_uts_type("law") == "Luật"


def test_profile_rejects_schema_drift(tmp_path: Path) -> None:
    path = tmp_path / "drift.parquet"
    pl.DataFrame({"doc_name": ["only-one-column"]}).write_parquet(path)

    with pytest.raises(DatasetProfileError, match="missing required columns"):
        _profile_vbpl([path])
