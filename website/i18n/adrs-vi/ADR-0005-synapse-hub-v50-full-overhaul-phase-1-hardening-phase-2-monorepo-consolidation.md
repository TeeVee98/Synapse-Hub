<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
-->

# ADR-0005: Đại tu toàn diện Synapse Hub v5.0 (Giai đoạn 1 gia cố lõi và Giai đoạn 2 hợp nhất monorepo)

- **Trạng thái:** Đã phê duyệt (đạt chuẩn DoD)
- **Ngày:** 2026-11-24
- **Kế hoạch nguồn:** `implementation_plan.md`
- **Người quyết định:** Synapse Hub Autonomous Agent Core & đội ngũ kỹ thuật

---

## Bối cảnh và vấn đề cần giải quyết

### Các tệp mục tiêu và neo cấu trúc (Structural Anchors)

| Thao tác | Đường dẫn tệp và neo cấu trúc | Phạm vi và trách nhiệm |
|---|---|---|
| `[MODIFY]` | `tools/reasoning/formal_contract_verifier.py` (AST: FormalContractVerifier) | Thay thế `eval()` và `exec()` bằng bộ duyệt vị từ `ast.NodeVisitor` an toàn tất định và bộ đánh giá biên ký hiệu thuần AST |
| `[MODIFY]` | `bin/agent-qa.js` (AST: main) | Gỡ bỏ cờ vượt rào tùy ý `--py` và thực thi danh sách lệnh con được phép (allowlist) nghiêm ngặt trước khi khởi chạy Python |
| `[MODIFY]` | `package.json` (AST: version) | Chuyển hướng các npm script nội bộ (`test`, `precommit`, `bump`, `release`) từ `--py` sang `python3` trực tiếp hoặc các lệnh con được cấp phép |
| `[MODIFY]` | `tools/core/sync_agent_rules.py` (AST: generate_claude_md) | Tách biệt `CLIENT_INVARIANTS_MD` và `HUB_INVARIANTS_MD` để cầu nối phía client không còn bất kỳ đường dẫn `tools/` nào của Hub và khoanh vùng ghi công MIT nghiêm ngặt cho các tệp thuộc Synapse Hub |
| `[MODIFY]` | `tools/core/setup_project.py` (AST: ensure_synapse_config) | Chuẩn hóa tệp cấu hình sinh ra ở phía client thành `synapse.config.json`, đưa việc chèn cấu hình toàn cục `~/.gemini` sau cờ tường minh `--global` và sửa đường dẫn nguồn đồng bộ skill |
| `[MODIFY]` | `tools/lint/infer_linter.py` (AST: strip_comments_and_strings) | Nâng cấp bộ tách chú thích/chuỗi nhận biết theo ngôn ngữ: hỗ trợ template literal dấu backtick của JS/TS và tắt cơ chế cắt chú thích dòng `#` trên `.ts`/`.js`/`.java`/`.groovy` |
| `[MODIFY]` | `tools/core/verify_all.py` (AST: run_all_gates) | Loại bỏ việc ghi đè `sys.stdout` không an toàn đa luồng bên trong `ThreadPoolExecutor` và chuẩn hóa thư mục `reports/` viết thường |
| `[MODIFY]` | `tools/core/gates/base.py` (AST: BaseGate) | Truyền ngữ cảnh luồng/bộ đệm tường minh vào quá trình thực thi `GateResult` để hỗ trợ chạy cổng tĩnh `--parallel` không cần khóa |
| `[MODIFY]` | `tools/lint/micro_mutator.py` (AST: resolve_scoped_test_cmd) | Thực thi các biến thể động bên trong không gian làm việc bóng `tempfile.TemporaryDirectory`, sửa bộ quét dấu nháy/chú thích backtick cho JS/TS và gỡ bỏ các ngoại lệ gán cứng `HAS_`/`fmt_`/`logger` làm sai lệch điểm số |
| `[MODIFY]` | `tools/core/sync_skills_manifest.py` (AST: sync_manifest) | Quét cây thư mục hợp nhất `skills/<domain>/<skill-id>/SKILL.md` (có cơ chế dự phòng đường dẫn cũ trong giai đoạn di chuyển), nhúng trường `"path"` vật lý vào `skills_index.json` và nâng giới hạn tóm tắt lên 100 ký tự |
| `[MODIFY]` | `tools/core/skill_router.py` (AST: evaluate_skill_first_trigger) | Phân giải `skill_md_path` trực tiếp từ `skills_index.json` (tra cứu 0 bước ở lượt đầu), ưu tiên khung ngữ cảnh `INQUIRY` tường minh hơn các động từ chung chung và xếp hạng các skill trùng miền theo `stack_triggers` |
| `[MODIFY]` | `skills_index.json` (AST: skills) | Điền đầy đủ `"path"` chuẩn và `"summary"` tối đa 100 ký tự đã khử nhập nhằng cho toàn bộ 59 skill sau hợp nhất |
| `[MODIFY]` | `tools/lint/invariant_checker.py` (AST: check_rule_11_ratchet) | Nâng cấp các phép kiểm tra hình thức chỉ dùng `os.path.isfile` thành cảm biến cơ học thực sự (đối khớp đường dẫn chỉ mục Rule 7, ngoại lệ quét mã/quy tắc Rule 16, chốt chặn tệp lockfile trùng lặp) |
| `[MODIFY]` | `tools/core/cli.py` (AST: cmd_verify) | Tái cấu trúc khối wrapper thủ công 2.917 dòng thành bảng đăng ký khai báo nạp lười `SUBCOMMAND_REGISTRY` gọn nhẹ, tách riêng lệnh Core QA khỏi phần mở rộng Contrib |
| `[MODIFY]` | `tools/__init__.py` (AST: resolve_tool_path) | Đăng ký sạch sẽ toàn bộ 20 gói con và thanh lý nợ kỹ thuật import-hook `_TOOL_DOMAIN_MAP` dễ vỡ sau khi `pyproject.toml` trỏ thẳng tới `tools.core.cli:main` |
| `[MODIFY]` | `pyproject.toml` (AST: project) | Sửa điểm vào `[project.scripts]` sang `tools.core.cli:main`, cập nhật `package-data` cho cấu trúc `skills/` hợp nhất và bật lại kiểm tra `mypy` lõi trên `tools/core` và `tools/lint` |
| `[MODIFY]` | `AGENTS.md` (AST: L1-L130) | Cập nhật sơ đồ dự án sang `skills/` hợp nhất, đồng nhất ngoại lệ Tier-0 giữa các Bất biến 14/15/17 và rút gọn nghi thức 14 bước thành quy trình 2 bước `verify --changed` |
| `[MODIFY]` | `tools/design/super_plan_engine.py` (AST: check_ambiguities) | Tách từ khóa kích hoạt nhập nhằng khỏi `keyword_maps` giải quyết để các danh từ chung chung (`database`, `cache`) tự động đóng lỗi (`exit 3`) ở chế độ `--auto-recommend` nếu không nêu rõ công nghệ cụ thể |
| `[DELETE]` | `.skill-lock.json` (AST: file_root) | Xóa bỏ tệp lockfile trùng lặp hoàn toàn theo từng byte (giữ lại `skills_index.json` / `skills_manifest.json` chuẩn) |
| `[MODIFY]` | `tests/test_formal_contract_verifier.py` (AST: test_verify_valid_contract_holds) | Bổ sung các vector kiểm thử hồi quy khai thác RCE (`__subclasses__`, hiệu ứng phụ cấp đỉnh, hợp đồng 0 tham số và 3 tham số) |
| `[MODIFY]` | `tests/test_sync_agent_rules.py` (AST: TestSyncAgentRules) | Khẳng định mẫu cầu nối client (`is_template=True`) không rò rỉ đường dẫn `tools/` nào và không áp đặt điều khoản bản quyền `@TeeVee98` lên mã nguồn phía client |
| `[MODIFY]` | `tests/test_infer_linter.py` (AST: TestInferLinter8Cases) | Bổ sung các ca kiểm thử cho backtick Playwright TS `` `#submit-btn` `` thiếu `await` trên `expect`, dấu nháy đơn trong template literal và `expect` lơ lửng |
| `[MODIFY]` | `tests/test_verify_all.py` (AST: TestVerifyAllGates) | Bổ sung kiểm thử toàn vẹn stdout cho `run_all_gates(..., parallel=True, output_format="json")` chạy đồng thời trên 6 luồng |
| `[MODIFY]` | `tests/test_micro_mutator.py` (AST: test_syntactic_mutant_generation_operators) | Xác minh `mtime`/inode của tệp mục tiêu trên working tree không bị chạm tới trong quá trình chạy đột biến động và khi mô phỏng `TimeoutExpired` |
| `[MODIFY]` | `tests/test_skills_schema.py` (AST: TestSkillsSchema) | Sửa vòng lặp `SKILLS_DIR.glob` rỗng vô nghĩa để toàn bộ 59 skill hợp nhất đều được khẳng định đầy đủ tính nhất quán frontmatter |
| `[MODIFY]` | `tests/test_cli_smoke.py` (AST: TestCLISmokeMatrix) | Xác minh việc từ chối `--py` trong `bin/agent-qa.js` và độ tương đương điều phối khai báo trên `tools.core.cli:main` |

