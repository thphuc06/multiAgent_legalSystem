# DeepSeek V4 Flash qrel pilot — Round 21

## Kết luận

Trạng thái: `ANNOTATION_EXECUTION_FAILURE`.

Round 21 đã preregister và kiểm thử thành công một transport grade-map dùng
DeepSeek V4 Flash, nhưng không hoàn tất annotation. Assessor A ghi 44/120 row
hợp lệ; request tiếp theo trả HTTP 200 nhưng thất bại semantic schema validation
trong cả ba attempt giống hệt đã khóa. Retry budget cho request hash đó đã cạn,
nên execution dừng fail-closed. Assessor B, adjudication, qrel build, read-only
qrel validation, private seal, ba final repetitions và one-time score đều không
chạy.

Đây không phải retrieval PASS/FAIL và không phải expert-human blind validation.
Round 18 vẫn không đủ điều kiện implement hoặc reseal.

## Preregistration và backend

Contract công khai:
[round-21-deepseek-qrel-contract.md](round-21-deepseek-qrel-contract.md).
Runner mới là `poc/scripts/annotate_synthetic_qrels_round21.py`; runner Round 20
và mọi artifact v1–v5 được giữ nguyên.

- Scientific label: `API_ASSISTED_SYNTHETIC_PILOT`.
- Model/endpoint: đúng `deepseek-v4-flash` tại
  `https://api.deepseek.com/v1/chat/completions`.
- Mọi request đặt thinking disabled, JSON object mode, temperature 0; không có
  Qwen/Ollama fallback và không dùng cache repo.
- Official DeepSeek docs xác nhận model identifier, JSON output và thinking
  switch: [Models & Pricing](https://api-docs.deepseek.com/quick_start/pricing),
  [Lists Models](https://api-docs.deepseek.com/api/list-models),
  [Create Chat Completion](https://api-docs.deepseek.com/api/create-chat-completion).
- Manifest ghi rõ DeepSeek không cung cấp pinnable model digest/request seed và
  không claim deterministic hay official sealed reproducibility.

Transport khóa short key `c001..cNNN`, shuffle riêng từng role, positive-only
grade-map, omitted=0 và cấm model sinh/copy raw 64-hex ID. Adjudicator contract
khóa grade-map có minimal evidence quote, temporal rationale và reason. Tổng
retry là ba identical attempt cho mỗi request hash xuyên resume; timeout 180
giây; assessor/adjudicator output ceiling lần lượt 2.048/4.096 token.

## Verification trước private pool

Frozen synthetic evaluator được verify trong đúng `.venv-embed-latest`:

- bundle ID:
  `34d72c481a34e2afe6ab266c2a6d07b5fae79dfacc4a30ebd72e3ec0401a80b4`;
- query SHA-256:
  `91401f45e35619692ad85ad13b9d9e2b7cedb1850ccef12dda4c5f0ba83c2a9e`;
- assessment-pool SHA-256:
  `9672af7e243ad638f0eaf96a7bf0e6674d817fdca426ca695c1064ab26386099`.

15 targeted unit tests pass, gồm deterministic/per-role short mapping,
positive-only grade-map, omitted=0, invalid key/grade, missing fields, raw-ID
rejection, evidence membership và resume row integrity. Ruff check pass.

Full `tests/poc` regression also ran and exposed six unrelated existing-state
failures: four Phase-12/13 checks report upstream frozen `pyproject` drift; one
Phase-5 literal guard sees the already-present pinned revision literal in the
untracked Round-20 evaluator script; and the existing Neo4j `total` expansion
budget fixture does not raise. The Round-21 changes do not edit `pyproject`,
the Round-20 evaluator, `embedding.py`, `neo4j_phase.py` or their config/gold.
These failures are reported rather than repaired because they are outside this
annotation-only scope.

Live smoke dùng 42 candidate “vật mẫu” hoàn toàn giả, không chứa pháp luật,
query/gold hay retrieval output. DeepSeek trả grade-map hợp lệ ngay attempt đầu,
đúng `c017=3`, trong 1,6598 giây. Smoke ID:
`58e1fa7276759158facf6ffed958f22a101b2431ea4a914d825b328c30dc0545`.
Smoke chỉ xác nhận transport, không đánh giá retrieval quality.

Sau smoke, freeze manifest được tạo trước real labeling:

- annotation freeze ID:
  `23471b1da871ddd80fc843f5eb9bd1efa45f71e3a65f30619f94120b0f5a0ecd`;
- manifest SHA-256:
  `3659e0486d4b0f8b695a74483819612ed868236278ed506e881cdc206c226ea1`;
- script SHA-256:
  `b0f308c28ee55521209ad4f2d60a499d36638e7d0059e33019fe39c3ccfe8006`;
- contract SHA-256:
  `1f0dbd26e1a5da904f11c13a4f6992ed3164b835a4d04978d84a49c2a67782a4`.

## Execution audit

Assessor A output có 44 row hợp lệ, SHA-256
`69e6c7757fa422bb62c6ea3609c2015a24d0fbbc09ea958bde284ac8c769adb1`.
Không đọc nội dung query hoặc label để nghiên cứu/tune retrieval.

Failure ledger có bốn `schema_validation_failure`. Một failure trước đó thuộc
một request đã thành công ở attempt sau. Ba entry cuối thuộc cùng request hash
`d714e354c1ff35031f28cd0121071f90e77305b033c3c34e252d5e23ef080128`,
attempt 1–3, đều HTTP 200 và có ba response-content hash khác nhau. Invalid raw
response text không được lưu theo contract, nên không suy đoán lỗi semantic cụ
thể. Ledger SHA-256:
`e0314680b06b0964c4b027cc15d71ed4e4cfed1f493cecbd39b7361d2a37fe16`.

Freeze verification sau failure vẫn pass và khớp script/contract/query/pool
hash. Không sửa protocol sau row đầu, không gọi thêm API sau khi request cạn
budget và không tạo assessor-completion manifest giả.

## Artifacts và quyết định

Machine-readable artifacts ở ngoài repo tại
`C:\HCMUS\Legal\phase7_synthetic_holdout_round20`:

- `round21_deepseek_transport_smoke.json`;
- `round21_deepseek_annotation_manifest.json`;
- `round21_deepseek_assessor_a.jsonl` (44 row, incomplete);
- `round21_deepseek_failure_ledger.jsonl`.

Không tồn tại Round-21 assessor B, adjudication hay qrel artifact. Round-20
`synthetic_assessor_a.jsonl` một row vẫn nguyên trạng và không được dùng.

DeepSeek giải quyết được lỗi duplicate-ID/truncated-JSON của Round 20 trên 44
request đầu, nhưng execution vẫn không đủ ổn định để hoàn thành qrels dưới
validator đã preregister. Vì cả query lẫn qrels dự kiến đều synthetic/API-assisted,
ngay cả một lần chạy thành công cũng chỉ có thể là POC signal. Bước hợp lệ tiếp
theo vẫn là fixed-tool human legal assessment của frozen pool, hoặc một protocol
automation mới được phê duyệt trước; không được sửa Round 21 rồi resume.

Runtime retrieval, config, gold, corpus, embeddings và sealed state/report không
đổi; không gọi bất kỳ `--action sealed` nào.
