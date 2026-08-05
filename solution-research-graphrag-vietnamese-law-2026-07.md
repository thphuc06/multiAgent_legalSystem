# Solution Research: GraphRAG cho Hệ thống Q&A Pháp luật Việt Nam

**Problem:** Xây hệ thống tra cứu & tư vấn luật VN với citation chính xác đến Điều/Khoản/Điểm, xử lý được quan hệ văn bản (sửa đổi, bãi bỏ, hướng dẫn), kiến trúc subagent + agent-based retrieval có khả năng hỏi làm rõ (clarification hook).
**Research Date:** 2026-07-02
**Sources Scanned:** ~15 papers, 5 OSS repos, 4 blog/benchmark posts

> **Ghi chú quyết định triển khai 2026-07-27:** đây là tài liệu research, không phải source of truth cho model runtime. V1 dùng Ollama `qwen3:8b` không adapter + GraphRAG/tools. Legal LoRA/QLoRA chỉ là future experiment sau baseline; các chỗ “fine-tune” bên dưới đang nói về embedding hoặc một phương pháp nghiên cứu như Self-RAG, không phải yêu cầu phải fine-tune LLM sinh câu trả lời của dự án.
>
> **Cập nhật triển khai 2026-07-29:** canonical embedding Phase 5/6 là
> `BAAI/bge-m3@5617a9f61b028005a4858fdac845db406aefb181`, dense
> 1024-D, native 8192/effective 512 token, bare text/no prefix. HaLong bên dưới
> là quan sát benchmark và baseline lịch sử, không phải runtime default. Kết
> quả hiện mới là Codex-assisted `TECHNICAL_PASS` cho retrieval/graph
> expansion; chưa có Q&A/agent hay legal sign-off độc lập.

---

## Phần 0 — GraphRAG là gì (nền tảng khái niệm)

### RAG thường vs GraphRAG

**RAG thường (vector RAG):** chunk văn bản → embedding → vector DB → khi có query, tìm top-k chunk giống nhất về ngữ nghĩa → nhét vào context cho LLM trả lời.

Điểm chết của vector RAG với văn bản luật:
1. **Mù cấu trúc (mereological blindness):** Luật có hierarchy chặt (Văn bản → Chương → Mục → Điều → Khoản → Điểm). Chunk cắt phẳng làm mất ngữ cảnh — Khoản 2 Điều 5 vô nghĩa nếu không biết Điều 5 nói về gì, thuộc luật nào.
2. **Mù thời gian (diachronic blindness):** Luật liên tục bị sửa đổi/bãi bỏ. Vector search không biết chunk nào còn hiệu lực tại thời điểm hỏi → trả lời "lỗi thời" (anachronistic).
3. **Mù quan hệ:** Nghị định hướng dẫn Luật, Thông tư hướng dẫn Nghị định, Điều X dẫn chiếu Điều Y. Vector similarity không đi theo được các cạnh quan hệ này (multi-hop).

**GraphRAG:** thay vì (hoặc bên cạnh) vector index, xây một **knowledge graph** — node là entity (điều luật, khái niệm pháp lý, văn bản, cơ quan ban hành...), cạnh là quan hệ (thuộc_về, sửa_đổi, bãi_bỏ, hướng_dẫn, dẫn_chiếu...). Retrieval trở thành **graph traversal + vector search kết hợp**: tìm entry point bằng embedding, rồi "đi bộ" trên graph để lấy đúng cụm kiến thức liên quan.

### Pipeline GraphRAG chuẩn (theo Microsoft GraphRAG, paper gốc 2404.16130)

```
INDEXING (offline)
1. Chunk documents
2. LLM extract entities + relations từ mỗi chunk
3. Build graph, merge entities trùng
4. Community detection (Leiden) → gom cụm node
5. LLM viết community summary cho từng cụm

QUERY (online)
- Local search: query → entity matching → lấy subgraph lân cận + chunks gốc
- Global search: query → duyệt community summaries (map-reduce) → tổng hợp
```

