<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
-->

# Báo cáo Đánh giá Lại Toàn diện Hệ thống Skill Markdown (`.md`) — Synapse Hub (Hậu 26 Milestone & Vá lỗi)

**Ngày đánh giá lại:** 29/11/2026 · **Baseline kiểm chứng:** Git `HEAD` (`620d076`) + working tree đã hoàn tất vá `Must fix / Should fix / Nice to have` · **So sánh với bản gốc:** [`skill-ecosystem-comprehensive-audit-2026-11-29.vi.md`](skill-ecosystem-comprehensive-audit-2026-11-29.vi.md) (`0ae394d`) · **Phạm vi:** `58` `SKILL.md` chuyên môn + `48` tài liệu phụ trong `skills/` (`106` tệp), `7` `SKILL.md` workflow trong `.agent/skills/`, và `1` `SKILL.md` plugin mẫu (`examples/plugins/sample-custom-plugin/`) — tổng **`66` `SKILL.md`** (**`114` tệp `.md`** trong hệ skill, hoặc **`128` tệp** nếu tính cả 7 bridge `.claude/commands/`, 7 `.windsurf/workflows/` và 6 `commands/synapse-*.toml`).

---

## 1. Tóm tắt điều hành (Executive Summary)

So với thời điểm đánh giá lần đầu (`0ae394d`), hệ sinh thái Skill Markdown của Synapse Hub đã trải qua một đợt nâng cấp cấu trúc và kiểm định lớn:

1. **Đã tận dụng triệt để 100% chưa?** **Chưa đạt 100%, nhưng hiệu suất khai thác đã tăng từ ~62%–68% lên mức ~82%–86%:**
   - **Điểm bứt phá lớn nhất — Điều phối câu chuẩn & Schema:** Slash `/<id>` đạt **`65/65` (100%)**, câu chuẩn Tiếng Anh `[0]` tăng từ `47/64` (`73.4%`) lên **`65/65` (100%)**, câu chuẩn Tiếng Việt `[0]` đạt **`65/65` (100%)**, cấu trúc 5 mục `## 1..5` + `policies:` đạt **`65/65` (100%)**, `SkillSpector --strict` từ `HIGH (AS3)` về **`0 findings / SAFE`**, và `0` broken Markdown links.
   - **Điểm nghẽn điều phối vẫn còn khi mở rộng ra paraphrase thực tế:** Nếu kiểm thử toàn bộ `257` câu EN và `273` câu VI trong `SKILL_ROUTE_SPECS` (không truyền kèm `target_files`), tỷ lệ route đúng là **`180/257` (70.0%)** cho EN (`71` rớt `INQUIRY`, `6` nhầm skill) và **`242/273` (88.6%)** cho VI (`19` rớt `INQUIRY`, `12` nhầm skill).
   - **Tận dụng kho công cụ (`tools/TOOL_CATALOG.json`):** Số tool được dẫn chiếu trực tiếp trong `SKILL.md` tăng mạnh từ `58/166` (`34.9%`) lên **`86/166` (`51.8%`)** (`91/166 = 54.8%` nếu tính cả tài liệu phụ). Riêng các thư mục QA chuyên ngành đạt tỷ lệ rất cao: `tools/design` **`100%` (4/4)**, `tools/api` **`90.9%` (10/11)**, `tools/perf` **`87.5%` (7/8)**, `tools/heal` **`76.9%` (10/13)**. Tuy nhiên `tools/mcp` (`0/3`), `tools/context` (`1/6`), `tools/contrib` (`10/20`) và `tools/security` (`4/7`) vẫn còn nhiều công cụ chưa có skill khai thác.
   - **Liên kết nội bộ từ `.agent/skills/` -> `skills/`:** Vẫn giữ ở mức **`8/58` (`13.8%`)** — tức **`50/58` (`86.2%`)** skill chuyên môn vẫn phụ thuộc vào router/manifest để được kích hoạt.
2. **Có skill nào bị thừa không?** **3 skill vỏ alias thừa trước đây đã được xoá sạch** (`surgical-coding-principles`, `antigravity-test-sentinel`, `lean-impact-scoreboard`), giúp hệ thống không còn skill rỗng 100%. Tuy nhiên hiện nay nổi lên **2 vấn đề khác**:
   - **4 skill mới thêm** (`graphql-and-grpc-testing`, `observability-and-chaos-qa`, `localization-and-i18n-qa`, `ai-rag-and-llm-eval`) có chất lượng nội dung còn **mỏng (`48–57` dòng, `286–308` từ)** và file ví dụ `examples/worked_case.md` chỉ dài **`5` dòng (`62–71` từ)**. Riêng `graphql-and-grpc-testing` hiện **chưa có tool Python nào của Hub (`0` tool)**.
   - **Cụm chữa lành `06-healing-and-resilience` vẫn trùng lặp cao về nội dung:** `failure-autopsy-and-healing` <-> `self-healing-locator` có body cosine **`0.564`**, và <-> `agentless-qa-repair` là **`0.553`** (`agentless-qa-repair` <-> `self-healing-locator` là **`0.506`**), trong khi `self-healing-locator` vẫn còn mỏng (`64` dòng, `0` code block). Tương tự ở `01-web-automation`, `lam-script-generator` (`68` dòng, `0` code block) và `playwright-webapp-testing` (`69` dòng, `0` code block) nên được làm dày bằng ví dụ thực chạy hoặc cân nhắc gộp nếu muốn tinh gọn thêm.
3. **Điểm chất lượng nội dung toàn Hub:** Tăng từ **`8.5 / 10` (`8.52`)** lên **`8.9 / 10` (`8.90`)** trên 66 `SKILL.md` (**`8.85 / 10`** cho 58 skill chuyên môn, **`9.43 / 10`** cho 7 workflow `.agent/skills/`, **`8.0 / 10`** cho 1 plugin mẫu).
4. **Đề xuất tổng thể vòng tiếp theo:**
   - **Xoá / Gộp (0 xoá khẩn cấp; 2–3 ứng viên gộp nhẹ):** Không còn ca xoá bắt buộc; xem xét hợp nhất cụm `self-healing-locator` / `agentless-qa-repair` dưới `failure-autopsy-and-healing` (hoặc tách ranh giới routing rõ ràng hơn) và nâng cấp/gộp `lam-script-generator` với `clean-pom-crafter`.
   - **Sửa (5 nhóm P1):** Mở rộng phủ paraphrase router (`180/257` EN -> >= `90%`); chuẩn hóa `Next Subagent` khớp 6 role của `docs/reference/AGENT_ROLES.md` (hiện còn `test-designer`, `api-engineer`, `perf-engineer` và các câu văn tự do như `"Pass to"`); bổ sung `examples/worked_case.md` thực chất cho 4 skill mới; dọn dần tham chiếu `"10 Quality Gates"` ở các adapter/runbook ngoài `skills/`; kiểm tra và làm rõ trạng thái illustrative cho `bats-testing-patterns` (`scripts/*.sh`).
   - **Cập nhật (~10 skill):** Xây dựng CLI/probe cho `graphql-and-grpc-testing` (`tools/api/graphql_grpc_probe.py`), nối các tool QA còn bỏ trống (`pentest_scope_guard.py`, `security_scanner.py`, `trace_data_flow.py`, `cove_verifier.py`, `omni_parser.py`, `generate_jmx_plan.py`, `generate_test_reports.py`, `mcp_*.py`), bổ sung fenced code block cho `7` skill đang có `0` code block.
   - **Thêm mới (0–2 ứng viên P2 tuỳ định hướng):** Nếu mở rộng phục vụ hệ thống MCP & Agentic AI nội bộ, có thể cân nhắc **`mcp-server-and-bridge-qa`** (bao phủ `tools/mcp/mcp_server.py`, `mcp_docx_server.py`, `mcp_excel_server.py`) và **`concurrency-and-payment-interop-qa`** (bao phủ `tools/contrib/payment_interop_simulator.py`, idempotency, race-condition/distributed lock).

---

## 2. So sánh Trước -> Sau & Bằng chứng Thực nghiệm Hiện tại

