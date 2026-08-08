# AGENT.md
### Bản đồ dự án cho coding agent — đọc file này TRƯỚC KHI đọc bất kỳ doc nào khác

> Dự án: Hệ thống Q&A Pháp luật Việt Nam Multi-Agent GraphRAG ("Văn phòng luật sư ảo" — working title).
> File này là nguồn duy nhất trả lời "đọc gì để biết X" và "khi 2 tài liệu mâu thuẫn thì tin cái nào". Không chứa nội dung kỹ thuật — chỉ trỏ đường.

---

## 0. Trạng thái bộ tài liệu (cập nhật khi có file mới)

| File | Trạng thái |
|---|---|
| `project-overview.md` | ✅ Xong |
| `requirements.md` | ✅ Xong |
| `agent-orchestration-spec.md` | ✅ Xong |
| `retrieval-aggregation-rules.md` | ✅ Xong |
| `eval-benchmark-plan.md` | ✅ Xong |
| `poc/README.md` + `poc/config/` + `poc/review*/` + `poc/gold/` | ✅ Phase 0–6 local `TECHNICAL_PASS` (29/07/2026). Canonical embedding hiện là `BAAI/bge-m3@5617a9f...`, dense 1024-D, effective 512 token; HaLong được giữ làm baseline lịch sử. Phase 6 v1.3 đã migrate đúng một vector index, không reset DB, và giữ `local_exact_vectorized` authoritative + Neo4j controlled expansion; exposed regression 15/15, parity exact 1,0, expansion 15/15. Model-selection sealed mới chạy đúng một lần; sealed Phase 6 cũ không được mở lại. Accuracy pháp lý độc lập chưa được xác nhận; chưa có Q&A/agent/LangGraph |
| `phase15-single-domain-final-answer-composition-plan.md` + `phase15-current-snapshot-compatibility-contract.md` + `phase15-1-round18-experimental-integration-{plan,report}.md` + `phase15-2a-evidence-readiness-diagnostic-{plan,report}.md` + `phase15-2b-temporal-date-adapter-fix-{plan,report}.md` + `poc/src/legal_poc/phase15_*.py` + `intake_graph_phase15.py` | ✅ Phase 15.0 đã nối E2E kỹ thuật `specialist_lao_dong → LegalOpinion → Aggregator pass-through → final Verifier → Communicator`; Phase 15.1 thêm Round-18 opt-in. Phase 15.2a tìm thấy false `TEMPORAL_AMBIGUITY`; Phase 15.2b xác định adapter truyền ISO string vào Neo4j `DATE` API và sửa đúng boundary conversion, không nới gate. Adapter `3/3`, focused `169/169`; live baseline giảm ambiguity 18→0, evidence `VERIFIED`, specialist `ANSWERED`, final `PASS`, Communicator `ANSWER`. Một direct Neo4j total-budget fixture độc lập vẫn fail và được ghi rõ. Chỉ là technical signal, không phải blind/retrieval/legal PASS; freeze/seal cũ không đổi. |
| `blueprint-addendum-dataset-findings.md` | 🔀 **ĐÃ GOM vào `blueprint-v2-neo4j-bge-m3-legal-vn.md`** (09/07/2026; đổi tên 29/07/2026 khi promote BGE-M3) — file riêng đã xóa |
| `audit-checklist-2026-07.md` + `audit-findings-2026-07.md` | ✅ Audit 09/07/2026 — đọc PHẦN 1 (CR-1..CR-6) của findings trước khi build data; các fix CR-1..CR-5 đã áp trực tiếp vào doc |
| `roadmap.md` | ⏳ **CHƯA VIẾT** — không có timeline/demo-script/cây thư mục chính thức nào ngoài các mẩu rải rác ghi ở mục 5 dưới đây |
| `risk-compliance.md` | ⏳ **CHƯA VIẾT** — chưa có gom rủi ro + license + disclaimer tập trung; tạm thời xem `project-overview.md` §2–3 (disclaimer/định vị) và `requirements.md` NFR-3/NFR-4/NFR-7 |

**Nếu bạn (coding agent) đang implement và cần thông tin chỉ có trong 2 file pending trên — DỪNG LẠI, hỏi người dùng, đừng tự suy đoán timeline hay danh mục rủi ro/license.**

