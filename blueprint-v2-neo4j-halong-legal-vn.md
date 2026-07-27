# Blueprint v2: Hệ thống Database cho Legal Multi-Agent VN
### Neo4j-only (Graph + Vector) · halong-embedding local · Local → Cloud

**Assumption đã chốt qua thảo luận:** hackathon, 3 domain sâu (lao động, giao thông-hành chính, đất đai) + generalist fallback, LLM baseline local **Ollama `qwen3:8b` không adapter** cho pass tự động/agent test (sau có thể nâng API model lớn; Legal LoRA chỉ là future experiment sau benchmark), embedding local `hiieu/halong_embedding`, **gộp toàn bộ về Neo4j** (không dùng Qdrant riêng), schema tiếng Việt không dấu, nội dung tiếng Việt có dấu nguyên văn.

---

## 0. Kiến trúc database tổng thể — chỉ 2 kho

```
┌──────────────────────────────────────────────────────────┐
│  KHO 1: NEO4J (1 instance duy nhất)                       │
│  ├─ Graph: nodes + relations + raw text (trong PhienBan)  │
│  ├─ Vector: embedding là property trên node               │
│  │   + Vector Index (HNSW built-in, Neo4j 5+)             │
│  └─ Trả lời: "liên quan gì, hiệu lực khi nào" (traversal) │
│              + "user đang nói về điều nào" (vector search)│
├──────────────────────────────────────────────────────────┤
│  KHO 2: STRUCTURED TABLES (SQLite + JSON, ngoài Neo4j)    │
│  ├─ traffic_penalty_table.sqlite  (bảng phạt NĐ 168)      │
│  ├─ criminal_thresholds.json      (nếu mở rộng hình sự)   │
│  ├─ labor_formulas.json           (công thức trợ cấp)     │
│  └─ land_procedure_flows.json     (thủ tục tuần tự)       │
│  → Tri thức nghiệp vụ curated tay, tool của agent đọc     │
└──────────────────────────────────────────────────────────┘
+ Embedding model (halong_embedding) chạy local — là "máy tạo
  vector", KHÔNG phải nơi lưu; vector tạo ra nằm trong Neo4j.
```

**Vì sao bỏ Qdrant:** quy mô hackathon (~5-10K node) thì vector index built-in của Neo4j đủ nhanh; gộp 1 DB = bớt 1 service phải chạy/deploy/debug, và cho phép **1 câu Cypher duy nhất làm cả vector search + graph traversal + temporal filter** (ví dụ ở mục 5) — điều mà kiến trúc 2 DB phải làm 2 bước.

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
| `doc_type` / `legal_type` | ✅ slug không dấu + tên đầy đủ, 25 loại | Có sẵn `van_ban_hop_nhat` — xem Dataset #3 |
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

**1. hiieu/halong_embedding** — embedding CHÍNH (đã chốt, spec ĐÃ XÁC NHẬN từ model card)
- Fine-tune từ `intfloat/multilingual-e5-base` trên ~100K cặp câu hỏi–tài liệu tiếng Việt. Dẫn đầu nhóm nhẹ VN-MTEB, không cần word-segmentation. Apache 2.0.
- **Dimension: 768** — hardcode số này vào `vector.dimensions` khi tạo index (sai là Neo4j reject insert). Đổi model sau = encode lại toàn bộ, chốt trước khi chạy corpus.
- **max_seq_length: 512 tokens** — điều luật dài hơn sẽ bị CẮT CỤT THẦM LẶNG → xem quy tắc chunking ở Bước 5.
- **Prefix `query:`/`passage:`: KHÔNG dùng.** Model gốc E5 bắt buộc prefix, nhưng usage example chính thức của halong encode text thô không prefix — theo model card. Quy tắc thật sự: **NHẤT QUÁN tuyệt đối giữa lúc encode index và lúc encode query** (cùng có hoặc cùng không); nếu muốn chắc ăn, benchmark 2 cách trên 20-30 query mẫu trước khi encode cả corpus.
- Bonus: train với **Matryoshka loss** → có thể `truncate_dim=256` giảm RAM/tăng tốc với mất mát tối thiểu nếu máy yếu.

**2. bkai-foundation-models/vietnamese-bi-encoder** — phương án B benchmark song song (train trên Zalo Legal 2021, đúng domain, nhưng bắt buộc word-segment bằng `pyvi`/`underthesea`).