Tất cả số liệu trong báo cáo này được đo trực tiếp tại checkout hiện tại (`HEAD = 620d076` kèm tập file đã chỉnh sửa trong working tree):

| Tiêu chí đo kiểm | Lần đánh giá 1 (`0ae394d`) | Đánh giá lại (`620d076` + patch) | Độ cải thiện / Trạng thái |
|---|---|---|---|
| Số lượng `SKILL.md` | `57` (`skills/`) + `7` (`.agent/`) + `1` (plugin) = `65` | **`58` (`skills/`) + `7` (`.agent/`) + `1` (plugin) = `66`** | Xoá `3` alias thừa, thêm `4` skill mới |
| Tài liệu phụ trong `skills/` | `46` (`46/46` đã link) | **`48`** (**`48/48` đã link**) | **100%** được trỏ từ `SKILL.md` cha |
| Schema `validate_skills_schema.py` | `57/57` PASS | **`58/58` PASS** (`0 failed`) | **PASS** |
| Cấu trúc `## 1..5` & `policies:` | `61/64` (`95.3%`) | **`65/65` (`100%`)** | `/solo`, `/review`, `/super-plan` đã chuẩn hóa |
| `skillspector --scan-skills --strict` | **CAUTION (`risk_score=20`, 1 `AS3`)** | **`0 findings`, `risk_score=0`, `SAFE`** | Đã xử lý sạch |
| Broken Markdown links / sai `agent-qa` cmd | `1` link gãy + `1` script thiếu + `1` cmd sai | **`0` broken links / `0` invalid `agent-qa` cmd** | Đã sửa sạch |
| Routing Slash `/<id>` | `64/64` (100%) | **`65/65` (100%)** | **PASS** |
| Routing EN canonical `[0]` (fileless) | `47/64` (`73.4%`) | **`65/65` (`100%`)** | **+26.6%** (`+18` routes) |
| Routing VI canonical `[0]` (fileless) | `62/64` (`96.9%`) | **`65/65` (`100%`)** | **+3.1%** + hết lỗi stateful |
| Routing toàn bộ paraphrase EN / VI | *(chưa đo)* | **EN `180/257` (`70.0%`) / VI `242/273` (`88.6%`)** | Phát hiện điểm cần vá tiếp |
| `TOOL_CATALOG.json` dẫn trong `SKILL.md` | `58/166` (`34.9%`) | **`86/166` (`51.8%`)** (`91/166` cả ref) | **+16.9%** (`+28` tools được nối) |
| `verify_all.py --mode hub --tier impact` | Chưa tổng kết hậu 26M | **`11/11` gates** (`9 PASS, 1 HEURISTIC 93.78%, 1 SKIPPED`) | **PASS**, `0` UTF-8 BOM |
| Bộ 15 suite `pytest` trọng yếu | `test_skill_router_vi_eval` fail theo thứ tự | **`196 passed in 140.72s`** | **100% PASS**, không phụ thuộc thứ tự |
| Đóng gói `package.json -> files` | Thiếu `commands/` | **Đã bao gồm `commands/`** | **Đồng bộ** |
| `sync_agent_rules.py --check` | Đã đồng bộ rule gốc | **`PASS`** (100% bridge đồng bộ `AGENTS.md`) | **PASS** |
| `senior_code_review.py --no-receipt --offline` | Còn `Must fix` / `Should fix` | **`APPROVED_WITH_NOTES` (`0` Must fix, `0` Should fix)** | Sạch blocker kỹ thuật |

---

## 3. Đánh giá mức độ tận dụng (Utilization Audit)

### 3.1. Điều phối ngôn ngữ tự nhiên (`tools/core/skill_router.py`)
Sự cải thiện ở mức **câu chuẩn `[0]` (`65/65` cho cả Slash, EN và VI)** cho thấy bộ từ điển lõi đã khớp chính xác khi người dùng phát biểu đúng mẫu chuẩn. Tuy nhiên phép đo mở rộng trên toàn bộ **`530` câu trong `SKILL_ROUTE_SPECS` (`257` EN + `273` VI)** cho thấy hệ router **chưa được tận dụng 100%** trong giao tiếp tự nhiên đa dạng:

- **Tiếng Anh toàn bộ (`180/257` = `70.0%`, hụt `77` câu):**
  - **`71/77` ca bị rớt thành `INQUIRY` (`recommended_skill = None`)**: Phần lớn đến từ các paraphrase bắt đầu bằng động từ kiểm chứng/thực thi chưa có hoặc bị kẹt guard trong `ACTION_PATTERNS` / `DIAGNOSTIC_PATTERNS` (ví dụ `verify`, `check broken ARIA...`, `compare web agent...`, `reduce prompt...`, `compress long stack...`, `explore race conditions...`, `trace root cause...`, `shard PARALLEL_OK...`, `automate...`, `structure...`).
  - **`6/77` ca bị route nhầm sang skill lân cận**:
    - `systematic-debugging` -> `debug`
    - `senior-code-review` -> `review`
    - `solo` -> `super-plan`
    - `review` -> `solo`
    - `ship` -> `technical-debt-harvester`
    - `teamwork` -> `review`
- **Tiếng Việt toàn bộ (`242/273` = `88.6%`, hụt `31` câu):**
  - **`19/31` ca rớt thành `INQUIRY`**: Cụm câu mở đầu bằng `chuẩn hóa...`, `tự động hóa...`, `mô phỏng...`, `xác minh...`, `dọn dẹp...`, `nén...`, `giảm phình...`, `lên kế hoạch...` không kích hoạt `IMPERATIVE_ACTION_LEAD` / `ACTION_PATTERNS`.
  - **`12/31` ca route nhầm sang skill gần nghĩa**: `rbt-manual-testing` -> `review-spec` / `file-and-report-validator`, `review-spec` -> `skillspector-security-guard`, `skillspector-security-guard` -> `security-dast-sentinel`, `agentless-qa-repair` -> `systematic-debugging`, `repo-quality-audit` -> `technical-debt-harvester`, `senior-code-review` -> `security-dast-sentinel`, `persistent-planning-files` -> `super-plan`, `review` -> `solo`, `ship` -> `technical-debt-harvester` / `architecture-decision-records`.

### 3.2. Tận dụng kho công cụ (`tools/TOOL_CATALOG.json` & `tools/*.py`)
Từ **58/166** ở kỳ trước, hiện đã có **86/166 (`51.8%`)** công cụ trong `tools/TOOL_CATALOG.json` được gọi tên trực tiếp trong `SKILL.md` (và **`114/306 = 37.3%`** trên tổng số file `.py` tồn tại trong `tools/`). Phân rã chi tiết theo nhóm công cụ:

| Nhóm công cụ (`TOOL_CATALOG.json`) | Đã nối trong `SKILL.md` | Tổng | Tỷ lệ | Công cụ đáng chú ý vẫn chưa nối vào `SKILL.md` |
|---|---:|---:|---:|---|
| `tools/design/` | `4` | `4` | **100.0%** | *(Đã phủ kín 100%)* |
| `tools/api/` | `10` | `11` | **90.9%** | Chỉ còn `_openapi_parser.py` (module dùng chung nội bộ) |
| `tools/perf/` | `7` | `8` | **87.5%** | `jtl_analyzer.py` (đã có ở `references/runner_commands.md`, nên kéo lên `SKILL.md`) |
| `tools/heal/` | `10` | `13` | **76.9%** | `heal_pr_automator.py`, `reversible_sandbox.py`, `textgrad_mutation_optimizer.py` (deprecated) |
| `tools/report/` | `7` | `10` | **70.0%** | `generate_test_reports.py`, `generate_tool_catalog.py`, `output_formatter.py` |
| `tools/transpiler/` | `4` | `6` | **66.7%** | `omni_parser.py`, `universal_ir.py` (`universal_ir` mới có trong `references/`) |
| `tools/orchestration/` | `9` | `14` | **64.3%** | `runaway_stopper.py`, `synapse_doctor.py`, `synapse_observer.py`, `synapse_qa_bench.py`, `typed_prompt_signatures.py` |
| `tools/security/` | `4` | `7` | **57.1%** | `pentest_scope_guard.py`, `safety_firewall.py`, `security_scanner.py` |
| `tools/contrib/` | `10` | `20` | **50.0%** | `generate_jmx_plan.py`, `interview_story.py`, `md_to_xlsx.py`, `openxml_guard.py`, `payment_interop_simulator.py`, `diagram_architect.py`, `dashboard_generator.py`, `slide_deck_exporter.py`, `ui_server.py`, `welcome_page.py` |
| `tools/lint/` | `6` | `15` | **40.0%** | `agent_canary.py`, `validate_skills_schema.py`, `lint_ai_docs.py`, `skill_collision_guard.py`, `validate_groovy_scripts.py`, các pre-hook |
| `tools/core/` | `14` | `49` | **28.6%** | Đa số là hạ tầng runtime/release; nhưng `distill_skill.py`, `count_tokens.py`, `fsm_enforcer.py` rất xứng đáng có chỗ trong skill |
| `tools/context/` | `1` | `6` | **16.7%** | `trace_data_flow.py`, `lookup_tc.py`, `benchmark_swarm_context.py`, `token_telemetry.py`, `ast_cache.py` |
| `tools/mcp/` | `0` | `3` | **0.0%** | `mcp_server.py`, `mcp_docx_server.py`, `mcp_excel_server.py` |

