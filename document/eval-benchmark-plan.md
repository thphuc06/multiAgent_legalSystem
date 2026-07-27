# Evaluation & Benchmark Plan
### Định nghĩa "chạy đúng" và cách chứng minh bằng số

> **Vai trò file này:** chốt metric, test set, protocol đo, và spec baseline. Mọi con số target của dự án nằm ở đây và CHỈ ở đây (`requirements.md` và `project-overview.md` trỏ về, không lặp). Người chạy eval theo file này không phải tự quyết định gì thêm ngoài các điểm đánh dấu ⚙️ (cấu hình theo nguồn lực).

---

## 0. Nguyên tắc bất di bất dịch

1. **Eval độc lập với runtime.** Verifier trong pipeline (xem `multiagent-legal-vn-architecture-design.md` §3-⑤) và eval script dùng chung *định nghĩa* các phép kiểm (existence, temporal, entailment) nhưng là **2 code path riêng, 2 model chấm riêng**. Nếu eval chạy lại chính logic verifier thì con số chỉ chứng minh "verifier có chạy" chứ không chứng minh "hệ thống đúng" (circularity). Verifier là một *phần của hệ thống được đo*, không phải người chấm.
2. **Baseline chấm bằng cùng eval script.** NaiveRAG không đi qua verifier của hệ thống — nó được chấm bởi đúng bộ eval độc lập ở trên, cùng điều kiện.
3. **Test set đóng băng trước khi tune.** Toàn bộ test case (bản án, câu hỏi giao thông, subset YuITC) phải chốt và đóng băng TRƯỚC khi bắt đầu chỉnh prompt/tham số hệ thống. Câu nào lỡ dùng để debug thì loại khỏi test set (ghi vào `eval/excluded.md` kèm lý do).
4. **Trung thực về miền đo.** Chỉ claim con số trên miền đã đo: temporal validity chỉ đo được trên các văn bản graph có dữ liệu temporal cấp Điều (blueprint §7 đã khai báo: đầy đủ cho 2 cặp demo). Không suy rộng.
5. **Model adaptation là nhánh thí nghiệm, không phải baseline.** Official v1 phải đo `qwen3:8b` không adapter + GraphRAG/tools trước. Không train LoRA trên test set hoặc thay model gốc rồi gọi kết quả đó là baseline.

---

## 1. Tổng quan — 3 tầng đo + metric phụ

| Tầng | Đo cái gì | Test set | Cách chấm | Trả lời câu hỏi |
|---|---|---|---|---|
| **T1 — Retrieval** | Tìm đúng điều luật chưa | Subset YuITC lọc theo corpus | Tự động 100% | "Lỗi nằm ở retrieval hay reasoning?" |
| **T2 — Grounding** | Trích dẫn có đứng vững không | Output của T3 (chấm từng claim) | Bán tự động (existence/temporal/quote: auto; entailment: judge + human spot-check) | "Câu trả lời có bịa/lệch/hết hạn không?" |
| **T3 — End-to-end** | Kết luận đúng hướng như tòa/bảng phạt không | Bản án TAND (lao động, đất đai) + bảng phạt NĐ 168 (giao thông) | Giao thông: auto; còn lại: citation overlap auto + outcome human 3 mức | "Cả hệ thống có dùng được không?" |
| **Phụ** | Latency, verifier catch rate, số vòng loop, tỷ lệ hỏi clarification | Log của T3 | Tự động từ audit_log | "Kiến trúc có đáng giá không?" |

Tách tầng để **định vị lỗi**: T3 sai mà T1 đúng → lỗi reasoning/aggregation; T1 sai → sửa retrieval trước, đừng đổ cho agent.

---

## 2. Tầng 1 — Retrieval

**Nguồn:** `YuITC/Vietnamese-Legal-Doc-Retrieval-Data` (HuggingFace) — ~119K row, mỗi row `{qid, question, context_list, cid}`: câu hỏi + (các) điều luật liên quan làm gold.

