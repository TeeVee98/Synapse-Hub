<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
-->

# Báo cáo Đánh giá Toàn diện Hệ thống Skill Markdown (`.md`) — Synapse Hub

**Ngày đánh giá:** 29/11/2026 · **Baseline kiểm chứng:** Git `HEAD` (`0ae394d`) cùng working tree hiện tại · **Phạm vi:** 111 tệp `.md` trong `skills/` (57 `SKILL.md` chuyên môn + 46 tài liệu phụ), 7 `SKILL.md` workflow trong `.agent/skills/`, và 1 `SKILL.md` plugin mẫu (`examples/plugins/sample-custom-plugin/`) — tổng **65 `SKILL.md`** (**119 tệp `.md`** nếu tính cả cầu nối `.claude/commands/` [7] và `.windsurf/workflows/` [7]).

---

## 1. Tóm tắt điều hành (Executive Summary)

1. **Đã tận dụng triệt để 100% chưa?** **Chưa.** Về mặt *đóng gói và lập chỉ mục tĩnh*, Hub đạt gần mức hoàn thiện (`57/57` skill chuyên môn có trong `skills_index.json` & `skills_manifest.json`; `64/64` route có trong `skill_utterances_registry.py`; `46/46` tài liệu phụ đã được liên kết từ `SKILL.md` cha). Tuy nhiên, về mặt *tận dụng thực tế trong điều phối và công cụ*, hiệu suất khai thác mới ước đạt khoảng **62%–68%** do 4 điểm nghẽn lớn:
   - **25% câu lệnh tự nhiên tiếng Anh (`16/64`) không kích hoạt được router** (bị phân loại nhầm thành `INQUIRY` do thiếu động từ hành động trong `ACTION_PATTERNS` của `tools/core/skill_router.py`).
   - **108/166 công cụ trong `tools/TOOL_CATALOG.json` (`65.1%`) chưa được nhắc đến trong bất kỳ skill `.md` nào**, gồm cả hàng loạt công cụ QA chuyên ngành đã viết sẵn (`tools/api/*`, `tools/design/*`, `tools/heal/*`, `tools/perf/*`, `tools/report/*`, `tools/contrib/*`). Trong khi đó **14/57 skill chuyên môn** hoàn toàn không liên kết CLI/tool nào của Hub (`cli_tool=False`).
   - Chỉ **8/57 (`14.0%`)** skill chuyên môn được dẫn tên trực tiếp từ 7 workflow `.agent/skills/`.
   - `commands/synapse-*.toml` (6 lệnh) chưa được đưa vào `package.json -> files` và chưa đăng ký trong `skill_router.py`, dù `lean-impact-scoreboard` ủy quyền trực tiếp sang `commands/synapse-gain.toml`.
2. **Có skill nào bị thừa không?** **Có.** Không có domain nào vô giá trị, nhưng có **3 vỏ alias/skill thừa** nên gộp hoặc loại bỏ sau 1 chu kỳ deprecate (`surgical-coding-principles`, `antigravity-test-sentinel`, `lean-impact-scoreboard`), **3 skill mỏng chồng lấn mạnh** cần quyết định ranh giới dứt khoát (`agentless-qa-repair`, `lam-script-generator`, `playwright-webapp-testing`), và **cụm `commands/synapse-*.toml`** đang lặp lại `skills/08-code-quality/*`.
3. **Điểm chất lượng nội dung toàn Hub:** **8.5 / 10** (`8.52`) cho 64 skill vận hành (**8.5 / 10** [`8.47`] cho 57 skill chuyên môn; **8.9 / 10** [`8.93`] cho 7 workflow `.agent/skills/`; **8.0 / 10** cho skill plugin mẫu). Chất lượng kỹ thuật cốt lõi đã cải thiện rõ rệt so với giai đoạn trước (các lỗi giả lập `katalon-cli-runner`, `web-agent-gym-benchmarking`, `mipro-prompt-compiler`, `qa-aci-interface`, `web-vitals-and-performance-profiler`, `k6_analyzer.py`, `custom-security-headers-audit` đều đã được vá fail-closed), nhưng vẫn còn **10 lỗi liên kết/lệnh/mâu thuẫn nội dung** cần xử lý dứt điểm.
4. **Đề xuất tổng thể:**
   - **Xoá / Gộp (3 + 3 ứng viên):** Gỡ 3 alias thừa; hợp nhất hoặc làm dày 3 skill mỏng (`lam-script-generator`, `agentless-qa-repair`, `playwright-webapp-testing`).
   - **Sửa ngay (10 mục):** Vá link gãy `katalon_pom.md`, xoá/tạo `scripts/triage_failures.sh`, sửa lệnh sai `agent-qa audit`, xử lý cảnh báo `SkillSpector AS3`, thống nhất hợp đồng `APPROVED_WITH_NOTES` giữa `/solo` và `/review`/`/ship`, đồng bộ `11 Quality Gates`, chuẩn hóa `Next Subagent` theo `AGENT_ROLES.md`, sửa `skill_router.py` (16 EN intents + lỗi stateful trong `test_skill_router_vi_eval.py`).
   - **Cập nhật (~18 skill):** Nối ~30 tool chuyên ngành đang bị "bỏ quên" vào đúng `SKILL.md` và đưa `commands/` vào phân phối.
   - **Thêm mới (4 skill):** `observability-and-chaos-qa`, `graphql-and-grpc-testing`, `localization-and-i18n-qa`, `ai-rag-and-llm-eval` (tận dụng các tool đã có sẵn trong Hub như `chaos_resilience_probe.py`, `observability_tester.py`, `cldr_l10n_verifier.py`, `ai_eval_sentinel.py`).

---

## 2. Bằng chứng thực nghiệm tại checkout hiện tại

Tất cả số liệu trong báo cáo được đo trực tiếp trên đĩa tại commit `0ae394d` (kèm thay đổi cục bộ đang mở ở `skill_router.py`, `bilingual_intent_normalizer.py`, `tests/core/test_skill_router_precision.py`):

| Hạng mục kiểm chứng | Lệnh / Công cụ đã chạy | Kết quả thực nghiệm |
|---|---|---|
| Kiểm kê file `.md` | `find skills .agent/skills -name "*.md"` | `57` `SKILL.md` chuyên môn + `46` tài liệu phụ (`26` examples, `16` references, `4` resources) + `7` `.agent/skills/*/SKILL.md` + `1` plugin mẫu = **111** (+ 14 file bridge `.claude`/`.windsurf`) |
| Schema & Policy Lint | `python3 tools/lint/validate_skills_schema.py --json` | **PASS** — `57/57` hợp lệ, `0` lỗi, `0` UTF-8 BOM |
| Va chạm mô tả (Description Collision) | `python3 tools/lint/skill_collision_guard.py --json` | **PASS** — `0` cảnh báo ở ngưỡng `0.50` / `0.75` |
| Anti-Drift Docs Linter | `python3 tools/lint/lint_ai_docs.py skills` | **PASS** — các tool/method kiểm tra được tồn tại trên đĩa |
| Security Scanner | `python3 tools/hub/skillspector.py --scan-skills --format json` | **CAUTION (risk_score=20, HIGH)** — `1` finding `AS3 (Agent Snooping)` tại `skills/10-agent-orchestration/agent-orchestration-multi-agent-optimize/SKILL.md:81` (do chuỗi `../../../.agent/skills/teamwork/SKILL.md` chứa `skills/teamwork/SKILL.md`) |
| Liên kết nội bộ `.md` & script | Script kiểm tra toàn bộ 111 file `.md` | `46/46` tài liệu phụ đã được liên kết từ `SKILL.md` cha; phát hiện **1 link Markdown gãy** (`katalon_pom.md`), **1 script không tồn tại** (`scripts/triage_failures.sh`), **1 link bị SkillSpector gắn cờ** |
| CLI `agent-qa <cmd>` | Đối chiếu với `tools/core/cli_specs.json` (143 registry / 166 commands) | `1` lệnh sai trong example (`agent-qa audit` ở `sample_audit_walkthrough.md:8`) |
| Pytest Router Precision | `python3 -m pytest -q tests/core/test_skill_router_precision.py tests/core/test_audit_skills_and_kv_sentinel.py` | **36 passed** in `5.22s` |
| Pytest Vietnamese Router Eval | `python3 -m pytest -q tests/core/test_skill_router_vi_eval.py` | **1 failed, 5 passed** — `test_vi_adjacent_tasks_keep_their_specific_routes` fail khi chạy cả suite (`'Thu thập chú thích shortcut vào sổ nợ kỹ thuật'` -> `None`), nhưng **PASS** (`0.46s`) khi chạy đơn lẻ `-k` (dấu hiệu ô nhiễm trạng thái giữa các test) |
| Benchmark Router 64 Routes | `evaluate_skill_first_trigger()` trên `SKILL_ROUTE_SPECS` | Slash `/<id>`: **64/64 (100%)** · Tiếng Việt (utterance 1): **62/64 (96.9%)** · Tiếng Anh (utterance 1): **47/64 (73.4%)**, `1` sai (`senior-code-review -> review`), `16` bị bỏ sót (`INQUIRY`) |

