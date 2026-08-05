# Blueprint v2: Hệ thống Database cho Legal Multi-Agent VN
### Neo4j graph + exact-local vector retrieval · BGE-M3 local · Local → Cloud

**Assumption đã chốt qua triển khai:** PoC có 3 domain sâu (lao động, giao
thông-hành chính, đất đai); generalist chỉ là hướng mở rộng sau khi có
corpus/taxonomy/gold riêng. LLM baseline local là **Ollama `qwen3:8b` không
adapter** cho pass tự động hiện có; agent chưa được build. Embedding local là
**`BAAI/bge-m3@5617a9f61b028005a4858fdac845db406aefb181`**,
Neo4j là graph database duy nhất, retrieval authoritative dùng exact-local
artefact đã hash-lock (không dùng vector DB riêng), schema tiếng Việt không
dấu, nội dung tiếng Việt có dấu nguyên văn.

---

## 0. Kiến trúc database tổng thể — chỉ 2 kho

```
┌──────────────────────────────────────────────────────────┐
│  KHO 1: NEO4J (1 instance duy nhất)                       │
│  ├─ Graph: nodes + relations + raw text (trong PhienBan)  │
│  ├─ Vector: embedding 1024-D là property trên PhienBan    │
│  │   + idx_phienban HNSW dùng làm shadow diagnostic       │
│  └─ Controlled expansion + temporal resolution từ Điều    │
│      seed do local exact trả về                             │
├──────────────────────────────────────────────────────────┤
│  KHO 2: STRUCTURED TABLES (SQLite + JSON, ngoài Neo4j)    │
│  ├─ traffic_penalty_table.sqlite  (bảng phạt NĐ 168)      │
│  ├─ criminal_thresholds.json      (nếu mở rộng hình sự)   │
│  ├─ labor_formulas.json           (công thức trợ cấp)     │
│  └─ land_procedure_flows.json     (thủ tục tuần tự)       │
│  → Tri thức nghiệp vụ curated tay, tool của agent đọc     │
└──────────────────────────────────────────────────────────┘
+ BGE-M3 chạy local để tạo query/document vector. Artefact float32 exact-local
  là retrieval authoritative; cùng vector được import vào Neo4j để kiểm chứng
  và chạy ANN shadow, không tạo thêm vector database/service.
```

**Vì sao bỏ Qdrant:** quy mô PoC hiện tại cho phép exact cosine vectorized trên
artefact local đã hash-lock; không cần thêm service. Neo4j chịu trách nhiệm
graph/temporal expansion và exact conformance oracle. ANN built-in chỉ là
shadow diagnostic vì dev Phase 6 cho thấy post-filter ANN không đủ ổn định để
làm authoritative backend.

---

## 1. 📊 Dataset & Model

### Datasets

**1. tmquan/vbpl-vn** ⭐ nguồn chính build graph
- HuggingFace — huggingface.co/datasets/tmquan/vbpl-vn
- ~158K văn bản từ vbpl.vn (CSDL Quốc gia, Bộ Tư pháp): luật, NĐ, TT, QĐ... trung ương + 63 tỉnh. Markdown chuẩn hóa + cấu trúc document→section→paragraph→sentence + NER/statute-link extraction sẵn.
- Parquet | CC-BY-4.0
- **Notes**: extraction tự động → base cần review, không phải ground truth; bảng trong NĐ dễ vỡ khi convert markdown.

**Kết quả kiểm chứng dataset card (07/2026) — trường nào có thật, bẫy của từng trường:**