Ngoài `TOOL_CATALOG.json`, trên đĩa còn nhiều engine chuyên môn trong `tools/` chưa được nối (`tools/ai/cove_verifier.py`, `tools/ai/textgrad_optimizer.py`, `tools/api/cross_service_contract_graph.py`, `tools/api/a2a_qa_server.py`, `tools/contrib/testrail_exporter.py`, `tools/contrib/xray_exporter.py`).

Ở chiều ngược lại, chỉ còn **`4/58`** skill chuyên môn không dẫn trực tiếp tới tệp `tools/*.py` nào (`graphql-and-grpc-testing`, `skillspector-security-guard` [dùng `synapse skillspector`], `code-refactoring-refactor-clean` [dùng `synapse verify`], `meta-prompt-crafter`).

### 3.3. Liên kết giữa 7 Workflow `.agent/skills/` và 58 Skill chuyên môn
Mới có **`8/58` (`13.8%`)** skill chuyên môn được dẫn tên tường minh trong `.agent/skills/*/SKILL.md` (`manual-qa-and-rtm-bridge`, `rbt-manual-testing`, `review-spec`, `failure-autopsy-and-healing`, `flaky-test-sentinel-and-quarantine`, `systematic-debugging`, `actor-qa-swarm`, `agent-orchestration-multi-agent-optimize`). `50/58` skill còn lại hoàn toàn dựa vào `skill_router.py` và `skills_index.json`.

---

## 4. Phân tích trùng lặp, Độ mỏng nội dung & Tính cần thiết của từng Skill

Phép đo tương đồng mô tả frontmatter (`skill_collision_guard.py`) vẫn đạt `0` cảnh báo, nhưng phép đo cosine thân bài (`body cosine >= 0.50`) và thống kê kích thước cho thấy các cụm sau:

| Cụm / Skill cần chú ý | Dữ liệu thực đo | Đánh giá hiện trạng | Đề xuất |
|---|---|---|---|
| **4 skill mới** (`graphql-and-grpc-testing`, `observability-and-chaos-qa`, `localization-and-i18n-qa`, `ai-rag-and-llm-eval`) | `48–57` dòng (`286–308` từ); mỗi `worked_case.md` chỉ dài **5 dòng (`62–71` từ)**; riêng `graphql-and-grpc-testing` có **`0` tool Python**. | Lấp đúng 4 khoảng trống năng lực QA hiện đại, nhưng hiện còn quá sơ sài so với chuẩn mực Hub (`~140–200` dòng). | **Giữ & Làm dày (P1):** Nâng `worked_case.md` lên walkthrough hoàn chỉnh, bổ sung matrix ca biên & phát triển `tools/api/graphql_grpc_probe.py`. |
| **Cụm chữa lành:** `failure-autopsy-and-healing` <-> `self-healing-locator` <-> `agentless-qa-repair` | Cosine lần lượt `0.564`, `0.553`, `0.506`; `self-healing-locator` dài `64` dòng (`0` code block). | Dễ làm router VI nhầm sang `systematic-debugging` và phân mảnh quy trình sửa locator/script. | **Cân nhắc gộp hoặc phân ranh giới cứng:** Đưa `self-healing-locator` (AOM/visual locator diff) và `agentless-qa-repair` (3-phase patch) thành sub-mode rõ dưới `failure-autopsy-and-healing` hoặc bổ sung snippet cụ thể. |
| **Cụm UI POM:** `clean-pom-crafter` <-> `e2e-testing-patterns` <-> `lam-script-generator` | `clean-pom` <-> `e2e` cosine `0.558`; `lam-script-generator` dài `68` dòng (`0` code block, cosine `0.476` với `clean-pom`). | `lam-script-generator` đã được nối `generate_tc_from_story.py` & `omni_emitter.py` nhưng nội dung `SKILL.md` vẫn rất ngắn. | **Cập nhật hoặc gộp:** Bổ sung ví dụ lệnh chạy thật cho `lam-script-generator`, hoặc sáp nhập vào `clean-pom-crafter`. |
| `playwright-webapp-testing` | `69` dòng, `650` từ, `3` tool (`with_server.py`, `agent_runner.py`, `mechanical_ui_gate.py`), `0` code block. | Đóng vai trò quản trị vòng đời dev-server & smoke test local; nội dung đã hữu ích hơn nhưng chưa có ví dụ command block. | **Giữ & Cập nhật:** Thêm 1 khối lệnh chuẩn chạy `agent_runner` + `mechanical_ui_gate`. |
| **Cụm workflow `.agent/skills/`:** `review` <-> `solo` (`0.599`), `review` <-> `ship` (`0.575`), `solo` <-> `super-plan` (`0.553`), `debug` <-> `systematic-debugging` (`0.568`) | Đều dài `76–170` dòng, phản ánh chuỗi khép kín cùng chia sẻ từ vựng `receipt`/`HMAC`/`plan`/`gate`. | Mối tương đồng xuất phát từ giao thức bàn giao khép kín, không phải thừa, nhưng cần giữ ranh giới câu tự nhiên trong `skill_router` (đặc biệt `debug` vs `systematic-debugging`, `review` vs `senior-code-review`, `solo` vs `super-plan`). | **Giữ nguyên cấu trúc; tinh chỉnh router.** |
| **Cụm CI/CD:** `gitlab-ci-templates` <-> `jenkins-pipeline-templates` (`0.575`), `github-actions-templates` <-> `gitlab-ci-templates` (`0.535`) | Đều dài `122–148` dòng, có YAML/Groovy template riêng cho từng nền tảng. | Trùng từ vựng CI/sharding/artifact là tự nhiên giữa 3 hệ CI khác nhau. | **Giữ tất cả.** |

---

## 5. Đánh giá chi tiết chất lượng nội dung & Các tồn đọng mới/còn lại

### 5.1. Điểm mạnh được xác nhận
1. **Không còn lỗi gãy thực thi trong `skills/`:** Toàn bộ 10 lỗi P0 nghiêm trọng nhất của đợt kiểm toán đầu (`katalon_pom.md` link gãy, `scripts/triage_failures.sh` không tồn tại, `agent-qa audit` sai tên lệnh, cảnh báo `SkillSpector AS3`, mâu thuẫn `APPROVED_WITH_NOTES` ở `/solo`, `10 Quality Gates` trong `repo-quality-audit`, mẫu tên file trong `architecture-decision-records`, lỗi stateful trong router VI, fallback cũ ở `cli.py`, `AGENT_ROLES.md` cũ) **đều đã được khắc phục sạch**.
2. **Độ tin cậy Truth Anchor nhất quán trên toàn hệ sinh thái:** Từ `.agent/skills/` tới các domain skill (`katalon-cli-runner`, `web-agent-gym-benchmarking`, `mipro-prompt-compiler`, `qa-aci-interface`, `security-dast-sentinel`, `wcag-audit-patterns`, `rbt-manual-testing`) đều tuân thủ fail-closed và không có dấu hiệu nới assertion.

