"""Streamlit Multi-Agent Debug & Testing Studio (Phases 7.7 to 15)

Drive a real Vietnamese legal query through the complete multi-agent pipeline:
1. Phase 14 Triage Router & Emergency Crisis Detector (Pre-LLM 0ms hotline emergency check + multi-label domain tagging)
2. Phase 9 Intake Classification (tra_cuu vs vu_viec)
3. Phase 12 Case Context & Parties/Timeline Extraction
4. Phase 13 Sufficiency & Initial Clarification (Checklist selection, grounded fact extraction, Sufficiency Score calculation, and interactive LangGraph interrupt() question batching)
5. Phase 10 Narrative Facts & Phase 11 Question Rewrite
6. Phase 7.7 Specialist Retrieval (BGE-M3 + Neo4j Graph), CRAG self-grading, and numeric calculator.
7. Phase 15 LegalOpinion → Aggregator → Verifier → Communicator composition.

Run:
    uv run streamlit run poc/scripts/debug_ui.py
"""

from __future__ import annotations

import os
import sys
import uuid
from datetime import date
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT / "poc" / "src"))


def _load_env_files() -> None:
    env_paths = [
        PROJECT_ROOT / ".env",
        PROJECT_ROOT / "poc" / "neo4j" / ".env",
    ]
    for env_path in env_paths:
        if env_path.exists():
            for line in env_path.read_text(encoding="utf-8").splitlines():
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    k, v = line.split("=", 1)
                    k_str = k.strip()
                    if k_str and k_str not in os.environ:
                        os.environ[k_str] = v.strip()


_load_env_files()

import streamlit as st  # noqa: E402
from langgraph.checkpoint.memory import InMemorySaver  # noqa: E402
from langgraph.types import Command  # noqa: E402
from legal_poc.case_context_extractor import CaseContextExtractionRuntime  # noqa: E402
from legal_poc.emergency_llm_runtime import detect_emergency_llm  # noqa: E402
from legal_poc.intake_classifier import IntakeClassifierRuntime  # noqa: E402
from legal_poc.intake_graph_phase15 import build_phase15_full_graph  # noqa: E402
from legal_poc.narrative_fact_extractor import NarrativeFactExtractionRuntime  # noqa: E402
from legal_poc.phase15_models import Phase15CaseState  # noqa: E402
from legal_poc.phase15_round18 import build_phase15_specialist_runtime  # noqa: E402
from legal_poc.phase15_runtime import Phase15SpecialistRuntime  # noqa: E402
from legal_poc.question_rewriter import QuestionRewriteRuntime  # noqa: E402
from legal_poc.specialist_lao_dong import SpecialistRuntime  # noqa: E402
from legal_poc.sufficiency_runtime import SufficiencyRuntime  # noqa: E402
from legal_poc.triage_runtime import (  # noqa: E402
    TriageRuntime,
    load_emergency_catalog,
)

st.set_page_config(
    page_title="Multi-Agent Legal System -- Testing & Debug Studio",
    page_icon="⚖️",
    layout="wide",
)


_Runtimes = tuple[
    SpecialistRuntime,
    IntakeClassifierRuntime,
    NarrativeFactExtractionRuntime,
    QuestionRewriteRuntime,
    CaseContextExtractionRuntime,
    SufficiencyRuntime,
    TriageRuntime,
]


def get_runtimes(retrieval_profile: str) -> _Runtimes:
    cached_profile = st.session_state.get("_runtime_retrieval_profile")
    cached = st.session_state.get("_runtime_bundle")
    if cached is not None and cached_profile == retrieval_profile:
        return cached
    if cached is not None:
        cached[0].close()
    runtimes: _Runtimes = (
        build_phase15_specialist_runtime(
            retrieval_profile,
            numeric_calculator_enabled=True,
        ),
        IntakeClassifierRuntime(),
        NarrativeFactExtractionRuntime(),
        QuestionRewriteRuntime(),
        CaseContextExtractionRuntime(),
        SufficiencyRuntime(),
        TriageRuntime(),
    )
    st.session_state["_runtime_retrieval_profile"] = retrieval_profile
    st.session_state["_runtime_bundle"] = runtimes
    return runtimes


