# Project Overview — Hệ thống Q&A Pháp luật Việt Nam Multi-Agent GraphRAG
### "Văn phòng luật sư ảo" trên Temporal Legal Graph

> **Vai trò file này:** điểm vào của toàn bộ dự án — người đọc mới (giám khảo, thành viên mới) đọc file này trước tiên, nắm được vấn đề, giá trị, và hình dạng hệ thống trong ~5 phút. Chi tiết kỹ thuật nằm ở các doc chuyên sâu (xem mục 7).
>
> *Tên "Văn phòng luật sư ảo" là working title — thay khi có tên chính thức.*
>
> **Trạng thái 02/08/2026:** sơ đồ agent dưới đây vẫn là kiến trúc mục tiêu,
> chưa phải toàn bộ hệ thống đã chạy. Phase 0–11 đã lần lượt đóng corpus/
> temporal graph, bounded retrieval-evidence, deterministic verification,
> một specialist lao động, clarification, classification, fact extraction
> và question rewriting. Giả thuyết viết lại giúp retrieval ổn định hơn
> không kết luận được và chủ dự án đã dừng nhánh đó. Phase 12 vừa promote
> phần Case File thuộc Intake (`parties`, `timeline`, `question_of_user`,
> `as_of_dates`, readiness): negative `4/4`, dev `3/3`, stability `3/3`,
> sealed one-shot `3/3`, replay PASS →
> `GO_NEXT_CASE_FILE_CONTEXT_EXTENSION`. Bước kế tiếp ưu tiên là Intake
> sufficiency/checklist + bounded initial clarification, rồi mới isolated
> Triage/Router. Chưa có second domain, Router/Aggregator/Communicator hoàn
> chỉnh, Q&A production-ready hay legal sign-off độc lập.

---

## 1. Vấn đề

Người dân Việt Nam không có kiến thức pháp lý nhưng thường xuyên vướng các vụ việc pháp lý phổ thông: bị cho nghỉ việc ngang, tranh chấp ranh giới đất, bị xử phạt giao thông, mua bán đất giấy tay từ nhiều năm trước. Ba rào cản khi họ tự tra cứu:

1. **Không biết hỏi gì.** Người dân kể một câu chuyện lộn xộn, không biết fact nào quyết định kết quả pháp lý (loại hợp đồng lao động? đang mang thai? tỷ lệ thương tật?). Công cụ tra cứu hiện tại nhận câu hỏi như-nó-là và trả lời ngay, kể cả khi thiếu fact quyết định — dẫn đến câu trả lời đúng-về-luật nhưng sai-cho-vụ-việc.
2. **Luật thay đổi theo thời gian, vụ việc thì xảy ra trong quá khứ.** Giao dịch đất năm 2022 phải xét theo Luật Đất đai 2013 *và* điều kiện hợp thức hóa theo Luật Đất đai 2024 qua điều khoản chuyển tiếp. Tra cứu "luật hiện hành" là chưa đủ cho loại câu hỏi này — và đây không chỉ là vấn đề kỹ thuật: Điều 58 K2 Luật Ban hành VBQPPL 64/2025/QH15 quy định văn bản áp dụng đối với hành vi, sự kiện xảy ra **tại thời điểm văn bản đang có hiệu lực** — trả lời theo luật hiện hành cho vụ việc quá khứ là trái nguyên tắc áp dụng pháp luật.
3. **Câu trả lời không kiểm chứng được.** LLM có xu hướng trích dẫn điều luật không tồn tại, hết hiệu lực, hoặc trích đúng điều nhưng kết luận không thực sự suy ra từ điều đó (post-rationalization). Với domain mà một câu trả lời sai có giá bằng quyền lợi thật của người hỏi, "nghe có vẻ đúng" là không đủ.

### Quy mô vấn đề — số liệu thực tế (nguồn ở Phụ lục B)

