# Kiến trúc hệ thống hiện hành — Multi-Agent Legal GraphRAG PoC

> **Thời điểm lập:** 15:00, ngày 15/08/2026
> **Tác giả:** `hungkhuu404`
> **Nhánh và snapshot:** `main` tại commit `4298a69631d175c9c05f7a73eb2b95def490377d`

## 1. Mục đích và cách đọc

Tài liệu này trả lời câu hỏi: **ở snapshot nêu trên, hệ thống thực sự có những
thành phần nào, luồng nào đang chạy, luồng nào chỉ là opt-in/shadow và phần nào
mới tồn tại trong thiết kế**.

Đây là bản hợp nhất hiện trạng. Nó không thay thế các contract đã frozen/sealed
của từng phase và không sửa lịch sử đánh giá. Khi cần chi tiết một contract,
hãy đi từ tài liệu này tới file code/config/report được dẫn ở từng mục.

Các ký hiệu trạng thái dùng xuyên suốt:

| Ký hiệu                   | Ý nghĩa                                                                                         |
| --------------------------- | ------------------------------------------------------------------------------------------------- |
| **DEFAULT**           | Được chọn mặc định trong Streamlit Debug UI hiện hành.                                   |
| **ACTIVE**            | Có trên đường chạy thật, có thể được gọi ở cấu hình hiện hành.                  |
| **OPT-IN**            | Chỉ chạy khi người dùng chọn rõ flag/profile tương ứng.                                 |
| **SHADOW**            | Có thực thi/ghi trace nhưng không được phép thay đổi kết luận runtime.                |
| **OFFLINE**           | Chỉ phục vụ build dữ liệu, đánh giá hoặc chẩn đoán; không nằm trên request path.   |
| **HISTORICAL/FROZEN** | Bằng chứng lịch sử được giữ bất biến, không đồng nghĩa với mặc định hiện tại. |
| **TARGET**            | Thiết kế đích chưa được hiện thực đầy đủ.                                           |

## 2. Phạm vi quét và phương pháp đối chiếu

### 2.1 Phạm vi snapshot

Quét tĩnh bao phủ toàn bộ **499 file được Git theo dõi**:

| Nhóm      | Số lượng | Ghi chú                                                          |
| ---------- | ----------: | ----------------------------------------------------------------- |
| Python     |         218 | 90 source module, 59 script, 69 test.                             |
| Markdown   |         114 | Thiết kế, plan, completion report, research journal và README. |
| YAML/YML   |          91 | Config, gold, review, Docker Compose.                             |
| JSON/JSONL |          52 | Profile, manifest, gold và report máy đọc.                    |
| Khác      |          24 | Lock, Cypher, TOML, shell, env example và metadata khác.        |

Khối lượng code/tài liệu chính đã lập inventory:

- `poc/src/legal_poc/`: 90 module, khoảng 57.995 dòng;
- `poc/scripts/`: 59 script, khoảng 12.602 dòng;
- `tests/poc/`: 69 test module, khoảng 20.488 dòng;
- toàn bộ Markdown dưới `document/` cùng các tài liệu gốc ở root.

`data/raw/`, `data/cache/`, `build/`, `.env` và các virtual environment bị
`.gitignore` loại khỏi repo. Model cache và Docker named volume
`legal_poc_neo4j_data` là trạng thái cục bộ nằm ngoài Git/repo. Vì vậy các số
liệu live/build trong tài liệu này được lấy từ report/manifest đã commit; chúng
**không thể được tái kiểm tra chỉ từ bản clone sạch** nếu chưa phục hồi các
artefact cục bộ tương ứng.

### 2.2 Hai chiều kiểm tra

**Tài liệu → code:**

1. Lập danh sách mọi Markdown, heading, ngày, status và decision.
2. Kiểm tra các đường dẫn `poc/src`, `poc/config`, `poc/scripts`, `poc/gold`,
   `data/` được tài liệu nhắc tới có tồn tại hay không.
3. Đối chiếu mô tả node/edge/profile với builder, Pydantic model, config mặc
   định và entrypoint thật.

**Code → tài liệu:**

1. Lập dependency graph từ import nội bộ của cả 90 source module.
2. Truy vết reachability từ `poc/scripts/debug_ui.py`: 52 module reachable,
   38 module offline/eval/shadow không nằm trên UI request path.
3. Kiểm tra từng source/config/script/test có được ít nhất một Markdown gọi
   tên hay chưa; các file bị bỏ sót được phân loại lại tại Phụ lục A.
4. Đối chiếu các default ở UI và E2E CLI, thay vì suy từ plan hoặc report cũ.

Đây là static architecture audit. Không chạy lại live Neo4j, DeepSeek, Ollama,
GPU pipeline hay sealed action trong lúc lập tài liệu này.

## 3. Kết luận kiến trúc ở một trang

Hệ thống hiện hành là một **PoC hỏi đáp pháp luật Việt Nam single-domain sâu
cho `lao_dong`**, gồm hai pipeline tách biệt nhưng dùng chung contract:

1. **Pipeline offline** biến corpus pháp luật đã khóa revision thành hierarchy,
   relation graph, temporal versions, domain labels, embedding BGE-M3, local
   exact vector artefact và Neo4j graph.
2. **Pipeline online** nhận câu hỏi qua Streamlit, chặn tình huống khẩn cấp,
   triage, dựng Case File, hỏi bổ sung nếu cần, gọi đúng một specialist lao
   động, truy hồi bằng chứng, kiểm chứng cơ học, tạo một `LegalOpinion`,
   pass-through qua Aggregator, kiểm tra toàn vẹn lần cuối và render câu trả
   lời năm phần.

Tên dự án là “multi-agent”, nhưng runtime hiện tại **chưa có fan-out nhiều
specialist, chưa có debate và chưa có aggregation xử lý xung đột đa domain**.
Triage có thể trả nhiều nhãn, nhưng UI chỉ dùng entry đầu tiên để quyết định có
cho đi tiếp hay không; mọi domain khác `lao_dong` đều dừng an toàn.

```mermaid
flowchart LR
    U[Người dùng] --> UI[Streamlit Debug UI]

    subgraph Online[Online request path]
      UI --> SAFE[Emergency detector<br/>LLM + regex]
      SAFE -->|khẩn cấp| HALT[Hiển thị hotline<br/>dừng pipeline]
      SAFE -->|không khẩn cấp| TRIAGE[Multi-label triage]
      TRIAGE -->|entry đầu != lao_dong| STOP[Unsupported-domain safe stop]
      TRIAGE -->|entry đầu = lao_dong| GRAPH[LangGraph Phase 9–13 + 15]
      GRAPH --> SPEC[specialist_lao_dong]
      SPEC --> FINAL[LegalOpinion → pass-through Aggregator<br/>structural Verifier → Communicator]
      FINAL --> U
    end

    subgraph Evidence[Evidence plane]
      BGE[BGE-M3 query encoder]
      MATRIX[Local exact float32 matrix<br/>dense + BM25/RRF]
      NEO[(Neo4j temporal legal graph)]
      VERIFY[Deterministic evidence verifier]
      BGE --> MATRIX --> NEO --> VERIFY
    end

    SPEC --> BGE
    VERIFY --> SPEC

    subgraph Models[Model providers]
      DS[DeepSeek API<br/>primary]
      OL[Ollama qwen3:8b<br/>rollback / frozen dependency]
    end

    SAFE -. structured calls .-> DS
    TRIAGE -. structured calls .-> DS
    GRAPH -. structured calls .-> DS
    DS -. availability fallback .-> OL

    subgraph Offline[Offline data build]
      SRC[tmquan/vbpl-vn + UTS_VLC<br/>official temporal overlays]
      BUILD[Parse → relations → temporal → tags → embeddings]
      SRC --> BUILD
      BUILD --> MATRIX
      BUILD --> NEO
    end
```

