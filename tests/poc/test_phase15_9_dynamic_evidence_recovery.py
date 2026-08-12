from __future__ import annotations

from types import SimpleNamespace

import pytest
from legal_poc import intake_graph_phase13 as graph_module
from legal_poc import phase15_9_dynamic_evidence_recovery as module
from legal_poc.phase13_dynamic_sufficiency import (
    OllamaPreliminaryGradingPlanner,
    PreliminaryCandidateGrade,
)
from legal_poc.phase15_9_dynamic_evidence_recovery import (
    DynamicEvidenceQueryPlanner,
    load_dynamic_evidence_recovery_profile,
    order_recovery_items_for_specialist,
    select_relevant_recovery_items,
    validate_recovery_queries,
)
from legal_poc.specialist_models import RelevanceGrade
from legal_poc.sufficiency_runtime import SufficiencyRuntime


def test_profile_is_non_sealed_opt_in_and_hash_bound() -> None:
    profile = load_dynamic_evidence_recovery_profile()

    assert profile.default_enabled is False
    assert profile.historical_artifacts_modified is False
    assert profile.legal_conclusions_from_planner is False
    assert profile.requires_verified_retrieval is True


def test_query_validation_is_case_agnostic_and_rejects_invention() -> None:
    profile = load_dynamic_evidence_recovery_profile().model_copy(
        update={"maximum_recovery_queries": 5}
    )
    question = (
        "Người lao động có quyền từ chối làm thêm giờ khi công ty không hỏi "
        "ý kiến không?"
    )
    accepted = validate_recovery_queries(
        question,
        [
            question,
            "điều kiện làm thêm giờ và sự đồng ý của người lao động",
            "Điều 107 quy định công ty phải hỏi ý kiến",
            "quy định hoàn toàn không liên quan",
            "quyền người lao động khi công ty yêu cầu làm thêm giờ",
            "quyền người lao động khi công ty yêu cầu làm thêm giờ",
        ],
        profile=profile,
    )

    assert accepted == [
        "điều kiện làm thêm giờ và sự đồng ý của người lao động",
        "quyền người lao động khi công ty yêu cầu làm thêm giờ",
    ]


def test_planner_only_triggers_for_declared_recoverable_abstentions() -> None:
    runtime = SufficiencyRuntime(client=object())
    planner = DynamicEvidenceQueryPlanner(runtime.config, client=object())

    assert planner.eligible(["PLANNER_ABSTAIN:INSUFFICIENT_EVIDENCE"])
    assert planner.eligible(["DUPLICATE_REWRITE", "INVALID_PLANNER_DECISION"])
    assert not planner.eligible(["UPSTREAM_EXPANSION_ERROR"])
    assert not planner.eligible(
        ["DUPLICATE_REWRITE", "UPSTREAM_EXPANSION_ERROR"]
    )


def test_planner_revalidates_provider_queries(monkeypatch: pytest.MonkeyPatch) -> None:
    runtime = SufficiencyRuntime(client=object())
    planner = DynamicEvidenceQueryPlanner(runtime.config, client=object())
    monkeypatch.setattr(
        module,
        "_cached_chat",
        lambda *_args, **_kwargs: {
            "queries": [
                "người sử dụng lao động ép người lao động viết đơn xin nghỉ",
                "Điều 999 cho phép sa thải ngay",
            ]
        },
    )

    queries = planner.plan(
        question=(
            "Người sử dụng lao động dọa cho người lao động nghỉ nếu không tự "
            "viết đơn, nhưng chưa có quyết định."
        ),
        abstention_reasons=["PLANNER_ABSTAIN:INSUFFICIENT_EVIDENCE"],
    )

    assert queries == [
        "người sử dụng lao động ép người lao động viết đơn xin nghỉ"
    ]


