<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
-->

# ADR-0004: 3 cảm biến cưỡng chế kỷ luật cơ học (Mechanical Rigor Sentinels)

- **Trạng thái:** Đã chấp nhận (Đạt chứng nhận DoD)
- **Ngày:** 2026-11-23
- **Kế hoạch nguồn:** `implementation_plan.md`
- **Người quyết định:** Synapse Hub Autonomous Agent Core & Đội ngũ Kỹ thuật

---

## Bối cảnh và vấn đề cần giải quyết

### Các tệp mục tiêu và điểm neo cấu trúc

| Hành động | Đường dẫn tệp & điểm neo cấu trúc | Phạm vi & trách nhiệm |
|---|---|---|
| `[MODIFY]` | `tools/lint/invariant_checker.py` [AST: check_rule_16_english_codebase] | Bất biến 16: Bộ kiểm tra cơ học đảm bảo mã nguồn và quy tắc hoàn toàn bằng tiếng Anh |
| `[MODIFY]` | `tools/lint/cli_schema_sentinel.py` [AST: validate_schema_parity] | Cổng chặn cứng (hard-fail gate) đối với các công cụ CLI chưa đăng ký trong `tools/` |
| `[MODIFY]` | `tools/design/dag_self_healer.py` [AST: check_scope_guard_violation] | Cơ chế bảo vệ phạm vi vật lý (Physical Scope Guard) đối chiếu `git diff` với `write_set` của milestone |
| `[CREATE]` | `tests/test_agent_rigor_sentinels.py` (New) | Bộ kiểm thử 4 kịch bản toàn diện kiểm định cả 3 cảm biến kỷ luật |

### Phạm vi ảnh hưởng và phụ thuộc hạ nguồn

- **Bên gọi trực tiếp (Direct Callers):** `tools/core/verify_all.py` (Gate 1, Gate 4, Gate 7), các Git Pre-commit hook.
- **Bộ kiểm thử hạ nguồn (Downstream Tests):** `tests/test_invariant_checker.py`, `tests/test_cli_schema_sentinel.py`.
- **Rủi ro hồi quy:** Bằng 0. Toàn bộ kiểm tra mới chỉ thực thi các chuẩn mực đã có, đồng thời đảm bảo tương thích ngược với danh sách ngoại lệ tác giả và các công cụ đã đăng ký.

---

## Động lực quyết định và các bất biến

- Nguyên tắc nền tảng: "Đọc trước – Lập kế hoạch sau" (`AGENTS.md` §5).
- Bất biến không chấp nhận vượt qua giả (Zero Fake-Passes) và ma trận xác minh tất định.
- Đồ thị thực thi DAG đi kèm cầu chì ngắt mạch theo từng milestone (Milestone Circuit Breakers) và cơ chế bàn giao ngữ cảnh sạch.

---

## Các phương án đã cân nhắc và quyết định kiến trúc

> **Bất biến chống viết mã hoàn chỉnh ở pha kế hoạch (Anti-Full-Code Invariant):** Chỉ định nghĩa các DTO, schema và chữ ký hàm kèm hợp đồng kiểu dữ liệu. Phần thân cài đặt đầy đủ được giữ lại hoàn toàn cho pha thực thi.

```python
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple, Set

@dataclass(frozen=True)
class InvariantViolationDTO:
    rule: int
    name: str
    file: str
    line: Optional[int]
    message: str

@dataclass(frozen=True)
class ScopeGuardResultDTO:
    is_valid: bool
    node_id: str
    declared_write_set: List[str]
    unauthorized_files: List[str]

def check_rule_16_english_codebase(repo_root: str) -> List[Dict[str, Any]]:
    """Invariant 16: Scans codebase and rule files for non-English diacritics.
    Exemptions: Author attribution (Thế Vị / @TeeVee98).
    """
    ...

def check_scope_guard_violation(
    write_set: List[str],
    repo_root: str
) -> ScopeGuardResultDTO:
    """Verifies that actual git-modified files do not exceed declared milestone write_set.
    Raises: ScopeViolation if unauthorized files were mutated.
    """
    ...
```

---

## Tự phản biện lỗ hổng và chiến lược giảm thiểu

1. **Lỗ hổng 1 (Xử lý đồng thời / Race condition):**
   - *Rủi ro:* Nhiều lệnh git cùng kiểm tra `status` đồng thời có thể dẫn đến báo động giả về lỗi tràn phạm vi (scope creep).
   - *Biện pháp giảm thiểu:* Cơ chế bảo vệ phạm vi chỉ đọc trên các mảng snapshot sạch mà không thay đổi trạng thái của thư mục làm việc.
2. **Lỗ hổng 2 (Giới hạn tài nguyên / Timeout):**
   - *Rủi ro:* Quét toàn bộ mã nguồn tìm ký tự không phải tiếng Anh có thể vượt quá ngân sách thời gian 1 giây.
   - *Biện pháp giảm thiểu:* Chỉ quét các phần mở rộng trong danh sách cho phép (`.py`, `.ts`, `.md`), bỏ qua các thư mục không liên quan (`.git`, `node_modules`, `build`), và áp dụng bộ lọc sơ bộ bằng regex tốc độ cao.
