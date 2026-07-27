# Thiết kế Multi-Agent cho Hệ thống Tư vấn Pháp luật VN
### "Văn phòng luật sư ảo" — decomposition, retrieval per-domain, coordination, harness

**Ngữ cảnh:** Hackathon, baseline local đã chốt là **Ollama `qwen3:8b` không adapter**, sau có thể nâng lên API model lớn. Legal LoRA/QLoRA là future improvement có điều kiện sau benchmark, không phải dependency của v1. Người dùng là dân thường, không có kiến thức pháp lý. Mục tiêu: phân tích như luật sư đúng domain, hỏi đủ chứng cứ mới "phán xét", liên kết điều luật thành lập luận hoàn chỉnh, đánh giá đa chiều.

---

## 1. Triết lý thiết kế — vì sao mỗi domain cần retrieval khác nhau

Đây là điểm khác biệt lớn nhất so với các hệ thống VN hiện có (đều dùng MỘT pipeline vector RAG cho mọi loại câu hỏi). Quan sát cốt lõi:

> **Mỗi ngành luật có một "hình dạng nhận thức" (epistemic shape) khác nhau — nghĩa là kiểu suy luận để trả lời câu hỏi trong ngành đó khác nhau — nên phương pháp retrieval tối ưu cũng khác nhau.**

| Domain | Hình dạng bài toán | Retrieval phù hợp | Tool đặc thù |
|---|---|---|---|
| **Hình sự** | **Phân loại (classification):** map hành vi → tội danh → định khung theo tình tiết. Điều luật = tội danh, Khoản = khung hình phạt, cấu trúc gần như decision tree | Element-based retrieval: extract 4 yếu tố cấu thành tội phạm (chủ thể, khách thể, mặt chủ quan, mặt khách quan) từ sự việc → match với bảng cấu thành từng tội. Ngưỡng định lượng (giá trị tài sản, tỷ lệ thương tật, hàm lượng ma túy) là **structured lookup, không phải semantic search** | `element_matcher`, `threshold_table` (VD: trộm cắp ≥2tr → Đ173 K1; ≥50tr → K2), `an_le_search` (án lệ) |
| **Lao động** | **Áp quy tắc + tính toán:** quyền lợi = công thức (trợ cấp thôi việc, lương ngừng việc, ngày phép). Chuỗi hướng dẫn Luật→NĐ→TT quyết định chi tiết | Hybrid dense+BM25 tìm điều gốc → **graph traversal theo cạnh `hướng_dẫn`** để kéo cả chuỗi Luật→NĐ 145/2020→TT liên quan (trả điều luật riêng lẻ là sai điển hình của RAG thường) | `benefit_calculator` (trợ cấp, BH), `deadline_calculator` (thời hiệu khiếu nại/khởi kiện) |
| **Đất đai** | **Thời gian + thủ tục:** giao dịch xảy ra dưới luật cũ, xử lý theo luật mới + điều khoản chuyển tiếp; nhiều thủ tục hành chính tuần tự; giá đất theo quyết định địa phương | **Bitemporal graph traversal:** query kèm 2 mốc thời gian (thời điểm sự việc + thời điểm hiện tại), đi qua node `Điều khoản chuyển tiếp`. Thủ tục retrieve dạng **sequence/flow**, không phải chunk rời | `as_of_query(date)`, `transition_clause_finder`, `procedure_flow` |
| **Hành chính / xử phạt** (giao thông, xây dựng...) | **Tra bảng:** hành vi → mức phạt + hình phạt bổ sung. NĐ 100/2019, NĐ 168/2024 bản chất là bảng khổng lồ | **Structured table lookup (SQL-like)** trên bảng đã parse sẵn; semantic search chỉ để map mô tả đời thường → tên hành vi chuẩn ("vượt đèn vàng" → "không chấp hành hiệu lệnh đèn tín hiệu") | `penalty_lookup(hành_vi, phương_tiện)`, `behavior_normalizer` |
| **Dân sự / hợp đồng** | **Nguyên tắc + multi-hop:** dẫn chiếu chằng chịt (BLDS ↔ luật chuyên ngành), suy luận từ nguyên tắc chung | **Multi-hop graph (HippoRAG-style Personalized PageRank):** seed từ khái niệm trong query, lan truyền qua cạnh `dẫn_chiếu` để gom cụm điều khoản liên quan | `pagerank_retrieve`, `contract_clause_extractor` |