---

## 3. Đánh giá mức độ tận dụng (Utilization Audit)

### 3.1. Điều phối ngôn ngữ tự nhiên (Natural-Language Routing) — Điểm nghẽn lớn nhất
Dù `skills_index.json`, `skills_manifest.json` (13 profile), và `skill_utterances_registry.py` (64 route song ngữ) đã đồng bộ 100% về ID:
- **Tiếng Anh (EN) bị hụt 25% (`16/64`) ngay trên chính câu mẫu đầu tiên của registry:** Khi người dùng không truyền kèm đường dẫn file (`target_files=[]`), hàm `classify_intent()` trong `tools/core/skill_router.py` phân loại **16 câu lệnh hành động hợp lệ** thành `INQUIRY` (`is_triggered=False`). Nguyên nhân là `ACTION_PATTERNS` thiếu các động từ mở đầu phổ biến trong từ điển skill: `transform`, `benchmark`, `compile`, `stress-test`, `intercept`, `stub`, `inject`, `orchestrate`, `enforce`, `require`, `apply`, `display`, `harvest`, `record`, `persist`.
- **Xung đột tên miền giữa `skills/` và `.agent/skills/`:**
  - EN: `"review pull request diff across logic security concurrency edge cases and test coverage"` (utterance của `senior-code-review`) bị route sang `review` (`.agent/skills/review/SKILL.md`).
  - VI: `"đánh giá mã nguồn pull request về logic bảo mật..."` (utterance của `senior-code-review`) bị route nhầm sang `security-dast-sentinel` (do từ khóa `bảo mật`).
  - VI: `"tái cấu trúc mã nguồn loại bỏ nợ kỹ thuật..."` (`code-refactoring-refactor-clean`) bị rớt thành `INQUIRY`.
- **Ô nhiễm trạng thái trong router:** `test_vi_adjacent_tasks_keep_their_specific_routes` trong `tests/core/test_skill_router_vi_eval.py` pass khi chạy cô lập nhưng fail khi chạy sau `test_vi_eval_positive_all_64_slash_routes` trong cùng tiến trình Python.

### 3.2. Tận dụng kho công cụ của Hub (`tools/TOOL_CATALOG.json`)
Trong **166 công cụ** đã khai báo ở `tools/TOOL_CATALOG.json` (và đều có trong `tools/core/cli_specs.json`), có tới **108 công cụ (`65.1%`) chưa từng được nhắc đến trong bất kỳ skill `.md` nào**. Ngay cả khi loại trừ nhóm hạ tầng lõi `tools/core/` (`file_lock.py`, `cli_runtime.py`, `bump_version.py`, v.v.), vẫn còn **>35 công cụ QA chuyên ngành** bị cô lập khỏi hệ thống skill:

| Nhóm công cụ đang "nằm chờ" trên đĩa | Số lượng | Ví dụ công cụ thực tế đã có code | Skill đáng lẽ phải sử dụng nhưng chưa nối |
|---|---:|---|---|
| **API & Contract** (`tools/api/`) | 8 | `network_mock_shield.py`, `vcr_cassette_guard.py`, `contract_validator.py`, `api_drift_sentinel.py`, `spec_drift_sentinel.py`, `pairwise_generator.py`, `e2e_flow_prober.py` | `api-network-mocking-interception` (0 tool), `consumer-driven-contract-testing` (0 tool), `api-spec-to-e2e-matrix` |
| **Visual & UI Gate** (`tools/design/`) | 4 | `smart_visual_masker.py`, `visual_diff_canvas.py`, `mechanical_ui_gate.py`, `break_ui_generator.py` | `visual-regression-sentinel` (0 tool), `playwright-webapp-testing`, `tot-exploratory-testing` |
| **Self-Healing & Assertions** (`tools/heal/`) | 7 | `assertion_optimizer.py`, `ast_assertion_optimizer.py`, `auto_heal_reflexion.py`, `live_visual_healer.py`, `visual_som_helper.py`, `ci_healing_hook.py`, `heal_pr_automator.py` | `failure-autopsy-and-healing`, `self-healing-locator`, `test-driven-development` |
| **Performance, Chaos & Mobile** (`tools/perf/`) | 7 | `heap_leak_analyzer.py`, `observability_tester.py`, `chaos_resilience_probe.py`, `benchmark_perf_runner.py`, `slow_test_profiler.py`, `newman_analyzer.py`, `mobile_resilience_sentinel.py` | `web-vitals-and-performance-profiler` (0 tool), `mobile-appium-som` (0 tool), `mobile-maestro-detox-patterns` (0 tool), *(thiếu skill Chaos/Observability)* |
| **Reporting & Traceability** (`tools/report/`) | 7 | `coverage_reporter.py`, `generate_allure_report.py`, `generate_sbom.py`, `generate_test_reports.py`, `trend_analytics.py` | `e2e-testing-patterns`, `katalon-cli-runner`, `flaky-test-sentinel-and-quarantine`, `security-dast-sentinel` |
| **Transpiler, ALM & L10n** (`tools/transpiler/`, `tools/contrib/`) | 8+ | `omni_parser.py`, `omni_emitter.py`, `traffic_session_converter.py`, `generate_tc_from_story.py`, `jira_sync.py`, `tms_sync_bridge.py`, `cldr_l10n_verifier.py` | `lam-script-generator` (0 tool), `clean-pom-crafter`, `manual-qa-and-rtm-bridge`, `synthetic-test-data-generator` |
| **Skill Infra chưa tận dụng** (`tools/core/`) | 2 | `distill_skill.py` (tách `work_skill.md` / `persona_skill.md`), `session_vault.py` | Chưa có workflow nào dùng `distill_skill.py`; `auth-session-and-cookie-manager` (0 tool) chưa gọi `session_vault.py` |

### 3.3. Liên kết giữa 7 Workflow (`.agent/skills/`), Bridge (`commands/`) và 57 Skill chuyên môn
- Chỉ **8/57 (`14.0%`)** skill chuyên môn được nhắc tên tường minh trong `.agent/skills/*/SKILL.md` (`manual-qa-and-rtm-bridge`, `rbt-manual-testing`, `review-spec`, `failure-autopsy-and-healing`, `flaky-test-sentinel-and-quarantine`, `systematic-debugging`, `actor-qa-swarm`, `agent-orchestration-multi-agent-optimize`). **49/57 (`86.0%`)** skill còn lại phụ thuộc hoàn toàn vào `skill_router.py` hoặc `skill_profiles.py` để được phát hiện.
- **Độ phủ đóng gói không đồng nhất:** `commands/*.toml` (6 lệnh `/synapse-*`, có cả bí danh cũ `/ponytail-*`) không có trong `package.json -> files` và không có trong `skill_router.py`, làm đứt gãy tham chiếu của `lean-impact-scoreboard` khi cài qua npm.

---

## 4. Phân tích trùng lặp & Xác định skill thừa (Redundancy & Overlap)

Dù `skill_collision_guard.py` (chỉ kiểm tra trường `description` ở frontmatter) trả về `0` cảnh báo, phép đo độ tương đồng nội dung thân bài (`body cosine similarity`) trên toàn bộ 64 `SKILL.md` cho thấy các cụm chồng lấn thực sự sau:

