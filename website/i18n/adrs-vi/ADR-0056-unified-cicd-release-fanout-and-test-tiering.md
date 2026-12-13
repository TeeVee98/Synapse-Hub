<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
-->

# ADR-0056: Hợp nhất luồng phát hành CI/CD dạng tỏa nhánh, phân tầng kiểm thử nhanh/chậm và chia shard E2E

- **Trạng thái:** Đã phê duyệt (đạt chứng nhận DoD)
- **Ngày:** 2026-12-13
- **Tác giả:** Thế Vị (@TeeVee98)
- **Thay thế / Mở rộng:** Các workflow phát hành (`publish_npm.yml`, `publish_pypi.yml`, `docker.yml`, `build_binaries.yml`, `publish_vscode.yml`), `validate_skills.yml`, `ci_quality_gates.yml`

---

## 1. Bối cảnh và các điểm nghẽn đo được (v5.5.1 / HEAD `187cc6a`)

Khảo sát thực nghiệm các phiên chạy GitHub Actions trên bản `v5.5.1` (`accb3a0`) và nhánh `main` (`187cc6a`) cho thấy năm điểm nghẽn cấu trúc đẩy tổng thời gian phát hành lên **17m 42s** (chạm ngưỡng timeout 720 giây / 12 phút của `hub_publisher.py`) và thời gian CI trên `main` lên **20m 32s**:

1. **Chạy trùng lặp 4–5 lần trọn bộ 4.254 bài kiểm thử mỗi lần đẩy tag:**
   - `publish_npm.yml` chạy `verify_all.py --mode hub --parallel` (Gate 7 = toàn bộ 4.254 bài test) rồi ngay sau đó lại chạy tuần tự `pytest tests --ignore=tests/aut_api ... --cov=tools` trong cùng một job (2 lượt chạy toàn bộ trong một workflow -> 17m 42s).
   - `publish_pypi.yml` (11m 27s) và `docker.yml` (12m 09s) tự kích hoạt độc lập trên `tags: ['v*']` và chạy lại trọn bộ 4.254 bài test song song nhau.
   - `publish_pypi.yml` thiếu lệnh gọi tường minh `pytest -n auto --dist loadfile` (`uses_xdist=False`).
   - `build_binaries.yml` và `publish_vscode.yml` chạy thẳng theo `tags: ['v*']` mà không chờ các cổng kiểm định hoàn tất.
2. **Đánh dấu pytest `slow` chưa được sử dụng (`0/389` file):**
   - `pyproject.toml` đã khai báo `slow: Slow subprocess/packaging/integration test marker`, nhưng 0 trên 389 module kiểm thử gắn marker này dù có tới 69 module khởi chạy các tác vụ nặng như subprocess/đóng gói/wheel/venv.
   - `validate_skills.yml` chạy toàn bộ 4.254 bài test không chia shard trên `windows-latest`.
3. **Độ song song E2E Playwright thấp và không lưu đệm tải trình duyệt:**
   - `ci_quality_gates.yml` giới hạn `e2e-crm-suite` ở `max-parallel: 2` cho 4 shard (2 đợt chạy nối tiếp; Shard 4/4 tốn 10m 00s) và tải lại toàn bộ Chromium, Firefox, WebKit ở từng shard.
4. **Ràng buộc nền tảng OIDC Trusted Publishing:**
   - **PyPI Trusted Publishing (PEP 740 OIDC)** không cho phép đặt `pypa/gh-action-pypi-publish` bên trong reusable workflow dùng `workflow_call`; job xuất bản bắt buộc phải nằm trực tiếp trong file workflow cấp cao nhất.
   - **NPM Trusted Publishing (OIDC)** xác thực tên file của workflow gọi ở cấp cao nhất (`release.yml`), không phải reusable workflow.

---

## 2. Quyết định kiến trúc

1. **Một bộ điều phối phát hành duy nhất theo tag (`release.yml`) + xác minh tái sử dụng (`_reusable_verify_suite.yml`):**
   - `.github/workflows/release.yml` trở thành workflow **duy nhất** được kích hoạt bởi `push: tags: ['v*']`.
   - Workflow này gọi `.github/workflows/_reusable_verify_suite.yml` **một lần duy nhất** cho mỗi tag:
     - `static-and-fast-unit`: 11 cổng chất lượng (`--fast`), kiểm tra tác giả/phiên bản/lockfile, kiểm thử đơn vị Node gốc, và Fast Unit pytest (`-m "not slow"` kèm `-n auto --dist loadfile --cov=tools`).
     - `slow-packaging-suite` (chia 2 shard song song): kiểm thử Slow Packaging/Subprocess pytest (`-m "slow" --shard-index 1|2 --shard-total 2 -n auto --dist loadfile --cov=tools`).
     - `coverage-and-receipt`: gộp đủ 3 mảnh dữ liệu độ phủ (`coverage combine && coverage report --fail-under=80`) và xuất tạo tác biên lai gắn commit `reports/dod_verification_receipt.json` (`if-no-files-found: error`, `retention-days: 7`).
   - Ngay khi `verify-release` thành công, `release.yml` tỏa nhánh song song tới:
     - **Các job phát hành OIDC đặt trực tiếp ở cấp cao nhất:** `publish-npm`, `publish-pypi` (PEP 740), `publish-vscode`, cùng `publish-github-packages` và `create-release` (đính kèm SBOM, tệp nén, checksum và tệp nhị phân đa nền tảng).
     - **Các workflow hạ nguồn tái sử dụng:** `docker.yml` (`verified_by_release: true`, bỏ qua bước chạy lặp 4.254 test trong khi vẫn giữ `verify`/`build-and-push` và các cổng đóng lỗi nghiêm ngặt cho PR/dispatch) và `build_binaries.yml`.
   - Các workflow cũ `publish_npm.yml`, `publish_pypi.yml` và `publish_vscode.yml` được giữ lại dưới dạng workflow khôi phục thủ công chỉ chạy qua `workflow_dispatch`, với một lượt xác minh duy nhất và gọi rõ `pytest -n auto --dist loadfile` (`uses_xdist=True`).