## 4. Profile mặc định thực tế

### 4.1 Streamlit Debug UI

Nguồn: `poc/scripts/debug_ui.py` và các builder được import trực tiếp.

| Trục cấu hình                 | Mặc định UI                           | Trạng thái/ý nghĩa                                                                               |
| -------------------------------- | ---------------------------------------- | ---------------------------------------------------------------------------------------------------- |
| LLM backend                      | DeepSeek`deepseek-v4-flash`            | **DEFAULT/ACTIVE**; nếu `LLM_BACKEND` không đặt vẫn lấy primary từ config.            |
| LLM rollback                     | Ollama`qwen3:8b`                       | Dùng khi chọn rõ Ollama hoặc một structured DeepSeek call trả`None` và caller có fallback. |
| Retrieval profile                | `round18_role_aware`                   | **DEFAULT**, `NON_SEALED_DEMO_SUCCESSOR`; chưa blind-validate.                              |
| Phase 15.5 authority/scope guard | bật trên`round18_role_aware`         | Chỉ reorder ứng viên cùng role, authority cao hơn trong top 5.                                  |
| Numeric calculator               | `enabled=True`                         | Chỉ hai công thức trợ cấp lao động, cần đủ fact và formula route duy nhất.               |
| Graph/upstream cache mode        | `bypass`                               | Không đọc/ghi cache phase đã frozen trên graph path.                                           |
| Emergency DeepSeek cache         | `read_write`                           | Ngoại lệ so với dòng trên; xem mục 14.3.                                                       |
| Ollama server compatibility      | `frozen` (`0.32.6`)                  | Successor`0.32.7` là opt-in.                                                                      |
| Dynamic Case File handoff        | contract`v1`, mode `shadow`          | **DEFAULT/SHADOW**; selector chạy cho `vu_viec`, specialist không consume context.         |
| Dynamic evidence recovery        | `off`                                  | Phase 15.9 chỉ chạy khi chọn`query_diversification`.                                            |
| Session/checkpoint               | `InMemorySaver` + `st.session_state` | Không có account hay persistent conversation store.                                                |
| Domain chạy sâu                | `lao_dong`                             | Domain khác dừng trước LangGraph.                                                                |

### 4.2 E2E matrix CLI

`poc/scripts/38_phase15_demo_e2e_matrix.py` dùng cùng retrieval profile mặc
định nhưng khác UI ở một điểm quan trọng: `--handoff-mode` mặc định là `off`,
không phải `shadow`. Các default còn lại là contract `v1`, Ollama compatibility
`frozen` và dynamic evidence recovery `off`.

Do đó cụm từ “mặc định” phải luôn ghi rõ đang nói tới **UI** hay **E2E CLI**.

## 5. Luồng online hiện hành

### 5.1 Cổng ngoài LangGraph: emergency và triage

1. UI đọc `.env` và `poc/neo4j/.env` nếu tồn tại, nhưng không ghi đè biến môi
   trường đã được process đặt sẵn.
2. `detect_emergency_llm()` gọi DeepSeek hoặc Ollama với exact JSON Schema,
   sau đó luôn có deterministic regex/keyword fallback từ
   `poc/config/emergency_keywords.yaml`.
3. Nếu phát hiện `domestic_violence`, `illegal_detention` hoặc
   `self_harm_crisis`, UI hiển thị hotline và dừng toàn bộ legal pipeline.
4. Nếu an toàn, `TriageRuntime.route_case_file()` trả danh sách multi-label.
   Nhãn ngoài taxonomy được map thành `generalist`.
5. UI chỉ đọc `triage_entries[0].domain`. Nếu không phải `lao_dong`, UI dừng
   với trạng thái unsupported. Các nhãn thứ hai trở đi chưa được fan-out.

Emergency và triage hiện **không phải node của `build_phase15_full_graph()`**;
chúng được UI/E2E orchestration gọi trước graph.

### 5.2 LangGraph thực tế

Builder: `poc/src/legal_poc/intake_graph_phase15.py`.

```mermaid
flowchart TD
    START([START]) --> C[classify_loai_yeu_cau]
    C -->|tra_cuu| PC[pre_close_case_file]
    C -->|vu_viec / unresolved-safe-route| EC[extract_case_context]
    EC --> NF[extract_narrative_facts]
    NF --> RW[rewrite_question]
    RW --> PC

    PC -->|vu_viec, ready| SC[select_checklists]
    PC -->|blocked hoặc tra_cuu| FS[finalize_sufficiency]

    SC -->|có static checklist| EF[extract_checklist_facts]
    EF --> AS[assess_sufficiency]
    AS -->|thiếu fact, còn lượt| PB[prepare_initial_batch]
    PB --> IC[intake_initial_clarify<br/>interrupt/resume]
    IC --> AS
    AS -->|đủ / hết lượt| FS[finalize_sufficiency]

    SC -->|không checklist| DP[dynamic_preliminary_assess<br/>verified retrieval]
    DP -->|CORRECT| DF[dynamic_extract_decisive_facts]
    DP -->|AMBIGUOUS| DA[dynamic_ask_disambiguation<br/>interrupt/resume]
    DP -->|INCORRECT| FS
    DA -->|matched| DF
    DA -->|unresolved| FS
    DF -->|cần fact| DQ[dynamic_ask_decisive<br/>interrupt/resume]
    DF -->|không cần hỏi| FS
    DQ --> FS

    FS -->|not ready| END1([END: safe stop])
    FS -->|ready, handoff off| SP[specialist_call]
    FS -->|ready vu_viec, handoff shadow/consume| HO[prepare_dynamic_handoff]
    HO --> SP

    SP -->|open_question và còn lượt| CL[intake_clarify<br/>interrupt/resume]
    CL -->|handoff enabled| HO
    CL -->|handoff disabled| SP
    SP -->|answer hoặc abstain| AG[aggregate]
    AG --> FV[verify]
    FV --> CO[communicate]
    CO --> END2([END])
```

### 5.3 Hai loại yêu cầu

| Loại       | Luồng                                                                                                                                  |
| ----------- | --------------------------------------------------------------------------------------------------------------------------------------- |
| `tra_cuu` | Bỏ qua case-context extraction và Phase 13 sufficiency; lấy ngày tư vấn làm`as_of_date`, rồi gọi specialist.                 |
| `vu_viec` | Trích party/timeline, fact số, viết lại câu hỏi, đánh giá sufficiency, có thể interrupt hỏi user rồi mới gọi specialist. |

Nếu classification model không resolve, code đi nhánh bảo thủ `vu_viec` để
trích context nhưng `pre_close_case_file` vẫn ghi lỗi
`loai_yeu_cau_unresolved` và fail closed.

### 5.4 Date semantics

Case File giữ hai mốc:

- `as_of_dates.su_viec`: ngày sự kiện được trích và source-grounded, có thể null;
- `as_of_dates.tu_van`: ngày tư vấn do caller cấp.

`as_of_date` hiệu dụng gửi xuống retrieval là `su_viec` nếu có, ngược lại là
`tu_van`. Boundary từ ISO string sang Python `date` được chuyển trước Neo4j
expand; đây là fix Phase 15.2b, không phải thay đổi temporal policy.

### 5.5 Clarification budgets