### 5.2. 6 Vấn đề thực tế còn tồn tại cần giải quyết tiếp
1. **Vai trò `Next Subagent` chưa khớp hoàn toàn với `docs/reference/AGENT_ROLES.md`:**
   - `AGENT_ROLES.md` hiện định nghĩa 6 role chuẩn (`orchestrator`, `live-explorer`, `pom-crafter`, `test-runner`, `failure-analyst`, `quality-gatekeeper`).
   - Trên thực tế vẫn còn **7 skill dùng tên role ngoài danh sách** (`test-designer` ở `rbt-manual-testing`, `localization-and-i18n-qa`, `ai-rag-and-llm-eval` [và dạng ghép ở `gherkin-to-suite`, `review-spec`, `tot-exploratory-testing`]; `api-engineer` ở `graphql-and-grpc-testing`, `api-network-mocking-interception`, `api-spec-to-e2e-matrix`, `db-state-verifier-and-seeder`, `synthetic-test-data-generator`; `perf-engineer` ở 4 skill `01`/`04`) và **8 skill viết thành cụm từ tự do** (`"Pass to"`, `"Pass verified locators to"`, `"Pass contract artifacts to"`, `"Pass quarantined tests to"`, `"Pass the list of impacted test files to"`).
2. **4 skill mới & `worked_case.md` quá sơ sài (`48–57` dòng; `worked_case` 5 dòng):** Nội dung mới dừng ở mức tổng quan quy trình, thiếu ma trận ca lỗi chi tiết (GraphQL depth/complexity bomb, gRPC streaming cancellation/metadata auth, chaos partial partition, CLDR RTL bidirectional + Gregorian/lunar edge cases, RAG multi-hop abstention & jailbreak vectors).
3. **`7` skill trong `skills/` hiện có `0` code block trong `SKILL.md`:** Gồm `lam-script-generator`, `playwright-webapp-testing`, `self-healing-locator`, `lean-code-ladder`, `repo-quality-audit`, `persistent-planning-files`, `meta-prompt-crafter`. Khi agent chỉ đọc 1 file `SKILL.md` (không mở `examples/`), thiếu snippet lệnh thực thi ngay làm giảm tính hành động.
4. **3 đường dẫn minh họa trong `bats-testing-patterns/SKILL.md` không tồn tại trên repo:** `scripts/deploy.sh`, `scripts/generate_report.sh`, `scripts/sync_data.sh` (tuy đã nằm trong khối `illustrative`, cần chú thích rõ hơn là *target-repo illustrative paths* để trình lint hoặc agent không hiểu nhầm là script nội bộ của Hub).
5. **Chênh lệch `version` frontmatter & chữ `"10 Quality Gates"` ở ngoại vi:** Trường `version` ở `SKILL.md` dùng lẫn `1.0.0`, `1.1.0`, `2.0.0`, `2.1.0`, `3.2.0` (lẫn chuỗi có và không có ngoặc kép). Ngoài `skills/`, các tệp hạ tầng/runbook như `tools/TOOLS_RUNBOOK.md`, `tools/contrib/dashboard_generator.py`, `tools/catalogs/quality_gates.json`, `tools/report/sarif_exporter.py`, `docs/research/agent_skill_training_analysis.md` vẫn còn chuỗi `"10 Quality Gates"` thay vì `"11 Quality Gates"`.
6. **Tỷ lệ hụt paraphrase trong `skill_router.py`:** `77/257` câu EN và `31/273` câu VI chưa kích hoạt đúng skill khi không kèm file.

---

## 6. Thang điểm & Bảng chấm điểm lại toàn bộ 66 `SKILL.md`

Thang 10.0 giữ nguyên 4 trục để đối chiếu công bằng với bản trước: **P** (Phạm vi & Giá trị riêng `0–2.5`) + **H** (Tính thực thi & Gắn Tool `0–3.0`) + **K** (Khả năng kiểm chứng & Truth Anchor `0–2.5`) + **C** (Vệ sinh cấu trúc & Liên kết `0–2.0`).

### 6.1. Nhóm `01-web-automation` (11 skills — Trung bình: 8.6 / 10, tăng từ 8.2)

| Skill ID | Dòng / Từ | Tool / Cmd | Code Block | Điểm (P/H/K/C) | Tổng | Đề xuất | Đánh giá hiện trạng |
|---|---:|---:|---:|---|---:|---|---|
| [auth-session-and-cookie-manager](../../skills/01-web-automation/auth-session-and-cookie-manager/SKILL.md) | 169 / 962 | `1` / `0` | 4 | 2.5 / 2.5 / 2.0 / 2.0 | **9.0** | **Giữ** | Đã nối `session_vault.py`, cô lập `.auth/<runId>/` & kiểm tra thu hồi phiên. |
| [bats-testing-patterns](../../skills/01-web-automation/bats-testing-patterns/SKILL.md) | 171 / 729 | `0` / `0` | 5 | 2.5 / 2.0 / 2.0 / 1.5 | **8.0** | **Cập nhật nhẹ** | Mẫu BATS chuẩn; cần chú thích rõ `scripts/*.sh` chỉ là đường dẫn mẫu phía target repo. |
| [clean-pom-crafter](../../skills/01-web-automation/clean-pom-crafter/SKILL.md) | 146 / 1230 | `1` / `0` | 2 | 2.0 / 2.5 / 2.5 / 1.5 | **8.5** | **Cập nhật nhẹ** | Đã sửa link gãy `katalon_pom.md`; dòng `Next Subagent` còn ghi `"Pass to"`. |
| [e2e-testing-patterns](../../skills/01-web-automation/e2e-testing-patterns/SKILL.md) | 208 / 984 | `2` / `0` | 7 | 2.5 / 2.5 / 2.5 / 2.0 | **9.5** | **Giữ** | Đã nối `coverage_reporter.py` & `trend_analytics.py`; đầy đủ shard/concurrency/pyramid. |
| [katalon-cli-runner](../../skills/01-web-automation/katalon-cli-runner/SKILL.md) | 179 / 947 | `2` / `0` | 6 | 2.5 / 2.5 / 2.5 / 2.0 | **9.5** | **Giữ** | Đã nối `generate_allure_report.py`, cô lập PGID/Windows job, kiểm tra UTF-8 BOM. |
| [lam-script-generator](../../skills/01-web-automation/lam-script-generator/SKILL.md) | 68 / 543 | `2` / `0` | 0 | 1.5 / 2.0 / 1.5 / 1.5 | **6.5** | **Làm dày / Gộp** | Đã nối `generate_tc_from_story.py` + `omni_emitter.py`, nhưng vẫn ngắn (68 dòng) và `0` code block. |
| [mobile-appium-som](../../skills/01-web-automation/mobile-appium-som/SKILL.md) | 139 / 931 | `1` / `0` | 3 | 2.5 / 2.5 / 2.0 / 2.0 | **9.0** | **Giữ** | Đã nối `mobile_resilience_sentinel.py` bổ sung cho Appium SOM iOS/Android. |
| [mobile-maestro-detox-patterns](../../skills/01-web-automation/mobile-maestro-detox-patterns/SKILL.md) | 130 / 678 | `1` / `0` | 2 | 2.5 / 2.5 / 2.0 / 1.5 | **8.5** | **Cập nhật nhẹ** | Đã nối `mobile_resilience_sentinel.py`; cần chuẩn hóa `Next Subagent` (đang ghi `"Pass to"`). |
| [playwright-live-interaction](../../skills/01-web-automation/playwright-live-interaction/SKILL.md) | 115 / 892 | `0` / `0` | 2 | 2.5 / 2.5 / 2.5 / 1.5 | **9.0** | **Cập nhật nhẹ** | Ép `toHaveCount(1)` rất chặt, 4 tài liệu tham chiếu sâu; chuẩn hóa `Next Subagent` (`"Pass verified locators to"`). |
| [playwright-webapp-testing](../../skills/01-web-automation/playwright-webapp-testing/SKILL.md) | 69 / 650 | `3` / `0` | 0 | 1.5 / 2.5 / 2.0 / 1.5 | **7.5** | **Làm dày** | Đã nối `agent_runner.py`, `mechanical_ui_gate.py`, `distill_log.py`; bổ sung code block ví dụ chạy ngay. |
| [web-agent-gym-benchmarking](../../skills/01-web-automation/web-agent-gym-benchmarking/SKILL.md) | 118 / 683 | `1` / `0` | 2 | 2.5 / 2.5 / 2.5 / 1.5 | **9.0** | **Giữ** | Tách rạch ròi `SIMULATED_ONLY` vs `live_observed`; kiểm tra `perf-engineer` trong `AGENT_ROLES.md`. |