→ Subagent không chỉ khác **knowledge base**, mà khác cả **thuật toán retrieval, tool, và quy trình suy luận**. Đây là kế thừa trực tiếp từ Domain-Partitioned Hybrid RAG (arXiv 2602.23371) nhưng đẩy xa hơn: paper đó chỉ partition KB, chưa differentiate retrieval method theo epistemic shape.

---

## 2. Decomposition — sơ đồ tổng thể

```
                        NGƯỜI DÙNG (dân thường)
                              │
                    ┌─────────▼──────────┐
                    │  ① INTAKE AGENT     │  "Luật sư tiếp nhận"
                    │  (clarification hook│   duy nhất được nói
                    │   + case builder)   │   chuyện với user
                    └─────────┬──────────┘
                              │ Case File (blackboard)
                    ┌─────────▼──────────┐
                    │  ② TRIAGE / ROUTER  │  phân loại đa nhãn
                    └───┬────┬────┬───┬──┘   (1 vụ chạm nhiều luật)
              ┌─────────┘    │    │   └──────────┐
     ┌────────▼───┐ ┌───────▼──┐ ┌▼─────────┐ ┌──▼────────┐
     │ ③a LAO ĐỘNG │ │ ③b ĐẤT ĐAI│ │③c HÌNH SỰ │ │③z GENERALIST│
     │ hybrid+chain│ │ bitemporal│ │ element   │ │ LightRAG    │
     │ +calculator │ │ graph     │ │ matching  │ │ toàn corpus │
     └────────┬───┘ └───────┬──┘ └┬─────────┘ └──┬────────┘
              │  Legal Opinions (structured)      │
                    ┌─────────▼──────────┐
                    │ ④ AGGREGATOR        │  "Chủ tọa": hợp nhất,
                    │   "Hội đồng"        │  xử xung đột, đa chiều
                    └─────────┬──────────┘
                    ┌─────────▼──────────┐
                    │ ⑤ VERIFIER/AUDITOR  │  entailment + citation
                    │   (loop gate)       │  + temporal check
                    └─────────┬──────────┘   fail → trả về ③/④
                    ┌─────────▼──────────┐
                    │ ⑥ COMMUNICATOR      │  dịch sang ngôn ngữ
                    └────────────────────┘  dân thường + action plan
```

**Scope đề xuất cho hackathon (tự quyết theo yêu cầu của bạn):** KHÔNG làm toàn bộ. Làm **3 domain sâu + 1 fallback**:
- **Lao động** — tần suất câu hỏi dân thường cao nhất, showcase graph chain + calculator.
- **Hành chính giao thông** — dễ làm nhất (table lookup), demo cực "ăn tiền" (ai cũng hỏi phạt nồng độ cồn), chứng minh luận điểm "retrieval khác nhau theo domain" rõ nhất vì nó KHÔNG dùng vector search làm chính.
- **Đất đai** (nếu kịp) — showcase temporal graph, điểm novelty mạnh nhất.
- **Generalist fallback** — LightRAG index toàn corpus, hứng mọi query ngoài 3 domain, độ tin cậy thấp hơn và tự khai báo điều đó. Fallback này giải bài "tham lam làm toàn bộ": bạn PHỦ được toàn bộ nhưng chỉ SÂU ở 3 chỗ, và hệ thống trung thực về độ sâu của mình.

Lý do không làm toàn bộ ngay: mỗi domain sâu cần ontology overlay riêng (bảng ngưỡng hình sự, bảng phạt hành chính, công thức lao động) — mỗi cái là vài ngày công. Kiến trúc đã cho phép thêm domain sau như plugin.

---

