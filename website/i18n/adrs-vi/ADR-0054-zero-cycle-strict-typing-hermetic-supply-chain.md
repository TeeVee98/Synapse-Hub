<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
-->

# ADR-0054: Kiến trúc không vòng lặp import, Mypy nghiêm ngặt toàn cục, chuỗi cung ứng khép kín và Native Linter dạng mô-đun

- **Trạng thái:** Đã chấp nhận (Đạt chứng nhận DoD)
- **Ngày:** 2026-12-12
- **Tác giả:** Thế Vị (@TeeVee98)
- **Mở rộng từ:** `docs/adr/ADR-0053-hub-maintainability-hardening.md`

## 1. Bối cảnh

Sau ADR-0053 (điểm bảo trì tăng từ `6.1 -> 9.2/10`, `0 failed` trên 4,251 bài test), vẫn còn 4 khoảng trống kiến trúc và hạ tầng dài hạn ngăn cách giữa một nền tảng đã được gia cố và chuẩn mực doanh nghiệp tiệm cận ngưỡng trần (`9.7-9.8/10`):

1. **Vòng lặp import tuần hoàn:** Phân tích thành phần liên thông mạnh (Tarjan SCC) trên toàn bộ mô-đun Python dưới `tools/` phát hiện hai vòng lặp import tồn tại sẵn (`SCC 1`: chu trình 6 nút `verify_all -> gates -> gate_11 -> synapse_meta_mcp -> mcp_server -> a2a_qa_server -> verify_all`; `SCC 2`: chu trình 2 nút `sync_skills_manifest <-> validate_skills_schema`), gây kích hoạt cảnh báo `Must fix (Topology cycle=True)` trong các đợt kiểm toán đối kháng `--purple`.
2. **Khả năng tái lập chuỗi cung ứng:** `requirements.lock` chỉ ghim phiên bản chính xác `==` mà thiếu mã băm `--hash=sha256:` đa nền tảng phục vụ `pip install --require-hashes`, và các lệnh `apt-get install` trong `Dockerfile` chưa ghim rõ `pkg=version`.
3. **Định kiểu tĩnh còn cục bộ:** Chế độ mypy nghiêm ngặt mới chỉ phủ 20 mô-đun chọn thủ công, trong khi `[tool.mypy]` vẫn mặc định `disallow_untyped_defs = false` kèm 12 mã lỗi bị tắt toàn cục trên 356 tệp (`1,853` lỗi strict).
4. **Native Node Linter nguyên khối và độ phủ nhóm bảo mật phụ trợ:** `bin/native-linter.js` (`2,021` LOC) gộp chung 7 trách nhiệm mà chưa có bộ unit test `node --test` chuyên biệt, còn `tools/security/` dừng ở mức độ phủ `67.18%` (`asvs_auditor`, `cvss_calculator`, `regulatory_compliance`, `safety_firewall`, `security_scanner` ở mức `55-58%`).

## 2. Các quyết định

### 2.1 Đảo ngược phụ thuộc tầng lá không vòng lặp và chốt chặn Tarjan SCC
- Tách mô-đun lá không phụ thuộc `tools/mcp/mcp_schema_utils.py` (`enforce_mcp_inline_cap`, `sanitize_schema_to_minimal_subset`) dùng chung cho `tools/mcp/synapse_meta_mcp.py` và re-export lại bởi `tools/mcp/mcp_server.py`, cắt đứt hoàn toàn `SCC 1`.
- Tách mô-đun lá không phụ thuộc `tools/core/frontmatter_parser.py` (`parse_yaml_frontmatter`) dùng chung cho `tools/core/sync_skills_manifest.py` và re-export lại bởi `tools/lint/validate_skills_schema.py`, cắt đứt hoàn toàn `SCC 2`.
- Nhúng `audit_import_cycles()` (Tarjan SCC) vào `tools/lint/arch_boundary_guard.py` và khóa cứng `cycles_count == 0` vĩnh viễn trong `tests/test_arch_boundaries.py` và `tests/test_maintainability_governance.py`.

