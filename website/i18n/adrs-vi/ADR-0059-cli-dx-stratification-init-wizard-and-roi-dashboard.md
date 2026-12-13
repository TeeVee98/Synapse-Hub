<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
-->

# ADR-0059: Phân tầng trải nghiệm CLI (14 lệnh cốt lõi + 4 namespace), trình hướng dẫn `init` nhận diện stack/CI và bảng điều khiển ROI điều hành 100% cục bộ

- **Trạng thái:** Đã phê duyệt (Chứng nhận DoD)
- **Ngày:** 2026-12-13
- **Tác giả:** Thế Vị (@TeeVee98)
- **Người quyết định:** Kiến trúc lõi Synapse-Hub (Thực thi Deep Super-Plan cấp Tier-2 qua `/solo`)
- **Mở rộng từ:** `docs/adr/ADR-0023-synapse-hub-v5-polyglot-ast-lsp-overhaul.md`, `docs/adr/ADR-0057-npm-package-footprint-and-git-hygiene-budget.md`, `docs/adr/ADR-0058-cli-cold-start-latency-fast-path-and-lazy-dispatch.md`

---

## 1. Bối cảnh và vấn đề

Đợt đánh giá thực nghiệm Trải nghiệm Nhà phát triển (DX) trên Synapse-Hub `v5.5.4` (commit `9f10246504cd`) đạt **6.7/10**, chỉ ra 5 điểm nghẽn cụ thể trên bề mặt CLI và quy trình làm quen dự án:

1. **Danh sách trợ giúp phẳng 245 tên lệnh và loãng bí danh (alias):** `tools/core/cli_specs.json` bày ra `168` lệnh chuẩn và `77` bí danh (`245` tên hợp lệ) trên cùng một bức tường tham số phẳng khi chạy `--help --all`, làm lu mờ lệnh chuẩn và trộn lẫn lệnh dùng hàng ngày với công cụ nội bộ của Hub.
2. **Thiếu phân loại theo miền/namespace và số liệu cũ:** `lab --list` liệt kê `153` lệnh chuyên biệt không phân nhóm, trong khi `tools/core/cli.py::_CLI_FALLBACK_HELP` vẫn quảng cáo cứng con số `"~180"` lệnh.
3. **Tài liệu CLI viết tay thiếu hụt:** `docs/CLI_REFERENCE.md` chỉ bao phủ thủ công khoảng ~52 dòng thay vì 100% các lệnh chuẩn.
4. **Trải nghiệm khởi tạo `init` quá sơ sài:** `init` vốn chỉ là bí danh thụ động cho biểu mẫu JSON hỏi 4 câu cấu hình mẫu Excel mà không tự nhận diện tech stack hay sinh sẵn workflow CI chạy được ngay.
5. **Thiếu báo cáo ROI cho cấp quản lý:** Tech Lead và QA Manager thiếu một báo cáo cục bộ 100% không cần mạng để lượng hóa số ca pass ảo đã chặn, lệnh ngủ cứng đã gỡ bỏ và rò rỉ bí mật đã ngăn ngừa xuyên suốt lịch sử commit Git.

Đồng thời, giải pháp chịu ràng buộc bởi hai ngân sách kiến trúc nghiêm ngặt sẵn có:
- **Trần dung lượng gói NPM của ADR-0057:** `@teevee98/synapse-hub` đã chạm đúng ngưỡng **`500 / 500` tệp đóng gói** (trong đó `tools/core/` nằm trong gói npm còn `tools/contrib/` được loại trừ).
- **SLO độ trễ khởi động nguội CLI của ADR-0058:** `node bin/agent-qa.js --help` bắt buộc giữ cơ chế không gọi Python (`p50 <= 100ms`), và `tools/core/cli.py` phải duy trì cơ chế nạp trễ (lazy dispatch) theo PEP 562.

---

## 2. Các quyết định kiến trúc chủ đạo

