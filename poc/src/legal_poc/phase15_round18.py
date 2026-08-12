"""Opt-in, non-sealed Round-18 retrieval for Phase 15.1.

This module reproduces the Round 10/15/16 candidate path before applying the
Round-18 body/title-ColBERT plus positive-title-BM25 boolean verifier.  Token
vectors are encoded per request and never persisted.  The default Phase 15
compatibility runtime remains baseline R2.
"""

from __future__ import annotations

import os
import re
import unicodedata
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any, Literal

import numpy as np
from pydantic import Field, model_validator
from rank_bm25 import BM25Okapi

from legal_poc.benefit_calculator import load_labor_formulas
from legal_poc.embedding import model_cache_path, normalize_embedding_text
from legal_poc.environment import load_embedding_config
from legal_poc.errors import RetrievalAgentError
from legal_poc.io_utils import canonical_json_hash, load_json, load_yaml, sha256_file
from legal_poc.lexical import LEXICAL_RRF_WEIGHT, tokenize
from legal_poc.models import Neo4jArtifactSpec, StrictModel
from legal_poc.paths import POC_ROOT, PROJECT_ROOT
from legal_poc.phase7 import embed_question
from legal_poc.phase15_compatibility import (
    Phase15CompatibilityProfile,
    Phase15CompatibilityRetrievalRuntime,
    _load_document_titles,
    load_phase15_compatibility_profile,
)
from legal_poc.retrieval import RetrievalHit, load_owner_raw_text, read_jsonl
from legal_poc.retrieval_agent import (
    OllamaRetrievalPlanner,
    RetrievalEvidenceSubgraph,
    load_source_descriptors,
)
from legal_poc.specialist_lao_dong import (
    SPECIALIST_NAME,
    OllamaConcludePlanner,
    OllamaFactMappingPlanner,
    OllamaRelevancePlanner,
    SpecialistRuntime,
    load_fact_catalog,
    load_numeric_calculator_overlay,
    load_specialist_config,
    load_specialist_gold,
    specialist_contract_hash,
    validate_fact_catalog_against_graph,
)
from legal_poc.specialist_models import SpecialistInput, SpecialistOutput
from legal_poc.verification import (
    VerificationChecker,
    VerificationRuntime,
    load_verification_config,
    load_verification_gold,
    verification_contract_hash,
)

PHASE15_ROUND18_PROFILE_PATH = POC_ROOT / "config" / "phase15_1_round18_on_demand.yaml"
RETRIEVAL_PROFILES = ("baseline_r2", "round18_experimental")
RetrievalProfile = Literal["baseline_r2", "round18_experimental"]

_ARTIFACT_NAMES = frozenset(
    {
        "compatibility_profile",
        "vectors",
        "retrieval_metadata",
        "hierarchy_nodes",
        "raw_document_metadata",
        "core_documents",
        "embedding_config",
        "model_manifest",
        "round18_report",
        "round18_preregistered_design",
        "round18_frozen_winner",
    }
)
_PROHIBITED_CLAIMS = frozenset(
    {
        "SEALED_PASS",
        "BLIND_VALIDATION_PASS",
        "LEGAL_VALIDATION",
        "PRODUCTION_READY",
        "DEFAULT_RETRIEVER_PROMOTION",
    }
)
_HIGH_TYPES = frozenset({"bo_luat", "luat"})
_LOW_TYPES = frozenset({"thong_tu", "quyet_dinh"})
_INSTRUMENT_RE = re.compile(
    r"\b\d{1,3}/\d{4}/(?:QH\d+|N[ĐD]-CP|TT-[A-ZĐ]+|Q[ĐD]-[A-ZĐ]+|VBHN-[A-ZĐ]+)\b",
    re.IGNORECASE,
)
_TYPE_PATTERNS = (
    ("bo_luat", re.compile(r"\bbộ\s+luật\b", re.IGNORECASE)),
    ("luat", re.compile(r"(?<!bộ\s)\bluật\b", re.IGNORECASE)),
    ("nghi_dinh", re.compile(r"\bnghị\s+định\b", re.IGNORECASE)),
    ("thong_tu", re.compile(r"\bthông\s+tư\b", re.IGNORECASE)),
    ("quyet_dinh", re.compile(r"\bquyết\s+định\b", re.IGNORECASE)),
)


class Round18Provenance(StrictModel):
    design_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    input_set_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    winner: Literal["body_title_colbert_bm25_consensus_swap"]
    decision: Literal["FROZEN_DEV_WINNER_REQUIRES_BLIND_HOLDOUT"]


