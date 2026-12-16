<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
-->

# ADR-0053: Gia cố khả năng bảo trì Hub, quản trị nguồn chân lý duy nhất và phân rã khối nguyên khối bảo toàn Facade

- **Trạng thái:** Đã chấp nhận
- **Ngày:** 2026-12-12
- **Tác giả:** Thế Vị (@TeeVee98)
- **Commit cơ sở:** `ed658b26`

## 1. Bối cảnh

Một đợt kiểm toán khả năng bảo trì tĩnh và động toàn diện đối với Synapse-Hub (mức nền `6.1/10` tại commit `ed658b26`) đã xác định 4 điểm nghẽn cấu trúc làm chậm tốc độ thay đổi an toàn:

1. **Lệch cấu hình CI và khóa phụ thuộc:** `requirements.lock` ghim `PyYAML==6.0.3`, `ruff==0.17.3`, `build==1.2.2.post1`, và `wheel==0.45.1` thấp hơn ngưỡng sàn trong `requirements-dev.txt`, trong khi `requirements-dev.txt` lại kéo theo các gói ML nặng tùy chọn (`dspy-ai`, `textgrad`) thông qua `requirements-extras.txt`. Các workflow phát hành và Docker (`publish_npm.yml`, `publish_pypi.yml`, `docker.yml`) cài đặt `requirements-dev.txt` thay vì `requirements.lock`, `.gitlab-ci.yml` cài gói không ghim phiên bản, và `validate_skills.yml` chạy `pip-audit` trên `requirements-dev.txt` với 6 ngoại lệ bỏ qua CVE bắc cầu.
2. **Lệch cổng chất lượng và siêu dữ liệu:** `tools/core/verify_all.py` thực thi 11 cổng chất lượng DoD, nhưng `action.yml`, `docs/guides/MCP_SETUP.md`, `docs/guides/MCP_SETUP.en.md`, `validate_skills.yml`, `docker.yml`, `docker-compose.yml` và `docs/reports/PROJECT_HEALTH_REPORT.md` vẫn giữ nhãn cũ `10 Quality Gates`; `pyproject.toml` chứa chú thích `60.00%` mâu thuẫn với `fail_under = 70`; và `models_manifest.json` vẫn dừng ở `5.0.0` so với phiên bản Hub `5.4.2`.
3. **Chi phí thay đổi cao ở các mô-đun nguyên khối > 3.000 LOC và Facade nạp sớm:** Ba mô-đun điều phối/lập kế hoạch cốt lõi vượt mốc 3.000 dòng mã (`super_plan_engine.py`: 3,425; `solo_runner.py`: 3,155; `plan_review_auditor.py`: 3,107 — đồng thời thiếu tệp unit test chuyên biệt), và `synapse/__init__.py` nạp sớm toàn bộ 13 gói con `tools.*` ngay tại thời điểm import mô-đun.
4. **Khoảng trống bảo mật và vệ sinh container:** `validate_skills.yml` bỏ qua toàn cục quy tắc Bandit `B307,B102` vượt ra ngoài cấu hình trong `pyproject.toml`, `Dockerfile` đặt `chmod 777 /workspace`, `docker-compose.yml` ghim thẻ `:latest` cho cả 5 dịch vụ, và `SECURITY.md` chỉ ghi nhận 1 mô-đun gọi ra mạng ngoài trong khi thực tế có tới 23 mô-đun dưới `tools/` import các thư viện mạng.

## 2. Quyết định

1. **Chính sách CI chuẩn và phụ thuộc khép kín (Hermetic):**
   - Chỉ định **GitHub Actions** (`.github/workflows/validate_skills.yml`, `publish_npm.yml`, `publish_pypi.yml`, `docker.yml`) là đường ống hợp nhất và phát hành chính thức; `.gitlab-ci.yml` đóng vai trò bản sao đối chiếu đồng bộ.
   - Chuẩn hóa toàn bộ các job CI, Docker và xác minh phát hành sang dùng `requirements.lock`, đồng thời tách riêng các phụ thuộc ML tùy chọn vào `requirements-extras.txt`.
   - Cưỡng chế **Chính sách Root NPM không phụ thuộc (Zero-Dependency):** tệp `package.json` ở thư mục gốc chỉ dùng thư viện chuẩn Node.js (không có `dependencies`/`devDependencies`); bất kỳ phụ thuộc npm nào thêm vào gốc đều phải đi kèm `package-lock.json` đã commit và bị chặn cơ học trong `lint_ai_docs.py` cũng như `publish_npm.yml`.
