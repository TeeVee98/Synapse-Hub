<!--
# SPDX-FileCopyrightText: © 2026 Thế Vị (@TeeVee98) <https://github.com/TeeVee98/Synapse-Hub>
# SPDX-License-Identifier: MIT
-->
# ADR-0065 — Tách biệt tỷ lệ báo động giả đo được khỏi kiểm tra smoke

Trạng thái — Đề xuất, chờ đánh giá độc lập trên bộ mẫu (corpus) đầu tiên.

`ADR-0023` đã thiết lập bài kiểm tra smoke nội bộ với các lỗi tổng hợp và ngân sách độ trễ. Các lượt quét bên ngoài chưa gán nhãn chỉ được xem là tín hiệu chẩn đoán. Chỉ những tệp sạch đã qua rà soát mới được tính vào công thức `FP / (FP + TN)`. Ngưỡng chấp nhận phải thấp hơn nghiêm ngặt `2%` cả trên tổng thể lẫn theo từng framework, với độ phủ phát hiện sự kiện (event recall) tối thiểu `95%` và không hồi quy trên cùng tập sự kiện đã gán nhãn. Giữ cố định cấu hình khi so sánh và ghi nhận cặp phiên bản đối chiếu. Các khoảng tin cậy chỉ phản ánh độ bất định do lấy mẫu chứ không thể bao quát hiệu ứng phân cụm theo từng kho mã.

Duy trì nhánh chạy JS không cần Python. Chia sẻ hành vi đồng nhất thông qua các bài test đối chiếu chéo giữa hai engine và cấu hình mang tính bổ sung. Giới hạn phạm vi đối khớp vào lời gọi hàm và thành phần đường dẫn. Hoàn tác đồng thời cả các khóa cấu hình tùy chọn lẫn kiểu dữ liệu sinh tự động nếu hai engine phát sinh sai lệch.
