# Metadata integration 1508 — đặc tả kỹ thuật

Ngày lập: 2026-08-15
Kiến trúc đối chiếu: `document/architecture 150826.md`

## 1. Mục tiêu và tiêu chuẩn hoàn tất

Tài liệu này thay thế đề xuất tích hợp metadata trước đó. Một implementation chỉ
được xem là đúng đặc tả khi đồng thời thỏa tất cả điều kiện sau:

1. giữ nguyên toàn bộ predecessor lịch sử và stack mặc định được mô tả trong
   `architecture 150826`;
2. không sửa vector, ma trận, `build/poc/retrieval/metadata.jsonl`, graph schema,
   temporal policy, evidence packet hoặc verifier trong Phase 16.1;
3. materialize metadata vào một sidecar có schema, provenance và SHA-256 riêng;
4. chỉ gắn metadata vào observation của retrieval planner khi profile opt-in được
   chọn và chỉ khi deterministic selection policy chưa quyết định;
5. không biến metadata thành chính văn pháp luật, evidence extract, citation hoặc
   đầu vào xác minh nội dung;
6. chế độ `off` cho output và đường thực thi tương đương baseline hiện hành;
7. mọi thay đổi hành vi về ranking, tool-call hoặc contextual embedding phải nằm ở
   phase/gate riêng, không được lén ghép vào Phase 16.1;
8. pass toàn bộ contract test, regression test và exit checklist tại cuối tài liệu.

“Tích hợp xong” trong tài liệu này là trạng thái kỹ thuật có kiểm chứng, không phải
cam kết độ chính xác pháp lý, blind-validation, production readiness hoặc bảo đảm
hiệu năng theo số liệu của hai bài báo.

## 2. Nguồn được dùng và thứ tự ưu tiên

### 2.1 Nguồn nghiên cứu

- `../Metadata/Metadatadriven.pdf` — *Metadata-Driven Retrieval-Augmented
  Generation for Financial Question Answering* (Dadopoulos et al., 2025).
- `../Metadata/2604.20144v1.pdf` — *An Agentic Approach to Metadata Reasoning*
  (Zhang et al., 2026).

### 2.2 Nguồn kiến trúc/code

Khi tài liệu cũ, report và code mâu thuẫn, implementation phải dùng thứ tự:

1. code/config reachable từ entrypoint hiện hành;
2. artifact/manifest đã pin hash;
3. `document/architecture 150826.md` để xác định snapshot và claim boundary;
4. completion report/plan lịch sử chỉ dùng làm context.

Các file tối thiểu phải đọc trước khi implement:

- `poc/scripts/debug_ui.py`;
- `poc/scripts/38_phase15_demo_e2e_matrix.py`;
- `poc/src/legal_poc/retrieval.py`;
- `poc/src/legal_poc/embedding.py`;
- `poc/src/legal_poc/retrieval_agent.py`;
- `poc/src/legal_poc/retrieval_agent_models.py`;
- `poc/src/legal_poc/phase15_round18.py`;
- `poc/src/legal_poc/phase15_round18_role_aware.py`;
- `poc/src/legal_poc/phase15_4_deepseek_runtime.py`;
- `poc/src/legal_poc/phase15_5_authority_scope.py`;
- `poc/src/legal_poc/verification.py`;
- `poc/src/legal_poc/specialist_engine.py`;
- `poc/src/legal_poc/curation.py`;
- `poc/config/embedding_text_policy.yaml`;
- `poc/config/phase15_1_round18_on_demand.yaml`;
- `poc/config/core_documents.yaml`;
- `poc/config/neo4j_import.yaml`.

Không được hard-code count từ tài liệu để thay cho việc đọc artifact. Snapshot trong
`architecture 150826` ghi 152 văn bản approved, 155 `VanBan` có support overlay,
11.400 `PhienBan`, 8.428 temporal `verified`, 2.971 `unverified` và 1
`never_effective`; nhưng clone sạch không commit local matrix/manifest mới. Builder
phải đọc và kiểm tra artifact thật, hoặc dừng với lỗi thiếu artifact.

## 3. Những điểm đúng từ đề xuất cũ và cách dùng đúng

### 3.1 Ý đúng được giữ

- Metadata phải được phân tầng thành indexed, attached và on-demand; không dồn tất
  cả vào một prompt.
- Domain/temporal prefilter deterministic hiện tại phải được giữ.
- Graph expansion theo relation pháp lý có kiểm soát không được thay bằng expansion
  mềm dựa trên entity/cluster do LLM sinh.
- Attached metadata là bước giá trị/rủi ro tốt để thử trước tool-call và contextual
  embedding.
- Metadata do LLM sinh không được đi vào citation hoặc verification path.
- Phải đo recall và precision riêng; không dùng một điểm F1 tổng để che mất recall
  giảm.
- Contextual embedding phải là collection/artifact song song và default-off.
- Mỗi successor phải có profile ID, predecessor hash, artifact hash, claim boundary
  và rollback rõ ràng.

### 3.2 Diễn giải đúng số liệu hai bài báo

Các số sau chỉ là bằng chứng nghiên cứu ngoại miền, không phải threshold mặc định
cho repo này:

- Ở bài A, standard naive có F1 32,9; standard hybrid không rerank là 30,4;
  standard hybrid có rerank là 38,9. Vì vậy `32,9 → 38,9` không cô lập riêng tác
  động của reranker; so sánh hybrid cô lập hơn là `30,4 → 38,9`.
- Cấu hình contextual mạnh đạt F1 44,1 so với 38,9 của standard counterpart, nhưng
  Claim Recall ở cặp tương ứng giảm từ 48,2 xuống 42,3. Đây là lý do recall phải là
  gate độc lập.
- Pre-retrieval file filter/query rewrite trong bài A có Claim Recall `50,7 → 47,7`
  trong khi F1 chỉ tăng khoảng 0,3; không được dùng để biện minh cho LLM filter ở
  repo này.
- Metadata reranker bốn feature của bài A đạt khoảng 43,2, gần Cohere 44,4; điều
  này ủng hộ thử nghiệm feature-based reranking, không chứng minh bốn trọng số 25%
  sẽ chuyển giao sang luật Việt Nam.
- Metadata-driven expansion của bài A làm F1 `37,3 → 33,2` và hallucination
  `14,7 → 22,2`; không được bê sang graph expansion hiện tại.
- Bài B cho thấy attached metadata cải thiện trung bình và giảm số bước, nhưng đây
  là table selection trong data lake. Riêng domain Legal của benchmark đó, attached
  metadata giảm từ 63,09 xuống 61,27. Không được nói attached metadata chắc chắn
  cải thiện legal passage retrieval.

## 4. Các lỗi trong đề xuất cũ và quyết định sửa

