"""Pinned Hugging Face inventory, download, and provenance manifests."""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any

from huggingface_hub import HfApi, hf_hub_url, snapshot_download

from legal_poc.errors import SourceFingerprintError
from legal_poc.io_utils import (
    canonical_json_hash,
    git_blob_sha1,
    load_json,
    sha256_file,
    utc_now_iso,
    write_json,
)
from legal_poc.models import SourceConfig, SourceFileSpec, SourceSpec
from legal_poc.paths import DATA_CACHE_DIR, MANIFEST_DIR, PROJECT_ROOT, ensure_output_directories


def inventory_remote_sources(config: SourceConfig) -> dict[str, Any]:
    """Validate the immutable remote revision and file metadata without downloading bodies."""

    api = HfApi()
    inventories: dict[str, Any] = {}
    for source_key, source in config.sources.items():
        info = api.dataset_info(
            repo_id=source.repo_id,
            revision=source.revision,
            files_metadata=True,
        )
        resolved_sha = _get(info, "sha")
        if resolved_sha != source.revision:
            raise SourceFingerprintError(
                f"{source_key}: revision resolved to {resolved_sha}, expected {source.revision}"
            )
        remote_files = {
            _get(sibling, "rfilename"): sibling for sibling in _get(info, "siblings", [])
        }
        expected_names = {file.filename for file in source.files}
        missing = sorted(expected_names - set(remote_files))
        if missing:
            raise SourceFingerprintError(f"{source_key}: missing remote files: {missing}")

        file_rows = []
        for expected in source.files:
            remote = remote_files[expected.filename]
            remote_size = _get(remote, "size")
            remote_blob_id = _get(remote, "blob_id") or _get(remote, "blobId")
            remote_lfs = _get(remote, "lfs")
            remote_sha256 = _get(remote_lfs, "sha256") if remote_lfs else None
            _assert_remote_file(source_key, expected, remote_size, remote_blob_id, remote_sha256)
            file_rows.append(
                {
                    "filename": expected.filename,
                    "size": remote_size,
                    "blob_id": remote_blob_id,
                    "sha256": remote_sha256,
                }
            )

        dry_run = snapshot_download(
            repo_id=source.repo_id,
            repo_type=source.repo_type,
            revision=source.revision,
            local_dir=source_local_dir(source),
            allow_patterns=sorted(expected_names),
            token=False,
            dry_run=True,
        )
        dry_names = {_get(item, "filename") for item in dry_run}
        if dry_names != expected_names:
            raise SourceFingerprintError(
                f"{source_key}: dry-run selected {sorted(dry_names)}, "
                f"expected {sorted(expected_names)}"
            )

        inventories[source_key] = {
            "repo_id": source.repo_id,
            "revision": resolved_sha,
            "private": bool(_get(info, "private", False)),
            "gated": bool(_get(info, "gated", False)),
            "file_count": len(file_rows),
            "total_bytes": sum(int(row["size"]) for row in file_rows),
            "files": file_rows,
        }
    return inventories


def acquire_sources(config: SourceConfig) -> dict[str, Any]:
    """Inventory, download the allowlist, verify content, and emit provenance manifests."""

    ensure_output_directories()
    inventory = inventory_remote_sources(config)
    required_bytes = sum(
        file.size for source in config.sources.values() for file in source.files
    )
    disk = shutil.disk_usage(PROJECT_ROOT)
    required_free = max(config.minimum_free_disk_bytes, required_bytes * 2)
    if disk.free < required_free:
        raise SourceFingerprintError(
            f"Need at least {required_free} free bytes before acquisition; found {disk.free}"
        )

    for source in config.sources.values():
        local_dir = source_local_dir(source)
        local_dir.mkdir(parents=True, exist_ok=True)
        snapshot_download(
            repo_id=source.repo_id,
            repo_type=source.repo_type,
            revision=source.revision,
            local_dir=local_dir,
            allow_patterns=sorted(file.filename for file in source.files),
            token=False,
            max_workers=4,
        )

    return verify_local_sources(config, remote_inventory=inventory)