**Protocol:**
1. Lọc các cặp mà **toàn bộ gold article nằm trong corpus curated ~100–150 văn bản** của dự án (match theo tên văn bản + số điều; corpus xem blueprint Bước 0). Cặp có gold ngoài corpus thì loại — nếu giữ, hệ thống bị chấm sai oan vì không thể tìm cái không có trong kho.
2. Từ tập đã lọc, sample ngẫu nhiên (seed cố định, ghi vào repo) **100–200 query**, phân bố đều 3 domain nếu đủ; đóng băng thành `eval/t1_retrieval.jsonl`.
3. Chạy qua **đúng đường retrieval của từng domain specialist** (không phải một pipeline chung — vì luận điểm của dự án là retrieval khác nhau theo domain) và qua baseline.
4. Metric: **Recall@5, Recall@10, MRR** ở đơn vị Điều. Hit = trả về đúng Điều (mọi PhienBan của Điều đó đều tính — T1 không chấm phiên bản, đó là việc của temporal validity ở T2).

**Lưu ý trung thực:** YuITC là câu hỏi kiểu tra cứu ("X là gì, quy định ở đâu"), KHÔNG phải câu chuyện vụ việc — nó đo năng lực retrieval thuần, không đo intake/clarification. Không dùng con số T1 để claim chất lượng tư vấn.

---

## 3. Tầng 2 — Grounding (Legal Grounding Accuracy + Temporal Validity)

Chấm trên output thật của hệ thống khi chạy test set T3. Đơn vị chấm là **claim pháp lý**.

### 3.1 Protocol tách claim (chốt cứng — mẫu số phải ổn định)

Tận dụng khung output cố định của Communicator (Kết luận → Vì sao → Nên làm gì → Giả định → Disclaimer, xem `multiagent-legal-vn-architecture-design.md` §3-⑥):

- **Là claim (vào mẫu số):** mọi câu trong phần **"Kết luận"** và **"Vì sao"**; câu trong **"Nên làm gì"** CHỈ khi nêu thời hiệu, thủ tục bắt buộc, hoặc mức phạt/quyền lợi cụ thể (tức có căn cứ pháp lý kiểm được).
- **Không là claim:** câu trong "Giả định & giới hạn", "Disclaimer", câu hỏi clarification, lời khuyên hành xử không mang nội dung pháp lý ("nên giữ bình tĩnh khi hòa giải").
- Tách câu theo dấu chấm; câu ghép chứa 2 kết luận độc lập thì đếm 2 (người chấm quyết, ghi chú lại). Việc tách do **eval script + người review**, không phải LLM tự đếm — mẫu số phải giống nhau giữa các lần chạy.

### 3.2 Legal Grounding Accuracy (LGA)

Một claim tính **ĐÚNG** khi thỏa **CẢ 3**:

| Tiêu chí | Định nghĩa | Cách chấm |
|---|---|---|
| **C1 — Existence** | Điều/Khoản/Điểm được cite resolve được thành node trong graph | Auto: regex trích citation → lookup Neo4j (script eval riêng, không gọi hook `post_opinion` của runtime) |
| **C2 — Relevance** | Citation đúng vấn đề của claim (hỏi sa thải không được cite điều về nghỉ phép) | Judge model chấm nhị phân, kèm human spot-check (mục 3.5) |
| **C3 — Entailment** | Nội dung claim thực sự được văn bản gốc của node hỗ trợ | Judge model chấm 3 mức {hỗ trợ / một phần / không}; chỉ "hỗ trợ" mới đạt C3 |

Claim không có citation nào nhưng thuộc mẫu số → tự động SAI (đây chính là lỗi "phán không căn cứ").

```
LGA = số claim thỏa cả C1∧C2∧C3 / tổng số claim trong mẫu số
```