- **Quyết định 1 — Siêu dữ liệu lệnh một nguồn chuẩn, 14 lệnh CLI cốt lõi và 4 namespace tường minh (`tools/core/cli_specs.json`, `tools/core/cli.py`, `tools/core/cli_help_parser.py`, `bin/agent-qa.js`):**
  - Bổ sung cho mọi lệnh trong `tools/core/cli_specs.json` các trường `namespace`, `domain_group`, `tier`, `audience`, `alias_policy`, `summary_en`, `summary_vi`, `examples` và `engine`, suy ra `allowed_subcommands` (`249` tên hợp lệ = `172` lệnh chuẩn + `77` bí danh) một cách tất định và không xung đột.
  - Đưa CLI cốt lõi lên **14 lệnh dùng hàng ngày** (`lint`, `fix`, `verify`, `mutate`, `distill`, `analyze`, `export-excel`, `scaffold-tc`, `mcp-serve`, `lsp`, `doctor`, `new`, `init`, `roi`) và gom các lệnh mở rộng vào **4 namespace tường minh**: `hub` (`20`), `admin` (`22`), `eval` (`14`) và `lab` phân nhóm theo lĩnh vực (`95` lệnh chia vào `qa`, `test`, `api`, `perf`, `security`, `agent`, `report`, `integrations`).
  - Thiết kế lại `--help` mặc định gọn gàng theo tác vụ (14 Core + 4 Namespaces kèm số đếm động từ siêu dữ liệu + mục gợi ý `"I want to..."`); chuyển `--help --all` sang bố cục gom theo namespace chuẩn đồng thời tách riêng `77` bí danh vào dòng `"Also accepted:"` của từng lệnh và `help --legacy`; bổ sung `help --search <term>` và `help --group <group>`; bảo toàn 100% tương thích ngược cho bí danh cấp cao nhất và đường chạy nhanh không cần Python của Node.
- **Quyết định 2 — Tự động sinh tài liệu CLI song ngữ và cổng canh lệch (`tools/lint/cli_schema_sentinel.py`, `docs/CLI_REFERENCE*.md`):**
  - Bổ sung `validate_cli_metadata_and_docs()` cùng cờ `--sync-cli-docs` / `--check-cli-docs` để cả `docs/CLI_REFERENCE.md` (tiếng Việt) và `docs/CLI_REFERENCE.en.md` (tiếng Anh) đều được sinh 100% từ `cli_specs.json` với đầy đủ bảng lệnh chuẩn, 4 công thức thực chiến (Cookbook) và bảng tra cứu bí danh 1:1.
- **Quyết định 3 — Trình hướng dẫn tương tác `synapse-hub init` nhận diện stack/CI không làm phình gói (`tools/core/init_config.py`):**
  - Nâng cấp `init` (vẫn giữ `init-config` là bí danh hoạt động) ngay bên trong tệp sẵn có `tools/core/init_config.py` (`0` tệp đóng gói npm phát sinh thêm) để tự động nhận diện **Playwright, Pytest, Cypress và Katalon**, khuyến nghị hồ sơ `starter`/`standard`/`enterprise`, sinh `.synapse.json` và tạo sẵn workflow GitHub Actions (`.github/workflows/synapse-qa-gates.yml`) hoặc GitLab CI (`.gitlab-ci.synapse.yml`) có ghim phiên bản an toàn, đồng thời giữ nguyên `--dry-run`, `--non-interactive`, `--json` và lớp bảo vệ nhầm thư mục Hub (Hub CWD Confusion Guard).
- **Quyết định 4 — Bảng điều khiển ROI điều hành 100% cục bộ và đã che nhạy cảm (`tools/contrib/roi_history_analyzer.py`, `tools/core/gates/gate_06_credentials.py`, `tools/contrib/dashboard_generator.py`, `tools/contrib/dashboard_html_renderer.py`):**
  - Xuất hàm `scan_lines_for_credentials()` từ Cổng 6 để phát hiện rò rỉ bí mật đồng nhất không lệch chuẩn mà tuyệt đối không in ra chuỗi bí mật thô.
  - Xây dựng `tools/contrib/roi_history_analyzer.py` (nằm ngoài phạm vi đóng gói npm `tools/core/`, giữ trọn `500/500` tệp npm) quét có giới hạn diff lịch sử `git log` cục bộ (`--max-commits`, `--since`, kiểm tra hợp lệ `--branch`, `shell=False`) để thống kê số ca pass ảo bị chặn, lệnh ngủ cứng đã loại bỏ, rò rỉ bí mật đã ngăn ngừa, danh sách tệp cải thiện nhiều nhất, xu hướng theo tuần và ước tính số giờ QA tiết kiệm được.
  - Nối lệnh `synapse-hub roi` và `synapse-hub dashboard --mode roi` với bảng điều khiển Executive ROI thuần HTML5 + CSS3 + SVG nội tuyến (không CDN, chạy được trong mạng khép kín, thoát XSS an toàn, hỗ trợ chuyển đổi EN/VI).

