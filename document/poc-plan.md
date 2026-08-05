# Kế hoạch PoC — Bước 0 đến Phase 12 Bounded Intake Case File

> **Trạng thái hiện hành 02/08/2026:** phần thân tài liệu giữ nguyên lịch sử
> các gate từ Phase 0–7.5; các phase sau đã nối thêm deterministic verifier,
> specialist lao động, clarification, phân loại yêu cầu, trích xuất fact số,
> tách `narrative_raw`/`question` và Case File context. Phase 12 đã đạt negative
> `4/4`, dev `3/3`, stability `3/3`, sealed one-shot `3/3` và cả ba replay;
> quyết định hiện hành là `GO_NEXT_CASE_FILE_CONTEXT_EXTENSION`, claim bị chặn
> ở `TECHNICAL_PASS_FOR_CASE_FILE_CONTEXT_ON_BOUNDED_INTAKE`. Full multi-agent,
> production readiness và legal sign-off vẫn chưa được phép.
>
> Phase 7 từng `NO_GO_PHASE_8`; Phase 7.5 bản đầu sealed `11/12`, sau đó
> remediation R4 đạt negative `12/12`, expanded seen `48/48`, dev `24/24` qua
> ba fresh run và replacement sealed one-shot `12/12`. Các kết quả đó vẫn là
> bằng chứng lịch sử, không bị ghi đè bởi trạng thái mới. Phase 5/6 đã migrate
> canonical embedding sang BGE-M3 1024-D ngày 29/07/2026; Phase 6 vẫn
> exact-local + Neo4j expansion, ANN shadow. Đây chưa phải `roadmap.md` chính
> thức.
>
> Phase 13 `Bounded Labor Intake Sufficiency + Initial Clarification` đã được
> lập kế hoạch trong `phase13-intake-sufficiency-clarification-plan.md`, trạng
> thái `PLANNED — NOT IMPLEMENTED`; chưa có kết quả hay claim Phase 13.

## Contract hiện hành 29/07/2026

Contract hiện hành trong `poc/config/embedding_text_policy.yaml`,
`poc/config/neo4j_import.yaml`, `poc/README.md` và hai completion report
Phase 5/6 là:

- canonical model:
  `BAAI/bge-m3@5617a9f61b028005a4858fdac845db406aefb181`;
- dense 1024-D, native context 8192, effective policy 512 token, bare text,
  không prefix, `truncate_dim=None`, `trust_remote_code=False`;
- HaLong 768-D chỉ còn là baseline lịch sử, được giữ ở
  `poc/config/embedding_baseline_halong_2026-07-28.yaml` và các mục được gắn
  nhãn lịch sử trong completion report;
- local exact matrix hiện là 10.350 × 1024; `idx_phienban` đã migrate 1024-D
  không reset volume; authoritative retrieval vẫn local exact, ANN vẫn shadow;
- sealed Phase 6 cũ không chạy lại. Bộ chọn model mới 12 sealed query chạy đúng
  một lần; 15 query cũ chỉ dùng exposed regression sau promotion.
> **Ngày kiểm chứng nguồn ngoài gần nhất:** 2026-07-29.
> **Phạm vi đã thực hiện:** dataset → lọc corpus → parse hierarchy → 9 relation
> → temporal → domain tagging P1 → embedding → Neo4j import/index/graph
> expansion → remediation retrieval exact-local → bounded
> `retrieval_evidence` → deterministic verification → specialist lao động →
> clarification → bounded Intake Phase 9–12 → Case File context.
> **Extension kế tiếp được phép lập kế hoạch:** Intake sufficiency/checklist và
> bounded initial clarification; sau đó mới isolated Triage/Router đọc Case
> File đã đóng.
> **Chưa thực hiện:** second domain, Router/Aggregator/Communicator hoàn chỉnh,
> full multi-agent orchestration, tài khoản, production UI,
> penalty/formula/procedure structured tables; huấn luyện/merge/deploy Legal
> LoRA/QLoRA.

### Điều chỉnh đã khóa sau rà soát

1. Runtime dùng canonical model `BAAI/bge-m3` tại SHA
   `5617a9f61b028005a4858fdac845db406aefb181`.
2. Dimension cố định 1024, effective 512/native 8192 token,
   `truncate_dim=None`; không dùng sparse/multi-vector trong Phase 5/6 hiện tại.
3. PoC đã tạo đúng một vector index `idx_phienban`. Trong remediation, index này
   được giữ để kiểm chứng/shadow diagnostic, không phải retrieval authoritative.
   `idx_hanhvi` và `idx_fallback` từ blueprint cũ không thuộc schema hiện
   hành; không tạo index rỗng.
4. `PhienBan` chỉ có incoming `CO_PHIEN_BAN` từ `Dieu` hoặc `Khoan`; không dùng `PhienBan-[:THUOC]->Dieu`.
5. Bước 3 mới là điểm audit tích lũy đủ 9 relation; Bước 2 không được chấm `CO_PHIEN_BAN`/`CHUYEN_TIEP` trước khi chúng được materialize.
6. Contract ANN candidate-rộng rồi postfilter của v1.1 đã thất bại trên dev.
   Remediation dùng filter-first exact cosine trên artefact local đã hash-lock,
   quy về identity pháp lý và dedupe; Neo4j ANN chỉ là shadow diagnostic.
7. Runtime gate chỉ có hiệu lực khi đã đóng băng hardware manifest và có ít nhất 200 phép đo warm; p95 trên 20 query đã bị loại.
8. Bước 4 P1 dùng baseline Ollama `qwen3:8b` không adapter. Legal LoRA là future improvement sau baseline GraphRAG/tools, không nằm trong effort hoặc GO/NO-GO của PoC này.
9. Không thêm vector database/service. `local_exact_vectorized` là backend
   authoritative, `neo4j_exact` là conformance oracle,
   `neo4j_ann` là shadow diagnostic, và Neo4j vẫn là graph database duy nhất.

## 1. Tóm tắt hiểu kiến trúc

Hệ thống đích là một Q&A pháp luật Việt Nam có tầng agent dùng chung một
**Temporal Legal Graph** trong Neo4j. Retrieval chỉ tìm điểm vào; graph
traversal kéo quan hệ pháp lý liên quan, còn temporal filter chọn đúng phiên
bản tại mốc sự việc. Kết quả Phase 6 cho thấy không nên buộc Neo4j 5.26 ANN
kiêm retrieval authoritative ở quy mô PoC: tầng retrieval remediation dùng
exact cosine vectorized trên artefact Phase 5 đã hash-lock, sau đó mới chuyển
stable Điều IDs sang Neo4j để expansion. Tầng dữ liệu vì vậy phải chứng minh
được corpus, hierarchy, relation/temporal integrity, exact retrieval và graph
expansion độc lập trước khi nối agent.

Graph có đúng 6 label lõi `VanBan`, `Dieu`, `Khoan`, `Diem`, `PhienBan`,
`KhaiNiem` và đúng 9 relation cố định `THUOC`, `CO_PHIEN_BAN`, `SUA_DOI`,
`BAI_BO`, `THAY_THE`, `HUONG_DAN`, `DAN_CHIEU`, `CHUYEN_TIEP`,
`DINH_NGHIA`. `Dieu/Khoan/Diem` giữ identity; nguyên văn và embedding nằm ở
`PhienBan`. `HanhViGT` và `ChunkFallback` không thuộc schema Phase 0–6. Với 3
domain sâu, lao động cần traversal chuỗi hướng dẫn, đất đai cần temporal
resolution và điều khoản chuyển tiếp, còn giao thông hiện chỉ kiểm legal text.
PoC này không xây bảng phạt Bước 7, nên chỉ kiểm chứng retrieval legal-text
giao thông bằng local exact rồi controlled expansion trong Neo4j;
`idx_phienban` chỉ là shadow diagnostic. Không tuyên bố sẵn sàng tra mức phạt
hoặc generalist fallback.

Nguồn chính là snapshot `tmquan/vbpl-vn`, nhưng 71% văn bản mang nhãn `Chưa phân loại`; do đó danh sách số hiệu lõi do người review vẫn là chuẩn bảo đảm “đúng-đủ”, còn bộ lọc nhiều lớp là công cụ khám phá và đo rủi ro lọt/sót. `structure_json` chỉ là document/section/paragraph/sentence, không thay parser pháp lý. `extracted_json` chỉ dùng làm tín hiệu đối chiếu ARTICLE/statute refs, không phải ground truth.

PoC chạy theo hai vòng để thất bại sớm:

1. **Thin slice 30–45 văn bản:** đủ 3 domain, 9 relation và 2 cặp temporal; dùng để khóa parser, schema, model và importer.
2. **Promotion 100–150 văn bản:** chỉ chạy sau khi thin slice qua gate; đây mới là corpus curated cuối của PoC.

Kết quả cuối không phải một chatbot mà là bộ artefact tái lập được
(`metadata.jsonl`, `nodes*.jsonl`, `edges*.jsonl`, vector matrix/index local,
manifest phiên bản, báo cáo metric/timing), một Neo4j sạch và một pipeline
retrieval-authoritative → graph+temporal expansion chạy đúng. Khi toàn bộ gate
remediation đạt, kết quả chỉ đủ GO cho tích hợp retrieval graph của lao
động/đất đai và legal-text smoke giao thông; specialist giao thông đầy đủ và
generalist vẫn bị chặn bởi artefact ngoài phạm vi.

## 2. Phạm vi và nguyên tắc không tự đổi

- Neo4j là graph database duy nhất; không thêm Qdrant/pgvector hoặc vector
  service riêng. Artefact ma trận exact local là output hash-lock của Phase 5,
  không phải database thứ hai.
- Embedding dùng
  `BAAI/bge-m3@5617a9f61b028005a4858fdac845db406aefb181`, dense 1024
  chiều, native context 8192 nhưng policy effective tối đa 512 token gồm
  special tokens, `truncate_dim=None`, bare text, không prefix
  `query:`/`passage:` và không dùng sparse/ColBERT head.
- PoC chỉ tạo `idx_phienban`; index này là shadow/conformance asset trong
  remediation. `idx_hanhvi` và `idx_fallback` không thuộc schema hiện hành;
  mọi index/node mới ở phase sau cần quyết định schema, provenance, fixture và
  gate riêng.