| Cụm skill / lệnh | Cosine | Mức độ trùng lặp & Bằng chứng | Kết luận |
|---|---:|---|---|
| `surgical-coding-principles` <-> `lean-code-ladder` | 0.39 | `surgical-coding-principles` (64 dòng) tự khai báo *"Canonical Alias Redirect"*, toàn bộ Four Surgical Principles & Pre-Diff Self-Check đã sáp nhập vào `lean-code-ladder` (184 dòng), kể cả file ví dụ cũng đã được link từ `lean-code-ladder`. | **Thừa (Ứng viên xoá số 1)** sau khi dời phụ thuộc test hash/SkillSpector. |
| `antigravity-test-sentinel` <-> `verification-before-completion` | **0.533** | `antigravity-test-sentinel` (87 dòng) chỉ định dạng block text `> SENTINEL STATUS: VERIFIED/LOCKED`; mọi quy tắc Claim -> Evidence nằm ở `verification-before-completion` (149 dòng). | **Thừa (Ứng viên xoá/gộp số 2)** — gộp thành mục *Host Status Output* trong `verification-before-completion`. |
| `lean-impact-scoreboard` <-> `commands/synapse-gain.toml` | — | `lean-impact-scoreboard` (88 dòng) chỉ hiển thị bảng số benchmark 39-task tĩnh và tự chuyển hướng sang `commands/synapse-gain.toml` (`/synapse-gain`). Không tạo ra kiểm chứng code/test độc lập. | **Thừa ở tầng Skill (Ứng viên xoá/chuyển về `docs/` số 3)**. |
| `failure-autopsy-and-healing` <-> `agentless-qa-repair` <-> `self-healing-locator` | 0.425–0.484 | Cả 3 nằm cùng domain `06-healing-and-resilience`. `agentless-qa-repair` và `self-healing-locator` (62 dòng, 0 code snippet) đều ghi `Canonical Delegation` về `failure-autopsy-and-healing`. | **Chồng lấn vừa** — giữ `failure-autopsy-and-healing` làm đầu mối chính; hợp nhất `agentless-qa-repair` (chế độ patch 3 pha) và `self-healing-locator` (AOM subtree diff) thành sub-workflow hoặc `references/` nếu không tách CLI riêng. |
| `clean-pom-crafter` <-> `lam-script-generator` | 0.442 | `lam-script-generator` chỉ dài 66 dòng, không có code snippet, `cli_tool=False` (dù `tools/contrib/generate_tc_from_story.py` đã tồn tại), nội dung thực chất là bước handoff sau khi tạo Page Class. | **Rất mỏng** — nếu không nối `generate_tc_from_story.py` + `testcase_transpiler.py`, nên gộp vào `clean-pom-crafter`. |
| `e2e-testing-patterns` <-> `playwright-webapp-testing` | 0.38 | `playwright-webapp-testing` chỉ dài 67 dòng (`deleg=True`, 0 code snippet), chỉ nói về vòng đời server `with_server.py`. | **Rất mỏng** — nên gộp vào `e2e-testing-patterns` (hoặc mở rộng thành Playwright runner playbook gắn `agent_runner.py` & `mechanical_ui_gate.py`). |
| `senior-code-review` <-> `.agent/skills/review` <-> `.agent/skills/ship` | 0.442–0.545 | `senior-code-review` (chuyên môn) và `/review` (workflow) dùng chung 6-pillar & 4-Angle `simplify`, dẫn tới xung đột định tuyến EN/VI. | **Cần giữ cả 2 nhưng phân tách ranh giới cứng:** `/review` là closed-loop receipt auditor (`--plan`/`--strict-solo`); `senior-code-review` là PR/onboarding explainer thuần kỹ thuật. |
| `commands/synapse-*.toml` (6 file) <-> `08-code-quality/*` | — | `synapse-audit`, `synapse-debt`, `synapse-gain`, `synapse-ladder`, `synapse-review` là prompt TOML song song với 5 skill trong `08-code-quality`, không được đóng gói npm. | **Dọn đồng bộ:** Hoặc đóng gói `commands/` như adapter cho Gemini CLI, hoặc loại bỏ bản sao trùng lặp. |

---

## 5. Đánh giá chi tiết chất lượng nội dung & Các lỗi cụ thể cần sửa

### 5.1. Điểm mạnh nổi bật trên codebase hiện tại
- **Tính kỷ luật chống giả mạo (Truth Anchor):** Các skill trọng yếu (`web-agent-gym-benchmarking`, `mipro-prompt-compiler`, `qa-aci-interface`, `web-vitals-and-performance-profiler`, `backend-load-and-stress-patterns`, `katalon-cli-runner`, `playwright-live-interaction`) đều đã chuyển sang cơ chế **fail-closed**: tách rạch ròi `SIMULATED_ONLY`/`SCREENED_ONLY` với `APPROVED`, cấm khởi tạo duration = `0`, cấm `pkill` toàn máy, yêu cầu `toHaveCount(1)` và đóng PID/PGID theo từng lượt chạy.
- **Chuẩn hóa cấu trúc & trích dẫn:** `57/57` skill chuyên môn tuân thủ đủ 5 mục (`1. Trigger & Activation`, `2. Non-Goals & Boundary Constraints`, `3. Ordered Execution Workflow`, `4. Verification Points & DoD`, `5. Handoff Protocol`), đầy đủ license header MIT của **Thế Vị (@TeeVee98)**, và `46/46` file phụ đã được trỏ đúng từ `SKILL.md` cha.
- **Tính hoàn chỉnh của 7 workflow `.agent/skills/`:** Rất sắc nét về quy trình closed-loop (`/super-plan` -> `/solo --from-plan` -> `/review` -> `/ship`, `/manual`, `/debug`, `/teamwork`), gắn chặt HMAC receipt và Scope Guard.

### 5.2. 10 Lỗi & Bất nhất thực tế đang tồn tại trên đĩa
1. **Link Markdown gãy:** `skills/01-web-automation/clean-pom-crafter/references/katalon_pom.md` trỏ tới `../../../katalon/katalon-cli-runner/SKILL.md` (đường dẫn cấu trúc 1 cấp cũ) -> **không tồn tại** (đúng phải là `../../katalon-cli-runner/SKILL.md`).
2. **Script không tồn tại:** `skills/06-healing-and-resilience/failure-autopsy-and-healing/SKILL.md:94` hướng dẫn chạy `scripts/triage_failures.sh` -> **file không tồn tại** trên repo.
3. **Lệnh CLI không tồn tại trong ví dụ:** `skills/08-code-quality/repo-quality-audit/examples/sample_audit_walkthrough.md:8` ghi `agent-qa audit . --output REPO_QUALITY_AUDIT.md`, nhưng `audit` **không có trong `tools/core/cli_specs.json`** (lệnh đúng là `agent-qa analyze` / `python3 tools/core/analyze_project.py`).
4. **Cảnh báo bảo mật SkillSpector AS3:** `skills/10-agent-orchestration/agent-orchestration-multi-agent-optimize/SKILL.md:81` chứa link `../../../.agent/skills/teamwork/SKILL.md`, kích hoạt quy tắc `AS3 (Agent Snooping, HIGH, risk_score=20)` trong `tools/hub/skillspector.py` vì khớp chuỗi con `skills/teamwork/SKILL.md`.
5. **Mâu thuẫn chính sách đóng việc giữa `/solo` và `/review`/`/ship`:** `.agent/skills/solo/SKILL.md:145` cho phép bàn giao khi `/review` trả `APPROVED_WITH_NOTES` (với `must_fix == 0`), trong khi `.agent/skills/review/SKILL.md:83,88` và `.agent/skills/ship/SKILL.md:56` quy định `APPROVED_WITH_NOTES` có `Ship eligible? = No`.
6. **Sai số lượng Quality Gates:** `skills/08-code-quality/repo-quality-audit/SKILL.md:98` và `skills/10-agent-orchestration/persistent-planning-files/examples/task_plan_example.md:35` ghi *"10 Quality Gates"*, trong khi `tools/core/gates/` thực tế có **11 gate** (`gate_01_utf8.py` .. `gate_11_token_reduction.py`).
7. **Tên file ADR không nhất quán:** `skills/02-test-design/architecture-decision-records/SKILL.md` dùng 3 mẫu khác nhau trong cùng một file: `docs/adr/ADR-XXXX-<title>.md` (dòng 64), `docs/adr/NNNN-*.md` (dòng 109), và `docs/adr/ADR-xxxx-*.md` (dòng 111), trong khi `docs/adr/` thực tế dùng `ADR-00XX-<slug>.md`.
8. **Vai trò `Next Subagent` không đồng bộ với `docs/reference/AGENT_ROLES.md`:** `AGENT_ROLES.md` chỉ định nghĩa 6 vai trò (`orchestrator`, `live-explorer`, `pom-crafter`, `test-runner`, `failure-analyst`, `quality-gatekeeper`), nhưng nhiều skill chuyên môn tự đặt role ngoài danh sách như `api-engineer`, `perf-engineer`, `test-designer`, hoặc viết thành câu văn dài thay vì mã role. (Bản thân `AGENT_ROLES.md` cũng đang cũ: ghi `14 Universal Invariants` và `Circuit Breaker after 3 consecutive failures` thay vì 17 Invariants / 2 lần theo `AGENTS.md`).
9. **Không đồng nhất schema trong `.agent/skills/`:** `review/SKILL.md`, `solo/SKILL.md`, và `super-plan/SKILL.md` không theo chuẩn 5 mục `## 1..5` (khác với `debug`, `manual`, `ship`, `teamwork`) và chứa các block code không gắn `<!-- classification: illustrative -->` (`solo` có 9 block).
10. **Metadata phiên bản & CLI fallback cũ:** `tools/core/cli.py:145,156` in fallback `56 Standardized Skills | 9 Subagent Swarm Profiles` (thực tế: `57` skills, `13` profiles, `6` roles); `SKILL.md` trong `skills/` dùng lẫn lộn `version` `1.0.0` (32 skill), `1.1.0` (3), `2.0.0` (25), `2.1.0` (3), `3.2.0` (1) mà không phản ánh cùng chuẩn schema hiện hành.

