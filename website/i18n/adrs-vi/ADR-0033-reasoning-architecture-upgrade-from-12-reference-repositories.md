<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
-->

# ADR-0033: Nâng cấp kiến trúc suy luận từ 12 kho mã tham chiếu

- **Trạng thái:** Đã phê duyệt (Chứng nhận DoD)
- **Ngày:** 2026-11-28
- **Kế hoạch nguồn:** `integrate-12-reasoning-repositories-upgrades-int.md`
- **Người quyết định:** Đội ngũ kỹ thuật & Lõi AI Agent tự chủ Synapse Hub

---

## Bối cảnh và bài toán

### Tệp mục tiêu và điểm neo cấu trúc

| Hành động | Đường dẫn tệp & điểm neo cấu trúc | Phạm vi & trách nhiệm |
|---|---|---|
| `[CREATE]` | `tools/core/task_graph_memory.py` (`TaskGraphMemory`) | Bộ nhớ tác vụ dạng đồ thị phụ thuộc trên SQLite/JSONL (`blocks`, `discovered_from`, `waits_for`, `related`), phát hiện chu trình, biên `is_blocked`/`ready` bắc cầu, thuê khóa theo TTL, kiểm soát lạc quan `row_version`, điểm độ phức tạp, lưu trữ snapshot |
| `[MODIFY]` | `tools/core/project_state.py` (AST: `export_stateless_working_block`) | Đồng bộ tùy chọn tương thích ngược và chèn dữ liệu biên ready/blocked từ `TaskGraphMemory` |
| `[CREATE]` | `tests/test_task_graph_memory.py` | Bộ kiểm chứng 4 kịch bản (Tích cực, Tiêu cực chu trình/xung đột lease, Biên chuỗi sâu/rỗng, CLI `--json`) |
| `[CREATE]` | `tools/reasoning/sequential_thinking_engine.py` (`SequentialThinkingSession`) | Điều chỉnh/phân nhánh suy luận tuần tự có trạng thái, bộ tỉa ứng viên ToT beam-search, máy trạng thái debug cổng cứng Ulysses Protocol, máy trạng thái vòng lặp OODA |
| `[CREATE]` | `tests/test_sequential_thinking_engine.py` | Bộ kiểm chứng 4 kịch bản cho Sequential Thinking, ToT Beam, Ulysses và OODA |
| `[CREATE]` | `tools/catalogs/elicitation_methods.json` | 30 phương pháp phản biện QA và kiến trúc chọn lọc theo 6 hướng (`wrong`, `missing`, `premise`, `future`, `other-side`, `simplify`) |
| `[CREATE]` | `tools/reasoning/structured_reasoning_engine.py` (`StructuredReasoningEngine`) | Lớp bảo vệ chống hùa theo (anti-sycophancy) `challenge_claim`, cổng độ tin cậy đơn điệu 7 mức cho debug, khung tranh biện phân vai lập trường, bộ chọn kỹ thuật gợi mở `--spread` theo nguyên tắc mở dần |
| `[CREATE]` | `tests/test_structured_reasoning_engine.py` | Bộ kiểm chứng 4 kịch bản cho Challenge, Cổng độ tin cậy, Tranh biện theo lập trường và Bộ chọn gợi mở |
| `[CREATE]` | `tools/orchestration/llm_council_engine.py` (`LLMCouncilEngine`) | Hội đồng LLM ẩn danh kép 3 chặng (`stage1_collect`, `stage2_anonymized_peer_rank`, `stage3_chairman_synthesize`), kiểm tra đồng thuận MARS N-pass, tổng hợp ý tưởng theo quan sát PlanSearch |
| `[CREATE]` | `tests/test_llm_council_engine.py` | Bộ kiểm chứng 4 kịch bản (fixture tất định offline, xử lý hòa điểm, khôi phục khi bảng xếp hạng lỗi định dạng, CLI `--json`) |
| `[MODIFY]` | `tools/design/super_plan_engine.py` (AST: `run_super_plan_pipeline`) | Bổ sung `assess_idea_gate` (`go/needs-clarification/kill`), `converge_plan_delta`, chuẩn hóa slug an toàn trước symlink, chấm điểm độ phức tạp cột mốc (thang 1 đến 10) và bước kiểm tra `reflect` trước khi tách nhỏ |
| `[MODIFY]` | `tools/design/plan_harvester.py` (AST: `harvest_plan`) | Bổ sung hook snapshot `archive_completed_plan_memory` lưu bền vững kết quả các cột mốc đã hoàn tất vào `TaskGraphMemory` trước khi dọn tệp kế hoạch |
| `[CREATE]` | `tests/test_super_plan_reasoning_upgrades.py` | Bộ kiểm chứng 4 kịch bản cho cổng Go/Kill, phần chênh lệch Converge, chặn thoát đường dẫn qua symlink, chấm điểm độ phức tạp và lưu trữ bộ nhớ |
| `[MODIFY]` | `tools/lint/mipro_assertion_tuner.py` (AST: `MiproAssertionTuner`) | Bổ sung `GEPAReflectiveOptimizer` (`ScoreWithFeedback` + biên Pareto + vòng phản hồi quy trách nhiệm `Refine`) |
| `[MODIFY]` | `tools/mcp/mcp_server.py` (AST: `handle_tool_call`) | Công bố 6 công cụ suy luận và đồ thị MCP gốc (`sequential_think`, `challenge_assumption`, `elicitation_pick`, `task_graph_ready`, `memory_graph_query`, `assess_idea_gate`) |
| `[CREATE]` | `tests/test_gepa_and_mcp_reasoning.py` | Bộ kiểm chứng 4 kịch bản cho tiến hóa Pareto GEPA và vòng khép kín JSON-RPC stdio của MCP |
| `[MODIFY]` | `tools/tools_schema.json` | Đồng bộ lược đồ cờ CLI (`--criteria`, `--slug`, `--unshaped`) qua `cli_schema_sentinel.py --sync` |

