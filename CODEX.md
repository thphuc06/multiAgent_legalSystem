# CLAUDE.md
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
| `blueprint-addendum-dataset-findings.md` | 🔀 **ĐÃ GOM vào `blueprint-v2-neo4j-halong-legal-vn.md`** (09/07/2026) — file riêng đã xóa |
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
6. 3 file gốc (`docs/reference/`) — chỉ khi cần chi tiết KHÔNG có trong 5 file trên (xem bảng §2). Đừng đọc tràn lan — chúng chứa cả phần đã bị supersede (xem §3).

## 2. Source of truth theo chủ đề (đọc đúng 1 chỗ, đừng đoán từ chỗ khác)

| Cần biết gì | Đọc DUY NHẤT ở | KHÔNG lấy từ |
|---|---|---|
| Dataset, schema graph 6 node/9 relation, pipeline build 7 bước, deploy | `blueprint-v2-neo4j-halong-legal-vn.md` (đã gồm kết quả kiểm chứng dataset 07/2026) | — |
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
| 1 | Stack có Qdrant/pgvector riêng cho vector search | `multiagent-legal-vn-architecture-design.md` §5 (bản trước khi chốt) | Neo4j-only, vector index HNSW built-in | Blueprint đã gộp về 1 DB — Qdrant là ý tưởng của giai đoạn trước |
| 2 | Case File dạng sketch YAML | `multiagent-legal-vn-architecture-design.md` | `agent-orchestration-spec.md` §2 — Pydantic v2, đầy đủ field/type/reducer | Sketch chỉ minh họa ý tưởng, không đủ để code |
| 3 | "structure_json của tmquan/vbpl-vn đã parse sẵn hierarchy Chương/Điều/Khoản, khỏi cần regex" | Một review ngoài luồng (không phải trong 3 file gốc) từng đề xuất | Blueprint Bước 1 — **bác bỏ**, structure_json là generic section/paragraph, KHÔNG phải hierarchy pháp lý; regex Bước 1 của blueprint vẫn bắt buộc | Đối chiếu trực tiếp dataset card + sample thật: median 1 paragraph/văn bản |
| 4 | Lấy Văn bản hợp nhất (VBHN) thủ công từ vbpl.vn | `blueprint-v2...md` mục Dataset #3 (bản trước khi gom) | Blueprint §1 Dataset #3 — filter thẳng 1.792 văn bản `doc_type=van_ban_hop_nhat` có sẵn trong dataset | Dataset đã có, đỡ crawl tay |
| 5 | "structure_json làm cross-check cho parser hierarchy" | `blueprint-v2...md` Bước 1 (câu mô tả cũ) | Blueprint Bước 1 — cross-check đúng phải dùng `extracted_json` ARTICLE entities + `num_sentences`, không phải structure_json | Xem #3 |
| 6 | Lex specialis xếp ngang hàng thứ bậc văn bản + temporal precedence, áp dụng tự do | `multiagent-legal-vn-architecture-design.md` §3-④ | `retrieval-aggregation-rules.md` §2.2 (bước B2) — chỉ áp khi cặp (chung, riêng) nằm trong `config.lex_specialis_pairs` kèm citation điều luật cho phép | Lex specialis không phải nguyên tắc chung được codify trong Điều 58 Luật 64/2025 — chỉ tồn tại rải rác ở luật chuyên ngành, không được hard-code như luật phổ quát |
| 7 | Case 2 (multiagent doc §4) có chiều sâu xử lý hình sự như 1 domain đầy đủ | `multiagent-legal-vn-architecture-design.md` §4 | `requirements.md` §3 (out of scope) + `agent-orchestration-spec.md` §4.6 — không có specialist hình sự riêng, route qua `generalist` + `pre_response` hook cấm khẳng định tuyệt đối, buộc redirect luật sư | Scope chốt chỉ 3 domain sâu; hình sự chỉ ở mức nhận diện rủi ro |
| 8 | Căn cứ pháp lý nguyên tắc áp dụng văn bản = Điều 156 Luật Ban hành VBQPPL 2015 | (kiến thức nền phổ biến trước khi verify) | `retrieval-aggregation-rules.md` — **Điều 58 Luật 64/2025/QH15** (hiệu lực 01/4/2025) | Luật 2015 đã hết hiệu lực; nội dung điều tương ứng cũng đổi số và một phần nội dung (bỏ quy tắc hồi tố có lợi khỏi luật chung) |
| 9 | "Luật 2025 bỏ thẩm quyền VBQPPL cấp xã, rank map dừng ở cấp tỉnh" | `retrieval-aggregation-rules.md` §2.1 (bản trước audit 07/2026) | **Luật 87/2025/QH15** (hiệu lực 01/7/2025) khôi phục cấp xã + thêm QĐ Chủ tịch UBND tỉnh, bỏ cấp huyện — §2.1 đã cập nhật ranks 11–13 | `audit-findings-2026-07.md` CR-1: Điều 4 bị sửa sau khi doc được viết |
| 10 | "NĐ 168/2024 thay thế NĐ 100/2019" (edge `THAY_THE` trọn văn bản) | `blueprint-v2...md` Bước 0 (bản trước audit) | Blueprint đã cập nhật: thay thế **MỘT PHẦN** (chỉ đường bộ) → model bằng `SUA_DOI`/`BAI_BO` cấp Điều hoặc property `pham_vi` trên edge | `audit-findings-2026-07.md` CR-3: NĐ 100 còn hiệu lực phần ngoài đường bộ |
| 11 | Qwen2.5-7B/14B-Instruct là LLM local mặc định | `blueprint-v2...md` bảng Models trước 2026-07-27 | **`qwen3:8b` qua Ollama, không adapter** là baseline local v1 | Model này đã có trên máy dev, hỗ trợ tools/thinking; cần đo baseline GraphRAG trước khi cân nhắc model adaptation |