## 1. Thứ tự đọc khuyến nghị

1. `project-overview.md` — vấn đề, novelty, kiến trúc tổng thể 1 hình. Đọc trước tiên, luôn luôn.
2. `requirements.md` — phạm vi, user story, MoSCoW (quyết định cái gì bắt buộc/cắt được).
3. `agent-orchestration-spec.md` — nếu việc là code agent/tool/hook/Case File.
4. `retrieval-aggregation-rules.md` — nếu việc đụng logic hợp nhất, xử xung đột, debate, self-grading.
5. `eval-benchmark-plan.md` — nếu việc là viết eval script hoặc cần biết "đúng" nghĩa là gì.
6. 3 file gốc trong `document/` — chỉ khi cần chi tiết KHÔNG có trong 5 file trên (xem bảng §2). Đừng đọc tràn lan — chúng chứa cả phần đã bị supersede (xem §3).

## 2. Source of truth theo chủ đề (đọc đúng 1 chỗ, đừng đoán từ chỗ khác)

| Cần biết gì | Đọc DUY NHẤT ở | KHÔNG lấy từ |
|---|---|---|
| Dataset, schema graph 6 node/9 relation, pipeline build 7 bước, deploy | `blueprint-v2-neo4j-bge-m3-legal-vn.md` (đã gồm kết quả kiểm chứng dataset 07/2026 và canonical embedding hiện hành) | — |
| Cách tái lập và trạng thái thực tế của Phase 0 | `poc/README.md`; số liệu máy sinh ở `build/poc/reports/phase0_report.md` | Không suy từ estimate trong blueprint |
| Contract parser char-span và trạng thái thực tế Phase 1 | `poc/README.md`; `poc/config/hierarchy_rules.yaml`; số liệu máy sinh ở `build/poc/hierarchy/phase1_report.md` | Không coi metric từ gold Codex-assisted là accuracy độc lập |
| Contract relation deterministic và trạng thái thực tế Phase 2 | `poc/README.md`; `poc/config/relation_rules.yaml`; số liệu máy sinh ở `build/poc/relations/phase2_validation_report.md` | Không coi metric từ gold Codex-assisted là accuracy pháp lý độc lập; không materialize temporal/`CHUYEN_TIEP` ở Phase 2 |
| Contract temporal bounded và trạng thái thực tế Phase 3 | `poc/README.md`; `poc/config/temporal_*.yaml`; `poc/config/relation_contexts.yaml`; số liệu máy sinh ở `build/poc/temporal/temporal_metrics.json` và `document/phase3-completion-report.md` | Không suy ngày từ `issue_date`/UTS; ngoài coverage bắt buộc `OUT_OF_COVERAGE`; không gọi `TECHNICAL_PASS` là legal sign-off |
| Contract taxonomy/domain tagging mở rộng được và trạng thái thực tế Phase 4 | `poc/README.md`; `poc/config/domain_taxonomy.yaml`; `poc/config/domain_tagging.yaml`; số liệu máy sinh ở `build/poc/tagging/domain_tagging_metrics.json` và `document/phase4-completion-report.md` | Không hardcode domain trong runtime Python; Qwen chỉ gắn nhãn có kiểm soát, không được xóa inherited/reviewed labels; cross-domain positive hiện `INCONCLUSIVE` |
| Contract embedding/exact local retrieval và trạng thái thực tế Phase 5 | `poc/README.md`; `poc/config/embedding_text_policy.yaml`; `poc/gold/retrieval_queries.yaml`; số liệu máy sinh ở `build/poc/embedding/`, `build/poc/reports/` và `document/phase5-completion-report.md` | Chỉ `PhienBan` có embedding; canonical BGE-M3 dense 1024-D, effective 512/native 8192 token, bare text, không prefix/truncate; `TECHNICAL_PASS` không phải legal sign-off hay Q&A-readiness |
| Contract Neo4j/retrieval/graph expansion và trạng thái thực tế Phase 6 | `poc/README.md`; `document/poc-plan.md` §6 Bước 6; `poc/config/neo4j_import.yaml`; `poc/gold/neo4j_graph_smoke.yaml`; số liệu máy sinh ở `build/poc/retrieval/`, `build/poc/reports/`, `build/poc/neo4j/` và `document/phase6-completion-report.md` | Phase 6 v1.3 hiện `TECHNICAL_PASS`; `idx_phienban` 1024-D đã migrate không reset DB; local exact authoritative, Neo4j exact oracle, ANN shadow. Sealed Phase 6 cũ không chạy lại; 15 query cũ chỉ là exposed regression. Không gọi ANN pass hoặc suy thành Q&A-readiness |
| Case File schema (field, type, quyền ghi) | `agent-orchestration-spec.md` §2 | Bản YAML sketch trong `multiagent-legal-vn-architecture-design.md` — **đã supersede, xem §3** |
| Agent nào làm gì, tool nào, flow LangGraph | `agent-orchestration-spec.md` §3–§5 | — |
| Vì sao thiết kế vậy (rationale, epistemic shape) | `multiagent-legal-vn-architecture-design.md` | — |
| Rule xử xung đột, self-grading, debate, defect note | `retrieval-aggregation-rules.md` | Narrative tương ứng trong multiagent doc — chỉ dùng để hiểu ý tưởng gốc, KHÔNG dùng để code (thiếu căn cứ pháp lý cụ thể, đã formal hóa lại) |
| Con số target, metric, test set, baseline | `eval-benchmark-plan.md` | Mọi con số trong `project-overview.md`/`requirements.md` chỉ là mô tả định tính, không phải target |
| Runtime LLM baseline, backend config, chính sách LoRA | `agent-orchestration-spec.md` §1; cách so sánh model ở `eval-benchmark-plan.md` §5 | Tên model cũ/rời rạc trong các file reference |
| Phạm vi, in/out scope, acceptance criteria | `requirements.md` | — |
| License, rủi ro, disclaimer | ⏳ chờ `risk-compliance.md` | Tạm dùng `requirements.md` NFR-3/4/7 |
| Timeline, demo script, cây thư mục repo | ⏳ chờ `roadmap.md` | — |