### Phạm vi ảnh hưởng và phụ thuộc hạ nguồn

- **Caller trực tiếp:** `benchmarks/qa_eval/ablation_10_benchmark.py`, `scripts/package_dist.py`, `tests/test_architectural_hardening.py`, `tests/test_audit_remediation_e2e.py`, `tests/test_auto_heal_pipeline.py`, `tests/test_bilingual_cognitive_parity.py` (+47 tệp khác) (tổng `fan_in`: 72; `transitive_fan_in`: 97).
- **Bộ test hạ nguồn:** 6 bộ kiểm thử hồi quy mới chuyên biệt (`tests/test_task_graph_memory.py`, `tests/test_sequential_thinking_engine.py`, `tests/test_structured_reasoning_engine.py`, `tests/test_llm_council_engine.py`, `tests/test_super_plan_reasoning_upgrades.py`, `tests/test_gepa_and_mcp_reasoning.py`) cùng các bộ sẵn có `tests/test_super_plan_engine.py`, `tests/test_mcp_server.py`, `tests/test_project_state.py`.
- **Rủi ro hồi quy:** Cao (`fan_in=72`) — được kiểm soát chặt bằng cách chỉ bổ sung chữ ký API mang tính mở rộng với tham số mặc định trên toàn bộ 5 mô-đun hiện hữu có chỉnh sửa.

---

---

## Động lực quyết định và nguyên tắc bất biến

- Nguyên lý bám sát thực tế: "Đọc trước – Lập kế hoạch sau" (`AGENTS.md` §5).
- Nguyên tắc không chấp nhận pass ảo & Ma trận kiểm chứng tất định.
- Đồ thị thực thi DAG có cầu dao ngắt mạch theo cột mốc và bàn giao ngữ cảnh sạch.

---

## Phương án xem xét và quyết định kiến trúc

```mermaid
flowchart LR
    M1["M1: TaskGraphMemory\n(beads + shrimp)"] --> M2["M2: SequentialThinking\n+ ToT + Ulysses + OODA"]
    M2 --> M3["M3: Challenge + Confidence\n+ 6-Dir Elicitation (pal + BMAD)"]
    M3 --> M4["M4: Double-Blind LLM Council\n+ MARS + PlanSearch"]
    M1 --> M5["M5: Spec-Kit Go/Kill + Converge\n+ Complexity + Memory Harvest"]
    M4 --> M5
    M2 --> M6["M6: GEPA Pareto Optimizer\n+ 6 MCP Reasoning Tools"]
    M3 --> M6
    M5 --> M6
```

```python
from dataclasses import dataclass, field
from typing import Dict, List, Literal, Optional, Sequence, Tuple

EdgeType = Literal["blocks", "discovered_from", "waits_for", "related"]
TaskLifecycleStatus = Literal["open", "in_progress", "done", "blocked", "cancelled"]
ConfidenceLevel = Literal[
    "exploring", "low", "medium", "high", "very_high", "almost_certain", "certain"
]
IdeaVerdict = Literal["go", "needs-clarification", "kill"]
CriterionRating = Literal["strong", "adequate", "weak", "unknown"]
ElicitationDirection = Literal[
    "wrong", "missing", "premise", "future", "other-side", "simplify"
]
StanceType = Literal["for", "against", "neutral"]


@dataclass(frozen=True)
class TaskNodeDTO:
    task_id: str
    title: str
    status: TaskLifecycleStatus
    complexity_score: int  # 1..10
    row_version: int
    is_blocked: bool = False
    blocking_ids: Tuple[str, ...] = ()
    lease_owner: Optional[str] = None
    lease_expires_at: Optional[float] = None
    verification_criteria: Tuple[str, ...] = ()


@dataclass(frozen=True)
class ThoughtStepDTO:
    thought_number: int
    total_thoughts: int
    content: str
    next_thought_needed: bool
    is_revision: bool = False
    revises_thought: Optional[int] = None
    branch_from_thought: Optional[int] = None
    branch_id: Optional[str] = None
    beam_score: Optional[float] = None


@dataclass(frozen=True)
class UlyssesGateResultDTO:
    session_id: str
    phase: Literal["plan", "execute", "verify", "escalate", "complete"]
    iteration: int
    max_iterations: int
    elapsed_sec: float
    time_budget_sec: float
    must_escalate: bool
    reason: str


@dataclass(frozen=True)
class ChallengeReportDTO:
    original_claim: str
    sycophancy_risk_detected: bool
    counter_hypotheses: Tuple[str, ...]
    missing_evidence_prompts: Tuple[str, ...]
    recommended_stance: StanceType


@dataclass(frozen=True)
class ConfidenceTransitionDTO:
    previous_level: ConfidenceLevel
    requested_level: ConfidenceLevel
    effective_level: ConfidenceLevel
    accepted: bool
    rejection_reason: str
    evidence_count: int


@dataclass(frozen=True)
class CouncilCandidateDTO:
    model_id: str
    provider_family: str
    response_text: str


@dataclass(frozen=True)
class CouncilVerdictDTO:
    query: str
    label_to_model: Dict[str, str]
    aggregate_rankings: Tuple[Tuple[str, float], ...]
    winner_model: str
    consensus_passes: int
    chairman_synthesis: str
    offline_mode: bool


@dataclass(frozen=True)
class IdeaAssessmentDTO:
    slug: str
    criteria: Dict[str, CriterionRating]
    verdict: IdeaVerdict
    downgraded_from_go: bool
    decisive_reason: str
    required_clarifications: Tuple[str, ...] = ()


@dataclass(frozen=True)
class ScoreWithFeedbackDTO:
    candidate_id: str
    score: float
    latency_penalty: float
    trajectory_feedback: str
    blamed_module: Optional[str] = None
    actionable_advice: str = ""
```

