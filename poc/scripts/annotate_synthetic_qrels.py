"""Two-assessor plus adjudicator qrel workflow for the Round-20 synthetic holdout."""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import random
import re
import time
from collections import Counter, defaultdict
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import httpx
import ollama

ROOT = Path(__file__).resolve().parents[2]
SYNTHETIC_EVALUATOR = Path(__file__).with_name("synthetic_retrieval_evaluator.py")
CONTRACT = ROOT / "document/codex_explore/round-20-qrel-annotation-contract-v5.md"
ANNOTATION_MANIFEST = "qrel_annotation_manifest_v5.json"
MODEL = "qwen3:8b"
MODEL_DIGEST = "500a1f067a9f782620b40bee6f7b0c89e17ae61f686b92c24933e4ca4b2b8b41"
SEEDS = {
    "synthetic_assessor_a": 2026080821,
    "synthetic_assessor_b": 2026080822,
    "synthetic_adjudicator": 2026080823,
}
ASSESSORS = ("synthetic_assessor_a", "synthetic_assessor_b")
ADJUDICATOR = "synthetic_adjudicator"
SENTENCE_RE = re.compile(r"(?<=[.!?;:])\s+|\n+")

ASSESSOR_SYSTEM = """Bạn là chuyên gia đánh giá chứng cứ pháp luật Việt Nam độc lập
cho benchmark retrieval. Chỉ đánh giá query và các candidate provision được cung
cấp. Candidate đã bị ẩn retriever, rank và score. Không được coi trùng từ là thẩm
quyền pháp lý. Hãy chọn tập quy định nhỏ nhất nhưng đầy đủ: grade 3 là căn cứ điều
chỉnh chính trực tiếp giải quyết câu hỏi; grade 2 là căn cứ trực tiếp cùng cần
thiết hoặc hỗ trợ bắt buộc; grade 1 chỉ là bối cảnh hữu ích; bỏ qua nghĩa là grade
0. Phân biệt đúng chủ thể, hành vi, điều kiện, hậu quả và thời điểm. Nếu không
candidate nào đủ làm căn cứ chính, trả positives rỗng và
manual_research_needed=true; tuyệt đối không bịa."""

ADJUDICATOR_SYSTEM = """Bạn là người phân xử qrel pháp luật độc lập. Bạn nhận
query, candidate provision đã ẩn rank/hệ thống và hai đề xuất assessor. Hãy tự
đọc evidence và giải quyết toàn bộ bất đồng; không bỏ phiếu máy móc và không ưu
tiên đề xuất nào. Chọn tập provision nhỏ nhất nhưng đầy đủ theo grade 3/2/1.
Trùng từ không chứng minh thẩm quyền. Nếu evidence không đủ căn cứ chính, được
phép trả positives rỗng và manual_research_needed=true; tuyệt đối không bịa."""

ASSESSOR_RESPONSE_SCHEMA = {
    "type": "object",
    "properties": {
        "positives": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "pool_item_id": {"type": "string"},
                    "grade": {"type": "integer", "enum": [1, 2, 3]},
                },
                "required": ["pool_item_id", "grade"],
                "additionalProperties": False,
            },
        },
        "manual_research_needed": {"type": "boolean"},
        "assessment_note": {"type": "string"},
    },
    "required": ["positives", "manual_research_needed", "assessment_note"],
    "additionalProperties": False,
}

