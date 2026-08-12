from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[2]
POC_SRC = PROJECT_ROOT / "poc" / "src"
if str(POC_SRC) not in sys.path:
    sys.path.insert(0, str(POC_SRC))

from legal_poc.phase7 import build_evidence_packet  # noqa: E402
from legal_poc.phase15_5_authority_scope import (  # noqa: E402
    build_phase15_5_specialist_runtime as build_phase15_demo_specialist_runtime,
)
from legal_poc.phase15_8_ollama_compatibility import (  # noqa: E402
    build_phase15_8_specialist_runtime,
)
from legal_poc.phase15_round18_role_aware import (  # noqa: E402
    DEMO_RETRIEVAL_PROFILES,
)
from legal_poc.retrieval import RetrievalHit  # noqa: E402


def _load_env_files() -> None:
    for env_path in (PROJECT_ROOT / ".env", PROJECT_ROOT / "poc" / "neo4j" / ".env"):
        if not env_path.is_file():
            continue
        for raw_line in env_path.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            key = key.strip()
            if key:
                os.environ.setdefault(key, value.strip())


def _candidate_packet_diagnostics(
    retrieval_runtime: Any,
    *,
    question: str,
    domain: str,
    as_of_date: str | None,
) -> list[dict[str, Any]]:
    hits = retrieval_runtime.tools.retrieve(
        question,
        domain=domain,
        as_of_date=as_of_date,
    )
    rows: list[dict[str, Any]] = []
    for rank, hit in enumerate(hits, start=1):
        expansion = retrieval_runtime.tools.expand([hit], as_of_date=as_of_date)
        packet = build_evidence_packet(
            query_id=f"phase15_trace_rank_{rank:02d}",
            question=question,
            domain=domain,
            as_of_date=as_of_date,
            seed_hits=[hit],
            expansion=expansion,
            config=retrieval_runtime.subgraph._inspection_config,
        )
        rows.append(
            {
                "rank": rank,
                "score": hit.score,
                "owner_id": hit.owner_id,
                "dieu_id": hit.dieu_id,
                "source_doc_name": hit.source_doc_name,
                "resolved_version_count": len(expansion.resolved_versions),
                "path_count": len(expansion.paths),
                "edge_count": len(expansion.edges),
                "temporal_ambiguities": expansion.temporal_ambiguities,
                "packet_status": packet.status,
                "packet_abstention_reasons": packet.abstention_reasons,
                "extracts": [
                    extract.text for item in packet.items for extract in item.extracts
                ],
            }
        )
    return rows


def _retrieval_decision_diagnostics(output: Any) -> list[dict[str, Any]]:
    return [
        {
            "attempt": attempt.attempt,
            "decision_origin": attempt.decision_origin,
            "decision": (
                attempt.decision.model_dump(mode="json") if attempt.decision else None
            ),
            "selection_policy": (
                attempt.selection_policy.model_dump(mode="json")
                if attempt.selection_policy
                else None
            ),
            "validation_errors": attempt.validation_errors,
            "candidates": [
                candidate.model_dump(mode="json") for candidate in attempt.candidates
            ],
        }
        for attempt in output.attempts
    ]


