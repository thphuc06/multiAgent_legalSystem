# Đọc `AGENT.md` trước

`AGENT.md` ở root repo này là bản đồ dự án — đọc file đó TRƯỚC KHI đọc bất kỳ
doc nào khác hay bắt đầu implement. File này chỉ là con trỏ để Claude Code tự
động nạp ngữ cảnh dự án khi mở phiên mới, không lặp lại nội dung.

## 3 nguyên tắc bất di bất dịch (nhắc lại ở đây vì file này luôn được nạp
## đầy đủ, không bị tóm tắt/cắt bớt như các doc dài khác)

1. **Không hardcode gold ID/câu hỏi/đáp án vào runtime source.** Mỗi phase có
   test tĩnh thật trong `tests/poc/` quét source tìm literal bị cấm (vd
   `test_engine_module_has_no_domain_literal`) — đây là cơ chế, không phải
   lời nhắc; nhưng khi VIẾT code/test mới, phải tự thêm scan tương tự, không
   mặc định phase sau tự có.
2. **Mọi phase chạy đúng sealed protocol:** dev (tune) → negative (safety) →
   3x fresh-inference stability (cache-bypassed) → freeze (hash-lock) →
   sealed (đúng 1 lần) → replay (verify determinism) → finalize. Không có
   test nào tự ép quy trình này — phải chủ động làm đủ bước, không cắt tắt.
3. **Research thật, không đoán mò** — đặc biệt về luật Việt Nam (thay đổi
   liên tục, vd Luật 64/2025 bị Luật 87/2025 sửa chỉ vài tháng sau) và
   framework/công nghệ mới (API, behavior của thư viện có thể đổi sau ngày
   cutoff huấn luyện). Trước khi khẳng định một điều luật còn hiệu lực, một
   API hoạt động theo cách nào, hay nguyên nhân một lỗi là gì — kiểm chứng
   bằng WebSearch/WebFetch hoặc gọi thử trực tiếp (bypass cache, script cô
   lập) trước khi trình bày như sự thật đã xác nhận. Xem
   `document/phase7_8-completion-report.md` để thấy ví dụ thật: xác minh
   Điều 35/36 Bộ luật Lao động qua web trước khi dùng, và xác minh nguyên
   nhân lỗi citation-format bằng cách gọi thẳng model với cache bypass thay
   vì suy luận suông.
