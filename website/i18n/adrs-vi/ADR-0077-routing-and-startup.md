<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
-->

# ADR-0077 | Giới hạn token từng skill và đo thời gian khởi động theo phiên bản

## Bối cảnh

Khi chỉ giới hạn tổng số token, người dùng khó nhận ra skill nào chiếm nhiều dung lượng. Việc chọn quy tắc, nhận diện công nghệ và lập báo cáo cũng đang nằm chung trong những hàm lớn. Riêng thời gian chạy CLI chưa cho biết khi nào AI agent có thể lấy danh sách công cụ từ MCP.

## Quyết định

Tách riêng việc thu thập dấu hiệu trong dự án, sắp xếp ứng viên, áp dụng giới hạn và lập báo cáo. Khi đọc nội dung skill, bộ ước tính ghi lại chi phí toàn văn. Người dùng có thể đặt một mức trần nguyên dương áp dụng cho từng skill trước khi Hub xét giới hạn tổng.

```shell
python tools/core/rules_router.py . --task-type locator --skill-token-cap 4000 --json
```

Trong Python, dùng `route_rules(..., skill_token_cap=4000)`. Nếu bỏ tùy chọn này, Hub giữ cách chọn cũ. Báo cáo có trường `skill_token_cap` và thông tin từng ứng viên trong `skill_context`.

| Trường | Ý nghĩa |
| --- | --- |
| `body_tokens` | Số token ước tính cho toàn văn trước khi xét giới hạn, kể cả các skill bị loại |
| `source` | `file` khi đọc được tệp, `estimate` khi dùng số ước tính thay thế vì thiếu tệp |
| `decision` | `selected` nếu được giữ, `skill_cap` nếu vượt mức riêng, `total_cap` nếu bị loại do giới hạn tổng |

Nếu skill bắt buộc vượt mức riêng, Hub báo `TokenCapExceededError` kể cả khi dùng `--allow-partial`. Tùy chọn đó chỉ áp dụng cho mức tối thiểu của tổng dung lượng. Khi chưa chỉ định loại tác vụ, Hub chỉ giữ skill chính nếu đủ ngân sách cho toàn văn. Không dùng số token toàn văn để tính chi phí thực tế của nhà cung cấp.

## Đo thời gian khởi động

Chỉ đo những bản mã nguồn hoặc gói Hub đã giải nén mà bạn tin cậy. Mỗi thư mục cần có `package.json` và cả hai chương trình khởi động. Mặc định, công cụ đo bản mã nguồn hiện tại.

```shell
python scripts/benchmark_hub_startup.py --runs 10 --output startup.json ../previous-hub .
```

Mỗi lần đo dùng tiến trình mới, thư mục người dùng và thư mục làm việc tạm, bật chế độ ngoại tuyến và tắt tự động đồng bộ. Với CLI, thời gian tính từ lúc chạy Node đến khi lệnh `--version` kết thúc. Với MCP, thời gian tính từ lúc chạy Python đến khi nhận phản hồi `tools/list` hợp lệ, có ít nhất một công cụ, sau bước khởi tạo qua stdio. Cả hai phải trả đúng phiên bản trong gói. Nếu có lỗi, lệnh trả mã khác 0 và không ghi kết quả dở dang.

Lưu JSON kèm từng bản dựng. Khi so sánh, giữ nguyên hệ điều hành, phiên bản Python và Node cùng số lần đo. Mỗi thư mục có kết quả riêng, kể cả khi trùng phiên bản. P50 và P90 tính theo mili giây bằng phương pháp hạng gần nhất. Bộ nhớ đệm, tải máy và các thư viện đã cài có thể ảnh hưởng kết quả. Thời gian tải gói npm, mở giao diện agent và gọi nhà cung cấp nằm ngoài phép đo.

## Tương thích

Chạy `python -m pytest tests/core/test_host_sync.py` để kiểm tra chuyển từ bản local sang npx rồi quay lại trong thư mục tạm. Codex dùng TOML. Claude Code, Cursor và Windsurf dùng JSON. Với Antigravity, bài kiểm thử đối chiếu plugin, danh mục agent và thông tin quản lý bản cài. Các cấu hình máy chủ khác phải được giữ nguyên. Bộ kiểm thử này không mở ứng dụng thật hoặc truy cập kho gói bên ngoài.
