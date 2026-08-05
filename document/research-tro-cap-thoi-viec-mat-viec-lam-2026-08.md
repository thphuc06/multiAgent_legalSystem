# Nghiên cứu: Trợ cấp thôi việc & Trợ cấp mất việc làm (căn cứ cho `data/labor_formulas.json`)

Ngày research: `2026-08-01`

**⚠️ Đây KHÔNG phải sign-off pháp lý.** Đây là bản nghiên cứu có trích dẫn nguồn,
do coding agent tổng hợp qua WebSearch/WebFetch, phục vụ làm bản nháp đầu vào
cho `data/labor_formulas.json` (`agent-orchestration-spec.md` §7). Bắt buộc
người có chuyên môn pháp lý (bạn hoặc luật sư) xác nhận lại trước khi coi bất
kỳ mục nào dưới đây là "đã review" theo đúng quy tắc dự án (`AGENT.md`: "LLM
không được tự tính số... phải qua calculator có provenance/review").

Tất cả trích dẫn dưới đây được đối chiếu qua ≥2 nguồn độc lập khi có thể, và
đã kiểm tra riêng xem văn bản gốc có bị sửa đổi/hết hiệu lực tính đến
2026-08-01 hay không (xem §5).

**Cập nhật vòng 3 (2026-08-01, cùng ngày):** đã tải trực tiếp bản PDF gốc
Nghị định 145/2020/NĐ-CP từ `datafiles.chinhphu.vn` (link lấy từ trang chính
thức `vanban.chinhphu.vn`) và đọc bằng mắt (OCR thủ công qua ảnh scan từng
trang, vì PDF này là bản scan không có lớp văn bản để trích xuất tự động).
Đây là **nguồn cấp 1 thật sự** (văn bản gốc do Chính phủ công bố), không còn
là trích dẫn qua nguồn thứ cấp nữa. Toàn bộ §1.3–§1.4 bên dưới đã được viết
lại theo đúng nguyên văn Điều 8 Nghị định 145/2020/NĐ-CP (xem §6.6 để biết
chi tiết những gì đã sửa/nâng cấp so với vòng 1–2).

---

## 1. Trợ cấp thôi việc — Điều 46 Bộ luật Lao động 2019 (Luật số 45/2019/QH14)

### 1.1 Điều kiện hưởng

Người sử dụng lao động (NSDLĐ) phải trả trợ cấp thôi việc cho người lao động
(NLĐ) khi **đồng thời** thỏa hai điều kiện:

1. Hợp đồng lao động chấm dứt theo **Điều 34 khoản 1, 2, 3, 4, 6, 7, 9, 10**
   Bộ luật Lao động 2019. Danh sách đầy đủ 13 khoản của Điều 34 (đã xác minh
   qua 2 nguồn độc lập khớp nhau — xem §6.1) để biết chính xác 8 khoản này là
   gì và **vì sao 5 khoản còn lại (5, 8, 11, 12, 13) bị loại**:

   | Khoản | Nội dung | Có tính trợ cấp thôi việc? |
   |---|---|---|
   | 1 | Hết hạn HĐLĐ (trừ khoản 4 Điều 177) | ✅ Có |
   | 2 | Đã hoàn thành công việc theo HĐLĐ | ✅ Có |
   | 3 | Hai bên thỏa thuận chấm dứt | ✅ Có |
   | 4 | NLĐ bị kết án phạt tù (không án treo)/tử hình/cấm làm công việc theo bản án | ✅ Có |
   | 5 | NLĐ nước ngoài bị trục xuất | ❌ Không (chế độ riêng cho lao động nước ngoài) |
   | 6 | NLĐ chết/bị Tòa án tuyên bố mất năng lực hành vi dân sự/mất tích/đã chết | ✅ Có |
   | 7 | NSDLĐ là cá nhân chết/mất năng lực...; NSDLĐ không phải cá nhân chấm dứt hoạt động/không còn người đại diện theo pháp luật | ✅ Có |
   | 8 | NLĐ bị xử lý **kỷ luật sa thải** | ❌ **Không** — xác nhận: sa thải kỷ luật không được hưởng trợ cấp thôi việc |
   | 9 | NLĐ đơn phương chấm dứt HĐLĐ đúng luật (Điều 35) | ✅ Có |
   | 10 | NSDLĐ đơn phương chấm dứt HĐLĐ đúng luật (Điều 36) | ✅ Có |
   | 11 | NSDLĐ cho NLĐ thôi việc theo Điều 42/Điều 43 | ❌ Không — đây là điều kiện của **Điều 47 (trợ cấp mất việc làm)** thay vì Điều 46, không phải bị loại trừ hoàn toàn |
   | 12 | Giấy phép lao động hết hiệu lực (NLĐ nước ngoài) | ❌ Không (cùng nhóm lý do với khoản 5) |
   | 13 | Thử việc không đạt yêu cầu/hủy bỏ thỏa thuận thử việc | ❌ Không |

2. NLĐ đã làm việc thường xuyên cho NSDLĐ đó **từ đủ 12 tháng trở lên**.

**Ngoại lệ — KHÔNG hưởng trợ cấp thôi việc:**
- NLĐ đủ điều kiện hưởng lương hưu theo **Điều 169** Bộ luật Lao động 2019 và
  pháp luật về bảo hiểm xã hội.
- NLĐ **tự ý bỏ việc mà không có lý do chính đáng từ 05 ngày làm việc liên
  tục trở lên**.

### 1.2 Mức hưởng (công thức)

> **Trợ cấp thôi việc = 1/2 × (số năm làm việc để tính trợ cấp) × (tiền lương
> bình quân làm căn cứ)**

Mỗi năm làm việc được hưởng **một nửa (0,5) tháng tiền lương**.

### 1.3 Thời gian làm việc để tính trợ cấp — **nguyên văn Điều 8 Nghị định
145/2020/NĐ-CP** (đọc trực tiếp từ bản PDF gốc, `datafiles.chinhphu.vn`,
2026-08-01)

Toàn bộ nội dung tính toán trợ cấp thôi việc/mất việc làm — cả thời gian lẫn
tiền lương — nằm gọn trong **một điều duy nhất: Điều 8** Nghị định
145/2020/NĐ-CP (Chương III, Mục 2 "Chấm dứt hợp đồng lao động"), gồm 6
khoản. Trích nguyên văn từng khoản:

**Khoản 1 — Trợ cấp thôi việc:**
> "Người sử dụng lao động có trách nhiệm chi trả trợ cấp thôi việc theo quy
> định tại Điều 46 của Bộ luật Lao động đối với người lao động đã làm việc
> thường xuyên cho mình từ đủ 12 tháng trở lên khi hợp đồng lao động chấm
> dứt theo quy định tại các khoản 1, 2, 3, 4, 6, 7, 9 và 10 Điều 34 của Bộ
> luật Lao động, trừ các trường hợp sau:
> a) Người lao động đủ điều kiện hưởng lương hưu theo quy định tại Điều 169
> của Bộ luật Lao động và pháp luật về bảo hiểm xã hội;
> b) Người lao động tự ý bỏ việc mà không có lý do chính đáng từ 05 ngày
> làm việc liên tục trở lên quy định tại **điểm e khoản 1 Điều 36** của Bộ
> luật Lao động. Trường hợp được coi là có lý do chính đáng theo quy định
> tại khoản 4 Điều 125 của Bộ luật Lao động."

