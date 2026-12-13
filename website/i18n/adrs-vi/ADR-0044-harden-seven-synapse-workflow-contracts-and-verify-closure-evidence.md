<!-- closure-id: 5de3f98c1d446e81a2b38be3d598a672fa72d97aa609a9a09f22adc844b370bd -->
<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
-->

# ADR-0044: Gia cố 7 hợp đồng workflow của Synapse và xác minh bằng chứng đóng vòng

- **Trạng thái:** Đã phê duyệt (Chứng nhận DoD)
- **Ngày:** 2026-11-30
- **Kế hoạch nguồn:** `seven-workflow-contracts-closure.md`
- **Người quyết định:** Đội ngũ kỹ thuật & Lõi AI Agent tự chủ Synapse Hub

---

## Bối cảnh và bài toán

| Hành động | Đường dẫn tệp & điểm neo cấu trúc | Phạm vi & trách nhiệm |
|---|---|---|
| `[MODIFY]` | `tools/orchestration/workflow_cli.py` (AST: run_ship_workflow) | Hợp đồng workflow |
| `[MODIFY]` | `tests/test_workflow_cli_commands.py` (AST: test_m14_ship_distinguishes_partial_dod_from_signed_proof) | Hợp đồng workflow |
| `[MODIFY]` | `tools/heal/auto_heal.py` (AST: diagnose_and_plan_heal) | Hợp đồng workflow |
| `[MODIFY]` | `tools/core/sync_agent_rules.py` (AST: generate_slash_workflow_markdown) | Hợp đồng workflow |
| `[MODIFY]` | `.windsurf/workflows/review.md` | Lệnh được sinh tự động hoặc cấu hình phát hành |
| `[MODIFY]` | `.claude/commands/review.md` | Lệnh được sinh tự động hoặc cấu hình phát hành |
| `[MODIFY]` | `.windsurf/workflows/ship.md` | Lệnh được sinh tự động hoặc cấu hình phát hành |
| `[MODIFY]` | `.claude/commands/ship.md` | Lệnh được sinh tự động hoặc cấu hình phát hành |
| `[MODIFY]` | `.windsurf/workflows/debug.md` | Lệnh được sinh tự động hoặc cấu hình phát hành |
| `[MODIFY]` | `.claude/commands/debug.md` | Lệnh được sinh tự động hoặc cấu hình phát hành |
| `[MODIFY]` | `.windsurf/workflows/super-plan.md` | Lệnh được sinh tự động hoặc cấu hình phát hành |
| `[MODIFY]` | `.claude/commands/super-plan.md` | Lệnh được sinh tự động hoặc cấu hình phát hành |
| `[MODIFY]` | `.windsurf/workflows/solo.md` | Lệnh được sinh tự động hoặc cấu hình phát hành |
| `[MODIFY]` | `.claude/commands/solo.md` | Lệnh được sinh tự động hoặc cấu hình phát hành |
| `[MODIFY]` | `.windsurf/workflows/manual.md` | Lệnh được sinh tự động hoặc cấu hình phát hành |
| `[MODIFY]` | `.claude/commands/manual.md` | Lệnh được sinh tự động hoặc cấu hình phát hành |
| `[MODIFY]` | `.windsurf/workflows/teamwork.md` | Lệnh được sinh tự động hoặc cấu hình phát hành |
| `[MODIFY]` | `.claude/commands/teamwork.md` | Lệnh được sinh tự động hoặc cấu hình phát hành |
| `[MODIFY]` | `tests/test_workflow_release_acceptance.py` (AST: test_release_positive_public_cli_help) | Hợp đồng workflow |
| `[MODIFY]` | `tools/core/cli_specs.json` | Đăng ký cờ và trợ giúp CLI `review` công khai |
| `[MODIFY]` | `.github/workflows/ci_quality_gates.yml` | Lệnh được sinh tự động hoặc cấu hình phát hành |

| `[MODIFY]` | `tests/test_debug_diagnosis_contract.py` | Độ phủ hồi quy chẩn đoán độc lập |
| `[MODIFY]` | `tests/test_workflow_runbook_contracts.py` | Nghiệm thu bộ sinh và runbook đã xuất bản |

| `[MODIFY]` | `tools/core/gates/gate_07_infer_linter.py` | Cô lập tiến trình hồi quy trên Windows |
| `[MODIFY]` | `tests/conftest.py` | Cô lập tiến trình hồi quy trên Windows |
| `[MODIFY]` | `tests/gates/test_gate_07_infer_linter.py` | Cô lập tiến trình hồi quy trên Windows |
| `[MODIFY]` | `tests/test_history_processor_pipeline.py` | Kiểm thử bí danh thư mục và tệp trên Windows |
| `[MODIFY]` | `tests/test_super_plan_reasoning_upgrades.py` | Kiểm thử bí danh thư mục và tệp trên Windows |
| `[MODIFY]` | `tests/test_symbol_code_editor.py` | Kiểm thử bí danh thư mục và tệp trên Windows |
| `[MODIFY]` | `tools/core/gates/gate_08_mutation.py` | Chứng nhận mutation trực tiếp trên CVSS |
| `[CREATE]` | `tests/gates/test_gate_08_cvss_sample.py` (Overwrite) | Độ phủ mới tạo trong phần mở rộng đã phê duyệt |
| `[MODIFY]` | `tests/test_cvss_calculator.py` | Chứng nhận mutation trực tiếp trên CVSS |

