<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
-->

# ADR-0075: Gate 11 Empirical BPE Verification, Tier 9 Promotion, and Net-Token Honesty

- **Status:** Accepted
- **Date:** 2026-12-20
- **Author:** Thế Vị (@TeeVee98)
- **Extends:** [ADR-0052](ADR-0052-token-efficiency-provenance-paired-benchmark-and-gateway-wiring.md)

## 1. Context

Một đợt kiểm toán thực nghiệm BPE `cl100k_base` đối với Sentinel Kiến trúc Giảm tải Token Gate 11 gồm 15 tier của Synapse Hub (`tools/core/gates/gate_11_token_reduction.py`) đã xác định năm lỗ hổng về tính trung thực và độ chính xác:
1. **Phân loại sai Tier Production (Tier 9):** `DynamicBudgetEngine` (`tools/reasoning/dynamic_budget_engine.py`) được tự động kích hoạt trong `tools/orchestration/multi_model_gateway.py` (`enable_dynamic_budget=True`) và được gọi trong `tools/design/super_plan_routing.py`, nhưng Gate 11 lại liệt kê thành phần này dưới `RESEARCH_SIMULATION_TIERS`.
2. **Các probe Gate 11 rỗng / vô nghĩa (Tiers 3, 5, 6, 7):** Tier 3 kiểm tra độ dài ký tự thô thay vì token BPE; Tier 5 chấp nhận `saved_t5 == 0`; Tier 6 thực thi một batch rỗng (`execute_batch([])`); Tier 7 đánh giá `calculate_token_savings()` trên một stub tầm thường mà không thực thi `filter_in_memory()` hoặc kiểm tra tường lửa bảo mật (security firewall).
3. **Lạm phát token BPE (Tiers 8 & 12):**
   - `ASTSymbolMinifier` đã chuyển đổi 4 khoảng trắng thành tab (`+70` đến `+113` token BPE trong `cl100k_base`) và loại trừ chi phí token của `alias_map`, khiến các file thực tế bị lạm phát `+4.78%` (`gate_11_token_reduction.py`: `-291` net tokens) và `+10.83%` (`super_plan_engine.py`: `-1,296` net tokens).
   - `MicroDSLCompiler` sử dụng `ceil(len / 4)` và gắn thêm `BUDGET[max=1024,think=0]` vô điều kiện, làm tăng một intent 34 token lên 50 token BPE (`-47.06%`) và một intent ngắn 5 token (`"Lint tools/core/cli.py"`) lên 32 token BPE (`-540%`).
4. **Hạch toán dựa trên Heuristic & Baseline không được công bố (Tiers 5 & 14):** `TelegraphicEnforcer` ước tính lượng token tiết kiệm qua `chars / 3.8` với phạm vi bao phủ từ đệm (filler) hẹp; `CounterfactualDistiller` sử dụng `ceil(len / 4)` so với một baseline cố định `12 * 150 = 1,800` mà không công bố `baseline_kind`.
5. **Dán nhãn sai tính năng chỉ giảm độ trễ (Tier 11):** `RepoSpeculativeEngine` giảm độ trễ forward-pass trong quá trình giải mã (decoding) thay vì số lượng token tính phí, do đó phải được gắn nhãn riêng biệt khỏi các nhóm tiết kiệm token.

## 2. Decisions

1. **Tier 5 (`tools/reasoning/telegraphic_enforcer.py`):** Định tuyến việc hạch toán token qua `tools.core.token_estimator.count_tokens`, mở rộng các pattern lead-in từ đệm EN/VI có neo (anchored) trong khi vẫn giữ nguyên vẹn (mask verbatim) các khối code block trong dấu triple-backtick, và bổ sung `purify_conversation_history()` để loại bỏ từ đệm khỏi các lượt phản hồi cũ của assistant mà không làm thay đổi các lượt của system, user, hoặc các lượt gần đây.
2. **Tier 8 (`tools/context/ast_symbol_minifier.py`):** Mặc định `compress_indentation=False`, lọc alias theo tần suất xuất hiện (`min_occurrences=3`) và mức tăng net-BPE ước tính dương, tính `alias_map_tokens` vào `total_payload_tokens` và `net_saved_tokens` (`include_map_cost=True`), và fallback về việc loại bỏ chú thích (comment-stripping) hoặc giữ