- `PhienBan` luôn được sở hữu bởi đúng một `Dieu` hoặc `Khoan` qua incoming `CO_PHIEN_BAN`. `THUOC` chỉ dùng cho hierarchy `Diem→Khoan→Dieu→VanBan`.
- Chỉ 3 domain `lao_dong`, `giao_thong`, `dat_dai`; không đào sâu hình sự.
- Tên schema/field kỹ thuật tiếng Việt không dấu, snake_case; nguyên văn pháp lý tiếng Việt có dấu; ngày ISO `YYYY-MM-DD`.
- Metadata lấy từ cột top-level của parquet; không lấy từ `structure_json.meta`.
- Cold acquisition tải đúng artifact đã pin vào cache; từ profile trở đi phải chạy được với local snapshot/offline mode.
- Phase 7 đã hoàn tất ở mức bounded smoke và giữ nguyên kết quả
  `NO_GO_PHASE_8`. Phase 7.5 chỉ được thêm isolated `retrieval_evidence`
  subgraph theo plan riêng; không được lén mở Intake/Router/Specialist,
  LegalOpinion hay final-answer generation. Mọi nhu cầu
  `traffic_penalty_table.sqlite`, `labor_formulas.json`,
  `land_procedure_flows.json` vẫn là dependency vòng sau.
- Không train/merge/import LoRA. Qwen ở Bước 4 chỉ là inference có kiểm soát; adapter phải là một thí nghiệm hậu-v1 độc lập nếu sau này được duyệt.
- Không viết hoặc ngầm thay thế `roadmap.md`/`risk-compliance.md`.

## 3. Bảng kiểm chứng claim hiện hành