---

## 6. Thang điểm & Bảng chấm điểm toàn bộ 65 `SKILL.md`

### Thang điểm đánh giá (Tổng 10.0 điểm = 4 trục)
- **P — Phạm vi & Giá trị riêng (`0–2.5`):** Mức độ độc lập, ranh giới rõ với sibling skills, không trùng lặp dư thừa.
- **H — Tính thực thi & Gắn Tool (`0–3.0`):** Hướng dẫn từng bước rõ ràng, ví dụ chuẩn xác, và khả năng nối trực tiếp vào CLI/tool thực tế của Hub (`2.5–3.0` khi gắn tool & flag chuẩn; `1.5–2.0` nếu chỉ có pattern code/template mà bỏ quên tool Hub).
- **K — Khả năng kiểm chứng & Truth Anchor (`0–2.5`):** DoD đo đếm được, xử lý fail-closed/ca biên/negative rõ, không cho phép fake pass.
- **C — Vệ sinh cấu trúc & Liên kết (`0–2.0`):** Đủ 5 mục chuẩn, frontmatter & policy nhất quán, 0 link gãy, `Next Subagent` hợp lệ, tài liệu phụ liên kết đầy đủ.

---

### 6.1. Nhóm `01-web-automation` (11 skills — Trung bình: 8.2 / 10)

| Skill ID | Dòng / Từ | Tool Hub | Điểm (P/H/K/C) | Tổng | Đề xuất | Nhận xét & Bằng chứng cụ thể |
|---|---:|:---:|---|---:|---|---|
| [auth-session-and-cookie-manager](../../skills/01-web-automation/auth-session-and-cookie-manager/SKILL.md) | 167 / 932 | Không | 2.5 / 2.0 / 2.0 / 2.0 | **8.5** | **Cập nhật** | Đã có `.auth/<runId>/` cách ly theo UUID và kiểm tra thu hồi phiên; thiếu liên kết tới `tools/core/session_vault.py`. |
| [bats-testing-patterns](../../skills/01-web-automation/bats-testing-patterns/SKILL.md) | 171 / 729 | Không | 2.5 / 2.0 / 2.0 / 2.0 | **8.5** | **Giữ** | Mẫu BATS TAP, mock CLI hủy diệt và sandbox subshell rõ ràng; phù hợp skill thuần framework. |
| [clean-pom-crafter](../../skills/01-web-automation/clean-pom-crafter/SKILL.md) | 146 / 1230 | Có (1) | 2.0 / 2.5 / 2.5 / 1.5 | **8.5** | **Sửa** | Trụ cột kiến trúc 6 tầng locator & Clean POM; file phụ `references/katalon_pom.md` bị **link gãy** `../../../katalon/katalon-cli-runner/SKILL.md`. |
| [e2e-testing-patterns](../../skills/01-web-automation/e2e-testing-patterns/SKILL.md) | 206 / 951 | Có (1) | 2.0 / 2.5 / 2.5 / 2.0 | **9.0** | **Giữ** | Đầy đủ test pyramid, storageState, concurrency race, shard matrix; có thể nhận bàn giao phần server lifecycle từ `playwright-webapp-testing`. |
| [katalon-cli-runner](../../skills/01-web-automation/katalon-cli-runner/SKILL.md) | 177 / 916 | Có (1) | 2.5 / 2.5 / 2.5 / 2.0 | **9.5** | **Giữ** | Đã sửa sạch lỗi `pkill` thành `-PGID` / `taskkill /PID /T /F` theo run; đầy đủ KRE dual-mode & pre-flight UTF-8 BOM. |
| [lam-script-generator](../../skills/01-web-automation/lam-script-generator/SKILL.md) | 66 / 511 | Không | 1.0 / 1.0 / 1.5 / 1.5 | **5.0** | **Gộp / Cập nhật** | Quá mỏng (66 dòng, 0 code snippet, `cli_tool=False`), chủ yếu chuyển hướng sang `clean-pom-crafter`. Chưa nối `tools/contrib/generate_tc_from_story.py`. |
| [mobile-appium-som](../../skills/01-web-automation/mobile-appium-som/SKILL.md) | 137 / 898 | Không | 2.5 / 2.0 / 2.0 / 2.0 | **8.5** | **Cập nhật** | Screen Object Model Android/iOS tốt; có thể nối thêm `tools/perf/mobile_resilience_sentinel.py` cho kiểm thử ngắt mạng/pin/xoay màn hình. |
| [mobile-maestro-detox-patterns](../../skills/01-web-automation/mobile-maestro-detox-patterns/SKILL.md) | 128 / 645 | Không | 2.5 / 2.0 / 2.0 / 2.0 | **8.5** | **Cập nhật** | Flow Maestro & Detox React Native tách bạch tốt; thiếu kết nối với `mobile_resilience_sentinel.py`. |
| [playwright-live-interaction](../../skills/01-web-automation/playwright-live-interaction/SKILL.md) | 115 / 892 | Có (`agent-qa`) | 2.5 / 2.5 / 2.5 / 2.0 | **9.5** | **Giữ** | Đã sửa ngưỡng `toHaveCount(1)` bắt buộc thay vì `count() > 0`; kèm 4 tài liệu tham chiếu recipe/AOM đầy đủ. |
| [playwright-webapp-testing](../../skills/01-web-automation/playwright-webapp-testing/SKILL.md) | 67 / 621 | Có (1) | 1.0 / 1.5 / 2.0 / 1.5 | **6.0** | **Gộp / Mở rộng** | Chỉ dài 67 dòng, đóng vai trò wrapper quanh `with_server.py`; nên gộp vào `e2e-testing-patterns` hoặc bổ sung `mechanical_ui_gate.py`. |
| [web-agent-gym-benchmarking](../../skills/01-web-automation/web-agent-gym-benchmarking/SKILL.md) | 118 / 680 | Có (1) | 2.5 / 2.5 / 2.5 / 1.5 | **9.0** | **Giữ** | Đã tách bạch `SIMULATED_ONLY` vs `live_observed` fail-closed trên `browsergym_eval.py`; DoD và sơ đồ khớp code thật. |

### 6.2. Nhóm `02-test-design` (6 skills — Trung bình: 8.8 / 10)

