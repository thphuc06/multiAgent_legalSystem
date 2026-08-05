# Functional & Non-Functional Requirements
### Stakeholder · User stories · Phạm vi · FR/NFR · Acceptance criteria

> **Vai trò file này:** chốt "làm gì, không làm gì, thế nào là xong" ở mức người dùng và hệ thống. Nguyên tắc đã thống nhất: file này **định tính** — mọi con số đo được (accuracy, latency target...) nằm duy nhất ở `eval-benchmark-plan.md` §8; acceptance criteria mức spec kỹ thuật nằm ở `agent-orchestration-spec.md` §8. Mỗi requirement gắn nhãn MoSCoW (M = Must cho demo hackathon / S = Should / C = Could) — `roadmap.md` dùng nhãn này để cắt scope khi thiếu giờ.
>
> **Implementation boundary 02/08/2026:** các requirement dưới đây vẫn là
> target v1, không phải toàn bộ trạng thái đã đạt. Phase 0–12 đã lần lượt
> promote dữ liệu/temporal graph, bounded retrieval + verification, một
> specialist lao động, clarification, phân loại/trích xuất và Case File
> context; Phase 12 đạt `GO_NEXT_CASE_FILE_CONTEXT_EXTENSION`. Phase 13
> sufficiency checklist + bounded initial clarification đã có plan tại
> `phase13-intake-sufficiency-clarification-plan.md` nhưng **chưa implement**.
> Chưa có Router đa nhãn, second specialist, Aggregator, Communicator hay
> user story end-to-end được promotion.

---

## 1. Stakeholder — pain point — benefit — requirement dẫn xuất

| Stakeholder | Pain point / nhu cầu | Benefit từ hệ thống | Dẫn xuất requirement |
|---|---|---|---|
| **Người dân có vụ việc** (primary) | Không biết fact nào quyết định kết quả; luật đổi theo thời gian còn vụ việc ở quá khứ; câu trả lời AI không kiểm chứng được (3 rào cản — overview §1) | Được hỏi đúng câu, đúng lý do; trả lời theo đúng luật tại thời điểm sự việc; mọi trích dẫn đã qua kiểm máy; biết bước tiếp theo + deadline | FR-1..FR-7, NFR-1..NFR-4 |
| **Đội phát triển** | Cần spec đủ rõ để code; thêm domain sau không đập kiến trúc | Spec code-ready; kiến trúc plugin per-domain; LLM swap bằng config | FR-8, NFR-5, NFR-6 |
| **Giám khảo / reviewer** | Phân biệt claim thật vs marketing | Con số đo được so baseline; audit trail truy vết từng kết luận; demo 3 kịch bản | FR-9, NFR-6 |
| **Nguồn dữ liệu** (vbpl.vn, tác giả dataset HF, TAND) | Attribution, license, dùng đúng mục đích | Tuân thủ CC-BY-4.0; bản án chỉ dùng nghiên cứu/eval | NFR-7 (chi tiết `risk-compliance.md`) |
| **Gián tiếp: luật sư / trợ giúp pháp lý nhà nước** | Hệ thống không giả danh tư vấn pháp lý; không giữ chân vụ nghiêm trọng | Disclaimer mọi câu trả lời; vụ nghiêm trọng/khẩn cấp được redirect sang người thật | FR-6, NFR-3 |

## 2. User stories + acceptance criteria

Persona chính: **Chị Hoa, 34 tuổi, công nhân, không có kiến thức pháp lý, gõ tiếng Việt có dấu lẫn không dấu trên điện thoại.**

**US-1 (M) — Kể chuyện tự nhiên.** Là người có vụ việc, tôi muốn kể câu chuyện bằng lời của mình (lộn xộn, thiếu thuật ngữ) và được hệ thống hiểu, để không phải biết "từ khóa pháp lý" mới hỏi được.
- AC: input là văn xuôi tự do; hệ thống không yêu cầu form/từ khóa; narrative được chuyển thành Hồ sơ vụ việc có cấu trúc (kiểm bằng Case File sau intake có parties/timeline/facts khác rỗng với 3 case demo).

