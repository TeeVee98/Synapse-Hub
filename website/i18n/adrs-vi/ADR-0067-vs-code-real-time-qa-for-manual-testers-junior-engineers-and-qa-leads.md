<!-- closure-id: 595035716ab2a57471b61e64f102ac99d64f70dbe470bc166980d8f4e9e4045e -->
<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
-->

# ADR-0067: QA thời gian thực trên VS Code cho manual tester, kỹ sư junior và QA lead

- **Trạng thái:** Đã phê duyệt (đạt chuẩn DoD)
- **Ngày:** 2026-12-13
- **Kế hoạch nguồn:** `vs-code-real-time-qa-and-lsp-for-junior-testers.md`
- **Người quyết định:** Synapse Hub Autonomous Agent Core & đội ngũ kỹ thuật

---

## Bối cảnh

Manual tester và kỹ sư junior cần được hướng dẫn trực tiếp ngay trong lúc biên soạn đặc tả kiểm thử. QA lead cần theo dõi xu hướng ở cấp toàn bộ bộ kiểm thử kèm dấu hiệu rõ ràng về độ mới của dữ liệu. Xem [ADR-0066](/vi/adr/ADR-0066-vscode-realtime-qa) để nắm rõ mô hình runtime và cơ chế tin cậy workspace.

## Quyết định

Sử dụng thông báo LSP có đánh phiên bản và vùng vị trí theo mã hóa UTF-16. Hủy bỏ các kết quả trả về muộn sau khi tệp thay đổi, đóng lại hoặc chuyển workspace. Chạy các kiểm tra cục bộ khi Python không khả dụng hoặc workspace chưa được tin cậy, đồng thời giữ cơ chế dự phòng hoàn toàn độc lập với việc thực thi mã trong workspace. Một thao tác Page đơn lẻ không thể thỏa mãn quy tắc xác minh. Bảo toàn các tham số chờ được tính toán động và đưa ra hướng dẫn khi thao tác sửa tự động có nguy cơ làm mất hiệu ứng phụ.

Chạy màn hình tổng quan và trình hướng dẫn cấu hình CI thông qua bộ thực thi đáng tin cậy. Tách biệt số liệu tổng hợp cấp dự án khỏi các phát hiện tại trình soạn thảo hiện tại. Xem trước các tệp được sinh ra trước khi áp dụng cấu hình. Đóng gói runtime Python kèm mã băm tệp để phục vụ kiểm tra ngoại tuyến.

## Cài đặt và xác minh

Một client npm trống cài đặt 12 skill lõi và bảy quy trình. Hồ sơ đầy đủ (`full`) cài đặt 51 skill miền cùng bảy quy trình đó. Cơ chế nhận diện framework loại trừ các cây thư mục phụ thuộc. Trình sinh Auto-Sanity tùy chọn chỉ duy trì ở bản mã nguồn. Gói npm đã chạm mức 500 tệp, không còn dư địa cho tệp bổ sung dưới giới hạn hiện hành.

Gói VSIX sau khi cài đặt đã vượt qua ba hồ sơ cô lập trên Antigravity IDE với VS Code API 1.107.0. Độ trễ P95 ở trạng thái ấm đạt 220.3 ms trên 100 thao tác chỉnh sửa. Trên bản VSIX giải nén, toàn bộ 384 ca kiểm thử được sinh ra cho kết quả khớp nhau giữa cả hai bộ phân tích. Các số đo này áp dụng trên máy chủ thử nghiệm và tập mẫu đã đánh giá.

## Diễn giải kết quả hiệu chuẩn tự động

Trình thu hoạch kế hoạch so sánh tên theo đúng từng ký tự. Các thao tác xuất bản chẩn đoán, khắc phục, bảng điều khiển và trình hướng dẫn dự kiến đã được triển khai dưới tên `LiveDiagnostics.publish`, `SynapseQuickFixProvider.provideCodeActions`, `Dashboard.refresh` và `initWizard`. Bộ phân tích Python giữ nguyên ba tham số vị trí và bổ sung hai tham số tùy chọn chỉ nhận theo từ khóa (keyword-only) cho chính sách workspace. Đợt đánh giá theo giai đoạn không ghi nhận điểm gọi bị gãy nào. Bộ lọc phân phối nằm trong tập ghi của M12. Chính lượt chạy xác minh đã sinh ra bản cập nhật trạng thái dự án.

## Hiệu chuẩn kế hoạch và phân tích độ trôi

- **Điểm chính xác tệp kế hoạch (Plan File Accuracy Score):** 95.6%
- **Tỷ lệ trôi tệp kế hoạch (Plan File Drift Ratio):** 0.044
- **Điểm chính xác hợp đồng ngữ nghĩa (Semantic Contract Accuracy Score):** 16.7%
- **Tỷ lệ trôi hợp đồng ngữ nghĩa (Semantic Contract Drift Ratio):** 0.833
- **Điểm chính xác tổng hợp (Composite Plan Accuracy Score):** 56.1%
- **Các tệp ngoài kế hoạch (2):** `editors/vscode/.vscodeignore`, `project_state.json`
