<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
-->

# ADR-0082 — Tra cứu lệnh bằng tiếng Việt và tiếng Anh

## Bối cảnh

Trước đây, người dùng phải biết lệnh thuộc nhóm nào để tra cứu đúng cách dùng. Nhập `help verify` chỉ hiện trợ giúp chung. Khi thiếu Python, phần trợ giúp Node.js có giới thiệu chức năng tìm kiếm nhưng bỏ qua từ khóa.

## Quyết định

Dùng chung danh mục `tools/core/cli_specs.json` để lấy tên lệnh, bí danh, ví dụ, mô tả song ngữ, cụm từ tìm kiếm và ba lộ trình bắt đầu. Python và Node.js chỉ tải thông tin chi tiết khi cần và không chạy lệnh đang được tra cứu.

- Chạy `synapse-hub help --start --lang vi` để xem lộ trình kiểm thử tự động, kết nối trợ lý AI và kiểm thử thủ công. Thay đường dẫn mẫu trước khi thực thi lệnh.
- Dùng `synapse-hub help lab heal` hoặc `synapse-hub help jira` để tra cứu chính xác lệnh hoặc bí danh. Nếu không có lệnh trùng khớp, chế độ văn bản có thể gợi ý tên gần đúng và trả mã thoát 2. Hub không tự chạy lệnh gợi ý.
- Dùng `synapse-hub help --search "xuat excel"` để tìm theo mức độ phù hợp. Thêm `--group` để giới hạn nhóm cho cả kết quả và gợi ý sửa lỗi chính tả. Tìm kiếm bỏ qua chữ hoa, khoảng trắng thừa và dấu tiếng Việt. Nếu không có kết quả, chế độ JSON trả danh sách rỗng và mã thoát 0.
- Thêm `--json` để nhận danh sách lệnh hoặc lộ trình. Mỗi kết quả tra cứu lệnh gồm tên chuẩn, nhóm lệnh, lĩnh vực, bí danh, mô tả theo ngôn ngữ đã chọn và ví dụ. Nếu tên lệnh không hợp lệ, kết quả là danh sách rỗng và mã thoát 2.

## Hệ quả

Hai môi trường dùng chung dữ liệu. Kiểm thử tích hợp đối chiếu kết quả tra cứu có cấu trúc và xác nhận các ví dụ thiết lập chỉ được hiển thị. Gợi ý sửa lỗi chính tả có thể khác nhau giữa hai môi trường. Khi tra cứu bằng Node.js, bạn vẫn cần Python 3.10 trở lên để thực thi các lệnh yêu cầu Python.