_VERIFICATION_STATUS_EXPLAIN = {
    "VERIFIED": "Bằng chứng qua được cả 4 lớp kiểm tra (existence/temporal/quote/provenance).",
    "REJECTED": "Bằng chứng bị kiểm tra xác định từ chối (sai trích dẫn/hết hiệu lực/không khớp câu chữ...).",
    "PASSTHROUGH_ABSTAIN": (
        "Hệ thống nhận diện ngay từ đầu là không thể trả lời an toàn -- bỏ qua bước tự chấm điểm."
    ),
}


def _render_attempts(attempts: list[dict[str, Any]], *, start_index: int) -> None:
    for offset, attempt in enumerate(attempts):
        with st.expander(
            f"Bước {start_index + offset}: Truy hồi lần {attempt['attempt']} -- "
            f"verdict={attempt['verdict']}, outcome={attempt['outcome']}",
            expanded=True,
        ):
            st.write(f"**Câu truy hồi thực tế:** {attempt['query']}")
            st.write(
                f"**Xác minh:** `{attempt['verification_status']}` · "
                f"**Lý do:** `{attempt['reason_code']}`"
            )
            explain = _VERIFICATION_STATUS_EXPLAIN.get(attempt["verification_status"])
            if explain:
                st.caption(f"ℹ️ {explain}")
            st.json(attempt)


def _render_overview(latest_output: dict[str, Any]) -> None:
    with st.expander(
        "Tổng quan lượt gọi Specialist (model_calls / tool_calls / latency)", expanded=True
    ):
        cols = st.columns(4)
        cols[0].metric("Số lần gọi model", latest_output.get("model_calls"))
        cols[1].metric("Số lần gọi tool", latest_output.get("tool_calls"))
        cols[2].metric("Thời gian (ms)", f"{latest_output.get('total_latency_ms', 0):.0f}")
        cols[3].metric("Đúng ngân sách?", "✅" if latest_output.get("budget_compliant") else "❌")
        st.caption(
            f"run_id: `{latest_output.get('run_id')}` · "
            f"verdict_trace: `{latest_output.get('verdict_trace')}`"
        )


def _render_final(final_state: dict[str, Any]) -> None:
    latest_output = final_state.get("latest_output") or {}
    final_answer = final_state.get("final_answer")
    final_verification = final_state.get("final_verification") or {}
    communicator = final_state.get("communicator_output") or {}
    if final_answer:
        if communicator.get("status") == "ANSWER":
            st.success("⚖️ Câu trả lời cuối sau Aggregator + Verifier + Communicator")
        elif communicator.get("status") == "SAFE_FAILURE":
            st.error("🛑 Final Verifier đã chặn câu trả lời không bảo đảm toàn vẹn")
        else:
            st.warning("⚠️ Hệ thống dừng an toàn vì chưa đủ căn cứ")
        st.markdown(final_answer)
        st.caption(
            "Final Verifier: "
            f"`{final_verification.get('status')}` · "
            f"defects=`{final_verification.get('defect_codes', [])}` · "
            "phạm vi kiểm tra: structural grounding, chưa phải thẩm định pháp lý độc lập."
        )
    elif latest_output:
        st.warning(
            "Specialist đã chạy nhưng Phase 15 chưa tạo được final_answer; "
            f"specialist_status=`{latest_output.get('status')}`."
        )


def _reset_case() -> None:
    for key in (
        "graph",
        "config",
        "state_first",
        "state_resume",
        "stage",
        "pause_payload",
        "emergency_match",
        "triage_entries",
        "unsupported_domain",
    ):
        st.session_state.pop(key, None)


