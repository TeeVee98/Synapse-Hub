<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
-->

# ADR-0042: Bằng chứng phát hành cho 7 workflow

- **Trạng thái:** Đã chấp nhận (Đạt chứng nhận DoD)
- **Ngày:** 2026-11-29
- **Quyết định liên quan:** `docs/adr/ADR-0041-seven-workflow-handoffs.md`

## Quyết định

- Thực thi kiểm chứng cả 7 lệnh công khai trên cả bản checkout mã nguồn lẫn bản CLI đã cài đặt. Ma trận nghiệm thu được cấu hình bao phủ Linux, macOS và Windows. Bảng điểm chất lượng (scorecard) chỉ được phép dẫn chiếu các nhánh chạy (lane) có artifact thuộc đúng commit ứng viên.
- `/solo` kiểm tra xác minh điều kiện tiên quyết cho lượt chạy nghiêm ngặt có lọc. `/review` ghi nhận phán quyết theo phạm vi và chặn các ảnh chụp trạng thái đang biến đổi (moving snapshot). `/ship` ràng buộc bằng chứng DoD tái sử dụng với đúng kho mã, ảnh chụp rà soát, chế độ và tầng kiểm tra.
- Một kết quả DoD mang nhãn `SKIPPED` không được tính là bằng chứng DoD. Điểm chuẩn CPU tổng hợp phải tách bạch khỏi bằng chứng kiểm thử tải HTTP thực tế. Kiểm thử HTTP loopback chỉ đo đạc một fixture cục bộ đã đặt tên và chỉ hậu thuẫn cho các tuyên bố thuộc đúng tải công việc đó.
- Giữ nguyên các bản nháp khi thao tác dọn dẹp bị từ chối. Khi lặp lại bước thu hoạch (harvest) cho cùng một nội dung kế hoạch, hệ thống tái sử dụng dữ liệu hiệu chỉnh đã lưu trữ và bản ghi quyết định kiến trúc tương ứng.

## Bằng chứng cục bộ

Bản checkout trên macOS đã chạy thực tế các tiến trình worker pytest cục bộ và fixture HTTP loopback. Cấu hình CI đã định nghĩa sẵn các job Linux và Windows để sinh bằng chứng độc lập khi bản ứng viên chạy trên hạ tầng từ xa.

<!-- closure-id: c14b74ffe3d27ac3fa596164d091f6c6fd887b6ac4da72e6a5e8f8bb8dea151f -->

## Bằng chứng đóng gói

- Đợt rà soát nghiêm ngặt đã phê duyệt trọn vẹn bản ứng viên gồm 31 tệp `3517c28` với không phát hiện lỗi nào và xác thực đầy đủ nguồn gốc `/solo` từ M1–M16.
- Cổng Hub Impact DoD đạt trên bản ứng viên với 10 cổng đạt trực tiếp, 1 cổng đạt heuristic, 0 cổng bị bỏ qua và 255 bài kiểm thử. Các biên nhận milestone ghi nhận riêng kết quả kiểm thử đột biến trực tiếp.
- Gate 10 đo đạc 60 yêu cầu HTTP loopback ở mức đồng thời 4. Độ trễ P95 đạt 15 ms và tỷ lệ lỗi là 0%. Bằng chứng này bao phủ đúng fixture cục bộ.
- Bộ kiểm thử nghiệm thu trên bản CLI đã cài đặt vượt qua trên macOS. Linux và Windows tiếp tục là các nhánh CI đã cấu hình sẵn đang chờ bằng chứng thực thi.
- Hiệu chỉnh kế hoạch ghi lại khoảng commit đã rà soát và lưu trữ một ảnh chụp bộ nhớ (memory snapshot) dưới mã đóng gói (`closure-id`) của quyết định này.

## Theo dõi bổ sung về tính tương thích lệnh trên Windows

- Các cổng Python sinh cho Windows sử dụng đường dẫn trình thông dịch có bọc ngoặc kép của đúng môi trường đã tạo kế hoạch. Nhờ đó hệ thống chọn đúng môi trường ảo đang kích hoạt cho khâu biên dịch, pytest và kiểm định skill. Cần sinh lại cổng sau khi chuyển kế hoạch sang máy có đường dẫn trình thông dịch khác.
- Quy trình `/debug` áp dụng chung cơ chế phân tách tham số Windows cho cả khâu thực thi lẫn phân loại mã thoát pytest. Cơ chế này gỡ bỏ cặp ngoặc kép bao quanh tệp thực thi, bảo toàn dấu gạch chéo ngược nguyên văn, và tra cứu tên tệp thực thi trần từ `PATH` trước khi khởi chạy tiến trình con.
- Bản ứng viên `e9a8b3a` vượt qua các lượt chạy nghiệm thu cục bộ trên Ubuntu 24.04 và Windows 11 với 58 bài test mã nguồn, 23 bài test trên bản cài đặt phía khách hàng và 36 bài test bổ sung trên mỗi máy ảo. Cả ba ca trước đây từng thất bại trên Windows đều đã vượt qua. Các nhánh chạy trên hạ tầng GitHub nằm ngoài phạm vi lượt chạy này.
- Đợt rà soát nghiêm ngặt mới không ghi nhận vấn đề nào và đã xác thực các bằng chứng `/solo` có chữ ký. Lượt kiểm tra Hub Impact cuối cùng trên bản ứng viên đã rà soát vượt qua cả 11 cổng không bỏ qua cổng nào, bao gồm một cổng heuristic.
