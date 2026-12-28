<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
-->

# ADR-0057: Tối ưu kích thước gói npm, ranh giới lõi nạp lười PEP 562, vệ sinh Git và ngân sách độ trễ CI

- **Trạng thái:** Đã phê duyệt
- **Ngày:** 2026-12-13
- **Tác giả:** Thế Vị (@TeeVee98)
- **Người quyết định:** Kiến trúc lõi Synapse-Hub
- **Kế hoạch liên quan:** `.synapse/plans/optimize-npm-package-footprint-untrack-vendored.md`

---

## Giới hạn hiện hành của gói npm (2026-12-28)

Ở commit `b532f500`, gói đã có đủ 800 tệp và chỉ còn dư 637 byte so với giới hạn sau giải nén. Các mức dưới đây thay thế các mức cũ được ghi lại trong phần lịch sử và áp dụng cho cả ba cấu hình P0, P1 và P2 của Synapse Hub.

| Chỉ số | Mức tối đa cho phép |
|---|---:|
| Dung lượng gói nén | 5 MB (5.000.000 byte) |
| Dung lượng sau giải nén | 20 MB (20.000.000 byte) |
| Số tệp | 1.200 |

CI và quy trình phát hành chạy `python3 tools/lint/npm_package_budget_sentinel.py --check --profile p2 --json`. Chỉ cần vượt một trong ba mức là kiểm tra thất bại. Mỗi cấu hình giữ nguyên danh sách đường dẫn bắt buộc và đường dẫn bị loại trừ. P2 vẫn loại các công cụ dành riêng cho Hub, thư mục danh mục nội bộ và tệp sinh tự động. Mục tiêu về thời gian cài đặt và khởi động CLI vẫn giữ nguyên.

## 1. Bối cảnh và tiến trình thực nghiệm (Đường cơ sở -> P0+P1 -> P2+P3 10/10)

Đợt kiểm toán kỹ thuật đóng gói thực nghiệm trên `@teevee98/synapse-hub@5.5.1` (`HEAD` `187cc6a`) đạt `5.5/10` do có 77 tệp artifact Playwright vendored bị theo dõi trong Git, đóng gói nguyên khối `examples/` và `docs/`, nạp sớm (eager import) toàn bộ 13 gói con `tools/*`, và thiếu ngân sách dung lượng/độ trễ trên CI.

| Chỉ số | Đường cơ sở (`5.5.1`) | Sau P0 + P1 | Cuối cùng (`P0 + P1 + P2 + P3`) | Ngưỡng trần 10/10 | Biến thiên tổng |
|---|---:|---:|---:|---:|---:|
| **Kích thước npm tarball** | 4,451,641 B (4.452 MB) | 2,577,826 B (2.578 MB) | **1,587,899 B (1.588 MB)** | `<= 2.000 MB` | **-64.3%** |
| **Kích thước sau giải nén npm** | 16,127,924 B (16.128 MB) | 10,188,477 B (10.188 MB) | **6,091,098 B (6.091 MB)** | `<= 8.000 MB` | **-62.2%** |
| **Số lượng tệp đóng gói** | 987 tệp | 742 tệp | **500 tệp** | `<= 500 files` | **-49.3%** |
| **Tệp vendored/báo cáo bị theo dõi trong Git** | 77 tệp (3.24 MB) | 0 tệp | **0 tệp (0 B)** | `0` | **-100.0%** |
| **Phụ thuộc npm / Hook cài đặt** | 0 / 0 | 0 / 0 | **0 / 0** | `0 / 0` | Giữ nguyên |
| **Cài đặt tarball lạnh p50 (10 lượt)** | chưa đo | chưa đo | **0.510 s** (`p90: 0.542 s`) | `<= 3.0 s` | Đạt SLO |
| **Cài đặt tarball ấm p50 (10 lượt)** | chưa đo | chưa đo | **0.465 s** (`p90: 0.549 s`) | `<= 1.5 s` | Đạt SLO |
| **Khởi động CLI p50 (Native JS / Python)** | chưa đo | chưa đo | **0.035 s / 0.096 s** | khởi động nhanh | PEP 562 Lazy |