**Khoảng trống cung dịch vụ pháp lý.** Đến 31/12/2025 cả nước có 22.098 luật sư [B1] — xấp xỉ 1 luật sư/4.850 dân, so với Singapore ~1/928, Nhật Bản ~1/2.807, Hoa Kỳ ~1/253 [B2]. Phân bố lệch nặng: hơn 67% luật sư tập trung ở Hà Nội và TP.HCM, người dân miền núi, vùng sâu vùng xa gần như không có kênh tiếp cận dịch vụ pháp lý tại chỗ [B1]. Hệ quả đo được ở tòa án: theo báo cáo của các cơ quan tiến hành tố tụng giai đoạn 2007–9/2025, **chỉ 8,1% vụ án xét xử sơ thẩm có luật sư tham gia** (406.778/5.026.403 vụ) [B1] — nói cách khác, hơn 9/10 người ra tòa sơ thẩm tự xoay xở không có người am hiểu luật bên cạnh. Trợ giúp pháp lý nhà nước chỉ phủ các nhóm đối tượng luật định, không phải người dân phổ thông.

**Nhu cầu "hỏi AI về luật" là thật và rất lớn.** AI Pháp luật trên Cổng Pháp luật quốc gia nhận hơn 28.000 câu hỏi chỉ trong hơn 10 ngày đầu ra mắt [B3]; lũy kế từ 31/5/2025 đến 1/4/2026 đạt 265.683 câu hỏi được trả lời trên hơn 1,5 triệu lượt truy cập [B4] — trung bình gần 900 câu hỏi pháp luật/ngày đổ về một cổng duy nhất, chưa tính các nền tảng tư nhân (AI Luật của LuatVietnam, v.v.). Nhu cầu không cần phải chứng minh nữa — nó đang diễn ra.

**Nhưng phần khó nhất của nhu cầu đó chưa được giải.** Chính đơn vị vận hành AI Pháp luật thừa nhận công cụ còn "thiếu khả năng tư duy phản biện... chưa thể đưa ra lập luận sắc bén hoặc giải quyết tình huống pháp lý phức tạp" [B5]. Tức là lớp nhu cầu tra cứu ("điều X quy định gì") đã có người phục vụ; lớp nhu cầu **giải vụ việc cụ thể** — đúng chỗ 8,1% kia bỏ trống, đòi hỏi hỏi đủ chứng cứ, áp luật đúng thời điểm, và lập luận kiểm chứng được — chính là khoảng trống hệ thống này nhắm vào.

## 2. Người dùng mục tiêu

**Dân thường, không có kiến thức pháp lý, có một vụ việc cụ thể cần định hướng ban đầu.** Không phải luật sư, không phải doanh nghiệp. Hệ thống định vị là *thông tin pháp lý tham khảo có kiểm chứng* — không thay thế luật sư, và tự khai báo giới hạn đó trong mọi câu trả lời (xem `risk-compliance.md`).

## 3. Giải pháp & điểm khác biệt

Hệ thống mô phỏng **quy trình làm việc của một văn phòng luật sư**: tiếp nhận và hỏi đủ chứng cứ → phân loại vụ việc → các luật sư chuyên ngành phân tích song song → hội đồng hợp nhất và xử xung đột → thẩm định lại từng trích dẫn → giải thích cho thân chủ bằng ngôn ngữ đời thường. Chuỗi suy luận chuẩn của mọi câu trả lời: **sự kiện của user → điều luật liên quan (đúng hiệu lực tại thời điểm sự kiện) → áp điều luật vào sự kiện → kết luận → hướng xử lý**.

### Bối cảnh cạnh tranh (đã khảo sát 07/2026)

Thị trường VN đã có các trợ lý AI pháp luật vận hành thật: **AI Luật** của LuatVietnam (ra mắt 05/2024, trả lời kèm căn cứ đến điều/khoản, tự cập nhật theo văn bản mới nhất), **AI Pháp luật** của Bộ Tư pháp trên Cổng Pháp luật quốc gia (khai trương 31/5/2025, phủ 30+ lĩnh vực), cùng các sản phẩm tra cứu khác. Điểm chung theo thông tin công bố công khai: kiến trúc một pipeline hỏi-đáp chung cho mọi lĩnh vực, trả lời theo pháp luật *hiện hành*, và không công bố cơ chế kiểm chứng độc lập cho từng trích dẫn.

### 4 điểm khác biệt của hệ thống này