- Static Phase 13: tối đa 2 vòng, tối đa 3 câu mỗi batch.
- Dynamic Phase 13.3: mặc định tối đa 2 vòng, có thể đổi bằng
  `PHASE13_DYNAMIC_MAX_ROUNDS`.
- Specialist fact-branch clarification: tối đa 1 vòng theo state Phase 8.
- Câu trả lời tự do được map về closed enum; không match rõ thì ghi
  `explicit_unknown`, không đoán.

## 6. Case File và contract dữ liệu

State là chuỗi kế thừa additive, không phải một object mục tiêu được triển
khai nguyên khối:

```mermaid
classDiagram
    IntakeCaseState <|-- Phase9CaseState
    Phase9CaseState <|-- Phase11CaseState
    Phase11CaseState <|-- Phase12CaseState
    Phase12CaseState <|-- Phase13CaseState
    Phase13CaseState <|-- Phase15CaseState

    class IntakeCaseState {
      case_id
      question
      domain=lao_dong
      as_of_date
      facts
      clarify_rounds
      latest_output
      audit_log
    }
    class Phase12CaseState {
      parties
      timeline
      question_of_user
      narrative_raw
      as_of_dates
      intake_ready
      intake_errors
    }
    class Phase13CaseState {
      selected_checklist_ids
      fact_evidence
      sufficiency_status
      dynamic_evidence
      dynamic_grade_outcome
    }
    class Phase15CaseState {
      specialist_trace
      specialist_evidence_packet
      opinions
      aggregated
      final_verification
      final_answer
      handoff_metadata
    }
```

Các invariant đáng chú ý:

- Toàn bộ model dùng `StrictModel`/Pydantic với extra field bị cấm.
- State checkpoint chỉ mang dữ liệu JSON-safe; object tùy biến được dump rồi
  validate lại ở boundary.
- `audit_log` dùng reducer append; phần lớn chỉ lưu ID, status, count, hash,
  không lưu raw answer.
- Handoff compiled context chỉ được đưa vào state khi mode là `consume`;
  `shadow` giữ ID/hash/status nhưng không giữ compiled raw context.
- ID của `LegalOpinion`, aggregate và final verification được content-hash để
  phát hiện drift/tamper.

## 7. Specialist lao động hiện hành

### 7.1 Vai trò và phạm vi

Chỉ `specialist_lao_dong` được triển khai sâu. Engine lõi
`specialist_engine.py` có tính domain-agnostic, nhưng runtime, state terminal và
`LegalOpinion` hiện khóa domain/source specialist ở `lao_dong`.

Specialist thực hiện:

1. route numeric formula nếu câu hỏi có tín hiệu tính tiền;
2. gọi retrieval + verification;
3. LLM chấm relevance cho từng evidence ID;
4. code kiểm checklist graph/guidance chain;
5. tự chấm `DU`, `THIEU_LUAT`, `LAC_DE` hoặc `THIEU_FACT`;
6. rewrite/reretrieve có budget nếu cần;
7. LLM chỉ conclude trên evidence ID đã biết;
8. code chặn article number không có trong citation và chặn branch coverage
   không đầy đủ;
9. trả `ANSWERED`, `ABSTAIN` hoặc `open_question`.

### 7.2 CRAG-style loop và fail-closed

Mặc định specialist cho phép tối đa 2 lần re-retrieve, 3 relevance grading
call, 2 conclude call và 5 model call. Verification không `VERIFIED`, schema
LLM sai, ID lạ, budget vượt hoặc calculator thiếu điều kiện đều dẫn tới typed
abstention.

Nếu hết rewrite cho `THIEU_LUAT`/`LAC_DE`, engine vẫn có thể conclude nhưng bắt
buộc thêm assumption và trừ confidence; đây là hành vi code hiện tại, không
phải clean pass của retrieval.

### 7.3 Calculator

`data/labor_formulas.json` có đúng hai công thức:

- `tro_cap_thoi_viec`;
- `tro_cap_mat_viec_lam`.

Calculator chỉ chạy khi route khớp đúng một formula và đủ fact. Dữ liệu được
chủ dự án tự duyệt cho mục đích demo, **không phải thẩm định của luật sư**.
Nếu thiếu fact, route mơ hồ, review status không hợp lệ hoặc tính lỗi, specialist
dừng an toàn thay vì bịa số.

## 8. Retrieval và verification plane

### 8.1 Base authoritative retrieval

Luồng nền Phase 6/7:

1. Encode câu hỏi bằng `BAAI/bge-m3` revision
   `5617a9f61b028005a4858fdac845db406aefb181`, 1024 chiều, effective 512
   token, không prefix, không `truncate_dim`.
2. Lọc domain và temporal eligibility trước scoring.
3. Dense cosine trên local memory-mapped little-endian float32 matrix.
4. BM25 trên raw legal text và RRF với dense; dense weight `1.0`, lexical
   weight hard-coded `0.2`, `k=60`.
5. Map owner về Điều, deduplicate bằng score/tie-break ổn định, lấy top 5.
6. Neo4j controlled expansion tối đa hierarchy depth 2 và legal hop 1, có
   budget node/edge/fan-out.

Vai trò backend:

| Backend                          | Vai trò                                                  |
| -------------------------------- | --------------------------------------------------------- |
| `local_exact_vectorized`       | Authoritative retrieval.                                  |
| `neo4j_exact`                  | Conformance oracle.                                       |
| `neo4j_ann` / `idx_phienban` | Shadow diagnostic, không được fallback hoặc promote. |

### 8.2 Retrieval-evidence subgraph

`RetrievalEvidenceSubgraph` là LangGraph lồng dùng chung:

```text
START → validate_input → execute_tools → selection_policy
      → (planner_decision nếu policy chưa quyết định)
      → apply_decision
          ├─ REWRITE → execute_tools (bounded loop)
          ├─ ACCEPT  → commit_packet → finalize
          └─ ABSTAIN → finalize
      → END
```

Budget Phase 7.5 R2: tối đa 3 attempt, 2 rewrite, 3 retrieval call, 5 expansion
call, 3 model decision, 3 evidence item. LLM không được viết luật/citation;
nó chọn action/query/candidate ID trong observation. Code mới được quyền commit
`EvidencePacket`.

### 8.3 Các successor trên profile mặc định

Stack `round18_role_aware` trong UI được compose theo lớp:

1. current-snapshot compatibility/baseline Phase 7;
2. Round 18 experimental on-demand candidate logic;
3. ISO-date compatibility successor;
4. role-aware successor: sửa actor-role inversion trong top 5, lọc incoming
   reference-only ambiguity, mask article locator không được cite;
5. Phase 15.4 provider successor: thay planner bằng DeepSeek-primary contract;
6. Phase 15.5 authority/scope guard: chỉ promote same-role candidate có
   authority band cao hơn trong cùng top 5.

Mỗi lớp tạo contract hash/stack ID mới và bảo vệ predecessor bằng hash. Toàn
stack là **non-sealed demo successor**, không kế thừa claim blind/legal pass.

### 8.4 Deterministic evidence verification

Phase 7.6 `VerificationChecker` không gọi LLM và không reretrieve. Nó đọc trực
tiếp Neo4j để kiểm:

- owner/Điều/Khoản/Điểm/PhienBan có tồn tại và đúng label;
- temporal status và half-open interval tại `as_of_date`;
- full text SHA-256;
- extract hash và extract có thật là substring;
- provenance hash;
- graph edge ID còn resolve;
- envelope consistency.

Kết quả chỉ có `VERIFIED`, `REJECTED` hoặc `PASSTHROUGH_ABSTAIN`.

## 9. Terminal composition Phase 15

### 9.1 LegalOpinion

