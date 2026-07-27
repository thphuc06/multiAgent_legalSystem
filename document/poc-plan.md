# Kế hoạch PoC tầng dữ liệu offline — Bước 0 đến Bước 6

> **Trạng thái:** bản kế hoạch v1.1 sau rà soát, để duyệt; chưa phải `roadmap.md` chính thức.  
> **Ngày kiểm chứng nguồn ngoài:** 2026-07-27.  
> **Phạm vi:** dataset → lọc corpus → parse hierarchy → 9 relation → temporal → domain tagging P1 → embedding → Neo4j/vector index/smoke test.  
> **Không thuộc PoC:** LangGraph/agent, Intake/Router/Specialist/Verifier/Communicator, UI, tài khoản, structured tables của Bước 7; huấn luyện/merge/deploy Legal LoRA/QLoRA.

### Điều chỉnh đã khóa sau rà soát

1. Runtime dùng canonical model `contextboxai/halong_embedding` tại SHA `b57776031035f70ed2030d2e35ecc533eb0f8f71`; manifest vẫn lưu alias cũ `hiieu/halong_embedding`.
2. Dimension cố định 768, `truncate_dim=None`; không triển khai gợi ý 256-D.
3. PoC tạo đúng một vector index `idx_phienban`. `idx_hanhvi` và `idx_fallback` là `OUT_OF_SCOPE/NOT_TESTED`, không tạo index rỗng.
4. `PhienBan` chỉ có incoming `CO_PHIEN_BAN` từ `Dieu` hoặc `Khoan`; không dùng `PhienBan-[:THUOC]->Dieu`.
5. Bước 3 mới là điểm audit tích lũy đủ 9 relation; Bước 2 không được chấm `CO_PHIEN_BAN`/`CHUYEN_TIEP` trước khi chúng được materialize.
6. Retrieval phải lấy candidate rộng rồi mới lọc temporal/domain, quy về identity pháp lý và dedupe; không lấy raw top-5 `PhienBan` rồi mới lọc.
7. Runtime gate chỉ có hiệu lực khi đã đóng băng hardware manifest và có ít nhất 200 phép đo warm; p95 trên 20 query đã bị loại.
8. Bước 4 P1 dùng baseline Ollama `qwen3:8b` không adapter. Legal LoRA là future improvement sau baseline GraphRAG/tools, không nằm trong effort hoặc GO/NO-GO của PoC này.

## 1. Tóm tắt hiểu kiến trúc

Hệ thống là một Q&A pháp luật Việt Nam có tầng agent dùng chung một **Temporal Legal Graph** trong Neo4j. Agent không lấy một đoạn gần nghĩa rồi trả lời ngay; vector search chỉ tìm điểm vào, graph traversal kéo quan hệ pháp lý liên quan, còn temporal filter chọn đúng phiên bản tại mốc sự việc. Tầng dữ liệu vì vậy phải chứng minh được bốn đặc tính trước khi nối agent: corpus 3 domain đủ và sạch; hierarchy Điều/Khoản/Điểm đáng tin; các cạnh pháp lý không làm hỏng tính toàn vẹn graph; phiên bản và vector index truy vấn được đúng mốc thời gian.

Graph có 6 label lõi `VanBan`, `Dieu`, `Khoan`, `Diem`, `PhienBan`, `KhaiNiem` và đúng 9 relation cố định `THUOC`, `CO_PHIEN_BAN`, `SUA_DOI`, `BAI_BO`, `THAY_THE`, `HUONG_DAN`, `DAN_CHIEU`, `CHUYEN_TIEP`, `DINH_NGHIA`. `Dieu/Khoan/Diem` giữ identity; nguyên văn và embedding nằm ở `PhienBan`. Hai label phụ `HanhViGT` và `ChunkFallback` phục vụ retrieval, không làm thay đổi “6 node lõi”. Với 3 domain sâu, lao động cần traversal chuỗi hướng dẫn, đất đai cần hai mốc thời gian và điều khoản chuyển tiếp, giao thông cuối cùng cần bảng phạt có cấu trúc. PoC này không xây bảng phạt Bước 7, nên chỉ kiểm chứng retrieval legal-text giao thông qua `idx_phienban`; không tuyên bố sẵn sàng cho `HanhViGT`, tra mức phạt hoặc generalist fallback.

Nguồn chính là snapshot `tmquan/vbpl-vn`, nhưng 71% văn bản mang nhãn `Chưa phân loại`; do đó danh sách số hiệu lõi do người review vẫn là chuẩn bảo đảm “đúng-đủ”, còn bộ lọc nhiều lớp là công cụ khám phá và đo rủi ro lọt/sót. `structure_json` chỉ là document/section/paragraph/sentence, không thay parser pháp lý. `extracted_json` chỉ dùng làm tín hiệu đối chiếu ARTICLE/statute refs, không phải ground truth.

PoC chạy theo hai vòng để thất bại sớm:

1. **Thin slice 30–45 văn bản:** đủ 3 domain, 9 relation và 2 cặp temporal; dùng để khóa parser, schema, model và importer.
2. **Promotion 100–150 văn bản:** chỉ chạy sau khi thin slice qua gate; đây mới là corpus curated cuối của PoC.

Kết quả cuối không phải một chatbot mà là bộ artefact tái lập được (`metadata.jsonl`, `nodes*.jsonl`, `edges*.jsonl`, manifest phiên bản, báo cáo metric/timing), một Neo4j sạch và một truy vấn Cypher vector+graph+temporal chạy đúng. Khi toàn bộ gate P0 đạt, kết quả chỉ đủ GO cho tích hợp retrieval graph của lao động/đất đai và legal-text smoke giao thông; specialist giao thông đầy đủ và generalist vẫn bị chặn bởi artefact ngoài phạm vi.

## 2. Phạm vi và nguyên tắc không tự đổi

- Neo4j-only; không thêm Qdrant/pgvector.
- Embedding dùng `contextboxai/halong_embedding@b57776031035f70ed2030d2e35ecc533eb0f8f71`, native 768 chiều, `truncate_dim=None`, tối đa 512 token gồm special tokens, bare text, không prefix `query:`/`passage:`.
- PoC chỉ tạo `idx_phienban`; `idx_hanhvi` và `idx_fallback` giữ trong kiến trúc đích nhưng không nằm trong acceptance của Bước 0–6 này.
- `PhienBan` luôn được sở hữu bởi đúng một `Dieu` hoặc `Khoan` qua incoming `CO_PHIEN_BAN`. `THUOC` chỉ dùng cho hierarchy `Diem→Khoan→Dieu→VanBan`.
- Chỉ 3 domain `lao_dong`, `giao_thong`, `dat_dai`; không đào sâu hình sự.
- Tên schema/field kỹ thuật tiếng Việt không dấu, snake_case; nguyên văn pháp lý tiếng Việt có dấu; ngày ISO `YYYY-MM-DD`.
- Metadata lấy từ cột top-level của parquet; không lấy từ `structure_json.meta`.
- Cold acquisition tải đúng artifact đã pin vào cache; từ profile trở đi phải chạy được với local snapshot/offline mode.
- Không làm Bước 7. Mọi nhu cầu `traffic_penalty_table.sqlite`, `labor_formulas.json`, `land_procedure_flows.json` được ghi là dependency vòng sau.
- Không train/merge/import LoRA. Qwen ở Bước 4 chỉ là inference có kiểm soát; adapter phải là một thí nghiệm hậu-v1 độc lập nếu sau này được duyệt.
- Không viết hoặc ngầm thay thế `roadmap.md`/`risk-compliance.md`.

## 3. Bảng kiểm chứng claim hiện hành