class Round18Parameters(StrictModel):
    article_pool_k: Literal[10]
    output_top_k: Literal[5]
    rrf_k: Literal[60]
    lexical_weight: Literal[0.2]
    max_tokens: Literal[512]
    colbert_batch_size: Literal[12]
    title_field: Literal["tieu_de"]
    authority_evidence_reasons: list[str]


class Round18ModelContract(StrictModel):
    canonical_id: Literal["BAAI/bge-m3"]
    revision: str = Field(pattern=r"^[0-9a-f]{40}$")
    colbert_head_filename: Literal["colbert_linear.pt"]
    colbert_head_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


class Phase15Round18Profile(StrictModel):
    schema_version: Literal["1.0"]
    profile_id: str = Field(pattern=r"^[0-9a-f]{64}$")
    status: Literal["NON_SEALED_EXPERIMENTAL"]
    claim_scope: Literal["TECHNICAL_E2E_COMPARISON_ONLY"]
    default_profile: Literal["baseline_r2"]
    experimental_profile: Literal["round18_experimental"]
    representation_mode: Literal["on_demand"]
    device: Literal["cuda"]
    cache_mode: Literal["bypass"]
    persistence: Literal["in_memory_only"]
    round18_provenance: Round18Provenance
    fixed_parameters: Round18Parameters
    model: Round18ModelContract
    artifacts: dict[str, Neo4jArtifactSpec]
    prohibited_claims: list[str]

    @model_validator(mode="after")
    def exact_contract(self) -> Phase15Round18Profile:
        if set(self.artifacts) != _ARTIFACT_NAMES:
            raise ValueError("Round-18 artifact inventory is incomplete or excessive")
        if set(self.prohibited_claims) != _PROHIBITED_CLAIMS:
            raise ValueError("Round-18 prohibited claims must be exact")
        if set(self.fixed_parameters.authority_evidence_reasons) != {
            "hierarchy_dense",
            "hierarchy_global",
            "identity",
            "verified_dense",
            "verified_global",
        }:
            raise ValueError("Round-18 authority evidence reasons must be exact")
        if self.fixed_parameters.lexical_weight != LEXICAL_RRF_WEIGHT:
            raise ValueError("Round-18 lexical weight differs from runtime constant")
        canonical_model = load_embedding_config().model
        if self.model.canonical_id != canonical_model.canonical_id:
            raise ValueError("Round-18 model canonical_id differs from the canonical embedding config")
        if self.model.revision != canonical_model.revision:
            raise ValueError("Round-18 model revision differs from the canonical embedding config")
        return self


@dataclass(frozen=True)
class Round18Trace:
    selection_reason: str
    baseline_version_ids: tuple[str, ...]
    final_version_ids: tuple[str, ...]
    baseline_dieu_ids: tuple[str, ...]
    final_dieu_ids: tuple[str, ...]
    body_nominee_dieu_id: str
    title_colbert_nominee_dieu_id: str | None
    title_bm25_nominee_dieu_id: str | None
    authority_evidence_guard: bool
    triple_consensus: bool
    swapped: bool
    top5_set_invariant: bool


def _project_path(relative_path: str) -> Path:
    path = (PROJECT_ROOT / relative_path).resolve()
    try:
        path.relative_to(PROJECT_ROOT.resolve())
    except ValueError as error:
        raise RetrievalAgentError(f"Round-18 path escapes project root: {relative_path}") from error
    return path


def _profile_hash(profile: Phase15Round18Profile) -> str:
    return canonical_json_hash(profile.model_dump(mode="json", exclude={"profile_id"}))


def load_phase15_round18_profile(
    path: Path = PHASE15_ROUND18_PROFILE_PATH,
) -> Phase15Round18Profile:
    profile = Phase15Round18Profile.model_validate(load_yaml(path))
    if profile.profile_id != _profile_hash(profile):
        raise RetrievalAgentError("Phase 15.1 Round-18 profile_id mismatch")
    return profile


def validate_phase15_round18_profile(profile: Phase15Round18Profile) -> dict[str, str]:
    if profile.profile_id != _profile_hash(profile):
        raise RetrievalAgentError("Phase 15.1 Round-18 profile_id mismatch")
    hashes: dict[str, str] = {}
    for name, artifact in sorted(profile.artifacts.items()):
        path = _project_path(artifact.path)
        if not path.is_file():
            raise RetrievalAgentError(f"Phase 15.1 Round-18 artifact missing: {name}")
        actual = sha256_file(path)
        if actual != artifact.sha256:
            raise RetrievalAgentError(f"Phase 15.1 Round-18 artifact drift: {name}")
        hashes[name] = actual

    design = load_json(
        _project_path(profile.artifacts["round18_preregistered_design"].path)
    )
    winner = load_json(_project_path(profile.artifacts["round18_frozen_winner"].path))
    provenance = profile.round18_provenance
    if design.get("preregistered_design_hash") != provenance.design_hash:
        raise RetrievalAgentError("Phase 15.1 Round-18 design hash mismatch")
    if design.get("input_set_hash") != provenance.input_set_hash:
        raise RetrievalAgentError("Phase 15.1 Round-18 input hash mismatch")
    if winner.get("winner") != provenance.winner or winner.get("status") != provenance.decision:
        raise RetrievalAgentError("Phase 15.1 Round-18 frozen winner mismatch")
    return hashes


