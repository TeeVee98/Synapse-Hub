<!--
SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
SPDX-License-Identifier: MIT
Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
-->

# ADR-0047: Thông báo phát hành an toàn cho người dùng cuối, ranh giới quyền sở hữu và giao thức khóa thuê tách rời

- **Ngày quyết định:** 2026-12-01
- **Trạng thái:** Đã chấp nhận (Đạt chứng nhận DoD)
- **Kế hoạch:** `.synapse/plans/deliver-safe-end-user-release-notifications-veri-2.md`

## Bối cảnh

Khi Synapse Hub phát hành phiên bản mới lên PyPI, npm hoặc GitHub, các bản cài đặt phía người dùng cuối vận hành trên rất nhiều môi trường host khác nhau (`git clone`, `npm -g`, `node_modules` cục bộ của dự án, `npx` tạm thời, `pip`/`pipx`/`uv`, các session hook của Antigravity/Claude, máy chủ MCP, CLI dự phòng Node.js bản địa và tiện ích mở rộng VS Code). Việc tự động nâng cấp âm thầm dưới nền mà không xác minh quyền sở hữu bản cài đặt hay có sự đồng thuận của người dùng dễ dẫn tới ghi đè chỉnh sửa cục bộ, làm hỏng lockfile đã ghim của dự án, trộn lẫn phiên bản host/CLI không tương thích, hoặc làm treo quy trình tương tác vì chờ I/O mạng.

## Quyết định

1. **Bộ đệm dùng chung theo quyền sở hữu và khóa thuê thư mục nguyên tử:**
   - Lưu giữ quan sát phát hành riêng cho từng bản cài đặt tại `~/.agent_memory/update_cache.<sha256[:24]>.json`, định khóa bằng đường dẫn thực đã chuẩn hóa (`realpath`) của thư mục cài đặt sở hữu nó.
   - Điều phối các lượt làm mới đồng thời (TTL 180 giây) và áp dụng cập nhật (TTL 600 giây) xuyên suốt cả runtime Python lẫn Node.js bằng cùng một cơ chế đổi tên thư mục tạm mang tính nguyên tử (`update_cache.<digest>.refresh` và `update_cache.<digest>.apply`) kèm thu hồi có giới hạn theo `mtime`.
2. **Đọc tương tác không chặn và đồng thuận nâng cấp tường minh:**
   - Các điểm vào tương tác (kiểm tra trạng thái CLI, hook `SessionStart`, lệnh `initialize` của MCP, `lint`/`fix`/`doctor` trên Node.js bản địa và `activate` của VS Code) chỉ đọc `ReleaseStatus` cục bộ từ bộ đệm mà không chờ mạng, đồng thời phát ra hướng dẫn nâng cấp ngắn gọn, đã khử trùng lặp.
   - Các tiến trình worker làm mới tách rời chạy hoàn toàn bất đồng bộ với stdio được tách độc lập để tuyệt đối không làm nhiễu JSON-RPC (`stdout`) hay mã thoát tương tác.
   - Cơ chế tự nâng cấp âm thầm chỉ được phép chạy khi người dùng chủ động bật `SYNAPSE_AUTO_UPDATE=1`, dữ liệu bộ đệm còn mới (`not stale`), và bản cài đặt tự sở hữu mình một cách sạch sẽ.
3. **Ranh giới quyền sở hữu cài đặt và độ tin cậy workspace:**
   - Từ chối nâng cấp tự động (`MANUAL_REQUIRED`) đối với `npx` tạm thời, `node_modules` đã ghim trong workspace, cũng như các mục tiêu plugin toàn cục hoặc workspace không thuộc quyền sở hữu, đồng thời chỉ dẫn người dùng chạy đúng lệnh của kênh cài đặt tương ứng thay vì rơi mặc định về `npm install -g`.
   - Cưỡng chế kiểm tra độ tin cậy workspace (`vscode.workspace.isTrusted === false`) trong VS Code và kiểm định an toàn đường dẫn (`_validate_safe_path`) trong tiến trình đồng bộ tài nguyên nền của MCP.
   - Chỉ đồng bộ các skill/bridge/plugin được quản lý thông qua `_OwnedAssets` đã xác minh mã băm cơ sở và các git hook gắn qua `git config` cục bộ (`synapse.setupScript`, `synapse.python`), bảo toàn trọn vẹn các tùy biến riêng của người dùng.

## Hệ quả

- Các máy khách Python, Node.js, MCP, đóng gói và trình soạn thảo dùng chung một hợp đồng bộ đệm/khóa thuê tương thích hoàn toàn với không phụ thuộc bên ngoài nào.
- Thông báo phát hành giữ được tính không xâm lấn, vận hành tất định trong môi trường ngoại tuyến hoặc sau tường lửa, và có thể xác minh trực tiếp trên các gói wheel cùng tarball npm sạch mà không cần thực hiện phát hành thật ra bên ngoài.