3. **Lỗ hổng 3 (Phạm vi ảnh hưởng / Tương thích ngược):**
   - *Rủi ro:* Cảnh báo giả đối với thông tin ghi nhận bản quyền tác giả hợp lệ hoặc các chuỗi kiểm thử hợp pháp có chứa ký hiệu quốc tế.
   - *Biện pháp giảm thiểu:* Sử dụng cơ chế thay thế regex chính xác để cho phép chữ ký tác giả `Thế Vị` và `@TeeVee98`.

---

## 6. Ma trận hoàn tác và chuyển đổi trạng thái (đảm bảo không gián đoạn)

| Pha | Kịch bản kích hoạt | Giảm thiểu / Chế độ song song | Lệnh hoàn tác |
|---|---|---|---|
| Kiểm tra bất biến (Invariant Check) | Cảnh báo giả làm tắc nghẽn CI | Hoàn tác `tools/lint/invariant_checker.py` | `git checkout -- tools/lint/invariant_checker.py` |
| Cảm biến Schema (Schema Sentinel) | Các công cụ nội bộ hợp lệ bị chặn | Bổ sung danh sách ngoại lệ trong schema | `git checkout -- tools/lint/cli_schema_sentinel.py` |

---

## 7. Chuyển giao thực thi và thu hoạch kế hoạch

- **Bàn giao ngữ cảnh sạch (Clean Context Handoff):** Chuyển trực tiếp kế hoạch này sang quy trình thực thi `/solo-swarm` khi có lệnh `"Làm đi"` từ người dùng.
- **Hook thu hoạch kế hoạch (Plan Harvesting Hook):** Sau khi vượt qua cả 11 cổng chất lượng DoD, thu hoạch các quyết định vào `docs/adr/ADR-0005-agent-rigor-mechanical-sentinels.md`.

---

## Hệ quả và cam kết đảm bảo

- **Tích cực:** Hợp đồng giao diện được đóng kín, phạm vi ảnh hưởng không gây hồi quy (zero-regression blast radius), thực thi mang tính lũy đẳng (idempotent).
- **Hạn chế / Ràng buộc:** Bắt buộc tuân thủ nghiêm ngặt ngân sách milestone nguyên tử (<= 3 tệp) và các hợp đồng kiểu dữ liệu.

---

## Hiệu chỉnh kế hoạch và phân tích độ lệch

- **Điểm độ chính xác tệp kế hoạch (Plan File Accuracy Score):** 10.9%
- **Tỷ lệ lệch tệp kế hoạch (Plan File Drift Ratio):** 0.891
- **Điểm độ chính xác hợp đồng ngữ nghĩa (Semantic Contract Accuracy Score):** 50.0%
- **Tỷ lệ lệch hợp đồng ngữ nghĩa (Semantic Contract Drift Ratio):** 0.5
- **Điểm độ chính xác kế hoạch tổng hợp (Composite Plan Accuracy Score):** 30.4%
- **Các tệp ngoài kế hoạch (41):** `.agent/skills/super-plan/SKILL.md`, `AGENTS.md`, `project_state.json`, `standards/qa-process/plan-protocol.md`, `templates/test-plan/spec-driven-plan-template.md`, `tests/test_a2a_qa_server.py`, `tests/test_ast_command_guard.py`, `tests/test_dashboard_chat.py`, `tests/test_docker_sandbox_runner.py`, `tests/test_micro_mutator.py`, `tests/test_output_offloader.py`, `tests/test_qa_model_router.py`, `tests/test_qa_task_scheduler.py`, `tests/test_solo_swarm_runner.py`, `tests/test_sop_enforcer.py`, `tools/api/a2a_qa_server.py`, `tools/context/output_offloader.py`, `tools/core/gates/gate_02_portability.py`, `tools/core/sop_schema.py`, `tools/design/plan_harvester.py`, `tools/design/super_plan_engine.py`, `tools/lint/micro_mutator.py`, `tools/lint/plan_schema_sentinel.py`, `tools/orchestration/qa_task_scheduler.py`, `tools/orchestration/solo_runner.py`, `tools/reasoning/qa_model_router.py`, `tools/runtime/ast_command_guard.py`, `tools/runtime/docker_sandbox_runner.py`, `tools/tools_schema.json`, `tests/test_cross_service_contract_graph.py`, `tests/test_deterministic_race_scheduler.py`, `tests/test_formal_contract_verifier.py`, `tests/test_super_plan_10_blueprint.py`, `tests/test_super_plan_10_perfection.py`, `tools/api/cross_service_contract_graph.py`, `tools/context/call_graph_indexer.py`, `tools/context/polyglot_ast_parser.py`, `tools/lint/equivalent_mutant_filter.py`, `tools/lint/plan_mutator.py`, `tools/orchestration/deterministic_race_scheduler.py`, `tools/reasoning/formal_contract_verifier.py`