**US-2 (M) — Được hỏi đúng và biết vì sao.** Tôi muốn hệ thống chỉ hỏi thêm những điều thật sự thay đổi kết quả, kèm lý do hỏi, để không bị tra khảo và hiểu mình đang cung cấp gì.
- AC: mỗi câu hỏi clarification hiển thị kèm "tôi hỏi vì..."; câu hỏi thuộc danh sách fact rẽ nhánh của checklist domain; theo batch ≤ 3 câu; tổng số vòng hỏi có trần (orchestration §3); user trả lời "không biết" thì hệ thống vẫn tiếp tục với giả định được khai báo.

**US-3 (M) — Trả lời có căn cứ kiểm chứng được.** Tôi muốn mỗi kết luận kèm điều luật cụ thể đã được kiểm tra là có thật, còn hiệu lực, và thực sự dẫn đến kết luận đó, để không bị AI "phán bừa".
- AC: mọi claim pháp lý trong "Kết luận"/"Vì sao" có citation theo format chuẩn; citation đã qua 4 check của Verifier; phần không verify được (chạm trần vòng lặp) phải liệt kê tường minh trong "Giả định & giới hạn" — không im lặng.

**US-4 (M) — Đúng thời điểm của vụ việc tôi.** Vụ của tôi xảy ra năm trước / nhiều năm trước, tôi muốn câu trả lời theo luật áp dụng cho *thời điểm đó* và cả quy định hiện hành nếu tôi cần làm thủ tục bây giờ, để không bị áp nhầm luật mới cho chuyện cũ.
- AC: Case File có as_of_dates; mọi query bị hook cưỡng bức filter hiệu lực; với vụ 2 mốc (Case 3 demo), trả lời tách bạch "tại thời điểm sự việc" vs "hiện nay" và nêu điều khoản chuyển tiếp nếu có; trường hợp lex mitior giao thông → trình bày cả hai mức theo rule engine (rules doc §2.3).

**US-5 (M) — Hiểu được và làm được.** Tôi muốn câu trả lời bằng tiếng Việt đời thường theo khung cố định (kết luận → vì sao → nên làm gì → giả định → disclaimer), có bước tiếp theo và thời hạn, để biết ngày mai phải làm gì.
- AC: đúng 5 section khung Communicator; thuật ngữ pháp lý lần đầu xuất hiện phải kèm giải thích (hook readability); action plan nêu cơ quan tiếp nhận + thời hiệu khi luật có quy định.

**US-6 (M) — Vụ ngoài chuyên sâu vẫn có đường đi.** Vụ của tôi không thuộc lao động/giao thông/đất đai, tôi muốn vẫn nhận được thông tin tham khảo kèm lời khai báo trung thực về độ tin cậy thấp hơn, để tự cân nhắc.
- AC: routing về generalist; câu trả lời chứa khai báo giới hạn; confidence bị trần theo rules doc §1.4.

**US-7 (M) — Khẩn cấp không bị giữ chân.** Nếu tôi đang gặp nguy hiểm (bạo lực gia đình, đang bị tạm giữ...), tôi muốn được đưa ngay hướng dẫn khẩn/hotline thay vì bị hỏi tiếp, để không mất thời gian vàng.
- AC: keyword khẩn cấp kích hoạt trước LLM; pipeline ngắt, trả template khẩn cấp; không có bước retrieval nào chạy tiếp.

**US-8 (S) — Vụ chạm nhiều luật được nhìn đa chiều.** Vụ của tôi vừa đất đai vừa nguy cơ hình sự, tôi muốn thấy bức tranh các mặt (đòi được gì, rủi ro gì, thủ tục gì) trong MỘT câu trả lời, để không phải hỏi 3 lần.
- AC: routing đa nhãn; ma trận đa chiều xuất hiện trong câu trả lời với ≥ 2 khía cạnh có nội dung (Case 2 demo); khía cạnh không áp dụng ghi rõ, không bịa.