### Bán kính ảnh hưởng và các phụ thuộc hạ nguồn

- **Các thành phần gọi trực tiếp (`FanIn = 201`):** `bin/agent-qa.js`, các luồng CI GitHub Actions (`.github/workflows/*`), `tools/orchestration/solo_runner.py` và toàn bộ 236 bộ kiểm thử pytest trong `tests/`.
- **Cam kết tương thích ngược:** Mọi tên hàm Python (`evaluate_target`, `run_all_gates`, `FormalContractVerifier.verify_module_contracts`, `evaluate_skill_first_trigger`) đều giữ nguyên tham số mặc định và khóa từ điển trả về; các đường dẫn skill cũ vẫn được phân giải qua cơ chế tra cứu bí danh dự phòng trong `resolve_tool_path` / `skill_router.py` nếu được tham chiếu từ bên ngoài.

---

## Động lực quyết định và các bất biến

- Nguyên tắc bám sát thực tế: "Đọc trước – Lập kế hoạch sau" (`AGENTS.md` §5).
- Bất biến không vượt qua giả (Zero Fake-Passes) và ma trận xác minh tất định.
- Đồ thị thực thi DAG đi kèm cầu chì ngắt mạch theo từng mốc (Milestone Circuit Breakers) và bàn giao ngữ cảnh sạch.

