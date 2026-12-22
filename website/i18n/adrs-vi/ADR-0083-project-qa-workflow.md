<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
-->

# ADR-0083 — Lập kế hoạch và xem bằng chứng kiểm thử trong dự án

## Bối cảnh

Hub đã có công cụ phân tích ảnh hưởng, kiểm tra mã và kiểm định chất lượng. Khi gặp lỗi, người kiểm thử vẫn phải tự ghép báo cáo, danh sách tệp thay đổi và ghi chú phân loại để đối chiếu với lần chạy trước.

## Quyết định

Dùng lệnh `qa` trong danh mục CLI hiện có. Hub kết hợp đồ thị ảnh hưởng với kết quả mới nhất của từng tệp trong 30 lần chạy gần nhất của dự án. Điểm ưu tiên chỉ ảnh hưởng đến thứ tự. Hub vẫn chạy cả tệp từng lỗi, bị chặn hoặc có kết quả chập chờn.

Mỗi tệp chạy riêng sau khi đối chiếu mã băm với kế hoạch. Để đạt, tiến trình phải thành công, báo cáo JUnit phải nhất quán và mọi ca đều phải đạt. Hub dùng trình đọc XML sẵn có, giới hạn mỗi báo cáo đầu vào và bản tổng hợp ở 8 MiB, chỉ giữ kết quả đã chuẩn hóa cùng mã băm nguồn và báo cáo. Phản hồi được lưu riêng để giữ nguyên kết quả ban đầu.

Công cụ MCP chỉ đọc kết quả trong dự án hiện tại. Người dùng chạy kiểm thử và ghi phản hồi qua CLI.

## Hệ quả

Việc lập kế hoạch và đọc kết quả không cần khóa mô hình, dịch vụ mạng hay thư viện mới. Dự án cung cấp bộ chạy kiểm thử. Chạy từng tệp giúp truy nguyên bằng chứng và giới hạn thời gian, nhưng tăng chi phí khởi động. Lịch sử theo đường dẫn nên tệp đổi tên sẽ có lịch sử mới. Mã băm giúp phát hiện chỉnh sửa ngoài ý muốn, không xác thực tác giả. Chỉ dùng báo cáo trong dự án tin cậy.

Xem [hướng dẫn sử dụng](../guides/QA_WORKFLOW.vi.md).
