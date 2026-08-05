"""Exercises `benefit_calculator` directly, no Neo4j/Ollama needed (it is
wired into the real `specialist_lao_dong` runtime as of Phase 7.9, opt-in
via `SpecialistRuntime(numeric_calculator_enabled=True)`, but its own logic
has no such dependency)."""

from __future__ import annotations

from legal_poc.benefit_calculator import (
    LaborFormula,
    LaborFormulaSet,
    LaborFormulaVariable,
    calculate_benefit,
    derive_severance_facts,
    load_labor_formulas,
    tinh_so_nam_lam_viec,
)

_VARIABLES = {
    "luong_thang": LaborFormulaVariable(
        kieu="number", mo_ta="test", nguon_fact_key="luong_binh_quan_6_thang"
    ),
    "so_nam_lam_viec": LaborFormulaVariable(
        kieu="number", mo_ta="test", nguon_fact_key="so_nam_lam_viec_tro_cap"
    ),
}


def _approved_formula(formula_id: str, cong_thuc: str) -> LaborFormula:
    return LaborFormula(
        formula_id=formula_id,
        ten=f"test formula {formula_id}",
        cong_thuc=cong_thuc,
        bien=_VARIABLES,
        can_cu=["test citation"],
        reviewed_by="unit test fixture, not a real legal reviewer",
        review_status="approved",
        provenance="unit test fixture, not a real corpus citation",
    )


def test_real_data_file_formulas_are_approved_by_project_owner_not_a_lawyer() -> None:
    # 2026-08-01: the project owner explicitly approved both real formulas
    # for demo/technical-testing purposes (review_status="approved"), while
    # `reviewed_by` honestly discloses this is NOT a legal professional's
    # sign-off. calculate_benefit now produces a real number for complete
    # facts -- the review gate itself (tested exhaustively above with a
    # synthetic pending formula) is unaffected; only this real data file's
    # own status changed.
    formulas = load_labor_formulas()
    for formula in formulas.formulas:
        assert formula.review_status == "approved"
        assert "luật sư" in formula.reviewed_by or "pháp lý" in formula.reviewed_by
        result = calculate_benefit(
            formula.formula_id,
            {"luong_binh_quan_6_thang": 10_000_000, "so_nam_lam_viec_tro_cap": 3},
        )
        assert result.status == "OK"
        assert result.ket_qua is not None


def test_approved_formula_tro_cap_thoi_viec_shape_computes_correctly() -> None:
    formula_set = LaborFormulaSet(
        formulas=[
            _approved_formula(
                "tro_cap_thoi_viec_test", "0.5 * luong_thang * so_nam_lam_viec"
            )
        ]
    )
    result = calculate_benefit(
        "tro_cap_thoi_viec_test",
        {"luong_binh_quan_6_thang": 10_000_000, "so_nam_lam_viec_tro_cap": 3},
        formulas=formula_set,
    )
    assert result.status == "OK"
    assert result.ket_qua == 15_000_000.0


def test_approved_formula_tro_cap_mat_viec_lam_floor_applies() -> None:
    # so_nam_lam_viec=0.5 -> 1 * luong * 0.5 = 0.5*luong, below the 2-month
    # floor from Điều 8 Khoản 2 NĐ 145/2020 -> max(...) must select 2*luong.
    formula_set = LaborFormulaSet(
        formulas=[
            _approved_formula(
                "tro_cap_mat_viec_lam_test",
                "max(1 * luong_thang * so_nam_lam_viec, 2 * luong_thang)",
            )
        ]
    )
    result = calculate_benefit(
        "tro_cap_mat_viec_lam_test",
        {"luong_binh_quan_6_thang": 10_000_000, "so_nam_lam_viec_tro_cap": 0.5},
        formulas=formula_set,
    )
    assert result.status == "OK"
    assert result.ket_qua == 20_000_000.0


def test_approved_formula_above_floor_uses_the_per_year_amount() -> None:
    formula_set = LaborFormulaSet(
        formulas=[
            _approved_formula(
                "tro_cap_mat_viec_lam_test",
                "max(1 * luong_thang * so_nam_lam_viec, 2 * luong_thang)",
            )
        ]
    )
    result = calculate_benefit(
        "tro_cap_mat_viec_lam_test",
        {"luong_binh_quan_6_thang": 10_000_000, "so_nam_lam_viec_tro_cap": 5},
        formulas=formula_set,
    )
    assert result.status == "OK"
    assert result.ket_qua == 50_000_000.0


def test_missing_fact_returns_thieu_fact_not_a_crash() -> None:
    formula_set = LaborFormulaSet(
        formulas=[_approved_formula("test_formula", "0.5 * luong_thang * so_nam_lam_viec")]
    )
    result = calculate_benefit(
        "test_formula",
        {"luong_binh_quan_6_thang": 10_000_000},  # so_nam_lam_viec_tro_cap missing
        formulas=formula_set,
    )
    assert result.status == "THIEU_FACT"
    assert "so_nam_lam_viec_tro_cap" in result.missing_facts


def test_unknown_formula_id_returns_typed_error() -> None:
    formula_set = LaborFormulaSet(
        formulas=[_approved_formula("test_formula", "0.5 * luong_thang * so_nam_lam_viec")]
    )
    result = calculate_benefit("does_not_exist", {}, formulas=formula_set)
    assert result.status == "UNKNOWN_FORMULA"


def test_unsafe_expression_is_blocked_not_executed() -> None:
    formula_set = LaborFormulaSet(
        formulas=[
            _approved_formula(
                "malicious_test", '__import__("os").system("echo pwned")'
            )
        ]
    )
    result = calculate_benefit(
        "malicious_test",
        {"luong_binh_quan_6_thang": 1, "so_nam_lam_viec_tro_cap": 1},
        formulas=formula_set,
    )
    # simpleeval must refuse this -- never actually execute it.
    assert result.status == "ERROR"
    assert result.ket_qua is None