| Skill ID | Dòng / Từ | Tool Hub | Điểm (P/H/K/C) | Tổng | Đề xuất | Nhận xét & Bằng chứng cụ thể |
|---|---:|:---:|---|---:|---|---|
| [architecture-decision-records](../../skills/02-test-design/architecture-decision-records/SKILL.md) | 111 / 554 | Không | 2.5 / 1.5 / 2.0 / 1.5 | **7.5** | **Sửa / Cập nhật** | Đã bổ sung mục `Consequences` đầy đủ; cần đồng nhất mẫu tên file (`ADR-XXXX` vs `NNNN` vs `ADR-xxxx`) và nối `tools/design/plan_harvester.py`. |
| [gherkin-to-suite](../../skills/02-test-design/gherkin-to-suite/SKILL.md) | 166 / 1090 | Có (1) | 2.5 / 3.0 / 2.5 / 1.5 | **9.5** | **Giữ** | Hợp đồng IR, tham số, mã lỗi coverage và `gherkin_suite.py` rất chặt chẽ (`test-designer` trong Handoff chưa có trong `AGENT_ROLES.md`). |
| [manual-qa-and-rtm-bridge](../../skills/02-test-design/manual-qa-and-rtm-bridge/SKILL.md) | 207 / 1773 | Có (3) | 2.5 / 3.0 / 2.5 / 1.5 | **9.5** | **Giữ** | Quy trình ISO 29119-2/3, exit report, automation rubric và ALM/bug reporter đầy đủ; bổ sung nối `jira_sync.py`/`tms_sync_bridge.py` nếu cần. |
| [rbt-manual-testing](../../skills/02-test-design/rbt-manual-testing/SKILL.md) | 288 / 2966 | Có (5) | 2.5 / 3.0 / 2.5 / 1.5 | **9.5** | **Giữ** | Skill dài và đầy đủ nhất Hub (2966 từ), thống nhất hợp đồng bảng 12/13 cột, 25-field checklist, RPN, Q&A log, `.xlsx` export, TMMi. |
| [review-spec](../../skills/02-test-design/review-spec/SKILL.md) | 122 / 985 | Có (1) | 2.5 / 2.5 / 2.5 / 1.5 | **9.0** | **Giữ** | Đã đồng bộ bảng 5 trục Automation-ready vs BRD của `goldfish_review.py` và rubric `APPROVED`/`BLOCKED`/`REVISE`. |
| [tot-exploratory-testing](../../skills/02-test-design/tot-exploratory-testing/SKILL.md) | 113 / 683 | Có (1) | 2.0 / 2.5 / 2.0 / 1.5 | **8.0** | **Cập nhật** | Có `tot_exploratory_tester.py`; nên nối thêm `tools/design/break_ui_generator.py` cho nhánh Boundary Chaos và đồng bộ role `test-designer`. |

### 6.3. Nhóm `03-api-and-contracts`, `04-performance-and-load`, `05-security-and-compliance` (8 skills — Trung bình: 9.0 / 10)

| Skill ID | Dòng / Từ | Tool Hub | Điểm (P/H/K/C) | Tổng | Đề xuất | Nhận xét & Bằng chứng cụ thể |
|---|---:|:---:|---|---:|---|---|
| [api-network-mocking-interception](../../skills/03-api-and-contracts/api-network-mocking-interception/SKILL.md) | 215 / 975 | Không | 2.5 / 2.0 / 2.0 / 1.5 | **8.0** | **Cập nhật** | 6 pattern Playwright `page.route`/CDP/chaos rất hay, nhưng không hề nhắc tới `tools/api/network_mock_shield.py` & `vcr_cassette_guard.py`. |
| [api-spec-to-e2e-matrix](../../skills/03-api-and-contracts/api-spec-to-e2e-matrix/SKILL.md) | 142 / 963 | Có (2) | 2.5 / 2.5 / 2.0 / 1.5 | **8.5** | **Cập nhật** | Gắn `generate_api_matrix.py`, `export-postman`, `analyze-newman`; chưa tận dụng `pairwise_generator.py` & `traffic_session_converter.py`. |
| [consumer-driven-contract-testing](../../skills/03-api-and-contracts/consumer-driven-contract-testing/SKILL.md) | 197 / 978 | Không | 2.5 / 2.0 / 2.5 / 1.5 | **8.5** | **Cập nhật** | Chặn URL nội bộ không phân giải được và `{ ... }` cắt ngắn rất tốt; bỏ quên `tools/api/contract_validator.py` & `api_drift_sentinel.py`. |
| [backend-load-and-stress-patterns](../../skills/04-performance-and-load/backend-load-and-stress-patterns/SKILL.md) | 164 / 1271 | Có (3) | 2.5 / 2.5 / 2.5 / 1.5 | **9.0** | **Giữ** | `k6_analyzer.py` đã kiểm tra `p(95)`/`p(99)` thiếu -> báo vi phạm (không còn đọc thành 0ms); có `references/performance_test_plan_29119.md`. |
| [web-vitals-and-performance-profiler](../../skills/04-performance-and-load/web-vitals-and-performance-profiler/SKILL.md) | 217 / 1171 | Không | 2.5 / 2.0 / 2.5 / 1.5 | **8.5** | **Cập nhật** | Pattern B đã sửa fail-closed (`UNMEASURED_INP` khi `observedCount === 0`); nên nối `tools/perf/heap_leak_analyzer.py` để phủ cả memory leak JS. |
| [security-dast-sentinel](../../skills/05-security-and-compliance/security-dast-sentinel/SKILL.md) | 191 / 1468 | Có (6) | 2.5 / 3.0 / 2.5 / 2.0 | **10.0** | **Giữ** | Chuẩn mực: ledger phủ bề mặt tấn công, Passive vs Active, allowlist guard, ASVS/CVSS/compliance và 2 tài liệu tham chiếu AI-LLM & Attack Classes. |
| [skillspector-security-guard](../../skills/05-security-and-compliance/skillspector-security-guard/SKILL.md) | 103 / 655 | Có (`synapse`) | 2.5 / 2.5 / 2.5 / 2.0 | **9.5** | **Giữ** | Rõ 17 nhóm vector đe dọa, phân biệt static vs runtime enforcement (`not_checked`), gắn `synapse skillspector`. |
| [wcag-audit-patterns](../../skills/05-security-and-compliance/wcag-audit-patterns/SKILL.md) | 237 / 1454 | Có (2) | 2.5 / 3.0 / 2.5 / 2.0 | **10.0** | **Giữ** | Kết hợp axe-core, keyboard trap, WCAG 2.5.8 target size, AOM snapshot, `wcag_audit.py` và xuất VPAT 2.5. |

### 6.4. Nhóm `06-healing-and-resilience` (9 skills — Trung bình: 8.3 / 10)

| Skill ID | Dòng / Từ | Tool Hub | Điểm (P/H/K/C) | Tổng | Đề xuất | Nhận xét & Bằng chứng cụ thể |
|---|---:|:---:|---|---:|---|---|
| [agentless-qa-repair](../../skills/06-healing-and-resilience/agentless-qa-repair/SKILL.md) | 123 / 746 | Có (2) | 1.5 / 2.5 / 2.0 / 2.0 | **8.0** | **Cân nhắc gộp** | Quy trình 3 pha gắn `agentless_patcher.py` rõ; trùng ranh giới với `failure-autopsy-and-healing` (tự ghi Canonical Delegation). |
| [antigravity-test-sentinel](../../skills/06-healing-and-resilience/antigravity-test-sentinel/SKILL.md) | 87 / 617 | Có (1) | 0.5 / 1.5 / 2.0 / 1.5 | **5.5** | **Xoá / Gộp** | Cosine `0.533` với `verification-before-completion`; giá trị duy nhất là format header `SENTINEL STATUS:` — nên gộp thành 1 mục trong skill cha. |
| [failure-autopsy-and-healing](../../skills/06-healing-and-resilience/failure-autopsy-and-healing/SKILL.md) | 118 / 911 | Có (1) | 2.0 / 2.5 / 2.0 / 1.5 | **8.0** | **Sửa / Cập nhật** | Trụ cột triage & healing; dòng 94 tham chiếu **`scripts/triage_failures.sh` không tồn tại**; chưa nhắc `auto_heal_reflexion.py` & `live_visual_healer.py`. |
| [flaky-test-sentinel-and-quarantine](../../skills/06-healing-and-resilience/flaky-test-sentinel-and-quarantine/SKILL.md) | 162 / 1192 | Có (1) | 2.5 / 2.5 / 2.5 / 2.0 | **9.5** | **Giữ** | Công thức chấm điểm flakiness $N=5$ đầy đủ, vòng đời quarantine -> graduate và `flaky_detector.py`. |
| [self-healing-locator](../../skills/06-healing-and-resilience/self-healing-locator/SKILL.md) | 62 / 481 | Có (1) | 1.5 / 1.5 / 2.0 / 2.0 | **7.0** | **Cập nhật / Gộp** | Chỉ 62 dòng, 0 code snippet; chưa gắn `visual_som_helper.py` hay `live_visual_healer.py` dù nói về AOM diffing. |
| [systematic-debugging](../../skills/06-healing-and-resilience/systematic-debugging/SKILL.md) | 155 / 1357 | Có (5) | 2.0 / 3.0 / 2.5 / 2.0 | **9.5** | **Giữ** | Luật Sắt 4 pha cực kỳ chặt, nối 5 tool Hub (`pinpoint_failure`, `auto_heal`, `cache_resolver`, `flaky_detector`, `bug_reporter`). |
| [test-driven-development](../../skills/06-healing-and-resilience/test-driven-development/SKILL.md) | 160 / 1259 | Có (2) | 2.0 / 2.5 / 2.5 / 2.0 | **9.0** | **Giữ** | Thực thi RED-GREEN-REFACTOR gắn `infer_linter.py` & `micro_mutator.py`; có thể nối thêm `assertion_optimizer.py`. |
| [verification-before-completion](../../skills/06-healing-and-resilience/verification-before-completion/SKILL.md) | 149 / 1260 | Có (3) | 2.5 / 2.5 / 2.5 / 2.0 | **9.5** | **Giữ** | Nên là skill chuẩn duy nhất cho DoD & Evidence Gate (sau khi hấp thụ `antigravity-test-sentinel`). |
| [visual-regression-sentinel](../../skills/06-healing-and-resilience/visual-regression-sentinel/SKILL.md) | 150 / 934 | Không | 2.5 / 2.0 / 2.0 / 2.0 | **8.5** | **Cập nhật** | Anti-flake masking Playwright tốt; bỏ quên 3 tool trực quan có sẵn (`smart_visual_masker.py`, `visual_diff_canvas.py`, `mechanical_ui_gate.py`). |

