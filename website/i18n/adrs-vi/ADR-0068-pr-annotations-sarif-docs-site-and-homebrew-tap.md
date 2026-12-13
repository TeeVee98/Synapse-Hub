<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
-->

# ADR-0068: Chú thích trực tiếp trên GitHub PR, quét mã SARIF, cổng tài liệu tương tác VitePress và Homebrew Tap đa kiến trúc

- **Trạng thái:** Đã phê duyệt (Chứng nhận DoD)
- **Ngày:** 2026-12-13
- **Kế hoạch nguồn:** `.synapse/plans/upgrade-distribution-and-developer-reach-to-10-1.md`
- **Mở rộng từ:** `ADR-0057` (`docs/adr/ADR-0057-npm-package-footprint-and-git-hygiene-budget.md`), `ADR-0059` (`docs/adr/ADR-0059-cli-dx-stratification-init-wizard-and-roi-dashboard.md`), `ADR-0064` (`docs/adr/ADR-0064-slsa-binary-attestation-and-lockfile-cve-automation.md`)

## Bối cảnh

Trước đây Synapse Hub chỉ cung cấp một tệp `action.yml` tối giản 55 dòng, một mô-đun `tools/report/sarif_exporter.py` gồm 5 luật chưa được nối vào luồng chính, 1.7 MB tài liệu Markdown không có cổng tìm kiếm hay playground tương tác, và 3 bản binary độc lập còn thiếu Intel macOS, ARM64 Linux, tệp `SHA256SUMS.txt` cho binary và kênh phân phối Homebrew Tap.

## Quyết định

1. **Bus thu thập phát hiện cổng chất lượng an toàn đa luồng và chuẩn OASIS SARIF v2.1.0 thống nhất:**
   - Bổ sung `GateFindingDTO`, `LAST_GATE_FINDINGS`, `record_gate_finding`, `clear_gate_findings` và `get_gate_findings_snapshot` được bảo vệ bởi `_METRICS_LOCK` trong `tools/core/gates/base.py`, giữ nguyên hợp đồng trả về kiểu `bool` tương thích ngược của các cổng.
   - Gắn đo lường vào các cổng 1, 2, 3, 6 và 7 (cầu nối JSON của `infer_linter`) để phát ra danh sách phát hiện có cấu trúc theo tệp/dòng vào `verify_all_report.json["findings"]`, đồng thời thêm cờ `--format sarif` + `--sarif-out <path>` cho `tools/core/verify_all.py`.
   - Nâng cấp `tools/report/sarif_exporter.py` lên 12 quy tắc chuẩn (`SYNAPSE001`–`SYNAPSE012`) kèm thẻ CWE, `help.markdown`, `partialFingerprints` SHA-256 tất định và hàm `export_verify_report_to_sarif()`.
2. **Trình gắn chú thích PR GitHub thuần thư viện chuẩn và `action.yml` v2:**
   - Tạo `tools/report/github_pr_annotator.py` hỗ trợ lệnh workflow GitHub đã thoát ký tự an toàn (`::error file=...`), lọc theo hunk của unified-diff để gom nhận xét review trên PR (giới hạn tối đa 30), cập nhật lũy đẳng bình luận tổng kết ghim sẵn (`<!-- synapse-hub-pr-summary -->`), bảng điểm `$GITHUB_STEP_SUMMARY` và suy giảm an toàn khi gặp lỗi HTTP 401/403 trên PR từ nhánh fork.
   - Gia cố `action.yml` bằng các action ghim cứng theo mã SHA 40 ký tự hex (`setup-python`, `github/codeql-action/upload-sarif` chạy với `if: always()`), ràng buộc đầu vào chỉ qua biến môi trường, đầu ra có cấu trúc và tự áp dụng tải lên SARIF trong `.github/workflows/security_audit.yml`.
