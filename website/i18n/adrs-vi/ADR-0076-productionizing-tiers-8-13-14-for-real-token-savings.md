<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
-->

# ADR-0076: Đưa các Tier 8, 13 và 14 vào Production nhằm tiết kiệm token và chi phí thực tế (Wave 2)

- **Trạng thái:** Đã chấp thuận (Accepted)
- **Ngày:** 2026-12-20
- **Tác giả:** Thế Vị (@TeeVee98) & Synapse Hub Engineering
- **Thay thế / Xây dựng dựa trên:** [ADR-0075](ADR-0075-gate-11-empirical-bpe-verification-and-tier-honesty.md), [ADR-0052](ADR-0052-context-caching-proxy-and-budget-engine.md)

## Bối cảnh

Sau Wave 1 (`ADR-0075`), Gate 11 đã phân loại trung thực 15 tier giảm thiểu token thành **10 Production-Active** và **5 Research-Simulation** (`[8, 11, 12, 13, 14]`). Trong khi Wave 1 đã khắc phục các hồi quy BPE âm và những ước lượng giả lập, các Tier 8, 13 và 14 vẫn chưa được tích hợp vào các quy trình runtime:

- **Tier 8 (`ast_symbol_minifier.py`):** Kỹ thuật đặt alias cho định danh yêu cầu gửi kèm bảng ánh xạ alias cùng với mỗi slice code, làm hạn chế mức tiết kiệm thực tế trên các slice nhỏ và tiềm ẩn nguy cơ nhầm lẫn symbol.
- **Tier 13 (`logprob_branching_engine.py`):** `PrefixBranchingEngine` phụ thuộc vào việc streaming `logprobs` ở cấp độ token – tính năng không được cung cấp một cách nhất quán trên các API đám mây thương mại.
- **Tier 14 (`counterfactual_distiller.py`):** Hàm `distill()` tự động lấp đầy (backfill) các cặp không liên quan ngay cả khi không khớp ranh giới lỗi nào, có nguy cơ làm phình prompt nếu được tích hợp thiếu kiểm soát vào luồng tự sửa lỗi (healing).

Trong khi đó, Tier 11 và 12 được chủ động giữ ngoài phạm vi của Wave 2:
- **Tier 11 (`suffix_speculative_decoder.py`):** Tối ưu hóa thuần về độ trễ (prompt lookup / speculative decoding) đòi hỏi self-hosted serving engine hoặc tính năng Predicted Outputs từ nhà cung cấp; không tạo ra sự cắt giảm token tính phí nào.
- **Tier 12 (`symbolic_micro_dsl.py`):** Chỉ mang lại lợi ích trong các vòng lặp điều phối đa tác tử (multi-agent dispatch) lặp lại tần suất cao, nơi ngữ pháp (grammar) nằm cố định một lần bên trong prefix đã được cache.

## Quyết định

1. **Tier 14 — Chưng cất có kiểm soát mức độ liên quan (Relevance-Gated Distillation) tích hợp vào `auto_heal.py`:**
   - Thêm `load_learned_pairs()`, `record_learned_pair()` (sử dụng file tạm nguyên tử + `os.replace`, khử trùng lặp theo `pair_id`, cơ chế an toàn fail-safe trả về `[]` khi JSON bị thiếu hoặc hỏng), và `distill_for_failure(..., exact_k=2, min_score=2.0)` vào `CounterfactualDistiller` trong `tools/context/counterfactual_distiller.py`.
   - Cơ chế zero backfill: các signature lỗi không liên quan sẽ trả về `[]` (`0` token bị chèn).
   - Tích hợp vào `tools/heal/auto_heal.py::diagnose_and_plan_heal` thông qua `_attach_counterfactual_guidance()`, chỉ kích hoạt khi **cả hai** `macro_cache_match` và `cache_solution` đều miss, sử dụng `.synapse/runtime/counterfactual_pairs.json`. Các trường hợp cache và MacroCache hit sẽ không tốn bất kỳ token chèn thêm nào.

2. **Tier 8 — Rút gọn chú thích bảo toàn định danh (Identifier-Preserving Comment Compaction) tích hợp vào `context_slicer.py`:**
   - Thêm `ASTSymbolMinifier.compact_comments_only(source_code, threshold=300, force=False)` giúp loại bỏ các chú thích không cần thiết và thu gọn từ 3 dòng trống trở lên (`\n{4,}` -> `\n\n\n`), đồng thời bảo toàn 100% định danh, tiêu đề SPDX/license, shebang và các chỉ thị linter (`# noqa`, `# type: ignore`, `# pragma:`, `# pylint:`, `# synapse-ignore`). Bao gồm AST syntax guard và cơ chế fallback no-op nghiêm ngặt theo net-BPE (nếu `net_saved_tokens <= 0` sẽ trả về nguyên văn mã nguồn gốc).
   - Tích hợp theo cơ chế lazy vào `ContextSlicer.read_compact_slice()` cho các file `.py`, đảm bảo `ContextSlicer.slice_context()` và Gate 11 Tier 3 hoàn toàn tách biệt độc lập với Tier 8.