### 6.5. Nhóm `07-data-and-state` (3 skills — Trung bình: 9.2 / 10)

| Skill ID | Dòng / Từ | Tool Hub | Điểm (P/H/K/C) | Tổng | Đề xuất | Nhận xét & Bằng chứng cụ thể |
|---|---:|:---:|---|---:|---|---|
| [db-state-verifier-and-seeder](../../skills/07-data-and-state/db-state-verifier-and-seeder/SKILL.md) | 195 / 933 | Có (1) | 2.5 / 2.5 / 2.5 / 1.5 | **9.0** | **Giữ** | Bao phủ SQL, MongoDB, Redis với teardown tự động và `db_sandbox.py` (rollback, snapshot, taint audit). |
| [file-and-report-validator](../../skills/07-data-and-state/file-and-report-validator/SKILL.md) | 170 / 855 | Có (1) | 2.5 / 2.5 / 2.5 / 2.0 | **9.5** | **Giữ** | Playwright download, openpyxl, CSV >100k dòng streaming key oracle, PDF & `etl_data_reconciler.py --gate`. |
| [synthetic-test-data-generator](../../skills/07-data-and-state/synthetic-test-data-generator/SKILL.md) | 244 / 1204 | Có (2) | 2.5 / 2.5 / 2.5 / 1.5 | **9.0** | **Giữ** | Sinh dữ liệu động idempotent, boundary Unicode, CLDR l10n (`cldr_l10n_verifier.py` qua `agent-qa cldr`); cần tách phần L10n sâu sang skill riêng. |

### 6.6. Nhóm `08-code-quality` (8 skills — Trung bình: 7.8 / 10)

| Skill ID | Dòng / Từ | Tool Hub | Điểm (P/H/K/C) | Tổng | Đề xuất | Nhận xét & Bằng chứng cụ thể |
|---|---:|:---:|---|---:|---|---|
| [code-refactoring-refactor-clean](../../skills/08-code-quality/code-refactoring-refactor-clean/SKILL.md) | 98 / 618 | Có (`agent-qa`) | 2.0 / 2.0 / 2.0 / 2.0 | **8.0** | **Cập nhật** | Rõ ranh giới behavior-preserving vs ladder; còn rớt `INQUIRY` khi test câu VI trong router. |
| [graphify-impact-analyzer](../../skills/08-code-quality/graphify-impact-analyzer/SKILL.md) | 142 / 853 | Có (1) | 2.5 / 2.5 / 2.0 / 2.0 | **9.0** | **Giữ** | Blast radius AST via `test_impact.py` & `graphify`; rất hữu ích cho CI scoping. |
| [lean-code-ladder](../../skills/08-code-quality/lean-code-ladder/SKILL.md) | 184 / 1703 | Có (4) | 2.5 / 3.0 / 2.5 / 2.0 | **10.0** | **Giữ** | Canonical owner cho cả 7-Rung Ladder lẫn Four Surgical Principles + Pre-Diff Self-Check, nối 4 sensor `infer_linter`, `test_impact`, `micro_mutator`. |
| [lean-impact-scoreboard](../../skills/08-code-quality/lean-impact-scoreboard/SKILL.md) | 88 / 713 | Có (`agent-qa`) | 0.5 / 1.5 / 2.0 / 1.5 | **5.5** | **Xoá / Chuyển về `docs/`** | Trùng `commands/synapse-gain.toml` (`/synapse-gain`, vốn chưa được đóng gói trong `package.json`); chỉ hiển thị số liệu benchmark 39-task tĩnh. |
| [repo-quality-audit](../../skills/08-code-quality/repo-quality-audit/SKILL.md) | 121 / 791 | Có (3) | 2.5 / 2.5 / 2.0 / 1.0 | **8.0** | **Sửa** | Nối `analyze_project.py`, `verify_all.py`, `debt_harvester.py`; **2 lỗi cần sửa:** dòng 98 ghi `10 Quality Gates` (thực tế 11) và `examples/sample_audit_walkthrough.md:8` dùng lệnh sai **`agent-qa audit`**. |
| [senior-code-review](../../skills/08-code-quality/senior-code-review/SKILL.md) | 165 / 1275 | Có (2) | 2.0 / 2.5 / 2.5 / 2.0 | **9.0** | **Cập nhật** | Kết hợp 6-pillar, 4-Angle `simplify`, HumanizeLinter, 5-Section Onboarding Brief & 4-Tier Lead Verdict; cần sửa xung đột routing với `/review` và `security-dast-sentinel`. |
| [surgical-coding-principles](../../skills/08-code-quality/surgical-coding-principles/SKILL.md) | 64 / 483 | Có (2) | 0.5 / 1.0 / 1.5 / 1.5 | **4.5** | **Xoá (sau 1 chu kỳ)** | Vỏ redirect 64 dòng toàn bộ sang `lean-code-ladder`. Cần chuyển test hash trong `tests/core/test_audit_skills_and_kv_sentinel.py` trước khi gỡ hẳn. |
| [technical-debt-harvester](../../skills/08-code-quality/technical-debt-harvester/SKILL.md) | 120 / 628 | Có (1) | 2.0 / 2.5 / 2.0 / 2.0 | **8.5** | **Giữ** | Gắn `debt_harvester.py`; có 2 ví dụ ledger đầu ra cụ thể. |

### 6.7. Nhóm `09-ci-and-devops`, `10-agent-orchestration`, `11-ai-and-prompting` (12 skills — Trung bình: 8.6 / 10)

