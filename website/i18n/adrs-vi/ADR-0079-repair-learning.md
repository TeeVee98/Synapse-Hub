<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
-->

# ADR-0079 — Học từ kết quả sửa lỗi

## Bối cảnh

Trước đây, Hub lưu ghi chú khi sửa thành công và chỉ ghi nhận lần thử cuối khi hết lượt mà vẫn thất bại. Khi tra cứu, Hub có thể đề xuất lại chính cách sửa mà nó liệt kê là đã thất bại.

## Quyết định

Hub lưu kết quả vào `.synapse/cache.db` của từng dự án. Vòng sửa lỗi ghi nhận từng lần kiểm thử có kết luận rõ ràng. Lỗi sinh bản sửa, ngoại lệ và kết quả sai định dạng đều không được tính. Hàm kiểm thử cần báo ngoại lệ khi gặp lỗi hạ tầng và trả về giá trị đúng hoặc sai kèm thông báo khi có kết luận. Một lần kiểm thử đạt chỉ xác nhận tình huống đã chạy.

Sau khi kiểm thử, bạn cũng có thể tự báo kết quả. Dùng lại mã lượt chạy khi gửi lại cùng một báo cáo. Hub chỉ tính một lần cho mỗi tổ hợp ngữ cảnh, bản sửa và mã lượt chạy. Hub từ chối báo cáo mâu thuẫn. Mỗi lần kiểm thử mới cần mã riêng.

```bash
synapse-hub lab heal feedback --error "ReceiptGridError after 3s" --module Grid --patch "readTotal()" --outcome pass --run-id ci-184
synapse-hub lab heal query --error "ReceiptGridError after 1s" --module Grid --json
```

Nếu lần chạy kế tiếp thất bại, lặp lại lệnh đầu với `--outcome fail --run-id ci-185`. Hub sẽ ngừng đề xuất cách sửa đó cho đến khi có lần kiểm thử đạt mới. Bản ghi cũ từ `record-failed` vẫn chặn gợi ý tương ứng. Kết quả hiện tối đa mười cách sửa thất bại và dùng toàn bộ danh sách để lọc. Agent có thể gọi MCP `query_memory_cache` với `error_signature` và `module_name` (mặc định là `GLOBAL`). Dùng cùng `page_context` khi sửa lỗi và chẩn đoán.

## Hệ quả

- Hub đối chiếu đúng mô-đun và lỗi sau khi chuẩn hóa số dòng và khoảng thời gian đứng sau từ “after”. Hub xếp hạng theo `(số lần đạt + 1) / (tổng số lần thử + 2)`. Khi bằng điểm, Hub ưu tiên số lần kiểm thử tự động đạt, sau đó ưu tiên kết quả mới hơn. Điểm này dùng để xếp hạng, chưa được hiệu chỉnh thành xác suất. Lượt tra cứu không tăng điểm.
- Bảng kết quả lưu mã băm của ngữ cảnh lỗi và mã lượt chạy. Nội dung bản sửa được lưu dưới dạng văn bản. Không đưa bí mật vào báo cáo. Bộ lọc từ chối một số mẫu thông tin xác thực phổ biến và bản sửa vượt quá 4.096 byte UTF-8. Các ghi chú cũ được lưu riêng.
- Hub bỏ qua kết quả từ 90 ngày trở lên. Lần ghi mới xóa kết quả hết hạn và chỉ giữ tối đa 2.048 bản ghi. Các kết quả này không được đưa vào bộ nhớ chung hoặc tệp xuất. Với nhiều dự án trong cùng kho Git, hãy đặt `SYNAPSE_PROJECT_ROOT` trỏ đến đúng thư mục dự án trước khi khởi động. Nếu đang dùng bộ nhớ chung hoặc đường dẫn tùy chỉnh, đặt `--local` trước `query` để đọc kết quả cục bộ.
- Đặt `SYNAPSE_REPAIR_LEARNING=0` để tắt ghi và đọc kết quả. Các gợi ý từ bộ nhớ cũ vẫn dùng được. Hub không huấn luyện lại mô hình và không tự chạy mã gợi ý. Hãy xem lại và kiểm thử trước khi áp dụng.
- Chạy `python -m pytest tests/core/test_repair_learning.py tests/core/test_repair_replay.py` để kiểm tra hành vi tra cứu trên các tình huống mô phỏng.