| Trường | Xác nhận | Bẫy / lưu ý khi dùng |
|---|---|---|
| `legal_area` | ✅ ~250 nhãn distinct | **71.0% row = "Chưa phân loại"** (112,784 row). Tên nhãn thật khác tên đoán: `Lao động, tiền lương, tiền công` (1,373), `Đất đai` (2,861), `Đường bộ` (942) — PHẢI liệt kê giá trị thật bằng `df['legal_area'].value_counts()` trước khi viết filter, không đoán tên nhãn |
| `doc_type` / `legal_type` | ✅ slug không dấu + tên đầy đủ, 28 loại theo scan đủ 32 shard đã pin (card ghi 25) | Có sẵn `van_ban_hop_nhat` — xem Dataset #3 |
| `scope` | ✅ `trung_uong` (34.3%) / `dia_phuong` (65.7%) | 2/3 corpus là văn bản cấp tỉnh — corpus sâu 3 domain chủ yếu cần `trung_uong` |
| `issuing_authority` | ✅ 266 giá trị | Dùng được cho filter lớp 2 (xem Bước 0) |
| `issue_date` | ✅ ISO YYYY-MM-DD | Là ngày **ban hành**, KHÔNG phải ngày hiệu lực — `hieu_luc_tu` vẫn phải lấy từ regex "có hiệu lực từ ngày..." + UTS_VLC |
| `markdown` | ✅ đã chuẩn hóa NFC + chính tả hiện đại | **11,505 row (7.2%) markdown = null** (nguồn gốc không có thân bài) — filter loại ngay từ Bước 0 |
| `structure_json` | ✅ tồn tại, có char-span | **KHÔNG phải hierarchy pháp lý** — xem Bước 1, đây là hiểu lầm nguy hiểm nhất |
| `extracted_json` | ✅ entities (ARTICLE/DATE/ORG... kèm char span) + relations + statute_refs | Coverage **không đều**: có row entities đầy nhưng `statute_refs: []` — phải audit trên subset curated (xem Bước 2) |
| `summary` | ❌ **null trên toàn bộ corpus** | Mọi kế hoạch phân loại "dựa trên title + summary" thu về chỉ còn `title` |
| `confidence` | tồn tại nhưng null toàn bộ build này | Bỏ qua |

⚠️ **Quy tắc bắt buộc:** metadata **bên trong** `structure_json.meta` không đáng tin (sample có `meta.doc_type`/`meta.issue_date` sai trong khi cột top-level đúng) — **mọi metadata đọc từ cột top-level của parquet**; structure_json chỉ dùng (nếu dùng) cho câu/char-span.

**2. undertheseanlp/UTS_VLC** ⭐ lớp temporal
- Luật/Bộ luật + Hiến pháp, verified còn hiệu lực, đối chiếu 5 nguồn, có split theo năm (2021/2023/2026) → bootstrap trạng thái hiệu lực + diff snapshot.
- **Notes**: chỉ phủ tầng Luật, không có NĐ/TT.

**3. Văn bản hợp nhất (VBHN)** — CÓ SẴN TRONG DATASET- Dataset chứa **1.792 văn bản `doc_type = van_ban_hop_nhat`** → filter thẳng, đối chiếu số hiệu với danh sách văn bản lõi 3 domain. **Bỏ bước lấy tay từ vbpl.vn** — chỉ quay về trang vbpl.vn/TW/Pages/vbpq-vanbanhopnhat.aspx khi VBHN cần thiết không có trong 1.792 bản này (coverage NĐ/TT chưa xác nhận — kiểm khi làm).
- Bản hợp nhất chính thức (gốc đã merge sửa đổi) → khỏi tự apply diff cho luật lớn.
- **Notes**: không phủ hết NĐ/TT; mỗi VBHN = 1 mốc thời gian.

**4. YuITC/Vietnamese-Legal-Doc-Retrieval-Data** — test set đánh giá retrieval (con số citation accuracy cho giám khảo).

**5. duyet/vietnamese-legal-instruct** — 467K cặp QA → few-shot cho Router/Intake. Không dùng build graph.

**6. tmquan/anle-toaan-gov-vn** — corpus **án lệ + bản án** từ anle.toaan.gov.vn, cùng tác giả/kiến trúc với vbpl-vn (structure layer DocumentMeta + Section + Paragraph + Sentence, CC-BY-4.0). Dùng làm nguồn số hóa sẵn cho test case T3 của `eval-benchmark-plan.md` (đỡ copy tay bản án); bản án phổ thông theo loại việc vẫn tra congbobanan.toaan.gov.vn vì corpus này thiên về án lệ + nguồn án lệ. Kiểm khi dùng: độ phủ án lao động/đất đai, và bản án có phần "Nhận định của Tòa án" đầy đủ không.

### Models (tất cả free, chạy local)

**1. BAAI/bge-m3** — embedding canonical hiện hành
- Commit khóa:
  `5617a9f61b028005a4858fdac845db406aefb181`; offline,
  `trust_remote_code=False`.
- **Dense dimension: 1024**. Dimension/index lấy từ strict YAML + model
  manifest; runtime Python không hardcode.
- Native context 8192 token; Phase 5/6 hiện dùng **effective 512 token gồm
  special tokens** để giữ window policy và phép so sánh với baseline đã đóng
  băng. Không silent truncate: text dài chia paragraph → sentence → token,
  overlap 64, normalize từng window → mean → normalize.
- **Không dùng prefix `query:`/`passage:`**, không lowercase, không metadata,
  `truncate_dim=None`; query và passage cùng bare NFC/LF text.
