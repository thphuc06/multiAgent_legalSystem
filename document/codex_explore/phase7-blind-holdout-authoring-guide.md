# Hướng dẫn tạo private holdout Phase 7

Tài liệu này dành cho evaluator và nhóm pháp lý độc lập. Nó chỉ mô tả schema;
không chứa query, qrel hoặc đáp án private. Toàn bộ thư mục holdout phải nằm
ngoài repository và không được đồng bộ vào shared workspace.

## Vai trò và thứ tự khóa

Bốn nhóm ID phải rời nhau: development role, topic author, legal assessor và
adjudicator. Development role không được nhận câu hỏi hoặc qrels trước khi
evaluator công bố quyết định cuối.

Workflow dùng hai lần seal để tránh vòng lặp giữa retrieval pool và qrels:

1. Topic authors hoàn tất `queries.jsonl`; evaluator tạo
   `package_metadata.json`.
2. Harness validate và seal hai file này thành `query_manifest.json`. Sau bước
   này không được sửa câu hỏi.
3. Harness encode cache rồi tạo `assessment_pool.jsonl` từ top-20 của sáu hệ
   thống. Pool đã deduplicate, randomize và bỏ rank, score, system identity.
4. Hai assessor chấm độc lập pool và tìm luật thủ công; adjudicator giải quyết
   bất đồng để tạo `qrels.jsonl`.
5. Harness validate và seal qrels cùng pool thành `private_manifest.json`.
6. Evaluator chạy ba repetition nội bộ, sau đó gọi score đúng một lần.

## `queries.jsonl`

Mỗi dòng là một JSON object:

```json
{
  "query_key": "<64 lowercase hex>",
  "domain": "dat_dai|giao_thong|lao_dong",
  "text": "<câu hỏi tự nhiên>",
  "as_of_date": "2025-01-01",
  "stream": "naturalistic_core|diagnostic_challenge",
  "source_type": "deidentified_consultation|neutral_fact_sheet",
  "diagnostic_cell": null,
  "topic_author_id": "author-a",
  "scenario_leakage_reviewed": true
}
```

`as_of_date` có thể là `null`. `diagnostic_cell` phải là `null` với naturalistic
query; với diagnostic query, dùng đúng một trong sáu cell ghi trong protocol.
`query_key` nên là SHA-256 của một random 128-bit identifier có namespace của
evaluator, không hash trực tiếp câu hỏi. Không đặt expected ID, grade hoặc đáp án
trong file này.

## `package_metadata.json`

```json
{
  "schema_version": "1.0",
  "development_role_id": "development-frozen-bundle",
  "topic_author_ids": ["author-a", "author-b"],
  "assessor_ids": ["assessor-a", "assessor-b"],
  "adjudicator_id": "adjudicator-a",
  "development_role_blind_certified": true,
  "sampling_seed_commit_sha256": "<64 lowercase hex>",
  "protocol_design_sha256": "<protocol_sha256 from frozen bundle manifest>"
}
```

Seed commitment phải được tạo trước sampling; seed thật được evaluator giữ
private cho đến sau final decision.

## `assessment_pool.jsonl`

File này do action `prepare-assessment-pool` sinh tự động. Không sửa file hoặc
manifest của nó. Assessor nhận query text và các provision theo `query_key`,
nhưng không nhận rank, score hoặc retriever đã đề cử provision. Pool không thay
thế manual authoritative search.

## `qrels.jsonl`

Mỗi judgment là một dòng, key bởi `(query_key, version_id)`. Mọi item trong
assessment pool phải có judgment; assessor có thể bổ sung provision tìm được
ngoài pool.

```json
{
  "query_key": "<query key>",
  "relevance_grade": 3,
  "owner_id": "<exact owner ID>",
  "dieu_id": "<exact Điều ID>",
  "version_id": "<exact version ID>",
  "source_doc_name": "<exact retrieval metadata value>",
  "annotator_ids": ["assessor-a", "assessor-b"],
  "adjudication_status": "agreed|adjudicated",
  "adjudicator_id": "adjudicator-a",
  "minimal_evidence_quote": "<minimal governing/supporting span>",
  "evidence_start_or_sha256": 0,
  "effective_date_rationale": "<vì sao version này hợp lệ tại as_of_date>"
}
```

Grade 1–3 bắt buộc có evidence và temporal rationale. Grade 0 vẫn cần exact
metadata, hai assessor và trạng thái resolved, nhưng evidence/rationale có thể
bỏ. `adjudicator_id` bắt buộc khi status là `adjudicated`. Grade 3 là primary
governing authority; mỗi query cần ít nhất một grade 3.

## Lệnh evaluator

Chạy bằng environment Phase 7 đã pin:

```powershell
& '.\.venv-phase7\Scripts\python.exe' poc\scripts\blind_retrieval_evaluator.py --action verify-bundle
& '.\.venv-phase7\Scripts\python.exe' poc\scripts\blind_retrieval_evaluator.py --action validate-queries --private-dir D:\private_phase7_holdout
& '.\.venv-phase7\Scripts\python.exe' poc\scripts\blind_retrieval_evaluator.py --action seal-queries --private-dir D:\private_phase7_holdout
& '.\.venv-phase7\Scripts\python.exe' poc\scripts\blind_retrieval_evaluator.py --action prepare-private-cache --private-dir D:\private_phase7_holdout --device cuda
& '.\.venv-phase7\Scripts\python.exe' poc\scripts\blind_retrieval_evaluator.py --action prepare-assessment-pool --private-dir D:\private_phase7_holdout --device cuda
& '.\.venv-phase7\Scripts\python.exe' poc\scripts\blind_retrieval_evaluator.py --action validate-private --private-dir D:\private_phase7_holdout
& '.\.venv-phase7\Scripts\python.exe' poc\scripts\blind_retrieval_evaluator.py --action seal-private --private-dir D:\private_phase7_holdout
& '.\.venv-phase7\Scripts\python.exe' poc\scripts\blind_retrieval_evaluator.py --action run-private --private-dir D:\private_phase7_holdout --device cuda
& '.\.venv-phase7\Scripts\python.exe' poc\scripts\blind_retrieval_evaluator.py --action score-private --private-dir D:\private_phase7_holdout
```

`score-private` tạo final decision và từ chối lần gọi thứ hai. Sau đó holdout đã
exposed; không dùng nó để đánh giá một candidate đã sửa.