**Điểm cần hiểu sâu:** GraphRAG kiểu Microsoft dùng LLM để tự extract entity từ văn bản tự do → tốn tiền, và với luật thì **thừa**: luật ĐÃ CÓ cấu trúc sẵn (số điều, số khoản, cụm "sửa đổi, bổ sung một số điều của..."). Với văn bản luật, phần lớn graph có thể xây **deterministic bằng parser/regex**, chỉ dùng LLM cho phần quan hệ ngữ nghĩa khó (khái niệm pháp lý, chủ đề). Đây là insight quan trọng nhất khi áp GraphRAG vào luật — và là chỗ hầu hết hệ thống VN hiện tại làm chưa tới.

---

## TL;DR — Top 3 thứ nên build dựa trên

1. **Ontology-driven Temporal Legal Graph (SAT-Graph RAG, arXiv 2505.00039)** — framework hoàn chỉnh nhất về modeling luật: hierarchy + versioning theo thời gian + Action node cho sự kiện sửa đổi/bãi bỏ. Đây chính là lời giải cho ưu tiên "xử lý quan hệ văn bản" của bạn, và gần như chưa ai áp cho luật VN → white space rõ ràng.
2. **LightRAG (HKUDS, EMNLP 2025)** — OSS đáng dùng nhất để thực nghiệm nhanh: dual-level retrieval (entity-level + theme-level), rẻ, hỗ trợ incremental update (quan trọng vì luật VN ra văn bản mới liên tục), đã benchmark tốt trên legal domain.
3. **Combo "Hội đồng luật sư ảo"** (Frankenstein #2 bên dưới) — kiến trúc subagent theo lĩnh vực luật + clarification agent + verifier agent, khớp chính xác ý tưởng bạn mô tả, có nền tảng nghiên cứu chống lưng (LegalGraphRAG, Domain-Partitioned RAG, mRAG).

---

## Approach Landscape

### Cluster 1: GraphRAG Frameworks nền tảng

Nhóm này trả lời câu hỏi: *dùng engine graph-RAG nào làm nền?* Các framework khác nhau ở cách xây graph và cách retrieve. Consensus 2024–2026: <cite index="37-1">không có kiến trúc nào thắng mọi kịch bản — giá trị của Graph RAG tăng theo độ phức tạp của query</cite>, nên chọn theo query distribution của bạn.

| Approach | Core Idea | Proven On | Kết quả đáng chú ý | Độ khả thi | OSS |
|---|---|---|---|---|---|
| MS GraphRAG | Entity graph + Leiden communities + summary, local/global search | Enterprise QFS | <cite index="37-1">~86% accuracy vs 32% baseline RAG trên enterprise benchmark</cite> | 🟡 nặng, đắt indexing | github.com/microsoft/graphrag |
| **LightRAG** | <cite index="39-1">Dual-layer: KG + vector embeddings, nhẹ, incremental update rẻ</cite> | <cite index="39-1">Agriculture, CS, legal, mixed domains — thắng NaiveRAG, HyDE, GraphRAG</cite> | Nhanh, chi phí thấp, chạy tốt cả với LLM 30B open-source | 🟢 | github.com/HKUDS/LightRAG |
| HippoRAG / HippoRAG2 | <cite index="41-1">KG offline + Personalized PageRank tìm subgraph liên quan cho multi-hop</cite> | Multi-hop QA (MuSiQue, HotpotQA) | <cite index="37-1">Multi-hop rẻ hơn 10–30x</cite> | 🟢 | github.com/OSU-NLP-Group/HippoRAG |
| PathRAG | <cite index="37-1">Flow-based pruning trên đường đi quan hệ, cắt 44% context mà giữ accuracy</cite> | Multi-hop benchmarks | Tốt khi context window là bottleneck | 🟡 | có repo (arXiv 2502.14902) |
| nano-graphrag | <cite index="36-1">Bản GraphRAG tối giản, dễ hack, dễ thay từng component</cite> | Community de-facto để học/sửa | Lý tưởng cho giai đoạn research của bạn | 🟢 | github.com/gusye1234/nano-graphrag |
| Youtu-GraphRAG | <cite index="38-1">Agentic GraphRAG: tích hợp graph construction, tổ chức cấu trúc, và iterative retrieval cho complex reasoning</cite> | GraphRAG-Bench | Hướng "agent điều khiển graph" — đúng gu bạn | 🟡 | có repo (arXiv 2508.19855) |

**Khuyến nghị cho giai đoạn research:** đọc code nano-graphrag để hiểu ruột (~1 file chính), thực nghiệm bằng LightRAG, đọc paper HippoRAG để hiểu trick PageRank — 3 cái này cho bạn 80% mental model của cả field.

### Cluster 2: Legal-specific Graph Modeling (quan trọng nhất với bạn)

Vấn đề cluster này giải: graph "generic" (entity–relation tự do) không đủ cho luật; cần **ontology pháp lý** với hierarchy, versioning, và causal event.

| Approach | Core Idea | Proven On | Điểm hay | Độ khả thi | OSS |
|---|---|---|---|---|---|
| **SAT-Graph RAG** (2505.00039) | <cite index="16-1">Ontology-driven graph phân biệt "Work" trừu tượng vs "Expression" theo phiên bản; model tường minh cấu trúc và tiến hóa theo thời gian của luật</cite>. <cite index="46-1">Action node cho mỗi thay đổi: amendment nối văn bản nguồn, phiên bản cũ bị terminate, phiên bản mới được tạo</cite> | <cite index="49-1">Hiến pháp Brazil 1988 với hơn 100 lần sửa đổi — stress test cho temporal modeling</cite> | Giải đúng bài "văn bản nào còn hiệu lực tại ngày X" một cách deterministic | 🔴 để làm full, 🟡 nếu chỉ lấy ý tưởng Action node | Paper only, nhưng có paper kèm về API cho agent (2510.06002) |
| Deterministic Legal Agents API (2510.06002) | <cite index="51-1">API primitive chuẩn hóa cho agent reasoning trên temporal KG: amendment có cả terminates_version_id và creates_version_id, repeal thuần chỉ có terminates</cite> | Cùng nhóm SAT-Graph | Blueprint cho tool-set của retrieval agent của bạn | 🟡 | Paper |
| **LegalGraphRAG** (2605.28120) | <cite index="10-1">Graph phân tầng Ontology–Fact–Rule + hệ multi-agent làm retrieval, validation, synthesis với evidence chain kiểm chứng được</cite> | <cite index="10-1">Luật hình sự TQ (CAIL, CMDL), thắng các baseline GraphRAG và legal LLM</cite> | Chứng minh multi-agent + hierarchical graph > flat graph cho luật; <cite index="14-1">chỉ ra flat graph không xử lý được tài liệu hỗn tạp và retrieve-then-generate không kiểm chứng dễ sai</cite> | 🟡 | Paper (mới, check repo) |
| Domain-Partitioned Hybrid RAG (2602.23371) | <cite index="11-1">KG Neo4j + các module RAG chia theo domain + agentic orchestrator, multi-hop qua precedent, statute, IPC section</cite> | Luật Ấn Độ | Đây chính là kiến trúc "mỗi subagent một knowledge partition" bạn muốn — đã có precedent | 🟢 concept | Paper |
| KG legislative monitoring (2409.13252) | <cite index="12-1">KG phân biệt loại reference trong luật; GraphRAG tìm điều/luật làm nền tảng pháp lý cho dự thảo mới</cite> | Hệ thống lập pháp Ý | Use case mở rộng: hỗ trợ soạn thảo | 🟡 | Paper |

### Cluster 3: Việt Nam đã làm gì (baseline để bạn "nâng cấp")

| Approach | Core Idea | Kết quả | Gap để bạn khai thác |
|---|---|---|---|
| **VN KG+RAG framework** (DST 2026) | <cite index="19-1">KG document-aware giữ hierarchy Document→Chapter→Section→Article→Clause→Point + quan hệ ngữ nghĩa và cross-reference; hybrid ranking cân bằng semantic similarity và graph-derived confidence; prompt ràng buộc để sinh citation tường minh</cite> | <cite index="19-1">85.7% answer accuracy trên 3 lĩnh vực (GD điện tử, Đất đai, Lao động), vs BM25 62.3%</cite> | **Chưa có temporal versioning** — không xử lý sửa đổi/bãi bỏ theo thời gian. Chưa agentic. Chỉ 3 domain. |
| VN Legal IR (arXiv 2409.13699) | <cite index="20-1">Cải tiến RRF bằng normalize thứ hạng để trộn keyword + vector search; re-rank bằng Active Retrieval</cite> | Cải thiện ordering tài liệu cho LLM | Vẫn là vector RAG thuần, không graph |
| Graph RAG cho luật VN (TDTU, Springer) | Áp Graph RAG cho tổng hợp văn bản luật VN | Proof-of-concept | Theo mô hình MS GraphRAG generic, chưa ontology pháp lý VN |
| Benchmark luật VN (2512.14554) | <cite index="23-1">Tài nguyên hiện có rời rạc, thiên retrieval/extraction, ít đánh giá generative reasoning, multi-step inference, hay legislative amendment tracking</cite> | — | **Amendment tracking là lỗ hổng được chính benchmark paper nêu tên** → hướng novelty rất mạnh |
| Embeddings tiếng Việt | <cite index="63-1">VN-MTEB từng ghi nhận HaLong dẫn đầu nhóm APE (61.6 avg)</cite>; <cite index="71-1">vietnamese-bi-encoder dùng dữ liệu retrieval tiếng Việt và cần word-segment trước</cite>. Với corpus PoC hiện tại, so sánh frozen Codex-assisted riêng cho thấy BGE-M3 tốt hơn HaLong ở top-1 mà không giảm top-5/dated accuracy. | BGE-M3 dense 1024-D được promote; HaLong giữ làm baseline lịch sử | <cite index="70-1">Synthetic query/hard-negative vẫn là hướng nghiên cứu tương lai</cite>; không suy benchmark tổng quát từ gold PoC nhỏ. |

Cộng đồng benchmark: VLSP legal tasks, ALQAC, Zalo Legal 2021 — nguồn data + đối chứng cho thí nghiệm của bạn.

### Cluster 4: Agent-based Retrieval & Clarification

Vấn đề cluster này giải: pipeline tĩnh không quyết định được *khi nào, cái gì, bằng cách nào* để retrieve; và không xử lý được input mơ hồ.

| Approach | Core Idea | Ghi chú | Độ khả thi |
|---|---|---|---|
| Agentic RAG taxonomy (2501.09136) | <cite index="26-1">RAG pipeline gắn autonomous agents làm reflection, planning, tool use, multi-agent coordination</cite> | Đọc đầu tiên để có bản đồ khái niệm; <cite index="34-1">repo kèm agentic workflow patterns</cite> | 🟢 (survey) |
| mRAG (SIGIR LiveRAG 2025) | <cite index="29-1">Multi-agent: agent chuyên biệt cho planning, searching, reasoning, coordination; self-training với reward-guided trajectory sampling</cite> | <cite index="29-1">Single agent ôm nhiều task bị quá tải context — lý do chia agent</cite>. Chống lưng lý thuyết cho thiết kế subagent của bạn | 🟡 |
| Reasoning Agentic RAG (2506.10408) | <cite index="33-1">Hai paradigm: predefined reasoning (pipeline module hóa cố định) vs agentic reasoning (model tự quyết khi nào/cái gì/cách nào retrieve theo reasoning trajectory)</cite> | Framework để bạn định vị thiết kế của mình | 🟢 (survey) |
| Search-R1 / Search-o1 | <cite index="32-1">RL hóa quá trình search nhiều vòng; Search-o1 thêm Reason-in-Documents module</cite> | 🔴 cho bạn hiện tại (cần train RL) — nhưng nên biết là hướng SOTA | 🔴 |
| **CRAG (Corrective RAG)** | <cite index="73-1">Đánh giá chất lượng retrieval rồi route 3 nhánh: correct (lọc boilerplate), incorrect (bỏ, tìm nguồn khác), ambiguous (giữ + tìm thêm)</cite> | <cite index="75-1">Legal research là use case điển hình: ground answer vào đúng điều luật, tránh citation sai</cite> | 🟢 |
| Self-RAG | <cite index="76-1">Reflection token để tự quyết khi nào retrieval hữu ích và answer có được context hỗ trợ không</cite> | Cần fine-tune → 🟡; ý tưởng "tự phê" thì lấy được ngay bằng prompting | 🟡 |
| **Clarification loop** | <cite index="54-1">Agent tự quyết dùng retrieval tool hay hỏi lại người dùng (AskHumanTool) dựa trên việc snippet đã đủ trả lời chưa</cite>; <cite index="55-1">quyết định per-field: hỏi hay áp default đã học — tránh hỏi quá nhiều; giá trị default tự tin còn giúp thu hẹp scope retrieval trước khi search</cite> | <cite index="58-1">Cảnh báo từ nghiên cứu Alexa: hỏi làm rõ cho MỌI ambiguity sẽ spam người dùng — cần model quyết định có nên hỏi không</cite>. <cite index="62-1">Một vòng clarification cải thiện trung bình +5.5% F1</cite> | 🟢 |
| Citation faithfulness | <cite index="78-1">Citation correctness chưa đủ — cần faithfulness: model thật sự dựa vào tài liệu cited chứ không phải post-rationalization (trả lời theo prior rồi gắn cite cho hợp)</cite> | Cực kỳ quan trọng cho legal QA — điểm nhiều hệ thống bỏ qua | 🟢 concept |

---

## 💡 Creative Combinations (Frankenstein Section)

### Combo 1: "Temporal Legal Graph VN" — nền móng dữ liệu

```
├── Block A: Ontology SAT-Graph (Work/Expression + Action node)
│            → giải bài sửa đổi/bãi bỏ/hiệu lực theo thời gian
├── Block B: Deterministic parser cho văn bản luật VN
│            → luật VN có format cực chuẩn ("Điều X", "Khoản Y", 
│              "sửa đổi, bổ sung một số điều của...", ngày hiệu lực)
│              → 80% graph xây bằng regex/parser, KHÔNG cần LLM
├── Block C: LightRAG làm lớp semantic (khái niệm pháp lý, chủ đề)
│            đè lên structural graph
├── Glue:   Mỗi node Điều/Khoản có nhiều Temporal Version; 
│           query luôn kèm as_of_date, mặc định = hôm nay
└── Differentiation: hệ VN hiện tại (kể cả paper 85.7%) chưa có 
    temporal layer — trả lời "Điều 5 Luật Đất đai" mà không biết 
    là bản 2013 hay 2024. Bạn giải được câu "quy định này còn 
    hiệu lực không?" một cách deterministic.
```

### Combo 2: "Hội đồng luật sư ảo" — kiến trúc subagent bạn mô tả

```
├── Block A: Intake Agent (clarification hook)
│            → phân loại query: đủ rõ chưa? thiếu facts gì?
│            → policy "hỏi hay không hỏi" (học từ nghiên cứu Alexa:
│              chỉ hỏi khi ambiguity thật sự ảnh hưởng kết quả)
│            → xuất "case brief" có cấu trúc: sự việc, thời điểm,
│              lĩnh vực luật liên quan, câu hỏi pháp lý
├── Block B: Router + Domain Subagents (đất đai, lao động, hình sự,
│            doanh nghiệp, thuế...) — mỗi con:
│            • partition graph riêng (theo Domain-Partitioned RAG)
│            • retrieval hiện hành: BGE-M3 dense local exact lấy Điều seed
│              + Neo4j controlled graph expansion; BM25/hybrid/fine-tune
│              là thí nghiệm tương lai, chưa thuộc Phase 0–6
│            • CRAG-style tự đánh giá evidence trước khi trả về
├── Block C: Aggregation layer
│            → RRF có normalize (theo paper VN 2409.13699) trộn kết
│              quả các subagent, ưu tiên theo thứ bậc văn bản
│              (Luật > Nghị định > Thông tư) và temporal validity
├── Block D: Synthesis + Verifier Agent
│            → soạn trả lời với citation Điều/Khoản/Điểm
│            → verifier chạy entailment check từng claim vs điều
│              khoản được cite (chống post-rationalization)
└── Differentiation: LegalGraphRAG chứng minh multi-agent
    retrieval–validation–synthesis thắng flat pipeline cho luật TQ;
    chưa ai làm cho luật VN + không ai có clarification intake
    có học policy hỏi/không hỏi.
```

### Combo 3: "Amendment-aware Evaluation" — nếu muốn publish

```
├── Block A: Bộ test amendment tracking cho luật VN (benchmark paper
│            2512.14554 nêu đích danh đây là lỗ hổng)
├── Block B: So sánh vector RAG vs LightRAG vs Temporal Graph (Combo 1)
│            trên các câu hỏi có bẫy thời gian ("theo luật hiện hành...",
│            "tại thời điểm 2019 thì...")
└── Why: benchmark + method mới trên low-resource language + legal
    domain = công thức paper khả thi ở VLSP/PACLIC/khu vực.
```

---

## What's Missing / White Space

**Temporal modeling cho luật VN gần như trống.** Các hệ VN hiện có (kể cả framework KG+RAG đạt 85.7%) mô hình hóa hierarchy và cross-reference nhưng không version hóa theo thời gian. Trong khi đó luật VN thay đổi dày đặc (Luật Đất đai 2024 thay 2013, các nghị định sửa đổi chồng lớp), và <cite index="46-1">hệ thống "temporally-naïve" không thể truy xuất deterministic phiên bản luật có hiệu lực tại một ngày cụ thể, dẫn đến trả lời sai kiểu lỗi thời</cite>. Ghép ontology SAT-Graph với đặc thù format chuẩn của văn bản luật VN (cho phép parse deterministic thay vì LLM extraction) là hướng vừa mới vừa khả thi.

**Clarification policy có học là điểm mới thứ hai.** Hầu hết agentic RAG hoặc không hỏi lại, hoặc hỏi bừa. Một intake agent quyết định *khi nào đáng hỏi* (dựa trên việc ambiguity có làm rẽ nhánh kết quả pháp lý không — ví dụ "tôi bị đuổi việc" cần biết loại hợp đồng, thời gian báo trước) là bài toán chưa được giải tốt, đặc biệt trong legal QA tiếng Việt.

**Lưu ý riêng cho tiếng Việt:** embedding cần word-segmentation (PhoBERT-based), thiếu data gán nhãn → synthetic query generation là kỹ thuật bắt buộc phải nắm; và LLM extraction entity tiếng Việt trong domain luật cần prompt + few-shot cẩn thận hơn tiếng Anh.

---

## Lộ trình học đề xuất (giai đoạn research của bạn)

1. **Tuần 1–2:** Đọc MS GraphRAG paper (2404.16130) + chạy nano-graphrag trên 1–2 luật VN nhỏ (vd Luật Giao dịch điện tử). Mục tiêu: hiểu indexing/query pipeline bằng tay.
2. **Tuần 2–3:** Đọc SAT-Graph RAG (2505.00039) — paper quan trọng nhất cho bài của bạn. Vẽ thử ontology cho 1 luật VN + 1 nghị định sửa đổi nó.
3. **Tuần 3–4:** Chạy LightRAG, so sánh với nano-graphrag trên cùng corpus. Đọc HippoRAG để hiểu PageRank trick.
4. **Tuần 4–6:** Đọc Agentic RAG survey (2501.09136) + LegalGraphRAG (2605.28120). Prototype Intake Agent (clarification) đơn giản bằng function calling.
5. **Sau đó:** Build Combo 1 (temporal graph parser cho luật VN) — đây là tài sản độc nhất của hệ thống bạn.

---

## Sources

**Papers — GraphRAG nền tảng**
- From Local to Global: A Graph RAG Approach (MS GraphRAG) — arXiv:2404.16130
- LightRAG: Simple and Fast RAG — arXiv:2410.05779, github.com/HKUDS/LightRAG
- HippoRAG — arXiv:2405.14831; HippoRAG2 — arXiv:2502.14802
- PathRAG — arXiv:2502.14902
- Youtu-GraphRAG — arXiv:2508.19855
- Survey: Graph RAG for Customized LLMs — arXiv:2501.13958
- In-depth Analysis of Graph-based RAG (unified framework) — arXiv:2503.04338
- Do We Still Need GraphRAG? (benchmark cho agentic search) — arXiv:2604.09666

**Papers — Legal**
- SAT-Graph RAG (Ontology-Driven Graph RAG for Legal Norms) — arXiv:2505.00039
- Deterministic Legal Agents: Canonical Primitive API — arXiv:2510.06002
- LegalGraphRAG (Multi-Agent) — arXiv:2605.28120
- Domain-Partitioned Hybrid RAG for Legal Reasoning (India) — arXiv:2602.23371
- Beyond Probabilistic Similarity: Limitations of RAG in Legal Domain — arXiv:2606.09724
- KG + LLM for Legislative Systems — arXiv:2409.13252

**Papers — Việt Nam**
- Integrating KG with RAG for Vietnamese Legal QA — DST Journal V5I1, 2026
- Vietnamese Legal IR in QA System — arXiv:2409.13699
- Applying Graph RAG for Vietnamese Legal Text — Springer, TDTU
- Benchmarking Vietnamese Legal Knowledge of LLMs — arXiv:2512.14554
- Improving VN Legal Retrieval with Synthetic Data — arXiv:2412.00657
- VN-MTEB benchmark — arXiv:2507.21500
- vietnamese-bi-encoder — huggingface.co/bkai-foundation-models/vietnamese-bi-encoder
- BGE-M3 model card/commit — huggingface.co/BAAI/bge-m3,
  huggingface.co/BAAI/bge-m3/commit/5617a9f61b028005a4858fdac845db406aefb181
- BGE-M3 paper — arXiv:2402.03216
- HaLong historical baseline — huggingface.co/contextboxai/halong_embedding

**Papers — Agentic retrieval & verification**
- Agentic RAG Survey — arXiv:2501.09136, github.com/asinghcsu/AgenticRAG-Survey
- mRAG (multi-agent, SIGIR LiveRAG 2025) — arXiv:2506.10844
- Reasoning Agentic RAG Survey — arXiv:2506.10408
- Search-R1 — arXiv:2503.05592
- CRAG (Corrective RAG) — arXiv:2401.15884
- Self-RAG — arXiv:2310.11511
- Correctness is not Faithfulness in RAG Attributions — arXiv:2412.18004
- Deciding Whether to Ask Clarifying Questions (Alexa) — arXiv:2109.12451
- AWS blog: Improve LLM responses in RAG by interacting with the user

**OSS chính:** microsoft/graphrag · HKUDS/LightRAG · gusye1234/nano-graphrag · OSU-NLP-Group/HippoRAG · asinghcsu/AgenticRAG-Survey
