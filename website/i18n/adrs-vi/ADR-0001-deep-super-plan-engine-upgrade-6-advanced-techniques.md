<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
-->

# ADR-0001: Nâng cấp Super-Plan Engine chuyên sâu (6 kỹ thuật nâng cao)

- **Trạng thái:** Đã phê duyệt (đạt chuẩn DoD)
- **Ngày:** 2026-11-23
- **Kế hoạch nguồn:** `implementation_plan.md`
- **Người quyết định:** Synapse Hub Autonomous Agent Core & đội ngũ kỹ thuật

---

## Bối cảnh và vấn đề cần giải quyết

### Các tệp mục tiêu và neo dòng (Line Anchors)

| Thao tác | Đường dẫn tệp và neo dòng | Phạm vi và trách nhiệm |
|---|---|---|
| `[MODIFY]` | `tools/lint/plan_schema_sentinel.py` (L103-L241) | Bổ sung kiểm tra AST tiền thực thi (`--check-ast`) và xác minh cấp tính toán (Compute Tier) |
| `[MODIFY]` | `tools/design/plan_harvester.py` (L209-L243) | Bổ sung vòng hiệu chuẩn kế hoạch (kiểm tra git diff, tính tỷ lệ trôi kế hoạch, ghi nhận ADR) |
| `[MODIFY]` | `tools/design/super_plan_engine.py` (L113-L243) | Hỗ trợ khởi tạo khung `--tournament` với 3 nhánh trực giao và ma trận hoàn tác (Rollback matrix) |
| `[MODIFY]` | `templates/test-plan/spec-driven-plan-template.md` (L70-L126) | Tích hợp thẻ Compute Tier, ma trận hoàn tác và phần đầu Surgical Patch Changelog |
| `[MODIFY]` | `standards/qa-process/plan-protocol.md` (L90-L125) | Chuẩn hóa 6 kỹ thuật nâng cao và các quy tắc vá mã phẫu thuật (surgical patch) |
| `[MODIFY]` | `tests/test_super_plan_and_harvester.py` (L50-L180) | Mở rộng độ phủ kiểm thử qua 4 kịch bản cho toàn bộ 6 năng lực mới |

### Bán kính ảnh hưởng và các phụ thuộc hạ nguồn

- **Các thành phần gọi trực tiếp:** quy trình `/super-plan`, quy trình `/plan`, `verify_all.py` (Gate 4 và Gate 9).
- **Rủi ro hồi quy:** Thấp. Toàn bộ bổ sung đều giữ tương thích ngược với chế độ tiêu chuẩn (`standard`).
- **Biện pháp giảm thiểu:** Phát cảnh báo dự phòng ở chế độ tiêu chuẩn; kiểm tra AST tiền thực thi xử lý an toàn khi tệp không tồn tại.

---

## Động lực quyết định và các bất biến

- Nguyên tắc bám sát thực tế: "Đọc trước – Lập kế hoạch sau" (`AGENTS.md` §5).
- Bất biến không vượt qua giả (Zero Fake-Passes) và ma trận xác minh tất định.
- Đồ thị thực thi DAG đi kèm cầu chì ngắt mạch theo từng mốc (Milestone Circuit Breakers) và bàn giao ngữ cảnh sạch.

---

## Các phương án đã cân nhắc và quyết định kiến trúc

> **Bất biến chống viết mã đầy đủ trong kế hoạch (Anti-Full-Code Invariant):** Chỉ định nghĩa các DTO, lược đồ và chữ ký hàm kèm hợp đồng kiểu dữ liệu. Phần thân triển khai đầy đủ được dời hoàn toàn sang giai đoạn thực thi.

```python
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple

@dataclass(frozen=True)
class AstPreflightResultDTO:
    is_valid: bool
    missing_files: List[str]
    missing_symbols: List[str]
    checked_files: int
    checked_symbols: int

@dataclass(frozen=True)
class PlanCalibrationResultDTO:
    planned_files: List[str]
    actual_files: List[str]
    unplanned_files: List[str]
    drift_ratio: float
    accuracy_score: float

def verify_plan_ast_grounding(plan_content: str, repo_root: str) -> AstPreflightResultDTO:
    """Verifies that all files, classes, and functions referenced in plan physically exist."""
    ...

def calibrate_plan_against_git(plan_content: str, repo_root: str) -> PlanCalibrationResultDTO:
    """Compares planned target files against actual git diff --name-only to compute drift ratio."""
    ...

def scaffold_orthogonal_tournament(task: str, branches: List[str]) -> str:
    """Scaffolds a 3-way tournament plan comparing Minimalist vs Clean vs Performance branches."""
    ...
```