---

## Các phương án đã cân nhắc và quyết định kiến trúc

> **Bất biến chống viết mã đầy đủ trong kế hoạch (Anti-Full-Code Invariant):** Bên dưới chỉ chốt các DTO có kiểu dữ liệu rõ ràng, bảng đăng ký và hợp đồng hàm. Phần thân triển khai thuộc hoàn toàn về các giai đoạn thực thi.

```python
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
import io


@dataclass(frozen=True)
class SafeAstPredicateResultDTO:
    evaluated: bool
    value: bool
    is_safe: bool
    error_reason: Optional[str] = None


@dataclass(frozen=True)
class ClientBridgeRuleBundleDTO:
    mode: str  # "hub" | "client"
    content: str
    hub_paths_leaked: int
    config_file: str


@dataclass(frozen=True)
class PolyglotLexerTokenStreamDTO:
    language: str
    clean_code: str
    preserved_line_count: int


@dataclass(frozen=True)
class ThreadSafeGateExecutionDTO:
    gate_key: str
    passed: bool
    captured_log: str
    duration_sec: float


@dataclass(frozen=True)
class IsolatedMutationRunDTO:
    target_file: str
    shadow_dir: str
    mutation_score: float
    working_tree_untouched: bool


@dataclass(frozen=True)
class SkillIndexEntryDTO:
    id: str
    domain: str
    path: str
    stack_triggers: List[str]
    summary: str


@dataclass(frozen=True)
class InvariantAuditReportDTO:
    status: str
    rules_checked: int
    violations_count: int


@dataclass(frozen=True)
class DeclarativeCliRouteDTO:
    subcommand: str
    module_path: str
    entrypoint: str
    tier: str  # "core" | "contrib"


@dataclass(frozen=True)
class OverhaulReleaseGateDTO:
    all_gates_passed: bool
    tests_passed: int
    plan_kill_score: float


def evaluate_ast_predicate_safe(predicate: str, context: Dict[str, Any]) -> SafeAstPredicateResultDTO:
    """Evaluates boolean/arithmetic contract expressions strictly via ast.parse whitelist without eval()."""
    ...


def strip_comments_and_strings(
    source_code: str,
    preserve_newlines: bool = True,
    file_ext: str = ".py",
) -> str:
    """Strips comments and string literals (including JS/TS backtick templates) scoped by file extension."""
    ...


def execute_gate_isolated(
    gate_key: str,
    gate_fn: Any,
    repo_root: str,
    mode: str,
    buffer: io.StringIO,
) -> ThreadSafeGateExecutionDTO:
    """Executes a static DoD gate writing exclusively to an isolated StringIO stream without mutating sys.stdout."""
    ...


def evaluate_mutants_in_temp_workspace(
    abs_path: str,
    code: str,
    mutants: List[Dict[str, Any]],
    test_cmd: str,
    timeout: float = 60.0,
) -> Tuple[List[Dict[str, Any]], float]:
    """Runs dynamic mutants inside tempfile.TemporaryDirectory using PYTHONPATH shadow resolution."""
    ...
```