Báo cáo kèm **phân rã lỗi theo tiêu chí** (bao nhiêu % fail tại C1/C2/C3) — con số này nói hệ thống hỏng ở đâu, và là bảng so sánh đắt giá nhất với baseline (dự đoán: baseline fail nhiều ở C1-bịa điều luật và C3-post-rationalization).

### 3.3 Temporal Validity (TV)

```
TV = số citation đúng phiên bản có hiệu lực tại as_of_date liên quan /
     tổng số citation nằm trong miền temporal đo được
```

- `as_of_date` lấy từ Case File (`as_of_dates.su_viec` cho fact quá khứ, `as_of_dates.tu_van` cho thủ tục hiện tại — claim thuộc mốc nào do người thiết kế test case gán sẵn trong ground truth).
- **Miền đo:** chỉ các citation trỏ vào văn bản thuộc các cặp có temporal cấp Điều đầy đủ trong graph. Citation ngoài miền → loại khỏi mẫu số và báo cáo con số "tỷ lệ citation ngoài miền temporal" riêng (minh bạch về độ phủ dữ liệu, đúng blueprint §7 điểm 2).
- Chấm auto 100% bằng lookup `hieu_luc_tu`/`hieu_luc_den` trên node PhienBan.

### 3.4 Quote Exactness (metric phụ, tách khỏi LGA)

Mọi đoạn trong ngoặc kép phải string-match nguyên văn text node được cite (chuẩn hóa whitespace, giữ nguyên dấu). Auto 100%. Báo cáo tỷ lệ riêng, KHÔNG trộn vào LGA — trộn vào sẽ làm nhiễu phân tích lỗi (một claim có thể đúng luật nhưng chép sai chính tả).

### 3.5 Judge & human spot-check (chống judge thiên vị)

- ⚙️ **Judge model:** mặc định khuyến nghị **API model lớn khác họ với LLM trong pipeline** (pipeline chạy `qwen3:8b` → judge dùng Claude/GPT qua API; nếu không có budget API, dùng Qwen bản lớn nhất chạy được **và** nâng tỷ lệ human check từ ~20% lên ~50%). Prompt judge cố định, lưu trong repo, temperature 0.
- **Human spot-check:** sample ngẫu nhiên tối thiểu **30 claim** (hoặc 20% tổng claim, lấy số lớn hơn) cho C2+C3, 2 người chấm độc lập nếu team đủ người. Báo cáo **tỷ lệ đồng thuận human–judge**; dưới 80% thì phải sửa prompt judge và chấm lại toàn bộ, không được chỉ sửa các claim bất đồng.

---

## 4. Tầng 3 — End-to-end

### 4.1 Lao động & đất đai — ground truth từ bản án TAND