# ---------------- SIDEBAR CONTROLS ----------------
st.sidebar.title("⚙️ Cấu hình Multi-Agent Studio")

os.environ.pop("LLM_BACKEND", None)
st.sidebar.info("🔵 Backend đã khóa bởi compatibility profile: qwen3:8b (Ollama)")

retrieval_profile_choice = st.sidebar.selectbox(
    "🔎 Retrieval profile:",
    options=["baseline_r2", "round18_experimental"],
    index=0,
    help=(
        "Baseline R2 là mặc định. Round 18 là nhánh on-demand ColBERT "
        "NON_SEALED_EXPERIMENTAL và không phải blind-validation PASS."
    ),
)

cache_mode_choice = st.sidebar.selectbox(
    "💾 Cache Mode:",
    options=["bypass"],
    index=0,
    help=(
        "Phase 15 compatibility profile bắt buộc bypass để không đọc/ghi cache "
        "của các phase đã đóng băng."
    ),
)
st.sidebar.warning(
    "🧪 Runtime profile: "
    + (
        "NON_SEALED_EXPERIMENTAL (Round 18 on-demand)"
        if retrieval_profile_choice == "round18_experimental"
        else "NON_SEALED_POC_ONLY (baseline R2)"
    )
    + " — không phải sealed PASS hay thẩm định pháp lý."
)

if st.sidebar.button("🧹 Xóa cuộc hội thoại / Thử ca mới"):
    _reset_case()
    st.rerun()

st.sidebar.divider()
st.sidebar.markdown(
    "**Dự án Multi-Agent Tư vấn Pháp luật Việt Nam**\n"
    "- **Phase 15**: Aggregator, Final Verifier & Communicator\n"
    "- **Phase 14**: Triage & Emergency Detector\n"
    "- **Phase 13**: Intake Sufficiency & Clarification\n"
    "- **Phase 12**: Case Context & Timeline\n"
    "- **Phase 7.7**: Specialist Engine & Neo4j CRAG"
)

# ---------------- MAIN APP HEADER ----------------
st.title("⚖️ Hệ thống Multi-Agent Tư vấn Pháp luật Việt Nam")
st.caption(
    "Giao diện thử nghiệm tương tác: Trực quan hóa quy trình làm việc từng bước (traceable workflow) "
    "của các Agent -- từ tiếp nhận, chẩn đoán khẩn cấp, đánh giá độ đủ thông tin, hỏi đáp tương tác, đến tra cứu Neo4j."
)

(
    specialist_runtime,
    intake_runtime,
    extractor_runtime,
    rewriter_runtime,
    context_runtime,
    sufficiency_runtime,
    triage_runtime,
) = get_runtimes(retrieval_profile_choice)

with st.form("ask_form", clear_on_submit=False):
    question = st.text_area(
        "Nhập câu hỏi hoặc câu chuyện của bạn (tiếng Việt tự do):",
        height=110,
        placeholder="Ví dụ: Tôi làm việc ở công ty được 3 năm, vừa bị công ty đơn phương sa thải không báo trước và không trả trợ cấp thôi việc. Hiện tại tôi bị chồng ở nhà đánh đập bóp cổ...",
    )
    submitted = st.form_submit_button("🚀 Gửi câu hỏi cho Hệ thống Multi-Agent")