- BGE-M3 còn hỗ trợ sparse và multi-vector, nhưng PoC hiện chỉ kiểm chứng
  dense retrieval. Không tự bật hybrid/multi-vector khi chưa có gold/gate.
- Model card khai báo MIT; chưa kết luận quyền publish raw/local artefact khi
  `risk-compliance.md` chưa tồn tại.
- Promotion evidence Codex-assisted: top-1 dev 13/18 so với HaLong 9/18,
  sealed 11/12 so với 9/12; top-5 không giảm và dated accuracy giữ 1.0.

**2. contextboxai/halong_embedding** — baseline lịch sử 28/07/2026, không còn
là runtime default. Config cũ được giữ ở
`poc/config/embedding_baseline_halong_2026-07-28.yaml`.

**3. bkai-foundation-models/vietnamese-bi-encoder** — phương án benchmark
tương lai, chưa thuộc runtime hiện hành.

**4. `qwen3:8b` qua Ollama, không adapter** — LLM local baseline cho pass tự động (domain tagging) + chạy agents khi test. Snapshot máy dev đã kiểm tra: Qwen3 8.2B, `Q4_K_M`, context length 40960, hỗ trợ tools/thinking. Luật hiện hành vẫn phải lấy từ graph/tools; không coi trí nhớ model là nguồn pháp lý. Production sau này có thể swap API model lớn qua interface chung. Legal LoRA/QLoRA không thuộc pipeline Bước 0–6 hoặc v1; chỉ cân nhắc sau benchmark, dưới alias riêng và không thay/xóa model gốc.

---

## 2. Schema Graph — Node & Relations

Quy ước ngôn ngữ: **schema tiếng Việt KHÔNG dấu** (`SUA_DOI`, `:VanBan`), **nội dung tiếng Việt CÓ dấu nguyên văn** (text trong PhienBan — Verifier phải string-match được với văn bản gốc), giá trị kỹ thuật dùng ISO/English (`2024-08-01`, `id`).

### Node types (đúng 6 loại của graph lõi)

```
(:VanBan)    {so_hieu, loai: Luat|ND|TT|QD|VBHN, ten, co_quan_ban_hanh,
              ngay_ban_hanh, hieu_luc_tu, hieu_luc_den, trang_thai,
              pham_vi_dia_ly: TW|tinh_X, domains: [...]}
(:Dieu)      {so, ten, van_ban_id, domains: [...]}     # identity, bất biến
(:Khoan)     {so, dieu_id}
(:Diem)      {ky_hieu, khoan_id}
(:PhienBan)  {text, embedding: [...], hieu_luc_tu, hieu_luc_den,
              nguon: goc|sua_doi_boi_X|VBHN_Y}
             ← raw text VÀ embedding đều nằm ở ĐÂY
(:KhaiNiem)  {ten, dinh_nghia_ref}
```

**Quyết định thiết kế quan trọng nhất (giữ nguyên):** `Dieu/Khoan/Diem` là node identity bất biến; text + embedding nằm trong `PhienBan` — một Điều nhiều PhienBan theo thời gian (hiện thực hóa Work/Expression của SAT-Graph không cần ontology phức tạp). `HanhViGT`, `ChunkFallback` hoặc node retrieval phụ khác không thuộc graph lõi Phase 0–6; nếu một phase sau cần chúng thì phải có quyết định schema, fixture và gate riêng.

### Relations (9 loại — giữ nguyên, đã validate qua thảo luận)

| Relation | Từ → Đến | Cách build | Độ khó |
|---|---|---|---|
| `THUOC` | Diem→Khoan→Dieu→VanBan | Regex hierarchy (deterministic) | 🟢 |
| `CO_PHIEN_BAN` | Dieu/Khoan → PhienBan | Từ VBHN + văn bản sửa đổi | 🟡 |
| `SUA_DOI` | VanBan sửa đổi → Dieu/Khoan/Diem đích | Keyword "sửa đổi, bổ sung" + target resolve cụ thể; giữ source span | 🟡 |
| `BAI_BO` | VanBan bãi bỏ → VanBan/Dieu/Khoan/Diem đích | Keyword "bãi bỏ", "hết hiệu lực"; giữ phạm vi và ngày hiệu lực trên edge | 🟡 |
| `THAY_THE` | VanBan → VanBan | Chỉ materialize khi câu hiệu lực nói rõ thay thế **toàn bộ** văn bản. Thay thế một phần (như phạm vi đường bộ NĐ 168/2024 tác động NĐ 100/2019) bắt buộc model bằng `SUA_DOI`/`BAI_BO` tới provision đích; không dùng `THAY_THE {pham_vi: ...}` để giả lập thay thế một phần | 🟡 |
| `HUONG_DAN` | VanBan hướng dẫn → VanBan/Dieu/Khoan đích | Phải có cụm tác nghiệp "quy định chi tiết/hướng dẫn thi hành" gắn với target; phần Căn cứ đứng một mình chỉ sinh candidate | 🟢 |
| `DAN_CHIEU` | Dieu/Khoan/Diem → VanBan/Dieu/Khoan/Diem | Resolve tới identity cụ thể nhất từ `statute_refs` + regex; không nối thẳng tới `PhienBan` | 🟡 miss ~10-20% dẫn chiếu ẩn |
| `CHUYEN_TIEP` | Dieu/Khoan chuyển tiếp → VanBan/Dieu/Khoan chịu tác động | Chỉ materialize sau review; edge giữ loại chuyển tiếp, điều kiện, phạm vi và interval | 🟢 |
| `DINH_NGHIA` | Dieu/Khoan → KhaiNiem | Điều "Giải thích từ ngữ"; nếu mỗi Khoản định nghĩa một thuật ngữ thì nối từ Khoản | 🟢 |