| Nhận định/đề xuất cũ                                                     | Thực tế hiện hành                                                                                                                                                | Quyết định trong spec này                                                                                                                                  |
| ------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| “Không có reranker thật”                                                   | Round18 đã tạo pool 10 Điều, dùng dense + BM25/RRF và BGE-M3 ColBERT body/title trước khi trả top 5. Role-aware và authority/scope là guard kế tiếp.   | Không thay Round18 và không gọi hai guard là toàn bộ reranker. Metadata reranking là thí nghiệm successor riêng.                                    |
| Planner chỉ thấy candidate ID + text                                          | `CandidateObservation` đã có rank, score, owner/Điều/version/source IDs, source descriptor, temporal status/dates và extracts.                               | Chỉ bổ sung metadata chưa có; không tạo schema song song trùng lặp vô ích.                                                                           |
| Metadata cấp văn bản không đi vào retrieval                               | Round18 đã đọc`data/raw/poc/metadata.jsonl` qua side-channel `base_tools.authority` cho identity/type/authority logic.                                       | Nói chính xác là metadata chưa có contract attached thống nhất cho planner và chưa được index trong vector baseline.                              |
| `VerificationChecker` tương đương/mạnh hơn `joinability_check()`     | Hai thành phần giải bài toán khác nhau: verifier kiểm evidence pháp lý;`joinability_check()` của bài B kiểm quan hệ bảng phục vụ source selection. | Không thay verifier bằng metadata tool và không dùng verifier làm lý do bỏ qua source-selection metadata.                                              |
| C3/C4/C5 đều được chấm sau retrieval                                      | C3 hiện chỉ kiểm scoped one-hop`HUONG_DAN`; C4 đang hard-code true vì dựa vào Phase 6/7; numeric C5 route trước retrieval.                                | Tool tương lai không được tuyên bố đã “chuyển” ba checklist này nếu chưa refactor và test specialist state machine.                           |
| Rewrite chưa dedup                                                             | `_decision_errors()` đã chặn rewrite trùng chính xác sau normalize bằng `DUPLICATE_REWRITE`.                                                              | Chỉ bổ sung nhận diện candidate set lặp qua các rewrite khác nhau; v1 chỉ annotate, không tự loại.                                                  |
| Prefix metadata sẽ đẩy phần đuôi văn bản khỏi 512 token                | Pipeline hiện chia cửa sổ toàn bộ text và mean-pool các window; không cắt bỏ toàn bộ phần đuôi.                                                       | Rủi ro đúng là tăng số window, thay trọng số mean-pooling, làm loãng/tăng ảnh hưởng metadata và tăng chi phí. Phải đo đúng cơ chế này. |
| Có blind harness sẵn để promote                                             | Round22 manifest đang`FROZEN_AWAITING_INDEPENDENT_PRIVATE_HOLDOUT`; checkout không có private holdout sẵn dùng.                                               | Dev/exposed evaluation chỉ dùng cho engineering. Không được claim blind pass/promotion.                                                                  |
| Filter hiện tại “không giảm recall”                                       | Filter deterministic và phù hợp kiến trúc, nhưng chưa có bằng chứng zero-recall-loss cho mọi query.                                                       | Giữ filter vì contract hiện hành; tiếp tục đo dated/undated recall, không đưa ra claim tuyệt đối.                                                 |
| `core_documents.yaml` phủ metadata chất lượng cao cho corpus              | File chỉ có 14 document entries, trong khi snapshot có 152 approved documents và 11.400 versions.                                                                | Absence khỏi core registry nghĩa là`not_registered`, không phải “không có role”. Document metadata corpus-wide lấy từ raw metadata side-channel.  |
| Thêm trực tiếp field vào`build_local_exact_artifacts()` là rủi ro thấp | Việc đó đổi`metadata.jsonl`, manifest/hash của frozen retrieval artifact và ảnh hưởng nhiều predecessor.                                                | Phase 16.1 dùng sidecar mới; không sửa artifact Phase 5/6/Round18.                                                                                         |
| Tạo`authority_rank` 14 bậc từ tài liệu target                            | `hierarchy_rank.yaml` chưa tồn tại trong code/config hiện hành. Runtime chỉ có authority band 0/1/2.                                                        | Không invent`authority_rank`. Chỉ attach `authority_band` tương thích với mapping hiện hành và provenance rõ ràng.                              |
| Mở pool 5 lên 25 và thay hai guard bằng scorer hợp nhất                   | Round18 cố định pool 10/output 5 và có top-five membership invariant; hai guard bảo vệ role/authority.                                                        | Cấm thay trong Phase 16.1. Mọi pool/ranking change phải preregister, chạy ablation và giữ role/authority guard ở phía sau.                             |

## 5. Baseline kiến trúc phải bảo toàn

Theo `architecture 150826` mục 4 và mục 8, UI mặc định hiện hành là:

```text
current-snapshot compatibility / Phase 7 baseline
  -> Round18 on-demand (pool 10 Điều; output top 5; RRF + ColBERT)
  -> ISO-date compatibility
  -> role-aware top-5 arbitration
  -> Phase 15.4 DeepSeek-primary retrieval planner
  -> Phase 15.5 authority/scope top-5 guard
  -> RetrievalEvidenceSubgraph
  -> VerificationChecker
  -> lao_dong specialist (+ numeric calculator trong UI)
```

Các default khác cần giữ:

- UI retrieval profile: `round18_role_aware`;
- Ollama compatibility: `frozen` (`0.32.7` chỉ opt-in);
- UI dynamic handoff: `shadow`; E2E CLI dynamic handoff: `off`;
- dynamic evidence recovery: `off`;
- Phase 16 metadata: phải thêm với default `off`;
- toàn stack tiếp tục là `NON_SEALED_DEMO_SUCCESSOR`.

Phase 16.1 được nối **sau khi runtime Phase 15.5 (hoặc Phase 15.8 đã compose tới
Phase 15.5) được dựng xong**:

```text
Phase 15.5 runtime
  -> install_phase16_metadata_successor(runtime)
       - tools: giữ nguyên object hiện tại
       - verifier: giữ nguyên checker và logic
       - config: tạo effective in-memory prompt successor
       - planner: rebuild theo effective config, giữ DeepSeek-primary/Ollama rollback
       - subgraph: MetadataAttachedRetrievalSubgraph
       - hashes: tạo successor hashes mới
```

Không chèn metadata vào trước domain/temporal filter và không làm fallback ngầm
sang profile khác khi metadata lỗi.

## 6. Ranh giới bắt buộc của Phase 16.1

### 6.1 Được thay đổi

- thêm file source/config/test/script mới của Phase 16;
- tạo sidecar catalog và manifest mới dưới `build/poc/phase16_metadata/`;
- tạo effective prompt config trong memory khi mode `attached`;
- thay instance `retrieval_runtime.subgraph` bằng subclass successor;
- bổ sung option UI/CLI nhưng default phải `off`;
- cập nhật runtime/verification/specialist contract hash và stack ID cho successor.

### 6.2 Tuyệt đối không thay đổi