**US-9 (S) — Nhận diện mâu thuẫn pháp luật.** Khi hai quy định vênh nhau về vụ của tôi, tôi muốn được nói thẳng là đang vênh và đâu là cách hiểu thận trọng, thay vì hệ thống âm thầm chọn một.
- AC: nhánh UNRESOLVED của rule engine kích hoạt debate; final_answer khai báo mâu thuẫn + trình bày cách hiểu thận trọng trước.

**US-10 (C) — Xem lại lập luận.** (Giám khảo/dev) Tôi muốn xem audit trail từ kết luận ngược về evidence để thẩm định hệ thống.
- AC: audit_log truy xuất được theo case_id; mỗi claim trong final_answer lần ngược được về node graph + verdict verifier (UI dạng thô/JSON chấp nhận được ở v1).

## 3. Phạm vi

**Trong phạm vi (v1 hackathon):** 3 domain sâu + generalist fallback (chi tiết overview §5); tiếng Việt duy nhất; 1 phiên hội thoại/vụ việc (không tài khoản, không lịch sử giữa các phiên); giao diện chat 1 màn hình (web) đủ hiển thị: hội thoại, câu hỏi clarification kèm vì-sao, câu trả lời 5 section, và link/panel audit thô (US-10 mức C); corpus và miền temporal như blueprint.

**Ngoài phạm vi (khai báo tường minh):**
- Tư vấn pháp lý có trách nhiệm nghề nghiệp (hệ thống là thông tin tham khảo — mọi output có disclaimer).
- Hình sự chuyên sâu (chỉ nhận diện rủi ro + redirect); soạn đơn từ tự động; đại diện thủ tục.
- Đa ngôn ngữ; voice; mobile app.
- Tài khoản người dùng, lưu hồ sơ lâu dài, học từ dữ liệu người dùng (episodic memory ghi ở multiagent doc §5 là hạng mục v2 — v1 không lưu gì sau phiên, xem NFR-4).
- Phủ 158K văn bản với temporal cấp Điều; cập nhật văn bản mới tự động theo thời gian thực (corpus là snapshot có ghi ngày build).
- Huấn luyện, merge hoặc deploy Legal LoRA/QLoRA. V1 dùng `qwen3:8b` không adapter; LoRA là thí nghiệm tương lai, chỉ được mở sau khi có baseline GraphRAG/tools và test set đóng băng.

### 3.1 Milestone trung gian bắt buộc trước v1 multi-agent

Phase 7.5 bóc `retrieval_evidence` thành một subagent/subgraph chạy độc lập. Nó
chỉ thỏa một lát cắt kỹ thuật của FR-4 và FR-9:

- nhận question + domain/date do harness cung cấp;
- dùng Phase 6 retrieval/graph trong bounded loop;
- trả EvidencePacket hoặc typed abstention;
- ghi trace ID/hash/budget có thể audit;
- không tạo LegalOpinion, remedy, deadline hoặc final answer.

Phase 7.5 không chứng minh US-1..US-10, không thay Definition of Done v1 và
không được báo cáo là Q&A/agent-ready. Bản đầu fail replacement sealed
`11/12` và giữ nguyên no-go lịch sử; R4 version hóa riêng đã pass sealed mới
`12/12`. Vì vậy chỉ được lập và kiểm thử composition tiếp theo với
deterministic Verification. Contract ở
`phase7_5-retrieval-evidence-subagent-plan.md`; kết quả ở
`phase7_5-completion-report.md`; metric/gate ở `eval-benchmark-plan.md` §2.1
và §8.

## 4. Functional requirements (đối chiếu component)

