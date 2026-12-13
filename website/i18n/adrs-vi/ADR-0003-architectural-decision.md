<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
-->

# ADR-0003: Quyết định kiến trúc cho Sandbox, Model Router, Scheduler và Dashboard QA Chat

- **Trạng thái:** Đã phê duyệt (đạt chuẩn DoD)
- **Ngày:** 2026-11-23
- **Kế hoạch nguồn:** `implementation_plan.md`
- **Người quyết định:** Synapse Hub Autonomous Agent Core & đội ngũ kỹ thuật

---

## Bối cảnh và vấn đề cần giải quyết

| Đường dẫn tệp | Trạng thái | Neo dòng | Trách nhiệm kiến trúc và bán kính ảnh hưởng |
|---|---|---|---|
| `tools/runtime/docker_sandbox_runner.py` | `[CREATE]` | `(New)` | Driver quản lý container Docker: kiểm tra daemon, ánh xạ workspace, cô lập thực thi và tự động quay về tiến trình cục bộ (Local Subprocess) khi không có Docker. |
| `tests/test_docker_sandbox_runner.py` | `[CREATE]` | `(New)` | Unit test kiểm tra phát hiện Docker daemon, sinh lệnh `docker run` cách ly, cơ chế dự phòng an toàn và xử lý quá thời gian. |
| `tools/reasoning/qa_model_router.py` | `[CREATE]` | `(New)` | Bộ định tuyến Model Router theo độ phức tạp tác vụ: phân loại tác vụ đọc log/lint sang Flash model, gỡ lỗi POM/RCA sang Reasoning/Pro model. |
| `tests/test_qa_model_router.py` | `[CREATE]` | `(New)` | Unit test xác thực thuật toán heuristic phân loại tác vụ, ước tính chi phí token và chuyển sang model dự phòng khi lỗi. |
| `tools/orchestration/qa_task_scheduler.py` | `[CREATE]` | `(New)` | Trình lập lịch tác vụ nền (Background Task Scheduler): quản lý hàng đợi chạy kiểm thử dài hạn (JMeter/Regression) và gửi Webhook thông báo. |
| `tests/test_qa_task_scheduler.py` | `[CREATE]` | `(New)` | Unit test kiểm tra cơ chế lập lịch cron/interval, chạy ngầm không chặn luồng chính và payload gửi webhook. |
| `tests/test_dashboard_chat.py` | `[CREATE]` | `(New)` | Unit test xác thực endpoint `/api/chat` và luồng SSE streaming trong `serve_dashboard.py`. |
| `tools/core/agent_runner.py` | `[MODIFY]` | `(L120-L180)` | Bổ sung cờ `--sandbox {local,docker}` và móc chuyển hướng thực thi qua module Docker Sandbox Runner. |
| `tools/dashboard/serve_dashboard.py` | `[MODIFY]` | `(L300-L500)` | Tích hợp tab giao diện "Interactive QA Chat & Swarm Console", bộ xử lý tiếp nhận câu hỏi và truyền phản hồi thời gian thực qua SSE. |

---

## Động lực quyết định và các bất biến

- Nguyên tắc bám sát thực tế: "Đọc trước – Lập kế hoạch sau" (`AGENTS.md` §5).
- Bất biến không vượt qua giả (Zero Fake-Passes) và ma trận xác minh tất định.
- Đồ thị thực thi DAG đi kèm cầu chì ngắt mạch theo từng mốc (Milestone Circuit Breakers) và bàn giao ngữ cảnh sạch.

---

## Các phương án đã cân nhắc và quyết định kiến trúc

### 2.1 Giao diện Docker Sandbox Runner (`tools/runtime/docker_sandbox_runner.py`)

```python
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple

@dataclass(frozen=True)
class SandboxConfig:
    image: str = "python:3.12-slim"
    memory_limit: str = "2g"
    cpu_limit: float = 2.0
    timeout_sec: float = 120.0
    network_enabled: bool = True

class DockerSandboxRunner:
    def __init__(self, config: Optional[SandboxConfig] = None) -> None: ...
    def is_docker_available(self) -> bool: ...
    def run_sandboxed(self, command: List[str], workspace_dir: str) -> Dict[str, Any]: ...
```

### 2.2 Giao diện QA Model Router (`tools/reasoning/qa_model_router.py`)

```python
from dataclasses import dataclass
from enum import Enum
from typing import Any, Dict, List, Optional

class ModelComputeTier(Enum):
    FLASH_LITE = "flash_lite"      # Triage, linting, format check
    FLASH = "flash"                # Standard test execution, assertion checks
    PRO_REASONING = "pro"          # Root cause analysis, POM refactor, flaky repair

@dataclass(frozen=True)
class ModelRouteDecision:
    tier: ModelComputeTier
    recommended_model: str
    estimated_cost_ratio: float
    reason: str

class QAModelRouter:
    def route_task(self, task_description: str, context_tokens: int = 0) -> ModelRouteDecision: ...
```

### 2.3 Giao diện QA Task Scheduler và Webhook (`tools/orchestration/qa_task_scheduler.py`)