Capture wrapper giữ đúng retrieval output và verification result mà specialist
đã dùng. `LegalOpinion` có tối đa 3 evidence, mỗi evidence mang citation,
owner, text/provenance hash và exact supporting quote.

### 9.2 Aggregator

Aggregator hiện là `single_domain_passthrough` và bắt buộc **đúng một opinion**.
Nó không chạy rank-map, lex-specialis, debate hay conflict resolution như
`retrieval-aggregation-rules.md` mô tả cho kiến trúc mục tiêu.

### 9.3 Final Verifier

Final Verifier kiểm content hash, run linkage, status, issue, abstention,
evidence membership/order, owner/citation/hash và bảo đảm aggregate không sửa
nội dung specialist. Field `structural_grounding_only` luôn là `true`.

`PASS` ở đây nghĩa là toàn vẹn/liên kết cấu trúc, **không chứng minh entailment
pháp lý, semantic correctness hay chất lượng tư vấn**.

### 9.4 Communicator

Communicator là deterministic formatter, không phải một LLM agent độc lập. Nó
render đúng năm phần:

1. Kết luận;
2. Vì sao;
3. Bạn nên làm gì;
4. Giả định & giới hạn;
5. Disclaimer.

Nếu final verification fail, nó phát `SAFE_FAILURE`; nếu specialist abstain,
nó phát `ABSTAIN`. Disclaimer hiện là placeholder vì `risk-compliance.md` chưa
tồn tại.

## 10. Kiến trúc dữ liệu và graph

### 10.1 Nguồn

- `tmquan/vbpl-vn` được pin revision và SHA-256 cho 32 parquet shard;
- `undertheseanlp/UTS_VLC` được pin revision cho dữ liệu trạng thái/nguồn bổ
  trợ, nhưng không được coi là temporal authority;
- official/support temporal sources được lock theo URL/content hash;
- corpus và build artefact thật nằm local, không commit.

### 10.2 Schema Neo4j

```mermaid
flowchart LR
    VB[VanBan] ---|THUOC| D[Dieu]
    D ---|THUOC| K[Khoan]
    K ---|THUOC| P[Diem]
    D -->|CO_PHIEN_BAN| V[PhienBan]
    K -->|CO_PHIEN_BAN| V
    D -->|DINH_NGHIA| C[KhaiNiem]
    K -->|DINH_NGHIA| C

    X[Dieu/Khoan/Diem/VanBan] -. SUA_DOI .-> X
    X -. BAI_BO .-> X
    X -. THAY_THE .-> X
    X -. HUONG_DAN .-> X
    X -. DAN_CHIEU .-> X
    X -. CHUYEN_TIEP .-> X
```

Sáu node type cố định:

`VanBan`, `Dieu`, `Khoan`, `Diem`, `PhienBan`, `KhaiNiem`.

Chín relation type cố định:

`THUOC`, `CO_PHIEN_BAN`, `SUA_DOI`, `BAI_BO`, `THAY_THE`, `HUONG_DAN`,
`DAN_CHIEU`, `CHUYEN_TIEP`, `DINH_NGHIA`.

Embedding chỉ nằm trên `PhienBan`. Effective interval là
`[hieu_luc_tu, hieu_luc_den)` và Neo4j lưu date dưới native `DATE`.

### 10.3 Snapshot số liệu đáng tin cậy gần nhất

Các report mới hơn ghi:

- curated corpus: 152 văn bản approved;
- graph Phase 3: 155 `VanBan` (gồm support overlay), 11.400 `PhienBan`, 7
  `CHUYEN_TIEP`;
- temporal: 8.428 `verified`, 2.971 `unverified`, 1 `never_effective`;
- Phase 4: 11.400 `PhienBan` đã gắn domain tag.

Các số `10.350` vector/version trong `poc/README.md`, `poc-plan.md` và report
Phase 5/6 cũ là snapshot trước đợt mở rộng corpus/temporal ngày 07–08/08/2026;
không được dùng như current count. Repo không commit local matrix manifest mới,
nên tài liệu này không tự suy diễn row count của file matrix đang nằm ngoài Git.

## 11. Pipeline offline

```mermaid
flowchart LR
    S0[00–02<br/>profile + curate] --> S1[03–04<br/>parse/validate hierarchy]
    S1 --> S2[05–06<br/>build/validate relations]
    S2 --> S3[07–08<br/>build/validate temporal]
    S3 --> S4[09–10<br/>domain tagging]
    S4 --> S5[11–12,16–17<br/>embedding + comparison/migration]
    S5 --> S6[13–15<br/>Neo4j import + exact artefact + expansion]
    S6 --> S7[18–21<br/>Phase 7 retrieval/verifier/specialist harness]

    S0 -. review .-> R[poc/review + poc/reviews]
    S1 -. gold .-> G[poc/gold + manifests]
    S2 -. gold .-> G
    S3 -. gold .-> G
    S4 -. gold .-> G
    S5 -. hash-lock .-> M[build/poc manifests]
    S6 -. content hash .-> M
```

| Phase     | Chức năng code thật                                                              | Entry script chính                                                                                                    | Trạng thái hiện hành                                                                                      |
| --------- | ----------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------- |
| 0         | Environment/profile/source fingerprint, curation và human review checkpoints       | `00_environment_smoke.py`–`02_curate_corpus.py`                                                                   | OFFLINE; generated corpus ignored.                                                                            |
| 1         | Regex/span hierarchy parser, exact offsets, NetworkX integrity                      | `03_parse_hierarchy.py`, `04_validate_hierarchy.py`                                                                | TECHNICAL_PASS, không phải independent accuracy.                                                            |
| 2         | Detect/resolve references, materialize relations/concepts                           | `05_build_relations.py`, `06_validate_relations.py`                                                                | TECHNICAL_PASS; unresolved references không tạo node giả.                                                  |
| 3         | Temporal overlay, PhienBan, transition edges, deny-by-default coverage              | `07_build_temporal.py`, `08_validate_temporal.py`                                                                  | TECHNICAL_PASS trên locked coverage.                                                                         |
| 4         | Taxonomy-driven multi-label tagging; inherited labels + controlled LLM              | `09_tag_domains.py`, `10_evaluate_tags.py`                                                                         | TECHNICAL_PASS; legal sign-off false.                                                                         |
| 5         | BGE-M3 snapshot, window/pool/embed, exact retrieval evaluation                      | `11_embedding_smoke.py`, `12_embed_nodes.py`, `16_compare_embeddings.py`, `17_validate_embedding_migration.py` | TECHNICAL_PASS; current tracked reports có count drift như mục 10.3.                                       |
| 6         | Neo4j import, constraints/index, local exact artefact, oracle/ANN shadow, expansion | `13_import_neo4j.py`–`15_remediate_phase6.py`                                                                     | TECHNICAL_PASS; một total-budget fixture còn fail.                                                          |
| 7–7.7    | Smoke QA, retrieval subgraph, deterministic verifier, labor specialist              | `18_phase7_smoke.py`–`21_phase7_7_specialist_lao_dong.py`                                                         | Lịch sử sealed phức tạp; current demo dùng non-sealed successors, không được suy claim từ pass cũ. |
| 7.8–14.5 | Fact branch, intake loop, classification, Case File, sufficiency, triage, emergency | `22_...py`–`32_...py`                                                                                             | Component có code/report; nhiều plan header vẫn ghi “not implemented” và đã stale.                    |
| 15.x      | Final composition, retrieval successors, provider, safety, handoff, recovery        | `36_...py`–`51_...py`, UI/E2E/health                                                                              | ACTIVE/OPT-IN/SHADOW tùy profile; xem mục 12.                                                               |