5/9 relation + toàn bộ hierarchy build **hoàn toàn deterministic** — lý do bài toán khả thi trong khung hackathon, không phụ thuộc LLM extraction đắt/sai.

Mọi relation nghiệp vụ nối vào node **identity**; chỉ `CO_PHIEN_BAN` được nối tới `PhienBan`. Nếu cùng một triplet xuất hiện nhiều lần, graph giữ một edge semantic và gộp danh sách evidence span, không ghi đè provenance hoặc nhân đôi edge.

---

## 3. Pipeline xử lý dữ liệu (offline, 7 bước)

```
BƯỚC 0 — Kéo dữ liệu về + lọc (0.5 ngày)
  [ĐÃ TRIỂN KHAI LOCAL 27/07/2026] TECHNICAL_PASS:
  - exact 32 shard/revision + fingerprint PASS; 8/8 core có body
  - review 600 audit + 150 proposal; materialize 146 văn bản approved
    (lao_dong=47, giao_thong=50, dat_dai=49), đủ hai cặp temporal
  - offline rerun giữ nguyên curation/corpus hash
  - filter-quality độc lập vẫn INCONCLUSIVE; diagnostic precision=0.7834,
    recall=0.6667, nên chỉ GO Bước 1 với corpus curate thủ công
  pip install datasets
  from datasets import load_dataset
  ds = load_dataset("tmquan/vbpl-vn")          # tải về máy, cache ~/.cache/huggingface
  Corpus sâu 3 domain chọn bằng DANH SÁCH SỐ HIỆU TAY (cách duy nhất bảo đảm
  đúng-đủ văn bản lõi); chiến lược lọc 3 lớp bên dưới dùng để (a) khám phá văn
  bản liên quan chưa biết (TT hướng dẫn, QĐ liên quan), (b) gắn nhãn corpus
  generalist:
  - Lao động: BLLĐ 2019 + NĐ 145/2020, NĐ 12/2022 + TT (~30-50 văn bản)
  - Giao thông: Luật TTATGT + NĐ 168/2024 (+100/2019 cho temporal — ⚠️ NĐ 168 chỉ thay
    phần ĐƯỜNG BỘ của NĐ 100, NĐ 100 còn hiệu lực phần còn lại: thay thế MỘT PHẦN) (~10-20)
  - Đất đai: Luật ĐĐ 2024 (+2013) + NĐ hướng dẫn (~30-50)
  → ~100-150 văn bản curated, lưu ra ./data/raw/*.md + metadata.jsonl
  (KHÔNG xử lý cả 158K cho phần deep — chỉ generalist fallback đụng phần còn lại)

  Chiến lược lọc 3 lớp:
  Lớp 0 (bắt buộc, mọi nhánh): loại row markdown IS NULL (7.2% corpus);
         corpus sâu thêm scope = trung_uong
  Lớp 1 (free, chính xác): filter legal_area theo DANH SÁCH NHÃN THẬT
         (liệt kê bằng value_counts() rồi chọn tay nhãn khớp domain,
          vd 'Lao động, tiền lương, tiền công', 'Đất đai', 'Đường bộ', 'Nhà ở'...)
  Lớp 2 (free): row 'Chưa phân loại' (71%) → rule trên issuing_authority + title
         (vd issuing_authority chứa 'Bộ Lao động' / title chứa keyword domain)
  Lớp 3 (LLM local, last resort): phần còn lại cần gắn nhãn → qwen3:8b không adapter phân loại
         trên TITLE (không có summary), chỉ chạy cho generalist corpus,
         không blocking pipeline chính

BƯỚC 1 — Parse hierarchy theo char-span (ĐÃ TRIỂN KHAI LOCAL 27/07/2026)
  Parser deterministic trên raw Markdown một dòng; offset Unicode [start,end),
  không reflow text. structure_json.sentences CHỈ dùng để kiểm tra lexical span;
  structure_json.meta/sections bị cấm làm hierarchy, extracted_json chỉ diagnostic.
  Grammar: Điều có suffix và "."/":"; Khoản 1/1a/10b; Điểm theo allowlist pháp lý
  (hỗ trợ a1/b2, loại f/j/w/z). State machine xử lý sequence, quote/amendment,
  main/attached_NN và lưu Chương/Mục trong heading_path.
  ID: van_ban:<doc_name>; dieu:<doc_name>:<component_key>:<so>;
  khoan:<dieu_id>:<so>; diem:<khoan_id>:<ky_hieu>.
  Văn bản không có Điều giữ VanBan-only, không tạo Điều giả. Candidate mơ hồ
  abstain và review YAML phải khớp template SHA-256.
  → Xuất JSON trung gian: ./build/poc/hierarchy/nodes.base.jsonl +
    ./build/poc/hierarchy/edges.hierarchy.jsonl
  (JSON trung gian = hợp đồng ổn định: parser không biết Neo4j tồn tại,
   sau đổi DB không sửa parser; dev/test parser bằng NetworkX cho nhanh)
  Kết quả: TECHNICAL_PASS — 146 văn bản, 23.714 node, 23.568 THUOC,
  151 component, 8/8 core, offline rerun cùng hash. Gold 30 văn bản là
  Codex-assisted baseline freeze nên metric 1,0 chỉ chứng minh regression/integrity,
  chưa phải parser accuracy độc lập.

BƯỚC 2 — Edges deterministic (ĐÃ TRIỂN KHAI LOCAL 27/07/2026)
  Union regex + 8.041 statute_refs trên corpus; statute_refs chỉ là mention/span
  signal, không phải target truth. Resolve theo số hiệu duy nhất, alias allowlist,
  current document/component; ambiguous hoặc ngoài corpus thì abstain, không tạo
  node giả. Specific relation thắng DAN_CHIEU trên cùng mention/target.
  Materialize đúng 6 relation SUA_DOI, BAI_BO, THAY_THE, HUONG_DAN, DAN_CHIEU,
  DINH_NGHIA; CHUYEN_TIEP chỉ là candidate cho Bước 3. Không tạo PhienBan,
  CO_PHIEN_BAN hoặc ngày temporal. Mọi edge có stable ID không chứa ngày,
  endpoint/provenance và exact evidence_spans; semantic duplicate được gộp.
  → TECHNICAL_PASS: 146 văn bản, 206 KhaiNiem, 4.550 edge
    (296/154/6/100/3.747/247 theo thứ tự 6 relation), 4.759 unresolved,
    17 transition candidate, 577/577 audit decision, offline rerun cùng hash.
  Gold 45 văn bản (15/domain, gồm 8 core) là Codex-assisted regression gold:
  5 relation đủ power đạt technical gate; THAY_THE chỉ 2 gold positive nên
  INCONCLUSIVE. Không có NĐ168 -[:THAY_THE]-> NĐ100 toàn văn.

BƯỚC 3 — Temporal layer (1.5-2 ngày — phần chất xám)
  a) hieu_luc_tu: regex "có hiệu lực thi hành từ ngày..."
  b) Luật có VBHN: diff bản gốc vs VBHN → PhienBan mới cho Điều thay đổi
  c) Văn bản sửa đổi trực tiếp: parse "Sửa đổi Điều X như sau:" →
     PhienBan mới + đóng hieu_luc_den bản cũ
  Scope: đầy đủ cho 2 cặp demo (Luật ĐĐ 2013→2024, NĐ 100→168);
  phần còn lại dùng trạng thái cấp văn bản từ UTS_VLC.

BƯỚC 4 — LLM-assisted pass (1 ngày, qwen3:8b không adapter, có kiểm soát)
  - Domain tagging multi-label cho Dieu (few-shot)
  - Dẫn chiếu ẩn — optional, bỏ nếu thiếu giờ

BƯỚC 5 — EMBEDDING PASS (0.5-1 ngày) ← thay bước Qdrant cũ
  from sentence_transformers import SentenceTransformer
  model = SentenceTransformer(
      "BAAI/bge-m3",
      revision="5617a9f61b028005a4858fdac845db406aefb181",
      trust_remote_code=False,
  )
  model.max_seq_length = 512
  vec = model.encode(text, normalize_embeddings=True).tolist()
                                      # ← BẮT BUỘC .tolist(): json không serialize
                                      #   numpy array, Neo4j driver cũng không nhận
  Chỉ encode PhienBan.text → PhienBan.embedding 1024-D.
  Không tạo embedding cho VanBan/Dieu/Khoan/Diem/KhaiNiem.
  ⚠️ QUY TẮC EFFECTIVE 512 TOKENS: direct encode >512 fail trước model.
  PhienBan dài được window paragraph → sentence → token, overlap 64;
  không tạo node chunk mới và không mất full text/offset.
  Ghi embedding vào nodes.jsonl (mỗi node thêm field embedding: [...])

BƯỚC 6 — Import Neo4j + tạo Vector Index (0.5 ngày)
  THỨ TỰ SỐNG CÒN (làm sai là import chậm hàng giờ hoặc nát graph):

  6a. TRƯỚC import — tạo uniqueness constraint trên id của mọi label:
      CREATE CONSTRAINT FOR (d:Dieu) REQUIRE d.id IS UNIQUE;
      (tương tự VanBan, Khoan, Diem, PhienBan...)
      → Vì sao: MERGE theo id mà không có index = full label scan MỖI lần
        merge → 10K node mất hàng giờ. Có constraint → vài chục giây.
        Constraint đồng thời chặn duplicate ở tầng DB.

  6b. Import bằng MERGE (không bao giờ CREATE) + batch UNWIND:
      UNWIND $batch AS row
      MERGE (n:Dieu {id: row.id})
        ON CREATE SET n += row.props
        ON MATCH  SET n += row.props
      → MERGE: chạy lại script fix bug không sinh node trùng (idempotent).
      → UNWIND batch 500-1000 row/transaction: tránh nghẽn network overhead
        của việc gọi từng câu lệnh một.

  6c. SAU KHI import xong toàn bộ — mới tạo Vector Index:
      CREATE VECTOR INDEX idx_phienban FOR (p:PhienBan) ON (p.embedding)
        OPTIONS {indexConfig: {`vector.dimensions`: 1024,
                               `vector.similarity_function`: 'cosine'}};
      → PoC chỉ có đúng một vector index `idx_phienban`; dimension thực tế
        được render từ manifest/config, không phải literal Python.
      → Index sau import = HNSW build 1 lần (batch populate) thay vì rebuild
        liên tục theo từng insert. Check tiến độ: SHOW VECTOR INDEXES
        → đợi populationPercent = 100.0 rồi mới query.

BƯỚC 7 — Structured tables (1-1.5 ngày, LLM extract thô + NGƯỜI REVIEW từng số)
  traffic_penalty_table.sqlite (từ NĐ 168 bản gốc — đừng tin markdown
  tự convert vì bảng dễ vỡ; TRƯỚC khi đóng băng bảng: search nghị định
  sửa đổi NĐ 168 mới nhất — Bộ Công an đã đề xuất sửa từ 2025),
  labor_formulas.json, land_procedure_flows.json
```

