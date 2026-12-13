<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
-->

# ADR-0023: Nâng cấp toàn diện Synapse Hub v5.0 — AST đa ngôn ngữ lai, QA LSP phổ quát, phân tầng CLI, TMS/Cloud Grid doanh nghiệp và chứng nhận benchmark thực tế

- **Trạng thái:** Đã phê duyệt và chứng nhận
- **Ngày:** 2026-11-26
- **Người quyết định:** Đội kiến trúc lõi Synapse Hub (thực thi `/solo` Tier-2 Deep Super-Plan)
- **Ghi nhận tác giả:** Thế Vị (@TeeVee98) theo giấy phép MIT (`tools/core/author_integrity.py` giữ nguyên)

---

## 1. Bối cảnh và vấn đề cần giải quyết

Synapse Hub v4.9.0 đã đạt hiệu quả tốt trong việc phát hiện lỗi tĩnh trên từng file riêng lẻ cùng 11 cổng kiểm định, tuy nhiên quá trình triển khai thực tế tại các đội QA đa ngôn ngữ ở quy mô doanh nghiệp đã bộc lộ năm điểm nghẽn về mặt kiến trúc:

1. **Mù assertion xuyên file trong POM và gói ngữ pháp tùy chọn đã lỗi thời:** Các phương thức Page Object đóng gói sẵn assertion (`checkoutPage.confirmOrderComplete()`, `dashboardPage.ensureHeaderReady()`) dễ bị cảnh báo dương tính giả `FAKE_PASS_NO_ASSERTION` nếu không đặt tên theo mẫu `verify*`/`assert*`. Trong khi đó, nhóm phụ thuộc tùy chọn `[treesitter]` vẫn dựa vào `tree-sitter-languages` đã ngừng bảo trì và không tương thích với Python 3.12–3.13.
2. **Bề mặt hơn 150 lệnh CLI dàn phẳng:** Các luồng công việc hằng ngày phải cạnh tranh mức độ hiển thị trong `--help` với khoảng 143 lệnh nghiên cứu và đóng góp chuyên biệt.
3. **Phân mảnh hệ sinh thái IDE:** Chẩn đoán lỗi thời gian thực chỉ hoạt động trong tiện ích mở rộng JS trên VS Code, khiến người dùng các IDE JetBrains (IntelliJ, PyCharm, WebStorm, Aqua) và Neovim chưa có tính năng lint trực tiếp hay Quick-Fix gốc.
4. **Thiếu hụt tích hợp TMS và Cloud Grid doanh nghiệp:** `ALMBridge` đã hỗ trợ Jira/Xray/TestRail nhưng chưa có adapter đồng bộ cho Zephyr Scale, Qase.io và ReportPortal; `SynapseGrid` chưa có bộ sinh cấu hình capability W3C/Playwright chuẩn hóa kèm che ẩn thông tin xác thực cho BrowserStack, Sauce Labs và LambdaTest.
5. **Lệch phiên bản và tồn đọng vệ sinh kho mã nguồn:** Chuỗi cũ `10 Quality Gates` vẫn còn sót trong các manifest của CLI/VS Code/MCP; ba kế hoạch triển khai v4 đã hoàn tất ở thư mục gốc cùng một file nhị phân `.vsix` `v4.6.5` cũ chưa được dọn dẹp; và các tài liệu `docs/ARCHITECTURE*.md` vẫn ghi tên gói PyPI là `agent-qa` thay vì `synapse-hub`.

---

## 2. Các phán quyết kiến trúc cốt lõi

- **Phán quyết 1 (Lõi không phụ thuộc lai + `tree-sitter-language-pack` tùy chọn + bộ lập chỉ mục assertion POM xuyên file):** Giữ nguyên nguyên tắc không có phụ thuộc bắt buộc thông qua `tools/context/pom_assertion_indexer.py` (duyệt BFS ngược chống vòng lặp để truy vết các assertion kế thừa/lồng nhau trong Page Object tới độ sâu `max_depth=3`), nâng cấp gói tùy chọn `[treesitter]` lên `tree-sitter>=0.23.0` + `tree-sitter-language-pack>=0.6.0`, và tích hợp phân tích cú pháp trực tiếp vào `infer_linter.py`, `micro_mutator.py` cùng `omni_parser.py` phân vùng theo dấu ngoặc nhọn.
- **Phán quyết 2 (Phân tầng CLI 2 lớp tương thích ngược + bánh cóc chất lượng):** Đưa 12 lệnh lõi chuẩn (`lint`, `fix`, `verify`, `mutate`, `distill`, `analyze`, `export-excel`, `scaffold-tc`, `mcp-serve`, `lsp`, `doctor`, `new`) lên tầng chính, gom các công cụ chuyên biệt vào `synapse lab <subcommand>` / `--list`, giữ 100% alias cấp cao cũ hoạt động trong `cli_specs.json` và `bin/agent-qa.js`, mở rộng cấu hình kiểm tra kiểu nghiêm ngặt `mypy`, và nâng sàn độ phủ kiểm thử (`60` -> `65`).
- **Phán quyết 3 (Stdio LSP 3.17 phổ quát + TMS/Cloud Grid doanh nghiệp + cổng FPR thực nghiệm):** Phát hành `tools/mcp/qa_lsp_server.py` không phụ thuộc ngoài (`synapse lsp`), đồng bộ manifest VS Code/MCP lên 11 cổng chất lượng (11 Quality Gates) và `synapse_lsp_health`, mở rộng `alm_bridge.py` (`zephyr`, `qase`, `reportportal`) cùng `synapse_grid.py` (`browserstack`, `saucelabs`, `lambdatest` có che ẩn `***REDACTED***`), đồng thời áp đặt ngưỡng thực nghiệm `FPR <= 5.0%` / `Recall >= 95.0%` / `P95 <= 50.0ms` qua `benchmarks/real_world_fpr_runner.py`.