## 12. Ma trận Phase 15 hiện hành

| Nhánh                                     | Code                                                                       | Runtime status                                 | Có thay output mặc định?                                  |
| ------------------------------------------ | -------------------------------------------------------------------------- | ---------------------------------------------- | ------------------------------------------------------------- |
| 15.0 final composition                     | `phase15_models.py`, `phase15_runtime.py`, `intake_graph_phase15.py` | ACTIVE                                         | Có; là terminal path.                                       |
| 15.1 Round 18                              | `phase15_round18.py`                                                     | Nền cho demo successor, non-sealed            | Có trong profile role-aware mặc định.                     |
| 15.2b date adapter                         | `retrieval_agent.py` + successor compatibility                           | ACTIVE bugfix                                  | Có; sửa string/date boundary.                               |
| Role-aware successor                       | `phase15_round18_role_aware.py`                                          | DEFAULT profile                                | Có, bounded reorder/filter.                                  |
| 15.4 DeepSeek primary                      | `phase15_deepseek_primary.py`, `phase15_4_deepseek_runtime.py`         | DEFAULT/ACTIVE                                 | Có, thay retrieval planner provider.                         |
| 15.5 authority/scope                       | `phase15_5_authority_scope.py`                                           | DEFAULT/ACTIVE trên role-aware                | Có, bounded reorder top 5.                                   |
| 15.3 semantic evaluator/frame/atomic event | `phase15_semantic_*`, `phase15_atomic_event_extractor.py`              | OFFLINE/SHADOW; gate fail                      | Không; không reachable từ UI.                              |
| 15.6 issue inventory/semantic grounding    | `phase15_6_*`, applicability/claim ledger                                | OFFLINE/SHADOW;`runtime_authorization=false` | Không.                                                       |
| 15.7 Case File handoff v1                  | `phase15_7_dynamic_case_handoff.py`                                      | UI DEFAULT=`shadow`; consume locked          | Shadow không; consume chỉ khi được authorize.            |
| 15.7 handoff v2                            | cùng module + config v2                                                   | OPT-IN harness                                 | Chỉ consume qua Phase 15.8 boundary.                         |
| 15.8 Ollama 0.32.7 compatibility           | `phase15_8_ollama_compatibility.py`                                      | OPT-IN, role-aware only                        | Có trong process opt-in; không đổi config/frozen file.    |
| 15.9 dynamic evidence recovery             | `phase15_9_dynamic_evidence_recovery.py`                                 | OPT-IN, default off                            | Có khi bật; verified recovery mới được vào specialist. |

### 12.1 Phase 15.7 handoff boundary

Handoff tạo deterministic source registry từ Case File, đưa **opaque source
ID** cho selector, validate membership/budget/hash, rồi code compile lại từ
giá trị gốc. Retrieval question và relevance path không nhận handoff context;
chỉ conclusion adapter được nhận context khi mode `consume`.

V1 UI mặc định `shadow`; config không authorize consume. V2 bắt model trả một
disposition cho mọi source ID. Phase 15.8 có thể authorize V2 consume trong
process khi đồng thời chọn role-aware, Ollama server compatibility `0.32.7`,
contract V2 và mode consume; backend chọn source vẫn phải thỏa allowlist.
Ở config V2 hiện tại allowlist đó chỉ có `deepseek`; “Ollama 0.32.7” ở đây là
compatibility boundary của retrieval/generator nền, không có nghĩa handoff
selector được chuyển sang backend Ollama.

### 12.2 Phase 15.9 recovery boundary

Khi static checklist không resolve và baseline retrieval planner abstain với
lý do đủ điều kiện, Phase 15.9 có thể:

1. dùng LLM sinh tối đa 3 query bảo thủ;
2. chạy retrieval/verification cho từng query;
3. bounded candidate recovery nếu packet đầy đủ chưa tạo được;
4. reverify công khai;
5. prefilter relevance và đưa tối đa 3 verified item vào specialist;
6. specialist vẫn chạy checklist/conclude/final verification bình thường.

Profile ghi `default_enabled=false`; UI và E2E đều mặc định `off`.

## 13. LLM/provider architecture

### 13.1 Provider contract

`poc/config/llm_backend_primary.yaml` quy định:

- primary: DeepSeek API model alias `deepseek-v4-flash`;
- rollback: Ollama `qwen3:8b`, digest khóa;
- temperature 0, JSON-object response, exact JSON Schema validation;
- DeepSeek tối đa 2 attempt, timeout 30 giây;
- invalid JSON/schema/transport/availability được caller chuyển thành fallback
  hoặc abstention theo boundary;
- trace tối đa 128 event, không lưu raw prompt/response trong trace.

DeepSeek là provider-managed alias, không có local weight digest; reproducibility
chỉ có provider contract hash + response hash/fresh agreement, không tương
đương deterministic local replay.

### 13.2 Caller architecture thực tế

Các class lịch sử vẫn có tên `Ollama...`, nhưng private `_cached_chat()` của
intake, context, rewrite, sufficiency, triage và specialist kiểm
`backend_from_environment()` trước. Nếu DeepSeek trả exact-schema decision thì
dùng decision đó; nếu không, nhiều caller mới thử Ollama path.

Không có một universal `call_llm()` duy nhất như target spec đề xuất; hiện có
một shared DeepSeek boundary cộng với nhiều private cache/caller adapter theo
phase.

### 13.3 Boundary dữ liệu ra ngoài

Khi chọn DeepSeek, nội dung câu hỏi/Case File cần thiết được gửi tới API ngoài
máy. `.env.example` khai báo `DEEPSEEK_API_KEY`; key thật ở `.env` bị Git ignore.
Đây là PoC, chưa có consent UI hay `risk-compliance.md` hoàn chỉnh.

## 14. Safety, privacy và observability

### 14.1 Các lớp bảo vệ đã có

- delimiter coi user/tool/Case File là untrusted data;
- exact JSON Schema rồi Pydantic strict validation;
- closed enum/ID membership và source-span grounding;
- content hash/provenance hash/profile self-hash/protected artefact hash;
- bounded attempts, node/edge, text, token, model/tool call budgets;
- evidence verification không LLM;
- unknown/malformed/provider failure → typed abstention/fallback;
- emergency LLM + regex override;
- final structural verifier không cho Aggregator sửa specialist;
- secrets, raw data, build và cache không commit.

### 14.2 Dữ liệu phiên

UI dùng `InMemorySaver` và `st.session_state`; nút reset xóa state liên quan khỏi
session. Không có account, database hội thoại hay episodic memory v2.

Handoff `consume` có thể giữ compiled Case File context trong state in-memory;
shadow chỉ giữ metadata/hash. E2E output có thể được ghi JSON nếu caller truyền
`--output`.

### 14.3 Ngoại lệ persistence cần chú ý

Mặc dù graph/UI chọn `cache_mode=bypass`, `detect_emergency_llm()` gọi
`deepseek_cached_chat(..., cache_mode="read_write")`. DeepSeek cache ghi
structured decision, provider metadata và response hash dưới `build/`; không
ghi raw prompt/response, nhưng decision có thể chứa reasoning/indicator nhạy
cảm. Vì vậy không nên tuyên bố “không lưu gì sau phiên” tuyệt đối cho code hiện
tại.

Các runtime/harness khác khi chạy `read_write` cũng có content-addressed cache
dưới `build/poc/...`; `build/` là local/ignored chứ không phải không tồn tại.

### 14.4 Audit/trace

