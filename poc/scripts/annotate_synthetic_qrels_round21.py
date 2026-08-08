"""Fail-closed DeepSeek qrel pilot for the frozen Round-20 synthetic pool.

This is a new Round-21 execution. It never imports or reads Round-20 assessor
outputs and contains no Ollama fallback. All generated artifacts are required
to live in the external private holdout directory.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import random
import re
import sys
import time
from collections import Counter, defaultdict
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any

import httpx

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "poc/src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from legal_poc import llm_backend  # noqa: E402

SYNTHETIC_EVALUATOR = Path(__file__).with_name("synthetic_retrieval_evaluator.py")
CONTRACT = ROOT / "document/codex_explore/round-21-deepseek-qrel-contract.md"
ANNOTATION_MANIFEST = "round21_deepseek_annotation_manifest.json"
FAILURE_LEDGER = "round21_deepseek_failure_ledger.jsonl"
SMOKE_FILE = "round21_deepseek_transport_smoke.json"
ADJUDICATED_FILE = "round21_deepseek_adjudicated.jsonl"
ADJUDICATION_MANIFEST = "round21_deepseek_adjudicated_manifest.json"
QREL_SUMMARY = "round21_deepseek_qrel_build_summary.json"

SCIENTIFIC_LABEL = "API_ASSISTED_SYNTHETIC_PILOT"
PROVIDER = "deepseek"
MODEL = "deepseek-v4-flash"
ENDPOINT = "https://api.deepseek.com/v1/chat/completions"
EXPECTED_BUNDLE_ID = "34d72c481a34e2afe6ab266c2a6d07b5fae79dfacc4a30ebd72e3ec0401a80b4"
EXPECTED_QUERY_PACKAGE_ID = "7706bdc94f3e0ba22ecc576212af6a8996f0d06a458ef23aaca0771d86bcc631"
EXPECTED_QUERY_SHA256 = "91401f45e35619692ad85ad13b9d9e2b7cedb1850ccef12dda4c5f0ba83c2a9e"
EXPECTED_POOL_ID = "7be9c395f41f5dfe529a19b977352bf8c2d801103c52f935a729d610bd93da4f"
EXPECTED_POOL_SHA256 = "9672af7e243ad638f0eaf96a7bf0e6674d817fdca426ca695c1064ab26386099"

ROLE_SPECS = {
    "round21_deepseek_assessor_a": {
        "seed": 202608082101,
        "output": "round21_deepseek_assessor_a.jsonl",
        "manifest": "round21_deepseek_assessor_a_manifest.json",
    },
    "round21_deepseek_assessor_b": {
        "seed": 202608082102,
        "output": "round21_deepseek_assessor_b.jsonl",
        "manifest": "round21_deepseek_assessor_b_manifest.json",
    },
    "round21_deepseek_adjudicator": {
        "seed": 202608082103,
        "output": ADJUDICATED_FILE,
        "manifest": ADJUDICATION_MANIFEST,
    },
}
ASSESSORS = (
    "round21_deepseek_assessor_a",
    "round21_deepseek_assessor_b",
)
ADJUDICATOR = "round21_deepseek_adjudicator"
TIMEOUT_SECONDS = 180.0
MAX_TOTAL_ATTEMPTS_PER_REQUEST = 3
ASSESSOR_MAX_TOKENS = 2048
ADJUDICATOR_MAX_TOKENS = 4096
ASSESSOR_EXCERPT_CHARS = 320
ADJUDICATOR_COMPACT_CHARS = 220
ADJUDICATOR_EVIDENCE_CHARS = 1800

SHORT_KEY_RE = re.compile(r"^c[0-9]{3}$")
RAW_ID_RE = re.compile(r"(?<![0-9a-f])[0-9a-f]{64}(?![0-9a-f])")
SENTENCE_RE = re.compile(r"(?<=[.!?;:])\s+|\n+")

ASSESSOR_SYSTEM = """Bạn là assessor độc lập cho một pilot qrel synthetic.
Chỉ dùng query và candidate được cung cấp; candidate đã ẩn retriever, rank và
score. Trùng từ không chứng minh thẩm quyền. Chọn tập quy định nhỏ nhất nhưng
đầy đủ: grade 3 là căn cứ điều chỉnh chính; grade 2 là căn cứ trực tiếp cùng cần
thiết/hỗ trợ bắt buộc; grade 1 chỉ là bối cảnh hữu ích; key bị bỏ qua là grade 0.
Phân biệt chủ thể, hành vi, điều kiện, hậu quả và thời điểm. Không chép hoặc sinh
identifier dài; chỉ dùng short key cNNN. Phải trả đúng một JSON object theo
response_contract, không markdown. Nếu không có căn cứ chính, đặt
manual_research_needed=true; tuyệt đối không bịa."""

ADJUDICATOR_SYSTEM = """Bạn là adjudicator độc lập cho một pilot qrel synthetic.
Bạn phải tự phân xử mọi query từ hai grade-map và candidate đã ẩn hệ thống/rank.
Không bỏ phiếu máy móc. Chọn tập provision nhỏ nhất nhưng đầy đủ theo grade
3/2/1; omitted là 0. Chỉ dùng short key cNNN, không chép hoặc sinh identifier
dài. Mỗi positive phải có trích dẫn tối thiểu chép nguyên văn từ candidate,
lý do thời điểm và lý do relevance. Trả đúng một JSON object theo
response_contract, không markdown; tuyệt đối không bịa."""

ASSESSOR_SCHEMA = {
    "type": "object",
    "required": ["grades", "manual_research_needed", "assessment_note"],
    "additionalProperties": False,
    "properties": {
        "grades": {"type": "object", "additionalProperties": {"enum": [1, 2, 3]}},
        "manual_research_needed": {"type": "boolean"},
        "assessment_note": {"type": "string"},
    },
}

ADJUDICATOR_SCHEMA = {
    "type": "object",
    "required": ["grades", "manual_research_needed", "assessment_note"],
    "additionalProperties": False,
    "properties": {
        "grades": {
            "type": "object",
            "additionalProperties": {
                "type": "object",
                "required": [
                    "grade",
                    "minimal_evidence_quote",
                    "effective_date_rationale",
                    "reason",
                ],
                "additionalProperties": False,
            },
        },
        "manual_research_needed": {"type": "boolean"},
        "assessment_note": {"type": "string"},
    },
}


def import_file(name: str, path: Path) -> Any:
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot import {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


synthetic = import_file("round21_synthetic_evaluator", SYNTHETIC_EVALUATOR)
base = synthetic.base


class AttemptFailure(RuntimeError):
    def __init__(
        self,
        category: str,
        *,
        http_status: int | None = None,
        response_content_sha256: str | None = None,
    ) -> None:
        super().__init__(category)
        self.category = category
        self.http_status = http_status
        self.response_content_sha256 = response_content_sha256


def require_environment() -> str:
    if os.environ.get("LLM_BACKEND") != "deepseek":
        raise RuntimeError("Round 21 requires LLM_BACKEND=deepseek")
    api_key = os.environ.get("DEEPSEEK_API_KEY", "")
    if not api_key:
        raise RuntimeError("Round 21 requires DEEPSEEK_API_KEY")
    if llm_backend.DEEPSEEK_MODEL != MODEL or llm_backend.DEEPSEEK_API_URL != ENDPOINT:
        raise RuntimeError("locked DeepSeek backend constants drifted")
    return api_key


def contains_raw_id(value: Any) -> bool:
    if isinstance(value, str):
        return RAW_ID_RE.search(value.lower()) is not None
    if isinstance(value, Mapping):
        return any(contains_raw_id(key) or contains_raw_id(item) for key, item in value.items())
    if isinstance(value, Sequence) and not isinstance(value, (str, bytes, bytearray)):
        return any(contains_raw_id(item) for item in value)
    return False


def compact_text(query: str, text: str, maximum: int) -> str:
    cleaned = " ".join(text.split())
    if len(cleaned) <= maximum:
        return cleaned
    query_terms = {
        token for token in base.TOKEN_RE.findall(base.normalize_text(query)) if len(token) >= 3
    }
    sentences = [part.strip() for part in SENTENCE_RE.split(text) if part.strip()]
    if not sentences:
        return cleaned[:maximum]
    ranked = sorted(
        enumerate(sentences),
        key=lambda item: (
            -len(query_terms.intersection(base.TOKEN_RE.findall(base.normalize_text(item[1])))),
            item[0],
        ),
    )
    selected: set[int] = {0}
    used = len(sentences[0])
    for index, sentence in ranked:
        if index in selected or used + len(sentence) + 1 > maximum:
            continue
        selected.add(index)
        used += len(sentence) + 1
    return " ".join(sentences[index] for index in sorted(selected))[:maximum]


def short_key_context(
    query: Mapping[str, Any],
    rows: Sequence[Mapping[str, Any]],
    role_id: str,
    maximum: int,
) -> tuple[list[dict[str, Any]], dict[str, Mapping[str, Any]], str]:
    if role_id not in ROLE_SPECS:
        raise ValueError("unknown Round-21 role")
    ordered = list(rows)
    seed = int(ROLE_SPECS[role_id]["seed"])
    random.Random(seed ^ int(str(query["query_key"])[:16], 16)).shuffle(ordered)
    width = max(3, len(str(len(ordered))))
    by_key: dict[str, Mapping[str, Any]] = {}
    payload: list[dict[str, Any]] = []
    mapping_commit: list[dict[str, str]] = []
    for index, row in enumerate(ordered, 1):
        key = f"c{index:0{width}d}"
        by_key[key] = row
        mapping_commit.append({"candidate_key": key, "pool_item_id": str(row["pool_item_id"])})
        payload.append(
            {
                "candidate_key": key,
                "source_document": row["source_doc_name"],
                "dieu_title": row["dieu_title"],
                "provision_text": compact_text(
                    str(query["text"]), str(row["provision_text"]), maximum
                ),
            }
        )
    return payload, by_key, base.object_hash(mapping_commit)


def _validate_common(raw: Mapping[str, Any]) -> tuple[Mapping[str, Any], bool, str]:
    if not isinstance(raw, Mapping):
        raise ValueError("response must be a JSON object")
    expected = {"grades", "manual_research_needed", "assessment_note"}
    if set(raw) != expected:
        raise ValueError("response fields are missing or additional")
    if contains_raw_id(raw):
        raise ValueError("response contains a forbidden raw identifier")
    grades = raw["grades"]
    if not isinstance(grades, Mapping):
        raise ValueError("grades must be an object")
    manual = raw["manual_research_needed"]
    if type(manual) is not bool:
        raise ValueError("manual_research_needed must be boolean")
    note = raw["assessment_note"]
    if not isinstance(note, str):
        raise ValueError("assessment_note must be a string")
    return grades, manual, note.strip()


def validate_assessor_response(raw: Mapping[str, Any], allowed_keys: set[str]) -> dict[str, Any]:
    grades, manual, note = _validate_common(raw)
    clean: dict[str, int] = {}
    for key, grade in grades.items():
        if not isinstance(key, str) or not SHORT_KEY_RE.fullmatch(key) or key not in allowed_keys:
            raise ValueError("unknown or malformed candidate key")
        if type(grade) is not int or grade not in {1, 2, 3}:
            raise ValueError("positive grade must be integer 1..3")
        clean[key] = grade
    if not manual and 3 not in clean.values():
        raise ValueError("grade 3 is required when manual research is false")
    return {
        "grades": {key: clean[key] for key in sorted(clean)},
        "manual_research_needed": manual,
        "assessment_note": note,
    }


def _normalized_quote(value: str) -> str:
    return " ".join(value.split())


def validate_adjudicator_response(
    raw: Mapping[str, Any], by_key: Mapping[str, Mapping[str, Any]]
) -> dict[str, Any]:
    grades, manual, note = _validate_common(raw)
    clean: dict[str, dict[str, Any]] = {}
    evidence_fields = {
        "grade",
        "minimal_evidence_quote",
        "effective_date_rationale",
        "reason",
    }
    for key, decision in grades.items():
        if not isinstance(key, str) or not SHORT_KEY_RE.fullmatch(key) or key not in by_key:
            raise ValueError("unknown or malformed candidate key")
        if not isinstance(decision, Mapping) or set(decision) != evidence_fields:
            raise ValueError("adjudicator positive fields are missing or additional")
        grade = decision["grade"]
        if type(grade) is not int or grade not in {1, 2, 3}:
            raise ValueError("positive grade must be integer 1..3")
        value: dict[str, Any] = {"grade": grade}
        for field in (
            "minimal_evidence_quote",
            "effective_date_rationale",
            "reason",
        ):
            field_value = decision[field]
            if not isinstance(field_value, str) or not field_value.strip():
                raise ValueError(f"positive judgment requires {field}")
            value[field] = field_value.strip()
        quote = _normalized_quote(value["minimal_evidence_quote"])
        full_text = _normalized_quote(str(by_key[key]["provision_text"]))
        if quote not in full_text:
            raise ValueError("minimal evidence quote is not in candidate text")
        clean[key] = value
    if not manual and not any(value["grade"] == 3 for value in clean.values()):
        raise ValueError("grade 3 is required when manual research is false")
    return {
        "grades": {key: clean[key] for key in sorted(clean)},
        "manual_research_needed": manual,
        "assessment_note": note,
    }


def request_contract(
    *, system: str, observation: Mapping[str, Any], max_tokens: int
) -> tuple[dict[str, Any], str]:
    user = json.dumps(observation, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    body = {
        "model": MODEL,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        "response_format": {"type": "json_object"},
        "thinking": {"type": "disabled"},
        "temperature": 0,
        "stream": False,
        "max_tokens": max_tokens,
    }
    contract = {"provider": PROVIDER, "endpoint": ENDPOINT, "body": body}
    return body, base.object_hash(contract)


def _failure_rows(private: Path) -> list[dict[str, Any]]:
    path = private / FAILURE_LEDGER
    return base.read_jsonl(path) if path.exists() else []


def append_failure(
    private: Path,
    *,
    request_hash: str,
    role_id: str,
    query_key: str,
    attempt_number: int,
    failure: AttemptFailure,
) -> None:
    row: dict[str, Any] = {
        "request_hash": request_hash,
        "role_id": role_id,
        "query_key": query_key,
        "attempt_number": attempt_number,
        "failure_category": failure.category,
    }
    if failure.http_status is not None:
        row["http_status"] = failure.http_status
    if failure.response_content_sha256 is not None:
        row["response_content_sha256"] = failure.response_content_sha256
    row["failure_id"] = base.object_hash(row)
    with (private / FAILURE_LEDGER).open("a", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
        handle.flush()


def call_deepseek(
    *,
    private: Path,
    role_id: str,
    query_key: str,
    system: str,
    observation: Mapping[str, Any],
    max_tokens: int,
    validator: Callable[[Mapping[str, Any]], dict[str, Any]],
) -> tuple[dict[str, Any], float, str, str]:
    api_key = require_environment()
    body, request_hash = request_contract(
        system=system, observation=observation, max_tokens=max_tokens
    )
    prior = [row for row in _failure_rows(private) if row.get("request_hash") == request_hash]
    if len(prior) >= MAX_TOTAL_ATTEMPTS_PER_REQUEST:
        raise RuntimeError("identical DeepSeek request exhausted preregistered attempts")
    for attempt_number in range(len(prior) + 1, MAX_TOTAL_ATTEMPTS_PER_REQUEST + 1):
        started = time.perf_counter()
        try:
            try:
                response = httpx.post(
                    ENDPOINT,
                    timeout=TIMEOUT_SECONDS,
                    headers={
                        "Authorization": f"Bearer {api_key}",
                        "Content-Type": "application/json",
                    },
                    json=body,
                )
            except httpx.HTTPError as exc:
                raise AttemptFailure("transport_error") from exc
            if response.status_code != 200:
                raise AttemptFailure("http_non_200", http_status=response.status_code)
            try:
                envelope = response.json()
                choice = envelope["choices"][0]
                response_model = envelope["model"]
                finish_reason = choice["finish_reason"]
                content = choice["message"]["content"]
            except (KeyError, IndexError, TypeError, ValueError) as exc:
                raise AttemptFailure("invalid_api_envelope", http_status=200) from exc
            if response_model != MODEL:
                raise AttemptFailure("model_identity_mismatch", http_status=200)
            if finish_reason != "stop":
                raise AttemptFailure("incomplete_finish_reason", http_status=200)
            if not isinstance(content, str) or not content:
                raise AttemptFailure("missing_response_content", http_status=200)
            content_hash = hashlib.sha256(content.encode("utf-8")).hexdigest()
            try:
                raw = json.loads(content)
            except json.JSONDecodeError as exc:
                raise AttemptFailure(
                    "invalid_json", http_status=200, response_content_sha256=content_hash
                ) from exc
            try:
                clean = validator(raw)
            except (TypeError, ValueError) as exc:
                raise AttemptFailure(
                    "schema_validation_failure",
                    http_status=200,
                    response_content_sha256=content_hash,
                ) from exc
            return clean, time.perf_counter() - started, request_hash, content_hash
        except AttemptFailure as failure:
            append_failure(
                private,
                request_hash=request_hash,
                role_id=role_id,
                query_key=query_key,
                attempt_number=attempt_number,
                failure=failure,
            )
    raise RuntimeError("identical DeepSeek request failed three times; no fallback")


def group_inputs(
    private: Path,
) -> tuple[dict[str, dict[str, Any]], dict[str, list[dict[str, Any]]]]:
    queries = {row["query_key"]: row for row in base.read_jsonl(private / "queries.jsonl")}
    pool: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in base.read_jsonl(private / "assessment_pool.jsonl"):
        pool[row["query_key"]].append(row)
    if set(pool) != set(queries):
        raise RuntimeError("assessment pool/query mismatch")
    return queries, pool


def smoke(private: Path) -> dict[str, Any]:
    private = base.external_private_dir(str(private))
    require_environment()
    path = private / SMOKE_FILE
    if path.exists():
        payload = base.read_json(path)
        claimed = payload.pop("smoke_id")
        actual = base.object_hash(payload)
        payload["smoke_id"] = claimed
        if claimed != actual or payload.get("status") != "TRANSPORT_SMOKE_PASS":
            raise RuntimeError("existing Round-21 smoke artifact is invalid")
        return payload
    candidates = [
        {
            "candidate_key": f"c{index:03d}",
            "object_name": f"vật mẫu {index:03d}",
            "description": (
                "Thẻ kiểm thử hoàn toàn giả. "
                + ("Nhãn chính màu lam." if index == 17 else "Nhãn phụ màu xám.")
            ),
        }
        for index in range(1, 43)
    ]
    observation = {
        "task": (
            "Đây là smoke test transport phi pháp lý. Gán c017 grade 3; có thể bỏ "
            "qua mọi key khác. Chỉ kiểm tra JSON grade-map với đủ 42 candidate."
        ),
        "query": "Vật mẫu nào mang nhãn chính màu lam?",
        "response_contract": ASSESSOR_SCHEMA,
        "candidates": candidates,
    }
    clean, elapsed, request_hash, content_hash = call_deepseek(
        private=private,
        role_id="round21_transport_smoke",
        query_key="round21-nonlegal-smoke",
        system=(
            "Bạn đang kiểm tra JSON transport, không đánh giá luật hay retrieval. "
            "Trả đúng JSON object theo response_contract, không markdown."
        ),
        observation=observation,
        max_tokens=ASSESSOR_MAX_TOKENS,
        validator=lambda raw: validate_assessor_response(
            raw, {row["candidate_key"] for row in candidates}
        ),
    )
    if clean["grades"].get("c017") != 3:
        raise RuntimeError("smoke response did not preserve the explicit c017 grade")
    payload: dict[str, Any] = {
        "schema_version": "21.0",
        "status": "TRANSPORT_SMOKE_PASS",
        "scientific_use": "transport_only_not_retrieval_quality",
        "provider": PROVIDER,
        "model": MODEL,
        "candidate_count": len(candidates),
        "request_hash": request_hash,
        "response_content_sha256": content_hash,
        "elapsed_seconds": elapsed,
        "validated_grade_map": clean,
    }
    payload["smoke_id"] = base.object_hash(payload)
    base.write_json(path, payload)
    return payload


def _role_slot_mapping(metadata: Mapping[str, Any]) -> dict[str, str]:
    assessor_slots = metadata.get("assessor_ids")
    adjudicator_slot = metadata.get("adjudicator_id")
    if not isinstance(assessor_slots, list) or len(assessor_slots) != 2:
        raise RuntimeError("sealed package must declare exactly two assessor role slots")
    if not isinstance(adjudicator_slot, str) or not adjudicator_slot:
        raise RuntimeError("sealed package adjudicator role slot is missing")
    return {
        ASSESSORS[0]: str(assessor_slots[0]),
        ASSESSORS[1]: str(assessor_slots[1]),
        ADJUDICATOR: adjudicator_slot,
    }


def freeze(private: Path) -> dict[str, Any]:
    private = base.external_private_dir(str(private))
    require_environment()
    smoke_result = smoke(private)
    bundle = synthetic.base.verify_bundle()
    pool_manifest = base.verify_assessment_pool(private)
    query_manifest = base.verify_query_seal(private)
    if bundle["bundle_id"] != EXPECTED_BUNDLE_ID:
        raise RuntimeError("synthetic evaluator bundle ID drift")
    if query_manifest["query_package_id"] != EXPECTED_QUERY_PACKAGE_ID:
        raise RuntimeError("query package ID drift")
    if pool_manifest["assessment_pool_id"] != EXPECTED_POOL_ID:
        raise RuntimeError("assessment pool ID drift")
    if base.sha256_file(private / "queries.jsonl") != EXPECTED_QUERY_SHA256:
        raise RuntimeError("query file hash drift")
    if base.sha256_file(private / "assessment_pool.jsonl") != EXPECTED_POOL_SHA256:
        raise RuntimeError("assessment pool hash drift")
    path = private / ANNOTATION_MANIFEST
    if path.exists():
        raise RuntimeError("Round-21 annotation is already frozen")
    metadata = base.read_json(private / "package_metadata.json")
    payload: dict[str, Any] = {
        "schema_version": "21.0",
        "status": "ROUND21_DEEPSEEK_ANNOTATION_FROZEN_BEFORE_POOL_LABELING",
        "scientific_label": SCIENTIFIC_LABEL,
        "bundle_id": bundle["bundle_id"],
        "query_package_id": query_manifest["query_package_id"],
        "query_manifest_sha256": base.sha256_file(private / "query_manifest.json"),
        "queries_sha256": EXPECTED_QUERY_SHA256,
        "assessment_pool_id": pool_manifest["assessment_pool_id"],
        "assessment_pool_sha256": EXPECTED_POOL_SHA256,
        "script_sha256": base.sha256_file(Path(__file__)),
        "contract_sha256": base.sha256_file(CONTRACT),
        "smoke_sha256": base.sha256_file(private / SMOKE_FILE),
        "smoke_id": smoke_result["smoke_id"],
        "provider": {
            "name": PROVIDER,
            "model": MODEL,
            "endpoint": ENDPOINT,
            "thinking": "disabled",
            "response_format": {"type": "json_object"},
            "temperature": 0,
            "model_digest_available": False,
            "request_seed_supported": False,
            "determinism_guaranteed": False,
            "official_sealed_reproducibility_claim": False,
        },
        "role_seeds": {role: int(spec["seed"]) for role, spec in ROLE_SPECS.items()},
        "sealed_role_slot_mapping": _role_slot_mapping(metadata),
        "prompts": {
            "assessor_sha256": hashlib.sha256(ASSESSOR_SYSTEM.encode()).hexdigest(),
            "adjudicator_sha256": hashlib.sha256(ADJUDICATOR_SYSTEM.encode()).hexdigest(),
        },
        "schemas": {
            "assessor_sha256": base.object_hash(ASSESSOR_SCHEMA),
            "adjudicator_sha256": base.object_hash(ADJUDICATOR_SCHEMA),
        },
        "transport": {
            "timeout_seconds": TIMEOUT_SECONDS,
            "max_total_identical_attempts_per_request": MAX_TOTAL_ATTEMPTS_PER_REQUEST,
            "assessor_max_tokens": ASSESSOR_MAX_TOKENS,
            "adjudicator_max_tokens": ADJUDICATOR_MAX_TOKENS,
            "assessor_excerpt_chars": ASSESSOR_EXCERPT_CHARS,
            "adjudicator_compact_chars": ADJUDICATOR_COMPACT_CHARS,
            "adjudicator_evidence_chars": ADJUDICATOR_EVIDENCE_CHARS,
            "cache_mode": "bypass_no_repository_cache",
            "fallback": None,
        },
    }
    payload["annotation_freeze_id"] = base.object_hash(payload)
    base.write_json(path, payload)
    return payload


def verify_freeze(private: Path) -> dict[str, Any]:
    private = base.external_private_dir(str(private))
    require_environment()
    path = private / ANNOTATION_MANIFEST
    if not path.is_file():
        raise FileNotFoundError("Round-21 annotation is not frozen")
    payload = base.read_json(path)
    claimed = payload.pop("annotation_freeze_id")
    actual = base.object_hash(payload)
    payload["annotation_freeze_id"] = claimed
    if claimed != actual:
        raise RuntimeError("Round-21 annotation manifest self-hash mismatch")
    bundle = synthetic.base.verify_bundle()
    pool_manifest = base.verify_assessment_pool(private)
    query_manifest = base.verify_query_seal(private)
    checks = {
        "bundle_id": bundle["bundle_id"],
        "query_package_id": query_manifest["query_package_id"],
        "query_manifest_sha256": base.sha256_file(private / "query_manifest.json"),
        "queries_sha256": base.sha256_file(private / "queries.jsonl"),
        "assessment_pool_id": pool_manifest["assessment_pool_id"],
        "assessment_pool_sha256": base.sha256_file(private / "assessment_pool.jsonl"),
        "script_sha256": base.sha256_file(Path(__file__)),
        "contract_sha256": base.sha256_file(CONTRACT),
        "smoke_sha256": base.sha256_file(private / SMOKE_FILE),
    }
    for field, expected in checks.items():
        if payload.get(field) != expected:
            raise RuntimeError(f"Round-21 annotation freeze drift: {field}")
    return payload


def assessor_observation(
    query: Mapping[str, Any], candidates: Sequence[Mapping[str, Any]]
) -> dict[str, Any]:
    return {
        "task": "Đánh giá relevance pháp lý; chỉ ghi positive grade 1-3.",
        "query": {
            "domain": query["domain"],
            "as_of_date": query.get("as_of_date"),
            "text": query["text"],
        },
        "grade_definition": {
            "3": "primary governing authority",
            "2": "jointly necessary or direct support",
            "1": "useful legal context",
            "omitted": "grade 0",
        },
        "response_contract": ASSESSOR_SCHEMA,
        "candidates": candidates,
    }


def _validate_row_id(row: Mapping[str, Any]) -> None:
    value = dict(row)
    claimed = value.pop("row_id", None)
    if claimed != base.object_hash(value):
        raise RuntimeError("persisted Round-21 row self-hash mismatch")


def _read_unique_rows(path: Path, role_id: str) -> dict[str, dict[str, Any]]:
    if not path.exists():
        return {}
    rows: dict[str, dict[str, Any]] = {}
    for row in base.read_jsonl(path):
        _validate_row_id(row)
        key = row.get("query_key")
        if row.get("role_id") != role_id or not isinstance(key, str) or key in rows:
            raise RuntimeError("invalid or duplicate persisted Round-21 row")
        rows[key] = row
    return rows


def _verify_completed_output(private: Path, role_id: str) -> dict[str, Any] | None:
    spec = ROLE_SPECS[role_id]
    manifest_path = private / str(spec["manifest"])
    if not manifest_path.exists():
        return None
    manifest = base.read_json(manifest_path)
    id_field = "adjudication_run_id" if role_id == ADJUDICATOR else "assessor_run_id"
    claimed = manifest.pop(id_field, None)
    actual = base.object_hash(manifest)
    manifest[id_field] = claimed
    if claimed != actual:
        raise RuntimeError("completed Round-21 manifest self-hash mismatch")
    output_path = private / str(spec["output"])
    if manifest.get("output_sha256") != base.sha256_file(output_path):
        raise RuntimeError("completed Round-21 output drift")
    return manifest


def assess(private: Path, role_id: str) -> dict[str, Any]:
    frozen = verify_freeze(private)
    if role_id not in ASSESSORS:
        raise ValueError("unknown assessor")
    completed = _verify_completed_output(private, role_id)
    if completed is not None:
        return completed
    queries, pool = group_inputs(private)
    spec = ROLE_SPECS[role_id]
    output_path = private / str(spec["output"])
    existing = _read_unique_rows(output_path, role_id)
    with output_path.open("a", encoding="utf-8", newline="\n") as handle:
        for index, key in enumerate(sorted(queries), 1):
            query = queries[key]
            candidates, by_short, mapping_hash = short_key_context(
                query, pool[key], role_id, ASSESSOR_EXCERPT_CHARS
            )
            observation = assessor_observation(query, candidates)
            _, expected_request_hash = request_contract(
                system=ASSESSOR_SYSTEM,
                observation=observation,
                max_tokens=ASSESSOR_MAX_TOKENS,
            )
            if key in existing:
                row = existing[key]
                if row.get("request_hash") != expected_request_hash:
                    raise RuntimeError("persisted assessor request hash drift")
                if row.get("mapping_hash") != mapping_hash:
                    raise RuntimeError("persisted assessor short-key mapping drift")
                validate_assessor_response(
                    {
                        "grades": row.get("grades"),
                        "manual_research_needed": row.get("manual_research_needed"),
                        "assessment_note": row.get("assessment_note"),
                    },
                    set(by_short),
                )
                continue
            clean, elapsed, request_hash, content_hash = call_deepseek(
                private=private,
                role_id=role_id,
                query_key=key,
                system=ASSESSOR_SYSTEM,
                observation=observation,
                max_tokens=ASSESSOR_MAX_TOKENS,
                validator=lambda raw, keys=set(by_short): validate_assessor_response(raw, keys),
            )
            result: dict[str, Any] = {
                "query_key": key,
                "role_id": role_id,
                "request_hash": request_hash,
                "response_content_sha256": content_hash,
                "mapping_hash": mapping_hash,
                "elapsed_seconds": elapsed,
                **clean,
            }
            result["row_id"] = base.object_hash(result)
            handle.write(json.dumps(result, ensure_ascii=False, sort_keys=True) + "\n")
            handle.flush()
            print(
                f"[{role_id}] {index}/{len(queries)} {key[:10]} "
                f"positives={len(clean['grades'])} elapsed={elapsed:.2f}s",
                flush=True,
            )
    rows = _read_unique_rows(output_path, role_id)
    if set(rows) != set(queries):
        raise RuntimeError("assessor output is incomplete")
    payload: dict[str, Any] = {
        "schema_version": "21.0",
        "status": "ROUND21_INDEPENDENT_ASSESSOR_COMPLETE",
        "annotation_freeze_id": frozen["annotation_freeze_id"],
        "role_id": role_id,
        "candidate_order_seed": int(spec["seed"]),
        "queries": len(rows),
        "queries_without_grade3": sum(3 not in row["grades"].values() for row in rows.values()),
        "positive_judgments": sum(len(row["grades"]) for row in rows.values()),
        "output_sha256": base.sha256_file(output_path),
        "output_size": output_path.stat().st_size,
    }
    payload["assessor_run_id"] = base.object_hash(payload)
    base.write_json(private / str(spec["manifest"]), payload)
    return payload


def _pool_ids_from_assessor_row(
    row: Mapping[str, Any], by_short: Mapping[str, Mapping[str, Any]]
) -> dict[str, int]:
    return {str(by_short[key]["pool_item_id"]): int(grade) for key, grade in row["grades"].items()}


def adjudicate(private: Path) -> dict[str, Any]:
    frozen = verify_freeze(private)
    assessor_manifests = []
    for role_id in ASSESSORS:
        manifest = _verify_completed_output(private, role_id)
        if manifest is None:
            raise RuntimeError(f"assessor is incomplete: {role_id}")
        assessor_manifests.append(manifest)
    completed = _verify_completed_output(private, ADJUDICATOR)
    if completed is not None:
        return completed
    queries, pool = group_inputs(private)
    assessor_rows = {
        role_id: _read_unique_rows(private / str(ROLE_SPECS[role_id]["output"]), role_id)
        for role_id in ASSESSORS
    }
    output_path = private / ADJUDICATED_FILE
    existing = _read_unique_rows(output_path, ADJUDICATOR)
    with output_path.open("a", encoding="utf-8", newline="\n") as handle:
        for index, key in enumerate(sorted(queries), 1):
            query = queries[key]
            compact_candidates, by_adj_key, mapping_hash = short_key_context(
                query, pool[key], ADJUDICATOR, ADJUDICATOR_COMPACT_CHARS
            )
            pool_to_adj = {
                str(row["pool_item_id"]): short_key for short_key, row in by_adj_key.items()
            }
            translated: dict[str, dict[str, Any]] = {}
            union_pool_ids: set[str] = set()
            for role_id in ASSESSORS:
                _, by_assessor_key, _ = short_key_context(
                    query, pool[key], role_id, ASSESSOR_EXCERPT_CHARS
                )
                assessor_row = assessor_rows[role_id][key]
                pool_grades = _pool_ids_from_assessor_row(assessor_row, by_assessor_key)
                union_pool_ids.update(pool_grades)
                translated[role_id] = {
                    "grades": {
                        pool_to_adj[pool_id]: grade for pool_id, grade in pool_grades.items()
                    },
                    "manual_research_needed": assessor_row["manual_research_needed"],
                }
            union_evidence = []
            for short_key, row in by_adj_key.items():
                if str(row["pool_item_id"]) not in union_pool_ids:
                    continue
                union_evidence.append(
                    {
                        "candidate_key": short_key,
                        "source_document": row["source_doc_name"],
                        "dieu_title": row["dieu_title"],
                        "provision_text": compact_text(
                            str(query["text"]),
                            str(row["provision_text"]),
                            ADJUDICATOR_EVIDENCE_CHARS,
                        ),
                    }
                )
            observation = {
                "task": "Phân xử mọi grade-map và trả positive qrel cuối cùng.",
                "query": {
                    "domain": query["domain"],
                    "as_of_date": query.get("as_of_date"),
                    "text": query["text"],
                },
                "assessor_a": translated[ASSESSORS[0]],
                "assessor_b": translated[ASSESSORS[1]],
                "response_contract": ADJUDICATOR_SCHEMA,
                "all_candidates_compact": compact_candidates,
                "union_positive_evidence": union_evidence,
            }
            _, expected_request_hash = request_contract(
                system=ADJUDICATOR_SYSTEM,
                observation=observation,
                max_tokens=ADJUDICATOR_MAX_TOKENS,
            )
            if key in existing:
                row = existing[key]
                if row.get("request_hash") != expected_request_hash:
                    raise RuntimeError("persisted adjudicator request hash drift")
                if row.get("mapping_hash") != mapping_hash:
                    raise RuntimeError("persisted adjudicator short-key mapping drift")
                validate_adjudicator_response(
                    {
                        "grades": row.get("grades"),
                        "manual_research_needed": row.get("manual_research_needed"),
                        "assessment_note": row.get("assessment_note"),
                    },
                    by_adj_key,
                )
                continue
            clean, elapsed, request_hash, content_hash = call_deepseek(
                private=private,
                role_id=ADJUDICATOR,
                query_key=key,
                system=ADJUDICATOR_SYSTEM,
                observation=observation,
                max_tokens=ADJUDICATOR_MAX_TOKENS,
                validator=lambda raw, mapping=by_adj_key: validate_adjudicator_response(
                    raw, mapping
                ),
            )
            result = {
                "query_key": key,
                "role_id": ADJUDICATOR,
                "request_hash": request_hash,
                "response_content_sha256": content_hash,
                "mapping_hash": mapping_hash,
                "elapsed_seconds": elapsed,
                "adjudication_status": "adjudicated",
                **clean,
            }
            result["row_id"] = base.object_hash(result)
            handle.write(json.dumps(result, ensure_ascii=False, sort_keys=True) + "\n")
            handle.flush()
            print(
                f"[{ADJUDICATOR}] {index}/{len(queries)} {key[:10]} "
                f"positives={len(clean['grades'])} elapsed={elapsed:.2f}s",
                flush=True,
            )
    rows = _read_unique_rows(output_path, ADJUDICATOR)
    if set(rows) != set(queries):
        raise RuntimeError("adjudication output is incomplete")
    left = assessor_rows[ASSESSORS[0]]
    right = assessor_rows[ASSESSORS[1]]
    agreement = 0
    for key, query in queries.items():
        _, left_mapping, _ = short_key_context(
            query, pool[key], ASSESSORS[0], ASSESSOR_EXCERPT_CHARS
        )
        _, right_mapping, _ = short_key_context(
            query, pool[key], ASSESSORS[1], ASSESSOR_EXCERPT_CHARS
        )
        if _pool_ids_from_assessor_row(left[key], left_mapping) == _pool_ids_from_assessor_row(
            right[key], right_mapping
        ):
            agreement += 1
    payload = {
        "schema_version": "21.0",
        "status": "ROUND21_ADJUDICATION_COMPLETE",
        "annotation_freeze_id": frozen["annotation_freeze_id"],
        "role_id": ADJUDICATOR,
        "candidate_order_seed": int(ROLE_SPECS[ADJUDICATOR]["seed"]),
        "assessor_run_ids": [item["assessor_run_id"] for item in assessor_manifests],
        "queries": len(rows),
        "queries_adjudicated": len(rows),
        "pre_adjudication_exact_agreements": agreement,
        "queries_without_grade3": sum(
            not any(value["grade"] == 3 for value in row["grades"].values())
            for row in rows.values()
        ),
        "output_sha256": base.sha256_file(output_path),
        "output_size": output_path.stat().st_size,
    }
    payload["adjudication_run_id"] = base.object_hash(payload)
    base.write_json(private / ADJUDICATION_MANIFEST, payload)
    return payload


def finalize(private: Path) -> dict[str, Any]:
    frozen = verify_freeze(private)
    adjudication = _verify_completed_output(private, ADJUDICATOR)
    if adjudication is None:
        raise RuntimeError("Round-21 adjudication is incomplete")
    qrels_path = private / "qrels.jsonl"
    summary_path = private / QREL_SUMMARY
    if qrels_path.exists() or summary_path.exists():
        raise RuntimeError("final qrels already exist; rebuild is forbidden")
    queries, pool = group_inputs(private)
    decisions = _read_unique_rows(private / ADJUDICATED_FILE, ADJUDICATOR)
    role_slots = frozen["sealed_role_slot_mapping"]
    qrels: list[dict[str, Any]] = []
    grades: Counter[int] = Counter()
    for key in sorted(queries):
        query = queries[key]
        _, by_short, _ = short_key_context(query, pool[key], ADJUDICATOR, ADJUDICATOR_COMPACT_CHARS)
        positives = decisions[key]["grades"]
        by_pool_id = {
            str(row["pool_item_id"]): (short_key, row) for short_key, row in by_short.items()
        }
        for _, (short_key, candidate) in sorted(
            by_pool_id.items(), key=lambda item: str(item[1][1]["version_id"])
        ):
            positive = positives.get(short_key)
            grade = int(positive["grade"]) if positive else 0
            qrel: dict[str, Any] = {
                "query_key": key,
                "relevance_grade": grade,
                "owner_id": candidate["owner_id"],
                "dieu_id": candidate["dieu_id"],
                "version_id": candidate["version_id"],
                "source_doc_name": candidate["source_doc_name"],
                "annotator_ids": [role_slots[ASSESSORS[0]], role_slots[ASSESSORS[1]]],
                "adjudication_status": "adjudicated",
                "adjudicator_id": role_slots[ADJUDICATOR],
            }
            if positive:
                qrel.update(
                    {
                        "minimal_evidence_quote": positive["minimal_evidence_quote"],
                        "evidence_start_or_sha256": hashlib.sha256(
                            str(candidate["provision_text"]).encode("utf-8")
                        ).hexdigest(),
                        "effective_date_rationale": positive["effective_date_rationale"],
                        "assessment_reason": positive["reason"],
                    }
                )
            qrels.append(qrel)
            grades[grade] += 1
    base.write_jsonl(qrels_path, qrels)
    payload: dict[str, Any] = {
        "schema_version": "21.0",
        "status": "ROUND21_QRELS_BUILT_AWAITING_FROZEN_READ_ONLY_VALIDATION",
        "scientific_label": SCIENTIFIC_LABEL,
        "annotation_freeze_id": frozen["annotation_freeze_id"],
        "adjudication_run_id": adjudication["adjudication_run_id"],
        "qrels": len(qrels),
        "grades": dict(grades),
        "queries_with_grade3": sum(
            any(value["grade"] == 3 for value in row["grades"].values())
            for row in decisions.values()
        ),
        "qrels_sha256": base.sha256_file(qrels_path),
        "qrels_size": qrels_path.stat().st_size,
    }
    payload["qrel_build_id"] = base.object_hash(payload)
    base.write_json(summary_path, payload)
    return payload


def validate_private_read_only(private: Path) -> dict[str, Any]:
    verify_freeze(private)
    return synthetic.base.validate_private_package(private)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--action",
        required=True,
        choices=(
            "smoke",
            "freeze",
            "verify",
            "assess-a",
            "assess-b",
            "adjudicate",
            "finalize",
            "validate-private",
        ),
    )
    parser.add_argument("--private-dir", required=True)
    args = parser.parse_args()
    private = base.external_private_dir(args.private_dir)
    if args.action == "smoke":
        result = smoke(private)
    elif args.action == "freeze":
        result = freeze(private)
    elif args.action == "verify":
        result = verify_freeze(private)
    elif args.action == "assess-a":
        result = assess(private, ASSESSORS[0])
    elif args.action == "assess-b":
        result = assess(private, ASSESSORS[1])
    elif args.action == "adjudicate":
        result = adjudicate(private)
    elif args.action == "finalize":
        result = finalize(private)
    else:
        result = validate_private_read_only(private)
    print(json.dumps(result, ensure_ascii=False, sort_keys=True, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
