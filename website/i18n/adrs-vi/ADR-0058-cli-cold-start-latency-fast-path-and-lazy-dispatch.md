<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
-->

# ADR-0058: Nâng cấp độ trễ khởi động lạnh CLI — Nhánh nhanh không cần Python, điều phối Python nạp lười và cổng SLO khởi động trên CI

- **Trạng thái:** Đã phê duyệt (đạt chuẩn DoD)
- **Ngày:** 2026-12-13
- **Tác giả:** Thế Vị (@TeeVee98)
- **Người quyết định:** Kiến trúc lõi Synapse-Hub
- **Kế hoạch liên quan:** `.synapse/plans/upgrade-cli-cold-start-latency-from-6-0-10-to-10.md`
- **Mở rộng:** `docs/adr/ADR-0057-npm-package-footprint-and-git-hygiene-budget.md`

---

## 1. Bối cảnh và tiến trình thực nghiệm (`6.0/10 -> 10.0/10`)

Bài benchmark khởi động CLI thực nghiệm trên `@teevee98/synapse-hub@5.5.1` (`HEAD 187cc6a`) đạt `6.0/10` vì trình khởi chạy Node mặc định (`bin/agent-qa.js`) luôn dò Python vô điều kiện (`execFileSync('python3', ['--version'])`) và khởi tạo `tools/core/cli.py` ngay cả cho các lệnh tức thời (`--version`, `version`, `--help`, `lint` thuần JS/TS), trong khi `tools/core/cli.py` phân tích sớm `cli_specs.json`, nạp `argparse`/`difflib`/`shutil`/`dataclasses`/`cli_help_parser`, dựng hơn 130 subparser, còn `tools/__init__.py` thực hiện 20 lệnh quét thư mục `os.listdir()` ngay lúc import lạnh.

| Lệnh / Nhánh benchmark | Báo cáo `v5.5.1` (p50) | Trước nâng cấp `v5.5.3` (p50) | Sau nâng cấp `v5.5.3` (p50 / p90) | Mục tiêu SLO 10/10 | Tăng tốc so với trước nâng cấp |
|---|---:|---:|---:|---|---:|
| `node -e ""` (sàn runtime) | 27.0 ms | 24.4 ms | **23.3 ms / 24.0 ms** | đường cơ sở | — |
| `node bin/agent-qa.js --version` | 1,129 ms | 80.9 ms | **24.7 ms / 25.1 ms** | `p50 <= 100ms, p90 <= 150ms` | **3.3x** (+1.4ms trên sàn Node) |
| `node bin/agent-qa.js version` | 1,129 ms | 77.1 ms | **25.8 ms / 26.9 ms** | `p50 <= 100ms, p90 <= 150ms` | **3.0x** |
| `node bin/agent-qa.js --help` | — | 86.4 ms | **26.7 ms / 29.7 ms** | `p50 <= 100ms, p90 <= 150ms` | **3.2x** |
| `node bin/agent-qa.js lint examples/playwright-crm-suite` | — | 167.1 ms | **44.3 ms / 45.3 ms** | `p50 <= 100ms, p90 <= 150ms` | **3.8x** (`0ms` khởi động Python) |
| `python3 tools/core/cli.py --version` | 1,078 ms | 56.3 ms | **28.6 ms / 29.1 ms** | `p50 <= 350ms` | **2.0x** (-92% import sau `site`) |
| `python3 tools/core/cli.py version` | 1,078 ms | 50.1 ms | **27.8 ms / 28.6 ms** | `p50 <= 350ms` | **1.8x** |
| `npm exec` ấm bản địa (`agent-qa version`) | 2,150 ms (mặc định) / 520 ms | chưa đo | **158.3 ms / 165.3 ms** | `p50 <= 450ms, p90 <= 600ms` | Đạt SLO |
| Cài đặt tarball ngoại tuyến lạnh | 3,826 ms (lạnh qua mạng) | 510 ms | **442.8 ms / 470.6 ms** | `p50 <= 2.5s, p90 <= 3.0s` | Đạt SLO |
| NPM Tarball / Số tệp đóng gói | 4.452 MB / 987 tệp | 1.588 MB / 500 tệp | **1.594 MB / 500 tệp** | `<= 2.000 MB / <= 500 files` | `0` tệp đóng gói phát sinh |

---

## 2. Các quyết định kiến trúc

