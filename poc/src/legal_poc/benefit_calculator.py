"""`benefit_calculator` mechanism (`agent-orchestration-spec.md` §4.3, §7.2).

Wired into the real `specialist_lao_dong` runtime since Phase 7.9, opt-in
via `SpecialistRuntime(numeric_calculator_enabled=True)`
(`specialist_lao_dong.py`) -- every other caller is unaffected by default.
Loads `data/labor_formulas.json` and evaluates a formula's `cong_thuc` via
`simpleeval` (never a bare `eval()`), but **refuses to produce a number for
any formula whose `review_status` is not `"approved"`** -- this is the
project's own rule made mechanical: "APPLY: chỉ chạy calculator khi artefact
công thức đã có provenance/review" (`agent-orchestration-spec.md` §4.3).

The two formulas currently in `data/labor_formulas.json` (trợ cấp thôi việc,
trợ cấp mất việc làm) are `review_status: "pending_legal_review"` -- drawn
from `document/research-tro-cap-thoi-viec-mat-viec-lam-2026-08.md`, not yet
confirmed by a legal professional. Calling this module against them today
always returns `REVIEW_PENDING`, never a spendable amount.
"""

from __future__ import annotations

import json
from typing import Any, Literal, Protocol

from pydantic import Field
from simpleeval import simple_eval

from legal_poc.models import StrictModel
from legal_poc.paths import PROJECT_ROOT

LABOR_FORMULAS_PATH = PROJECT_ROOT / "data" / "labor_formulas.json"

_SAFE_FUNCTIONS = {"max": max, "min": min}


class LaborFormulaVariable(StrictModel):
    kieu: Literal["number", "integer", "date", "bool"]
    mo_ta: str = Field(min_length=1)
    nguon_fact_key: str = Field(min_length=1)


class LaborFormula(StrictModel):
    formula_id: str = Field(min_length=1)
    ten: str = Field(min_length=1)
    dieu_kien_ap_dung: str = ""
    cong_thuc: str = Field(min_length=1)
    bien: dict[str, LaborFormulaVariable]
    can_cu: list[str] = Field(min_length=1)
    vi_du: dict[str, Any] | None = None
    reviewed_by: str = Field(min_length=1)
    review_status: Literal["pending_legal_review", "approved"]
    provenance: str = Field(min_length=1)


class LaborFormulaSet(StrictModel):
    formulas: list[LaborFormula] = Field(min_length=1)

    @property
    def by_id(self) -> dict[str, LaborFormula]:
        return {formula.formula_id: formula for formula in self.formulas}


class BenefitCalculatorResult(StrictModel):
    status: Literal["OK", "REVIEW_PENDING", "THIEU_FACT", "UNKNOWN_FORMULA", "ERROR"]
    formula_id: str
    ket_qua: float | None = None
    missing_facts: list[str] = Field(default_factory=list)
    dien_giai: str
    can_cu: list[str] = Field(default_factory=list)


def tinh_so_nam_lam_viec(
    so_thang_lam_viec_thuc_te: int,
    *,
    so_thang_da_tham_gia_bhtn: int = 0,
    so_thang_da_duoc_chi_tra_truoc: int = 0,
) -> float:
    """Điều 8 Khoản 3 Nghị định 145/2020/NĐ-CP -- xác định `so_nam_lam_viec`
    (đầu vào của `calculate_benefit`) từ tổng số tháng làm việc thực tế.

    Nguyên văn Khoản 3: "Thời gian làm việc để tính trợ cấp thôi việc, trợ
    cấp mất việc làm là tổng thời gian người lao động đã làm việc thực tế
    cho người sử dụng lao động trừ đi thời gian người lao động đã tham gia
    bảo hiểm thất nghiệp... và thời gian làm việc đã được người sử dụng lao
    động chi trả trợ cấp thôi việc, trợ cấp mất việc làm."

    Nguyên văn Khoản 3(c) (quy tắc làm tròn): "được tính theo năm (đủ 12
    tháng); trường hợp có tháng lẻ ít hơn hoặc bằng 06 tháng được tính bằng
    1/2 năm, trên 06 tháng được tính bằng 01 năm làm việc."

    **Cố ý KHÔNG nhận ngày bắt đầu/ngày kết thúc làm tham số.** Luật (theo
    những gì đã đọc trực tiếp từ Điều 8 -- xem
    `document/research-tro-cap-thoi-viec-mat-viec-lam-2026-08.md`) không quy
    định cách quy đổi ngày dương lịch cụ thể sang "số tháng làm việc thực
    tế" (vd một tháng làm việc chưa đủ 30 ngày có tính tròn tháng hay không)
    -- quy ước đó CHƯA được nghiên cứu/xác minh, nên hàm này nhận thẳng
    `so_thang_lam_viec_thuc_te` đã tính sẵn (nguyên) làm đầu vào, chỉ áp
    dụng đúng phần đã xác minh: trừ BHTN/đã chi trả trước đó, rồi làm tròn
    năm theo Khoản 3(c). Việc quy đổi ngày->tháng là việc còn lại, chưa làm.
    """

    thang_tinh_tro_cap = (
        so_thang_lam_viec_thuc_te - so_thang_da_tham_gia_bhtn - so_thang_da_duoc_chi_tra_truoc
    )
    if thang_tinh_tro_cap < 0:
        thang_tinh_tro_cap = 0
    so_nam_tron = thang_tinh_tro_cap // 12
    thang_le = thang_tinh_tro_cap % 12
    if thang_le == 0:
        phan_le = 0.0
    elif thang_le <= 6:
        phan_le = 0.5
    else:
        phan_le = 1.0
    return float(so_nam_tron) + phan_le