## 3. Superseded decisions — quyết định cũ đã bị thay, đừng dùng lại

| # | Quyết định cũ | Nằm ở đâu | Bị thay bởi | Vì sao |
|---|---|---|---|---|
| 1 | Stack có Qdrant/pgvector riêng cho vector search | `multiagent-legal-vn-architecture-design.md` §5 (bản trước khi chốt) | Không thêm vector database/service riêng trong PoC; graph store vẫn là Neo4j, còn retrieval authoritative dùng artefact embedding local đã hash-lock từ Phase 5 | Qdrant là ý tưởng của giai đoạn trước và chưa cần thiết ở quy mô PoC hiện tại |
| 2 | Case File dạng sketch YAML | `multiagent-legal-vn-architecture-design.md` | `agent-orchestration-spec.md` §2 — Pydantic v2, đầy đủ field/type/reducer | Sketch chỉ minh họa ý tưởng, không đủ để code |
| 3 | "structure_json của tmquan/vbpl-vn đã parse sẵn hierarchy Chương/Điều/Khoản, khỏi cần regex" | Một review ngoài luồng (không phải trong 3 file gốc) từng đề xuất | Blueprint Bước 1 — **bác bỏ**, structure_json là generic section/paragraph, KHÔNG phải hierarchy pháp lý; regex Bước 1 của blueprint vẫn bắt buộc | Đối chiếu trực tiếp dataset card + sample thật: median 1 paragraph/văn bản |
| 4 | Lấy Văn bản hợp nhất (VBHN) thủ công từ vbpl.vn | `blueprint-v2...md` mục Dataset #3 (bản trước khi gom) | Blueprint §1 Dataset #3 — filter thẳng 1.792 văn bản `doc_type=van_ban_hop_nhat` có sẵn trong dataset | Dataset đã có, đỡ crawl tay |
| 5 | "structure_json làm cross-check cho parser hierarchy" | `blueprint-v2...md` Bước 1 (câu mô tả cũ) | Blueprint Bước 1 — cross-check đúng phải dùng `extracted_json` ARTICLE entities + `num_sentences`, không phải structure_json | Xem #3 |
| 6 | Lex specialis xếp ngang hàng thứ bậc văn bản + temporal precedence, áp dụng tự do | `multiagent-legal-vn-architecture-design.md` §3-④ | `retrieval-aggregation-rules.md` §2.2 (bước B2) — chỉ áp khi cặp (chung, riêng) nằm trong `config.lex_specialis_pairs` kèm citation điều luật cho phép | Lex specialis không phải nguyên tắc chung được codify trong Điều 58 Luật 64/2025 — chỉ tồn tại rải rác ở luật chuyên ngành, không được hard-code như luật phổ quát |
| 7 | Case 2 (multiagent doc §4) có chiều sâu xử lý hình sự như 1 domain đầy đủ | `multiagent-legal-vn-architecture-design.md` §4 | `requirements.md` §3 (out of scope) + `agent-orchestration-spec.md` §4.6 — không có specialist hình sự riêng, route qua `generalist` + `pre_response` hook cấm khẳng định tuyệt đối, buộc redirect luật sư | Scope chốt chỉ 3 domain sâu; hình sự chỉ ở mức nhận diện rủi ro |
| 8 | Căn cứ pháp lý nguyên tắc áp dụng văn bản = Điều 156 Luật Ban hành VBQPPL 2015 | (kiến thức nền phổ biến trước khi verify) | `retrieval-aggregation-rules.md` — **Điều 58 Luật 64/2025/QH15** (hiệu lực 01/4/2025) | Luật 2015 đã hết hiệu lực; nội dung điều tương ứng cũng đổi số và một phần nội dung (bỏ quy tắc hồi tố có lợi khỏi luật chung) |
| 9 | "Luật 2025 bỏ thẩm quyền VBQPPL cấp xã, rank map dừng ở cấp tỉnh" | `retrieval-aggregation-rules.md` §2.1 (bản trước audit 07/2026) | **Luật 87/2025/QH15** (hiệu lực 01/7/2025) khôi phục cấp xã + thêm QĐ Chủ tịch UBND tỉnh, bỏ cấp huyện — §2.1 đã cập nhật ranks 11–13 | `audit-findings-2026-07.md` CR-1: Điều 4 bị sửa sau khi doc được viết |
| 10 | "NĐ 168/2024 thay thế NĐ 100/2019" (edge `THAY_THE` trọn văn bản) | `blueprint-v2...md` Bước 0 (bản trước audit) | Blueprint đã cập nhật: tác động **MỘT PHẦN** (chỉ đường bộ) → bắt buộc model bằng `SUA_DOI`/`BAI_BO` tới Điều/Khoản/Điểm đích, có `pham_vi`; không dùng `THAY_THE` một phần | `audit-findings-2026-07.md` CR-3: NĐ 100 còn hiệu lực phần ngoài đường bộ |
| 11 | Qwen2.5-7B/14B-Instruct là LLM local mặc định | `blueprint-v2...md` bảng Models trước 2026-07-27 | **`qwen3:8b` qua Ollama, không adapter** là baseline local v1 | Model này đã có trên máy dev, hỗ trợ tools/thinking; cần đo baseline GraphRAG trước khi cân nhắc model adaptation |
| 12 | Neo4j 5.26 ANN `db.index.vector.queryNodes()` là retrieval authoritative và ANN-vs-exact là gate bắt buộc để qua Phase 6 | `document/poc-plan.md` v1.1 và implementation Phase 6 ban đầu | Phase 6 v1.2 ngày 28/07/2026: `local_exact_vectorized` là authoritative, `neo4j_exact` là conformance oracle, `neo4j_ann` chỉ shadow diagnostic; Neo4j chịu trách nhiệm graph expansion | Dev diagnostic cho thấy phải over-fetch tới 8.000/10.350 vector mới đạt parity 1,0. Remediation đã implement/test, dev 9/9, sealed chạy đúng một lần và tổng 15/15 với parity 1,0; ANN v1.1 fail vẫn là bằng chứng lịch sử, không được gọi là ANN pass |
| 13 | HaLong 768-D là canonical embedding cố định | Phase 5/v1.2 ngày 28/07/2026 và các đoạn lịch sử trong blueprint/poc-plan | Phase 5/6 v1.3 ngày 29/07/2026 dùng `BAAI/bge-m3@5617a9f61b028005a4858fdac845db406aefb181`, dense 1024-D, effective 512/native 8192, bare text/no prefix | Bộ so sánh Codex-assisted mới, đóng băng trước scoring, cho BGE-M3 thắng top-1 dev 13/18 so với 9/18 và sealed 11/12 so với 9/12, không giảm top-5 hay dated accuracy. HaLong config/report được giữ làm baseline lịch sử |

