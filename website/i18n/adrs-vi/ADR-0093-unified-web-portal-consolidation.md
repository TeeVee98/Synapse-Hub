<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
-->


# ADR-0093 · Hợp nhất các bảng điều khiển web của Synapse Hub

- **Trạng thái** Đã chấp nhận
- **Ngày** 26/12/2026
- **Người quyết định** Nhóm bảo trì Synapse Hub, Thế Vị (@TeeVee98)
- **Tài liệu liên quan** [ADR-0059](ADR-0059-cli-dx-stratification-init-wizard-and-roi-dashboard.md), [ADR-0068](ADR-0068-pr-annotations-sarif-docs-site-and-homebrew-tap.md) và [ADR-0071](ADR-0071-three-phase-workspace-and-layout-consolidation.md)

## Bối cảnh

Các phiên bản trước của Synapse Hub duy trì nhiều trang có chức năng trùng nhau. Cổng giám sát dùng `tools/dashboard/serve_dashboard.py`. Trang điều hành QA dùng `tools/contrib/ui_server.py` và `templates/ui/index.html`. Trang chào mừng dùng `tools/contrib/welcome_page.py` và `templates/welcome.html.tmpl`.

Các báo cáo tĩnh `WELCOME.html`, `PROJECT_DASHBOARD.html` và `EXECUTIVE_ROI_DASHBOARD.html` trong `reports/` vẫn ghi 10 cổng kiểm tra dù hệ thống đã có 11 cổng. Việc duy trì riêng từng bộ HTML, CSS và biểu tượng khiến nội dung dễ lệch nhau. Sau bản sửa đổi `9b3820eb`, gói npm có 802 tệp, vượt giới hạn P2 là 800 tệp.

## Quyết định

Nhóm chọn phương án B và phân định trách nhiệm cho ba giao diện.

1. Trang VitePress trong `website/` cung cấp tài liệu công khai.
2. Synapse Studio trong `desktop/` là ứng dụng tương tác chính.
3. Cổng giám sát thống nhất trong `tools/dashboard/serve_dashboard.py` phục vụ CLI và xuất báo cáo HTML ngoại tuyến. Tab `tab-roi` dùng các hàm từ `tools/contrib/roi_history_analyzer.py`, được xuất lại qua `tools/dashboard/__init__.py`. Lệnh `--export <path> --mode hub|target|roi --lang vi|en` tạo một tệp độc lập.

Giữ chiều phụ thuộc `dashboard_generator → serve_dashboard → tools.dashboard → roi_history_analyzer` để tránh vòng lặp khi nhập mô-đun.

Trong một chu kỳ phát hành lớn, các điểm vào cũ vẫn hoạt động.

- `ui_server.py` phục vụ Portal tại `/` và `/index.html`, chuyển các yêu cầu tương tác cho `DashboardHTTPHandler` và giữ các đường dẫn `/api/status`, `/api/trends`, `/api/run`, `/reports/*`. Máy chủ mặc định chỉ nghe trên máy cục bộ, kiểm soát CORS và chặn truy cập vượt thư mục. Cờ `--portal` chỉ phát cảnh báo qua `stderr`.
- `dashboard_generator.py` dùng `export_unified_portal_html` ở chế độ Hub, giữ chế độ Target và cách xuất HTML của ROI. Chế độ Hub và ROI thông báo về lộ trình ngừng hỗ trợ qua `stderr`.
- `welcome_page.py` tạo trang tổng quan qua Portal và giữ các hàm `is_first_run`, `mark_first_run_completed`, `write_welcome_page` cùng tùy chọn `--wizard`.

Loại bỏ hai mẫu HTML trùng lặp, các mục tương ứng trong `sync_design.py` và `sync_icons.py`, cùng ba báo cáo tĩnh cũ. Phương án ban đầu đưa gói npm về 800 tệp mà không cần sửa `package.json`.

## Hệ quả và cách kiểm tra

Cả 11 cổng dùng chung nguồn dữ liệu. Trạng thái `LIVE_ARTIFACT` cho biết có bằng chứng từ báo cáo, còn `UNVERIFIED` cho biết chưa xác minh được. Người dùng có thể xem ROI ngay trong Portal. Nhóm bảo trì tiếp tục duy trì các điểm vào tương thích trong một chu kỳ phát hành lớn.

Kiểm tra vòng phụ thuộc bằng `arch_boundary_guard.py`, giới hạn P2 theo ADR-0057 (tối đa 1.200 tệp) bằng `npm_package_budget_sentinel.py`, độ khớp lược đồ bằng `cli_schema_sentinel.py` và phiên bản bằng `check_version_sync.py`. Chạy thêm `sync_design.py --check`, `sync_icons.py --check` và kiểm thử đột biến thực trên `tools/contrib/roi_history_analyzer.py` với ngưỡng tối thiểu 80%.
