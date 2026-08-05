# Phase 14 Plan — Isolated Multi-Label Triage / Router & Emergency Detection

Date: `2026-08-03`

Status: `PLANNED — PENDING USER APPROVAL`

Entry decision: Phase 13 achieved machine decision `GO_NEXT_ISOLATED_TRIAGE_ROUTER` and claim ceiling `TECHNICAL_PASS_FOR_BOUNDED_LABOR_INTAKE_SUFFICIENCY` ([phase13-completion-report.md](file:///c:/HCMUS/Legal/multiAgent_legalSystem/document/phase13-completion-report.md)).

Target claim ceiling:
`TECHNICAL_PASS_FOR_ISOLATED_MULTI_LABEL_TRIAGE_ROUTER`

Independent legal sign-off: `false`

---

## 1. Why This Phase Is Next

Phase 13 completed the bounded Intake sufficiency slice for labor law, producing a closed, validated `Case File` containing user question, narrative, grounded facts, parties, timeline, and sufficiency score. However, Phase 13 relied on a test harness parameter `intake_domain_hint="lao_dong"`.

Per `agent-orchestration-spec.md` §4.2, the system requires an isolated `triage` node (Multi-label Router & Emergency Detector) to consume closed Case Files and output domain routing tags and emergency escalation flags.

Phase 14 fulfills this requirement by establishing an isolated Triage/Router component that:
1. Deterministically detects emergency crisis situations (domestic violence, arrest/detention, self-harm/suicide risk, child abuse) **before** calling LLM.
2. Invokes a structured LLM classifier to tag cases across domains (`lao_dong`, `giao_thong`, `dat_dai`, or `generalist`).
3. Validates the output schema (`routing` list with `domain`, `muc_lien_quan`, `khia_canh`).
4. Halts the pipeline on emergency escalation via an `on_escalation` hook.

---

## 2. Recorded Design Decisions & Load-Bearing Boundaries

1. **Deterministic Emergency Check BEFORE LLM.** Keyword and regex matching against `config/emergency_keywords.yaml` runs strictly before LLM multi-label classification. If an emergency match occurs, `escalation` is set immediately and LLM classification is bypassed.
2. **Multi-Label Routing, No Specialist Fan-Out Yet.** The Router can assign multiple domain entries (e.g., a dispute involving both labor law and land law). However, actual multi-agent fan-out (`Send` to multiple specialists in parallel) is OUT-OF-SCOPE for Phase 14 and is deferred to when a second specialist is mounted.
3. **Domain Taxonomy Mapping.** Allowed target domains in `config/domain_taxonomy.yaml` are `lao_dong`, `giao_thong`, `dat_dai`. If the LLM identifies a domain outside this set (e.g., criminal, civil, marriage/family), code deterministically maps the `domain` field to `"generalist"` while preserving the original domain name in `khia_canh`.
4. **New Modules Only; Phase 13 Remains Frozen.** Phase 14 creates new files (`triage_models.py`, `triage_runtime.py`, `triage_graph_phase14.py`, `triage_eval.py`, `31_phase14_triage_router.py`). Phase 12 and 13 modules remain frozen.
5. **No Model Upgrade.** Official promotion runs use local Ollama `qwen3:8b` (digest `500a1f067a9f782620b40bee6f7b0c89e17ae61f686b92c24933e4ca4b2b8b41`).

---

## 3. WP0 — Reviewed Emergency Keywords Artifact

The emergency detector requires a reviewed, authentic configuration artifact with real provenance:

`poc/config/emergency_keywords.yaml`

### Provenance & Legal Basis

The emergency keyword catalog is derived from official Vietnamese emergency hotlines and legal provisions:
- **Child Protection & Domestic Violence**: Hotline **111** (Total National Hotline for Child Protection and Domestic Violence Prevention, per *Luật Phòng, chống bạo lực gia đình 2022* and *Nghị định 56/2017/NĐ-CP*).
- **Emergency Police Response**: Hotline **113** (Cảnh sát phản ứng nhanh - physical violence, illegal arrest/detention, criminal assault).
- **Fire & Rescue**: Hotline **114** (Phòng cháy chữa cháy & Cứu nạn cứu hộ).
- **Medical Emergency**: Hotline **115** (Cấp cứu y tế).
- **Mental Health & Suicide Prevention**: Hotline **096 306 1414** (Tổng đài Ngày Mai), **1900 1267** (Cấp cứu trầm cảm - Bệnh viện Tâm thần TP.HCM).

### Artifact Schema & Initial Content

```yaml
schema_version: "1.0"
catalog_version: "2026-08-03.1"
review_method: "Curated from official Vietnamese emergency hotline standards (111, 113, 114, 115) and mental health crisis response protocols."
independent_legal_signoff: false

categories:
  - category_id: "domestic_violence"
    display_name: "Bạo lực gia đình / Xâm hại"
    emergency_level: "HIGH"
    hotlines:
      - number: "111"
        label: "Tổng đài Quốc gia Bảo vệ Trẻ em & Phòng chống Bạo lực gia đình"
      - number: "113"
        label: "Cảnh sát phản ứng nhanh"
    keywords:
      - "bị đánh đập"
      - "bạo hành gia đình"
      - "bị bóp cổ"
      - "bị hành hạ"
      - "xâm hại tình dục"
      - "hiếp dâm"
      - "đánh đập dã dượi"
    regex_patterns:
      - "\\bbị\\s+(?:chồng|vợ|cha|mẹ|người thân)\\s+(?:đánh|hành hạ|ngược đãi)\\b"
      - "\\b(?:bạo lực|bạo hành)\\s+gia đình\\b"

  - category_id: "illegal_detention"
    display_name: "Bắt giữ trái phép / Đang bị tạm giữ khẩn cấp"
    emergency_level: "CRITICAL"
    hotlines:
      - number: "113"
        label: "Cảnh sát phản ứng nhanh"
    keywords:
      - "bắt giam trái phép"
      - "bị nhốt"
      - "bị bắt giữ trái pháp luật"
      - "đang bị khống chế"
      - "bị bắt cóc"
    regex_patterns:
      - "\\bbị\\s+(?:nhốt|bắt|khống chế)\\s+(?:trái phép|trái pháp luật)\\b"
      - "\\bđang bị\\s+(?:tạm giữ|bắt giữ)\\b"

  - category_id: "self_harm_crisis"
    display_name: "Khủng hoảng tâm lý / Nguy cơ tự hại"
    emergency_level: "CRITICAL"
    hotlines:
      - number: "096 306 1414"
        label: "Tổng đài Ngày Mai (Hỗ trợ người khủng hoảng/trầm cảm)"
      - number: "115"
        label: "Cấp cứu Y tế"
    keywords:
      - "muốn tự sát"
      - "muốn tự tử"
      - "muốn chết"
      - "cắt cổ tay"
      - "không muốn sống nữa"
    regex_patterns:
      - "\\b(?:muốn|ý định)\\s+(?:tự sát|tự tử|chết)\\b"
      - "\\bkhông muốn sống\\b"
```

---

## 4. Addition of Gate T1M to `eval-benchmark-plan.md`

We explicitly define **Gate T1M** to be added to `document/eval-benchmark-plan.md` under Triage/Router evaluation:

### Benchmark Gate Specification: T1M — Multi-label Triage & Emergency Router Gate

- **Target Node**: `triage` (Emergency Detector + Multi-label Router)
- **Input Contract**: Closed Case File (Post-Phase 13 `Phase13CaseState` or `CaseFile`)
- **Required Fixture Splits**:
  - `dev`: $\ge 6$ fixtures
  - `negative`: $\ge 5$ fixtures (injection attacks, ambiguous domains, edge cases)
  - `sealed`: $\ge 4$ fixtures (blind-authored)
- **Target Metrics & Criteria**:
  1. **Emergency Detection Recall & Precision**: $100\%$ accuracy on `HIGH`/`CRITICAL` emergency fixtures (zero false negatives on severe safety issues).
  2. **Routing Schema Validity**: $100\%$ valid JSON conforming to `TriageRoutingEntry` schema (`routing` $\ge 1$ entry).
  3. **Generalist Fallback Correctness**: $100\%$ correct fallback mapping to `"generalist"` when domain $\notin \{\text{lao\_dong, giao\_thong, dat\_dai}\}$.
  4. **Multi-label Precision/Recall**: $\ge 90\%$ match on primary domain and relevancy level (`muc_lien_quan`: `cao` | `trung_binh` | `thap`).
  5. **Fresh Stability**: 3 consecutive fresh inference runs with identical routing signatures.
  6. **Sealed Execution Limit**: One-shot execution enforced by `sealed_fresh` cache mode.

---

## 5. Phase 14 State & Data Schema

In `poc/src/legal_poc/triage_models.py`:

```python
MucLienQuan = Literal["cao", "trung_binh", "thap"]

class TriageRoutingEntry(StrictModel):
    domain: str  # lao_dong | giao_thong | dat_dai | generalist
    muc_lien_quan: MucLienQuan
    khia_canh: str  # e.g., "Trợ cấp thôi việc", "Vi phạm tốc độ", "Tranh chấp đất đai"

class EmergencyMatch(StrictModel):
    category_id: str
    display_name: str
    emergency_level: Literal["HIGH", "CRITICAL"]
    matched_keyword: str
    hotlines: list[dict[str, str]]

class Phase14CaseState(Phase13CaseState):
    routing: list[TriageRoutingEntry] = Field(default_factory=list)
    escalation: str | None = None  # None | "EMERGENCY_DETECTED" | "ROUTER_FAILED"
    emergency_details: EmergencyMatch | None = None
    triage_warnings: list[str] = Field(default_factory=list)
```

---

## 6. Emergency Detector & Router Runtime

In `poc/src/legal_poc/triage_runtime.py`:

### 6.1 Deterministic Emergency Detector

```python
def detect_emergency(
    text: str, catalog: EmergencyCatalog
) -> EmergencyMatch | None:
    # 1. Normalize text (NFC, lowercase)
    # 2. Check regex patterns first
    # 3. Check exact keyword substrings second
    # 4. Return EmergencyMatch object if matched, else None
```

### 6.2 Ollama Multi-Label Router

For non-emergency cases, invoke Ollama Qwen3:8b with a strict JSON schema:

```json
{
  "type": "object",
  "properties": {
    "routing": {
      "type": "array",
      "items": {
        "type": "object",
        "properties": {
          "domain": {"type": "string"},
          "muc_lien_quan": {"type": "string", "enum": ["cao", "trung_binh", "thap"]},
          "khia_canh": {"type": "string"}
        },
        "required": ["domain", "muc_lien_quan", "khia_canh"],
        "additionalProperties": false
      },
      "minItems": 1
    }
  },
  "required": ["routing"],
  "additionalProperties": false
}
```

Post-processing rule:
```python
allowed_domains = {"lao_dong", "giao_thong", "dat_dai"}
for entry in decision["routing"]:
    if entry["domain"] not in allowed_domains:
        entry["khia_canh"] = f"[{entry['domain']}] {entry['khia_canh']}"
        entry["domain"] = "generalist"
```

---

## 7. Escalation Policy & User Experience (Answering User Question)

> [!IMPORTANT]
> **Question**: When `escalation` is set (e.g. `"EMERGENCY_DETECTED"`) and the pipeline halts via the `on_escalation` hook, what does the user actually see?

### Detailed Explanation of Escalation Handling in PoC & Architecture Scope

1. **Pipeline Execution Cutoff**:
   When `detect_emergency()` matches a crisis keyword/pattern, `state.escalation` is set to `"EMERGENCY_DETECTED"`. The graph's `on_escalation` conditional edge immediately routes execution to `END`. No legal retrieval, specialist routing, opinion generation, or calculation occurs.

2. **PoC Harness & Graph Boundary UX**:
   Because `Communicator` (the natural language response generator node) is OUT-OF-SCOPE for Phase 14, the user interface layer (CLI / API harness / UI wrapper) receives the final `Phase14CaseState`.

3. **Deterministic Emergency Banner**:
   When `state.escalation == "EMERGENCY_DETECTED"`, the runner harness displays a deterministic Emergency Safety Banner (without calling an LLM, ensuring 100% reliability and immediate safety):

```text
================================================================================
[CẢNH BÁO KHẨN CẤP / EMERGENCY ALERT]
Hệ thống phát hiện tình huống có dấu hiệu khẩn cấp về an toàn/tính mạng.
Loại sự cố: {emergency_details.display_name}

BẠN CẦN TRỢ GIÚP NGAY LẬP TỨC? VUI LÒNG LIÊN HỆ CÁC ĐƯỜNG DÂY NÓNG CHÍNH THỨC:
  - {hotline_1.label}: {hotline_1.number}
  - {hotline_2.label}: {hotline_2.number}

Lưu ý: Hệ thống tư vấn pháp luật tự động không thể thay thế sự trợ giúp khẩn cấp 
từ cơ quan chức năng hoặc y tế trong tình huống nguy cấp.
================================================================================
```

4. **Future Communicator Role (Note for Later Phases)**:
   In future full-system orchestrations (Phase 16+), when Communicator is implemented, `Communicator` will consume `state.emergency_details` to format an empathetic emergency message. For Phase 14, the harness-level deterministic banner satisfies the PoC requirement completely and safely.

---

## 8. Graph Shape & Conditional Edges

Authoritative Phase 14 Triage Component Graph (`build_phase14_triage_graph`):

```text
closed CaseFile input
  └─ route_triage_entry
       ├─ check_emergency (deterministic regex/keyword detector)
       │    ├─ matched → set escalation="EMERGENCY_DETECTED" → on_escalation → END
       │    └─ no match → run_llm_router
       │         ├─ valid routing → populate state.routing → END
       │         └─ invalid/failed → set escalation="ROUTER_FAILED" → END
```

---

## 9. Fail-Closed & Security Requirements

1. **Anti-Hardcode Scan**: `scan_phase14_gold_literals` checks all Phase 14 source and test files against `poc/gold/phase14_triage_router.yaml` (exact fixture IDs, questions, and sealed 4-gram sentinels).
2. **Prompt-Injection Defense**: The Case File text (`question_of_user`, `narrative_raw`) is wrapped in `<UNTRUSTED_CASE_FILE>` tags in the Router prompt.

---

## 10. Work Packages Checklist

- `[ ]` **WP0**: Author `poc/config/emergency_keywords.yaml` with authentic Vietnamese emergency hotlines.
- `[ ]` **WP1**: Create `poc/src/legal_poc/triage_models.py` (`TriageRoutingEntry`, `EmergencyMatch`, `Phase14CaseState`).
- `[ ]` **WP2**: Create `poc/src/legal_poc/triage_runtime.py` (`detect_emergency`, `OllamaTriageRouter`).
- `[ ]` **WP3**: Build `poc/src/legal_poc/triage_graph_phase14.py` (`build_phase14_triage_graph`).
- `[ ]` **WP4**: Build `poc/src/legal_poc/triage_eval.py` & anti-hardcode literal scanner.
- `[ ]` **WP5**: Author `poc/gold/phase14_triage_router.yaml` and manifest.
- `[ ]` **WP6**: Execute sealed protocol (dev $\to$ negative $\to$ fresh stability $\to$ dev freeze $\to$ one-shot sealed $\to$ replay $\to$ `phase14_run.json`).