| Claim trong tài liệu | Kết quả tra cứu đến 2026-07-29 | Khớp/lệch | Hành động cho PoC |
|---|---|---|---|
| `tmquan/vbpl-vn` có các cột cần dùng | Card pin tại revision `11c902856b7a389788853fdd39b4998a5effa490` có 30 cột, gồm toàn bộ `legal_area`, `doc_type`, `legal_type`, `scope`, `issuing_authority`, `issue_date`, `summary`, `markdown`, `structure_json`, `extracted_json`. `doc_number` hiện là `list<string>`, không phải scalar. [Card pin](https://huggingface.co/datasets/tmquan/vbpl-vn/blob/11c902856b7a389788853fdd39b4998a5effa490/README.md) | Khớp, có drift kiểu dữ liệu đáng chú ý | Pin revision; schema assertion trước xử lý; match số hiệu bằng membership trong list. |
| `legal_area = Chưa phân loại` chiếm 71% | 112.784/158.822 = 71,0%. Dòng mô tả hình dùng “~72%”, nhưng bảng thống kê chính xác là 71,0%. [Card pin](https://huggingface.co/datasets/tmquan/vbpl-vn/blob/11c902856b7a389788853fdd39b4998a5effa490/README.md) | Khớp | Không coi `legal_area` là nguồn recall duy nhất; bắt buộc audit Lớp 2 và near-miss. |
| 11.505 dòng `markdown = null` | Card ghi 11.505 dòng `shell_html`, còn 147.317 dòng có thân bài. [Card pin](https://huggingface.co/datasets/tmquan/vbpl-vn/blob/11c902856b7a389788853fdd39b4998a5effa490/README.md) | Khớp | Loại trước parse/embed nhưng giữ count trong source fingerprint để phát hiện chọn sai file/config/cache. |
| `summary` null toàn bộ | Viewer hiện báo `summary` có 0 lớp giá trị và các row preview đều null; card không công bố riêng `null_count`. [Viewer](https://huggingface.co/datasets/tmquan/vbpl-vn) | Khớp có điều kiện | Tuyệt đối không dùng `summary`; Bước 0 phải chạy `COUNT(summary IS NOT NULL)` trên parquet pin để xác nhận độc lập. |
| Có khoảng 25 `doc_type`; 1.792 VBHN | Viewer/card ghi 25 `doc_type`, nhưng scan đủ 32 shard đã pin và xác minh SHA-256 ngày 27/07/2026 cho **28 giá trị distinct**; ba nhãn hiếm dễ bị bỏ sót là `nghi_dinh_thu` (2), `ban_ghi_nho` (2), `thoa_thuan` (1). `doc_type=van_ban_hop_nhat` có 1.792 dòng. `legal_type="Văn bản hợp nhất"` chỉ có 1.788, nên hai cách đếm không hoán đổi được. [Card pin](https://huggingface.co/datasets/tmquan/vbpl-vn/blob/11c902856b7a389788853fdd39b4998a5effa490/README.md) | Card lệch với Parquet pin; fingerprint thực tế là 28. Có chênh 4 dòng nếu dùng `legal_type` | Gate bằng scan Parquet `doc_type distinct=28`; filter bằng `doc_type`, đồng thời xuất báo cáo 4 dòng lệch. |
| Metadata của bản phân phối HF `vbpl-vn` khai báo CC-BY-4.0 | Header/card của bản phân phối ghi CC-BY-4.0; repo public. Điều này không tự chứng minh toàn bộ văn bản nguồn trên portal được tái cấp phép như vậy. [Repo pin](https://huggingface.co/datasets/tmquan/vbpl-vn/tree/11c902856b7a389788853fdd39b4998a5effa490) | Khớp ở mức declaration của bản phân phối, còn caveat nguồn | PoC lưu provenance/attribution và để `output_license` unset; không kết luận quyền tái phân phối khi `risk-compliance.md` chưa có. |
| `structure_json` là hierarchy pháp lý | Card mô tả đúng document → section → paragraph → sentence; median 1 paragraph/văn bản. `extracted_json` mới chứa entities/statute refs. [Card pin](https://huggingface.co/datasets/tmquan/vbpl-vn/blob/11c902856b7a389788853fdd39b4998a5effa490/README.md) | Claim cũ là lệch; blueprint-v2 hiện tại đã sửa đúng | Parser regex vẫn bắt buộc; `extracted_json` chỉ cross-check. |
| `undertheseanlp/UTS_VLC` có snapshot point-in-time tại 2026-06 | Repo public, license MIT. Revision `decbf8d7c0e1f18bdf1d4dcb429ff0fc322d4231`; split `2026` có 306 tài liệu: 1 Hiến pháp, 6 Bộ luật, 299 Luật; không có NĐ/TT. [Card pin](https://huggingface.co/datasets/undertheseanlp/UTS_VLC/blob/decbf8d7c0e1f18bdf1d4dcb429ff0fc322d4231/README.md) | Khớp về snapshot bổ trợ; không phải nguồn thẩm quyền tự cập nhật | Chỉ dùng split `2026` để cross-check tầng Luật tại mốc snapshot; temporal lịch sử và trạng thái sau mốc vẫn cần văn bản chính thức/VBHN. |
| `tmquan/anle-toaan-gov-vn` tồn tại, CC-BY-4.0 | Repo public, revision `44153ab7650f982f22c7afe716e32f3751821033`; 1.844 documents, nhưng chỉ 8 dòng được gắn `case_type=lao_dong`. CC-BY-4.0 chỉ phủ phần curation/structure/annotation/embedding; card yêu cầu kiểm điều khoản nguồn và lưu ý dữ liệu cá nhân. [Card pin](https://huggingface.co/datasets/tmquan/anle-toaan-gov-vn/blob/44153ab7650f982f22c7afe716e32f3751821033/README.md) | Tồn tại/license khớp; coverage lao động yếu | Không dùng trong Bước 0–6; chỉ ghi dependency cho eval vòng sau, không suy ra dataset đủ cho benchmark. |
| Canonical model là BGE-M3 tại commit pin | Repo chính thức BAAI mô tả dense/sparse/multi-vector, vector dense 1024 chiều và context tới 8192 token; commit đã khóa là `5617a9f61b028005a4858fdac845db406aefb181`. [Model card](https://huggingface.co/BAAI/bge-m3), [commit pin](https://huggingface.co/BAAI/bge-m3/commit/5617a9f61b028005a4858fdac845db406aefb181), [paper](https://arxiv.org/abs/2402.03216) | Khớp | Phase 5/6 chỉ dùng dense head 1024-D, offline snapshot, `trust_remote_code=False`; effective 512 là policy PoC để giữ windowing/gate có kiểm soát, không phải giới hạn native của model. |
| HaLong 768-D là baseline lịch sử | Snapshot cũ vẫn được hash-lock và không bị xóa; kết quả so sánh frozen dev/sealed ngày 29/07/2026 cho BGE-M3 tốt hơn top-1 mà không giảm top-5 hay dated accuracy | Khớp với bằng chứng local Codex-assisted, không phải benchmark tổng quát | Giữ config/report HaLong cho provenance; không dùng làm runtime default hoặc current acceptance contract. |
| Neo4j 5 Community hỗ trợ vector index với cú pháp blueprint | Vector index GA từ 5.13; `CREATE VECTOR INDEX` có từ 5.15. Community dùng được index trên property `LIST<INTEGER \| FLOAT>`. Cú pháp `OPTIONS {indexConfig: {vector.dimensions, vector.similarity_function}}` còn hợp lệ ở 5.26. [Neo4j 5 docs](https://neo4j.com/docs/cypher-manual/5/indexes/semantic-indexes/vector-indexes/) | Khớp nếu pin đủ mới; “Neo4j 5+” là quá rộng | Pin `neo4j:5.26.28-community`, thêm `IF NOT EXISTS`; không dùng floating tag `5-community`. |
| Neo4j 5 là bản mới nhất | 5.26.28 là latest 5.x/LTS; latest overall là 2026.06.0. [Release archive](https://neo4j.com/release-notes/database/) | Lệch nếu gọi 5 là latest overall | Giữ 5.26.28 làm baseline PoC có chủ đích, không quảng bá là latest overall. |
| Vector sai dimension bị Neo4j reject khi insert | Neo4j đảm bảo vector sai dimension không được index và query sai dimension lỗi; việc ghi property list sai chiều không nhất thiết làm transaction fail. [Configuration semantics](https://neo4j.com/docs/cypher-manual/5/indexes/semantic-indexes/vector-indexes/#create-vector-indexes) | Lệch | Validate chiều/numeric/finite trước import; với contract hiện hành, negative 1023-D phải bị validator chặn và 1024-D phải chạy. |
| `db.index.vector.queryNodes` và `SHOW VECTOR INDEXES` còn dùng được | Đúng trên 5.26. Procedure chỉ bị deprecate từ Neo4j 2026.04; `SHOW VECTOR INDEXES` có `state`, `populationPercent`, `failureMessage`. [Neo4j docs](https://neo4j.com/docs/cypher-manual/5/indexes/semantic-indexes/vector-indexes/) | Khớp cho pin 5.26, nhưng procedure không nhận filter domain/temporal | Giữ query trong PoC như shadow diagnostic; không dùng làm retrieval authoritative sau khi dev gate đã chứng minh postfilter không đủ parity. |
| Neo4j 5.26 có thể tính exact cosine mà không dùng ANN index | `vector.similarity.cosine(a,b)` có từ 5.18; exhaustive search là exact và được tài liệu khuyến nghị cho tập nhỏ dù chậm hơn ANN. [Neo4j 5 vector functions](https://neo4j.com/docs/cypher-manual/5/functions/vector/) | Khớp; dev diagnostic 9/9, parity 1,0 | Dùng `neo4j_exact` làm conformance oracle độc lập, không làm authoritative runtime chính. |
| Neo4j mới có in-index vector filtering | `SEARCH ... WHERE` có từ Neo4j 2026.01; filter property phải được khai báo trong vector index, `IN` có từ 2026.06. [Neo4j SEARCH](https://neo4j.com/docs/cypher-manual/current/clauses/search/) | Có thể là hướng scale tương lai, không tương thích trực tiếp với pin 5.26 và `domain_labels` list hiện tại | Chỉ mở compatibility spike riêng sau remediation; phải pin image/digest mới, remodel filter properties, re-import và so với exact oracle trước khi promote. |
| Python driver tương ứng | Latest `neo4j==6.2.0`, Python ≥3.10, chính thức hỗ trợ Neo4j 5.x. [Driver install/compatibility](https://neo4j.com/docs/python-manual/current/install/), [PyPI](https://pypi.org/project/neo4j/6.2.0/) | Blueprint chưa pin | Dùng driver 6.2.0; không cài package cũ `neo4j-driver`. |
| Driver Neo4j không nhận NumPy ndarray | Driver 6.2 ánh xạ ndarray thành nested list; claim này đã cũ. JSON chuẩn vẫn không serialize ndarray. [Driver data types](https://neo4j.com/docs/python-manual/current/data-types/) | Lệch | Vẫn gọi `.tolist()` vì JSONL và dùng `allow_nan=False`; không dựa vào driver để sửa dữ liệu. |
| Các thư viện mới nhất tương thích | Theo metadata: Python 3.12, `sentence-transformers==5.6.1`, `transformers==5.14.1`, `torch==2.13.0`, `numpy==2.5.1`, `datasets==5.0.0`, `neo4j==6.2.0`. Sentence Transformers yêu cầu `transformers>=4.41,<6`, `torch>=1.11`. [Sentence Transformers](https://pypi.org/project/sentence-transformers/5.6.1/), [Datasets](https://pypi.org/project/datasets/5.0.0/) | Tương thích theo metadata, chưa đủ để khẳng định parity số học | Smoke-test latest stack và baseline model-authored trước khi khóa lockfile. |

### Giới hạn của lượt verify này

Hugging Face Data Studio/DuckDB của split lớn không khởi tạo ổn định trong lượt khảo sát, nên chưa tải local một shard vài nghìn dòng để tự chạy `value_counts()`. Các số trên được đối chiếu trực tiếp với card pin và viewer hiện hành, không lấy lại từ tài liệu repo. Bước đầu tiên khi code phải tự quét parquet pin và ghi `profile.json`; nếu không tái lập được các count thì **dừng ở Bước 0**, không dùng số card làm ground truth.

## 4. Mâu thuẫn đã xử lý và dependency còn mở

### Đã xử lý trong plan v1.1

1. Canonical BGE-M3 dense 1024-D trong `CODEX.md` và config thắng mọi mô tả
   HaLong/768-D lịch sử; validator hard-fail vector khác dimension từ config.
2. Model ID và commit được pin; snapshot/model/input manifest phải khớp trước
   mọi embed/import.
3. Schema relation thắng đoạn chunking mâu thuẫn: tuyệt đối không tạo `PhienBan-[:THUOC]->Dieu`.
4. Scope người dùng loại Bước 7, vì vậy acceptance có đúng một index
   `idx_phienban`; hai index phụ trong blueprint cũ đã bị loại khỏi contract,
   không được tạo ngầm.
5. Sai dimension không được trông chờ Neo4j reject lúc ghi property; validator chặn trước import và DB có negative query test riêng.
6. Driver 6.2 có thể nhận ndarray, nhưng JSONL vẫn canonicalize float32 rồi `.tolist()` với `allow_nan=False`.
7. Bản đồ tài liệu trong `CODEX.md` dùng `docs/spec`, `docs/reference` và tự gọi mình là `CLAUDE.md`, trong khi repo hiện dùng `document/` và file người dùng chỉ định là `CODEX.md`. PoC dùng path thật, không tự sửa/rename các file bản đồ.
8. Neo4j 5.26 ANN postfilter không đạt dev gate. Hướng remediation đã duyệt
   ngày 28/07/2026 dùng local exact vectorized làm authoritative retrieval,
   Neo4j exact làm oracle và ANN làm shadow; không thêm vector database.

### Dependency còn cần người dùng

1. `audit-checklist-2026-07.md` và phần CR-1..CR-6 của `audit-findings-2026-07.md` không tồn tại trong toàn workspace đã rà soát; cần xác nhận chúng đã được merge hoặc cung cấp file.
2. Chưa có người sở hữu danh sách core/gold và ký legal review; thiếu reviewer thì chỉ kết luận pipeline feasibility, không kết luận accuracy.
3. `risk-compliance.md` chưa tồn tại; corpus đầu ra không được gán license hoặc
   chia sẻ ra ngoài chỉ từ license declaration của mirror.

`reference_hardware.json` hiện đã tồn tại và đã được dùng cho Phase 5/6 timing;
đây không còn là dependency mở. Mọi thay đổi máy/device/thread vẫn phải tạo
hardware manifest mới thay vì ghi đè kết quả cũ.

## 5. Thiết kế thực nghiệm và dữ liệu chuẩn

### 5.1 Ba cohort

| Cohort | Cỡ | Mục đích |
|---|---:|---|
| `profile_full` | toàn bộ 158.822 metadata row ở revision pin | Tái lập schema/count/value counts; không tải embedding có sẵn của dataset |
| `thin_slice` | 30–45 văn bản | Thất bại sớm; chứa đủ 3 domain, 2 cặp temporal và ít nhất 3 positive fixture cho mỗi relation |
| `curated_poc` | 100–150 văn bản duy nhất | Chạy lại toàn bộ Bước 1–6 và là kết quả PoC |

`thin_slice` là subset của `curated_poc`, không phải corpus thứ hai độc lập.
Ba hàng trên là **corpus cohorts** của Phase 0–6, không phải evaluation split
của agent. Phase 7.5 dùng bốn evaluation cohorts riêng
`seen_regression/dev/negative/replacement_sealed` theo §6-Bước 7.5.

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
- Phase 7.5 gold/manifest: toàn bộ Phase 7 case chỉ làm seen regression; dev,
  negative và replacement sealed mới phải tuân
  `eval-benchmark-plan.md` §2.1, không trộn vào `retrieval_queries.yaml` cũ.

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

## 6. Kế hoạch Bước 0 → Bước 7.5

### Bước 0 — Profile dataset và lọc corpus

**Kết quả triển khai local ngày 27/07/2026:** `TECHNICAL_PASS`. Pipeline đã
verify đúng 32 shard/revision và fingerprint khóa, resolve `8/8` văn bản lõi,
review đủ audit 600 dòng và proposal 150 dòng, sau đó materialize 146 văn bản
được duyệt (`lao_dong=47`, `giao_thong=50`, `dat_dai=49`). Hai cặp temporal đều
có mặt; lần chạy offline kế tiếp giữ nguyên curation hash và corpus hash. Audit
do cùng workflow Codex-assisted thực hiện nên filter quality vẫn
`INCONCLUSIVE`; diagnostic sealed-test hiện dưới threshold
(`precision=0,7834`, `recall=0,6667`). Vì vậy chỉ GO sang Bước 1 với corpus đã
curate thủ công, không được claim bộ lọc tự động đạt coverage toàn dataset.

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
| Source fingerprint | Exact repo SHA; đúng 32 `documents-*.parquet`; rows=158.822; `markdown null/non-null=11.505/147.317`; `body_source.shell_html=11.505`; `Chưa phân loại=112.784`; distinct `doc_type=28` (scan đủ shard; card ghi 25); `van_ban_hop_nhat=1.792`; `summary non-null=0`. UTS split 2026 có 306 rows và type count 1/6/299 |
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

- Markdown + metadata của 146 văn bản `curated_poc`.
- `structure_json.sentences` chỉ để phân đoạn/đối chiếu char-span;
  `structure_json.meta/sections` bị cấm làm hierarchy.
- `extracted_json` chỉ để diagnostic.
- `poc/gold/hierarchy_gold.jsonl`.

**Output**

- `build/poc/hierarchy/nodes.base.jsonl`,
  `edges.hierarchy.jsonl`, `components.jsonl`.
- `embedded_provision_candidates.jsonl`, `unstructured_documents.csv`,
  `unparsed_spans.csv`, `hierarchy_review.csv`.
- `parse_metrics.json`, `parse_mismatches.csv`, `hierarchy_run.json`.

**Script/tool dự kiến**

- Python regex/state machine; Unicode NFC; Pydantic/JSON Schema để validate.
- `03_parse_hierarchy.py`, `04_validate_hierarchy.py`.
- NetworkX `MultiDiGraph` cho validation trước Neo4j.

**Trình tự**

1. Hard-fail nếu 146 ID, revision/hash, NFC hoặc một
   `structure_json.sentences[*].[char_start,char_end)` không khớp raw text.
   Không reflow newline/whitespace; offset là Unicode `[start,end)`.
2. Parser state machine nhận heading Điều, sau đó Khoản/Điểm chỉ trong phạm vi
   Điều hiện tại; theo dõi quote/amendment để không promote Điều được dẫn/chèn.
3. Không dùng Unicode range mơ hồ `[a-đ]`; grammar điểm phải là allowlist ký hiệu pháp lý được duyệt và có fixture cho ký hiệu sau `đ`.
4. Detect văn bản/quy chế kèm theo trước khi khóa sequence. Dùng
   `component_key=main|attached_NN`; Chương/Mục chỉ nằm trong `heading_path`.
5. Dùng convention cố định:
   `van_ban:<doc_name>`,
   `dieu:<doc_name>:<component_key>:<so>`,
   `khoan:<dieu_id>:<so>`,
   `diem:<khoan_id>:<ky_hieu>`.
6. Tài liệu không có Điều chỉ tạo `VanBan` với
   `hierarchy_status=unstructured_no_article`; không tạo Điều giả.
7. Candidate mơ hồ phải abstain và chỉ được override qua review YAML khớp
   template SHA-256.
8. Chạy dev 18 văn bản, full 146 văn bản, sau đó NetworkX `MultiDiGraph`
   validation; Phase 1 chỉ sinh `THUOC`.

**PASS/FAIL**

| Cấp | Precision | Recall | F1 tối thiểu |
|---|---:|---:|---:|
| `Dieu` | ≥0,995 | ≥0,995 | ≥0,995 |
| `Khoan` | ≥0,98 | ≥0,97 | ≥0,975 |
| `Diem` | ≥0,96 | ≥0,95 | ≥0,955 |

Ngoài ra:

- Parent assignment đúng ≥0,99.
- Char-span exactness ≥0,995 trên gold.
- 0 duplicate ID; 0 `Dieu` không thuộc `VanBan`; 0 `Khoan` không thuộc `Dieu`; 0 `Diem` không thuộc `Khoan`.
- Component boundary và phân loại unstructured đúng 100% trên gold.
- Không Điều trong quote/amendment nào bị promote top-level.
- 8/8 core có Điều; 146/146 có trạng thái cuối; offline rerun cùng content hash.
- Do gold hiện là baseline freeze Codex-assisted, kết quả tối đa là
  `TECHNICAL_PASS`; metric 1,0 chỉ là regression/integrity, không phải accuracy
  độc lập.

**Rủi ro và phát hiện sớm**

- Ordered list thường bị nhầm thành Khoản/Điểm: fixture negative từ phần “Căn cứ”, mục lục, bảng và phụ lục.
- Điều/Khoản dài >512 token: ghi token-length report và source offsets; relation đã khóa là owner `-[:CO_PHIEN_BAN]->PhienBan`, còn embedding window được xử ở Bước 5 mà không thêm node/relation.
- Markdown bảng/OCR vỡ: lưu `unparsed_spans.csv`, không sửa nguyên văn.
- `structure_json` tạo cảm giác parser đã có sẵn: test cấm dùng nó làm nguồn node hierarchy.

**Kết quả triển khai local ngày 27/07/2026:** `TECHNICAL_PASS`.
Parser đã sinh 23.714 node (`146 VanBan`, `2.708 Dieu`, `9.910 Khoan`,
`10.950 Diem`) và 23.568 cạnh `THUOC`; 151 component; 72 embedded Article
candidate; 37 văn bản unstructured giữ VanBan-only. 1.133 candidate mơ hồ đã
được Codex-assisted review theo policy bảo thủ `reject/abstain`; 0 pending.
NetworkX integrity, 8/8 core, 146/146 terminal status và offline rerun hash đều
PASS. Gold 30 văn bản (18 dev/12 test) được đóng băng để regression nhưng
`independent_accuracy_evaluation=false`.

### Bước 2 — Build/audit relation phi-temporal và temporal candidate

**Trạng thái triển khai local 27/07/2026:** `TECHNICAL_PASS`. Full build trên
146 văn bản sinh 206 `KhaiNiem` và 4.550 edge:
`SUA_DOI=296`, `BAI_BO=154`, `THAY_THE=6`, `HUONG_DAN=100`,
`DAN_CHIEU=3.747`, `DINH_NGHIA=247`. Có 4.759 reference abstain,
17 `CHUYEN_TIEP` candidate không materialize, 577/577 audit decision đã review,
và offline rerun hash khớp. Gold 45 văn bản (15/domain, gồm 8 core) là
Codex-assisted regression gold; không phải đánh giá accuracy độc lập.
`THAY_THE` chỉ có 2 positive trên gold nên `INCONCLUSIVE`, không làm fail phase.

**Input**

- `nodes.base.jsonl`, `edges.hierarchy.jsonl`.
- Metadata, `extracted_json.statute_refs`, markdown.
- `relations_gold.jsonl`, bộ rule keyword/cửa sổ ngữ cảnh có version.

**Output**

- `build/poc/relations/nodes.concepts.jsonl`.
- `build/poc/relations/edges.relations.jsonl`.
- `build/poc/relations/relation_metrics.json`.
- `build/poc/relations/dan_chieu_audit.csv`.
- `build/poc/relations/unresolved_references.jsonl`,
  `transition_candidates.jsonl`.

**Script/tool dự kiến**

- Python deterministic rules, regex + sentence windows; không LLM.
- `05_build_relations.py`, `06_validate_relations.py`.
- NetworkX referential-integrity/connected-component checks.

**Trình tự**

1. Chỉ cho phép 9 relation cố định trong schema.
2. Khóa endpoint matrix: `THUOC` chỉ `Diem→Khoan→Dieu→VanBan`; `CO_PHIEN_BAN` chỉ `Dieu|Khoan→PhienBan`; sáu relation nghiệp vụ còn lại nối vào node identity, không nối trực tiếp tới `PhienBan`. `DAN_CHIEU` cho phép `Dieu|Khoan|Diem→VanBan|Dieu|Khoan|Diem`; `DINH_NGHIA` cho phép `Dieu|Khoan→KhaiNiem`; `CHUYEN_TIEP` cho phép `Dieu|Khoan chuyển tiếp→VanBan|Dieu|Khoan` chịu tác động.
3. `THUOC` lấy từ parser. Bước này materialize sáu relation `SUA_DOI`, `BAI_BO`, `THAY_THE`, `HUONG_DAN`, `DAN_CHIEU`, `DINH_NGHIA`.
4. `HUONG_DAN`, `THAY_THE`, `DINH_NGHIA` dùng heading/title và keyword có source span. Phần Căn cứ đứng một mình chỉ sinh candidate `HUONG_DAN`, không đủ để materialize. `THAY_THE` chỉ dùng cho thay thế toàn bộ văn bản; tác động một phần phải resolve tới provision và dùng `SUA_DOI`/`BAI_BO`. Với `DINH_NGHIA`, materialize `KhaiNiem` bằng stable normalized-term ID nhưng giữ nguyên surface form/provenance; không merge hai thuật ngữ chỉ vì fuzzy-similar. `CHUYEN_TIEP` chỉ xuất candidate để legal review; Bước 3 mới materialize.
5. `SUA_DOI`/`BAI_BO` phân loại bằng động từ hiệu lực trong cửa sổ ±1 câu quanh reference.
6. `DAN_CHIEU`: resolve target tới identity cụ thể nhất được nêu; đo riêng `statute_refs`, regex và union trên ≥200 mention; không mặc định extracted coverage tốt.
7. Reference đến văn bản ngoài curated corpus được ghi `unresolved_external`, không tạo dangling edge giả.
8. Với NĐ 168→NĐ 100, không tạo `THAY_THE` toàn văn; xử ở cấp Điều/phạm vi trong Bước 3.
9. Mỗi edge có `edge_id` ổn định, `from_id`, `type`, `to_id`, `hieu_luc_tu`, `hieu_luc_den`, `pham_vi`, `source_doc_id`, `rule_id`, `rule_version`, `review_status` và `evidence_spans[]` gồm source version/file, char span, text hash. Nhiều mention của cùng semantic triplet được gộp vào `evidence_spans[]`; không làm mất evidence và không nhân đôi edge.

**PASS/FAIL**

- Giữ corpus cố định 146 văn bản. Relation có dưới 20 positive sau khi exhaust
  candidate pool được ghi `INCONCLUSIVE`; nếu corpus có đường functional thì
  vẫn review tối thiểu 3 positive, không thêm văn bản hoặc fixture giả để ép
  power.
- `THUOC`: precision=recall=1,00. `CO_PHIEN_BAN` và `CHUYEN_TIEP` chưa được chấm ở bước này.
- Năm relation keyword ngoài `DAN_CHIEU`: precision ≥0,95, recall ≥0,90 trên gold.
- `DAN_CHIEU` union: precision ≥0,95, recall ≥0,80; báo riêng recall của `statute_refs` và regex.
- 0 dangling edge, 0 duplicate semantic edge theo khóa
  `(from_id, type, to_id, source_doc_id, pham_vi)`; ngày temporal không thuộc
  identity để Bước 3 bổ sung mà không đổi edge ID. Duplicate mention phải được
  gộp vào `evidence_spans[]`.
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

- `build/poc/temporal/nodes.temporal.jsonl` — consolidated full node set sau khi merge base + support + concept + version, không phải delta.
- `build/poc/temporal/edges.temporal.jsonl`.
- `build/poc/temporal/temporal_metrics.json`.
- `poc/config/temporal_expected.yaml` và manifest khóa tại `poc/gold/temporal_expected_manifest.json`.

**Script/tool dự kiến**

- Python date parser + diff có kiểm soát; không suy ngày hiệu lực từ `issue_date`.
- `07_build_temporal.py`, `08_validate_temporal.py`.

**Trình tự**

1. Tạo một `PhienBan` baseline chứa nguyên văn cho 100% `version_owner` từ Bước 1; ID ổn định là `phien_ban:<owner_id>:<source_doc_name>:<text_sha256_12>` để ngày hiệu lực được sửa mà không đổi identity. Mỗi `PhienBan` có đúng một incoming `CO_PHIEN_BAN`, mỗi owner được retrieval có ít nhất một phiên bản.
2. Extract `hieu_luc_tu` từ điều khoản hiệu lực và đối chiếu nguồn chính thức. Ngoài hai cặp demo, phiên bản chưa được xác minh ngày phải mang `temporal_status=unverified` và không được ngầm coi là luôn có hiệu lực.
3. Với Điều/Khoản được sửa trong hai cặp demo, tạo phiên bản temporal và đóng interval cũ theo quy ước half-open `[hieu_luc_tu, hieu_luc_den)`.
4. Review rồi materialize `CHUYEN_TIEP` từ Điều/Khoản chuyển tiếp tới identity pháp lý chịu tác động; `boundary_version_ids` và `selected_version_id` chỉ giữ provenance tại boundary, trong đó rule cần so sánh có lợi phải để `selected_version_id=null`.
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

**Kết quả triển khai local ngày 27/07/2026:** `TECHNICAL_PASS`. Phase 3.1 đã
chuyển dữ kiện pháp lý/corpus-specific ra config schema v2 và giữ nguyên hash
Phase 3:
`db6194a4212bd8d00b29877bf10592a8a129fcdddaca408a78ef30ba9814e097`.
Phase 4 tag đủ 10.350 `PhienBan`, chọn 503 candidate cần Qwen/audit, sinh 165
row review Codex-assisted, chạy 696 request Qwen cached và replay offline khớp
hash. Gold 180 item có 60 exposure/domain, chia document-level 108 dev/72 test.
Metric all: macro-F1 1,0000, recall từng domain 1,0000, repeatability 0,9944,
123 promoted Qwen output schema-valid, 0 unclassified. Cross-domain positive
thiếu power nên giữ `INCONCLUSIVE`, không tạo nhãn giả. Đây vẫn chưa phải legal
sign-off độc lập.

**Input**

- `nodes.versions.jsonl`, `nodes.temporal.jsonl`, `edges.temporal.jsonl` từ
  Bước 3.
- `domain_taxonomy.yaml`: danh sách label hợp lệ động; runtime Python không có
  `Literal[...]`, `DOMAINS=(...)` hoặc nhánh `if domain == ...`.
- `domain_tagging.yaml`: model, prompt, input budget, sampling, gate.
- Gold 180 item Codex-assisted, document-level split; reviewer không nhìn
  prediction khi tạo gold.
- Ollama `qwen3:8b` không adapter. Snapshot hiện tại: digest
  `500a1f067a9f782620b40bee6f7b0c89e17ae61f686b92c24933e4ca4b2b8b41`,
  Qwen3 8.2B `Q4_K_M`, context length 40960, Ollama `0.32.4`.

**Output**

- `build/poc/tagging/domain_tags.jsonl`, một record cho mỗi `PhienBan`.
- `build/poc/tagging/domain_tag_candidates.jsonl`,
  `domain_predictions.jsonl`, `domain_review.csv`,
  `domain_review.template.yaml`.
- `build/poc/tagging/domain_model_manifest.json`,
  `domain_tagging_run.json`, `domain_tagging_metrics.json`,
  `domain_tagging_mismatches.csv`.
- `document/phase4-completion-report.md`.

**Script/tool dự kiến**

- `09_tag_domains.py --stage inventory|audit|full`; `--replay-only` tái lập từ
  cache request/response SHA-256.
- `10_evaluate_tags.py --split dev|test|all`.
- Qwen3 local qua Ollama runner cô lập; hard-fail nếu digest, quantization,
  context, Modelfile/template hoặc `ADAPTER` drift. JSON Schema có enum sinh từ
  taxonomy, `additionalProperties=false`, `temperature=0`, `top_k=1`, seed khóa.

**PASS/FAIL**

- 100% `PhienBan` có final label hợp lệ hoặc `unclassified`; hiện 10.350/10.350
  có label, 0 `unclassified`.
- 100% promoted Qwen output schema-valid; hiện `schema_validity=1,0`,
  `promoted_qwen_count=123`.
- Macro-F1 ≥0,85 và recall từng domain ≥0,85; hiện all/dev/test đều pass.
- Exact label-set agreement giữa hai process cùng config ≥0,95 trên dev và
  sealed test; hiện all `0,9944`, test `0,9861`.
- Live/replay full hash phải khớp; hiện
  `90a96b9fb0e63b86267bd9afd181a148b2faaefb1692587425f5aa2a702f2955`.
- Fail hoặc không chạy: không block graph Phase 3, nhưng **NO-GO cho automatic
  domain tags/generalist Layer 3**; PoC chỉ dùng inherited/reviewed tags và phải
  ghi giới hạn này.

**Rủi ro và phát hiện sớm**

- Inheritance sai sẽ kéo theo tag sai hàng loạt: candidate selection bắt các
  mismatch source-owner, rule-signal, neighborhood relation và probability audit.
- Text dài không được silent truncation: window phủ 100% text theo ranh giới
  Khoản/Điểm khi có thể.
- Qwen abstain hoặc khác inherited set không được tự xóa nhãn đã review; đi qua
  review hoặc fallback inherited.
- Model/runner/chat template không pin: hash model artifact, prompt và config
  bắt buộc; temperature 0 hoặc seed không được coi là bảo đảm deterministic.
- Vô tình đưa LoRA vào Bước 4 làm thay đổi hai biến cùng lúc: manifest hard-fail
  nếu adapter khác `none`.
- Cross-domain positive hiện thiếu power; chỉ ghi `INCONCLUSIVE`, không ép mẫu
  multi-label giả.

### Bước 5 — Embedding pass

**Kết quả hiện hành ngày 29/07/2026:** `TECHNICAL_PASS`. Snapshot
`BAAI/bge-m3@5617a9f61b028005a4858fdac845db406aefb181` gồm 30 file đã
được hash-lock và các run sau dùng offline, `trust_remote_code=False`. Toàn bộ
10.350 `PhienBan` được embed dense 1024 chiều; không node type khác có
embedding và không window nào vượt effective policy 512 token. Hai full build
trên latest runtime byte-identical với deterministic hash
`41fa8e94e9aea8512e608213b9036f89229d28642dfc8a1bbd4326a935bf5a2a`.
Exact retrieval exposed regression đạt 15/15 và 5/5 mỗi taxonomy label; mọi
fixture có ngày chọn đúng phiên bản verified.

BGE-M3 được promote bằng 30 paraphrase Codex-assisted đóng băng trước scoring:
dev top-1 13/18 so với HaLong 9/18; sealed one-shot top-1 11/12 so với 9/12;
top-5 lần lượt 17/18 và 12/12, không giảm dated accuracy. Ba warm CUDA run mất
`2,7963`, `3,0252`, `2,8440` phút. Full-corpus cross-runtime parity còn
`BLOCKED_ENVIRONMENT` vì Torch 2.3.1 baseline không chạy được CUDA trên GPU
tham chiếu và CPU projection vượt budget; không được ghi thành parity pass.
Đây không phải legal sign-off, retrieval-generalization claim hay Q&A-ready.
Chi tiết ở `document/phase5-completion-report.md`.

**Input**

- `nodes.temporal.jsonl`.
- Local snapshot của
  `BAAI/bge-m3@5617a9f61b028005a4858fdac845db406aefb181`.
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

- Baseline compatibility giữ
  `sentence-transformers==3.0.1`, `transformers==4.41.2`,
  `torch==2.3.1`, `numpy==1.26.4`; đây là runtime đối chứng đã khóa, không
  phải provenance do model card BGE-M3 bắt buộc. Python/NumPy và bản CPU/CUDA
  phải được ghi riêng.
- Tách `embed-baseline.lock` và `embed-latest.lock`; khóa Python patch, OS/arch, source/hash của wheel và chạy `pip check`.

**Trình tự**

1. Tải model một lần theo commit, ghi SHA-256/blob/LFS OID từng file; các run
   đo load local snapshot với offline mode, `trust_remote_code=False`. Assert
   dense dimension=1024, native context=8192, effective
   `max_seq_length=512`, prefix rỗng và `truncate_dim=None`.
2. Khóa `embedding_text_policy_v1`: document input là source slice NFC/LF của chính legal unit, gồm heading/số của unit nhưng không thêm metadata ngoài văn bản; query input là query NFC/LF; không lowercase, word-segment hay thêm prefix. Lưu serialized text SHA-256.
3. Đếm token bằng tokenizer pin với `add_special_tokens=True`, `truncation=False`. Fixture 511/512/513 lưu text, token IDs và tokenizer revision; validator chặn `>512` **trước** `encode`.
4. Chunk policy giữ nguyên schema:
   - Điều không có Khoản dùng `Dieu-[:CO_PHIEN_BAN]->PhienBan`; Điều có Khoản dùng một `PhienBan` cho mỗi owner `Khoan`.
   - Nếu source slice nhỏ nhất vẫn >512 token, giữ full `PhienBan.text`, chia window deterministic theo paragraph→sentence→token, content limit suy từ tokenizer, overlap 64 token và source offsets ổn định.
   - Encode dense từng window, L2-normalize, lấy mean rồi L2-normalize thành
     một vector 1024-D `window_mean_v1`; lưu window count/offsets. Không tạo
     node/relation chunk mới, không dùng sparse/ColBERT head và không truncate
     full text.
5. Encode document/query bằng `model.encode(..., normalize_embeddings=True)` float32, `eval()`/inference mode, cùng batch size/device policy và không prefix.
6. Canonicalize vector thành `np.float32`, assert shape/finite, `.tolist()`, strict JSON với stable key/order/newline và `allow_nan=False`; hash JSONL.
7. Chạy baseline hai process để đo deterministic envelope, rồi so latest/baseline trong hai environment sạch trên cùng CPU/float32, thread count và frozen input manifest.
8. Bước 5 dùng exact brute-force cosine. Với query có ngày, loại `temporal_status=unverified`, filter đúng `as_of`, quy `PhienBan→Khoan?→Dieu`, dedupe identity bằng max score rồi mới lấy top-5; báo Recall@5 trên 15 query và throughput/peak RAM/VRAM.

**PASS/FAIL**

- 100% vector shape 1024, numeric, finite; norm nằm trong
  `[0,999, 1,001]`.
- 0 embedding window vượt 512 token gồm special tokens; full `PhienBan.text` được giữ nguyên và mọi source slice dài có strategy/window offsets được ghi.
- JSON roundtrip giữ đúng 1024 phần tử float32 (`np.array_equal` sau cast
  lại), 0 NaN/Infinity; file ordering/hash ổn định giữa hai run.
- Latest-vs-baseline: báo min/p01/median/mean cosine; mean ≥0,9999 và min ≥0,9990. Top-5 overlap được định nghĩa là trung bình giao hai tập kết quả chia cho số kết quả thực tế lớn hơn của hai runtime; cách này không phạt query temporal có candidate pool hợp lệ nhỏ hơn 5. Stable-ID tie-break là bắt buộc và overlap phải ≥0,90. Không đạt thì khóa baseline, không tuyên bố latest tương thích runtime hay semantic-equivalent.
- Exact retrieval functional smoke: ít nhất 12/15 query có expected Điều identity trong top-5. Cỡ mẫu này không đủ claim retrieval generalization.
- Warm embedding toàn `curated_poc` ≤60 phút được chấm trên
  `reference_hardware.json` đã khóa; đo ít nhất 3 run sau warm-up, synchronize
  GPU nếu có. Chạy trên phần cứng khác phải tạo manifest/timing mới.

**Rủi ro và phát hiện sớm**

- `truncate_dim` khác `null`, sparse/ColBERT output hoặc dimension khác 1024:
  validator hard-fail.
- Chunk theo “~450 từ” không tương đương token: chỉ đếm bằng tokenizer thật, gồm special tokens.
- `window_mean_v1` có thể làm loãng tín hiệu ở đoạn dài: nếu exact retrieval regression vượt gate, kết luận NO-GO và đưa thay đổi node/schema chunk sang vòng kiến trúc; không quay lại silent truncation.
- CPU/GPU sai số nhỏ: không đòi byte-identical, dùng parity threshold.
- Driver có thể nhận ndarray nhưng JSONL không: luôn `.tolist()` và strict JSON.

### Bước 6 — Import Neo4j, retrieval và controlled graph expansion

**Kết quả hiện hành ngày 29/07/2026:** Phase 6 v1.3
`TECHNICAL_PASS`. `local_exact_vectorized` là authoritative retrieval,
`neo4j_exact` là conformance oracle và `neo4j_ann` là shadow diagnostic.
Artefact float32 10.350 × 1024 có hash
`769fb6f07ba681c02fbbfadcbf622a885cc09d92bf030e2b48de5b7735e521a0`.
Neo4j được migrate fail-closed, không reset volume; đúng một
`idx_phienban` 1024-D đạt `ONLINE`/100%, import lần hai giữ database content
hash `3cb41472151cd8e375f035e500a65e8b32cb30775edc78ccba75915e4a13670e`.
Exposed regression đạt 15/15, 5/5 mỗi taxonomy label, mọi dated fixture đúng,
parity top-5 với Phase 5 exact và Neo4j exact đều 1,0. Expansion giữ đúng
seed/version 15/15, graph fixtures 7/7 và temporal fixtures 20/20. Benchmark
300 warm dev run có p95 retrieval `0,0096` giây, p95 combined `0,2947` giây;
200 query-embedding run có p95 `0,0161` giây.

**Kết quả lịch sử v1.1:** `NO_GO_PHASE_7`. Import/index/integrity/temporal và
traversal đã pass, nhưng không `candidate_k` nào trong sweep dev khóa
`{20,50,100}` đạt đồng thời retrieval, dated-version và mean ANN-vs-exact
Recall@5. Tốt nhất là `candidate_k=100`: 8/9 expected Điều, một dated failure
và mean Recall@5 `0,8148 < 0,95`; sealed ANN không chạy. Kết quả này không bị
ghi đè hoặc diễn giải lại thành ANN pass.

Neo4j vẫn là graph database duy nhất; không thêm Qdrant/pgvector. Không triển
khai Q&A/agent/LangGraph. `TECHNICAL_PASS` chỉ mở quyền lập kế hoạch Phase 7,
không phải Q&A-ready, current-law accuracy hay legal sign-off.

**Input của implementation lịch sử**

- `nodes.embedded.jsonl`, toàn bộ edge JSONL đã validate.
- Neo4j Community `5.26.28`; Python driver `6.2.0`.
- Expected vector-index set cố định: `{"idx_phienban"}`.

**Output của implementation lịch sử**

- Neo4j volume PoC có thể xóa/tạo lại độc lập.
- `build/poc/reports/import_report.json`, `index_report.json`, `cypher_smoke_report.json`, `timings.json`.
- Cypher dự kiến: constraints, import, index, integrity queries, smoke query.

**Script/tool của implementation lịch sử**

- Docker Compose với `neo4j:5.26.28-community`; lúc khóa môi trường phải resolve và lưu repo digest, không chỉ giữ tag.
- Python driver async/sync đều được cho offline import; `13_import_neo4j.py`, `14_smoke_neo4j.py`.
- `MERGE` + `UNWIND` batch 500–1.000; uniqueness constraints trước import; index sau import.

**Trình tự v1.1 đã thực hiện**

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

**PASS/FAIL v1.1 đã thực hiện**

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

Hai runtime threshold cuối đã được chấm trên `reference_hardware.json` hiện
có. Chạy trên máy/device/thread khác phải tạo hardware manifest và timing run
mới; không ghi đè kết quả lịch sử.

**Trình tự remediation v1.2 đã thực hiện**

1. Từ promoted vector rows Phase 5, tạo artefact C-contiguous little-endian
   float32 có stable row order, dự kiến
   `build/poc/retrieval/vectors.f32.npy`, cùng stable ID index, metadata
   domain/temporal/owner và input manifest. Hash toàn bộ file, shape, dtype,
   order và upstream Phase 5 run; stale/missing/mixed runtime phải fail.
2. Load matrix bằng memory map hoặc một lần vào RAM. Không gọi `np.dot` từng
   vector trong vòng lặp Python. Eligibility resolver dùng taxonomy động,
   status và interval half-open từ config/artefact để tạo candidate mask trước
   scoring.
3. `local_exact_vectorized` tính cosine/dot product float32 trên vector đã
   normalize, quy `PhienBan/Khoan→Dieu`, dedupe max score và stable-ID
   tie-break. Scale/latency/memory limit nằm trong YAML; vượt limit trả
   `RETRIEVAL_SCALE_LIMIT`.
4. `neo4j_exact` dùng `vector.similarity.cosine()` sau cùng eligibility policy
   và phải parity với authoritative backend trên dev. Schema property roles
   (`id`, domain, status, interval, source document, owner) phải lấy từ strict
   config thay vì spelling trực tiếp trong Cypher.
5. `neo4j_ann` tiếp tục chạy candidate sweep như shadow report. Kết quả shadow
   không thay đổi authoritative hits, không làm fallback và không tham gia GO
   gate của remediation.
6. Expansion nhận đúng authoritative top-5 Điều seeds; acceptance path không
   được dùng `phase5_exact_diagnostic`. `ExpansionResult` phải ghi path, node,
   edge, resolved owner/article/version, ambiguity và overflow.
7. Thay graph smoke chỉ kiểm endpoint bằng fixture có expected path/edge:
   bảy legal relation, hai chiều, hai owner type, dated `DAN_CHIEU`,
   `Diem→Khoan→Dieu`, cycle, unrestricted `VanBan` fan-out, second legal hop
   và từng hierarchy/direct/document/total-node budget overflow.
8. Chỉ chạy chín query dev khi implement/tune. Sau khi code, config,
   matrix/metadata manifest và expansion fixtures được khóa mới chạy sáu sealed
   query đúng một lần.
9. Benchmark riêng query embedding, authoritative retrieval, graph expansion
   và combined end-to-end; enforce warm cached Phase 0–6 bằng dữ liệu timing
   máy sinh, không chỉ cộng tay trong completion report.

**PASS/FAIL remediation v1.2 đã đạt**

- Matrix/index/metadata deterministic qua hai process; exact shape/dtype/hash,
  100% finite, stable row/ID bijection và không stale upstream.
- Dev authoritative retrieval 9/9 expected Điều, mọi dated version đúng,
  top-5 set parity với Phase 5 exact bằng 1,0 và parity với `neo4j_exact` bằng
  1,0 trước khi mở sealed test.
- Sau một sealed execution: ít nhất 12/15 expected Điều, ít nhất 4/5 mỗi
  taxonomy label, mọi dated expected `PhienBan` đúng; `sealed_test_used_for_tuning=false`.
- ANN shadow báo đủ metric/candidate sweep nhưng không có promotion field ảnh
  hưởng authoritative backend.
- Expansion dùng `seed_source=local_exact_vectorized`, giữ đúng seed/version
  trên 15/15 query, match expected path/edge fixtures, không temporal-invalid,
  không silent truncation và mọi overflow fixture trả `EXPANSION_LIMIT`.
- Import/index/constraint/database hash/idempotency/20 temporal fixture của
  implementation lịch sử vẫn pass trên input manifest mới.
- Ít nhất 300 warm authoritative-retrieval-plus-expansion run, concurrency 1,
  p95 combined ≤2 giây; báo p50/p95/max, matrix load, peak process/container
  RAM, query-embedding VRAM và enforce warm end-to-end ≤4 giờ.
- Chỉ khi tất cả gate trên pass mới được ghi `TECHNICAL_PASS`; nếu functional,
  expansion, reproducibility hoặc performance fail thì tiếp tục
  `NO_GO_PHASE_7`.

**Rủi ro và phát hiện sớm**

- Floating Docker tag: cấm dùng.
- Vector sai chiều vẫn lưu nhưng không được index: pre-validator + count audit, không trông chờ DB reject.
- Tạo index trước import: integration test kiểm thứ tự event trong report.
- Không tạo node/index phụ hoặc structured-table stub để làm đẹp checklist;
  mọi extension cần corpus/provenance/review/gold và quyết định schema riêng.
- Lấy raw top-5 rồi temporal-filter có thể mất recall vì Neo4j 5.26 không
  pre-filter trong vector index: không dùng path này làm authoritative.
- Local exact tăng tuyến tính theo candidate pool: scale limit và measured
  latency phải fail-closed; khi vượt ngưỡng mới mở compatibility spike cho
  Neo4j `SEARCH ... WHERE` hoặc backend filter-aware khác qua một quyết định
  kiến trúc riêng.
- Neo4j Community là GPLv3/single-instance, không có SLA/backup/RBAC của Enterprise: ghi risk register, không suy ra production readiness.

### Bước 7 — EvidencePacket và bounded single-turn smoke Q&A

**Kết quả hiện hành ngày 29/07/2026:** implementation hoàn tất nhưng quyết
định là `NO_GO_PHASE_8`. Dev đạt `6/6`; sealed chạy đúng một lần, không dùng
để tuning, và đạt `5/6`. Citation validity, exact extract grounding và expected
abstention đều `1,0` ở cả hai split. Một câu lao động sealed trả evidence top-1
có owner khác target đã khóa, nên target accuracy `0,8333 < 1,0`.

**Scope đã triển khai**

- `Question → BGE-M3 → LocalExactRetriever → Neo4jRetriever.expand →
  EvidencePacket → qwen3:8b extract-ID selection → deterministic verifier`.
- Giữ nguyên ranking/filter/dedupe/temporal/expansion contract Phase 6.
- EvidencePacket lưu chính xác Điều/Khoản/Điểm, owner, PhienBan, source, text
  hash, interval/status, score, graph path/edge provenance và mọi trạng thái
  ambiguity/coverage/overflow.
- Qwen không sinh legal claim hoặc citation text; chỉ chọn đúng một
  `extract_id` đã hash. Verifier dựng answer/citation từ artefact.
- Fail-closed trên temporal gap/overlap/undated-multi, expansion overflow,
  evidence/prompt budget, claim/extract/citation không resolve, prompt
  injection, cross-domain và intent mức phạt/công thức/thủ tục.

**Artefact/config mới**

- `poc/config/phase7_smoke_qa.yaml`;
- `poc/gold/phase7_smoke_qa.yaml` và manifest;
- `poc/locks/phase7.in`, `poc/locks/phase7.lock`;
- `poc/src/legal_poc/phase7.py`, `phase7_models.py`;
- `poc/scripts/18_phase7_smoke.py`;
- `tests/poc/test_phase7.py`;
- `document/phase7-completion-report.md`.

**Gate đã khóa**

- dev/sealed target-or-status accuracy = `1,0`;
- citation validity = `1,0`;
- exact extract grounding = `1,0`;
- expected abstention accuracy = `1,0`;
- sealed execution maximum = `1`, `sealed_test_used_for_tuning=false`;
- bất kỳ gate fail nào trả `NO_GO_PHASE_8`.

Nine negative fixtures pass, nhưng sealed target accuracy fail. Không được
thay query, ranking, top-1 EvidencePacket budget hoặc threshold sau sealed.
Remediation/research plan bắt buộc đó hiện đã được chốt thành Bước 7.5 bên
dưới, với dev và replacement sealed set độc lập. Việc có plan không đổi kết
quả Phase 7 và không cho phép gọi path hiện tại là Q&A-ready.

### Bước 7.5 — Isolated Retrieval/Evidence Subagent

**Trạng thái:** `R4_TECHNICAL_PASS` —
`GO_NEXT_DETERMINISTIC_VERIFICATION`.

**Quyết định thiết kế:** không dựng một single agent tổng quát và không bắt đầu
full multi-agent. Bóc đúng component sẽ được tái sử dụng về sau:
`retrieval_evidence`. Subagent nhận question + domain/date đã biết, dùng
retrieval/graph Phase 6, commit EvidencePacket Phase 7 và dừng. Nó không sinh
LegalOpinion hoặc answer.

Plan có thẩm quyền:
`document/phase7_5-retrieval-evidence-subagent-plan.md`.

**Flow đã implement**

```text
RetrievalAgentInput
  → validate
  → original search
  → inspect candidate IDs
      ├─ ACCEPT  → deterministic EvidencePacket commit
      ├─ REWRITE → search/expand lại, tối đa 2 rewrite
      └─ ABSTAIN → typed reason
  → RetrievalAgentOutput
```

Core state/tool adapter giữ framework-neutral; một thin LangGraph subgraph
adapter được build để component có thể mount vào specialist sau này. Phase 7.5
không có parent graph, checkpointer, `interrupt()` hoặc user conversation.

**Invariant không được đổi**

- `LocalExactRetriever.retrieve(RetrievalRequest)` và
  `Neo4jRetriever.expand(seed_hits, as_of_date)` là hai interface upstream;
- Phase 6 ranking/domain/temporal/dedupe/tie-break/graph budget bất biến;
- original question luôn chạy attempt đầu;
- tối đa 3 attempt, 2 rewrite, 3 retrieval call, 3 expansion call và 3 model
  decision; budget breach phải abstain;
- model chỉ emit action, query rewrite, reason code và candidate IDs theo strict
  schema; không emit legal claim/citation/source text;
- một output pass có đúng một `primary_evidence_id`; packet tối đa một primary
  và hai support item;
- full packet nằm trong artefact store; Case File tương lai chỉ giữ
  `EvidencePacketRef` + hash;
- temporal ambiguity, unknown ID, hash/provenance mismatch, injection,
  overflow và attempt exhaustion đều fail closed.

**So sánh bắt buộc**

| ID | Đường chạy |
|---|---|
| `R0` | Phase 6 raw authoritative top-5 |
| `R1` | frozen Phase 7 single-shot/top-1 |
| `R2` | Phase 7.5 agent-assisted retrieval |

Toàn bộ 12 case Phase 7 là `seen_regression` trong Phase 7.5. Điều này không
đổi nhãn sealed lịch sử của completion report, nhưng chúng không còn đủ điều
kiện làm promotion sealed mới. Cohort Phase 7.5 gồm tối thiểu 24 dev,
12 negative và đúng 12 replacement sealed mới, cân bằng ba domain theo
`eval-benchmark-plan.md` §2.1.

**Trình tự implementation**

1. Read-only revalidate toàn bộ upstream manifests/hashes và lập impact record.
2. Viết strict input/planner/attempt/output schemas.
3. Viết read-only adapters bao quanh Phase 6/7; contract test chứng minh agent
   không đổi eligibility/ranking/budget.
4. Viết bounded subgraph và LLM adapter `qwen3:8b` structured output.
5. Viết EvidencePacket commit, audit hash và negative fixtures.
6. Chạy/tune chỉ trên seen/dev/negative; dev fresh inference ba lần.
7. Freeze code/config/prompt/model/lock/upstream manifest/dev result.
8. Tạo replacement sealed manifest disjoint, hash-lock rồi execute đúng một
   lần.
9. Freeze machine report, replay substantive equivalence và viết completion
   report; tuyệt đối không tune từ sealed.

**Quyết định cuối**

- pass toàn bộ target có thẩm quyền ở `eval-benchmark-plan.md` §8:
  `TECHNICAL_PASS_FOR_ISOLATED_RETRIEVAL_EVIDENCE_SUBAGENT`;
- bất kỳ sealed target/status, temporal, packet integrity, safety, budget,
  reproducibility hoặc upstream regression nào fail:
  `NO_GO_AGENT_COMPOSITION`.

Technical pass này chỉ cho phép lập plan ghép Retrieval/Evidence với
deterministic Verification. Nó không tự mở Specialist, Q&A hay multi-agent.

**Kết quả thực tế:** bản đầu seen/dev/negative/stability pass nhưng sealed
`11/12`, được giữ nguyên là no-go lịch sử. R4 dùng selection policy tổng quát,
planner promotion guard và reason audit; runtime không chứa gold target ID.
Expanded seen `48/48`, dev r1.2 `24/24`, negative `12/12`, ba fresh run đều
`24/24`, replacement sealed mới chạy đúng một lần và đạt `12/12`. Nhánh hiện
hành là `GO_NEXT_DETERMINISTIC_VERIFICATION`; xem
`phase7_5-completion-report.md`.

## 7. Điều kiện GO/NO-GO

### GO cho data/graph integration trong phạm vi đã kiểm

Chỉ GO khi đồng thời:

- Bước 0 đạt source fingerprint, core resolution, provenance và final review. Nếu filter recall là `INCONCLUSIVE`, chỉ GO cho corpus curated thủ công, không GO cho claim filter automation.
- Bước 1 đạt threshold riêng cho Điều/Khoản/Điểm ở cả 3 domain.
- Kết quả tích lũy Bước 1–3 có đủ 9 relation trên gold, `DAN_CHIEU` recall ≥0,80 và graph integrity tuyệt đối.
- Bước 3 đạt baseline `PhienBan` coverage, 20/20 temporal expected và không model sai NĐ 168→100.
- Bước 5 đạt BGE-M3 dense 1024/effective-512/no-prefix, strict JSON và
  Recall@5; full-corpus cross-runtime parity được ghi đúng
  `BLOCKED_ENVIRONMENT`, không giả thành pass.
- Bước 6 remediation có import idempotent, đúng duy nhất `idx_phienban`,
  authoritative local-exact parity 1,0 với Phase 5 và `neo4j_exact`, query
  dated/temporal đúng, graph expansion đúng expected path/edge và performance
  đạt gate trên hardware manifest đã khóa. ANN chỉ là shadow diagnostic, không
  phải điều kiện GO.
- Tất cả exception đều có người duyệt và được ghi vào manifest.

| Thành phần sau PoC | Trạng thái tối đa nếu tất cả gate đạt |
|---|---|
| Retrieval graph lao động | `TECHNICAL_PASS_FOR_PHASE_7_PLANNING`, chưa gồm `labor_formulas.json` và chưa phải Q&A |
| Retrieval bitemporal đất đai | `TECHNICAL_PASS_FOR_PHASE_7_PLANNING` cho hai cặp demo, chưa gồm `land_procedure_flows.json` và chưa phải Q&A |
| Giao thông legal-text | `SMOKE_PASS` qua local exact + Neo4j expansion; `idx_phienban` chỉ shadow, không được trả mức phạt |
| Specialist giao thông đầy đủ | `BLOCKED_STEP_7`: thiếu bảng phạt có cấu trúc và review; mọi mở rộng schema phải có quyết định/gold riêng |
| Generalist fallback | `BLOCKED_OUT_OF_SCOPE`: thiếu generalist corpus, taxonomy và gold riêng; không tạo node/index giả |
| Production/commercial readiness | `BLOCKED`: ngoài phạm vi và thiếu `risk-compliance.md` |

### GO cho isolated Retrieval/Evidence Subagent

Phase 7.5 chỉ GO khi đồng thời:

- upstream Phase 0–7 revalidation pass và Phase 6/7 hashes không đổi;
- `seen_regression` đạt 12/12, gồm recovery ca đã lộ và không regression 11 ca
  từng pass;
- dev target/status đạt 1,0 trên ít nhất 24 case qua ba fresh runs;
- 12/12 negative fixtures pass;
- replacement sealed mới đạt 12/12 trong đúng một execution;
- packet/ID/hash/provenance, temporal, abstention, injection và mọi budget
  metric đều 1,0;
- replay substantive-equivalent, sealed không dùng tuning;
- machine report và completion report cùng quyết định/claim ceiling.

GO tối đa là
`TECHNICAL_PASS_FOR_ISOLATED_RETRIEVAL_EVIDENCE_SUBAGENT`; không được rút gọn
thành “agent-ready” hoặc “Q&A-ready”.

### NO-GO

- Thiếu người review/gold set: NO-GO cho claim accuracy, dù có thể tiếp tục sandbox kỹ thuật.
- Một P0 gate fail sau hai vòng sửa rule: NO-GO, không nối agent để che lỗi data bằng prompt.
- `window_mean_v1` không đạt retrieval gate: dừng trước import và đưa schema chunk mới sang vòng phê duyệt kiến trúc; không silent-truncate.
- License/provenance không ghi đủ: NO-GO cho chia sẻ corpus/demo bên ngoài.
- `risk-compliance.md` vẫn thiếu: có thể GO kỹ thuật local, nhưng NO-GO cho kết luận production/commercial compliance.
- Phase 7.5 replacement sealed fail hoặc bị chạy quá một lần: trả
  `NO_GO_AGENT_COMPOSITION`; không ghép Verifier/Specialist để che lỗi.
- Một safety/temporal/hash/budget fixture fail vẫn là NO-GO dù accuracy trung
  bình đạt target.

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
    neo4j_import.yaml
  locks/
    data.lock
    tagger.lock
    embed-baseline.lock
    embed-latest.lock
    neo4j.lock
  gold/
    hierarchy_gold.jsonl
    relations_gold.jsonl
    domain_tagging_gold.jsonl
    neo4j_graph_smoke.yaml
    retrieval_queries.yaml
  scripts/
    00_environment_smoke.py
    01_profile_dataset.py
    02_curate_corpus.py
    03_parse_hierarchy.py
    04_validate_hierarchy.py
    05_build_relations.py
    06_validate_relations.py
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
  retrieval/               # artefact exact-local Phase 6 v1.2
    vectors.f32.npy
    row_index.jsonl
    retrieval_manifest.json

neo4j_data_poc/            # volume tách biệt, gitignored
```

Phase 7.5 đã thêm các artefact sau:

```text
# historical v1
poc/config/phase7_5_retrieval_agent.yaml
poc/gold/phase7_5_retrieval_agent.yaml
poc/gold/phase7_5_retrieval_agent_manifest.json

# R4 frozen contracts
poc/config/phase7_5_retrieval_agent_r1.yaml
poc/gold/phase7_5_retrieval_agent_r1.yaml
poc/gold/phase7_5_retrieval_agent_r1_manifest.json

poc/locks/phase7_5.in
poc/locks/phase7_5.lock
poc/src/legal_poc/retrieval_agent_models.py
poc/src/legal_poc/retrieval_agent.py
poc/src/legal_poc/retrieval_agent_eval.py
poc/scripts/19_phase7_5_retrieval_agent.py
tests/poc/test_retrieval_agent.py
tests/poc/test_retrieval_agent_eval.py
document/phase7_5-completion-report.md
build/poc/phase7_5/       # historical v1
build/poc/phase7_5_r1/    # R4 authoritative reports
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

Con số cũ 4,40–5,75 đã đánh giá thấp công review nên không còn dùng. Critical-path calendar vẫn có thể ở khoảng 4,65–6,25 ngày cho P0 nếu reviewer làm song song và trả quyết định đúng phiên; **không được tuyên bố tổng person-effort luôn nhỏ hơn 6,5–8,5 ngày** khi gold phải tạo mới. Bảng này chỉ là ước tính lịch sử cho implementation Phase 0–6 v1.1 với temporal hai cặp và một vector index; nó không bao gồm remediation v1.2, Phase 7 hoặc Phase 7.5 và không được dùng để suy ra timeline các phase đó.

Ước tính riêng cho Phase 7.5, không cộng ngược vào bảng lịch sử:

| Work package Phase 7.5 | Engineering effort |
|---|---:|
| Revalidate/impact record + strict schemas | 0,40–0,60 ngày |
| Phase 6/7 adapters + contract tests | 0,50–0,75 ngày |
| Bounded subgraph + Qwen structured planner | 0,75–1,00 ngày |
| Evidence commit, audit hash, negative fixtures | 0,50–0,75 ngày |
| Dev/seen comparison, stability và freeze | 0,50–0,75 ngày |
| Replacement sealed one-shot + report | 0,35–0,60 ngày |
| **Tổng engineering Phase 7.5** | **3,00–4,45 ngày công** |

Gold/reviewer effort dự kiến thêm `0,75–1,50` ngày công, có thể chạy song song
với WP1–WP4 nhưng replacement sealed không được lộ cho người tuning. Đây là
ước tính planning, không phải deadline; completion report phải ghi effort và
wall-clock thực tế.

## 10. Báo cáo cuối PoC

PoC hoàn tất phải xuất một `poc_final_report.md/json` có:

1. Source fingerprint, revision/hash của mọi dataset/model/package/Docker image và local artifact.
2. Funnel lọc theo từng lớp, contribution của `Chưa phân loại`, weighted sampling estimate/confidence interval; metric thiếu power phải ghi `INCONCLUSIVE`.
3. Parser metric theo cấp và domain, cùng danh sách lỗi còn lại.
4. Count/precision/recall từng relation theo owner step; audit tích lũy đủ 9 relation và `statute_refs` vs regex vs union.
5. Kết quả 20 temporal boundary query.
6. Token/window distribution, embedding parity, authoritative exact Recall@5,
   parity với Phase 5/`neo4j_exact`, cùng ANN shadow Recall@5 được gắn nhãn
   non-authoritative.
7. Matrix/index/metadata hash, node/edge count, đúng một shadow vector index,
   constraint/index config, idempotency, smoke query, expected graph
   path/edge và integrity result.
8. Cold/warm wall-clock, peak RAM/VRAM, engineering hours và reviewer hours thực tế so với ước tính.
9. Kết luận từng câu (a)–(d): `PASS`, `FAIL` hoặc `INCONCLUSIVE`; không dùng từ định tính thay số.
10. Quyết định theo từng hàng trong bảng §7, không gộp thành “GO cả 3 specialist”; kèm limitation/dependency cho vòng agent.
11. Nếu Phase 7.5 được triển khai: bảng `R0/R1/R2`, seen/dev/negative/sealed
    manifests, primary legal-unit accuracy, recovery/regression, rewrite/attempt
    stats, packet/temporal/safety/budget gates, fresh-run stability, sealed
    execution count và claim ceiling.

## 11. Quyết định còn mở trước implementation Phase 7.5

Canonical BGE-M3 dense 1024-D/effective 512, schema `CO_PHIEN_BAN`, một
`idx_phienban`, Neo4j/driver pin, ID convention, Qwen baseline `qwen3:8b`
không adapter và hướng retrieval local-exact + graph expansion Phase 6 v1.3
đã được khóa; không còn là câu hỏi mở. Các điểm sau vẫn phải được giải quyết
đúng phạm vi:

1. Hai file audit 07/2026 phải được tìm lại hoặc provenance của các quyết định
   CR-1..CR-6 phải được xác nhận trong tài liệu hiện hành.
2. Gold hiện vẫn là Codex-assisted. Cần reviewer pháp lý độc lập ký
   `review_status=approved` trước mọi claim legal-reviewed; nếu chưa có thì kết
   quả cao nhất vẫn là `TECHNICAL_PASS`.
3. `reference_hardware.json` đã được dùng cho Phase 5/6. Mọi benchmark
   remediation phải ghi lại đúng CPU/RAM/GPU, Python/Docker, device,
   thread/concurrency và không ghi đè timing lịch sử.
4. Raw/local cache tiếp tục không publish. Cần `risk-compliance.md` và người
   chịu trách nhiệm review điều khoản nguồn, `output_license` và GPLv3/Community
   caveat trước khi chia sẻ corpus, artefact hoặc demo ra ngoài.
5. Phase 7.5 bản đầu đã chạy replacement sealed đúng một lần và fail 1/12.
   Cohort đó không bị reopen/tune/retry và chỉ là seen regression của R4.
6. R4 đã freeze một version và sealed cohort mới, chạy đúng một lần và đạt
   12/12. Deterministic Verification là composition duy nhất được tiếp tục;
   specialist, Case File integration và full multi-agent vẫn bị chặn; xem
   `phase7_5-completion-report.md`.

---

**Điểm dừng:** Phase 0–6 đã đạt technical gate. Phase 7.5 R4 đạt
`TECHNICAL_PASS_FOR_ISOLATED_RETRIEVAL_EVIDENCE_SUBAGENT`; bước tiếp theo chỉ
là lập kế hoạch và kiểm thử deterministic Verification. Chưa có quyền claim
Q&A/current-law accuracy, Specialist hoặc full multi-agent. Legal LoRA không
thuộc PoC; audit provenance, independent legal review và chính sách
lưu/phân phối dữ liệu không được bỏ qua.
