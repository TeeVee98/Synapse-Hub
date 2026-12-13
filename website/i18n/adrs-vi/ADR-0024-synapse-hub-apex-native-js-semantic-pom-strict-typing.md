<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
-->

# ADR-0024: Nâng cấp kiến trúc đỉnh cao Synapse Hub v5.1 — Linter Node.js gốc không cần Python, đồ thị kế thừa/fixture POM ngữ nghĩa, kiểm tra kiểu nghiêm ngặt cho hơn 145 module và chế độ client tinh gọn

- **Trạng thái:** Đã phê duyệt và chứng nhận
- **Ngày:** 2026-11-26
- **Người quyết định:** Đội kiến trúc lõi Synapse Hub (thực thi `/solo` Tier-2 Deep Super-Plan)
- **Ghi nhận tác giả:** Thế Vị (@TeeVee98) theo giấy phép MIT (`tools/core/author_integrity.py` giữ nguyên)

---

## 1. Bối cảnh và vấn đề cần giải quyết

Sau đợt nâng cấp AST đa ngôn ngữ và LSP ở bản v5.0 (`ADR-0023`), quá trình áp dụng trong các monorepo Frontend, Docker image CI chỉ có Node (`node:20-alpine`), máy trạm Windows và các đợt kiểm toán phân tích tĩnh nghiêm ngặt đã chỉ ra bốn lỗ hổng kiến trúc:

1. **Khoảng trống vận hành không có Python:** `bin/agent-qa.js` lỗi ngay lập tức trên những môi trường không cài sẵn Python >= 3.10, khiến các runner Frontend và CI thuần Node không thể chạy `lint`, `fix`, `doctor`, `version` hay `help`.
2. **Các mẫu POM chuyên sâu trong monorepo TypeScript:** Bộ lập chỉ mục assertion POM xuyên file chưa lan truyền phương thức assertion kế thừa qua chuỗi `extends` nhiều tầng (`BasePage -> MidCheckoutPage -> VipCheckoutPage`), chưa phân giải được các biến destructuring từ Playwright `test.extend<Fixtures>`, và chưa truy vết được bí danh tái xuất qua barrel `index.ts` (`export { VipCheckoutPage as VipPO }`).
3. **Lỗi kiểu tĩnh và lỗi runtime tiềm ẩn trong các gói lõi:** Cấu hình `[tool.mypy]` toàn cục đã tắt kiểm tra `arg-type`, `attr-defined` và `return` trên khoảng 97% kho mã nguồn, vô tình che khuất các nguy cơ sập chương trình thực sự ở `mcp_excel_server.py` (`list.get`), `codeact_engine.py` (`os.killpg` chỉ có trên POSIX gây lỗi trên Windows) và `benchmark_perf_runner.py` (`sum` trên kiểu `int | str`), cùng khoảng 90 lỗi kiểu dữ liệu rải rác tại `tools/lint/*`, `tools/core/*` và `tools/context/*`.
4. **Nghi thức thiết lập Spoke rườm rà và thiếu minh bạch về chế độ mô phỏng:** Các không gian làm việc Spoke mới khởi tạo bị thừa hưởng quy trình kiểm định nặng nề của Hub, trong khi các lệnh nghiên cứu heuristic ngoại tuyến (`cove`, `ai-eval`, `tot-exploratory`, `assertion-optimizer`) cần được gắn nhãn CLI `[Offline Heuristic]` rõ ràng kèm phân rã số liệu Gate 11 (`production_active: 9`, `offline_heuristic_simulation: 6`).

---

## 2. Các phán quyết kiến trúc cốt lõi

