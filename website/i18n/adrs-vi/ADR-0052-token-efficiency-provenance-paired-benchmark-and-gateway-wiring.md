<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
-->

# ADR-0052: Nguồn gốc đo lường hiệu suất token, phân loại 5 nhóm, benchmark cặp nhà cung cấp và đấu nối gateway

- **Trạng thái:** Đã phê duyệt
- **Ngày:** 2026-12-11
- **Tác giả:** Thế Vị (@TeeVee98)
- **Thay thế / Mở rộng:** Đường cơ sở quan sát telemetry token và Gate 11

## 1. Bối cảnh

Một đợt đánh giá kỹ thuật độc lập trên ngăn xếp tối ưu hiệu suất token của Synapse Hub (`58/100` tại commit `641b794`) đã chỉ ra sáu khoảng trống cấu trúc về độ tin cậy và tích hợp:

1. Các bài tải vi mô giả lập ngoại tuyến (`82.62%`) và ước tính không gian làm việc tĩnh (`73-89%`) thiếu một bộ khung benchmark cặp nhà cung cấp trực tiếp/phát lại trên nhiều nhóm tác vụ đa dạng đi kèm chấm điểm không suy giảm chất lượng.
2. Chế độ dự phòng tokenizer (`heuristic_polyglot`) vẫn báo cáo `encoding: "cl100k_base"` mà không có nhãn mức độ chính xác hay biên sai số tường minh, trong khi `trajectory_compressor.py` (`chars / 3.8`) và `context_slicer.py` (`len // 4`) đi vòng qua bộ ước lượng thống nhất.
3. Kinh tế học đọc bộ đệm (cache-read), số token đầu vào được loại bỏ, số token đầu ra/suy luận tránh được, số byte I/O đĩa tránh được và các ước lượng ngoại tuyến thiếu một hệ phân loại chuẩn không được phép cộng gộp.
4. `tools/orchestration/multi_model_gateway.py` phân tích `_usage_rec` rồi bỏ đi, đồng thời không cung cấp cơ chế đấu nối tùy chọn cho `ContextCachingProxy`, `DynamicBudgetEngine` hay `TrajectoryCompressor`.
5. `tools/core/distill_log.py` lặng lẽ cắt bỏ các khối lỗi sau chỉ mục 5 mà không công bố số khối bị lược bỏ, và thiếu một bộ mẫu chuẩn đa framework có đánh phiên bản đo độ phủ (recall)/độ chính xác (precision) để thay cho nhận định chung chung "giảm 95% nhiễu log".
6. Trần token cho prompt quy tắc bị lệch nhau giữa `tools/lint/lint_cache_prefix.py` (`5,000`) và `tests/test_codex_reply_style_bridge.py` (`3,350` chính xác / `3,550` heuristic).

## 2. Các quyết định

1. **Nguồn gốc tokenizer và cơ chế đếm thống nhất (`tools/core/token_estimator.py`, `context_slicer.py`, `trajectory_compressor.py`):**
   - Đưa vào `TokenEstimateProvenanceDTO` và `estimate_with_provenance()` với nhãn tường minh `exactness_label` (`exact_bpe` so với `heuristic_fallback`), `active_encoding`, `reference_encoding`, `error_bound_pct` (`0.0` so với `15.0`) và `fallback_reason`, đồng thời bảo toàn tương thích ngược cho `get_estimator_info()["encoding"]`.
   - Điều hướng `ASTSkeletonExtractor.extract_spec_micro_context` và `TrajectoryCompressor.mask_tool_observation` qua `token_estimator`, bảo vệ các thông điệp vai trò `system` khỏi cơ chế che observation mặc định, và ưu tiên tín hiệu ngoại lệ/assertion hơn các chuỗi con `"pass"`.
2. **Hệ phân loại 5 nhóm không cộng gộp và đối chiếu cặp nghiêm ngặt (`tools/core/provider_usage_adapter.py`):**
   - Đưa vào `CacheEconomicsDTO` và `TokenSavingsTaxonomyDTO` tách bạch chặt chẽ: (1) token đầu vào tránh được, (2) kinh tế học cache phía nhà cung cấp, (3) token đầu ra/suy luận tránh được, (4) byte I/O đĩa tránh được và (5) ước lượng ngoại tuyến; từ chối `provider_observed=True` trên các loại đo ngoại tuyến.
   - Mở rộng cộng thêm `ProviderUsageRecord` với token tạo cache, độ trễ, chi phí, mã băm ngữ cảnh/tải công việc/giải mã/lược đồ công cụ và điểm chất lượng; cưỡng chế đối chiếu tương đương nghiêm ngặt và ngưỡng `max_quality_drop <= 0.05` trong `compare_paired_provider_runs()`.
