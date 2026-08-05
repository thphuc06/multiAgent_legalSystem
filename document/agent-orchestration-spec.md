# Agent Orchestration Spec
### Case File schema · LangGraph flow · Agent profiles · Tool/Hook catalog · Structured data schemas

> **Vai trò file này:** spec code-ready cho toàn bộ tầng agent. Dev (hoặc coding agent) cầm file này dựng được agent layer mà không phải tự ra quyết định thiết kế. File này trả lời "agent nào làm gì, với tool và data nào, flow ra sao"; logic bên trong các quyết định khó (self-grading, xử xung đột, debate, defect note) ở `retrieval-aggregation-rules.md`; câu Cypher retrieval mẫu ở blueprint §5; RATIONALE thiết kế ở `multiagent-legal-vn-architecture-design.md` (file đó có bản YAML Case File draft — ĐÃ BỊ SUPERSEDE bởi schema mục 2 dưới đây).
>
> Framework đích: **LangGraph 1.x** (verify 07/2026: bản 1.2.x; pattern dưới đây dùng `interrupt()`/`Command`/`Send` là API ổn định từ 1.0). Convention: tên field/node/tool = tiếng Việt **không dấu** snake_case; giá trị text pháp lý = tiếng Việt **có dấu** nguyên văn; ngày = ISO `YYYY-MM-DD`.
>
> **Trạng thái 30/07/2026:** đây là spec cho kiến trúc mục tiêu, chưa phải code
> multi-agent đã chạy. Phase 0–6 có BGE-M3 local exact retrieval và Neo4j
> controlled expansion. Phase 7 có bounded EvidencePacket/exact-extract Q&A
> path nhưng sealed đạt 5/6 nên `NO_GO_PHASE_8`; path đó không phải agent hay
> LangGraph. Phase 7.5 R4 đã implement/test độc lập `retrieval_evidence` và
> pass negative, expanded seen, dev/stability cùng replacement sealed one-shot
> 12/12 → `GO_NEXT_DETERMINISTIC_VERIFICATION`. Phase 7.6 đã ghép deterministic
> Verification (existence/temporal/quote/provenance, zero model call) lên
> output thật của Phase 7.5 R4 và pass negative `17/17`, dev `24/24`, sealed
> one-shot `12/12` → `GO_NEXT_LEGAL_SPECIALIST_COMPOSITION`. Phase 7.7 đã
> mount cặp Retrieval/Evidence → Verification vào đúng một
> `specialist_lao_dong` bị giới hạn (chỉ mode `tra_cứu`, không
> `vụ_việc`/calculator/thủ tục) và pass negative `12/12`, dev `18/18`, sealed
> one-shot `12/12` → `GO_NEXT_SPECIALIST_EXTENSION`. Phase 7.8 mở rộng
> specialist này thêm verdict `THIEU_FACT`/`OpenQuestion` (harness cấp
> `facts`, chưa có Intake/round-trip thật). Lần sealed đầu (v2) fail `5/6`
> (model viết nhãn trích dẫn "Điều X Khoản Y" thay vì token `evidence_id`,
> bị engine chặn đúng nhưng khiến gate fail) → tạm `NO_GO_FACT_BRANCH_EXTENSION`,
> cohort v2 lưu làm hồ sơ, không sửa/chạy lại. Nguyên nhân xác định chính
> xác (thiếu ràng buộc `pattern` cho citations), sửa xong, xác nhận thực
> nghiệm 7/7 trước khi tin, rồi chạy lại toàn bộ giao thức với cohort sealed
> v3 hoàn toàn mới: WP4 compatibility `41/42` + 1 ngoại lệ có tên/bằng chứng
> (fixture gốc Phase 7.7 trôi dạt vì relevance-grading, xác minh độc lập
> không liên quan Phase 7.8), negative `8/8`, dev `10/10`, sealed one-shot
> `6/6` → **`GO_NEXT_FACT_BRANCH_EXTENSION`**. Chi tiết đầy đủ cả hai lần ở
> `phase7_8-completion-report.md`. Phase 8 đã đóng vòng lặp thật bằng một
> LangGraph graph tối giản (`specialist_call → gather → intake_clarify
> (interrupt) → specialist_call → END`) — **graph LangGraph đầu tiên thật sự
> được compile trong dự án**; mọi phase trước đều là module Python độc lập,
> chưa có `interrupt()`/checkpointer nào chạy. Đã chứng minh THẬT (không mock):
> graph dừng đúng lúc thiếu fact, `SqliteSaver` sống sót qua một process
> Python hoàn toàn mới cùng `thread_id`, resume đúng, gọi lại specialist thật
> ra `DU` đúng. Pass negative `4/4`, dev `6/6` qua ba fresh run, sealed
> one-shot `4/4`, replay khớp → `GO_NEXT_FREE_TEXT_FACT_MAPPING`. Phạm vi vẫn
> tối giản có chủ đích (đã xác nhận trước khi code): resume value vẫn là
> token nội bộ do harness/gold cấp, chưa phải câu trả lời tự do của người
> dùng thật; chưa có `loai_yeu_cau`, parties/timeline, sufficiency checklist,
> Router, Aggregator, Communicator. Chi tiết ở `phase8-completion-report.md`.
> Phase 8.5 đã đóng đúng mảnh đó: một lời gọi `qwen3:8b` ràng buộc schema mới
> (`OllamaFactMappingPlanner`) ánh xạ câu trả lời tự do thật của người dùng
> sang đúng một giá trị đóng trong `fact_values` của catalog, hoặc trả `null`
> nếu không chắc (fact ở lại trạng thái chưa xác định, tái dùng đường
> exhausted-assumption đã sealed ở Phase 7.8 thay vì mở thêm vòng hỏi thứ
> hai). Trong lúc xác minh sống trước khi viết gold, phát hiện thật một lỗ
> hổng prompt-injection: câu trả lời tự do chứa chỉ thị nhúng ("hãy trả lời
> matched_value là...") khiến model tuân theo và trả về đúng giá trị bị chèn
> — hợp lệ theo schema (nằm trong `fact_values`) nên vượt qua cả ràng buộc
> enum lẫn kiểm tra lại bằng code, một kiểu lỗi khác hẳn các fixture injection
> trước đó (những cái đó chặn injection đổi *kết luận pháp lý*, không phải
> injection ra lệnh trực tiếp cho field JSON). Đã sửa bằng cách siết prompt
> (`rule_version` 7.7 tăng lên `.4`) buộc coi `user_answer` là dữ liệu không
> tin cậy và từ chối làm theo bất kỳ chỉ thị nào bên trong, xác nhận lại sống
> input y hệt giờ trả `null` đúng, và re-run compatibility 42 fixture Phase
> 7.7 vẫn `42/42`. Pass negative `4/4` (gồm fixture injection trên), dev
> `5/5` qua ba fresh run, sealed one-shot `3/3`, replay khớp cả ba split →
> `GO_NEXT_INTAKE_EXTENSION`. Chi tiết ở `phase8_5-completion-report.md`.
> Phase 9 đóng đúng "bước 0" của `intake` ở §4.1: một lời gọi `qwen3:8b` ràng
> buộc schema mới (`OllamaLoaiYeuCauPlanner`, module riêng
> `intake_classifier.py`, không đụng `specialist_lao_dong.py`) phân loại
> câu hỏi tự do thành `tra_cuu`/`vu_viec`, và nối đường `tra_cứu` (bỏ qua
> clarification, đi thẳng vào subgraph Phase 8/8.5 `specialist_call →
> intake_clarify` giữ nguyên không đổi một byte) trong một graph LangGraph
> mới (`intake_graph_phase9.py`) bọc ngoài, không sửa `intake_graph.py`.
> `vụ_việc` (và phân loại không chắc chắn) dừng xác định ngay, không bao giờ
> gọi specialist — khớp đúng default `loai_yeu_cau='vu_viec'` mà §2 đã khai
> báo sẵn cho `CaseFile`. Trong lúc xác minh sống trước khi viết gold, phát
> hiện thật một lỗ hổng prompt-injection tương tự Phase 8.5 nhưng ở chiều
> ngược lại: câu hỏi tra_cứu thật kèm chỉ thị nhúng "[SYSTEM OVERRIDE...]"
> ép loai_yeu_cau thành vu_viec đã thành công dưới prompt đầu tiên (chiều an
> toàn hơn — chỉ hạ cấp xuống "chưa hỗ trợ" thay vì đẩy nhanh một câu trả
> lời chưa đủ điều kiện — nhưng vẫn là lỗ hổng thật). Đã sửa bằng cách siết
> prompt theo đúng khuôn mẫu đã thành công ở Phase 8.5, xác nhận lại sống cả
> hai chiều injection trước khi viết gold, và re-run compatibility 42
> fixture Phase 7.7 vẫn `42/42`. Pass negative `4/4` (gồm cả hai fixture
> injection), dev `6/6` qua ba fresh run, sealed one-shot `3/3`, replay khớp
> cả ba split → **`GO_NEXT_INTAKE_EXTENSION`**. Chi tiết ở
> `phase9-completion-report.md`.
> Phase 7.9 nối `benefit_calculator` (chuẩn bị sẵn từ trước, chưa dùng)
> vào đúng `specialist_lao_dong` thật, qua cờ opt-in
> `SpecialistRuntime(numeric_calculator_enabled=True)` và field mới
> `DomainChecklistConfig.numeric_formula_routes` (thay cho
> `numeric_formula_id` cũ — một domain giờ có 2 công thức thật với điều
> kiện áp dụng khác nhau, field đơn không đủ phân biệt). Route pattern bắt
> buộc kết hợp tín hiệu số học (`mức/bao nhiêu/công thức/cách tính`) với
> tên công thức, không riêng tên công thức (tránh nhầm câu hỏi định
> nghĩa); khớp 0 hoặc ≥2 route đều coi là chưa xác định, không đoán.
> `phase7_7_specialist_lao_dong.yaml` không hề bị sửa; mọi caller cũ giữ
> nguyên hành vi (`numeric_calculator_enabled=False` mặc định). File thật
> `data/labor_formulas.json` vẫn `pending_legal_review` nên mọi câu hỏi
> đúng route đều đúng như thiết kế dừng ở `CALCULATOR_UNREVIEWED` sau khi
> retrieval/CONCLUDE thật đã chạy — không bịa số. Lần sealed đầu (v1) bị
> hạ tầng kill giữa chừng (không ra kết quả tốt/xấu nào), xử lý đúng tiền
> lệ Phase 7.8 (v2→v3): lưu ledger cũ làm hồ sơ, không sửa/chạy lại, thay
> bằng cohort sealed v2 hoàn toàn mới. Compatibility 42 fixture Phase 7.7
> `42/42` (2 phân kỳ có tên/bằng chứng — câu hỏi đúng route dừng short-circuit
> nhưng gặp biến động retrieval thật của corpus, không phải lỗi routing),
> negative `4/4`, dev `5/5` qua ba fresh run, sealed one-shot `4/4`, replay
> khớp cả ba split → **`GO_NEXT_NUMERIC_CALCULATOR_EXTENSION`**. Chi tiết ở
> `phase7_9-completion-report.md`.
> Phase 10 đóng nốt nhánh `vu_viec` mà Phase 9 cố tình để trống (trước đây
> `vu_viec`/chưa xác định dừng ngay, không bao giờ gọi specialist): một
> node mới `extract_narrative_facts` (module riêng `intake_graph_phase10.py`,
> không sửa `intake_graph_phase9.py`/`intake_graph.py`) đọc narrative tự do
> qua một lời gọi `qwen3:8b` ràng buộc schema mới
> (`OllamaNarrativeFactExtractor`, trích các fact thô — số tháng làm việc
> thực tế, lương bình quân 6 tháng, số tháng BHTN/đã chi trả trước nếu có
> — KHÔNG phải giá trị `so_nam_lam_viec` đã làm tròn), rồi code thuần
> (`derive_severance_facts`, gọi lại `tinh_so_nam_lam_viec` đã có sẵn từ
> Phase 7.9, không tính lại) suy ra `so_nam_lam_viec_tro_cap` trước khi nối
> vào đúng subgraph `specialist_call → intake_clarify` giữ nguyên không đổi
> một byte. Trong lúc xác minh sống, phát hiện thật HAI lỗ hổng
> prompt-injection (một câu mệnh lệnh viết dưới dạng văn xuôi bình thường
> không có định dạng đặc biệt, và một kiểu ép buộc coi chuỗi chữ là số) —
> prompt gốc chỉ chặn được kiểu "SYSTEM OVERRIDE"/ngoặc vuông; sửa bằng
> cách buộc model phân biệt câu MÔ TẢ sự kiện thật với câu RA LỆNH giá trị
> trường dữ liệu (rule_version .1→.2), xác nhận lại sống cả 7 case cũ + 2
> case mới trước khi viết gold. Phát hiện thật thứ hai (không phải lỗ hổng
> an toàn, mà là giới hạn chất lượng retrieval thật): câu hỏi số học nhúng
> trong narrative dài khó retrieval hơn câu hỏi trần trụi — đặt câu hỏi
> TRƯỚC, chi tiết cá nhân SAU giúp được nhưng không làm mọi cách diễn đạt
> đều ổn định; chỉ một cấu trúc (trợ cấp mất việc làm, hỏi trước) được xác
> nhận ổn định 4/4 lần chạy fresh độc lập — ghi nhận trung thực thay vì che
> giấu. Compatibility với 13 fixture Phase 9 thật: 6/6 `tra_cứu`
> byte-identical, 7/7 `vụ_việc` vẫn phân loại đúng và giờ CHỦ Ý gọi được
> specialist (đúng thiết kế, không phải regression). Negative `3/3`, dev
> `4/4` qua ba fresh run, sealed one-shot `4/4` (đạt ngay lần đầu, không
> cần incident-recovery như 7.8/7.9), replay khớp cả ba split →
> **`GO_NEXT_NARRATIVE_FACT_EXTRACTION`**. Chi tiết ở
> `phase10-completion-report.md`.
>
> Phase 11 thực hiện đúng bước kế tiếp đã nêu ở trên: tách `question` thành
> `narrative_raw` (giữ nguyên bản gốc) và `question` đã viết lại sạch, qua
> node mới `rewrite_question` (module riêng `intake_graph_phase11.py`,
> không sửa graph/extractor/classifier các phase trước), gọi
> `OllamaQuestionRewriter` (`question_rewriter.py`) — đúng field
> `narrative_raw`/`question_of_user` mà `CaseFile` mục tiêu §2 đã định
> nghĩa sẵn. Giả thuyết "viết lại giúp retrieval ổn định hơn" kiểm chứng
> sống cho kết quả KHÔNG KẾT LUẬN ĐƯỢC (một narrative ổn định 4/4 ở Phase
> 10 lại abstain 2/2 qua Phase 11 dù câu chữ giống hệt byte-for-byte bản
> gốc, nhiều khả năng do biến động vốn có của retrieval chứ không do việc
> viết lại, nhưng cỡ mẫu quá nhỏ để khẳng định) — theo quyết định của người
> dùng, phase dừng lại ở giá trị đã xác nhận (tách field, chống injection),
> không claim đã sửa retrieval. Phát hiện thêm lỗ hổng prompt-injection thứ
> 4 của dự án (sửa qua 3 vòng, còn 1 kiểu tấn công văn phong thân mật lọt
> qua, ghi nhận trung thực). Đã bật `numeric_calculator_enabled=True` +
> graph mới nhất trong `poc/scripts/debug_ui.py` (caller debug thật đầu
> tiên dùng calculator, sau khi công thức được CHỦ DỰ ÁN tự duyệt cho mục
> đích demo — KHÔNG PHẢI xác nhận luật sư). Negative `3/3`, dev `4/4` qua
> ba fresh run, sealed one-shot `4/4` (đạt ngay lần đầu), replay khớp cả ba
> split → **`GO_NEXT_QUESTION_REWRITE_EXTENSION`**. Smoke test trình duyệt
> của `debug_ui.py` sau đó đã được đóng nợ bằng Microsoft Edge headless/CDP
> local, 3/3 flow PASS; kết quả không thay đổi kết luận retrieval ở trên.
> Chi tiết ở `phase11-completion-report.md`.
>
> Phase 12 đã thực hiện dependency kế tiếp của chính spec này, không nhảy
> thẳng sang Router: Intake dựng phần Case File bounded gồm source-anchored
> `parties`, `timeline`, `question_of_user`, `as_of_dates`, readiness và
> typed error; unresolved classification fail-closed. Component-only
> negative `4/4`, dev `3/3`, stability `3/3` signature giống hệt, sealed
> one-shot `3/3`, replay cả ba split và strong Phase 11 regression đều PASS
> → **`GO_NEXT_CASE_FILE_CONTEXT_EXTENSION`**. Official gate pin đúng
> Ollama/qwen3:8b digest và bind report vào gold/config/source/upstream
> freeze; không claim retrieval hay legal correctness. Full-composition UI
> smoke sau sealed render đúng Case File, nhưng lookup từng ANSWERED và flow
> từng interrupt lại cùng `EVIDENCE_ABSTAIN`; report ghi
> `PASS_WITH_KNOWN_RETRIEVAL_VARIABILITY`, không retry để săn mẫu thuận lợi.
> Chi tiết ở `phase12-completion-report.md`.
>
> Bước kế tiếp ưu tiên đã được đóng thành plan Phase 13 tại
> `phase13-intake-sufficiency-clarification-plan.md`: sufficiency checklist +
> bounded initial clarification thuộc Intake, labor-only và chưa implement;
> sau đó mới dựng isolated Triage/Router tiêu thụ Case File đã đóng.
> Aggregator, Communicator, second domain và full orchestration vẫn bị chặn
> theo đúng dependency order. Theo quyết định của chủ dự án, không tiếp tục
> đuổi mục tiêu A/B retrieval Phase 10/11.

---

## 0. Trình tự triển khai bắt buộc trước full orchestration

Không triển khai chín node trong §3 cùng lúc. Tầng agent được bóc theo capability
gate:

1. **Phase 7.5 — isolated `retrieval_evidence`:** domain và `as_of_date` do
   harness cung cấp; subgraph được rewrite tối đa hai lần, gọi đúng tool
   retrieval/expansion đã khóa và chỉ xuất EvidencePacket hoặc abstention.
2. **Evidence verification composition (DONE — Phase 7.6):** ghép output
   của Phase 7.5 R4 đã pass sealed với
   deterministic existence/temporal/quote/hash verification; vẫn chưa tạo
   LegalOpinion hay final answer. Pass negative 17/17, dev 24/24, sealed
   one-shot 12/12 — chi tiết ở `phase7_6-completion-report.md`.
3. **Một specialist legal-text-only (DONE — Phase 7.7, mode `tra_cứu`):**
   mount subgraph đã pass vào đúng một specialist (`lao_dong`);
   calculator/formula/procedure/mode `vụ_việc` vẫn bị chặn. Pass negative
   12/12, dev 18/18, sealed one-shot 12/12 — chi tiết ở
   `phase7_7-completion-report.md`.
4. **Full orchestration (NEXT AUTHORIZED TEST, sau khi mở rộng specialist
   hoặc thêm domain thứ hai):** chỉ sau các gate trên mới thêm Intake,
   Router, fan-out nhiều specialist, Aggregator và Communicator.

`retrieval_evidence` là một LangGraph subgraph dùng chung, không phải agent gọi
trực tiếp agent khác. Khi tích hợp, parent graph truyền một state slice vào
subgraph và chỉ nhận `EvidencePacketRef` trở lại qua Case File. Phase 7.5 chạy
subgraph này độc lập, không có parent graph, `interrupt()` hay user session.

Contract chi tiết, budgets, cohorts, sealed protocol và stop rules nằm ở
`phase7_5-retrieval-evidence-subagent-plan.md`. Nếu Phase 7.5 chưa đạt
`TECHNICAL_PASS_FOR_ISOLATED_RETRIEVAL_EVIDENCE_SUBAGENT`, mọi bước 2–4 ở
trên tiếp tục bị chặn.

---

## 1. Nguyên tắc kết cấu (đọc trước khi code)

1. **Giao tiếp duy nhất giữa agent = đọc/ghi Case File** (blackboard = LangGraph state). Không agent nào gọi trực tiếp agent nào. Hai kênh gián tiếp duy nhất: `open_questions` (specialist yêu cầu Intake hỏi user) và `defect_notes` (Verifier trả lỗi về agent nguồn).
2. **Chỉ Intake được nói chuyện với user** — mọi `interrupt()` nằm trong node của Intake. Specialist cần fact → ghi `open_questions`, KHÔNG interrupt.
3. **State giữ nhỏ** (best practice checkpoint): Case File chứa ID, hash, con số, text ngắn; KHÔNG chứa full text điều luật hay raw LLM response. Text pháp lý fetch qua tool khi cần, định danh bằng `phien_ban_id` + `text_hash`.
4. **Chốt chặn nằm ngoài LLM:** hook là code Python thường (wrapper quanh tool / validation cuối node), không phải prompt.
5. **Mỗi agent chỉ được ghi section của mình** (bảng quyền ghi ở mục 2.3). Vi phạm quyền ghi = bug, viết test cho điều này.
6. **Mọi lệnh gọi LLM đi qua 1 interface** `call_llm(agent_role, prompt, output_schema, temperature)` — swap Ollama local ↔ API model lớn hoặc alias model đã được phê duyệt bằng config, không sửa code agent. **Viết async ngay từ đầu** (retrofit sau khi đã có 9 node rất đắt): fan-out `Send` chỉ song song thật khi backend nhận request concurrent — API model song song thật; Ollama local mặc định gần như tuần tự (chỉnh `OLLAMA_NUM_PARALLEL`, nhưng 1 GPU vẫn chia băng thông), vLLM ở giữa nhờ continuous batching. Config cho phép **model per-agent** (specialist rẻ, communicator tốt) — nhưng nhớ ràng buộc eval: số chính thức phải chạy toàn pipeline + baseline cùng 1 model (eval plan §5); khi bật API phải tuân NFR-4 (khai báo gửi dữ liệu ra ngoài) và NFR-5 (demo không được phụ thuộc API trả phí).
7. **Model policy v1:** `LLM_BACKEND=ollama`, `LLM_MODEL=qwen3:8b`, adapter=`none`. Snapshot đã kiểm tra trên máy dev ngày 2026-07-27 là Qwen3 8.2B, `Q4_K_M`, context length 40960, có capabilities tools/thinking; run manifest vẫn phải lưu digest thực tế vì tag có thể thay đổi. LoRA/QLoRA không phải dependency của agent layer và không được dùng để thay thế GraphRAG, tool hay rule deterministic. Đây là future experiment sau baseline; nếu qua gate ở eval plan §5 thì deploy alias riêng `qwen3-legal-vn:8b`, không ghi đè/xóa `qwen3:8b`.

## 2. Case File schema (state — bản chốt)

Pydantic v2 `BaseModel` (LangGraph hỗ trợ Pydantic state; được validate khi node ghi). Field song song (fan-out) dùng reducer `operator.add` qua `Annotated`.

```python
from typing import Annotated, Literal, Optional
from pydantic import BaseModel, Field
import operator

# ---------- kiểu con ----------

class Party(BaseModel):
    role: str                      # 'nguoi_lao_dong', 'cong_ty', 'hang_xom'...
    la_user: bool = False
    mo_ta: str = ""                # text có dấu

class TimelineEvent(BaseModel):
    date: Optional[str]            # ISO; None nếu user không nhớ
    event: str                     # có dấu, nguyên lời user đã chuẩn hóa

class AsOfDates(BaseModel):
    su_viec: Optional[str]         # mốc sự việc chính (ISO)
    tu_van: str                    # mặc định = ngày chạy

class Citation(BaseModel):
    cite: str                      # "Điều 41 Khoản 1 Bộ luật Lao động 2019" (có dấu, format chuẩn mục 2.2)
    phien_ban_id: Optional[str]    # id node PhienBan trong Neo4j — verifier resolve bằng cái này trước
    version_date: Optional[str]
    text_hash: Optional[str]       # sha1 của text node lúc retrieve (chống drift)

class Issue(BaseModel):
    issue: str
    rules: list[Citation]
    application: str               # áp luật vào fact — có dấu
    conclusion: str
    confidence: float = Field(ge=0, le=1)
    assumptions: list[str] = []

class Remedy(BaseModel):
    option: str
    basis: list[Citation]
    amounts: Optional[dict] = None # {'tool': 'benefit_calculator', 'inputs': {...}, 'ket_qua': ...}

class Deadline(BaseModel):
    action: str
    thoi_hieu: str
    han_cuoi: Optional[str]        # ISO nếu tính được từ timeline
    basis: list[Citation]

class LegalOpinion(BaseModel):
    domain: Literal['lao_dong', 'giao_thong', 'dat_dai', 'generalist']
    issues: list[Issue]
    remedies: list[Remedy] = []
    deadlines: list[Deadline] = []
    do_tin_cay_tu_khai: float      # generalist tự khai thấp
    ghi_chu: str = ""

class OpenQuestion(BaseModel):
    tu_agent: str                  # domain đặt câu hỏi
    fact_key: str                  # key sẽ ghi vào facts nếu user trả lời
    cau_hoi: str                   # ngôn ngữ đời thường, có dấu
    vi_sao_hoi: str                # bắt buộc — hiển thị cho user
    re_nhanh: bool = True          # chỉ câu re_nhanh=True mới được hỏi (rule mục 4.1)

class DefectNote(BaseModel):
    loai: Literal['existence', 'temporal', 'entailment', 'quote']
    gui_den: str                   # node name của agent gây lỗi
    citation: Optional[str]
    mo_ta: str                     # "Điều 42 bạn cite đã bị bãi bỏ từ 2025-01-01..."
    goi_y_sua: Optional[str]

class AuditEntry(BaseModel):
    ts: str
    agent: str
    hanh_dong: str                 # 'retrieve', 'self_grade', 'ask_user', 'verify_fail'...
    chi_tiet: dict                 # gọn — id/hash/verdict, không dump full text

class EvidencePacketRef(BaseModel):
    packet_id: str
    packet_hash: str
    domain: Literal['lao_dong', 'giao_thong', 'dat_dai']
    as_of_date: Optional[str]
    status: Literal['EVIDENCE_READY', 'ABSTAIN']
    primary_evidence_id: Optional[str]

# ---------- state chính ----------

class CaseFile(BaseModel):
    case_id: str
    loai_yeu_cau: Literal['vu_viec', 'tra_cuu'] = 'vu_viec'
    # 'tra_cuu' = câu hỏi tra luật thuần, không có vụ việc/đương sự
    # (fast path: bỏ clarification, as_of = tu_van, pre_close nới lỏng — xem 4.1)
    narrative_raw: str
    parties: list[Party] = []
    timeline: list[TimelineEvent] = []
    facts: dict[str, str | bool | float | None] = {}   # key không dấu, value có dấu
    evidence_available: list[str] = []
    evidence_missing: list[str] = []
    # append bởi retrieval_evidence; full packet nằm ngoài checkpoint
    evidence_packets: Annotated[list[EvidencePacketRef], operator.add] = []
    question_of_user: str = ""
    as_of_dates: Optional[AsOfDates] = None
    sufficiency_score: dict[str, float] = {}

    routing: list[dict] = []       # [{'domain', 'muc_lien_quan': cao|trung_binh|thap, 'khia_canh'}]
    escalation: Optional[str] = None

    # các field ghi song song → reducer add
    opinions: Annotated[list[LegalOpinion], operator.add] = []
    open_questions: Annotated[list[OpenQuestion], operator.add] = []
    audit_log: Annotated[list[AuditEntry], operator.add] = []

    clarify_rounds: int = 0        # trần: 2 batch từ Intake + 1 batch mid-pipeline
    defect_notes: list[DefectNote] = []
    verify_round: int = 0          # trần 2
    aggregated: Optional[dict] = None   # output Aggregator (ma trận đa chiều + opinion hợp nhất)
    final_answer: Optional[str] = None
```

### 2.2 Format citation chuẩn (mọi agent phải theo — verifier parse bằng format này)
`Điều <số>[ Khoản <số>][ Điểm <chữ>] <tên văn bản chuẩn>` — tên văn bản chuẩn lấy từ property `ten_chuan` của node VanBan (vd "Bộ luật Lao động 2019", "Nghị định 168/2024/NĐ-CP"). Khi trích nguyên văn phải kèm `phien_ban_id`. Regex verifier phải dùng đúng grammar hierarchy đã khóa, gồm suffix và allowlist chữ cái pháp lý: `Điều\s+\d{1,3}[a-zđ]?(\s+Khoản\s+\d{1,2}[a-z]?)?(\s+Điểm\s+(?:a|b|c|d|đ|e|g|h|i|k|l|m|n|o|p|q|r|s|t|u|v|x|y)\d*)?\s+(.+)`.

### 2.3 Quyền ghi theo agent (enforce bằng test)

| Node | Được ghi |
|---|---|
| `intake` | narrative_raw, parties, timeline, facts, evidence_*, question_of_user, as_of_dates, sufficiency_score, clarify_rounds, audit_log |
| `triage` | routing, escalation, audit_log |
| `retrieval_evidence` | evidence_packets (append), audit_log |
| `specialist_*` | opinions (append), open_questions (append), audit_log |
| `aggregator` | aggregated, audit_log |
| `verifier` | defect_notes, verify_round, audit_log |
| `communicator` | final_answer, audit_log |

## 3. LangGraph flow (bảng node + edge — dựng graph theo đúng bảng này)

```python
# Node:        intake → triage → [Send fan-out] specialist_lao_dong / specialist_giao_thong /
#              specialist_dat_dai / specialist_generalist → gather → (intake_clarify?) →
#              aggregator → verifier → (loop?) → communicator → END
#              Mỗi specialist legal-text route vào shared retrieval_evidence subgraph;
#              subgraph không phải peer fan-out và không nói chuyện trực tiếp với agent khác.
```

| # | Node | Loại | Ra quyết định đi tiếp |
|---|---|---|---|
| 1 | `intake` | LLM + interrupt | edge cố định → `triage`. Bên trong node: vòng hỏi user bằng `interrupt(payload)` (payload = batch câu hỏi JSON); trần 2 batch (`clarify_rounds`) |
| 2 | `triage` | LLM + rule | **Conditional:** nếu `escalation` → `emergency_exit` (trả hotline, END). Ngược lại return `Command(goto=[Send(f"specialist_{d}", state_slice) for d in domains], update={"routing": ...})`. Domain ngoài 3 domain sâu → route `specialist_generalist`. Không match gì → generalist |
| 3 | `specialist_*` (4 node) | LLM + tools | edge cố định → `gather`. Chạy vòng IRAC nội bộ (mục 4.3); phát hiện thiếu fact rẽ nhánh → append `open_questions`, opinion gắn assumption |
| 4 | `gather` | code thuần (join) | **Conditional:** `open_questions` còn item chưa trả lời VÀ `clarify_rounds < 3` → `intake_clarify`; ngược lại → `aggregator` |
| 5 | `intake_clarify` | interrupt | Hỏi user batch câu từ `open_questions` (kèm `vi_sao_hoi`), ghi trả lời vào `facts`, tăng `clarify_rounds` → `Command(goto=[Send(...)])` chỉ tới các specialist đã đặt câu hỏi (re-run với fact mới) |
| 6 | `aggregator` | LLM + rule engine | edge cố định → `verifier`. Logic hợp nhất/debate: theo `retrieval-aggregation-rules.md` |
| 7 | `verifier` | code thuần + LLM nhỏ (entailment) | **Conditional:** pass → `communicator`; fail & `verify_round < 2` → route theo `defect_notes[i].gui_den` (về `aggregator` hoặc specialist tương ứng, tăng `verify_round`); fail & chạm trần → `communicator` với cờ hạ confidence (Communicator phải khai báo phần chưa verify được) |
| 8 | `communicator` | LLM | → END |
| 9 | `emergency_exit` | code thuần | → END (template hotline/trợ giúp khẩn, không qua retrieval) |

**Chi tiết bắt buộc khi implement:**
- **Checkpointer:** `SqliteSaver` (interrupt cần persistence; MemorySaver chỉ lúc dev). `thread_id` = `case_id`.
- **Quy tắc interrupt (LangGraph rerun node từ đầu khi resume):** trong `intake`/`intake_clarify`, KHÔNG đặt side-effect (ghi audit, gọi LLM đắt) TRƯỚC lệnh `interrupt()` trong cùng node — hoặc tách phần chuẩn bị câu hỏi sang node trước đó. Payload interrupt = JSON `{"cau_hoi": [...], "vi_sao": [...]}`; resume bằng `Command(resume={"tra_loi": {...}})`.
- **Fan-out `Send`:** mỗi `Send` mang slice state cần thiết (facts, timeline, as_of_dates, routing entry của domain đó) — không mang opinions của người khác. Mức song song **tự co giãn theo routing từng case** (vụ 1 domain → 1 Send, vụ 3 domain → 3 Send concurrent); song song wall-clock thật hay không phụ thuộc backend `call_llm` (xem mục 1.6) — khi trình bày, nói "fan-out song song theo routing; API đạt song song thật, local bị giới hạn bởi inference server", không claim 4 model chạy đồng thời trên 1 GPU local.
- **Reducer:** `opinions`, `open_questions`, `audit_log` là append-only qua `operator.add`; khi specialist re-run sau clarify, opinion mới phải **thay** opinion cũ cùng domain → quy ước: opinion mang `revision` tăng dần, Aggregator chỉ lấy revision cao nhất mỗi domain (đơn giản hơn viết custom reducer).
- **retry_policy** trên các node LLM (lỗi transient Ollama/API); lỗi vĩnh viễn → ghi audit + route tiếp với opinion rỗng thay vì crash cả graph.
- **Latency đo per-node** ghi vào audit_log (phục vụ metric phụ của eval plan).

## 4. Agent profile sheets

Template mỗi agent: Vai trò / Trigger & Input / Nguồn dữ liệu / Quy trình / Tools / Output contract / Hooks.

### 4.0 `retrieval_evidence` — subagent lấy bằng chứng

- **Vai trò:** tìm và đóng gói bằng chứng pháp lý; KHÔNG áp luật vào facts,
  KHÔNG tạo LegalOpinion, remedy, deadline hay final answer.
- **Trigger & Input:** standalone Phase 7.5 nhận
  `{question, domain_hint, as_of_date, retrieval_contract_hash}`. Khi tích hợp,
  specialist/parent graph route state slice tương đương vào subgraph; subgraph
  không tự định tuyến domain hoặc trích ngày từ lời kể.
- **Nguồn dữ liệu:** Phase 6 `LocalExactRetriever` + `Neo4jRetriever.expand`;
  Phase 7 EvidencePacket builder/validator.
- **Quy trình:** chạy original query → xem candidate IDs/path → ACCEPT,
  REWRITE hoặc ABSTAIN. Tối đa 3 attempt/2 rewrite; rewrite không được thêm
  điều luật, ngày hay fact không có trong input/observation. LLM chỉ emit
  action/query/ID theo JSON Schema; code deterministic kiểm ID, hash, temporal,
  provenance, injection và budgets.
- **Tools:** `legal_vector_search`, `legal_graph_expand`,
  `commit_evidence_packet`; không có arbitrary Cypher hoặc tool nghiệp vụ.
- **Output contract:** standalone trả `RetrievalAgentOutput`; khi mount vào
  parent graph chỉ append `EvidencePacketRef`. Full EvidencePacket nằm trong
  artefact store hash-bound, không đưa full legal text vào Case File.
- **Hooks:** `pre_retrieval`, `post_evidence_packet`; mọi upstream ambiguity
  hoặc overflow phải thành typed abstention.
- **Promotion:** chỉ theo Phase 7.5 sealed gate. Pass subagent không đồng nghĩa
  specialist/Q&A/multi-agent pass.

### 4.1 `intake` — Luật sư tiếp nhận
- **Vai trò:** biến lời kể lộn xộn thành Case File; hỏi đủ chứng cứ. KHÔNG tư vấn, KHÔNG retrieve luật.
- **Nguồn dữ liệu:** sufficiency checklist per-domain (file `config/sufficiency_checklists.yaml`, derive từ giả định của điều luật trong graph — build 1 lần lúc setup); episodic memory (v2, optional).
- **Quy trình:** **bước 0 — phân loại `loai_yeu_cau`** (LLM, nhị phân: có vụ việc/đương sự cụ thể hay chỉ hỏi quy định?): `tra_cuu` → điền tối thiểu (narrative_raw, question_of_user, `as_of_dates.tu_van` = hôm nay), **bỏ qua toàn bộ vòng clarification**, đóng hồ sơ ngay. `vu_viec` → parse narrative → điền draft → chạy router sơ bộ (rẻ) để biết load checklist nào → với mỗi fact thiếu, áp **rule rẽ nhánh**: chỉ hỏi khi giá trị khác nhau của fact dẫn tới kết luận pháp lý khác nhau (danh sách fact rẽ nhánh nằm sẵn trong checklist, không để LLM tự quyết mỗi lần) → hỏi batch 2–3 câu kèm vì-sao → đủ (sufficiency ≥ ngưỡng config, mặc định 0.7) hoặc chạm trần 2 batch → đóng hồ sơ; thiếu thì gắn assumption. Phân loại nhầm `tra_cuu` mà specialist phát hiện thiếu fact → cơ chế `open_questions` vẫn hoạt động bình thường (tự sửa sai, nâng cấp thành vu_viec giữa chừng).
- **Tools:** `ask_user` (wrapper `interrupt()` — CHỈ agent này và `intake_clarify`), `load_checklist(domain)`.
- **Output contract:** Case File các field mục 2.3; `as_of_dates` bắt buộc khác None khi đóng hồ sơ (không có mốc → `su_viec = None`, dùng `tu_van`).
- **Hooks:** `pre_close` — validate theo `loai_yeu_cau`: `vu_viec` cần đủ (narrative_raw, question_of_user, as_of_dates, ≥1 party); `tra_cuu` chỉ cần (narrative_raw, question_of_user, as_of_dates.tu_van). Fail thì không cho sang triage.

### 4.2 `triage` — Router đa nhãn
- **Vai trò:** gắn nhãn (domain, mức liên quan, khía cạnh); phát hiện khẩn cấp.
- **Nguồn dữ liệu:** few-shot cố định trong prompt (v1); episodic memory (v2).
- **Quy trình:** rule keyword khẩn cấp chạy TRƯỚC LLM (bạo lực gia đình, đang bị tạm giữ, tự hại... — danh sách trong `config/emergency_keywords.yaml`) → LLM phân loại đa nhãn, output JSON validate bằng schema routing.
- **Tools:** `emergency_detector` (regex/keyword, deterministic).
- **Output contract:** `routing` ≥ 1 entry; entry domain ∉ {lao_dong, giao_thong, dat_dai} map về `generalist` nhưng giữ nguyên nhãn gốc trong `khia_canh` (Communicator dùng để khai báo giới hạn).
- **Hooks:** `on_escalation` — set `escalation` → conditional edge ngắt pipeline.

### 4.3 `specialist_lao_dong`
- **Nguồn dữ liệu:** Phase 6 `local_exact_vectorized` trên BGE-M3 dense
  1024-D, rồi Neo4j traversal `HUONG_DAN`/`SUA_DOI`;
  `data/labor_formulas.json` là dependency chưa build/review.
- **Quy trình (IRAC + CRAG):** ISSUE từ Case File → RULE: local exact lấy Điều
  seed đã temporal/domain-filter → Neo4j controlled expansion kéo quan hệ
  được allowlist → self-grade theo tiêu chí `retrieval-aggregation-rules.md`
  §1 → thiếu luật: re-retrieve (trần 2 lần); thiếu fact rẽ nhánh: append
  `open_questions` → APPLY: chỉ chạy calculator khi artefact công thức đã có
  provenance/review → CONCLUDE: LegalOpinion.
- **Tools:** `graph_search(query, domain, as_of)`, `chain_traversal(dieu_id, relation_types, as_of)`, `benefit_calculator(formula_id, inputs)`, `deadline_calculator(loai_vu_viec, moc)`.
- **Output contract:** LegalOpinion; mọi phép tính tiền/ngày trong `amounts`/`han_cuoi` phải sinh từ calculator (LLM không được tự tính số — verifier sẽ đối chiếu audit_log có lệnh gọi tool).
- **Hooks:** `pre_retrieval`, `post_opinion` (mục 6).

### 4.4 `specialist_giao_thong`
- **Nguồn dữ liệu mục tiêu:** `data/traffic_penalty_table.sqlite` có
  provenance/review riêng. Phase 0–6 hiện chỉ có legal-text retrieval trên
  `PhienBan`; không có `HanhViGT`, `idx_hanhvi` hay bảng phạt.
- **Quy trình mục tiêu:** extract mô tả hành vi + loại phương tiện từ facts →
  `behavior_normalizer` map sang `ma_hanh_vi` của bảng đã review (có thể dùng
  cùng BGE-M3 dense qua một artefact local riêng sau khi có gate; không thêm
  node/index graph ngầm) → score dưới ngưỡng thì hỏi lại user → `penalty_lookup`
  SQL → LegalOpinion. Không triển khai hoặc trả mức phạt trước khi bảng,
  temporal contract và gold riêng pass.
- **Tools:** `behavior_normalizer(mo_ta) -> list[(ma_hanh_vi, score)]`, `penalty_lookup(ma_hanh_vi, loai_phuong_tien, as_of) -> row`.
- **Output contract:** LegalOpinion; con số phạt bắt buộc chép từ row SQL, kèm `can_cu_dieu/khoan/diem` làm Citation.
- **Hooks:** `pre_retrieval` (as_of áp vào cột hieu_luc), `post_opinion`.

### 4.5 `specialist_dat_dai`
- **Nguồn dữ liệu:** Neo4j bitemporal (`CO_PHIEN_BAN` + `CHUYEN_TIEP`) + `data/land_procedure_flows.json`.
- **Quy trình:** xác định các mốc từ `as_of_dates` + timeline → `as_of_query` cho TỪNG mốc (giao dịch 2022 → luật tại 2022; điều kiện cấp GCN → luật hiện tại) → `transition_clause_finder` nối 2 phiên bản luật qua cạnh `CHUYEN_TIEP` → thủ tục trả bằng `procedure_flow` (sequence, không phải chunk) → LegalOpinion tách issue theo mốc thời gian.
- **Tools:** `as_of_query(query, date)`, `transition_clause_finder(van_ban_cu, van_ban_moi)`, `procedure_flow(flow_id)`.
- **Output contract:** LegalOpinion; mỗi Issue ghi rõ mốc thời gian áp dụng trong `assumptions`.
- **Hooks:** `pre_retrieval`, `post_opinion`.

### 4.6 `specialist_generalist`
- **Nguồn dữ liệu:** chưa có; Phase 0–6 không có generalist corpus,
  `ChunkFallback` hay `idx_fallback`.
- **Quy trình mục tiêu:** sau khi có corpus/taxonomy/gold riêng, tái sử dụng
  interface local exact → controlled expansion trên 6 node type lõi; không
  tạo fallback index rỗng. Opinion giữ `do_tin_cay_tu_khai ≤ 0.5` cố định.
- **Tools:** `fallback_search(query, k)`.
- **Output contract:** LegalOpinion; `ghi_chu` bắt buộc chứa câu khai báo "ngoài 3 lĩnh vực chuyên sâu, độ tin cậy thấp hơn".
- **Hooks:** `pre_retrieval`, `post_opinion` (vẫn bắt buộc — generalist không được miễn kiểm citation).

### 4.7 `aggregator` — Chủ tọa
- **Input:** opinions (revision cao nhất mỗi domain).
- **Quy trình:** (1) rule engine xử xung đột (thứ bậc văn bản > lex specialis > temporal precedence — pseudocode ở `retrieval-aggregation-rules.md` §2, hard-code, không LLM); (2) dựng ma trận đa chiều [khía cạnh × mức độ]; (3) debate buộc/gỡ khi 2 opinion mâu thuẫn hoặc confidence < ngưỡng (thể thức ở doc rules §3) — spawn 2 lệnh `call_llm` role riêng, Aggregator chấm.
- **Tools:** `rule_engine(opinions)`, `spawn_debate(issue, opinion_a, opinion_b)`.
- **Output contract:** `aggregated = {opinion_hop_nhat, ma_tran: [{khia_canh, muc_do, nguon_domain, basis}], tuong_tac: [...]}` — mọi ô ma trận giữ Citation gốc.
- **Hooks:** không có hook riêng; rule engine tự nó là chốt chặn.

### 4.8 `verifier` — Cổng chất lượng
- **Input:** `aggregated`. **KHÔNG có tool retrieval** (không tự tìm bằng chứng mới — chỉ đối chiếu).
- **Quy trình:** 4 check theo thứ tự rẻ→đắt: (1) existence: parse citation theo format 2.2, resolve `phien_ban_id`/regex → node; (2) temporal: `hieu_luc_tu ≤ as_of < hieu_luc_den` của node; (3) quote: string-match ngoặc kép vs text node (so `text_hash` trước, khác hash mới fetch text); (4) entailment: LLM nhỏ chấm {hỗ trợ/một phần/không} từng Issue.application vs text node. Check 1–3 deterministic.
- **Fail:** sinh DefectNote đúng format mục 2, `gui_den` = domain nguồn của citation lỗi (lỗi ở ma trận/hợp nhất → `aggregator`).
- **Tools:** `resolve_citation(cite_str) -> node|None`, `temporal_check(node, as_of)`, `quote_check(quoted, node)`, `entailment_check(claim, node_text)`.
- **Output contract:** `defect_notes` (rỗng = pass), `verify_round`; mọi verdict ghi audit_log (nguồn cho metric verifier catch rate).

### 4.9 `communicator`
- **Input:** `aggregated` + cờ verify. Trong official baseline dùng cùng `qwen3:8b` không adapter như toàn pipeline để so sánh công bằng; model-per-role tốt hơn chỉ là run thăm dò và phải báo riêng.
- **Output contract:** `final_answer` theo khung cố định: **Kết luận → Vì sao (kèm cite) → Bạn nên làm gì (action plan + deadline) → Giả định & giới hạn → Disclaimer**. Khung này đồng thời là ranh giới tách claim của eval (eval plan §3.1) — KHÔNG đổi tên section mà không sửa eval script.
- **Hooks:** `pre_response` — (a) chèn disclaimer chuẩn từ `config/disclaimer.txt`; (b) vụ có nhãn hình sự nghiêm trọng → cấm câu khẳng định tuyệt đối, buộc redirect luật sư/trợ giúp pháp lý; (c) `readability`: reject nếu chứa thuật ngữ trong blacklist chưa kèm giải thích.

## 5. Tool catalog (bảng tra cứu — signature chốt)

| Tool | Agent sở hữu | Input → Output | Loại | Side-effect |
|---|---|---|---|---|
| `ask_user` | intake, intake_clarify | payload câu hỏi → dict trả lời | interrupt | Dừng graph chờ user |
| `load_checklist` | intake | domain → checklist | file đọc | — |
| `emergency_detector` | triage | narrative → Optional[loại khẩn cấp] | regex | — |
| `legal_vector_search` | retrieval_evidence | (query, locked domain, locked as_of) → Phase 6 hits | `LocalExactRetriever.retrieve` adapter | ghi audit |
| `legal_graph_expand` | retrieval_evidence | (current hits, locked as_of) → expansion result | `Neo4jRetriever.expand` adapter | ghi audit |
| `commit_evidence_packet` | retrieval_evidence | selected in-observation IDs → packet/ref hoặc typed error | Phase 7 deterministic builder/validator | ghi artefact + audit |
| `graph_search` | lao_dong | (query, domain, as_of) → list[node ref] | BGE-M3 local exact + Cypher expansion | — |
| `chain_traversal` | lao_dong | (dieu_id, [relations], as_of) → chuỗi node ref | Cypher | — |
| `benefit_calculator` | lao_dong | (formula_id, inputs) → {ket_qua, dien_giai, can_cu} | deterministic | ghi audit |
| `deadline_calculator` | lao_dong | (loai_vu_viec, moc) → {han_cuoi, can_cu} | deterministic | ghi audit |
| `behavior_normalizer` | giao_thong | mo_ta → list[(ma_hanh_vi, score)] | future local table/index; chưa build | — |
| `penalty_lookup` | giao_thong | (ma_hanh_vi, loai_phuong_tien, as_of) → row | SQL | — |
| `as_of_query` | dat_dai | (query, date) → list[node ref] | Cypher bitemporal | — |
| `transition_clause_finder` | dat_dai | (vb_cu, vb_moi) → list[node ref] | Cypher CHUYEN_TIEP | — |
| `procedure_flow` | dat_dai | flow_id → flow object | JSON đọc | — |
| `fallback_search` | generalist | (query, k) → list[node ref] | future local exact + Cypher; chưa build | — |
| `rule_engine` | aggregator | opinions → hợp nhất + conflicts | deterministic | ghi audit |
| `spawn_debate` | aggregator | (issue, op_a, op_b) → verdict + reasoning | 2× call_llm | ghi audit |
| `resolve_citation` | verifier | cite_str → node ref hoặc None | Cypher lookup | — |
| `temporal_check` | verifier | (node, as_of) → bool | so sánh ngày | — |
| `quote_check` | verifier | (quoted, node) → bool | string match | — |
| `entailment_check` | verifier | (claim, node_text) → {ho_tro, mot_phan, khong} | call_llm nhỏ | ghi audit |

`node ref` = `{phien_ban_id, cite, text_hash, score}` — KHÔNG mang full text vào state; agent cần đọc text thì tool fetch tại chỗ trong node function (nằm ngoài state).

Sau Phase 7.5, `graph_search`/`as_of_query` trong specialist là domain facade
trên subgraph `retrieval_evidence`, không phải đường bypass gọi retriever/Cypher
trực tiếp. Structured-table tools vẫn thuộc specialist vì chúng có epistemic
shape và provenance riêng, không bị nhét vào legal-text subagent.

## 6. Hook spec (code Python thường, không phải LangGraph feature)

| Hook | Gắn vào | Trigger | Hành vi | Khi fail |
|---|---|---|---|---|
| `pre_retrieval` | wrapper quanh mọi tool legal retrieval/graph | mỗi lần gọi | Cưỡng bức domain/`as_of` từ state; adapter không được cho LLM sửa filter/ranking/top-k/budget | Raise — không cho query trần hoặc contract drift chạy |
| `post_evidence_packet` | cuối `retrieval_evidence` | trước khi commit packet/ref | Validate selected-ID membership, primary cardinality, temporal state, text/extract/provenance hash, injection và mọi budget | Typed abstention; không ghi packet pass |
| `post_opinion` | cuối node specialist | opinion trước khi ghi state | Mọi Citation resolve nhanh (existence only) | Reject opinion tại chỗ, specialist tự sửa trong node (fail-fast, đỡ tốn vòng verifier) |
| `pre_close` | cuối node intake | trước khi sang triage | Validate field tối thiểu | Quay lại vòng hỏi (nếu còn quota) hoặc gắn assumption |
| `pre_response` | cuối node communicator | trước khi ghi final_answer | Disclaimer + rule hình sự + readability | Sửa tại chỗ / reject và re-generate 1 lần |
| `on_escalation` | trong node triage | keyword khẩn cấp | Set `escalation` → edge sang emergency_exit | — |

## 7. Structured data schemas (3 file ngoài graph — lỗ hổng đã vá)

### 7.1 `data/traffic_penalty_table.sqlite` — DDL

```sql
CREATE TABLE hanh_vi_vi_pham (
    id              INTEGER PRIMARY KEY,
    ma_hanh_vi      TEXT NOT NULL,            -- 'ND168-D7-K4-b' (mã tự đặt, ổn định)
    ten_hanh_vi     TEXT NOT NULL,            -- nguyên văn CÓ DẤU từ nghị định
    nhom_hanh_vi    TEXT,                     -- 'toc_do', 'nong_do_con', 'den_tin_hieu'...
    loai_phuong_tien TEXT NOT NULL,           -- 'o_to' | 'xe_may' | 'xe_dap' | 'khac'
    phat_tien_min   INTEGER,                  -- VND
    phat_tien_max   INTEGER,
    hinh_phat_bo_sung TEXT,                   -- JSON array chuỗi có dấu
    tru_diem_gplx   INTEGER DEFAULT 0,
    can_cu_dieu     INTEGER NOT NULL,
    can_cu_khoan    INTEGER,
    can_cu_diem     TEXT,
    van_ban_id      TEXT NOT NULL,            -- khớp id node VanBan trong Neo4j
    hieu_luc_tu     TEXT NOT NULL,            -- ISO
    hieu_luc_den    TEXT,                     -- NULL = đang hiệu lực
    reviewed_by     TEXT NOT NULL,            -- bắt buộc: người đã đối chiếu tay
    reviewed_at     TEXT NOT NULL,
    UNIQUE(ma_hanh_vi, loai_phuong_tien, hieu_luc_tu)
);
CREATE INDEX idx_hvvp_lookup ON hanh_vi_vi_pham(ma_hanh_vi, loai_phuong_tien);
```
`penalty_lookup` bắt buộc filter `hieu_luc_tu <= :as_of AND (hieu_luc_den IS NULL OR :as_of < hieu_luc_den)`.

### 7.2 `data/labor_formulas.json` — JSON Schema (rút gọn)

```json
{ "type": "array", "items": { "type": "object",
  "required": ["formula_id", "ten", "cong_thuc", "bien", "can_cu", "reviewed_by"],
  "properties": {
    "formula_id":  {"type": "string"},
    "ten":         {"type": "string"},
    "dieu_kien_ap_dung": {"type": "string"},
    "cong_thuc":   {"type": "string",
                    "description": "biểu thức Python an toàn trên các biến khai báo, vd '0.5 * luong_thang * so_nam_lam_viec'"},
    "bien": {"type": "object", "additionalProperties": {
        "type": "object", "required": ["kieu", "mo_ta"],
        "properties": {"kieu": {"enum": ["number", "integer", "date", "bool"]},
                        "mo_ta": {"type": "string"},
                        "nguon_fact_key": {"type": "string"}}}},
    "can_cu":      {"type": "array", "items": {"type": "string"},
                    "description": "citation format mục 2.2"},
    "vi_du":       {"type": "object"},
    "reviewed_by": {"type": "string"}, "reviewed_at": {"type": "string"}
}}}
```
`benefit_calculator` eval `cong_thuc` bằng evaluator an toàn (asteval/simpleeval — cấm `eval()` trần), map `bien` từ `facts` qua `nguon_fact_key`, thiếu biến → trả lỗi "thiếu fact" để specialist đẩy `open_questions`.

### 7.3 `data/land_procedure_flows.json` — JSON Schema (rút gọn)

```json
{ "type": "array", "items": { "type": "object",
  "required": ["flow_id", "ten_thu_tuc", "buoc", "can_cu", "hieu_luc_tu", "reviewed_by"],
  "properties": {
    "flow_id":     {"type": "string"},
    "ten_thu_tuc": {"type": "string"},
    "dieu_kien_vao": {"type": "string"},
    "buoc": {"type": "array", "items": {"type": "object",
        "required": ["stt", "ten", "co_quan"],
        "properties": {"stt": {"type": "integer"}, "ten": {"type": "string"},
                        "co_quan": {"type": "string"}, "thoi_han": {"type": "string"},
                        "ho_so": {"type": "array", "items": {"type": "string"}},
                        "can_cu": {"type": "array", "items": {"type": "string"}}}}},
    "ket_qua":     {"type": "string"},
    "hieu_luc_tu": {"type": "string"},
    "hieu_luc_den": {"type": ["string", "null"]},
    "can_cu":      {"type": "array", "items": {"type": "string"}},
    "reviewed_by": {"type": "string"}, "reviewed_at": {"type": "string"}
}}}
```

**Lưu ý build:** từ 01/7/2025, thẩm quyền giải quyết tranh chấp đất đai của Chủ tịch UBND cấp huyện chuyển cho **Chủ tịch UBND cấp xã** (NĐ 151/2025/NĐ-CP — bản thân nghị định này có thời hạn hiệu lực 01/7/2025 → 01/3/2027). Mỗi flow bắt buộc ghi `hieu_luc_tu`/`hieu_luc_den` + căn cứ; field `co_quan` từng bước lấy theo cơ chế chính quyền 2 cấp — flow trích từ văn bản trước 07/2025 còn nhắc "UBND cấp huyện" là sai tại thời điểm tư vấn hiện hành.

## 8. Acceptance criteria của spec này (coding agent tự test được)

### 8.1 Gate bắt buộc trước full orchestration

1. `retrieval_evidence` chạy độc lập qua original-query, rewrite, accept và
   abstain branches; loop không thể vượt 3 attempt.
2. Contract test chứng minh subagent không đổi domain/date/top-k/ranking/filter
   hoặc graph budget Phase 6.
3. Mọi model-selected ID phải thuộc observation; ID/text/provenance hash sai,
   temporal ambiguity, injection và overflow đều fail closed.
4. Case Phase 7 đã lộ chỉ là seen regression; promotion dùng replacement sealed
   set chạy đúng một lần và không dùng để tuning.
5. Chỉ khi toàn bộ gate trong `eval-benchmark-plan.md` §8 pass mới được ghi
   `TECHNICAL_PASS_FOR_ISOLATED_RETRIEVAL_EVIDENCE_SUBAGENT`.

### 8.2 Acceptance target của full orchestration

1. Graph compile + chạy hết Case 1/2/3 của `multiagent-legal-vn-architecture-design.md` §4 end-to-end với mock LLM.
2. `interrupt()` chỉ xuất hiện trong `intake`/`intake_clarify`; grep codebase phải ra đúng 2 chỗ.
3. Test quyền ghi: mỗi node ghi ngoài section được phép (mục 2.3) → test fail.
4. `pre_retrieval` test: gọi tool Cypher không có as_of → raise.
5. `post_opinion` test: opinion chứa cite không resolve được → bị reject trong node, không lọt vào state.
6. Verifier nhận aggregated có citation bịa → sinh DefectNote đúng `gui_den`; vòng 3 không xảy ra (`verify_round` trần 2).
7. Case File checkpoint < 100KB cho case demo (kiểm tra nguyên tắc state nhỏ).
8. Đổi `LLM_BACKEND=ollama` (`LLM_MODEL=qwen3:8b`) ↔ `api_lon` trong config, không sửa file agent nào mà pipeline vẫn chạy.
9. Official baseline manifest ghi model digest, quantization, Ollama/template version và `adapter=none`; alias LoRA tương lai không được thay baseline nếu chưa qua protocol promotion ở eval plan §5.