---

## 3. Biên lai kiểm chứng và chứng nhận thực nghiệm

| Cổng kiểm chứng | Mục tiêu / Câu lệnh | Kết quả thực nghiệm đo được |
| :--- | :--- | :--- |
| **Dynamic Mutation Sentinel (M1)** | `tools/context/pom_assertion_indexer.py` | **ĐẠT (PASSED)** — tỷ lệ tiêu diệt đột biến `84.21%` (`16/19` bị tiêu diệt, ngưỡng `>= 80.0%`) |
| **Dynamic Mutation Sentinel (M5)** | `tools/mcp/qa_lsp_server.py` | **ĐẠT (PASSED)** — tỷ lệ tiêu diệt đột biến `80.0%` (`16/20` bị tiêu diệt, ngưỡng `>= 80.0%`) |
| **Kiểm tra kiểu tĩnh nghiêm ngặt (`mypy`)** | `pom_assertion_indexer`, `qa_lsp_server`, `plan_schema_sentinel`, `cli_schema_sentinel` | **ĐẠT (PASSED)** — `0` lỗi trên toàn bộ các module bật chế độ nghiêm ngặt |
| **Benchmark FPR thực tế (M8)** | `python benchmarks/real_world_fpr_runner.py --json` | **ĐẠT (PASSED)** — `51` trường hợp, `0` FP (`FPR = 0.0% <= 5.0%`), recall `100.0%` (`>= 95.0%`), `P95 = 6.953 ms` (`<= 50.0 ms`) |
| **Đối soát CLI Schema & danh sách cho phép NPM** | `cli_schema_sentinel.py --check --json` & `test_cli_contracts.py` | **ĐẠT (PASSED)** — đã kiểm tra `79` công cụ, `drift_count == 0`; `12` lệnh lõi / `143` lệnh lab; khớp allowlist `1:1` |
| **Đồng bộ LSP & IDE / MCP 11 cổng** | `synapse lsp --check-health --json`, `editors/vscode/tests/linter.test.js`, `test_mcp_unified_server.py` | **ĐẠT (PASSED)** — LSP 3.17 `HEALTHY` (`0.012 ms`); VS Code đạt `11/11`; MCP đạt `5/5` |
| **Tự phản biện đối kháng (`--purple`)** | `solo_runner.py --purple` & `--neuro-symbolic` | **CERTIFIED_PURPLE** (`0` lỗi bắt buộc sửa trên 22 file thay đổi, `fan_in=7`, `has_cycle=false`) |
| **Kỷ luật song ngữ & lint tài liệu** | `invariant_checker.py --rule 16 --json` & `lint_ai_docs.py` | **ĐẠT (PASSED)** — `0` vi phạm; toàn bộ công cụ/bộ test nêu trong tài liệu đều khớp trên đĩa |
| **Đóng gói (`setuptools` build)** | `setuptools.build_meta.build_wheel` & `build_sdist` | **ĐÃ XÁC MINH (VERIFIED)** — gói wheel và sdist `synapse-hub` chuẩn PEP 621 build sạch |
| **Vệ sinh không gian làm việc (M9–M10)** | `docs/plans/HISTORICAL_V4_PLANS_ARCHIVE.md` & `test_super_plan_and_harvester.py` | **ĐẠT (PASSED)** — đã lưu trữ 3 bản nháp cũ, gỡ file VSIX `v4.6.5` lỗi thời, giữ nguyên `implementation_plan_phase2_wiring.md` (`37/37` đạt) |
| **Gia cố AST sâu giai đoạn 2, POM định danh & RAM LSP (`test_v5_ten_of_ten_hardening.py`)** | `extract_tree_sitter_method_nodes`, `extract_tree_sitter_test_spans`, liên kết POM theo đối tượng nhận (receiver-qualified), RAM LSP không ghi đĩa qua `source_content`, FPR `--external-repo` & quy trình OIDC `publish_pypi.yml` | **ĐÃ CHỨNG NHẬN (`RED -> GREEN -> MUTATION -> PURPLE`)** — Không tạo file tạm trên đĩa trong LSP, chặn xung đột tên phương thức giữa các đối tượng nhận (`StringUtil.validate` != `CheckoutPage.validate`), bổ sung workflow PyPI OIDC theo PEP 740 |

---

## 4. Hệ quả và ranh giới khôi phục (Rollback)

- **Tích cực:** Các đội ngũ sử dụng Playwright TS/Python, Cypress, Katalon Groovy, Java Selenium, JetBrains IDEs, Neovim, VS Code, Zephyr Scale, Qase.io, ReportPortal, BrowserStack, Sauce Labs và LambdaTest đều có hỗ trợ đa ngôn ngữ hạng nhất mà không cần cài đặt phụ thuộc ngoài bắt buộc.
- **Đánh đổi:** Sự tương đồng hành vi giữa bộ phân tích máy trạng thái viết bằng thư viện chuẩn và bộ phân tích tùy chọn `tree-sitter-language-pack` phải luôn được bảo vệ bởi bộ kiểm thử hồi quy; đồng thời các alias CLI cấp cao cũ vẫn cần được duy trì song song với `synapse lab <cmd>`.
- **Khôi phục (Rollback):** Toàn bộ 11 mốc triển khai đều đi kèm hook khôi phục xác định theo đúng phạm vi đường dẫn thông qua `tools/lint/plan_schema_sentinel.py::rollback_path_scoped_detailed`.
