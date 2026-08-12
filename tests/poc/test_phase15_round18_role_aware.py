from __future__ import annotations

import re
from pathlib import Path
from types import SimpleNamespace

from legal_poc.neo4j_phase import ExpansionResult
from legal_poc.phase15_round18_role_aware import (
    ROUND18_ROLE_AWARE_PROFILE,
    Round18RoleAwareRetrievalAdapter,
    complete_document_display_titles,
    filter_incoming_reference_ambiguities,
    grounded_conclude_observation_text,
    infer_question_role,
    infer_title_obligation_role,
    load_round18_role_aware_profile,
    mask_uncited_article_locators,
    phrase_overlap_score,
    validate_demo_retrieval_profile,
    validate_round18_role_aware_profile,
)
from legal_poc.retrieval import RetrievalHit

ROLE_ALIASES = {
    "employer": ["người sử dụng lao động"],
    "employee": ["người lao động"],
}


def _hit(dieu_id: str, owner_id: str, version_id: str, score: float) -> RetrievalHit:
    return RetrievalHit(
        dieu_id=dieu_id,
        owner_id=owner_id,
        version_id=version_id,
        source_doc_name="fixture_doc",
        score=score,
    )


def test_profile_is_self_hashed_and_protects_predecessors() -> None:
    profile = load_round18_role_aware_profile()
    hashes = validate_round18_role_aware_profile(profile)
    assert profile.ui_demo_default_allowed is True
    assert profile.frozen_round18_modified is False
    assert len(hashes) >= 4


def test_role_inference_uses_relation_order_not_topic_word_count() -> None:
    employer_question = (
        "Người sử dụng lao động yêu cầu người lao động ngừng việc ngay lập tức."
    )
    employee_question = (
        "Người lao động chủ động rời việc và báo cho người sử dụng lao động."
    )
    assert infer_question_role(employer_question, ROLE_ALIASES) == "employer"
    assert infer_question_role(employee_question, ROLE_ALIASES) == "employee"
    assert (
        infer_title_obligation_role(
            "Nghĩa vụ của người sử dụng lao động khi thay đổi công việc",
            ROLE_ALIASES,
            ["nghĩa vụ của"],
        )
        == "employer"
    )


def test_phrase_score_prefers_material_circumstance_over_remedy_word_only() -> None:
    question = (
        "Người sử dụng lao động cho người lao động nghỉ ngay không báo trước "
        "thì có được bồi thường không?"
    )
    direct = (
        "Người sử dụng lao động phải trả cho người lao động tiền lương trong "
        "những ngày không báo trước."
    )
    remedy_only = (
        "Người sử dụng lao động và người lao động thỏa thuận một khoản bồi thường."
    )
    assert phrase_overlap_score(question, direct, minimum=2, maximum=4) > (
        phrase_overlap_score(question, remedy_only, minimum=2, maximum=4)
    )


def test_uncited_article_locator_is_masked_without_mutating_allowed_locator() -> None:
    text = (
        "Điều 41 quy định nghĩa vụ khi vi phạm thời hạn báo trước quy định "
        "tại khoản 2 Điều 36 của Bộ luật này."
    )
    masked = mask_uncited_article_locators(text, allowed_articles={"41"})
    assert "Điều 41" in masked
    assert "Điều 36" not in masked
    assert "theo quy định pháp luật có liên quan" in masked
    assert "khoản 2" not in masked


def test_conclude_observation_preserves_indexed_heading_for_fragmentary_clause() -> None:
    observation = grounded_conclude_observation_text(
        "Giữ giấy tờ do bên kia cung cấp.",
        article_title="Các hành vi không được thực hiện khi giao kết",
        allowed_articles=set(),
    )
    assert observation.startswith("Các hành vi không được thực hiện")
    assert observation.endswith("Giữ giấy tờ do bên kia cung cấp.")


def test_incomplete_document_display_title_is_completed_from_metadata() -> None:
    completed = complete_document_display_titles(
        {"document": "Bộ luật lao động số", "other": "Nghị định hoàn chỉnh"},
        {
            "document": {"doc_number_list": ["45/2019/QH14"]},
            "other": {"doc_number_list": ["145/2020/NĐ-CP"]},
        },
    )
    assert completed == {
        "document": "Bộ luật lao động số 45/2019/QH14",
        "other": "Nghị định hoàn chỉnh",
    }


