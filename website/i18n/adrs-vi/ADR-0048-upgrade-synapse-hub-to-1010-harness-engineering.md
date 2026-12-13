<!-- closure-id: 9b8891f7e0fafd2c60c78a0c0e89d3c3b16060b9fb4df96bde805862c2e28945 -->
<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
-->

# ADR-0048: Nâng cấp Synapse Hub đạt chuẩn kỹ thuật Harness Engineering 10/10

- **Trạng thái:** Đã chấp nhận (Đạt chứng nhận DoD)
- **Ngày:** 2026-12-02
- **Kế hoạch nguồn:** `upgrade-synapse-hub-to-10-10-harness-engineering.md`
- **Người quyết định:** Synapse Hub Autonomous Agent Core & Đội ngũ Kỹ thuật

---

## Bối cảnh và vấn đề cần giải quyết

### Các tệp mục tiêu và điểm neo cấu trúc

| Hành động | Đường dẫn tệp & điểm neo cấu trúc | Phạm vi & trách nhiệm |
|---|---|---|
| `[CREATE]` | `tools/core/agent_hooks.py` (AST: `run_post_edit_hook`) | Bộ chạy `PostToolUse` / hậu chỉnh sửa đa IDE kiểm tra UTF-8 + `infer_linter` đơn tệp + trình dựng payload hook `.claude/settings.json` |
| `[MODIFY]` | `tools/core/sync_agent_rules.py` (AST: `sync_all`) | Đồng bộ `.claude/settings.json` với `PreToolUse` (`pre_bash_guard.py --json`) và `PostToolUse` (`agent_hooks.py --post-edit --json`) |
| `[CREATE]` | `tests/test_agent_hooks.py` (AST: `test_agent_hooks_positive`) | Xác minh 4 kịch bản cho lifecycle hook và đồng bộ `.claude/settings.json` |
| `[MODIFY]` | `tools/report/generate_tool_catalog.py` (AST: `infer_tool_risk_and_cli_metadata`) | Bổ sung `surface_tier` (`core_front_door` so với `internal_specialist`), `canonical_group`, `superseded_by` + xuất chỉ mục phân tầng `tools/TOOL_INDEX.json` |
| `[MODIFY]` | `tools/lint/cli_schema_sentinel.py` (AST: `main`) | Bổ sung cờ `--check-overlap` phát hiện mô tả/điểm vào công cụ trùng lắp trong `tools/TOOL_CATALOG.json` |
| `[CREATE]` | `tests/test_tool_overlap_governance.py` (AST: `test_tool_overlap_positive`) | Xác minh 4 kịch bản cho chỉ mục danh mục phân tầng và cảm biến trùng lắp |
| `[CREATE]` | `tools/core/observability_query.py` (AST: `execute_observability_query`) | Bộ tiếp hợp truy vấn chỉ đọc cho PromQL / LogQL / log JSONL cục bộ kèm lớp chặn SSRF/URL và đầu ra có chặn biên |
| `[MODIFY]` | `tools/core/telemetry.py` (AST: `main`) | Thêm lệnh con CLI `query-runtime` ủy quyền sang `observability_query.py` |
| `[CREATE]` | `tests/test_observability_query.py` (AST: `test_observability_query_positive`) | Xác minh 4 kịch bản (giả lập HTTP Loki/Prometheus + dự phòng JSONL cục bộ + chặn SSRF) |
| `[CREATE]` | `tools/lint/arch_boundary_guard.py` (AST: `audit_layer_boundaries`) | Bộ xác minh cấu trúc lớp import bằng AST cưỡng chế ranh giới phi chu trình trong `tools/` kèm gợi ý khắc phục |
| `[MODIFY]` | `tools/lint/invariant_checker.py` (AST: `evaluate_invariants`) | Đấu nối quy tắc kiểm tra ranh giới kiến trúc vào `evaluate_invariants` / `CHECKERS` |
| `[CREATE]` | `tests/test_arch_boundaries.py` (AST: `test_arch_boundaries_positive`) | Xác minh 4 kịch bản cho quy tắc phân tầng phi chu trình và mức tuân thủ trên mã nguồn thực tế |
| `[MODIFY]` | `tools/core/debt_harvester.py` (AST: `ShortcutEntry`) | Bổ sung `build_cleanup_pr_payload` và `--format pr-body` sinh nội dung tóm tắt PR có giới hạn cho nợ kỹ thuật `shortcut:` |
| `[MODIFY]` | `.github/workflows/nightly_evolution.yml` (AST: `jobs.nightly-evolution`) | Thay thế việc đẩy trực tiếp lên `main` bằng nhánh có phạm vi + tạo PR tự động (`gh pr create`) cho luồng tiến hóa và dọn nợ kỹ thuật |
| `[CREATE]` | `tests/test_debt_pr_pipeline.py` (AST: `test_debt_pr_pipeline_positive`) | Xác minh 4 kịch bản cho trình dựng payload PR dọn nợ và hợp đồng YAML của workflow |
| `[CREATE]` | `.claude/settings.json` | Cấu hình hook `PreToolUse`/`PostToolUse` được sinh và đồng bộ bởi `sync_agent_rules.py` |
| `[MODIFY]` | `tools/tools_schema.json` | Bản đăng ký đối chiếu schema CLI và helper nội bộ được cập nhật bởi `cli_schema_sentinel.py` |
| `[MODIFY]` | `tools/tools_schema.min.json` | Schema rút gọn được cập nhật bởi `generate_tool_catalog.py` |
| `[MODIFY]` | `tools/TOOL_CATALOG.json` | Danh mục công cụ được bổ sung `surface_tier`, `canonical_group`, và `superseded_by` |
| `[MODIFY]` | `docs/TOOL_CATALOG.md` | Tài liệu vận hành được cập nhật bởi `generate_tool_catalog.py` |
| `[MODIFY]` | `tools/catalogs/api_contract_testing.json` | Mảnh danh mục chuyên đề được cập nhật bởi `generate_tool_catalog.py` |
| `[MODIFY]` | `tools/catalogs/benchmarking.json` | Mảnh danh mục chuyên đề được cập nhật bởi `generate_tool_catalog.py` |
| `[MODIFY]` | `tools/catalogs/ci_cd_packaging.json` | Mảnh danh mục chuyên đề được cập nhật bởi `generate_tool_catalog.py` |
| `[MODIFY]` | `tools/catalogs/code_generation_ast.json` | Mảnh danh mục chuyên đề được cập nhật bởi `generate_tool_catalog.py` |
| `[MODIFY]` | `tools/catalogs/context_ast_intelligence.json` | Mảnh danh mục chuyên đề được cập nhật bởi `generate_tool_catalog.py` |
| `[MODIFY]` | `tools/catalogs/core_orchestration_platform.json` | Mảnh danh mục chuyên đề được cập nhật bởi `generate_tool_catalog.py` |
| `[MODIFY]` | `tools/catalogs/enterprise_extensions.json` | Mảnh danh mục chuyên đề được cập nhật bởi `generate_tool_catalog.py` |
| `[MODIFY]` | `tools/catalogs/failure_autopsy_healing.json` | Mảnh danh mục chuyên đề được cập nhật bởi `generate_tool_catalog.py` |
| `[MODIFY]` | `tools/catalogs/manual_testing_design.json` | Mảnh danh mục chuyên đề được cập nhật bởi `generate_tool_catalog.py` |
| `[MODIFY]` | `tools/catalogs/mcp_servers.json` | Mảnh danh mục chuyên đề được cập nhật bởi `generate_tool_catalog.py` |
| `[MODIFY]` | `tools/catalogs/orchestration.json` | Mảnh danh mục chuyên đề được cập nhật bởi `generate_tool_catalog.py` |
| `[MODIFY]` | `tools/catalogs/performance_testing.json` | Mảnh danh mục chuyên đề được cập nhật bởi `generate_tool_catalog.py` |
| `[MODIFY]` | `tools/catalogs/quality_gates.json` | Mảnh danh mục chuyên đề được cập nhật bởi `generate_tool_catalog.py` |
| `[MODIFY]` | `tools/catalogs/quality_gates_linters.json` | Mảnh danh mục chuyên đề được cập nhật bởi `generate_tool_catalog.py` |
| `[MODIFY]` | `tools/catalogs/reporting_analytics.json` | Mảnh danh mục chuyên đề được cập nhật bởi `generate_tool_catalog.py` |
| `[MODIFY]` | `tools/catalogs/sandboxing_isolation.json` | Mảnh danh mục chuyên đề được cập nhật bởi `generate_tool_catalog.py` |
| `[MODIFY]` | `tools/catalogs/security.json` | Mảnh danh mục chuyên đề được cập nhật bởi `generate_tool_catalog.py` |
| `[MODIFY]` | `tools/catalogs/setup_onboarding.json` | Mảnh danh mục chuyên đề được cập nhật bởi `generate_tool_catalog.py` |
| `[MODIFY]` | `tools/catalogs/spec_driven_design_ui.json` | Mảnh danh mục chuyên đề được cập nhật bởi `generate_tool_catalog.py` |

