# Retrieval & Aggregation Rule Engine Spec
### Self-grading · Rule engine xử xung đột · Debate protocol · Defect note taxonomy

> **Vai trò file này:** formal hóa phần logic nghiệp vụ pháp lý thành rule/pseudocode chạy được — "bộ não luật" của hệ thống, tách khỏi "bộ xương kỹ thuật" ở `agent-orchestration-spec.md` (doc đó trỏ vào đây tại mục 4.3, 4.7, 4.8). Viết độc lập framework để tái dụng làm Method section nếu viết paper. Mọi ngưỡng số trong file này nằm ở `config/rules.yaml` và được tune sau pilot run của `eval-benchmark-plan.md` — file này ghi giá trị khởi điểm.
>
> **Ranh giới model:** các luật meta, temporal filter, citation checks và nhánh xung đột dưới đây là invariant ngoài LLM. Baseline v1 dùng `qwen3:8b` không adapter; Legal LoRA tương lai cũng không được thay thế hoặc tự sửa các rule deterministic này.
>
> **Ranh giới Phase 7.5:** isolated `retrieval_evidence` chỉ thực hiện acquisition
> grading (`EVIDENCE_READY`, `INSUFFICIENT_EVIDENCE`, `WRONG_LEGAL_UNIT`,
> `OUT_OF_SCOPE`) và bounded rewrite theo plan Phase 7.5. Nó không chạy
> specialist self-grading đầy đủ dưới đây, không kết luận `THIEU_FACT`, không
> APPLY và không tạo confidence/LegalOpinion. Sau này specialist mới dùng
> EvidencePacket để chạy toàn bộ §1.
>
> **Căn cứ pháp lý của rule engine (đã kiểm chứng 07/2026):** các luật meta dưới đây không phải do ta nghĩ ra — chúng được codify trong pháp luật thực định, và rule engine phải trung thành với đúng phạm vi codify đó:

| Nguyên tắc | Căn cứ | Ghi chú quan trọng |
|---|---|---|
| Áp dụng văn bản có hiệu lực **tại thời điểm hành vi/sự kiện** | Điều 58 K1–K2 **Luật Ban hành VBQPPL 64/2025/QH15** (hiệu lực 01/4/2025, thay Luật 2015 — điều tương ứng cũ là Đ156) | Đây là căn cứ pháp lý trực tiếp của thiết kế bitemporal — dùng cho paper |
| Khác nhau cùng vấn đề → văn bản **hiệu lực pháp lý cao hơn** | Điều 58 K3 Luật 64/2025 | Thứ bậc theo Điều 4 Luật 64/2025, **đã sửa đổi bởi Luật 87/2025/QH15 (hiệu lực 01/7/2025)** — xem §2.1 |
| Cùng cơ quan ban hành → văn bản **ban hành sau** | Điều 58 K4 Luật 64/2025 | Chỉ áp dụng khi CÙNG cơ quan |
| Hồi tố có lợi (lex mitior) | **KHÔNG còn trong luật chung** — Luật 2025 đã bỏ quy tắc "văn bản mới nhẹ hơn thì áp dụng văn bản mới" (Đ156 K4 Luật 2015 cũ). Chỉ còn ở luật chuyên ngành: hình sự = Điều 7 K3 BLHS 2015 (sđ 2017); xử phạt hành chính = Điều 7 NĐ 118/2021/NĐ-CP (**đã sửa đổi bởi NĐ 68/2025/NĐ-CP — dùng bản hợp nhất**) | Rule engine xử theo cờ domain, KHÔNG áp mặc định. Khi build domain giao thông phải đối chiếu nguyên văn Đ7 **bản hợp nhất sau NĐ 68/2025**; lưu ý Đ7 K1 vẫn dẫn chiếu "Điều 156" Luật 2015 đã hết hiệu lực (nay là Đ58 Luật 64/2025, không còn khoản lex mitior chung) — chuỗi căn cứ đang vênh, khai báo tường minh trong config |
| Lex specialis (luật riêng thắng luật chung) | **KHÔNG phải nguyên tắc chung được codify trong Đ58.** Chỉ tồn tại trong luật cụ thể (vd Điều 4 BLDS 2015 về quan hệ BLDS ↔ luật chuyên ngành) | ⚠️ Sửa so với multiagent doc §3-④ (xếp lex specialis ngang hàng 2 nguyên tắc kia là chưa chuẩn — supersede, ghi vào CLAUDE.md). Chỉ chạy khi cặp chung–riêng có trong config kèm citation |