## 3. Từng agent chi tiết (KB, quy trình, harness)

### ① Intake Agent — "Luật sư tiếp nhận" (trái tim của UX)

Đây là agent quan trọng nhất với scope "dân thường". Nhiệm vụ: biến câu chuyện lộn xộn thành **Hồ sơ vụ việc (Case File)** có cấu trúc.

**Case File schema (đồng thời là blackboard — bộ nhớ chung):**
```yaml
case_id: ...
narrative_raw: "nguyên văn user kể"
parties: [{role: người_lao_động, là_user: true}, {role: công_ty}]
timeline: [{date: 2024-03-15, event: "ký HĐLĐ không xác định thời hạn"},
           {date: 2026-06-20, event: "nhận quyết định sa thải miệng"}]
facts: {loại_hđlđ: không_xác_định_thời_hạn, lý_do_công_ty_đưa: null,
        văn_bản_quyết_định: chưa_có, đang_mang_thai: true}
evidence_available: [hợp_đồng_lao_động, tin_nhắn_với_quản_lý]
evidence_missing: [quyết_định_sa_thải_bằng_văn_bản]
question_of_user: "công ty làm vậy đúng không, tôi đòi được gì"
as_of_dates: {sự_việc: 2026-06-20, tư_vấn: 2026-07-03}
sufficiency_score: {lao_động: 0.8, bảo_hiểm: 0.4}
opinions: []        # các specialist ghi vào đây
open_questions: []  # specialist yêu cầu fact bổ sung ghi vào đây
audit_log: []       # mọi bước đều append vào đây
```

**Quy trình (loop):**
1. Parse câu chuyện → điền Case File draft.
2. Router chạy sơ bộ → biết domain nào liên quan → load **sufficiency checklist** của domain đó (VD lao động: loại HĐ? thâm niên? lý do chấm dứt? có văn bản? thuộc nhóm bảo vệ đặc biệt — mang thai/ốm/công đoàn?). Checklist này derive từ chính graph: các yếu tố xuất hiện trong giả định của điều luật (hypothesis of the norm).
3. **Quyết định hỏi/không hỏi** — quy tắc quan trọng nhất: *chỉ hỏi khi câu trả lời làm RẼ NHÁNH kết quả pháp lý*. "Đang mang thai không?" rẽ nhánh cực mạnh — nhưng chú ý 2 chế định khác nhau: mang thai → cấm **đơn phương chấm dứt HĐLĐ** (Đ37 K3 BLLĐ 2019) và cấm **xử lý kỷ luật sa thải** (Đ122 K4đ); checklist phải hỏi kèm "công ty chấm dứt bằng cách nào: quyết định sa thải kỷ luật / thông báo đơn phương / ép nghỉ không văn bản" để cite đúng chế định → đáng hỏi. "Công ty bao nhiêu nhân viên?" thường không rẽ nhánh → không hỏi. Kỹ thuật: với mỗi fact còn thiếu, hỏi ngầm specialist "nếu fact này là A vs B thì kết luận có khác không?" — khác thì hỏi user. (Kế thừa nghiên cứu clarification của Alexa: hỏi mọi ambiguity = spam user; và pattern "clarify once, learn the default".)
4. Hỏi theo batch 2–3 câu, ngôn ngữ đời thường, giải thích VÌ SAO hỏi ("Tôi hỏi vì nếu chị đang mang thai thì luật cấm công ty sa thải, quyền lợi của chị sẽ rất khác").
5. Khi sufficiency đạt ngưỡng (hoặc user hết thông tin) → đóng hồ sơ, chuyển Triage. Nếu thiếu vẫn tiến hành nhưng **gắn nhãn giả định**: "giả sử chị làm đủ 12 tháng thì...".

**Harness:** tool `ask_user` (CHỈ agent này có — mọi nhu cầu hỏi user của specialist phải đi qua Intake, tránh 5 agent thi nhau tra hỏi người dùng); memory: episodic store các cặp (loại vụ việc → câu hỏi nào đã hữu ích) để lần sau hỏi thông minh hơn; hook `pre_close`: validate Case File đủ trường tối thiểu.