3. **Tự động bật tối ưu hóa trên gateway và chốt chặn an toàn theo rào khối mã (`multi_model_gateway.py`, `dynamic_budget_engine.py`):**
   - Bật mặc định `enable_cache_prefix`, `enable_dynamic_budget` và `enable_trajectory_masking` (`True`, tắt bằng `False`) trên `StdlibGatewayRequestDTO`, đồng thời tôn trọng ghi đè tường minh `max_tokens` / `thinking_budget` của bên gọi và chỉ đính khối điều khiển cache khi số token tiền tố đạt ngưỡng đủ điều kiện cache (`>= 1,024` token). Các lượt chạy cơ sở đối chứng A/B truyền tường minh `False` để cô lập từng biến đơn lẻ.
   - Bảo toàn `usage_record` đã phân tích, `latency_ms`, ước tính `cost_usd`, `cache_prefix_sha256` và `applied_optimizations` trên `StdlibGatewayResponseDTO`.
   - Bổ sung chốt bảo vệ `respect_code_fences=True` vào `DynamicBudgetEngine.truncate_stream()` để tránh cắt cụt sớm khi dấu dừng xuất hiện bên trong khối mã có rào chắn.
4. **Bộ khung benchmark cặp 5 danh mục và lưu trữ biên nhận kép (`paired_provider_benchmark.py`, `token_telemetry.py`, `benchmark_swarm_context.py`):**
   - Triển khai đánh giá cặp A/B trên `code_navigation`, `ci_log_triage`, `tool_heavy_flow`, `long_conversation` và `retrieval` kèm thống kê median/p95/min/max, chấm điểm chất lượng, biên nhận JSON thô bất biến niêm phong SHA-256 (`.synapse/benchmarks/receipts/`), các chế độ `--live` / `--replay-receipts` / `--dry-run`, và tổng hợp cộng thêm trên bảng SQLite `paired_provider_receipts`.
5. **Bộ mẫu chuẩn chưng cất log đa framework có phiên bản (`distill_log.py`, `distill_corpus_benchmark.py`):**
   - Công bố rõ `Omitted Failure Blocks` mỗi khi `distill()` cắt bớt trên 5 khối lỗi, đồng thời giữ lại con trỏ khôi phục `[RAW LOG ARTIFACT]`.
   - Benchmark trên `pytest`, `playwright`, `jest`, `gradle_katalon` và `generic_runner` (Bộ mẫu v1.0.0: giảm token `p50=89.03%`, `p95=93.16%`, `recall=1.0`, `precision=1.0`, `recoverability=1.0`).
6. **Nguồn chân lý duy nhất cho trần prompt quy tắc (`cache_prefix_enforcer.py`, `lint_cache_prefix.py`):**
   - Tập trung hóa `MAX_RULE_TOKENS_EXACT = 3350`, `MAX_RULE_TOKENS_HEURISTIC = 3550` và `MAX_RULE_TOKENS_HARD_IDE = 5000` trên `CachePrefixEnforcer` kèm `get_rule_token_ceiling()`, và phơi bày nguồn gốc chế độ ước lượng qua `--json` trên `lint_cache_prefix.py`.

## 3. Hệ quả

- **Tích cực:** Mọi tuyên bố về hiệu suất token nay đều có nguồn gốc kiểm chứng được bằng máy, tách bạch chặt giữa giảm chi phí thanh toán, tỷ lệ trúng cache và ước lượng ngoại tuyến, cùng 0 lỗi hồi quy im lặng trên 101 điểm gọi trực tiếp.
- **Đánh đổi:** Các bên gọi cần payload gateway thô chưa tối ưu (như lượt cơ sở đối chứng A/B) phải truyền tường minh `enable_*=False`, và việc duy trì song song lược đồ biên nhận JSON và SQLite đòi hỏi kỷ luật quản lý lược đồ chặt chẽ.