**Nguồn:** trang công bố bản án của TAND — `congbobanan.toaan.gov.vn` (vận hành từ 7/2017 theo Nghị quyết 03/2017/NQ-HĐTP; bản án công bố đã được mã hóa thông tin cá nhân; có bộ lọc theo loại án lao động/dân sự) + **1–2 án lệ** từ trang án lệ chính thức của TANDTC nếu trúng domain, gắn nhãn "hard case" báo cáo tách riêng. Cho phần án lệ, ưu tiên dùng bản số hóa sẵn `tmquan/anle-toaan-gov-vn` (HuggingFace, cùng tác giả với vbpl-vn — xem blueprint §1 Dataset #6) thay vì copy tay; bản án phổ thông vẫn tra trực tiếp congbobanan.

**Tiêu chí chọn bản án (mỗi domain 3–5 bản):**
- Loại việc khớp scope: lao động (đơn phương chấm dứt HĐLĐ, sa thải, tiền lương/trợ cấp), đất đai (tranh chấp ranh giới, hợp đồng chuyển nhượng viết tay, điều kiện cấp GCN).
- Phần "Nhận định của Tòa án" **viện dẫn điều/khoản tường minh** — đây là ground truth citation; bản án viết chung chung thì loại.
- Sự việc xảy ra trước 2026 và **căn cứ pháp lý của tòa nằm trong corpus curated** (không thì hệ thống bị chấm oan). Ưu tiên ít nhất 1–2 bản có bẫy thời gian (sự việc dưới luật cũ) rơi vào miền temporal đo được.
- Dự trù đọc lọc ~30–50 bản để chọn ra được số cần — tính vào roadmap.

**Protocol chuyển bản án → test case (mỗi bản án 1 file trong `eval/t3_cases/`):**
1. Rút phần trình bày của nguyên đơn/sự việc, **viết lại thành lời kể sơ sài kiểu dân thường** (cố tình bỏ bớt fact quyết định mà bản án có).
2. Ghi kèm **fact sheet**: toàn bộ tình tiết trong bản án, dùng để trả lời clarification.
3. Ghi ground truth: (a) danh sách điều/khoản tòa viện dẫn, (b) kết luận của tòa tóm tắt 2–3 câu, (c) as_of_dates, (d) danh sách **fact rẽ nhánh** — tình tiết mà nếu khác đi thì kết quả pháp lý đổi (suy từ chính lập luận của tòa).

**Cách chạy (interactive):** người chạy eval đóng vai user, trả lời câu hỏi clarification của hệ thống **chỉ bằng thông tin trong fact sheet** (không bịa thêm, không gợi ý); hệ thống hỏi fact ngoài fact sheet thì trả lời "không biết".

**Metric:**

| Metric | Định nghĩa | Chấm |
|---|---|---|
| **Citation overlap** | Precision/Recall giữa tập điều/khoản hệ thống cite (phần Kết luận + Vì sao) và tập tòa viện dẫn | Auto |
| **Outcome agreement** | Kết luận cùng hướng với tòa: {2 = đúng hướng + đúng căn cứ chính; 1 = đúng hướng, căn cứ lệch/thiếu; 0 = sai hướng} | Human, 2 người độc lập khi đủ người, báo cáo đồng thuận |
| **Clarification quality** | Recall trên fact rẽ nhánh: hệ thống hỏi (hoặc user đã kể) được bao nhiêu / tổng fact rẽ nhánh trong ground truth; đếm kèm số câu hỏi thừa (hỏi fact không rẽ nhánh) | Bán tự động (đối chiếu log câu hỏi với danh sách) |

*Lưu ý trung thực khi diễn giải outcome agreement:* tòa quyết dựa trên chứng cứ được thẩm tra tại phiên tòa; hệ thống chỉ có lời kể. Điểm 1 không hẳn là "sai" — báo cáo phân bố {2/1/0}, không gộp thành 1 số duy nhất.

### 4.2 Giao thông — ground truth từ chính bảng phạt

Không dùng bản án (vi phạm giao thông hầu như không ra tòa). Ground truth = `traffic_penalty_table.sqlite` (đã người-review-từng-số theo blueprint Bước 7):

1. Sample **20–30 row** từ bảng phạt, phủ các nhóm hành vi + loại phương tiện khác nhau.
2. Với mỗi row, viết 1–2 câu hỏi **bằng ngôn ngữ đời thường, không dùng tên hành vi chuẩn trong nghị định** ("vượt đèn vàng bị phạt nhiêu", "chạy xe máy nồng độ cồn 0.3 thì sao") — chính là để test bước behavior normalization.
3. Chấm auto: đáp án đúng khi mức phạt chính + hình phạt bổ sung (nếu có) khớp row gold.
4. Metric: **accuracy**; sai phân loại thành {sai do map hành vi, sai do tra bảng, sai do diễn đạt con số}.

Đây là con số sạch nhất toàn bộ eval (auto 100%, ground truth là văn bản pháp luật nguyên gốc) — ưu tiên hoàn thành sớm nhất.

### 4.3 Test case temporal chuyên biệt

Ngoài các bản án có bẫy thời gian ở 4.1, thêm **4–6 case tổng hợp** thiết kế tay bám vào 2 cặp văn bản có temporal đầy đủ (dự kiến: Luật Đất đai 2013↔2024, NĐ 100/2019↔NĐ 168/2024 — chốt theo dữ liệu thực khi build xong graph). Mỗi case có 2 mốc thời gian và đáp án đúng *khác nhau* giữa 2 mốc — đây là phép thử mà single-pipeline theo luật hiện hành **không thể** trả lời đúng cả hai, và là số liệu demo mạnh nhất (khớp Case 3 trong `multiagent-legal-vn-architecture-design.md` §4).

---

## 5. Baseline — NaiveRAG spec cứng (chống strawman)

| Thành phần | Giá trị | Ghi chú |
|---|---|---|
| Corpus | **Cùng** corpus curated ~100–150 văn bản | Không cho baseline corpus nhỏ/bẩn hơn |
| Embedding | **Cùng** halong_embedding 768-dim, không prefix | |
| Chunking | Theo Điều; Điều >~450 token tách theo Khoản | Cùng quy tắc chunking của hệ chính (blueprint Bước 5) |
| Index | Vector index (có thể dùng chính Neo4j, chỉ vector — không traversal, không temporal filter) | |
| Retrieval | Top-k = 5, cosine | |
| LLM | **Cùng** `qwen3:8b` không adapter + temperature với pipeline chính | Pin Ollama digest/quantization/template trong run manifest |
| Prompt | 1 prompt QA chuẩn: "trả lời kèm trích dẫn điều luật", kèm cùng disclaimer | Lưu nguyên văn trong repo |
| Không có | Graph traversal, temporal filter, intake/clarification, aggregator, verifier | Đây là biến độc lập của thí nghiệm |

Baseline chạy **cùng test set T1 và T3** (với T3 interactive: baseline không biết hỏi → nhận đúng lời kể sơ sài ban đầu; đó chính là điểm so sánh của clarification, ghi rõ trong báo cáo). Chấm bằng cùng eval script.

*Mở rộng nếu còn thời gian (không bắt buộc):* baseline thứ hai "NaiveRAG + full facts" (nhét toàn bộ fact sheet vào prompt) để tách bạch đóng góp của clarification khỏi đóng góp của graph/verifier.

### 5.1 Future experiment — promotion gate cho Legal LoRA

Legal LoRA/QLoRA **không thuộc run v1 bắt buộc**. Chỉ mở nhánh này sau khi official baseline hoàn tất và error analysis chỉ ra lỗi lặp lại thuộc suy luận pháp lý/tool-use, không phải lỗi corpus, retrieval hoặc temporal metadata.

- So sánh `qwen3:8b + GraphRAG + tools` với `qwen3-legal-vn:8b + cùng GraphRAG/tools`; adapter là biến độc lập duy nhất.
- Chia train/dev/test theo nhóm văn bản/vụ việc để cùng một họ văn bản không rò sang sealed test; lưu base checkpoint, adapter digest, dataset revision và training config.
- Chấm lại toàn bộ T1–T3, schema/tool-call validity, latency và từng error slice đã kích hoạt thí nghiệm. Không promote nếu chỉ cải thiện bài đã thấy khi train, làm giảm grounding/temporal/tool-call, hoặc không hơn base một cách ổn định qua các lần chạy.
- Nếu đạt gate đã đóng băng trước khi train, deploy bằng alias riêng `qwen3-legal-vn:8b`; luôn giữ `qwen3:8b` để rollback và đối chứng.

---

## 6. Metric phụ (từ audit_log, auto)

- **Latency:** p50/p95 end-to-end và theo từng agent; báo riêng thời gian chờ user trả lời clarification (không tính vào latency hệ thống).
- **Verifier catch rate:** số defect verifier bắt được / tổng vòng chạy, phân theo loại (existence/temporal/entailment/quote) — chứng minh giá trị kiến trúc: verifier bắt được lỗi thật trước khi tới user.
- **Loop stats:** phân bố số vòng verifier (0/1/2), tỷ lệ case chạm trần 2 vòng phải hạ confidence.
- **Clarification stats:** số câu hỏi trung bình/case, phân bố theo batch.

## 7. Độ ổn định

Mỗi test case T3 chạy **N = 3 lần** (⚙️ nâng 5 nếu kịp), cùng cấu hình. Báo cáo mean + min–max cho từng metric. **Không** báo cáo variance giữa các case như thước đo ổn định (case khác nhau khó dễ khác nhau — variance đó vô nghĩa); độ ổn định = độ lệch **giữa các lần chạy của cùng một case**. Case nào 3 lần ra 3 kết luận khác nhau → flag riêng, đây là finding quan trọng (non-determinism ở đâu: retrieval hay LLM).

## 8. Con số target (đề xuất — ⚙️ hiệu chỉnh sau pilot run đầu tiên, KHÔNG sửa sau khi chạy chính thức)

| Metric | Target hệ chính | Kỳ vọng so baseline |
|---|---|---|
| T1 Recall@5 | ≥ 0.80 | ≥ baseline |
| LGA | ≥ 0.85 | hơn baseline ≥ 15 điểm % |
| Temporal Validity (trong miền đo) | ≥ 0.90 | baseline không có cơ chế — báo cáo đối chứng |
| Giao thông accuracy | ≥ 0.90 | hơn baseline rõ rệt |
| Outcome agreement (điểm 2) | ≥ 3/5 case mỗi domain | — |
| Quote exactness | ≥ 0.95 | — |
| Latency p95 (không tính chờ user) | ≤ 60s local `qwen3:8b` không adapter | tham khảo, không phải cam kết |

Nguyên tắc báo cáo: **con số thật > con số đẹp**. Không đạt target thì báo cáo đúng con số kèm phân tích lỗi — với hackathon/paper, phân rã lỗi C1/C2/C3 thuyết phục hơn một con số tròn trịa không kiểm chứng được.

## 9. Thứ tự thực hiện & deliverable

1. Đóng băng test set (T1 sample + chọn bản án + sinh câu giao thông + case temporal) — làm **song song với build graph**, xong trước khi tune hệ thống.
2. Viết eval script (T1 auto → giao thông auto → LGA/TV script → judge prompt) — ưu tiên phần auto trước.
3. Pilot run 2–3 case → hiệu chỉnh target mục 8 → đóng băng.
4. Chạy chính thức: hệ chính N=3 + baseline → tổng hợp.

Deliverable trong repo: `eval/` gồm test sets (jsonl + fact sheets), eval scripts, judge prompts, `results/` (raw + bảng tổng hợp), `excluded.md`. Bảng tổng hợp cuối theo mẫu: hàng = metric, cột = [hệ chính (mean, min–max) | baseline | delta].

## 10. Giới hạn của bộ eval này (khai báo trước)

- Cỡ mẫu T3 nhỏ (3–5 bản án/domain) → kết quả mang tính **chứng minh khái niệm có kiểm soát**, không phải khẳng định thống kê; bù lại bằng ground truth chất lượng cao (bản án thật) và protocol chặt.
- Người đóng vai user khi trả lời clarification là thành viên team (biết hệ thống) → có thể vô thức trả lời "thuận" cho hệ thống; giảm thiểu bằng quy tắc "chỉ trả lời từ fact sheet" ở mục 4.1.
- Judge model có bias riêng → đã chặn bằng human spot-check + ngưỡng đồng thuận 80%.
- Outcome agreement so với tòa không phải chân lý tuyệt đối (án có thể bị sửa ở cấp cao hơn) → chọn bản án đã có hiệu lực pháp luật, và diễn giải như mục 4.1.
