<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
-->

# ADR-0094: Clean-Room Context Compression, Shell Lexer, TOML Filters & Retrieval Replay Gates

- **Trạng thái:** Đã chấp thuận
- **Ngày:** 2026-12-31
- **Người quyết định:** Nhóm bảo trì Synapse Hub (`Thế Vị (@TeeVee98)`)
- **Liên quan:** [ADR-0071](ADR-0071-three-phase-workspace-and-layout-consolidation.md), [ADR-0081](ADR-0081-rattle-inspired-contracts-native-accel-and-formal-skill.md), [ADR-0086](ADR-0086-harness-governance-and-federation.md), [ADR-0093](ADR-0093-unified-web-portal-consolidation.md)

## Bối cảnh

Một đợt kiểm tra kiến trúc đã so sánh Synapse Hub với năm kho lưu trữ bên ngoài về thu giảm ngữ cảnh và lập chỉ mục mã nguồn:
- `rtk-ai/rtk` (`33b7d8b`, Apache-2.0 cho `src/`/`hooks/`/`filters/`, BUSL-1.1 cho `engine/`/`proxy/`),
- `mksglu/context-mode` (`44ac988`, Elastic License 2.0),
- `jgravelle/jcodemunch-mcp` (`5a73daa`, Dual-Use Non-Commercial v1.3),
- `Digital-Threads/token-pilot` (`29ad6ed`, MIT khai báo trong `package.json`/README, thiếu tệp `LICENSE` gốc),
- `jgravelle/jdocmunch-mcp` (`144a4ba`, Dual-Use Non-Commercial).

Đợt kiểm tra đã xác định các khoảng trống năng lực cụ thể trong Synapse Hub xuyên suốt quá trình tuần tự hóa thu gọn, lọc lệnh mang tính khai báo, phân tích từ vựng quyền hạn shell, thực thi hook giới hạn đọc (read-span), phục hồi SQLite, chấm điểm nén số nguyên, kiểm tra xóa call-graph nhận thức luận (epistemic), khai thác hiệu chỉnh CLI, tổng hợp ngữ cảnh nhận biết tác vụ, kết xuất OpenAPI/MDX, chốt chặn Meta-MCP chỉ đọc, và các cổng hồi quy truy xuất tất định. Mọi sự bổ sung đều phải giữ cho Synapse Hub tuân thủ nghiêm ngặt giấy phép MIT và an toàn ngoại tuyến mà không sử dụng phụ thuộc runtime của bên thứ ba trên Python 3.10+.

## Các phương án đã cân nhắc

1. **Nhúng trực tiếp (vendoring) hoặc chấp nhận phụ thuộc thượng nguồn (Bị từ chối):** Các điều khoản của BUSL-1.1 và ELv2 (cùng với các giấy phép Dual-Use) xung đột với việc phân phối theo giấy phép MIT. Các phụ thuộc bên ngoài cũng làm tăng dung lượng cài đặt và kích hoạt tải về qua mạng.
2. **Tách thành sidecar hoặc MCP server riêng cho từng năng lực (Bị từ chối):** Làm tăng kích thước schema vượt ngân sách 450-token trong khi gây phân mảnh tiền tố KV-cache và trùng lặp mã nguồn SQLite hoặc AST hiện có.
3. **Hợp nhất clean-room chuẩn MIT dùng Python 3.10+ stdlib xuyên suốt các module Hub hiện có (Được chọn):** Hiện thực hóa từng khái niệm đã được kiểm chứng từ đầu bên trong các module hiện có qua mười cột mốc tuần tự (`M1` đến `M10`), giữ nguyên các giá trị mặc định cũ và duy trì bề mặt Meta-Tool MCP ở mức 273-token.

## Quyết định

Triển khai việc nâng cấp theo bốn làn sóng bên trong các module hiện có với hoàn toàn không sao chép mã nguồn hay schema bộ lọc từ thượng nguồn:

1. **Làn sóng 1 (`M1`–`M3`): Mã hóa, Bộ lọc & Rào chắn Shell**
   - `tools/context/high_density_encoder.py` & `tools/context/token_telemetry.py`: Thêm cơ chế nội suy đường dẫn (path interning) `@N=prefix/` với khả năng giải mã thuận nghịch và cơ chế dự phòng JSON tiết kiệm `>= 15%` byte. Đồng thời thêm tỷ lệ `BYTES_PER_TOKEN_BY_LANGUAGE` ngoại tuyến và `HonestSavingsReceiptDTO` với `savings_basis` tường minh (`observed_bpe`, `modeled_baseline`, `mixed`, `heuristic_bytes_per_4`).
   - `tools/core/declarative_filters.py` & `tools/core/distill_log.py`: Thêm công cụ lọc khai báo TOML 8 giai đoạn ngoại tuyến (`tomllib` với cơ chế dự phòng cho Python 3.10 và chuyển tiếp dữ liệu thô không bao giờ kém hơn) cùng giải mã dòng luồng UTF-8 có chấp nhận mất mát dữ liệu (lossy). Đồng thời thêm trích xuất lỗi Playwright/Vitest ưu tiên JSON bên cạnh các con trỏ chân trang recall-hash.
   - `tools/lint/pre_bash_guard.py`: Thêm bộ phân tích từ vựng quyền hạn shell đa phương ngữ thận trọng với độ ưu tiên 5 trạng thái (`deny > defer > ask > allow > default`), bóc tách `env`/wrapper bảo toàn dấu ngoặc kép, giới hạn độ sâu đệ quy `1` cho các shell script đặt trong dấu ngoặc kép, và kiểm tra các cấu trúc không thể chứng thực (heredoc, ngoặc kép ANSI-C, thay thế lệnh/tiến trình, fish `(cmd)`).

2. **Làn sóng 2 (`M4`–`M6`): Hooks, Tính toàn vẹn SQLite & Nén dữ liệu**
   - `tools/core/agent_hooks.py` & `tools/core/circuit_breaker.py`: Thêm các ngưỡng thích ứng tùy chọn bật (opt-in) cùng `compute_effective_read_span` đóng lỗ hổng bỏ qua đọc mặc định `limit=2000`. Kết hợp chúng với các kiểm tra nghiêm ngặt trước khi chỉnh sửa một phần, đường ống tóm tắt 3 tầng có cơ chế fail-open, và các khuyến nghị ngân sách cho subagent có xử lý ân hạn.
   - `tools/context/content_store.py`: Thêm quy trình phục hồi `REINDEX` + `VACUUM` + `integrity_check` tại chỗ với quyền sở hữu độc quyền cùng lưu trữ WAL nguyên văn dạng `orphan-<UTC>/`. Đồng thời thêm phép chiếu hàng cô đọng (`compact`, `snippet_bytes`) cùng tính năng phát hiện sự cũ kỹ qua SHA-256 của `sources:` trong YAML frontmatter.
   - `tools/context/history_processor_pipeline.py` & `tools/context/symbol_code_editor.py`: Thêm tính năng chấm điểm phân rã trọng số thuần số nguyên bằng `max(1, repeat_count).bit_length()` cùng cơ chế recall MMR toàn đơn vị tham lam (`lambda=0.7`). Kết hợp chúng với việc theo dõi đường cơ sở `read_diff` và `prepare_for_edit` qua SHA-256.

3. **Làn sóng 3 (`M7`–`M9`): An toàn Call-Graph, Học hỏi & Đóng gói Ngữ cảnh**
   - `tools/context/call_graph_indexer.py`: Thêm các kiểm tra an toàn khi xóa bất đối xứng `EpistemicSafetyVerdictDTO`, trong đó các yếu tố chặn caller và entry-point thực tế được xếp ưu tiên cao hơn các cảnh báo `corpus_stale` và `dynamic_import_boundary`. Thêm bộ quét `extract_python_code_identifiers` / `find_untested_symbols` dựa trên `tokenize` (nhận biết điểm bắt đầu câu lệnh; bỏ qua chú thích, docstring, chuỗi thuần túy và khối import) trong khi vẫn giữ nguyên `get_fan_in`.
   - `tools/context/transcript_benchmark.py` & `tools/core/cache_resolver.py`: Thêm báo cáo `discover_missed_compressions` phân nhóm kích thước ngoại tuyến cùng `mine_cli_correction_pairs` trả về `DiscoveryLearningDTO` định kiểu có lọc bỏ các từ chối của người dùng.
   - `tools/context/context_slicer.py` & `tools/api/_openapi_parser.py`: Thêm phân loại tác vụ theo 6 ý định và lắp ráp `ContextCapsuleDTO` có giới hạn ngân sách. Thêm kết xuất Markdown OpenAPI nhóm theo thẻ (tag) với các kiểu rút gọn `$ref` / `array[T]` cùng loại bỏ MDX an toàn với fence.