def test_incoming_reference_gap_is_not_a_dependency_but_other_gaps_remain() -> None:
    seed = _hit("dieu:fixture:seed", "khoan:dieu:fixture:seed:1", "version:seed", 1.0)
    expansion = ExpansionResult(
        seed_hits=[seed],
        paths=[
            {
                "kind": "direct_legal",
                "seed_id": seed.dieu_id,
                "node_ids": [seed.dieu_id, "dieu:fixture:old_reference"],
                "edge_id": "edge:incoming_reference",
                "edge_type": "DAN_CHIEU",
                "direction": "incoming",
            },
            {
                "kind": "direct_legal",
                "seed_id": seed.dieu_id,
                "node_ids": [seed.dieu_id, "dieu:fixture:amendment"],
                "edge_id": "edge:incoming_amendment",
                "edge_type": "SUA_DOI",
                "direction": "incoming",
            },
            {
                "kind": "direct_legal",
                "seed_id": seed.dieu_id,
                "node_ids": [seed.dieu_id, "dieu:fixture:dependency"],
                "edge_id": "edge:outgoing_reference",
                "edge_type": "DAN_CHIEU",
                "direction": "outgoing",
            },
        ],
        nodes=[],
        edges=[],
        resolved_versions=[],
        temporal_ambiguities=[
            "dieu:fixture:old_reference:gap",
            "dieu:fixture:amendment:gap",
            "dieu:fixture:dependency:gap",
            f"{seed.dieu_id}:gap",
        ],
        overflow=False,
    )
    filtered, removed = filter_incoming_reference_ambiguities(
        expansion,
        non_dependency_edge_types=["DAN_CHIEU"],
    )
    assert removed == ("dieu:fixture:old_reference:gap",)
    assert filtered.temporal_ambiguities == [
        "dieu:fixture:amendment:gap",
        "dieu:fixture:dependency:gap",
        f"{seed.dieu_id}:gap",
    ]


class _BaseRound18Tools:
    def __init__(self) -> None:
        self._runtime = SimpleNamespace(neo4j_config=object())
        self.titles = {
            "dieu:fixture:wrong": "Nghĩa vụ của người lao động khi kết thúc công việc",
            "dieu:fixture:right": (
                "Nghĩa vụ của người sử dụng lao động khi kết thúc công việc"
            ),
        }
        self.raw_text = {
            "owner:right:remedy": (
                "Người sử dụng lao động và người lao động thỏa thuận bồi thường."
            ),
            "owner:right:circumstance": (
                "Người sử dụng lao động phải trả cho người lao động tiền lương "
                "trong những ngày không báo trước."
            ),
        }
        self.metadata = [
            {
                "dieu_id": "dieu:fixture:right",
                "owner_id": "owner:right:remedy",
                "version_id": "version:right:remedy",
                "source_doc_name": "fixture_doc",
            },
            {
                "dieu_id": "dieu:fixture:right",
                "owner_id": "owner:right:circumstance",
                "version_id": "version:right:circumstance",
                "source_doc_name": "fixture_doc",
            },
        ]
        self.last_trace = SimpleNamespace(
            title_colbert_nominee_dieu_id="dieu:fixture:right"
        )
        self.authority = (
            {"fixture_doc": {"doc_type": "bo_luat"}},
            {},
            {},
        )


class _DelegatingTools:
    def __init__(self, base: _BaseRound18Tools) -> None:
        self._inner = base
        self.last_trace = base.last_trace
        self.hits = [
            _hit("dieu:fixture:wrong", "owner:wrong", "version:wrong", 0.8),
            _hit("dieu:fixture:right", "owner:right:remedy", "version:right:remedy", 0.7),
        ]

    def retrieve(self, query: str, *, domain: str, as_of_date: str | None):
        return list(self.hits)

    def expand(self, hits, *, as_of_date: str | None):
        return ExpansionResult(list(hits), [], [], [], [], [], False)


def test_role_gate_promotes_only_existing_article_and_reselects_owner(monkeypatch) -> None:
    profile = load_round18_role_aware_profile()
    base = _BaseRound18Tools()
    inner = _DelegatingTools(base)
    monkeypatch.setattr(
        "legal_poc.phase15_round18_role_aware._temporal_eligible",
        lambda *_args, **_kwargs: True,
    )
    adapter = Round18RoleAwareRetrievalAdapter(inner, profile)
    hits = adapter.retrieve(
        "Người sử dụng lao động cho người lao động nghỉ ngay không báo trước, "
        "có được bồi thường không?",
        domain="lao_dong",
        as_of_date="2026-08-09",
    )
    assert [hit.dieu_id for hit in hits] == [
        "dieu:fixture:right",
        "dieu:fixture:wrong",
    ]
    assert hits[0].owner_id == "owner:right:circumstance"
    assert adapter.role_trace.applied is True