---

## Tự phản biện lỗ hổng và chiến lược giảm thiểu

1. **Lỗ hổng 1 (Đồng thời và điều kiện tranh chấp):**
   - *Vector:* Các cổng tĩnh chạy song song trong `verify_all.py --parallel` trước đây ghi đè biến toàn cục `sys.stdout` và từ điển dùng chung `LAST_GATE_METRICS` trên 6 luồng, trong khi `micro_mutator.py` sửa trực tiếp các tệp đang theo dõi khiến trình theo dõi IDE hoặc test runner chạy song song gặp điều kiện tranh chấp.
   - *Biện pháp giảm thiểu:* Cô lập log cổng theo từng luồng qua bộ đệm riêng cộng khóa `threading.Lock()` bao quanh `LAST_GATE_METRICS` (`M4`), và thực thi toàn bộ phép đột biến động trong một `tempfile.TemporaryDirectory` tạm thời (`M5`) với khai báo `Write Set` tách rời hoàn toàn giữa các mốc song song `M1`–`M4`.
2. **Lỗ hổng 2 (Giá trị biên và cực hạn tài nguyên):**
   - *Vector:* Biểu thức AST độc hại hoặc lồng sâu trong docstring `Requires:`, hàm 0 tham số hoặc từ 3 tham số trở lên trong `FormalContractVerifier`, dấu nháy đơn hoặc dấu `#` nằm trong chuỗi backtick nhiều dòng của TypeScript, hoặc biến thể đột biến gây vòng lặp vô hạn quá 60 giây.
   - *Biện pháp giảm thiểu:* Áp trần số nút AST (`<= 64` nút) và cấm hoàn toàn thực thi `ast.Call` trong `evaluate_ast_predicate_safe` (`M1`), áp đặt `timeout` có giới hạn trong `subprocess.run` đi kèm dọn dẹp tự động qua context manager `TemporaryDirectory` (`M5`), và tách từ bằng máy trạng thái nhận biết phần mở rộng tệp (`M3`).
3. **Lỗ hổng 3 (Tương thích ngược và bán kính ảnh hưởng):**
   - *Vector:* Di chuyển 59 tệp `SKILL.md` về `skills/` hoặc thu gọn `tools/core/cli.py` và `tools/__init__.py` có thể làm gãy các tham chiếu đường dẫn gán cứng trong bộ kiểm thử hiện có, luồng CI hoặc điểm vào `pip install -e .` (`FanIn = 201`).
   - *Biện pháp giảm thiểu:* Giữ nguyên bộ tìm kiếm gói con động `_ToolsDomainRedirectFinder` trên toàn bộ 20 gói con `tools/` (`M8`), cập nhật nguyên tử `skills_manifest.json` + `skills_index.json` thông qua `sync_skills_manifest.py` (`M6`), và duy trì tương đương 100% các lệnh con CLI và chữ ký hàm được kiểm chứng bởi `test_cli_contracts.py` và `test_cli_schema_sentinel.py`.

---

## 6. Ma trận hoàn tác và chuyển đổi trạng thái (Zero-Downtime Guard)

| Giai đoạn | Kịch bản kích hoạt | Biện pháp giảm thiểu / Dự phòng chế độ kép | Lệnh hoàn tác theo phạm vi tệp |
|---|---|---|---|
| **Giai đoạn 1 (`M1`–`M5`)** | Hồi quy unit test ở tầng bảo mật, linter hoặc mutator | Đọc cấu hình hai nguồn (`synapse.config.json` -> dự phòng `.synapse.json`); giữ mặc định `file_ext=".py"` | `git checkout -- tools/reasoning/formal_contract_verifier.py bin/agent-qa.js package.json tools/core/sync_agent_rules.py tools/core/setup_project.py tools/lint/infer_linter.py tools/core/verify_all.py tools/core/gates/base.py tools/lint/micro_mutator.py` |
| **Giai đoạn 2 (`M6`–`M9`)** | Gãy liên kết đường dẫn skill hoặc sai lệch điều phối CLI | `skill_router.py` ưu tiên kiểm tra trường `path` trong `skills_index.json` trước khi quét dự phòng; bộ phân giải miền động trong `tools/__init__.py` | `git checkout -- tools/core/sync_skills_manifest.py tools/core/skill_router.py skills_index.json tools/lint/invariant_checker.py tools/core/cli.py tools/__init__.py pyproject.toml AGENTS.md tools/design/super_plan_engine.py` |

