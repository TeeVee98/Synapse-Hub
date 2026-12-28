<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
-->

# ADR-0091: Động cơ Ma trận Tương thích (Lõi Pairwise chuẩn PICT, Quy trình Tính năng/Sprint & Báo cáo Gọn nhẹ)

- **Trạng thái:** Đã chấp thuận (Accepted)
- **Ngày:** 2026-12-24
- **Tác giả:** Thế Vị (@TeeVee98)

---

## 1. Bối cảnh

Trước đây Synapse Hub chỉ có script pairwise tham lam tối giản 179 dòng (`tools/api/pairwise_generator.py`) để liệt kê tổ hợp 2-way từ dictionary tham số thô. Script này thiếu:

1. Bộ giải ràng buộc khai báo (ví dụ: `IF [Browser] = "safari" THEN [OS] IN {"macos", "ios"};`), phát hiện xung đột 3-way, độ mạnh `t`-way, sub-model, dòng hạt giống (seed rows), trọng số và cô lập giá trị âm.
2. Lập kế hoạch đa nền tảng theo tính năng trên Web, Mobile App và Desktop App kèm bước người dùng phê duyệt bắt buộc trước khi áp dụng quy tắc.
3. Cắt lát ma trận theo từng sprint rõ ràng và có lý do gắn với tính năng chịu tác động thay vì chạy một danh sách tĩnh tuỳ ý.
4. Bộ xuất cấu hình chạy được ngay (`playwright.config.ts`, GitHub Actions, GitLab CI, profile Appium W3C, profile Desktop runner) và tổng hợp báo cáo pass/fail gọn nhẹ.

Các ràng buộc đóng gói cứng của Hub cũng được áp dụng:
- Không có phụ thuộc runtime bên ngoài (`pyproject.toml` `dependencies = []`).
- Ngân sách `tools/TOOL_INDEX.json` là `< 12,288` byte (hiện `11,807` byte — chỉ còn `481` byte dư).
- Khi đưa ra quyết định này, gói npm đã có 793 tệp trên mức tối đa 800 tệp. Theo ADR-0057, giới hạn P2 hiện là 1.200 tệp.
- `tests/core/test_cli_dx_namespaces.py` cố định số lượng alias CLI cũ là `77`.

---

## 2. Quyết định

Mở rộng lệnh `agent-qa lab pairwise` hiện có (`tools/api/pairwise_generator.py`) với các lệnh con (`analyze`, `approve`, `sprint`, `emit`, `report`) được hậu thuẫn bởi 2 module thư viện nội bộ không phụ thuộc bên ngoài trong `tools/api/`:

1. **`tools/api/_pairwise_core.py` (không dùng `ArgumentParser`):**
   - Bộ phân tích DSL ràng buộc đệ quy an toàn, hỗ trợ cả cú pháp ngoặc vuông Microsoft PICT (`IF [OS] = "iOS" THEN [Browser] = "Safari";`) lẫn cú pháp rút gọn (`IF os = "ios" THEN browser = "safari"`), cấm tuyệt đối `eval`/`exec` và giới hạn độ sâu lồng (`max_depth=32`) cùng số token (`256`).
   - Bộ giải IPOG có nhận thức ràng buộc xác định với quay lui CSP có chặn (`node_budget`) để tránh bẫy xung đột 3-way, phân biệt cặp không thể mở rộng (`excluded_pairs_count`) với mô hình vô nghiệm toàn cục (`UnsatisfiableConstraintError`).
   - Hỗ trợ độ mạnh `t`-way, sub-model, trọng số hoà, dòng seed Tier-1, cô lập giá trị âm (tối đa 1 giá trị âm mỗi dòng), `rng_seed` xác định và adapter tuỳ chọn `--backend auto|stdlib|pict` qua `shutil.which("pict")`, `tempfile.TemporaryDirectory()`, `subprocess.run(..., shell=False, timeout=30)`.
   - Quy trình 4 bước có cổng kiểm soát:
     - `analyze`: nhận diện stack Web / Mobile / Desktop và rủi ro tính năng, xuất **đề xuất chưa phê duyệt** kèm lý do cho từng ô (`why_selected`). Không bao giờ ghi tệp cấu hình.
     - `approve`: tính vân tay SHA-256 chuẩn tắc và khoá `.synapse/compat_baseline.json`.
     - `sprint`: cắt lát baseline đã duyệt đúng theo tính năng chịu tác động trong sprint (qua `--features` và/hoặc `--changed-files`), giữ nguyên ô Tier-1 của tính năng chạm tới và xoay vòng xác định ô Tier-2/Tier-3 theo `sha256(sprint_id:cell_id)`.