if submitted and question.strip():
    _reset_case()
    case_id = uuid.uuid4().hex

    with st.status("🤖 Hệ thống Multi-Agent đang tiến hành suy luận realtime...", expanded=True) as status_box:
        st.write("🚨 **Bước 1/4**: Chẩn đoán Khẩn cấp (Phase 14.5 LLM Safety Guardrail)...")
        emergency_catalog = load_emergency_catalog()
        emergency_match = detect_emergency_llm(
            question.strip(),
            catalog=emergency_catalog,
            backend_override="ollama",
        )
        st.session_state["emergency_match"] = emergency_match

        if emergency_match is not None:
            st.session_state["stage"] = "emergency_halt"
            status_box.update(label="🛑 Phát hiện tình huống khẩn cấp! Đã ngắt tiến trình tự động.", state="error", expanded=True)
        else:
            st.write("🚦 **Bước 2/4**: Định tuyến Lĩnh vực & Phân loại Yêu cầu (Phase 14 Triage & Phase 9 Intake)...")
            triage_entries, _ = triage_runtime.route_case_file(
                question_of_user=question.strip(),
                narrative_raw=question.strip(),
                cache_mode=cache_mode_choice,
            )
            st.session_state["triage_entries"] = triage_entries

            st.write("👤 **Bước 3/4**: Trích xuất Nhân vật & Mốc thời gian (Phase 12 Case File Context)...")
            st.write("📋 **Bước 4/4**: Thẩm định Tiêu chuẩn & Tính điểm Đủ thông tin (Phase 13 Intake Sufficiency)...")

            graph = build_phase15_full_graph(
                Phase15SpecialistRuntime(specialist_runtime),
                intake_runtime,
                extractor_runtime,
                rewriter_runtime,
                context_runtime,
                sufficiency_runtime,
                checkpointer=InMemorySaver(),
                upstream_cache_mode=cache_mode_choice,
                context_cache_mode=cache_mode_choice,
                sufficiency_cache_mode=cache_mode_choice,
            )
            detected_domain = (
                triage_entries[0].domain
                if triage_entries and hasattr(triage_entries[0], "domain")
                else "lao_dong"
            )
            if detected_domain != "lao_dong":
                st.session_state["stage"] = "unsupported_domain"
                st.session_state["unsupported_domain"] = detected_domain
                status_box.update(
                    label="⏸️ Chưa có specialist cho lĩnh vực được định tuyến.",
                    state="error",
                    expanded=False,
                )
            else:
                state = Phase15CaseState(
                    case_id=case_id,
                    question=question.strip(),
                    question_of_user=question.strip(),
                    narrative_raw=question.strip(),
                    domain="lao_dong",
                    intake_domain_hint="lao_dong",
                    consultation_date=date.today().isoformat(),
                )
                config = {"configurable": {"thread_id": case_id}}
                try:
                    result = graph.invoke(state, config=config)
                except Exception as error:  # noqa: BLE001
                    st.error(f"Lỗi khi thực thi Graph: {error}")
                    result = None

                if result is not None:
                    st.session_state["graph"] = graph
                    st.session_state["config"] = config
                    st.session_state["state_first"] = result
                    if "__interrupt__" in result:
                        st.session_state["stage"] = "awaiting_answer"
                        st.session_state["pause_payload"] = result["__interrupt__"][0].value
                        status_box.update(
                            label=(
                                "💬 Đã xong phân tích ban đầu -- "
                                "Cần hỏi bổ sung thông tin!"
                            ),
                            state="running",
                            expanded=False,
                        )
                    else:
                        st.session_state["stage"] = "done"
                        status_box.update(
                            label="✅ Hoàn tất suy luận thành công!",
                            state="complete",
                            expanded=False,
                        )

# ---------------- DISPLAY WORKFLOW TRACE ----------------