**Khoản 2 — Trợ cấp mất việc làm** (kèm quy tắc tối thiểu 2 tháng, diễn đạt
chính xác hơn cách tôi từng viết ở vòng 1):
> "Người sử dụng lao động có trách nhiệm chi trả trợ cấp mất việc làm theo
> quy định tại Điều 47 của Bộ luật Lao động đối với người lao động đã làm
> việc thường xuyên cho mình từ đủ 12 tháng trở lên mà bị mất việc làm theo
> quy định tại khoản 11 Điều 34 của Bộ luật Lao động.
>
> Trường hợp người lao động có thời gian làm việc thường xuyên cho người sử
> dụng lao động từ đủ 12 tháng trở lên mất việc làm nhưng thời gian làm việc
> để tính trợ cấp mất việc làm quy định tại khoản 3 Điều này **ít hơn 24
> tháng** thì người sử dụng lao động có trách nhiệm chi trả trợ cấp mất
> việc làm cho người lao động ít nhất bằng 02 tháng tiền lương."

**Khoản 3 — Định nghĩa "thời gian làm việc để tính trợ cấp":**
> "Thời gian làm việc để tính trợ cấp thôi việc, trợ cấp mất việc làm là
> tổng thời gian người lao động đã làm việc thực tế cho người sử dụng lao
> động trừ đi thời gian người lao động đã tham gia bảo hiểm thất nghiệp
> theo quy định của pháp luật về bảo hiểm thất nghiệp và thời gian làm việc
> đã được người sử dụng lao động chi trả trợ cấp thôi việc, trợ cấp mất
> việc làm, trong đó:"

