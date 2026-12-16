<!-- SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98)
SPDX-License-Identifier: MIT -->
<!-- closure-id: 6f18491b3a9f8138372ee3276c31258c3af8606b4d4b15a51d96990a5620c7a5 -->
# ADR-0069: Kế thừa chính sách có ghim phiên bản và cô lập bằng chứng CI

- **Trạng thái:** Đã phê duyệt cho thí điểm (Accepted for pilot)
- **Ngày:** 2026-12-13

Mở rộng từ `ADR-0037`, `ADR-0051` và `ADR-0065`. Xem thêm tài liệu hướng dẫn vận hành (`docs/reference/enterprise-governance.md`) để biết lộ trình triển khai theo từng chặng, yêu cầu bằng chứng và quy trình hoàn tác.

Trưởng nhóm QA xuất bản các gói chính sách JSON bất biến. Một job được bảo vệ sẽ cung cấp mã băm chuỗi (chain digest) một cách độc lập. Cả nhánh Python lẫn Node gốc đều phân giải cùng một tập đầu vào có giới hạn ở chế độ offline và từ chối mọi quy tắc cấp con yếu hơn chính sách cha. Các client chạy độc lập vẫn giữ nguyên ngữ nghĩa cấu hình hiện có.

Một tiến trình ghi tin cậy (trusted writer) sở hữu duy nhất một cơ sở dữ liệu SQLite bền vững cho mỗi nhà cung cấp và mỗi kho mã. Hệ thống đánh giá các lượt chạy độc lập qua nhiều PR, chỉ giữ lại các lượt chạy lại (retry) làm bằng chứng bổ trợ và yêu cầu có sự cố được theo dõi (tracked incident) trước khi định tuyến một pytest ID cụ thể sang làn kiểm tra bắt buộc riêng. Toàn bộ đo lường cục bộ và cơ chế chấm điểm hiện hữu được giữ nguyên. Tuyệt đối không thực thi mã nguồn từ PR bên trong tiến trình ghi này.

Thiết kế này tránh phải đặt niềm tin vào bộ nhớ đệm tạm thời hoặc triển khai một dịch vụ dùng chung. Chỉ chuyển sang dịch vụ có hỗ trợ giao dịch khi phát sinh nhu cầu nhiều máy chủ ghi độc lập. Khi xảy ra sự cố, tắt cơ chế cô lập, khôi phục đồng thời gói chính sách đã duyệt gần nhất cùng mã ghim tương ứng và yêu cầu chạy lại toàn bộ độ phủ kiểm thử.
