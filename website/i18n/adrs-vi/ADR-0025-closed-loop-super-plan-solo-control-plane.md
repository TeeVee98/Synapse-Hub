<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
-->

# ADR-0025: Mặt phẳng điều khiển vòng kín thống nhất cho `/super-plan` và `/solo` (nâng cấp v2.0)

- **Trạng thái:** Đã phê duyệt (đạt chuẩn DoD)
- **Ngày:** 2026-11-26
- **Kế hoạch nguồn:** `super_plan_solo_upgrade_plan.md`
- **Người quyết định:** Synapse Hub Autonomous Agent Core & đội ngũ kỹ thuật (thực thi tuần tự `/solo` Tier-2)
- **Ghi công tác giả:** Thế Vị (@TeeVee98) theo giấy phép MIT (`tools/core/author_integrity.py` được bảo toàn)

---

## 1. Bối cảnh và vấn đề cần giải quyết

Sau đợt triển khai bản thiết kế 10.0 của `/super-plan` và `/solo`, cuộc kiểm toán kiến trúc thực nghiệm trên `tools/design/`, `tools/lint/`, `tools/orchestration/`, `tools/reasoning/` và `tools/core/` (`FanIn = 41`, `BlastRadius = 46`) đã chỉ ra năm điểm đứt gãy cấu trúc:

1. **Khoảng trống vòng hở giữa Plan và Solo cùng lỗi phân tích cú pháp Markdown in đậm:** `solo_runner.py` chưa thể biên dịch hoặc thực thi trực tiếp một DAG `implementation_plan.md` đã xác thực; `dag_self_healer.py::parse_plan_to_dag` phân tích sai các khóa Markdown in đậm (`**Pass Gate:**`, `**Write Set:**`, `**Compute Tier:**`), khiến `pass_gate` bị phân giải thành `"**"` và `write_set` phải rơi về cách quét văn xuôi; đồng thời `run_dag_live` chưa cưỡng chế `check_scope_guard_violation`.
2. **Đột biến kế hoạch vượt qua rỗng và hàm mất mát sai miền:** `plan_mutator.py::mutant_type_widening` trả về `True` mà không gọi `plan_schema_sentinel.py`; các khối kế hoạch bị thiếu (`produces:`, `(AST: ...)`) vẫn được tính điểm diệt miễn phí; `mutant_parallel_writeset_collision` gán cứng một tên tệp duy nhất; và `super_plan_engine.py::calibrate_and_refine_plan` đưa kế hoạch Markdown vào `TextGradOptimizer` vốn thiết kế cho mã kiểm thử Python/POM.
3. **Tín hiệu rủi ro chưa đấu nối và giới hạn khởi tạo 2 tệp:** `coupling_memory` do `plan_harvester.py` lưu xuống chưa bao giờ được `calculate_risk_routing` sử dụng, các phụ thuộc bắc cầu 2 chặng không được đếm, `check_ambiguities` chưa xử lý cụm phủ định loại trừ (`"in-memory cache, no redis"`) và `scaffold_super_plan` bỏ qua `target_files[2:]`.
4. **Độ trễ đấu nối CLI của Solo Runner và lỗi che bóng biến trên mypy nghiêm ngặt:** `--require-four-scenarios` chưa được phơi bày qua CLI, `--purple` bỏ qua kiểm tra Neuro-Symbolic và Call-Graph khi thiếu `--target`, tệp toàn cục `tdd_red_receipt.json` bị xung đột giữa các mốc tuần tự, lỗi che bóng biến trên `mypy` nghiêm ngặt vẫn tồn tại trong `plan_harvester.py` và `solo_runner.py`, và `ProverVerifierGame` phát ra các chuỗi HTTP/UI không liên quan trên module Python ngoại tuyến.
5. **Đứt gãy bề mặt CLI và đa IDE:** `super-plan`, `solo`, `lint-plan` và `plan-mutate` chưa được đăng ký trong `cli_specs.json`, `.agent/skills/{super-plan,solo}` vắng mặt trong `skill_router.py`, và `.claude/commands/` / `.windsurf/workflows/` chưa được đồng bộ bởi `sync_agent_rules.py`.