def test_role_gate_is_noop_when_original_title_role_matches_question(monkeypatch) -> None:
    profile = load_round18_role_aware_profile()
    base = _BaseRound18Tools()
    inner = _DelegatingTools(base)
    inner.hits.reverse()
    monkeypatch.setattr(
        "legal_poc.phase15_round18_role_aware._temporal_eligible",
        lambda *_args, **_kwargs: True,
    )
    adapter = Round18RoleAwareRetrievalAdapter(inner, profile)
    hits = adapter.retrieve(
        "Người sử dụng lao động thay đổi công việc của người lao động.",
        domain="lao_dong",
        as_of_date="2026-08-09",
    )
    assert hits == inner.hits
    assert adapter.role_trace.applied is False


def test_role_gate_recovers_matching_high_authority_article_from_top_five(
    monkeypatch,
) -> None:
    profile = load_round18_role_aware_profile()
    base = _BaseRound18Tools()
    base.titles.update(
        {
            "dieu:fixture:neutral": "Quy định chung về kết thúc công việc",
            "dieu:fixture:employee_low": "Nghĩa vụ của người lao động khi nghỉ việc",
            "dieu:fixture:employee_high": "Nghĩa vụ của người lao động khi nghỉ việc",
        }
    )
    base.raw_text.update(
        {
            "owner:employee:low": (
                "Người lao động phải bồi thường khi không báo trước."
            ),
            "owner:employee:high": (
                "Người lao động phải bồi thường cho người sử dụng lao động "
                "trong những ngày không báo trước."
            ),
        }
    )
    base.metadata.extend(
        [
            {
                "dieu_id": "dieu:fixture:employee_low",
                "owner_id": "owner:employee:low",
                "version_id": "version:employee:low",
                "source_doc_name": "low_doc",
            },
            {
                "dieu_id": "dieu:fixture:employee_high",
                "owner_id": "owner:employee:high",
                "version_id": "version:employee:high",
                "source_doc_name": "high_doc",
            },
        ]
    )
    base.authority = (
        {
            "low_doc": {"doc_type": "thong_tu"},
            "high_doc": {"doc_type": "bo_luat"},
        },
        {},
        {},
    )
    inner = _DelegatingTools(base)
    inner.hits = [
        _hit("dieu:fixture:neutral", "owner:neutral", "version:neutral", 0.9),
        RetrievalHit(
            dieu_id="dieu:fixture:employee_low",
            owner_id="owner:employee:low",
            version_id="version:employee:low",
            source_doc_name="low_doc",
            score=0.8,
        ),
        RetrievalHit(
            dieu_id="dieu:fixture:employee_high",
            owner_id="owner:employee:high",
            version_id="version:employee:high",
            source_doc_name="high_doc",
            score=0.7,
        ),
    ]
    monkeypatch.setattr(
        "legal_poc.phase15_round18_role_aware._temporal_eligible",
        lambda *_args, **_kwargs: True,
    )
    adapter = Round18RoleAwareRetrievalAdapter(inner, profile)

    hits = adapter.retrieve(
        "Người lao động không báo trước thì có phải bồi thường không?",
        domain="lao_dong",
        as_of_date="2026-08-09",
    )

    assert hits[0].dieu_id == "dieu:fixture:employee_high"
    assert adapter.role_trace.applied is True


def test_role_gate_is_noop_without_obligation_query_marker(monkeypatch) -> None:
    profile = load_round18_role_aware_profile()
    base = _BaseRound18Tools()
    base.titles["dieu:fixture:neutral"] = "Quy định chung về thời gian làm việc"
    inner = _DelegatingTools(base)
    inner.hits[0] = _hit(
        "dieu:fixture:neutral",
        "owner:neutral",
        "version:neutral",
        0.8,
    )
    monkeypatch.setattr(
        "legal_poc.phase15_round18_role_aware._temporal_eligible",
        lambda *_args, **_kwargs: True,
    )
    adapter = Round18RoleAwareRetrievalAdapter(inner, profile)

    hits = adapter.retrieve(
        "Người sử dụng lao động thay đổi giờ làm của người lao động.",
        domain="lao_dong",
        as_of_date="2026-08-09",
    )

    assert hits == inner.hits
    assert adapter.role_trace.applied is False


def test_profile_validator_is_bounded_and_runtime_has_no_provision_exception() -> None:
    assert validate_demo_retrieval_profile(ROUND18_ROLE_AWARE_PROFILE) == (
        ROUND18_ROLE_AWARE_PROFILE
    )
    source = Path("poc/src/legal_poc/phase15_round18_role_aware.py").read_text(
        encoding="utf-8"
    )
    forbidden_patterns = [
        r"(?i)người\s+sử\s+dụng\s+lao\s+động.*nghỉ\s+việc",
        r"(?i)(?:dieu|điều|khoan|khoản)\s*[: ]\s*\d+",
    ]
    assert all(re.search(pattern, source) is None for pattern in forbidden_patterns)