| # | Điểm khác biệt | Hệ hiện có (theo công bố công khai) | Hệ này |
|---|---|---|---|
| 1 | **Suy luận thời gian 2 mốc (bitemporal)** | Trả lời theo văn bản mới nhất còn hiệu lực | Temporal Legal Graph: mỗi Điều có nhiều phiên bản theo thời gian; truy vấn với 2 mốc (thời điểm sự việc + thời điểm tư vấn), đi qua điều khoản chuyển tiếp nối luật cũ–luật mới |
| 2 | **Retrieval theo "hình dạng nhận thức" của từng ngành luật** | Một pipeline vector RAG chung | Giao thông = tra bảng phạt có cấu trúc; lao động = graph traversal kéo chuỗi Luật→NĐ→TT + calculator; đất đai = bitemporal traversal. Vector search chỉ đóng vai trò phù hợp với từng ngành, không phải xương sống duy nhất |
| 3 | **Hỏi đủ chứng cứ mới kết luận** | Trả lời ngay theo câu hỏi như-nó-là | Intake agent dựng Hồ sơ vụ việc có cấu trúc, chỉ hỏi lại khi fact còn thiếu làm *rẽ nhánh* kết quả pháp lý; specialist giữa chừng phát hiện thiếu fact vẫn yêu cầu hỏi bổ sung được |
| 4 | **Kiểm chứng máy móc từng trích dẫn** | Không công bố cơ chế | Verifier tách khỏi LLM sinh câu trả lời: citation phải resolve thành node trong graph, đúng hiệu lực tại mốc thời gian, kết luận phải được văn bản gốc hỗ trợ (entailment), trích trong ngoặc kép phải khớp nguyên văn; toàn bộ ghi audit log truy vết được |

Nền tảng nghiên cứu chống lưng cho từng điểm (SAT-Graph RAG, Domain-Partitioned RAG, LegalGraphRAG, CRAG...) và phần "kế thừa gì, thêm gì mới": xem `multiagent-legal-vn-architecture-design.md` §6 và `solution-research-graphrag-vietnamese-law-2026-07.md`.

## 4. Kiến trúc tổng thể — 1 hình

Ghép tầng agent mục tiêu (chi tiết: `multiagent-legal-vn-architecture-design.md`) với tầng dữ liệu hiện hành (chi tiết: `blueprint-v2-neo4j-bge-m3-legal-vn.md`) thành một view:

```
                              NGƯỜI DÙNG (dân thường)
                                       │  ▲
                          hỏi đáp qua lại│  │clarification khi thiếu fact rẽ nhánh
┌─ TẦNG AGENT (LangGraph; state = Hồ sơ vụ việc / blackboard) ─────────────────┐
│                                      ▼  │                                    │
│   ① INTAKE ──────► ② TRIAGE/ROUTER (đa nhãn — 1 vụ chạm nhiều ngành luật)    │
│                          │ fan-out song song                                 │
│        ┌────────────┬────┴───────┬──────────────┐                            │
│        ▼            ▼            ▼              ▼                            │
│   ③a LAO ĐỘNG   ③b GIAO THÔNG  ③c ĐẤT ĐAI   ③z GENERALIST                    │
│   graph chain    table lookup   bitemporal    LightRAG-style                 │
│   + calculator   + normalizer   traversal     (tự khai báo độ tin thấp)      │
│   shared legal-text subgraph: retrieval_evidence → graph → EvidencePacket    │
│        └────────────┴─────┬─────┴──────────────┘                             │
│                           ▼  Legal Opinions (structured)                     │
│   ④ AGGREGATOR (rule engine thứ bậc văn bản + debate buộc/gỡ khi mâu thuẫn)  │
│                           ▼                                                  │
│   ⑤ VERIFIER (deterministic; fail → defect note trả về ③/④, tối đa 2 vòng)   │
│                           ▼                                                  │
│   ⑥ COMMUNICATOR (kết luận → vì sao → nên làm gì → giả định → disclaimer)    │
└──────────┬──────────────────────────────┬────────────────────────────────────┘
           │ local exact → Cypher graph    │ tool đọc trực tiếp
           │ expansion + temporal resolve  │ (chưa triển khai)
┌─ TẦNG DỮ LIỆU ────────────────────────────────────────────────────────────────┐
│  HIỆN HÀNH: NEO4J + LOCAL EXACT         TƯƠNG LAI: STRUCTURED TABLES           │
│  · Temporal Legal Graph                 · traffic_penalty_table.sqlite        │
│    6 loại node / 9 loại relation        · labor_formulas.json                 │
│    (Dieu bất biến, text+embedding       · land_procedure_flows.json           │
│     nằm trong PhienBan theo thời gian)  → chưa build/review ở Phase 0–6       │
│  · local_exact_vectorized authoritative; một idx_phienban làm shadow          │
│  · BAAI/bge-m3 pinned, dense 1024-D, effective 512, bare text/no prefix       │
└───────────────────────────────────────────────────────────────────────────────┘
   Nguồn build (offline): tmquan/vbpl-vn · UTS_VLC · Văn bản hợp nhất vbpl.vn
```