- LangGraph state có append-only `audit_log`;
- specialist giữ attempt/verdict/tool/model counts;
- retrieval output giữ query, selection origin, budget usage, run/result hash;
- DeepSeek trace giữ status, request/response hash, request ID, finish reason,
  usage và latency, không raw content;
- E2E matrix ghi profile, backend, case IDs, error count và optional full trace.

## 15. Deployment và vận hành

### 15.1 Thành phần local

| Thành phần  | Hiện trạng                                                                          |
| ------------- | ------------------------------------------------------------------------------------- |
| UI            | Streamlit script, không có API service riêng.                                      |
| Python        | 3.12.x, dependency lock theo phase; root`pyproject.toml` dùng Python `==3.12.*`. |
| Graph DB      | Neo4j Community 5.26.28 container, port 7474/7687 chỉ bind`127.0.0.1`.             |
| Embedding     | BGE-M3 cache local, CUDA là yêu cầu strict demo profile.                           |
| Local LLM     | Ollama + pinned`qwen3:8b`; strict health vẫn kiểm cả khi DeepSeek là primary.   |
| External LLM  | DeepSeek API qua HTTPS.                                                               |
| Session state | In-process memory.                                                                    |

### 15.2 Health

`47_phase15_demo_health.py` có hai mode:

- `demo`: kiểm profile integrity, dependency, env files, backend credential,
  CUDA, BGE-M3 cache, Ollama version/model digest, Neo4j read và build runtime
  không inference;
- `regression`: offline, bỏ credential/GPU/Ollama/Neo4j/live construction.

Kết quả tracked gần nhất: Docker Linux strict/regression `READY`; Windows host
native bị Windows Application Control chặn một số wheel/DLL. Đây là kết quả
closeout 11/08/2026, không phải live check thực hiện lại khi lập file này.

### 15.3 Clone sạch chưa đủ để chạy

Cần tối thiểu:

- `.env` và `poc/neo4j/.env`;
- Neo4j volume/import đúng content hash;
- generated `build/poc` matrix, manifests và report dependencies;
- BGE-M3 cache/revision;
- Ollama server/model đúng contract hoặc successor được chọn;
- DeepSeek credential nếu dùng primary;
- môi trường Python/CUDA tương thích.

## 16. Test, evaluation và governance

### 16.1 Cấu trúc kiểm thử

69 test module phủ:

- data contracts và từng phase 0–6;
- retrieval, verifier, specialist và intake graphs;
- Phase 15 composition, compatibility, role/date/authority successor;
- semantic/shadow extractors;
- handoff v1/v2, Ollama compatibility và dynamic recovery;
- health và E2E contract;
- synthetic/blind retrieval tooling.

Gold/config/report thường được SHA-256 bind; nhiều cohort chia dev/negative/
sealed và đặt `sealed_execution_limit=1`. “Pass” của một component không tự
động promote toàn system.

### 16.2 Kết quả gần nhất đã commit

Report Phase 15.9 ghi full collection 813 test: `807 passed, 1 skipped, 5 failed`. Năm failure được khai báo gồm bốn frozen Phase 12/13 manifest/hash
drift và một direct Neo4j total-budget fixture.

Root README và technical closeout cũ hơn còn ghi `767 passed, 1 skipped, 5`
failure. Tài liệu này chọn report Phase 15.9 mới hơn về mặt feature timeline,
nhưng không gọi đó là kết quả của snapshot audit vì test suite không được chạy
lại khi lập file.

### 16.3 Claim boundaries

- Phase 3–6 technical pass là reproducibility/conformance, không phải legal
  accuracy.
- Phase 7 sealed path từng `NO_GO_PHASE_8`; successors sau đó là exposed,
  non-sealed engineering paths.
- Round 18 role-aware chưa blind-validate.
- Phase 15.3/15.6 semantic generalization gates chưa pass và không được wire.
- Gate H bị owner hoãn, không được hiểu là pass.
- Không có human legal evaluation độc lập cho output hiện hành.

## 17. Ranh giới giữa kiến trúc hiện hành và kiến trúc mục tiêu

| Năng lực trong tài liệu thiết kế | Hiện hành                                                   | Kết luận                                    |
| -------------------------------------- | ------------------------------------------------------------- | --------------------------------------------- |
| Intake ↔ user clarification           | Có, bounded static/dynamic/specialist loops                  | ACTIVE.                                       |
| Multi-label triage                     | Có classifier                                                | ACTIVE nhưng UI chỉ tiêu thụ entry đầu. |
| Specialist lao động                  | Có retrieval, verifier, calculator                           | ACTIVE.                                       |
| Specialist giao thông                 | Chỉ có corpus/tag/retrieval fixtures                        | TARGET cho online runtime.                    |
| Specialist đất đai                  | Chỉ có corpus/tag/retrieval fixtures                        | TARGET cho online runtime.                    |
| Generalist                             | Triage map nhãn nhưng không có online specialist          | TARGET.                                       |
| Parallel`Send` fan-out               | Không có trong Phase 15 graph                               | TARGET.                                       |
| Multi-domain gather                    | Không có                                                    | TARGET.                                       |
| Conflict rule engine/debate            | Spec/config định hướng có, terminal runtime không dùng | TARGET.                                       |
| Aggregator                             | Single-opinion pass-through                                   | ACTIVE nhưng không phải target Aggregator. |
| Semantic/legal final verifier          | Chỉ structural/integrity; semantic R&D shadow                | TARGET.                                       |
| Communicator agent dùng LLM           | Deterministic formatter năm phần                            | ACTIVE implementation khác target wording.   |
| Traffic penalty table                  | File không tồn tại                                         | TARGET.                                       |
| Land procedure flow                    | File không tồn tại                                         | TARGET.                                       |
| Production auth/API/persistence        | Không có                                                    | OUT OF CURRENT POC.                           |

## 18. Đối chiếu tài liệu → code: các drift đã xử lý trong bản này

| Phát hiện                                                                               | Bằng chứng                                                                                              | Cách hiểu đúng                                    |
| ----------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------- | ----------------------------------------------------- |
| `project-overview.md` và `agent-orchestration-spec.md` vẽ full multi-domain fan-out | `build_phase15_full_graph()` chỉ có một `specialist_call`, aggregate yêu cầu đúng một opinion | Đây là TARGET, không phải as-is.                 |
| `poc/README.md` mở đầu nói Legal Specialist/full orchestration chưa implement      | `specialist_lao_dong.py`, Phase 15 graph/runtime và UI đều tồn tại                                 | Đoạn mở đầu là lịch sử Phase 7.5, đã stale. |
| Nhiều plan ghi`PLANNED — NOT IMPLEMENTED`                                             | Có completion report, code và test tương ứng                                                         | Completion report/code mới hơn thắng plan header.  |
| `AGENT.md` cập nhật tới closeout/Phase 15.6 nhưng chưa index Phase 15.7–15.9      | Source/config/report 15.7–15.9 tồn tại                                                                 | Bổ sung đầy đủ tại mục 12.                     |
| `poc-plan.md`/report cũ ghi 10.350 version/vector                                      | Phase 3/4/15.2 report mới ghi 11.400 PhienBan                                                            | Count cũ không còn current; xem mục 10.3.         |
| Root README/closeout ghi 767 pass                                                         | Phase 15.9 report ghi 807 pass                                                                            | Dùng kết quả mới hơn có ghi rõ chưa rerun.    |
| E2E report thường nói default handoff off                                              | UI code chọn shadow index 0                                                                              | Tách default UI và CLI tại mục 4.                 |
| Target yêu cầu một shared`call_llm()`                                                | Code có shared DeepSeek caller nhưng nhiều`_cached_chat()` riêng                                    | Mô tả implementation thật tại mục 13.2.          |
| “không lưu sau phiên” trong định hướng                                           | Emergency DeepSeek caller dùng`read_write` cache                                                       | Ghi ngoại lệ tại mục 14.3.                        |

