<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
-->

# ADR-0074 | Đo độ dễ bảo trì theo cách có thể lặp lại

Đề xuất cho nhánh cải thiện khả năng bảo trì, mở rộng ADR-0053.

## Quyết định

So sánh các tệp Python do Git theo dõi trong thư mục `tools` với một commit cố định. Xác định mã commit một lần, liệt kê cây thư mục rồi đọc nội dung gốc của nhiều tệp trong cùng một lần gọi Git. Cách này giữ lại các tệp đã xóa trong số liệu lịch sử và tránh khởi chạy hàng trăm tiến trình trên Windows. Đưa tệp mới vào chỉ mục trước khi đo. Dùng cùng phiên bản Python cho cả hai lần đo.

Tại `836150d4`, dự án có 385 tệp, 198.830 dòng, 5.110 hàm, 48 tệp trên 1.000 dòng và 220 hàm trên 100 dòng. Tổng số 30.428 điểm rẽ nhánh bao gồm câu lệnh điều kiện, biểu thức điều kiện, vòng lặp, nhánh khớp mẫu, xử lý ngoại lệ và phép toán logic. Đếm riêng các nhánh trong hàm lồng nhau. Chiều dài của hàm ngoài vẫn bao gồm phần khai báo bên trong.

Ước tính số dòng chứa mã đánh dấu dựa trên hằng chuỗi có cả hai dấu ngoặc nhọn góc. Cách này có thể tính cả phép so sánh và bỏ sót chuỗi nội suy. Giữ nguyên tổng số dòng vật lý.

## Hệ quả

Với hàm dài từ 15 dòng, chuẩn hóa tên khai báo rồi tính dấu vân tay. Khi phát hiện trùng lặp, kiểm tra nguồn sinh mã, chữ ký hàm và yêu cầu đóng gói độc lập trước khi tách phần dùng chung. Số liệu chỉ phản ánh một phần khả năng đọc và tính tương thích. Giữ nguyên giao diện CLI và MCP, kiểm tra trên từng nền tảng và đánh giá riêng trải nghiệm của người mới.

Chạy `python tools/lint/maintainability_metrics.py --root . --baseline-ref 836150d4 --json` từ thư mục gốc. Nếu thiếu commit hoặc không đọc được mã nguồn, công cụ phải báo lỗi. Lưu JSON ngoài cây làm việc và ghi rõ phiên bản mã nguồn trong báo cáo.
