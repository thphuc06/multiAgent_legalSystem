"""Lazy Parquet profiling and immutable source fingerprint gates."""

from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path
from typing import Any

import polars as pl

from legal_poc.errors import DatasetProfileError
from legal_poc.io_utils import canonical_json_hash, utc_now_iso, write_json
from legal_poc.models import SourceConfig
from legal_poc.paths import REPORT_DIR, ensure_output_directories
from legal_poc.sources import source_file_path

REQUIRED_VBPL_COLUMNS = {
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
    "year",
    "issuing_authority",
    "summary",
    "markdown",
    "body_source",
    "text_hash",
    "confidence",
    "structure_json",
    "extracted_json",
}

EXPECTED_VBPL = {
    "column_count": 30,
    "row_count": 158_822,
    "markdown_null": 11_505,
    "markdown_non_null": 147_317,
    "body_source_shell_html": 11_505,
    "unknown_legal_area": 112_784,
    "doc_type_distinct": 28,
    "van_ban_hop_nhat": 1_792,
    "summary_non_null": 0,
    "confidence_non_null": 0,
}

EXPECTED_UTS = {
    "row_count": 306,
    "type_counts": {
        "Hiến pháp": 1,
        "Bộ luật": 6,
        "Luật": 299,
    },
}


def profile_datasets(config: SourceConfig, *, raise_on_failure: bool = True) -> dict[str, Any]:
    ensure_output_directories()
    vbpl = config.sources["vbpl"]
    uts = config.sources["uts_vlc"]
    vbpl_paths = [
        source_file_path(vbpl, file.filename)
        for file in vbpl.files
        if file.filename.startswith("documents-") and file.filename.endswith(".parquet")
    ]
    uts_path = source_file_path(uts, "data/2026-00000-of-00001.parquet")
    missing = [str(path) for path in [*vbpl_paths, uts_path] if not path.is_file()]
    if missing:
        raise DatasetProfileError(f"Missing local source files: {missing}")

    vbpl_profile = _profile_vbpl(vbpl_paths)
    uts_profile = _profile_uts(uts_path)
    errors = [
        *(_compare_expected("vbpl", vbpl_profile["fingerprint"], EXPECTED_VBPL)),
        *(_compare_expected("uts_vlc", uts_profile["fingerprint"], EXPECTED_UTS)),
    ]
    stable_profile = {
        "vbpl": vbpl_profile,
        "uts_vlc": uts_profile,
    }
    report = {
        "schema_version": "1.0",
        "generated_at": utc_now_iso(),
        "status": "PASS" if not errors else "SOURCE_FINGERPRINT_MISMATCH",
        "errors": errors,
        "content_hash": canonical_json_hash(stable_profile),
        **stable_profile,
    }
    write_json(REPORT_DIR / "dataset_profile.json", report)
    if errors and raise_on_failure:
        raise DatasetProfileError("; ".join(errors))
    return report


def _profile_vbpl(paths: list[Path]) -> dict[str, Any]:
    lazy = pl.scan_parquet([str(path) for path in paths])
    schema = lazy.collect_schema()
    columns = schema.names()
    missing_columns = sorted(REQUIRED_VBPL_COLUMNS - set(columns))
    if missing_columns:
        raise DatasetProfileError(f"vbpl missing required columns: {missing_columns}")

    aggregate = (
        lazy.select(
            pl.len().alias("row_count"),
            pl.col("markdown").null_count().alias("markdown_null"),
            pl.col("markdown").is_not_null().sum().alias("markdown_non_null"),
            (pl.col("body_source") == "shell_html").sum().alias("body_source_shell_html"),
            (pl.col("legal_area") == "Chưa phân loại").sum().alias("unknown_legal_area"),
            pl.col("doc_type").n_unique().alias("doc_type_distinct"),
            (pl.col("doc_type") == "van_ban_hop_nhat").sum().alias("van_ban_hop_nhat"),
            pl.col("summary").is_not_null().sum().alias("summary_non_null"),
            pl.col("confidence").is_not_null().sum().alias("confidence_non_null"),
        )
        .collect(engine="streaming")
        .to_dicts()[0]
    )
    null_counts = (
        lazy.select(*(pl.col(column).null_count().alias(column) for column in columns))
        .collect(engine="streaming")
        .to_dicts()[0]
    )
    return {
        "files": [path.name for path in paths],
        "schema": {name: str(dtype) for name, dtype in schema.items()},
        "column_count": len(columns),
        "fingerprint": {
            "column_count": len(columns),
            **{key: int(value) for key, value in aggregate.items()},
        },
        "null_counts": {key: int(value) for key, value in null_counts.items()},
        "value_counts": {
            "legal_area": _value_counts(lazy, "legal_area"),
            "doc_type": _value_counts(lazy, "doc_type"),
            "scope": _value_counts(lazy, "scope"),
            "issuing_authority": _value_counts(lazy, "issuing_authority"),
        },
    }


def _profile_uts(path: Path) -> dict[str, Any]:
    lazy = pl.scan_parquet(str(path))
    schema = lazy.collect_schema()
    columns = schema.names()
    row_count = int(lazy.select(pl.len()).collect(engine="streaming").item())
    type_column = next(
        (
            candidate
            for candidate in ("type", "doc_type", "legal_type", "document_type")
            if candidate in columns
        ),
        None,
    )
    if type_column is None:
        raise DatasetProfileError(
            f"UTS_VLC has no recognized type column; schema columns={columns}"
        )
    raw_counts = _value_counts(lazy, type_column)
    canonical_counts = {
        _canonical_uts_type(str(row["value"])): int(row["count"]) for row in raw_counts
    }
    return {
        "file": path.name,
        "schema": {name: str(dtype) for name, dtype in schema.items()},
        "type_column": type_column,
        "raw_type_counts": raw_counts,
        "fingerprint": {
            "row_count": row_count,
            "type_counts": canonical_counts,
        },
    }


def _value_counts(lazy: pl.LazyFrame, column: str) -> list[dict[str, Any]]:
    frame = (
        lazy.group_by(column)
        .agg(pl.len().alias("count"))
        .sort(["count", column], descending=[True, False], nulls_last=True)
        .collect(engine="streaming")
    )
    return [
        {"value": row[column], "count": int(row["count"])}
        for row in frame.to_dicts()
    ]


def _canonical_uts_type(value: str) -> str:
    normalized = value.strip().casefold().replace("_", " ")
    mapping = {
        "hiến pháp": "Hiến pháp",
        "hien phap": "Hiến pháp",
        "constitution": "Hiến pháp",
        "bộ luật": "Bộ luật",
        "bo luat": "Bộ luật",
        "code": "Bộ luật",
        "luật": "Luật",
        "luat": "Luật",
        "law": "Luật",
    }
    return mapping.get(normalized, value)


def _compare_expected(
    source: str,
    actual: dict[str, Any],
    expected: dict[str, Any],
) -> Iterable[str]:
    for key, expected_value in expected.items():
        actual_value = actual.get(key)
        if actual_value != expected_value:
            yield f"{source}.{key}: expected {expected_value!r}, found {actual_value!r}"
