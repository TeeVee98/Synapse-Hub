<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
-->

# ADR-0025: Nâng cấp độ chính xác cho suy luận nhận thức AI, định tuyến skill và gọi công cụ

- **Trạng thái:** Đã phê duyệt và triển khai
- **Ngày:** 2026-11-26
- **Tác giả:** Thế Vị (@TeeVee98)
- **Chế độ thực thi:** Tuần tự đơn tác tử (`/solo` v2.0 — `M1 -> M2 -> M3 -> M4 -> M5 -> M6`)
- **Kế hoạch tham chiếu:** `implementation_plan.md` (`Tier 2: DEEP_SUPER_PLAN`, `RiskScore = 0.78`)

---

## 1. Bối cảnh và các điểm khuyết thiếu trên đường cơ sở thực nghiệm

Quá trình kiểm toán thực nghiệm trên các bộ máy nhận thức AI của Synapse Hub (`8.8/10`), định tuyến skill (`7.6/10`) và độ tương đương danh mục công cụ / BFCL gọi công cụ (`8.3/10`) đã chỉ ra 9 điểm mù độ chính xác cụ thể:

1. **Khoảng trống tương đương song ngữ Anh–Việt ở tầng nhận thức:** Các prompt tiếng Việt mô tả xử lý đồng thời phân tán, tranh chấp bấm đúp khi thanh toán, khóa cơ sở dữ liệu, làm mới token xác thực hoặc bão hòa tải không kích hoạt được `DISTRIBUTED_CONCURRENCY`, `MOD_CONCURRENCY_RACE_MODELING`, `PRO_REASONING` hay `PlanningTier.TIER_2_DEEP` vì các bộ khớp từ khóa/regex chỉ nhận diện tiếng Anh ASCII.
2. **Điểm mù phủ định tiếng Việt trong cổng nhập nhằng:** `super_plan_engine.check_ambiguities()` chỉ nhận diện tiền tố phủ định tiếng Anh (`without`, `avoid`, `no`), bỏ sót các cụm phủ định tiếng Việt (`không dùng redis`, `tránh dùng`).
3. **Khoảng trống định tuyến skill lượt 1 khi không có tệp mục tiêu:** `skill_router.evaluate_skill_first_trigger()` trả về `recommended_skill=None` khi `target_files=[]`, kể cả với các hành động miền tường minh (`"Generate boundary API test matrix from OpenAPI spec"`).
4. **Hệ thống động từ hành động thiếu hụt và chỉ mục skill cục bộ chưa hợp nhất:** `ACTION_PATTERNS` thiếu các động từ `generate`, `design`, `mock`, `heal`, `transpile`, `export`, còn `.agent/skills/*` (`solo`, `super-plan`) chưa được hợp nhất động với `skills_index.json` cho cơ chế tra cứu `/slash`.
5. **Gắn nhãn `destructive` sai (lỗi chuỗi con `s-kill`):** `generate_tool_catalog.py` so khớp `"kill" in lower_name`, vô tình gắn nhãn `destructive` cho các công cụ `*skill*.py` (ví dụ `skill_vault.py`, `distill_skill.py`, `skill_collision_guard.py`).
6. **Siêu dữ liệu danh mục chung chung và docstring chứa thanh ngăn cách:** Các công cụ chưa đăng ký trong danh mục bị rơi về `inputs=["CLI options"]`, `category="Auxiliary Utilities"` và lấy nhầm dòng đầu chứa dải phân cách (`"==========..."` trong `check_env.py`).
7. **Độ phủ sổ đăng ký MetaToolEngine hạn chế và lỗi tiền tố miền dạng số chiếm hạng:** `MetaToolEngine` chỉ nạp 81 mục từ `tools_schema.min.json` (làm ẩn hơn 85 công cụ trong `TOOL_CATALOG.json`), bỏ sót `.agent/skills/*`, thiếu chuẩn hóa truy vấn song ngữ và lập chỉ mục nguyên văn `"11-ai-and-prompting"` khiến chuỗi `"11"` đơn lẻ chiếm sai thứ hạng BM25.
8. **Lỗi phân biệt công cụ anh em trong BFCL (`TC-BENCH-07`):** `SynapseQABench` chọn `omni_parser.py` thay vì `omni_transpiler.py` (điểm tổng `95.0%`, độ chính xác chọn công cụ `90.0%`) do thiếu cơ chế liên kết động từ với danh từ tác nhân (`transpile -> transpiler`).
9. **Ghi nhận `args_valid` thiếu trung thực khi chọn sai công cụ:** `SynapseQABench.run_benchmark()` xác thực `valid_args` đối chiếu với `expected_tool` thay vì `selected_tool`, che khuất lỗi sai cờ khi công cụ anh em bị chọn nhầm.