---

## 2. Các phán quyết kiến trúc chủ đạo

- **Phán quyết 1 (Nhánh B — Mặt phẳng điều khiển cơ học thống nhất):** Xây dựng `tools/orchestration/plan_dag_bridge.py` (`MilestoneExecutionSpecDTO`, `PlanExecutionSummaryDTO`, `compile_plan_to_solo_specs`, `execute_plan_via_solo`) và đấu nối `solo_runner.py --from-plan` để các DAG Super-Plan đã xác thực chạy tuần tự qua chuỗi `Scope Guard -> Red/Green -> Live Mutation -> Purple Audit -> DecisionLog` với bộ nhớ xả `O(1)` và không sinh bất kỳ worker `swarm` nào.
- **Phán quyết 2 (Cảm biến kế hoạch không rỗng và hàm mất mát Markdown bản địa):** Tạo `tools/lint/plan_quality_loss.py` (`PlanQualityLossDTO`, `evaluate_plan_markdown_loss`), bổ sung phát hiện nới lỏng hợp đồng thiếu kiểu `: Any` ở Mục 2 và kiểm tra ràng buộc `Pass Gate` theo mốc vào `tools/lint/plan_schema_sentinel.py`, đồng thời thay các nhánh `return True` rỗng trong `tools/lint/plan_mutator.py` bằng mẫu số 3 trạng thái `applicable_mutants` (`không có điểm diệt miễn phí`) và cơ chế tiêm xung đột song song tổng quát.
- **Phán quyết 3 (Biên nhận HMAC phạm vi mốc và tiến trình commit):** Mở rộng `tools/orchestration/solo_contracts.py` (`ScopedRedReceiptDTO`, `resolve_red_receipt_path`, `resolve_red_receipt_ttl`, `recertify_red_receipt_payload`) để cô lập biên nhận trong `reports/solo_receipts/<milestone>_red.json`, nối chuỗi mật mã cho dòng dõi `--recertify-red` (`recertified_from_hmac`), và cho phép tiến trình commit kế thừa ở chế độ phạm vi mốc miễn là `test_tree_hash` giữ nguyên — đồng thời tương thích ngược 100% với biên nhận toàn cục cũ.
- **Phán quyết 4 (Định tuyến rủi ro có căn cứ, tranh biện AST và đồng bộ đa IDE):** Đấu nối `project_state.json::coupling_memory`, fan-in bắc cầu 2 chặng, Pre-Plan Model Fit Gate, xử lý nhập nhằng nhận biết phủ định và khởi tạo khung mốc TDD `ceil(N / 2)` vào `tools/design/super_plan_engine.py`; bám rễ `ProverVerifierGame` trên biểu tượng AST Python thực tế kèm nhãn nguồn gốc `[AST-Heuristic]` / `[External-Oracle]`; sửa lỗi P0 phân tích Markdown in đậm và cưỡng chế Scope Guard trực tiếp trong `tools/design/dag_self_healer.py`; đăng ký `super-plan`, `solo`, `lint-plan` và `plan-mutate` trong `tools/core/cli_specs.json`; định tuyến `/super-plan` và `/solo` trong `tools/core/skill_router.py`; đồng bộ `.claude/commands/` và `.windsurf/workflows/` qua `tools/core/sync_agent_rules.py` mà không làm phình hồ sơ client `starter` dưới `35` dòng.

---

## 3. Biên nhận chứng thực thực nghiệm (`M1 -> M7` tuần tự `/solo`)