---

## 7. Chuyển giao thực thi và thu hoạch kế hoạch

- **Bàn giao ngữ cảnh sạch:** Sau khi được phê duyệt, thực thi các đợt DAG theo thứ tự tô-pô: **Đợt 1 (Song song `M1`, `M2`, `M3`, `M4`)** -> **Đợt 2 (`M5`, `M6`)** -> **Đợt 3 (`M7`)** -> **Đợt 4 (`M8`)** -> **Đợt 5 (`M9`)**.
- **Xác minh Solo-Swarm cho từng đợt:** Chạy quy trình Red -> Green -> Đột biến cô lập trong thư mục tạm (`>= 80%`) -> Tự kiểm toán đối kháng (`--purple`) theo từng mốc.
- **Móc thu hoạch kế hoạch (Plan Harvesting Hook):** Sau khi `M9` vượt qua toàn bộ 11 cổng chất lượng DoD chế độ Hub, chạy `python3 tools/design/plan_harvester.py` để lưu mã băm hợp đồng ngữ nghĩa và kết xuất ADR kiến trúc `docs/adr/ADR-0005-v5-monorepo-and-sandbox-overhaul.md`.

---

## Hệ quả và cam kết

- **Tích cực:** Khóa chặt các hợp đồng giao diện, bán kính ảnh hưởng không hồi quy, thực thi lũy đẳng.
- **Hạn chế / Ràng buộc:** Bắt buộc tuân thủ nghiêm ngặt ngân sách mốc nguyên tử (`<= 3` tệp) và các hợp đồng kiểu dữ liệu.

---

## Hiệu chuẩn kế hoạch và phân tích độ trôi

