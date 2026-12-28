<!-- SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98)
SPDX-License-Identifier: MIT -->
# Quyết định về đóng gói và bằng chứng kiểm thử

Theo ADR-0057, gói npm có tối đa 1.200 tệp, 5 MB khi nén và 20 MB sau giải nén. MCP cần hoạt động ngoài kho nguồn với Python tiêu chuẩn. Gói này chứa máy chủ, mã kiểm tra đường dẫn và trình phân tích mã. Máy chủ chỉ liệt kê các công cụ có mô-đun tương ứng. Giữ cấu hình kết nối Cursor, các hook và skill. Bảy quy tắc Cursor dành cho kho nguồn và năm tài liệu quy trình cũ vẫn có trên Git.

Hai bản phân phối đều chứa ảnh xem trước bằng tiếng Việt và tiếng Anh tại `synapse/media/`. Khi thay đổi hoạt ảnh trong `docs/diagrams/`, hãy cập nhật cả ảnh xem trước lấy từ khung hình đầu tiên. README dẫn tới hoạt ảnh đầy đủ trên GitHub.

Mã thoát 0 của `verify` cho biết chính sách hiện hành cho phép tiếp tục. Khi tính số cổng đạt, chỉ tính các cổng đã kiểm tra trực tiếp. Nếu không tìm thấy tệp phù hợp, `lint` trả mã 2. Hãy kiểm tra cả nội dung gói và kết quả CLI trong một dự án độc lập.