**Quy tắc chung khi gặp mâu thuẫn không có trong bảng trên:** tài liệu đặc tả trong `document/` thắng tài liệu tham khảo/lịch sử trong cùng thư mục; tài liệu có phạm vi hẹp hơn/mới hơn thắng (vd `agent-orchestration-spec.md` thắng phần rationale liên quan trong `project-overview.md`). Nghi ngờ mâu thuẫn mới phát sinh → hỏi người dùng, đừng tự chọn.

## 4. Convention bắt buộc (áp dụng toàn bộ codebase, không ngoại lệ)

- **Ngôn ngữ định danh:** tên node/relation/field/tool/config **tiếng Việt KHÔNG dấu**, snake_case (`SUA_DOI`, `hieu_luc_tu`, `benefit_calculator`).
- **Ngôn ngữ nội dung:** text pháp lý, câu hỏi/trả lời user **tiếng Việt CÓ dấu nguyên văn** — bắt buộc, để Verifier string-match được (quote exactness).
- **Ngày tháng, số liệu kỹ thuật:** ISO `YYYY-MM-DD`, không dùng định dạng khác trong code/data.
- **Citation format chuẩn:** `Điều <số>[ Khoản <số>][ Điểm <chữ>] <tên văn bản chuẩn>` — xem `agent-orchestration-spec.md` §2.2. Mọi nơi sinh citation (specialist, aggregator) phải theo đúng format này, không tự do diễn đạt.
- **Metadata dataset:** đọc từ cột top-level của parquet `tmquan/vbpl-vn`, KHÔNG đọc từ `structure_json.meta` (đã xác nhận không đáng tin — blueprint §1).

