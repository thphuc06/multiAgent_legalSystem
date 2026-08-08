# Blind legal-retrieval evaluation — Round 19

## Kết quả

Round 19 không tạo hoặc chạy thêm retrieval candidate. Kết quả là một protocol
đánh giá mù đã preregister cho cơ chế triple-consensus bị đóng băng ở Round 18.
Trạng thái: `METHOD_READY_AWAITING_INDEPENDENT_HOLDOUT`.

Không thể để chính phiên Codex này vừa viết câu hỏi/qrels vừa công bố kết quả
“blind”: phiên đã biết 77 dev, 19 exposed test và hành vi của candidate. Holdout
phải được một nhóm/phiên độc lập tạo và giữ ngoài shared workspace, rồi chạy
frozen bundle đúng một lần.

## Research internet

- [LegalBench-RAG](https://arxiv.org/abs/2408.10343) dùng minimal evidence span,
  source path và vị trí chính xác thay vì chỉ một document ID.
- [STARD](https://aclanthology.org/2024.findings-emnlp.625/) dùng query tư vấn
  thật từ người không chuyên, với quy trình recall → phân rã legal facts → lọc
  tập điều luật nhỏ nhất nhưng đầy đủ; mỗi query có hai annotator.
- [COLIEE](https://sites.ualberta.ca/~rabelo/COLIEE2023/) giấu test label và
  cấm sửa đáng kể hệ thống sau khi đã nhìn test query; mọi điều luật độc lập hoặc
  kết hợp cần thiết đều là relevant.
- [TREC](https://trec.nist.gov/howto.html) đóng băng corpus, protocol, topic,
  qrels và run. [NIST](https://www.nist.gov/publications/bias-and-limits-pooling-large-collections)
  cảnh báo pool nông/đồng nhất có thể thiên vị lexical title-word matches.
- [BEIR](https://arxiv.org/abs/2104.08663) cho thấy cần báo cáo đa domain và cả
  trade-off latency; [reusable holdout](https://pubmed.ncbi.nlm.nih.gov/26250683/)
  giải thích rủi ro reuse feedback thích nghi.
- Exact top-1 dùng paired discordant outcomes theo
  [McNemar](https://doi.org/10.1007/BF02295996); MRR/nDCG dùng paired
  randomization theo nghiên cứu IR của
  [Smucker–Allan–Carterette](https://doi.org/10.1145/1321440.1321528).

## Inventory read-only

| Thuộc tính | Số lượng |
|---|---:|
| Retrieval rows | 11.400 |
| Source documents | 118 |
| Unique Điều IDs | 3.022 |
| Unique owner IDs | 11.398 |
| Điều có title | 2.433 / 2.980 (81,64%) |
| Duplicate-title groups | 219 |
| Verified / unverified temporal rows | 8.428 / 2.971 |
| Owner có nhiều version cùng ID | 2 |

Corpus đủ rộng cho target mới và có đủ title/missing-title/duplicate-title để
kiểm tra cả positive lẫn fallback. Temporal same-owner multi-version lại rất
thưa, nên phải là diagnostic cell khai báo riêng, không giả vờ là random sample
lớn. Toàn bộ 96 rankable gold hiện tại (77 dev + 19 test) được coi là non-blind.

## Holdout đã preregister

Tổng 120 query, 40/domain:

- 72 naturalistic core, 24/domain; ít nhất 36 câu lấy từ tư vấn độc lập đã ẩn
  danh, phần còn lại do người không chuyên viết từ neutral fact sheet và không
  thấy wording điều luật.
- 48 diagnostic, 16/domain: bốn repeated-phrase/title-governs positive, bốn
  body-governs negative control, hai numeric Khoản, hai date/version, hai
  missing/duplicate-title và hai generic-scope control.

Tất cả primary owner/version phải chưa xuất hiện trong 96 gold cũ; ít nhất 50%
target document mỗi domain cũng phải mới. Reject exact duplicate, shared span
tám token và scenario-level paraphrase của câu cũ.

Hai legal assessor tạo qrels độc lập, người thứ ba adjudicate. Pool top-20 phải
ẩn rank/score/run identity và chứa ít nhất BM25, dense, global RRF, Round 16,
Round 18 và graph/hierarchy; assessor vẫn phải manual legal search ngoài pool.
Qrels có grade 3 governing, grade 2 jointly necessary/supporting, grade 1
context và grade 0 nonrelevant, kèm minimal quote và effective-date rationale.

## Acceptance

Candidate chỉ pass nếu đồng thời:

1. Toàn bộ hash/role separation/annotation integrity hợp lệ.
2. Zero parent-correct → candidate-wrong exact owner/version top-1.
3. Zero temporal regression và unordered Điều@5 không đổi.
4. Có ít nhất sáu candidate-only exact win, gồm ít nhất một naturalistic win,
   exact two-sided McNemar `p <= 0,05`; zero loss + sáu win cho `p=0,03125`.
5. Mean MRR tăng với paired-randomization `p <= 0,05`; Recall@5 không giảm.
6. Ba output hash giống hệt; p95 vẫn trong Phase-6 gate và `<=1,10x` global RRF.

Không đủ benefit là `INCONCLUSIVE`, không phải pass. Mất safety là fail. Sau khi
evaluator công bố kết quả, holdout này trở thành exposed; candidate sửa đổi phải
có holdout mới.

## Artifact và điểm dừng

Machine-readable protocol nằm tại
`build/poc/experiments/hybrid_retrieval_research_round19/`, gồm input lineage,
corpus strata, sources, preregistered design, operational protocol và hash
manifest. Design hash:
`04155c6cbd236f036521f509be6af23670dbc0faac89222158d731e844c157b0`.

Không sửa runtime, config, gold, fixture hay sealed artifact; không chạy
retrieval candidate và không gọi `--action sealed`. Bước tiếp theo đúng là giao
protocol cho evaluator/nhóm pháp lý độc lập tạo holdout, chưa implement.

Durable integration artifacts added after the research stop:
[proposal](phase7-retrieval-blind-validation-proposal.md) and
[protocol JSON](phase7-retrieval-blind-validation-protocol.json). These public
files contain no private holdout query or qrel.

The evaluator handoff is now executable through
`poc/scripts/blind_retrieval_evaluator.py` and the
[private-package authoring guide](phase7-blind-holdout-authoring-guide.md).
The protocol uses two irreversible seals: questions are frozen before the
system-hidden assessment pool is generated, and qrels are frozen after legal
assessment but before the three final ranking repetitions. This removes the
pool/qrel circular dependency while keeping retrieval actions unable to read
labels. No private holdout was created or scored in this session.

Frozen evaluator bundle ID:
`38e036964e8070d3ce28d9d0cdd63ea9da190005323d8550d1d4dc3080ec4b14`.