**Quy tắc chung khi gặp mâu thuẫn không có trong bảng trên:** doc trong `docs/spec/` luôn thắng doc trong `docs/reference/`; trong `docs/spec/`, doc có phạm vi hẹp hơn/mới hơn thắng (vd `agent-orchestration-spec.md` thắng phần rationale liên quan trong `project-overview.md`). Nghi ngờ mâu thuẫn mới phát sinh → hỏi người dùng, đừng tự chọn.

## 4. Convention bắt buộc (áp dụng toàn bộ codebase, không ngoại lệ)

- **Ngôn ngữ định danh:** tên node/relation/field/tool/config **tiếng Việt KHÔNG dấu**, snake_case (`SUA_DOI`, `hieu_luc_tu`, `benefit_calculator`).
- **Ngôn ngữ nội dung:** text pháp lý, câu hỏi/trả lời user **tiếng Việt CÓ dấu nguyên văn** — bắt buộc, để Verifier string-match được (quote exactness).
- **Ngày tháng, số liệu kỹ thuật:** ISO `YYYY-MM-DD`, không dùng định dạng khác trong code/data.
- **Citation format chuẩn:** `Điều <số>[ Khoản <số>][ Điểm <chữ>] <tên văn bản chuẩn>` — xem `agent-orchestration-spec.md` §2.2. Mọi nơi sinh citation (specialist, aggregator) phải theo đúng format này, không tự do diễn đạt.
- **Metadata dataset:** đọc từ cột top-level của parquet `tmquan/vbpl-vn`, KHÔNG đọc từ `structure_json.meta` (đã xác nhận không đáng tin — blueprint §1).

## 5. Quyết định cấm tự đổi (thay đổi phải hỏi người dùng trước, không tự quyết trong lúc code)