## 19. Đối chiếu code → tài liệu: phần trước đây bị bỏ sót

Reverse scan phát hiện các điểm code có thật nhưng không được tài liệu hiện có
gọi tên trực tiếp hoặc mô tả đầy đủ:

1. `phase13_dynamic_sufficiency.py` và các node Phase 13.3 đang nằm trong graph
   thật, nhưng comment trỏ tới `document/phase13-3-grounded-dynamic-sufficiency-plan.md`
   không tồn tại.
2. `phase15_deepseek_primary.py` là planner bridge quan trọng của default
   stack nhưng chưa được Markdown cũ gọi tên.
3. Các utility offline như `curation.py`, `domain_tagging.py`,
   `embedding_comparison.py`, `temporal_query.py`, validation module và
   `profile.py` thường chỉ được nhắc qua script/report, không được map như
   component.
4. Config V2 handoff, Ollama 0.32.7, safety matrix và Round-18 E2E matrix có
   file thật nhưng chưa được index nhất quán.
5. Script 50/51 và test Phase 15.8/15.9 có code nhưng chưa được bản đồ tài liệu
   gốc bao phủ.

Phụ lục A phân loại toàn bộ các artifact reverse-scan này để chúng không còn
“vô chủ” trong kiến trúc.

## 20. Các đường dẫn tài liệu bị thiếu hoặc cũ

Các reference sau được tìm thấy trong Markdown/code nhưng file tương ứng không
có trong snapshot:

- `document/phase13-3-grounded-dynamic-sufficiency-plan.md`;
- `document/phase15-4-deepseek-primary-migration-plan.md`;
- `document/phase15-6-r2-2-code-owned-graph-research-plan.md`;
- `document/risk-compliance.md`;
- `poc/src/legal_poc/verification_runtime.py` (runtime thật ở
  `verification.py`);
- `data/traffic_penalty_table.sqlite`;
- `data/land_procedure_flows.json`.

Một số reference khác là path local/generative có chủ ý (`build/`, `data/raw/`,
`.env`) hoặc wildcard/pseudopath, không phải file cần commit.

## 21. Known limitations và rủi ro mở

### 21.1 Functional

- Chỉ trả lời sâu domain lao động.
- Không fan-out multi-agent; không merge/debate đa domain.
- Triage multi-label bị giảm còn entry đầu ở UI integration.
- Generalist, traffic/land specialist chưa có online implementation.
- Calculator mới có hai công thức và chưa được legal review độc lập.
- Dynamic recovery 15.9 chỉ có exposed implementation evidence, mặc định off.

### 21.2 Correctness/evaluation

- Final verifier structural only.
- Round 18 và successors chưa blind/human validate.
- Phase 15.3/15.6 semantic layers gate fail/shadow-only.
- Một Neo4j total-budget fixture chưa fail closed như test mong đợi.
- Frozen manifest drift tạo bốn failure lịch sử.
- Historical sealed status và current non-sealed runtime không đồng nhất; không
  được “kế thừa pass” qua successor.

### 21.3 Privacy/compliance

- DeepSeek gửi dữ liệu ra external provider khi được chọn.
- Chưa có consent flow, retention policy hay risk/license register tập trung.
- Emergency structured cache là ngoại lệ persistence.
- Disclaimer là placeholder.
- Corpus output license review chưa được gom vào `risk-compliance.md`.

### 21.4 Operations

- Clone sạch thiếu build artefact/model/Neo4j data.
- Strict demo đồng thời cần DeepSeek credential, CUDA, BGE cache, pinned Ollama
  và Neo4j.
- Windows host có blocker Application Control; Docker Linux mới là closeout
  environment được ghi READY.
- Không có production service topology, auth, rate limit, queue, monitoring
  backend hay disaster recovery.

## 22. Bản đồ source-of-truth theo kiến trúc hiện hành

| Cần hiểu                     | Đọc code/config trước                                                    | Dùng tài liệu để lấy context                          |
| ------------------------------ | ---------------------------------------------------------------------------- | ----------------------------------------------------------- |
| UI defaults và pre-graph flow | `poc/scripts/debug_ui.py`                                                  | root`README.md`                                           |
| E2E flags/default              | `poc/scripts/38_phase15_demo_e2e_matrix.py`                                | Phase 15.7–15.9 reports                                    |
| Graph node/edge thật          | `intake_graph_phase15.py`                                                  | `agent-orchestration-spec.md` chỉ làm target comparison |
| Case File state                | `*_models.py`, `phase15_models.py`                                       | orchestration spec §2                                      |
| Specialist logic               | `specialist_engine.py`, `specialist_lao_dong.py`                         | retrieval/aggregation rules + Phase 7.7–7.9 reports        |
| Retrieval                      | `retrieval.py`, `retrieval_agent.py`, `neo4j_phase.py`, `lexical.py` | Phase 5–7 reports                                          |
| Default successor stack        | Phase 15 role/date/provider/authority modules                                | Phase 15.1–15.5 reports                                    |
| Handoff/recovery               | Phase 15.7–15.9 modules và config                                          | Phase 15.7–15.9 reports                                    |
| LLM behavior                   | `llm_backend.py`, provider config, private caller helpers                  | Phase 15.4/15.5 reports                                     |
| Data schema/build              | `models.py`, Phase 0–6 modules/config/scripts                             | blueprint +`poc/README.md` phase contracts                |
| Test/claim ceiling             | test module + gold/config/manifest                                           | completion report mới nhất của capability                |

## 23. Quy tắc cập nhật tài liệu này

Phải cập nhật file khi có một trong các thay đổi:

- đổi default UI/E2E profile, backend, handoff hoặc recovery;
- thêm/bớt node/edge LangGraph;
- thêm specialist/domain online;
- đổi graph schema, embedding/retrieval backend hoặc temporal policy;
- promote shadow/opt-in thành default;
- nối Phase 15.3/15.6 semantic runtime;
- thay claim ceiling, legal review hoặc production status;
- thay snapshot count sau rebuild/reseal;
- thay privacy/cache/persistence behavior.

Mỗi lần cập nhật cần lặp lại hai chiều: docs → tồn tại/đúng code và code/config/
entrypoint/test → có mục mô tả trong tài liệu.

---

## Phụ lục A — Reverse-scan coverage

### A.1 52 module reachable từ Debug UI

**Shared/runtime foundation:**

`models`, `paths`, `errors`, `io_utils`, `environment`, `lexical`,
`embedding`, `retrieval`, `neo4j_phase`, `temporal_query`, `llm_backend`.

**Intake/Case File/triage:**

`intake_models`, `intake_classifier`, `intake_graph`, `intake_graph_phase9`,
`intake_graph_phase10`, `intake_graph_phase11`, `intake_graph_phase12`,
`intake_graph_phase13`, `intake_graph_phase15`, `narrative_fact_extractor`,
`question_rewriter`, `case_file_models`, `case_context_extractor`,
`sufficiency_models`, `sufficiency_runtime`, `phase13_dynamic_sufficiency`,
`triage_models`, `triage_runtime`, `emergency_llm_runtime`.

**Retrieval/specialist/verification:**

`phase7`, `phase7_models`, `retrieval_agent_models`, `retrieval_agent`,
`verification_models`, `verification`, `specialist_models`, `specialist_engine`,
`specialist_lao_dong`, `benefit_calculator`.