3. **Cổng tài liệu VitePress tách biệt và Interactive Playground không cần backend:**
   - Tạo `tools/report/generate_docs_site.py` biên dịch từ một nguồn chuẩn duy nhất gồm `skills_index.json` (51 kỹ năng), `cli_specs.json` + `CORE_CLI_COMMANDS` (14 lệnh CLI cốt lõi + 4 namespace), thư mục `docs/` song ngữ và các ADR vào `website/generated/`, đi kèm kiểm tra liên kết `--check` và làm sạch Markdown an toàn cho trình biên dịch Vue.
   - Cô lập VitePress 1.x bên trong `website/` (`website/package.json`, `website/package-lock.json`, `website/.vitepress/config.mts`, `InteractivePlayground.vue`) tích hợp tìm kiếm cục bộ MiniSearch, giao diện song ngữ EN/VI, 3 tab Playground chạy hoàn toàn phía client (Trình khám phá 51 kỹ năng, Trình dựng lệnh 14 CLI cốt lõi, Live QA Linter + xem trước PR/SARIF), không làm tăng dung lượng gói npm gốc (đạt chuẩn `npm_package_budget_sentinel` P1) và pipeline CI/CD GitHub Pages phân tách đặc quyền (`.github/workflows/deploy_docs.yml`).
4. **Binary độc lập đa kiến trúc và tự động hóa Homebrew Tap:**
   - Mở rộng `.github/workflows/build_binaries.yml` lên 5 mục tiêu khi bổ sung `synapse-macos-x64` (`macos-15-intel`) và `synapse-linux-arm64` (`ubuntu-24.04-arm`), tất cả đều có chứng thực SLSA v1.
   - Tạo công cụ fail-closed `tools/core/generate_homebrew_formula.py` sinh tệp `Formula/synapse-hub.rb` với kiểm tra nghiêm ngặt SHA-256 64 ký tự hex, kiểm tra cú pháp Ruby (`ruby -c`) và các liên kết lệnh `synapse`/`synapse-hub`/`agent-qa`.
   - Tích hợp chứng thực SLSA cho `dist/bin/SHA256SUMS.txt` và bước đồng bộ `publish-homebrew` an toàn (`TeeVee98/homebrew-tap` bảo vệ bởi `secrets.HOMEBREW_TAP_TOKEN`) vào `.github/workflows/release.yml`.

## Hệ quả

- Các kho mã hạ nguồn dùng Action `TeeVee98/Synapse-Hub` nhận ngay chú thích trực tiếp trên từng dòng PR, bình luận tổng kết ghim sẵn và cảnh báo trên GitHub Security Code Scanning ngay cả khi các Cổng chất lượng báo trượt.
- Tài liệu, 51 kỹ năng và 14 lệnh CLI cốt lõi luôn xuất phát từ một nguồn chuẩn duy nhất, không lệch bản trên GitHub Pages và không làm phình gói phân phối npm hay PyPI.
- Người dùng macOS (Apple Silicon & Intel) và Linux (ARM64 & x64) có thể cài trực tiếp bản binary độc lập đã chứng thực qua lệnh `brew install teevee98/tap/synapse-hub`.

## Kiểm chứng

- `python3 -m pytest tests/test_sarif_and_pr_annotations.py tests/test_github_pr_annotator.py tests/test_action_sarif_contract.py tests/test_docs_site_generator.py tests/test_docs_workflow_contract.py tests/test_homebrew_formula.py -q`
- `python3 tools/report/generate_docs_site.py --output website --json && npm --prefix website run docs:build`
- `python3 tools/orchestration/solo_runner.py --mutation --target tools/report/github_pr_annotator.py --test-cmd "python3 -m pytest tests/test_github_pr_annotator.py" --threshold 80.0 --json`
- `python3 tools/orchestration/solo_runner.py --mutation --target tools/core/generate_homebrew_formula.py --test-cmd "python3 -m pytest tests/test_homebrew_formula.py" --threshold 80.0 --json`
- `python3 tools/lint/npm_package_budget_sentinel.py --profile p1 --json`
- `python3 tools/core/verify_all.py --mode hub --tier impact`