### ② Triage/Router

Phân loại **đa nhãn** (một sự việc chạm nhiều luật) + độ ưu tiên. Chạy bằng LLM nhỏ + few-shot lấy từ episodic memory (các case cũ đã route đúng). Output: danh sách (domain, mức_liên_quan, khía_cạnh) — VD vụ xô xát vì đất: [(đất_đai, cao, "tranh chấp ranh giới"), (hình_sự, cao, "cố ý gây thương tích"), (dân_sự, trung_bình, "bồi thường thiệt hại")]. Hook: nếu phát hiện tín hiệu khẩn cấp (bạo lực gia đình, đang bị tạm giữ) → bypass pipeline, trả hotline/hướng dẫn khẩn ngay.

### ③ Domain Specialist Agents

Mỗi con là một "luật sư chuyên ngành" với 4 lớp tài sản riêng:

**(a) KB riêng = partition của Temporal Legal Graph + overlay đặc thù:**
- Chung: mọi domain đều đứng trên cùng một graph nền (node Văn bản→Chương→Điều→Khoản→Điểm, cạnh sửa_đổi/bãi_bỏ/hướng_dẫn/dẫn_chiếu, mỗi node điều khoản có temporal versions). Partition theo lĩnh vực + các văn bản liên quan chéo.
- Overlay riêng: hình sự có bảng cấu thành + bảng ngưỡng; hành chính có bảng phạt đã parse thành structured table; lao động có bộ công thức; đất đai có index điều khoản chuyển tiếp + thủ tục dạng flow.

**(b) Retrieval pipeline riêng** (bảng ở mục 1).

**(c) Quy trình suy luận riêng** — nhưng cùng một khung IRAC (chuẩn phân tích pháp lý: Issue → Rule → Application → Conclusion):
```
Vòng lặp nội bộ của mỗi specialist (CRAG-style):
1. ISSUE:  từ Case File, xác định các câu hỏi pháp lý trong domain mình
2. RULE:   retrieve theo phương pháp của domain
           → SELF-GRADE: evidence đủ và đúng chưa? (đủ điều khoản?
             đúng phiên bản hiệu lực? có NĐ/TT hướng dẫn chưa?)
           → thiếu: re-retrieve với query viết lại / đi thêm hop trên graph
           → phát hiện thiếu FACT (không phải thiếu luật):
             ghi vào open_questions trên blackboard → Intake hỏi user
3. APPLY:  áp fact vào rule, chạy tool tính toán nếu có
4. CONCLUDE: xuất Legal Opinion có cấu trúc
```
**Legal Opinion schema (chuẩn giao tiếp giữa agents):**
```yaml
domain: lao_động
issues: [{issue: "đơn phương chấm dứt HĐLĐ có trái luật không",
          # nếu công ty ra quyết định SA THẢI (kỷ luật) → chế định khác: Đ122 K4đ + Đ125          rules: [{cite: "Điều 37 Khoản 3 Bộ luật Lao động 2019", version_date: ..., text_hash: ...},
                  {cite: "Điều 41 Bộ luật Lao động 2019", ...}],
          application: "công ty đơn phương chấm dứt HĐLĐ khi NLĐ mang thai → vi phạm Đ37 K3...",
          conclusion: "trái pháp luật",
          confidence: 0.9,
          assumptions: ["giả định HĐLĐ còn hiệu lực tại ngày bị chấm dứt"]}]
remedies: [{option: "yêu cầu nhận lại làm việc + bồi thường", basis: "Đ41",
            amounts: {tính_bởi_tool: benefit_calculator, kết_quả: "..."}}]
deadlines: [{action: "khởi kiện", thời_hiệu: "1 năm", basis: "Đ190 BLLĐ"}]
missing_facts: []
```

**(d) Harness riêng:** tools như bảng mục 1; hook `pre_retrieval` tự động gắn filter `hiệu_lực_tại(as_of_date)` vào MỌI graph query (không cho agent quên); hook `post_opinion` validate mọi cite tồn tại trong graph (regex "Điều \d+" → lookup node, không có node = reject).