### 2.2 Lockfile có `--hash=sha256` đa nền tảng và ghim gói Apt Bookworm đa kiến trúc
- Xây dựng công cụ thuần thư viện chuẩn `tools/lint/lockfile_hash_auditor.py` (trình xác minh ngoại tuyến `--check --dockerfile Dockerfile --json` + trình phân giải mã băm SHA-256 wheel/sdist đa nền tảng qua PyPI JSON API `--generate`) và đăng ký trong `tools/tools_schema.json`.
- Hoàn thiện bao đóng bắc cầu đầy đủ đa nền tảng (Linux/macOS/Windows, Python `3.10-3.15`) trong `requirements.lock` (`85/85` gói với `1,807` dòng mã băm `--hash=sha256:`), xác minh trực tiếp qua `pip install --dry-run --require-hashes --ignore-installed -r requirements.lock`.
- Ghim toàn bộ `24/24` gói `apt-get` của Debian Bookworm và NodeSource 20.x về đúng phiên bản đa kiến trúc (`amd64`/`arm64`) trong `Dockerfile`, đồng thời bật `pip install --require-hashes -r requirements.lock` + `lockfile_hash_auditor.py --check` trên toàn bộ GitHub Actions (`validate_skills.yml`, `docker.yml`, `publish_pypi.yml`, `publish_npm.yml`) và `.gitlab-ci.yml`.

### 2.3 Chốt đảo ngược toàn cục `[tool.mypy] strict = true`
- Khắc phục toàn bộ `1,853` lỗi chế độ strict (`no-untyped-def`, `no-untyped-call`, `no-any-return`, `type-arg`, `unused-ignore`, `untyped-decorator`, `override`, `func-returns-value`) trên cả `359/359` mô-đun trong `tools/`, đồng thời thu hẹp kiểu tại `206` điểm gọi `sys.*.reconfigure(...)` gây lỗi `union-attr` bằng lớp kiểm tra kiểu `isinstance(..., io.TextIOWrapper)` (vừa thỏa mãn thu hẹp kiểu `mypy --strict`, vừa tương thích với bộ nhận diện cấu hình lại vô hại của `infer_linter.py`).
- Lật `[tool.mypy]` sang mặc định toàn cục `strict = true` với 0 mã lỗi trong `disable_error_code`, khiến cả `203/359` mô-đun sạch hiện tại LẪN mọi tệp mới tạo sau này trong `tools/` đều mặc định tuân thủ 100% `strict = true` không ức chế, còn các ngoại lệ kế thừa (`<= 156` mô-đun) bị khoanh vùng vào một danh sách cho phép tường minh có chốt siết đơn điệu.

### 2.4 Mô-đun hóa `bin/native-linter.js` và nâng ngưỡng sàn độ phủ (`70% -> 75%`)
- Phân rã `bin/native-linter.js` (`2,021 -> 340` LOC) thành 4 mô-đun thuần thư viện chuẩn Node dưới `bin/lib/` (`lexer-and-roles.js`, `pom-indexer.js`, `rule-scanner-fixer.js`, `update-manager.js`) bảo toàn 100% `module.exports`, thêm ngoại lệ `!/bin/lib/` tường minh trong `.gitignore`, xác minh qua `npm pack`, và đấu nối `tests/test_native_linter_units.mjs` (`node --test`) vào `publish_npm.yml`.
- Nâng độ phủ của `tools/security/` (`67.18% -> ~85%`, với `asvs_auditor` `95.07%`, `cvss_calculator` `94.42%`, `regulatory_compliance` `94.67%`, `security_scanner` `87.50%`, `safety_firewall` `85.11%`) và `tools/core/fact_forcing_gate.py` (`38.42% -> 87.01%`), qua đó đẩy ngưỡng sàn `[tool.coverage.report] fail_under` từ `70` lên `75` (xác minh thực tế đạt `75.60%` trên `4,154` bài test chính + `108` bài `aut_api` + `4` bài Node test, `0` lỗi).

## 3. Hệ quả và đánh đổi

- **Tích cực:** `0` vòng lặp import Python (`CERTIFIED_PURPLE` với `0` lỗi `Must fix`), bảo toàn toàn vẹn chuỗi cung ứng mật mã bằng `--require-hashes` trên mọi nền tảng CI, mặc định toàn cục `strict = true`, trình lint Node không phụ thuộc được mô-đun hóa kèm kiểm thử bản địa tốc độ cao, và sàn độ phủ thực nghiệm cao hơn (`75%`).
- **Lưu ý bảo trì:** Khi bản vá bảo mật của Debian Bookworm thay thế một phiên bản `.deb` đã ghim trong `Dockerfile`, cần cập nhật lại đúng phiên bản ghim từ chỉ mục `deb.debian.org` / `bookworm-security` và kiểm chứng bằng `lockfile_hash_auditor.py --check --dockerfile Dockerfile --json`. Tương tự, sau mọi cập nhật gói trong `requirements.lock`, bắt buộc chạy `python3 tools/lint/lockfile_hash_auditor.py --generate --write`.