ADJUDICATOR_RESPONSE_SCHEMA = {
    "type": "object",
    "properties": {
        "positives": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "pool_item_id": {"type": "string"},
                    "grade": {"type": "integer", "enum": [1, 2, 3]},
                    "minimal_evidence_quote": {"type": "string"},
                    "effective_date_rationale": {"type": "string"},
                    "reason": {"type": "string"},
                },
                "required": [
                    "pool_item_id",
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
    "required": ["positives", "manual_research_needed", "assessment_note"],
    "additionalProperties": False,
}


def import_file(name: str, path: Path) -> Any:
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot import {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


synthetic = import_file("round20_synthetic_evaluator_for_qrels", SYNTHETIC_EVALUATOR)
base = synthetic.base


def model_digest() -> str:
    response = ollama.list()
    for model in response.models:
        if model.model == MODEL:
            return str(model.digest)
    raise RuntimeError(f"Ollama model is missing: {MODEL}")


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


def freeze(private: Path) -> dict[str, Any]:
    private = base.external_private_dir(str(private))
    pool_manifest = base.verify_assessment_pool(private)
    path = private / ANNOTATION_MANIFEST
    if path.exists():
        raise RuntimeError("qrel annotation is already frozen")
    digest = model_digest()
    if digest != MODEL_DIGEST:
        raise RuntimeError(f"Ollama model digest drift: {digest}")
    queries, pool = group_inputs(private)
    payload: dict[str, Any] = {
        "schema_version": "20.0",
        "status": "QREL_ANNOTATION_FROZEN_BEFORE_ASSESSOR_ACCESS",
        "assessment_pool_id": pool_manifest["assessment_pool_id"],
        "assessment_pool_sha256": base.sha256_file(private / "assessment_pool.jsonl"),
        "query_manifest_sha256": base.sha256_file(private / "query_manifest.json"),
        "script_sha256": base.sha256_file(Path(__file__)),
        "contract_sha256": base.sha256_file(CONTRACT),
        "model": {"name": MODEL, "digest": MODEL_DIGEST},
        "seeds": SEEDS,
        "assessor_system_sha256": hashlib.sha256(ASSESSOR_SYSTEM.encode()).hexdigest(),
        "adjudicator_system_sha256": hashlib.sha256(ADJUDICATOR_SYSTEM.encode()).hexdigest(),
        "assessor_response_schema_sha256": base.object_hash(ASSESSOR_RESPONSE_SCHEMA),
        "adjudicator_response_schema_sha256": base.object_hash(ADJUDICATOR_RESPONSE_SCHEMA),
        "queries": len(queries),
        "pooled_items": sum(len(rows) for rows in pool.values()),
        "positive_only_output_omitted_means_grade_zero": True,
    }
    payload["annotation_freeze_id"] = base.object_hash(payload)
    base.write_json(path, payload)
    return payload


def verify_freeze(private: Path) -> dict[str, Any]:
    pool_manifest = base.verify_assessment_pool(private)
    path = private / ANNOTATION_MANIFEST
    if not path.is_file():
        raise FileNotFoundError("qrel annotation is not frozen")
    payload = base.read_json(path)
    claimed = payload.pop("annotation_freeze_id")
    actual = base.object_hash(payload)
    payload["annotation_freeze_id"] = claimed
    if claimed != actual:
        raise RuntimeError("qrel annotation manifest self-hash mismatch")
    checks = {
        "assessment_pool_id": pool_manifest["assessment_pool_id"],
        "assessment_pool_sha256": base.sha256_file(private / "assessment_pool.jsonl"),
        "query_manifest_sha256": base.sha256_file(private / "query_manifest.json"),
        "script_sha256": base.sha256_file(Path(__file__)),
        "contract_sha256": base.sha256_file(CONTRACT),
    }
    for field, actual_value in checks.items():
        if payload[field] != actual_value:
            raise RuntimeError(f"qrel annotation freeze drift: {field}")
    if model_digest() != MODEL_DIGEST:
        raise RuntimeError("Ollama model digest drift")
    return payload


def compact_text(query: str, text: str, maximum: int) -> str:
    cleaned = " ".join(text.split())
    if len(cleaned) <= maximum:
        return cleaned
    query_terms = {
        token for token in base.TOKEN_RE.findall(base.normalize_text(query)) if len(token) >= 3
    }
    sentences = [part.strip() for part in SENTENCE_RE.split(text) if part.strip()]
    ranked = sorted(
        enumerate(sentences),
        key=lambda item: (
            -len(query_terms.intersection(base.TOKEN_RE.findall(base.normalize_text(item[1])))),
            item[0],
        ),
    )
    selected: set[int] = {0}
    used = len(sentences[0]) if sentences else 0
    for index, sentence in ranked:
        if index in selected:
            continue
        if used + len(sentence) + 1 > maximum:
            continue
        selected.add(index)
        used += len(sentence) + 1
    value = " ".join(sentences[index] for index in sorted(selected))
    return value[:maximum]


def candidate_payload(
    query: Mapping[str, Any],
    rows: Sequence[Mapping[str, Any]],
    seed: int,
    maximum: int,
) -> list[dict[str, Any]]:
    ordered = list(rows)
    random.Random(seed ^ int(str(query["query_key"])[:16], 16)).shuffle(ordered)
    return [
        {
            "pool_item_id": row["pool_item_id"],
            "source_document": row["source_doc_name"],
            "dieu_title": row["dieu_title"],
            "provision_text": compact_text(str(query["text"]), row["provision_text"], maximum),
        }
        for row in ordered
    ]


def validate_response(
    raw: Mapping[str, Any], allowed_ids: set[str], *, require_evidence: bool
) -> dict[str, Any]:
    positives = raw.get("positives")
    if not isinstance(positives, list):
        raise ValueError("model positives must be a list")
    seen: set[str] = set()
    clean: list[dict[str, Any]] = []
    for row in positives:
        item_id = row.get("pool_item_id")
        if item_id not in allowed_ids or item_id in seen:
            raise ValueError("model returned an unknown/duplicate pool_item_id")
        grade = row.get("grade")
        if grade not in {1, 2, 3}:
            raise ValueError("positive grade must be 1..3")
        evidence_fields = (
            "minimal_evidence_quote",
            "effective_date_rationale",
            "reason",
        )
        if require_evidence:
            for field in evidence_fields:
                if not isinstance(row.get(field), str) or not row[field].strip():
                    raise ValueError(f"positive judgment requires {field}")
        seen.add(str(item_id))
        value = {"pool_item_id": str(item_id), "grade": int(grade)}
        if require_evidence:
            value.update({field: row[field].strip() for field in evidence_fields})
        clean.append(value)
    return {
        "positives": sorted(clean, key=lambda row: row["pool_item_id"]),
        "manual_research_needed": bool(raw.get("manual_research_needed")),
        "assessment_note": str(raw.get("assessment_note") or "").strip(),
    }


def assessor_schema(allowed_ids: set[str]) -> dict[str, Any]:
    schema = json.loads(json.dumps(ASSESSOR_RESPONSE_SCHEMA))
    item_schema = schema["properties"]["positives"]["items"]
    item_schema["properties"]["pool_item_id"]["enum"] = sorted(allowed_ids)
    return schema


def call_model(
    *,
    system: str,
    observation: Mapping[str, Any],
    seed: int,
    schema: Mapping[str, Any],
    num_ctx: int,
    num_predict: int,
) -> tuple[dict[str, Any], float, str]:
    request = {
        "model": MODEL,
        "digest": MODEL_DIGEST,
        "seed": seed,
        "system": system,
        "schema": schema,
        "observation": observation,
    }
    request_hash = base.object_hash(request)
    client = ollama.Client(timeout=600.0)
    last_error: Exception | None = None
    for _ in range(3):
        try:
            started = time.perf_counter()
            response = client.chat(
                model=MODEL,
                messages=[
                    {"role": "system", "content": system},
                    {
                        "role": "user",
                        "content": json.dumps(observation, ensure_ascii=False, sort_keys=True),
                    },
                ],
                stream=False,
                think=False,
                format=schema,
                options={
                    "temperature": 0,
                    "seed": seed,
                    "top_k": 1,
                    "num_ctx": num_ctx,
                    "num_predict": num_predict,
                },
            )
            elapsed = time.perf_counter() - started
            raw = json.loads(response.message.content or "{}")
            return raw, elapsed, request_hash
        except (
            ValueError,
            json.JSONDecodeError,
            httpx.HTTPError,
            ollama.ResponseError,
        ) as exc:
            last_error = exc
    raise RuntimeError(f"identical model request failed three times: {last_error}")


def assess(private: Path, assessor_id: str) -> dict[str, Any]:
    frozen = verify_freeze(private)
    if assessor_id not in ASSESSORS:
        raise ValueError("unknown assessor")
    output_path = private / f"{assessor_id}.jsonl"
    manifest_path = private / f"{assessor_id}_manifest.json"
    if manifest_path.exists():
        manifest = base.read_json(manifest_path)
        if base.sha256_file(output_path) != manifest["output_sha256"]:
            raise RuntimeError("completed assessor output drift")
        return manifest
    queries, pool = group_inputs(private)
    existing = {
        row["query_key"]: row
        for row in (base.read_jsonl(output_path) if output_path.exists() else [])
    }
    seed = SEEDS[assessor_id]
    with output_path.open("a", encoding="utf-8", newline="\n") as handle:
        for index, key in enumerate(sorted(queries), 1):
            if key in existing:
                continue
            query = queries[key]
            candidates = candidate_payload(query, pool[key], seed, 320)
            observation = {
                "task": (
                    "Đánh giá relevance pháp lý của từng candidate cho query; "
                    "chỉ trả candidate grade 1-3."
                ),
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
                "candidates": candidates,
            }
            raw, elapsed, request_hash = call_model(
                system=ASSESSOR_SYSTEM,
                observation=observation,
                seed=seed,
                schema=assessor_schema({row["pool_item_id"] for row in pool[key]}),
                num_ctx=8192,
                num_predict=1024,
            )
            clean = validate_response(
                raw,
                {row["pool_item_id"] for row in pool[key]},
                require_evidence=False,
            )
            result = {
                "query_key": key,
                "assessor_id": assessor_id,
                "request_hash": request_hash,
                "elapsed_seconds": elapsed,
                **clean,
            }
            handle.write(json.dumps(result, ensure_ascii=False, sort_keys=True) + "\n")
            handle.flush()
            print(
                f"[{assessor_id}] {index}/{len(queries)} {key[:10]} "
                f"positives={len(clean['positives'])} elapsed={elapsed:.2f}s",
                flush=True,
            )
    rows = base.read_jsonl(output_path)
    if len(rows) != len(queries) or len({row["query_key"] for row in rows}) != len(queries):
        raise RuntimeError("assessor output is incomplete")
    payload: dict[str, Any] = {
        "schema_version": "20.0",
        "status": "INDEPENDENT_ASSESSOR_COMPLETE",
        "annotation_freeze_id": frozen["annotation_freeze_id"],
        "assessor_id": assessor_id,
        "seed": seed,
        "queries": len(rows),
        "queries_without_grade3": sum(
            not any(item["grade"] == 3 for item in row["positives"]) for row in rows
        ),
        "positive_judgments": sum(len(row["positives"]) for row in rows),
        "output_sha256": base.sha256_file(output_path),
        "output_size": output_path.stat().st_size,
    }
    payload["assessor_run_id"] = base.object_hash(payload)
    base.write_json(manifest_path, payload)
    return payload


def positive_grades(row: Mapping[str, Any]) -> dict[str, int]:
    return {item["pool_item_id"]: int(item["grade"]) for item in row["positives"]}


def adjudicate(private: Path) -> dict[str, Any]:
    frozen = verify_freeze(private)
    assessor_manifests = [
        base.read_json(private / f"{assessor}_manifest.json") for assessor in ASSESSORS
    ]
    for assessor, manifest in zip(ASSESSORS, assessor_manifests, strict=True):
        path = private / f"{assessor}.jsonl"
        if manifest["output_sha256"] != base.sha256_file(path):
            raise RuntimeError(f"assessor output drift: {assessor}")
    output_path = private / "adjudicated_queries.jsonl"
    manifest_path = private / "adjudication_manifest.json"
    if manifest_path.exists():
        manifest = base.read_json(manifest_path)
        if manifest["output_sha256"] != base.sha256_file(output_path):
            raise RuntimeError("adjudication output drift")
        return manifest
    queries, pool = group_inputs(private)
    assessor_rows = [
        {row["query_key"]: row for row in base.read_jsonl(private / f"{assessor}.jsonl")}
        for assessor in ASSESSORS
    ]
    existing = {
        row["query_key"]: row
        for row in (base.read_jsonl(output_path) if output_path.exists() else [])
    }
    agreement_count = sum(
        positive_grades(assessor_rows[0][key]) == positive_grades(assessor_rows[1][key])
        and any(item["grade"] == 3 for item in assessor_rows[0][key]["positives"])
        for key in queries
    )
    with output_path.open("a", encoding="utf-8", newline="\n") as handle:
        for index, key in enumerate(sorted(queries), 1):
            if key in existing:
                continue
            left = assessor_rows[0][key]
            right = assessor_rows[1][key]
            query = queries[key]
            by_item = {row["pool_item_id"]: row for row in pool[key]}
            proposed_ids = sorted(set(positive_grades(left)).union(positive_grades(right)))
            proposed_evidence = [
                {
                    "pool_item_id": item_id,
                    "source_document": by_item[item_id]["source_doc_name"],
                    "dieu_title": by_item[item_id]["dieu_title"],
                    "provision_text": compact_text(
                        str(query["text"]),
                        by_item[item_id]["provision_text"],
                        1800,
                    ),
                }
                for item_id in proposed_ids
            ]
            observation = {
                "task": "Phân xử hai đề xuất qrel và trả tập positive cuối cùng.",
                "query": {
                    "domain": query["domain"],
                    "as_of_date": query.get("as_of_date"),
                    "text": query["text"],
                },
                "assessor_a": {
                    "positives": left["positives"],
                    "manual_research_needed": left["manual_research_needed"],
                },
                "assessor_b": {
                    "positives": right["positives"],
                    "manual_research_needed": right["manual_research_needed"],
                },
                "all_candidates_compact": candidate_payload(
                    query, pool[key], SEEDS[ADJUDICATOR], 220
                ),
                "proposed_positive_evidence": proposed_evidence,
            }
            raw, elapsed, request_hash = call_model(
                system=ADJUDICATOR_SYSTEM,
                observation=observation,
                seed=SEEDS[ADJUDICATOR],
                schema=ADJUDICATOR_RESPONSE_SCHEMA,
                num_ctx=16384,
                num_predict=2048,
            )
            clean = validate_response(
                raw,
                set(by_item),
                require_evidence=True,
            )
            status = "adjudicated"
            result = {
                "query_key": key,
                "adjudication_status": status,
                "request_hash": request_hash,
                "elapsed_seconds": elapsed,
                **clean,
            }
            handle.write(json.dumps(result, ensure_ascii=False, sort_keys=True) + "\n")
            handle.flush()
            print(
                f"[adjudicator] {index}/{len(queries)} {key[:10]} "
                f"status={status} positives={len(clean['positives'])} elapsed={elapsed:.2f}s",
                flush=True,
            )
    rows = base.read_jsonl(output_path)
    if len(rows) != len(queries) or len({row["query_key"] for row in rows}) != len(queries):
        raise RuntimeError("adjudication output is incomplete")
    payload: dict[str, Any] = {
        "schema_version": "20.0",
        "status": "ADJUDICATION_COMPLETE",
        "annotation_freeze_id": frozen["annotation_freeze_id"],
        "assessor_run_ids": [manifest["assessor_run_id"] for manifest in assessor_manifests],
        "queries": len(rows),
        "pre_adjudication_exact_agreements": agreement_count,
        "adjudicated_queries": sum(row["adjudication_status"] == "adjudicated" for row in rows),
        "queries_without_grade3": sum(
            not any(item["grade"] == 3 for item in row["positives"]) for row in rows
        ),
        "output_sha256": base.sha256_file(output_path),
        "output_size": output_path.stat().st_size,
    }
    payload["adjudication_run_id"] = base.object_hash(payload)
    base.write_json(manifest_path, payload)
    return payload


def finalize(private: Path) -> dict[str, Any]:
    frozen = verify_freeze(private)
    adjudication = base.read_json(private / "adjudication_manifest.json")
    resolved_path = private / "adjudicated_queries.jsonl"
    if adjudication["output_sha256"] != base.sha256_file(resolved_path):
        raise RuntimeError("adjudication output drift")
    qrels_path = private / "qrels.jsonl"
    summary_path = private / "qrel_build_summary.json"
    if qrels_path.exists() or summary_path.exists():
        raise RuntimeError("final qrels already exist; rebuild is forbidden")
    _, pool = group_inputs(private)
    resolved = {row["query_key"]: row for row in base.read_jsonl(resolved_path)}
    qrels: list[dict[str, Any]] = []
    grades: Counter[int] = Counter()
    for key in sorted(pool):
        decision = resolved[key]
        positives = {row["pool_item_id"]: row for row in decision["positives"]}
        for candidate in sorted(pool[key], key=lambda row: row["version_id"]):
            positive = positives.get(candidate["pool_item_id"])
            grade = int(positive["grade"]) if positive else 0
            row: dict[str, Any] = {
                "query_key": key,
                "relevance_grade": grade,
                "owner_id": candidate["owner_id"],
                "dieu_id": candidate["dieu_id"],
                "version_id": candidate["version_id"],
                "source_doc_name": candidate["source_doc_name"],
                "annotator_ids": list(ASSESSORS),
                "adjudication_status": decision["adjudication_status"],
            }
            if decision["adjudication_status"] == "adjudicated":
                row["adjudicator_id"] = ADJUDICATOR
            if positive:
                row.update(
                    {
                        "minimal_evidence_quote": positive["minimal_evidence_quote"],
                        "evidence_start_or_sha256": hashlib.sha256(
                            candidate["provision_text"].encode("utf-8")
                        ).hexdigest(),
                        "effective_date_rationale": positive["effective_date_rationale"],
                        "assessment_reason": positive["reason"],
                    }
                )
            qrels.append(row)
            grades[grade] += 1
    base.write_jsonl(qrels_path, qrels)
    payload: dict[str, Any] = {
        "schema_version": "20.0",
        "status": "SYNTHETIC_QRELS_BUILT_AWAITING_FROZEN_EVALUATOR_VALIDATION",
        "annotation_freeze_id": frozen["annotation_freeze_id"],
        "adjudication_run_id": adjudication["adjudication_run_id"],
        "qrels": len(qrels),
        "grades": dict(grades),
        "queries_with_grade3": sum(
            any(item["grade"] == 3 for item in row["positives"]) for row in resolved.values()
        ),
        "qrels_sha256": base.sha256_file(qrels_path),
        "qrels_size": qrels_path.stat().st_size,
    }
    payload["qrel_build_id"] = base.object_hash(payload)
    base.write_json(summary_path, payload)
    return payload


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--action",
        required=True,
        choices=("freeze", "verify", "assess-a", "assess-b", "adjudicate", "finalize"),
    )
    parser.add_argument("--private-dir", required=True)
    args = parser.parse_args()
    private = base.external_private_dir(args.private_dir)
    if args.action == "freeze":
        result = freeze(private)
    elif args.action == "verify":
        result = verify_freeze(private)
    elif args.action == "assess-a":
        result = assess(private, ASSESSORS[0])
    elif args.action == "assess-b":
        result = assess(private, ASSESSORS[1])
    elif args.action == "adjudicate":
        result = adjudicate(private)
    else:
        result = finalize(private)
    print(json.dumps(result, ensure_ascii=False, sort_keys=True, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