def test_preliminary_grader_requires_exact_candidate_coverage(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    items = [
        SimpleNamespace(
            evidence_id="evidence_01",
            citation=SimpleNamespace(
                dieu_id="dieu:doc:main:1",
                khoan_id="khoan:dieu:doc:main:1:1",
            ),
            text="quy định thứ nhất",
        ),
        SimpleNamespace(
            evidence_id="evidence_02",
            citation=SimpleNamespace(
                dieu_id="dieu:doc:main:2",
                khoan_id="khoan:dieu:doc:main:2:1",
            ),
            text="quy định thứ hai",
        ),
    ]
    captured_schema = None

    def fake_chat(*_args, **kwargs):
        nonlocal captured_schema
        captured_schema = kwargs["schema"]
        return {
            "grades": [
                {
                    "evidence_id": "evidence_01",
                    "relevant": True,
                    "topic_label": "chủ đề",
                },
                {
                    "evidence_id": "evidence_01",
                    "relevant": False,
                    "topic_label": "chủ đề khác",
                },
            ]
        }

    monkeypatch.setattr(
        "legal_poc.phase13_dynamic_sufficiency._cached_chat",
        fake_chat,
    )
    planner = OllamaPreliminaryGradingPlanner(
        SufficiencyRuntime(client=object()).config,
        client=object(),
    )

    assert planner.grade(question="câu hỏi", items=items) is None
    grades_schema = captured_schema["properties"]["grades"]
    assert grades_schema["minItems"] == 2
    assert grades_schema["maxItems"] == 2
    assert (
        grades_schema["items"]["properties"]["topic_label"]["maxLength"]
        == 80
    )


def test_dynamic_node_uses_only_retrieval_verified_recovery(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class FakeItem:
        def __init__(self, evidence_id: str) -> None:
            self.evidence_id = evidence_id
            self.owner_id = "owner_verified"
            self.citation = SimpleNamespace(version_id="version_verified")

        def model_copy(self, *, update):
            return FakeItem(update["evidence_id"])

        def model_dump(self, **_kwargs):
            return {"evidence_id": self.evidence_id}

    item = FakeItem("evidence_verified_recovery")
    item_two = FakeItem("evidence_verified_recovery_two")
    item_two.owner_id = "owner_verified_two"
    item_two.citation = SimpleNamespace(version_id="version_verified_two")
    baseline = SimpleNamespace(
        run_id="a" * 64,
        status="ABSTAIN",
        packet=None,
        abstention_reasons=["PLANNER_ABSTAIN:INSUFFICIENT_EVIDENCE"],
    )
    recovered = SimpleNamespace(
        run_id="b" * 64,
        status="EVIDENCE_READY",
        packet=SimpleNamespace(items=[item, item_two]),
        abstention_reasons=[],
    )

    class FakeTools:
        def __init__(self, *_args, **_kwargs) -> None:
            self.calls = 0

        def retrieve_and_verify(self, *_args, **_kwargs):
            self.calls += 1
            if self.calls == 1:
                return baseline, SimpleNamespace(status="PASSTHROUGH_ABSTAIN")
            return recovered, SimpleNamespace(status="VERIFIED")

    class FakeGrader:
        def __init__(self, *_args, **_kwargs) -> None:
            pass

        def grade(self, **_kwargs):
            graded_items = _kwargs["items"]
            return [
                PreliminaryCandidateGrade(
                    evidence_id=graded_item.evidence_id,
                    relevant=True,
                    topic_label=f"topic_{index}",
                )
                for index, graded_item in enumerate(graded_items, start=1)
            ]

    class FakeQueryPlanner:
        def plan(self, **_kwargs):
            return ["truy vấn thay thế có căn cứ từ câu hỏi"]

    monkeypatch.setattr(graph_module, "VerificationBackedTools", FakeTools)
    monkeypatch.setattr(graph_module, "OllamaPreliminaryGradingPlanner", FakeGrader)
    sufficiency = SimpleNamespace(
        config=object(),
        dynamic_query_planner=FakeQueryPlanner(),
    )
    node = graph_module._make_dynamic_preliminary_assess(
        SimpleNamespace(verification_runtime=object()),
        sufficiency,
        cache_mode="bypass",
    )

    result = node(
        SimpleNamespace(
            case_id="case_recovery",
            question="câu hỏi",
            intake_domain_hint="lao_dong",
            as_of_date="2026-08-11",
        )
    )

    assert result["dynamic_grade_outcome"] == "CORRECT"
    assert result["dynamic_retrieval_run_id"] == recovered.run_id
    assert result["audit_log"][0]["recovery_query_count"] == 1
    assert result["audit_log"][0]["recovery_verified_count"] == 1


def test_recovery_selection_uses_exact_llm_grade_coverage() -> None:
    items = [
        SimpleNamespace(evidence_id="evidence_01"),
        SimpleNamespace(evidence_id="evidence_02"),
        SimpleNamespace(evidence_id="evidence_03"),
    ]
    grades = [
        RelevanceGrade(evidence_id="evidence_01", relevant=False),
        RelevanceGrade(evidence_id="evidence_02", relevant=True),
        RelevanceGrade(evidence_id="evidence_03", relevant=True),
    ]

    selected = select_relevant_recovery_items(items, grades)

    assert [item.evidence_id for item in selected] == [
        "evidence_02",
        "evidence_03",
    ]


@pytest.mark.parametrize(
    "grades",
    [
        [RelevanceGrade(evidence_id="evidence_01", relevant=True)],
        [
            RelevanceGrade(evidence_id="evidence_01", relevant=True),
            RelevanceGrade(evidence_id="evidence_01", relevant=False),
        ],
        [
            RelevanceGrade(evidence_id="evidence_01", relevant=True),
            RelevanceGrade(evidence_id="evidence_03", relevant=True),
        ],
    ],
)
def test_recovery_selection_fails_closed_on_grade_id_drift(grades) -> None:
    items = [
        SimpleNamespace(evidence_id="evidence_01"),
        SimpleNamespace(evidence_id="evidence_02"),
    ]

    assert select_relevant_recovery_items(items, grades) == []


def test_prefiltered_relevance_preserves_negative_decision_then_delegates() -> None:
    item = SimpleNamespace(evidence_id="evidence_01")
    first = [RelevanceGrade(evidence_id="evidence_01", relevant=False)]

    class Inner:
        def grade_relevance(self, _question, _items):
            return [RelevanceGrade(evidence_id="evidence_01", relevant=True)]

    planner = module._PrefilteredRelevancePlanner(Inner(), first)

    assert planner.grade_relevance("câu hỏi", [item]) == first
    assert planner.grade_relevance("câu hỏi", [item]) == [
        RelevanceGrade(evidence_id="evidence_01", relevant=True)
    ]


def test_recovery_primary_uses_specialist_guidance_check_not_article_keywords() -> None:
    incomplete = SimpleNamespace(
        evidence_id="evidence_01",
        owner_id="owner:first",
        citation=SimpleNamespace(dieu_id="dieu:first", khoan_id=None),
        graph_edges=[
            {
                "type": "HUONG_DAN",
                "from_id": "owner:first",
                "to_id": "owner:missing",
                "properties": {"pham_vi": "mot_phan"},
            }
        ],
    )
    complete = SimpleNamespace(
        evidence_id="evidence_02",
        owner_id="owner:second",
        citation=SimpleNamespace(dieu_id="dieu:second", khoan_id=None),
        graph_edges=[],
    )

    ordered = order_recovery_items_for_specialist([incomplete, complete])

    assert [item.evidence_id for item in ordered] == [
        "evidence_02",
        "evidence_01",
    ]
