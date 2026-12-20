<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
-->

# ADR-0080 | Hướng dẫn Codex và quyền quản lý tệp của skill

## Bối cảnh

Tại phiên bản e09e041b, khối hướng dẫn toàn cục của Codex chứa toàn bộ mẫu dùng cho dự án khách.
Hub còn nạp quy tắc riêng của dự án. Bản cài đầy đủ có 58 gói. Mỗi thư mục có thể chứa cả
phần chỉnh sửa và tệp riêng của người dùng. Chỉ biết tên gói thì chưa đủ để xác định tệp được phép gỡ.

## Quyết định

Giữ hướng dẫn đầy đủ làm mặc định. Cho phép chọn bản rút gọn ở cấp toàn cục và giữ quy tắc dự án riêng.
Hiển thị phần thay đổi do Hub quản lý, kiểm tra dữ liệu gốc, sao lưu riêng và giữ nguyên các byte
bên ngoài khối. Dừng nếu dấu mốc không rõ ràng, khối đã bị sửa hoặc đích là liên kết.
Chỉ gỡ tệp thông thường còn khớp với bản đã cài. Giữ lại phần chỉnh sửa và tệp chưa xác định
nguồn gốc, đồng thời báo xung đột. Yêu cầu gọi đích danh ship hoặc teamwork vẫn phải tuân thủ
quyền đã cấp. Gợi ý chọn model giữ nguyên cấu hình mặc định của nhà cung cấp.

## Kiểm tra và khôi phục

Trong mã nguồn Hub, chạy `python3 -m pytest -q tests/core/test_host_sync.py tests/core/test_codex_global_rules.py
tests/core/test_setup_project_deep.py`. Xem trước bằng
`python3 tools/core/host_sync.py --hosts codex --codex-rules compact --dry-run --json`.
Sau khi kiểm tra, dùng `--expected-digest` với giá trị trả về để áp dụng.
Để quay lại, xem trước chế độ full và dùng mã băm mới. So sánh bản sao lưu với tệp hiện tại
trước khi khôi phục thủ công. Xử lý riêng từng tệp đã chỉnh sửa.

Chỉ so sánh các lần chạy độc lập, khớp điều kiện và đã loại thông tin nhạy cảm.
Yêu cầu cùng bằng chứng hoàn thành, không có hành động vượt quyền và không mất dữ liệu.
Muốn đổi mặc định cần đánh giá cả hành vi thực tế. Ghi rõ khi thiếu số liệu sử dụng hoặc thử nghiệm chưa đủ.