2. **Cảm biến chống lệch nguồn chân lý duy nhất (`tools/lint/lint_ai_docs.py`):**
   - Bổ sung `GovernanceDriftFindingDTO`, `MaintainabilityDriftReportDTO`, và `audit_quality_gate_and_manifest_drift()` gắn vào Gate 4 (`lint_ai_docs.py`) để fail-closed trước các vi phạm: (a) nhãn cổng lỗi thời `9`/`10` trên tài liệu cửa ngõ, `action.yml` và workflow, (b) phiên bản ghim thiếu hoặc đảo ngược giữa `requirements-dev.txt` và `requirements.lock`, (c) phụ thuộc root npm không khóa phiên bản, và (d) lệch phiên bản giữa `models_manifest.json::hub_version` với `package.json::version`.
   - Gắn nhãn tường minh các báo cáo sức khỏe lịch sử (`docs/reports/PROJECT_HEALTH_REPORT.md`) là ảnh chụp tĩnh (non-live snapshots).
3. **Facade SDK nạp trễ theo PEP 562 và phân rã nguyên khối bảo toàn Facade:**
   - Chuyển đổi `synapse/__init__.py` sang PEP 562 `__getattr__` + `__dir__` (`resolve_lazy_synapse_attribute`), trì hoãn việc import toàn bộ 13 gói con cho tới lần truy cập đầu tiên mà vẫn bảo toàn 100% `__all__` và các bí danh.
   - Tách các lát cắt miền gắn kết, phi chu trình phía sau các facade tương thích ngược 100% (xác minh bằng `verify_facade_export_parity()` và `arch_boundary_guard.py`) và đưa các mô-đun mới tách vào nhóm `[[tool.mypy.overrides]]` nghiêm ngặt:
     - `tools/design/super_plan_engine.py` (3,425 -> 2,122 LOC) -> `tools/design/super_plan_routing.py`
     - `tools/orchestration/solo_runner.py` (3,155 -> 2,158 LOC) -> `tools/orchestration/solo_phase_certifier.py`
     - `tools/orchestration/plan_review_auditor.py` (3,107 -> 2,099 LOC) -> `tools/orchestration/plan_reconciliation_core.py` + bộ kiểm thử chuyên biệt `tests/test_plan_review_reconciliation.py`
4. **Minh bạch bảo mật và gia cố container:**
   - Đồng bộ 1:1 danh sách ngoại lệ Bandit CLI trong `validate_skills.yml` với `pyproject.toml` (gỡ bỏ `B307,B102` lỗi thời) và chạy `pip-audit` trực tiếp trên `requirements.lock`.
   - Thay thế `chmod 777 /workspace` bằng `chmod 755 /workspace` trong `Dockerfile`, ghim `docker-compose.yml` theo `${SYNAPSE_IMAGE_TAG:-5.4.2}`, và kiểm kê toàn bộ 23 mô-đun có khả năng kết nối ra ngoài theo từng nhóm (định kỳ có thể tắt, chủ động bật, hoặc stdio localhost) trong `SECURITY.md`.

## 3. Kết quả gia cố pha 2 (thực hiện ngày 2026-12-12)

1. **Phân rã nguyên khối lát cắt thứ hai (không vòng lặp import, tương thích Facade 100%):**
   - `tools/design/super_plan_engine.py`: `3,425 -> 1,209` LOC (`-65%`), tách ra `super_plan_routing.py` (`1,466`) và `super_plan_scaffold.py` (`1,004`).
   - `tools/orchestration/solo_runner.py`: `3,155 -> 679` LOC (`-78%`), tách ra `solo_phase_certifier.py` (`1,147`), `solo_debate_oracle.py` (`553`), và `solo_purple_engine.py` (`1,121`).
   - `tools/orchestration/plan_review_auditor.py`: `3,107 -> 1,049` LOC (`-66%`), tách ra `plan_reconciliation_core.py` (`1,066`) và `plan_review_provenance.py` (`1,131`).
   - `tools/contrib/dashboard_generator.py`: `2,431 -> 746` LOC (`-69%`), tách ra `dashboard_html_renderer.py` (`1,751`).
   - `tools/core/cli.py`: `1,171 -> 914` LOC (`-22%`), tách ra `cli_help_parser.py` (`371`).