def test_tinh_so_nam_lam_viec_full_years_no_remainder() -> None:
    assert tinh_so_nam_lam_viec(36) == 3.0


def test_tinh_so_nam_lam_viec_remainder_at_boundary_6_months_rounds_to_half_year() -> None:
    # Điều 8 Khoản 3(c): "ít hơn hoặc bằng 06 tháng được tính bằng 1/2 năm"
    assert tinh_so_nam_lam_viec(36 + 6) == 3.5


def test_tinh_so_nam_lam_viec_remainder_just_above_6_months_rounds_to_full_year() -> None:
    # "trên 06 tháng được tính bằng 01 năm làm việc"
    assert tinh_so_nam_lam_viec(36 + 7) == 4.0


def test_tinh_so_nam_lam_viec_remainder_1_month_rounds_to_half_year() -> None:
    assert tinh_so_nam_lam_viec(36 + 1) == 3.5


def test_tinh_so_nam_lam_viec_subtracts_bhtn_months() -> None:
    assert tinh_so_nam_lam_viec(36, so_thang_da_tham_gia_bhtn=12) == 2.0


def test_tinh_so_nam_lam_viec_subtracts_previously_paid_months() -> None:
    assert tinh_so_nam_lam_viec(36, so_thang_da_duoc_chi_tra_truoc=12) == 2.0


def test_tinh_so_nam_lam_viec_never_negative() -> None:
    assert tinh_so_nam_lam_viec(6, so_thang_da_tham_gia_bhtn=100) == 0.0


def test_tinh_so_nam_lam_viec_zero_months() -> None:
    assert tinh_so_nam_lam_viec(0) == 0.0


def test_tinh_so_nam_lam_viec_feeds_directly_into_calculate_benefit() -> None:
    # End-to-end of the two new pieces together: a realistic case, 3 nam 8
    # thang thuc te, tru 2 thang BHTN -> 3 nam 6 thang -> lam tron 3.5 nam.
    so_nam = tinh_so_nam_lam_viec(3 * 12 + 8, so_thang_da_tham_gia_bhtn=2)
    assert so_nam == 3.5
    formula_set = LaborFormulaSet(
        formulas=[
            _approved_formula(
                "tro_cap_thoi_viec_test", "0.5 * luong_thang * so_nam_lam_viec"
            )
        ]
    )
    result = calculate_benefit(
        "tro_cap_thoi_viec_test",
        {"luong_binh_quan_6_thang": 8_000_000, "so_nam_lam_viec_tro_cap": so_nam},
        formulas=formula_set,
    )
    assert result.status == "OK"
    assert result.ket_qua == 14_000_000.0


# ---------------------------------------------------------------------------
# Phase 10: derive_severance_facts -- pure, deterministic post-processing of
# NarrativeFactExtractionRuntime.extract_facts(...)'s raw output.
# ---------------------------------------------------------------------------


def test_derive_severance_facts_full_extraction() -> None:
    raw = {
        "so_thang_lam_viec_thuc_te": 36,
        "luong_binh_quan_6_thang": 10_000_000,
        "so_thang_da_tham_gia_bhtn": None,
        "so_thang_da_duoc_chi_tra_truoc": None,
    }
    facts, notes = derive_severance_facts(raw)
    assert facts == {"so_nam_lam_viec_tro_cap": 3.0, "luong_binh_quan_6_thang": 10_000_000}
    defaulted_keys = {note["fact_key"] for note in notes if note.get("defaulted_to") == 0}
    assert defaulted_keys == {"so_thang_da_tham_gia_bhtn", "so_thang_da_duoc_chi_tra_truoc"}


def test_derive_severance_facts_missing_months_worked_returns_empty() -> None:
    raw = {
        "so_thang_lam_viec_thuc_te": None,
        "luong_binh_quan_6_thang": 10_000_000,
        "so_thang_da_tham_gia_bhtn": None,
        "so_thang_da_duoc_chi_tra_truoc": None,
    }
    facts, notes = derive_severance_facts(raw)
    assert facts == {}
    assert any(note["fact_key"] == "so_thang_lam_viec_thuc_te" for note in notes)


def test_derive_severance_facts_missing_salary_still_derives_years() -> None:
    raw = {
        "so_thang_lam_viec_thuc_te": 24,
        "luong_binh_quan_6_thang": None,
        "so_thang_da_tham_gia_bhtn": 0,
        "so_thang_da_duoc_chi_tra_truoc": 0,
    }
    facts, notes = derive_severance_facts(raw)
    assert facts == {"so_nam_lam_viec_tro_cap": 2.0}
    assert "luong_binh_quan_6_thang" not in facts
    assert any(note["fact_key"] == "luong_binh_quan_6_thang" for note in notes)


def test_derive_severance_facts_respects_stated_bhtn_and_prior_payment() -> None:
    raw = {
        "so_thang_lam_viec_thuc_te": 40,
        "luong_binh_quan_6_thang": 5_000_000,
        "so_thang_da_tham_gia_bhtn": 4,
        "so_thang_da_duoc_chi_tra_truoc": 0,
    }
    facts, notes = derive_severance_facts(raw)
    # 40 - 4 = 36 thang -> 3.0 nam tron, khong lam tron le
    assert facts["so_nam_lam_viec_tro_cap"] == 3.0
    defaulted_keys = {note["fact_key"] for note in notes if note.get("defaulted_to") == 0}
    assert defaulted_keys == set()  # both were explicitly stated, no defaulting occurred
