<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
-->

# ADR-0078 | Ổn định vận hành

## Bối cảnh

Khi tiến trình giữ kết nối stdio dừng, agent mất kết nối. Chạy lại một lệnh có thể ghi dữ liệu hai lần. Chạy lại toàn bộ quy trình phát hành cũng có rủi ro tương tự khi kho đã nhận gói.

## Quyết định

Với stdio trên Python, tiến trình giám sát giữ kết nối với agent và mở một tiến trình xử lý khi cần. Sau lỗi, yêu cầu tiếp theo có thể khôi phục phiên bằng thông tin khởi tạo và phiên bản giao thức đã thống nhất. Lệnh bị gián đoạn trả lỗi kèm mã yêu cầu ban đầu. Hãy kiểm tra kết quả thực tế trước khi gửi lại. Thời hạn phản hồi là 300 giây. Hub cho phép tối đa ba lần khởi động trong 60 giây. Nếu agent ngắt kết nối hoặc tiến trình giám sát dừng, agent vẫn phải kết nối lại. HTTP, ứng dụng nhúng và bản thực thi độc lập giữ cách vận hành cũ.

Hub chỉ tính những skill được chọn đủ toàn văn. Khi chưa chỉ định loại tác vụ, Hub loại skill chính nếu không còn đủ ngân sách. Quy tắc báo lỗi hoặc cho phép vượt mức tối thiểu bắt buộc vẫn giữ nguyên.

Trên Windows, ba bộ đo thời gian khởi động và độ trễ npm chạy một lần ở phân đoạn đầu tiên trước khi chạy song song. Cả hai phân đoạn đều loại các bộ này khỏi nhóm chạy song song. Ngưỡng đánh giá giữ nguyên.

## Khôi phục phát hành

Nếu lần chạy đầu tiên khi đẩy thẻ phiên bản ổn định thất bại, Hub kiểm tra công việc xác nhận chất lượng, kho mã, mã commit của thẻ và trạng thái mới nhất. Hub chỉ yêu cầu chạy lại một công việc nếu có đúng một lỗi chuẩn bị thuộc danh sách cho phép và bước xuất bản chưa chạy. GitHub có thể chạy lại các công việc phụ thuộc. Quy trình lấy quy tắc từ nhánh mặc định và giữ nguyên thẻ.

Cần xem lại lần chạy gốc nếu lỗi dựng gói, chưa rõ kết quả xuất bản, có nhiều lỗi hoặc đã thử lại mà vẫn thất bại. Đối chiếu phiên bản và mã kiểm tra trên kho trước khi tiếp tục. Nếu thư viện không còn trên kho, hãy sửa bằng commit mới và giữ nguyên thẻ đã phát hành.

## Kiểm tra

Chạy `python -m pytest tests/core/test_operational_stability.py tests/mcp/test_mcp_unified_server.py tests/report/test_release_recovery.py`. Kiểm thử dùng tiến trình tạm và mô phỏng yêu cầu tới GitHub.