**3. `qwen3:8b` qua Ollama, không adapter** — LLM local baseline cho pass tự động (domain tagging) + chạy agents khi test. Snapshot máy dev đã kiểm tra: Qwen3 8.2B, `Q4_K_M`, context length 40960, hỗ trợ tools/thinking. Luật hiện hành vẫn phải lấy từ graph/tools; không coi trí nhớ model là nguồn pháp lý. Production sau này có thể swap API model lớn qua interface chung. Legal LoRA/QLoRA không thuộc pipeline Bước 0–6 hoặc v1; chỉ cân nhắc sau benchmark, dưới alias riêng và không thay/xóa model gốc.

---

## 2. Schema Graph — Node & Relations

Quy ước ngôn ngữ: **schema tiếng Việt KHÔNG dấu** (`SUA_DOI`, `:VanBan`), **nội dung tiếng Việt CÓ dấu nguyên văn** (text trong PhienBan — Verifier phải string-match được với văn bản gốc), giá trị kỹ thuật dùng ISO/English (`2024-08-01`, `id`).

### Node types (6 loại + node vector phụ trợ)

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

# Node vector phụ trợ cho retrieval đặc thù domain (thay 5 collection Qdrant cũ):
(:HanhViGT)  {mo_ta, embedding, penalty_ref}   # câu mô tả hành vi giao thông ngắn
                                               # → fuzzy-match "vượt đèn vàng"
(:ChunkFallback) {text, embedding, source_ref} # chunk generalist toàn corpus
```

**Quyết định thiết kế quan trọng nhất (giữ nguyên):** `Dieu/Khoan/Diem` là node identity bất biến; text + embedding nằm trong `PhienBan` — một Điều nhiều PhienBan theo thời gian (hiện thực hóa Work/Expression của SAT-Graph không cần ontology phức tạp). **Hệ quả hay cho vector search:** mỗi phiên bản có embedding riêng → search tự phân biệt được bản 2013 vs 2024.

### Relations (9 loại — giữ nguyên, đã validate qua thảo luận)

| Relation | Từ → Đến | Cách build | Độ khó |
|---|---|---|---|
| `THUOC` | Diem→Khoan→Dieu→VanBan | Regex hierarchy (deterministic) | 🟢 |
| `CO_PHIEN_BAN` | Dieu/Khoan → PhienBan | Từ VBHN + văn bản sửa đổi | 🟡 |
| `SUA_DOI` | VanBan → Dieu/Khoan đích | Keyword "sửa đổi, bổ sung" + số điều; extraction sẵn hỗ trợ 1 phần | 🟡 |
| `BAI_BO` | VanBan → Dieu/VanBan | Keyword "bãi bỏ", "hết hiệu lực" | 🟡 |
| `THAY_THE` | VanBan → VanBan | Keyword "thay thế" + metadata vbpl. ⚠️ Có trường hợp thay thế MỘT PHẦN (vd NĐ 168/2024 chỉ thay phần đường bộ của NĐ 100/2019) → các cặp như vậy model bằng `SUA_DOI`/`BAI_BO` cấp Điều hoặc thêm property `pham_vi` trên edge | 🟡 |
| `HUONG_DAN` | ND/TT → Luat/Dieu | Cụm "quy định chi tiết/hướng dẫn thi hành..." + phần Căn cứ | 🟢 |
| `DAN_CHIEU` | Dieu → Dieu | statute_refs sẵn + regex "quy định tại Điều X" | 🟡 miss ~10-20% dẫn chiếu ẩn |
| `CHUYEN_TIEP` | Dieu → VanBan cũ/mới | Điều tên "Điều khoản chuyển tiếp" (luật VN đặt tên chuẩn) | 🟢 |
| `DINH_NGHIA` | Dieu → KhaiNiem | Điều "Giải thích từ ngữ" (format chuẩn) | 🟢 |

5/9 relation + toàn bộ hierarchy build **hoàn toàn deterministic** — lý do bài toán khả thi trong khung hackathon, không phụ thuộc LLM extraction đắt/sai.

---

## 3. Pipeline xử lý dữ liệu (offline, 7 bước)

```
BƯỚC 0 — Kéo dữ liệu về + lọc (0.5 ngày)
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