---

## 3. Kiểm chứng thực nghiệm và biên nhận chứng nhận

| Cổng kiểm chứng | Mục tiêu / Lệnh chạy | Kết quả thực nghiệm đo được |
| :--- | :--- | :--- |
| **Bộ test CLI DX, Parity, i18n, Init & ROI** | `pytest tests/test_cli_dx_namespaces.py tests/test_cli_contracts.py tests/test_cli_smoke.py tests/test_cli_catalog_roles.py tests/test_cli_startup_latency.py tests/test_native_js_python_parity.py tests/test_init_wizard_ci.py tests/test_roi_dashboard.py tests/test_i18n.py` | **PASSED — `110/110` bài test đạt** |
| **Live Dynamic Mutation Sentinel (M6)** | `solo_runner.py --mutation --target tools/contrib/roi_history_analyzer.py` | **CERTIFIED_MUTATION — điểm tiêu diệt `95.0%` (`19/20` đột biến bị tiêu diệt, ngưỡng `>= 80.0%`)** |
| **Kiểm tra lệch siêu dữ liệu CLI, lược đồ & tài liệu song ngữ** | `cli_schema_sentinel.py --check --json` & `--check-cli-docs --json` | **PASSED — kiểm tra `110` công cụ (`0` lệch), `172` lệnh chuẩn / `77` bí danh (`249` tên hợp lệ), `docs_in_sync=True`** |
| **Ngân sách đóng gói NPM theo ADR-0057** | `npm pack --dry-run --json` | **PASSED — `500/500` tệp đóng gói (`+0` tệp), gói nén `1.617 MB` (`<= 2.0 MB`), giải nén `6.26 MB` (`<= 8.0 MB`)** |
| **Kỷ luật song ngữ Quy tắc 16 & Lint tài liệu AI** | `invariant_checker.py --rule 16 --json` & `lint_ai_docs.py` | **PASSED — `0` vi phạm trên toàn kho mã** |

---

## 4. Hệ quả và ranh giới hoàn tác

- **Tích cực:** Người mới bắt đầu tiếp cận ngay một bộ 14 lệnh CLI cốt lõi gọn gàng + 4 namespace rõ ràng (`hub`, `admin`, `eval`, `lab`) có khả năng tìm kiếm theo từ khóa/nhóm, thiết lập CI nhận diện stack chỉ với một lệnh `init`, tài liệu CLI song ngữ đồng bộ 100% và bảng điều khiển ROI cục bộ chứng minh hiệu quả phòng ngừa lỗi trực tiếp từ lịch sử git.
- **Đánh đổi:** Toàn bộ `77` bí danh cũ vẫn được duy trì ở cấp cao nhất cho đến chu kỳ thông báo ngừng hỗ trợ trong tương lai; mỗi khi thêm lệnh chuẩn mới cần cập nhật `cli_specs.json` và chạy `cli_schema_sentinel.py --sync-cli-docs`.
- **Hoàn tác:** Hoàn tác theo phạm vi đường dẫn bằng lệnh `git checkout -- tools/core/cli_specs.json tools/core/cli.py tools/core/cli_help_parser.py bin/agent-qa.js tools/lint/cli_schema_sentinel.py tools/core/init_config.py tools/core/gates/gate_06_credentials.py tools/contrib/dashboard_generator.py tools/contrib/dashboard_html_renderer.py docs/CLI_REFERENCE.md docs/CLI_REFERENCE.en.md`.