### ④ Aggregator — "Chủ tọa phiên hội chẩn"

Nhận N opinions, làm 3 việc:
1. **Xử lý xung đột giữa các opinion** bằng luật meta (đây là chỗ "liên kết điều luật chuẩn chỉ" của bạn): thứ bậc văn bản (Hiến pháp > Luật > NĐ > TT > văn bản địa phương), luật riêng thắng luật chung (lex specialis), văn bản sau thắng văn bản trước cùng cấp, và temporal validity. Các luật meta này hard-code thành rule engine, KHÔNG để LLM tự nghĩ.
2. **Dựng bức tranh đa chiều (multi-dimensional):** một sự việc = ma trận [khía cạnh × mức độ]: rủi ro hình sự / trách nhiệm dân sự / xử phạt hành chính / quyền lợi đòi được / thủ tục & thời hiệu. Mỗi ô lấy từ opinion tương ứng.
3. **Debate khi cần (creative, rẻ, hiệu quả):** với issue confidence thấp hoặc 2 opinion mâu thuẫn, spawn 2 instance tranh luận — một "buộc" một "gỡ" (prosecutor vs defender) — 2 lượt, Aggregator làm trọng tài. Kế thừa validation-agent của LegalGraphRAG nhưng theo thể thức đối tụng, hợp bản chất pháp lý và cho ra reasoning cân bằng hơn 1 lượt tự phê.

### ⑤ Verifier/Auditor — cổng chất lượng (loop gate)

Chạy checklist máy móc trên bản trả lời cuối:
- **Citation existence:** mọi trích dẫn Điều/Khoản/Điểm phải resolve được thành node trong graph (deterministic, không LLM).
- **Temporal validity:** node được cite phải có hiệu lực tại as_of_date của vụ việc/tư vấn.
- **Entailment per claim:** từng câu kết luận đối chiếu với văn bản gốc của node được cite — LLM nhỏ chấm "được hỗ trợ / không / một phần" (chống post-rationalization: cite cho có, theo arXiv 2412.18004).
- **Quote exactness:** đoạn nào để trong ngoặc kép phải khớp text gốc (string match).

Fail → trả về đúng agent gây lỗi kèm **defect note** cụ thể ("Điều 42 bạn cite đã bị NĐ X bãi bỏ từ 2025-01-01, dùng phiên bản thay thế") — đây là loop chính của hệ thống. Giới hạn 2 vòng, quá thì hạ confidence + báo user phần chưa verify được. Mọi bước ghi `audit_log` append-only: claim → evidence → verdict, cho phép truy vết toàn bộ lập luận (tính auditability kế thừa từ Deterministic Legal Agents, arXiv 2510.06002).

### ⑥ Communicator

Dịch opinion sang tiếng Việt đời thường theo khung: **Kết luận ngắn → Vì sao (kèm cite) → Bạn nên làm gì tiếp (action plan có deadline) → Giả định & giới hạn → Disclaimer** (đây là thông tin pháp lý tham khảo, không thay thế luật sư; vụ nghiêm trọng → khuyên gặp luật sư/trợ giúp pháp lý nhà nước). Hook `readability`: cấm thuật ngữ chưa giải thích.

---

## 4. Coordination — 3 case minh họa

**Case 1 — đơn domain, thiếu fact (luồng phổ biến nhất):**
> User: "Tôi bị công ty cho nghỉ ngang, giờ sao?"
1. Intake: quá sơ sài → checklist lao động → hỏi batch 1: "Anh/chị ký loại hợp đồng gì, làm được bao lâu? Công ty có đưa văn bản gì không, họ nói lý do gì?" → user trả lời → hỏi batch 2 (vì fact rẽ nhánh): "Anh/chị có đang trong thời gian nghỉ ốm/thai sản, hay là thành viên ban chấp hành công đoàn không?"
2. Case File đủ → Triage: [lao_động]. 
3. Labor agent: retrieve Đ36-41 BLLĐ 2019 + graph traversal kéo NĐ 145/2020 → self-grade thấy thiếu quy định về báo trước với loại HĐ này → re-retrieve → chạy `benefit_calculator` (trợ cấp thôi việc = ½ tháng lương × năm làm việc, trừ thời gian có BHTN...) → Opinion.
4. Aggregator: 1 opinion, pass-through + thêm chiều "thủ tục": khiếu nại → hòa giải viên → tòa, thời hiệu 1 năm.
5. Verifier: pass. 6. Communicator trả lời.

