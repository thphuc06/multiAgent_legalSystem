from __future__ import annotations

from pathlib import Path

import pytest
from legal_poc import domain_tagging
from legal_poc.domain_tagging import (
    _aggregate_window_predictions,
    _predict_window,
    _prediction_schema,
    _validate_model_manifest,
    _validate_prediction,
    select_candidates,
    window_version_text,
)
from legal_poc.environment import (
    load_domain_tagging_config,
    load_domain_taxonomy,
    load_filter_config,
)
from legal_poc.errors import DomainTaggingError
from legal_poc.models import DomainFilterRules, DomainLabel
from pydantic import ValidationError


def test_fourth_taxonomy_label_flows_through_schema_and_candidate_engine() -> None:
    taxonomy = load_domain_taxonomy()
    extra = DomainLabel(
        id="thue",
        name_vi="Thuế",
        description="Nghĩa vụ thuế và quản lý thuế.",
        inclusion_rules=["Quản lý và nghĩa vụ thuế."],
        exclusion_rules=["Không dùng cho khoản thu không phải thuế."],
    )
    taxonomy = taxonomy.model_copy(update={"labels": [*taxonomy.labels, extra]})
    filter_config = load_filter_config()
    filter_config = filter_config.model_copy(
        update={
            "domains": {
                **filter_config.domains,
                "thue": DomainFilterRules(
                    legal_area_allowlist=[],
                    title_patterns=["\\bthuế\\b"],
                    authority_patterns=[],
                    authority_title_patterns=[],
                ),
            }
        }
    )
    config = load_domain_tagging_config()
    config = config.model_copy(
        update={
            "selection": config.selection.model_copy(
                update={"audit_probability_count": 0}
            )
        }
    )
    owner_id = "dieu:doc:main:1"
    version = {
        "id": "phien_ban:demo",
        "owner_id": owner_id,
        "source_doc_name": "doc",
        "text": "Quy định về thuế.",
        "text_sha256": "a" * 64,
    }
    nodes = {
        owner_id: {"id": owner_id, "domain_labels": ["thue"]},
        "van_ban:doc": {"id": "van_ban:doc", "domain_labels": ["thue"]},
    }

    candidates, inherited = select_candidates(
        [version], nodes, [], taxonomy, config, filter_config
    )

    assert taxonomy.label_ids[-1] == "thue"
    assert _prediction_schema(taxonomy.label_ids)["properties"]["labels"]["items"][
        "enum"
    ][-1] == "thue"
    assert inherited[version["id"]] == ["thue"]
    assert candidates == []


def test_candidate_signals_include_source_owner_and_rule_disagreement() -> None:
    taxonomy = load_domain_taxonomy()
    config = load_domain_tagging_config()
    config = config.model_copy(
        update={
            "selection": config.selection.model_copy(
                update={"audit_probability_count": 0}
            )
        }
    )
    owner_id = "dieu:owner:main:1"
    version = {
        "id": "phien_ban:mismatch",
        "owner_id": owner_id,
        "source_doc_name": "source",
        "text": "Quy định về người lao động và hợp đồng lao động.",
        "text_sha256": "b" * 64,
    }
    nodes = {
        owner_id: {"id": owner_id, "domain_labels": ["giao_thong"]},
        "van_ban:source": {
            "id": "van_ban:source",
            "domain_labels": ["lao_dong"],
        },
    }

    candidates, _ = select_candidates(
        [version],
        nodes,
        [],
        taxonomy,
        config,
        load_filter_config(),
    )

    assert candidates[0]["candidate_signals"] == [
        "rule_signal_disagreement",
        "source_owner_domain_mismatch",
    ]