**Narrative 30 giây:** Người dùng kể vụ việc → Intake dựng Hồ sơ vụ việc, hỏi lại nếu thiếu fact quyết định → Router gắn nhãn ngành luật → mỗi specialist chọn *cách truy vấn phù hợp với ngành mình*; phần legal-text dùng chung bounded `retrieval_evidence` subgraph, còn bảng/công thức/quy trình vẫn là tool riêng theo domain → mọi truy vấn bị hook cưỡng bức filter hiệu lực theo mốc thời gian → Aggregator hợp nhất các opinion bằng luật meta hard-code (thứ bậc văn bản, luật riêng thắng luật chung, temporal precedence) → Verifier kiểm tra máy móc từng trích dẫn trên chính graph, sai thì trả về đúng agent gây lỗi kèm defect note → Communicator dịch sang tiếng Việt đời thường kèm kế hoạch hành động và disclaimer.

Điểm kiến trúc đáng chú ý: giao tiếp giữa agent chỉ qua Hồ sơ vụ việc (blackboard) — không agent nào gọi trực tiếp agent nào; và các chốt chặn quan trọng nhất (temporal filter, citation resolve) nằm **ngoài LLM**, ở hook và rule engine.

**Trình tự triển khai đã điều chỉnh:** không dựng toàn bộ graph agent ngay.
Đầu tiên chạy độc lập subgraph `retrieval_evidence`, với domain và mốc thời
gian do harness cung cấp, vòng lặp retrieval tối đa ba attempt và output duy
nhất là EvidencePacket/abstention. Khi subagent này qua sealed gate mới ghép
với deterministic Verification; sau đó mới mount vào một specialist và cuối
cùng mới thêm Intake/Router/fan-out/Aggregator/Communicator. Chi tiết contract
và stop rule ở `phase7_5-retrieval-evidence-subagent-plan.md`.

**Chiến lược model v1:** baseline local là **Ollama `qwen3:8b`, không LoRA/adapter**. Model chịu trách nhiệm hiểu câu hỏi, điều phối tool và tổng hợp; nội dung luật hiện hành phải được lấy từ Temporal Legal Graph/tools và nguồn chính thức, không lấy trí nhớ trọng số làm căn cứ. Legal LoRA chỉ là cải tiến tương lai nếu benchmark sau khi tích hợp GraphRAG còn chỉ ra lỗi suy luận/tool-call có hệ thống; adapter phải được đánh giá như một biến độc lập, triển khai bằng alias riêng và không thay/xóa model gốc.

## 5. Phạm vi

**Trong phạm vi Phase 0–6 đã kiểm:** legal-text retrieval và controlled graph
expansion cho 3 domain — **lao động**, **giao thông–hành chính**, **đất đai** —
trên corpus curated và temporal coverage đã khóa. Calculator, bảng phạt,
procedure flow và generalist fallback là kiến trúc mục tiêu, chưa nằm trong
artefact/gate hiện hành. Con số thực tế đọc từ report/manifests, không lấy
estimate cũ trong overview.

