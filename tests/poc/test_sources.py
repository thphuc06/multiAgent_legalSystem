from __future__ import annotations

import hashlib
from pathlib import Path
from types import SimpleNamespace

import pytest
from legal_poc import sources
from legal_poc.errors import SourceFingerprintError
from legal_poc.models import SourceConfig

REVISION = "1" * 40


def _config(payload: bytes = b"pinned") -> SourceConfig:
    return SourceConfig.model_validate(
        {
            "schema_version": "1.0",
            "minimum_free_disk_bytes": 1,
            "sources": {
                "fixture": {
                    "repo_id": "owner/dataset",
                    "revision": REVISION,
                    "declared_license": "test-only",
                    "local_subdir": "fixture/revision",
                    "files": [
                        {
                            "filename": "documents-00000-of-00001.parquet",
                            "size": len(payload),
                            "sha256": hashlib.sha256(payload).hexdigest(),
                            "blob_id": "a" * 40,
                        }
                    ],
                }
            },
        }
    )


def _remote_info(*, revision: str = REVISION, filename: str = "documents-00000-of-00001.parquet"):
    return SimpleNamespace(
        sha=revision,
        private=False,
        gated=False,
        siblings=[
            SimpleNamespace(
                rfilename=filename,
                size=6,
                blob_id="a" * 40,
                lfs=SimpleNamespace(
                    sha256=hashlib.sha256(b"pinned").hexdigest(),
                ),
            )
        ],
    )


def test_inventory_uses_exact_revision_and_allowlist(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: dict[str, object] = {}

    class FakeApi:
        def dataset_info(self, **kwargs):
            calls["dataset_info"] = kwargs
            return _remote_info()

    def fake_snapshot_download(**kwargs):
        calls["snapshot_download"] = kwargs
        return [SimpleNamespace(filename="documents-00000-of-00001.parquet")]

    monkeypatch.setattr(sources, "HfApi", FakeApi)
    monkeypatch.setattr(sources, "snapshot_download", fake_snapshot_download)

    inventory = sources.inventory_remote_sources(_config())

    assert inventory["fixture"]["file_count"] == 1
    assert calls["dataset_info"]["revision"] == REVISION
    assert calls["snapshot_download"]["allow_patterns"] == [
        "documents-00000-of-00001.parquet"
    ]
    assert calls["snapshot_download"]["dry_run"] is True


@pytest.mark.parametrize(
    ("revision", "filename"),
    [
        ("2" * 40, "documents-00000-of-00001.parquet"),
        (REVISION, "embeddings-00000-of-00001.parquet"),
    ],
)
def test_inventory_rejects_wrong_revision_or_file(
    monkeypatch: pytest.MonkeyPatch,
    revision: str,
    filename: str,
) -> None:
    class FakeApi:
        def dataset_info(self, **kwargs):
            return _remote_info(revision=revision, filename=filename)

    monkeypatch.setattr(sources, "HfApi", FakeApi)

    with pytest.raises(SourceFingerprintError):
        sources.inventory_remote_sources(_config())


def test_offline_verification_is_idempotent_and_hashes_content(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    payload = b"pinned"
    config = _config(payload)
    local = tmp_path / "cache"
    source_dir = local / "fixture" / "revision"
    source_dir.mkdir(parents=True)
    (source_dir / "documents-00000-of-00001.parquet").write_bytes(payload)

    monkeypatch.setattr(sources, "DATA_CACHE_DIR", local)
    monkeypatch.setattr(sources, "MANIFEST_DIR", tmp_path / "manifests")
    monkeypatch.setattr(sources, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(sources, "ensure_output_directories", lambda: None)

    remote_inventory = {"fixture": {"revision": REVISION, "file_count": 1}}
    first = sources.verify_local_sources(
        config,
        remote_inventory=remote_inventory,
    )
    second = sources.verify_local_sources(config)

    assert first["content_hash"] == second["content_hash"]
    assert first["sources"] == second["sources"]
    assert second["remote_inventory"] == remote_inventory
    assert second["retrieved_at"] == first["retrieved_at"]


def test_offline_verification_rejects_hash_mismatch(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    config = _config()
    local = tmp_path / "cache"
    source_dir = local / "fixture" / "revision"
    source_dir.mkdir(parents=True)
    (source_dir / "documents-00000-of-00001.parquet").write_bytes(b"broken")

    monkeypatch.setattr(sources, "DATA_CACHE_DIR", local)
    monkeypatch.setattr(sources, "MANIFEST_DIR", tmp_path / "manifests")
    monkeypatch.setattr(sources, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(sources, "ensure_output_directories", lambda: None)

    with pytest.raises(SourceFingerprintError):
        sources.verify_local_sources(config)


def test_offline_verification_rejects_missing_shard(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    monkeypatch.setattr(sources, "DATA_CACHE_DIR", tmp_path / "cache")
    monkeypatch.setattr(sources, "MANIFEST_DIR", tmp_path / "manifests")
    monkeypatch.setattr(sources, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(sources, "ensure_output_directories", lambda: None)

    with pytest.raises(SourceFingerprintError, match="missing local file"):
        sources.verify_local_sources(_config())