---

## 1. Self-grading (vòng CRAG nội bộ của specialist)

Chạy sau bước RULE (retrieve), trước APPLY, trong vòng IRAC của mỗi specialist.
Ở kiến trúc staged, bước RULE gọi subgraph `retrieval_evidence` đã pass trước;
specialist nhận EvidencePacket rồi mới áp checklist §1.2. Specialist có thể yêu
cầu một retrieval run mới theo chiến lược §1.3, nhưng không được bypass
attempt/budget/audit contract của subgraph.

### 1.1 Verdict — 4 giá trị, mỗi giá trị một action

```
grade(issue, evidence) -> {DU, THIEU_LUAT, THIEU_FACT, LAC_DE}
```

| Verdict | Định nghĩa | Action |
|---|---|---|
| `DU` | Qua hết checklist 1.2 | → APPLY |
| `THIEU_LUAT` | Có điều gốc nhưng chuỗi chưa trọn / thiếu quy định cho tình tiết cụ thể | → re-retrieve (1.3), trần `max_reretrieve = 2`; vẫn thiếu → APPLY với assumption + confidence trừ theo 1.4 |
| `THIEU_FACT` | Luật đủ nhưng fact của vụ việc không đủ để chọn nhánh áp dụng | → append `open_questions` (chỉ fact rẽ nhánh); opinion tạm theo các nhánh giả định |
| `LAC_DE` | Evidence không khớp issue (điểm relevance dưới ngưỡng) | → viết lại query (1.3) rồi retrieve lại; 2 lần vẫn lạc → khai báo "không tìm được căn cứ", confidence ≤ 0.3 |

### 1.2 Checklist chấm `DU` (từng dòng phải pass; dòng nào áp dụng theo domain ghi trong ngoặc)

```
C-1  Mỗi issue có ≥ 1 điều khoản trực tiếp điều chỉnh (mọi domain)
C-2  Mọi node evidence đúng phiên bản hiệu lực tại as_of liên quan
     (deterministic — pre_retrieval hook đã cưỡng bức, dòng này là double-check)
C-3  Điều gốc thuộc Luật/Bộ luật đã kéo đủ chuỗi hướng dẫn còn hiệu lực:
     tồn tại đường HUONG_DAN đến NĐ, và từ NĐ đến TT nếu có (lao_dong; dat_dai khi liên quan thủ tục)
C-4  Điều được retrieve không có cạnh SUA_DOI/BAI_BO chưa được resolve
     sang phiên bản đúng (mọi domain — bắt lỗi "cite bản gốc đã bị sửa")
C-5  Nếu issue nêu con số (tiền, thời hạn, tỷ lệ): con số phải nằm trong
     structured table/formula, không lấy từ text vector search (giao_thong, lao_dong)
C-6  Nếu vụ việc có ≥ 2 mốc thời gian: mỗi mốc có evidence riêng,
     và đã tìm CHUYEN_TIEP giữa 2 phiên bản luật (dat_dai)
C-7  Behavior normalization score ≥ nguong_normalize (0.75):
     dưới ngưỡng coi là THIEU_FACT, hỏi lại user, không đoán hành vi (giao_thong)
```

Điểm relevance cho `LAC_DE`: LLM tự chấm nhị phân "evidence này có điều chỉnh trực tiếp issue không" per-node (prompt cố định trong repo); > 50% node bị chấm không → `LAC_DE`.

### 1.3 Chiến lược re-retrieve (chọn theo nguyên nhân, không retry mù)