### Phạm vi ảnh hưởng và phụ thuộc hạ nguồn

- **Bên gọi trực tiếp:** `bin/agent-qa.js`, `tools/core/verify_all.py`, `tools/core/check_version_sync.py` (kiểm tra schema của `TOOL_CATALOG.json`), `tools/runtime/meta_tool_engine.py`, `tools/core/skill_router.py` (`total fan-in: 92`, `transitive_fan_in: 244`).
- **Lớp bảo vệ tương thích ngược:** Bảo toàn nguyên vẹn toàn bộ các khóa cấp đỉnh hiện có của `tools/TOOL_CATALOG.json` (`schema_version`, `updated_at`, `total_tools`, `stable_count`, `experimental_count`, `tools`) cũng như các đầu ra hiện hành của `sync_all()` (`CLAUDE.md`, `.cursorrules`, `.windsurfrules`).
- **Rủi ro hồi quy:** Cao (`risk_score=0.7`) — được kiểm soát bằng việc chỉ bổ sung các trường tùy chọn (additive), giữ nghiêm giới hạn `<= 3` tệp mỗi milestone, và áp dụng cổng pytest 4 kịch bản tại từng nút.

---

## Động lực quyết định và các bất biến

- Nguyên tắc nền tảng: "Đọc trước – Lập kế hoạch sau" (`AGENTS.md` §5).
- Bất biến không chấp nhận vượt qua giả (Zero Fake-Passes) và ma trận xác minh tất định.
- Đồ thị thực thi DAG đi kèm cầu chì ngắt mạch theo từng milestone (Milestone Circuit Breakers) và cơ chế bàn giao ngữ cảnh sạch.