**Tổng: ~6.5–8.5 ngày công 1 người** — vừa khung hackathon nếu 2 người chia (1 data/graph, 1 agents).

Điều chỉnh so với ước lượng gốc 7–9 ngày: bỏ gần hết việc lấy VBHN tay từ vbpl.vn (filter trong dataset), gắn nhãn domain co lại nhờ lớp 1+2 free (LLM chỉ phần dư), nhưng +0.5 ngày audit extracted_json ở Bước 2 và Bước 1 regex giữ nguyên (không bỏ được). Tiết kiệm thật nhưng khiêm tốn ~1 ngày công + bớt token LLM — không phải 70% như review ngoài từng đề xuất.

---

## 4. Triển khai LOCAL

Compose hiện hành nằm ở `poc/neo4j/docker-compose.poc.yml`; không sao chép
snippet cũ thành một contract thứ hai. Contract bắt buộc:

- Neo4j Community `5.26.28` được pin và kiểm tra digest từ config;
- chỉ bind `127.0.0.1:7474` và `127.0.0.1:7687`;
- authentication bắt buộc, password lấy từ environment và không commit;
- dùng named volume riêng; `down` mặc định giữ volume;
- reset chỉ qua CLI có `--confirm-reset` sau khi xác minh đúng Compose
  project/volume;