| Thiếu gì | Chiến lược |
|---|---|
| Thiếu văn bản hướng dẫn | Đi thêm hop `HUONG_DAN` từ node đã có (graph, không vector) |
| Thiếu quy định cho tình tiết đặc biệt | Query viết lại = câu gốc + thuật ngữ pháp lý chuẩn lấy từ node đã có (vd thêm "lao động nữ mang thai") |
| Con số/ngưỡng không thấy | Chuyển sang structured table/formula tương ứng — KHÔNG vector search tiếp |
| Nghi điều đã bị sửa | Traversal SUA_DOI/THAY_THE từ node hiện có, lấy phiên bản đúng as_of |

### 1.4 Confidence (khởi điểm — tune sau pilot)

```
confidence = base(0.9)
  - 0.2 nếu đóng issue với assumption thay vì fact
  - 0.2 nếu THIEU_LUAT còn tồn đọng sau max_reretrieve
  - 0.3 nếu domain = generalist (trần 0.5 theo orchestration spec 4.6)
  - 0.1 nếu evidence chỉ có văn bản dưới NĐ (không truy được điều gốc Luật)
floor 0.05, không cộng vượt base
```

## 2. Rule engine xử xung đột (Aggregator — deterministic, không LLM)

### 2.1 Rank map thứ bậc (theo Điều 4 Luật 64/2025, đã sửa đổi bởi Luật 87/2025/QH15)

```yaml
# config/hierarchy_rank.yaml — rank nhỏ = cao hơn
1: hien_phap
2: bo_luat_luat_nghi_quyet_qh
3: phap_lenh_nghi_quyet_ubtvqh
4: lenh_quyet_dinh_ctn
5: nghi_dinh_nghi_quyet_cp        # nghị quyết CP là hình thức mới của Luật 2025
6: quyet_dinh_ttg
7: nghi_quyet_hdtp_tandtc
8: thong_tu_va_thong_tu_lien_tich # Chánh án/Viện trưởng/Bộ trưởng/Tổng KTNN — lưu ý Luật 64/2025 đổi hình thức văn bản của Tổng KTNN từ "quyết định" sang THÔNG TƯ9: nghi_quyet_hdnd_tinh
10: quyet_dinh_ubnd_tinh
11: quyet_dinh_chu_tich_ubnd_tinh   # khoản 12 Điều 4 sau sửa đổi — ĐÃ KIỂM CHỨNG đứng ngay sau QĐ UBND tỉnh (Luật 87/2025)
12: van_ban_chinh_quyen_dvhc_kt_dac_biet  # VBQPPL của chính quyền đơn vị hành chính - kinh tế đặc biệt (có từ Luật 64 gốc, rank map cũ bỏ sót)
13: nghi_quyet_hdnd_xa              # bổ sung bởi Luật 87/2025
14: quyet_dinh_ubnd_xa              # bổ sung bởi Luật 87/2025; VBQPPL cấp xã KHÔNG được hồi tố
```
Ghi chú phạm vi: Luật 64/2025 bản gốc bỏ thẩm quyền VBQPPL cấp xã, nhưng **Luật 87/2025/QH15 (hiệu lực 01/7/2025) đã khôi phục cấp xã và bỏ cấp huyện** theo mô hình chính quyền địa phương 2 cấp — Điều 4 sau sửa đổi bổ sung: QĐ Chủ tịch UBND cấp tỉnh, NQ HĐND cấp xã, QĐ UBND cấp xã; VBQPPL cấp xã không được quy định hiệu lực trở về trước. Trạng thái kiểm chứng thứ tự (audit 09/07/2026, qua web): NQ HĐND tỉnh = K10, QĐ UBND tỉnh = K11, **QĐ Chủ tịch UBND tỉnh = K12** — đã xác nhận; vị trí tương đối của đơn vị HC-KT đặc biệt và 2 khoản cấp xã suy từ cấu trúc Điều 4 gốc (toàn văn hợp nhất chỉ có PDF công báo) → khi build `config/hierarchy_rank.yaml` đối chiếu số khoản chính thức 1 lần cuối. Lưu ý thêm: Điều 4 xếp "thông tư liên tịch" thành mục riêng sau thông tư (rank map gộp bậc 8 — chấp nhận được vì cùng tầng hiệu lực). Corpus 3 domain chủ yếu văn bản trung ương nên các bậc 9–14 hiếm gặp. Map `doc_type` (dataset) → rank làm 1 lần lúc build, lưu vào property node VanBan.