BƯỚC 1 — Parse hierarchy (1 ngày)
  Regex: ^Điều \d+\. / ^\d+\. (khoản) / ^[a-đ]\) (điểm)
  Cross-check bằng extracted_json ARTICLE entities + num_sentences — KHÔNG dùng
  structure_json: structure_json là cấu trúc văn bản GENERIC
  (document→section→paragraph→sentence, median 1 paragraph/văn bản), KHÔNG phải
  hierarchy pháp lý Chương→Điều→Khoản→Điểm; regex bước này không thay được.
  (ARTICLE entities trộn lẫn heading và dẫn chiếu chéo → chỉ dùng đếm đối chiếu,
   không dùng làm nguồn chính.)
  → Xuất JSON TRUNG GIAN: ./build/nodes.jsonl + ./build/edges.jsonl
  (JSON trung gian = hợp đồng ổn định: parser không biết Neo4j tồn tại,
   sau đổi DB không sửa parser; dev/test parser bằng NetworkX cho nhanh)

BƯỚC 2 — Edges deterministic (1-1.5 ngày, +0.5 ngày audit)
  Audit TRƯỚC khi build DAN_CHIEU: trên subset curated, đo
  % row có statute_refs khác rỗng; đối chiếu ngẫu nhiên 10-20 văn bản giữa
  dẫn chiếu regex tự bắt vs statute_refs sẵn → quyết định nguồn chính/bù
  (sample có row nhiều mention "Điều N" nhưng statute_refs rỗng — không được
  mặc định coverage tốt).
  HUONG_DAN (phần "Căn cứ" + tiêu đề), THAY_THE, CHUYEN_TIEP, DINH_NGHIA,
  DAN_CHIEU (statute_refs sẵn + regex — theo kết quả audit trên). Phân loại
  SUA_DOI/BAI_BO bằng cửa sổ ngữ cảnh ±1 câu quanh mỗi statute_ref (tìm động
  từ hiệu lực).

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
  model = SentenceTransformer("hiieu/halong_embedding")   # 768-dim, max 512 tokens
  vec = model.encode(text).tolist()   # ← BẮT BUỘC .tolist(): json không serialize
                                      #   numpy array, Neo4j driver cũng không nhận
  Encode 3 nhóm (KHÔNG prefix — nhất quán với lúc encode query ở runtime):
  - PhienBan.text        → PhienBan.embedding   (lao động + đất đai, chunk = Điều/Khoản)
  - HanhViGT.mo_ta       → HanhViGT.embedding   (mỗi dòng bảng phạt = 1 node, câu ngắn)
  - ChunkFallback.text   → ChunkFallback.embedding (chunk ~500 từ, toàn corpus còn lại)
  ⚠️ QUY TẮC 512 TOKENS: điều luật > ~450 tokens sẽ bị model cắt cụt thầm lặng.
  Xử lý: PhienBan dài → tách embedding theo Khoản (mỗi Khoản 1 node PhienBan con
  nối THUOC lên Điều), hoặc chấp nhận vector chỉ là "seed" rồi graph traversal
  lấy full text (text đầy đủ vẫn nguyên vẹn trong property, chỉ embedding bị cắt).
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
        OPTIONS {indexConfig: {`vector.dimensions`: 768,
                               `vector.similarity_function`: 'cosine'}};
      CREATE VECTOR INDEX idx_hanhvi   FOR (h:HanhViGT) ON (h.embedding) OPTIONS {...};
      CREATE VECTOR INDEX idx_fallback FOR (c:ChunkFallback) ON (c.embedding) OPTIONS {...};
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

```yaml
# docker-compose.yml — chỉ còn 1 service hạ tầng
services:
  neo4j:
    image: neo4j:5-community
    ports:
      - "7474:7474"    # Browser UI — vũ khí demo
      - "7687:7687"    # Bolt — driver python kết nối
    environment:
      - NEO4J_AUTH=neo4j/yourpassword
    volumes:
      - ./neo4j_data:/data        # ← dữ liệu nằm trên đĩa máy bạn, backup = copy folder
```

- Embedding model chạy trong process Python; `qwen3:8b` chạy qua Ollama với model digest/template được ghi vào manifest — model là "máy tạo vector/text", không phải service lưu trữ. Không cần tải checkpoint train hoặc adapter LoRA cho pipeline này.
- Structured tables: file `.sqlite`/`.json` nằm cạnh code, agent tool đọc trực tiếp.
- App agents (LangGraph): 1 process Python, kết nối Neo4j qua bolt://localhost:7687.
- Dev parser (bước 1-3): không cần Neo4j chạy — làm việc trên JSONL + NetworkX, chỉ bật Neo4j khi import và chạy hệ thống.

