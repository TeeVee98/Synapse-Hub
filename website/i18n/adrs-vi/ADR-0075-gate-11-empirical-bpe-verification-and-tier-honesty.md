<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
-->

# ADR-0075 | Kiểm chứng BPE thực nghiệm cho Gate 11, thăng hạng Tier 9 và minh bạch số token tiết kiệm

- **Trạng thái:** Đã chấp nhận
- **Ngày:** 2026-12-20
- **Tác giả:** Thế Vị (@TeeVee98)
- **Mở rộng:** [ADR-0052](ADR-0052-token-efficiency-provenance-paired-benchmark-and-gateway-wiring.md)

## 1. Bối cảnh

Cuộc rà soát thực nghiệm bằng bộ đếm BPE `cl100k_base` trên Gate 11 (`tools/core/gates/gate_11_token_reduction.py`) phát hiện 5 điểm chưa minh bạch hoặc sai số:

1. **Tier 9 bị xếp nhầm vào nhóm mô phỏng:** `DynamicBudgetEngine` đã được bật mặc định trong `multi_model_gateway.py` (`enable_dynamic_budget=True`) và gọi trong `super_plan_routing.py`, nhưng vẫn nằm trong `RESEARCH_SIMULATION_TIERS`.
2. **Các bài kiểm tra lỏng ở Tiers 3, 5, 6, 7:** Tier 3 đo theo số ký tự thay vì token BPE; Tier 5 chấp nhận `saved_t5 == 0`; Tier 6 chạy batch rỗng; Tier 7 chỉ tính trên stub mà không chạy `filter_in_memory()` hay firewall.
3. **Phình token BPE ở Tiers 8 và 12:** `ASTSymbolMinifier` đổi 4 dấu cách thành tab làm tăng token và chưa tính chi phí `alias_map`; `MicroDSLCompiler` ước lượng `ceil(len / 4)` và luôn gắn `BUDGET[max=1024,think=0]`.
4. **Hạch toán heuristic và thiếu ghi rõ baseline (Tiers 5 & 14):** `TelegraphicEnforcer` dùng `chars / 3.8`; `CounterfactualDistiller` dùng mốc cố định `12 * 150 = 1,800` mà chưa ghi rõ `baseline_kind`.
5. **Tier 11 chỉ giảm độ trễ:** `RepoSpeculativeEngine` tối ưu tốc độ suy luận, không giảm số token tính tiền, nên cần tách nhãn riêng.

## 2. Quyết định

1. **Tier 5 (`telegraphic_enforcer.py`):** Dùng `count_tokens`, mở rộng mẫu lọc EN/VI, che nguyên văn khối code fence và thêm `purify_conversation_history()`.
2. **Tier 8 (`ast_symbol_minifier.py`):** Mặc định `compress_indentation=False`, chỉ giữ alias lặp `>= 3` lần có lãi BPE ròng, tính cả `alias_map_tokens`, và tự quay về comment-only hoặc nguyên bản nếu `net_saved_tokens <= 0`.
3. **Tier 12 (`symbolic_micro_dsl.py`):** Chuyển sang `token_estimator`, chỉ xuất `BUDGET[...]` khi khác mặc định hoặc có `include_budget=True`, và thêm chốt hòa vốn `should_compress_to_dsl()`.
4. **Tier 14 (`counterfactual_distiller.py`):** Hỗ trợ truyền `baseline_prompt` thật (`baseline_kind="measured_prompt"`) hoặc ghi rõ mốc giả định `synthetic_150tok_per_example` (`offline_estimate`).
5. **Gate 11 (`gate_11_token_reduction.py`):** Thăng hạng Tier 9 lên `PRODUCTION_ACTIVE_TIERS` (`10` hoạt động / `5` mô phỏng `[8, 11, 12, 13, 14]`), thay các probe lỏng bằng kiểm tra hành vi + BPE thật, thêm `tier_telemetry` và gắn nhãn `latency_only_zero_token_savings` cho Tier 11.

## 3. Kết quả đo thực tế

| Tầng / Thành phần | Trước | Sau |
|---|---|---|
| Tier 8 `ASTSymbolMinifier` (`gate_11_token_reduction.py`) | `-291` BPE tok (`-4.78%`, 78 alias) | **`+377` BPE tok** (`+6.19%`, 2 alias có lãi) |
| Tier 8 `ASTSymbolMinifier` (`super_plan_engine.py`) | `-1,296` BPE tok (`-10.83%`, 216 alias) | **`+267` BPE tok** (`+2.23%`, 12 alias có lãi) |
| Tier 12 `MicroDSLCompiler` benchmark (66 tok) | `43` BPE tok (`34.8%`) | **`31` BPE tok (`53.0%` BPE chính xác)** |
| Phân loại Gate 11 | `9` hoạt động / `6` mô phỏng | **`10` hoạt động / `5` mô phỏng** |

## 4. Hệ quả

Gate 11 từ chối được các hành vi thoái lui hoặc kiểm tra ảo ở Tiers 3, 5, 6, 7, 9; ngăn phình token BPE ở Tiers 8 và 12; và tách bạch rõ từng nhóm tiết kiệm theo chuẩn ADR-0052.
