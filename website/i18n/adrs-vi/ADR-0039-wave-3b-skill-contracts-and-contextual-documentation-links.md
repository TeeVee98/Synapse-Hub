<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
-->

# ADR-0039: Hợp đồng skill Đợt 3B và liên kết tài liệu theo ngữ cảnh

- **Trạng thái:** Đã phê duyệt (đạt chứng nhận DoD)
- **Ngày:** 2026-11-29
- **Kế hoạch nguồn:** `skill-audit-wave3b-narrowing-and-doc-links.md`
- **Người quyết định:** Đội ngũ kỹ sư và lõi Agent tự chủ Synapse Hub


---

## Bối cảnh

Đợt 3A đã gom gọn các hướng dẫn skill bị chồng chéo đồng thời giữ nguyên danh mục skill. Đợt 3B giải quyết các hợp đồng quy trình còn lại và giúp các tài liệu hỗ trợ dễ dàng được tìm thấy ngay tại bước áp dụng. Những ví dụ tồn đọng trước đó gồm một trình chạy Playwright cục bộ chấp nhận bất kỳ tiến trình lắng nghe nào trên một cổng cố định, hướng dẫn bảng test case thủ công cho luồng thanh toán chưa nhất quán, và một hàm chia shard gặp lỗi khi số lượng worker bằng 0.

## Quyết định

- Liên kết từng tài liệu Markdown hỗ trợ ngay từ skill cha tại đúng bước quy trình nơi tài liệu đó được sử dụng. Skill cha giữ vai trò quy trình chủ đạo, còn các tệp ví dụ, tài liệu tham khảo hoặc sổ tay xử lý đảm nhận phần chi tiết.
- Cấp cho mỗi phiên chạy Playwright cục bộ một cổng loopback riêng cùng mã thông báo kiểm tra sức khỏe (health token). Bắt buộc gán cổng nghiêm ngặt và nhận phản hồi sức khỏe khớp mã từ tiến trình con đang sống trước khi khởi động Playwright. Hủy sạch nhóm tiến trình của phiên chạy bất kể thành công hay thất bại.
- Thống nhất hợp đồng bảng test case thủ công 12/13 cột dùng chung. Giữ giá trị RPN dạng số trong ma trận rủi ro và kiểm định liên kết yêu cầu trên từng test case. Ưu tiên dùng cột yêu cầu tường minh cho đầu ra quy trình mới.
- Từ chối số lượng worker không dương trong ví dụ chia vòng tròn (round-robin). Điều hướng việc chia shard theo trọng số thời lượng chạy qua thuật toán Longest Processing Time của quy trình teamwork.
- Giữ bước kiểm toán tài liệu nằm trong phạm vi xác minh. Ghi nhận kết quả đầu ra và đường dẫn chính xác của các fixture kiểm thử vào kế hoạch thực thi để bước review kiểm chứng được báo cáo có cấu trúc cùng các biên lai Red đã ký.

## Hệ quả

- Toàn bộ 57 mã skill và bảy mã quy trình (workflow) vẫn khả dụng nguyên vẹn. Cả 46 tài liệu Markdown hỗ trợ đều có liên kết trỏ từ skill cha phân giải hợp lệ, và 57 mã băm chuẩn đều khớp.
- Việc tích hợp trình chạy cục bộ yêu cầu một endpoint health trên loopback trả về đúng token đã cấp và trình khởi chạy biết ràng buộc đúng cổng yêu cầu. Ví dụ áp dụng nhóm tiến trình POSIX; các bài kiểm tra vòng đời sử dụng fixture HTTP và chưa vận hành ứng dụng thực tế trên Chromium.
- Cần duy trì liên kết từ skill cha mỗi khi di chuyển tài liệu hỗ trợ. Xem xét lại hợp đồng này nếu một trình khởi chạy ứng dụng trong tương lai không thể mở endpoint health theo phạm vi phiên chạy hoặc khi định dạng bảng test thủ công hỗ trợ có thay đổi.

## Kiểm chứng

- Phiên thực thi đơn agent đã bao phủ 14 mốc triển khai với tối đa ba file theo dõi mỗi mốc. Phiên rà soát kế hoạch chặt trả về `APPROVED` với không phát hiện lỗi và đã xác minh toàn bộ 14 biên lai Red được ký số.
- Các bộ pytest theo yêu cầu đã đạt 25 bài kiểm thử, và bộ xác minh theo mốc đã đạt 76 phép kiểm tra. Kiểm thử đột biến vòng đời máy chủ trực tiếp tiêu diệt 18 trên 20 đột biến.
- Kiểm định tác động Hub trên một bản checkout độc lập cùng gốc và diff khớp từng byte trả về 9 PASS, 1 HEURISTIC và 1 SKIPPED. Độ trôi lệch file theo kế hoạch bằng 0.