| `[MODIFY]` | `tests/test_release_engineering_and_packaging.py` | Phối hợp dọn dẹp kiểm thử đóng gói với trình build |
| `[CREATE]` | `tests/test_wheel_cleanup_contract.py` (Overwrite) | Phủ kiểm thử quyền sở hữu đồng thời và build lỗi |

### Phạm vi ảnh hưởng và phụ thuộc hạ nguồn

Các client Python công khai và CLI đã cài đặt, cả hai bề mặt IDE được sinh tự động, các thành phần đọc biên nhận review và bộ fixture CI. Giữ nguyên các cờ CLI và ghi chép rõ ngữ nghĩa mã thoát đã siết chặt ở môi trường production.

---

## Động lực quyết định và nguyên tắc bất biến

- Nguyên lý bám sát thực tế: "Đọc trước – Lập kế hoạch sau" (`AGENTS.md` §5).
- Nguyên tắc không chấp nhận pass ảo & Ma trận kiểm chứng tất định.
- Đồ thị thực thi DAG có cầu dao ngắt mạch theo cột mốc và bàn giao ngữ cảnh sạch.

---

## Phương án xem xét và quyết định kiến trúc

Đọc các đối tượng JSON hiện hữu thông qua các phép chiếu định kiểu sau. Đây là mô tả cho dữ liệu bằng chứng mà các bài kiểm thử nghiệm thu sử dụng, không tạo thêm lớp runtime mới. Giữ nguyên các khóa bao ngoài tương thích.

Các trường dưới đây thuộc các dictionary JSON trả về từ những API sẵn có.

| Phép chiếu JSON | Các trường |
|---|---|
| ClosureEvidence | snapshot_digest: str, passed: bool |
| DiagnosisEvidence | error_signature: str |
| VerificationSummary | status: str, passed: bool or null |

Bộ sinh dùng chung giữ nguyên chữ ký gọi công khai:

```python
def generate_slash_workflow_markdown(workflow: str, ide: str = "claude") -> str: ...
```

---

## Tự phản biện lỗ hổng và chiến lược giảm thiểu

1. Snapshot có thể thay đổi trong lúc xác minh. Cần kiểm tra lại ngay trước khi thực hiện thao tác thay đổi.
2. Văn bản sinh tự động sau khi gộp có thể bị lệch. Đối chiếu cả hai bản sao (mirror) với bản xuất sạch từ bộ sinh.
3. Thử lại một lượt thu hoạch bị dở dang có thể tạo bản ghi trùng lặp. Tái sử dụng định danh đóng vòng (`closure-id`) và giữ nguyên tệp kế hoạch cho tới khi bước dọn dẹp thành công.

## 6. Ma trận hoàn tác và chuyển đổi trạng thái

| Giai đoạn | Điều kiện kích hoạt | Hành động |
|---|---|---|
| Runtime | Hợp đồng thất bại | Giữ lại bằng chứng fixture và chỉ hoàn tác phần diff cô lập của cột mốc đó. |
| Runbook | Sai lệch với bộ sinh | Khôi phục đồng thời nhánh bộ sinh và cả hai bản sao tương ứng. |
| CI | Thiếu artifact | Đánh dấu làn chạy là chưa xác minh (`unverified`) và chạy lại trên đúng commit SHA ứng viên đó. |

## 7. Chuyển tiếp thực thi và thu hoạch kế hoạch

Mô hình và mức tư duy khuyến nghị: `GPT-6.2-Astra`, `high`. Sử dụng một phiên `/solo` tuần tự duy nhất. Rà soát hợp đồng mã thoát đã thay đổi cùng các maintainer hạ nguồn trước khi vào M1. Ghi nhận mã băm biên nhận, snapshot repo, các cổng đã chọn, số lượng đếm, mã trả về và các đường dẫn bị ảnh hưởng. Chỉ thực hiện `/ship` riêng sau khi có phê duyệt và hoàn tất đầy đủ DoD.

Bàn giao khép kín: `agent-qa solo --from-plan .synapse/plans/publish-seven-runbooks-and-release-evidence.md --json`

---

## Hệ quả và cam kết đảm bảo

- **Tích cực:** Khóa chặt hợp đồng giao diện, không tạo hồi quy theo bán kính ảnh hưởng, thực thi có tính lũy đẳng.
- **Hạn chế / Ràng buộc:** Tuân thủ nghiêm ngân sách cột mốc nguyên tử (`<= 3` tệp) và các hợp đồng kiểu dữ liệu.

---

## Hiệu chuẩn kế hoạch và phân tích độ lệch

- **Điểm chính xác tệp kế hoạch:** 0.0%
- **Tỷ lệ lệch tệp kế hoạch:** 1.0
- **Điểm chính xác hợp đồng ngữ nghĩa:** 0.0%
- **Tỷ lệ lệch hợp đồng ngữ nghĩa:** 1.0
- **Điểm chính xác tổng hợp kế hoạch:** 0.0%
- **Tệp ngoài kế hoạch (1):** `project_state.json`
