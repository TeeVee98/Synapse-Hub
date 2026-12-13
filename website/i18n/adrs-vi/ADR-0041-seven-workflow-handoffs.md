<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
-->

# ADR-0041: Bằng chứng xác thực tại bảy điểm bàn giao quy trình

- **Trạng thái:** Đã phê duyệt (đạt chứng nhận DoD)
- **Ngày:** 2026-11-29
- **Quyết định liên quan:** `ADR-0035` (`docs/adr/ADR-0035-workflow-evidence-and-workspace-ownership.md`)

## Bối cảnh

Bộ công cụ CLI điều phối quy trình từng phát sinh một số kết quả đánh giá cao hơn bằng chứng thực tế hiện có. Một kế hoạch không có nút song song nào vẫn có thể vượt qua bước kiểm tra phân vùng teamwork. Một điều kiện tiên quyết chưa được định nghĩa vẫn có thể đi qua bước biên dịch solo. Bước review có thể cắt bớt nội dung đầu vào của một file mới mà không báo cáo rằng phạm vi kiểm tra chưa đầy đủ. Ngoài ra, hướng dẫn chuẩn cho review và ship cũng chưa khớp với cổng đóng việc đang triển khai.

## Quyết định

- Chế độ teamwork dựa trên kế hoạch phải kiểm tra sự tồn tại tường minh của các nút song song và tính hợp lệ của tập ghi. Phải xác minh manifest hiện hữu trước khi tạo worktree hay khởi tạo message broker.
- Chế độ solo kiểm tra mọi ID tiên quyết đối chiếu với đồ thị DAG đã biên dịch. Bất kỳ ID không xác định nào đều bị đánh trượt trước khi thực thi mốc.
- Bước review báo cáo rõ số byte đã đọc từ mỗi file văn bản chưa theo dõi (untracked). Nếu xảy ra cắt cụt nội dung, bước phê duyệt bị chặn lại. Bước ship tiếp tục yêu cầu biên lai `APPROVED` đã ký và còn hiệu lực. Bước review có thể trả mã thoát 0 kèm trạng thái `APPROVED_WITH_NOTES`.
- Bước debug thực thi các lệnh lặp lại ngay trong dự án đích, đồng thời chỉ rõ trường hợp thiếu dữ liệu quan sát và lỗi trình chạy. Quy trình manual báo cáo các trường bảng kiểm không xác định.
- Công cụ scaffold tự động chọn các cổng kiểm định Python và skill, đồng thời đánh dấu rõ những tạo tác cần một câu lệnh xác minh tường minh.

## Kiểm chứng

Fixture CLI công khai chạy trên một kho Git dùng một lần. Nó kiểm tra tính mới của biên lai bàn giao từ review sang ship, bước biên dịch kế hoạch, kết quả có cấu trúc từ các nhánh quy trình, và việc bảo toàn nguyên vẹn biên lai đã ký cùng bản nháp sau một lần chạy thử ship bị chặn. Bằng chứng hoàn tất của worker và các cổng chất lượng toàn kho mã được ghi nhận tách biệt.

## Bằng chứng đóng nhiệm vụ

- Bản triển khai tại commit `8e2ca13` đạt 188 bài kiểm thử hồi quy. Phiên review chặt đã phê duyệt toàn bộ 14 đường dẫn thay đổi với 0 phát hiện lỗi và xác minh đủ tám biên lai Red theo mốc.
- Cổng Impact DoD thoát mã 0 trên một bản checkout Git độc lập. Chín cổng đạt trực tiếp, độ nhạy assertion đạt theo heuristic trong lượt chạy đó, và cổng hiệu năng ghi nhận bỏ qua do không có tạo tác kiểm thử tải. Các lượt chạy theo mốc vẫn giữ đầy đủ bằng chứng đột biến trực tiếp.
- Phiên chạy ship đã xác minh diff staged đã ký và thu hoạch dữ liệu hiệu chuẩn trước khi dọn dẹp. Cả 12 đường dẫn ngoài ADR đều khớp kế hoạch; tỷ lệ trôi lệch file và chữ ký đều bằng 0.
