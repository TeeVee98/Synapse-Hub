# 🧠 Synapse Hub — AI Test Quality Linter & Guardrails

*The Test Quality Linter & Guardrails for the Era of AI-Generated Code*

[🇻🇳 Tiếng Việt](README.md) | [🇬🇧 English Edition](README.en.md)

> **Core Mission:** A standalone linter and guardrail engine (zero external dependencies for core engine & DoD gates) safeguarding automated test suites when AI writes code — automatically catching "fake-pass" tests (0 assertions, tautologies), flagging fixed sleeps, preserving failure signals in condensed CI/CD logs, checking 15-tier token optimization, and guarding Clean POM architecture.  
> **Author:** Thế Vị ([@TeeVee98](https://github.com/TeeVee98)) | **License:** [MIT License](LICENSE)  
> **Version:** `v5.5.1` | **Scale:** 51 Standardized QA Skills, 15 AI Agent Roles (9 Personas + 6 Specialists), 11 DoD Quality Gates, 168 CLI Commands (245 names including aliases), 166 Catalog Tools, 7 Agent Workflows.

[![npm version](docs/badges/npm-version.svg)](https://www.npmjs.com/package/@teevee98/synapse-hub)
[![PyPI version](https://img.shields.io/pypi/v/synapse-hub?style=flat-square&color=blue)](https://pypi.org/project/synapse-hub/)
[![CI Quality Gates](https://github.com/TeeVee98/Synapse-Hub/actions/workflows/ci_quality_gates.yml/badge.svg)](https://github.com/TeeVee98/Synapse-Hub/actions/workflows/ci_quality_gates.yml)
[![Quality Gates](https://img.shields.io/badge/Quality%20Gates-11%2F11%20DoD%20PASS-success.svg?style=flat-square)](docs/QUALITY_GATES.en.md)
[![node version](https://img.shields.io/badge/node-%3E%3D18.0.0-brightgreen.svg?style=flat-square)](https://nodejs.org)
[![python version](https://img.shields.io/badge/python-%3E%3D3.10-blue.svg?style=flat-square)](https://python.org)
[![VS Code Marketplace](docs/badges/vscode-marketplace.svg)](https://marketplace.visualstudio.com/items?itemName=Teevee98.synapse-hub-vscode)
[![license](https://img.shields.io/badge/license-MIT-green.svg?style=flat-square)](LICENSE)
[![Ecosystem](https://img.shields.io/badge/AI%20Ecosystem-Antigravity%20%7C%20Cursor%20%7C%20Claude%20%7C%20Copilot%20%7C%20Windsurf-orange.svg?style=flat-square)](docs/CLIENT_SUPPORT_MATRIX.md)

**Quick Navigation:** [Problem Solved](#-what-problem-does-synapse-hub-solve) • [3-Min Quickstart](#-quickstart-in-3-minutes) • [Core CLI](#-daily-core-cli-commands) • [11 DoD Gates](#-the-11-definition-of-done-dod-quality-gates) • [CI/CD & Hooks](#-cicd--pre-commit-integration) • [Troubleshooting](#-quick-troubleshooting) • [Docs](#-documentation--governance-diátaxis)  
**Prerequisites:** `Python >= 3.10` (core runtime), `Node.js >= 18.0.0` (for `npx` / `npm` launcher), and `Git`. Check environment: `npx @teevee98/synapse-hub doctor`.

---

## 💡 What Problem Does Synapse Hub Solve?

When engineers and QA teams use AI coding assistants (Cursor, Copilot, Claude Code, Antigravity) to generate automated tests, four recurring failure modes creep into CI:

| When AI Writes Tests Without Guardrails | When Protected by Synapse Hub 🛡️ |
| :--- | :--- |
| ❌ **"Fake-Pass" Tests:** Green checkmark, **0 assertions** or tautologies. | ✅ **Static AST Sentinel:** Flags empty tests and requires meaningful assertions. |
| ❌ **Hardcoded Sleeps:** Spams `sleep(5000)`, making CI slow and flaky. | ✅ **Smart Waits Enforced:** Flags fixed delays and guides dynamic waits. |
| ❌ **AI Context Overflow:** 20,000-line CI logs drown LLM context windows. | ✅ **Condensed Failure Output (`distill`):** Keeps failure signals and exit status. |
| ❌ **Security Leaks:** Accidental commits with plaintext tokens or passwords. | ✅ **Gate 6 Sentinel:** Detects and blocks hardcoded secrets before commit. |

```mermaid
flowchart LR
    Raw["📄 <b>AI Test Scripts</b><br/><i>Playwright · Pytest · Cypress · Katalon</i>"]
    --> Linter["🔍 <b>AST Linter</b><br/>0-assert · No sleep · No swallow"]
    --> POM["🏛️ <b>Clean POM</b><br/>No raw XPath/CSS in specs"]
    --> Mut["🧬 <b>Mutation & Security</b><br/>Kill >= 80% · Zero secrets"]

    Mut ==>|Passed 11/11 DoD| Pass["✅ <b>Ready for PR Merge</b>"]
    Mut -.->|On CI Failure| Distill["⚡ <b>Condense Logs (distill)</b>"]
    Mut -.->|Quality Violation| Reject["❌ <b>Block & Auto-Heal (Reflexion)</b>"]

    classDef passClass fill:#1b4725,stroke:#2ea043,stroke-width:2px,color:#ffffff;
    classDef rejectClass fill:#4c1d1d,stroke:#da3633,stroke-width:2px,color:#ffffff;
    classDef distillClass fill:#7a5310,stroke:#d29922,stroke-width:2px,color:#ffffff;
    class Pass passClass;
    class Reject rejectClass;
    class Distill distillClass;
```

```text
$ npx @teevee98/synapse-hub lint ./tests
[CRITICAL] tests/login.spec.ts:14  EMPTY_TEST_CASE     — Test block contains 0 assertions (fake pass)
[WARNING]  tests/login.spec.ts:27  HARD_SLEEP_DETECTED — Replace waitForTimeout(5000) with web-first expect()
Health Score: 72.0% | Critical Defects: 1 | Status: BLOCKED (Fix before merge)
```

---

## ⚡ Quickstart in 3 Minutes

You **never need to memorize 51 skills** to get started. Run three commands on any test repository (or open the **[⚡ 1-Page QC Team Quickstart](docs/QC_QUICKSTART.en.md)**):

```bash
npx @teevee98/synapse-hub doctor        # 1. Verify Python/Node/Git prerequisites
npx @teevee98/synapse-hub lint ./tests  # 2. Catch fake passes & hardcoded sleeps
npx @teevee98/synapse-hub verify .      # 3. Execute all 11 DoD Quality Gates
```

<details>
<summary><b>👔 Manual QA & QC Path (Zero-Code — VS Code Extension & 12-Column Excel)</b></summary>

*Goal: Design test cases, export 12-column Enterprise Excel workbooks, and transpile manual Markdown test cases into Clean POM Playwright code without writing code.*

1. Install the [VS Code Extension](https://marketplace.visualstudio.com/items?itemName=Teevee98.synapse-hub-vscode) (or offline `.vsix` from [GitHub Releases](https://github.com/TeeVee98/Synapse-Hub/releases/latest)), or launch Local Web Studio via `npx @teevee98/synapse-hub ui`.
2. Open **QA Sentinel Toolkit** in the VS Code Activity Bar → click **Export Excel Template**.
3. Transpile manual Markdown test cases into Clean POM Playwright specs:
   ```bash
   npx @teevee98/synapse-hub scaffold-tc testcase.md --out .
   ```

</details>

<details>
<summary><b>🎓 Junior Automation & Students Path (Playwright, Pytest)</b></summary>

*Goal: Scaffold a Clean POM starter project, detect fake passes, and preview supported fixes.*

```bash
npx @teevee98/synapse-hub new my-tests --template playwright --profile starter
cd my-tests && npx @teevee98/synapse-hub lint ./tests
npx @teevee98/synapse-hub fix ./tests --dry-run
npx @teevee98/synapse-hub ui   # or: npx @teevee98/synapse-hub lint ./tests --html
```

</details>

<details>
<summary><b>🛡️ Tech Lead & CI/CD Architect Path (Existing Repo & Pre-Push Guard)</b></summary>

*Goal: Wire 11 DoD Quality Gates into an existing repository and block leaked secrets or flaky tests.*

```bash
npx @teevee98/synapse-hub doctor
npx @teevee98/synapse-hub init --profile standard
npx @teevee98/synapse-hub setup --target .
npx @teevee98/synapse-hub verify .
```

</details>

> 💡 **Verified Installation Channels:**
> - **Node.js / NPX (Recommended):** `npx @teevee98/synapse-hub` or `npm install -g @teevee98/synapse-hub` — ships the full Hub distribution (51 domain skills, 7 workflow skills, `examples/`, templates, and IDE bridges), dispatching 245 allowlisted command names including aliases through `bin/agent-qa.js` to Python 3.10+.
> - **Python CLI & SDK:** `pip install git+https://github.com/TeeVee98/Synapse-Hub.git` (supports `[excel,vision,treesitter,ai-optimizer,all]`, no Node.js required), or get published distributions on [PyPI](https://pypi.org/project/synapse-hub/), [GitHub Releases](https://github.com/TeeVee98/Synapse-Hub/releases/latest) (Standalone Binaries for Windows/macOS/Linux & `.vsix`), and Docker GHCR.
>
> 📦 **Enterprise Reference Suites (`examples/`):** [🎭 Playwright TS](examples/playwright-crm-suite) • [🌲 Cypress](examples/cypress-ecommerce-suite) • [🐍 Pytest API](examples/pytest-api-suite) • [☕ Katalon](examples/katalon-suite) • [🌐 Selenium Java](examples/selenium-suite) • [📱 Mobile Appium](examples/mobile-crm-suite) • [⚡ Perf k6/Locust](examples/perf-backend-suite)

---

## 🛠️ Daily Core CLI Commands

| Command | Purpose |
| :--- | :--- |
| `synapse-hub lint ./tests` | Catch fake-passes, hard sleeps, swallowed exceptions (TS/JS, Python, Groovy) |
| `synapse-hub verify .` | Run the comprehensive 11 Quality Gates DoD suite |
| `synapse-hub analyze` | Generate executive project health report (`PROJECT_HEALTH_REPORT.md`) |
| `synapse-hub distill --file path/to/ci.log` | Summarize CI logs (supply `--exit-code` when runner status is available) |
| `synapse-hub export-excel` | Create a blank 12-column test case workbook (requires `openpyxl`) |
| `synapse-hub mutate ./tests` | Estimate assertion sensitivity (supply `--test-cmd` to execute mutants) |
| `synapse-hub lint-docs` · `synapse-hub skillspector` · `synapse-hub mcp-serve` | Audit docs/links, scan skills & ASVS posture, and launch stdio MCP Server |

With a Markdown table, run `synapse-hub export-excel testcases.md -o cases.xlsx` to export the table's columns (the blank template provides risk probability and impact fields). See platform and IDE scope in the [Client Support Matrix](docs/CLIENT_SUPPORT_MATRIX.md).

> 🤖 **Agentic Verification Workflows (`/solo` & `/super-plan`):** Run the single-agent Red QA → Blue Dev → Purple Auditor loop with live mutation testing (`>= 80%`) via `python3 tools/orchestration/solo_runner.py` and spec-driven DAG planning via `python3 tools/design/super_plan_engine.py`.

---

## 🛡️ The 11 Definition-of-Done (DoD) Quality Gates

Every test code change must pass all 11 Quality Gates before merge (see full rules & error codes in [docs/QUALITY_GATES.en.md](docs/QUALITY_GATES.en.md)):

| Gate | Scope | Pass Criterion |
| :--- | :--- | :--- |
| **Gate 1** | UTF-8 No BOM Encoding | Zero corrupting BOM bytes |
| **Gate 2** | Path Portability | Zero hardcoded machine-specific absolute paths |
| **Gate 3** | Clean POM Flat Architecture | Zero raw XPath/CSS locators inside test scripts |
| **Gate 4** | AI Docs Anti-Drift & Links | Zero hallucinated PageClasses or broken relative links |
| **Gate 5** | Temporary File Blacklist | Zero scratch files or binary dumps committed |
| **Gate 6** | Credential Security Sentinel | Zero plaintext secrets or API keys |
| **Gate 7** | Static Defect & Fake-Pass Sentinel | Zero 0-assert tests, zero fixed sleeps |
| **Gate 8** | Assertion Mutation Sensitivity | Static analysis logs `HEURISTIC_PASS`; live `--test-cmd` requires `>= 80%` kill rate |
| **Gate 9** | Skill Routing & Collision Guard | Trigger similarity `< 0.75` |
| **Gate 10** | Load & Performance Evidence | Hub mode logs `SKIPPED_NO_LOAD_ARTIFACT` when absent; target mode requires measurements |
| **Gate 11** | 15-Tier Token Optimization | Verifies 9 production-active tiers + reports 6 simulation tiers |

<details>
<summary><b>📊 View Assurance Tier Classification Matrix & Pre-flight Integrity Guard</b></summary>

| Assurance Tier | Covered Scope | Required Evidence |
| :--- | :--- | :--- |
| **Deterministic Automated (`DETERMINISTIC`)** | Gates 1–7, Gate 9, manifest version sync (`check_version_sync.py`), CI workflow privilege isolation, and single-source Node/Python CLI allowlist parity. | Exit code `0` from local or CI execution on the target commit. |
| **Heuristic / Live Opt-In (`HEURISTIC_OR_LIVE`)** | Gate 8 (`micro_mutator.py`: static mode logs `HEURISTIC_PASS`; live dynamic mutation requires `--test-cmd`) and the 6/15 `INFO / SIMULATION` tiers of Gate 11. | Counts as live verification only when executed dynamically with `--test-cmd` (kill rate `>= 80%`). |
| **Artifact / Integration-Dependent (`ARTIFACT_DEPENDENT`)** | Gate 10 (`.jtl` / `perf_metrics.json`), Dashboard telemetry (`serve_dashboard.py` marks missing artifacts `UNVERIFIED`), and staging `rc-evidence-lane` (fail-closed secrets). | Fresh artifact bound to commit SHA and timestamp; never inferred from demo defaults. |
| **Scoped Policy Floor vs Live CI (`SCOPED_FLOOR`)** | Global `pyproject.toml` coverage floor (`fail_under = 80`, CI verified at `80.26%`), zero-waiver global `mypy` (`strict = true` across all **359/359** `tools/` modules), and cross-platform SHA-256 `requirements.lock`. | Configuration enforces hard floors; actual numbers come from CI artifacts on the current commit. |

*(Includes a built-in Pre-flight Integrity Guard preserving author provenance for Thế Vị @TeeVee98 & MIT license compliance).*

</details>

---

## 🔄 CI/CD & Pre-commit Integration

```yaml
# GitHub Actions (.github/workflows/verify.yml):
- name: Run Synapse Hub Quality Gates
  uses: TeeVee98/Synapse-Hub@v5.5.1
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
<summary><b>🔍 Report Only New Warnings in Pull Requests (<code>--base-dir</code>)</b></summary>

This mode **reports only new lint findings introduced by a PR**, filtering out pre-existing warnings on the target branch (e.g., `main`):

- **Run locally:** From your PR branch root with a checkout of the target branch at `../base`:
  ```bash
  python tools/core/cli.py lint tests --base-dir ../base/tests
  ```
  *(Add `--format json` to consume the `all_defects` list programmatically).*
- **How CI runs it:** The `New test findings` (`pr-lint`) job checks out both PR `base` and `head` SHAs, runs the base linter against `tests/`, and prints only new findings with file, line, and explanation.
- **Matching & safety rules:** Pre-existing findings shifted by line insertions are matched by content; renamed files are treated as new; a missing `--base-dir` directory fails closed with exit code `2`.

</details>

---

## 🔧 Quick Troubleshooting

- **Python >= 3.10 missing or PATH mismatch with `npx`:** Run `npx @teevee98/synapse-hub doctor` to diagnose Python, Node.js, Git, and browser binaries.
- **Gate 1 (UTF-8 BOM) or Windows console encoding failures:** Run `synapse-hub fix` or configure UTF-8 without BOM (`PYTHONIOENCODING=utf-8`).
- **Gate 4 documentation or path drift errors:** Run `synapse-hub lint-docs` to locate the exact Markdown file and line referencing a missing artifact.

---

## 📚 Documentation & Governance (Diátaxis)

| Diátaxis Quadrant | Documentation | Purpose |
| :--- | :--- | :--- |
| **How-To Guides** | [🚀 CI/CD Playbook](docs/CI_CD_INTEGRATION.en.md) • [🔌 MCP Server Setup](docs/MCP_SETUP.en.md) | Configure GitHub Actions/GitLab CI and wire MCP into Cursor, Claude, and Antigravity |
| **Reference** | [📖 CLI Reference](docs/CLI_REFERENCE.en.md) • [🛡️ 11 DoD Quality Gates](docs/QUALITY_GATES.en.md) • [🧩 Client Support Matrix](docs/CLIENT_SUPPORT_MATRIX.md) | Look up 168 canonical CLI commands, Gate 1–11 rules, and AI IDE integration support |
| **Explanation** | [🏛️ Architecture & Benchmarks](docs/ARCHITECTURE.en.md) • [📜 Release Changelog](CHANGELOG.md) | Understand system internals, Clean POM design, and release history |
| **Governance** | [🤝 Contributing Guide](docs/CONTRIBUTING.en.md) • [🔒 Security Policy](SECURITY.md) • [⚖️ Code of Conduct](.github/CODE_OF_CONDUCT.md) | PR workflow, vulnerability disclosure, and community standards |

---

## 🙏 Credits & Acknowledgments

Synapse Hub is created by **Thế Vị ([@TeeVee98](https://github.com/TeeVee98))** under the [MIT License](LICENSE), standing on the shoulders of the global Agentic AI open-source community.

<details>
<summary><b>📜 View 20+ Open-Source Projects & Authors That Inspired Synapse Hub</b></summary>

- **Thinking Principles & Lean Code:** [Andrej Karpathy](https://github.com/multica-ai/andrej-karpathy-skills) (Think Before Coding, Simplicity First), [Dietrich Gebert / Ponytail](https://github.com/DietrichGebert/ponytail) (7-Rung Reuse Ladder, Lazy Senior Review).
- **Engineering Rigor & Methodologies:** [Jesse Vincent / Superpowers](https://github.com/obra/superpowers) (Iron Laws, TDD, Systematic Debugging, Worktree Isolation), [Ahmad Adi / Planning-with-Files](https://github.com/OthmanAdi/planning-with-files) (Durable 3-File Planning & Completion Gate).
- **Systems & Multi-Agent Swarms:** [Garry Tan / GStack](https://github.com/garrytan/gstack) (Runaway Stopper Sentinel, Pure Headless Invariant), [Seth Hobson / Agents](https://github.com/wshobson/agents) (Agent Personas), [Bloop AI / Vibe-Kanban](https://github.com/BloopAI/vibe-kanban) (Agent Worktree Coordination).
- **Memory, AST & Code Intelligence:** [Graphify](https://github.com/Graphify-Labs/graphify) (Knowledge Graph & Groovy AST), [Colby McHenry / Codegraph](https://github.com/colbymchenry/codegraph) (Local MCP Code Knowledge Graph), [thedotmack / Claude-Mem](https://github.com/thedotmack/claude-mem) (Hierarchical Memory OS).
- **Token Optimization & Environment Management:** [Julius Brussee / Caveman](https://github.com/JuliusBrussee/caveman) (Terse Token Compression), [Jarrod Watts / Claude-HUD](https://github.com/jarrodwatts/claude-hud) (Statusline Telemetry HUD), [Kazuki Yamada / Repomix](https://github.com/yamadashy/repomix) (Repo Packaging & Token Estimation), [farion1231 / CC-Switch](https://github.com/farion1231/cc-switch) (Centralized Multi-Provider & Skill Sync), [musistudio / Claude-Code-Router](https://github.com/musistudio/claude-code-router) (Local Model Router Gateway).
- **Visual Testing & Design Intelligence:** [NextLevelBuilder / UI-UX-Pro-Max](https://github.com/nextlevelbuilder/ui-ux-pro-max-skill) (BM25 Design Intelligence), [Leonxlnx / Taste-Skill](https://github.com/Leonxlnx/taste-skill) (Mechanical Finish Gate), [Hassan El Mghari / Hallmark](https://github.com/Nutlope/hallmark) (Anti-Slop Linting), [Cathryn Lavery / Diagram-Design](https://github.com/cathrynlavery/diagram-design) (Self-contained Diagram Architecture).
- **Platforms & Standards:** [Anthropic](https://github.com/anthropics/skills) (Agent Skills Standard & Webapp Testing), [Microsoft Playwright](https://github.com/microsoft/playwright-mcp) (Playwright MCP Contract), [GitHub](https://github.com/github/github-mcp-server) (GitHub MCP Server), [Firecrawl](https://github.com/firecrawl/firecrawl) (Web Data Extraction API), [NVIDIA SkillSpector](https://github.com/NVIDIA/SkillSpector) (Security Taxonomy).

*Full legal attribution notices, licenses, and citations are maintained in [NOTICE](NOTICE) and [docs/adopted-ecosystem-tools.md](docs/adopted-ecosystem-tools.md).*

</details>