4. **Làn sóng 4 (`M10`): Chốt chặn Meta-MCP An toàn & Xác minh Replay**
   - `tools/mcp/synapse_meta_mcp.py`: Thêm tùy chọn `read_only_default=False` chặn các lệnh gọi `execute_tool` và `actions` hàng loạt có biến đổi trạng thái trừ khi `allow_state_change=True` (giữ cho `search_tools` và `filter_expr` thuần túy trong bộ nhớ luôn mở). Đồng thời thêm `build_corrected_call_hint` cùng `RetrievalReplayReceiptDTO`. Thêm `verify_release_sha256sums` (song ánh tệp thông thường qua `os.lstat` từ chối symlink, FIFO, tệp trùng lặp hoặc duyệt thư mục) và `run_ndcg_replay_gate` thực thi `nDCG@5 >= 0.95` với `MRR@5 >= 0.95` và `Recall@5 >= 0.90` trên tập ngữ liệu Markdown/ADR/OpenAPI cố định.

## Hệ quả

- **Tích cực:** Không thêm bất kỳ phụ thuộc runtime mới nào; tương thích ngược với các giá trị mặc định tùy chọn kích hoạt xuyên suốt các caller hiện có của Hub; dấu ấn schema Meta-Tool MCP duy trì ở mức `273` token (nén `77.4%` dung lượng đĩa); nguồn gốc clean-room được ghi nhận trong các mục 75–79 của `NOTICE`; điểm đột biến (mutation score) thực tế đạt `80.0%–100.0%` xuyên suốt cả mười cột mốc mà không làm hỏng caller hay gây chu trình import.
- **Tiêu cực / Đánh đổi:** Các bộ phân tích stdlib thuần Python đánh đổi tốc độ native của Rust lấy tính linh hoạt không cần biên dịch (zero-build). Các chế độ nghiêm ngặt tùy chọn (`read_only_default`, adaptive thresholds, strict pre-edit) sẽ ở trạng thái không hoạt động cho đến khi các caller chủ động bật chúng.
- **Điều kiện xem xét lại:** Xem xét lại thiết kế này nếu độ trễ p95 khi xử lý AST tệp đơn hoặc chắt lọc nhật ký vượt quá `200ms` trên các bản ghi lớn hơn `50 MB`, hoặc nếu độ chính xác của tree-sitter ngoài Python trở thành yêu cầu bắt buộc cho các kiểm tra an toàn khi xóa.

## Bằng chứng xác minh

- **Quy trình đóng DAG `/solo` & `/review --strict-solo`:** `python3 tools/orchestration/solo_runner.py --from-plan .synapse/plans/consolidate-clean-room-context-shell-lexer-toml.md --strict-red --json` đã vượt qua `10 / 10` cột mốc và xuất `reports/code_review_receipt.json` với `verdict: APPROVED`, `must_fix: 0`, `should_fix: 0`, `nice_to_have: 0`, `provenance_score_pct: 100.0`, `drifted_contracts: 0`, và `caller_compatibility.passed: true`.
- **Điểm đột biến thực tế (Live Mutation Scores):** `M1: 83.3%`, `M2: 87.5%`, `M3: 100.0%`, `M4: 88.9%`, `M5: 80.0%`, `M6: 91.7%`, `M7: 85.0%`, `M8: 86.1%`, `M9: 91.2%` (làm mới toàn cục trên `tools/api/_openapi_parser.py`: `95.0%`), `M10: 90.0%`.
- **Cổng chất lượng & Kiểm tra hồi quy:** 14 bộ kiểm thử pytest (`149 passed, 15 subtests passed in 1.35s`); `python3 tools/lint/infer_linter.py` (`49/49`, `0` lỗi nghiêm trọng, `0` cảnh báo); `python3 tools/lint/invariant_checker.py --rule 16` (`PASS`); `python3 tools/core/decision_log.py --log decisions.tsv --audit --strict --json` (`valid: true`, `44` hàng); `python3 tools/core/debt_harvester.py . --json` (`CLEAN`, `total: 0`).
- **Hub DoD (`verify_all.py --mode hub --tier impact`):** Cổng 1–7 cùng Cổng 9 và 11 đã vượt qua (Ruff sạch; `138 passed in 1.67s`; `52/52` skill hợp lệ; Tier 1–15 `production_active=13/13`). Heuristic tĩnh Cổng 8 vượt qua ở mức `92.22%` (`9711/10530`). Cổng 10 báo cáo bằng chứng tải loopback HTTP cũ tồn tại từ trước nằm ngoài phạm vi tác vụ, được giữ nguyên theo Bất biến 6 (Invariant 6).
