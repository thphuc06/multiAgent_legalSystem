from __future__ import annotations

from types import SimpleNamespace

from legal_poc.neo4j_phase import ExpansionResult
from legal_poc.phase15_5_authority_scope import (
    AuthorityScopeRetrievalAdapter,
    load_phase15_authority_scope_profile,
    validate_phase15_authority_scope_profile,
)
from legal_poc.phase15_round18_role_aware import (
    Round18RoleAwareRetrievalAdapter,
    load_round18_role_aware_profile,
)
from legal_poc.retrieval import RetrievalHit


def _hit(
    article: str,
    owner: str,
    source: str,
    score: float,
) -> RetrievalHit:
    return RetrievalHit(
        dieu_id=article,
        owner_id=owner,
        version_id=f"version:{owner}",
        source_doc_name=source,
        score=score,
    )


class _BaseTools:
    def __init__(self) -> None:
        self._runtime = SimpleNamespace(neo4j_config=object())
        self.last_trace = SimpleNamespace(selection_reason="body_only")
        self.titles = {
            "article:lower": "Nghĩa vụ của người lao động khi nghỉ việc",
            "article:higher": "Nghĩa vụ của người lao động khi nghỉ việc",
            "article:employer": (
                "Nghĩa vụ của người sử dụng lao động khi chấm dứt công việc"
            ),
        }
        self.raw_text = {
            "owner:lower": "Người lao động phải bồi thường khi không báo trước.",
            "owner:higher": (
                "Người lao động phải bồi thường cho người sử dụng lao động "
                "khi vi phạm thời hạn báo trước."
            ),
            "owner:employer": (
                "Người sử dụng lao động bồi thường cho người lao động."
            ),
        }
        self.metadata = [
            {
                "dieu_id": article,
                "owner_id": owner,
                "version_id": f"version:{owner}",
                "source_doc_name": source,
            }
            for article, owner, source in (
                ("article:lower", "owner:lower", "lower_source"),
                ("article:higher", "owner:higher", "higher_source"),
                ("article:employer", "owner:employer", "employer_source"),
            )
        ]
        self.authority = (
            {
                "lower_source": {"doc_type": "thong_tu"},
                "higher_source": {"doc_type": "bo_luat"},
                "employer_source": {"doc_type": "bo_luat"},
            },
            {},
            {},
        )


class _CandidateTools:
    def __init__(self, base: _BaseTools) -> None:
        self._inner = base
        self.hits = [
            _hit("article:lower", "owner:lower", "lower_source", 0.9),
            _hit("article:higher", "owner:higher", "higher_source", 0.8),
            _hit("article:employer", "owner:employer", "employer_source", 0.7),
        ]

    @property
    def last_trace(self):
        return self._inner.last_trace

    def retrieve(self, query: str, *, domain: str, as_of_date: str | None):
        return list(self.hits)

    def expand(self, hits, *, as_of_date: str | None):
        return ExpansionResult(list(hits), [], [], [], [], [], False)


def _adapter(monkeypatch):
    monkeypatch.setattr(
        "legal_poc.phase15_round18_role_aware._temporal_eligible",
        lambda *_args, **_kwargs: True,
    )
    base = _BaseTools()
    candidates = _CandidateTools(base)
    role_profile = load_round18_role_aware_profile()
    role_adapter = Round18RoleAwareRetrievalAdapter(candidates, role_profile)
    adapter = AuthorityScopeRetrievalAdapter(
        role_adapter,
        load_phase15_authority_scope_profile(),
        role_profile,
    )
    return adapter, candidates, base


def test_profile_is_self_hashed_and_protects_predecessors() -> None:
    profile = load_phase15_authority_scope_profile()
    hashes = validate_phase15_authority_scope_profile(profile)
    assert profile.frozen_predecessors_modified is False
    assert len(hashes) >= 4


def test_general_same_role_query_promotes_strictly_higher_authority(
    monkeypatch,
) -> None:
    adapter, candidates, _base = _adapter(monkeypatch)
    before_articles = {hit.dieu_id for hit in candidates.hits}

    hits = adapter.retrieve(
        "Người lao động tự nghỉ mà không báo trước thì có phải bồi thường không?",
        domain="lao_dong",
        as_of_date="2026-08-09",
    )

    assert hits[0].dieu_id == "article:higher"
    assert {hit.dieu_id for hit in hits} == before_articles
    assert adapter.authority_scope_trace.applied is True
    assert adapter.authority_scope_trace.reason == (
        "same_role_higher_authority_recovery"
    )
    assert adapter.authority_scope_trace.top_article_set_invariant is True


def test_explicit_instrument_identity_preserves_original_selection(
    monkeypatch,
) -> None:
    adapter, candidates, base = _adapter(monkeypatch)
    base.last_trace.selection_reason = "identity"

    hits = adapter.retrieve(
        "Người lao động không báo trước thì có trách nhiệm gì?",
        domain="lao_dong",
        as_of_date="2026-08-09",
    )

    assert hits == candidates.hits
    assert adapter.authority_scope_trace.applied is False
    assert adapter.authority_scope_trace.reason == (
        "explicit_instrument_identity_preserved"
    )


def test_different_role_candidate_cannot_be_promoted(monkeypatch) -> None:
    adapter, candidates, base = _adapter(monkeypatch)
    base.authority[0]["higher_source"]["doc_type"] = "thong_tu"

    hits = adapter.retrieve(
        "Người lao động không báo trước thì có phải bồi thường không?",
        domain="lao_dong",
        as_of_date="2026-08-09",
    )

    assert hits == candidates.hits
    assert adapter.authority_scope_trace.applied is False


def test_non_obligation_query_does_not_activate_authority_guard(monkeypatch) -> None:
    adapter, candidates, _base = _adapter(monkeypatch)

    hits = adapter.retrieve(
        "Người lao động muốn tìm quy định về thời giờ làm việc.",
        domain="lao_dong",
        as_of_date="2026-08-09",
    )

    assert hits == candidates.hits
    assert adapter.authority_scope_trace.reason == "relation_gate_not_satisfied"


def test_candidate_outside_configured_window_is_not_promoted(monkeypatch) -> None:
    adapter, candidates, base = _adapter(monkeypatch)
    fillers = [
        _hit(f"article:filler:{index}", f"owner:filler:{index}", "lower_source", 0.8)
        for index in range(4)
    ]
    for hit in fillers:
        base.titles[hit.dieu_id] = "Nghĩa vụ của người lao động khi làm việc"
        base.raw_text[hit.owner_id] = "Người lao động có nghĩa vụ trong công việc."
        base.metadata.append(
            {
                "dieu_id": hit.dieu_id,
                "owner_id": hit.owner_id,
                "version_id": hit.version_id,
                "source_doc_name": hit.source_doc_name,
            }
        )
    high = candidates.hits[1]
    candidates.hits = [candidates.hits[0], *fillers, high]

    hits = adapter.retrieve(
        "Người lao động không báo trước thì có phải bồi thường không?",
        domain="lao_dong",
        as_of_date="2026-08-09",
    )

    assert hits == candidates.hits
    assert adapter.authority_scope_trace.applied is False
    assert adapter.authority_scope_trace.candidate_window_size == 5