- heap/page-cache, batch và index options lấy từ YAML, không hardcode Python.

- Embedding model chạy trong process Python; `qwen3:8b` chạy qua Ollama với model digest/template được ghi vào manifest — model là "máy tạo vector/text", không phải service lưu trữ. Không cần tải checkpoint train hoặc adapter LoRA cho pipeline này.
- Structured tables và agent/LangGraph chưa thuộc Phase 0–6; không tạo file
  rỗng hoặc claim đã chạy.
- Dev parser (bước 1-3): không cần Neo4j chạy — làm việc trên JSONL + NetworkX, chỉ bật Neo4j khi import và chạy hệ thống.

---

## 5. Retrieval RUNTIME — cách 2 kho phối hợp

**Pattern Phase 6 hiện hành:** temporal/domain eligibility chạy trước exact
cosine; vector tìm entry point ở local artefact, sau đó stable Điều IDs mới
được gửi sang Neo4j để controlled expansion. Không dùng raw ANN top-k rồi mới
lọc temporal.

```text
query
  → BGE-M3 dense query vector (bare text, 1024-D)
  → local_exact_vectorized(
       taxonomy/domain filter,
       half-open temporal eligibility,
       PhienBan/Khoan → Dieu dedupe,
       stable-ID tie-break)
  → top-5 Dieu seeds
  → Neo4j controlled expansion(
       hierarchy ≤2 hop,
       one direct legal hop from allowlist,
       restricted VanBan bridge,
       same as_of_date,
       limit+1 overflow detection)
```