- `poc/src/legal_poc/retrieval.py`;
- `poc/src/legal_poc/embedding.py`;
- `poc/src/legal_poc/retrieval_agent.py`;
- `poc/src/legal_poc/retrieval_agent_models.py`;
- `poc/src/legal_poc/phase15_round18.py`;
- `poc/src/legal_poc/phase15_round18_role_aware.py`;
- `poc/src/legal_poc/phase15_5_authority_scope.py`;
- `poc/src/legal_poc/verification.py`;
- `poc/config/embedding_text_policy.yaml`;
- các frozen gold/report/manifest/predecessor profile;
- Neo4j node/edge schema;
- `RetrievalHit`, `CandidateObservation`, `RetrievalAgentDecision`,
  `RetrievalAttempt`, `EvidencePacket` và verified output schemas.

Nếu implementation buộc phải sửa một file trong danh sách này, phải dừng Phase
16.1, lập design change riêng và chứng minh không còn cách successor composition.

### 6.3 Claim boundary

Profile phải chứa đúng các prohibited claims tối thiểu:

```yaml
prohibited_claims:
  - BLIND_VALIDATION_PASS
  - LEGAL_VALIDATION
  - PRODUCTION_READY
  - DEFAULT_PROMOTION
  - FROZEN_PREDECESSOR_EQUIVALENCE
  - CONTEXTUAL_EMBEDDING_PROMOTION
```

## 7. Thiết kế dữ liệu: sidecar deterministic

### 7.1 Lý do dùng sidecar

`build/poc/retrieval/metadata.jsonl` là input đã pin của Round18. Thêm field trực
tiếp làm đổi hash và phá boundary của predecessor dù vector bytes không đổi. Vì
vậy Phase 16.1 phải tạo:

```text
build/poc/phase16_metadata/
  metadata_catalog.v1.jsonl
  metadata_catalog.v1.manifest.json
  metadata_catalog.v1.coverage.json
```

Catalog có đúng một row cho mỗi `version_id` trong retrieval metadata hiện hành,
sắp xếp tăng dần theo `version_id`, serialize UTF-8 NFC, LF, JSON key sort, không
NaN và byte-deterministic.

### 7.2 Input và provenance

| Input                                    | Dùng cho                                                                                           | Không được suy ra                         |
| ---------------------------------------- | --------------------------------------------------------------------------------------------------- | --------------------------------------------- |
| `build/poc/retrieval/metadata.jsonl`   | version/owner/Điều/source IDs, domain, temporal interval, row index                               | document role/rank                            |
| `data/raw/poc/metadata.jsonl`          | title, document number, doc/legal type, area, scope, issuing authority, issue date, approved status | legal conclusion                              |
| `poc/config/core_documents.yaml`       | role của 14 document được đăng ký/approved                                                   | role cho document không có trong registry   |
| `build/poc/hierarchy/nodes.base.jsonl` | title Điều và kiểm tra ID tồn tại nếu cần                                                   | chuỗi display tự do không có trong source |
| Phase 15 authority mapping               | authority band 0/1/2 tương thích behavior hiện hành                                            | hierarchy rank 14 bậc                        |

Manifest phải ghi path, SHA-256 và row count của từng input; schema/rule version;
output SHA-256; số version; số document match/missing/ambiguous; số core-role
match/not-registered/ambiguous; temporal status histogram; thời điểm build chỉ nằm
trong manifest và không được làm catalog bytes mất tính deterministic.

### 7.3 Join rules

1. Key chính của catalog là `version_id`; duplicate ở retrieval metadata là lỗi.
2. Document join bằng exact `source_doc_name == doc_name` sau khi cả hai được ép
   thành string; không fuzzy-match tên/title.
3. Duplicate `doc_name` trong raw metadata là lỗi.
4. Chỉ attach document fields khi raw row có `review_status == "approved"`.
5. Nếu không có raw row, vẫn tạo catalog row tối thiểu với
   `document_metadata_status="unavailable"`; không loại candidate và không bịa
   default. Coverage report phải liệt kê source document bị thiếu.
6. Join core registry qua canonical document number. Mỗi entry phải map đúng một
   raw document. Core entry không match được ghi ở coverage là `not_mapped`; một
   raw document match nhiều core entries nhận row status `ambiguous`. Cả hai trường
   hợp đều không attach roles.
7. Document không nằm trong 14 core entries có
   `roles_status="not_registered"`, `roles=[]`. Điều này không có nghĩa document
   “không có vai trò pháp lý”.
8. Core row chỉ dùng nếu `review_status == "approved"`; role list sort/unique.
9. `sibling_version_count` là số row có cùng `owner_id`, không phải số version của
   toàn bộ Điều.
10. `authority_band` dùng đúng compatibility mapping hiện hành:
    `bo_luat|luat -> 2`, `thong_tu|quyet_dinh -> 0`, còn doc type đã biết -> 1.
    Khi doc type không biết, giá trị là `null`, không tự gán 1.
11. Không có `authority_rank` trong schema v1.
12. Không materialize `has_unresolved_sua_doi=false` hoặc boolean âm tương tự từ
    việc “không thấy edge”; bounded graph expansion không chứng minh quan hệ không
    tồn tại.

### 7.4 Schema row bắt buộc

Pydantic models phải kế thừa `StrictModel` (`extra="forbid"`). Contract logic
tương đương JSON sau:

```json
{
  "schema_version": "1.0",
  "version_id": "...",
  "row": 0,
  "owner_id": "...",
  "dieu_id": "...",
  "source_doc_name": "...",
  "domain_labels": ["lao_dong"],
  "temporal_status": "verified",
  "hieu_luc_tu": "2021-02-01",
  "hieu_luc_den": null,
  "document": {
    "metadata_status": "matched_approved_corpus",
    "title": "...",
    "document_numbers": ["145/2020/NĐ-CP"],
    "doc_type": "nghi_dinh",
    "legal_type": "...",
    "legal_area": "...",
    "scope": "trung_uong",
    "issuing_authority": "...",
    "issue_date": "2020-12-14"
  },
  "curated_roles": {
    "status": "approved_core_registry",
    "roles": ["core", "huong_dan"],
    "registry_key": "nghi_dinh_145_2020"
  },
  "authority": {
    "band": 1,
    "status": "mapped_from_approved_doc_type",
    "rule": "phase15_authority_band_compatible_v1"
  },
  "version_context": {
    "sibling_version_count": 3
  }
}
```

Các enum bắt buộc:

```text
document.metadata_status = matched_approved_corpus | unavailable | not_approved
curated_roles.status     = approved_core_registry | not_registered | ambiguous
authority.status         = mapped_from_approved_doc_type | unavailable
```

Nullable field phải hiện diện với `null`; không được lúc có lúc mất. `row` phải
khớp retrieval metadata nhưng runtime lookup dùng `version_id`, không dựa vào vị
trí dòng.

### 7.5 Field bị cấm attach vào planner

Không đưa các field sau vào planner observation: `reviewer`, `review_notes`, URL,
API URL, Hugging Face IDs, acquisition timestamp, source license text,
`selection_rules`, raw source filename/blob ID, hash nội bộ không cần thiết hoặc
bất kỳ text do LLM sinh.

## 8. Catalog builder và fail-safe behavior

### 8.1 File cần thêm

```text
poc/src/legal_poc/phase16_metadata_models.py
poc/src/legal_poc/phase16_metadata_catalog.py
poc/config/phase16_metadata_catalog.yaml
poc/scripts/52_phase16_metadata_catalog.py
tests/poc/test_phase16_metadata_catalog.py
```