3. **Tier 13 — Leo thang mô hình theo định hướng kiểm thử tương thích Cloud (Test-Driven Model Escalation) tích hợp vào `multi_model_gateway.py`:**
   - Thêm các cấu trúc dữ liệu bất biến `EscalationTierDTO`, `EscalationDecisionDTO` và `TestDrivenEscalationPolicy` vào `tools/reasoning/logprob_branching_engine.py` (giữ nguyên vẹn `PrefixBranchingEngine`). Thực hiện gọi tier có chi phí thấp nhất trước và chỉ leo thang tối đa `max_escalations` lần khi hàm xác thực tất định `verifier(output)` trả về `False`, báo cáo chính xác chênh lệch chi phí so với việc gọi trực tiếp flagship tier (bao gồm cả overhead âm trung thực khi việc leo thang xảy ra).
   - Thêm phương thức tùy chọn (opt-in) `execute_escalated_gateway_call()` trong `tools/orchestration/multi_model_gateway.py`, tái sử dụng `execute_stdlib_gateway_call()` nguyên bản. Ngắt sớm lập tức đối với các từ chối cục bộ/guard không thể thử lại (`EMPTY_USER_PROMPT`, `OFFLINE_MODE_ACTIVE`, `GATEWAY_OPT_IN_REQUIRED`, `MISSING_PROVIDER_CREDENTIALS`) và nối thêm `"test_driven_escalation"` vào `applied_optimizations` khi thành công.

4. **Nâng hạng Gate 11 (`10/5 -> 13/2`):**
   - Nâng hạng các Tier 8, 13 và 14 lên `PRODUCTION_ACTIVE_TIERS` (`[1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 13, 14, 15]`; `supporting_production=[5, 6, 7, 8, 9, 13, 14]`; giữ nguyên `CORE_PRODUCTION_TIERS` ở mức 6).
   - Giữ nguyên `RESEARCH_SIMULATION_TIERS = [11, 12]`.
   - Thay thế các kiểm tra `hasattr` trên Tier 8, 13 và 14 bằng các probe hành vi độc lập (không import chéo giữa các tier) và cập nhật `tier_telemetry` với `wired_in_production=True`, đồng thời duy trì tính trung thực `provider_observed=False` cho các phép đo offline/cục bộ.

## Số liệu đo lường thực nghiệm (`cl100k_base` BPE chính xác, xác minh cục bộ)

| Tier | Phép đo | Kết quả | Ghi chú |
|---|---|---|---|
| **Tier 8** | `compact_comments_only` trên `gate_11_token_reduction.py` | `9,592 -> 9,228` tok (**-364 tok, -3.79%**) | Bảo toàn 100% định danh, SPDX và các linter directive |
| **Tier 8** | `compact_comments_only` trên `super_plan_engine.py` | `11,968 -> 11,737` tok (**-231 tok, -1.93%**) | No-op guard ngăn ngừa phình token trên các file sạch/nhỏ |
| **Tier 13** | `gemini-3.8-flash` (`$0.075/$0.30`) -> `gemini-4-neon` (`$3.00/$15.00`), 1,000 in / 400 out | Đạt: `$0.000195` so với `$0.009` (**tiết kiệm 97.83% chi phí**); Leo thang: `$0.009195` (**-2.17%**) | Báo cáo trung thực chi phí overhead khi phải thực hiện hai lệnh gọi |
| **Tier 14** | `"waitForTimeout flaky locator timeout"` so với `"totally unrelated xyzzy qqq error"` | Hit: `['FLAKY_001', 'FLAKY_002']` (`211` tok so với baseline giả định đã công bố là `1,800`, **-88.3%**); Miss: `[]` (`0` tok) | Không lãng phí token khi cache/macro hit hoặc miss không liên quan |
| **Gate 11** | Chạy toàn diện Hub (`mode="HUB"`) | **PASS (`13/13` active, `2/2` simulation, `0.155s`)** | `estimator=cl100k_base`, `is_exact=True`, `provider_observed=False` |

## Hệ quả

- **Tích cực:** 13 trên 15 tier của Gate 11 hiện đã thực sự được tích hợp vào các luồng production với các probe hành vi mang tính thực chất và loại bỏ hoàn toàn việc phụ thuộc chéo giữa các tier trong các kiểm thử cô lập.
- **Giới hạn trung thực:** Con số `88.3%` của Tier 14 sử dụng baseline đã công bố là `synthetic_150tok_per_example` trừ khi phía gọi cung cấp `baseline_prompt`. Tier 13 báo cáo mức tiết kiệm chi phí (`cost_avoided_via_escalation`) thay vì cắt giảm số lượng token tính phí. Việc xác minh thanh toán thực tế từ nhà cung cấp vẫn là tùy chọn (`provider_observed=False`).
- **Hoãn lại:** Tier 11 tiếp tục giữ trạng thái `latency_only_zero_token_savings` và Tier 12 giữ trạng thái `research_simulation` cho đến khi cơ chế điều phối DSL được cache tiền tố dành riêng cho multi-agent hoặc serving speculative tự lưu trữ (self-hosted) được triển khai.