### 6.2. Nhóm `02-test-design` (6 skills — Trung bình: 9.2 / 10, tăng từ 8.8)

| Skill ID | Dòng / Từ | Tool / Cmd | Code Block | Điểm (P/H/K/C) | Tổng | Đề xuất | Đánh giá hiện trạng |
|---|---:|---:|---:|---|---:|---|---|
| [architecture-decision-records](../../skills/02-test-design/architecture-decision-records/SKILL.md) | 111 / 570 | `1` / `0` | 2 | 2.5 / 2.5 / 2.0 / 2.0 | **9.0** | **Giữ** | Đã thống nhất mẫu `ADR-00XX` & nối `tools/design/plan_harvester.py`; mục `Consequences` chuẩn. |
| [gherkin-to-suite](../../skills/02-test-design/gherkin-to-suite/SKILL.md) | 166 / 1090 | `1` / `1` | 3 | 2.5 / 3.0 / 2.5 / 1.5 | **9.5** | **Giữ** | IR & coverage gate rất chặt (`gherkin_suite.py`); đồng bộ role `test-designer`. |
| [manual-qa-and-rtm-bridge](../../skills/02-test-design/manual-qa-and-rtm-bridge/SKILL.md) | 208 / 1796 | `5` / `0` | 3 | 2.5 / 3.0 / 2.5 / 2.0 | **10.0** | **Giữ** | Chuẩn ISO 29119-2/3 + nối đủ `jira_sync.py`, `tms_sync_bridge.py`, `rtm_verifier.py`. |
| [rbt-manual-testing](../../skills/02-test-design/rbt-manual-testing/SKILL.md) | 288 / 2966 | `5` / `6` | 8 | 2.5 / 3.0 / 2.5 / 1.5 | **9.5** | **Giữ** | Skill giàu tri thức nhất Hub (`2,966` từ, 25-field, Q&A, Excel); paraphrase VI còn bị tranh chấp với `review-spec`. |
| [review-spec](../../skills/02-test-design/review-spec/SKILL.md) | 122 / 985 | `1` / `2` | 1 | 2.5 / 2.5 / 2.5 / 1.5 | **9.0** | **Giữ** | Đồng bộ 5 trục `goldfish_review.py`; kiểm tra xung đột paraphrase VI với `skillspector-security-guard`. |
| [tot-exploratory-testing](../../skills/02-test-design/tot-exploratory-testing/SKILL.md) | 115 / 711 | `2` / `0` | 2 | 2.0 / 2.5 / 2.0 / 1.5 | **8.0** | **Giữ** | Đã nối `break_ui_generator.py` bên cạnh `tot_exploratory_tester.py`. |

### 6.3. Nhóm `03-api-and-contracts`, `04-performance-and-load`, `05-security-and-compliance` (10 skills — Trung bình: 8.9 / 10)

| Skill ID | Dòng / Từ | Tool / Cmd | Code Block | Điểm (P/H/K/C) | Tổng | Đề xuất | Đánh giá hiện trạng |
|---|---:|---:|---:|---|---:|---|---|
| [api-network-mocking-interception](../../skills/03-api-and-contracts/api-network-mocking-interception/SKILL.md) | 217 / 1006 | `2` / `0` | 6 | 2.5 / 2.5 / 2.5 / 1.5 | **9.0** | **Giữ** | Đã nối `network_mock_shield.py` & `vcr_cassette_guard.py` bên cạnh 6 pattern Playwright/CDP. |
| [api-spec-to-e2e-matrix](../../skills/03-api-and-contracts/api-spec-to-e2e-matrix/SKILL.md) | 145 / 1012 | `6` / `4` | 2 | 2.5 / 3.0 / 2.5 / 1.5 | **9.5** | **Giữ** | Nối đủ `generate_api_matrix.py`, `pairwise_generator.py`, `e2e_flow_prober.py`, `newman_analyzer.py`, `traffic_session_converter.py`. |
| [consumer-driven-contract-testing](../../skills/03-api-and-contracts/consumer-driven-contract-testing/SKILL.md) | 199 / 1009 | `3` / `0` | 4 | 2.5 / 2.5 / 2.5 / 1.5 | **9.0** | **Giữ** | Đã nối `contract_validator.py`, `api_drift_sentinel.py`, `spec_drift_sentinel.py`. |
| [graphql-and-grpc-testing](../../skills/03-api-and-contracts/graphql-and-grpc-testing/SKILL.md) | 48 / 288 | `0` / `0` | 1 | 2.0 / 1.0 / 2.0 / 1.5 | **6.5** | **Làm dày + Tool** | Mới thêm, lấp đúng chỗ trống GraphQL/gRPC/WS, nhưng **mỏng nhất Hub (`48` dòng)** và **chưa có Python tool**. |
| [backend-load-and-stress-patterns](../../skills/04-performance-and-load/backend-load-and-stress-patterns/SKILL.md) | 164 / 1286 | `5` / `4` | 3 | 2.5 / 3.0 / 2.5 / 1.5 | **9.5** | **Giữ** | Đã nối thêm `benchmark_perf_runner.py` & `slow_test_profiler.py` cùng `k6_analyzer.py`; đầy đủ ISO 29119 Perf Plan. |
| [observability-and-chaos-qa](../../skills/04-performance-and-load/observability-and-chaos-qa/SKILL.md) | 57 / 292 | `2` / `0` | 1 | 2.5 / 2.0 / 2.0 / 1.5 | **8.0** | **Làm dày** | Đã nối `observability_tester.py` & `chaos_resilience_probe.py`; cần mở rộng nội dung và `worked_case.md`. |
| [web-vitals-and-performance-profiler](../../skills/04-performance-and-load/web-vitals-and-performance-profiler/SKILL.md) | 219 / 1201 | `1` / `0` | 4 | 2.5 / 2.5 / 2.5 / 1.5 | **9.0** | **Giữ** | Đã nối `heap_leak_analyzer.py`; INP `UNMEASURED_INP` fail-closed. |
| [security-dast-sentinel](../../skills/05-security-and-compliance/security-dast-sentinel/SKILL.md) | 192 / 1488 | `7` / `5` | 4 | 2.5 / 3.0 / 2.5 / 2.0 | **10.0** | **Giữ** | Chuẩn mực vàng của Hub (`7` tool, đã nối `generate_sbom.py`, 2 ref AI-LLM & Attack Classes). |
| [skillspector-security-guard](../../skills/05-security-and-compliance/skillspector-security-guard/SKILL.md) | 103 / 655 | `0` / `3` | 1 | 2.5 / 2.5 / 2.5 / 2.0 | **9.5** | **Giữ** | 71 vectors / 17 categories, nối `synapse skillspector`; cần tinh chỉnh paraphrase VI để không bị `security-dast-sentinel` nuốt. |
| [wcag-audit-patterns](../../skills/05-security-and-compliance/wcag-audit-patterns/SKILL.md) | 237 / 1454 | `2` / `2` | 5 | 2.5 / 3.0 / 2.5 / 2.0 | **10.0** | **Giữ** | Kết hợp axe-core, keyboard trap, WCAG 2.2, `wcag_audit.py` và xuất VPAT 2.5. |

### 6.4. Nhóm `06-healing-and-resilience` (8 skills — Trung bình: 8.9 / 10, tăng từ 8.3 sau khi bỏ alias)