def validate_retrieval_profile(value: str) -> RetrievalProfile:
    if value not in RETRIEVAL_PROFILES:
        raise RetrievalAgentError(f"Unsupported Phase 15 retrieval profile: {value}")
    return value  # type: ignore[return-value]


def _fold(text: str) -> str:
    value = unicodedata.normalize("NFD", text.lower().replace("đ", "d"))
    value = "".join(char for char in value if unicodedata.category(char) != "Mn")
    return " ".join(re.sub(r"[^a-z0-9]+", " ", value).split())


def _canonical_instrument(value: str) -> str:
    return _fold(value).replace(" ", "")


def _temporal_eligible(row: Mapping[str, Any], as_of: str | None, config: Any) -> bool:
    status = str(row["temporal_status"])
    if as_of is None:
        return status not in set(config.retrieval.undated_excluded_statuses)
    if status != config.retrieval.dated_required_status:
        return False
    target = date.fromisoformat(as_of)
    start = date.fromisoformat(row["hieu_luc_tu"]) if row.get("hieu_luc_tu") else None
    end = date.fromisoformat(row["hieu_luc_den"]) if row.get("hieu_luc_den") else None
    return start is not None and start <= target and (end is None or target < end)


def _rrf_scores(
    dense_order: Sequence[str],
    by_id: Mapping[str, Mapping[str, Any]],
    *,
    rrf_k: int,
    lexical_weight: float,
) -> dict[str, float]:
    lexical_order = sorted(
        dense_order,
        key=lambda key: (-float(by_id[key]["lexical_score"]), key),
    )
    scores: dict[str, float] = {}
    for rank, key in enumerate(dense_order, 1):
        scores[key] = scores.get(key, 0.0) + 1.0 / (rrf_k + rank)
    for rank, key in enumerate(lexical_order, 1):
        scores[key] = scores.get(key, 0.0) + lexical_weight / (rrf_k + rank)
    return scores


def _global_order(
    dense_order: Sequence[str],
    by_id: Mapping[str, Mapping[str, Any]],
    *,
    rrf_k: int,
    lexical_weight: float,
) -> tuple[list[str], dict[str, float]]:
    scores = _rrf_scores(
        dense_order,
        by_id,
        rrf_k=rrf_k,
        lexical_weight=lexical_weight,
    )
    order = sorted(
        dense_order,
        key=lambda key: (-scores[key], str(by_id[key]["dieu_id"]), key),
    )
    return order, scores


def article_representatives(candidates: Sequence[Mapping[str, Any]]) -> list[str]:
    ordered = sorted(
        candidates,
        key=lambda row: (-float(row["dense_score"]), str(row["version_id"])),
    )
    seen: set[str] = set()
    result: list[str] = []
    for row in ordered:
        dieu_id = str(row["dieu_id"])
        if dieu_id not in seen:
            seen.add(dieu_id)
            result.append(str(row["version_id"]))
    return result


def unique_tail(
    selected: str,
    ranked_pool: Sequence[str],
    dense_unique: Sequence[str],
    by_id: Mapping[str, Mapping[str, Any]],
) -> list[str]:
    seen = {str(by_id[selected]["dieu_id"])}
    output = [selected]
    for key in [*ranked_pool, *dense_unique]:
        dieu_id = str(by_id[key]["dieu_id"])
        if dieu_id not in seen:
            seen.add(dieu_id)
            output.append(key)
    return output


def positive_title_bm25_nominee(
    query_text: str,
    dieu_ids: Sequence[str],
    titles: Mapping[str, str],
) -> tuple[str | None, dict[str, float]]:
    tokenized = [tokenize(titles.get(dieu_id, "")) for dieu_id in dieu_ids]
    if not any(tokenized):
        return None, {dieu_id: 0.0 for dieu_id in dieu_ids}
    scores = np.asarray(BM25Okapi(tokenized).get_scores(tokenize(query_text)), dtype=float)
    by_dieu = {
        dieu_id: float(score)
        for dieu_id, score in zip(dieu_ids, scores, strict=True)
    }
    if not len(scores) or float(scores.max()) <= 0.0:
        return None, by_dieu
    nominee = sorted(dieu_ids, key=lambda dieu_id: (-by_dieu[dieu_id], dieu_id))[0]
    return nominee, by_dieu