**Phase 7 đã kiểm nhưng chưa được promote:** bounded single-turn
EvidencePacket/exact-extract path, không phải agent. **Phase 7.5 R4 đã đạt
technical component gate:** Retrieval/Evidence Subagent dùng lại contract
Phase 6/7, không sinh LegalOpinion hay câu trả lời, đã pass negative, expanded
seen, dev/stability và replacement sealed mới. Bản R4 sửa failure selection
rank hai của bản trước bằng policy tổng quát, có test chống hardcode target.
Chỉ được ghép deterministic Verification; Specialist và mọi agent khác vẫn
bị chặn.

**Ngoài phạm vi:** phủ đầy đủ 158K văn bản với temporal cấp Điều (không khả thi trong khung hackathon — kiến trúc plugin cho phép thêm domain sau); tư vấn pháp lý thay luật sư; hình sự chuyên sâu (chỉ xuất hiện ở mức nhận diện rủi ro và khuyên gặp luật sư); huấn luyện/merge/deploy Legal LoRA trong v1. Chi tiết in/out of scope và acceptance criteria: `requirements.md`.

## 6. Thế nào là thành công

Ba câu hệ thống phải chứng minh được bằng số (định nghĩa metric, test set, protocol đo — toàn bộ ở `eval-benchmark-plan.md`; con số target cũng chốt ở đó, file này không lặp lại):

1. **Trích dẫn có đứng vững không?** — Legal Grounding Accuracy: một claim pháp lý chỉ tính đúng khi điều khoản *tồn tại trong graph*, *đúng vấn đề*, và *thực sự dẫn đến kết luận* (entailment). So sánh trực tiếp với baseline naive vector RAG trên **cùng corpus, cùng LLM, cùng embedding**.
2. **Đúng thời điểm không?** — Temporal Validity: citation đúng phiên bản có hiệu lực tại mốc thời gian của vụ việc, đo trên các case có bẫy thời gian.
3. **Ra kết luận đúng hướng như tòa không?** — đối chiếu end-to-end với bản án đã công bố của TAND (lao động, đất đai) và bảng phạt NĐ 168 (giao thông); đo kèm chất lượng clarification (agent có hỏi đúng fact rẽ nhánh mà tòa đã dựa vào không).

Tầng retrieval thuần đo tự động trên YuITC/Vietnamese-Legal-Doc-Retrieval-Data; tham chiếu bối cảnh benchmark cộng đồng: chuỗi ALQAC (tổ chức hằng năm cùng KSE từ 2021, gồm task Legal Document Retrieval và Legal QA trên luật Việt Nam) — dùng làm nguồn câu hỏi mẫu và điểm neo so sánh phương pháp, không phải mục tiêu thi đấu của dự án này.

## 7. Bản đồ tài liệu

| Cần biết gì | Đọc file nào |
|---|---|
| Vì sao thiết kế như vậy (rationale, epistemic shape, novelty) | `multiagent-legal-vn-architecture-design.md` |
| Dữ liệu, schema graph, pipeline build, deploy | `blueprint-v2-neo4j-bge-m3-legal-vn.md` |
| Nghiên cứu liên quan (cho paper) | `solution-research-graphrag-vietnamese-law-2026-07.md` |
| Phạm vi, user story, acceptance criteria | `requirements.md` |
| Spec code-ready: agent, tool, hook, flow, Case File schema | `agent-orchestration-spec.md` |
| Logic nghiệp vụ: self-grading, xử xung đột, debate | `retrieval-aggregation-rules.md` |
| Đo đạc, benchmark, baseline | `eval-benchmark-plan.md` |
| Phase 7.5 design/result | `phase7_5-retrieval-evidence-subagent-plan.md`, `phase7_5-completion-report.md` |
| Phase 11 question rewrite design/result và kết luận retrieval | `phase11-question-rewrite-plan.md`, `phase11-completion-report.md` |
| Phase 12 Case File context design/result, sealed gate và browser evidence | `phase12-case-file-context-extraction-plan.md`, `phase12-completion-report.md` |
| Phase 13 Intake sufficiency + initial clarification (đã plan, chưa implement) | `phase13-intake-sufficiency-clarification-plan.md` |
| Rủi ro, đạo đức, license dữ liệu | `risk-compliance.md` |
| Timeline, demo script, cấu trúc repo | `roadmap.md` |
| Coding agent bắt đầu từ đâu, quyết định nào cấm đổi | `CLAUDE.md` (root repo) |