## 5. Quyết định cấm tự đổi (thay đổi phải hỏi người dùng trước, không tự quyết trong lúc code)

- Graph database: **Neo4j-only**, không thêm vector database/service riêng.
  Retrieval authoritative của remediation Phase 6 là exact local trên artefact
  Phase 5 đã hash-lock; Neo4j exact chỉ làm oracle và Neo4j ANN chỉ làm shadow
  diagnostic. Đây là runtime Phase 6 v1.2 đã implement/test và hash-lock.
- Embedding: canonical
  `BAAI/bge-m3@5617a9f61b028005a4858fdac845db406aefb181`,
  dense **1024-dim**, native 8192 nhưng policy Phase 5/6 hiện dùng effective
  max 512 token gồm special tokens để giữ so sánh/windowing tương thích,
  **KHÔNG prefix** `query:`/`passage:`, `truncate_dim=None`,
  `trust_remote_code=False`. HaLong 768-D chỉ còn là baseline lịch sử ở
  `poc/config/embedding_baseline_halong_2026-07-28.yaml`.
- Orchestration: **LangGraph** (1.x — `interrupt()`/`Command`/`Send`), giao tiếp giữa agent CHỈ qua Case File (blackboard), không gọi trực tiếp agent-to-agent.
- LLM local baseline v1: **Ollama `qwen3:8b`, không LoRA/adapter**. Luật hiện hành phải đến từ GraphRAG/tools và nguồn chính thức, không dựa vào trí nhớ trọng số.
- LoRA/QLoRA: **future improvement, không thuộc PoC dữ liệu hoặc điều kiện để v1 chạy**. Chỉ mở thí nghiệm sau khi đã đóng băng test set và đo `qwen3:8b + GraphRAG + tools`; nếu được duyệt phải tạo alias riêng (dự kiến `qwen3-legal-vn:8b`), giữ nguyên model gốc và qua promotion gate của `eval-benchmark-plan.md` §5.
- DeepSeek (hoặc API model khác): **cho phép dùng làm backend so sánh/chẩn đoán**
  cho các lệnh gọi kiểu classifier (chọn checklist, trích fact có căn cứ, ánh
  xạ câu trả lời...) qua `poc/src/legal_poc/llm_backend.py`, bật bằng biến môi
  trường `LLM_BACKEND=deepseek` — xem
  `document/llm-backend-deepseek-experiment-plan.md`. Mục đích DUY NHẤT là trả
  lời câu hỏi "nếu đổi sang model khác thì kết quả có tốt hơn không" khi nghi
  ngờ một lỗi là do giới hạn của `qwen3:8b`, KHÔNG phải để chọn backend cho
  production. Ràng buộc cứng: không bao giờ dùng cho `apply_conclude` (sinh
  lập luận pháp lý); không bao giờ tạo hoặc thay thế báo cáo sealed/freeze
  chính thức (DeepSeek không pin `generator_digest`/seed nên không đảm bảo tái
  lập — gate 3x fresh-stability không có nghĩa với backend này); mọi phát
  hiện lỗi qua so sánh DeepSeek vẫn phải được vá ở tầng CODE cho cả hai
  backend (không dựa vào "model kia có vẻ cẩn thận hơn" để bỏ qua validate).
  Nếu `qwen3:8b` đã đạt các gate của phase hiện hành thì KHÔNG cần theo đuổi
  DeepSeek thêm; muốn promote DeepSeek thành baseline chính thức phải qua
  đúng promotion gate của `eval-benchmark-plan.md` §5 và người dùng duyệt
  tường minh, không tự chuyển giữa lúc code.