def _same_article_owner_diagnostics(
    retrieval_runtime: Any,
    *,
    candidate_rows: list[dict[str, Any]],
    ranked_article: int,
    question: str,
    domain: str,
    as_of_date: str | None,
) -> list[dict[str, Any]]:
    if ranked_article > len(candidate_rows):
        raise ValueError("--scan-ranked-article exceeds the retrieved candidate count")
    target_dieu_id = candidate_rows[ranked_article - 1]["dieu_id"]
    tools = retrieval_runtime.tools
    inner_tools = getattr(tools, "_inner", tools)
    metadata = getattr(inner_tools, "metadata", None)
    if metadata is None:
        raise ValueError("same-article owner scan requires Round-18 metadata")
    seen: set[str] = set()
    owners: list[RetrievalHit] = []
    for row in metadata:
        version_id = str(row["version_id"])
        if str(row["dieu_id"]) != target_dieu_id or version_id in seen:
            continue
        seen.add(version_id)
        owners.append(
            RetrievalHit(
                dieu_id=target_dieu_id,
                owner_id=str(row["owner_id"]),
                version_id=version_id,
                source_doc_name=str(row["source_doc_name"]),
                score=0.0,
            )
        )
    rows: list[dict[str, Any]] = []
    for index, hit in enumerate(owners, start=1):
        expansion = tools.expand([hit], as_of_date=as_of_date)
        packet = build_evidence_packet(
            query_id=f"phase15_trace_owner_{index:02d}",
            question=question,
            domain=domain,
            as_of_date=as_of_date,
            seed_hits=[hit],
            expansion=expansion,
            config=retrieval_runtime.subgraph._inspection_config,
        )
        rows.append(
            {
                "owner_id": hit.owner_id,
                "version_id": hit.version_id,
                "packet_status": packet.status,
                "packet_abstention_reasons": packet.abstention_reasons,
                "temporal_ambiguities": expansion.temporal_ambiguities,
                "extracts": [
                    extract.text for item in packet.items for extract in item.extracts
                ],
            }
        )
    return rows


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(
        description="Read-only Phase 15 retrieval/candidate trace for one supplied question."
    )
    parser.add_argument("--question", required=True)
    parser.add_argument(
        "--profile",
        choices=DEMO_RETRIEVAL_PROFILES,
        default="round18_role_aware",
    )
    parser.add_argument("--domain", default="lao_dong")
    parser.add_argument("--as-of-date", default=None)
    parser.add_argument(
        "--ollama-server-compatibility",
        choices=("frozen", "0.32.7"),
        default="frozen",
    )
    parser.add_argument(
        "--mode",
        choices=("ranking", "retrieval", "conclude"),
        default="retrieval",
    )
    parser.add_argument(
        "--scan-ranked-article",
        type=int,
        choices=range(1, 6),
        default=None,
        metavar="RANK",
        help="Also inspect every indexed owner/version under the article at RANK.",
    )
    args = parser.parse_args()

    _load_env_files()
    specialist_builder = (
        build_phase15_8_specialist_runtime
        if args.ollama_server_compatibility == "0.32.7"
        else build_phase15_demo_specialist_runtime
    )
    runtime = specialist_builder(args.profile)
    verification_runtime = runtime.verification_runtime
    retrieval_runtime = verification_runtime.retrieval_runtime
    try:
        candidate_rows = _candidate_packet_diagnostics(
            retrieval_runtime,
            question=args.question,
            domain=args.domain,
            as_of_date=args.as_of_date,
        )
        payload: dict[str, Any] = {
            "profile": args.profile,
            "domain": args.domain,
            "as_of_date": args.as_of_date,
            "ollama_server_compatibility": args.ollama_server_compatibility,
            "candidates": candidate_rows,
        }
        tools = retrieval_runtime.tools
        role_trace = getattr(tools, "role_trace", None)
        payload["role_aware_trace"] = (
            role_trace.__dict__ if role_trace is not None else None
        )
        authority_scope_trace = getattr(tools, "authority_scope_trace", None)
        payload["authority_scope_trace"] = (
            authority_scope_trace.__dict__
            if authority_scope_trace is not None
            else None
        )
        round18_trace = getattr(tools, "last_trace", None)
        payload["round18_trace"] = (
            round18_trace.__dict__ if round18_trace is not None else None
        )
        if args.scan_ranked_article is not None:
            payload["same_article_owners"] = _same_article_owner_diagnostics(
                retrieval_runtime,
                candidate_rows=candidate_rows,
                ranked_article=args.scan_ranked_article,
                question=args.question,
                domain=args.domain,
                as_of_date=args.as_of_date,
            )
        if args.mode in {"retrieval", "conclude"}:
            output = verification_runtime.produce_output(
                request_id="phase15-read-only-trace",
                question=args.question,
                domain=args.domain,
                as_of_date=args.as_of_date,
                cache_mode="bypass",
            )
            payload.update(
                {
                    "status": output.status,
                    "selected_owner_ids": output.selected_owner_ids,
                    "abstention_reasons": output.abstention_reasons,
                    "attempts": _retrieval_decision_diagnostics(output),
                }
            )
            if args.mode == "conclude" and output.packet is not None:
                runtime.relevance_planner.cache_mode = "bypass"
                runtime.conclude_planner.cache_mode = "bypass"
                grades = runtime.relevance_planner.grade_relevance(
                    args.question,
                    output.packet.items,
                )
                decision = runtime.conclude_planner.apply_conclude(
                    args.question,
                    output.packet.items,
                )
                payload["relevance_grades"] = (
                    [grade.model_dump(mode="json") for grade in grades]
                    if grades is not None
                    else None
                )
                payload["conclude_decision"] = (
                    decision.model_dump(mode="json") if decision is not None else None
                )
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    finally:
        verification_runtime.close()


if __name__ == "__main__":
    main()