---

## 2. Các quyết định kiến trúc

1. **P0 — Vệ sinh Git và artifact đóng gói:**
   - Gỡ theo dõi toàn bộ 77 tệp vendored thuộc `examples/playwright-crm-suite/node_modules/` (`2.59 MB`) và `playwright-report/` (`645 KB`) khỏi chỉ mục Git.
   - Khóa chặt quy tắc loại trừ đồng bộ trên `.gitignore`, `.npmignore`, `MANIFEST.in`, `tools/hub/package_release.py::EXCLUDE_DIRS`, `tools/hub/package_release.py::verify_archive_integrity` và `tools/lint/git_pre_commit_guard.py::find_hub_polluting_files` (chặn `node_modules/`, `playwright-report/`, `test-results/`, `allure-results/`, `allure-report/` ngay cả bên trong `examples/`).
   - Trì hoãn việc viết lại lịch sử Git mang tính phá hủy (`git filter-repo` + force-push): `npx` tải npm tarball chứ không tải `.git`, blob lịch sử lớn nhất chỉ `1.10 MiB` và toàn bộ gói `.git` chỉ `13.77 MiB`.

2. **P1 — Tài nguyên runtime tinh gọn và bộ phân giải scaffold bền vững:**
   - Loại bỏ các mục không phục vụ runtime khỏi `package.json::files` gồm `docs/`, `scripts/`, `examples/practices/`, tệp container/CI ở thư mục gốc, `tools/TOOLS_RUNBOOK.md` và `repo_map.*` sinh tự động, trong khi giữ nguyên `examples/` sạch và `docs/` trong Git để các cổng chất lượng chế độ Hub (`gate_03_clean_pom.py`, `gate_07_infer_linter.py`, `check_version_sync.py`) không bị ảnh hưởng.
   - Giữ lại toàn bộ 6 ngăn xếp khởi đầu sạch trong `TEMPLATE_MAP` (`170 KB` / `59` tệp) trong `package.json::files` và đưa vào `tools/core/scaffold.py::resolve_template_source()` ưu tiên `templates/scaffolds/<dir>` với dự phòng sang `examples/<dir>`.

3. **P2 — Nạp lười theo miền chuẩn PEP 562 và phân tách ranh giới Core so với Extras:**
   - Gỡ bỏ thao tác import sớm vô điều kiện các gói con khỏi `tools/__init__.py` và chuyển 11 module `__init__.py` theo miền (`api`, `context`, `contrib`, `design`, `heal`, `lint`, `mcp`, `orchestration`, `perf`, `report`, `security`) sang nạp lười `__getattr__` theo PEP 562 (đồng nhất với `tools/core/__init__.py`).
   - Siết chặt `package.json::files` về lõi runtime đã xác minh (`1.588 MB` tarball / `6.091 MB` giải nén / `500` tệp), giữ nguyên **100% toàn bộ 51 skill miền bao gồm đầy đủ `examples/` và `references/` tầng Progressive Disclosure L3**, toàn bộ 7 skill quy trình và trình chạy CLI (`super-plan`, `solo`, `review`, `debug`, `manual`, `ship`, `teamwork`), 15 quy tắc, 9 subagent, toàn bộ 6 ngăn xếp scaffold sạch và toàn bộ module CLI lõi; đồng thời loại bỏ các tiện ích phát hành/benchmark/mô phỏng chỉ dùng cho Hub và các miền extras tùy chọn khỏi npm tarball tinh gọn (toàn bộ vẫn giữ nguyên trong Git và bản phân phối PyPI).
   - Gia cố `tools/lint/lint_ai_docs.py` ở chế độ client (`TARGET`) để nhận diện các công cụ extras tùy chọn đã đăng ký chính thức từ `TOOL_CATALOG.json` / `tools_schema.json` / `cli_specs.json` đi kèm (giữ nghiêm ngặt 100% kiểm tra tệp vật lý ở chế độ Hub), và gia cố `tools/core/cli.py::_make_lazy_handler` để khi gọi lệnh con extras tùy chọn sẽ in gợi ý hành động rõ ràng `[OPTIONAL EXTRAS]` (`pip install synapse-hub`) và thoát với mã `2` không kèm traceback.