- Scope PoC hiện hành: taxonomy đang có 3 domain sâu (`lao_dong`, `giao_thong`, `dat_dai`) + 1 generalist fallback; thêm domain mới là thay đổi scope phải sửa taxonomy/filter/gold và hỏi người dùng, nhưng runtime Python không được hardcode đúng ba domain. Không tự đào sâu hình sự.
- Trạng thái PoC hiện hành: Phase 6 v1.3 là `TECHNICAL_PASS` với
  `local_exact_vectorized → Neo4j controlled expansion`; expansion dùng seed
  authoritative thật; migration BGE-M3 đạt exposed regression 15/15,
  expansion 15/15, graph fixture 7/7 và temporal 20/20. Bộ sealed mới dùng
  chọn model đã chạy đúng một lần; sealed Phase 6 cũ không chạy lại.
  `neo4j_ann` vẫn chỉ là shadow diagnostic và không được gọi là ANN pass.
  Phase 15 đã build/test một Q&A LangGraph E2E single-domain, nối debug UI,
  và chạy direct live backend qua Neo4j+Ollama bằng non-sealed compatibility
  profile. Phase 15.1 thêm Round 18 opt-in; Phase 15.2b sửa adapter ngày
  Neo4j `DATE` và live baseline đã đi tới `EVIDENCE_READY → VERIFIED →
  ANSWERED → ANSWER`. UI runtime hiện chạy được bằng môi trường GPU có
  Streamlit/PyTorch hoặc môi trường `.venv` tạo theo root `README.md`.
  Chưa có human legal evaluation. Phase 6 pass hoặc Phase 15 composition pass
  không tự động cho phép claim current-law accuracy, production readiness hay
  legal sign-off.
- 9 relation cố định: `THUOC, CO_PHIEN_BAN, SUA_DOI, BAI_BO, THAY_THE, HUONG_DAN, DAN_CHIEU, CHUYEN_TIEP, DINH_NGHIA`.
- Rank map thứ bậc văn bản (`retrieval-aggregation-rules.md` §2.1) neo theo Điều 4 Luật 64/2025 **đã sửa đổi bởi Luật 87/2025/QH15, hiệu lực 01/7/2025** (thêm QĐ Chủ tịch UBND tỉnh, NQ HĐND xã, QĐ UBND xã; bỏ cấp huyện) — sửa map này phải kèm căn cứ pháp lý, không sửa theo cảm tính.
- V1 không tài khoản, không lưu dữ liệu sau phiên (episodic memory là v2 — `requirements.md` §3).
- Format 5-section của Communicator (Kết luận → Vì sao → Nên làm gì → Giả định & giới hạn → Disclaimer) — đây đồng thời là ranh giới tách claim của eval script; đổi tên/thứ tự section phải sửa kèm `eval-benchmark-plan.md` §3.1.