---

## 3. Đồ thị thực thi nguyên tử (Chế độ `/solo` tuần tự — tối đa 3 tệp / cột mốc)

### Cột mốc 1: Bộ nhớ đồ thị phụ thuộc tác vụ bền vững (`beads` + `mcp-shrimp`)
- **Node ID:** `M1` | **depends_on:** `[]`
- **Tầng tính toán:** `[Model: Pro | Thinking: High | Temp: 0.1]`
- **Tệp chỉnh sửa (Tối đa 3):** `tools/core/task_graph_memory.py`, `tools/core/project_state.py`, `tests/test_task_graph_memory.py`
- **Write Set:** `['tools/core/task_graph_memory.py', 'tools/core/project_state.py', 'tests/test_task_graph_memory.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[]`
  - **produces:** `[{"contract": "TaskGraphMemoryContract", "fields": {"task_id": "str", "is_blocked": "bool", "row_version": "int", "complexity_score": "int"}}]`
  - **invariants:** `["acyclic_blocking_edges", "optimistic_row_version_cas", "sqlite_wal_plus_file_lock", "zero_external_daemons"]`
- **Mục tiêu:** Triển khai `TaskGraphMemory` dùng SQLite + JSONL chuẩn Python với các cạnh có kiểu (`blocks`, `discovered_from`, `waits_for`, `related`), từ chối chu trình (`ValueError`), truy vấn bắc cầu `is_blocked` và biên `ready()`, cơ chế thuê khóa tác vụ theo TTL (`claim_task` / `heartbeat` / `reclaim_expired`), kiểm soát CAS lạc quan theo `row_version` và xuất snapshot; nối dữ liệu biên chỉ đọc sang `project_state.py::export_stateless_working_block`.
- **Cầu dao ngắt mạch:** Số lần sửa tối đa: 2 | Bảo vệ phạm vi: Dừng nếu chạm tệp ngoài phạm vi | Hoàn tác: `git checkout -- tools/core/project_state.py`
- **Hook hoàn tác:** `git checkout -- tools/core/project_state.py`
- **Cổng đạt:** `python3 -m pytest tests/test_task_graph_memory.py -q`

### Cột mốc 2: Suy luận tuần tự, bộ tỉa ToT Beam và máy trạng thái Ulysses/OODA (`mcp/servers` + `clearthought` + `ToT`)
- **Node ID:** `M2` | **depends_on:** `[M1]`
- **Tầng tính toán:** `[Model: Pro | Thinking: High | Temp: 0.1]`
- **Tệp chỉnh sửa (Tối đa 3):** `tools/reasoning/sequential_thinking_engine.py`, `tests/test_sequential_thinking_engine.py`
- **Write Set:** `['tools/reasoning/sequential_thinking_engine.py', 'tests/test_sequential_thinking_engine.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract": "TaskGraphMemoryContract"}]`
  - **produces:** `[{"contract": "SequentialThinkingContract", "fields": {"thought_number": "int", "must_escalate": "bool", "beam_candidates": "int"}}]`
  - **invariants:** `["bounded_thought_size", "ulysses_max_iterations_aligned_with_circuit_breaker", "ooda_min_evidence_gate"]`
- **Mục tiêu:** Triển khai bằng thư viện chuẩn Python lớp `SequentialThinkingSession` (hỗ trợ chỉnh sửa suy nghĩ, rẽ nhánh theo `branch_id`, đặt lại giai đoạn và tỉa nhánh ToT `beam_prune_branches` theo chu trình `propose -> score/vote -> top-k`), `UlyssesProtocolSession` (giới hạn cứng số vòng lặp và thời gian, tự động leo thang khớp với Nguyên tắc bất biến 13) và `OODALoopSession` (Observe-Orient-Decide-Act có cổng `min_evidence >= 2` và giữ giả thuyết xuyên suốt vòng lặp).
- **Cầu dao ngắt mạch:** Số lần sửa tối đa: 2 | Bảo vệ phạm vi: Dừng nếu chạm tệp ngoài phạm vi | Hoàn tác: `git checkout -- tools/reasoning/sequential_thinking_engine.py tests/test_sequential_thinking_engine.py`
- **Hook hoàn tác:** `git checkout -- tools/reasoning/sequential_thinking_engine.py tests/test_sequential_thinking_engine.py`
- **Cổng đạt:** `python3 -m pytest tests/test_sequential_thinking_engine.py -q`