def swap_top1(
    order: Sequence[str],
    nominee_dieu: str | None,
    by_id: Mapping[str, Mapping[str, Any]],
    *,
    allow: bool,
    output_top_k: int = 5,
) -> list[str]:
    result = list(order)
    if not allow or nominee_dieu is None:
        return result
    position = next(
        (
            index
            for index, key in enumerate(result[:output_top_k])
            if str(by_id[key]["dieu_id"]) == nominee_dieu
        ),
        None,
    )
    if position is not None:
        result[0], result[position] = result[position], result[0]
    return result


def triple_consensus_allowed(
    *,
    selection_reason: str,
    body_nominee: str,
    title_colbert_nominee: str | None,
    title_bm25_nominee: str | None,
    authority_evidence_reasons: Sequence[str],
) -> bool:
    return (
        selection_reason not in set(authority_evidence_reasons)
        and body_nominee == title_colbert_nominee
        and body_nominee == title_bm25_nominee
    )


class Round18OnDemandRetrievalTools:
    """Exact experimental ranker plus unchanged graph expansion."""

    def __init__(
        self,
        runtime: Any,
        profile: Phase15Round18Profile,
    ) -> None:
        self._runtime = runtime
        self.profile = profile
        validate_phase15_round18_profile(profile)
        if runtime.config.embedding_device != profile.device:
            raise RetrievalAgentError("Round-18 profile device differs from Phase 7")

        self.metadata = read_jsonl(_project_path(profile.artifacts["retrieval_metadata"].path))
        self.matrix = np.load(
            _project_path(profile.artifacts["vectors"].path),
            mmap_mode="r",
            allow_pickle=False,
        )
        if self.matrix.shape[0] != len(self.metadata):
            raise RetrievalAgentError("Round-18 matrix/metadata row mismatch")
        self.raw_text = load_owner_raw_text()
        self.tokenized = {
            owner_id: tokenize(text) for owner_id, text in self.raw_text.items()
        }
        self.titles = self._load_titles()
        self.version_meta = {
            str(row["version_id"]): row for row in self.metadata
        }
        self.authority = self._load_authority()
        self.model, self.head, self.tokenizer = self._load_colbert_components()
        self.last_trace: Round18Trace | None = None

    def _load_titles(self) -> dict[str, str]:
        titles: dict[str, str] = {}
        for row in read_jsonl(_project_path(self.profile.artifacts["hierarchy_nodes"].path)):
            if row.get("node_type") == "Dieu":
                titles[str(row["id"])] = str(
                    row.get(self.profile.fixed_parameters.title_field) or ""
                ).strip()
        return titles

    def _load_authority(
        self,
    ) -> tuple[dict[str, dict[str, Any]], dict[str, set[str]], dict[str, set[str]]]:
        rows = read_jsonl(
            _project_path(self.profile.artifacts["raw_document_metadata"].path)
        )
        by_doc = {str(row["doc_name"]): row for row in rows}
        by_number: dict[str, set[str]] = defaultdict(set)
        for doc_name, row in by_doc.items():
            for number in row.get("doc_number_list", []):
                by_number[_canonical_instrument(str(number))].add(doc_name)

        by_alias: dict[str, set[str]] = defaultdict(set)
        core = load_yaml(_project_path(self.profile.artifacts["core_documents"].path))
        for item in core.get("documents", []):
            docs = by_number.get(_canonical_instrument(str(item["canonical_number"])), set())
            parts = [
                part
                for part in str(item["key"]).split("_")
                if not part.isdigit() and not re.fullmatch(r"\d{4}", part)
            ]
            alias = _fold(" ".join(parts))
            if len(alias.split()) >= 3 and not alias.startswith("nghi dinh "):
                by_alias[alias].update(docs)
        for doc_name, row in by_doc.items():
            descriptor = _fold(f"{row.get('legal_type', '')} {row.get('title', '')}")
            descriptor = re.sub(r"\bso$", "", descriptor).strip()
            if len(descriptor.split()) >= 3:
                by_alias[descriptor].add(doc_name)
        return by_doc, by_number, by_alias

    def _load_colbert_components(self) -> tuple[Any, Any, Any]:
        try:
            import torch
        except ImportError as error:
            raise RetrievalAgentError("Round-18 on-demand mode requires PyTorch") from error
        if not torch.cuda.is_available():
            raise RetrievalAgentError("Round-18 on-demand CUDA is unavailable")
        cache_path = model_cache_path(self._runtime.embedding_config)
        head_path = cache_path / self.profile.model.colbert_head_filename
        if not head_path.is_file() or sha256_file(head_path) != (
            self.profile.model.colbert_head_sha256
        ):
            raise RetrievalAgentError("Round-18 pinned ColBERT head is missing or drifted")

        try:
            transformer_module = self._runtime.embedding_model[0]
            model = transformer_module.auto_model
            tokenizer = self._runtime.embedding_model.tokenizer
        except (AttributeError, KeyError, TypeError) as error:
            raise RetrievalAgentError(
                "Round-18 cannot reuse the Phase 7 SentenceTransformer backbone"
            ) from error
        state = torch.load(head_path, map_location="cpu", weights_only=True)
        output_dim, input_dim = state["weight"].shape
        head = torch.nn.Linear(input_dim, output_dim)
        head.load_state_dict(state)
        head = head.to(device=self.profile.device, dtype=next(model.parameters()).dtype)
        model.eval()
        head.eval()
        return model, head, tokenizer

    def _resolve_identity_docs(self, query_text: str) -> set[str]:
        by_doc, by_number, by_alias = self.authority
        numbers = [
            _canonical_instrument(match.group(0))
            for match in _INSTRUMENT_RE.finditer(query_text)
        ]
        identity_docs: set[str] = set()
        for number in numbers:
            identity_docs.update(by_number.get(number, set()))
        folded = _fold(query_text)
        aliases = sorted(
            alias
            for alias in by_alias
            if re.search(rf"(?:^| ){re.escape(alias)}(?: |$)", folded)
        )
        if not identity_docs:
            for alias in aliases:
                identity_docs.update(by_alias[alias])
        return identity_docs & set(by_doc)

    def _choose_selected(
        self,
        query_text: str,
        dense: Sequence[str],
        global_order: Sequence[str],
        by_id: Mapping[str, Mapping[str, Any]],
    ) -> tuple[str, str, list[str]]:
        doc_meta, _, _ = self.authority
        identity_docs = self._resolve_identity_docs(query_text)
        identity_order = (
            [key for key in dense if by_id[key]["source_doc_name"] in identity_docs]
            + [key for key in dense if by_id[key]["source_doc_name"] not in identity_docs]
            if identity_docs
            else list(dense)
        )
        dense_key, global_key = dense[0], global_order[0]
        if dense_key == global_key:
            nominee, reason = dense_key, "same_nominee"
        else:
            dense_status = str(self.version_meta[dense_key]["temporal_status"])
            global_status = str(self.version_meta[global_key]["temporal_status"])
            if (dense_status == "verified") != (global_status == "verified"):
                if dense_status == "verified":
                    nominee, reason = dense_key, "verified_dense"
                else:
                    nominee, reason = global_key, "verified_global"
            else:
                dense_type = str(
                    doc_meta.get(str(by_id[dense_key]["source_doc_name"]), {}).get(
                        "doc_type", ""
                    )
                )
                global_type = str(
                    doc_meta.get(str(by_id[global_key]["source_doc_name"]), {}).get(
                        "doc_type", ""
                    )
                )
                if dense_type in _HIGH_TYPES and global_type in _LOW_TYPES:
                    nominee, reason = dense_key, "hierarchy_dense"
                elif global_type in _HIGH_TYPES and dense_type in _LOW_TYPES:
                    nominee, reason = global_key, "hierarchy_global"
                else:
                    nominee, reason = dense_key, "dense_fallback"
        if identity_docs:
            return identity_order[0], "identity", identity_order
        return nominee, reason, identity_order

    def _encode_colbert(self, texts: Sequence[str]) -> list[Any]:
        import torch
        import torch.nn.functional as functional

        normalized = [
            normalize_embedding_text(text, self._runtime.embedding_config)
            if text.strip()
            else None
            for text in texts
        ]
        outputs: list[Any] = [None] * len(texts)
        positions = [index for index, text in enumerate(normalized) if text is not None]
        batch_size = self.profile.fixed_parameters.colbert_batch_size
        for offset in range(0, len(positions), batch_size):
            batch_positions = positions[offset : offset + batch_size]
            batch = [normalized[index] for index in batch_positions]
            encoded = self.tokenizer(
                batch,
                padding=True,
                truncation=True,
                max_length=self.profile.fixed_parameters.max_tokens,
                return_token_type_ids=False,
                return_tensors="pt",
            )
            encoded = {key: value.to(self.profile.device) for key, value in encoded.items()}
            with torch.inference_mode():
                hidden = self.model(**encoded).last_hidden_state
                vectors = functional.normalize(self.head(hidden[:, 1:]), dim=-1)
            lengths = encoded["attention_mask"].sum(dim=1).detach().cpu().tolist()
            for position, vector, length in zip(
                batch_positions, vectors, lengths, strict=True
            ):
                outputs[position] = vector[: int(length) - 1]
        empty = torch.zeros(
            (0, int(self.head.out_features)),
            dtype=next(self.model.parameters()).dtype,
            device=self.profile.device,
        )
        return [empty if output is None else output for output in outputs]

    @staticmethod
    def _colbert_scores(
        query_vector: Any,
        keys: Sequence[str],
        passages: Sequence[Any],
    ) -> dict[str, float]:
        import torch

        lengths = [len(value) for value in passages]
        nonempty = [value for value in passages if len(value)]
        if not len(query_vector) or not nonempty:
            return {key: 0.0 for key in keys}
        joined = torch.cat(nonempty, dim=0)
        similarity = query_vector.to(dtype=joined.dtype) @ joined.T
        tensors: list[Any] = []
        positions: list[int] = []
        cursor = 0
        for position, length in enumerate(lengths):
            if length:
                tensors.append(
                    similarity[:, cursor : cursor + length].max(dim=1).values.mean().float()
                )
                positions.append(position)
                cursor += length
        host = torch.stack(tensors).cpu().tolist()
        values = [0.0] * len(keys)
        for position, value in zip(positions, host, strict=True):
            values[position] = float(value)
        return dict(zip(keys, values, strict=True))

    def retrieve(
        self,
        query: str,
        *,
        domain: str,
        as_of_date: str | None,
    ) -> list[RetrievalHit]:
        parameters = self.profile.fixed_parameters
        vector = np.asarray(
            embed_question(
                query,
                self._runtime.embedding_model,
                self._runtime.embedding_config,
                device=self.profile.device,
            ),
            dtype=np.float32,
        )
        eligible = [
            index
            for index, row in enumerate(self.metadata)
            if domain in row["domain_labels"]
            and _temporal_eligible(row, as_of_date, self._runtime.neo4j_config)
        ]
        if not eligible:
            raise RetrievalAgentError("Round-18 has no eligible candidates")
        row_numbers = np.asarray(eligible, dtype=np.int64)
        dense_scores = np.asarray(self.matrix[row_numbers] @ vector, dtype=np.float32)
        tokenized = [
            self.tokenized.get(str(self.metadata[index]["owner_id"]), [])
            for index in eligible
        ]
        lexical_scores = (
            np.asarray(BM25Okapi(tokenized).get_scores(tokenize(query)), dtype=float)
            if any(tokenized)
            else np.zeros(len(eligible), dtype=float)
        )
        candidates: list[dict[str, Any]] = []
        for row_number, dense_score, lexical_score in zip(
            eligible, dense_scores, lexical_scores, strict=True
        ):
            metadata = self.metadata[row_number]
            candidates.append(
                {
                    "row": row_number,
                    "version_id": str(metadata["version_id"]),
                    "owner_id": str(metadata["owner_id"]),
                    "dieu_id": str(metadata["dieu_id"]),
                    "source_doc_name": str(metadata["source_doc_name"]),
                    "dense_score": float(dense_score),
                    "lexical_score": float(lexical_score),
                }
            )
        by_id = {row["version_id"]: row for row in candidates}
        dense = [
            row["version_id"]
            for row in sorted(
                candidates,
                key=lambda row: (-float(row["dense_score"]), row["version_id"]),
            )
        ]
        global_order, rrf_scores = _global_order(
            dense,
            by_id,
            rrf_k=parameters.rrf_k,
            lexical_weight=parameters.lexical_weight,
        )
        selected, selection_reason, _ = self._choose_selected(
            query, dense, global_order, by_id
        )
        dense_unique = article_representatives(candidates)
        pool = dense_unique[: parameters.article_pool_k]
        if len(pool) < parameters.output_top_k:
            raise RetrievalAgentError("Round-18 unique-Điều pool is too small")

        texts = [query]
        texts.extend(self.raw_text.get(by_id[key]["owner_id"], "") for key in pool)
        dieu_ids = [str(by_id[key]["dieu_id"]) for key in pool]
        texts.extend(self.titles.get(dieu_id, "") for dieu_id in dieu_ids)
        encoded = self._encode_colbert(texts)
        query_token_vector = encoded[0]
        body_vectors = encoded[1 : 1 + len(pool)]
        title_vectors = encoded[1 + len(pool) :]
        body_scores = self._colbert_scores(query_token_vector, pool, body_vectors)
        body_rank = sorted(pool, key=lambda key: (-body_scores[key], key))
        baseline = unique_tail(selected, body_rank, dense_unique, by_id)

        title_scores = self._colbert_scores(query_token_vector, dieu_ids, title_vectors)
        titled = [dieu_id for dieu_id in dieu_ids if self.titles.get(dieu_id)]
        title_nominee = (
            sorted(titled, key=lambda dieu_id: (-title_scores[dieu_id], dieu_id))[0]
            if titled
            else None
        )
        body_nominee = str(by_id[body_rank[0]]["dieu_id"])
        bm25_nominee, _ = positive_title_bm25_nominee(query, dieu_ids, self.titles)
        evidence_guard = selection_reason in set(parameters.authority_evidence_reasons)
        triple = triple_consensus_allowed(
            selection_reason=selection_reason,
            body_nominee=body_nominee,
            title_colbert_nominee=title_nominee,
            title_bm25_nominee=bm25_nominee,
            authority_evidence_reasons=parameters.authority_evidence_reasons,
        )
        final_order = swap_top1(
            baseline,
            body_nominee,
            by_id,
            allow=triple,
            output_top_k=parameters.output_top_k,
        )
        baseline_top = baseline[: parameters.output_top_k]
        final_top = final_order[: parameters.output_top_k]
        baseline_dieu = tuple(str(by_id[key]["dieu_id"]) for key in baseline_top)
        final_dieu = tuple(str(by_id[key]["dieu_id"]) for key in final_top)
        invariant = set(baseline_dieu) == set(final_dieu)
        if not invariant:
            raise RetrievalAgentError("Round-18 top-five-set invariant failed")
        if len(set(final_dieu)) != len(final_dieu):
            raise RetrievalAgentError("Round-18 unique-Điều invariant failed")
        if any(key not in by_id for key in final_top):
            raise RetrievalAgentError("Round-18 candidate membership invariant failed")

        self.last_trace = Round18Trace(
            selection_reason=selection_reason,
            baseline_version_ids=tuple(baseline_top),
            final_version_ids=tuple(final_top),
            baseline_dieu_ids=baseline_dieu,
            final_dieu_ids=final_dieu,
            body_nominee_dieu_id=body_nominee,
            title_colbert_nominee_dieu_id=title_nominee,
            title_bm25_nominee_dieu_id=bm25_nominee,
            authority_evidence_guard=evidence_guard,
            triple_consensus=triple,
            swapped=tuple(baseline_top) != tuple(final_top),
            top5_set_invariant=invariant,
        )
        return [
            RetrievalHit(
                dieu_id=str(by_id[key]["dieu_id"]),
                owner_id=str(by_id[key]["owner_id"]),
                version_id=key,
                source_doc_name=str(by_id[key]["source_doc_name"]),
                score=float(rrf_scores[key]),
            )
            for key in final_top
        ]

    def expand(self, hits: Sequence[RetrievalHit], *, as_of_date: str | None) -> Any:
        return self._runtime.graph.expand(hits, as_of_date=as_of_date)