def verify_local_sources(
    config: SourceConfig,
    *,
    remote_inventory: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Verify the local cache without requiring network access."""

    ensure_output_directories()
    retrieved_at = utc_now_iso()
    source_rows: dict[str, Any] = {}
    for source_key, source in config.sources.items():
        local_dir = source_local_dir(source)
        file_rows = []
        for expected in source.files:
            path = local_dir / expected.filename
            if not path.is_file():
                raise SourceFingerprintError(f"{source_key}: missing local file {path}")
            actual_size = path.stat().st_size
            if actual_size != expected.size:
                raise SourceFingerprintError(
                    f"{source_key}/{expected.filename}: size {actual_size}, "
                    f"expected {expected.size}"
                )
            actual_sha256 = sha256_file(path)
            if expected.sha256 and actual_sha256 != expected.sha256:
                raise SourceFingerprintError(
                    f"{source_key}/{expected.filename}: SHA-256 mismatch"
                )
            actual_git_blob = git_blob_sha1(path) if expected.git_blob_id else None
            if expected.git_blob_id and actual_git_blob != expected.git_blob_id:
                raise SourceFingerprintError(
                    f"{source_key}/{expected.filename}: Git blob mismatch"
                )
            file_rows.append(
                {
                    "filename": expected.filename,
                    "relative_path": path.relative_to(PROJECT_ROOT).as_posix(),
                    "size": actual_size,
                    "sha256": actual_sha256,
                    "git_blob_id": actual_git_blob,
                    "expected_blob_id": expected.blob_id,
                    "source_url": hf_hub_url(
                        repo_id=source.repo_id,
                        filename=expected.filename,
                        repo_type=source.repo_type,
                        revision=source.revision,
                    ),
                }
            )
        source_rows[source_key] = {
            "repo_id": source.repo_id,
            "revision": source.revision,
            "declared_license": source.declared_license,
            "local_subdir": source.local_subdir,
            "file_count": len(file_rows),
            "total_bytes": sum(row["size"] for row in file_rows),
            "files": file_rows,
        }

    content_hash = canonical_json_hash(source_rows)
    manifest_path = MANIFEST_DIR / "source_manifest.json"
    previous_manifest = (
        load_json(manifest_path) if manifest_path.is_file() else None
    )
    if (
        remote_inventory is None
        and isinstance(previous_manifest, dict)
        and previous_manifest.get("content_hash") == content_hash
    ):
        retrieved_at = previous_manifest.get("retrieved_at", retrieved_at)
        remote_inventory = previous_manifest.get("remote_inventory")

    manifest = {
        "schema_version": "1.0",
        "retrieved_at": retrieved_at,
        "status": "VERIFIED",
        "content_hash": content_hash,
        "remote_inventory": remote_inventory,
        "sources": source_rows,
    }
    license_manifest = {
        "schema_version": "1.0",
        "generated_at": retrieved_at,
        "sources": {
            key: {
                "repo_id": source.repo_id,
                "revision": source.revision,
                "declared_distribution_license": source.declared_license,
                "underlying_terms_review_status": "not_reviewed",
                "output_license": None,
            }
            for key, source in config.sources.items()
        },
        "publication_allowed": False,
        "note": "Local PoC only until risk-compliance.md reviews underlying source terms.",
    }
    write_json(manifest_path, manifest)
    write_json(MANIFEST_DIR / "license_manifest.json", license_manifest)
    return manifest


def source_local_dir(source: SourceSpec) -> Path:
    return DATA_CACHE_DIR / Path(source.local_subdir)


def source_file_path(source: SourceSpec, filename: str) -> Path:
    return source_local_dir(source) / filename


def _assert_remote_file(
    source_key: str,
    expected: SourceFileSpec,
    remote_size: int | None,
    remote_blob_id: str | None,
    remote_sha256: str | None,
) -> None:
    if remote_size != expected.size:
        raise SourceFingerprintError(
            f"{source_key}/{expected.filename}: remote size {remote_size}, "
            f"expected {expected.size}"
        )
    if remote_blob_id != expected.blob_id:
        raise SourceFingerprintError(
            f"{source_key}/{expected.filename}: remote blob {remote_blob_id}, "
            f"expected {expected.blob_id}"
        )
    if expected.sha256 and remote_sha256 != expected.sha256:
        raise SourceFingerprintError(
            f"{source_key}/{expected.filename}: remote LFS SHA-256 mismatch"
        )


def _get(value: Any, name: str, default: Any = None) -> Any:
    if isinstance(value, dict):
        return value.get(name, default)
    return getattr(value, name, default)
