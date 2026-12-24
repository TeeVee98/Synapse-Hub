<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
-->

# ADR-0091: Compatibility Matrix Engine (Lõi Pairwise Chuẩn PICT, Quy trình Feature/Sprint & Báo cáo Gọn nhẹ)

- **Status:** Accepted
- **Date:** 2026-12-24
- **Author:** Thế Vị (@TeeVee98)

---

## 1. Bối cảnh

Trước đây, Synapse Hub đi kèm một script pairwise tham lam tối giản dài 179 dòng (`tools/api/pairwise_generator.py`) chỉ có thể liệt kê các tổ hợp 2-way từ các dict tham số thô. Nó thiếu:

1. Giải ràng buộc khai báo (declarative constraint solving, ví dụ: `IF [Browser] = "safari" THEN [OS] IN {"macos", "ios"};`), phát hiện xung đột 3-way, độ mạnh `t`-way, sub-model, seed rows, trọng số (weights), và cô lập giá trị âm (negative-value isolation).
2. Lập kế hoạch đa nền tảng hướng tính năng (feature-driven) trên Web, Mobile App, và Desktop App với yêu cầu phê duyệt bắt buộc từ người dùng trước khi áp dụng quy tắc.
3. Cắt lát ma trận theo từng sprint một cách riêng biệt, có cơ sở gắn liền với các tính năng bị tác động thay vì chạy một danh sách tĩnh tùy tiện.
4. Bộ sinh cấu hình có thể chạy được (`playwright.config.ts`, GitHub Actions, GitLab CI, profile Appium W3C, profile runner Desktop) và báo cáo ma trận pass/fail gọn nhẹ.

Các ràng buộc đóng gói cứng của Hub cũng được áp dụng:
- Không có dependency runtime bên ngoài (`pyproject.toml` `dependencies = []`).
- Ngân sách `tools/TOOL_INDEX.json` là `< 12,288` bytes (hiện tại `11,807` bytes — chỉ còn `481` bytes dự phòng).
- Ngân sách gói NPM `p2` là `<= 800` tệp (hiện tại `793 / 800` — chỉ còn `7` slot dự phòng).
- `tests/core/test_cli_dx_namespaces.py` ghim số lượng alias CLI kế thừa ở mức `77`.

---

## 2. Quyết định

Mở rộng lệnh `agent-qa lab pairwise` hiện có (`tools/api/pairwise_generator.py`) với các lệnh con (`analyze`, `approve`, `sprint`, `emit`, `report`) được hậu thuẫn bởi hai module thư viện nội bộ không phụ thuộc bên ngoài nằm trong `tools/api/`:

1. **`tools/api/_pairwise_core.py` (không dùng `ArgumentParser`):**
   - Bộ phân tích cú pháp DSL ràng buộc đệ quy hạ (recursive-descent) an toàn, hỗ trợ cả cú pháp ngoặc vuông của Microsoft PICT (`IF [OS] = "iOS" THEN [Browser] = "Safari";`) lẫn cú pháp rút gọn không ngoặc vuông (`IF os = "ios" THEN browser = "safari"`), nghiêm cấm `eval`/`exec` và giới hạn độ sâu lồng nhau (`max_depth=32`) cũng như số lượng token (`256`).
   - Bộ giải IPOG có nhận thức ràng buộc và mang tính tất định (deterministic) với quay lui CSP có giới hạn (`node_budget`) để ngăn bẫy xung đột 3-way, phân biệt các cặp không thể mở rộng (`excluded_pairs_count`) với các mô hình không thể thỏa mãn toàn cục (`UnsatisfiableConstraintError`).
   - Hỗ trợ độ mạnh `t`-way, sub-models, trọng số phân xử hòa (tie-break weights), các hàng hạt giống Tier-1 (seed rows), cô lập giá trị âm (tối đa 1 giá trị âm trên mỗi hàng), `rng_seed` tất định, và bộ chuyển đổi tùy chọn `--backend auto|stdlib|pict` sử dụng `shutil.which("pict")`, `tempfile.TemporaryDirectory()`, và `subprocess.run(..., shell=False, timeout=30)`.
   - Quy trình kiểm soát bốn bước:
     - `analyze`: phát hiện stack Web / Mobile / Desktop và các rủi ro tính năng, xuất ra một **đề xuất chưa được phê duyệt** kèm lý do cho từng cell (`why_selected`). Không bao giờ ghi tệp cấu hình.
     - `approve`: tính toán dấu vân tay SHA-256 chuẩn hóa và khóa `.synapse/compat_baseline.json`.
     - `sprint`: cắt lát một baseline đã được phê duyệt chặt chẽ theo các tính năng bị tác động trong một sprint (qua `--features` và/hoặc `--changed-files`), giữ nguyên các cell Tier-1 cho các tính năng bị chạm tới trong khi xoay vòng tất định các cell thứ cấp Tier-2/Tier-3 theo `sha256(sprint_id:cell_id)`.