2. **Lớp bảo vệ đồng nhất chống lệch Manifest và Catalog:**
   - Mở rộng `tools/lint/lint_ai_docs.py::audit_quality_gate_and_manifest_drift()` để kiểm định toàn bộ 10 manifest có đánh phiên bản (`skills_manifest.json`, `agents_manifest.json`, `models_manifest.json`, `agentskills.json`, `plugin.json`, `.claude-plugin`, `.cursor-plugin`, `.codex-plugin`, `.release-please-manifest.json`, `synapse.config.json`) cùng tính khớp số lượng của `skills_index.json`.
   - Đồng bộ danh sách loại trừ trong `tools/tools_schema.json` cho các script chuẩn đo ADR-0052 (`distill_corpus_benchmark.py`, `paired_provider_benchmark.py`), đưa `cli_schema_sentinel.py --check --fail-unregistered` về `0` sai lệch.
   - Khóa cứng `twine==7.0.0` trong `requirements.lock` và gỡ lệnh `pip install twine` không ghim phiên bản khỏi `publish_pypi.yml`.
3. **Không bỏ qua Bandit toàn cục và mở rộng nhóm Mypy nghiêm ngặt:**
   - Thay `shell=use_shell` bằng hằng tường minh `shell=False` trong `tools/lint/micro_mutator.py`, triệt tiêu toàn bộ cảnh báo Bandit `B602` mức Cao mà không cần ức chế.
   - Chú thích toàn bộ 61 phát hiện mức Trung bình đã kiểm toán trên 29 tệp bằng comment theo từng dòng `# <rationale> (owner:@TeeVee98 review:2027-06-30)  # nosec Bxxx`, dọn sạch `pyproject.toml::tool.bandit.skips = []` và gỡ bỏ cờ `-s` trong `.github/workflows/validate_skills.yml`.
   - Mở rộng nhóm mypy nghiêm ngặt (`disable_error_code = []`) từ 12 lên 18 mô-đun (+50%).

## 4. Kết quả gia cố pha 3 (thực hiện ngày 2026-12-12)

1. **Trình phân tích XML chống XXE tập trung (`tools/core/safe_xml.py`):**
   - Thay thế 16 điểm gọi `xml.etree.ElementTree.parse` / `fromstring` rải rác mang `# nosec B314` trong `tools/` bằng hàm tập trung `safe_parse()` / `safe_fromstring()` ưu tiên `defusedxml` khi có sẵn và từ chối đóng an toàn `<!DOCTYPE` / `<!ENTITY` ở chế độ dự phòng không phụ thuộc (air-gapped).
   - Bổ sung bộ kiểm thử 4 kịch bản chuyên biệt tại `tests/test_safe_xml.py`; đưa `tools.core.safe_xml` vào nhóm mypy nghiêm ngặt.
2. **Phân rã `tools/orchestration/solo_contracts.py` (`2,223 -> 1,356` LOC):**
   - Tách `tools/orchestration/solo_tautology_and_context.py` (`922` LOC) phía sau facade tương thích ngược 100%; nâng nhóm mypy nghiêm ngặt lên **20 mô-đun** (`+67%` so với mốc nền `12`).
3. **Hội tụ toàn bộ test suite với 0 lỗi:**
   - Cập nhật `tests/test_stream_admission_pool.py` để giải nén bộ 9 giá trị (9-tuple) theo ADR-0052 trả về từ `multi_model_gateway._invoke_single_candidate`.
   - Xác minh sự tương đồng của `tiktoken` + `defusedxml` + `twine` giữa `requirements-dev.txt` và `requirements.lock`, đồng thời đồng bộ cận dưới `[build-system]` lên `setuptools>=75.8.0`.

## 5. Hệ quả và tồn đọng dài hạn còn lại

- **Tích cực:** Triệt tiêu hoàn toàn sự phân kỳ âm thầm giữa CI và lockfile, thu gọn cả 6 khối nguyên khối lớn (`super_plan_engine`, `solo_runner`, `plan_review_auditor`, `dashboard_generator`, `solo_contracts`, `tools/core/cli`), đạt 0 lỗi trên các lượt chạy thực tế của `ruff`, `mypy` (356 tệp), `bandit -ll` (0 ngoại lệ toàn cục) và `cli_schema_sentinel --fail-unregistered`, đồng thời chứng minh độ phủ dòng thực nghiệm toàn bộ suite đạt `74.91% >= 70.00%`.
- **Tồn đọng dài hạn còn lại (hoãn lại):**
  1. Sinh các mục `--hash=sha256:...` mật mã đa nền tảng trong `requirements.lock` cho các wheel Linux/macOS/Windows (qua `uv pip compile --universal --generate-hashes`) và ghim phiên bản `apt-get` Debian trong `Dockerfile` vào đợt dựng lại bản phát hành container.
  2. Chuyển dịch dần các mô-đun còn lại ra khỏi danh sách ức chế toàn cục `[tool.mypy]` vào nhóm nghiêm ngặt `disable_error_code = []`, và phân rã `bin/native-linter.js` (`2,021` LOC) ở lần chạm tính năng tiếp theo.