**Phase 15 active/optional composition:**

`phase15_models`, `phase15_runtime`, `phase15_compatibility`,
`phase15_round18`, `phase15_round18_date_compatibility`,
`phase15_round18_role_aware`, `phase15_deepseek_primary`,
`phase15_4_deepseek_runtime`, `phase15_5_authority_scope`,
`phase15_7_dynamic_case_handoff`, `phase15_8_ollama_compatibility`,
`phase15_9_dynamic_evidence_recovery`.

Reachable không đồng nghĩa được gọi ở mọi request: Phase 15.8/15.9 chỉ được
import sẵn và cần toggle; các base/frozen layer được builder compose gián tiếp.

### A.2 38 module không reachable từ Debug UI

**Offline build/validation:**

`profile`, `sources`, `curation`, `hierarchy`, `hierarchy_validation`,
`relations`, `relation_validation`, `temporal`, `temporal_validation`,
`domain_tagging`, `domain_tagging_validation`, `embedding_comparison`.

**Eval/harness/diagnostic:**

`case_file_eval`, `intake_eval`, `retrieval_agent_eval`, `specialist_eval`,
`sufficiency_eval`, `triage_eval`, `triage_graph_phase14`, `verification_eval`,
`phase11_prompt_ablation`, `phase11_relation_rubric`, `phase15_demo_health`,
`phase15_diagnostics`, `phase15_round18_generalization_audit`.

**Semantic/shadow, runtime authorization false:**

`phase15_semantic_evaluator`, `phase15_semantic_frame_extractor`,
`phase15_atomic_event_extractor`, `phase15_issue_inventory`,
`phase15_applicability`, `phase15_claim_ledger`, `phase15_6_models`,
`phase15_6_human_calibration`, `phase15_6_issue_inventory_extractor`,
`phase15_6_token_indexed_extractor`, `phase15_6_code_owned_graph_extractor`,
`phase15_6_semantic_verifier`.

`__init__` là package marker.

### A.3 Source module trước đây không được Markdown gọi tên trực tiếp

Reverse scan basename tìm thấy 18 module; bản kiến trúc này đã gán chúng vào
component ở trên:

`__init__.py`, `curation.py`, `domain_tagging.py`,
`domain_tagging_validation.py`, `embedding_comparison.py`, `environment.py`,
`errors.py`, `hierarchy_validation.py`, `io_utils.py`,
`phase11_prompt_ablation.py`, `phase13_dynamic_sufficiency.py`,
`phase15_deepseek_primary.py`, `phase15_round18_generalization_audit.py`,
`profile.py`, `relation_validation.py`, `sources.py`, `temporal_query.py`,
`temporal_validation.py`.

### A.4 Config trước đây không được Markdown gọi tên trực tiếp

`embedding_candidates.yaml`, `phase11_prompt_ablation.yaml`,
`phase11_relation_rubric.yaml`, `phase15_2a_diagnostic_implementation_manifest.json`,
`phase15_2a_evidence_diagnostic.yaml`,
`phase15_2b_temporal_date_adapter_manifest.json`,
`phase15_7_dynamic_case_handoff_v2.yaml`,
`phase15_8_ollama_server_compatibility.json`,
`phase15_demo_safety_smoke_matrix.json`,
`phase15_round18_demo_e2e_matrix.json`, `relation_aliases.yaml`.

Phân loại: embedding/relation config là OFFLINE; 2a/2b là diagnostic/freeze;
handoff V2 và Ollama compatibility là OPT-IN; hai matrix là exposed test data.

### A.5 Script trước đây không được Markdown gọi tên trực tiếp

`16_compare_embeddings.py`, `34_phase11_prompt_ablation.py`,
`35_phase11_relation_rubric.py`, `36_phase15_round18_generalization_audit.py`,
`37_phase15_retrieval_trace.py`, `42_phase15_5_deepseek_component_smoke.py`,
`50_phase15_7_handoff_v2_shadow.py`,
`51_phase15_7_consumer_injection_shadow.py`, `annotate_synthetic_qrels.py`,
`prepare_synthetic_holdout.py`, `resync_phase15_2a_diagnostic_hashes.py`,
`round22_blind_retrieval_evaluator.py`, `synthetic_retrieval_evaluator.py`.

Tất cả là OFFLINE/eval/diagnostic; không phải Streamlit request entrypoint.

### A.6 Test module trước đây không được Markdown gọi tên trực tiếp

`test_blind_retrieval_evaluator.py`, `test_config_contracts.py`,
`test_curation.py`, `test_deepseek_scope.py`, `test_domain_tagging.py`,
`test_embedding_comparison.py`, `test_hierarchy.py`, `test_io_utils.py`,
`test_llm_backend_primary.py`, `test_phase11_prompt_ablation.py`,
`test_phase13_dynamic_sufficiency.py`, `test_phase15_4_deepseek_runtime.py`,
`test_phase15_5_authority_scope.py`, `test_phase15_6_human_calibration.py`,
`test_phase15_8_ollama_compatibility.py`,
`test_phase15_9_dynamic_evidence_recovery.py`,
`test_phase15_demo_e2e_contract.py`, `test_phase15_diagnostics.py`,
`test_phase15_round18_generalization_audit.py`,
`test_phase15_temporal_date_adapter.py`, `test_profile.py`, `test_relations.py`,
`test_round21_deepseek_qrels.py`, `test_round22_blind_retrieval_evaluator.py`,
`test_sources.py`, `test_sufficiency_models.py`,
`test_synthetic_retrieval_evaluation.py`, `test_temporal.py`,
`test_triage_eval_phase14.py`, `test_triage_graph_phase14.py`,
`test_triage_models.py`, `test_triage_runtime.py`.

Các test này được gom vào các lớp coverage ở mục 16; việc một test module không
được report cũ gọi tên không có nghĩa nó không được collect.

---

## Phụ lục B — Tài liệu nền đã đối chiếu

### B.1 Bản đồ và kiến trúc mục tiêu

- `AGENT.md` — precedence, superseded decisions, project map;
- `README.md` — current UI/run surface;
- `document/project-overview.md` — high-level target architecture;
- `document/agent-orchestration-spec.md` — target Case File/agent/tool flow;
- `document/retrieval-aggregation-rules.md` — target CRAG/conflict/debate rules;
- `multiagent-legal-vn-architecture-design.md` — rationale, có phần superseded;
- `blueprint-v2-neo4j-bge-m3-legal-vn.md` — database/data pipeline design.

### B.2 Trạng thái triển khai

- `poc/README.md` và completion report Phase 2–14.5;
- `document/phase5-7-hybrid-retrieval-reseal-report.md`;
- toàn bộ plan/report/contract Phase 15.0–15.9;
- `document/poc-final-technical-report.md` và `.json`;
- `document/codex_explore/` Round 1–21 và các annotation contract.

### B.3 Contract máy đọc

- 61 file dưới `poc/config/`;
- 65 gold/manifest dưới `poc/gold/`;
- review/reviews YAML;
- `pyproject.toml`, `.env.example`, Docker/Neo4j/Cypher/lock files;
- 69 test module dưới `tests/poc/`.

---

**Tóm tắt cuối:** runtime hiện hành là một local technical demo có data plane
GraphRAG tương đối chặt, online LangGraph single-domain lao động, DeepSeek
primary/Ollama rollback, nhiều lớp hash/schema/fail-closed và các successor
non-sealed. Cấu trúc multi-agent đa domain trong tài liệu thiết kế vẫn là đích
đến; nó chưa phải kiến trúc đang chạy.