Neo4j `idx_phienban` vẫn được probe bằng
`db.index.vector.queryNodes()` để diagnostic/conformance, nhưng không được đổi
seed authoritative. Related identity phải resolve phiên bản theo cùng
`as_of_date`; không dùng `hieu_luc_den IS NULL` làm đại diện cho “đúng tại
thời điểm hỏi”. Query không ngày phải giữ temporal ambiguity, không tự chọn
“latest”.

Biến thể theo domain (đúng nguyên tắc "epistemic shape" đã thiết kế):

| Domain | Bước vector | Bước graph/table | Ghi chú |
|---|---|---|---|
| Lao động | query → local exact trên `PhienBan.embedding` | traversal `HUONG_DAN`; công thức lao động chỉ được thêm khi có artefact/review riêng | Phase 6 mới dừng ở retrieval + expansion |
| Giao thông | query → local exact trên `PhienBan.embedding` | traversal legal-text có kiểm soát | chưa có bảng phạt/hành vi chuẩn hóa, không được trả mức phạt |
| Đất đai | query → local exact trên `PhienBan.embedding` | resolve phiên bản theo đúng `as_of_date`, rồi traversal `CHUYEN_TIEP` trong budget | coverage temporal hiện bị giới hạn bởi fixture Phase 3 |
| Generalist | chưa thuộc corpus/gate Phase 0–6 | không tạo index hay node fallback giả | phải có corpus, taxonomy và gold riêng trước khi mở |

Trong Phase 6, `local_exact_vectorized` là retrieval authoritative; Neo4j giữ
`idx_phienban` làm shadow diagnostic/conformance và thực hiện graph expansion có
budget. Verifier/Q&A chưa được triển khai trong Phase 0–6.

---

## 6. Đem lên CLOUD (khi hết hackathon / cần demo online)

Nguyên tắc: **code không đổi, chỉ đổi connection string + model endpoint.** Hai mức, làm mức 1 trước:

### Mức 1 — Lift-and-shift (1 buổi, đủ cho demo online)
1 VPS/EC2 đủ RAM cho Neo4j JVM + BGE-M3: copy compose và import lại từ
artefact hash-locked. BGE-M3 float32 lớn hơn HaLong; CPU phù hợp smoke nhưng
GPU nên được benchmark nếu cần latency/QPS. Không copy/publish raw/local
artefact khi chưa có quyết định compliance.

### Mức 2 — Managed services (khi cần scale/production)
| Thành phần local | Đổi thành | Ghi chú |
|---|---|---|
| Neo4j Docker | **Neo4j AuraDB** (có Free tier) | Managed, chỉ đổi URI `neo4j+s://xxx.databases.neo4j.io`; free tier có giới hạn node/relationship — check quota trước khi migrate, corpus hackathon thường vừa |
| `qwen3:8b` local, không adapter | **API model lớn** hoặc alias `qwen3-legal-vn:8b` chỉ sau khi qua eval gate | Cả hai là future improvement qua interface chung; LoRA không phải bước bắt buộc trước cloud |
| Agents process | Container trên ECS/Cloud Run, hoặc **Bedrock AgentCore Runtime** nếu theo AWS stack | AgentCore cho sẵn session isolation, memory store, observability trace — trace này khớp yêu cầu audit_log của Verifier |
| BGE-M3 pinned | Load cùng app cho QPS thấp hoặc endpoint GPU riêng khi đã benchmark | Giữ đúng revision, 1024-D, bare-text policy và model/input manifest |
| SQLite tables | Giữ nguyên file trong container, hoặc chuyển RDS/DynamoDB nếu cần nhiều instance ghi | Read-only nên file là đủ rất lâu |