```python
from dataclasses import dataclass
from typing import Any, Callable, Dict, List, Optional

@dataclass(frozen=True)
class ScheduledQATask:
    task_id: str
    name: str
    command: List[str]
    cron_expression: Optional[str] = None
    webhook_url: Optional[str] = None
    status: str = "PENDING"

class QATaskScheduler:
    def register_task(self, task: ScheduledQATask) -> str: ...
    def execute_background_job(self, task_id: str) -> Dict[str, Any]: ...
    def dispatch_webhook(self, webhook_url: str, payload: Dict[str, Any]) -> bool: ...
```

### 2.4 Giao thức Interactive Dashboard QA Chat (`tools/dashboard/serve_dashboard.py`)

```python
# API Endpoint: POST /api/chat
# Request Payload: {"message": "Chạy smoke test và phân tích lỗi", "session_id": "sess_123"}
# Response: Server-Sent Events (SSE) streaming token chunks & execution progress
```

---

## Tự phản biện lỗ hổng và chiến lược giảm thiểu

### 5.1 Phân tích 3 nhóm lỗ hổng bắt buộc (Tri-Vulnerability Self-Critique)

1. **Lỗ hổng 1 — Điều kiện tranh chấp, đồng thời và bất nhất trạng thái:**
   - *Nguy cơ:* Khi nhiều tác vụ chạy ngầm được lập lịch cùng lúc (`qa_task_scheduler`), việc truy cập đồng thời vào tệp trạng thái hoặc tài nguyên kiểm thử có thể gây xung đột ghi (concurrency write collision) hoặc sai lệch hàng đợi.
   - *Biện pháp giảm thiểu:* Dùng cơ chế khóa tiểu trình `threading.Lock` kết hợp hàng đợi an toàn đa luồng (`queue.Queue`) và ghi tệp nguyên tử (`.tmp` + `os.replace`), đảm bảo tính lũy đẳng tuyệt đối khi đa tiến trình chạy song song.

2. **Lỗ hổng 2 — Cực hạn tài nguyên, giá trị biên và quá thời gian:**
   - *Nguy cơ:* Container Docker có thể bị treo vô hạn nếu kịch bản kiểm thử rơi vào vòng lặp vô tận, hoặc container tiêu thụ toàn bộ RAM của máy chủ (OOM).
   - *Biện pháp giảm thiểu:* Cấu hình cứng giới hạn tài nguyên container (`--memory=2g`, `--cpus=2.0`) và ngưỡng quá thời gian cứng 120s trong `DockerSandboxRunner`. Nếu vượt ngưỡng, tự động dừng container và thu hồi tài nguyên sạch sẽ.

3. **Lỗ hổng 3 — Bán kính ảnh hưởng và tương thích ngược:**
   - *Nguy cơ:* Sửa đổi `serve_dashboard.py` (tệp hơn 1.000 dòng) và `agent_runner.py` có thể làm hỏng giao diện Dashboard hiện hành hoặc làm đứt gãy các lệnh kiểm thử CLI cũ của Synapse Hub.
   - *Biện pháp giảm thiểu:* Bổ sung endpoint `/api/chat` mới độc lập mà không can thiệp vào các endpoint telemetry hiện có (`/api/status`, `/api/skills`). Với `agent_runner.py`, cờ `--sandbox` mặc định là `local`, giữ nguyên 100% hành vi cũ trừ khi người dùng chủ động truyền `--sandbox docker`.

### 5.2 Ma trận hoàn tác và chuyển đổi trạng thái

- **Khi M1 gặp sự cố:** Chạy `git checkout -- tools/core/agent_runner.py` và xóa `tools/runtime/docker_sandbox_runner.py`. Hệ thống lập tức quay về chạy tiến trình cục bộ như bình thường.
- **Khi M2 hoặc M3 gặp sự cố:** Xóa các tệp mới tương ứng trong `tools/reasoning/` và `tools/orchestration/`. Không ảnh hưởng tới bất kỳ trình chạy kiểm thử cốt lõi nào.
- **Khi M4 gặp sự cố:** Hoàn tác nhanh bằng `git checkout -- tools/dashboard/serve_dashboard.py`. Dashboard trở về trạng thái Mission Control ban đầu.

---

## Hệ quả và cam kết

- **Tích cực:** Khóa chặt các hợp đồng giao diện, bán kính ảnh hưởng không hồi quy, thực thi lũy đẳng.
- **Hạn chế / Ràng buộc:** Bắt buộc tuân thủ nghiêm ngặt ngân sách mốc nguyên tử (`<= 3` tệp) và các hợp đồng kiểu dữ liệu.

---

## Hiệu chuẩn kế hoạch và phân tích độ trôi

- **Điểm chính xác kế hoạch (Plan Accuracy Score):** 38.5%
- **Tỷ lệ trôi kế hoạch (Plan Drift Ratio):** 0.615
- **Các tệp ngoài kế hoạch (16):** `AGENTS.md`, `project_state.json`, `standards/qa-process/plan-protocol.md`, `tests/test_agent_runner.py`, `tools/core/fsm_enforcer.py`, `tools/tools_schema.json`, `standards/qa-process/solo-swarm-protocol.md`, `standards/sop/`, `tests/test_a2a_qa_server.py`, `tests/test_ast_command_guard.py`, `tests/test_output_offloader.py`, `tests/test_sop_enforcer.py`, `tools/api/a2a_qa_server.py`, `tools/context/output_offloader.py`, `tools/core/sop_schema.py`, `tools/runtime/ast_command_guard.py`