### 8.2 Config build

`phase16_metadata_catalog.yaml` phải có:

```yaml
schema_version: "1.0"
rule_version: "2026-08-15.1"
status: "NON_SEALED_OFFLINE_SUCCESSOR"
catalog_schema: "metadata_catalog_v1"
authority_rule: "phase15_authority_band_compatible_v1"
inputs:                 # Neo4jArtifactSpec: path + sha256
  retrieval_metadata: {path: "...", sha256: "..."}
  raw_document_metadata: {path: "...", sha256: "..."}
  core_documents: {path: "...", sha256: "..."}
  hierarchy_nodes: {path: "...", sha256: "..."}
outputs:
  catalog: "build/poc/phase16_metadata/metadata_catalog.v1.jsonl"
  manifest: "build/poc/phase16_metadata/metadata_catalog.v1.manifest.json"
  coverage: "build/poc/phase16_metadata/metadata_catalog.v1.coverage.json"
```

Profile phải có `profile_id = canonical_json_hash(profile excluding profile_id)`.
Mọi input phải tồn tại và đúng hash trước khi parse. Không tự sửa hash trong cùng
build command.

### 8.3 Thuật toán build

```python
validate_profile_self_hash()
validate_all_input_sha256()
retrieval_rows = strict_read_jsonl(retrieval_metadata)
raw_by_doc = unique_index(raw_document_metadata, key="doc_name")
core_map = resolve_core_documents_by_canonical_number(raw_by_doc)
sibling_counts = Counter(row["owner_id"] for row in retrieval_rows)

catalog = []
for row in sorted(retrieval_rows, key=lambda r: str(r["version_id"])):
    validate_required_retrieval_fields(row)
    raw = approved_exact_document_join(row["source_doc_name"], raw_by_doc)
    roles = exact_core_role_join(raw, core_map)
    catalog.append(build_strict_catalog_row(row, raw, roles, sibling_counts))

assert unique(version_id)
assert set(catalog.version_id) == set(retrieval_rows.version_id)
write_catalog_atomically_and_deterministically()
write_coverage_without_affecting_catalog_bytes()
write_manifest_with_input_and_output_hashes()
read_back_and_validate_every_row()
```

### 8.4 Stop conditions

Builder phải fail non-zero khi input thiếu/drift hash, JSONL lỗi, duplicate key,
thiếu field version bắt buộc, date sai ISO, domain labels rỗng, row count vượt
budget cấu hình hoặc output hash/read-back không ổn định. Trường hợp source document
không có raw metadata không được làm mất version row; nó tạo row `unavailable` và
coverage warning như §7.3. Core mapping `not_mapped`/`ambiguous` vẫn được
materialize an toàn với roles rỗng, nhưng manifest phải mang
`activation_ready=false`; attached runtime phải từ chối catalog đó. Muốn activate,
phải sửa nguồn/registry có review rồi rebuild, không được override tại runtime.

Không download/rebuild corpus tự động trong builder. Clone hiện tại có thể thiếu
`build/poc` và `data/raw`; trạng thái đúng là dừng với
`METADATA_SOURCE_ARTIFACT_MISSING`, không tạo fixture giả.

## 9. Attached metadata runtime (Phase 16.1)

### 9.1 File cần thêm/sửa

Thêm:

```text
poc/src/legal_poc/phase16_metadata_runtime.py
poc/config/phase16_metadata_attached.yaml
tests/poc/test_phase16_metadata_runtime.py
```

Chỉ sửa entrypoint để expose opt-in sau khi core tests pass:

```text
poc/scripts/debug_ui.py
poc/scripts/38_phase15_demo_e2e_matrix.py
tests/poc/test_phase15_composition.py
tests/poc/test_phase15_demo_e2e_contract.py
```

### 9.2 Runtime profile

Profile attached phải gồm tối thiểu:

```yaml
schema_version: "1.0"
profile_id: "<canonical hash excluding profile_id>"
status: "NON_SEALED_OPT_IN_SUCCESSOR"
rule_version: "2026-08-15.1"
retrieval_profile: "round18_role_aware"
base_runtime: "phase15_5_authority_scope"
mode: "attached"
default_enabled: false
frozen_predecessors_modified: false
ranking_changes_allowed: false
evidence_contract_changes_allowed: false
candidate_repeat_policy: "annotate_only"
limits:
  max_candidates: 5
  max_metadata_chars_per_candidate: 700
  max_metadata_chars_total: 3500
  max_relation_target_ids_per_candidate: 8
artifacts:
  catalog: {path: "build/poc/phase16_metadata/metadata_catalog.v1.jsonl", sha256: "..."}
  catalog_manifest: {path: "build/poc/phase16_metadata/metadata_catalog.v1.manifest.json", sha256: "..."}
  phase15_5_profile: {path: "poc/config/phase15_5_authority_scope_guard.json", sha256: "..."}
  phase15_5_source: {path: "poc/src/legal_poc/phase15_5_authority_scope.py", sha256: "..."}
  retrieval_agent_source: {path: "poc/src/legal_poc/retrieval_agent.py", sha256: "..."}
  retrieval_agent_models: {path: "poc/src/legal_poc/retrieval_agent_models.py", sha256: "..."}
prompt:
  version: "phase16_metadata_attached_v1"
  instruction_suffix: "<nội dung đã freeze theo §9.6>"
prohibited_claims: [...]
```

Hash trong ví dụ là placeholder chỉ trong spec. Implementer phải tính từ artifact
thật sau khi code/config đã ổn định; không được điền hash giả hoặc bỏ validation.

### 9.3 Catalog loader

`MetadataCatalog` phải:

- load một lần khi install successor;
- validate manifest hash, catalog hash, input hashes được manifest khai báo và
  schema của mọi row;
- index unique theo `version_id`;
- lấy `base_tools` bằng `_unwrap_round18_tools(retrieval_runtime.tools)` theo pattern
  Phase 15.5 hiện hành, rồi xác nhận mọi version ID trong `base_tools.metadata` đều
  tồn tại trong catalog;
- không yêu cầu mọi catalog version phải eligible cho request hiện tại;
- immutable sau init;
- không đọc Neo4j hoặc gọi LLM.

Runtime phải từ chối manifest có `activation_ready=false`. Document row
`metadata_status=unavailable` vẫn hợp lệ và không làm mất candidate; core mapping
ambiguous/not-mapped thì không hợp lệ để activate vì có thể gắn role sai.

Nếu một hit runtime không tìm thấy `version_id`, request opt-in phải fail-closed với
typed error `METADATA_CATALOG_VERSION_MISSING`; không được bỏ candidate hoặc fallback
ngầm sang baseline trong cùng request.

### 9.4 Metadata gắn vào từng candidate

Không sửa `CandidateObservation`. `MetadataAttachedRetrievalSubgraph` kế thừa
`RetrievalEvidenceSubgraph` và chỉ override `_planner_decision()` để tạo một
planner-view mới từ state hiện có.