- Database: **Neo4j-only**, không thêm vector DB riêng.
- Embedding: `hiieu/halong_embedding`, **768-dim**, max 512 token, **KHÔNG prefix** `query:`/`passage:`.
- Orchestration: **LangGraph** (1.x — `interrupt()`/`Command`/`Send`), giao tiếp giữa agent CHỈ qua Case File (blackboard), không gọi trực tiếp agent-to-agent.
- LLM local baseline v1: **Ollama `qwen3:8b`, không LoRA/adapter**. Luật hiện hành phải đến từ GraphRAG/tools và nguồn chính thức, không dựa vào trí nhớ trọng số.
- LoRA/QLoRA: **future improvement, không thuộc PoC dữ liệu hoặc điều kiện để v1 chạy**. Chỉ mở thí nghiệm sau khi đã đóng băng test set và đo `qwen3:8b + GraphRAG + tools`; nếu được duyệt phải tạo alias riêng (dự kiến `qwen3-legal-vn:8b`), giữ nguyên model gốc và qua promotion gate của `eval-benchmark-plan.md` §5.
- Scope: đúng 3 domain sâu (lao_dong, giao_thong, dat_dai) + 1 generalist fallback — không tự thêm domain mới, không tự đào sâu hình sự.
- 9 relation cố định: `THUOC, CO_PHIEN_BAN, SUA_DOI, BAI_BO, THAY_THE, HUONG_DAN, DAN_CHIEU, CHUYEN_TIEP, DINH_NGHIA`.
- Rank map thứ bậc văn bản (`retrieval-aggregation-rules.md` §2.1) neo theo Điều 4 Luật 64/2025 **đã sửa đổi bởi Luật 87/2025/QH15, hiệu lực 01/7/2025** (thêm QĐ Chủ tịch UBND tỉnh, NQ HĐND xã, QĐ UBND xã; bỏ cấp huyện) — sửa map này phải kèm căn cứ pháp lý, không sửa theo cảm tính.
- V1 không tài khoản, không lưu dữ liệu sau phiên (episodic memory là v2 — `requirements.md` §3).
- Format 5-section của Communicator (Kết luận → Vì sao → Nên làm gì → Giả định & giới hạn → Disclaimer) — đây đồng thời là ranh giới tách claim của eval script; đổi tên/thứ tự section phải sửa kèm `eval-benchmark-plan.md` §3.1.

## 6. Cấu trúc repo (chi tiết đầy đủ sẽ ở `roadmap.md` khi viết xong — đây là bản tối thiểu để bắt đầu)

```
docs/
  spec/       — 7 doc mới (project-overview, requirements, agent-orchestration-spec,
                retrieval-aggregation-rules, eval-benchmark-plan, roadmap, risk-compliance)
  reference/  — 3 file gốc (blueprint-v2, multiagent-architecture-design,
                solution-research)
CLAUDE.md     — file này, ở root
config/       — rules.yaml, hierarchy_rank.yaml, sufficiency_checklists.yaml,
                emergency_keywords.yaml, disclaimer.txt (chưa tồn tại — tạo khi code)
data/         — traffic_penalty_table.sqlite, labor_formulas.json,
                land_procedure_flows.json (schema: agent-orchestration-spec.md §7)
eval/         — test set + eval scripts (chi tiết: eval-benchmark-plan.md §9)
```

## 7. Việc đầu tiên coding agent nên làm khi bắt đầu implement

1. Đọc §0 bảng trên — xác nhận `roadmap.md`/`risk-compliance.md` đã có chưa (nếu người dùng đã bổ sung mà bảng này chưa cập nhật, ưu tiên file thật trong repo).
2. Đọc theo thứ tự §1 tương ứng với việc đang làm.
3. Nếu phát hiện mâu thuẫn KHÔNG nằm trong bảng §3 — dừng, hỏi người dùng, không tự chọn 1 bên.
4. Không code phần nào phụ thuộc `risk-compliance.md` (disclaimer text chính thức, danh mục license cụ thể) trước khi file đó tồn tại — dùng placeholder rõ ràng đánh dấu `# TODO: risk-compliance.md chưa viết`.