### 2.2 Pseudocode

```
resolve_conflict(claim_a, claim_b):            # 2 claim mâu thuẫn về CÙNG vấn đề
    # B0 — tiền đề: cả 2 đã qua verifier existence + temporal (không xử văn bản hết hiệu lực)
    # B1 — Điều 58 K3: thứ bậc
    if rank(a.van_ban) != rank(b.van_ban):
        return WIN(higher_rank), basis="Đ58K3 Luật 64/2025"
    # B2 — lex specialis CÓ CĂN CỨ: chỉ khi cặp (chung, riêng) nằm trong config
    if (a.van_ban, b.van_ban) in config.lex_specialis_pairs:   # mỗi cặp kèm citation điều luật cho phép
        return WIN(rieng), basis=config.pair.citation
    # B3 — Điều 58 K4: cùng cơ quan ban hành → ban hành sau
    if a.co_quan_ban_hanh == b.co_quan_ban_hanh:
        return WIN(later issue_date), basis="Đ58K4 Luật 64/2025"
    # B4 — không quyết được bằng luật (vd 2 Thông tư của 2 Bộ khác nhau —
    #      lỗ hổng thật của pháp luật hiện hành, Đ58 không phủ)
    return UNRESOLVED → debate (mục 3) + bắt buộc khai báo mâu thuẫn
           trong final_answer ("hai quy định đang vênh nhau, đây là cách hiểu thận trọng hơn")
```

Định nghĩa "mâu thuẫn về cùng vấn đề": 2 claim cùng `issue` (chuẩn hóa bởi Aggregator khi gom ma trận) nhưng `conclusion` khác nhau về hướng hoặc con số vượt sai số format.

### 2.3 Cờ lex mitior (hồi tố có lợi — chỉ theo domain, không mặc định)

```
if thoi_diem_xu_ly > thoi_diem_hanh_vi and van_ban_moi.nhe_hon(van_ban_tai_hanh_vi):
    if domain == hinh_su_lien_quan:  ap_dung_moi (Đ7K3 BLHS)      # chỉ generalist chạm tới
    if domain == giao_thong:         DUAL_ANSWER (NĐ 118/2021 Đ7)
    else:                            giu_as_of_hanh_vi (Đ58K2)
```
`DUAL_ANSWER`: trình bày cả hai mức kèm giải thích điều kiện áp dụng — hệ thống thông tin cho dân thường KHÔNG tự quyết hộ cơ quan xử phạt; Communicator hiển thị cả hai + căn cứ. "Nhẹ hơn" so bằng `phat_tien_max` của row tương ứng trong penalty table (so sánh máy được); trường hợp không so máy được (hình phạt bổ sung khác loại) → coi là UNRESOLVED.

### 2.4 Ma trận đa chiều (output hợp nhất)

Khía cạnh cố định v1: `{quyen_loi_doi_duoc, rui_ro_hinh_su, trach_nhiem_dan_su, xu_phat_hanh_chinh, thu_tuc_thoi_hieu}`. Mỗi ô: `{muc_do: cao|trung_binh|thap|khong_ap_dung, nguon_domain, basis: [Citation], ghi_chu}`. Ô nào không domain nào trả → `khong_ap_dung` (không bịa). Bước cuối: LLM Aggregator quét **tương tác giữa các ô** (vd xô xát làm yếu vị thế hòa giải đất) — đây là bước LLM duy nhất của Aggregator ngoài debate, output đánh dấu `loai: nhan_dinh_chien_luoc` để verifier miễn check entailment điều luật (nó không phải claim pháp lý) và Communicator xếp vào "Bạn nên làm gì".

## 3. Debate protocol (buộc/gỡ)

**Trigger (OR):** (a) `resolve_conflict = UNRESOLVED`; (b) issue có `confidence < 0.6`; (c) 2 opinion cùng domain-khác revision vênh kết luận sau clarify.