1. **P0 — Nhánh nhanh không cần Python, manifest nạp lười trong `bin/agent-qa.js` và module con nạp lười trong `bin/native-linter.js`:**
   - Thay thế lời gọi sớm ở cấp đỉnh `loadAllowlistSubcommands()` bằng `getAllowlistSubcommands()` có ghi nhớ kết quả và phơi bày qua getter `Object.defineProperty` liệt kê được cho `ALLOWLIST_SUBCOMMANDS` (bảo toàn 100% độ tương đương với `tests/test_cli_contracts.py` cùng `0` lượt đọc `cli_specs.json` trên các lệnh nhánh nhanh).
   - Bảo toàn toàn bộ các cổng bảo mật (chặn đường dẫn tuyệt đối, chặn cờ cấp đỉnh trái phép như `--py` và xác thực `--engine`) chạy nghiêm ngặt trước khi điều phối nhánh nhanh.
   - Bổ sung `classifyNativeFastPath()` và `isPureJsTsLintTarget()` vào `bin/agent-qa.js`:
     - `--version`/`-v`/`-V` (tương đương 1 dòng) và `version` (tương đương 4 dòng gồm Skills + Profiles + ghi công MIT) thực thi trực tiếp trong Node bằng `fs`/`path` với 0 lần dò Python và 0 lần `require` tệp `native-linter.js`.
     - Lệnh `--help`/`-h`/`help` thuần (khi `SYNAPSE_LANG != 'vi'` và không có cờ chỉ thuộc Python như `--json`/`--md`/`--all`/`--lang`) thực thi bản địa ngay trong Node.
     - Lệnh `lint` ở chế độ mặc định `--engine auto` đi thẳng tới `bin/native-linter.js` (`0ms` khởi động Python) chỉ khi mọi cờ nằm trong `NATIVE_LINT_SAFE_FLAGS` và mọi tệp được hỗ trợ tìm thấy đều là JS/TS (`.ts`, `.tsx`, `.js`, `.jsx`, `.mjs`, `.cjs`); bất kỳ tệp `.py`/`.java`/`.groovy`/`.tc` nào, cờ chưa hỗ trợ (ví dụ `--base-dir`), hay `--engine python` đều chuyển dự phòng đóng lỗi về Python.
   - Chuyển các `require` nội bộ trong `bin/native-linter.js` (`pom-indexer`, `rule-scanner-fixer`, `update-manager`) thành getter nạp lười trong khi giữ nguyên mọi liên kết `module.exports`.

2. **P1 — Nhánh nhanh không phình import, điều phối trực tiếp đơn lệnh và trì hoãn khám phá miền (`tools/core/cli.py`, `tools/__init__.py`):**
   - Bổ sung `resolve_python_fast_dispatch()` và `_execute_direct_dispatch_plan()` trong `tools/core/cli.py`:
     - `--version`/`-v`/`-V` và `version` chỉ dùng thư viện chuẩn `os`/`sys`/`json` (loại bỏ hoàn toàn `tools`, `argparse`, `dataclasses`/`ast`, `difflib`, `shutil`/`bz2`/`lzma`/`zstd`, `tools.core.i18n`, `tools.core.cli_help_parser` và `cli_specs.json` khỏi quá trình khởi động).
     - Các lệnh con ủy quyền đã đăng ký (như `lint`, `verify`, `mutate`, `solo`, `super-plan`) chỉ phân giải duy nhất mục đích tương ứng trong `cli_specs.json` rồi điều phối trực tiếp mà không dựng hơn 130 subparser `argparse`, đồng thời vẫn bảo toàn `--offline`, `-q/--quiet`, `-l/--lang`, `author_integrity.assert_integrity_or_raise()` và `update_sentinel`.
     - Phơi bày các thuộc tính module cũ (`SUBCOMMAND_REGISTRY`, `CORE_COMMAND_SPECS`, `ADVANCED_HIGHLIGHT_SPECS`, `_CLI_BUNDLE`, `cmd_*`, `SynapseArgumentParser`, `_render_tiered_cli_help`) qua `__getattr__` chuẩn PEP 562.
   - Tái cấu trúc `tools/__init__.py` để chỉ đăng ký chuỗi thuần `_PREFERRED_DOMAIN_ORDER` vào `sys.path` mà không phát sinh lời gọi hệ thống lúc import, đồng thời dời `_discover_domains_and_tools()` (hơn 20 lần gọi `os.listdir()`) sang hàm nạp lười `_ensure_discovered()`.

3. **P2 và P3 — Cổng SLO khởi động trên CI có xác minh đầu ra và bộ kiểm thử hồi quy tương đương 4 kịch bản:**
   - Mở rộng `scripts/benchmark_npx_latency.py` với `StartupLatencyBudgets`, `StartupLaneSummary`, `StartupSloEvaluationResult` và `evaluate_startup_slo()`, đo các nhánh có xác minh đầu ra `local_version`, `local_help`, `local_js_lint`, `python_version`, `warm_npx_native` và `cold_install` kèm ngưỡng trần p50/p90 cưỡng chế và cơ chế phát hiện suy giảm `> 15%` so với p90 đường cơ sở.
   - Cập nhật `.github/workflows/npm_footprint_benchmark.yml` chạy 15 vòng lặp với `--check-slo` song hành cùng cổng dung lượng gói P2 của ADR-0057 (`<= 2MB / <= 8MB / <= 500 files`).
   - Bổ sung bộ kiểm thử tương đương 4 kịch bản có tiêm Python lỗi nhằm chứng minh không gọi Python trong `tests/test_native_js_python_parity.py`, cùng các bài kiểm thử trần import, trì hoãn quét thư mục và SLO trong `tests/test_cli_startup_latency.py`.

---

## 3. Hệ quả

- **Tích cực:** Đạt `24.7 ms` cho `--version` cục bộ (nhanh hơn `3.3x`, chỉ `+1.4 ms` so với sàn Node trống), `44.3 ms` cho `lint` thuần JS/TS (nhanh hơn `3.8x`, `0 ms` khởi động Python), `28.6 ms` cho `--version` Python (`-92%` chi phí import sau `site`), `158.3 ms` p50 cho `npm exec` bản địa ấm, `0` tệp đóng gói npm phát sinh (giữ nguyên `500/500`), cùng chốt chặn hồi quy p50/p90 tự động trên CI.
- **Đánh đổi:** Người dùng yêu cầu `--help` bản địa hóa tiếng Việt (`SYNAPSE_LANG=vi`), `help --json`/`--md`/`--all`, thư mục `lint` đa ngôn ngữ, hoặc `--engine python` được chủ đích định tuyến sang nhánh CLI Python để đảm bảo tương đương tính năng 100%.