- **a) Tổng thời gian làm việc thực tế** bao gồm (nguyên văn): "thời gian
  người lao động đã trực tiếp làm việc; thời gian thử việc; thời gian được
  người sử dụng lao động cử đi học; thời gian nghỉ hưởng chế độ ốm đau, thai
  sản theo quy định của pháp luật về bảo hiểm xã hội; thời gian nghỉ việc để
  điều trị, phục hồi chức năng lao động khi bị tai nạn lao động, bệnh nghề
  nghiệp mà được người sử dụng lao động trả lương theo quy định của pháp
  luật về an toàn, vệ sinh lao động; thời gian nghỉ việc để thực hiện nghĩa
  vụ công dân theo quy định của pháp luật mà được người sử dụng lao động trả
  lương; thời gian ngừng việc không do lỗi của người lao động; thời gian
  nghỉ hằng tuần theo **Điều 111**, nghỉ việc hưởng nguyên lương theo **Điều
  112, Điều 113, Điều 114, khoản 1 Điều 115**; thời gian thực hiện nhiệm vụ
  của tổ chức đại diện người lao động theo quy định tại khoản 2, khoản 3
  Điều 176 và thời gian bị tạm đình chỉ công việc theo **Điều 128** của Bộ
  luật Lao động."
- **b) Thời gian đã tham gia bảo hiểm thất nghiệp** bao gồm: thời gian tham
  gia BHTN theo pháp luật, và thời gian NLĐ thuộc diện không phải tham gia
  BHTN nhưng được NSDLĐ chi trả cùng lương một khoản tương đương mức đóng
  BHTN.
- **c) Quy tắc làm tròn** (nguyên văn): "Thời gian làm việc để tính trợ cấp
  thôi việc, trợ cấp mất việc làm của người lao động được tính theo năm (đủ
  12 tháng); trường hợp có tháng lẻ ít hơn hoặc bằng 06 tháng được tính
  bằng 1/2 năm, trên 06 tháng được tính bằng 01 năm làm việc."

**Khoản 4 — các trường hợp đặc biệt khi xác định thời gian làm việc thực tế**
(doanh nghiệp 100% vốn nhà nước/cổ phần hóa có NLĐ chuyển từ khu vực nhà
nước trước 01/01/1995 chưa nhận trợ cấp; nhiều HĐLĐ kế tiếp nhau; tiếp tục
làm việc sau chia/tách/hợp nhất/sáp nhập/bán/cho thuê/chuyển đổi loại hình
DN) — chi tiết kỹ thuật cho các ca đặc biệt, không phải công thức cốt lõi;
xem PDF gốc nếu cần code các ca này.

### 1.4 Tiền lương làm căn cứ — **nguyên văn Khoản 5 Điều 8 Nghị định
145/2020/NĐ-CP** (KHÔNG phải "Điều 9" như tôi từng suy đoán sai ở vòng 1–2 —
xem §6.6)

**Khoản 5(a) (nguyên văn):**
> "Tiền lương để tính trợ cấp thôi việc, trợ cấp mất việc làm là tiền lương
> bình quân của 06 tháng liền kề theo hợp đồng lao động trước khi người lao
> động thôi việc, mất việc làm."

**Khoản 5(b) — trường hợp nhiều HĐLĐ kế tiếp nhau (nguyên văn):**
> "...là tiền lương bình quân của 06 tháng liền kề theo hợp đồng lao động
> trước khi chấm dứt hợp đồng lao động cuối cùng. Trường hợp hợp đồng lao
> động cuối cùng bị tuyên bố vô hiệu vì có nội dung tiền lương thấp hơn mức
> lương tối thiểu vùng do Chính phủ công bố hoặc mức lương ghi trong thỏa
> ước lao động tập thể thì tiền lương làm căn cứ tính trợ cấp thôi việc do
> hai bên thỏa thuận nhưng không thấp hơn mức lương tối thiểu vùng hoặc mức
> lương ghi trong thỏa ước lao động tập thể."

**Khoản 6 — hạch toán kinh phí (nguyên văn):**
> "Kinh phí chi trả trợ cấp thôi việc, trợ cấp mất việc làm đối với người
> lao động được hạch toán vào chi phí sản xuất, kinh doanh hoặc kinh phí
> hoạt động của người sử dụng lao động."