| Mốc / Cổng kiểm định | Lệnh xác minh | Kết quả thực nghiệm |
|---|---|---|
| **M1 (Plan Sentinel, Mutator và Loss)** | `pytest tests/test_super_plan_mutator_and_loss_ratchet.py tests/test_plan_schema_sentinel.py tests/test_super_plan_10_blueprint.py` + `plan_mutator.py --self-test` + `solo_runner.py --mutation --target tools/lint/plan_quality_loss.py` | **CERTIFIED** — `80/80` test đạt, `100.0%` self-test (`8/8` áp dụng được, `0` điểm diệt rỗng), điểm đột biến động **`93.75%`** (diệt `15/16`), `0` lỗi mypy |
| **M2 (Super-Plan Engine và Harvester)** | `pytest tests/test_super_plan_mutator_and_loss_ratchet.py tests/test_super_plan_10_perfection.py tests/test_super_plan_and_harvester.py` + strict `mypy` | **CERTIFIED** — `79/79` test đạt, xác minh `coupling_memory` + fan-in 2 chặng + phủ định + khung `ceil(N/2)`, `0` lỗi mypy |
| **M3 (Biên nhận phạm vi mốc, tranh biện AST và trình phân tích DAG)** | `pytest tests/test_plan_dag_solo_bridge.py tests/test_solo_runner.py tests/test_super_plan_10_blueprint.py tests/test_prover_verifier_games.py` + strict `mypy` | **CERTIFIED** — `120/120` test đạt, sửa xong `pass_gate`/`write_set` Markdown in đậm, Scope Guard trực tiếp chặn chỉnh sửa trái phép, `0` lỗi mypy |
| **M4–M5 (Cầu nối Plan-DAG và đấu nối Solo)** | `pytest tests/test_solo_runner.py tests/test_plan_dag_solo_bridge.py` + `solo_runner.py --mutation --target tools/orchestration/plan_dag_bridge.py` + `solo_runner.py --purple --json` | **CERTIFIED** — `71/71` + `10/10` test đạt, điểm đột biến động **`90.0%`** (diệt `18/20`), `--purple` tự nhận mục tiêu chạy đủ Neuro-Symbolic + Call-Graph |
| **M6 (CLI, Router và đồng bộ IDE)** | `cli_schema_sentinel.py --check --json`, `sync_agent_rules.py --check`, `pytest tests/test_sync_agent_rules.py tests/test_zero_ceremony_client_profile.py tests/test_cli_smoke.py` | **CERTIFIED** — `0` sai lệch lược đồ trên `81` công cụ, `28/28` test đạt, `/super-plan` và `/solo` định tuyến sạch, `starter` `< 35` dòng và `0` rò rỉ Hub |
| **M7 (Skills v2.0, ADR-0025 và các cổng DoD)** | `invariant_checker.py --json`, `validate_skills_schema.py`, `lint_ai_docs.py`, `infer_linter.py`, `verify_all.py --mode hub --tier impact`, `decision_log.py --audit --strict --json` | **CERTIFIED** — Đã xác minh tại thời điểm bàn giao |

---

## 4. Hệ quả và ranh giới hoàn tác

- **Tích cực:** Thực thi vòng kín `/super-plan -> /solo --from-plan` loại bỏ ma sát bàn giao JSON thủ công; kiểm toán đột biến kế hoạch không còn điểm diệt rỗng; biên nhận HMAC phạm vi mốc xóa bỏ xung đột chéo giữa các mốc và hỗ trợ quy trình `--recertify-red` có kiểm toán; CLI `agent-qa` thống nhất cùng cầu nối slash cho Claude/Windsurf giữ mọi IDE luôn đồng bộ.
- **Đánh đổi:** Khi bổ sung cờ mới vào `solo_runner.py`, cần chạy `tools/lint/cli_schema_sentinel.py --sync` để đồng bộ `tools/tools_schema.json` (được cưỡng chế cơ học trên CI).
- **Hoàn tác:** Toàn bộ 7 mốc đều gắn móc hoàn tác theo phạm vi tệp qua `tools/lint/plan_schema_sentinel.py::rollback_path_scoped_detailed`; tệp cũ `reports/tdd_red_receipt.json` vẫn tiếp tục được hỗ trợ khi không truyền `--milestone`.