class Phase15Round18RetrievalRuntime(Phase15CompatibilityRetrievalRuntime):
    """Compatibility retrieval-agent graph with exact Round-18 tools."""

    def __init__(
        self,
        compatibility_profile: Phase15CompatibilityProfile | None = None,
        round18_profile: Phase15Round18Profile | None = None,
    ) -> None:
        super().__init__(compatibility_profile)
        self.round18_profile = round18_profile or load_phase15_round18_profile()
        self.tools = Round18OnDemandRetrievalTools(self.phase7, self.round18_profile)
        self.runtime_contract_hash = canonical_json_hash(
            {
                "base_retrieval_runtime_contract_hash": self.runtime_contract_hash,
                "round18_profile_id": self.round18_profile.profile_id,
                "retrieval_profile": "round18_experimental",
            }
        )
        self.planner = OllamaRetrievalPlanner(self.config)
        source_spec = self.config.input_contract.artifacts[
            self.config.source_descriptor_artifact
        ]
        self.source_descriptors = load_source_descriptors(
            _project_path(source_spec.path),
            self.config.budgets.max_source_descriptor_chars,
        )
        # Title-only variant for citation display -- see phase15_compatibility.py.
        self.document_titles = _load_document_titles(_project_path(source_spec.path))
        self.subgraph = RetrievalEvidenceSubgraph(
            self.config,
            self.phase7.config,
            self.tools,
            self.planner,
            runtime_contract_hash=self.runtime_contract_hash,
            source_descriptors=self.source_descriptors,
        )
        self.experimental_stack_id = canonical_json_hash(
            {
                "compatibility_profile_id": self.compatibility_profile.profile_id,
                "round18_profile_id": self.round18_profile.profile_id,
                "retrieval_runtime_contract_hash": self.runtime_contract_hash,
            }
        )