| Skill ID | Dòng / Từ | Tool / Cmd | Code Block | Điểm (P/H/K/C) | Tổng | Đề xuất | Đánh giá hiện trạng |
|---|---:|---:|---:|---|---:|---|---|
| [agentless-qa-repair](../../skills/06-healing-and-resilience/agentless-qa-repair/SKILL.md) | 125 / 782 | `2` / `0` | 2 | 1.5 / 2.5 / 2.0 / 2.0 | **8.0** | **Cân nhắc gộp** | Có `agentless_patcher.py`, nhưng vẫn trùng `0.553` với `failure-autopsy-and-healing` và câu VI bị lạc sang `systematic-debugging`. |
| [failure-autopsy-and-healing](../../skills/06-healing-and-resilience/failure-autopsy-and-healing/SKILL.md) | 117 / 932 | `3` / `0` | 2 | 2.0 / 3.0 / 2.5 / 2.0 | **9.5** | **Giữ (Đầu mối chính)** | Đã gỡ `scripts/triage_failures.sh` lỗi, nối `auto_heal_reflexion.py` & `live_visual_healer.py`. |
| [flaky-test-sentinel-and-quarantine](../../skills/06-healing-and-resilience/flaky-test-sentinel-and-quarantine/SKILL.md) | 164 / 1218 | `2` / `2` | 5 | 2.5 / 2.5 / 2.5 / 1.5 | **9.0** | **Giữ** | Công thức `N=5` + `flaky_detector.py` + `ci_healing_hook.py`; chỉnh `Next Subagent` (`"Pass quarantined tests to"`). |
| [self-healing-locator](../../skills/06-healing-and-resilience/self-healing-locator/SKILL.md) | 64 / 518 | `4` / `0` | 0 | 1.5 / 2.0 / 2.0 / 1.5 | **7.0** | **Làm dày / Gộp** | Đã nối `4` tool (`heuristic_locator_matcher`, `visual_som_helper`, `live_visual_healer`, `auto_heal_reflexion`), nhưng `64` dòng và `0` code block; cosine `0.564` với `failure-autopsy`. |
| [systematic-debugging](../../skills/06-healing-and-resilience/systematic-debugging/SKILL.md) | 155 / 1357 | `5` / `0` | 2 | 2.0 / 3.0 / 2.5 / 2.0 | **9.5** | **Giữ** | Quy trình 4 pha chặt chẽ, nối `5` tool; phân biệt paraphrase rõ hơn với `/debug`. |
| [test-driven-development](../../skills/06-healing-and-resilience/test-driven-development/SKILL.md) | 162 / 1288 | `4` / `0` | 2 | 2.0 / 3.0 / 2.5 / 2.0 | **9.5** | **Giữ** | Đã nối thêm `assertion_optimizer.py` & `ast_assertion_optimizer.py` bên cạnh `infer_linter.py` & `micro_mutator.py`. |
| [verification-before-completion](../../skills/06-healing-and-resilience/verification-before-completion/SKILL.md) | 165 / 1316 | `3` / `0` | 3 | 2.5 / 2.5 / 2.5 / 2.0 | **9.5** | **Giữ** | Đã hấp thụ `SENTINEL STATUS:` từ skill đã xoá, giữ vững gate DoD trước khi báo xong. |
| [visual-regression-sentinel](../../skills/06-healing-and-resilience/visual-regression-sentinel/SKILL.md) | 152 / 970 | `3` / `0` | 3 | 2.5 / 2.5 / 2.5 / 2.0 | **9.5** | **Giữ** | Đã nối đủ `smart_visual_masker.py`, `visual_diff_canvas.py`, `mechanical_ui_gate.py`. |

### 6.5. Nhóm `07-data-and-state` (4 skills — Trung bình: 8.8 / 10)

| Skill ID | Dòng / Từ | Tool / Cmd | Code Block | Điểm (P/H/K/C) | Tổng | Đề xuất | Đánh giá hiện trạng |
|---|---:|---:|---:|---|---:|---|---|
| [db-state-verifier-and-seeder](../../skills/07-data-and-state/db-state-verifier-and-seeder/SKILL.md) | 195 / 933 | `1` / `0` | 7 | 2.5 / 2.5 / 2.5 / 1.5 | **9.0** | **Giữ** | Bao phủ SQL/MongoDB/Redis + `db_sandbox.py`. |
| [file-and-report-validator](../../skills/07-data-and-state/file-and-report-validator/SKILL.md) | 170 / 855 | `1` / `1` | 4 | 2.5 / 2.5 / 2.5 / 2.0 | **9.5** | **Giữ** | Playwright download, openpyxl, streaming CSV oracle, PDF & `etl_data_reconciler.py`. |
| [localization-and-i18n-qa](../../skills/07-data-and-state/localization-and-i18n-qa/SKILL.md) | 54 / 286 | `1` / `1` | 1 | 2.5 / 2.0 / 2.0 / 1.5 | **8.0** | **Làm dày** | Đã nối `cldr_l10n_verifier.py` (`agent-qa cldr`); cần mở rộng ca RTL, IME, timezone DST & `worked_case.md`. |
| [synthetic-test-data-generator](../../skills/07-data-and-state/synthetic-test-data-generator/SKILL.md) | 246 / 1219 | `2` / `1` | 10 | 2.5 / 2.5 / 2.5 / 1.5 | **9.0** | **Giữ** | Đã bàn giao phần L10n sâu cho `localization-and-i18n-qa`, giữ thế mạnh boundary & idempotent generator. |

### 6.6. Nhóm `08-code-quality` (6 skills — Trung bình: 9.0 / 10, tăng từ 7.8 sau khi bỏ 2 skill thừa)

| Skill ID | Dòng / Từ | Tool / Cmd | Code Block | Điểm (P/H/K/C) | Tổng | Đề xuất | Đánh giá hiện trạng |
|---|---:|---:|---:|---|---:|---|---|
| [code-refactoring-refactor-clean](../../skills/08-code-quality/code-refactoring-refactor-clean/SKILL.md) | 98 / 618 | `0` / `1` | 1 | 2.0 / 2.0 / 2.0 / 2.0 | **8.0** | **Cập nhật** | Câu VI canonical đã pass; có thể nối `omni_parser.py` / `ast_cache.py` & thêm từ khoá VI `dọn dẹp`. |
| [graphify-impact-analyzer](../../skills/08-code-quality/graphify-impact-analyzer/SKILL.md) | 142 / 853 | `1` / `4` | 4 | 2.5 / 2.5 / 2.0 / 1.5 | **8.5** | **Cập nhật nhẹ** | Gắn `test_impact.py` & graphify; chỉnh `Next Subagent` đang ghi câu dài. |
| [lean-code-ladder](../../skills/08-code-quality/lean-code-ladder/SKILL.md) | 183 / 1662 | `4` / `0` | 0 | 2.5 / 3.0 / 2.5 / 1.5 | **9.5** | **Cập nhật nhẹ** | Nội dung rất sâu (7-rung + Surgical Principles), nối `4` tool; nên thêm 1 code/command block minh họa trực tiếp. |
| [repo-quality-audit](../../skills/08-code-quality/repo-quality-audit/SKILL.md) | 121 / 791 | `3` / `0` | 0 | 2.5 / 2.5 / 2.5 / 2.0 | **9.5** | **Cập nhật nhẹ** | Đã sửa sạch `11 Quality Gates` & `agent-qa analyze`; thêm 1 block CLI trực tiếp vào `SKILL.md`. |
| [senior-code-review](../../skills/08-code-quality/senior-code-review/SKILL.md) | 165 / 1275 | `2` / `0` | 2 | 2.5 / 2.5 / 2.5 / 2.0 | **9.5** | **Giữ** | 6-pillar + 4-Angle `simplify` + Onboarding Brief + Verdict; giảm nhầm với `security-dast-sentinel` ở paraphrase VI. |
| [technical-debt-harvester](../../skills/08-code-quality/technical-debt-harvester/SKILL.md) | 120 / 628 | `1` / `2` | 3 | 2.5 / 2.5 / 2.0 / 2.0 | **9.0** | **Giữ** | Gắn `debt_harvester.py` + `VI-DEBT-COLLECT` mutation regression test pass thực chất. |