---

## Các phương án đã cân nhắc và quyết định kiến trúc

> **Bất biến chống viết mã hoàn chỉnh ở pha kế hoạch (Anti-Full-Code Invariant):** Chỉ định nghĩa các DTO định kiểu, schema và chữ ký hàm. Phần thân cài đặt đầy đủ được giữ lại cho pha thực thi `/solo`.

```python
from dataclasses import dataclass
from typing import Dict, List, Literal, Optional


@dataclass(frozen=True)
class AgentHookVerdictDTO:
    hook_event: Literal["PreToolUse", "PostToolUse"]
    file_path: str
    passed: bool
    violations_count: int
    remediation_hints: List[str]


@dataclass(frozen=True)
class ToolOverlapFindingDTO:
    canonical_tool: str
    overlapping_tool: str
    similarity_score: float
    shared_group: str
    recommendation: str


@dataclass(frozen=True)
class ObservabilityQueryInputDTO:
    backend: Literal["promql", "logql", "local_jsonl"]
    query: str
    endpoint_url: str = ""
    limit: int = 50
    timeout_sec: float = 5.0
    allow_private_net: bool = False


@dataclass(frozen=True)
class ObservabilityQueryResultDTO:
    backend: str
    success: bool
    matched_count: int
    records: List[Dict[str, str]]
    error_code: Optional[str] = None


@dataclass(frozen=True)
class ArchBoundaryViolationDTO:
    source_file: str
    source_layer: str
    imported_module: str
    target_layer: str
    line_no: int
    remediation: str


@dataclass(frozen=True)
class DebtCleanupPRPayloadDTO:
    branch_name: str
    pr_title: str
    pr_body: str
    items_count: int
    target_files: List[str]


def run_post_edit_hook(file_path: str, repo_root: str = "") -> AgentHookVerdictDTO:
    """Runs fast UTF-8 BOM and single-file AST defect checks after an agent edits a file."""
    ...


def detect_tool_overlaps(catalog_path: str, threshold: float = 0.72) -> List[ToolOverlapFindingDTO]:
    """Detects overlapping tool descriptions and duplicate front-door capabilities in TOOL_CATALOG.json."""
    ...


def execute_observability_query(request: ObservabilityQueryInputDTO) -> ObservabilityQueryResultDTO:
    """Executes a bounded, read-only PromQL, LogQL, or local JSONL log query with SSRF validation."""
    ...


def audit_layer_boundaries(tools_root: str) -> List[ArchBoundaryViolationDTO]:
    """Statically inspects AST imports in tools/ to enforce acyclic layer boundaries."""
    ...


def build_cleanup_pr_payload(repo_root: str, max_items: int = 10, date_slug: str = "") -> DebtCleanupPRPayloadDTO:
    """Builds a bounded, deterministic PR title, branch name, and markdown body from harvested shortcut debt."""
    ...
```

