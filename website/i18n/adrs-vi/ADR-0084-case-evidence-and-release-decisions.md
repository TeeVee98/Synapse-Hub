<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
-->

# ADR-0084 — Định danh ca kiểm thử, lịch sử bằng chứng và quyết định phát hành

## Bối cảnh

ADR-0083 đã giới thiệu quy trình lập kế hoạch, thực thi và xem bằng chứng ở cấp tệp cho pytest và Playwright. Khi phân tích JUnit XML, `qa_evidence._case` loại bỏ hậu tố tham số trong ngoặc vuông và `qa_execution._run` hủy XML thô ngay sau khi đọc. Các biến thể tham số cùng tên có thể bị gộp làm một, lần chạy lại có thể che khuất lỗi ở lượt đầu và thời lượng từng ca không được giữ lại để đánh giá độ ổn định hay xếp hạng rủi ro.

## Quyết định

1. **Định danh ca logic có phiên bản (`v1`).** Xác định từng ca bằng mã dự án, engine (`pytest` hoặc `playwright`), đường dẫn tương đối chuẩn hóa, tên suite/class, tên test đầy đủ, token tham số và chỉ số lặp (`repeat_index`). Giữ môi trường (`env`), phiên bản mã (`revision`) và số thứ tự lần thử (`attempt`) ngoài `case_id` để theo dõi cùng ca qua nhiều commit nhưng vẫn tách nhóm đánh giá bên trong `CaseKey`.
2. **Ẩn dữ liệu tham số trước khi rút gọn.** Tính token tham số trước khi cắt nhãn hiển thị. Chấp nhận mã tham số công khai hợp lệ (`id:<safe>`), hoặc băm chuỗi tham số thô bằng HMAC-SHA256 với khóa dự án tại `.synapse/runtime/qa/.identity.key` (`hmac:<20hex>`), chỉ tạo khi ghi dữ liệu. Không lưu tham số thô, log console hay nội dung lỗi. Các thao tác chỉ đọc (`plan`, `review`, `history` không có `--rebuild` và MCP) không được tạo tệp dưới `.synapse/`.
3. **Từ chối trùng lặp không phân biệt và hỗ trợ alias đã duyệt.** Từ chối ca trùng lặp không có thông tin phân biệt hay dấu hiệu retry. Chỉ ánh xạ test đổi tên thông qua bảng alias đã được phê duyệt, không suy đoán theo vị trí hay tên gần giống.
4. **Báo cáo schema 2 bất biến và chỉ mục SQLite có thể dựng lại.** Tiếp tục đọc báo cáo cũ schema 1 ở cấp tệp mà không sửa đổi. Ghi lần chạy mới nguyên tử theo schema 2 kèm siêu dữ liệu (`project`, `env`, `revision`, `producer`, `trust`, `started_utc`, `payload_digest`, `attempts` và `runner_duration_ms`). Đưa dữ liệu đã xác minh vào `.synapse/runtime/qa/history.sqlite3` với khóa chống trùng `(project, revision, run_id, case_id, env, attempt)`, từ chối bản ghi mâu thuẫn và hỗ trợ khôi phục toàn bộ bằng `qa history --rebuild`.
5. **Thống kê độ ổn định không tự chặn và tách biệt quyết định phát hành.** Tính tỷ lệ chập chờn chỉ từ các lượt chạy đầu trong cùng nhóm `(case_id, env, revision, trust)`, hiển thị `support`, số lỗi, số lần đảo trạng thái, khoảng tin cậy Wilson 95%, `p50_ms`, `p95_ms` và `retry_conflicts`. Không tự quarantine hay ẩn test, không để retry đạt xóa lỗi trước đó và giữ tách biệt xếp hạng dự đoán với quyết định phát hành tất định.

## Hệ quả

Các ca có tham số, ca trùng tên khác suite và lượt chạy lại được theo dõi riêng biệt mà không rò rỉ dữ liệu nhạy cảm. Báo cáo cũ schema 1 và MCP chỉ đọc tiếp tục tương thích. Chỉ mục SQLite là dữ liệu dẫn xuất có thể xóa và dựng lại từ báo cáo JSON đã xác minh. Các báo cáo schema 1 cũ không thể khôi phục tham số đã bị bỏ trước đó và vẫn được quản lý ở cấp tệp.

Xem [quy trình kiểm thử](../guides/QA_WORKFLOW.vi.md) và [ADR-0083](ADR-0083-project-qa-workflow.md) để biết cách dùng CLI và các ràng buộc thực thi nền tảng.