Candidate JSON gửi planner giữ nguyên tất cả field cũ và thêm duy nhất object
`attached_metadata`:

```json
{
  "candidate_id": "candidate_02_01",
  "rank": 1,
  "score": 0.0312,
  "owner_id": "...",
  "dieu_id": "...",
  "version_id": "...",
  "source_doc_name": "...",
  "source_descriptor": "...",
  "temporal_status": "verified",
  "hieu_luc_tu": "2021-02-01",
  "hieu_luc_den": null,
  "extracts": ["..."],
  "attached_metadata": {
    "schema_version": "1.0",
    "document": {
      "metadata_status": "matched_approved_corpus",
      "title": "...",
      "document_numbers": ["145/2020/NĐ-CP"],
      "doc_type": "nghi_dinh",
      "scope": "trung_uong",
      "issuing_authority": "...",
      "issue_date": "2020-12-14"
    },
    "curated_roles": {
      "status": "approved_core_registry",
      "roles": ["core", "huong_dan"]
    },
    "authority": {
      "band": 1,
      "status": "mapped_from_approved_doc_type"
    },
    "version_context": {
      "sibling_version_count": 3
    },
    "observed_graph": {
      "scope": "candidate_bounded_expansion_only",
      "edge_type_counts": {"HUONG_DAN": 1},
      "target_ids": ["..."],
      "truncated": false
    },
    "repeat": {
      "version_appearance_count": 2,
      "candidate_set_repeat_count": 1,
      "same_set_as_previous_attempt": true
    }
  }
}
```

`observed_graph` được tính chỉ từ `state["candidate_items"][candidate_id].graph_edges`
đã có sẵn. Chỉ chấp nhận relation type thuộc schema hiện hành; count theo `type`;
endpoint IDs sort/unique và bị giới hạn. Không query thêm graph trong Phase 16.1.
Field `scope` bắt buộc để model không diễn giải “không thấy edge” thành “không có
edge trong toàn graph”.

### 9.5 Candidate-set repeat annotation

Candidate ID thay đổi theo attempt, nên dedup phải dùng `version_id`:

```python
current_ordered = [candidate.version_id for candidate in candidates]
current_set = sorted(set(current_ordered))
set_fingerprint = canonical_json_hash({"version_ids": current_set})
ordered_fingerprint = canonical_json_hash({"version_ids": current_ordered})

prior_sets = [
    sorted({candidate.version_id for candidate in trace.candidates})
    for trace in state.get("traces", [])
]
candidate_set_repeat_count = sum(prior == current_set for prior in prior_sets)
version_appearance_count = 1 + sum(
    candidate.version_id == current.version_id
    for trace in prior_traces
    for candidate in trace.candidates
)
```

V1 là `annotate_only`: vẫn gửi `source_descriptor` và extracts hiện tại. Không thay
chúng bằng “Appeared N times”, vì evidence text vẫn cần cho selection/safety và
candidate IDs là attempt-scoped. Compression chỉ được thử ở successor sau khi có
test chứng minh không làm tăng abstain/sai selection.

Repeat annotation không tự chặn `REWRITE`. Exact duplicate query đã được base code
chặn bằng `DUPLICATE_REWRITE`; candidate-set repeat là tín hiệu khác.

### 9.6 Prompt successor

Không sửa `phase7_5_retrieval_agent_r2.yaml`. Tạo effective config bằng
`model_copy()` và append instruction suffix đã hash. Suffix phải nói rõ:

```text
attached_metadata là dữ liệu hỗ trợ phân biệt nguồn, không phải chính văn luật và
không được dùng để tạo citation. extracts vẫn là bằng chứng nội dung chính. Chỉ
dùng document_numbers/doc_type/scope/roles/authority band để phân biệt candidate
khi phù hợp trực tiếp với câu hỏi. roles status not_registered nghĩa là chưa được
đăng ký trong core registry, không có nghĩa văn bản không có vai trò. observed_graph
chỉ phản ánh bounded expansion; thiếu một edge không chứng minh edge không tồn tại.
Không được override temporal eligibility hoặc chọn ID ngoài candidate list. Nếu
candidate set lặp lại, cân nhắc ACCEPT/ABSTAIN hay rewrite khác trong budget nhưng
không suy diễn metadata còn thiếu.
```

Rebuild planner bằng effective config theo provider bridge hiện hành để DeepSeek
primary và Ollama rollback đều nhận cùng prompt. Không wrap planner cũ bằng cách
nhét instruction vào vùng `<UNTRUSTED_TOOL_OBSERVATION>`.

Free-text metadata (`title`, `issuing_authority`, `scope`) vẫn là untrusted data.
Áp dụng prompt-injection patterns hiện hành cho từng field. Nếu field vi phạm, bỏ
field đó khỏi planner-view và thêm code
`METADATA_FIELD_OMITTED:<candidate_id>:<field_name>` vào
`state["observation_warnings"]`; không loại hit, không sửa catalog và không đưa
chuỗi vi phạm vào warning. Base `_apply_decision()` chỉ ghi các warning này vào
trace, không biến chúng thành reason làm fail request.

### 9.7 Observation budget

Giữ `max_observation_chars=16000` của base config. Không tự tăng context budget.
Trước khi gọi planner:

1. build full metadata view;
2. nếu phần metadata vượt 700 ký tự/candidate, bỏ lần lượt optional fields theo thứ
   tự `issuing_authority`, `scope`, `title`, `observed_graph.target_ids`;
3. nếu tổng metadata vượt 3500 ký tự, áp dụng cùng thứ tự trên toàn candidate;
4. nếu một candidate vẫn vượt 700 ký tự sau khi bỏ optional fields, bỏ toàn bộ
   `attached_metadata` của candidate đó và ghi status `omitted_candidate_budget`;
   không cắt giữa chuỗi hay JSON;
5. nếu full prompt vẫn vượt base budget nhưng base observation vừa, gửi base
   observation và `metadata_attachment_status="omitted_budget"`;
6. nếu ngay base observation vượt budget, giữ behavior base
   `OBSERVATION_BUDGET_EXCEEDED`.

Việc tính length phải dùng đúng JSON serialization (`ensure_ascii=False`,
`sort_keys=True`) và prompt/schema thực tế của planner. Không cắt chuỗi JSON giữa
chừng.

### 9.8 Deterministic fast path

`selection_policy` chạy trước `_planner_decision()`. Nếu nó trả
`FAST_PATH_PRIMARY`, `FAST_PATH_STRUCTURAL` hoặc `FAST_PATH_SOURCE`, attached
metadata không được chạy và không được thay decision. Đây là chủ ý để Phase 16.1
không can thiệp deterministic guard hiện hành.

### 9.9 Installer và contract hash

Pseudocode bắt buộc:

```python
def install_phase16_metadata_successor(runtime, *, retrieval_profile):
    profile = load_and_validate_phase16_profile()
    if retrieval_profile != "round18_role_aware":
        raise RetrievalAgentError("Phase 16 metadata requires round18_role_aware")

    verification_runtime = runtime.verification_runtime
    retrieval_runtime = verification_runtime.retrieval_runtime
    if not isinstance(retrieval_runtime.tools, AuthorityScopeRetrievalAdapter):
        raise RetrievalAgentError("Phase 16 requires the Phase 15.5 predecessor")
    base_hash = retrieval_runtime.runtime_contract_hash
    tools_before = retrieval_runtime.tools

    catalog = MetadataCatalog.load(profile)
    effective_config = build_metadata_effective_config(
        retrieval_runtime.config, profile.prompt
    )
    planner = build_phase15_retrieval_planner(effective_config)

    successor_hash = canonical_json_hash({
        "schema_version": "1.0",
        "base_retrieval_contract_hash": base_hash,
        "metadata_profile_id": profile.profile_id,
        "metadata_catalog_sha256": profile.artifacts["catalog"].sha256,
        "effective_prompt_hash": canonical_json_hash(
            effective_config.prompt.model_dump(mode="json")
        ),
        "successor": "phase16_metadata_attached_v1"
    })

    retrieval_runtime.config = effective_config
    retrieval_runtime.planner = planner
    retrieval_runtime.subgraph = MetadataAttachedRetrievalSubgraph(
        effective_config,
        retrieval_runtime.phase7.config,
        tools_before,
        planner,
        runtime_contract_hash=successor_hash,
        source_descriptors=retrieval_runtime.source_descriptors,
        metadata_catalog=catalog,
        metadata_profile=profile,
    )
    retrieval_runtime.runtime_contract_hash = successor_hash
    assert retrieval_runtime.tools is tools_before

    update_compatibility_and_experimental_stack_ids()
    recompute_verification_contract_hash()
    recompute_specialist_contract_hash()
    return runtime
```

Installer phải idempotent: cài lần hai cùng profile trả runtime hiện có; cài profile
khác lên một Phase 16 runtime đã cài phải fail, không stack nhiều metadata layer.

Không tái tạo checker. Chỉ cập nhật `verification_runtime.runtime_contract_hash`
bằng `verification_contract_hash(...)`, rồi cập nhật specialist contract/stack IDs
theo pattern Phase 15.4/15.5.

### 9.10 UI và CLI

Thêm `metadata_mode` với đúng hai giá trị:

```text
off       # default, không load/validate catalog
attached  # opt-in, chỉ hỗ trợ round18_role_aware
```

Trong `debug_ui.py`:

- selectbox index 0 là `off`;
- đưa mode vào `get_runtimes()` và toàn bộ session cache key;
- build runtime hiện hành trước, rồi mới gọi installer nếu `attached`;
- nếu profile khác `round18_role_aware`, hiển thị lỗi và dừng;
- không tự bật contextual embeddings, reranker hay tools.

Trong E2E CLI:

- thêm `--metadata-mode {off,attached}`, default `off`;
- report phải ghi mode, metadata profile ID/catalog hash khi attached;
- không đổi default handoff/recovery/compatibility.

## 10. Metadata reranking — Phase 16.2, không nằm trong PR đầu

### 10.1 Thực tế cần bảo toàn

Round18 đã là retrieval/reranking pipeline. Metadata scorer không được “thay thế hai
reranker ad-hoc”, vì role-aware và authority/scope là safety-oriented arbitration
và chạy sau Round18. Không đổi pool 10 thành 25 theo paper.

### 10.2 Thứ tự triển khai bắt buộc

1. `shadow_score`: tính score/feature trên đúng top 5 hiện hành, không reorder.
2. Đo feature coverage, correlation, recall@5, MRR, top-1, temporal validity,
   verification outcomes và latency trên cohort preregistered.
3. Ablate từng feature và weight; không copy trọng số 25% của bài A.
4. Chỉ khi có gate riêng mới tạo active successor.
5. Nếu active successor được phép reorder, role-aware và authority/scope guard phải
   vẫn là các arbiter cuối; explicit instrument identity và temporal eligibility
   không được metadata score override.

### 10.3 Feature được phép thử

- original RRF/retrieval score;
- exact instrument-number/type match bằng logic hiện hành;
- role compatibility bằng alias/rule đã pin;
- authority band 0/1/2 đã có provenance;
- query overlap với title/document number và curated role;
- observed legal-relation coherence có scope bounded rõ ràng.

`entity_freq` và `cluster_coherence` của bài A không có ánh xạ pháp lý hiển nhiên;
không được đổi tên thành concept frequency/chain coherence rồi đưa vào active score
mà không có qrels và ablation. Không dùng `authority_rank` cho đến khi có config
source-of-law, review và test riêng.

### 10.4 Candidate pool change

Thay `article_pool_k=10`, `output_top_k=5`, top-five set hoặc candidate membership là
thay đổi retrieval backend thật. Việc đó cần profile mới, artifact/hash mới,
preregistration mới, regression Round18 riêng và cập nhật `architecture 150826`
sau khi promote. Không nằm trong Phase 16.1/16.2 shadow.

## 11. On-demand metadata tools — Phase 16.3, deferred

### 11.1 Vì sao không thể chỉ “đăng ký ba tool”

Action hiện tại chỉ có `ACCEPT | REWRITE | ABSTAIN`. Không có action/tool loop,
tool budget hoặc output schema cho inspection. Do đó tool-call thật đòi một
successor state machine mới; thêm function mà không sửa graph không tạo ra behavior.

### 11.2 Điều kiện trước khi làm

- Phase 16.1 attached evaluation phải cho thấy metadata còn thiếu đúng tại decision
  time;
- phải có model/action/output successor riêng, không sửa frozen base model;
- phải preregister budget và typed failure;
- verifier và specialist checklist vẫn giữ nguyên cho đến khi có refactor riêng.

### 11.3 Thiết kế successor tối thiểu

Action mới nằm trong model Phase 16 riêng:

```text
ACCEPT | REWRITE | ABSTAIN | INSPECT
```

`INSPECT` chỉ nhận tool name trong closed enum, candidate ID đang có và argument
được code validate. Graph:

```text
planner_decision
  -> INSPECT -> execute_metadata_tool -> planner_decision
  -> ACCEPT  -> base commit_packet
  -> REWRITE -> base bounded retrieval loop
  -> ABSTAIN -> finalize
```

Inspection không tăng retrieval attempt nhưng có `max_inspection_calls` riêng, tối
đa 2/request; output deterministic, bounded, hashable và không chứa model-authored
facts.

Tool có thể thử:

- `version_timeline(owner_id, as_of_date)`: đọc sidecar/graph, trả version IDs,
  verified intervals và ambiguity flags;
- `bounded_relation_lookup(candidate_id, relation_types)`: trả edge IDs/types/endpoints
  trong allowlist và budget;
- `term_presence(candidate_id, terms)`: exact normalized presence trong authoritative
  owner text, không trả diễn giải.

Không gọi các tool này là `C3/C4/C5 checker`:

- C3 hiện là scoped one-hop `HUONG_DAN`, không phải full Luật→NĐ→TT chain;
- C4 hiện dựa vào Phase 6/7 và hard-code true ở specialist checklist;
- numeric C5 route trước retrieval và chỉ hỗ trợ các formula đã đăng ký.