---

## 2. Quyết định kiến trúc (Phán quyết Tournament)

| Tiêu chí | Nhánh A: Vá regex rời rạc theo tình huống | Nhánh B: Từ điển song ngữ thư viện chuẩn thống nhất và cầu nối hai sổ đăng ký | Nhánh C: Sidecar dense embedding bên ngoài |
|---|---|---|---|
| **Bán kính ảnh hưởng** | Phân mảnh trên 6 bảng trùng lặp | Mô-đun hóa (`1` bộ chuẩn hóa dùng chung + các bộ thích ứng phẫu thuật trên `8` module) | Xâm lấn (`+400MB` runtime ML, vi phạm nguyên tắc ưu tiên thư viện chuẩn) |
| **Tính tất định và độ trễ** | Trung bình (dễ trôi lệch giữa các module) | **Tất định 100% ngoại tuyến `< 5ms`, không phụ thuộc ngoài** | Trôi ngưỡng không tất định |
| **Điểm số và phán quyết** | 6.45 — Loại | **9.35 — Lựa chọn (Khuyến nghị)** | 5.80 — Loại |

**Phán quyết:** Chọn **Nhánh B** (`tools/core/bilingual_intent_normalizer.py` + bộ chấm điểm 59 skill toàn cục ở lượt 1 + danh mục làm giàu bằng AST và cầu nối `TOOL_CATALOG.json` + bộ khử nhập nhằng theo vai trò hành động).

---

## 3. Kiến trúc triển khai và tập ghi (Write Set)

- **M1 — `tools/core/bilingual_intent_normalizer.py`:** Bộ chuẩn hóa thư viện chuẩn `O(N)` không phụ thuộc ngoài, xuất `NormalizedIntentDTO` bất biến, `normalize_bilingual_intent()`, `normalize_bilingual_text()`, `strip_vietnamese_diacritics()` và `extract_slash_skill()`. Giới hạn `8,192` ký tự, dùng từ điển `MappingProxyType` và hỗ trợ CLI `--json`.
- **M2 — `tools/reasoning/step_back_engine.py`, `self_discover_engine.py`, `qa_model_router.py`:** Đấu nối `normalize_bilingual_intent` / `normalize_bilingual_text` để các prompt tiếng Việt về đồng thời/xác thực/hiệu năng/RCA khớp chính xác với nguyên lý tiếng Anh, module nguyên tử và tuyến `PRO_REASONING`, đồng thời vẫn giữ các yêu cầu phân loại nhẹ tiếng Việt ở `FLASH_LITE`.
- **M3 — `tools/design/super_plan_engine.py`, `tools/core/skill_router.py`:** Nâng cấp `tokenize_text`, `calculate_risk_routing` và `check_ambiguities` có nhận thức phủ định đạt tương đương Anh–Việt; mở rộng động từ hành động trong `skill_router`, hợp nhất chỉ mục 59 skill (57 skill từ `skills_index.json` + `.agent/skills/*`), phân giải lệnh `/slash` và xếp hạng lượt 1 không cần tệp được bảo vệ bởi ngưỡng `MIN_FILELESS_CONFIDENCE_SCORE = 4`.
- **M4 — `tools/report/generate_tool_catalog.py`, `tools/runtime/meta_tool_engine.py`:** Thay suy luận rủi ro theo chuỗi con bằng đối khớp từ theo dấu phân cách (`re.split(r"[_\-.]+", lower_stem)`), bổ sung trích xuất cờ `add_argument` bằng AST, ánh xạ danh mục theo thư mục con và làm sạch docstring chứa thanh phân cách (`infer_tool_risk_and_cli_metadata`, `CatalogRiskAuditDTO`). Hợp nhất `TOOL_CATALOG.json` (`166+` công cụ), `.agent/skills/*`, chuẩn hóa truy vấn song ngữ và tách bỏ tiền tố số tên miền trong `MetaToolEngine`.
- **M5 — `tools/orchestration/synapse_qa_bench.py`:** Bổ sung `score_action_aligned_tool_candidates()` kèm điểm thưởng khớp động từ–danh từ tác nhân (`transpile -> transpiler`, `emit -> emitter`, `parse -> parser`) và trích xuất token sạch song ngữ; sửa `run_benchmark()` và `_validate_args_ast()` để xác thực trung thực các cờ yêu cầu theo đúng `selected_tool`.