---

## 5. Retrieval RUNTIME — cách 2 kho phối hợp

**Pattern chuẩn (mọi domain đều theo khung này):** vector tìm entry point → graph traversal lấy context đầy đủ → temporal filter cưỡng bức. Với Neo4j-only, cả 3 nằm trong **1 câu Cypher**:

```cypher
// Query mẫu của Labor Agent: tìm điều luật + kéo chuỗi hướng dẫn, đúng hiệu lực
CALL db.index.vector.queryNodes('idx_phienban', 5, $query_vector)
YIELD node AS pb, score
MATCH (d:Dieu)-[:CO_PHIEN_BAN]->(pb)
WHERE pb.hieu_luc_tu <= $as_of_date
  AND (pb.hieu_luc_den IS NULL OR pb.hieu_luc_den > $as_of_date)   // temporal filter
OPTIONAL MATCH (nd:VanBan)-[:HUONG_DAN]->(d)                        // kéo chuỗi NĐ/TT
OPTIONAL MATCH (d)-[:DAN_CHIEU]->(d2:Dieu)-[:CO_PHIEN_BAN]->(pb2:PhienBan)
WHERE pb2.hieu_luc_den IS NULL
RETURN d.id, pb.text, score, collect(nd.so_hieu) AS van_ban_huong_dan,
       collect({dieu: d2.id, text: pb2.text}) AS dan_chieu
ORDER BY score DESC
```

Biến thể theo domain (đúng nguyên tắc "epistemic shape" đã thiết kế):

| Domain | Bước vector | Bước graph/table | Ghi chú |
|---|---|---|---|
| Lao động | query → `idx_phienban` | traversal `HUONG_DAN` kéo NĐ/TT + `labor_formulas.json` cho tool tính | như Cypher trên |
| Giao thông | câu user → `idx_hanhvi` (chuẩn hóa "vượt đèn vàng" → hành vi chuẩn) | `penalty_ref` → **tra SQLite** lấy mức phạt (KHÔNG semantic search con số) | vector chỉ làm bước chuẩn hóa ngôn ngữ |
| Đất đai | query → `idx_phienban` | traversal **2 lần as_of_date** (thời điểm sự việc + hiện tại) qua `CHUYEN_TIEP` | bitemporal — điểm demo mạnh nhất |
| Generalist | query → `idx_fallback` | traversal nông 1 hop nếu chunk có source_ref | tự khai báo confidence thấp |

Verifier dùng cùng Neo4j: resolve citation "Điều 37 BLLĐ" → node → so text — 1 nguồn sự thật duy nhất.

---

## 6. Đem lên CLOUD (khi hết hackathon / cần demo online)

Nguyên tắc: **code không đổi, chỉ đổi connection string + model endpoint.** Hai mức, làm mức 1 trước:

### Mức 1 — Lift-and-shift (1 buổi, đủ cho demo online)
1 VPS/EC2 (t3.large trở lên vì Neo4j JVM + embedding model): copy nguyên docker-compose + folder `neo4j_data` lên, chạy `docker compose up`. App agents chạy cùng máy. Embedding halong (~nhỏ, CPU chạy được với corpus này) load trong app process. Trỏ domain + mở port là có demo online. **Ưu:** không đổi 1 dòng code. **Nhược:** tự quản server.

### Mức 2 — Managed services (khi cần scale/production)
| Thành phần local | Đổi thành | Ghi chú |
|---|---|---|
| Neo4j Docker | **Neo4j AuraDB** (có Free tier) | Managed, chỉ đổi URI `neo4j+s://xxx.databases.neo4j.io`; free tier có giới hạn node/relationship — check quota trước khi migrate, corpus hackathon thường vừa |
| `qwen3:8b` local, không adapter | **API model lớn** hoặc alias `qwen3-legal-vn:8b` chỉ sau khi qua eval gate | Cả hai là future improvement qua interface chung; LoRA không phải bước bắt buộc trước cloud |
| Agents process | Container trên ECS/Cloud Run, hoặc **Bedrock AgentCore Runtime** nếu theo AWS stack | AgentCore cho sẵn session isolation, memory store, observability trace — trace này khớp yêu cầu audit_log của Verifier |
| halong_embedding | Giữ chạy CPU trong app container (đơn giản nhất) hoặc endpoint riêng (SageMaker/GPU) nếu QPS cao | Corpus nhỏ → CPU đủ, đừng phức tạp hóa sớm |
| SQLite tables | Giữ nguyên file trong container, hoặc chuyển RDS/DynamoDB nếu cần nhiều instance ghi | Read-only nên file là đủ rất lâu |

