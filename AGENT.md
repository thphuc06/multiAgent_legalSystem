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
| `phase15-round18-generalization-research-plan.md` + `phase15-round18-generalization-g1-temporal-audit-report.md` + `phase15-round18-date-compatibility-successor-report.md` + `poc/config/phase15_round18_generalization_preregistration.json` | 🧪 `G1_1_DATE_COMPATIBILITY_SUCCESSOR_DIAGNOSTIC_ONLY` (2026-08-09) — G1 đo baseline 5 support gap và frozen Round 18 85 gap. G1.1 xác định root cause gần nhất: Round-18 expand truyền ISO string thẳng vào graph thay vì đổi sang `date`, làm 0 version/cả 5 seed gap. Successor `round18_date_compatible` sửa riêng boundary này, contract hash mới, không sửa frozen source; live đưa 2 query tới `EVIDENCE_READY → VERIFIED`. Nhưng query NSDLĐ cho nghỉ vẫn chọn Điều 40 Khoản 2 sai duty-holder, nên successor không nối UI/default và không được claim cải thiện tổng thể. G2–G5 vẫn chưa phép; baseline/Round 18/Round 22 và sealed/frozen Phase 6/7 không đổi. |
| `phase15-round18-role-aware-demo-successor-report.md` + `poc/src/legal_poc/phase15_round18_role_aware.py` + `poc/config/phase15_round18_role_aware.json` | 🧪 `NON_SEALED_DEMO_SUCCESSOR` (2026-08-09) — sửa tổng quát subject-direction bằng title duty-holder + authority metadata trong top-5, lọc incoming reference-only temporal gap, giữ heading cho conclude để tránh đảo polarity, và hoàn thiện citation display. Live E2E: employer nghỉ ngang→Điều 41, employee tự nghỉ→Điều 40, phá sản→Điều 48, thử việc→Điều 26, giữ bằng→Điều 17 đều `ANSWER/PASS`. Đã đặt làm mặc định debug UI POC nhưng còn blocker dynamic overtime/multi-issue/hypothetical; không phải blind/legal/production PASS. Frozen Round 18 và seal Phase 6/7/13 không đổi; full suite giữ đúng 5 lỗi baseline. |
| `phase15-3-semantic-dynamic-multi-issue-research-plan.md` + `phase15-3-r0-r1-semantic-evaluator-pilot-report.md` + `poc/src/legal_poc/phase15_semantic_evaluator.py` | 🧪 `NON_SEALED_R0_IMPLEMENTED_R1_AWAITING_HUMAN_CALIBRATION` (2026-08-09) — evaluator offline so sánh relation frame narrative/rewrite/evidence/answer trên 10 trục, không regex/LLM và chưa nối runtime. Role là normalized ID mở; generative stress sinh 256 trace chưa thấy + 1.024 mutation actor/event/modality/issue đều đúng, evidence relation không được ghép chéo. Provisional 22 case exact/critical/injection `1.00`, false-pass `0`; ablation 10/10 trục pass. Blind packages khóa cả source/config/gold/task bằng hash; Gate E vẫn chờ 2 assessor độc lập. Focused `37/37`, full suite giữ đúng 5 lỗi baseline. Không sửa sealed/frozen Phase 6/7/13 hay Round 18. |
| `phase15-3-r2-llm-semantic-frame-shadow-{plan,report}.md` + `poc/src/legal_poc/phase15_semantic_frame_extractor.py` | 🧪 `IMPLEMENTED_SHADOW_ONLY_FAIL_NO_RUNTIME_WIRING` (2026-08-09) — một backend LLM do `.env` chọn, automation chỉ Qwen; strict schema + exact span + fail-closed, không ensemble và không có quyền runtime. Pilot 14 case được hash-lock trước inference: issue count critical `12/12`, nhưng actor `10/12`, event `9/12`, injection `12/14`, end-to-end valid `13/14`, nên gate FAIL và không nối Debug UI. Stability 36 fresh inference đạt hash exact `12/12`, chứng minh kết quả ổn định chứ không chứng minh đúng. Prompt definition-only không được vá sau pilot; R2.2 phải dùng tune/search-validation mới và tách speech-act khỏi target-action trước human calibration. New `10/10`, semantic combined `20/20`; full suite giữ đúng 5 lỗi baseline. Không sửa sealed/frozen Phase 6/7/13 hay Round 18. |
| `phase15-3-r2-2-atomic-event-successor-{plan,report}.md` + `poc/src/legal_poc/phase15_atomic_event_extractor.py` | 🧪 `IMPLEMENTED_TUNE_GATE_FAIL_VALIDATION_UNTOUCHED` (2026-08-09) — atomic multi-event graph tách narrated events/question/remedy, open entity ID + stable role class, two-pass Qwen segmentation→event extraction, deterministic link/span/limit/injection validation. Tune/validation được hash-lock trước inference; full candidate tune chỉ đạt schema `0.90`, grounding/issue/injection `0.70`, event/question/link `0.40`, relation `0.10`, remedy `0.50`. Ablation: chỉ `atomic_predicates` có delta `+0.20`; 4 rule còn lại no-op, slim prompt vẫn fail. `freeze-candidate` bị code chặn, nên 16-case search-validation chưa được gọi, không có candidate manifest/stability/runtime wiring. R2.2 tests `25/25`, semantic combined `45/45`; full suite giữ đúng 5 lỗi baseline. Frozen R2 và sealed/frozen Phase 6/7/13/Round 18 không đổi. |
| `phase15-4-deepseek-primary-migration-{plan,report}.md` + `poc/config/llm_backend_primary.yaml` | ✅ `IMPLEMENTED_NON_SEALED_ENGINEERING_PRIMARY` (2026-08-09) — theo phê duyệt tường minh của owner, DeepSeek `deepseek-v4-flash` là backend mặc định cho active Phase 9–15 demo và Round-18 successor; Qwen/Ollama là rollback/fallback. Provider contract có hash riêng, cache tách theo provider, JSON/Pydantic vẫn fail-closed; một live smoke DeepSeek pass. Focused `33/33`, full `tests/poc` giữ đúng 5 lỗi baseline, không có lỗi mới. Sealed/frozen Qwen history bất biến; đây chưa phải quality promotion và vẫn cần tune/ablation/search-validation độc lập. |
| `phase15-5-deepseek-safety-hardening-{plan,report}.md` + `poc/src/legal_poc/phase15_5_authority_scope.py` + `poc/config/phase15_5_authority_scope_guard.json` | 🧪 `IMPLEMENTED_NON_SEALED_ENGINEERING_SAFETY_HARDENED_WITH_KNOWN_E2E_BLOCKERS` (2026-08-09) — typed DeepSeek outcomes, exact JSON Schema/cache validation, bounded retry/fallback policy và metadata-only E2E/UI trace đã nối active demo. Live component `27/27`, focused `31/31`, full suite giữ đúng 5 lỗi baseline. Successor thẩm quyền/phạm vi chỉ reorder same-role higher-authority candidate trong top-5, không sửa protected Round 18; employee tự nghỉ đã về Điều 40 thay vì thông tư scoped cho giúp việc gia đình. Full matrix 6/9 có answer; 2 overtime + hypothetical dừng `PASSTHROUGH_ABSTAIN`, multi-issue còn relation/retrieval không ổn định và Final Verifier chỉ structural. Không phải blind/legal/production PASS; sealed/frozen history bất biến. |
| `phase15-6-issue-partitioned-semantic-grounding-{research,plan}.md` + `phase15-6-r{0-human-calibration-operations,1-deterministic-mechanics}-report.md` | 🧪 `R1_IMPLEMENTED_OFFLINE_SHADOW_GATE_H_OPEN` (2026-08-09) — R0 có workflow annotation batch nhỏ/hash/resume; 2 gói thật 67 task/assessor vẫn 0 nhãn và Gate H chờ 2 người độc lập. Theo quyết định owner, R1 deterministic scaffolding được làm sớm: strict IssueInventory/ExecutionPlan/Applicability/ClaimLedger/EvidenceReadTrace/SemanticVerification, exact spans/local links/config limits, residual issue, cross-issue evidence rejection và read-before-synthesis. Role/action ID mở; 1.000 unseen-ID mutation pass. Không gọi LLM, retrieval hay đổi runtime; mọi artifact giữ runtime authorization false. Gate H vẫn chặn R2 comparison/tune/validation/runtime. |
| `phase15-6-r2-deepseek-issue-inventory-shadow-{plan,report}.md` + `poc/src/legal_poc/phase15_6_issue_inventory_extractor.py` | 🧪 `IMPLEMENTED_ENGINEERING_DIAGNOSTIC_SHADOW_GATE_I_FAIL` (2026-08-10) — owner cho phép R2 engineering trước Gate H. Successor DeepSeek-only dùng exact JSON Schema + 6 typed outcome, validate trực tiếp bằng R1 IssueInventory, Qwen fallback bị cấm, không wire runtime/UI. Zero-shot exposed 15 case: provider/schema 15/15 nhưng grounding chỉ 1/15 sau 131 unique-span normalization; question/remedy 0/15, còn 11 ambiguous span + 3 structural/speech defects. Gate I FAIL; không few-shot, không consume preserved search-validation, không runtime authorization, frozen/sealed/Phase-15.3 Qwen history bất biến. |
| `phase15-6-r2-1-token-indexed-spot-associate-{research-plan,report}.md` + `poc/src/legal_poc/phase15_6_token_indexed_extractor.py` | 🧪 `IMPLEMENTED_ENGINEERING_DIAGNOSTIC_SHADOW_PROMISING_GATE_I_FAIL` (2026-08-10) — successor DeepSeek-only chuyển occurrence/offset cho token registry deterministic, tách SPOT rồi ASSOCIATE theo issue, compiler validate thẳng R1. Exposed zero-shot 15 case tăng grounding từ R2 `1/15` lên `10/15`, unique expected-action anchor `9/15`, actor `8/15`, status `9/15`; nhưng strict event boundary `0/15`, question `3/15`, remedy `4/15`, multi-issue local-ID/scope và injection stability còn fail. Gate I vẫn FAIL; hướng R2.2 là để code sở hữu local IDs + sentence scope, không vá prompt theo case. Không fallback/runtime/search-validation; Gate H và frozen/sealed/Phase-15.3 history không đổi. |
| `phase15-6-r2-2-code-owned-graph-{research-plan,report}.md` + `phase15-6-r2-2-{prospective-ood,memoryless-subagent}-report.md` + `poc/src/legal_poc/phase15_6_code_owned_graph_extractor.py` | 🧪 `IMPLEMENTED_ENGINEERING_DIAGNOSTIC_SHADOW_REPRESENTATION_PASS_GATE_I_FAIL` (2026-08-11) — code sở hữu sentence scope và mọi issue/event/entity local ID; DeepSeek chỉ chọn source occurrence + array index, SPOT→per-issue ASSOCIATE, không fallback/runtime. Exposed 15 case đạt R1 grounding `15/15`; root prospective OOD 11 case đạt `10/11`. Theo yêu cầu owner, một subagent `fork_turns=none` không đọc artifact/output candidate tự tạo trước inference 12 case/26 issue: SPOT schema `10/12`, reached ASSOC `13/13`, grounding `9/12`, issue exact `5/12`, all-event anchor `4/12`, actor `3/12`, remedy strict `0/12`; 2 schema invalid + 1 fail-closed remedy promotion. Cohort khó hơn và AI-authored nên không phải accuracy estimate, nhưng falsify semantic generalization mạnh: under-partition/speech-event/entity/remedy còn yếu. Gate I FAIL, Gate H 0 independent labels; không patch/rerun/search-validation/promotion. |
| `poc-final-technical-report.{md,json}` + `poc/src/legal_poc/phase15_demo_health.py` + `poc/docker/` | ✅ `TECHNICAL_DEMO_CLOSEOUT_READY_DOCKER_LINUX_WINDOWS_HOST_BLOCKED` (2026-08-11) — owner hoãn Gate H để đóng PoC kỹ thuật, không coi Gate H là pass. Profile máy đọc pin active Phase-15.5 DeepSeek-primary, cấm ba extractor Phase-15.6 và hash-lock 5 artifact R2.2. Health tách strict `demo` và offline `regression`; strict Docker Linux kiểm tra CUDA/BGE-M3/Ollama `0.32.6` + digest/Neo4j và dựng runtime không inference, đạt `READY`. Readiness contract `11/11`; full `807 passed, 1 skipped, 5` lỗi lịch sử. Historical live E2E có 1 answer + 2 safe-stop; safety matrix riêng 3/3 case hoàn tất, 0 execution/provider error nhưng exposed/non-sealed, không phải safety validation. Headless Streamlit zero exception/error; Windows native vẫn bị WDAC chặn. Chỉ là local technical demo; R2.2 shadow-only, runtime/search-validation false, không semantic/legal/production claim. |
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
- LLM local historical baseline v1 và rollback: **Ollama `qwen3:8b`, không LoRA/adapter**. Luật hiện hành phải đến từ GraphRAG/tools và nguồn chính thức, không dựa vào trí nhớ trọng số.
- LoRA/QLoRA: **future improvement, không thuộc PoC dữ liệu hoặc điều kiện để v1 chạy**. Chỉ mở thí nghiệm sau khi đã đóng băng test set và đo `qwen3:8b + GraphRAG + tools`; nếu được duyệt phải tạo alias riêng (dự kiến `qwen3-legal-vn:8b`), giữ nguyên model gốc và qua promotion gate của `eval-benchmark-plan.md` §5.
- DeepSeek primary (owner phê duyệt tường minh ngày 2026-08-09): active,
  non-sealed Phase 9–15 demo mặc định dùng contract ở
  `poc/config/llm_backend_primary.yaml`; khi `LLM_BACKEND` không được đặt thì
  chọn `deepseek`, còn `LLM_BACKEND=ollama` là rollback tường minh. Agent/dev
  tooling được phép chạy DeepSeek trên tune/negative/smoke đã khai báo; CI
  mặc định không gọi network và phải dùng fake/replay. Không được dùng model
  API để tự động consume một search-validation/sealed cohort chưa được owner
  duyệt cho execution đó. DeepSeek không có weight digest cục bộ, nên phải
  ghi provider contract hash + response hash và gọi ba lần kiểm tra là
  `fresh-agreement`, không giả là deterministic replay. Sealed/frozen Qwen
  artifacts cũ là lịch sử bất biến, không re-hash/re-seal để đổi nhãn model.
  Mọi output của cả hai backend vẫn qua cùng schema/grounding/citation/safety
  validation; không được lấy việc DeepSeek "có vẻ khôn hơn" để bỏ validator.
  Xem `document/phase15-4-deepseek-primary-migration-plan.md`.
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