2. **`tools/api/_compat_io.py` (không dùng `ArgumentParser`):**
   - Bộ phát cấu hình đóng khi lỗi (`emit_configs`, fail-closed): xác minh phê duyệt và tính toàn vẹn SHA-256 chuẩn hóa (`ApprovalRequiredError` -> exit code `2`) trước khi ghi các đầu ra bị giới hạn phạm vi.
   - Mô hình mục tiêu thực thi lai (hybrid execution target model): phân biệt `playwright:webkit` nhanh trên Linux với `native:safari` thật (chỉ `macos`/`ios`), ánh xạ các cell mobile sang `appium:xcuitest` / `appium:uiautomator2`, và ánh xạ các cell desktop sang `desktop:windows` / `desktop:macos` / `desktop:linux` kèm `arch` và `dpi_scale`.
   - Phát sinh `playwright.config.ts` (đặt `project.name = cell.cell_id` cùng `metadata.compatCellId` để cả JUnit XML và Playwright JSON tương quan tin cậy), GitHub Actions YAML được ghim SHA, GitLab CI YAML được ghim image (tag runner tường minh cho các cell không phải Linux), W3C Appium 2.x capabilities (chỉ dùng placeholder `${ENV_VAR}`), `desktop-matrix.json`, và `compat-matrix.md`.
   - Bộ tổng hợp báo cáo pass/fail gọn nhẹ (`aggregate_matrix_report`): tiếp nhận Playwright JSON (suite đệ quy), JUnit XML (`tools.core.safe_xml.safe_fromstring` chống XXE với giới hạn 8 MB), và Appium/generic JSON; áp dụng khử trùng lặp tệp bằng SHA-256, khớp `cell_id` 3 tầng, báo cáo `unmapped_files`, phát hiện `MISSING` cho các cell đã lập kế hoạch nhưng chưa thực thi, `--merge sum|latest` (mặc định `sum`), và `top_failures <= 5`. Đầu ra mặc định là JSON + Markdown nhỏ gọn; bản đồ nhiệt HTML (`--html`) là tùy chọn bật thêm, được thoát ký tự chống XSS, và đạt `MechanicalUIGate` (độ tương phản `>= 4.5:1`).
3. **`tools/api/pairwise_generator.py` (CLI lai):**
   - Giữ nguyên chính xác dòng docstring đầu tiên (tương thích `TOOL_INDEX.json`), các cờ gốc kế thừa (`--params`, `--json`), khóa JSON kế thừa `"total_2way_pairs"`, và các hàm Python kế thừa `generate_all_pairs` / `generate_pairwise` (chấp nhận giá trị vô hướng `str | int | float | bool`).
   - Sử dụng tên biến subparser riêng biệt (`p_analyze`, `p_approve`, `p_sprint`, `p_emit`, `p_report`) và `default=argparse.SUPPRESS` trên các cờ `--json` của lệnh con để `cli_schema_sentinel.py` trích xuất AST sạch sẽ.

---

## 3. Hệ quả

- **Không phình to index/alias:** `TOOL_INDEX.json` tăng thêm `0` bytes, `cli_specs.json` và `docs/CLI_REFERENCE*.md` không cần chỉnh sửa gì, và 77 alias CLI kế thừa vẫn được giữ nguyên vẹn.
- **Dấu chân gói tối thiểu:** Chỉ thêm 2 tệp Python dưới `tools/api/` (NPM `p2` tăng từ `793` lên `795 / 800`, giữ lại 5 slot dự phòng).
- **Không phụ thuộc runtime:** Hoạt động hoàn toàn ngoại tuyến trên macOS, Linux, và Windows đồng thời tùy chọn tăng tốc qua Microsoft `pict` khi được cài đặt cục bộ.
- **Quản trị nghiêm ngặt:** Các đề xuất chưa được phê duyệt và các baseline bị giả mạo không thể phát sinh cấu hình; các cell Tier-1 chưa được thực thi sẽ bị đánh dấu là `MISSING` và làm trượt các cổng chất lượng (quality gates).