### Cột mốc 3: Phản biện chống hùa theo, gợi mở 6 hướng và cổng độ tin cậy (`pal-mcp-server` + `BMAD-METHOD`)
- **Node ID:** `M3` | **depends_on:** `[M2]`
- **Tầng tính toán:** `[Model: Pro | Thinking: High | Temp: 0.1]`
- **Tệp chỉnh sửa (Tối đa 3):** `tools/catalogs/elicitation_methods.json`, `tools/reasoning/structured_reasoning_engine.py`, `tests/test_structured_reasoning_engine.py`
- **Write Set:** `['tools/catalogs/elicitation_methods.json', 'tools/reasoning/structured_reasoning_engine.py', 'tests/test_structured_reasoning_engine.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract": "SequentialThinkingContract"}]`
  - **produces:** `[{"contract": "StructuredReasoningContract", "fields": {"sycophancy_risk_detected": "bool", "effective_level": "str", "methods_sampled": "int"}}]`
  - **invariants:** `["never_grant_certain_without_verified_evidence", "progressive_disclosure_refuses_unfiltered_dump", "anti_sycophancy_counter_hypothesis_required"]`
- **Mục tiêu:** Tạo `tools/catalogs/elicitation_methods.json` (30 phương pháp chọn lọc theo 6 hướng đẩy tư duy: `wrong`, `missing`, `premise`, `future`, `other-side`, `simplify`) và `StructuredReasoningEngine` thực hiện: (a) `challenge_claim()` chống hùa theo giúp phát hiện cách diễn đạt thiên vị đồng tình và sinh phản giả thuyết có cấu trúc, (b) bộ theo dõi độ tin cậy debug đơn điệu 7 mức (`exploring -> ... -> certain`, chặn gán sớm mức `certain` khi `evidence_count < 2` hoặc còn ẩn số chưa giải quyết), (c) bộ tạo prompt tranh biện phân vai lập trường (`for`/`against`/`neutral`), và (d) bộ chọn kỹ thuật gợi mở `--spread` theo cơ chế mở dần (từ chối đổ toàn bộ danh mục chưa lọc trừ khi truyền tường minh `--all`).
- **Cầu dao ngắt mạch:** Số lần sửa tối đa: 2 | Bảo vệ phạm vi: Dừng nếu chạm tệp ngoài phạm vi | Hoàn tác: `git checkout -- tools/catalogs/elicitation_methods.json tools/reasoning/structured_reasoning_engine.py tests/test_structured_reasoning_engine.py`
- **Hook hoàn tác:** `git checkout -- tools/catalogs/elicitation_methods.json tools/reasoning/structured_reasoning_engine.py tests/test_structured_reasoning_engine.py`
- **Cổng đạt:** `python3 -m pytest tests/test_structured_reasoning_engine.py -q`

### Cột mốc 4: Hội đồng LLM ẩn danh kép và PlanSearch ưu tiên quan sát (`karpathy/llm-council` + `optillm`)
- **Node ID:** `M4` | **depends_on:** `[M3]`
- **Tầng tính toán:** `[Model: Pro | Thinking: High | Temp: 0.1]`
- **Tệp chỉnh sửa (Tối đa 3):** `tools/orchestration/llm_council_engine.py`, `tests/test_llm_council_engine.py`
- **Write Set:** `['tools/orchestration/llm_council_engine.py', 'tests/test_llm_council_engine.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract": "StructuredReasoningContract"}]`
  - **produces:** `[{"contract": "CouncilVerdictContract", "fields": {"winner_model": "str", "consensus_passes": "int", "offline_mode": "bool"}}]`
  - **invariants:** `["anonymized_peer_labels_before_ranking", "offline_deterministic_default", "mars_min_verification_passes_enforced"]`
- **Mục tiêu:** Triển khai `LLMCouncilEngine` chồng trực tiếp lên ADR-0030 (`multi_model_gateway.py` / `ide_cli_bridge.py`, mặc định chạy offline qua `--candidates-file`): Chặng 1 thu thập phương án từ nhiều họ mô hình, Chặng 2 phản biện chéo ẩn danh dưới nhãn `Response A/B/C` kèm bộ phân tích cú pháp chặt `FINAL RANKING:` có quy tắc phân xử hòa điểm tất định và kiểm tra đồng thuận xác minh MARS N-pass, Chặng 3 tổng hợp bởi Chủ tọa (Chairman), cùng hàm trợ giúp ghép cặp quan sát `PlanSearch`.
- **Cầu dao ngắt mạch:** Số lần sửa tối đa: 2 | Bảo vệ phạm vi: Dừng nếu chạm tệp ngoài phạm vi | Hoàn tác: `git checkout -- tools/orchestration/llm_council_engine.py tests/test_llm_council_engine.py`
- **Hook hoàn tác:** `git checkout -- tools/orchestration/llm_council_engine.py tests/test_llm_council_engine.py`
- **Cổng đạt:** `python3 -m pytest tests/test_llm_council_engine.py -q`

### Cột mốc 5: Cổng Go/Kill kiểu Spec-Kit, bộ đối soát Converge, rào độ phức tạp và thu hoạch bộ nhớ (`spec-kit` + `task-master` + `shrimp`)
- **Node ID:** `M5` | **depends_on:** `[M1, M4]`
- **Tầng tính toán:** `[Model: Pro | Thinking: High | Temp: 0.1]`
- **Tệp chỉnh sửa (Tối đa 3):** `tools/design/super_plan_engine.py`, `tools/design/plan_harvester.py`, `tests/test_super_plan_reasoning_upgrades.py`
- **Write Set:** `['tools/design/super_plan_engine.py', 'tools/design/plan_harvester.py', 'tests/test_super_plan_reasoning_upgrades.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract": "TaskGraphMemoryContract"}, {"contract": "CouncilVerdictContract"}]`
  - **produces:** `[{"contract": "SpecGateConvergeContract", "fields": {"verdict": "str", "downgraded_from_go": "bool", "delta_milestones": "int"}}]`
  - **invariants:** `["downgrade_go_when_evidence_weak_or_unknown", "reject_symlink_escape_slugs", "preserve_legacy_super_plan_cli_contracts"]`