### 6.7. Nhóm `09-ci-and-devops`, `10-agent-orchestration`, `11-ai-and-prompting` (13 skills — Trung bình: 8.7 / 10)

| Skill ID | Dòng / Từ | Tool / Cmd | Code Block | Điểm (P/H/K/C) | Tổng | Đề xuất | Đánh giá hiện trạng |
|---|---:|---:|---:|---|---:|---|---|
| [github-actions-templates](../../skills/09-ci-and-devops/github-actions-templates/SKILL.md) | 122 / 612 | `2` / `0` | 1 | 2.0 / 2.5 / 2.0 / 1.5 | **8.0** | **Cập nhật nhẹ** | Đã tích hợp bước `verify_all.py` & `skillspector --strict`; sửa `Next Subagent` (`"Pass to"`). |
| [gitlab-ci-templates](../../skills/09-ci-and-devops/gitlab-ci-templates/SKILL.md) | 128 / 602 | `1` / `0` | 1 | 2.0 / 2.5 / 2.0 / 1.5 | **8.0** | **Cập nhật nhẹ** | Đã chèn bước `verify_all.py`; sửa `Next Subagent` (`"Pass to"`). |
| [jenkins-pipeline-templates](../../skills/09-ci-and-devops/jenkins-pipeline-templates/SKILL.md) | 148 / 662 | `1` / `0` | 1 | 2.0 / 2.5 / 2.0 / 1.5 | **8.0** | **Cập nhật nhẹ** | Đã tích hợp stage `verify_all.py`; sửa `Next Subagent` (`"Pass to"`). |
| [actor-qa-swarm](../../skills/10-agent-orchestration/actor-qa-swarm/SKILL.md) | 127 / 684 | `1` / `0` | 2 | 2.5 / 2.5 / 2.0 / 2.0 | **9.0** | **Giữ** | Mailbox bất đồng bộ `autogen_qa_broker.py` + dead-letter rõ. |
| [agent-orchestration-multi-agent-optimize](../../skills/10-agent-orchestration/agent-orchestration-multi-agent-optimize/SKILL.md) | 138 / 833 | `2` / `0` | 1 | 2.5 / 2.5 / 2.0 / 2.0 | **9.0** | **Giữ** | Hết cảnh báo `SkillSpector AS3` (hệ scanner pass `0` findings); phân lịch LPT + cân nhắc nối `synapse_qa_bench.py`. |
| [event-stream-qa-orchestrator](../../skills/10-agent-orchestration/event-stream-qa-orchestrator/SKILL.md) | 126 / 641 | `1` / `0` | 2 | 2.5 / 2.5 / 2.0 / 2.0 | **9.0** | **Giữ** | EventStream SHA-256 chain qua `qa_event_stream.py`. |
| [persistent-planning-files](../../skills/10-agent-orchestration/persistent-planning-files/SKILL.md) | 165 / 1521 | `4` / `3` | 0 | 2.5 / 2.5 / 2.5 / 2.0 | **9.5** | **Cập nhật nhẹ** | Đã sửa `11 Quality Gates` trong `task_plan_example.md`; nên thêm 1 command block mẫu trực tiếp trong `SKILL.md`. |
| [qa-memory-os](../../skills/10-agent-orchestration/qa-memory-os/SKILL.md) | 161 / 1093 | `2` / `2` | 3 | 2.5 / 2.5 / 2.0 / 2.0 | **9.0** | **Giữ** | SQLite 3 tầng + `brain_indexer.py` + GC teardown. |
| [ai-rag-and-llm-eval](../../skills/11-ai-and-prompting/ai-rag-and-llm-eval/SKILL.md) | 57 / 308 | `1` / `2` | 1 | 2.5 / 2.0 / 2.0 / 1.5 | **8.0** | **Làm dày** | Đã nối `ai_eval_sentinel.py` & `agent-qa ai-eval`; cần làm dày phần multi-turn abstention, poisoning & `worked_case.md`. |
| [meta-prompt-crafter](../../skills/11-ai-and-prompting/meta-prompt-crafter/SKILL.md) | 166 / 1358 | `0` / `0` | 0 | 2.0 / 1.5 / 1.5 / 2.0 | **7.0** | **Cập nhật** | Khung thiết kế prompt hay nhưng thiếu gắn công cụ kiểm chứng (`typed_prompt_signatures.py` / `cove_verifier.py`) & `0` code block. |
| [mipro-prompt-compiler](../../skills/11-ai-and-prompting/mipro-prompt-compiler/SKILL.md) | 119 / 707 | `5` / `2` | 2 | 2.5 / 2.5 / 2.5 / 2.0 | **9.5** | **Giữ** | Fail-closed `SCREENED_ONLY`/`UNMEASURED` rõ; tách bạch ranh giới với `ai-rag-and-llm-eval`. |
| [qa-aci-interface](../../skills/11-ai-and-prompting/qa-aci-interface/SKILL.md) | 118 / 698 | `1` / `0` | 2 | 2.5 / 2.5 / 2.5 / 2.0 | **9.5** | **Giữ** | Phân biệt `SYNTAX_VALID` vs `BRACKET_BALANCE_ONLY` trong `swe_qa_aci.py`. |
| [token-and-context-optimizer](../../skills/11-ai-and-prompting/token-and-context-optimizer/SKILL.md) | 126 / 854 | `3` / `1` | 2 | 2.5 / 2.5 / 2.0 / 2.0 | **9.0** | **Giữ** | Sparse retrieval, `distill_log.py`, `context_slicer.py`; cân nhắc nối thêm `count_tokens.py` / `token_telemetry.py`. |

### 6.8. Nhóm Workflow `.agent/skills/` (7 skills — Trung bình: 9.4 / 10, tăng từ 8.9) & Plugin mẫu (1 skill — 8.0 / 10)

| Skill ID | Dòng / Từ | Tool / Cmd | `## 1..5` | Điểm (P/H/K/C) | Tổng | Đề xuất | Đánh giá hiện trạng |
|---|---:|---:|:---:|---|---:|---|---|
| [/super-plan](../../.agent/skills/super-plan/SKILL.md) | 124 / 1603 | `8` / `15` | Có | 2.5 / 3.0 / 2.5 / 1.5 | **9.5** | **Giữ** | Đã chuẩn `## 1..5`; quy trình 5 giai đoạn Risk-Routing, Research, DAG, 12-Mutant & `/solo --from-plan` rất mạnh. |
| [/solo](../../.agent/skills/solo/SKILL.md) | 170 / 1709 | `5` / `21` | Có | 2.5 / 3.0 / 2.5 / 2.0 | **10.0** | **Giữ** | Đã chuẩn hóa `## 1..5`, thống nhất `APPROVED_WITH_NOTES` với `/review` & `/ship`, gắn đủ `illustrative`. |
| [/review](../../.agent/skills/review/SKILL.md) | 124 / 1226 | `2` / `6` | Có | 2.5 / 3.0 / 2.5 / 2.0 | **10.0** | **Giữ** | Đã chuẩn `## 1..5`, 7-layer reconciliation, `APPROVED` vs `APPROVED_WITH_NOTES` vs `CHANGES_REQUESTED` nhất quán. |
| [/debug](../../.agent/skills/debug/SKILL.md) | 97 / 639 | `9` / `2` | Có | 2.5 / 2.5 / 2.5 / 2.0 | **9.5** | **Giữ** | Nối 9 tool điều tra & healing rất gọn; cần tách rõ ranh giới câu EN với `systematic-debugging`. |
| [/manual](../../.agent/skills/manual/SKILL.md) | 77 / 614 | `10` / `1` | Có | 2.5 / 2.5 / 2.5 / 2.0 | **9.5** | **Giữ** | Gắn `goldfish_review`, `checklist_query`, `super_plan/solo/senior_code_review --profile manual`. |
| [/ship](../../.agent/skills/ship/SKILL.md) | 89 / 648 | `5` / `1` | Có | 2.5 / 2.5 / 2.5 / 2.0 | **9.5** | **Giữ** | Snapshot + HMAC + `verify_all` + `debt_harvester` + `plan_harvester` + dọn worktree. |
| [/teamwork](../../.agent/skills/teamwork/SKILL.md) | 76 / 529 | `9` / `1` | Có | 2.5 / 2.0 / 2.0 / 1.5 | **8.0** | **Cập nhật nhẹ** | Rõ ràng opt-in `[PARALLEL_OK]`; kiểm tra pre-flight số lượng milestone song song trước khi cấp worktree. |
| [custom-security-headers-audit](../../examples/plugins/sample-custom-plugin/skills/custom-security-headers-audit/SKILL.md) | 30 / 189 | Plugin | Mẫu | 2.0 / 2.5 / 2.5 / 1.0 | **8.0** | **Giữ (Plugin Sample)** | Fail-closed exit `2`, chạy từ thư mục plugin; chuẩn vai trò ví dụ tối giản cho hệ plugin. |

