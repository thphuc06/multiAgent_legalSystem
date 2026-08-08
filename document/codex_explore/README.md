# Codex Explore

Kho lưu trữ bền vững cho các vòng nghiên cứu độc lập do Codex thực hiện trên hệ thống Legal Multi-Agent GraphRAG.

## Trạng thái hiện tại

- Phạm vi đã hoàn tất: nghiên cứu cơ chế và phương pháp đánh giá BM25 mis-citation, Round 1–21.
- Round 16 có dev winner đạt mọi quality/latency gate và determinism pass, nhưng one-way test bị reject.
- Test retrieval 19 query đã được chấm đúng một lần và hiện là exposed regression set, không còn là blind test.
- Frozen retrieval modules, gold fixture và sealed artifacts chưa bị thay đổi.
  Phase 15.1 có một runtime Round-18 experimental tách biệt, opt-in; baseline R2
  vẫn mặc định và chưa có quyền promotion.
- Dev winner đạt 71/77 exact, 77/77 Điều@5, zero regression và p95 1,0455x control; full test chỉ đạt 83/96 exact, 92/96 Điều@5 và có 2 dated failure.
- Round 18 triple title/body consensus là safe no-op trên dev nhưng sửa chính xác exposed labor mis-citation, nâng exposed exact 12→13/19; full regression vẫn fail vì 4 recall miss và 2 dated failure cũ.
- Round 19 đã preregister protocol holdout mù 120 query, qrels phân cấp, role separation và paired statistics; frozen evaluator dùng query-seal → hidden pool → qrel-seal đã self-test, nhưng chưa tạo/chạy holdout thật.
- Round 20 đã khóa một fallback synthetic 120 query và pool 4.397 item. Annotation tự động dừng trung thực ở `INCONCLUSIVE_ANNOTATION_EXECUTION_FAILURE`; chưa có qrel seal hoặc score.
- Round 21 preregister transport short-key/grade-map mới với đúng `deepseek-v4-flash`. Smoke 42 candidate giả pass; assessor A ghi 44/120 row rồi một request cạn ba attempt vì schema validation. Kết luận `ANNOTATION_EXECUTION_FAILURE`; không assessor B, adjudication, qrels, final run hay score.
- Phase 15.2a chẩn đoán redacted một lần/profile: baseline và Round 18 đều lấy 5 hit nhưng bị 18/22 `TEMPORAL_AMBIGUITY`, nên packet không tạo candidate và specialist chưa hề gọi relevance/conclude. Remediation dừng ở `PROTOCOL_CHANGE_REQUIRED` để audit temporal seed/support owner trước khi đổi data hoặc safety gate.
- Strict Round-19 evaluator bundle: `38e036964e8070d3ce28d9d0cdd63ea9da190005323d8550d1d4dc3080ec4b14`; synthetic Round-20 bundle: `34d72c481a34e2afe6ab266c2a6d07b5fae79dfacc4a30ebd72e3ec0401a80b4`.
- Dừng tuning retrieval để tránh overfit. Bước kế tiếp là legal assessors chấm frozen synthetic pool, hoặc một nhóm độc lập tạo strict holdout thật, trước mọi implementation decision.

## Báo cáo từng vòng

| Vòng | Nhóm phương pháp | Báo cáo |
|---:|---|---|
| 1 | Dense/global RRF, document-slot, near-tie | [round-01.md](round-01.md) |
| 2 | Citation routing, BGE-M3 sparse | [round-02.md](round-02.md) |
| 3 | Hard document-first routing | [round-03.md](round-03.md) |
| 4 | Contextualized provision index | [round-04.md](round-04.md) |
| 5 | Cross-encoder reranking | [round-05.md](round-05.md) |
| 6 | Conditional cross-encoder | [round-06.md](round-06.md) |
| 7 | Điều-first hierarchical retrieval | [round-07.md](round-07.md) |
| 8 | Zero-shot query rewrite | [round-08.md](round-08.md) |
| 9 | Typed authority identity, numeric normalization | [round-09.md](round-09.md) |
| 10 | Authority/status/hierarchy arbitration | [round-10.md](round-10.md) |
| 11 | Authority + BGE-M3 ColBERT tail | [round-11.md](round-11.md) |
| 12 | Authority + document-slot RRF tail | [round-12.md](round-12.md) |
| 13 | Authority + pure-BM25 document-slot tail | [round-13.md](round-13.md) |
| 14 | Authority + GPU ColBERT + numeric slots | [round-14.md](round-14.md) |
| 15 | Điều-diversified candidate generation + GPU ColBERT | [round-15.md](round-15.md) |
| 16 | Exact MaxSim single-transfer optimization + one-way test | [round-16.md](round-16.md) |
| 17 | Hierarchical Điều→owner expansion and evidence guard | [round-17.md](round-17.md) |
| 18 | Field-aware title/body/lexical consensus | [round-18.md](round-18.md) |
| 19 | Blind legal-IR evaluation methodology | [round-19.md](round-19.md) |
| 20 | Synthetic frozen POC holdout execution | [round-20.md](round-20.md) |
| 21 | DeepSeek V4 Flash short-key qrel pilot | [round-21.md](round-21.md) |

Xem [research-journal.md](research-journal.md) để đọc ledger và kết luận xuyên suốt.

Round 21 đã dừng theo frozen retry policy. Chi tiết đầy đủ ở
[round-21.md](round-21.md).

Proposal vận hành hiện hành:
[Phase-7 retrieval blind validation](phase7-retrieval-blind-validation-proposal.md)
và [protocol JSON](phase7-retrieval-blind-validation-protocol.json). Nhóm độc
lập dùng [authoring guide](phase7-blind-holdout-authoring-guide.md) để tạo
private package ngoài repo.

## Quy ước đồng bộ

Các file trong thư mục này là snapshot có thể commit để đọc chung. Machine-readable traces, vector cache và benchmark outputs đầy đủ vẫn nằm dưới `build/poc/experiments/` và bị Git ignore. Khi có vòng nghiên cứu mới, report của vòng đó và journal phải được đồng bộ lại vào đây sau khi kết thúc.