- **Mục tiêu:** Bổ sung vào `super_plan_engine.py`: (a) lệnh con `assess-idea` thực thi phán quyết 6 tiêu chí `go / needs-clarification / kill` (tự động hạ `go` xuống `needs-clarification` nếu `evidence_strength` là `weak`/`unknown`), (b) lệnh con `converge` đối chiếu write-set của kế hoạch với tệp/symbol thực tế trong workspace để chỉ xuất các cột mốc delta chưa xây dựng, (c) chuẩn hóa đường dẫn slug an toàn trước symlink nhằm chặn vượt thư mục, và (d) chấm điểm độ phức tạp từng cột mốc (thang 1 đến 10) gắn cờ `expand_recommended` khi `score >= 7` kèm bước `reflect` trước khi tách nhỏ. Bổ sung `archive_completed_plan_memory` trong `plan_harvester.py` để lưu bền vững tóm tắt kiểm chứng các cột mốc hoàn thành vào `TaskGraphMemory` trước khi xóa tệp kế hoạch tạm.
- **Cầu dao ngắt mạch:** Số lần sửa tối đa: 2 | Bảo vệ phạm vi: Dừng nếu chạm tệp ngoài phạm vi | Hoàn tác: `git checkout -- tools/design/super_plan_engine.py tools/design/plan_harvester.py`
- **Hook hoàn tác:** `git checkout -- tools/design/super_plan_engine.py tools/design/plan_harvester.py`
- **Cổng đạt:** `python3 -m pytest tests/test_super_plan_reasoning_upgrades.py tests/test_super_plan_10_blueprint.py -q`

### Cột mốc 6: Bộ tối ưu Pareto phản chiếu GEPA và bề mặt suy luận MCP gốc (`dspy` + `mcp/servers`)
- **Node ID:** `M6` | **depends_on:** `[M2, M3, M5]`
- **Tầng tính toán:** `[Model: Pro | Thinking: High | Temp: 0.1]`
- **Tệp chỉnh sửa (Tối đa 3):** `tools/lint/mipro_assertion_tuner.py`, `tools/mcp/mcp_server.py`, `tests/test_gepa_and_mcp_reasoning.py`
- **Write Set:** `['tools/lint/mipro_assertion_tuner.py', 'tools/mcp/mcp_server.py', 'tests/test_gepa_and_mcp_reasoning.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract": "SequentialThinkingContract"}, {"contract": "StructuredReasoningContract"}, {"contract": "SpecGateConvergeContract"}]`
  - **produces:** `[{"contract": "GepaMcpReasoningContract", "fields": {"pareto_count": "int", "mcp_tools_exposed": "int"}}]`
  - **invariants:** `["pareto_frontier_non_dominated", "mcp_path_sandbox_validated", "zero_breaking_changes_to_existing_24_mcp_tools"]`
- **Mục tiêu:** Bổ sung `GEPAReflectiveOptimizer` (`ScoreWithFeedbackDTO`, đột biến prompt phản chiếu theo quỹ đạo, chọn biên Pareto và phản hồi thử lại quy trách nhiệm `Refine`) bên trong `tools/lint/mipro_assertion_tuner.py`, đồng thời tích hợp 6 công cụ suy luận và đồ thị gốc vào `tools/mcp/mcp_server.py` (`sequential_think`, `challenge_assumption`, `elicitation_pick`, `task_graph_ready`, `memory_graph_query`, `assess_idea_gate`), giữ nguyên toàn bộ 24 công cụ MCP hiện hữu cùng lớp kiểm tra sandbox đường dẫn.
- **Cầu dao ngắt mạch:** Số lần sửa tối đa: 2 | Bảo vệ phạm vi: Dừng nếu chạm tệp ngoài phạm vi | Hoàn tác: `git checkout -- tools/lint/mipro_assertion_tuner.py tools/mcp/mcp_server.py`
- **Hook hoàn tác:** `git checkout -- tools/lint/mipro_assertion_tuner.py tools/mcp/mcp_server.py`
- **Cổng đạt:** `python3 -m pytest tests/test_gepa_and_mcp_reasoning.py tests/test_mcp_unified_server.py -q`

### Cột mốc 7: Đồng bộ lược đồ công cụ CLI (`tools/tools_schema.json`)
- **Node ID:** `M7` | **depends_on:** `[M5, M6]`
- **Tầng tính toán:** `[Model: Flash | Thinking: Off | Temp: 0.1]`
- **Tệp chỉnh sửa (Tối đa 3):** `tools/tools_schema.json`
- **Write Set:** `['tools/tools_schema.json']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract": "SpecGateConvergeContract"}, {"contract": "GepaMcpReasoningContract"}]`
  - **produces:** `[{"contract": "CliSchemaSyncContract", "fields": {"drift_count": "int"}}]`
  - **invariants:** `["zero_cli_schema_drift"]`
- **Mục tiêu:** Đồng bộ `tools/tools_schema.json` qua `tools/lint/cli_schema_sentinel.py --sync` để Cổng 4 đạt với `drift_count == 0`.
- **Cầu dao ngắt mạch:** Số lần sửa tối đa: 2 | Bảo vệ phạm vi: Dừng nếu chạm tệp ngoài phạm vi | Hoàn tác: `git checkout -- tools/tools_schema.json`
- **Hook hoàn tác:** `git checkout -- tools/tools_schema.json`
- **Cổng đạt:** `python3 tools/lint/cli_schema_sentinel.py --check --json`