---

## 7. Đề xuất hành động tiếp theo: Thêm / Sửa / Cập nhật / Xoá

### 7.1. SỬA & CHUẨN HÓA (Ưu tiên P1)
1. **Nâng độ phủ paraphrase của `skill_router.py` từ `70.0%` EN / `88.6%` VI lên `>= 90%`:**
   - Rà nhóm động từ hành động & chẩn đoán trong `ACTION_PATTERNS` / `DIAGNOSTIC_PATTERNS` / `IMPERATIVE_ACTION_LEAD` để không làm rơi `71` câu EN và `19` câu VI thành `INQUIRY`.
   - Bổ sung từ khoá phân tách rạch ròi cho các cặp hay va chạm: `debug` (runtime/stack triage) vs `systematic-debugging`, `/review` (`--plan`/`receipt`) vs `senior-code-review` (PR review), `/solo` (4-pillar execution) vs `/super-plan` (planning DAG), `skillspector-security-guard` (MCP/skill/agent) vs `security-dast-sentinel` (app HTTP/endpoint), `rbt-manual-testing` vs `file-and-report-validator`.
2. **Đồng nhất `Next Subagent` với `docs/reference/AGENT_ROLES.md`:**
   - Chọn 1 trong 2 hướng dứt khoát: *(Hướng khuyến nghị)* Mở rộng `docs/reference/AGENT_ROLES.md` thêm chính thức `test-designer`, `api-engineer`, `perf-engineer` (vì đã được dùng nhất quán ở các skill thiết kế/API/hiệu năng), đồng thời sửa **`8` dòng `"Pass to..."` / `"Pass verified locators to..."`** thành đúng mã role chuẩn.
3. **Đồng bộ nhãn `11 Quality Gates` & dọn tàn dư cũ:** Cập nhật các tệp ngoài `skills/` còn ghi `"10 Quality Gates"` (`tools/TOOLS_RUNBOOK.md`, `tools/contrib/dashboard_generator.py`, `tools/catalogs/quality_gates.json`, `tools/report/sarif_exporter.py`).

### 7.2. CẬP NHẬT & LÀM DÀY NỘI DUNG (Ưu tiên P1)
1. **Làm dày 4 skill mới (`graphql-and-grpc-testing`, `observability-and-chaos-qa`, `localization-and-i18n-qa`, `ai-rag-and-llm-eval`):**
   - Mở rộng từng `examples/worked_case.md` từ `5` dòng lên kịch bản thực hành đầy đủ (input fixture, lệnh chạy, output JSON kỳ vọng, failure case).
   - Viết `tools/api/graphql_grpc_probe.py` (tương thích Python stdlib / schema offline) và nối vào `graphql-and-grpc-testing` để xoá tình trạng skill duy nhất không có tool Hub.
2. **Bổ sung `>= 1` khối lệnh mẫu cho 7 skill đang có `0` code block** (`lam-script-generator`, `playwright-webapp-testing`, `self-healing-locator`, `lean-code-ladder`, `repo-quality-audit`, `persistent-planning-files`, `meta-prompt-crafter`), và ghi chú rõ target-repo sample cho `scripts/*.sh` trong `bats-testing-patterns`.
3. **Nối thêm ~12 tool giá trị cao còn bị bỏ trống trong `TOOL_CATALOG.json` & `tools/`:**
   - `security-dast-sentinel` <- `pentest_scope_guard.py`, `security_scanner.py`.
   - `db-state-verifier-and-seeder` / `repo-quality-audit` <- `trace_data_flow.py`.
   - `meta-prompt-crafter` <- `typed_prompt_signatures.py`, `tools/ai/cove_verifier.py`.
   - `token-and-context-optimizer` <- `count_tokens.py`, `token_telemetry.py`, `benchmark_swarm_context.py`.
   - `backend-load-and-stress-patterns` <- kéo `jtl_analyzer.py`, `generate_jmx_plan.py` lên `SKILL.md` chính.
   - `lam-script-generator` / `clean-pom-crafter` <- `omni_parser.py`.
   - `agent-orchestration-multi-agent-optimize` <- `synapse_qa_bench.py`, `runaway_stopper.py`, `distill_skill.py`.
4. **Chuẩn hóa format `version` frontmatter:** Thống nhất quy chuẩn `version: "2.0.0"` (hoặc theo bump thật, bỏ lẫn lộn có/không ngoặc kép).

### 7.3. XOÁ / GỘP (Ưu tiên P2 — Giảm trùng lặp nội dung)
- **Không cần xoá skill nào mới ở vòng này** (cả 3 vỏ thừa cũ đã dọn xong).
- **2 ứng viên cân nhắc gộp cấu trúc (tối ưu số skill về ~55 nếu muốn gọn hơn):**
  1. Gộp `self-healing-locator` (`64` dòng, `0` code block) và/hoặc `agentless-qa-repair` (`cosine 0.553–0.564`) thành 2 chế độ con trực thuộc `failure-autopsy-and-healing`.
  2. Gộp `lam-script-generator` (`68` dòng, `0` code block) vào `clean-pom-crafter` nếu không nâng cấp sâu phần biên dịch Story/TestCase thành POM.

### 7.4. THÊM MỚI (Ưu tiên P2 — Khép kín phần còn lại của `tools/`)
Nếu muốn nâng tỷ lệ phủ `tools/TOOL_CATALOG.json` ở các mảng chưa có đại diện:
1. **`mcp-server-and-bridge-qa`** *(Domain `10-agent-orchestration` hoặc `03-api-and-contracts`)*: Phủ bộ **`tools/mcp/` (`0/3`)** gồm `mcp_server.py`, `mcp_docx_server.py`, `mcp_excel_server.py` (kiểm thử JSON-RPC schema, tool timeout, sandbox traversal).
2. **`concurrency-and-payment-interop-qa`** *(Domain `03-api-and-contracts` hoặc `07-data-and-state`)*: Phủ `tools/contrib/payment_interop_simulator.py` (ISO 8583 / gateway interop), idempotency key, webhook replay và double-submit race conditions.

---

## 8. Điều kiện nghiệm thu cho vòng nâng cấp tiếp theo

1. Tỷ lệ nhận diện toàn bộ `SKILL_ROUTE_SPECS` tăng từ **`180/257` (`70.0%`) EN** và **`242/273` (`88.6%`) VI** lên **`>= 90%` cả hai ngôn ngữ** (giữ nguyên `65/65` canonical & Slash).
2. `0/58` skill trong `skills/` bị thiếu Python/CLI tool (nối `graphql_grpc_probe.py` cho `graphql-and-grpc-testing`), và `0/58` skill có `0` code block hay `Next Subagent` viết câu văn tự do.
3. 4 tệp `examples/worked_case.md` của 4 skill mới đều có walkthrough thực hành đầy đủ kèm fixture & lệnh kiểm chứng độc lập.
4. `verify_all.py --mode hub --tier impact`, `skillspector.py --scan-skills --strict`, `validate_skills_schema.py`, và toàn bộ bộ test giữ vững trạng thái **0 findings / 100% PASS / 0 UTF-8 BOM**.
