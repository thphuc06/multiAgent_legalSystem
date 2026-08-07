"""Pinned local embeddings and exact retrieval for Phase 5."""

from __future__ import annotations

import hashlib
import importlib.metadata
import json
import math
import os
import platform
import random
import re
import shutil
import subprocess
import sys
import time
import unicodedata
from collections import Counter
from collections.abc import Sequence
from datetime import date
from pathlib import Path
from typing import Any, Literal, Protocol

import numpy as np

from legal_poc.errors import EmbeddingBuildError, EmbeddingValidationError
from legal_poc.io_utils import canonical_json_hash, sha256_file, utc_now_iso
from legal_poc.lexical import LEXICAL_RRF_WEIGHT, bm25_rank, reciprocal_rank_fusion
from legal_poc.models import (
    DomainTaxonomy,
    EmbeddingCandidateConfig,
    EmbeddingConfig,
    RetrievalQuery,
    RetrievalQuerySet,
)
from legal_poc.paths import (
    BUILD_POC_DIR,
    DOMAIN_TAGGING_GOLD_MANIFEST_PATH,
    DOMAIN_TAGGING_GOLD_PATH,
    DOMAIN_TAGGING_PATH,
    DOMAIN_TAXONOMY_PATH,
    EMBEDDING_CONFIG_PATH,
    EMBEDDING_DIR,
    EMBEDDING_MODEL_CACHE_ROOT,
    MANIFEST_DIR,
    REPORT_DIR,
    RETRIEVAL_GOLD_MANIFEST_PATH,
    RETRIEVAL_GOLD_PATH,
    TAGGING_DIR,
    TEMPORAL_DIR,
    TOKEN_BOUNDARY_GOLD_PATH,
    ensure_output_directories,
)
from legal_poc.retrieval import load_owner_raw_text

RuntimeName = Literal["baseline", "latest"]
RunSlot = Literal["primary", "repeat"]
DeviceName = Literal["cpu", "cuda"]


class TokenizerLike(Protocol):
    is_fast: bool

    def __call__(self, text: str, **kwargs: object) -> dict[str, Any]: ...

    def num_special_tokens_to_add(self, pair: bool = False) -> int: ...


class ModelLike(Protocol):
    tokenizer: TokenizerLike

    def encode(self, sentences: Sequence[str], **kwargs: object) -> np.ndarray: ...


def strict_json_dumps(value: Any, *, indent: int | None = None) -> str:
    separators = (",", ":") if indent is None else None
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=separators,
        indent=indent,
        allow_nan=False,
    )


def write_strict_json(path: Path, value: Any) -> None:
    payload = strict_json_dumps(value, indent=2) + "\n"
    _atomic_write(path, payload)


def write_strict_jsonl(path: Path, rows: Sequence[dict[str, Any]]) -> None:
    payload = "".join(strict_json_dumps(row) + "\n" for row in rows)
    _atomic_write(path, payload)