---

## 4. Ma trận kiểm chứng ("Định nghĩa đề thi ngay trong kế hoạch")

| ID | Kịch bản kiểm thử | Đầu vào / Tiền điều kiện | Kết quả kỳ vọng / Khẳng định | Lệnh kiểm chứng |
|---|---|---|---|---|
| **TC-01** | Tích cực (TaskGraph `ready` & chặn bắc cầu) | `A blocks B blocks C`; đóng `A` | `B` chuyển sang `ready` (`is_blocked=False`), `C` vẫn bị chặn cho đến khi `B` đóng | `python3 -m pytest tests/test_task_graph_memory.py -k "test_task_graph_transitive_ready"` |
| **TC-02** | Tiêu cực (Từ chối chu trình & xung đột CAS lạc quan) | Thử thêm cạnh `C blocks A` và cập nhật với `row_version` cũ | Ném ngoại lệ kiểm soát `ValueError` / `StaleRevisionError` mà không hỏng DB | `python3 -m pytest tests/test_task_graph_memory.py -k "test_task_graph_cycle_and_cas_conflict"` |
| **TC-03** | Biên (Leo thang cứng Ulysses & bằng chứng tối thiểu OODA) | `iteration == max_iterations` và `evidence=[]` | `UlyssesGateResultDTO.must_escalate == True`; OODA từ chối chuyển bước khi `len(evidence) < 2` | `python3 -m pytest tests/test_sequential_thinking_engine.py -k "test_ulysses_and_ooda_boundaries"` |
| **TC-04** | Tích cực + Tiêu cực (Cổng độ tin cậy & chống hùa theo) | Yêu cầu `certain` với `evidence_count=0`; nhận định `"You're absolutely right"` | `ConfidenceTransitionDTO.accepted == False`, hạ mức an toàn; `sycophancy_risk_detected == True` | `python3 -m pytest tests/test_structured_reasoning_engine.py -k "test_confidence_gate_and_challenge"` |
| **TC-05** | Tích cực + Tiêu cực (Hội đồng ẩn danh kép & xếp hạng lỗi định dạng) | 3 ứng viên offline + 1 phiếu chấm sai định dạng | Ánh xạ ẩn danh `label_to_model` hợp lệ, chọn người thắng tất định, bỏ qua sạch phiếu lỗi | `python3 -m pytest tests/test_llm_council_engine.py -k "test_double_blind_council_ranking"` |
| **TC-06** | Biên + Bảo mật (Spec-Kit Go/Kill & chặn symlink) | `evidence_strength="unknown"` + slug symlink `../escape` | Hạ phán quyết xuống `needs-clarification`; từ chối slug symlink bằng `ValueError` | `python3 -m pytest tests/test_super_plan_reasoning_upgrades.py -k "test_assess_idea_and_symlink_guard"` |
| **TC-07** | Tích cực + Hợp đồng CLI (GEPA Pareto & công cụ suy luận MCP) | Ứng viên đa mục tiêu điểm/độ trễ + lời gọi MCP JSON-RPC cho 6 công cụ mới | Trả về biên Pareto không bị trội; cả 6 công cụ MCP trả payload JSON-RPC hợp lệ với `--json` exit 0 | `python3 -m pytest tests/test_gepa_and_mcp_reasoning.py -k "test_gepa_pareto_and_mcp_tools"` |

---

## 5. Tự phản biện 3 lỗ hổng và biện pháp giảm thiểu

1. **Lỗ hổng 1 (Đồng thời / Tranh chấp khóa đa tiến trình SQLite):**
   - *Rủi ro:* Các lời gọi `/solo` hoặc MCP chạy đồng thời ghi vào cơ sở dữ liệu SQLite của `TaskGraphMemory` có thể gây `sqlite3.OperationalError: database is locked` hoặc mất dữ liệu cập nhật.
   - *Biện pháp:* Bật `PRAGMA journal_mode=WAL` + `busy_timeout=5000` của SQLite, bọc mọi thao tác ghi trạng thái bằng `tools/core/file_lock.py` và thực thi compare-and-swap lạc quan theo `row_version` ở mọi lượt ghi trạng thái/claim.
2. **Lỗ hổng 2 (Thoát đường dẫn / Chèn artifact không tin cậy trong `assess-idea` và MCP):**
   - *Rủi ro:* Tên slug cố tình chế tạo (`../../etc/passwd`) hoặc symlink bên trong `.synapse/` có thể chuyển hướng ghi tệp kế hoạch/đánh giá ra ngoài thư mục gốc repo, hoặc văn bản không tin cậy trong phản hồi chéo có thể chèn chỉ thị prompt.
   - *Biện pháp:* Bắt buộc kiểm tra gói gọn theo `os.path.realpath` kết hợp từ chối tường minh symlink trước mọi thao tác đọc/ghi tệp (`_validate_safe_path` / `_resolve_safe_plan_path`), và xử lý toàn bộ payload ứng viên/đánh giá bên ngoài thuần túy như dữ liệu trơ.
3. **Lỗ hổng 3 (Phạm vi ảnh hưởng / Hồi quy caller hạ nguồn với `fan_in=72`):**
   - *Rủi ro:* Chỉnh sửa `project_state.py`, `super_plan_engine.py`, `plan_harvester.py`, `mipro_assertion_tuner.py` hoặc `mcp_server.py` có thể làm hỏng cờ CLI hiện hữu hoặc 72 caller trực tiếp.
   - *Biện pháp:* Chỉ dùng API mở rộng thêm với tham số bảo toàn giá trị mặc định, giữ nguyên tên và lược đồ của cả 24 công cụ MCP cũ, cô lập công việc trên git worktree riêng và kiểm soát từng cột mốc bằng bộ test hồi quy có mục tiêu cộng với `verify_all.py --mode hub --tier impact`.