**⚠️ Sửa lại một claim sai ở vòng 1–2:** Điều 8 (toàn bộ 6 khoản, đọc hết
nguyên văn) **không hề liệt kê thành phần "phụ cấp lương"/"khoản bổ sung
khác" gồm gì hay loại trừ OT/thưởng/ăn ca/hỗ trợ** — nó chỉ nói "tiền lương
bình quân của 06 tháng liền kề theo hợp đồng lao động", không có câu nào
khác. Danh sách "gồm/không gồm" mà nhiều nguồn tư vấn lao động đưa ra (và
tôi đã chép lại ở vòng 1) **không sai về nội dung thực tế** (khớp với cách
hiểu phổ biến và với định nghĩa "tiền lương" chung tại Điều 90 Bộ luật Lao
động 2019 — "mức lương theo công việc/chức danh, phụ cấp lương và các
khoản bổ sung khác") nhưng **không có căn cứ trực tiếp trong chính Điều 8**
— đây là suy luận/quy ước áp dụng của giới tư vấn lao động dựa trên định
nghĩa "tiền lương" chung, không phải một điều khoản riêng cho trợ cấp thôi
việc. Cả "Thông tư 10/2020/TT-BLĐTBXH" (giả thuyết vòng 1) lẫn "Điều 9 Nghị
định 145/2020" (giả thuyết vòng 2) **đều sai** — Điều 9 thực tế nói về xử
lý hợp đồng lao động vô hiệu từng phần, không liên quan. Khi code
`labor_formulas.json`, nên trích đúng "tiền lương bình quân 06 tháng liền
kề theo HĐLĐ" (Điều 8 Khoản 5, đã xác nhận nguyên văn) và, nếu cần định
nghĩa rõ thành phần lương, dẫn riêng **Điều 90 Bộ luật Lao động 2019**
(định nghĩa tiền lương nói chung) — không gán nhầm cho Thông tư 10/2020
hay Điều 9 NĐ 145/2020 nữa.

---

## 2. Trợ cấp mất việc làm — Điều 47 Bộ luật Lao động 2019

### 2.1 Điều kiện áp dụng

Áp dụng khi NSDLĐ cho NLĐ thôi việc theo **Điều 34 Khoản 11** BLLĐ 2019, tức
là chấm dứt theo:
- **Điều 42** — thay đổi cơ cấu, công nghệ hoặc vì lý do kinh tế, **hoặc**
- **Điều 43** — chia, tách, hợp nhất, sáp nhập; bán, cho thuê, chuyển đổi
  loại hình doanh nghiệp; chuyển nhượng quyền sở hữu/quyền sử dụng tài sản
  của doanh nghiệp, hợp tác xã.

Và NLĐ đã làm việc thường xuyên cho NSDLĐ đó **từ đủ 12 tháng trở lên**.

### 2.2 Mức hưởng (công thức)

> **Trợ cấp mất việc làm = 1 × (số năm làm việc để tính trợ cấp) × (tiền
> lương bình quân làm căn cứ), tối thiểu bằng 2 tháng tiền lương**

Mỗi năm làm việc trả **01 tháng tiền lương**, nhưng **ít nhất bằng 02 tháng
tiền lương** — kể cả khi thời gian làm việc để tính trợ cấp bằng 0 (mới làm
việc >12 tháng nhưng "thời gian tính" sau khi trừ BHTN ra bằng 0 vẫn được tối
thiểu 2 tháng).

### 2.3 Thời gian làm việc & tiền lương làm căn cứ

Dẫn chiếu **cùng cách tính** như Điều 46 Khoản 2, 3 (§1.3, §1.4 ở trên) —
không có công thức riêng khác cho trợ cấp mất việc làm.

---

## 3. Điều 48 BLLĐ 2019 — Thời hạn thanh toán (liên quan `deadline_calculator`)

Không phải công thức tính tiền, nhưng liên quan trực tiếp tới
`deadline_calculator(loai_vu_viec, moc)` trong spec (`agent-orchestration-spec.md`
§4.3 tool catalog):

- **Thời hạn chung:** trong **14 ngày làm việc** kể từ ngày chấm dứt HĐLĐ, hai
  bên phải thanh toán đầy đủ các khoản liên quan đến quyền lợi mỗi bên.
- **Có thể kéo dài, không quá 30 ngày**, trong các trường hợp: (a) NSDLĐ
  không phải cá nhân chấm dứt hoạt động; (b) NSDLĐ thay đổi cơ cấu, công
  nghệ hoặc lý do kinh tế; (c) chia/tách/hợp nhất/sáp nhập/bán/cho thuê/
  chuyển đổi loại hình DN/chuyển nhượng quyền sở hữu-sử dụng tài sản; (d)
  thiên tai, hỏa hoạn, địch họa, dịch bệnh nguy hiểm.
- **Thứ tự ưu tiên thanh toán:** tiền lương, BHXH, BHYT, BHTN, trợ cấp thôi
  việc, và các quyền lợi khác theo thỏa ước lao động tập thể/HĐLĐ.

---

## 4. Bảng tổng hợp — dạng dễ chuyển sang `labor_formulas.json`

| Trường | Trợ cấp thôi việc (Điều 46) | Trợ cấp mất việc làm (Điều 47) |
|---|---|---|
| `formula_id` (đề xuất) | `tro_cap_thoi_viec` | `tro_cap_mat_viec_lam` |
| Hệ số mỗi năm | 0.5 tháng lương | 1.0 tháng lương |
| Mức tối thiểu | (không quy định riêng) | 2 tháng lương (áp dụng khi thời gian tính <24 tháng) |
| Điều kiện thời gian làm việc tối thiểu | ≥ 12 tháng | ≥ 12 tháng |
| Căn cứ chấm dứt HĐLĐ | Điều 34 khoản 1,2,3,4,6,7,9,10 | Điều 34 khoản 11 → Điều 42/Điều 43 |
| Quy tắc làm tròn thời gian | ≤6 tháng lẻ = 0.5 năm; >6 tháng = 1 năm | giống Điều 46 |
| Tiền lương làm căn cứ | bình quân 6 tháng liền kề theo HĐLĐ trước khi thôi việc (nguyên văn Điều 8 Khoản 5 NĐ 145/2020 — không tự ý thêm danh sách "gồm/không gồm phụ cấp" vào code nếu chưa dẫn đúng Điều 90 BLLĐ 2019) | giống Điều 46 |
| Văn bản gốc | Điều 46 Luật 45/2019/QH14; **Điều 8** NĐ 145/2020/NĐ-CP (toàn bộ — không có "Điều 9" liên quan) | Điều 47 Luật 45/2019/QH14; **Điều 8** NĐ 145/2020/NĐ-CP (chung với Điều 46) |

---

## 5. Đã xác minh KHÔNG bị sửa đổi/hết hiệu lực (tính đến 2026-08-01)

- Điều 46, 47, 48 Bộ luật Lao động 2019 (Luật 45/2019/QH14): nhiều nguồn có
  ngày đăng 2025–2026 vẫn trích dẫn nguyên vẹn, không có ghi chú sửa đổi.
- Nghị định 145/2020/NĐ-CP: **có bị sửa đổi một phần**, nhưng đã xác minh
  trực tiếp phần sửa đổi liên quan đến "báo cáo tình hình sử dụng lao động"
  (hành chính) và **còn ở dạng dự thảo** (Bộ Nội vụ lấy ý kiến), **không**
  liên quan đến Điều 8 (công thức trợ cấp thôi việc/mất việc làm). Đã đọc
  trực tiếp bản PDF gốc ở §6.6 — không thấy dấu hiệu Điều 8 bị sửa đổi/thay
  thế trên chính văn bản.

**Phát hiện đáng ghi lại (bài học phương pháp):** một kết quả tóm tắt tìm
kiếm ban đầu khẳng định "Nghị định 145/2020/NĐ-CP đã được sửa đổi, bổ sung
bởi Nghị định 35/2022/NĐ-CP". Khi tự tra cứu trực tiếp Nghị định 35/2022/NĐ-CP
để xác minh, phát hiện đây là nghị định **quy định về quản lý khu công
nghiệp và khu kinh tế** — hoàn toàn không liên quan tới lao động. Đây là một
claim sai (rất có thể do tóm tắt AI-search nhầm lẫn/bịa), đã bị loại bỏ sau
khi kiểm chứng trực tiếp — đúng tinh thần "research thật, không đoán mò" của
dự án: không được tin thẳng một câu tóm tắt tìm kiếm mà không tự mở nguồn xác
nhận.

## 6. Kết quả kiểm tra vòng 2 (2026-08-01, cùng ngày) — cập nhật/đóng các điểm ở vòng 1

### 6.1 ✅ ĐÃ GIẢI QUYẾT — Danh sách đầy đủ Điều 34 (13 khoản)

Fetch trực tiếp 2 nguồn độc lập (`hethongphapluat.com` + `thuviennhadat.vn`),
**khớp nhau tuyệt đối** về nội dung và số thứ tự từng khoản (xem bảng §1.1
đã cập nhật ở trên). Ghi chú phương pháp: một kết quả WebSearch snippet ban
đầu (không phải fetch trực tiếp) gán sai nội dung "thử việc không đạt yêu
cầu" cho khoản 5 (đúng ra là khoản 13) — bị loại bỏ sau khi 2 nguồn fetch
trực tiếp xác nhận số đúng là khoản 13. Một lần nữa xác nhận: **snippet tóm
tắt của công cụ tìm kiếm không đủ tin cậy để gán số khoản cụ thể — phải fetch
trực tiếp trang nguồn và đối chiếu ≥2 nguồn** khi số thứ tự điều/khoản là
phần quan trọng của kết luận.

### 6.2 ⚠️ HẠ MỨC TIN CẬY — Thông tư 10/2020/TT-BLĐTBXH cho thành phần tiền lương

Đã tự fetch Điều 3 Thông tư 10/2020/TT-BLĐTBXH: đây là điều khoản định nghĩa
**nội dung chung của hợp đồng lao động** (theo Điều 21 BLLĐ 2019), **không**
phải một điều khoản nói rõ áp dụng cho trợ cấp thôi việc. Trích dẫn số hiệu
Thông tư 10/2020 cho danh sách "gồm/không gồm" ở §1.4 cần được thay bằng
trích dẫn đúng — nhiều khả năng là **Nghị định 145/2020/NĐ-CP Điều 9**
(chưa fetch được toàn văn: cổng chính phủ (`vanban.chinhphu.vn`) chỉ cung
cấp file PDF, WebFetch không đọc được nội dung PDF). **Việc còn lại:** tải
trực tiếp file `145.signed.pdf` và đọc Điều 9 trước khi chốt trích dẫn cuối
cùng vào `labor_formulas.json`.

### 6.3 ✅ ĐÃ GIẢI QUYẾT — Sa thải kỷ luật KHÔNG hưởng trợ cấp thôi việc

Giải quyết được nhờ §6.1: khoản 8 Điều 34 (kỷ luật sa thải) **không** nằm
trong danh sách khoản 1,2,3,4,6,7,9,10 mà Điều 46 Khoản 1 dẫn chiếu — tức
là NLĐ bị sa thải theo kỷ luật lao động **không** được hưởng trợ cấp thôi
việc. Đây là suy luận trực tiếp từ chính văn bản Điều 46 Khoản 1 (loại trừ
theo cách liệt kê đóng), không phải suy luận ngoài luật.

### 6.4 Phá sản (đã research nhẹ, vẫn ngoài phạm vi công thức `labor_formulas.json`)

Khi doanh nghiệp bị tuyên bố phá sản, **Điều 54 Luật Phá sản 2014 (Luật số
51/2014/QH13)** quy định thứ tự phân chia tài sản: (1) chi phí phá sản; (2)
khoản nợ lương, trợ cấp thôi việc, BHXH, BHYT của NLĐ và quyền lợi khác theo
HĐLĐ/thỏa ước lao động tập thể đã ký kết; (3) khoản nợ phát sinh sau khi mở
thủ tục phá sản nhằm mục đích phục hồi hoạt động; (4) nghĩa vụ tài chính đối
với Nhà nước, khoản nợ không có bảo đảm; (5) khoản nợ có bảo đảm chưa được
thanh toán do giá trị tài sản bảo đảm không đủ. **Đây là quy tắc ưu tiên
thanh toán trong phá sản** — khác với "thứ tự ưu tiên thanh toán" ở Điều 48
BLLĐ 2019 (§3, áp dụng khi chấm dứt HĐLĐ bình thường, không phá sản). Giữ
nguyên đánh giá ở vòng 1: **ngoài phạm vi** `benefit_calculator` (tính số
tiền trợ cấp) — chỉ liên quan nếu sau này có tool riêng xử lý tình huống
doanh nghiệp phá sản.

### 6.5 Còn chưa research (giữ nguyên từ vòng 1)

Trợ cấp thôi việc/mất việc làm có bị truy thu/hoàn trả khi NLĐ quay lại làm
việc cho cùng NSDLĐ hay không — chưa research, không cấp thiết cho công thức
tính cơ bản.

### 6.6 ✅ HOÀN TẤT (vòng 3) — Đọc trực tiếp bản PDF gốc Nghị định 145/2020/NĐ-CP

Tải PDF gốc (`datafiles.chinhphu.vn/cpp/files/vbpq/2020/12/145.signed.pdf`,
link lấy trực tiếp từ trang chính thức `vanban.chinhphu.vn`) và đọc bằng mắt
qua ảnh scan (PDF này không có lớp text — `pypdf` trích xuất ra 0 ký tự,
xác nhận đây là bản scan thuần, phải trích ảnh từng trang rồi đọc trực
tiếp). Đây là kiểm chứng nguồn cấp 1 thật, không qua trang thứ cấp nào.

**Kết quả — đóng dứt điểm 2 điểm còn treo ở §6.2 (vòng 2):**
- Giả thuyết vòng 1 ("Thông tư 10/2020/TT-BLĐTBXH") — **sai**.
- Giả thuyết vòng 2 ("Điều 9 Nghị định 145/2020/NĐ-CP") — **cũng sai**: Điều
  9 thực tế là "Xử lý hợp đồng lao động vô hiệu từng phần" (Mục 3), không
  liên quan trợ cấp thôi việc.
- **Đúng:** toàn bộ nội dung (điều kiện, công thức, thời gian tính, tiền
  lương làm căn cứ, hạch toán kinh phí) nằm trong **một điều duy nhất — Điều
  8** Nghị định 145/2020/NĐ-CP, 6 khoản. Đã trích nguyên văn cả 6 khoản vào
  §1.3–§1.4 ở trên.
- Danh sách "gồm/không gồm phụ cấp" trong tiền lương làm căn cứ **không nằm
  trong Điều 8** — đây là quy ước/suy luận của giới tư vấn dựa trên định
  nghĩa "tiền lương" chung ở Điều 90 Bộ luật Lao động 2019, không phải một
  điều khoản severance-specific. Cần dẫn đúng nguồn (Điều 90 BLLĐ 2019) nếu
  muốn code chi tiết này, không gán cho Điều 8/Thông tư 10/2020 nữa.
- Xác nhận thêm chi tiết chính xác cho ngoại lệ "tự ý bỏ việc": đúng là
  **điểm e khoản 1 Điều 36** BLLĐ 2019 (không chỉ là "5 ngày liên tục", mà
  có căn cứ điểm cụ thể).
- Xác nhận công thức "tối thiểu 2 tháng lương" của trợ cấp mất việc làm áp
  dụng chính xác khi "thời gian làm việc để tính trợ cấp mất việc làm...
  **ít hơn 24 tháng**" (không phải diễn đạt chung chung "ít nhất bằng 2
  tháng" như bản tóm tắt thứ cấp ở vòng 1).

**Bài học phương pháp (lần 3 trong cùng một research):** ngay cả sau khi
"xác minh qua ≥2 nguồn thứ cấp khớp nhau" ở vòng 1, một chi tiết vẫn có thể
sai nếu tất cả các nguồn thứ cấp đó cùng chia sẻ một lỗi gốc (ở đây: gán
nhầm "Điều 9" hoặc "Thông tư 10/2020" cho nội dung thực chất nằm ở "Điều 8
Khoản 5"). Đối chiếu nhiều nguồn thứ cấp giảm rủi ro nhưng không thay thế
được việc đọc văn bản gốc khi có thể — đặc biệt với các chi tiết sẽ được
code trực tiếp thành công thức tính tiền.

## 7. Nguồn tham khảo

**Bổ sung sau vòng kiểm tra 3 — nguồn cấp 1 (văn bản gốc):**
- [datafiles.chinhphu.vn — Bản PDF gốc Nghị định 145/2020/NĐ-CP (145.signed.pdf)](https://datafiles.chinhphu.vn/cpp/files/vbpq/2020/12/145.signed.pdf) — Điều 8 (toàn văn, đọc trực tiếp qua ảnh scan trang 7–10)
- [vanban.chinhphu.vn — Trang chính thức Nghị định 145/2020/NĐ-CP](https://vanban.chinhphu.vn/?pageid=27160&docid=201967)

**Bổ sung sau vòng kiểm tra 2:**
- [hethongphapluat.com — Điều 34 Bộ luật Lao động 2019](https://hethongphapluat.com/bo-luat-lao-dong-2019/dieu-34)
- [thuviennhadat.vn — 13 trường hợp chấm dứt hợp đồng lao động theo Bộ luật Lao động](https://thuviennhadat.vn/phap-luat/13-truong-hop-cham-dut-hop-dong-lao-dong-theo-bo-luat-lao-dong-640739.html)
- [thuvienphapluat.vn — Thông tư 10/2020/TT-BLĐTBXH hướng dẫn Bộ luật Lao động nội dung hợp đồng lao động](https://thuvienphapluat.vn/van-ban/Lao-dong-Tien-luong/Thong-tu-10-2020-TT-BLDTBXH-huong-dan-Bo-luat-Lao-dong-noi-dung-hop-dong-lao-dong-454406.aspx)
- [hethongphapluat.com — Điều 3 Thông tư 10/2020/TT-BLĐTBXH](https://hethongphapluat.com/thong-tu-10-2020-tt-bldtbxh-huong-dan-bo-luat-lao-dong-ve-noi-dung-cua-hop-dong-lao-dong-hoi-dong-thuong-luong-tap-the-va-nghe-cong-viec-co-anh-huong-xau-toi-chuc-nang-sinh-san-nuoi-con-do-bo-lao-dong-thuong-binh-va-xa-hoi-ba/dieu-3)
- [thuvienphapluat.vn — Khi doanh nghiệp phá sản thì tiền lương của người lao động có được ưu tiên thanh toán đầu tiên không?](https://thuvienphapluat.vn/phap-luat/ho-tro-phap-luat/khi-doanh-nghiep-pha-san-thi-tien-luong-cua-nguoi-lao-dong-co-duoc-uu-tien-thanh-toan-dau-tien-khon-116687-216681.html)

- [baochinhphu.vn — Thời gian làm việc để tính trợ cấp thôi việc](https://baochinhphu.vn/thoi-gian-lam-viec-de-tinh-tro-cap-thoi-viec-102241015155326194.htm)
- [luatvietnam.vn — Hướng dẫn cách tính trợ cấp thôi việc mới nhất theo Nghị định 145](https://luatvietnam.vn/lao-dong-tien-luong/cach-tinh-tro-cap-thoi-viec-tu-2021-145-562-28112-article.html)
- [thuvienphapluat.vn — Điều kiện, mức hưởng trợ cấp thôi việc theo Bộ luật Lao động](https://thuvienphapluat.vn/chinh-sach-phap-luat-moi/vn/ho-tro-phap-luat/tu-van-phap-luat/43448/dieu-kien-muc-huong-tro-cap-thoi-viec-theo-bo-luat-lao-dong)
- [thuvienphapluat.vn — Mức lương tính trợ cấp thôi việc được quy định như thế nào?](https://thuvienphapluat.vn/lao-dong-tien-luong/muc-luong-tinhtro-cap-thoi-viec-duoc-quy-dinh-nhu-the-nao-3056.html)
- [baochinhphu.vn — Khi nào công ty phải chi trả trợ cấp mất việc?](https://baochinhphu.vn/khi-nao-cong-ty-phai-chi-tra-tro-cap-mat-viec-102230302091503715.htm)
- [xaydungchinhsach.chinhphu.vn — Người lao động nghỉ việc được nhận những khoản tiền nào?](https://xaydungchinhsach.chinhphu.vn/nguoi-lao-dong-nghi-viec-duoc-nhan-nhung-khoan-tien-nao-119240509063307003.htm)
- [luathoangphi.vn — Phân tích Điều 48 Bộ luật Lao động](https://luathoangphi.vn/dieu-48-bo-luat-lao-dong/)
- [dhtn.hatinh.gov.vn — Chính sách hỗ trợ người lao động chuyển việc, mất việc từ năm 2026](https://dhtn.hatinh.gov.vn/bai-viet/chinh-sach-ho-tro-nguoi-lao-dong-chuyen-viec-mat-viec-tu-nam-2026) (xác nhận đây là Luật Việc làm 2025 số 74/2025/QH15 về trợ cấp **thất nghiệp**, KHÁC với trợ cấp thôi việc/mất việc làm do NSDLĐ trả — không nhầm lẫn hai loại)
- [vanban.chinhphu.vn — Nghị định 35/2022/NĐ-CP quản lý khu công nghiệp và khu kinh tế](https://vanban.chinhphu.vn/?pageid=27160&docid=205861) (dùng để bác bỏ claim sai ở §5)
- [vksndtc.gov.vn — Trợ cấp thôi việc](https://vksndtc.gov.vn/hoidap/Pages/hoi-dap.aspx?ItemID=3652)
