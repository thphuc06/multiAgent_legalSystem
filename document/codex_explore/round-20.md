# Synthetic frozen POC holdout — Round 20

## Kết luận

Trạng thái: `INCONCLUSIVE_ANNOTATION_EXECUTION_FAILURE`.

Round 20 đã tạo và khóa thành công 120 câu hỏi synthetic độc lập, chạy đúng một
lần sáu retriever để tạo assessment pool ẩn danh, nhưng không hoàn tất qrels.
Qwen3 8B không duy trì được structured output ổn định trên pool 26–42 candidate:
sau các amendment kỹ thuật không dựa trên relevance, execution v5 ghi được một
assessment row rồi thất bại lặp lại ở query kế tiếp. Từ thời điểm có row đầu
tiên, protocol không còn được sửa. Không adjudicate, không seal qrels, không
chạy ba final repetition và không score.

Đây không phải `PASS` hay `FAIL` của Round 18. Không có bằng chứng mới để tích
hợp retrieval và cũng không có retrieval regression đã được chấm.

## Holdout đã khóa

- Nhãn khoa học: `SYNTHETIC_FROZEN_POC_HOLDOUT`; không tuyên bố là câu hỏi tư
  vấn thật hoặc expert-human ground truth.
- Ba topic author cô lập tạo 192 candidate ngoài repository, 64/domain. Mỗi
  domain có 36 naturalistic và đủ sáu diagnostic cell theo quota.
- Selection seed `2026080820` chọn 120 query: 40 đất đai, 40 giao thông, 40 lao
  động; 72 naturalistic và 48 diagnostic.
- Leakage validation: 0 exact duplicate và 0 shared span tám token với exposed
  gold. Không candidate nào bị reject bởi ngưỡng semantic đã preregister.
- `queries.jsonl` SHA-256:
  `91401f45e35619692ad85ad13b9d9e2b7cedb1850ccef12dda4c5f0ba83c2a9e`.
- Query package ID:
  `7706bdc94f3e0ba22ecc576212af6a8996f0d06a458ef23aaca0771d86bcc631`.
- Frozen synthetic evaluator bundle:
  `34d72c481a34e2afe6ab266c2a6d07b5fae79dfacc4a30ebd72e3ec0401a80b4`.

Private package được giữ ngoài repo tại
`C:\HCMUS\Legal\phase7_synthetic_holdout_round20`. Query text không được đồng
bộ vào `document/codex_explore`.

## Assessment pool

Pool được sinh sau query seal từ đúng sáu hệ thống preregistered: BM25, dense
BGE-M3, global RRF, Round 10 hierarchy, Round 16 parent và Round 18 candidate.
Đây là candidate-generation run, chưa phải final scored run.

| Thuộc tính | Giá trị |
|---|---:|
| Queries | 120 |
| Pooled judgments cần chấm | 4.397 |
| Candidate/query | 26–42 |
| Pool depth/system | 20 |
| Pool SHA-256 | `9672af7e…86099` |
| Assessment pool ID | `7be9c395…da4f` |

Rank, score và system identity đều bị loại khỏi assessor view. Không retrieval
output nào được dùng để thay đổi query, selection threshold hoặc Round 18.

## Audit annotation failure

Các amendment chỉ xử lý timeout/structured-output và đều được freeze trước khi
chạy. V1–v4 không ghi được assessor row nào:

| Execution | Freeze ID | Kết quả trước khi có nhãn |
|---|---|---|
| v1 | `62b2cabf…ea1` | Request đầu timeout 300 giây |
| v2 | `5bc43b08…62b` | Ba JSON bị cắt ở output ceiling |
| v3 | `8bb95a32…acb0` | Ba JSON bị cắt ở 512 token |
| v4 | `9eb74511…a3ba` | JSON parse được nhưng candidate ID không hợp lệ |
| v5 | `69319d39…e19a` | Query 1 ghi hợp lệ; query 2 thất bại và retry vẫn bị cắt |

V5 thêm request-local enum cho đúng candidate IDs và đã qua 4 unit tests. Sau
khi một row được ghi, không được tăng token, đổi seed, hợp nhất duplicate hay
đổi response representation. `synthetic_assessor_a.jsonl` được giữ nguyên một
row như audit artifact; không đọc nội dung row để nghiên cứu retrieval.

## Quyết định và bước kế tiếp hợp lệ

Round 18 vẫn ở trạng thái `AWAITING_VALID_BLIND_EVIDENCE`; chưa implement.
Muốn đáp ứng đúng protocol Round 19, bước tốt nhất là đưa frozen query/pool cho
hai chuyên gia pháp lý và một adjudicator thật qua công cụ annotation cố định.

Nếu tiếp tục automation cho POC, phải mở một round mới được preregister trước,
dùng assessor identities/output files mới và coi toàn bộ v5 là failed pilot.
Response transport nên dùng deterministic short candidate keys và một grade-map
object để tính duy nhất của JSON key loại bỏ duplicate-by-construction. Round
mới không được đổi query, pool, Round 18 hay acceptance gates dựa trên pilot.

Không sửa runtime, embedding/chunking, config, gold fixture hoặc sealed
state/report; không gọi `--action sealed`.

Prompt bàn giao cho session kế tiếp: Round 21 DeepSeek qrel pilot.