---

## 6. Ma trận hoàn tác và chuyển đổi trạng thái (Bảo vệ không gián đoạn)

| Giai đoạn | Kịch bản kích hoạt | Giảm thiểu / Chế độ kép | Lệnh hoàn tác |
|---|---|---|---|
| **M1 Chuyển đổi đồ thị trạng thái** | Hỏng lược đồ SQLite hoặc lệch với `project_state.json` cũ | Đọc chế độ kép: `project_state.py` tự động rơi về `project_state.json` dạng phẳng cũ nếu chưa có `.synapse/task_graph.db` | `git checkout -- tools/core/project_state.py` |
| **M2–M4 Các bộ máy suy luận** | Điểm mutation `< 80%` hoặc trượt kịch bản biên | Các mô-đun mới độc lập hoàn toàn, chưa có caller cho đến bước nối M5/M6 | `git checkout -- tools/reasoning/sequential_thinking_engine.py tools/reasoning/structured_reasoning_engine.py tools/orchestration/llm_council_engine.py` |
| **M5–M6 Chuyển mạch mặt phẳng điều khiển & MCP** | Hồi quy ở `/super-plan`, `harvest-plan` hoặc 24 công cụ MCP cũ | Chỉ bổ sung lệnh con và handler mới; tắt qua cờ CLI hoặc hoàn tác các tệp đã sửa | `git checkout -- tools/design/super_plan_engine.py tools/design/plan_harvester.py tools/lint/mipro_assertion_tuner.py tools/mcp/mcp_server.py` |

---

## 7. Chuyển tiếp thực thi và thu hoạch kế hoạch

- **Chế độ thực thi:** Đơn agent tuần tự (`/solo`) — Một phiên, một mức mô hình/tư duy khuyến nghị; chạy lần lượt các cột mốc `M1 -> M2 -> M3 -> M4 -> M5 -> M6`. KHÔNG mở worker `swarm` hay subagent song song.
- **Mô hình & mức tư duy khuyến nghị:** `Gemini 4 Neon (High)` — DAG đa mô-đun rủi ro cao (`fan_in=72`, `transitive_fan_in=97`); mức tư duy High giúp tránh lệch lược đồ, lỗi đồng thời SQLite và hồi quy caller.
- **Cô lập bằng Worktree (Bắt buộc do có diff chưa commit đang chạy song song trên `main`):**
  ```
  agent-qa worktree create --agent-id integrate-12-reasoning-repositories-upgrades-int --plan .synapse/plans/integrate-12-reasoning-repositories-upgrades-int.md
  ```
- **Bàn giao ngữ cảnh sạch:**
  ```
  # Interactive single-agent handoff:
  # "Read .synapse/plans/integrate-12-reasoning-repositories-upgrades-int.md and execute sequentially via /solo (single-agent mode, no swarm workers)"
  # Mechanical closed-loop verification runner:
  agent-qa solo --from-plan .synapse/plans/integrate-12-reasoning-repositories-upgrades-int.md --json
  ```
- **Giao thức vá chính xác:** Chỉ chỉnh đúng khối mục tiêu khi nhận phản hồi kèm cập nhật Changelog; nghiêm cấm sinh lại toàn bộ tệp.
- **Hook thu hoạch kế hoạch:** Sau khi vượt qua toàn bộ 11 Cổng chất lượng DoD (`python3 tools/core/verify_all.py --mode hub --tier impact`) và đạt điểm mutation theo phạm vi diff `>= 80%`, chạy `agent-qa harvest-plan --file .synapse/plans/integrate-12-reasoning-repositories-upgrades-int.md` để xuất ADR vào `docs/adr/` và dọn bản nháp tạm trong `.synapse/plans/`.

---

## Tự phản biện lỗ hổng và chiến lược giảm thiểu

1. **Lỗ hổng 1 (Đồng thời / Tranh chấp khóa đa tiến trình SQLite):**
   - *Rủi ro:* Các lời gọi `/solo` hoặc MCP chạy đồng thời ghi vào cơ sở dữ liệu SQLite của `TaskGraphMemory` có thể gây `sqlite3.OperationalError: database is locked` hoặc mất dữ liệu cập nhật.
   - *Biện pháp:* Bật `PRAGMA journal_mode=WAL` + `busy_timeout=5000` của SQLite, bọc mọi thao tác ghi trạng thái bằng `tools/core/file_lock.py` và thực thi compare-and-swap lạc quan theo `row_version` ở mọi lượt ghi trạng thái/claim.
2. **Lỗ hổng 2 (Thoát đường dẫn / Chèn artifact không tin cậy trong `assess-idea` và MCP):**
   - *Rủi ro:* Tên slug cố tình chế tạo (`../../etc/passwd`) hoặc symlink bên trong `.synapse/` có thể chuyển hướng ghi tệp kế hoạch/đánh giá ra ngoài thư mục gốc repo, hoặc văn bản không tin cậy trong phản hồi chéo có thể chèn chỉ thị prompt.
   - *Biện pháp:* Bắt buộc kiểm tra gói gọn theo `os.path.realpath` kết hợp từ chối tường minh symlink trước mọi thao tác đọc/ghi tệp (`_validate_safe_path` / `_resolve_safe_plan_path`), và xử lý toàn bộ payload ứng viên/đánh giá bên ngoài thuần túy như dữ liệu trơ.
