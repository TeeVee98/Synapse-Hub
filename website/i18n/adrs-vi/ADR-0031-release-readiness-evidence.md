<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
-->

# ADR-0031: Bằng chứng sẵn sàng phát hành xuyên suốt các miền QA

**Trạng thái:** Đã chấp nhận. **Ngày:** 2026-11-27. **Người chịu trách nhiệm quyết định:** Người bảo trì Hub và Trưởng nhóm QA.

## Bối cảnh

Tại mốc kiểm toán cơ sở `7eb7208`, một bộ kiểm thử bắt buộc chỉ toàn các ca bị bỏ qua (skipped) vẫn có thể góp phần tạo nên kết luận đạt (passing verdict). Một tệp tổng kết k6 rỗng cũng có thể vượt qua cổng hiệu năng. Ngoài ra, bản phân phối npm đóng gói cục bộ có thể cài đủ 57 skill trong danh mục nhưng lại bỏ sót 3 workflow skill. Những ghi nhận này ảnh hưởng trực tiếp tới ý nghĩa thực sự của phán quyết phát hành cũng như khả năng tái lập kết quả phía khách hàng.

## Quyết định

Giữ nguyên các trình chạy kiểm thử hiện tại, tên lệnh và chế độ phát triển ngoại tuyến (offline). Đối với các bản ứng viên phát hành (release candidate), bắt buộc phải có bằng chứng tường minh, có đánh phiên bản, được tạo ra từ đúng bản build và môi trường đã chỉ định. Mô hình hóa mỗi kết quả bắt buộc theo ba trạng thái: đạt (`passed`), thất bại (`failed`) hoặc chưa hoàn tất (`incomplete`). Cả kết quả `failed` lẫn `incomplete` ở các hạng mục bắt buộc đều chặn việc cấp chứng nhận. Lưu trữ bằng chứng đi kèm lượt chạy và ghi mã băm (digest) của bằng chứng đó vào bản kê ứng viên (candidate manifest).

Kiểm thử trực tiếp tệp tarball sắp công bố trong một dự án sạch. Phân loại rõ quá trình dò tìm host gốc, chạy trên thiết bị thật, tải trọng trên môi trường staging và kiểm tra khả năng tiếp cận (accessibility) có giám sát theo đúng môi trường nơi từng bằng chứng được quan sát. Sử dụng bộ định danh ổn định cho phiên bản tài liệu, yêu cầu, ca kiểm thử, lượt chạy và bản build để liên kết xuyên suốt từ bằng chứng tới báo cáo gửi khách hàng. Sử dụng SQLite cục bộ dạng tùy chọn để lưu trạng thái worker có khả năng phục hồi cho mô hình điều phối đơn (single-coordinator).

## Phương án thay thế và hệ quả

Một bản vá tối giản cho trình xuất báo cáo (reporter) có thể phát hành trước và giúp thu hẹp phạm vi ảnh hưởng tức thời. Việc tách thành một dịch vụ riêng sẽ làm phát sinh chi phí triển khai và chuyển đổi dữ liệu ngay cả trước khi giai đoạn thí điểm xác nhận nhu cầu thực tế. Mở rộng các nguồn tạo bằng chứng hiện có đòi hỏi thống nhất về định danh, quyền lưu giữ bằng chứng và cách xử lý các quan sát bị thiếu. Người đóng góp làm việc ngoại tuyến vẫn giữ được vòng phản hồi nhanh. Người chịu trách nhiệm phát hành cần cung cấp hạ tầng phù hợp và lưu trữ bằng chứng do con người xác nhận khi tuyên bố chất lượng phụ thuộc vào đó.

## Áp dụng và hoàn tác

Trưởng nhóm phát hành diễn tập cả hai kịch bản — một bản ứng viên đạt và một bản ứng viên chưa hoàn tất — rồi ký xác nhận bảng điểm năng lực (capability scorecard). Từng phần tích hợp có thể hoàn tác độc lập về các điểm kiểm soát (checkpoint) trước đó. Tạm giữ chứng nhận phát hành bất cứ khi nào các quan sát bắt buộc chưa sẵn sàng. Việc chấp thuận chính thức và lập chỉ mục diễn ra trong quá trình triển khai.
