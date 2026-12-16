<div align="center">

<img src="docs/diagrams/hero-banner.svg" alt="Synapse Hub — Agentic QA Hub, 51 testing skills & 11 DoD quality gates" width="100%" />

<br />

[Tiếng Việt](README.md) · **[English](README.en.md)** · [Try Online (Playground)](https://teevee98.github.io/Synapse-Hub/#interactive-playground) · [Feedback & Issues](https://github.com/TeeVee98/Synapse-Hub/discussions)

[![Docs Website](https://img.shields.io/badge/Docs-GitHub%20Pages-06b6d4.svg?style=flat-square)](https://teevee98.github.io/Synapse-Hub/)
[![npm version](docs/badges/npm-version.svg)](https://www.npmjs.com/package/@teevee98/synapse-hub)
[![PyPI version](docs/badges/pypi-version.svg)](https://pypi.org/project/synapse-hub/)
[![CI Quality Gates](https://github.com/TeeVee98/Synapse-Hub/actions/workflows/ci_quality_gates.yml/badge.svg)](https://github.com/TeeVee98/Synapse-Hub/actions/workflows/ci_quality_gates.yml)
[![Quality Gates](https://img.shields.io/badge/Quality%20Gates-11%2F11%20DoD%20PASS-success.svg?style=flat-square)](docs/QUALITY_GATES.en.md)
[![node version](https://img.shields.io/badge/node-%3E%3D18.0.0-brightgreen.svg?style=flat-square)](https://nodejs.org)
[![python version](https://img.shields.io/badge/python-%3E%3D3.10-blue.svg?style=flat-square)](https://python.org)
[![VS Code Marketplace](docs/badges/vscode-marketplace.svg)](https://marketplace.visualstudio.com/items?itemName=Teevee98.synapse-hub-vscode)
[![license](https://img.shields.io/badge/license-MIT-green.svg?style=flat-square)](LICENSE)
[![Ecosystem](https://img.shields.io/badge/AI%20Ecosystem-Antigravity%20%7C%20Cursor%20%7C%20Claude%20%7C%20Copilot%20%7C%20Windsurf-orange.svg?style=flat-square)](docs/CLIENT_SUPPORT_MATRIX.md)

[What it catches](#what-it-catches) · [Quickstart](#3-minute-quickstart) · [CLI commands](#common-cli-commands) · [Agent team](#ai-agent-team--workflows-15-roles--7-workflows) · [11 DoD gates](#11-definition-of-done-dod-quality-gates) · [CI/CD & hooks](#cicd-and-pre-commit) · [Documentation](#documentation)

</div>

---

Synapse Hub is an **Agentic QA Engineering Hub** (zero external dependencies for the core engine and DoD gates) combining **51 specialized QA skills** (Manual RBT, Playwright E2E, API, Mobile Appium, Security DAST/ASVS, Load, WCAG), **7 agent workflows** (`/super-plan`, `/solo`, `/review`, `/debug`, `/manual`, `/teamwork`, `/ship`), an **MCP Server & VS Code Extension**, and **11 DoD Quality Gates** (with static fake-pass & hard-sleep linting enforced at Gate 7).

| 11 DoD Gates | 51 QA Skills | Try Online (Zero Install) | VS Code & CI/CD |
| :---: | :---: | :---: | :---: |
| Blocks fake passes & hard sleeps | 15 roles & 7 agent workflows | [Interactive Playground](https://teevee98.github.io/Synapse-Hub/#interactive-playground) | 1-click Quick Fix & SARIF PR |

> [!NOTE]
> **Author:** Thế Vị ([@TeeVee98](https://github.com/TeeVee98)) | **License:** [MIT License](LICENSE)  
> **Version:** `v5.8.2` | **Scale:** 51 Standardized QA Skills, 15 AI Agent Roles (9 Personas + 6 Specialists), 11 DoD Quality Gates, 173 CLI Commands (250 names including aliases), 166 Catalog Tools, 7 Agent Workflows.\
> **Requirements:** `Python >= 3.10` (core runtime), `Node.js >= 18.0.0` (for `npx` / `npm`), and `Git`. Check your setup with `npx @teevee98/synapse-hub doctor`.  
> **Canonical npm package:** Always use the scoped package **`@teevee98/synapse-hub`** (unscoped `synapse-hub@3.0.1` is a separate legacy package on npm).

<div align="center">

<img src="docs/diagrams/synapse-demo.webp" alt="Synapse Hub 22-second demo: GitHub PR blocks AI fake-pass test, 1-click Quick Fix in VS Code, and 11/11 DoD Quality Gates pass" width="92%" />

<sub><i>22-second walkthrough (60 FPS): GitHub PR blocks AI-generated fake-pass &amp; hard-sleep test → 1-click Quick Fix in VS Code → push fix &amp; pass all 11/11 DoD Quality Gates.</i></sub>

</div>

---

## What it catches

When engineers and QA teams generate tests with Cursor, Copilot, Claude Code, or Antigravity, four issues show up repeatedly:

| Without guardrails | With Synapse Hub |
| :--- | :--- |
| ✗ **Fake-pass tests:** Green run with 0 assertions or tautological checks. | ✓ **Static AST checks:** Flags assertion-free tests and requires real verification. |
| ✗ **Hardcoded sleeps:** `sleep(5000)` / `waitForTimeout` calls make CI slow and flaky. | ✓ **Delay detection:** Flags fixed sleeps and suggests web-first / event-driven waits. |
| ✗ **Oversized CI logs:** 20,000-line logs burn LLM context windows. | ✓ **Log distillation (`distill`):** Preserves failure signals and runner exit status. |
| ✗ **Leaked credentials:** Plaintext tokens or passwords committed inside test files. | ✓ **Gate 6 secret scan:** Blocks hardcoded credentials before commit. |

```mermaid
flowchart LR
    Raw["Test scripts<br/>Playwright · Pytest · Cypress · Katalon"]
    --> Linter["AST Linter<br/>0-assert · Hard sleep · Swallowed errors"]
    --> POM["Clean POM<br/>Keep locators in Page Objects"]
    --> Mut["Mutation & Security<br/>Kill >= 80% · Zero secrets"]

    Mut ==>|Passed 11/11 gates| Pass["Ready for PR merge"]
    Mut -.->|On CI failure| Distill["Condense failure logs (distill)"]
    Mut -.->|Violation| Reject["Block merge & suggest fix"]

    classDef passClass fill:#1b4725,stroke:#2ea043,stroke-width:2px,color:#ffffff;
    classDef rejectClass fill:#4c1d1d,stroke:#da3633,stroke-width:2px,color:#ffffff;
    classDef distillClass fill:#7a5310,stroke:#d29922,stroke-width:2px,color:#ffffff;
    class Pass passClass;
    class Reject rejectClass;
    class Distill distillClass;
```

Example output on a `tests/login.spec.ts` containing `waitForTimeout(5000)` and no `expect()`:

```diff
$ npx @teevee98/synapse-hub lint ./tests
  Target Scope : 1 Test Scripts in tests/ (Polyglot)
  Critical : 1 | Warnings : 1 | Health Score : 0.0%

! [CRITICAL] EXCESSIVE_HARD_DELAY — tests/login.spec.ts:3
- await page.waitForTimeout(5000);
+ await page.waitForLoadState('domcontentloaded'); // or expect(locator).toBeVisible()

! [WARNING] FAKE_PASS_NO_ASSERTION — tests/login.spec.ts:1
+ await expect(page.locator('#dashboard')).toBeVisible();
```

---

## 3-minute quickstart

You do not need to learn all 51 skills up front. Run three commands against any test repository:

```bash
npx @teevee98/synapse-hub doctor        # 1. Check Python, Node.js, and Git
npx @teevee98/synapse-hub lint ./tests  # 2. Scan for fake passes and hard sleeps
npx @teevee98/synapse-hub verify .      # 3. Run all 11 DoD quality gates
```

> [!TIP]
> Need a 1-page cheat sheet for your QA team? Read the **[1-page QC team quickstart](docs/QC_QUICKSTART.en.md)** or expand your role below.

<details>
<summary><b>For Manual QA / QC (zero-code — VS Code Extension & 12-column Excel)</b></summary>

1. Install the [VS Code Extension](https://marketplace.visualstudio.com/items?itemName=Teevee98.synapse-hub-vscode) (or offline `.vsix` from [GitHub Releases](https://github.com/TeeVee98/Synapse-Hub/releases/latest)), or open the local web UI via `npx @teevee98/synapse-hub ui`.
2. Open **QA Sentinel Toolkit** in the VS Code Activity Bar and click **Export Excel Template**.
3. Generate Clean POM Playwright specs from Markdown test cases:
   ```bash
   npx @teevee98/synapse-hub scaffold-tc testcase.md --out .
   ```

</details>

<details>
<summary><b>For Junior Automation (scaffold a Playwright / Pytest starter repo)</b></summary>

```bash
npx @teevee98/synapse-hub new my-tests --template playwright --profile starter
cd my-tests && npx @teevee98/synapse-hub lint ./tests
npx @teevee98/synapse-hub fix ./tests --dry-run
npx @teevee98/synapse-hub ui   # or export HTML report: npx @teevee98/synapse-hub lint ./tests --html
```

</details>

<details>
<summary><b>For Tech Leads / CI (add to an existing repository & install pre-push hook)</b></summary>

```bash
npx @teevee98/synapse-hub doctor
npx @teevee98/synapse-hub init --profile standard
npx @teevee98/synapse-hub setup --target .
npx @teevee98/synapse-hub verify .
```

</details>

**Installation channels:**
- **Node.js / NPX (recommended):** `npx @teevee98/synapse-hub` or `npm install -g @teevee98/synapse-hub` — includes all 51 domain skills, 7 workflow skills, `examples/`, templates, and IDE bridges, dispatching 250 allowlisted command names (including aliases) through `bin/agent-qa.js` to Python 3.10+.
- **Python CLI & SDK:** `pip install git+https://github.com/TeeVee98/Synapse-Hub.git` (supports optional extras `[excel,vision,treesitter,ai-optimizer,all]`, no Node.js required). Published artifacts are also available on [PyPI](https://pypi.org/project/synapse-hub/), **Homebrew** (`brew install teevee98/tap/synapse-hub` for macOS/Linux), [GitHub Releases](https://github.com/TeeVee98/Synapse-Hub/releases/latest) (standalone binaries & `.vsix`), and Docker GHCR.
- **Reference suites (`examples/`):** [Playwright TS](examples/playwright-crm-suite) · [Cypress](examples/cypress-ecommerce-suite) · [Pytest API](examples/pytest-api-suite) · [Katalon](examples/katalon-suite) · [Selenium Java](examples/selenium-suite) · [Mobile Appium](examples/mobile-crm-suite) · [Perf k6/Locust](examples/perf-backend-suite).

---

## Common CLI commands

| Command | Purpose |
| :--- | :--- |
| `synapse-hub lint ./tests` | Catch fake-passes, hard sleeps, and swallowed exceptions (TS/JS, Python, Groovy) |
| `synapse-hub verify .` | Run all 11 DoD quality gates |
| `synapse-hub analyze` | Write a repository test-health summary to `PROJECT_HEALTH_REPORT.md` |
| `synapse-hub distill --file path/to/ci.log` | Condense CI logs (pass `--exit-code` when the runner status is available) |
| `synapse-hub export-excel` | Create a blank 12-column test case workbook (requires `openpyxl`) |
| `synapse-hub mutate ./tests` | Estimate assertion sensitivity (pass `--test-cmd` to run live mutants) |
| `synapse-hub lint-docs` · `synapse-hub skillspector` · `synapse-hub mcp-serve` | Audit docs/links, scan skills/ASVS posture, and launch the stdio MCP Server |

For a Markdown table, run `synapse-hub export-excel testcases.md -o cases.xlsx` to export its columns directly (the blank template includes risk probability and impact columns). See supported platforms and IDEs in the [Client Support Matrix](docs/CLIENT_SUPPORT_MATRIX.md).

---

## AI agent team & workflows (15 roles · 7 workflows)

### `/solo` — Default Single-Agent Verification Loop

For day-to-day engineering work, Synapse Hub defaults to **`/solo`** (paired with spec-driven DAG planning in **`/super-plan`**) in a single session — avoiding multi-agent coordination overhead and merge collisions. Every non-trivial change passes **4 mandatory phases backed by HMAC-signed receipts** (`tools/orchestration/solo_runner.py`):

1. **Red QA (`--red`):** Write a failing test first (covering Positive, Negative, Boundary, and Resilience) and certify the real failure receipt.
2. **Blue Dev (`--green`):** Implement the minimal fix until tests turn green without weakening assertions.
3. **Live Mutation (`--mutation`):** Inject AST mutants into changed logic and require **`>= 80%`** kill rate.
4. **Purple Auditor (`--purple`):** Run an adversarial self-audit across the diff, probe edge/null/tautology vectors, verify downstream callers (`call_graph_indexer.py`), and pass all 11 DoD gates.

```bash
# Run /solo phase-by-phase or directly from a /super-plan file:
python3 tools/orchestration/solo_runner.py --red --test-cmd "pytest tests/test_target.py -q"
python3 tools/orchestration/solo_runner.py --green --mutation --purple --test-cmd "pytest tests/test_target.py -q"
```

### 7 workflows & 15 AI agent roles (scale up when needed)

| Mode | When to use | Execution & verification model |
| :--- | :--- | :--- |
| **`/super-plan` -> `/solo`** *(default)* | Everyday coding, bug fixes, and automated test authoring | Spec-driven DAG planning (`super_plan_engine.py`) and sequential `Red -> Blue -> Mutation >= 80% -> Purple` loop with HMAC receipts (`solo_runner.py`). |
| **`/manual` · `/debug` · `/review` · `/ship`** | Manual QA design, root-cause debugging, adversarial review & closure | ISO 29119-3 BRD/RBT auditing (`/manual`), 4-phase debugging (`/debug`), call-graph & diff audit (`senior_code_review.py`), and ADR archiving (`/ship`). |
| **`/teamwork`** *(multi-agent, opt-in)* | Only when large workloads have strictly disjoint write sets (`[PARALLEL_OK]`) | LPT shard balancing (`matrix_sharder.py`), **isolated git worktrees** (`worktree_manager.py`), **Actor QA message broker** (`autogen_qa_broker.py`), then combined `/review`. |

<details>
<summary><b>15 declarative AI agent roles (<code>ai-agents/personas/</code> & <code>ai-agents/specialists/</code>)</b></summary>

Defined in [agents_manifest.json](agents_manifest.json) behind front-door [`orchestrator`](ai-agents/personas/orchestrator.md) across a 5-stage FSM and 4 model capability tiers (`fast_explorer`, `code_workhorse`, `deep_architect`, `adversarial_auditor`):

| FSM stage | Personas (`ai-agents/personas/`) | Responsibility |
| :--- | :--- | :--- |
| **Front-Door** | [`orchestrator`](ai-agents/personas/orchestrator.md) | Intent resolution, skill routing, and subagent coordination |
| **1. Discovery** | [`live-explorer`](ai-agents/personas/live-explorer.md) · [`test-designer`](ai-agents/personas/test-designer.md) | Live DOM/AOM probing with Playwright, selector mapping, RBT matrices & Excel suites |
| **2. Synthesis** | [`pom-crafter`](ai-agents/personas/pom-crafter.md) · [`api-engineer`](ai-agents/personas/api-engineer.md) | Clean POM PageClasses (flat architecture), web/mobile scripts, and API/contract suites |
| **3. Execution** | [`test-runner`](ai-agents/personas/test-runner.md) · [`perf-engineer`](ai-agents/personas/perf-engineer.md) · [`api-engineer`](ai-agents/personas/api-engineer.md) | Headless CLI execution, JUnit XML capture, JMeter / k6 / Locust & Web Vitals profiling |
| **4. Autopsy & Heal** | [`failure-analyst`](ai-agents/personas/failure-analyst.md) | Root-cause triage from JUnit XML, logs & screenshots with closed-loop selector healing |
| **5. Acceptance DoD** | [`quality-gatekeeper`](ai-agents/personas/quality-gatekeeper.md) | 11 DoD Quality Gates enforcement, mutation `>= 80%`, and adversarial sign-off |

**6 on-demand specialists (`ai-agents/specialists/`):** [`silent-failure-hunter`](ai-agents/specialists/silent-failure-hunter.md) (fake passes & swallowed exceptions) · [`pr-test-analyzer`](ai-agents/specialists/pr-test-analyzer.md) (coverage delta & blast radius) · [`spec-miner`](ai-agents/specialists/spec-miner.md) (BRD/OpenAPI test criteria) · [`code-simplifier`](ai-agents/specialists/code-simplifier.md) (lean code cleanup) · [`database-reviewer`](ai-agents/specialists/database-reviewer.md) (migrations & DB fixtures) · [`build-error-resolver`](ai-agents/specialists/build-error-resolver.md) (build & dependency fixes).

</details>

<details>
<summary><b>Running <code>/teamwork</code> (opt-in parallel multi-agent execution on isolated worktrees)</b></summary>

```bash
# 1. Scaffold a teamwork DAG and verify strictly disjoint [PARALLEL_OK] write sets:
python3 tools/design/super_plan_engine.py scaffold --execution-mode teamwork --task "<parallel-task>" --files <files...> --output auto --json

# 2. Verify Actor message broker health (zero deadlocks) before parallel dispatch:
python3 tools/orchestration/autogen_qa_broker.py check-health

# 3. Run /teamwork orchestration and reconcile the merged diff before /ship:
python3 tools/orchestration/workflow_cli.py teamwork
python3 tools/orchestration/senior_code_review.py --strict --json
```

*Safety boundary: `/teamwork` is strictly opt-in; every worker operates in its own isolated git worktree with disjoint file ownership and must pass `/review` before `/ship` cleans up temporary worktrees.*

</details>

---

## 11 Definition-of-Done (DoD) quality gates

Every test change is checked against 11 gates before merge (see full rules and error codes in [docs/QUALITY_GATES.en.md](docs/QUALITY_GATES.en.md)):

| Gate | Scope | Pass criterion |
| :--- | :--- | :--- |
| **Gate 1** | UTF-8 No BOM encoding | Zero BOM bytes |
| **Gate 2** | Path portability | Zero hardcoded machine-specific absolute paths |
| **Gate 3** | Clean POM (Flat Architecture) | Zero raw XPath/CSS locators inside test scripts |
| **Gate 4** | AI docs & link integrity | Zero non-existent PageClasses or broken relative links |
| **Gate 5** | Temporary file blacklist | Zero `.tmp` files, scratch logs, or heap dumps committed |
| **Gate 6** | Credential security | Zero plaintext passwords or API tokens |
| **Gate 7** | Static defects & fake passes | Zero 0-assert tests, zero fixed sleeps |
| **Gate 8** | Assertion mutation sensitivity | Static mode logs `HEURISTIC_PASS`; live `--test-cmd` requires `>= 80%` kill rate |
| **Gate 9** | Skill routing & collision guard | Trigger similarity `< 0.75` |
| **Gate 10** | Load & performance evidence | Hub mode logs `SKIPPED_NO_LOAD_ARTIFACT` when absent; target mode requires measurements |
| **Gate 11** | 15-tier token optimization | Checks 9 production-active tiers and reports 6 simulation tiers |

<details>
<summary><b>Assurance tier classification & license guard</b></summary>

| Assurance tier | Covered scope | Verification basis |
| :--- | :--- | :--- |
| **Deterministic (`DETERMINISTIC`)** | Gates 1–7, Gate 9, manifest version sync (`check_version_sync.py`), CI workflow permission checks, and Node/Python CLI allowlist parity. | Exit code `0` from local or CI execution on the target commit. |
| **Heuristic / live opt-in (`HEURISTIC_OR_LIVE`)** | Gate 8 (`micro_mutator.py`: static mode logs `HEURISTIC_PASS`; live mutation requires `--test-cmd`) and the 6/15 `INFO / SIMULATION` tiers of Gate 11. | Counts as live verification only when executed with `--test-cmd` at `>= 80%` kill rate. |
| **Artifact-dependent (`ARTIFACT_DEPENDENT`)** | Gate 10 (`.jtl` / `perf_metrics.json`), dashboard telemetry (`serve_dashboard.py` marks missing artifacts `UNVERIFIED`), and staging `rc-evidence-lane` (fail-closed secrets). | Fresh artifact tied to commit SHA and timestamp; never inferred from defaults. |
| **Policy floor vs CI results (`SCOPED_FLOOR`)** | Global `pyproject.toml` coverage floor (`fail_under = 80`, CI verified at `80.26%`), zero-waiver global `mypy` (`strict = true` across all **380/380** `tools/` modules), and cross-platform SHA-256 `requirements.lock`. | Config enforces hard floors; actual numbers come from CI artifacts on the current commit. |

*Synapse Hub includes a Pre-flight Integrity Guard preserving author attribution for Thế Vị (@TeeVee98) and MIT license notices.*

</details>

---

## CI/CD and Pre-commit

```yaml
# GitHub Actions (.github/workflows/verify.yml):
- name: Run Synapse Hub Quality Gates
  uses: TeeVee98/Synapse-Hub@v5.8.2
  with:
    mode: 'target'

# Or run directly on any CI provider (GitLab CI, Bitbucket, Jenkins):
- name: Run Synapse Hub Quality Gates
  run: npx @teevee98/synapse-hub verify .
```

```yaml
# Pre-commit hook (.pre-commit-config.yaml):
repos:
  - repo: https://github.com/TeeVee98/Synapse-Hub
    rev: <tag-or-commit-containing-these-hooks>
    hooks:
      - id: synapse-lint
      - id: synapse-verify
```

<details>
<summary><b>Report only new lint warnings in Pull Requests (<code>--base-dir</code>)</b></summary>

This mode reports only new lint findings introduced by a PR, filtering out pre-existing warnings on the target branch (such as `main`):

- **Run locally:** From your PR branch root with a checkout of the target branch at `../base`:
  ```bash
  python tools/core/cli.py lint tests --base-dir ../base/tests
  ```
  *(Add `--format json` to read the `all_defects` list from a script).*
- **In CI:** The `New test findings` (`pr-lint`) job checks out both PR `base` and `head` SHAs, runs the base linter against `tests/`, and prints only new findings with file, line, and explanation.
- **Matching rules:** Pre-existing findings shifted by line insertions are matched by content; renamed files are treated as new; a missing `--base-dir` directory fails closed with exit code `2`.

</details>

---

## Troubleshooting

- **Missing Python >= 3.10 or PATH mismatch with `npx`:** Run `npx @teevee98/synapse-hub doctor` to inspect Python, Node.js, Git, and browser binaries.
- **Gate 1 (UTF-8 BOM) or Windows encoding errors:** Run `synapse-hub fix` or configure UTF-8 without BOM (`PYTHONIOENCODING=utf-8`).
- **Gate 4 documentation or link drift errors:** Run `synapse-hub lint-docs` to locate the exact Markdown file and line referencing a missing path.

---

## Documentation

| Category | Documents | Covers |
| :--- | :--- | :--- |
| **Docs website** | [Docs Website & Playground](https://teevee98.github.io/Synapse-Hub/) · [Vietnamese Docs](https://teevee98.github.io/Synapse-Hub/vi/) | Searchable 51-skill catalog, 14 Core CLI reference, and zero-backend Interactive Playground |
| **How-to guides** | [CI/CD Playbook](docs/CI_CD_INTEGRATION.en.md) · [MCP Server Setup](docs/MCP_SETUP.en.md) | GitHub Actions/GitLab CI setup (with PR SARIF annotations) and MCP integration for Cursor, Claude, and Antigravity |
| **Reference** | [CLI Reference](docs/CLI_REFERENCE.en.md) · [11 DoD Quality Gates](docs/QUALITY_GATES.en.md) · [Client Support Matrix](docs/CLIENT_SUPPORT_MATRIX.md) | 173 canonical CLI commands, Gate 1–11 rules, and IDE integration scope |
| **Architecture & releases** | [Architecture & Benchmarks](docs/ARCHITECTURE.en.md) · [Changelog](CHANGELOG.md) | System internals, Clean POM layout, and release history |
| **Governance** | [Contributing](docs/CONTRIBUTING.en.md) · [Security Policy](SECURITY.md) · [Code of Conduct](.github/CODE_OF_CONDUCT.md) | PR workflow, vulnerability disclosure, and community standards |
| **Feedback & issues** | [Report a Bug](https://github.com/TeeVee98/Synapse-Hub/issues/new?template=bug_report.yml) · [Propose an Idea](https://github.com/TeeVee98/Synapse-Hub/issues/new?template=feature_request.yml) · [Docs Feedback](https://github.com/TeeVee98/Synapse-Hub/issues/new?template=docs_and_feedback.yml) · [Discussions](https://github.com/TeeVee98/Synapse-Hub/discussions) | Report bugs, propose skills/features, or ask questions in English or Vietnamese (no code required) |

---

## Credits and license

Synapse Hub is built by **Thế Vị ([@TeeVee98](https://github.com/TeeVee98))** under the [MIT License](LICENSE), drawing ideas from open-source work across the AI engineering ecosystem.

<details>
<summary><b>Referenced open-source projects and authors (Credits)</b></summary>

- **Engineering principles & lean code:** [Andrej Karpathy](https://github.com/multica-ai/andrej-karpathy-skills) (Think Before Coding, Simplicity First), [Dietrich Gebert / Ponytail](https://github.com/DietrichGebert/ponytail) (7-Rung Reuse Ladder, Lazy Senior Review).
- **Testing discipline & workflows:** [Jesse Vincent / Superpowers](https://github.com/obra/superpowers) (Iron Laws, TDD, Systematic Debugging, Worktree Isolation), [Ahmad Adi / Planning-with-Files](https://github.com/OthmanAdi/planning-with-files) (Durable 3-File Planning & Completion Gate).
- **Multi-agent orchestration:** [Garry Tan / GStack](https://github.com/garrytan/gstack) (Runaway Stopper Sentinel, Pure Headless Invariant), [Seth Hobson / Agents](https://github.com/wshobson/agents) (Agent Personas), [Bloop AI / Vibe-Kanban](https://github.com/BloopAI/vibe-kanban) (Agent Worktree Coordination).
- **Memory, AST & code analysis:** [Graphify](https://github.com/Graphify-Labs/graphify) (Knowledge Graph & Groovy AST), [Colby McHenry / Codegraph](https://github.com/colbymchenry/codegraph) (Local MCP Code Knowledge Graph), [thedotmack / Claude-Mem](https://github.com/thedotmack/claude-mem) (Hierarchical Memory OS).
- **Token optimization & environment tooling:** [Julius Brussee / Caveman](https://github.com/JuliusBrussee/caveman) (Terse Token Compression), [Jarrod Watts / Claude-HUD](https://github.com/jarrodwatts/claude-hud) (Statusline Telemetry HUD), [Kazuki Yamada / Repomix](https://github.com/yamadashy/repomix) (Repo Packaging & Token Estimation), [farion1231 / CC-Switch](https://github.com/farion1231/cc-switch) (Centralized Multi-Provider & Skill Sync), [musistudio / Claude-Code-Router](https://github.com/musistudio/claude-code-router) (Local Model Router Gateway).
- **Visual testing & design checks:** [NextLevelBuilder / UI-UX-Pro-Max](https://github.com/nextlevelbuilder/ui-ux-pro-max-skill) (BM25 Design Intelligence), [Leonxlnx / Taste-Skill](https://github.com/Leonxlnx/taste-skill) (Mechanical Finish Gate), [Hassan El Mghari / Hallmark](https://github.com/Nutlope/hallmark) (Anti-Slop Linting), [Cathryn Lavery / Diagram-Design](https://github.com/cathrynlavery/diagram-design) (Self-contained Diagram Architecture).
- **Platforms & standards:** [Anthropic](https://github.com/anthropics/skills) (Agent Skills Standard & Webapp Testing), [Microsoft Playwright](https://github.com/microsoft/playwright-mcp) (Playwright MCP Contract), [GitHub](https://github.com/github/github-mcp-server) (GitHub MCP Server), [Firecrawl](https://github.com/firecrawl/firecrawl) (Web Data Extraction API), [NVIDIA SkillSpector](https://github.com/NVIDIA/SkillSpector) (Security Taxonomy).

*Full attribution notices and licenses are maintained in [NOTICE](NOTICE) and [docs/adopted-ecosystem-tools.md](docs/adopted-ecosystem-tools.md).*

</details>