def derive_severance_facts(
    raw: dict[str, Any],
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Phase 10 (narrative fact extraction): turns
    `NarrativeFactExtractionRuntime.extract_facts(...)`'s raw output into
    the two `data/labor_formulas.json` `nguon_fact_key`s the calculator
    reads (`so_nam_lam_viec_tro_cap`, `luong_binh_quan_6_thang`), calling
    `tinh_so_nam_lam_viec` -- never re-implementing its rounding logic
    here. Deterministic, pure Python; no model call.

    If `so_thang_lam_viec_thuc_te` is missing (narrative didn't state it,
    or it failed re-validation), nothing can be derived -- returns
    `({}, audit_notes)` rather than guessing; the calculator will still
    (honestly) refuse a number either way once called, since both real
    formulas remain `review_status: "pending_legal_review"`, but no silent
    fabrication happens regardless.

    When `so_thang_da_tham_gia_bhtn`/`so_thang_da_duoc_chi_tra_truoc`
    weren't stated, they default to 0 (matching `tinh_so_nam_lam_viec`'s
    own defaults) -- each default is recorded in `audit_notes` for the
    caller to log (`intake_graph_phase10.py` appends these to
    `state.audit_log`; this phase does not surface them into
    `SpecialistIssue.assumptions`, since no Communicator exists yet to
    display them to a real user)."""

    audit_notes: list[dict[str, Any]] = []
    so_thang_lam_viec_thuc_te = raw.get("so_thang_lam_viec_thuc_te")
    if so_thang_lam_viec_thuc_te is None:
        audit_notes.append(
            {
                "fact_key": "so_thang_lam_viec_thuc_te",
                "extracted": None,
                "note": "không trích xuất được từ narrative -- không thể suy ra so_nam_lam_viec",
            }
        )
        return {}, audit_notes

    so_thang_da_tham_gia_bhtn = raw.get("so_thang_da_tham_gia_bhtn")
    if so_thang_da_tham_gia_bhtn is None:
        audit_notes.append(
            {
                "fact_key": "so_thang_da_tham_gia_bhtn",
                "extracted": None,
                "defaulted_to": 0,
                "note": "narrative không đề cập, giả định 0 tháng",
            }
        )
        so_thang_da_tham_gia_bhtn = 0

    so_thang_da_duoc_chi_tra_truoc = raw.get("so_thang_da_duoc_chi_tra_truoc")
    if so_thang_da_duoc_chi_tra_truoc is None:
        audit_notes.append(
            {
                "fact_key": "so_thang_da_duoc_chi_tra_truoc",
                "extracted": None,
                "defaulted_to": 0,
                "note": "narrative không đề cập, giả định 0 tháng",
            }
        )
        so_thang_da_duoc_chi_tra_truoc = 0

    so_nam_lam_viec_tro_cap = tinh_so_nam_lam_viec(
        int(so_thang_lam_viec_thuc_te),
        so_thang_da_tham_gia_bhtn=int(so_thang_da_tham_gia_bhtn),
        so_thang_da_duoc_chi_tra_truoc=int(so_thang_da_duoc_chi_tra_truoc),
    )
    facts: dict[str, Any] = {"so_nam_lam_viec_tro_cap": so_nam_lam_viec_tro_cap}
    audit_notes.append(
        {
            "fact_key": "so_nam_lam_viec_tro_cap",
            "derived_from": {
                "so_thang_lam_viec_thuc_te": so_thang_lam_viec_thuc_te,
                "so_thang_da_tham_gia_bhtn": so_thang_da_tham_gia_bhtn,
                "so_thang_da_duoc_chi_tra_truoc": so_thang_da_duoc_chi_tra_truoc,
            },
            "value": so_nam_lam_viec_tro_cap,
        }
    )

    luong_binh_quan_6_thang = raw.get("luong_binh_quan_6_thang")
    if luong_binh_quan_6_thang is not None:
        facts["luong_binh_quan_6_thang"] = luong_binh_quan_6_thang
    else:
        audit_notes.append(
            {
                "fact_key": "luong_binh_quan_6_thang",
                "extracted": None,
                "note": "không trích xuất được từ narrative",
            }
        )

    return facts, audit_notes


class BenefitCalculatorFn(Protocol):
    """Structural type for `specialist_engine.py`'s new optional
    `benefit_calculator` parameter -- `calculate_benefit` itself satisfies
    this (its extra keyword-only `formulas` argument has a default, so
    callers that only pass `(formula_id, facts)` positionally are fine)."""

    def __call__(self, formula_id: str, facts: dict[str, Any]) -> BenefitCalculatorResult: ...


def load_labor_formulas() -> LaborFormulaSet:
    with LABOR_FORMULAS_PATH.open("r", encoding="utf-8") as handle:
        raw = json.load(handle)
    return LaborFormulaSet.model_validate({"formulas": raw})


def calculate_benefit(
    formula_id: str,
    facts: dict[str, Any],
    *,
    formulas: LaborFormulaSet | None = None,
) -> BenefitCalculatorResult:
    """Never raises for ordinary failure modes (unknown formula, unreviewed
    formula, missing fact, malformed expression) -- always returns a typed
    result the caller can act on deterministically."""

    formula_set = formulas if formulas is not None else load_labor_formulas()
    formula = formula_set.by_id.get(formula_id)
    if formula is None:
        return BenefitCalculatorResult(
            status="UNKNOWN_FORMULA",
            formula_id=formula_id,
            dien_giai=f"Không tìm thấy formula_id '{formula_id}' trong labor_formulas.json.",
        )

    if formula.review_status != "approved":
        return BenefitCalculatorResult(
            status="REVIEW_PENDING",
            formula_id=formula_id,
            dien_giai=(
                f"Công thức '{formula.ten}' chưa qua review pháp lý "
                f"(review_status='{formula.review_status}', reviewed_by="
                f"'{formula.reviewed_by}') -- không thể tính số tiền."
            ),
            can_cu=formula.can_cu,
        )

    missing = [
        variable.nguon_fact_key
        for variable in formula.bien.values()
        if facts.get(variable.nguon_fact_key) is None
    ]
    if missing:
        return BenefitCalculatorResult(
            status="THIEU_FACT",
            formula_id=formula_id,
            missing_facts=missing,
            dien_giai=f"Thiếu fact để tính '{formula.ten}': {missing}.",
            can_cu=formula.can_cu,
        )

    mapped = {
        name: facts[variable.nguon_fact_key] for name, variable in formula.bien.items()
    }
    try:
        value = simple_eval(formula.cong_thuc, names=mapped, functions=_SAFE_FUNCTIONS)
        ket_qua = float(value)
    except Exception as error:  # noqa: BLE001 -- any evaluator failure is ERROR, never a crash
        return BenefitCalculatorResult(
            status="ERROR",
            formula_id=formula_id,
            dien_giai=f"Lỗi khi tính '{formula.ten}': {error}",
            can_cu=formula.can_cu,
        )

    return BenefitCalculatorResult(
        status="OK",
        formula_id=formula_id,
        ket_qua=ket_qua,
        dien_giai=f"{formula.ten} = {formula.cong_thuc} = {ket_qua}",
        can_cu=formula.can_cu,
    )


# Thin, explicit alias so callers (e.g. `specialist_lao_dong.py`, in a future
# task) can pass the real function in without writing their own wrapper.
default_benefit_calculator: BenefitCalculatorFn = calculate_benefit