2. **Phân tầng kiểm thử nhanh/chậm bằng AST tất định và chia shard không phụ thuộc ngoài:**
   - Bổ sung `tools/core/pytest_tier_classifier.py` (bộ phân loại AST chỉ đọc + bộ chia shard gom nhóm theo file theo thuật toán LPT) và móc nối vào `tests/conftest.py` (tự động gắn marker `tryfirst=True` + plugin lọc hậu kỳ `--shard-index`/`--shard-total` với `trylast=True`).
   - Đã xác minh phân hoạch rời nhau 100% trên toàn bộ bộ test Hub (`191` file nhanh / `1.797` bài unit test thuần chạy trong `16.68s` + `197` file chậm / `2.468` bài subprocess/đóng gói/E2E chia đều `1.234 / 1.234` = `4.265/4.265`).
   - Mở rộng `tools/core/gates/gate_07_infer_linter.py` với các biến môi trường trong danh sách cho phép `SYNAPSE_GATE7_MARKER` và `SYNAPSE_GATE7_SHARD` (mặc định đóng lỗi nghiêm ngặt chạy 100% toàn bộ bộ test khi không thiết lập).
   - Chia `windows-latest` thành 2 nhánh song song trong `validate_skills.yml` và sắp xếp chạy Fast Unit trước Slow trên runner chính.

3. **Tăng tốc Playwright E2E và khả năng quan sát CI/phát hành:**
   - Tăng `max-parallel` của `e2e-crm-suite` trong `ci_quality_gates.yml` từ `2` lên `4`, bổ sung `actions/cache` ghim theo mã băm SHA cho `~/.cache/ms-playwright`, và thêm lối đi nhanh `docs_only` chỉ áp dụng cho PR (trong khi vẫn giữ 100% thực thi đầy đủ trên `main`, `workflow_dispatch` và nhánh RC).
   - Cập nhật `tools/core/hub_publisher.py` để theo dõi `release.yml` với cơ chế tự động dự phòng về `publish_npm.yml`.
   - Bổ sung `classify_workflow_run_outcomes` và `render_release_slo_markdown` trong `tools/report/ci_summary_generator.py` nhằm tách bạch trạng thái `cancelled_by_superseding_commit` khỏi lỗi thật.

---

## 3. Danh mục cấu hình OIDC một lần trước khi phát hành (không gián đoạn)

Trước khi đẩy tag `v*` kế tiếp, cần thêm `release.yml` làm một Trusted Publisher bổ sung (cả PyPI lẫn NPM đều cho phép nhiều Trusted Publisher hoạt động song song nên các cấu hình `workflow_dispatch` hiện tại vẫn tiếp tục chạy bình thường):

1. **PyPI (`pypi.org/manage/project/synapse-hub/settings/publishing/`):** Thêm GitHub Publisher `TeeVee98/Synapse-Hub`, workflow `release.yml`, môi trường `pypi`.
2. **NPM (`npmjs.com/package/@teevee98/synapse-hub/access`):** Thêm Trusted Publisher `TeeVee98/Synapse-Hub`, cấp quyền phát hành OIDC trực tiếp cho `release.yml` và workflow khôi phục thủ công `publish_npm.yml`.
3. **VS Code Marketplace:** Cấp quyền cho `release.yml` thực hiện phát hành OIDC.

---

## 4. Mục tiêu SLO phát hành và CI

| Chỉ số | Mốc nền (v5.5.1) | Mục tiêu (sau ADR-0056) | Cơ chế thực thi |
| :--- | :---: | :---: | :--- |
| Tag -> Kênh phát hành đầu tiên | ~11m 27s | `<= 4.0m` | `release.yml` xác minh một lần + tỏa nhánh |
| Tag -> Hoàn tất mọi kênh phát hành | ~17m 42s | `<= 5.5m` | Song song NPM, PyPI, Docker, Binaries, VS Code |
| Phản hồi Fast Unit (`-m "not slow"`) | Không có (nguyên khối) | `< 30s` | `pytest_tier_classifier.py` + `conftest.py` |
| Tổng thời gian CI nhánh `main` (`ci_quality_gates.yml`) | 20m 32s | `<= 10.0m` | `max-parallel: 4` + bộ nhớ đệm trình duyệt Playwright |
| Sàn độ phủ câu lệnh | `>= 80.0%` | `>= 80.0%` (giữ nguyên) | `coverage combine && coverage report --fail-under=80` |