---

## Tự phản biện lỗ hổng và chiến lược giảm thiểu

1. **Lỗ hổng 1 (Xử lý đồng thời / Workspace gốc chưa sạch):**
   - *Rủi ro:* Workspace gốc hiện có các chỉnh sửa chưa commit (`CHANGELOG.md`, `project_state.json`, `tools/mcp/mcp_server.py`). Chỉnh sửa trực tiếp trên thư mục gốc có nguy cơ trộn lẫn các thay đổi không liên quan.
   - *Biện pháp giảm thiểu:* Cô lập quá trình thực thi vào một git worktree tạm thời thông qua `git_worktree_manager.py` trước `M1`, đồng thời áp dụng cơ chế hoàn tác theo phạm vi đường dẫn của `Circuit Breaker`.
2. **Lỗ hổng 2 (SSRF và treo mạng chậm trong bộ tiếp hợp LogQL/PromQL):**
   - *Rủi ro:* Agent truyền vào URL metadata nội bộ (`169.254.169.254`) hoặc một endpoint Prometheus không thể truy cập làm đình trệ khâu xác minh.
   - *Biện pháp giảm thiểu:* Cưỡng chế danh sách giao thức cho phép (`http`/`https`), chặn IP mạng riêng và địa chỉ metadata trừ khi bật `allow_private_net=True` (dành riêng cho phát triển cục bộ tường minh), cùng giới hạn timeout cứng `5.0s`.
3. **Lỗ hổng 3 (Phạm vi ảnh hưởng / Các bên tiêu thụ schema `TOOL_CATALOG.json`):**
   - *Rủi ro:* `tools/core/check_version_sync.py`, `tools/runtime/meta_tool_engine.py`, và `tools/core/skill_router.py` (`total fan-in: 92`) đọc trực tiếp `TOOL_CATALOG.json`. Thay đổi cấu trúc có thể làm vỡ các mô-đun hạ nguồn.
   - *Biện pháp giảm thiểu:* Giữ nguyên toàn bộ khóa hiện có trong `TOOL_CATALOG.json`; chỉ thêm `surface_tier`, `canonical_group`, và `superseded_by` dưới dạng trường tùy chọn bổ sung và xuất các tập con phân tầng riêng trong `tools/TOOL_INDEX.json`.

---

## 6. Ma trận hoàn tác và chuyển đổi trạng thái (đảm bảo không gián đoạn)