**Thể thức — đúng 2 lượt, không hơn:**
```
Input chung: issue + fact liên quan + evidence 2 phía (node ref + text fetch tại chỗ)
Lượt 1: BUOC lập luận kết luận bất lợi nhất cho user có căn cứ
        GO   lập luận kết luận có lợi nhất cho user có căn cứ
Lượt 2: mỗi bên phản bác trực tiếp lập luận đối phương (không thêm evidence mới —
        thiếu evidence là việc của re-retrieve, không phải của debate)
Chấm:  Aggregator chấm theo 3 tiêu chí, mỗi tiêu chí {0,1,2}:
        (i) bám sát văn bản gốc, (ii) không cần assumption mới, (iii) sống sót phản bác
Output: verdict = bên điểm cao hơn; chênh ≤ 1 điểm → giữ CẢ HAI cách hiểu,
        final_answer trình bày "cách hiểu thận trọng" trước
Ghi audit: toàn bộ 4 lượt + điểm — đây là reasoning trail cho demo/paper
```
Hai instance là 2 lệnh `call_llm` với 2 system role riêng (spec tool `spawn_debate` ở orchestration doc 4.7); verdict của debate vẫn phải qua Verifier như mọi claim khác — debate không phải cửa thoát kiểm chứng.

## 4. Defect note taxonomy (Verifier → agent nguồn)

| `loai` | Điều kiện phát hiện | `gui_den` | Agent nhận phải làm |
|---|---|---|---|
| `existence` | citation không resolve ra node (đã thử phien_ban_id rồi regex) | specialist nguồn | Bỏ citation, re-retrieve theo 1.3; không tìm được → rút claim |
| `temporal` | node resolve được nhưng `hieu_luc` không phủ as_of liên quan | specialist nguồn | Traversal SUA_DOI/THAY_THE lấy phiên bản đúng; không có phiên bản phủ → chuyển claim sang assumption |
| `entailment` | LLM chấm "không" hoặc "một phần" cho application vs text node | specialist nguồn (claim gốc) / aggregator (claim sinh khi hợp nhất) | "không": viết lại application chỉ từ text node, hoặc rút claim. "một phần": thu hẹp kết luận về đúng phần được hỗ trợ |
| `quote` | ngoặc kép không khớp string (sau chuẩn hóa whitespace) | agent tạo quote | Thay bằng nguyên văn từ node (fetch theo text_hash) hoặc bỏ ngoặc kép chuyển thành diễn đạt |

Quy tắc vòng lặp (khớp orchestration doc mục 3-#7): mỗi DefectNote xử trong 1 vòng; `verify_round` trần 2; chạm trần mà còn defect → Communicator bắt buộc liệt kê các điểm chưa verify được trong "Giả định & giới hạn" — **không được im lặng bỏ qua**. Mỗi vòng verifier chấm lại TOÀN BỘ (không chỉ claim đã sửa — sửa một chỗ có thể phá chỗ khác).

## 5. Config tập trung & tuning

Mọi ngưỡng ở `config/rules.yaml`: `nguong_normalize (0.75)`, `max_reretrieve (2)`, `nguong_debate_confidence (0.6)`, `confidence_penalties (mục 1.4)`, `lex_specialis_pairs (kèm citation — v1 có thể rỗng)`, `hierarchy_rank map`. Quy trình tune = pilot run trong eval plan §9; sau khi đóng băng test set chính thức thì đóng băng config.

## 6. Giới hạn khai báo trước

- Rank map làm phẳng một số trường hợp thứ bậc còn tranh luận học thuật (vd tương quan các loại thông tư) — chấp nhận ở v1, đã có B4 hứng.
- Định nghĩa "cùng vấn đề" giữa 2 claim dựa trên chuẩn hóa issue của Aggregator (LLM) — sai ở đây làm rule engine so nhầm cặp; giảm thiểu bằng audit log ghi cặp được so để human kiểm.
- Lex mitior giao thông: spec DUAL_ANSWER là quyết định thiết kế an toàn, nhưng nguyên văn phạm vi Đ7 NĐ 118/2021 (bản hợp nhất sau NĐ 68/2025/NĐ-CP) phải được đối chiếu khi build penalty table (ghi vào checklist roadmap).
- Debate không sinh evidence mới là chủ đích (giữ audit trail sạch) — cái giá: mâu thuẫn do retrieval thiếu sẽ không được debate cứu, phải trông vào self-grading phía trước.