- **Phán quyết 1 (Bộ Linter & Auto-Fixer Node.js gốc không cần Python):** Xây dựng `bin/native-linter.js` không phụ thuộc ngoài (chỉ dùng thư viện chuẩn Node.js >= 18 gồm `fs`/`path`/`os`) hỗ trợ tách chú thích và chuỗi backtick về mặt từ vựng, lập chỉ mục assertion POM xuyên file, 6 bộ phát hiện lỗi lõi cộng với kiểm tra XPath thô theo chuẩn Clean POM, chế độ `--fix` nguyên tử lặp lại an toàn, xuất định dạng `--json`/`--sarif`, và các lệnh `doctor`/`version`/`help`. Tích hợp cờ `--engine {auto,python,native-js}` vào `bin/agent-qa.js` với cơ chế tự động chuyển dự phòng khi thiếu Python >= 3.10, được kiểm chứng khớp 1:1 với `tools/lint/infer_linter.py`.
- **Phán quyết 2 (Bánh cóc Mypy nghiêm ngặt cho hơn 145 module production lõi + khắc phục lỗi sập runtime + gắn nhãn mô phỏng):** Xóa sạch toàn bộ lỗi `arg-type`, `attr-defined` và `return` trên cả 6 gói production lõi (`tools/core.*`, `tools/lint.*`, `tools/context.*`, `tools/mcp.*`, `tools/alm.*`, `tools/transpiler.*`) cùng `tools/runtime/codeact_engine.py` và `tools/perf/benchmark_perf_runner.py`, khóa cứng cấu hình trong `pyproject.toml`, nâng sàn độ phủ toàn cục `fail_under` từ `65` lên `70`, bổ sung `tier_classification.counts` (`production_active: 9`, `offline_heuristic_simulation: 6`) cho Gate 11, và gắn tiền tố `[Offline Heuristic]` vào mô tả các lệnh lab nghiên cứu ngoại tuyến trong `tools/core/cli_specs.json`.
- **Phán quyết 3 (Đồ thị kế thừa/fixture/barrel POM ngữ nghĩa + hồ sơ client tinh gọn Zero-Ceremony):** Nâng cấp `tools/context/pom_assertion_indexer.py` và `tools/lint/infer_linter.py` với cơ chế lan truyền kế thừa nhiều tầng chống vòng lặp (`max_inheritance_depth=5`), trích xuất Playwright `test.extend<Fixtures>`, theo dõi bí danh barrel `index.ts`, và bộ nhớ đệm đồ thị theo khóa `mtime` (`P95 < 50ms`). Bổ sung `ceremony_level: "minimal"` và `gate_11_token_reduction: False` trong `tools/core/init_config.py`, cùng tùy chọn `--profile {starter,standard,enterprise}` trong `tools/core/sync_agent_rules.py` tạo ra cầu nối client gọn nhẹ dưới 35 dòng với `0` rò rỉ đường dẫn nội bộ của Hub.

---

## 3. Biên lai kiểm chứng và chứng nhận thực nghiệm