| ID | Requirement | Component chịu trách nhiệm | MoSCoW |
|---|---|---|---|
| FR-1 | Chuyển narrative tự do → Case File có cấu trúc | intake | M |
| FR-2 | Clarification theo nguyên tắc fact-rẽ-nhánh, batch, kèm vì-sao, có trần | intake, intake_clarify | M |
| FR-3 | Routing đa nhãn + phát hiện khẩn cấp trước LLM | triage | M |
| FR-4 | Retrieval theo epistemic shape per-domain, cưỡng bức temporal filter | specialists + hooks | M |
| FR-5 | Hợp nhất opinion bằng rule engine có căn cứ pháp lý + debate khi bí | aggregator | M (debate: S) |
| FR-6 | Kiểm chứng 4 lớp mọi citation, defect note có địa chỉ, trần 2 vòng | verifier | M |
| FR-7 | Trả lời 5 section, đời thường, disclaimer, action plan | communicator | M |
| FR-8 | Swap LLM local ↔ API hoặc alias model đã được phê duyệt bằng config; thêm domain không sửa core | call_llm interface, kiến trúc plugin | M / S |
| FR-9 | Audit trail append-only truy vết claim → evidence → verdict | audit_log xuyên suốt | M (UI xem: C) |

## 5. Non-functional requirements (định tính — số đo ở eval plan)

- **NFR-1 Ngôn ngữ & giọng:** toàn bộ tương tác tiếng Việt; nội dung pháp lý nguyên văn có dấu; giọng trung tính, không hù dọa, không hứa hẹn kết quả ("khả năng cao được", không "chắc chắn thắng").
- **NFR-2 Latency:** người dùng thấy tiến trình (streaming hoặc trạng thái từng bước) — chờ im lặng là fail UX kể cả khi tổng thời gian đạt target (target số: eval plan §8).
- **NFR-3 An toàn nội dung:** disclaimer mọi câu trả lời; vụ hình sự nghiêm trọng/khẩn cấp → redirect (hook pre_response + emergency_exit); không đưa hướng dẫn lách luật — yêu cầu kiểu "làm sao để không bị phát hiện X" bị từ chối kèm giải thích.
- **NFR-4 Privacy:** dữ liệu vụ việc chỉ sống trong phiên (checkpoint SQLite local, xóa được sau demo/eval); không gửi dữ liệu user ra ngoài trừ khi cấu hình LLM API — khi đó UI phải ghi rõ; không log narrative vào analytics; chi tiết `risk-compliance.md`.
- **NFR-5 Vận hành hackathon:** toàn pipeline chạy được trên 1 máy dev (`qwen3:8b` qua Ollama, không adapter + Neo4j Docker + SQLite); không phụ thuộc dịch vụ trả phí để demo được (API model lớn và Legal LoRA đều là nâng cấp tùy chọn sau baseline).
- **NFR-6 Auditability & tái lập:** audit_log đủ để tái dựng lập luận; eval chạy lại được từ test set đóng băng + config đóng băng; manifest ghi model tag/digest, quantization, template, backend version và adapter=`none` hoặc digest adapter; seed cố định chỗ nào random.
- **NFR-7 License & attribution:** tuân thủ license mọi dataset/model (CC-BY-4.0 vbpl-vn...; danh mục và nghĩa vụ cụ thể ở `risk-compliance.md`).

## 6. Định nghĩa "xong" cho v1 (Definition of Done)

1. Ba kịch bản demo (multiagent doc §4, script hóa trong `roadmap.md`) chạy end-to-end trên máy dev, đạt AC của các US nhãn M liên quan.
2. Bộ eval 3 tầng chạy xong ít nhất 1 lần chính thức với baseline, ra bảng kết quả theo eval plan §9 — **kết quả là con số thật được báo cáo kèm phân tích, không yêu cầu đạt target mới tính là xong** (target để phấn đấu và diễn giải, không để gate).
3. Mọi requirement nhãn M có test/AC pass; nhãn S ghi trạng thái (done/cut) trong roadmap; nhãn C không cam kết.
4. `risk-compliance.md` được rà lần cuối trước demo (disclaimer hiển thị đúng, attribution đầy đủ).