4. **P3 — Cổng ngân sách CI thường trực, benchmark độ trễ và làm rõ lệnh có scope:**
   - Cưỡng chế `tools/lint/npm_package_budget_sentinel.py --check --profile p2 --json` (`<= 2,000,000 B` tarball, `<= 8,000,000 B` giải nén, `<= 500` tệp, 0 artifact cấm) trong `.github/workflows/publish_npm.yml` song hành với các bài smoke test ngoại tuyến `agent-qa doctor --engine native-js`, `setup` và `new SmokeApp --template playwright`.
   - Bổ sung `scripts/benchmark_npx_latency.py` và `.github/workflows/npm_footprint_benchmark.yml` để cưỡng chế ngân sách dung lượng P2 trên PR và đo độ trễ p50/p90 cài đặt lạnh/ấm và khởi chạy qua 10 vòng lặp đối chiếu với SLO (`cold p50 <= 3.0s`, `warm p50 <= 1.5s`).
   - Làm rõ cú pháp gói có scope chuẩn (`npx @teevee98/synapse-hub`, kèm cảnh báo tránh dùng gói cũ không scope `synapse-hub@3.0.1`) trên `bin/native-linter.js`, `README.md` và `README.en.md`.

---

## 3. Hệ quả

- **Tích cực:** Đạt mức giảm `-64.3%` kích thước tarball (`4.45 MB -> 1.59 MB`), `-62.2%` kích thước giải nén (`16.13 MB -> 6.09 MB`), `-49.3%` số lượng tệp (`987 -> 500`) mà vẫn bảo toàn 100% toàn vẹn skill L3 và toàn bộ 7 quy trình vận hành ổn định trên bản cài npm ngoại tuyến sạch; thời gian khởi động CLI Python đạt `96ms` / Native JS đạt `35ms`, p50 cài tarball lạnh `0.51s` / ấm `0.47s`, cùng lớp bảo vệ chống hồi quy tự động trên CI.
- **Đánh đổi:** Người dùng gọi các công cụ xuất dữ liệu doanh nghiệp tùy chọn (`export-postman`, `generate-jmx`, `sync-jira`, v.v.) từ `npx @teevee98/synapse-hub` sẽ nhận thông báo sạch với mã thoát `2` hướng dẫn chuyển sang `pip install synapse-hub` hoặc kho mã nguồn đầy đủ.

---

## 4. Bổ sung điều chỉnh (2026-12-17): Ngân sách NPM đầy đủ tính năng (`<= 800` tệp / `<= 3.5 MB` / `<= 12 MB`)

- **Bối cảnh:** Giữ npm tarball ở mức cứng `500/500` tệp đòi hỏi `110` dòng loại trừ thủ công trong `package.json`, phải cắt bớt 7 ví dụ skill, 15 tệp playbook và 3 mẫu CI/UI, đồng thời bỏ qua nhiều công cụ runtime hướng người dùng (`dashboard`, `heal`, `perf`, `security`, `transpiler`, `alm`, `export-postman`).
- **Quyết định:** Nâng trần ngân sách P2 npm trong `tools/lint/npm_package_budget_sentinel.py` lên `<= 800` tệp (`<= 3.5 MB` tarball, `<= 12.0 MB` giải nén; P1 đồng bộ ở `<= 850` tệp để giữ tính đơn điệu `p0 >= p1 >= p2`), đóng gói toàn bộ miền `tools/*` hướng người dùng (ngoài Hub) cùng trọn vẹn `skills/`, `playbooks/` và `templates/` (`693` tệp / `2.62 MB` tarball / `10.04 MB` giải nén), cưỡng chế loại trừ nghiêm ngặt `tools/hub/`, `tools/catalogs/` và artifact vendored, đồng thời tách riêng cơ chế chia 3 gói zip ADR-0070 của `scripts/package_dist.py` khỏi allowlist đầy đủ tính năng của npm để `core.zip` luôn dưới trần `70%` số dòng (`66.6%`).