| Skill ID | Dòng / Từ | Tool Hub | Điểm (P/H/K/C) | Tổng | Đề xuất | Nhận xét & Bằng chứng cụ thể |
|---|---:|:---:|---|---:|---|---|
| [github-actions-templates](../../skills/09-ci-and-devops/github-actions-templates/SKILL.md) | 120 / 572 | Không | 2.0 / 2.0 / 2.0 / 2.0 | **8.0** | **Cập nhật** | Pin commit SHA 40 ký tự chống supply-chain tốt, có 2 template `.yml`; nên chèn bước chạy `verify_all.py` & `skillspector --strict`. |
| [gitlab-ci-templates](../../skills/09-ci-and-devops/gitlab-ci-templates/SKILL.md) | 126 / 564 | Không | 2.0 / 2.0 / 2.0 / 2.0 | **8.0** | **Cập nhật** | Shard matrix Playwright & JMeter cho GitLab; có 2 template `.yml`; thiếu bước nối Quality Gate của Hub. |
| [jenkins-pipeline-templates](../../skills/09-ci-and-devops/jenkins-pipeline-templates/SKILL.md) | 146 / 626 | Không | 2.0 / 2.0 / 2.0 / 2.0 | **8.0** | **Cập nhật** | Declarative Jenkinsfile + cleanup workspace; nên tích hợp bước `verify_all.py`. |
| [actor-qa-swarm](../../skills/10-agent-orchestration/actor-qa-swarm/SKILL.md) | 127 / 684 | Có (1) | 2.5 / 2.5 / 2.0 / 2.0 | **9.0** | **Giữ** | Giao thức mailbox bất đồng bộ `autogen_qa_broker.py` + cơ chế dead-letter rõ ràng. |
| [agent-orchestration-multi-agent-optimize](../../skills/10-agent-orchestration/agent-orchestration-multi-agent-optimize/SKILL.md) | 138 / 833 | Có (2) | 2.0 / 2.5 / 2.0 / 1.0 | **7.5** | **Sửa** | Lập lịch LPT & token budget tốt, nhưng dòng 81 liên kết `../../../.agent/skills/teamwork/SKILL.md` làm **SkillSpector báo lỗi HIGH (`AS3 Agent Snooping`)**. |
| [event-stream-qa-orchestrator](../../skills/10-agent-orchestration/event-stream-qa-orchestrator/SKILL.md) | 126 / 641 | Có (1) | 2.5 / 2.5 / 2.0 / 2.0 | **9.0** | **Giữ** | Timeline bất biến SHA-256 hash chaining qua `qa_event_stream.py`. |
| [persistent-planning-files](../../skills/10-agent-orchestration/persistent-planning-files/SKILL.md) | 165 / 1521 | Có (4) | 2.5 / 2.5 / 2.5 / 1.5 | **9.0** | **Sửa (ví dụ)** | 3-file working memory + `decision_log.py --audit --strict`; `examples/task_plan_example.md:35` ghi nhầm `10 Quality Gates` (thực tế 11). |
| [qa-memory-os](../../skills/10-agent-orchestration/qa-memory-os/SKILL.md) | 161 / 1093 | Có (2) | 2.5 / 2.5 / 2.0 / 2.0 | **9.0** | **Giữ** | Kiến trúc 3 tầng Core/Recall/Archival SQLite (`test_memory_os.py`) + `brain_indexer.py` + GC teardown. |
| [meta-prompt-crafter](../../skills/11-ai-and-prompting/meta-prompt-crafter/SKILL.md) | 166 / 1358 | Không | 2.0 / 2.0 / 1.5 / 2.0 | **7.5** | **Giữ** | Khung thiết kế prompt cho Text/Image/Coding AI; thiên về phương pháp luận, thiếu kiểm chứng định lượng tự động. |
| [mipro-prompt-compiler](../../skills/11-ai-and-prompting/mipro-prompt-compiler/SKILL.md) | 117 / 694 | Có (5) | 2.5 / 2.5 / 2.5 / 2.0 | **9.5** | **Cập nhật** | Đã tách bạch `SCREENED_ONLY` / `UNMEASURED` vs `MEASURED` fail-closed; nên tách phần RAG/NIST AI RMF (`agent-qa ai-eval`) ra thành skill riêng. |
| [qa-aci-interface](../../skills/11-ai-and-prompting/qa-aci-interface/SKILL.md) | 118 / 698 | Có (1) | 2.5 / 2.5 / 2.5 / 2.0 | **9.5** | **Giữ** | Đã phân biệt chuẩn `ast_parser`/`json_parser`/`node_check` (`SYNTAX_VALID`) vs `bracket_balance_only` (`BRACKET_BALANCE_ONLY`) trong `swe_qa_aci.py`. |
| [token-and-context-optimizer](../../skills/11-ai-and-prompting/token-and-context-optimizer/SKILL.md) | 126 / 854 | Có (3) | 2.5 / 2.5 / 2.0 / 2.0 | **9.0** | **Giữ** | Sparse retrieval, `distill_log.py`, KV-cache prefix, `context_slicer.py` rõ ràng và bám sát quy tắc Hub. |

### 6.8. Nhóm Workflow `.agent/skills/` (7 skills — Trung bình: 8.9 / 10) & Plugin mẫu (1 skill — 8.0 / 10)

| Skill ID | Dòng / Từ | Cấu trúc `## 1..5` | Điểm (P/H/K/C) | Tổng | Đề xuất | Nhận xét & Bằng chứng cụ thể |
|---|---:|:---:|---|---:|---|---|
| [/super-plan](../../.agent/skills/super-plan/SKILL.md) | 109 / 1549 | Không | 2.5 / 3.0 / 2.5 / 1.0 | **9.0** | **Cập nhật** | Quy trình 5 giai đoạn Risk-Routing, Research, DAG, 12-Mutant & `/solo --from-plan` cực mạnh; chưa theo chuẩn `## 1..5` và thiếu tag `illustrative`. |
| [/solo](../../.agent/skills/solo/SKILL.md) | 146 / 1552 | Không | 2.5 / 3.0 / 2.5 / 1.0 | **9.0** | **Sửa** | 4-pillar Red/Green/Mutation/Purple + `--from-plan` rất sâu; **dòng 145 mâu thuẫn với `/review` & `/ship`** về `APPROVED_WITH_NOTES`, và có 9 block code chưa gắn `illustrative`. |
| [/review](../../.agent/skills/review/SKILL.md) | 115 / 1194 | Không | 2.5 / 3.0 / 2.5 / 1.5 | **9.5** | **Cập nhật** | 7-layer closed-loop auditor, ma trận `normal` vs `--strict`, kiểm tra stale receipt rất chặt; cần chuẩn hóa mục `## 1..5`. |
| [/debug](../../.agent/skills/debug/SKILL.md) | 97 / 639 | Có | 2.5 / 2.5 / 2.5 / 1.5 | **9.0** | **Giữ** | Kết nối tốt `pinpoint_failure`, `cache_resolver`, `flaky_detector`, `solo_runner --red/--green/--purple`; còn lệ thuộc CWD target khi test ở repo ngoài (đã có commit `5a88db0` hỗ trợ). |
| [/manual](../../.agent/skills/manual/SKILL.md) | 77 / 614 | Có | 2.5 / 2.5 / 2.5 / 1.5 | **9.0** | **Giữ** | Kết hợp tốt `goldfish_review --mode brd`, `checklist_query`, `super_plan --profile manual`, `solo --profile manual`, `senior_code_review --profile manual`. |
| [/ship](../../.agent/skills/ship/SKILL.md) | 89 / 648 | Có | 2.5 / 2.5 / 2.5 / 1.5 | **9.0** | **Giữ** | Cổng snapshot + HMAC + strict `APPROVED`, `verify_all`, `debt_harvester`, `plan_harvester`, worktree cleanup rất mạch lạc. |
| [/teamwork](../../.agent/skills/teamwork/SKILL.md) | 75 / 506 | Có | 2.5 / 2.0 / 2.0 / 1.5 | **8.0** | **Cập nhật** | Rõ ràng ranh giới opt-in và `[PARALLEL_OK]`; cần cập nhật thêm bước kiểm tra điều kiện có ít nhất 1 node đủ điều kiện chạy song song trước khi cấp worktree. |
| [custom-security-headers-audit](../../examples/plugins/sample-custom-plugin/skills/custom-security-headers-audit/SKILL.md) | 30 / 189 | Schema tối giản | 2.0 / 2.5 / 2.5 / 1.0 | **8.0** | **Giữ (Plugin Sample)** | Đã sửa đường dẫn fixture đúng và fail-closed exit `2` (`INPUT_ERROR`); nên bổ sung thêm dòng giải thích chạy từ gốc plugin để `tools/custom_security_headers.py` không gây hiểu nhầm khi quét từ root Hub. |

---

## 7. Đề xuất hành động: Thêm / Sửa / Cập nhật / Xoá