def test_windowing_covers_text_exactly_and_uses_child_boundaries() -> None:
    text = "0123456789ABCDEFGHIJ"
    owner = {
        "id": "dieu:doc:main:1",
        "node_type": "Dieu",
        "char_start": 100,
        "char_end": 120,
        "raw_text": text,
    }
    nodes = [
        {
            "id": "khoan:dieu:doc:main:1:1",
            "char_start": 108,
            "char_end": 114,
        }
    ]

    windows = window_version_text(text, owner, nodes, max_chars=9)

    assert "".join(row["text"] for row in windows) == text
    assert [(row["start"], row["end"]) for row in windows] == [
        (0, 8),
        (8, 14),
        (14, 20),
    ]
    assert all(len(row["text"]) <= 9 for row in windows)


@pytest.mark.parametrize(
    "content",
    [
        '{"labels":["lao_dong","lao_dong"],"confidence":"high","evidence":[]}',
        (
            '{"labels":["lao_dong"],"confidence":"high",'
            '"evidence":[{"label":"lao_dong","quote":"không có"}]}'
        ),
        '{"labels":["ngoai_taxonomy"],"confidence":"high","evidence":[]}',
        '{"labels":["lao_dong"],',
    ],
)
def test_invalid_duplicate_truncated_or_unverifiable_json_is_rejected(
    content: str,
) -> None:
    with pytest.raises((ValueError, ValidationError)):
        _validate_prediction(content, "hợp đồng lao động", ["lao_dong"])


def test_invalid_model_response_retries_then_abstains(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    config = load_domain_tagging_config()
    taxonomy = load_domain_taxonomy()
    calls = 0

    class _Message:
        content = '{"labels":["lao_dong"],'

    class _Response:
        message = _Message()

    def invalid_chat(**_: object) -> _Response:
        nonlocal calls
        calls += 1
        return _Response()

    monkeypatch.setattr(domain_tagging, "OLLAMA_CACHE_DIR", tmp_path)
    monkeypatch.setattr(domain_tagging.ollama, "chat", invalid_chat)
    prediction, from_cache = _predict_window(
        {
            "node_id": "phien_ban:test",
            "owner_id": "dieu:test:main:1",
        },
        {"start": 0, "end": 4, "text": "text"},
        taxonomy,
        config,
        {"digest": "digest"},
        replay_only=False,
        slot="primary",
    )

    assert calls == config.promotion.invalid_response_retries + 1
    assert prediction["status"] == "abstained_invalid_response"
    assert from_cache is False


def test_window_disagreement_is_preserved_for_review() -> None:
    result = _aggregate_window_predictions(
        [
            {
                "labels": ["lao_dong"],
                "confidence": "high",
                "evidence": [],
                "status": "valid",
            },
            {
                "labels": ["dat_dai"],
                "confidence": "medium",
                "evidence": [],
                "status": "valid",
            },
        ],
        ["lao_dong", "giao_thong", "dat_dai"],
        "primary",
    )
    assert result["labels"] == ["dat_dai", "lao_dong"]
    assert result["confidence"] == "medium"
    assert result["window_label_disagreement"] is True


def test_model_adapter_or_digest_drift_is_hard_fail() -> None:
    config = load_domain_tagging_config()
    manifest = {
        "model": config.model.name,
        "short_id": "wrong",
        "architecture": config.model.expected_architecture,
        "parameter_count": config.model.expected_parameters,
        "quantization": config.model.expected_quantization,
        "context_length": config.model.expected_context_length,
        "has_adapter": True,
        "adapter": "none",
    }
    with pytest.raises(DomainTaggingError, match="manifest drift"):
        _validate_model_manifest(manifest, config)


def test_runtime_python_contains_no_locked_corpus_fact_literals() -> None:
    source_root = Path(__file__).resolve().parents[2] / "poc" / "src" / "legal_poc"
    source = "\n".join(
        path.read_text(encoding="utf-8")
        for path in sorted(source_root.glob("*.py"))
    )
    forbidden = {
        "132982",
        "169350",
        "174400",
        "173920",
        "2024-08-01",
        "2025-01-01",
        "2026-01-01",
        "locked 146",
    }
    assert not {token for token in forbidden if token in source}