---

## Phụ lục A: Nguồn khảo sát bối cảnh cạnh tranh (truy cập 07/2026)

- AI Luật — LuatVietnam: ailuat.luatvietnam.vn (ra mắt phiên bản 1.0 ngày 12/5/2024, theo VnExpress); trang sản phẩm công bố hỗ trợ 37 lĩnh vực, cập nhật văn bản liên tục.
- AI Pháp luật — Cổng Pháp luật quốc gia, Bộ Tư pháp: ai.phapluat.gov.vn (khai trương 31/5/2025 theo moj.gov.vn; hỗ trợ 30+ lĩnh vực).
- Các sản phẩm tra cứu khác: aitracuuluat.vn; trợ lý ảo của thuvienphapluat.vn (dạng GPT tùy biến).
- ALQAC: alqac.github.io — competition thường niên cùng KSE từ 2021; ALQAC 2025 là lần thứ 5, gồm 2 task Legal Document Retrieval và Legal QA trên luật tiếng Việt.

*Lưu ý trung thực: nhận định "hệ hiện có không có X" trong mục 3 dựa trên thông tin các bên công bố công khai tại thời điểm khảo sát — kiến trúc nội bộ của họ không quan sát được. Khi trình bày, dùng cách nói "theo công bố công khai, chưa thấy hệ nào..." thay vì khẳng định tuyệt đối.*

## Phụ lục B: Nguồn số liệu quy mô vấn đề (truy cập 07/2026)

- **[B1]** Bộ Tư pháp, hồ sơ thẩm định chính sách Luật Luật sư (sửa đổi), dẫn theo Quân đội nhân dân (qdnd.vn, 04/2026): 22.098 luật sư đến 31/12/2025; >67% luật sư tập trung tại Hà Nội và TP.HCM; báo cáo các cơ quan tiến hành tố tụng 2007–9/2025: 406.778/5.026.403 vụ án sơ thẩm có luật sư tham gia (8,1%); giai đoạn điều tra 13,81%; phúc thẩm 22,26%.
- **[B2]** Dân trí (dantri.com.vn, 01/2026), số liệu Liên đoàn Luật sư VN đến 30/9/2025: 21.084 luật sư ≈ 1/4.850 dân; đối chiếu Singapore ~1/928, Nhật ~1/2.807, Hoa Kỳ ~1/253. (Các nguồn khác nêu tỷ lệ 1/5.540–1/5.675 tùy mốc thời gian và số dân dùng để chia — khi trình bày, ghi rõ mốc.)
- **[B3]** Báo Pháp luật Việt Nam (baophapluat.vn, 13/6/2025): hơn 28.000 câu hỏi gửi AI Pháp luật sau hơn 10 ngày ra mắt; 83,25% đánh giá tích cực (trên 209 lượt đánh giá — mẫu nhỏ, dẫn kèm cỡ mẫu nếu dùng).
- **[B4]** Cục Phổ biến, giáo dục pháp luật và Trợ giúp pháp lý, Bộ Tư pháp, dẫn theo Báo Chính phủ (baochinhphu.vn, 04/2026): 31/5/2025–1/4/2026 Cổng Pháp luật quốc gia đạt 1.500.800 lượt truy cập, 265.683 câu hỏi được AI Pháp luật trả lời. Mốc trung gian: >1 triệu lượt truy cập, 200.000 câu hỏi sau 5 tháng vận hành thử (Dân trí/VnExpress, 7/11/2025).
- **[B5]** VnExpress (vnexpress.net, 7/11/2025), dẫn lời đơn vị vận hành AI Pháp luật: công cụ còn hạn chế "thiếu khả năng tư duy phản biện, sáng tạo; chưa thể đưa ra lập luận sắc bén hoặc giải quyết tình huống pháp lý phức tạp".

*Quy tắc dùng số liệu khi pitch/viết paper: mỗi con số dẫn kèm nguồn + mốc thời gian; số 8,1% là của giai đoạn 2007–9/2025 (lũy kế), không diễn đạt thành "hiện nay chỉ 8,1%"; số đánh giá hài lòng 83,25% có cỡ mẫu rất nhỏ, tránh dùng làm luận cứ chính.*