`VerificationChecker` luôn là cửa deterministic sau evidence commit; metadata tool
không được bypass hoặc thay verifier.

## 12. Contextual/indexed metadata — Phase 16.4, experiment-only

### 12.1 Không sửa collection hiện hành

Baseline đang dùng bare source text, BGE-M3 1024 chiều, effective 512 token,
paragraph/sentence/token windows, overlap 64 và `window_mean_v1`. File
`embedding_text_policy.yaml` còn chủ động reject metadata/prefix. Không đổi nó.

Tạo config/artifact song song, ví dụ:

```text
poc/config/phase16_contextual_embedding.yaml
build/poc/phase16_contextual_embedding/vectors.f32.npy
build/poc/phase16_contextual_embedding/row_index.jsonl
build/poc/phase16_contextual_embedding/metadata.jsonl
build/poc/phase16_contextual_embedding/manifest.json
```

### 12.2 Metadata được phép index trước

Chỉ dùng deterministic fields có provenance:

```text
doc_type | canonical document number | approved curated roles
issue_date | effective interval | owner_id | dieu_id
```

Không index `retrieval_nuggets`, inferred legal relationship, answered questions,
summary hoặc discrimination description do LLM sinh trong vòng đầu.

### 12.3 Hai variant phải preregister, không trộn

- `prefix_once_v1`: prefix metadata đúng một lần trước source text rồi chạy nguyên
  windowing hiện hành. Validator phải chứng minh mọi source character vẫn được phủ.
- `dual_vector_late_fusion_v1`: embed metadata riêng, giữ content vectors nguyên
  bản và fuse score ở retrieval. Variant này thay scoring contract nên phải có
  profile/harness riêng.

Không prefix metadata vào mọi window nếu chưa có ablation, vì nó nhân trọng số
metadata theo số window. Với `prefix_once_v1`, metadata có thể tạo thêm window và
thay mean vector; rủi ro là weighting/dilution/latency, không phải đơn giản “cắt mất
đuôi”.

Query vẫn là raw legal question; không sinh query metadata bằng LLM. Contextual
metadata không đi vào owner raw text, extract hash, provenance hash, citation text
hoặc verifier substring check.

### 12.4 Gate promotion

Contextual candidate chỉ được cân nhắc promote khi trên independent holdout:

- candidate recall@5 không thấp hơn baseline theo threshold preregistered;
- temporal-valid recall không thấp hơn;
- context precision/MRR/top-1 có cải thiện hoặc non-inferior theo objective đã khóa;
- verification validity, safety và budget compliance là 100%;
- không tăng abstention bất hợp lý;
- latency/memory nằm trong budget;
- có legal/human review phù hợp.

Round22 hiện chưa có independent private holdout, nên chưa thể dùng nó để tuyên bố
gate này pass.

## 13. Kiểm thử bắt buộc cho Phase 16.1

### 13.1 Catalog unit tests

1. profile self-hash và input artifact hash pass/fail;
2. deterministic output: hai build từ cùng input có cùng bytes/hash;
3. duplicate version/doc key fail;
4. catalog version set đúng bằng retrieval version set;
5. missing raw document tạo `unavailable`, không drop row;
6. non-approved raw row không attach fields;
7. core number exact match, row status not-registered/ambiguous và coverage
   not-mapped;
8. absence trong core registry không biến thành negative role;
9. authority band mapping đúng 2/1/0/null;
10. sibling count theo `owner_id`;
11. ISO/null temporal contract;
12. schema `extra=forbid`, stable ordering và UTF-8/NFC/LF;
13. manifest/coverage histogram khớp row thực;
14. missing local build/raw artifact fail rõ ràng, không download.

### 13.2 Runtime unit tests

1. loader từ chối catalog/manifest drift và missing version;
2. mode off không load catalog;
3. attached chỉ chấp nhận `round18_role_aware`;
4. installer idempotent và giữ identity của `retrieval_runtime.tools`;
5. successor hash thay đổi khi catalog/profile/prompt đổi;
6. verification và specialist contract hash được recompute;
7. spy planner thấy đúng nested attached metadata;
8. deterministic fast path không gọi metadata builder/planner;
9. free-text injection field bị omit nhưng candidate vẫn còn;
10. graph summary chỉ dùng candidate-local bounded edges;
11. target IDs sort/unique/truncate đúng budget;
12. repeat count dùng `version_id`, không dùng attempt-scoped candidate ID;
13. annotate-only giữ nguyên source descriptor/extracts;
14. exact duplicate rewrite guard base vẫn hoạt động;
15. metadata budget pruning giữ JSON hợp lệ và fallback base observation;
16. planner decision schema vẫn là base `RetrievalAgentDecision`;
17. committed EvidencePacket và verifier input không chứa attached metadata;
18. DeepSeek primary và Ollama rollback đều dùng effective prompt version.

### 13.3 Composition/regression tests

Ma trận tối thiểu:

| Retrieval              | Ollama compatibility | Metadata | Kỳ vọng                |
| ---------------------- | -------------------- | -------- | ------------------------ |
| `round18_role_aware` | frozen               | off      | baseline hiện hành     |
| `round18_role_aware` | frozen               | attached | Phase 16 successor       |
| `round18_role_aware` | 0.32.7               | off      | Phase 15.8 hiện hành   |
| `round18_role_aware` | 0.32.7               | attached | Phase 15.8 → 15.5 → 16 |
| profile khác          | bất kỳ             | attached | fail trước request     |

Ngoài focused tests phải chạy regression của Round18/date/role/provider/authority,
retrieval agent, verifier, specialist, Phase 15 composition, UI/E2E contract và
full suite. Không sửa expected historical hash để “làm xanh” test; nếu frozen drift
đã được kiến trúc ghi nhận, report riêng existing failure với evidence.

Lệnh gợi ý sau khi môi trường đầy đủ:

```powershell
python -m pytest -q tests/poc/test_phase16_metadata_catalog.py tests/poc/test_phase16_metadata_runtime.py
python -m pytest -q tests/poc/test_phase15_round18.py tests/poc/test_phase15_round18_role_aware.py tests/poc/test_phase15_5_authority_scope.py tests/poc/test_phase15_composition.py tests/poc/test_phase15_demo_e2e_contract.py
python -m pytest -q tests/poc
```

Không tuyên bố live E2E pass nếu máy thiếu build artifacts, Neo4j, CUDA/BGE cache,
provider credential hoặc pinned Ollama state.

## 14. Evaluation và promotion gates

### 14.1 Metrics phải báo cáo riêng

- candidate Recall@5 theo Điều/Khoản gold;
- temporal-valid Recall@5;
- MRR và top-1 accuracy;
- selected evidence precision/relevance;
- `VERIFIED / REJECTED / PASSTHROUGH_ABSTAIN`;
- abstention reason histogram;
- retrieval attempts, rewrites, model decisions, expansion calls;
- candidate-set repeat rate;
- observation budget omission rate;
- p50/p95 latency và token/character observation size;
- safety/budget/schema compliance.

### 14.2 Gate kỹ thuật Phase 16.1