**Thứ tự migrate khuyến nghị:** dữ liệu export/import bằng chính JSON trung gian (nodes.jsonl/edges.jsonl) — chạy lại script import trỏ vào AuraDB là xong, không cần dump/restore Neo4j phức tạp. Đây là lợi ích thứ hai của việc giữ JSON trung gian làm hợp đồng.

---

## 7. Kết luận khả thi (cập nhật theo kiến trúc mới)

✅ **Dữ liệu thô: đã giải quyết** — vbpl-vn (text + cấu trúc + statute-refs, đã kiểm chứng dataset card 07/2026) + UTS_VLC (hiệu lực) + VBHN (filter từ chính dataset, 1.792 bản). Không crawl, không tự diff cho luật lớn.

✅ **Hạ tầng: đơn giản hơn bản cũ** — 1 Neo4j thay vì Neo4j + Qdrant; ít service hơn = ít lỗi vặt hơn trong hackathon; vector + graph + temporal trong 1 câu Cypher.

✅ **Deterministic chiếm đa số:** 5/9 relation + hierarchy bằng regex.

⚠️ **4 điểm kiểm soát chặt:**
1. Giữ revision/dimension/text policy BGE-M3 khóa trong config + manifest;
   đổi contract phải chạy lại model comparison, full embedding và index migration.
2. Temporal cấp Điều: đầy đủ cho 2 cặp demo, còn lại cấp văn bản — trung thực về giới hạn.
3. Structured tables: người review từng con số, parse từ bản gốc không tin markdown tự convert.
4. `DAN_CHIEU` ẩn có thể bị miss; không bù bằng generalist chưa có. Phải đo
   trên gold/review và ghi `INCONCLUSIVE` hoặc mở phase cải thiện extractor.

❌ **Không khả thi nếu:** phủ 158K văn bản full temporal trong 1 hackathon. Kiến trúc plugin cho mở rộng dần.

**Trạng thái PoC đã đo:** 149 `VanBan`, 10.350 `PhienBan` có embedding,
một `idx_phienban`; số corpus-specific này chỉ thuộc report/blueprint,
không hardcode trong runtime Python. Q&A/agent/LangGraph chưa được build/test.

---

## Phụ lục A: Checklist "chống sập" theo ngày

- [ ] **Ngày 1-2:** Parser → `nodes.jsonl` + `edges.jsonl`. Load NetworkX kiểm tra: có orphan node không (Điều không THUOC văn bản nào), edge có trỏ tới id không tồn tại không.
- [ ] **Ngày 3:** Script embedding — BGE-M3 pinned, dense 1024-D, bare
  text/no-prefix, effective 512-token windowing, `.tolist()` strict JSON.
- [ ] **Ngày 4:** Script import — constraint TRƯỚC, `UNWIND` + `MERGE`, batch 500-1000.
- [ ] **Ngày 5:** Tạo đúng một `idx_phienban` SAU import → `SHOW VECTOR
  INDEXES` đợi `populationPercent = 100.0`; exact-local vẫn authoritative.
- [ ] **Ngày 6:** Chạy local exact retrieval, Neo4j exact/ANN diagnostic,
  temporal fixtures và controlled-expansion fixtures; kiểm tra overflow
  fail-closed.
- [ ] **Phase sau:** chỉ nối Q&A/agent/LangGraph hoặc structured tables sau
  một plan/gate riêng; Phase 0–6 không claim các chức năng này.

## Phụ lục B: Lộ trình học Neo4j (free, graphacademy.neo4j.com)
1. Neo4j Fundamentals (~1h) → 2. Cypher Fundamentals (~1h) — **học xong 2 cái này là bắt đầu code parser được** (parser chưa đụng Neo4j)
3. Graph Data Modeling (~2h) · 4. Importing Data (~2h) — học lúc chuẩn bị import
5. Neo4j & GenerativeAI Fundamentals · 6. Constructing Knowledge Graphs with Neo4j GraphRAG for Python — học lúc làm retrieval
Video: YouTube Neo4j (playlist GraphRAG, series "Going Meta"). Kẹt thì hỏi Neo4j Discord/Community Site.