---

## Tự phản biện lỗ hổng và chiến lược giảm thiểu

1. **Lỗ hổng 1 (Đồng thời / Điều kiện tranh chấp):**
   - *Rủi ro:* Quá trình hiệu chuẩn dựa trên git chạy trong lúc các tệp chưa commit đang thay đổi, dẫn đến tỷ lệ trôi kế hoạch (`drift_ratio`) bị sai lệch.
   - *Biện pháp giảm thiểu:* `calibrate_plan_against_git` kiểm tra tường minh cả diff đã stage và chưa stage trên working tree một cách nhất quán.
2. **Lỗ hổng 2 (Cực hạn tài nguyên / Quá thời gian):**
   - *Rủi ro:* Phân tích cú pháp AST trên hàng trăm tệp được tham chiếu trong các kế hoạch quá lớn gây quá thời gian cho linter.
   - *Biện pháp giảm thiểu:* Giới hạn kiểm tra AST tiền thực thi tối đa 10 tệp mã nguồn phân biệt cho mỗi kế hoạch kèm bộ đệm quá thời gian 2 giây.
3. **Lỗ hổng 3 (Bán kính ảnh hưởng / Tương thích ngược):**
   - *Rủi ro:* Kiểm tra AST tiền thực thi nghiêm ngặt báo lỗi đối với các tệp mới dự kiến `[CREATE]` chưa tồn tại trên đĩa.
   - *Biện pháp giảm thiểu:* Đưa vào danh sách ngoại lệ tường minh các tệp được gắn nhãn `(New)` hoặc `[CREATE]` khỏi bước kiểm tra tồn tại vật lý.

---

## 6. Ma trận hoàn tác và chuyển đổi trạng thái (Zero-Downtime Guard)

| Pha thay đổi | Kịch bản lỗi (Trigger) | Cơ chế chuyển đổi (Dual-mode / Flag) | Lệnh hoàn tác an toàn |
|---|---|---|---|
| Kiểm tra AST tiền thực thi | Phân tích tệp lạ bị lỗi cú pháp | Bắt `SyntaxError` và hạ cấp thành Warning | `plan_schema_sentinel.py --mode standard` |
| Nạp dữ liệu hiệu chuẩn ADR | `project_state.json` bị khóa ghi | Ghi dự phòng ra stdout và tệp tạm | `git checkout -- project_state.json` |
| Khởi tạo khung Tournament | Prompt không nhận diện được | Chuyển về kế hoạch đơn nhánh tiêu chuẩn | `super_plan_engine.py scaffold --task "..."` |

---

## 7. Chuyển giao thực thi và thu hoạch kế hoạch

- **Bàn giao ngữ cảnh sạch:** Thực thi kế hoạch này qua các mốc nguyên tử (atomic milestones), giữ các thay đổi tối giản và tập trung.
- **Móc thu hoạch kế hoạch (Plan Harvesting Hook):** Sau khi hoàn thành cả 3 mốc và vượt qua toàn bộ 11 cổng kiểm định, thu hoạch kế hoạch này thành `docs/adr/ADR-0001-super-plan-deep-mechanical-pipeline.md`.

---

## Hệ quả và cam kết

- **Tích cực:** Khóa chặt các hợp đồng giao diện, bán kính ảnh hưởng không hồi quy, thực thi lũy đẳng (idempotent).
- **Hạn chế / Ràng buộc:** Bắt buộc tuân thủ nghiêm ngặt ngân sách mốc nguyên tử (`<= 3` tệp) và các hợp đồng kiểu dữ liệu.

---

## Hiệu chuẩn kế hoạch và phân tích độ trôi

- **Điểm chính xác kế hoạch (Plan Accuracy Score):** 46.7%
- **Tỷ lệ trôi kế hoạch (Plan Drift Ratio):** 0.533
- **Các tệp ngoài kế hoạch (8):** `AGENTS.md`, `project_state.json`, `tests/test_telegram_bot.py`, `tools/core/telegram_bot.py`, `tools/tools_schema.json`, `.agent/`, `.agents/workflows/`, `ai-agents/workflows/super-plan.md`