- mode off: cùng input/environment phải giữ retrieval hits, ranking,
  EvidencePacket/verification behavior và không load catalog;
- attached: retrieval tools/hits/ranking trước planner phải giống off 100%;
- catalog row coverage theo retrieval versions: 100%;
- schema/provenance/hash/budget/safety compliance: 100%;
- không có silent fallback;
- không có metadata trong evidence/citation/verifier payload;
- mọi behavioral delta của planner được report theo từng query, không gộp thành
  “improvement” nếu chưa có ground truth.

### 14.3 Gate behavior để promote default

Default không được đổi chỉ vì unit/full suite xanh. Cần cohort mới, khóa trước,
không dùng để tune; independent private holdout; so sánh paired với baseline; và
phê duyệt claim/legal phù hợp. Khi chưa có Round22 private holdout, trạng thái cao
nhất là `NON_SEALED_OPT_IN_EVALUATED`.

## 15. Rollout và rollback

### 15.1 Rollout

1. Commit models/catalog builder/config/tests, chưa nối UI.
2. Build sidecar trên môi trường có artifact đầy đủ; freeze catalog/manifest hashes.
3. Commit runtime successor và focused tests.
4. Chạy composition/regression/full suite.
5. Thêm UI/CLI option default-off.
6. Chạy exposed/dev evaluation và lập report riêng.
7. Chỉ sau gate độc lập mới bàn default promotion.

### 15.2 Rollback

Rollback runtime là chọn `metadata_mode=off`; code không được xóa/rebuild predecessor
artifact. Nếu attached mode fail giữa request, request đó fail typed; caller có thể
chạy request mới với `off`, nhưng runtime không được tự fallback vì sẽ làm trace và
contract hash sai sự thật.

### 15.3 Cập nhật architecture

Theo `architecture 150826` mục 23:

- Khi mới thêm successor opt-in: cập nhật architecture để ghi module/config,
  default-off và data path mới.
- Nếu thay default UI/E2E, retrieval backend, embedding representation, graph
  schema, temporal policy, privacy/cache/persistence hoặc claim ceiling: bắt buộc
  cập nhật đầy đủ các mục tương ứng, counts và source-of-truth map.
- Không sửa `architecture 150826` trong PR catalog thuần nếu chưa có runtime
  reachable; cập nhật khi successor thực sự reachable từ entrypoint hoặc khi
  promotion xảy ra.

## 16. File map cuối cùng cho implementer

### 16.1 Bắt buộc thêm

```text
poc/src/legal_poc/phase16_metadata_models.py
poc/src/legal_poc/phase16_metadata_catalog.py
poc/src/legal_poc/phase16_metadata_runtime.py
poc/config/phase16_metadata_catalog.yaml
poc/config/phase16_metadata_attached.yaml
poc/scripts/52_phase16_metadata_catalog.py
tests/poc/test_phase16_metadata_catalog.py
tests/poc/test_phase16_metadata_runtime.py
document/phase16-metadata-integration-report.md
```

### 16.2 Chỉ sửa ở bước expose opt-in

```text
poc/scripts/debug_ui.py
poc/scripts/38_phase15_demo_e2e_matrix.py
tests/poc/test_phase15_composition.py
tests/poc/test_phase15_demo_e2e_contract.py
document/architecture 150826.md
```

### 16.3 Không sửa trong Phase 16.1

Toàn bộ danh sách tại §6.2 và mọi gold/frozen report/manifest lịch sử.

## 17. Definition of Done — checklist bàn giao

Implementer phải trả report với từng dòng sau là `PASS`, `FAIL` hoặc `BLOCKED` kèm
evidence path/hash; không được bỏ dòng:

- [ ] Đã đọc `architecture 150826` và ghi đúng UI/E2E defaults.
- [ ] Không sửa predecessor/frozen files ở §6.2.
- [ ] Catalog profile self-hash và tất cả input SHA-256 hợp lệ.
- [ ] Catalog byte-deterministic và version coverage 100%.
- [ ] Raw/core missing/ambiguous được biểu diễn đúng, không suy diễn.
- [ ] Không có `authority_rank`, LLM metadata hoặc unresolved-edge negative giả.
- [ ] Mode off không load catalog và giữ baseline behavior.
- [ ] Attached mode chỉ chạy trên `round18_role_aware`.
- [ ] Retrieval tools object, top-5 membership/order và temporal eligibility không
  bị Phase 16.1 thay đổi.
- [ ] Fast path không bị metadata can thiệp.
- [ ] Planner observation có metadata đúng schema/budget/safety.
- [ ] Repeat detection dùng version set và policy `annotate_only`.
- [ ] EvidencePacket/citation/verifier payload không chứa metadata sidecar.
- [ ] Runtime/verification/specialist/stack hashes phản ánh successor.
- [ ] DeepSeek/Ollama provider behavior và Phase 15.8 composition đã test.
- [ ] Focused, composition, regression và full-suite results được ghi trung thực.
- [ ] Không dùng existing historical failures để nới gate mới.
- [ ] Không claim blind/legal/production/default promotion.
- [ ] Architecture được cập nhật đúng thời điểm theo §15.3.
- [ ] Có hướng rollback bằng `metadata_mode=off` và không silent fallback.

## 18. Các shortcut bị cấm

- sửa trực tiếp `build_local_exact_artifacts()` để nhét field vào frozen metadata;
- sửa expected hash/gold của predecessor;
- dùng title fuzzy-match để gán core role;
- coi `roles=[]` là “không có role”;
- tạo hierarchy rank từ prose chưa được code/config hóa;
- coi absence của bounded edge là bằng chứng “không có sửa đổi/bãi bỏ/hướng dẫn”;
- đưa reviewer note, URL hoặc text LLM sinh vào prompt/index;
- nới `max_observation_chars` để né budget failure;
- drop candidate thiếu metadata;
- tự fallback sang baseline trong cùng request;
- thay `ACCEPT/REWRITE/ABSTAIN` bằng tool loop ngay trong Phase 16.1;
- mở pool 10 thành 25 hoặc đổi top 5 mà không có profile/preregistration mới;
- thay role-aware/authority guard bằng weighted scorer;
- bật contextual embeddings cùng commit attached metadata;
- chạy/tiết lộ sealed/private set không có thẩm quyền;
- dùng số liệu FinanceBench/table-selection làm bằng chứng legal accuracy.

## 19. Kết luận kiến trúc

Tích hợp đúng cho snapshot này không phải “thêm metadata vào mọi nơi”. Phase 16.1
phải tận dụng metadata deterministic đã tồn tại nhưng đặt nó vào một contract
sidecar mới và chỉ attach cho planner ở nhánh thật sự cần model decision. Cách này
giữ nguyên Round18, role-aware, authority/scope, temporal filtering, evidence commit
và verifier; đồng thời tạo được provenance/budget/hash boundary để đo tác động.

Reranking, on-demand tools và contextual embeddings là ba thay đổi hành vi khác
nhau. Chúng phải được triển khai tuần tự, có ablation/gate riêng và không được dùng
để kế thừa blind/legal claim từ predecessor hoặc từ hai bài báo ngoại miền.