---

## 4. Số liệu xác minh thực nghiệm trước / sau nâng cấp

| Chỉ số xác minh | Trước nâng cấp | Sau nâng cấp | Cảm biến bằng chứng |
|---|---|---|---|
| **Điểm tổng BFCL (`synapse_qa_bench.py --json`)** | `95.0%` (`90.0%` chọn công cụ; lệch TC-BENCH-07) | **`100.0%` (`100.0%` chọn công cụ, `100.0%` tham số AST, `100.0%` loại trừ ngoài miền)** | `python3 tools/orchestration/synapse_qa_bench.py --json` |
| **Gắn nhãn `destructive` sai trên `*skill*.py`** | `> 0` (lỗi chuỗi con `s-kill`) | **`0` trên toàn bộ 166 công cụ trong danh mục** | `tests/test_tool_catalog_and_bfcl_precision.py` |
| **Độ phủ công cụ của MetaToolEngine** | `81` công cụ từ schema | **`>= 166` công cụ hợp nhất + 59 skill (gồm cả `.agent/skills/*`)** | `MetaToolEngine._tools_catalog` & `_skills_catalog` |
| **Điểm đột biến động thực tế (`bilingual_intent_normalizer.py`)** | N/A (module mới) | **`94.1%` (diệt 16/17 >= 80.0%)** | `solo_runner.py --mutation` (`CERTIFIED_MUTATION`) |
| **Điểm đột biến động thực tế (`synapse_qa_bench.py`)** | Đường cơ sở | **`100.0%` (diệt 20/20 >= 80.0%)** | `solo_runner.py --mutation` (`CERTIFIED_MUTATION`) |
| **Tự kiểm toán đối kháng Purple** | Chưa chạy | **`CERTIFIED_PURPLE` (phân tích `59` tệp, `0` phát hiện nghiêm trọng, `0` dòng dư thừa)** | `solo_runner.py --purple --json` |
| **Bộ kiểm thử hồi quy và 4 kịch bản mới** | Đường cơ sở | **`178/178` đạt (`0` hồi quy)** | `pytest` trên 12 bộ kiểm thử mục tiêu |
| **Các cổng chất lượng DoD (`verify_all.py --tier fast` + `invariant_checker.py`)** | N/A | **`PASS` (`9/9` bất biến sạch, `0` lỗi nghiêm trọng, xác minh `15/15` tầng token)** | `verify_all.py --mode hub --tier fast` & `invariant_checker.py --json` |

---

## 5. Hệ quả, rủi ro và chốt bảo vệ hoàn tác

- **Tích cực:** Tương thích ngược 100% với toàn bộ hợp đồng CLI/JSON và quy trình tiếng Anh hiện có; không phát sinh phụ thuộc bên thứ ba; thực thi tất định dưới 5ms; tuân thủ chặt chẽ các Bất biến 1–17 của `AGENTS.md`.
- **Đánh đổi bảo trì:** Bảng từ đồng nghĩa QA song ngữ tuyển chọn trong `tools/core/bilingual_intent_normalizer.py` chỉ cần cập nhật tăng dần khi xuất hiện thuật ngữ miền mới.
- **Móc hoàn tác:** Lệnh hoàn tác theo phạm vi tệp cho từng mốc được ghi nhận đầy đủ trong `implementation_plan.md §3 & §6` (`git checkout -- <milestone_files>`).
