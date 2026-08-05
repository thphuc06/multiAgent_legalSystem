from __future__ import annotations

import unicodedata

import pytest
from legal_poc.io_utils import (
    ensure_doc_number_list,
    normalize_doc_number,
    normalize_nfc,
    stable_hash,
)


def test_doc_number_remains_a_list_and_normalizes_aliases() -> None:
    value = [" 145/2020/NĐ–CP ", "12/2022/NĐ-CP"]

    assert ensure_doc_number_list(value) == [
        "145/2020/NĐ-CP",
        "12/2022/NĐ-CP",
    ]


def test_doc_number_rejects_unexpected_scalar_type() -> None:
    with pytest.raises(TypeError):
        ensure_doc_number_list(123)


def test_unicode_is_normalized_to_nfc() -> None:
    decomposed = unicodedata.normalize("NFD", "Đất đai")

    assert normalize_nfc(decomposed) == "Đất đai"
    assert unicodedata.is_normalized("NFC", normalize_nfc(decomposed))


def test_stable_hash_and_number_normalization_are_deterministic() -> None:
    assert stable_hash(42, "a", "b") == stable_hash(42, "a", "b")
    assert stable_hash(42, "a", "b") != stable_hash(43, "a", "b")
    assert normalize_doc_number(" 36/2024/QH15. ") == "36/2024/QH15"