3. **Lỗ hổng 3 (Phạm vi ảnh hưởng / Hồi quy caller hạ nguồn với `fan_in=72`):**
   - *Rủi ro:* Chỉnh sửa `project_state.py`, `super_plan_engine.py`, `plan_harvester.py`, `mipro_assertion_tuner.py` hoặc `mcp_server.py` có thể làm hỏng cờ CLI hiện hữu hoặc 72 caller trực tiếp.
   - *Biện pháp:* Chỉ dùng API mở rộng thêm với tham số bảo toàn giá trị mặc định, giữ nguyên tên và lược đồ của cả 24 công cụ MCP cũ, cô lập công việc trên git worktree riêng và kiểm soát từng cột mốc bằng bộ test hồi quy có mục tiêu cộng với `verify_all.py --mode hub --tier impact`.

---

## 6. Ma trận hoàn tác và chuyển đổi trạng thái (Bảo vệ không gián đoạn)

| Giai đoạn | Kịch bản kích hoạt | Giảm thiểu / Chế độ kép | Lệnh hoàn tác |
|---|---|---|---|
| **M1 Chuyển đổi đồ thị trạng thái** | Hỏng lược đồ SQLite hoặc lệch với `project_state.json` cũ | Đọc chế độ kép: `project_state.py` tự động rơi về `project_state.json` dạng phẳng cũ nếu chưa có `.synapse/task_graph.db` | `git checkout -- tools/core/project_state.py` |
| **M2–M4 Các bộ máy suy luận** | Điểm mutation `< 80%` hoặc trượt kịch bản biên | Các mô-đun mới độc lập hoàn toàn, chưa có caller cho đến bước nối M5/M6 | `git checkout -- tools/reasoning/sequential_thinking_engine.py tools/reasoning/structured_reasoning_engine.py tools/orchestration/llm_council_engine.py` |
| **M5–M6 Chuyển mạch mặt phẳng điều khiển & MCP** | Hồi quy ở `/super-plan`, `harvest-plan` hoặc 24 công cụ MCP cũ | Chỉ bổ sung lệnh con và handler mới; tắt qua cờ CLI hoặc hoàn tác các tệp đã sửa | `git checkout -- tools/design/super_plan_engine.py tools/design/plan_harvester.py tools/lint/mipro_assertion_tuner.py tools/mcp/mcp_server.py` |

---

## 7. Chuyển tiếp thực thi và thu hoạch kế hoạch

- **Chế độ thực thi:** Đơn agent tuần tự (`/solo`) — Một phiên, một mức mô hình/tư duy khuyến nghị; chạy lần lượt các cột mốc `M1 -> M2 -> M3 -> M4 -> M5 -> M6`. KHÔNG mở worker `swarm` hay subagent song song.
- **Mô hình & mức tư duy khuyến nghị:** `Gemini 4 Neon (High)` — DAG đa mô-đun rủi ro cao (`fan_in=72`, `transitive_fan_in=97`); mức tư duy High giúp tránh lệch lược đồ, lỗi đồng thời SQLite và hồi quy caller.
- **Cô lập bằng Worktree (Bắt buộc do có diff chưa commit đang chạy song song trên `main`):**
  ```
  agent-qa worktree create --agent-id integrate-12-reasoning-repositories-upgrades-int --plan .synapse/plans/integrate-12-reasoning-repositories-upgrades-int.md
  ```
- **Bàn giao ngữ cảnh sạch:**
  ```
  # Interactive single-agent handoff:
  # "Read .synapse/plans/integrate-12-reasoning-repositories-upgrades-int.md and execute sequentially via /solo (single-agent mode, no swarm workers)"
  # Mechanical closed-loop verification runner:
  agent-qa solo --from-plan .synapse/plans/integrate-12-reasoning-repositories-upgrades-int.md --json
  ```
- **Giao thức vá chính xác:** Chỉ chỉnh đúng khối mục tiêu khi nhận phản hồi kèm cập nhật Changelog; nghiêm cấm sinh lại toàn bộ tệp.
- **Hook thu hoạch kế hoạch:** Sau khi vượt qua toàn bộ 11 Cổng chất lượng DoD (`python3 tools/core/verify_all.py --mode hub --tier impact`) và đạt điểm mutation theo phạm vi diff `>= 80%`, chạy `agent-qa harvest-plan --file .synapse/plans/integrate-12-reasoning-repositories-upgrades-int.md` để xuất ADR vào `docs/adr/` và dọn bản nháp tạm trong `.synapse/plans/`.

---

## Hệ quả và cam kết đảm bảo

- **Tích cực:** Khóa chặt hợp đồng giao diện, không tạo hồi quy theo bán kính ảnh hưởng, thực thi có tính lũy đẳng (idempotent).
- **Hạn chế / Ràng buộc:** Tuân thủ nghiêm ngân sách cột mốc nguyên tử (`<= 3` tệp) và các hợp đồng kiểu dữ liệu.

---

## Hiệu chuẩn kế hoạch và phân tích độ lệch

- **Điểm chính xác tệp kế hoạch:** 100.0%
- **Tỷ lệ lệch tệp kế hoạch:** 0.0
- **Điểm chính xác hợp đồng ngữ nghĩa:** 100.0%
- **Tỷ lệ lệch hợp đồng ngữ nghĩa:** 0.0
- **Điểm chính xác tổng hợp kế hoạch:** 100.0%
- **Tệp ngoài kế hoạch (0):** Không có (100% chính xác theo kế hoạch)