class Phase15Round18VerificationRuntime(VerificationRuntime):
    def __init__(
        self,
        compatibility_profile: Phase15CompatibilityProfile | None = None,
        round18_profile: Phase15Round18Profile | None = None,
    ) -> None:
        self.config = load_verification_config()
        self.gold = load_verification_gold()
        self.retrieval_runtime = Phase15Round18RetrievalRuntime(
            compatibility_profile,
            round18_profile,
        )
        self.runtime_contract_hash = verification_contract_hash(
            self.config,
            retrieval_runtime_contract_hash=self.retrieval_runtime.runtime_contract_hash,
        )
        neo4j_config = self.retrieval_runtime.phase7.neo4j_config
        phase7_config = self.retrieval_runtime.phase7.config
        self.checker = VerificationChecker(
            self.retrieval_runtime.phase7.store,
            neo4j_config,
            dated_required_status=neo4j_config.retrieval.dated_required_status,
            allowed_undated_statuses=phase7_config.safety.allowed_undated_temporal_statuses,
        )


class Phase15Round18SpecialistRuntime(SpecialistRuntime):
    """Labor specialist using the explicit experimental retrieval profile."""

    def __init__(
        self,
        *,
        numeric_calculator_enabled: bool = False,
        compatibility_profile: Phase15CompatibilityProfile | None = None,
        round18_profile: Phase15Round18Profile | None = None,
    ) -> None:
        configured_backend = os.getenv("LLM_BACKEND", "ollama").strip().casefold()
        if configured_backend not in {"", "ollama", "deepseek"}:
            raise RetrievalAgentError(
                "Phase 15.1 Round-18 requires LLM_BACKEND=ollama or deepseek"
            )
        self.numeric_calculator_enabled = numeric_calculator_enabled
        self.config = load_specialist_config()
        self.gold = load_specialist_gold()
        self.fact_catalog = load_fact_catalog()
        self.labor_formulas = None
        if numeric_calculator_enabled:
            overlay = load_numeric_calculator_overlay()
            self.labor_formulas = load_labor_formulas()
            self.config = self.config.model_copy(
                update={
                    "checklist": self.config.checklist.model_copy(
                        update={"numeric_formula_routes": overlay.numeric_formula_routes}
                    )
                }
            )
        self.verification_runtime = Phase15Round18VerificationRuntime(
            compatibility_profile or load_phase15_compatibility_profile(),
            round18_profile or load_phase15_round18_profile(),
        )
        live_digest = self.verification_runtime.retrieval_runtime.phase7.generator_manifest.get(
            "digest"
        )
        if self.config.generator_digest != live_digest:
            self.verification_runtime.close()
            raise RetrievalAgentError("Phase 15.1 generator digest differs from live Ollama")
        validate_fact_catalog_against_graph(
            self.fact_catalog,
            store=self.verification_runtime.retrieval_runtime.phase7.store,
        )
        self.runtime_contract_hash = specialist_contract_hash(
            self.config,
            verification_contract_hash=self.verification_runtime.runtime_contract_hash,
            numeric_calculator_enabled=numeric_calculator_enabled,
        )
        self.experimental_stack_id = canonical_json_hash(
            {
                "retrieval_stack_id": (
                    self.verification_runtime.retrieval_runtime.experimental_stack_id
                ),
                "specialist_runtime_contract_hash": self.runtime_contract_hash,
                "specialist_name": SPECIALIST_NAME,
            }
        )
        self.relevance_planner = OllamaRelevancePlanner(self.config)
        self.conclude_planner = OllamaConcludePlanner(self.config)
        self.fact_mapping_planner = OllamaFactMappingPlanner(self.config)

    def invoke(
        self,
        value: SpecialistInput,
        *,
        cache_mode: str = "bypass",
    ) -> SpecialistOutput:
        if cache_mode != "bypass":
            raise RetrievalAgentError("Phase 15.1 Round-18 requires cache_mode=bypass")
        return super().invoke(value, cache_mode="bypass")

    def classify_fact_value(
        self,
        *,
        fact_key: str,
        raw_answer: str,
        cache_mode: str = "bypass",
    ) -> str | None:
        if cache_mode != "bypass":
            raise RetrievalAgentError("Phase 15.1 Round-18 requires cache_mode=bypass")
        return super().classify_fact_value(
            fact_key=fact_key,
            raw_answer=raw_answer,
            cache_mode="bypass",
        )


def build_phase15_specialist_runtime(
    retrieval_profile: str = "baseline_r2",
    *,
    numeric_calculator_enabled: bool = False,
) -> SpecialistRuntime:
    selected = validate_retrieval_profile(retrieval_profile)
    if selected == "baseline_r2":
        from legal_poc.phase15_compatibility import Phase15CompatibilitySpecialistRuntime

        return Phase15CompatibilitySpecialistRuntime(
            numeric_calculator_enabled=numeric_calculator_enabled
        )
    return Phase15Round18SpecialistRuntime(
        numeric_calculator_enabled=numeric_calculator_enabled
    )