| Pha | Kịch bản kích hoạt | Giảm thiểu / Chế độ song song | Lệnh hoàn tác |
|---|---|---|---|
| Đấu nối Hook (`M1`) | `.claude/settings.json` làm hỏng lời gọi hook CLI cục bộ | Giữ hook không thay đổi trạng thái ở `PostToolUse`; chỉ fail-closed với lệnh phá hoại ở `PreToolUse` | `git checkout -- tools/core/sync_agent_rules.py && rm -f .claude/settings.json tools/core/agent_hooks.py` |
| Phân tầng danh mục (`M2`) | Tra cứu công cụ hạ nguồn trượt `check_version_sync.py` | Chỉ thêm trường schema mở rộng + giữ tương đồng `total_tools` | `git checkout -- tools/report/generate_tool_catalog.py tools/lint/cli_schema_sentinel.py tools/TOOL_CATALOG.json` |
| Ranh giới & CI (`M4-M5`) | Lazy import hợp lệ bị gắn cờ hoặc bước tạo PR thiếu quyền | Cho phép ngoại lệ `TYPE_CHECKING` / các dòng lazy-import có chú thích; gắn `if: success()` cho bước tạo PR | `git checkout -- tools/lint/invariant_checker.py tools/core/debt_harvester.py .github/workflows/nightly_evolution.yml` |

---

## 7. Chuyển giao thực thi và thu hoạch kế hoạch

- **Chế độ thực thi:** Đơn tác nhân tuần tự (`/solo`) — Một phiên duy nhất, một mô hình/mức suy luận khuyến nghị; chạy lần lượt `M1 -> M2 -> M3 -> M4 -> M5`. Tuyệt đối KHÔNG khởi tạo `swarm` worker hay subagent song song.
- **Mô hình và mức suy luận khuyến nghị:** `Gemini 4 Neon (High)` — Đồ thị DAG xuyên ranh giới có rủi ro cao (`fan_in=92`, 5 milestone); mức suy luận High giúp ngăn ngừa lệch schema và vi phạm phân tầng.
- **Bàn giao ngữ cảnh sạch:** `"Read .synapse/plans/upgrade-synapse-hub-to-10-10-harness-engineering.md and execute sequentially via /solo (single-agent mode, no swarm workers)"`
- **Bàn giao CLI vòng khép kín:** `python3 tools/orchestration/solo_runner.py --from-plan .synapse/plans/upgrade-synapse-hub-to-10-10-harness-engineering.md --json`
- **Giao thức vá phẫu thuật:** Chỉ sửa đúng tập tệp `write-set` của milestone hiện tại; xác minh `Pass Gate` của từng milestone trước khi đi tiếp.
- **Hook thu hoạch kế hoạch:** Sau khi vượt qua `verify_all.py --mode hub --tier impact` cùng đủ 4 kịch bản, ghi nhận một ADR trong `docs/adr/` cho kiến trúc Lifecycle Hooks & Layer Boundary và xóa `.synapse/plans/upgrade-synapse-hub-to-10-10-harness-engineering.md`.

---

## Hệ quả và cam kết đảm bảo

- **Tích cực:** Hợp đồng giao diện được đóng kín, phạm vi ảnh hưởng không gây hồi quy (zero-regression blast radius), thực thi mang tính lũy đẳng (idempotent).
- **Hạn chế / Ràng buộc:** Bắt buộc tuân thủ nghiêm ngặt ngân sách milestone nguyên tử (<= 3 tệp) và các hợp đồng kiểu dữ liệu.

---

## Hiệu chỉnh kế hoạch và phân tích độ lệch

- **Điểm độ chính xác tệp kế hoạch (Plan File Accuracy Score):** 100.0%
- **Tỷ lệ lệch tệp kế hoạch (Plan File Drift Ratio):** 0.0
- **Điểm độ chính xác hợp đồng ngữ nghĩa (Semantic Contract Accuracy Score):** 72.7%
- **Tỷ lệ lệch hợp đồng ngữ nghĩa (Semantic Contract Drift Ratio):** 0.273
- **Điểm độ chính xác kế hoạch tổng hợp (Composite Plan Accuracy Score):** 86.3%
- **Các tệp ngoài kế hoạch (0):** Không có (Độ chính xác kế hoạch đạt 100%)