**Thứ tự migrate khuyến nghị:** dữ liệu export/import bằng chính JSON trung gian (nodes.jsonl/edges.jsonl) — chạy lại script import trỏ vào AuraDB là xong, không cần dump/restore Neo4j phức tạp. Đây là lợi ích thứ hai của việc giữ JSON trung gian làm hợp đồng.

---

## 7. Kết luận khả thi (cập nhật theo kiến trúc mới)

✅ **Dữ liệu thô: đã giải quyết** — vbpl-vn (text + cấu trúc + statute-refs, đã kiểm chứng dataset card 07/2026) + UTS_VLC (hiệu lực) + VBHN (filter từ chính dataset, 1.792 bản). Không crawl, không tự diff cho luật lớn.

✅ **Hạ tầng: đơn giản hơn bản cũ** — 1 Neo4j thay vì Neo4j + Qdrant; ít service hơn = ít lỗi vặt hơn trong hackathon; vector + graph + temporal trong 1 câu Cypher.

✅ **Deterministic chiếm đa số:** 5/9 relation + hierarchy bằng regex.

⚠️ **4 điểm kiểm soát chặt:**
1. Chốt dimension + prefix của halong_embedding TRƯỚC khi encode corpus (đổi sau = encode lại toàn bộ).
2. Temporal cấp Điều: đầy đủ cho 2 cặp demo, còn lại cấp văn bản — trung thực về giới hạn.
3. Structured tables: người review từng con số, parse từ bản gốc không tin markdown tự convert.
4. DAN_CHIEU miss ~10-20% dẫn chiếu ẩn — generalist fallback + vector đỡ.

❌ **Không khả thi nếu:** phủ 158K văn bản full temporal trong 1 hackathon. Kiến trúc plugin cho mở rộng dần.

**Con số chốt:** ~100-150 văn bản curated · ~5-10K node · ~15-30K edge · 3 vector index trong Neo4j · 2 kho (Neo4j + structured tables) · 6.5-8.5 ngày công.

---

## Phụ lục A: Checklist "chống sập" theo ngày

- [ ] **Ngày 1-2:** Parser → `nodes.jsonl` + `edges.jsonl`. Load NetworkX kiểm tra: có orphan node không (Điều không THUOC văn bản nào), edge có trỏ tới id không tồn tại không.
- [ ] **Ngày 3:** Script embedding — không prefix (nhất quán!), `.tolist()`, tách chunk theo Khoản nếu >~450 tokens.
- [ ] **Ngày 4:** Script import — constraint TRƯỚC, `UNWIND` + `MERGE`, batch 500-1000.
- [ ] **Ngày 5:** Tạo 3 vector index SAU import → `SHOW VECTOR INDEXES` đợi `populationPercent = 100.0`.
- [ ] **Ngày 6:** Smoke test Cypher: `CALL db.index.vector.queryNodes('idx_phienban', 5, $vec)` với 10 câu hỏi mẫu — nhặt đúng Điều chưa? Test luôn temporal filter với 1 cặp phiên bản.
- [ ] **Ngày 7+:** LangGraph agents nối vào Neo4j + structured tables, UI.

## Phụ lục B: Lộ trình học Neo4j (free, graphacademy.neo4j.com)
1. Neo4j Fundamentals (~1h) → 2. Cypher Fundamentals (~1h) — **học xong 2 cái này là bắt đầu code parser được** (parser chưa đụng Neo4j)
3. Graph Data Modeling (~2h) · 4. Importing Data (~2h) — học lúc chuẩn bị import
5. Neo4j & GenerativeAI Fundamentals · 6. Constructing Knowledge Graphs with Neo4j GraphRAG for Python — học lúc làm retrieval
Video: YouTube Neo4j (playlist GraphRAG, series "Going Meta"). Kẹt thì hỏi Neo4j Discord/Community Site.