## 6. Cấu trúc repo (chi tiết đầy đủ sẽ ở `roadmap.md` khi viết xong — đây là bản tối thiểu để bắt đầu)

```
README.md     — hướng dẫn clone/setup/run UI hiện tại
AGENT.md      — file này, source-of-truth cho coding agent
CLAUDE.md     — compatibility handoff; đọc AGENT.md trước
document/     — proposal/spec/report/research journal/phase contracts
poc/
  src/legal_poc/ — runtime PoC, agents, retrieval adapters, verifier
  scripts/       — build/validation/experiment/UI scripts
  config/        — rules, manifests, runtime profiles
  locks/         — dependency locks theo phase/runtime
tests/        — focused regression/composition tests
data/         — local generated/private data; gitignored. `labor_formulas.json` ĐÃ có (2 công thức: trợ
                cấp thôi việc/mất việc làm). review_status đã đổi thành
                "approved" ngày 2026-08-01 nhưng ĐÂY LÀ QUYẾT ĐỊNH CỦA CHỦ
                DỰ ÁN CHO MỤC ĐÍCH DEMO/THỬ NGHIỆM KỸ THUẬT, KHÔNG PHẢI xác
                nhận của luật sư/người có chuyên môn pháp lý (xem field
                reviewed_by trong chính file này) — poc/src/legal_poc/
                benefit_calculator.py giờ trả về số thật (status="OK",
                ket_qua) khi đủ fact, nhưng số đó CHƯA qua kiểm định pháp
                lý độc lập. Phase 7.9 đã nối calculator này vào
                specialist_lao_dong thật (opt-in qua
                SpecialistRuntime(numeric_calculator_enabled=True) +
                DomainChecklistConfig.numeric_formula_routes,
                poc/config/phase7_9_numeric_calculator_lao_dong.yaml).
                Phase 10 đóng nốt nhánh vu_viec (intake_graph_phase10.py +
                narrative_fact_extractor.py): trích fact thô từ narrative
                tự do, code thuần suy ra so_nam_lam_viec_tro_cap, nối vào
                đúng subgraph specialist_call → intake_clarify không đổi.
                Phase 11 (intake_graph_phase11.py + question_rewriter.py)
                thêm node rewrite_question tách narrative_raw/question_of_
                user (agent-orchestration-spec.md §2) và đã bật
                numeric_calculator_enabled=True + graph mới nhất trong
                poc/scripts/debug_ui.py — caller debug thật đầu tiên dùng
                calculator; giả thuyết "viết lại giúp retrieval" vẫn CHƯA
                kết luận được (xem document/phase11-completion-report.md
                §3), và smoke test trình duyệt của debug_ui.py bị hoãn
                theo quyết định của người dùng, chưa xác nhận trực quan
                Phase 15.0 (phase15_models.py + phase15_runtime.py +
                intake_graph_phase15.py) nối verified evidence của đúng
                specialist execution qua Aggregator pass-through, final
                structural Verifier và Communicator 5 phần; debug_ui.py đã
                chuyển sang graph này. Phase 15.1 thêm Round 18 opt-in và
                Phase 15.2b đã đạt live technical answer path. Disclaimer vẫn
                là placeholder POC vì risk-compliance.md chưa tồn tại.
build/        — generated reports/artefacts; gitignored
```

## 7. Việc đầu tiên coding agent nên làm khi bắt đầu implement

1. Đọc §0 bảng trên — xác nhận `roadmap.md`/`risk-compliance.md` đã có chưa (nếu người dùng đã bổ sung mà bảng này chưa cập nhật, ưu tiên file thật trong repo).
2. Đọc theo thứ tự §1 tương ứng với việc đang làm.
3. Nếu phát hiện mâu thuẫn KHÔNG nằm trong bảng §3 — dừng, hỏi người dùng, không tự chọn 1 bên.
4. Không code phần nào phụ thuộc `risk-compliance.md` (disclaimer text chính thức, danh mục license cụ thể) trước khi file đó tồn tại — dùng placeholder rõ ràng đánh dấu `# TODO: risk-compliance.md chưa viết`.