**Case 2 — đa domain + specialist yêu cầu fact qua blackboard:**
> User: "Hàng xóm xây tường lấn sang đất tôi 30cm, tôi ra cãi nhau rồi xô xát, ông ấy bị rách tay. Giờ tôi vừa muốn đòi đất vừa sợ bị kiện."
1. Intake dựng timeline 2 sự kiện → Triage: [đất_đai: tranh chấp ranh giới; hình_sự: cố ý gây thương tích; dân_sự: bồi thường] → **fan-out song song 3 specialist**.
2. Criminal agent chạy element matching: hành vi ✓, hậu quả = ? → **thiếu fact quyết định khung: tỷ lệ thương tật** → ghi `open_questions: "đã giám định thương tích chưa, bao nhiêu %?"` lên blackboard → Intake hỏi user ("Tôi hỏi vì dưới 11% và không có tình tiết đặc biệt thì thường chỉ bị xử phạt hành chính, từ 11% trở lên mới có thể bị xử lý hình sự") → user: "chỉ trầy xước, chưa giám định" → criminal agent kết luận theo 2 nhánh giả định.
3. Land agent song song: retrieve thủ tục hòa giải tranh chấp đất tại UBND xã (bắt buộc trước khi kiện) + đo đạc địa chính. (Lưu ý temporal: từ 01/7/2025 thẩm quyền giải quyết hành chính tranh chấp đất của Chủ tịch UBND cấp huyện chuyển về **Chủ tịch UBND cấp xã** theo NĐ 151/2025/NĐ-CP — flow thủ tục phải theo cơ chế chính quyền 2 cấp.)
4. Aggregator dựng ma trận đa chiều: [đòi đất: khả năng cao, nhưng PHẢI hòa giải cơ sở trước | rủi ro hình sự: thấp nếu <11%, cần tránh tái diễn | dân sự: có thể phải bồi thường chi phí y tế] + phát hiện tương tác giữa các chiều: "việc xô xát làm yếu vị thế hòa giải — nên chủ động xin lỗi/bồi thường nhỏ để tập trung vào tranh chấp đất" — đây là giá trị mà single-pipeline không bao giờ tạo ra được.

**Case 3 — bẫy thời gian (showcase temporal graph):**
> User: "Năm 2022 tôi mua miếng đất nông nghiệp bằng giấy viết tay, giờ làm sổ được không?"
1. Land agent query graph 2 lần: `as_of(2022)` — giao dịch có hiệu lực không theo Luật Đất đai 2013 + BLDS về hình thức hợp đồng; `as_of(now)` — điều kiện cấp GCN theo Luật Đất đai 2024, đi qua node **điều khoản chuyển tiếp** nối 2 phiên bản luật.
2. Verifier check cả 2 mốc. Hệ thống VN hiện tại dùng vector search sẽ trộn lẫn điều khoản 2 luật không phân biệt — đây là điểm ăn điểm demo mạnh nhất.

---

## 5. Harness tổng hợp (memory, hooks, tools)

**Memory 3 tầng:**
| Tầng | Là gì | Ai dùng |
|---|---|---|
| Working memory | Case File / blackboard — state của 1 vụ việc, mọi agent đọc-ghi có kiểm soát (mỗi agent chỉ ghi section của mình + open_questions) | Tất cả |
| Episodic | Các vụ đã xử: (case pattern → route đúng, câu clarify hữu ích, defect verifier hay gặp) → few-shot động | Intake, Router, Verifier |
| Semantic | Temporal Legal Graph + overlays + vector index | Specialists |

