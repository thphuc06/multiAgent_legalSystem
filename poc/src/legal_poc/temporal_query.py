"""Lightweight deterministic evaluator shared by Phase 3 and database smoke tests."""

from __future__ import annotations

from datetime import date
from typing import Any

from legal_poc.errors import TemporalBuildError
from legal_poc.models import TemporalCondition, TemporalRules


def _active_version(
    versions: list[dict[str, Any]],
    when: date,
) -> dict[str, Any] | None:
    active = [
        version
        for version in versions
        if version["temporal_status"] == "verified"
        and (
            version["hieu_luc_tu"] is None
            or date.fromisoformat(version["hieu_luc_tu"]) <= when
        )
        and (
            version["hieu_luc_den"] is None
            or when < date.fromisoformat(version["hieu_luc_den"])
        )
    ]
    if len(active) > 1:
        raise TemporalBuildError(
            f"Overlapping verified versions at {when}: {[row['id'] for row in active]}"
        )
    return active[0] if active else None


def evaluate_query(
    query: dict[str, Any],
    versions: list[dict[str, Any]],
    transitions: list[dict[str, Any]],
    rules: TemporalRules | None = None,
) -> dict[str, Any]:
    """Evaluate only the locked valid-time and transition query shapes."""

    kind = query.get("kind")
    by_owner: dict[str, list[dict[str, Any]]] = {}
    for version in versions:
        by_owner.setdefault(version["owner_id"], []).append(version)
    if kind == "version_at":
        owner_id = str(query.get("owner_id"))
        rows = [
            row
            for row in by_owner.get(owner_id, [])
            if row["temporal_status"] in {"verified", "never_effective"}
        ]
        if not rows:
            return {"status": "OUT_OF_COVERAGE"}
        when = date.fromisoformat(str(query["date"]))
        active = _active_version(rows, when)
        if active:
            result: dict[str, Any] = {
                "status": "ACTIVE",
                "version_id": active["id"],
                "source_doc_name": active["source_doc_name"],
            }
            if any(row["temporal_status"] == "never_effective" for row in rows):
                result["also_status"] = "never_effective"
            return result
        starts = [
            date.fromisoformat(row["hieu_luc_tu"])
            for row in rows
            if row["temporal_status"] == "verified" and row["hieu_luc_tu"]
        ]
        ends = [
            date.fromisoformat(row["hieu_luc_den"])
            for row in rows
            if row["temporal_status"] == "verified" and row["hieu_luc_den"]
        ]
        if starts and when < min(starts):
            return {"status": "NOT_YET_EFFECTIVE"}
        if ends and when >= max(ends):
            return {"status": "EXPIRED_NO_FALLBACK"}
        if rows and all(row["temporal_status"] == "never_effective" for row in rows):
            return {"status": "NEVER_EFFECTIVE"}
        return {"status": "OUT_OF_COVERAGE"}
    if kind == "point_at":
        owner_id = str(query.get("owner_id"))
        point_id = str(query.get("point_id"))
        when = date.fromisoformat(str(query["date"]))
        owner = _active_version(by_owner.get(owner_id, []), when)
        if owner is None:
            return {"status": "OUT_OF_COVERAGE"}
        exception = next(
            (
                row
                for row in owner.get("effective_exceptions", [])
                if row.get("point_id") == point_id
            ),
            None,
        )
        if exception is None:
            return {"status": "OUT_OF_COVERAGE"}
        if exception["temporal_status"] == "external_dependency":
            return {
                "status": "OUT_OF_COVERAGE",
                "temporal_status": "external_dependency",
            }
        start = date.fromisoformat(exception["hieu_luc_tu"])
        return {"status": "ACTIVE" if when >= start else "NOT_YET_EFFECTIVE"}
    if kind == "transition":
        rule_id = str(query.get("rule_id"))
        edge = next((row for row in transitions if row["rule_id"] == rule_id), None)
        if edge is None:
            return {"status": "OUT_OF_COVERAGE"}
        facts = query.get("facts")
        if not isinstance(facts, dict):
            return {"status": "ABSTAIN_MISSING_FACTS"}
        missing = [fact for fact in edge["required_facts"] if fact not in facts]
        if missing:
            return {"status": "ABSTAIN_MISSING_FACTS", "missing_facts": missing}
        configured = (
            next((row for row in rules.transitions if row.rule_id == rule_id), None)
            if rules
            else None
        )
        condition = (
            configured.condition
            if configured
            else (
                TemporalCondition.model_validate(edge["condition"])
                if edge.get("condition")
                else None
            )
        )
        if condition and not _evaluate_condition(
            condition,
            facts,
            date.fromisoformat(edge["effective_boundary"]),
        ):
            return {"status": "ABSTAIN_CONDITION_NOT_MET"}
        result_status = (
            configured.result_status
            if configured
            else str(edge.get("result_status") or "RESOLVED")
        )
        if result_status != "RESOLVED":
            return {
                "status": result_status,
                "effect": edge["effect"],
            }
        return {"status": "RESOLVED", "effect": edge["effect"]}
    return {"status": "OUT_OF_COVERAGE"}


def _evaluate_condition(
    condition: TemporalCondition,
    facts: dict[str, Any],
    boundary: date,
) -> bool:
    if condition.kind == "all":
        return all(_evaluate_condition(clause, facts, boundary) for clause in condition.clauses)
    if condition.kind == "any":
        return any(_evaluate_condition(clause, facts, boundary) for clause in condition.clauses)
    if condition.kind == "not":
        return not _evaluate_condition(condition.clauses[0], facts, boundary)
    value = facts.get(str(condition.fact))
    if condition.operator == "exists":
        return condition.fact in facts and value is not None
    if condition.operator == "bool_eq":
        return isinstance(value, bool) and value is condition.value
    try:
        fact_date = date.fromisoformat(str(value))
    except ValueError:
        return False
    if condition.operator == "date_lt_boundary":
        return fact_date < boundary
    if condition.operator == "date_gte_boundary":
        return fact_date >= boundary
    raise TemporalBuildError(f"Unsupported temporal condition operator: {condition.operator}")