def _atomic_write(path: Path, payload: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(payload, encoding="utf-8", newline="\n")
    os.replace(temporary, path)


def normalize_embedding_text(text: str, config: EmbeddingConfig) -> str:
    if not isinstance(text, str) or not text:
        raise EmbeddingBuildError("Embedding input must be non-empty text")
    normalized = unicodedata.normalize(config.text.unicode_normalization, text)
    normalized = normalized.replace("\r\n", "\n").replace("\r", "\n")
    if config.text.lowercase or config.text.include_metadata:
        raise EmbeddingBuildError("Embedding text policy drifted from bare source text")
    if config.model.query_prefix or config.model.document_prefix:
        raise EmbeddingBuildError("Embedding inputs must not use prefixes")
    return normalized


def token_count(tokenizer: TokenizerLike, text: str) -> int:
    encoded = tokenizer(
        text,
        add_special_tokens=True,
        truncation=False,
        return_attention_mask=False,
    )
    return len(encoded["input_ids"])


def assert_direct_encode_safe(
    tokenizer: TokenizerLike,
    text: str,
    config: EmbeddingConfig,
) -> int:
    count = token_count(tokenizer, text)
    if count > config.model.max_seq_length:
        raise EmbeddingBuildError(
            f"Direct encode input has {count} tokens; maximum is {config.model.max_seq_length}"
        )
    return count


def build_windows(
    text: str,
    tokenizer: TokenizerLike,
    config: EmbeddingConfig,
) -> list[dict[str, Any]]:
    normalized = normalize_embedding_text(text, config)
    if not getattr(tokenizer, "is_fast", False):
        raise EmbeddingBuildError("A fast tokenizer is required for stable source offsets")
    special_tokens = tokenizer.num_special_tokens_to_add(pair=False)
    content_limit = config.model.max_seq_length - special_tokens
    if content_limit <= 0:
        raise EmbeddingBuildError("Tokenizer special-token count leaves no content budget")
    encoded = tokenizer(
        normalized,
        add_special_tokens=False,
        truncation=False,
        return_attention_mask=False,
        return_offsets_mapping=True,
        verbose=False,
    )
    token_ids = list(encoded["input_ids"])
    offsets = [tuple(pair) for pair in encoded["offset_mapping"]]
    if not token_ids or len(token_ids) != len(offsets):
        raise EmbeddingBuildError("Tokenizer did not return aligned content offsets")
    if len(token_ids) <= content_limit:
        count = assert_direct_encode_safe(tokenizer, normalized, config)
        return [
            _window_record(
                index=0,
                start=0,
                end=len(normalized),
                token_start=0,
                token_end=len(token_ids),
                token_count_value=count,
                text=normalized,
            )
        ]

    preferred_boundaries = _preferred_boundaries(normalized)
    windows: list[dict[str, Any]] = []
    start_token = 0
    while start_token < len(token_ids):
        maximum_end = min(start_token + content_limit, len(token_ids))
        end_token = _preferred_token_end(
            offsets,
            preferred_boundaries,
            start_token=start_token,
            maximum_end=maximum_end,
            content_limit=content_limit,
        )
        if end_token <= start_token:
            end_token = maximum_end
        start_char = 0 if start_token == 0 else int(offsets[start_token][0])
        end_char = len(normalized) if end_token == len(token_ids) else int(offsets[end_token][0])
        if end_char <= start_char:
            end_char = int(offsets[end_token - 1][1])
        window_text = normalized[start_char:end_char]
        count = token_count(tokenizer, window_text)
        while count > config.model.max_seq_length and end_token > start_token + 1:
            end_token -= 1
            end_char = (
                len(normalized) if end_token == len(token_ids) else int(offsets[end_token][0])
            )
            window_text = normalized[start_char:end_char]
            count = token_count(tokenizer, window_text)
        if count > config.model.max_seq_length:
            raise EmbeddingBuildError("Unable to construct a tokenizer-safe window")
        windows.append(
            _window_record(
                index=len(windows),
                start=start_char,
                end=end_char,
                token_start=start_token,
                token_end=end_token,
                token_count_value=count,
                text=window_text,
            )
        )
        if end_token == len(token_ids):
            break
        next_start = max(0, end_token - config.windowing.overlap_tokens)
        if next_start <= start_token:
            next_start = start_token + 1
        start_token = next_start

    _validate_window_coverage(normalized, windows, config)
    return windows


def _window_record(
    *,
    index: int,
    start: int,
    end: int,
    token_start: int,
    token_end: int,
    token_count_value: int,
    text: str,
) -> dict[str, Any]:
    return {
        "window_index": index,
        "char_start": start,
        "char_end": end,
        "content_token_start": token_start,
        "content_token_end": token_end,
        "token_count": token_count_value,
        "text_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
        "_text": text,
    }


def _preferred_boundaries(text: str) -> list[int]:
    boundaries = {len(text)}
    for match in re.finditer(r"\n[ \t]*\n", text):
        boundaries.add(match.end())
    for match in re.finditer(r"(?<=[.!?;:])(?:[ \t]+|\n+)", text):
        boundaries.add(match.end())
    for match in re.finditer(r"\n+", text):
        boundaries.add(match.end())
    return sorted(boundaries)


def _preferred_token_end(
    offsets: list[tuple[int, int]],
    boundaries: list[int],
    *,
    start_token: int,
    maximum_end: int,
    content_limit: int,
) -> int:
    if maximum_end == len(offsets):
        return maximum_end
    minimum_tokens = max(1, content_limit // 2)
    minimum_char = int(offsets[min(start_token + minimum_tokens, maximum_end) - 1][1])
    maximum_char = int(offsets[maximum_end - 1][1])
    candidates = [boundary for boundary in boundaries if minimum_char <= boundary <= maximum_char]
    if not candidates:
        return maximum_end
    boundary = candidates[-1]
    end_token = start_token
    while end_token < maximum_end and int(offsets[end_token][1]) <= boundary:
        end_token += 1
    return end_token or maximum_end


def _validate_window_coverage(
    text: str,
    windows: list[dict[str, Any]],
    config: EmbeddingConfig,
) -> None:
    if not windows or windows[0]["char_start"] != 0:
        raise EmbeddingBuildError("Embedding windows do not start at source offset zero")
    if windows[-1]["char_end"] != len(text):
        raise EmbeddingBuildError("Embedding windows do not reach the end of source text")
    previous_end = 0
    previous_token_end = 0
    for index, window in enumerate(windows):
        if window["char_start"] > previous_end:
            raise EmbeddingBuildError("Embedding windows contain a source-offset gap")
        if window["char_end"] <= window["char_start"]:
            raise EmbeddingBuildError("Embedding window has a non-positive source span")
        if window["token_count"] > config.model.max_seq_length:
            raise EmbeddingBuildError("Embedding window exceeds the tokenizer limit")
        if index and window["content_token_start"] >= previous_token_end:
            raise EmbeddingBuildError("Long-text windows do not retain token overlap")
        previous_end = max(previous_end, int(window["char_end"]))
        previous_token_end = int(window["content_token_end"])


def canonicalize_vector(
    vector: Any,
    config: EmbeddingConfig,
    *,
    normalize: bool,
) -> np.ndarray:
    value = np.asarray(vector, dtype=np.float32)
    if value.shape != (config.model.expected_dimension,):
        raise EmbeddingBuildError(
            f"Embedding shape must be ({config.model.expected_dimension},), found {value.shape}"
        )
    if not np.isfinite(value).all():
        raise EmbeddingBuildError("Embedding contains NaN or Infinity")
    norm = float(np.linalg.norm(value))
    if norm == 0:
        raise EmbeddingBuildError("Embedding has zero norm")
    if normalize:
        value = np.asarray(value / np.float32(norm), dtype=np.float32)
        norm = float(np.linalg.norm(value))
    if not config.thresholds.norm_min <= norm <= config.thresholds.norm_max:
        raise EmbeddingBuildError(f"Embedding norm {norm:.8f} is outside the contract")
    return value


def pool_window_vectors(vectors: Any, config: EmbeddingConfig) -> np.ndarray:
    value = np.asarray(vectors, dtype=np.float32)
    if value.ndim != 2 or value.shape[1] != config.model.expected_dimension:
        raise EmbeddingBuildError("Window embedding matrix has the wrong shape")
    normalized = np.stack(
        [canonicalize_vector(row, config, normalize=True) for row in value],
        axis=0,
    )
    return canonicalize_vector(normalized.mean(axis=0), config, normalize=True)


def validate_float32_json_roundtrip(vector: np.ndarray, config: EmbeddingConfig) -> None:
    payload = strict_json_dumps(vector.tolist())
    restored = np.asarray(json.loads(payload), dtype=np.float32)
    if restored.shape != (config.model.expected_dimension,):
        raise EmbeddingBuildError("JSON vector roundtrip changed embedding dimension")
    if not np.array_equal(restored, vector):
        raise EmbeddingBuildError("JSON vector roundtrip changed float32 values")


def runtime_packages(
    config: EmbeddingConfig,
    runtime: RuntimeName,
) -> dict[str, str]:
    raw = getattr(config.runtimes, runtime)
    return {
        "sentence-transformers": raw.sentence_transformers,
        "transformers": raw.transformers,
        "torch": raw.torch,
        "numpy": raw.numpy,
        "psutil": raw.psutil,
    }


def inspect_runtime(config: EmbeddingConfig, runtime: RuntimeName) -> dict[str, Any]:
    errors: list[str] = []
    expected_packages = runtime_packages(config, runtime)
    actual_packages: dict[str, str | None] = {}
    for package, expected in expected_packages.items():
        try:
            actual = importlib.metadata.version(package)
        except importlib.metadata.PackageNotFoundError:
            actual = None
        actual_packages[package] = actual
        comparable = actual.split("+", 1)[0] if package == "torch" and actual else actual
        if comparable != expected:
            errors.append(f"{package} must be {expected}; found {actual or 'missing'}")
    if platform.python_version() != config.runtimes.python:
        errors.append(f"Python must be {config.runtimes.python}; found {platform.python_version()}")
    manifest = {
        "schema_version": "1.0",
        "runtime": runtime,
        "python": platform.python_version(),
        "executable": sys.executable,
        "platform": platform.platform(),
        "packages": actual_packages,
        "expected_packages": expected_packages,
        "errors": errors,
        "status": "PASS" if not errors else "FAIL",
    }
    if errors:
        raise EmbeddingBuildError("; ".join(errors))
    return manifest


def model_cache_path(config: EmbeddingConfig) -> Path:
    model_cache_key = config.model.canonical_id.replace("/", "--")
    project_cache_path = (
        EMBEDDING_MODEL_CACHE_ROOT / model_cache_key / config.model.revision
    )
    if project_cache_path.is_dir():
        return project_cache_path
    try:
        from huggingface_hub import snapshot_download

        return Path(
            snapshot_download(
                repo_id=config.model.canonical_id,
                revision=config.model.revision,
                local_files_only=True,
            )
        )
    except Exception:
        return project_cache_path


def acquire_model_snapshot(
    config: EmbeddingConfig,
    *,
    online: bool,
) -> dict[str, Any]:
    ensure_output_directories()
    cache_path = model_cache_path(config)
    manifest_path = MANIFEST_DIR / "model_manifest.json"
    prior: dict[str, Any] | None = None
    if online:
        try:
            from huggingface_hub import HfApi, snapshot_download
        except ImportError as error:
            raise EmbeddingBuildError("huggingface-hub is required for acquisition") from error
        api = HfApi()
        info = api.model_info(
            config.model.canonical_id,
            revision=config.model.revision,
            files_metadata=True,
        )
        if info.sha != config.model.revision:
            raise EmbeddingBuildError("Resolved model commit differs from the pinned revision")
        cache_path = Path(
            snapshot_download(
            repo_id=config.model.canonical_id,
            revision=config.model.revision,
            )
        )
        remote_files = {
            sibling.rfilename: {
                "blob_id": getattr(sibling, "blob_id", None),
                "size": getattr(sibling, "size", None),
                "lfs_sha256": _lfs_value(getattr(sibling, "lfs", None), "sha256"),
                "lfs_size": _lfs_value(getattr(sibling, "lfs", None), "size"),
            }
            for sibling in info.siblings
        }
    else:
        if not manifest_path.exists():
            raise EmbeddingBuildError("Offline model manifest is missing")
        prior = json.loads(manifest_path.read_text(encoding="utf-8"))
        if prior.get("canonical_id") != config.model.canonical_id:
            raise EmbeddingBuildError("Offline model manifest has a different model ID")
        if prior.get("revision") != config.model.revision:
            raise EmbeddingBuildError("Offline model manifest has a different revision")
        if prior.get("trust_remote_code") is not config.model.trust_remote_code:
            raise EmbeddingBuildError("Offline model manifest changed trust_remote_code")
        remote_files = {
            row["filename"]: {
                "blob_id": row.get("blob_id"),
                "size": row.get("remote_size"),
                "lfs_sha256": row.get("lfs_sha256"),
                "lfs_size": row.get("lfs_size"),
            }
            for row in prior.get("files", [])
        }
    if not remote_files:
        raise EmbeddingBuildError("Pinned model file inventory is empty")

    files: list[dict[str, Any]] = []
    for filename, remote in sorted(remote_files.items()):
        path = cache_path / filename
        if not path.is_file():
            raise EmbeddingBuildError(f"Pinned model file is missing: {filename}")
        actual_size = path.stat().st_size
        if remote.get("size") is not None and actual_size != remote["size"]:
            raise EmbeddingBuildError(f"Pinned model file size mismatch: {filename}")
        digest = sha256_file(path)
        lfs_sha = remote.get("lfs_sha256")
        if lfs_sha and digest != lfs_sha:
            raise EmbeddingBuildError(f"Pinned model LFS SHA-256 mismatch: {filename}")
        files.append(
            {
                "filename": filename,
                "size": actual_size,
                "sha256": digest,
                "remote_size": remote.get("size"),
                "blob_id": remote.get("blob_id"),
                "lfs_sha256": lfs_sha,
                "lfs_size": remote.get("lfs_size"),
            }
        )
    content_hash = canonical_json_hash(
        [{key: value for key, value in row.items() if key != "remote_size"} for row in files]
    )
    if prior is not None:
        prior_files = prior.get("files")
        if not isinstance(prior_files, list) or len(prior_files) != len(files):
            raise EmbeddingBuildError("Offline model file inventory differs from its manifest")
        if prior.get("content_hash") != content_hash:
            raise EmbeddingBuildError("Offline model snapshot differs from its manifest")
        return prior
    manifest = {
        "schema_version": "1.0",
        "generated_at": utc_now_iso(),
        "canonical_id": config.model.canonical_id,
        "legacy_requested_id": config.model.legacy_requested_id,
        "revision": config.model.revision,
        "cache_path": str(cache_path),
        "trust_remote_code": config.model.trust_remote_code,
        "declared_license": config.model.declared_license,
        "files": files,
        "content_hash": content_hash,
        "online_acquisition": online,
    }
    write_strict_json(manifest_path, manifest)
    return manifest


def _lfs_value(value: object, key: str) -> object | None:
    if value is None:
        return None
    if isinstance(value, dict):
        return value.get(key)
    return getattr(value, key, None)


def configure_determinism(config: EmbeddingConfig, device: DeviceName) -> Any:
    try:
        import torch
    except ImportError as error:
        raise EmbeddingBuildError("PyTorch is required for embedding") from error
    random.seed(config.seed)
    np.random.seed(config.seed)
    torch.manual_seed(config.seed)
    torch.set_num_threads(config.runtimes.cpu_threads)
    torch.use_deterministic_algorithms(True)
    if hasattr(torch.backends, "cuda"):
        torch.backends.cuda.matmul.allow_tf32 = False
    if hasattr(torch.backends, "cudnn"):
        torch.backends.cudnn.allow_tf32 = False
        torch.backends.cudnn.benchmark = False
        torch.backends.cudnn.deterministic = True
    if device == "cuda":
        if not torch.cuda.is_available():
            raise EmbeddingBuildError("CUDA was requested but is unavailable")
        torch.cuda.manual_seed_all(config.seed)
    return torch


def load_embedding_model(
    config: EmbeddingConfig,
    *,
    device: DeviceName,
) -> tuple[ModelLike, dict[str, Any]]:
    torch = configure_determinism(config, device)
    try:
        from sentence_transformers import SentenceTransformer
    except ImportError as error:
        raise EmbeddingBuildError("sentence-transformers is required for embedding") from error
    cache_path = model_cache_path(config)
    if not cache_path.is_dir():
        raise EmbeddingBuildError("Pinned model snapshot is not available locally")
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["TRANSFORMERS_OFFLINE"] = "1"
    model = SentenceTransformer(
        str(cache_path),
        device=device,
        trust_remote_code=config.model.trust_remote_code,
        truncate_dim=config.model.truncate_dim,
    )
    model.eval()
    get_dimension = getattr(model, "get_embedding_dimension", None)
    dimension = (
        get_dimension()
        if callable(get_dimension)
        else model.get_sentence_embedding_dimension()
    )
    native_max_length = int(model.max_seq_length)
    expected_native_max_length = (
        config.model.native_max_seq_length or config.model.max_seq_length
    )
    if native_max_length == expected_native_max_length:
        model.max_seq_length = config.model.max_seq_length
    max_length = int(model.max_seq_length)
    truncate_dim = getattr(model, "truncate_dim", None)
    prompts = getattr(model, "prompts", {})
    default_prompt = getattr(model, "default_prompt_name", None)
    non_empty_prompts = {key: value for key, value in prompts.items() if value}
    auto_model_config = model[0].auto_model.config
    architectures = list(getattr(auto_model_config, "architectures", []) or [])
    dtype = str(getattr(auto_model_config, "torch_dtype", "")).replace("torch.", "")
    errors = []
    if dimension != config.model.expected_dimension:
        errors.append(f"dimension={dimension}")
    if native_max_length != expected_native_max_length:
        errors.append(f"native_max_seq_length={native_max_length}")
    if max_length != config.model.max_seq_length:
        errors.append(f"effective_max_seq_length={max_length}")
    if truncate_dim is not None:
        errors.append(f"truncate_dim={truncate_dim}")
    if non_empty_prompts or default_prompt is not None:
        errors.append("effective prompt configuration is not empty")
    if config.model.expected_architecture not in architectures:
        errors.append(f"architectures={architectures}")
    if dtype and dtype != config.model.expected_torch_dtype:
        errors.append(f"torch_dtype={dtype}")
    if not getattr(model.tokenizer, "is_fast", False):
        errors.append("tokenizer is not fast")
    if errors:
        raise EmbeddingBuildError("Model contract drift: " + "; ".join(errors))
    manifest = {
        "dimension": dimension,
        "native_max_seq_length": native_max_length,
        "max_seq_length": max_length,
        "truncate_dim": truncate_dim,
        "prompts": prompts,
        "effective_prefixes_empty": not non_empty_prompts,
        "default_prompt_name": default_prompt,
        "architectures": architectures,
        "torch_dtype": dtype,
        "tokenizer_class": type(model.tokenizer).__name__,
        "tokenizer_is_fast": bool(model.tokenizer.is_fast),
        "device": device,
        "torch_version": torch.__version__,
        "torch_cuda_version": torch.version.cuda,
    }
    return model, manifest


def create_token_boundary_fixture(
    tokenizer: TokenizerLike,
    config: EmbeddingConfig,
) -> dict[str, Any]:
    token = " pháp"
    fixtures = []
    for expected in (511, 512, 513):
        text = ""
        while token_count(tokenizer, text) < expected:
            text += token
        while token_count(tokenizer, text) > expected:
            text = text[: -len(token)]
        actual = token_count(tokenizer, text)
        if actual != expected:
            raise EmbeddingBuildError(f"Could not create the {expected}-token fixture")
        encoded = tokenizer(
            text,
            add_special_tokens=True,
            truncation=False,
            return_attention_mask=False,
        )
        fixtures.append(
            {
                "expected_token_count": expected,
                "text": text,
                "text_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
                "token_ids": list(encoded["input_ids"]),
                "direct_encode_allowed": expected <= config.model.max_seq_length,
            }
        )
    payload = {
        "schema_version": "1.0",
        "model_id": config.model.canonical_id,
        "model_revision": config.model.revision,
        "tokenizer_class": type(tokenizer).__name__,
        "fixtures": fixtures,
    }
    return payload


def validate_token_boundary_fixture(
    tokenizer: TokenizerLike,
    config: EmbeddingConfig,
    fixture: dict[str, Any],
) -> None:
    if fixture.get("model_revision") != config.model.revision:
        raise EmbeddingBuildError("Token fixture uses a stale model revision")
    for row in fixture.get("fixtures", []):
        actual = token_count(tokenizer, row["text"])
        if actual != row["expected_token_count"]:
            raise EmbeddingBuildError("Tokenizer boundary fixture drifted")
        if (
            list(
                tokenizer(
                    row["text"],
                    add_special_tokens=True,
                    truncation=False,
                    return_attention_mask=False,
                )["input_ids"]
            )
            != row["token_ids"]
        ):
            raise EmbeddingBuildError("Tokenizer IDs differ from the frozen fixture")
        allowed = actual <= config.model.max_seq_length
        if allowed != row["direct_encode_allowed"]:
            raise EmbeddingBuildError("Tokenizer boundary allow/deny decision drifted")


def load_phase5_inputs(
    config: EmbeddingConfig,
    taxonomy: DomainTaxonomy,
    gold: RetrievalQuerySet,
) -> dict[str, Any]:
    run = _read_object(TEMPORAL_DIR / "temporal_run.json")
    if run.get("deterministic_output_hash") != config.input_contract.phase3_hash:
        raise EmbeddingBuildError("Phase 3 hash differs from the embedding input contract")
    if run.get("status") != "TECHNICAL_PASS":
        raise EmbeddingBuildError("Phase 3 is not TECHNICAL_PASS")
    tagging_run = _read_object(TAGGING_DIR / "domain_tagging_run.json")
    if tagging_run.get("phase3_hash") != config.input_contract.phase3_hash:
        raise EmbeddingBuildError("Phase 4 was built from a different Phase 3 graph")
    if tagging_run.get("status") != "TECHNICAL_PASS":
        raise EmbeddingBuildError("Phase 4 is not TECHNICAL_PASS")
    versions = _read_jsonl(TEMPORAL_DIR / "nodes.versions.jsonl")
    nodes = _read_jsonl(TEMPORAL_DIR / "nodes.temporal.jsonl")
    edges = _read_jsonl(TEMPORAL_DIR / "edges.temporal.jsonl")
    tags = _read_jsonl(TAGGING_DIR / "domain_tags.jsonl")
    if not versions or not nodes or not tags:
        raise EmbeddingBuildError("Phase 3/4 inputs are incomplete")
    version_by_id = _unique_rows(versions, "id", "PhienBan")
    tag_by_id = _unique_rows(tags, "node_id", "domain tag")
    if set(version_by_id) != set(tag_by_id):
        raise EmbeddingBuildError("Phase 4 tags do not cover PhienBan one-to-one")
    allowed = set(taxonomy.label_ids)
    for row in tags:
        labels = row.get("labels")
        if not isinstance(labels, list) or not labels or set(labels) - allowed:
            raise EmbeddingBuildError(f"Invalid Phase 4 labels: {row.get('node_id')}")
    _validate_retrieval_gold(gold, version_by_id, allowed, config)
    input_manifest = {
        "schema_version": "1.0",
        "phase3_hash": config.input_contract.phase3_hash,
        "phase4_hash": tagging_run.get("deterministic_output_hash"),
        "input_sha256": {
            "temporal_nodes": sha256_file(TEMPORAL_DIR / "nodes.temporal.jsonl"),
            "versions": sha256_file(TEMPORAL_DIR / "nodes.versions.jsonl"),
            "temporal_edges": sha256_file(TEMPORAL_DIR / "edges.temporal.jsonl"),
            "domain_tags": sha256_file(TAGGING_DIR / "domain_tags.jsonl"),
            "domain_tagging_gold_manifest": sha256_file(DOMAIN_TAGGING_GOLD_MANIFEST_PATH),
            "domain_tagging_gold": sha256_file(DOMAIN_TAGGING_GOLD_PATH),
            "domain_tagging_config": sha256_file(DOMAIN_TAGGING_PATH),
            "domain_taxonomy": sha256_file(DOMAIN_TAXONOMY_PATH),
            "embedding_config": sha256_file(EMBEDDING_CONFIG_PATH),
            "retrieval_gold": sha256_file(RETRIEVAL_GOLD_PATH),
            "retrieval_gold_manifest": sha256_file(RETRIEVAL_GOLD_MANIFEST_PATH),
        },
        "counts": {
            "nodes": len(nodes),
            "versions": len(versions),
            "tags": len(tags),
            "retrieval_queries": len(gold.queries),
        },
    }
    input_manifest["manifest_hash"] = canonical_json_hash(input_manifest)
    return {
        "versions": sorted(versions, key=lambda row: row["id"]),
        "nodes": nodes,
        "edges": edges,
        "tags": tags,
        "phase3_hash": config.input_contract.phase3_hash,
        "input_manifest": input_manifest,
    }


def _validate_retrieval_gold(
    gold: RetrievalQuerySet,
    versions: dict[str, dict[str, Any]],
    allowed_domains: set[str],
    config: EmbeddingConfig,
) -> None:
    manifest = _read_object(RETRIEVAL_GOLD_MANIFEST_PATH)
    if manifest.get("gold_sha256") != sha256_file(RETRIEVAL_GOLD_PATH):
        raise EmbeddingBuildError("Retrieval gold manifest is stale")
    if manifest.get("config_sha256") != sha256_file(EMBEDDING_CONFIG_PATH):
        raise EmbeddingBuildError("Retrieval gold uses a stale embedding config")
    if manifest.get("phase3_hash") != config.input_contract.phase3_hash:
        raise EmbeddingBuildError("Retrieval gold uses a stale Phase 3 graph")
    if manifest.get("taxonomy_sha256") != sha256_file(DOMAIN_TAXONOMY_PATH):
        raise EmbeddingBuildError("Retrieval gold uses a stale domain taxonomy")
    if manifest.get("query_count") != len(gold.queries):
        raise EmbeddingBuildError("Retrieval gold manifest count is stale")
    split_counts = Counter(row.split for row in gold.queries)
    if manifest.get("dev_count") != split_counts["dev"]:
        raise EmbeddingBuildError("Retrieval gold dev split manifest is stale")
    if manifest.get("test_count") != split_counts["test"]:
        raise EmbeddingBuildError("Retrieval gold test split manifest is stale")
    exposure = Counter(row.domain for row in gold.queries)
    if set(exposure) != allowed_domains:
        raise EmbeddingBuildError("Retrieval gold domains differ from the taxonomy")
    expected_per_domain = config.thresholds.recall_at_5_per_domain_total
    if any(value != expected_per_domain for value in exposure.values()):
        raise EmbeddingBuildError("Retrieval gold exposure per domain is incorrect")
    if len(gold.queries) != config.thresholds.recall_at_5_total:
        raise EmbeddingBuildError("Retrieval gold count differs from the configured gate")
    for query in gold.queries:
        version = versions.get(query.expected_version_id)
        if version is None:
            raise EmbeddingBuildError(f"Gold version is missing: {query.query_id}")
        if version["owner_id"] != query.expected_owner_id:
            raise EmbeddingBuildError(f"Gold owner drift: {query.query_id}")
        if version["source_doc_name"] != query.expected_source_doc_name:
            raise EmbeddingBuildError(f"Gold source document drift: {query.query_id}")
        if version["text_sha256"] != query.evidence_text_sha256:
            raise EmbeddingBuildError(f"Gold evidence text drift: {query.query_id}")
        if query.as_of_date is not None and version.get("temporal_status") != "verified":
            raise EmbeddingBuildError(f"Dated gold is not temporal-verified: {query.query_id}")


def build_embedding_run(
    config: EmbeddingConfig,
    taxonomy: DomainTaxonomy,
    gold: RetrievalQuerySet,
    *,
    runtime: RuntimeName,
    slot: str,
    device: DeviceName,
) -> dict[str, Any]:
    ensure_output_directories()
    total_started = time.perf_counter()
    runtime_manifest = inspect_runtime(config, runtime)
    acquire_model_snapshot(config, online=False)
    phase = load_phase5_inputs(config, taxonomy, gold)
    model, model_contract = load_embedding_model(config, device=device)
    if TOKEN_BOUNDARY_GOLD_PATH.exists():
        token_fixture = _read_object(TOKEN_BOUNDARY_GOLD_PATH)
        validate_token_boundary_fixture(model.tokenizer, config, token_fixture)
    else:
        raise EmbeddingBuildError("Committed tokenizer boundary fixture is missing")

    versions = phase["versions"]
    prepared: list[dict[str, Any]] = []
    flat_texts: list[str] = []
    token_counts: list[int] = []
    prepare_started = time.perf_counter()
    for version in versions:
        normalized = normalize_embedding_text(version["text"], config)
        windows = build_windows(normalized, model.tokenizer, config)
        first_flat = len(flat_texts)
        for window in windows:
            flat_texts.append(window["_text"])
            token_counts.append(window["token_count"])
        prepared.append(
            {
                "node_id": version["id"],
                "owner_id": version["owner_id"],
                "embedding_input_sha256": hashlib.sha256(normalized.encode("utf-8")).hexdigest(),
                "strategy": ("single_window_v1" if len(windows) == 1 else config.windowing.pooling),
                "windows": windows,
                "flat_start": first_flat,
                "flat_end": len(flat_texts),
            }
        )
    prepare_seconds = time.perf_counter() - prepare_started

    torch = configure_determinism(config, device)
    if device == "cuda":
        torch.cuda.reset_peak_memory_stats()
        torch.cuda.synchronize()
    encode_started = time.perf_counter()
    raw_vectors = model.encode(
        flat_texts,
        batch_size=(
            config.runtimes.batch_size_cuda if device == "cuda" else config.runtimes.batch_size_cpu
        ),
        show_progress_bar=True,
        convert_to_numpy=True,
        normalize_embeddings=True,
    )
    if device == "cuda":
        torch.cuda.synchronize()
    encode_seconds = time.perf_counter() - encode_started
    raw_vectors = np.asarray(raw_vectors, dtype=np.float32)
    if raw_vectors.shape != (len(flat_texts), config.model.expected_dimension):
        raise EmbeddingBuildError("Model returned an unexpected window matrix")

    vector_rows: list[dict[str, Any]] = []
    window_rows: list[dict[str, Any]] = []
    for item in prepared:
        pooled = pool_window_vectors(
            raw_vectors[item["flat_start"] : item["flat_end"]],
            config,
        )
        validate_float32_json_roundtrip(pooled, config)
        vector_rows.append(
            {
                "node_id": item["node_id"],
                "embedding": pooled.tolist(),
                "embedding_input_sha256": item["embedding_input_sha256"],
                "embedding_strategy": item["strategy"],
                "embedding_window_count": len(item["windows"]),
            }
        )
        for window in item["windows"]:
            window_rows.append(
                {
                    "node_id": item["node_id"],
                    **{key: value for key, value in window.items() if key != "_text"},
                }
            )

    query_rows = _encode_queries(model, gold.queries, config, device)
    run_dir = EMBEDDING_DIR / "runs" / runtime / slot
    vector_path = run_dir / "vectors.jsonl"
    window_path = run_dir / "windows.jsonl"
    query_path = run_dir / "query_vectors.jsonl"
    write_strict_jsonl(vector_path, vector_rows)
    write_strict_jsonl(window_path, window_rows)
    write_strict_jsonl(query_path, query_rows)
    hashes = {
        "vectors": sha256_file(vector_path),
        "windows": sha256_file(window_path),
        "query_vectors": sha256_file(query_path),
    }
    deterministic_hash = canonical_json_hash(hashes)
    process_metrics = _process_metrics(torch, device)
    run = {
        "schema_version": "1.0",
        "generated_at": utc_now_iso(),
        "status": "BUILD_COMPLETE",
        "runtime": runtime,
        "slot": slot,
        "device": device,
        "offline": True,
        "model_revision": config.model.revision,
        "runtime_manifest": runtime_manifest,
        "model_contract": model_contract,
        "input_manifest_hash": phase["input_manifest"]["manifest_hash"],
        "counts": {
            "versions": len(versions),
            "windows": len(window_rows),
            "queries": len(query_rows),
            "long_versions": sum(row["embedding_window_count"] > 1 for row in vector_rows),
        },
        "token_profile": _numeric_profile(token_counts),
        "timing_seconds": {
            "prepare": prepare_seconds,
            "encode": encode_seconds,
            "total": time.perf_counter() - total_started,
        },
        "memory": process_metrics,
        "output_sha256": hashes,
        "deterministic_output_hash": deterministic_hash,
    }
    write_strict_json(run_dir / "run.json", run)
    write_strict_json(MANIFEST_DIR / "embedding_input_manifest.json", phase["input_manifest"])
    return run


def _encode_queries(
    model: ModelLike,
    queries: list[RetrievalQuery],
    config: EmbeddingConfig,
    device: DeviceName,
) -> list[dict[str, Any]]:
    texts = [normalize_embedding_text(row.text, config) for row in queries]
    counts = [assert_direct_encode_safe(model.tokenizer, text, config) for text in texts]
    raw = model.encode(
        texts,
        batch_size=(
            config.runtimes.batch_size_cuda if device == "cuda" else config.runtimes.batch_size_cpu
        ),
        show_progress_bar=False,
        convert_to_numpy=True,
        normalize_embeddings=True,
    )
    rows = []
    for query, count, vector in zip(queries, counts, raw, strict=True):
        canonical = canonicalize_vector(vector, config, normalize=True)
        validate_float32_json_roundtrip(canonical, config)
        rows.append(
            {
                "query_id": query.query_id,
                "text_sha256": hashlib.sha256(
                    normalize_embedding_text(query.text, config).encode("utf-8")
                ).hexdigest(),
                "token_count": count,
                "embedding": canonical.tolist(),
            }
        )
    return rows


def _process_metrics(torch: Any, device: DeviceName) -> dict[str, int | None]:
    peak_rss: int | None = None
    try:
        import psutil

        info = psutil.Process().memory_info()
        peak_rss = int(getattr(info, "peak_wset", info.rss))
    except ImportError:
        pass
    peak_vram = None
    if device == "cuda":
        peak_vram = int(torch.cuda.max_memory_allocated())
    return {"peak_rss_bytes": peak_rss, "peak_vram_bytes": peak_vram}


def _numeric_profile(values: list[int]) -> dict[str, float | int]:
    if not values:
        return {"count": 0}
    ordered = sorted(values)
    return {
        "count": len(values),
        "min": ordered[0],
        "median": float(np.median(ordered)),
        "p95": ordered[min(len(ordered) - 1, math.floor(len(ordered) * 0.95))],
        "max": ordered[-1],
    }


def evaluate_runtime_retrieval(
    config: EmbeddingConfig,
    taxonomy: DomainTaxonomy,
    gold: RetrievalQuerySet,
    *,
    runtime: RuntimeName,
    slot: str,
    split: Literal["dev", "test", "all"],
) -> dict[str, Any]:
    phase = load_phase5_inputs(config, taxonomy, gold)
    run_dir = EMBEDDING_DIR / "runs" / runtime / slot
    vector_rows = _read_jsonl(run_dir / "vectors.jsonl")
    query_rows = _read_jsonl(run_dir / "query_vectors.jsonl")
    vectors = {
        row["node_id"]: canonicalize_vector(row["embedding"], config, normalize=False)
        for row in vector_rows
    }
    query_vectors = {
        row["query_id"]: canonicalize_vector(row["embedding"], config, normalize=False)
        for row in query_rows
    }
    versions = {row["id"]: row for row in phase["versions"]}
    tags = {row["node_id"]: row["labels"] for row in phase["tags"]}
    owner_to_dieu = build_owner_to_dieu(phase["edges"])
    raw_text_by_owner = load_owner_raw_text()
    selected = [query for query in gold.queries if split == "all" or query.split == split]
    rows = []
    per_domain: dict[str, Counter[str]] = {
        domain: Counter(hit=0, total=0) for domain in taxonomy.label_ids
    }
    dated_failures = []
    for query in selected:
        results = exact_retrieve(
            query_vectors[query.query_id],
            vectors,
            versions,
            tags,
            owner_to_dieu,
            query,
            config,
            raw_text_by_owner=raw_text_by_owner,
        )
        hit = any(row["dieu_id"] == query.expected_dieu_id for row in results)
        expected_result = next(
            (row for row in results if row["dieu_id"] == query.expected_dieu_id),
            None,
        )
        dated_version_match = (
            True
            if query.as_of_date is None
            else bool(
                expected_result and expected_result["version_id"] == query.expected_version_id
            )
        )
        if not dated_version_match:
            dated_failures.append(query.query_id)
        per_domain[query.domain]["total"] += 1
        per_domain[query.domain]["hit"] += int(hit)
        rows.append(
            {
                "query_id": query.query_id,
                "split": query.split,
                "domain": query.domain,
                "as_of_date": query.as_of_date,
                "expected_dieu_id": query.expected_dieu_id,
                "expected_version_id": query.expected_version_id,
                "hit_at_5": hit,
                "dated_version_match": dated_version_match,
                "results": results,
            }
        )
    hits = sum(row["hit_at_5"] for row in rows)
    gate_errors = []
    if split == "all":
        if hits < config.thresholds.recall_at_5_hits:
            gate_errors.append(
                f"Recall@5 hits {hits}/{len(rows)} are below "
                f"{config.thresholds.recall_at_5_hits}/{config.thresholds.recall_at_5_total}"
            )
        for domain, counts in per_domain.items():
            if counts["total"] and counts["hit"] < config.thresholds.recall_at_5_per_domain_hits:
                gate_errors.append(
                    f"{domain} hits {counts['hit']}/{counts['total']} are below "
                    f"{config.thresholds.recall_at_5_per_domain_hits}/"
                    f"{config.thresholds.recall_at_5_per_domain_total}"
                )
    if dated_failures:
        gate_errors.append(f"Dated version mismatches: {dated_failures}")
    metrics = {
        "schema_version": "1.0",
        "generated_at": utc_now_iso(),
        "status": "TECHNICAL_PASS" if not gate_errors else "FAIL",
        "runtime": runtime,
        "slot": slot,
        "split": split,
        "selected_queries": len(rows),
        "hits_at_5": hits,
        "recall_at_5": hits / len(rows) if rows else 0.0,
        "per_domain": {
            domain: {
                "hits": counts["hit"],
                "total": counts["total"],
                "recall_at_5": (counts["hit"] / counts["total"] if counts["total"] else None),
            }
            for domain, counts in per_domain.items()
        },
        "dated_version_failures": dated_failures,
        "gate_errors": gate_errors,
        "queries": rows,
        "independent_legal_signoff": False,
        "maximum_claim": "TECHNICAL_PASS",
    }
    write_strict_json(run_dir / f"retrieval_metrics_{split}.json", metrics)
    return metrics


def build_owner_to_dieu(edges: list[dict[str, Any]]) -> dict[str, str]:
    mapping: dict[str, str] = {}
    for edge in edges:
        if edge.get("type") != "THUOC":
            continue
        source = edge.get("from_id")
        target = edge.get("to_id")
        if isinstance(source, str) and isinstance(target, str):
            if source.startswith("khoan:") and target.startswith("dieu:"):
                mapping[source] = target
            elif source.startswith("dieu:"):
                mapping[source] = source
    return mapping


def exact_retrieve(
    query_vector: np.ndarray,
    vectors: dict[str, np.ndarray],
    versions: dict[str, dict[str, Any]],
    tags: dict[str, list[str]],
    owner_to_dieu: dict[str, str],
    query: RetrievalQuery,
    config: EmbeddingConfig,
    *,
    raw_text_by_owner: dict[str, str],
) -> list[dict[str, Any]]:
    scored = [(node_id, float(np.dot(query_vector, vector))) for node_id, vector in vectors.items()]
    eligible: list[dict[str, Any]] = []
    for node_id, score in scored:
        version = versions[node_id]
        if query.domain not in tags[node_id]:
            continue
        if not _temporal_eligible(version, query.as_of_date, config):
            continue
        owner_id = version["owner_id"]
        dieu_id = owner_id if owner_id.startswith("dieu:") else owner_to_dieu.get(owner_id)
        if dieu_id is None:
            raise EmbeddingValidationError(f"Version owner has no Điều identity: {owner_id}")
        eligible.append(
            {
                "dieu_id": dieu_id,
                "owner_id": owner_id,
                "version_id": node_id,
                "source_doc_name": version["source_doc_name"],
                "score": score,
            }
        )
    dense_rank = [
        row["version_id"]
        for row in sorted(eligible, key=lambda item: (-item["score"], item["version_id"]))
    ]
    lexical_corpus = {
        row["version_id"]: raw_text_by_owner.get(row["owner_id"], "") for row in eligible
    }
    lexical_rank = bm25_rank(query.text, lexical_corpus)
    fused_scores = reciprocal_rank_fusion(dense_rank, lexical_rank, weights=[1.0, LEXICAL_RRF_WEIGHT])
    for row in eligible:
        row["score"] = fused_scores[row["version_id"]]
    best: dict[str, dict[str, Any]] = {}
    for row in sorted(
        eligible,
        key=lambda item: (-item["score"], item["dieu_id"], item["version_id"]),
    ):
        best.setdefault(row["dieu_id"], row)
    return sorted(
        best.values(),
        key=lambda item: (-item["score"], item["dieu_id"], item["version_id"]),
    )[: config.retrieval.top_k]


def _temporal_eligible(
    version: dict[str, Any],
    as_of_date: str | None,
    config: EmbeddingConfig,
) -> bool:
    status = version.get("temporal_status")
    if as_of_date is None:
        return status not in set(config.retrieval.undated_excluded_statuses)
    if status in set(config.retrieval.dated_excluded_statuses):
        return False
    if config.retrieval.as_of_requires_verified and status != "verified":
        return False
    target = date.fromisoformat(as_of_date)
    start = version.get("hieu_luc_tu")
    end = version.get("hieu_luc_den")
    if start is None or target < date.fromisoformat(start):
        return False
    return end is None or target < date.fromisoformat(end)


def compare_and_promote(
    config: EmbeddingConfig,
    taxonomy: DomainTaxonomy,
    gold: RetrievalQuerySet,
) -> dict[str, Any]:
    runs = {
        (runtime, slot): _read_object(EMBEDDING_DIR / "runs" / runtime / slot / "run.json")
        for runtime in ("baseline", "latest")
        for slot in ("primary", "repeat")
    }
    deterministic = {
        runtime: (
            runs[(runtime, "primary")]["deterministic_output_hash"]
            == runs[(runtime, "repeat")]["deterministic_output_hash"]
        )
        for runtime in ("baseline", "latest")
    }
    baseline = _vector_map(
        EMBEDDING_DIR / "runs" / "baseline" / "primary" / "vectors.jsonl",
        config,
    )
    latest = _vector_map(
        EMBEDDING_DIR / "runs" / "latest" / "primary" / "vectors.jsonl",
        config,
    )
    if set(baseline) != set(latest):
        raise EmbeddingValidationError("Runtime vector IDs differ")
    cosines = np.asarray(
        [float(np.dot(baseline[node_id], latest[node_id])) for node_id in sorted(baseline)],
        dtype=np.float64,
    )
    baseline_metrics = evaluate_runtime_retrieval(
        config,
        taxonomy,
        gold,
        runtime="baseline",
        slot="primary",
        split="all",
    )
    latest_metrics = evaluate_runtime_retrieval(
        config,
        taxonomy,
        gold,
        runtime="latest",
        slot="primary",
        split="all",
    )
    overlap = _runtime_top5_overlap(config, taxonomy, gold)
    parity_errors = []
    if float(cosines.mean()) < config.thresholds.parity_mean_cosine:
        parity_errors.append("Mean latest/baseline cosine is below threshold")
    if float(cosines.min()) < config.thresholds.parity_min_cosine:
        parity_errors.append("Minimum latest/baseline cosine is below threshold")
    if overlap < config.thresholds.top5_overlap:
        parity_errors.append("Latest/baseline top-5 overlap is below threshold")
    if not deterministic["baseline"]:
        parity_errors.append("Baseline full-run hash is not deterministic")
    latest_promotable = (
        deterministic["latest"]
        and not parity_errors
        and latest_metrics["status"] == "TECHNICAL_PASS"
    )
    if latest_promotable:
        promoted: RuntimeName = "latest"
    elif deterministic["baseline"] and baseline_metrics["status"] == "TECHNICAL_PASS":
        promoted = "baseline"
    else:
        raise EmbeddingValidationError(
            "Neither latest nor baseline runtime satisfies Phase 5 functional gates"
        )
    parity = {
        "schema_version": "1.0",
        "generated_at": utc_now_iso(),
        "status": "PASS" if not parity_errors else "FAIL_LATEST_USE_BASELINE",
        "deterministic": deterministic,
        "cosine": {
            "min": float(cosines.min()),
            "p01": float(np.quantile(cosines, 0.01)),
            "median": float(np.median(cosines)),
            "mean": float(cosines.mean()),
        },
        "top5_overlap": overlap,
        "threshold_errors": parity_errors,
        "promoted_runtime": promoted,
        "latest_semantic_equivalent": not parity_errors,
    }
    write_strict_json(REPORT_DIR / "embedding_parity.json", parity)
    _promote_runtime(config, promoted)
    selected_metrics = latest_metrics if promoted == "latest" else baseline_metrics
    write_strict_json(REPORT_DIR / "retrieval_smoke_metrics.json", selected_metrics)
    return parity


def promote_latest_from_model_comparison(
    config: EmbeddingConfig,
    taxonomy: DomainTaxonomy,
    gold: RetrievalQuerySet,
    candidate_config: EmbeddingCandidateConfig,
) -> dict[str, Any]:
    """Promote a selected model when the legacy CUDA runtime cannot run it.

    This is intentionally separate from the normal full-corpus runtime-parity
    path.  It requires a frozen one-shot model-comparison decision, two
    deterministic canonical builds, successful exact retrieval, and successful
    offline smoke probes in both runtime environments.  It records the missing
    full baseline parity as an environment limitation instead of fabricating a
    parity pass.
    """

    candidate = candidate_config.candidate
    contract_pairs = {
        "canonical_id": (candidate.canonical_id, config.model.canonical_id),
        "revision": (candidate.revision, config.model.revision),
        "dimension": (candidate.expected_dimension, config.model.expected_dimension),
        "effective_max_seq_length": (
            candidate.evaluation_max_seq_length,
            config.model.max_seq_length,
        ),
        "native_max_seq_length": (
            candidate.native_max_seq_length,
            config.model.native_max_seq_length,
        ),
        "query_prefix": (candidate.query_prefix, config.model.query_prefix),
        "document_prefix": (candidate.document_prefix, config.model.document_prefix),
        "truncate_dim": (candidate.truncate_dim, config.model.truncate_dim),
        "trust_remote_code": (
            candidate.trust_remote_code,
            config.model.trust_remote_code,
        ),
    }
    drift = [
        name
        for name, (experiment_value, canonical_value) in contract_pairs.items()
        if experiment_value != canonical_value
    ]
    if drift:
        raise EmbeddingValidationError(
            "Canonical embedding contract differs from the selected experiment: "
            + ", ".join(drift)
        )

    slug = candidate.canonical_id.lower().replace("/", "__").replace("-", "_")
    experiment_dir = BUILD_POC_DIR / "embedding_candidates" / slug
    decision = _read_object(experiment_dir / "decision.json")
    sealed_state = _read_object(experiment_dir / "sealed_state.json")
    if (
        decision.get("status") != "PASS"
        or decision.get("decision") != "PROMOTE_CANDIDATE"
        or decision.get("reproducible") is not True
        or decision.get("phase3_hash") != config.input_contract.phase3_hash
        or decision.get("sealed_test_execution_count") != 1
        or sealed_state.get("successful_executions") != 1
        or sealed_state.get("used_for_tuning") is not False
    ):
        raise EmbeddingValidationError(
            "Frozen candidate decision is not eligible for canonical promotion"
        )

    phase = load_phase5_inputs(config, taxonomy, gold)
    runs = {
        slot: _read_object(EMBEDDING_DIR / "runs" / "latest" / slot / "run.json")
        for slot in ("primary", "repeat")
    }
    if any(
        run.get("status") != "BUILD_COMPLETE"
        or run.get("runtime") != "latest"
        or run.get("model_revision") != config.model.revision
        or run.get("input_manifest_hash") != phase["input_manifest"]["manifest_hash"]
        for run in runs.values()
    ):
        raise EmbeddingValidationError("Canonical latest builds are stale or incomplete")
    deterministic = (
        runs["primary"].get("deterministic_output_hash")
        == runs["repeat"].get("deterministic_output_hash")
    )
    if not deterministic:
        raise EmbeddingValidationError("Canonical latest rebuild is not deterministic")

    smoke = {
        runtime: _read_object(REPORT_DIR / f"embedding_smoke_{runtime}.json")
        for runtime in ("baseline", "latest")
    }
    for runtime, report in smoke.items():
        model_contract = report.get("model_contract")
        if (
            report.get("status") != "PASS"
            or report.get("phase3_hash") != config.input_contract.phase3_hash
            or not isinstance(model_contract, dict)
            or model_contract.get("dimension") != config.model.expected_dimension
            or model_contract.get("native_max_seq_length")
            != config.model.native_max_seq_length
            or model_contract.get("max_seq_length") != config.model.max_seq_length
        ):
            raise EmbeddingValidationError(
                f"{runtime} runtime smoke does not match the canonical model"
            )

    metrics = evaluate_runtime_retrieval(
        config,
        taxonomy,
        gold,
        runtime="latest",
        slot="primary",
        split="all",
    )
    if metrics.get("status") != "TECHNICAL_PASS":
        raise EmbeddingValidationError("Selected latest runtime failed exact retrieval gates")

    report = {
        "schema_version": "1.1",
        "generated_at": utc_now_iso(),
        "status": "MODEL_SELECTION_PASS_RUNTIME_PARITY_BLOCKED_ENVIRONMENT",
        "promoted_runtime": "latest",
        "promoted_model_id": config.model.canonical_id,
        "promoted_model_revision": config.model.revision,
        "deterministic": {"baseline": None, "latest": True},
        "full_corpus_runtime_parity": {
            "status": "BLOCKED_ENVIRONMENT",
            "reason": (
                "The pinned baseline Torch runtime cannot execute CUDA on the "
                "reference RTX architecture; CPU full-corpus projection exceeds "
                "the accepted practical comparison budget."
            ),
            "baseline_offline_smoke": "PASS",
            "latest_offline_smoke": "PASS",
        },
        "model_selection_evidence": {
            "decision": decision["decision"],
            "decision_sha256": sha256_file(experiment_dir / "decision.json"),
            "sealed_execution_count": sealed_state["successful_executions"],
            "sealed_used_for_tuning": sealed_state["used_for_tuning"],
        },
        "threshold_errors": [],
        "latest_semantic_equivalent": None,
        "independent_legal_signoff": False,
        "claim_ceiling": "TECHNICAL_PASS",
    }
    write_strict_json(REPORT_DIR / "embedding_parity.json", report)
    _promote_runtime(config, "latest")
    write_strict_json(REPORT_DIR / "retrieval_smoke_metrics.json", metrics)
    return report


def promote_latest_same_model_refresh(
    config: EmbeddingConfig,
    taxonomy: DomainTaxonomy,
    gold: RetrievalQuerySet,
) -> dict[str, Any]:
    """Refresh the canonical embedding for a corpus change, same model unchanged.

    `promote_latest_from_model_comparison` requires a frozen candidate
    decision, which `16_compare_embeddings.py --action decide` refuses to
    produce once the candidate and the already-canonical model are
    identical (by design: that ceremony is for deciding whether to SWITCH
    models, not for re-running Phase 5 when the corpus grows under an
    unchanged, already-promoted model). This path re-validates the same
    latest/baseline determinism and functional gates without a candidate
    comparison, since there is no alternative model being evaluated.
    """

    phase = load_phase5_inputs(config, taxonomy, gold)
    runs = {
        slot: _read_object(EMBEDDING_DIR / "runs" / "latest" / slot / "run.json")
        for slot in ("primary", "repeat")
    }
    if any(
        run.get("status") != "BUILD_COMPLETE"
        or run.get("runtime") != "latest"
        or run.get("model_revision") != config.model.revision
        or run.get("input_manifest_hash") != phase["input_manifest"]["manifest_hash"]
        for run in runs.values()
    ):
        raise EmbeddingValidationError("Canonical latest builds are stale or incomplete")
    deterministic = (
        runs["primary"].get("deterministic_output_hash")
        == runs["repeat"].get("deterministic_output_hash")
    )
    if not deterministic:
        raise EmbeddingValidationError("Canonical latest rebuild is not deterministic")

    smoke = {
        runtime: _read_object(REPORT_DIR / f"embedding_smoke_{runtime}.json")
        for runtime in ("baseline", "latest")
    }
    for runtime, smoke_report in smoke.items():
        model_contract = smoke_report.get("model_contract")
        if (
            smoke_report.get("status") != "PASS"
            or smoke_report.get("phase3_hash") != config.input_contract.phase3_hash
            or not isinstance(model_contract, dict)
            or model_contract.get("dimension") != config.model.expected_dimension
            or model_contract.get("native_max_seq_length")
            != config.model.native_max_seq_length
            or model_contract.get("max_seq_length") != config.model.max_seq_length
        ):
            raise EmbeddingValidationError(
                f"{runtime} runtime smoke does not match the canonical model"
            )

    metrics = evaluate_runtime_retrieval(
        config,
        taxonomy,
        gold,
        runtime="latest",
        slot="primary",
        split="all",
    )
    if metrics.get("status") != "TECHNICAL_PASS":
        raise EmbeddingValidationError("Selected latest runtime failed exact retrieval gates")

    report = {
        "schema_version": "1.0",
        "generated_at": utc_now_iso(),
        "status": "SAME_MODEL_REFRESH_RUNTIME_PARITY_BLOCKED_ENVIRONMENT",
        "promoted_runtime": "latest",
        "promoted_model_id": config.model.canonical_id,
        "promoted_model_revision": config.model.revision,
        "deterministic": {"baseline": None, "latest": True},
        "full_corpus_runtime_parity": {
            "status": "BLOCKED_ENVIRONMENT",
            "reason": (
                "The pinned baseline Torch runtime cannot execute CUDA on the "
                "reference RTX architecture; CPU full-corpus projection exceeds "
                "the accepted practical comparison budget."
            ),
            "baseline_offline_smoke": "PASS",
            "latest_offline_smoke": "PASS",
        },
        "model_selection_evidence": {
            "decision": "NOT_APPLICABLE_SAME_MODEL",
            "reason": (
                "No model switch is proposed; the canonical model and "
                "revision are unchanged from the prior sealed promotion. "
                "Only the input corpus grew, so no candidate-vs-baseline "
                "decision ceremony applies."
            ),
        },
        "threshold_errors": [],
        "latest_semantic_equivalent": None,
        "independent_legal_signoff": False,
        "claim_ceiling": "TECHNICAL_PASS",
    }
    write_strict_json(REPORT_DIR / "embedding_parity.json", report)
    _promote_runtime(config, "latest")
    write_strict_json(REPORT_DIR / "retrieval_smoke_metrics.json", metrics)
    return report


def _runtime_top5_overlap(
    config: EmbeddingConfig,
    taxonomy: DomainTaxonomy,
    gold: RetrievalQuerySet,
) -> float:
    phase = load_phase5_inputs(config, taxonomy, gold)
    versions = {row["id"]: row for row in phase["versions"]}
    tags = {row["node_id"]: row["labels"] for row in phase["tags"]}
    owner_to_dieu = build_owner_to_dieu(phase["edges"])
    raw_text_by_owner = load_owner_raw_text()
    runtime_data = {}
    for runtime in ("baseline", "latest"):
        run_dir = EMBEDDING_DIR / "runs" / runtime / "primary"
        runtime_data[runtime] = {
            "vectors": _vector_map(run_dir / "vectors.jsonl", config),
            "queries": {
                row["query_id"]: canonicalize_vector(row["embedding"], config, normalize=False)
                for row in _read_jsonl(run_dir / "query_vectors.jsonl")
            },
        }
    scores = []
    for query in gold.queries:
        result_sets = []
        for runtime in ("baseline", "latest"):
            rows = exact_retrieve(
                runtime_data[runtime]["queries"][query.query_id],
                runtime_data[runtime]["vectors"],
                versions,
                tags,
                owner_to_dieu,
                query,
                config,
                raw_text_by_owner=raw_text_by_owner,
            )
            result_sets.append({row["dieu_id"] for row in rows})
        scores.append(top_k_set_overlap(result_sets[0], result_sets[1]))
    return float(np.mean(scores))


def top_k_set_overlap(left: set[str], right: set[str]) -> float:
    """Compare returned top-k sets without penalizing a filtered pool smaller than k."""
    denominator = max(len(left), len(right))
    return len(left & right) / denominator if denominator else 1.0


def _promote_runtime(config: EmbeddingConfig, runtime: RuntimeName) -> None:
    source_dir = EMBEDDING_DIR / "runs" / runtime / "primary"
    vector_rows = _read_jsonl(source_dir / "vectors.jsonl")
    vector_by_id = {row["node_id"]: row for row in vector_rows}
    temporal_nodes = _read_jsonl(TEMPORAL_DIR / "nodes.temporal.jsonl")
    embedded_nodes = []
    for node in temporal_nodes:
        output = dict(node)
        if node.get("node_type") == "PhienBan":
            vector = vector_by_id.get(node["id"])
            if vector is None:
                raise EmbeddingValidationError(f"Promoted runtime lacks PhienBan: {node['id']}")
            output.update(
                {
                    "embedding": vector["embedding"],
                    "embedding_model_id": config.model.canonical_id,
                    "embedding_model_revision": config.model.revision,
                    "embedding_policy_version": config.text.policy_version,
                    "embedding_input_sha256": vector["embedding_input_sha256"],
                    "embedding_strategy": vector["embedding_strategy"],
                    "embedding_window_count": vector["embedding_window_count"],
                }
            )
        elif "embedding" in output:
            raise EmbeddingValidationError("Non-PhienBan input already contains embedding")
        embedded_nodes.append(output)
    output_path = BUILD_POC_DIR / "nodes.embedded.jsonl"
    write_strict_jsonl(output_path, embedded_nodes)
    shutil.copyfile(source_dir / "windows.jsonl", EMBEDDING_DIR / "embedding_windows.jsonl")
    profile = {
        "schema_version": "1.0",
        "generated_at": utc_now_iso(),
        "promoted_runtime": runtime,
        "model_id": config.model.canonical_id,
        "model_revision": config.model.revision,
        "nodes": len(embedded_nodes),
        "embedded_versions": len(vector_rows),
        "nodes_embedded_sha256": sha256_file(output_path),
        "windows_sha256": sha256_file(EMBEDDING_DIR / "embedding_windows.jsonl"),
        "phase3_hash": config.input_contract.phase3_hash,
    }
    write_strict_json(REPORT_DIR / "embedding_profile.json", profile)


def validate_promoted_artifacts(
    config: EmbeddingConfig,
    taxonomy: DomainTaxonomy,
    gold: RetrievalQuerySet,
) -> dict[str, Any]:
    path = BUILD_POC_DIR / "nodes.embedded.jsonl"
    nodes = _read_jsonl(path)
    phase = load_phase5_inputs(config, taxonomy, gold)
    version_ids = {row["id"] for row in phase["versions"]}
    errors = []
    embedded_ids = set()
    for node in nodes:
        has_embedding = "embedding" in node
        if node.get("node_type") == "PhienBan":
            if not has_embedding:
                errors.append(f"Missing embedding: {node.get('id')}")
                continue
            embedded_ids.add(node["id"])
            try:
                vector = canonicalize_vector(node["embedding"], config, normalize=False)
                validate_float32_json_roundtrip(vector, config)
            except EmbeddingBuildError as error:
                errors.append(f"{node['id']}: {error}")
        elif has_embedding:
            errors.append(f"Non-PhienBan has embedding: {node.get('id')}")
    if embedded_ids != version_ids:
        errors.append("Embedded PhienBan IDs differ from Phase 3")
    profile = _read_object(REPORT_DIR / "embedding_profile.json")
    if profile.get("nodes_embedded_sha256") != sha256_file(path):
        errors.append("Promoted node hash differs from embedding profile")
    if profile.get("model_id") != config.model.canonical_id:
        errors.append("Embedding profile model ID is stale")
    if profile.get("model_revision") != config.model.revision:
        errors.append("Embedding profile model revision is stale")
    if profile.get("embedded_versions") != len(version_ids):
        errors.append("Embedding profile version count is stale")
    window_path = EMBEDDING_DIR / "embedding_windows.jsonl"
    window_rows = _read_jsonl(window_path)
    if profile.get("windows_sha256") != sha256_file(window_path):
        errors.append("Promoted window hash differs from embedding profile")
    if any(
        not isinstance(row.get("token_count"), int)
        or row["token_count"] > config.model.max_seq_length
        for row in window_rows
    ):
        errors.append("Promoted windows violate the maximum token contract")

    stored_manifest = _read_object(MANIFEST_DIR / "embedding_input_manifest.json")
    stored_manifest_payload = dict(stored_manifest)
    stored_manifest_hash = stored_manifest_payload.pop("manifest_hash", None)
    if stored_manifest_hash != canonical_json_hash(stored_manifest_payload):
        errors.append("Stored embedding input manifest hash is invalid")
    current_manifest = phase["input_manifest"]
    if stored_manifest.get("phase3_hash") != current_manifest.get("phase3_hash"):
        errors.append("Stored embedding input Phase 3 hash is stale")
    if stored_manifest.get("input_sha256") != current_manifest.get("input_sha256"):
        errors.append("Stored embedding input files are stale")
    if stored_manifest.get("counts") != current_manifest.get("counts"):
        errors.append("Stored embedding input counts are stale")

    parity = _read_object(REPORT_DIR / "embedding_parity.json")
    metrics = _read_object(REPORT_DIR / "retrieval_smoke_metrics.json")
    promoted_runtime = parity.get("promoted_runtime")
    if promoted_runtime not in {"baseline", "latest"}:
        errors.append("Embedding parity did not select a supported runtime")
    else:
        promoted_run = _read_object(
            EMBEDDING_DIR / "runs" / promoted_runtime / "primary" / "run.json"
        )
        if promoted_run.get("input_manifest_hash") != stored_manifest_hash:
            errors.append("Promoted runtime uses a stale input manifest")
        if promoted_run.get("model_revision") != config.model.revision:
            errors.append("Promoted runtime model revision is stale")
    if metrics.get("runtime") != promoted_runtime:
        errors.append("Retrieval metrics runtime differs from the promoted runtime")
    if metrics.get("status") != "TECHNICAL_PASS":
        errors.append("Promoted retrieval metrics did not pass")
    try:
        acquire_model_snapshot(config, online=False)
    except EmbeddingBuildError as error:
        errors.append(f"Pinned model snapshot validation failed: {error}")
    status = "TECHNICAL_PASS" if not errors else "NO_GO_PHASE_6"
    result = {
        "schema_version": "1.0",
        "generated_at": utc_now_iso(),
        "status": status,
        "claim_ceiling": "TECHNICAL_PASS",
        "independent_legal_signoff": False,
        "errors": errors,
        "phase3_hash": config.input_contract.phase3_hash,
        "promoted_runtime": promoted_runtime,
        "model_id": config.model.canonical_id,
        "model_revision": config.model.revision,
        "nodes_embedded_sha256": sha256_file(path),
        "embedding_input_manifest_hash": stored_manifest_hash,
        "runtime_deterministic_hash": (
            promoted_run.get("deterministic_output_hash")
            if promoted_runtime in {"baseline", "latest"}
            else None
        ),
        "runtime_comparison_status": parity.get("status"),
        "embedded_versions": len(embedded_ids),
        "retrieval_hits_at_5": metrics.get("hits_at_5"),
        "performance_status": "PENDING",
    }
    run_path = EMBEDDING_DIR / "embedding_run.json"
    existing = _read_object(run_path) if run_path.is_file() else {}
    finalized = _matching_final_embedding_run(existing, result)
    if finalized is not None:
        result = finalized
    else:
        write_strict_json(run_path, result)
    if errors:
        raise EmbeddingValidationError("; ".join(errors[:10]))
    return result


def _matching_final_embedding_run(
    existing: dict[str, Any],
    validation: dict[str, Any],
) -> dict[str, Any] | None:
    """Keep successful performance evidence immutable during validation replay."""

    if (
        validation.get("errors")
        or existing.get("status") != "TECHNICAL_PASS"
        or existing.get("performance_status") != "PASS"
    ):
        return None
    stable_keys = set(validation) - {"generated_at", "performance_status"}
    if any(existing.get(key) != validation.get(key) for key in stable_keys):
        return None
    return existing


def write_performance_report(
    config: EmbeddingConfig,
    *,
    runtime: RuntimeName,
    slots: list[str],
) -> dict[str, Any]:
    runs = [_read_object(EMBEDDING_DIR / "runs" / runtime / slot / "run.json") for slot in slots]
    if len(runs) < config.thresholds.minimum_warm_runs:
        raise EmbeddingValidationError("Not enough measured warm embedding runs")
    minutes = [float(row["timing_seconds"]["total"]) / 60 for row in runs]
    errors = []
    if any(value > config.thresholds.maximum_warm_minutes for value in minutes):
        errors.append("At least one warm full-corpus run exceeded the time gate")
    if any(row.get("device") != "cuda" for row in runs):
        errors.append("Every measured performance run must use CUDA")
    if any(
        not row.get("model_contract", {}).get("torch_cuda_version")
        or row.get("memory", {}).get("peak_vram_bytes") is None
        for row in runs
    ):
        errors.append("CUDA synchronization/VRAM evidence is incomplete")
    if len({row.get("deterministic_output_hash") for row in runs}) != 1:
        errors.append("Measured performance runs are not deterministic")
    parity = _read_object(REPORT_DIR / "embedding_parity.json")
    if parity.get("promoted_runtime") != runtime:
        errors.append("Performance runtime differs from the promoted runtime")
    report = {
        "schema_version": "1.0",
        "generated_at": utc_now_iso(),
        "status": "PASS" if not errors else "FAIL",
        "runtime": runtime,
        "slots": slots,
        "warm_minutes": minutes,
        "minimum_minutes": min(minutes),
        "median_minutes": float(np.median(minutes)),
        "maximum_minutes": max(minutes),
        "threshold_minutes": config.thresholds.maximum_warm_minutes,
        "cuda_synchronized": not any(row.get("device") != "cuda" for row in runs),
        "batch_size": config.runtimes.batch_size_cuda,
        "cpu_threads": config.runtimes.cpu_threads,
        "hardware": _hardware_manifest(),
        "memory": [row.get("memory") for row in runs],
        "errors": errors,
    }
    write_strict_json(REPORT_DIR / "embedding_timings.json", report)
    phase_run = _read_object(EMBEDDING_DIR / "embedding_run.json")
    phase_run["performance_status"] = report["status"]
    if report["status"] == "PASS" and not phase_run.get("errors"):
        phase_run["status"] = "TECHNICAL_PASS"
    else:
        phase_run["status"] = "NO_GO_PHASE_6"
    write_strict_json(EMBEDDING_DIR / "embedding_run.json", phase_run)
    if errors:
        raise EmbeddingValidationError("; ".join(errors))
    return report


def benchmark_query_embeddings(
    config: EmbeddingConfig,
    gold: RetrievalQuerySet,
    *,
    runtime: RuntimeName,
    device: DeviceName,
    measured_runs: int,
) -> dict[str, Any]:
    """Measure single-query embedding separately from Phase 6 Cypher latency."""

    if measured_runs < 200:
        raise EmbeddingValidationError("Query embedding benchmark requires at least 200 runs")
    inspect_runtime(config, runtime)
    acquire_model_snapshot(config, online=False)
    model, model_contract = load_embedding_model(config, device=device)
    texts = [normalize_embedding_text(row.text, config) for row in gold.queries]
    for text in texts:
        assert_direct_encode_safe(model.tokenizer, text, config)
    torch = configure_determinism(config, device)
    batch_size = (
        config.runtimes.batch_size_cuda
        if device == "cuda"
        else config.runtimes.batch_size_cpu
    )
    model.encode(
        [texts[0]],
        batch_size=batch_size,
        show_progress_bar=False,
        convert_to_numpy=True,
        normalize_embeddings=True,
    )
    if device == "cuda":
        torch.cuda.reset_peak_memory_stats()
        torch.cuda.synchronize()
    latencies: list[float] = []
    vector_hashes: list[str] = []
    for index in range(measured_runs):
        text = texts[index % len(texts)]
        if device == "cuda":
            torch.cuda.synchronize()
        started = time.perf_counter()
        raw = model.encode(
            [text],
            batch_size=batch_size,
            show_progress_bar=False,
            convert_to_numpy=True,
            normalize_embeddings=True,
        )
        if device == "cuda":
            torch.cuda.synchronize()
        latencies.append(time.perf_counter() - started)
        vector = canonicalize_vector(raw[0], config, normalize=True)
        validate_float32_json_roundtrip(vector, config)
        vector_hashes.append(hashlib.sha256(vector.tobytes()).hexdigest())
    ordered = sorted(latencies)

    def percentile(value: float) -> float:
        position = max(0, math.ceil(value * len(ordered)) - 1)
        return ordered[position]

    report = {
        "schema_version": "1.0",
        "generated_at": utc_now_iso(),
        "status": "PASS",
        "runtime": runtime,
        "device": device,
        "offline": True,
        "measured_runs": measured_runs,
        "query_count": len(texts),
        "batch_size": batch_size,
        "cuda_synchronized": device == "cuda",
        "model_contract": model_contract,
        "latency_seconds": {
            "p50": percentile(0.50),
            "p95": percentile(0.95),
            "max": max(latencies),
            "mean": float(np.mean(latencies)),
        },
        "memory": _process_metrics(torch, device),
        "deterministic_vector_hash": canonical_json_hash(vector_hashes),
    }
    write_strict_json(REPORT_DIR / "phase6_query_embedding_timings.json", report)
    return report


def _hardware_manifest() -> dict[str, Any]:
    hardware: dict[str, Any] = {
        "platform": platform.platform(),
        "processor": platform.processor(),
        "logical_cpu_count": os.cpu_count(),
    }
    try:
        import psutil

        hardware["physical_cpu_count"] = psutil.cpu_count(logical=False)
        hardware["ram_bytes"] = int(psutil.virtual_memory().total)
    except ImportError:
        hardware["physical_cpu_count"] = None
        hardware["ram_bytes"] = None
    try:
        result = subprocess.run(
            [
                "nvidia-smi",
                "--query-gpu=name,driver_version,memory.total",
                "--format=csv,noheader,nounits",
            ],
            check=True,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=30,
        )
        hardware["nvidia_smi"] = [row.strip() for row in result.stdout.splitlines() if row.strip()]
    except (OSError, subprocess.SubprocessError):
        hardware["nvidia_smi"] = []
    return hardware


def _vector_map(path: Path, config: EmbeddingConfig) -> dict[str, np.ndarray]:
    return {
        row["node_id"]: canonicalize_vector(row["embedding"], config, normalize=False)
        for row in _read_jsonl(path)
    }


def _unique_rows(
    rows: list[dict[str, Any]],
    key: str,
    label: str,
) -> dict[str, dict[str, Any]]:
    result: dict[str, dict[str, Any]] = {}
    for row in rows:
        identifier = row.get(key)
        if not isinstance(identifier, str) or identifier in result:
            raise EmbeddingBuildError(f"Duplicate or invalid {label} identifier")
        result[identifier] = row
    return result


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        raise EmbeddingBuildError(f"Required JSONL is missing: {path}")
    with path.open("r", encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def _read_object(path: Path) -> dict[str, Any]:
    if not path.exists():
        raise EmbeddingBuildError(f"Required JSON object is missing: {path}")
    with path.open("r", encoding="utf-8") as handle:
        value = json.load(handle)
    if not isinstance(value, dict):
        raise EmbeddingBuildError(f"Expected JSON object: {path}")
    return value