2. **`tools/api/_compat_io.py` (không dùng `ArgumentParser`):**
   - Bộ xuất đóng an toàn (`emit_configs`): kiểm tra trạng thái phê duyệt và toàn vẹn SHA-256 (`ApprovalRequiredError` → exit code `2`) trước khi ghi đầu ra.
   - Mô hình đích thực thi lai: phân biệt `playwright:webkit` trên Linux với `native:safari` thật (chỉ `macos`/`ios`), ánh xạ mobile sang `appium:xcuitest` / `appium:uiautomator2`, và desktop sang `desktop:windows` / `desktop:macos` / `desktop:linux` kèm `arch` và `dpi_scale`.
   - Xuất `playwright.config.ts` (`project.name = cell.cell_id` và `metadata.compatCellId`), GitHub Actions YAML ghim SHA, GitLab CI YAML ghim image (tag runner rõ ràng cho non-Linux), W3C Appium 2.x capabilities (chỉ dùng placeholder `${ENV_VAR}`), `desktop-matrix.json`, và `compat-matrix.md`.
   - Bộ tổng hợp báo cáo pass/fail gọn nhẹ (`aggregate_matrix_report`): nạp Playwright JSON, JUnit XML (dùng `tools.core.safe_xml.safe_fromstring` chống XXE, giới hạn 8 MB), và Appium/JSON chung; khử trùng tệp theo SHA-256, khớp `cell_id` 3 tầng, báo cáo `unmapped_files`, phát hiện `MISSING`, `--merge sum|latest` (mặc định `sum`), và `top_failures <= 5`. Mặc định xuất JSON + Markdown gọn nhẹ; HTML heatmap (`--html`) là tuỳ chọn, thoát XSS và đạt `MechanicalUIGate` (tương phản `>= 4.5:1`).
3. **`tools/api/pairwise_generator.py` (CLI lai):**
   - Giữ nguyên dòng đầu docstring (`TOOL_INDEX.json`), cờ gốc cũ (`--params`, `--json`), khoá JSON `"total_2way_pairs"`, và hàm Python `generate_all_pairs` / `generate_pairwise`.
   - Dùng tên biến subparser tách biệt (`p_analyze`, `p_approve`, `p_sprint`, `p_emit`, `p_report`) và `default=argparse.SUPPRESS` cho cờ `--json` của subcommand để `cli_schema_sentinel.py` trích xuất AST sạch sẽ.

---

## 3. Hệ quả

- **Không phình chỉ mục / alias:** `TOOL_INDEX.json` tăng `0` byte, `cli_specs.json` và `docs/CLI_REFERENCE*.md` không cần sửa, giữ nguyên 77 alias CLI cũ.
- **Dấu chân gói tối giản:** Chỉ thêm 2 tệp Python trong `tools/api/` (gói NPM `p2` tăng từ `793` lên `795 / 800`, còn dư 5 slot).
- **Không phụ thuộc runtime:** Chạy hoàn toàn ngoại tuyến trên macOS, Linux, Windows và vẫn hỗ trợ tăng tốc qua Microsoft `pict` nếu cài sẵn trên máy.
- **Quản trị chặt chẽ:** Đề xuất chưa phê duyệt và baseline bị sửa đổi không thể xuất cấu hình; ô Tier-1 chưa chạy sẽ hiện `MISSING` và đánh trượt quality gate.