# 🚨 STEP 1: PHASE 14 EMERGENCY CHECK & TRIAGE ROUTER
if "emergency_match" in st.session_state:
    st.divider()
    st.subheader("🚨 Bước 1: Phase 14 -- Triage Router & Emergency Crisis Detector")
    emergency = st.session_state["emergency_match"]

    if emergency is not None:
        reasoning_str = f"\n**Phân tích ngữ nghĩa LLM (Reasoning):** {emergency.reasoning}\n" if emergency.reasoning else ""
        indicators_str = f"**Dấu hiệu nhận biết:** `{', '.join(emergency.detected_indicators)}`\n" if emergency.detected_indicators else ""
        st.error(
            f"### 🛑 PHÁT HIỆN TÌNH HUỐNG KHẨN CẤP ({emergency.emergency_level})\n"
            f"**Phân loại tình huống:** {emergency.display_name} (`category_id: {emergency.category_id}`)\n"
            f"**Phương thức nhận diện:** `{emergency.matched_keyword}`\n"
            f"{reasoning_str}"
            f"{indicators_str}\n"
            "**Hệ thống lập tức ngắt tiến trình tự động (on_escalation) để bảo đảm an toàn.**"
        )
        st.markdown(
            "#### 📞 DÃY ĐƯỜNG DÂY NÓNG HỖ TRỢ KHẨN CẤP CHÍNH THỨC:\n"
            "- **111**: Tổng đài Quốc gia Bảo vệ Trẻ em & Phòng chống Bạo lực gia đình (Luật PCBLGĐ 2022)\n"
            "- **113**: Cảnh sát phản ứng nhanh\n"
            "- **115**: Cấp cứu Y tế\n"
            "- **096 306 1414**: Tổng đài Ngày Mai (Hỗ trợ khủng hoảng tâm lý / trầm cảm)\n"
        )
    else:
        st.success("✅ Kiểm tra an toàn: Không phát hiện dấu hiệu khẩn cấp.")
        triage_entries = st.session_state.get("triage_entries", [])
        cols = st.columns(len(triage_entries) if triage_entries else 1)
        for i, entry in enumerate(triage_entries):
            with cols[i]:
                st.metric(
                    label=f"Lĩnh vực: {entry.domain}",
                    value=f"Mức độ: {entry.muc_lien_quan.upper()}",
                    delta=entry.khia_canh,
                )
        unsupported_domain = st.session_state.get("unsupported_domain")
        if unsupported_domain:
            st.warning(
                "Phase 15.0 hiện chỉ có `specialist_lao_dong`; "
                f"lĩnh vực `{unsupported_domain}` đã được triage nhưng dừng an toàn, "
                "không fallback sang specialist lao động."
            )