- **Điểm chính xác tệp kế hoạch (Plan File Accuracy Score):** 12.6%
- **Tỷ lệ trôi tệp kế hoạch (Plan File Drift Ratio):** 0.874
- **Điểm chính xác hợp đồng ngữ nghĩa (Semantic Contract Accuracy Score):** 28.6%
- **Tỷ lệ trôi hợp đồng ngữ nghĩa (Semantic Contract Drift Ratio):** 0.714
- **Điểm chính xác tổng hợp (Composite Plan Accuracy Score):** 20.6%
- **Các tệp ngoài kế hoạch (187):** `.cursor/rules/manual-qa.mdc`, `.cursor/rules/synapse-qa.mdc`, `.windsurfrules`, `CLAUDE.md`, `benchmarks/CONTEXT_TOKEN_BENCHMARK.md`, `project_state.json`, `skills-lock.json`, `skills/01-web-automation/auth-session-and-cookie-manager/SKILL.md`, `skills/01-web-automation/auth-session-and-cookie-manager/examples/multi_role_auth_matrix.md`, `skills/01-web-automation/auth-session-and-cookie-manager/examples/storage_state_sample.json`, `skills/01-web-automation/bats-testing-patterns/SKILL.md`, `skills/01-web-automation/bats-testing-patterns/examples/cli_runner_test.bats`, `skills/01-web-automation/bats-testing-patterns/resources/implementation-playbook.md`, `skills/01-web-automation/clean-pom-crafter/SKILL.md`, `skills/01-web-automation/clean-pom-crafter/examples/standard_test_case.groovy`, `skills/01-web-automation/clean-pom-crafter/references/angular_primeng_preset.md`, `skills/01-web-automation/clean-pom-crafter/references/katalon_pom.md`, `skills/01-web-automation/clean-pom-crafter/references/pom_patterns.groovy`, `skills/01-web-automation/e2e-testing-patterns/SKILL.md`, `skills/01-web-automation/e2e-testing-patterns/examples/playwright_sharded_config.ts`, `skills/01-web-automation/e2e-testing-patterns/resources/implementation-playbook.md`, `skills/01-web-automation/katalon-cli-runner/SKILL.md`, `skills/01-web-automation/katalon-cli-runner/examples/headless_kre_exec.sh`, `skills/01-web-automation/katalon-cli-runner/references/groovy-patterns.md`, `skills/01-web-automation/katalon-cli-runner/references/katalon-api.md`, `skills/01-web-automation/katalon-cli-runner/references/runner_commands.md`, `skills/01-web-automation/lam-script-generator/SKILL.md`, `skills/01-web-automation/lam-script-generator/examples/user_story_sample.md`, `skills/01-web-automation/mobile-appium-som/SKILL.md`, `skills/01-web-automation/mobile-appium-som/examples/BaseScreen.java`, `skills/01-web-automation/mobile-appium-som/examples/LoginScreen.java`, `skills/01-web-automation/mobile-appium-som/examples/TC_MobileLogin.java`, `skills/01-web-automation/mobile-maestro-detox-patterns/SKILL.md`, `skills/01-web-automation/mobile-maestro-detox-patterns/examples/sample_flow.yaml`, `skills/01-web-automation/playwright-live-interaction/SKILL.md`, `skills/01-web-automation/playwright-live-interaction/examples/live_probe_script.js`, `skills/01-web-automation/playwright-live-interaction/references/advanced_superpowers.md`, `skills/01-web-automation/playwright-live-interaction/references/compact_accessibility_snapshots.md`, `skills/01-web-automation/playwright-live-interaction/references/recipes.md`, `skills/01-web-automation/playwright-live-interaction/references/swarm_orchestration.md`, `skills/01-web-automation/playwright-webapp-testing/SKILL.md`, `skills/01-web-automation/playwright-webapp-testing/examples/server_lifecycle_playwright.py`, `skills/01-web-automation/web-agent-gym-benchmarking/SKILL.md`, `skills/01-web-automation/web-agent-gym-benchmarking/examples/benchmark_report_sample.json`, `skills/01-web-automation/web-agent-gym-benchmarking/examples/enterprise_tasks_suite.json`, `skills/02-test-design/architecture-decision-records/SKILL.md`, `skills/02-test-design/architecture-decision-records/examples/0001-record-architecture-decisions.md`, `skills/02-test-design/gherkin-to-suite/SKILL.md`, `skills/02-test-design/gherkin-to-suite/examples/checkout.feature`, `skills/02-test-design/gherkin-to-suite/examples/suite_report_sample.json`, `skills/02-test-design/manual-qa-and-rtm-bridge/SKILL.md`, `skills/02-test-design/manual-qa-and-rtm-bridge/examples/sample_bug_and_rtm.json`, `skills/02-test-design/rbt-manual-testing/SKILL.md`, `skills/02-test-design/rbt-manual-testing/examples/checkout_rbt_manual_suite.md`, `skills/02-test-design/rbt-manual-testing/examples/checkout_rbt_manual_testcases.md`, `skills/02-test-design/rbt-manual-testing/references/field_validation_checklist.md`, `skills/02-test-design/review-spec/SKILL.md`, `skills/02-test-design/review-spec/examples/pocock_grilling_decision_rubric.md`, `skills/02-test-design/review-spec/examples/sample_spec_review.md`, `skills/02-test-design/tot-exploratory-testing/SKILL.md`, `skills/02-test-design/tot-exploratory-testing/examples/payment_gateway_tot_tree.json`, `skills/02-test-design/tot-exploratory-testing/examples/tot_graph_sample.json`, `skills/03-api-and-contracts/api-network-mocking-interception/SKILL.md`, `skills/03-api-and-contracts/api-network-mocking-interception/examples/network_route_stub.json`, `skills/03-api-and-contracts/api-spec-to-e2e-matrix/SKILL.md`, `skills/03-api-and-contracts/api-spec-to-e2e-matrix/examples/sample_openapi.json`, `skills/03-api-and-contracts/consumer-driven-contract-testing/SKILL.md`, `skills/03-api-and-contracts/consumer-driven-contract-testing/examples/order_service_pact.json`, `skills/04-performance-and-load/backend-load-and-stress-patterns/SKILL.md`, `skills/04-performance-and-load/backend-load-and-stress-patterns/examples/k6_load_test_sample.js`, `skills/04-performance-and-load/backend-load-and-stress-patterns/references/k6_load_template.js`, `skills/04-performance-and-load/backend-load-and-stress-patterns/references/performance_test_plan_29119.md`, `skills/04-performance-and-load/lean-impact-scoreboard/SKILL.md`, `skills/04-performance-and-load/lean-impact-scoreboard/examples/sample_benchmark_gain.md`, `skills/04-performance-and-load/lean-impact-scoreboard/examples/sample_scoreboard.md`, `skills/04-performance-and-load/web-vitals-and-performance-profiler/SKILL.md`, `skills/04-performance-and-load/web-vitals-and-performance-profiler/examples/cwv_budget_policy.json`, `skills/04-performance-and-load/web-vitals-and-performance-profiler/examples/playwright_cwv_profiler_fixture.ts`, `skills/05-security-and-compliance/security-dast-sentinel/SKILL.md`, `skills/05-security-and-compliance/security-dast-sentinel/examples/dast_scan_config.json`, `skills/05-security-and-compliance/security-dast-sentinel/references/AI-AND-LLM.md`, `skills/05-security-and-compliance/security-dast-sentinel/references/ATTACK-CLASSES.md`, `skills/05-security-and-compliance/security-dast-sentinel/references/dast_recipes.ts`, `skills/05-security-and-compliance/skillspector-security-guard/SKILL.md`, `skills/05-security-and-compliance/skillspector-security-guard/examples/audit_threat_vectors_report.json`, `skills/05-security-and-compliance/skillspector-security-guard/examples/safe_mcp_config.json`, `skills/05-security-and-compliance/wcag-audit-patterns/SKILL.md`, `skills/05-security-and-compliance/wcag-audit-patterns/examples/wcag_compliance_checklist.json`, `skills/05-security-and-compliance/wcag-audit-patterns/resources/implementation-playbook.md`, `skills/06-healing-and-resilience/agentless-qa-repair/SKILL.md`, `skills/06-healing-and-resilience/agentless-qa-repair/examples/healing_report_sample.json`, `skills/06-healing-and-resilience/agentless-qa-repair/examples/three_phase_repair_workflow.md`, `skills/06-healing-and-resilience/antigravity-test-sentinel/SKILL.md`, `skills/06-healing-and-resilience/antigravity-test-sentinel/examples/dod_gate_policy.json`, `skills/06-healing-and-resilience/antigravity-test-sentinel/examples/sprint_dod_enforcement.md`, `skills/06-healing-and-resilience/failure-autopsy-and-healing/SKILL.md`, `skills/06-healing-and-resilience/failure-autopsy-and-healing/examples/closed_loop_healing_walkthrough.md`, `skills/06-healing-and-resilience/failure-autopsy-and-healing/examples/sample_junit_failure.xml`, `skills/06-healing-and-resilience/failure-autopsy-and-healing/references/healing_matrix.md`, `skills/06-healing-and-resilience/failure-autopsy-and-healing/references/qa_investigation_protocol.md`, `skills/06-healing-and-resilience/failure-autopsy-and-healing/scripts/triage_failures.sh`, `skills/06-healing-and-resilience/flaky-test-sentinel-and-quarantine/SKILL.md`, `skills/06-healing-and-resilience/flaky-test-sentinel-and-quarantine/examples/quarantine_registry.json`, `skills/06-healing-and-resilience/self-healing-locator/SKILL.md`, `skills/06-healing-and-resilience/self-healing-locator/examples/aom_diff_sample.json`, `skills/06-healing-and-resilience/systematic-debugging/SKILL.md`, `skills/06-healing-and-resilience/systematic-debugging/examples/four_phase_case.md`, `skills/06-healing-and-resilience/test-driven-development/SKILL.md`, `skills/06-healing-and-resilience/test-driven-development/examples/red_green_refactor_qa.md`, `skills/06-healing-and-resilience/verification-before-completion/SKILL.md`, `skills/06-healing-and-resilience/verification-before-completion/examples/evidence_log_example.md`, `skills/06-healing-and-resilience/visual-regression-sentinel/SKILL.md`, `skills/06-healing-and-resilience/visual-regression-sentinel/examples/visual_mask_rules.json`, `skills/07-data-and-state/db-state-verifier-and-seeder/SKILL.md`, `skills/07-data-and-state/db-state-verifier-and-seeder/examples/db_fixture_seed.json`, `skills/07-data-and-state/file-and-report-validator/SKILL.md`, `skills/07-data-and-state/file-and-report-validator/examples/sample_export_schema.json`, `skills/07-data-and-state/synthetic-test-data-generator/SKILL.md`, `skills/07-data-and-state/synthetic-test-data-generator/examples/idempotent_data_recipe.json`, `skills/08-code-quality/code-refactoring-refactor-clean/SKILL.md`, `skills/08-code-quality/code-refactoring-refactor-clean/examples/refactored_page_sample.groovy`, `skills/08-code-quality/code-refactoring-refactor-clean/examples/refactored_playwright_pom.ts`, `skills/08-code-quality/code-refactoring-refactor-clean/resources/implementation-playbook.md`, `skills/08-code-quality/graphify-impact-analyzer/SKILL.md`, `skills/08-code-quality/graphify-impact-analyzer/examples/dependency_blast_radius.json`, `skills/08-code-quality/lean-code-ladder/SKILL.md`, `skills/08-code-quality/lean-code-ladder/examples/ladder_walkthrough.md`, `skills/08-code-quality/repo-quality-audit/SKILL.md`, `skills/08-code-quality/repo-quality-audit/examples/sample_audit_walkthrough.md`, `skills/08-code-quality/repo-quality-audit/examples/sample_repo_audit.md`, `skills/08-code-quality/senior-code-review/SKILL.md`, `skills/08-code-quality/senior-code-review/examples/sample_review_walkthrough.md`, `skills/08-code-quality/surgical-coding-principles/SKILL.md`, `skills/08-code-quality/surgical-coding-principles/examples/surgical_vs_scope_creep.md`, `skills/08-code-quality/technical-debt-harvester/SKILL.md`, `skills/08-code-quality/technical-debt-harvester/examples/sample_debt_ledger.md`, `skills/08-code-quality/technical-debt-harvester/examples/sample_ledger_output.md`, `skills/09-ci-and-devops/github-actions-templates/SKILL.md`, `skills/09-ci-and-devops/github-actions-templates/examples/matrix_test_pipeline.yml`, `skills/09-ci-and-devops/gitlab-ci-templates/SKILL.md`, `skills/09-ci-and-devops/gitlab-ci-templates/examples/sample_gitlab_ci.yml`, `skills/09-ci-and-devops/jenkins-pipeline-templates/SKILL.md`, `skills/09-ci-and-devops/jenkins-pipeline-templates/examples/Jenkinsfile.example`, `skills/10-agent-orchestration/actor-qa-swarm/SKILL.md`, `skills/10-agent-orchestration/actor-qa-swarm/examples/broker_sharding_sample.json`, `skills/10-agent-orchestration/agent-orchestration-multi-agent-optimize/SKILL.md`, `skills/10-agent-orchestration/agent-orchestration-multi-agent-optimize/examples/swarm_workload_config.json`, `skills/10-agent-orchestration/event-stream-qa-orchestrator/SKILL.md`, `skills/10-agent-orchestration/event-stream-qa-orchestrator/examples/timeline_sample.jsonl`, `skills/10-agent-orchestration/persistent-planning-files/SKILL.md`, `skills/10-agent-orchestration/persistent-planning-files/examples/task_plan_example.md`, `skills/10-agent-orchestration/qa-memory-os/SKILL.md`, `skills/10-agent-orchestration/qa-memory-os/examples/archival_memory_sample.json`, `skills/11-ai-and-prompting/meta-prompt-crafter/SKILL.md`, `skills/11-ai-and-prompting/meta-prompt-crafter/examples/qa_prompt_template.md`, `skills/11-ai-and-prompting/mipro-prompt-compiler/SKILL.md`, `skills/11-ai-and-prompting/mipro-prompt-compiler/examples/compiled_module_sample.json`, `skills/11-ai-and-prompting/mipro-prompt-compiler/examples/dspy_assertion_optimizer_case.md`, `skills/11-ai-and-prompting/qa-aci-interface/SKILL.md`, `skills/11-ai-and-prompting/qa-aci-interface/examples/surgical_code_window_walkthrough.md`, `skills/11-ai-and-prompting/qa-aci-interface/examples/surgical_edit_sample.json`, `skills/11-ai-and-prompting/token-and-context-optimizer/SKILL.md`, `skills/11-ai-and-prompting/token-and-context-optimizer/examples/distilled_log_sample.txt`, `skills/11-ai-and-prompting/token-and-context-optimizer/references/context_engineering_guide.md`, `templates/ai_bridges/CLAUDE.md`, `templates/ai_bridges/copilot-instructions.md`, `templates/ai_bridges/cursor_synapse_qa.mdc`, `templates/ai_bridges/windsurfrules`, `tests/test_audit_remediation_e2e.py`, `tests/test_borrow_wave2.py`, `tests/test_manual_qa_phase1.py`, `tests/test_p0_p1_audit_fixes.py`, `tests/test_package_release.py`, `tests/test_packaging_parity.py`, `tests/test_skill_hash_lock.py`, `tests/test_tool_catalog.py`, `tools/core/circuit_breaker.py`, `tools/core/count_tokens.py`, `tools/core/gates/gate_10_perf_sla.py`, `tools/core/skill_canonical_digest.py`, `tools/lint/validate_skills_schema.py`, `tools/manual/checklist_query.py`, `tools/orchestration/senior_code_review.py`, `tools/orchestration/solo_runner.py`, `tools/perf/benchmark_perf_runner.py`, `tests/test_gemini4_models.py`, `tools/core/cli_specs.json`
