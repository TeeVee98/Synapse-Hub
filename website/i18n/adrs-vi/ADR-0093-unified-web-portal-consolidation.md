<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
-->

# ADR-0093: Unified Web Portal Consolidation & Legacy Template Retirement

- **Trạng thái:** Đã chấp thuận (Accepted)
- **Ngày:** 2026-12-26
- **Người quyết định:** Các Maintainer của Synapse Hub (`Thế Vị (@TeeVee98)`)
- **Liên quan:** [ADR-0059](ADR-0059-cli-dx-stratification-init-wizard-and-roi-dashboard.md), [ADR-0068](ADR-0068-pr-annotations-sarif-docs-site-and-homebrew-tap.md), [ADR-0071](ADR-0071-three-phase-workspace-and-layout-consolidation.md)

## Bối cảnh (Context)

Synapse Hub đã tích lũy nhiều bề mặt web (web surface) chồng chéo qua các bản phát hành trước đó:
- Unified Observability Portal (`tools/dashboard/serve_dashboard.py`),
- QA Mission Control tương tác cổ điển (`tools/contrib/ui_server.py` + `templates/ui/index.html`),
- Trang Welcome HTML độc lập (`tools/contrib/welcome_page.py` + `templates/welcome.html.tmpl`),
- Các file HTML tĩnh được kết xuất sẵn (pre-rendered) trong `reports/` (`WELCOME.html`, `PROJECT_DASHBOARD.html`, `EXECUTIVE_ROI_DASHBOARD.html`) vẫn mang nội dung "10 Quality Gates" lỗi thời song song với portal 11 gate động.

Việc duy trì các template HTML/CSS/icon riêng biệt đã gây ra tình trạng lệch số lượng gate (gate-count drift), tăng chi phí đồng bộ thiết kế (design-sync overhead), và đẩy ngân sách P2 của gói npm vượt quá giới hạn (`802/800` file sau commit `9b3820eb`).

## Quyết định (Decision)

Áp dụng **Nhánh B: Ba Bề mặt UI Không Chồng chéo + Các Adapter Tương thích Tinh gọn (Branch B: Three Non-Overlapping UI Surfaces + Thin Compatibility Adapters)**:

1. **Tài liệu Công khai (Public Documentation):** Trang tài liệu VitePress (`website/`).
2. **Ứng dụng Tương tác Chính (Primary Interactive App):** Ứng dụng desktop Synapse Studio (`desktop/`).
3. **CLI Web Portal & Xuất Offline:** Một Unified Observability Portal duy nhất (`tools/dashboard/serve_dashboard.py`) tích hợp tab Executive ROI (`tab-roi`, các helper được đặt tại `tools/contrib/roi_history_analyzer.py` và re-export qua `tools/dashboard/__init__.py`) cùng tính năng xuất offline thành một file duy nhất (`--export <path> --mode hub|target|roi --lang vi|en`).
4. **Import Phi chu trình Nghiêm ngặt (Strict Acyclic Imports):** Giữ chiều phụ thuộc nghiêm ngặt theo thứ tự `dashboard_generator -> serve_dashboard -> tools.dashboard -> roi_history_analyzer`.
5. **Adapter Tương thích Ngược trong 1 Chu kỳ Phát hành (1-Cycle Backward-Compatible Adapters):**
   - `tools/contrib/ui_server.py` phục vụ HTML của Unified Portal theo mặc định tại `/` và `/index.html`, ủy quyền các route tương tác của portal một cách mạch lạc sang `DashboardHTTPHandler`, giữ lại các route legacy `/api/status`, `/api/trends`, `/api/run`, `/reports/*` (ràng buộc loopback với cơ chế phòng vệ path-traversal và CORS), đồng thời xử lý `--portal` như một alias không tác vụ (no-op) đã deprecated và phát cảnh báo trên `stderr`.
   - Chế độ Hub của `tools/contrib/dashboard_generator.py` ủy quyền sang `export_unified_portal_html` (chế độ Target giữ nguyên) và phát thông báo deprecation trên `stderr`; chế độ ROI phát thông báo deprecation trong khi vẫn duy trì logic tạo ROI HTML hiện có.
   - `tools/contrib/welcome_page.py` ủy quyền `generate_welcome_html` sang HTML tổng quan của Unified Portal, đồng thời giữ nguyên `is_first_run`, `mark_first_run_completed`, `write_welcome_page`, và `--wizard`.
6. **Loại bỏ Template Trùng lặp & Báo cáo Lỗi thời:** Xóa bỏ `templates/ui/index.html`, `templates/welcome.html.tmpl` (cùng các mục khai báo của chúng trong `scripts/sync_design.py` và `scripts/sync_icons.py`), cũng như các file lỗi thời `reports/{WELCOME,PROJECT_DASHBOARD,EXECUTIVE_ROI_DASHBOARD}.html`, khôi phục ngân sách gói npm P2 về mức `800/800` file mà không cần sửa đổi `package.json`.

## Hệ quả (Consequences)

- **Tích cực:** Nguồn chân lý duy nhất (single source of truth) cho telemetry 11-gate động và tính minh bạch nguồn gốc dữ liệu trung thực (`LIVE_ARTIFACT` / `UNVERIFIED`); tích hợp tab Executive ROI; ngân sách file npm chính xác ở mức `800/800`; loại bỏ hoàn toàn các chu trình import kiến trúc (zero architectural import cycles); không có hồi quy đối với các bên gọi CLI/Python legacy trong suốt chu kỳ deprecation.
- **Tiêu cực / Đánh đổi:** Các adapter legacy vẫn tồn tại trong một chu kỳ phát hành lớn (major release cycle) và phát thông báo deprecation trên `stderr` trước khi bị loại bỏ hoàn toàn.
- **Các Gate Kiểm tra (Verification Gates):** `arch_boundary_guard.py` (`0` chu trình), `npm_package_budget_sentinel.py` (`<= 800` file), `cli_schema_sentinel.py` (`0` sai lệch), `check_version_sync.py` (`31/31` khớp), `sync_design.py --check`, `sync_icons.py --check`, và kiểm thử đột biến động trực tiếp (live dynamic mutation testing >= `80%`) trên `tools/contrib/roi_history_analyzer.py`.
