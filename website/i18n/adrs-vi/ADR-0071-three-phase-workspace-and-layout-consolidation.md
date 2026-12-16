<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
-->

# ADR-0071: Chuẩn hóa vệ sinh workspace 3 giai đoạn, cô lập `.synapse/runtime/` và hợp nhất bố cục

- **Trạng thái:** Đã chấp nhận (DoD Certified)
- **Ngày:** 2026-12-16
- **Mở rộng:** [ADR-0070: Tách công cụ client thành ba gói cài đặt](./ADR-0070-tools-runtime-profiles.md)

## Bối cảnh

Synapse Hub tích tụ gần 100 mục ngay tầng gốc (gồm rác build/report/lock >530 MB), 425 file `tests/test_*.py` nằm phẳng, hơn 90 dòng loại trừ `!tools/...` thủ công trong `package.json`, và 7 thư mục nhỏ lẻ ở tầng gốc (`standards/`, `testing/`, `automation/`, `test-design/`, `requirement/`, `schemas/`, `integrations/`).

## Quyết định

Áp dụng kiến trúc chuẩn hóa 3 giai đoạn giữ nguyên tương thích ngược:

1. **Giai đoạn 1 — Vệ sinh workspace & cô lập `.synapse/runtime/`:** Bổ sung `tools/core/workspace_hygiene.py` (dọn rác theo allowlist an toàn, kiểm tra `git ls-files`, chống path traversal) và chuyển đường dẫn xuất mặc định của `repo_map`, `decision_log`, `project_state` vào `.synapse/runtime/`.
2. **Giai đoạn 2 — Tổ chức nội bộ `tools/`, đóng gói & `tests/`:** Kiểm soát `package.json` theo ADR-0070, tách công cụ bảo trì nội bộ Hub sang `tools/hub/`, hợp nhất nhóm dependency trong `pyproject.toml`, và phân nhóm toàn bộ 425 file test vào 19 thư mục con theo domain.
3. **Giai đoạn 3 — Hợp nhất thư mục Playbook & Tài liệu:** Gom 7 thư mục nhỏ lẻ vào `playbooks/`, `docs/schemas/`, `templates/ci/` kèm bộ giải đường dẫn hai chế độ `playbook_paths.py`, và tổ chức `docs/` thành `guides/`, `reference/`, `audits/`.
