<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
-->

# ADR-0076 | Đưa các tầng 8, 13 và 14 vào luồng chạy thật để tiết kiệm token và chi phí

- **Trạng thái:** Đã chấp nhận
- **Ngày:** 2026-12-20
- **Tác giả:** Thế Vị (@TeeVee98) & Synapse Hub Engineering
- **Mở rộng:** [ADR-0075](ADR-0075-gate-11-empirical-bpe-verification-and-tier-honesty.md), [ADR-0052](ADR-0052-token-efficiency-provenance-paired-benchmark-and-gateway-wiring.md)

## Bối cảnh

Sau Wave 1 (`ADR-0075`), Gate 11 phân loại trung thực 10 tầng hoạt động thật và 5 tầng mô phỏng (`[8, 11, 12, 13, 14]`). Wave 2 đưa 3 tầng có khả năng tạo lợi ích thật trên cloud API hiện nay vào luồng sản xuất:

- **Tier 8:** Rút gọn comment mà không đổi tên biến/hàm, tránh phải gửi kèm bảng `alias_map`.
- **Tier 13:** Chuyển từ `logprobs` theo token (nhiều cloud API không mở) sang chính sách gọi model rẻ trước, chỉ leo thang khi bộ kiểm chứng trả `False`.
- **Tier 14:** Chỉ chèn ví dụ đối chiếu khi trượt cache và lỗi khớp ngưỡng liên quan, tránh chèn thừa làm tốn token.

Hai tầng còn lại được giữ nguyên ở nhóm mô phỏng: **Tier 11** (`latency_only_zero_token_savings`) và **Tier 12** (`symbolic_micro_dsl.py` chỉ hợp khi lặp lại nhiều lần trong cached prefix).

## Quyết định

1. **Tier 14 gắn vào `auto_heal.py`:** Thêm `load_learned_pairs()`, `record_learned_pair()` (ghi nguyên tử, chống trùng `pair_id`, file hỏng trả `[]`) và `distill_for_failure(..., exact_k=2, min_score=2.0)`. Chỉ gọi khi cả MacroCache lẫn cache thường đều trượt, lưu tại `.synapse/runtime/counterfactual_pairs.json`.
2. **Tier 8 gắn vào `context_slicer.py`:** Thêm `ASTSymbolMinifier.compact_comments_only()` (giữ 100% định danh, SPDX, shebang, directive, tự no-op nếu `net_saved_tokens <= 0`) và nối lazy vào `ContextSlicer.read_compact_slice()` cho file `.py`.
3. **Tier 13 gắn vào `multi_model_gateway.py`:** Thêm `EscalationTierDTO`, `EscalationDecisionDTO` (`frozen=True`), `TestDrivenEscalationPolicy` trong `logprob_branching_engine.py`, và wrapper opt-in `execute_escalated_gateway_call()` (dừng ngay khi gặp lỗi chặn cục bộ; báo trung thực chi phí đội thêm khi phải leo thang).
4. **Thăng hạng Gate 11 (`10/5 → 13/2`):** Đưa Tiers `8, 13, 14` vào `PRODUCTION_ACTIVE_TIERS`, giữ `RESEARCH_SIMULATION_TIERS = [11, 12]`, thay kiểm tra `hasattr` bằng probe hành vi độc lập không import chéo.

## Số đo thực tế (`cl100k_base`, `provider_observed=False`)

| Tầng | Phép đo | Kết quả |
|---|---|---|
| **Tier 8** | `compact_comments_only` trên `gate_11_token_reduction.py` | `9,592 → 9,228` tok (**-364 tok, -3.79%**) |
| **Tier 8** | `compact_comments_only` trên `super_plan_engine.py` | `11,968 → 11,737` tok (**-231 tok, -1.93%**) |
| **Tier 13** | `gemini-3.8-flash` → `gemini-4-neon` (1,000 in / 400 out) | Đạt ngay: **`$0.000195` vs `$0.009` (tiết kiệm 97.83%)**; leo thang: **`$0.009195` (-2.17%)** |
| **Tier 14** | Khớp lỗi `waitForTimeout flaky locator timeout` vs lỗi lạ | Trúng: `211` tok vs `1,800` baseline giả định (**-88.3%**); lỗi lạ: **`[]` (0 tok)** |
| **Gate 11** | Chạy `mode="HUB"` | **PASS (`13/13` hoạt động, `2/2` mô phỏng, `0.155s`)** |

## Hệ quả

13/15 tầng của Gate 11 đã được nối vào luồng thực tế với probe hành vi độc lập và giữ nguyên `provider_observed=False` cho số đo cục bộ. Các mốc so sánh giả định ở Tier 14 và chi phí leo thang ở Tier 13 đều được công bố minh bạch.
