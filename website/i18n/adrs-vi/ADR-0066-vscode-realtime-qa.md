<!-- SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98)
SPDX-License-Identifier: MIT -->
# ADR-0066: Kiểm định QA trực tiếp ngay trong trình soạn thảo

- **Trạng thái:** Đã phê duyệt
- **Ngày:** 2026-12-13

Mỗi thư mục workspace đáng tin cậy sử dụng một phiên stdio duy nhất. Hệ thống ưu tiên các phát hiện có gắn phiên bản đối với bộ đệm chưa lưu và tự động hạ cấp sang trình quét cục bộ nếu Python hoặc máy chủ không khả dụng. Tiện ích mở rộng chịu trách nhiệm xác thực mọi thao tác chỉnh sửa và chỉ hiển thị các chỉ số tổng hợp ở cấp dự án. Trạng thái trình soạn thảo sạch độc lập với điểm số của toàn bộ bộ kiểm thử.

Gói VSIX đính kèm một manifest chứa mã băm SHA-256 cho tập con Python đã được kiểm duyệt. Việc đóng gói kèm một runtime riêng làm tăng kích thước tệp lưu trữ và yêu cầu chạy smoke test cô lập ở mỗi bản phát hành, đổi lại tránh phải thực thi các gói trong workspace hoặc tải thêm công cụ khi khởi động. Giữ Core CLI làm nguồn chân lý cho siêu dữ liệu câu lệnh. Khi tắt chế độ LSP, tiện ích quay về các bước kiểm tra cục bộ mà không chạm vào dữ liệu dự án.