### 7.1. SỬA NGAY (Ưu tiên P0 — Lỗi thực tế & Router)
1. **Vá 3 lỗi hỏng trong nội dung skill:**
   - Sửa link `../../../katalon/katalon-cli-runner/SKILL.md` -> `../../katalon-cli-runner/SKILL.md` trong [`katalon_pom.md`](../../skills/01-web-automation/clean-pom-crafter/references/katalon_pom.md).
   - Thay hoặc xóa tham chiếu `scripts/triage_failures.sh` trong [`failure-autopsy-and-healing/SKILL.md`](../../skills/06-healing-and-resilience/failure-autopsy-and-healing/SKILL.md#L94).
   - Sửa `agent-qa audit` -> `agent-qa analyze` trong [`sample_audit_walkthrough.md`](../../skills/08-code-quality/repo-quality-audit/examples/sample_audit_walkthrough.md#L8).
2. **Thống nhất hợp đồng đóng việc & số đếm hệ thống:**
   - Đồng bộ [`solo/SKILL.md`](../../.agent/skills/solo/SKILL.md#L145) theo bảng của `/review` và `/ship` (`APPROVED_WITH_NOTES` chỉ để ghi nhận tư vấn, **không** đủ điều kiện bàn giao cuối nếu cần `/ship` hoặc `--strict`).
   - Sửa `"10 Quality Gates"` -> `"11 Quality Gates"` ở `repo-quality-audit/SKILL.md:98` và `task_plan_example.md:35`; chuẩn hóa pattern tên ADR `docs/adr/ADR-00XX-<slug>.md` trong `architecture-decision-records/SKILL.md`.
   - Cập nhật `docs/reference/AGENT_ROLES.md` (17 Invariants, Circuit Breaker = 2 lần, 11 Quality Gates) và chuẩn hóa mọi `Next Subagent` về đúng 6 role (hoặc thêm chính thức `test-designer`, `api-engineer`, `perf-engineer` nếu muốn giữ).
   - Cập nhật fallback trong `tools/core/cli.py:145,156` (`57 Standardized Skills | 13 Profiles`).
3. **Xử lý cảnh báo SkillSpector AS3:** Cập nhật `tools/hub/skillspector.py` để hiểu liên kết nội bộ hợp lệ `../../../.agent/skills/...` (hoặc bỏ liên kết chéo trực tiếp sang `.agent/skills/teamwork/SKILL.md` trong `agent-orchestration-multi-agent-optimize/SKILL.md:81` để `skillspector --scan-skills --strict` đạt **0 findings / PASS**).
4. **Sửa 3 lỗi của `skill_router.py` để mở khóa sử dụng tự nhiên:**
   - Bổ sung nhóm động từ QA (`transform`, `benchmark`, `compile`, `stress-test`, `intercept`, `stub`, `inject`, `orchestrate`, `enforce`, `apply`, `display`, `harvest`, `record`, `persist`) vào `ACTION_PATTERNS` để khắc phục **16/64 câu EN bị rớt `INQUIRY`**.
   - Tách ngữ cảnh `senior-code-review` (PR diff / onboarding explainer) khỏi `/review` (strict-solo plan reconciliation) và `security-dast-sentinel` (live DAST/OWASP endpoint).
   - Cô lập trạng thái giữa các lần gọi `evaluate_skill_first_trigger()` để `pytest tests/core/test_skill_router_vi_eval.py` pass **6/6** khi chạy toàn suite.

### 7.2. CẬP NHẬT (Ưu tiên P1 — Nâng tỷ lệ tận dụng công cụ Hub lên >90%)
1. **Nối ~30 tool chuyên ngành đang bỏ quên vào đúng `SKILL.md`:**
   - `api-network-mocking-interception` <- `tools/api/network_mock_shield.py`, `vcr_cassette_guard.py`.
   - `consumer-driven-contract-testing` <- `tools/api/contract_validator.py`, `api_drift_sentinel.py`, `spec_drift_sentinel.py`.
   - `api-spec-to-e2e-matrix` <- `tools/api/pairwise_generator.py`, `e2e_flow_prober.py`, `tools/transpiler/traffic_session_converter.py`.
   - `visual-regression-sentinel` <- `tools/design/smart_visual_masker.py`, `visual_diff_canvas.py`, `mechanical_ui_gate.py`.
   - `web-vitals-and-performance-profiler` <- `tools/perf/heap_leak_analyzer.py`.
   - `auth-session-and-cookie-manager` <- `tools/core/session_vault.py`.
   - `mobile-appium-som` & `mobile-maestro-detox-patterns` <- `tools/perf/mobile_resilience_sentinel.py`.
   - `failure-autopsy-and-healing` & `self-healing-locator` <- `tools/heal/auto_heal_reflexion.py`, `live_visual_healer.py`, `visual_som_helper.py`, `ci_healing_hook.py`.
   - `test-driven-development` <- `tools/heal/assertion_optimizer.py`, `ast_assertion_optimizer.py`.
   - `e2e-testing-patterns` / `katalon-cli-runner` / `flaky-test-sentinel-and-quarantine` <- `tools/report/{coverage_reporter,generate_allure_report,trend_analytics}.py`.
2. **Đóng gói `commands/`:** Đưa `commands/` vào `package.json -> files` (hoặc tạo script sync/cầu nối thống nhất với `skills/08-code-quality/*`) để `/synapse-gain`, `/synapse-audit`, `/synapse-debt`, `/synapse-ladder`, `/synapse-review` hoạt động nhất quán ở cả client lẫn hub.
3. **Chuẩn hóa `.agent/skills/`:** Thêm các đề mục `## 1..5` (hoặc đánh dấu rõ `workflow_profile` miễn kiểm) và gắn `<!-- classification: illustrative -->` cho các khối lệnh trong `solo`, `review`, `super-plan`.

### 7.3. XOÁ / GỘP (Ưu tiên P2 — Giảm nhiễu điều phối & bảo trì)
1. **Xoá sau 1 chu kỳ deprecate (3 skill thừa):**
   - `surgical-coding-principles` -> đã hợp nhất toàn bộ vào `lean-code-ladder` (dời test phụ thuộc ở `tests/core/test_audit_skills_and_kv_sentinel.py` trước khi xóa).
   - `antigravity-test-sentinel` -> gộp block định dạng `SENTINEL STATUS:` vào `verification-before-completion` (giữ alias redirect trong 1 bản phát hành).
   - `lean-impact-scoreboard` -> chuyển nội dung tham chiếu benchmark 39-task sang `docs/audits/BENCHMARK_GAIN.md` và giữ lệnh hiển thị tại `/synapse-gain`.
2. **Cân nhắc hợp nhất hoặc làm dày (3 skill mỏng):**
   - `lam-script-generator` (66 dòng): hoặc nối `tools/contrib/generate_tc_from_story.py` + `tools/transpiler/omni_emitter.py`, hoặc sáp nhập vào `clean-pom-crafter`.
   - `playwright-webapp-testing` (67 dòng): hoặc nối `tools/core/agent_runner.py` + `tools/design/mechanical_ui_gate.py`, hoặc gộp vào `e2e-testing-patterns`.
   - `agentless-qa-repair` + `self-healing-locator`: xem xét đưa thành 2 chế độ/playbook con dưới `failure-autopsy-and-healing` để giảm nhầm lẫn chọn skill khi điều tra lỗi.

### 7.4. THÊM MỚI (Ưu tiên P2 — Lấp khoảng trống năng lực QA hiện đại)
Hub đã xây sẵn nhiều engine trong `tools/` nhưng chưa có `SKILL.md` đại diện:
1. **`observability-and-chaos-qa`** *(Domain `04-performance-and-load`)*: Bao phủ kiểm thử khả năng chịu lỗi (chaos fault injection, circuit breaker, retry storms) và kiểm định trace/log OpenTelemetry, gắn trực tiếp `tools/perf/chaos_resilience_probe.py` (375 dòng) và `tools/perf/observability_tester.py` (248 dòng).
2. **`ai-rag-and-llm-eval`** *(Domain `11-ai-and-prompting`)*: Tách phần đánh giá RAG/LLM (`agent-qa ai-eval`, `tools/lint/ai_eval_sentinel.py` — 657 dòng, NIST AI RMF, hallucination & prompt-injection eval) ra khỏi `mipro-prompt-compiler` thành một skill độc lập.
3. **`localization-and-i18n-qa`** *(Domain `07-data-and-state` hoặc `05-security-and-compliance`)*: Chuẩn hóa kiểm thử đa ngôn ngữ, RTL layout, Unicode IME, múi giờ/tiền tệ CLDR, gắn trực tiếp `tools/contrib/cldr_l10n_verifier.py` (322 dòng).
4. **`graphql-and-grpc-testing`** *(Domain `03-api-and-contracts`)*: Bù đắp khoảng trống cho `03-api-and-contracts` (hiện mới có REST/OpenAPI & Pact HTTP): GraphQL query/mutation/subscription introspection, N+1 depth guard, gRPC/Protobuf contract và WebSocket/SSE stream testing.

---

## 8. Điều kiện nghiệm thu nếu triển khai theo lộ trình trên

1. `python3 tools/hub/skillspector.py --scan-skills --strict --format json` trả về `0` findings (`PASS`).
2. `python3 -m pytest -q tests/core/test_skill_router_vi_eval.py tests/core/test_skill_router_precision.py tests/core/test_audit_skills_and_kv_sentinel.py` đạt **100% pass** không phụ thuộc thứ tự chạy test; tỷ lệ nhận diện câu EN đầu tiên trong `SKILL_ROUTE_SPECS` tăng từ **47/64 (73.4%)** lên **>= 60/64**.
3. `python3 tools/lint/validate_skills_schema.py --json`, `python3 tools/lint/lint_ai_docs.py skills`, và trình kiểm tra link/command tự động đạt **0 broken links**, **0 invalid `agent-qa` subcommands**, **0 missing scripts**.
4. Tỷ lệ công cụ QA chuyên ngành trong `tools/TOOL_CATALOG.json` (ngoài `tools/core/`) được dẫn chiếu từ `SKILL.md` tăng từ mức hiện tại lên **>= 85%**.