# 🔍 STEP 2+: PHASE 9-13 FULL WORKFLOW
if "state_first" in st.session_state:
    state_first = st.session_state["state_first"]

    # STEP 2: PHASE 9 CLASSIFICATION
    st.subheader("📌 Bước 2: Phase 9 -- Phân loại Yêu cầu (`loai_yeu_cau`)")
    loai_yeu_cau = state_first.get("loai_yeu_cau")
    st.info(f"**Kết quả phân loại:** `{loai_yeu_cau}`")

    # STEP 3: PHASE 12 CASE CONTEXT
    with st.expander("👤 Bước 3: Phase 12 -- Case File Context & Parties / Timeline", expanded=True):
        col1, col2 = st.columns(2)
        with col1:
            st.write("**Nhân vật liên quan (Parties):**")
            st.json(state_first.get("parties") or [])
        with col2:
            st.write("**Mốc thời gian (Timeline):**")
            st.json(state_first.get("timeline") or [])
        st.write(f"**Ngày tư vấn / Mốc xét hiệu lực (as_of_dates):** `{state_first.get('as_of_dates')}`")

    # STEP 4: PHASE 13 SUFFICIENCY ASSESSMENT & CHECKLISTS
    with st.expander("📋 Bước 4: Phase 13 -- Intake Sufficiency & Checklist Selection", expanded=True):
        st.write(f"**Checklists được hệ thống chọn:** `{state_first.get('selected_checklist_ids')}`")
        raw_score = state_first.get("sufficiency_score") or {}
        if isinstance(raw_score, dict):
            score_val = float(next(iter(raw_score.values()), 0.0)) if raw_score else 0.0
        elif isinstance(raw_score, (int, float)):
            score_val = float(raw_score)
        else:
            score_val = 0.0

        status = state_first.get("sufficiency_status", "UNKNOWN")
        st.progress(min(max(score_val, 0.0), 1.0), text=f"Sufficiency Score: {score_val:.2f} / 0.70 (Trạng thái: {status})")

        st.write("**Dữ liệu thực tế trích xuất từ lời kể (Fact Evidence):**")
        st.json(state_first.get("fact_evidence") or {})

    # STEP 5: INTERRUPT / CLARIFICATION BATCH QUESTIONING
    if st.session_state.get("stage") == "awaiting_answer":
        payload = st.session_state.get("pause_payload") or {}
        questions_list = payload.get("questions", [])
        if not questions_list and "cau_hoi" in payload:
            questions_list = [payload]

        st.warning(
            f"### 💬 HỆ THỐNG CẦN HỎI BỔ SUNG THÔNG TIN (Vòng {state_first.get('initial_clarify_rounds', 1)})\n"
            "Vui lòng cung cấp các thông tin dưới đây để hệ thống đánh giá đủ căn cứ:"
        )
        with st.form("resume_form"):
            user_answers = {}
            for q in questions_list:
                st.write(f"**❓ Câu hỏi:** {q.get('cau_hoi')}")
                st.caption(f"💡 *Lý do:* {q.get('vi_sao_hoi')}")
                ans = st.text_input(f"Câu trả lời của bạn (`{q.get('fact_key')}`):", key=f"ans_{q.get('fact_key')}")
                if ans.strip():
                    user_answers[q.get("fact_key")] = ans.strip()
                st.write("---")

            answered = st.form_submit_button("📩 Gửi toàn bộ câu trả lời và tiếp tục tiến trình")

        if answered and user_answers:
            graph = st.session_state["graph"]
            config = st.session_state["config"]
            with st.status("🚀 Đang nạp dữ kiện mới & Kích hoạt Specialist Subagent tra cứu Neo4j...", expanded=True) as status_box_resume:
                st.write("📥 **Cập nhật dữ kiện**: Nạp câu trả lời vào Hồ sơ (Phase 13 State)...")
                st.write("✏️ **Bước 5**: Viết lại câu hỏi Tối ưu hóa Truy vấn (Phase 10/11 Question Rewrite)...")
                st.write("🔍 **Bước 6**: Kích hoạt Labor Specialist Subagent & Vector Search trên Đồ thị Neo4j...")
                st.write("🧮 **Bước 7**: Áp dụng Máy tính Số học (Numeric Calculator) tính tiền trợ cấp...")
                try:
                    resumed = graph.invoke(Command(resume={"answers": user_answers}), config=config)
                    st.session_state["state_resume"] = resumed
                    st.session_state["stage"] = "done"
                    status_box_resume.update(label="✅ Hoàn tất tra cứu Neo4j & Trả lời Kết luận!", state="complete", expanded=False)
                    st.rerun()
                except Exception as error:  # noqa: BLE001
                    st.error(f"Lỗi khi gửi câu trả lời: {error}")

    # STEP 6: PHASE 10/11 REWRITE & SPECIALIST RETRIEVAL
    final_state = st.session_state.get("state_resume") or state_first

    with st.expander("✏️ Bước 5: Phase 10/11 -- Viết lại câu hỏi (Question Rewrite)", expanded=False):
        st.write(f"**Lời kể ban đầu:** {final_state.get('narrative_raw')}")
        st.write(f"**Câu hỏi đã viết lại tối ưu hóa truy hồi:** {final_state.get('question')}")

    latest_output = final_state.get("latest_output") or {}
    if latest_output:
        _render_overview(latest_output)
        _render_attempts(latest_output.get("attempts", []), start_index=6)
        _render_final(final_state)
    elif st.session_state.get("stage") == "done":
        if final_state.get("intake_errors"):
            st.error(f"Hồ sơ bị chặn trước Specialist: {final_state.get('intake_errors')}")

    # RAW JSON TOGGLE
    if st.checkbox("🔍 Hiện toàn bộ dữ liệu thô (raw JSON state) cho Developer", value=False):
        st.json(final_state)