**Hooks (chốt chặn ngoài LLM — phần "không đụng hàng" nằm nhiều ở đây):**
- `pre_retrieval`: cưỡng bức filter hiệu lực theo as_of_date vào mọi query.
- `post_opinion`: citation phải resolve ra node graph, không thì reject ngay tại chỗ (fail-fast, đỡ tốn vòng verifier).
- `pre_response`: disclaimer + kiểm tra không đưa "lời khuyên tuyệt đối" cho vụ hình sự nghiêm trọng (redirect luật sư thật/trợ giúp pháp lý).
- `on_escalation`: tín hiệu khẩn cấp → ngắt pipeline.

**Nguyên tắc phân tool:** tool nguy hiểm/ảnh hưởng UX (ask_user) chỉ 1 agent giữ; tool deterministic (calculator, table lookup, graph query) giao cho specialist; verifier KHÔNG có tool retrieval (chỉ đối chiếu, tránh nó "tự tìm bằng chứng mới" làm loạn audit trail).

**Framework (high-level, theo yêu cầu):** kiến trúc này là một **state machine có loop + shared state** → LangGraph là khớp nhất và dễ integrate nhất hiện nay (state = Case File, node = agent, conditional edge = verifier pass/fail, hỗ trợ human-in-the-loop sẵn cho ask_user). Hackathon stack gọn hiện hành: LangGraph + Neo4j-only (graph + vector) + `qwen3:8b` qua Ollama; mọi agent gọi model qua 1 interface chung để sau này swap API model lớn hoặc alias model đã qua eval mà không sửa kiến trúc. Luật hiện hành đến từ graph/tools, không từ trí nhớ model.

---

## 6. Tính mới so với hệ hiện có & nghiên cứu (kế thừa xuống)

| Thành phần | Kế thừa từ | Bạn thêm gì mới |
|---|---|---|
| Temporal graph nền | SAT-Graph RAG (2505.00039) | Áp cho luật VN lần đầu; parse deterministic nhờ format văn bản VN chuẩn |
| Partition theo domain | Domain-Partitioned RAG (2602.23371) | **Differentiate cả retrieval method theo epistemic shape**, không chỉ partition data |
| Multi-agent retrieval→validate→synthesize | LegalGraphRAG (2605.28120) | Debate đối tụng (buộc/gỡ) thay vì validate 1 chiều; verifier deterministic tách khỏi LLM |
| Vòng tự sửa retrieval | CRAG | Defect note có địa chỉ (trả đúng agent, nói đúng lỗi) thay vì retry mù |
| Clarification | AWS AskHuman pattern + nghiên cứu Alexa | Tiêu chí "hỏi khi fact rẽ nhánh kết quả pháp lý" + sufficiency checklist derive từ chính graph; chỉ 1 agent được hỏi user |
| Aggregation | RRF-normalize (paper VN 2409.13699) | Nâng từ trộn ranked list → trộn structured opinions bằng rule engine thứ bậc văn bản |

So với các sản phẩm VN đang có (chatbot của các nền tảng tra cứu luật): chúng là single-pipeline vector RAG + citation, không temporal versioning, không intake đủ-chứng-cứ-mới-phán, không multi-domain matrix, không audit trail. Bốn cái đó chính là 4 điểm demo của bạn.

**Rủi ro & mẹo hackathon:** (1) Đừng nghiện ontology — graph v1 chỉ cần schema đã chốt; (2) official baseline dùng cùng `qwen3:8b` không adapter cho mọi role để đo công bằng; tối ưu model-per-role/LoRA chỉ làm ở run thăm dò sau đó; (3) chuẩn bị sẵn 3 kịch bản demo đúng 3 case ở mục 4; (4) đo đếm được: lấy câu hỏi từ ALQAC/VLSP làm test set mini, so pipeline của bạn vs naive RAG trên chính corpus của bạn — con số "citation accuracy" là thứ giám khảo nhớ.