| Cổng kiểm chứng | Mục tiêu / Câu lệnh | Kết quả thực nghiệm đo được |
| :--- | :--- | :--- |
| **Tương đồng Native JS không Python (M1–M2)** | `pytest tests/test_native_js_python_parity.py -v` & `node bin/agent-qa.js lint examples/playwright-crm-suite --engine native-js --json` | **ĐẠT (PASSED)** — `5/5` bài test đối xứng/dự phòng/biên/SARIF đều qua (khớp mã lỗi `1:1` với Python); quét bộ mẫu CRM trong **`38.9ms`** (`< 50ms`), đã xác minh trên `PATH` không có Python |
| **Đồ thị POM ngữ nghĩa (M3)** | `pytest tests/test_semantic_pom_inheritance_fixtures.py tests/test_pom_assertion_indexer.py tests/test_infer_linter.py` | **ĐÃ CHỨNG NHẬN (`RED -> GREEN -> MUTATION`)** — Đã xác minh kế thừa `extends` 3 tầng, `test.extend<Fixtures>`, bí danh barrel, an toàn vòng lặp và fixture trùng tên không chứa assertion; `39/39` đạt |
| **Dynamic Mutation Sentinel (Trụ cột 3)** | `solo_runner.py --mutation --target tools/context/pom_assertion_indexer.py` | **CERTIFIED_MUTATION** — điểm tiêu diệt đột biến **`90.0%`** (`18/20` bị tiêu diệt, ngưỡng `>= 80.0%`) |
| **Dynamic Mutation Sentinel (Trụ cột 3)** | `solo_runner.py --mutation --target tools/core/sync_agent_rules.py` | **CERTIFIED_MUTATION** — điểm tiêu diệt đột biến **`100.0%`** (`20/20` bị tiêu diệt, ngưỡng `>= 80.0%`) |
| **Chứng minh phi chu trình Neuro-Symbolic** | `solo_runner.py --neuro-symbolic --target tools/context/pom_assertion_indexer.py` | **NEURO_SYMBOLIC_CERTIFIED** — `has_cycle = false` trên `15` cạnh phụ thuộc |
| **Khóa cứng `mypy` nghiêm ngặt trên 149 module (M4–M11)** | `python3 -m mypy tools/core tools/lint tools/context tools/mcp tools/alm tools/transpiler tools/runtime/codeact_engine.py tools/perf/benchmark_perf_runner.py` | **ĐẠT (PASSED)** — `Success: no issues found in 149 source files` (`0` lỗi đối với `arg-type`, `attr-defined`, `return`) |
| **Bánh cóc độ phủ & lớp bảo vệ Win32 (M11)** | `pytest tests/test_core_type_safety_and_win32_guards.py tests/test_gate_11_all_15_tiers.py tests/test_quality_gates_metrics.py` | **ĐẠT (PASSED)** — `46/46` đạt; `fail_under = 70`; đã xác minh mô phỏng timeout `codeact_engine` trên Win32 và chuẩn hóa dòng dạng list trong `mcp_excel_server` |
| **Hồ sơ client Zero-Ceremony (M10)** | `pytest tests/test_zero_ceremony_client_profile.py tests/test_sync_agent_rules.py` & `sync_agent_rules.py --check` | **ĐÃ CHỨNG NHẬN (`RED -> GREEN -> MUTATION`)** — cầu nối `starter` `< 35` dòng, `0` rò rỉ đường dẫn Hub, `sync_agent_rules.py --check` sạch 100% |
| **Tự phản biện đối kháng (`--purple`)** | `solo_runner.py --purple --json` | **CERTIFIED_PURPLE** — đã phân tích `26` file, `0` lỗi bắt buộc sửa |
| **Schema Sentinel, Rule 16, Docs & Full 11/11 Hub DoD** | `cli_schema_sentinel.py --check --json`, `invariant_checker.py --rule 16 --json`, `lint_ai_docs.py`, `verify_all.py --mode hub --parallel` | **ĐÃ XÁC MINH (VERIFIED)** — `drift_count == 0`, `0` vi phạm Rule 16, đạt `11/11` cổng chất lượng Hub |

---

## 4. Hệ quả và ranh giới khôi phục (Rollback)

- **Tích cực:** Các pipeline Frontend và Docker thuần Node có thể chạy kiểm lỗi và tự sửa mã của Synapse dưới `50ms` mà không cần cài Python; các monorepo TS quy mô lớn được hỗ trợ đầy đủ kế thừa đa tầng, fixture và barrel; 149 module Python lõi được bảo vệ vĩnh viễn khỏi thoái lui kiểu dữ liệu; dự án Spoke khởi đầu nhận được cầu nối client gọn nhẹ dưới 35 dòng; và các lệnh heuristic ngoại tuyến được gắn nhãn minh bạch.
- **Đánh đổi:** `bin/native-linter.js` phải luôn được đồng bộ hành vi với `tools/lint/infer_linter.py` (được ép kiểm cơ học trên CI bằng `tests/test_native_js_python_parity.py`).
- **Khôi phục (Rollback):** Cả 12 mốc triển khai đều có sẵn câu lệnh khôi phục xác định theo đường dẫn thông qua `tools/lint/plan_schema_sentinel.py::rollback_path_scoped_detailed`.