| Claim trong tài liệu | Kết quả tra cứu ngày 2026-07-27 | Khớp/lệch | Hành động cho PoC |
|---|---|---|---|
| `tmquan/vbpl-vn` có các cột cần dùng | Card pin tại revision `11c902856b7a389788853fdd39b4998a5effa490` có 30 cột, gồm toàn bộ `legal_area`, `doc_type`, `legal_type`, `scope`, `issuing_authority`, `issue_date`, `summary`, `markdown`, `structure_json`, `extracted_json`. `doc_number` hiện là `list<string>`, không phải scalar. [Card pin](https://huggingface.co/datasets/tmquan/vbpl-vn/blob/11c902856b7a389788853fdd39b4998a5effa490/README.md) | Khớp, có drift kiểu dữ liệu đáng chú ý | Pin revision; schema assertion trước xử lý; match số hiệu bằng membership trong list. |
| `legal_area = Chưa phân loại` chiếm 71% | 112.784/158.822 = 71,0%. Dòng mô tả hình dùng “~72%”, nhưng bảng thống kê chính xác là 71,0%. [Card pin](https://huggingface.co/datasets/tmquan/vbpl-vn/blob/11c902856b7a389788853fdd39b4998a5effa490/README.md) | Khớp | Không coi `legal_area` là nguồn recall duy nhất; bắt buộc audit Lớp 2 và near-miss. |
| 11.505 dòng `markdown = null` | Card ghi 11.505 dòng `shell_html`, còn 147.317 dòng có thân bài. [Card pin](https://huggingface.co/datasets/tmquan/vbpl-vn/blob/11c902856b7a389788853fdd39b4998a5effa490/README.md) | Khớp | Loại trước parse/embed nhưng giữ count trong source fingerprint để phát hiện chọn sai file/config/cache. |
| `summary` null toàn bộ | Viewer hiện báo `summary` có 0 lớp giá trị và các row preview đều null; card không công bố riêng `null_count`. [Viewer](https://huggingface.co/datasets/tmquan/vbpl-vn) | Khớp có điều kiện | Tuyệt đối không dùng `summary`; Bước 0 phải chạy `COUNT(summary IS NOT NULL)` trên parquet pin để xác nhận độc lập. |
| Có khoảng 25 `doc_type`; 1.792 VBHN | Viewer/card ghi 25 `doc_type`; `doc_type=van_ban_hop_nhat` có 1.792 dòng. `legal_type="Văn bản hợp nhất"` chỉ có 1.788, nên hai cách đếm không hoán đổi được. [Card pin](https://huggingface.co/datasets/tmquan/vbpl-vn/blob/11c902856b7a389788853fdd39b4998a5effa490/README.md) | Khớp với `doc_type`; có chênh 4 dòng nếu dùng `legal_type` | Filter bằng `doc_type`, đồng thời xuất báo cáo 4 dòng lệch. |
| Metadata của bản phân phối HF `vbpl-vn` khai báo CC-BY-4.0 | Header/card của bản phân phối ghi CC-BY-4.0; repo public. Điều này không tự chứng minh toàn bộ văn bản nguồn trên portal được tái cấp phép như vậy. [Repo pin](https://huggingface.co/datasets/tmquan/vbpl-vn/tree/11c902856b7a389788853fdd39b4998a5effa490) | Khớp ở mức declaration của bản phân phối, còn caveat nguồn | PoC lưu provenance/attribution và để `output_license` unset; không kết luận quyền tái phân phối khi `risk-compliance.md` chưa có. |
| `structure_json` là hierarchy pháp lý | Card mô tả đúng document → section → paragraph → sentence; median 1 paragraph/văn bản. `extracted_json` mới chứa entities/statute refs. [Card pin](https://huggingface.co/datasets/tmquan/vbpl-vn/blob/11c902856b7a389788853fdd39b4998a5effa490/README.md) | Claim cũ là lệch; blueprint-v2 hiện tại đã sửa đúng | Parser regex vẫn bắt buộc; `extracted_json` chỉ cross-check. |
| `undertheseanlp/UTS_VLC` có snapshot point-in-time tại 2026-06 | Repo public, license MIT. Revision `decbf8d7c0e1f18bdf1d4dcb429ff0fc322d4231`; split `2026` có 306 tài liệu: 1 Hiến pháp, 6 Bộ luật, 299 Luật; không có NĐ/TT. [Card pin](https://huggingface.co/datasets/undertheseanlp/UTS_VLC/blob/decbf8d7c0e1f18bdf1d4dcb429ff0fc322d4231/README.md) | Khớp về snapshot bổ trợ; không phải nguồn thẩm quyền tự cập nhật | Chỉ dùng split `2026` để cross-check tầng Luật tại mốc snapshot; temporal lịch sử và trạng thái sau mốc vẫn cần văn bản chính thức/VBHN. |
| `tmquan/anle-toaan-gov-vn` tồn tại, CC-BY-4.0 | Repo public, revision `44153ab7650f982f22c7afe716e32f3751821033`; 1.844 documents, nhưng chỉ 8 dòng được gắn `case_type=lao_dong`. CC-BY-4.0 chỉ phủ phần curation/structure/annotation/embedding; card yêu cầu kiểm điều khoản nguồn và lưu ý dữ liệu cá nhân. [Card pin](https://huggingface.co/datasets/tmquan/anle-toaan-gov-vn/blob/44153ab7650f982f22c7afe716e32f3751821033/README.md) | Tồn tại/license khớp; coverage lao động yếu | Không dùng trong Bước 0–6; chỉ ghi dependency cho eval vòng sau, không suy ra dataset đủ cho benchmark. |
| Canonical model ID là `contextboxai/halong_embedding` | URL `hiieu/halong_embedding` redirect sang canonical repo, head `b57776031035f70ed2030d2e35ecc533eb0f8f71`. [Model pin](https://huggingface.co/contextboxai/halong_embedding/tree/b57776031035f70ed2030d2e35ecc533eb0f8f71) | Model khớp, namespace cũ đã thành alias | Runtime dùng canonical ID + SHA; manifest ghi `legacy_requested_id=hiieu/halong_embedding`, resolved ID, SHA và hash từng artifact. |
| Halong = 768 chiều, max 512 token, không prefix | Card/config ghi 768-D, `max_seq_length=512`; prompt config rỗng và ví dụ chính thức encode query/doc bare text. License Apache-2.0. [Card](https://huggingface.co/contextboxai/halong_embedding/blob/b57776031035f70ed2030d2e35ecc533eb0f8f71/README.md), [prompt config](https://huggingface.co/contextboxai/halong_embedding/blob/b57776031035f70ed2030d2e35ecc533eb0f8f71/config_sentence_transformers.json) | Khớp | Assert runtime 768/512, `truncate_dim=None`, không prefix; chunk theo token gồm special tokens. |
| Neo4j 5 Community hỗ trợ vector index với cú pháp blueprint | Vector index GA từ 5.13; `CREATE VECTOR INDEX` có từ 5.15. Community dùng được index trên property `LIST<INTEGER \| FLOAT>`. Cú pháp `OPTIONS {indexConfig: {vector.dimensions, vector.similarity_function}}` còn hợp lệ ở 5.26. [Neo4j 5 docs](https://neo4j.com/docs/cypher-manual/5/indexes/semantic-indexes/vector-indexes/) | Khớp nếu pin đủ mới; “Neo4j 5+” là quá rộng | Pin `neo4j:5.26.28-community`, thêm `IF NOT EXISTS`; không dùng floating tag `5-community`. |
| Neo4j 5 là bản mới nhất | 5.26.28 là latest 5.x/LTS; latest overall là 2026.06.0. [Release archive](https://neo4j.com/release-notes/database/) | Lệch nếu gọi 5 là latest overall | Giữ 5.26.28 làm baseline PoC có chủ đích, không quảng bá là latest overall. |
| Vector sai dimension bị Neo4j reject khi insert | Neo4j đảm bảo vector sai dimension không được index và query sai dimension lỗi; việc ghi property list sai chiều không nhất thiết làm transaction fail. [Configuration semantics](https://neo4j.com/docs/cypher-manual/5/indexes/semantic-indexes/vector-indexes/#create-vector-indexes) | Lệch | Validate chiều/numeric/finite trước import; negative test 767 chiều phải bị validator chặn. |
| `db.index.vector.queryNodes` và `SHOW VECTOR INDEXES` còn dùng được | Đúng trên 5.26. Procedure chỉ bị deprecate từ Neo4j 2026.04; `SHOW VECTOR INDEXES` có `state`, `populationPercent`, `failureMessage`. [Neo4j docs](https://neo4j.com/docs/cypher-manual/5/indexes/semantic-indexes/vector-indexes/) | Khớp cho pin 5.26 | Giữ query blueprint trong PoC; cô lập query để nâng sang `SEARCH` về sau. |
| Python driver tương ứng | Latest `neo4j==6.2.0`, Python ≥3.10, chính thức hỗ trợ Neo4j 5.x. [Driver install/compatibility](https://neo4j.com/docs/python-manual/current/install/), [PyPI](https://pypi.org/project/neo4j/6.2.0/) | Blueprint chưa pin | Dùng driver 6.2.0; không cài package cũ `neo4j-driver`. |
| Driver Neo4j không nhận NumPy ndarray | Driver 6.2 ánh xạ ndarray thành nested list; claim này đã cũ. JSON chuẩn vẫn không serialize ndarray. [Driver data types](https://neo4j.com/docs/python-manual/current/data-types/) | Lệch | Vẫn gọi `.tolist()` vì JSONL và dùng `allow_nan=False`; không dựa vào driver để sửa dữ liệu. |
| Các thư viện mới nhất tương thích | Theo metadata: Python 3.12, `sentence-transformers==5.6.1`, `transformers==5.14.1`, `torch==2.13.0`, `numpy==2.5.1`, `datasets==5.0.0`, `neo4j==6.2.0`. Sentence Transformers yêu cầu `transformers>=4.41,<6`, `torch>=1.11`. [Sentence Transformers](https://pypi.org/project/sentence-transformers/5.6.1/), [Datasets](https://pypi.org/project/datasets/5.0.0/) | Tương thích theo metadata, chưa đủ để khẳng định parity số học | Smoke-test latest stack và baseline model-authored trước khi khóa lockfile. |

### Giới hạn của lượt verify này

Hugging Face Data Studio/DuckDB của split lớn không khởi tạo ổn định trong lượt khảo sát, nên chưa tải local một shard vài nghìn dòng để tự chạy `value_counts()`. Các số trên được đối chiếu trực tiếp với card pin và viewer hiện hành, không lấy lại từ tài liệu repo. Bước đầu tiên khi code phải tự quét parquet pin và ghi `profile.json`; nếu không tái lập được các count thì **dừng ở Bước 0**, không dùng số card làm ground truth.

## 4. Mâu thuẫn đã xử lý và dependency còn mở

### Đã xử lý trong plan v1.1

1. Invariant 768-D trong `CODEX.md` thắng gợi ý “bonus” 256-D của blueprint; validator hard-fail mọi vector khác 768.
2. Alias model cũ được thay bằng canonical ID + commit pin; đây là cùng artifact, không phải đổi công nghệ.
3. Schema relation thắng đoạn chunking mâu thuẫn: tuyệt đối không tạo `PhienBan-[:THUOC]->Dieu`.
4. Scope người dùng loại Bước 7, vì vậy acceptance có đúng một index `idx_phienban`; hai index còn lại được defer rõ ràng.
5. Sai dimension không được trông chờ Neo4j reject lúc ghi property; validator chặn trước import và DB có negative query test riêng.
6. Driver 6.2 có thể nhận ndarray, nhưng JSONL vẫn canonicalize float32 rồi `.tolist()` với `allow_nan=False`.
7. Bản đồ tài liệu trong `CODEX.md` dùng `docs/spec`, `docs/reference` và tự gọi mình là `CLAUDE.md`, trong khi repo hiện dùng `document/` và file người dùng chỉ định là `CODEX.md`. PoC dùng path thật, không tự sửa/rename các file bản đồ.

### Dependency còn cần người dùng

1. `audit-checklist-2026-07.md` và phần CR-1..CR-6 của `audit-findings-2026-07.md` không tồn tại trong toàn workspace đã rà soát; cần xác nhận chúng đã được merge hoặc cung cấp file.
2. Chưa có người sở hữu danh sách core/gold và ký legal review; thiếu reviewer thì chỉ kết luận pipeline feasibility, không kết luận accuracy.
3. Chưa có `reference_hardware.json`. Snapshot hiện thấy Windows + NVIDIA GeForce RTX 5060 8151 MiB, driver 596.49, nhưng còn thiếu CPU/RAM/CUDA/Python/Docker/Ollama manifest; mọi ngưỡng thời gian chỉ là target thông tin cho tới khi manifest đầy đủ được duyệt.
4. `risk-compliance.md` chưa tồn tại; corpus đầu ra không được gán license hoặc chia sẻ ra ngoài chỉ từ license declaration của mirror.

## 5. Thiết kế thực nghiệm và dữ liệu chuẩn

### 5.1 Ba cohort

| Cohort | Cỡ | Mục đích |
|---|---:|---|
| `profile_full` | toàn bộ 158.822 metadata row ở revision pin | Tái lập schema/count/value counts; không tải embedding có sẵn của dataset |
| `thin_slice` | 30–45 văn bản | Thất bại sớm; chứa đủ 3 domain, 2 cặp temporal và ít nhất 3 positive fixture cho mỗi relation |
| `curated_poc` | 100–150 văn bản duy nhất | Chạy lại toàn bộ Bước 1–6 và là kết quả PoC |

`thin_slice` là subset của `curated_poc`, không phải corpus thứ hai độc lập.

### 5.2 Gold set tối thiểu

- `core_documents.yaml`: danh sách số hiệu lõi do người có thẩm quyền review; phải chứa đủ hai cặp temporal.
- `filter_review.csv`: audit ban đầu 600 dòng trên sampling frame đóng băng:
  - 300 selected candidate, stratified theo predicted-domain × selection-layer;
  - 150 excluded row, stratified theo `unknown_nonhit`, `labeled_outside_allowlist`, `scope_excluded`;
  - 150 probability sample độc lập từ toàn eligible universe.
  Mỗi row lưu seed, frame size, inclusion probability và sample weight. Mẫu case-control chỉ đo precision/miss-rate theo stratum, không được gọi là global recall.
- `hierarchy_gold.jsonl`: ít nhất 30 văn bản, 10/domain, có VBHN, văn bản sửa đổi, bảng/list, Điều dài và OCR/markdown khó.
- `relations_gold.jsonl`: ít nhất 3 positive edge cho mỗi loại relation trên kết quả tích lũy Bước 1–3; `DAN_CHIEU` có tối thiểu 200 mention được gắn nhãn tay trên ít nhất 30 văn bản.
- `temporal_expected.yaml`: 20 expected query, 10/cặp temporal, gồm trước ngày hiệu lực, đúng ngày hiệu lực, sau ngày hiệu lực và control không bị thay thế.
- `retrieval_queries.yaml`: ít nhất 15 query có domain, `as_of_date` và expected Điều/Khoản identity, 5/domain; freeze cùng candidate corpus trước khi chỉnh chunk/rank. Query giao thông ở PoC chỉ kiểm graph legal text, không kiểm `HanhViGT` hay mức phạt.

Nếu chưa có người review gold set, PoC vẫn có thể chứng minh **pipeline kỹ thuật chạy**, nhưng không được kết luận (a), (b), (c) về accuracy/coverage.

### 5.3 Quy tắc đo

- Precision/recall/F1 dùng exact ID/span trên gold đóng băng; báo micro và macro theo domain.
- Mỗi gold set chia stratified `dev/test`; chỉ `dev` được dùng để sửa rule/prompt/chunk. `test` sealed tới lần đánh giá cuối; nếu xem test rồi sửa, phải version run và tạo holdout mới.
- Mọi tỷ lệ kèm tử số/mẫu số, không chỉ phần trăm.
- Báo confidence interval phù hợp và kích thước mẫu. Threshold trên gold nhỏ là engineering gate của PoC, không được diễn giải thành accuracy tổng quát cho toàn bộ pháp luật.
- Mọi random sample lưu seed và danh sách `doc_name`; không sample lại sau khi xem kết quả.
- Trước sampling phải materialize và sort stable ID; không dùng implicit streaming `shuffle()`.
- Mọi run có `run_id`, commit repo, dataset/model revision, lockfile hash, hardware, thời gian cold/warm.
- Một gate fail không được “pass có giải thích”; phải sửa rule rồi chạy lại toàn bộ gold, hoặc ghi **NO-GO**.

## 6. Kế hoạch Bước 0 → Bước 6

### Bước 0 — Profile dataset và lọc corpus

**Input**

- `tmquan/vbpl-vn` revision `11c902856b7a389788853fdd39b4998a5effa490`.
- `undertheseanlp/UTS_VLC` revision `decbf8d7c0e1f18bdf1d4dcb429ff0fc322d4231`, split `2026`.
- `poc/config/core_documents.yaml`, `filter_rules.yaml`.

**Output**

- `data/raw/poc/vbpl/<doc_name>.md`.
- `data/raw/poc/metadata.jsonl`.
- `build/poc/manifests/source_manifest.json`, `license_manifest.json`.
- `build/poc/reports/dataset_profile.json`.
- `build/poc/reports/filter_candidates.csv`, `filter_metrics.json`, `filter_near_misses.csv`.

**Script/tool dự kiến**

- Python 3.12; `datasets==5.0.0`, PyArrow + Polars, khóa cả dependency tree trong `poc/locks/data.lock`.
- `00_environment_smoke.py`, `01_profile_dataset.py`, `02_curate_corpus.py`.
- Acquisition chỉ allowlist 32 `documents-*.parquet` tại exact revision; reject `embed-*` và không clone/snapshot toàn repo 3,86 GB. Trước tải phải list filename/size/etag hoặc blob OID, kiểm free disk ≥2 lần tổng document shards, rồi scan local bằng column projection.
- Chỉ materialize markdown của ID đã chọn. Sau acquisition, profile/curation phải chạy offline trên local cache.

**Trình tự**

1. Inventory exact source files, tải/cache theo allowlist, ghi full SHA-256/etag/blob OID; sau đó mới assert đủ 30 cột và normalize `doc_number` thành list.
2. Tái tính toàn bộ `value_counts()` cho `legal_area`, `doc_type`, `scope`; count null cho `markdown`, `summary`, `confidence`.
3. Resolve seed bắt buộc trên **toàn bộ metadata trước khi lọc body**, phân loại `resolved_with_body`, `resolved_bodyless`, `ambiguous`, `not_found`.
4. `resolved_bodyless` là hard fail corpus riêng, không được tính thành `not_found`. Sau đó mới bỏ `markdown is null`; deep corpus yêu cầu `scope=trung_uong`, ngoại lệ phải có `approved_reason`.
5. Lớp 1: filter bằng allowlist nhãn thật, versioned trong config.
6. Lớp 2: chỉ trên `Chưa phân loại`, dùng `issuing_authority` + title keyword/rule; mỗi hit ghi rule nào kích hoạt.
7. Lớp 3 chỉ được chạy trong Bước 4; không âm thầm dùng LLM trong Bước 0.
8. Materialize/sort sampling frame theo stable ID, lấy đúng ba strata ở §5.2 rồi human review; dedupe theo `doc_name`, giữ multi-label domain.
9. Chạy thin slice trước, rồi promotion bắt buộc lên 100–150 nếu các gate sớm đạt.

**PASS/FAIL**

| Gate | PASS |
|---|---|
| Source fingerprint | Exact repo SHA; đúng 32 `documents-*.parquet`; rows=158.822; `markdown null/non-null=11.505/147.317`; `body_source.shell_html=11.505`; `Chưa phân loại=112.784`; distinct `doc_type=25`; `van_ban_hop_nhat=1.792`; `summary non-null=0`. UTS split 2026 có 306 rows và type count 1/6/299 |
| Provenance | 100% row curated có `hf_repo_id`, revision, file + etag/blob OID, source/api URL, `retrieved_at`, snapshot date, `doc_name`, `doc_number_list`, dataset hash, raw SHA-256, transform commit, selection rule, declared license + source URL và underlying-terms review status; `output_license` để unset |
| Core resolution | 100% số hiệu bắt buộc thuộc `resolved_with_body`; 0 `resolved_bodyless`, `ambiguous`, `not_found`; không thay bằng văn bản “gần giống” |
| Corpus | 100–150 văn bản duy nhất; tối thiểu 30 reviewed membership cho mỗi domain lao động, giao thông, đất đai; có đủ hai cặp temporal |
| Filter quality | Candidate precision trên sealed test ≥0,85. Recall test ≥0,95 toàn cục và ≥0,90/domain chỉ được kết luận khi có ≥50 positive membership/domain; thiếu power phải ghi `INCONCLUSIVE`, không suy diễn global recall |
| Exclusion audit | Weighted relevant-exclusion estimate và confidence interval được báo từ probability sample; chỉ PASS ngưỡng ≤0,05 khi sampling đủ power, nếu không ghi `INCONCLUSIVE` |
| Final review | 100% row final có `review_status=approved`; 0 row `markdown=null` |

Fingerprint lệch là `SOURCE_FINGERPRINT_MISMATCH` do sai file/config/cache và phải dừng; không gọi là “snapshot drift” vì revision đã bất biến. Fail core/provenance/final review thì dừng. Filter recall `INCONCLUSIVE` không chặn việc tạo corpus curated đã review, nhưng chặn mọi claim rằng bộ lọc tự động đạt recall toàn corpus.

**Rủi ro và phát hiện sớm**

- Nhãn 71% unknown: đo contribution và miss rate riêng của Lớp 2.
- Metadata trong `structure_json.meta` sai: test cố ý so top-level với nested và assert pipeline chỉ đọc top-level.
- `doc_number` là list: unit fixture có nhiều số hiệu.
- Chọn nhầm config/shard hoặc tải cả embedding: file allowlist + source fingerprint phải fail sớm; không dùng `main`.
- License chưa gom: raw data gitignored; manifest attribution bắt buộc; không phát hành corpus trước `risk-compliance.md`.

### Bước 1 — Parse hierarchy Điều/Khoản/Điểm

**Input**

- Markdown + metadata của `thin_slice`, sau đó `curated_poc`.
- `extracted_json` ARTICLE entities và `num_sentences` chỉ để diagnostic.
- `poc/gold/hierarchy_gold.jsonl`.

**Output**

- `build/poc/nodes.base.jsonl`.
- `build/poc/edges.hierarchy.jsonl`.
- `build/poc/reports/parse_metrics.json`, `parse_mismatches.csv`, `unparsed_lines.csv`.

**Script/tool dự kiến**

- Python regex/state machine; Unicode NFC; Pydantic/JSON Schema để validate.
- `03_parse_hierarchy.py`, `04_validate_hierarchy.py`.
- NetworkX `MultiDiGraph` cho validation trước Neo4j.

**Trình tự**

1. Chuẩn hóa newline/NFC nhưng giữ nguyên text và char span.
2. Parser state machine nhận heading Điều, sau đó Khoản/Điểm chỉ trong phạm vi Điều hiện tại; không match “Điều X” nằm giữa câu dẫn chiếu.
3. Không dùng Unicode range mơ hồ `[a-đ]`; grammar điểm phải là allowlist ký hiệu pháp lý được duyệt và có fixture cho ký hiệu sau `đ`.
4. Dùng convention cố định: `van_ban:<doc_name>`, `dieu:<doc_name>:<so>`, `khoan:<dieu_id>:<so>`, `diem:<khoan_id>:<ky_hieu>`. Mỗi Điều không có Khoản, hoặc mỗi Khoản nếu có, được đánh dấu làm `version_owner`.
5. Cross-check count/span với ARTICLE entities và `num_sentences`; mọi mismatch xuất report, không dùng entity để tự sửa gold.
6. Chạy thin slice, khóa grammar trên dev, rồi rerun nguyên vẹn trên 100–150 văn bản và sealed test.

**PASS/FAIL**

| Cấp | Precision | Recall | F1 tối thiểu |
|---|---:|---:|---:|
| `Dieu` | ≥0,995 | ≥0,995 | ≥0,995 |
| `Khoan` | ≥0,98 | ≥0,97 | ≥0,975 |
| `Diem` | ≥0,96 | ≥0,95 | ≥0,955 |

Ngoài ra:

- Parent assignment đúng ≥0,99.
- Text/span exactness ≥0,995 số ký tự non-whitespace trên gold.
- 0 duplicate ID; 0 `Dieu` không thuộc `VanBan`; 0 `Khoan` không thuộc `Dieu`; 0 `Diem` không thuộc `Khoan`.
- 100% mismatch với `extracted_json` được ghi report.
- Nếu một domain không đạt threshold riêng, toàn Bước 1 fail dù macro toàn cục đạt.

**Rủi ro và phát hiện sớm**

- Ordered list thường bị nhầm thành Khoản/Điểm: fixture negative từ phần “Căn cứ”, mục lục, bảng và phụ lục.
- Điều/Khoản dài >512 token: ghi token-length report và source offsets; relation đã khóa là owner `-[:CO_PHIEN_BAN]->PhienBan`, còn embedding window được xử ở Bước 5 mà không thêm node/relation.
- Markdown bảng/OCR vỡ: lưu `unparsed_lines.csv`, không sửa nguyên văn.
- `structure_json` tạo cảm giác parser đã có sẵn: test cấm dùng nó làm nguồn node hierarchy.

### Bước 2 — Build/audit relation phi-temporal và temporal candidate

**Input**

- `nodes.base.jsonl`, `edges.hierarchy.jsonl`.
- Metadata, `extracted_json.statute_refs`, markdown.
- `relations_gold.jsonl`, bộ rule keyword/cửa sổ ngữ cảnh có version.

**Output**

- `build/poc/nodes.concepts.jsonl`.
- `build/poc/edges.relations.jsonl`.
- `build/poc/reports/relation_metrics.json`.
- `build/poc/reports/dan_chieu_audit.csv`.
- `build/poc/reports/unresolved_references.jsonl`, `transition_candidates.jsonl`.

**Script/tool dự kiến**

- Python deterministic rules, regex + sentence windows; không LLM.
- `05_build_relations.py`, `06_audit_relations.py`.
- NetworkX referential-integrity/connected-component checks.

**Trình tự**

1. Chỉ cho phép 9 relation cố định trong schema.
2. `THUOC` lấy từ parser. Bước này materialize sáu relation `SUA_DOI`, `BAI_BO`, `THAY_THE`, `HUONG_DAN`, `DAN_CHIEU`, `DINH_NGHIA`.
3. `HUONG_DAN`, `THAY_THE`, `DINH_NGHIA` dùng heading/title/căn cứ và keyword có source span. Với `DINH_NGHIA`, materialize `KhaiNiem` bằng stable normalized-term ID nhưng giữ nguyên surface form/provenance; không merge hai thuật ngữ chỉ vì fuzzy-similar. `CHUYEN_TIEP` chỉ xuất candidate để legal review; Bước 3 mới materialize.
4. `SUA_DOI`/`BAI_BO` phân loại bằng động từ hiệu lực trong cửa sổ ±1 câu quanh reference.
5. `DAN_CHIEU`: đo riêng `statute_refs`, regex và union trên ≥200 mention; không mặc định extracted coverage tốt.
6. Reference đến văn bản ngoài curated corpus được ghi `unresolved_external`, không tạo dangling edge giả.
7. Với NĐ 168→NĐ 100, không tạo `THAY_THE` toàn văn; xử ở cấp Điều/phạm vi trong Bước 3.

**PASS/FAIL**

- Có ít nhất 3 edge gold đúng cho mỗi trong sáu relation do Bước 2 materialize; nếu corpus không chứa thì bổ sung văn bản trong trần 150, không tạo fixture giả.
- `THUOC`: precision=recall=1,00. `CO_PHIEN_BAN` và `CHUYEN_TIEP` chưa được chấm ở bước này.
- Năm relation keyword ngoài `DAN_CHIEU`: precision ≥0,95, recall ≥0,90 trên gold.
- `DAN_CHIEU` union: precision ≥0,95, recall ≥0,80; báo riêng recall của `statute_refs` và regex.
- 0 dangling edge, 0 duplicate edge theo khóa `(from_id, type, to_id, hieu_luc_tu, pham_vi)`.
- 100% edge có `source_doc_id`, rule version và source span/metadata evidence.
- `KhaiNiem` đã materialize phải có incoming `DINH_NGHIA`; integrity tích lũy cho `PhienBan` và đủ 9 relation được chấm sau Bước 3.

**Rủi ro và phát hiện sớm**

- Dẫn chiếu ẩn miss 10–20%: gate recall 0,80 và danh sách false negative là kết quả PoC, không che bằng confidence.
- Reference đúng nhưng target ngoài corpus: tách detection coverage khỏi materialization coverage.
- “Thay thế một phần”: negative assertion cấm edge toàn-văn NĐ 168→NĐ 100.
- Tên/số hiệu không resolve duy nhất: giữ candidate list và fail nếu tự chọn tùy ý.

### Bước 3 — Materialize `PhienBan` baseline và temporal layer cho hai cặp demo

**Input**

- Hai cặp bắt buộc: Luật Đất đai 2013→2024; NĐ 100→168.
- VBHN trong `vbpl-vn`, UTS_VLC split `2026`, văn bản chính thức và expected fixture được review.
- Nodes/edges Bước 1–2.

**Output**

- `build/poc/nodes.temporal.jsonl` — consolidated full node set sau khi merge base + concept + version, không phải delta.
- `build/poc/edges.temporal.jsonl`.
- `build/poc/reports/temporal_metrics.json`.
- `poc/gold/temporal_expected.yaml`.

**Script/tool dự kiến**

- Python date parser + diff có kiểm soát; không suy ngày hiệu lực từ `issue_date`.
- `07_build_temporal.py`, `08_validate_temporal.py`.

**Trình tự**

1. Tạo một `PhienBan` baseline chứa nguyên văn cho 100% `version_owner` từ Bước 1; ID ổn định là `phien_ban:<owner_id>:<source_doc_name>:<text_sha256_12>` để ngày hiệu lực được sửa mà không đổi identity. Mỗi `PhienBan` có đúng một incoming `CO_PHIEN_BAN`, mỗi owner được retrieval có ít nhất một phiên bản.
2. Extract `hieu_luc_tu` từ điều khoản hiệu lực và đối chiếu nguồn chính thức. Ngoài hai cặp demo, phiên bản chưa được xác minh ngày phải mang `temporal_status=unverified` và không được ngầm coi là luôn có hiệu lực.
3. Với Điều/Khoản được sửa trong hai cặp demo, tạo phiên bản temporal và đóng interval cũ theo quy ước half-open `[hieu_luc_tu, hieu_luc_den)`.
4. Review rồi materialize `CHUYEN_TIEP` cho Luật Đất đai cũ/mới trên các điều khoản demo.
5. Dựng sửa/bãi bỏ cấp Điều hoặc edge có `pham_vi` cho NĐ 100→168; giữ control ngoài đường bộ để chứng minh NĐ 100 không bị thay toàn văn.
6. Audit tích lũy đủ 9 relation, rồi chạy 20 boundary query từ fixture.

**PASS/FAIL**

- 100% `version_owner` có ít nhất một `PhienBan`; mỗi `PhienBan` có đúng một incoming `CO_PHIEN_BAN`; `CO_PHIEN_BAN` precision=recall=1,00.
- 100% ngày hiệu lực/interval của các node demo có source URL và `review_status=approved`.
- 0 interval overlap cho cùng identity; 0 interval âm; mọi gap phải là expected explicit gap.
- 20/20 boundary query trả đúng phiên bản/đường chuyển tiếp.
- Mỗi cặp có ít nhất 10 expected cases, trong đó tối thiểu 2 case trước/sau boundary và 2 unaffected controls.
- Có đường `CHUYEN_TIEP` được review cho cặp Luật Đất đai.
- Kết quả tích lũy Bước 1–3 có ít nhất 3 edge gold cho mỗi trong 9 relation, 0 dangling/duplicate edge; mọi node lõi ngoài `KhaiNiem` đi được về đúng một `VanBan` qua hierarchy/version, còn `KhaiNiem` có incoming `DINH_NGHIA`.
- Không tồn tại `(:VanBan {NĐ168})-[:THAY_THE]->(:VanBan {NĐ100})` toàn văn; phần bị tác động phải được mô hình hóa ở cấp Điều/phạm vi.

**Rủi ro và phát hiện sớm**

- `issue_date` bị dùng nhầm làm ngày hiệu lực: unit test cố ý có hai ngày khác nhau.
- VBHN chỉ là một snapshot: manifest ghi mốc hợp nhất; không suy full lịch sử từ một VBHN.
- UTS_VLC không có NĐ/TT: cấm dùng nó để xác nhận NĐ 100/168.
- Phiên bản ngoài hai cặp chưa có ngày được review: giữ `temporal_status=unverified` và loại khỏi as-of correctness claim, không gán ngày giả từ `issue_date`.
- Temporal cấp Điều ngoài hai cặp chỉ được ghi “chưa phủ”, không tạo độ chính xác giả.

### Bước 4 — LLM-assisted domain tagging (P1)

**Input**

- Title candidate residual từ Bước 0 và text `Dieu/PhienBan` từ Bước 3.
- Gold multi-label ít nhất 180 item: 50/domain + 30 cross-domain.
- Ollama `qwen3:8b` không adapter. Snapshot hiện tại: Ollama ID `500a1f067a9f`, blob `sha256-a3de86cd1c132c822487ededd47a324c50491393e6565cd14bafa40d0b8e686f`, Qwen3 8.2B `Q4_K_M`, context length 40960, capabilities tools/thinking.

**Output**

- `build/poc/domain_tags.jsonl`.
- `build/poc/reports/domain_tagging_metrics.json`.
- Prompt/model revision/temperature/seed trong run manifest.

**Script/tool dự kiến**

- Qwen3 local qua Ollama runner cô lập; pin blob digest, Ollama version, quantization, Modelfile/chat template, stop tokens và `adapter=none`; JSON Schema + enum 3 domain; `do_sample=False`.
- `09_tag_domains.py`, `10_evaluate_tags.py`.

**PASS/FAIL**

- JSON/schema validity=1,00; 0 label ngoài allowlist.
- Macro-F1 ≥0,85 và recall từng domain ≥0,85.
- Exact label-set agreement giữa hai process cùng config ≥0,95 trên dev và sealed test.
- Fail hoặc không chạy: không block graph P0, nhưng **NO-GO cho automatic domain tags/generalist Layer 3**; PoC chỉ dùng document-level tag đã review và phải ghi giới hạn này.

**Rủi ro và phát hiện sớm**

- `summary` rỗng: classifier title chỉ nhận title, không prompt với field giả.
- Model/runner/chat template không pin: hash model artifact, prompt và config bắt buộc; temperature 0 hoặc seed không được coi là bảo đảm deterministic.
- Vô tình đưa LoRA vào Bước 4 làm thay đổi hai biến cùng lúc: manifest hard-fail nếu adapter khác `none`.
- Thiếu GPU: chạy sample gold trước; không chặn đường critical Bước 5–6.

### Bước 5 — Embedding pass

**Input**

- `nodes.temporal.jsonl`.
- Local snapshot của `contextboxai/halong_embedding@b57776031035f70ed2030d2e35ecc533eb0f8f71`; alias lịch sử chỉ lưu trong manifest.
- 15 retrieval query gold.

**Output**

- `build/poc/nodes.embedded.jsonl` — consolidated full node set; chỉ `PhienBan` thuộc scope retrieval có property embedding.
- `build/poc/reports/embedding_profile.json`, `retrieval_smoke_metrics.json`.
- `build/poc/manifests/model_manifest.json`, `embedding_input_manifest.json`, lockfile hash.

**Script/tool dự kiến**

- `sentence-transformers`, PyTorch; `11_embedding_smoke.py`, `12_embed_nodes.py`.
- Candidate latest stack, chưa được coi là lock production cho tới khi parity pass:

```text
Python 3.12.x
sentence-transformers==5.6.1
transformers==5.14.1
torch==2.13.0
numpy==2.5.1
datasets==5.0.0
neo4j==6.2.0
```

- Baseline bám provenance model: `sentence-transformers==3.0.1`, `transformers==4.41.2`, `torch==2.3.1`, `numpy==1.26.4`; `datasets`/`neo4j` giữ như trên. Chỉ ba package đầu là phiên bản được model card/commit xác nhận; Python/NumPy và bản CPU/CUDA phải được ghi riêng, không gọi là provenance chính xác.
- Tách `embed-baseline.lock` và `embed-latest.lock`; khóa Python patch, OS/arch, source/hash của wheel và chạy `pip check`.

**Trình tự**

1. Tải model một lần theo commit, ghi SHA-256/LFS OID từng file; các run đo load local snapshot với offline mode, `trust_remote_code=False`. Assert dimension=768, `max_seq_length=512`, prompt config rỗng, `truncate_dim=None`.
2. Khóa `embedding_text_policy_v1`: document input là source slice NFC/LF của chính legal unit, gồm heading/số của unit nhưng không thêm metadata ngoài văn bản; query input là query NFC/LF; không lowercase, word-segment hay thêm prefix. Lưu serialized text SHA-256.
3. Đếm token bằng tokenizer pin với `add_special_tokens=True`, `truncation=False`. Fixture 511/512/513 lưu text, token IDs và tokenizer revision; validator chặn `>512` **trước** `encode`.
4. Chunk policy giữ nguyên schema:
   - Điều không có Khoản dùng `Dieu-[:CO_PHIEN_BAN]->PhienBan`; Điều có Khoản dùng một `PhienBan` cho mỗi owner `Khoan`.
   - Nếu source slice nhỏ nhất vẫn >512 token, giữ full `PhienBan.text`, chia window deterministic theo paragraph→sentence→token, content limit suy từ tokenizer, overlap 64 token và source offsets ổn định.
   - Encode từng window, L2-normalize, lấy mean rồi L2-normalize thành một vector 768-D `window_mean_v1`; lưu window count/offsets. Không tạo node/relation chunk mới và không truncate full text.
5. Encode document/query bằng `model.encode(..., normalize_embeddings=True)` float32, `eval()`/inference mode, cùng batch size/device policy và không prefix.
6. Canonicalize vector thành `np.float32`, assert shape/finite, `.tolist()`, strict JSON với stable key/order/newline và `allow_nan=False`; hash JSONL.
7. Chạy baseline hai process để đo deterministic envelope, rồi so latest/baseline trong hai environment sạch trên cùng CPU/float32, thread count và frozen input manifest.
8. Bước 5 dùng exact brute-force cosine. Với query có ngày, loại `temporal_status=unverified`, filter đúng `as_of`, quy `PhienBan→Khoan?→Dieu`, dedupe identity bằng max score rồi mới lấy top-5; báo Recall@5 trên 15 query và throughput/peak RAM/VRAM.

**PASS/FAIL**

- 100% vector shape 768, numeric, finite; norm nằm trong `[0,999, 1,001]`.
- 0 embedding window vượt 512 token gồm special tokens; full `PhienBan.text` được giữ nguyên và mọi source slice dài có strategy/window offsets được ghi.
- JSON roundtrip giữ đúng 768 phần tử float32 (`np.array_equal` sau cast lại), 0 NaN/Infinity; file ordering/hash ổn định giữa hai run.
- Latest-vs-baseline: báo min/p01/median/mean cosine; mean ≥0,9999 và min ≥0,9990. Top-5 overlap được định nghĩa là `mean(|A∩B|/5)` với stable-ID tie-break và phải ≥0,90. Không đạt thì khóa baseline, không tuyên bố latest tương thích runtime hay semantic-equivalent.
- Exact retrieval functional smoke: ít nhất 12/15 query có expected Điều identity trong top-5. Cỡ mẫu này không đủ claim retrieval generalization.
- Warm embedding toàn `curated_poc` ≤60 phút chỉ là GO/NO-GO khi `reference_hardware.json` đã duyệt; đo ít nhất 3 run sau warm-up, synchronize GPU nếu có. Chưa có hardware manifest thì timing chỉ informational.

**Rủi ro và phát hiện sớm**

- 256-D Matryoshka làm lệch quyết định 768: validator hard fail.
- Chunk theo “~450 từ” không tương đương token: chỉ đếm bằng tokenizer thật, gồm special tokens.
- `window_mean_v1` có thể làm loãng tín hiệu ở đoạn dài: nếu exact retrieval regression vượt gate, kết luận NO-GO và đưa thay đổi node/schema chunk sang vòng kiến trúc; không quay lại silent truncation.
- CPU/GPU sai số nhỏ: không đòi byte-identical, dùng parity threshold.
- Driver có thể nhận ndarray nhưng JSONL không: luôn `.tolist()` và strict JSON.

### Bước 6 — Import Neo4j, vector index và smoke Cypher

**Input**

- `nodes.embedded.jsonl`, toàn bộ edge JSONL đã validate.
- Neo4j Community `5.26.28`; Python driver `6.2.0`.
- Expected vector-index set cố định: `{"idx_phienban"}`.

**Output**

- Neo4j volume PoC có thể xóa/tạo lại độc lập.
- `build/poc/reports/import_report.json`, `index_report.json`, `cypher_smoke_report.json`, `timings.json`.
- Cypher dự kiến: constraints, import, index, integrity queries, smoke query.

**Script/tool dự kiến**

- Docker Compose với `neo4j:5.26.28-community`; lúc khóa môi trường phải resolve và lưu repo digest, không chỉ giữ tag.
- Python driver async/sync đều được cho offline import; `13_import_neo4j.py`, `14_smoke_neo4j.py`.
- `MERGE` + `UNWIND` batch 500–1.000; uniqueness constraints trước import; index sau import.

**Trình tự**

1. Chạy validator 767/768 chiều ngoài DB; 767 phải bị chặn trước import.
2. Tạo uniqueness constraint cho mọi label được import.
3. Import node, rồi edge bằng `MERGE`; `hieu_luc_tu/hieu_luc_den` được ghi thành Neo4j native `DATE`, không so sánh string. Ghi count và latency mỗi batch.
4. Rerun import để test idempotency.
5. Tạo `idx_phienban` bằng cú pháp blueprint, thêm `IF NOT EXISTS`.
6. Không tạo `idx_hanhvi`/`idx_fallback`; report phải ghi `OUT_OF_SCOPE/NOT_TESTED`.
7. Inspect toàn bộ config bằng `SHOW VECTOR INDEXES YIELD *`; `IF NOT EXISTS` không được che index cũ sai dimension/label/property.
8. Chạy integrity Cypher, negative DB query với vector 767 chiều và positive `db.index.vector.queryNodes` với vector 768.
9. Sweep `candidate_k∈{20,50,100}`; sau ANN mới lọc domain + native date, loại temporal-unverified cho query có ngày, traverse cả `Dieu-CO_PHIEN_BAN` và `Khoan-CO_PHIEN_BAN` rồi `Khoan-THUOC-Dieu`, dedupe theo `Dieu` và `LIMIT 5`. `DAN_CHIEU` sang `pb2` phải dùng cùng `$as_of_date`.
10. So ANN với exact result Bước 5, chạy fixture đối kháng nơi phiên bản hết hiệu lực gần query hơn phiên bản hợp lệ, rồi chạy 20 temporal smoke case.

**PASS/FAIL**

- Node/edge count theo label/type trong Neo4j bằng chính xác JSONL manifest.
- 0 duplicate ID, 0 dangling edge, 0 relation ngoài allowlist.
- Rerun import không tăng node/edge count.
- `SHOW CONSTRAINTS` chứa đúng uniqueness constraint dự kiến. Tập vector-index name bằng chính xác `{"idx_phienban"}`; label/property là `PhienBan.embedding`, dimension=768, similarity=`cosine`, state=`ONLINE`, population=100%, failure message rỗng.
- Query 767 chiều phải lỗi tại DB; query 768 chiều chạy và trả node. Có sample retrievable cho cả 3 domain.
- 100% `PhienBan` cần embedding có list 768 số finite trước import.
- Ít nhất 12/15 retrieval smoke query đạt expected top-5; 20/20 temporal boundary query đúng.
- ANN-vs-exact mean Recall@5 ở đơn vị `Dieu` ≥0,95; chọn `candidate_k` nhỏ nhất đạt cả retrieval và latency gate, không hardcode raw top-5.
- Query demo §5 trả ít nhất một expected Điều, đúng `as_of_date`, không trả phiên bản hết hiệu lực.
- Warm import + index ≤30 phút. Query latency dùng warm-up riêng và ≥200 measured executions với concurrency cố định; báo riêng query-embedding và Cypher latency, p95 Cypher ≤2 giây trên reference hardware.
- Warm end-to-end Bước 0–6 trên cache, không tính human review/cold download, ≤4 giờ; mọi stage timing được ghi.

Hai runtime threshold cuối chỉ tham gia GO/NO-GO khi `reference_hardware.json` đã được duyệt; nếu chưa có, report timing nhưng trạng thái performance là `INCONCLUSIVE`.

**Rủi ro và phát hiện sớm**

- Floating Docker tag: cấm dùng.
- Vector sai chiều vẫn lưu nhưng không được index: pre-validator + count audit, không trông chờ DB reject.
- Tạo index trước import: integration test kiểm thứ tự event trong report.
- `idx_hanhvi` đòi Bước 7 và `idx_fallback` đòi generalist corpus: không tạo stub/index rỗng để làm đẹp checklist.
- Lấy raw top-5 rồi temporal-filter có thể mất recall vì Neo4j 5.26 không pre-filter trong vector index: bắt buộc candidate sweep và adversarial fixture.
- Neo4j Community là GPLv3/single-instance, không có SLA/backup/RBAC của Enterprise: ghi risk register, không suy ra production readiness.

## 7. Điều kiện GO/NO-GO

### GO cho data/graph integration trong phạm vi đã kiểm

Chỉ GO khi đồng thời:

- Bước 0 đạt source fingerprint, core resolution, provenance và final review. Nếu filter recall là `INCONCLUSIVE`, chỉ GO cho corpus curated thủ công, không GO cho claim filter automation.
- Bước 1 đạt threshold riêng cho Điều/Khoản/Điểm ở cả 3 domain.
- Kết quả tích lũy Bước 1–3 có đủ 9 relation trên gold, `DAN_CHIEU` recall ≥0,80 và graph integrity tuyệt đối.
- Bước 3 đạt baseline `PhienBan` coverage, 20/20 temporal expected và không model sai NĐ 168→100.
- Bước 5 đạt 768/512/no-prefix, strict JSON và Recall@5.
- Bước 6 import idempotent, đúng duy nhất `idx_phienban`, ANN-vs-exact đạt gate và query demo/temporal đúng. Runtime chỉ là gate nếu hardware manifest đã duyệt.
- Tất cả exception đều có người duyệt và được ghi vào manifest.

| Thành phần sau PoC | Trạng thái tối đa nếu tất cả gate đạt |
|---|---|
| Retrieval graph lao động | `GO_FOR_AGENT_INTEGRATION`, chưa gồm `labor_formulas.json` |
| Retrieval bitemporal đất đai | `GO_FOR_AGENT_INTEGRATION` cho hai cặp demo, chưa gồm `land_procedure_flows.json` |
| Giao thông legal-text | `SMOKE_PASS` qua `idx_phienban`; không được trả mức phạt |
| Specialist giao thông đầy đủ | `BLOCKED_STEP_7`: thiếu bảng phạt, `HanhViGT`, `idx_hanhvi` |
| Generalist fallback | `BLOCKED_OUT_OF_SCOPE`: thiếu generalist corpus, `ChunkFallback`, `idx_fallback` |
| Production/commercial readiness | `BLOCKED`: ngoài phạm vi và thiếu `risk-compliance.md` |

### NO-GO

- Thiếu người review/gold set: NO-GO cho claim accuracy, dù có thể tiếp tục sandbox kỹ thuật.
- Một P0 gate fail sau hai vòng sửa rule: NO-GO, không nối agent để che lỗi data bằng prompt.
- `window_mean_v1` không đạt retrieval gate: dừng trước import và đưa schema chunk mới sang vòng phê duyệt kiến trúc; không silent-truncate.
- License/provenance không ghi đủ: NO-GO cho chia sẻ corpus/demo bên ngoài.
- `risk-compliance.md` vẫn thiếu: có thể GO kỹ thuật local, nhưng NO-GO cho kết luận production/commercial compliance.

### GO có giới hạn P1

Nếu chỉ Bước 4 fail/được cắt, vẫn có thể GO theo bảng phạm vi trên bằng tag document đã review, nhưng NO-GO cho automatic Layer 3/generalist domain tagging. Giới hạn phải xuất hiện trong báo cáo cuối.

## 8. Cấu trúc thư mục đề xuất

Đây là cây **chỉ dành cho PoC**, không thay cây repo chính thức đang chờ `roadmap.md`.

```text
document/
  poc-plan.md

poc/
  README.md
  config/
    poc.yaml
    dataset_revisions.yaml
    core_documents.yaml
    filter_rules.yaml
    relation_rules.yaml
    domain_tagging.yaml
    embedding_text_policy.yaml
    reference_hardware.json
  locks/
    data.lock
    tagger.lock
    embed-baseline.lock
    embed-latest.lock
    neo4j.lock
  gold/
    filter_review.csv
    hierarchy_gold.jsonl
    relations_gold.jsonl
    temporal_expected.yaml
    retrieval_queries.yaml
  scripts/
    00_environment_smoke.py
    01_profile_dataset.py
    02_curate_corpus.py
    03_parse_hierarchy.py
    04_validate_hierarchy.py
    05_build_relations.py
    06_audit_relations.py
    07_build_temporal.py
    08_validate_temporal.py
    09_tag_domains.py
    10_evaluate_tags.py
    11_embedding_smoke.py
    12_embed_nodes.py
    13_import_neo4j.py
    14_smoke_neo4j.py
  cypher/
    constraints.cypher
    indexes.cypher
    integrity.cypher
    smoke.cypher
  neo4j/
    docker-compose.poc.yml
  THIRD_PARTY_NOTICES.md

data/
  raw/poc/                 # gitignored
  curated/poc/

build/poc/                 # generated, gitignored trừ report được chọn
  manifests/
  reports/
  nodes.base.jsonl
  nodes.concepts.jsonl
  nodes.temporal.jsonl
  nodes.embedded.jsonl
  edges.hierarchy.jsonl
  edges.relations.jsonl
  edges.temporal.jsonl

neo4j_data_poc/            # volume tách biệt, gitignored
```

## 9. Ước tính effort đã hiệu chỉnh

Một ngày công = 8 giờ tập trung. Bảng đầu là **engineering effort**; cold download/model không tính vào person-effort nhưng vẫn đo wall-clock. Legal labeling/adjudication được tách riêng vì có thể chạy song song và không nên giấu trong một ngày Bước 0.

| Hạng mục kỹ thuật | Engineering effort |
|---|---:|
| Khóa môi trường/revision + smoke dependency | 0,25 ngày |
| Bước 0 acquisition, profile và filter tooling | 0,75–1,25 ngày |
| Bước 1 parser + hierarchy gold audit | 0,75–0,90 ngày |
| Bước 2 relation + `DAN_CHIEU` audit | 0,75–1,00 ngày |
| Bước 3 hai cặp temporal + boundary fixtures | 1,00–1,25 ngày |
| Bước 4 `qwen3:8b` P1, không LoRA | 0,25–0,50 ngày |
| Bước 5 embedding/parity/retrieval smoke | 0,40–0,60 ngày |
| Bước 6 import/index/Cypher/timing | 0,50–0,75 ngày |
| Tổng hợp báo cáo go/no-go | 0,25 ngày |
| **Tổng engineering P0, không Bước 4** | **4,65–6,25 ngày công** |
| **Tổng engineering có Bước 4 P1** | **4,90–6,75 ngày công** |

| Kịch bản review pháp lý | Reviewer effort | Tổng team effort P0 |
|---|---:|---:|
| Core/gold đã được cung cấp và chỉ cần validate/adjudicate | 0,50–1,00 ngày | 5,15–7,25 ngày công |
| Phải tạo mới sampling labels, hierarchy/relation/temporal gold | 1,50–3,00 ngày | 6,15–9,25 ngày công |

Con số cũ 4,40–5,75 đã đánh giá thấp công review nên không còn dùng. Critical-path calendar vẫn có thể ở khoảng 4,65–6,25 ngày cho P0 nếu reviewer làm song song và trả quyết định đúng phiên; **không được tuyên bố tổng person-effort luôn nhỏ hơn 6,5–8,5 ngày** khi gold phải tạo mới. PoC vẫn ngắn hơn blueprint về engineering scope vì không làm Bước 7, temporal chỉ phủ hai cặp và chỉ tạo một vector index.

## 10. Báo cáo cuối PoC

PoC hoàn tất phải xuất một `poc_final_report.md/json` có:

1. Source fingerprint, revision/hash của mọi dataset/model/package/Docker image và local artifact.
2. Funnel lọc theo từng lớp, contribution của `Chưa phân loại`, weighted sampling estimate/confidence interval; metric thiếu power phải ghi `INCONCLUSIVE`.
3. Parser metric theo cấp và domain, cùng danh sách lỗi còn lại.
4. Count/precision/recall từng relation theo owner step; audit tích lũy đủ 9 relation và `statute_refs` vs regex vs union.
5. Kết quả 20 temporal boundary query.
6. Token/window distribution, embedding parity, exact Recall@5 và ANN-vs-exact Recall@5.
7. Node/edge count, đúng một vector index, constraint/index config, idempotency, smoke query và integrity result.
8. Cold/warm wall-clock, peak RAM/VRAM, engineering hours và reviewer hours thực tế so với ước tính.
9. Kết luận từng câu (a)–(d): `PASS`, `FAIL` hoặc `INCONCLUSIVE`; không dùng từ định tính thay số.
10. Quyết định theo từng hàng trong bảng §7, không gộp thành “GO cả 3 specialist”; kèm limitation/dependency cho vòng agent.

## 11. Câu hỏi/quyết định cần người dùng duyệt trước khi code

Canonical embedding/768-D, schema `CO_PHIEN_BAN`, một `idx_phienban`, Neo4j/driver pin, ID convention, promotion 100–150 và Qwen baseline `qwen3:8b` không adapter đã được khóa trong v1.1; không còn là câu hỏi mở. Chỉ còn:

1. Hai file audit 07/2026 đang ở đâu? Nếu không còn, người dùng có xác nhận CR-1..CR-6 đã được merge đầy đủ vào các doc hiện tại không?
2. Ai cung cấp/duyệt `core_documents.yaml`, hierarchy/relation/temporal gold và ký `review_status=approved`? Không có reviewer thì có chấp nhận kết quả chỉ là feasibility kỹ thuật không?
3. Phần còn thiếu của máy tham chiếu là gì (CPU/RAM, CUDA/Python/Docker/Ollama version, thread/concurrency), và snapshot GPU hiện tại có phải máy chạy chính thức không? Nếu chưa khóa đủ, có chấp nhận performance=`INCONCLUSIVE` và chỉ chấm functional gates không?
4. Bước 4 P1 có được phép defer hoàn toàn khỏi critical path không? Nếu chạy thì model đã khóa là `qwen3:8b` không adapter; không còn quyết định LoRA trong PoC.
5. Có cho phép cache local gitignored các document shards/raw markdown và chỉ commit manifest/report không? Ai chịu trách nhiệm review điều khoản nguồn, `output_license` và GPLv3/Community caveat trước khi chia sẻ demo ra ngoài?
6. Có duyệt baseline v1.1 gồm limited GO ở §7 và effort đã hiệu chỉnh ở §9 không? Duyệt plan đồng nghĩa duyệt các engineering threshold; legal reviewer vẫn phải ký gold trước sealed test.

---

**Điểm dừng:** sau khi file này được duyệt và các blocker bắt buộc ở mục 11 được trả lời mới bắt đầu tạo code PoC. Qwen3 P1 có thể được defer; Legal LoRA không thuộc PoC; audit provenance, reviewer/core gold và chính sách lưu dữ liệu không được bỏ qua.
