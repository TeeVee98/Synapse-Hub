<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
-->

# ADR-0094 · Nén ngữ cảnh sạch, bộ phân tách shell, bộ lọc TOML và cổng hồi quy tìm kiếm

- **Trạng thái** Đã chấp nhận
- **Ngày** 31/12/2026
- **Người quyết định** Nhóm bảo trì Synapse Hub, Thế Vị (@TeeVee98)
- **Tài liệu liên quan** [ADR-0071](ADR-0071-three-phase-workspace-and-layout-consolidation.md), [ADR-0081](ADR-0081-rattle-inspired-contracts-native-accel-and-formal-skill.md), [ADR-0086](ADR-0086-harness-governance-and-federation.md) và [ADR-0093](ADR-0093-unified-web-portal-consolidation.md)

## Bối cảnh

Đợt rà soát kiến trúc đối chiếu Synapse Hub với năm dự án mã nguồn mở gồm `rtk-ai/rtk` (`Apache-2.0` và `BUSL-1.1`), `mksglu/context-mode` (`ELv2`), `jgravelle/jcodemunch-mcp` (`Dual-Use v1.3`), `Digital-Threads/token-pilot` (`MIT` khai báo trong README) cùng `jgravelle/jdocmunch-mcp` (`Dual-Use`).

Các điều khoản `BUSL-1.1`, `ELv2` và `Dual-Use` không tương thích với giấy phép MIT của Synapse Hub. Mọi cải tiến cần chạy ngoại tuyến bằng thư viện chuẩn Python 3.10+ mà không thêm thư viện bên ngoài hay kéo tải từ mạng.

## Quyết định

Nhóm triển khai hoàn toàn theo hướng clean-room bằng Python 3.10+ stdlib ngay trong các mô-đun sẵn có theo bốn đợt `M1` đến `M10`, giữ mặc định tương thích ngược và giữ schema Meta-Tool MCP ở mức `273` token.

1. **Đợt 1 (`M1`–`M3`)**: Thêm nén đường dẫn `@N=prefix/` có cơ chế quay về JSON khi tiết kiệm dưới 15%, gắn nhãn rõ `savings_basis` khi đo token ngoại tuyến, thêm bộ lọc TOML 8 bước kèm 8 bộ lọc QA mặc định và drop-in `.synapse/filters/*.toml`, đọc luồng byte UTF-8 chịu lỗi, trích xuất báo cáo JSON của Playwright/Vitest, cùng bộ phân tách shell bảo thủ 5 trạng thái (`deny > defer > ask > allow > default`).
2. **Đợt 2 (`M4`–`M6`)**: Đóng kẽ hở bỏ qua ngưỡng ở lệnh đọc mặc định `limit=2000`, thêm ngưỡng thích nghi và tóm tắt 3 tầng fail-open, cảnh báo ngân sách phản hồi của subagent, tự phục hồi SQLite khi giữ quyền duy nhất, lưu trữ nguyên vẹn tệp WAL mồ côi vào `orphan-<UTC>/`, kiểm tra `sources:` cũ trong frontmatter, chấm điểm nén bằng số nguyên `bit_length()`, chọn khối nguyên vẹn bằng MMR và thêm `read_diff` dựa trên SHA-256.
3. **Đợt 3 (`M7`–`M9`)**: Thêm phán quyết an toàn xóa bất đối xứng cùng bộ quét định danh bỏ qua chú thích/chuỗi/import cho Python, TypeScript/JavaScript (xử lý regex literal) và Groovy; thêm lệnh `discover` và `heal mine-corrections`; thêm đóng gói ngữ cảnh theo tác vụ, xuất OpenAPI theo tag và lọc MDX an toàn ngoài khối mã.
4. **Đợt 4 (`M10` và nối dây vận hành)**: Thêm chế độ `read_only_default` (ưu tiên cờ CLI > biến môi trường > `synapse.config.json::context_runtime`), xác minh bijection 1-1 `SHA256SUMS` chống symlink trong `package_release.py`, và gắn cổng hồi quy `nDCG@5 >= 0.95` tự động vào Gate 11.

## Hệ quả và cách kiểm tra

Toàn bộ nâng cấp giữ nguyên giấy phép MIT, không thêm dependency mới, không phá vỡ caller cũ và ghi nhận đầy đủ nguồn tham khảo ý tưởng tại mục 75–79 trong `NOTICE`.

Mã Python chuẩn hóa kiểu chặt cho `mypy`, bộ phân tích stdlib ưu tiên tính di động thay cho tốc độ Rust, và các chế độ nghiêm ngặt chỉ bật khi người dùng chọn qua cấu hình hoặc cờ lệnh.

Cần xem xét lại nếu thời gian xử lý AST hoặc nén log vượt `200ms` ở P95 trên transcript lớn hơn `50 MB`. Kiểm chứng bằng `verify_all.py --mode hub --parallel`, `cli_schema_sentinel.py --check --check-cli-metadata --check-cli-docs`, `pytest` và `agent-qa review --strict-solo`.
