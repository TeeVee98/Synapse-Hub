<div align="center">

🌐 [Tiếng Việt](README.md) · [English](README.en.md)

# 🧠 Synapse Hub

**Turn requirements into tests you can verify.**

Synapse Hub pairs standardized QA skills for AI assistants with deterministic quality gates you can run in a terminal or CI.<br>
Export manual test cases to Excel, flag tests that never assert anything, and see exactly which quality gates ran.<br>
*All local checks work standalone — even without an AI assistant.*

[![CI](https://github.com/TeeVee98/Synapse-Hub/actions/workflows/ci_quality_gates.yml/badge.svg)](https://github.com/TeeVee98/Synapse-Hub/actions/workflows/ci_quality_gates.yml)
[![npm](https://img.shields.io/npm/v/%40teevee98%2Fsynapse-hub)](https://www.npmjs.com/package/@teevee98/synapse-hub)
[![PyPI](https://img.shields.io/pypi/v/synapse-hub)](https://pypi.org/project/synapse-hub/)
[![Python](https://img.shields.io/badge/python-3.10%2B-blue)](https://www.python.org/)
[![MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)

🔎 **[Quick Lookup](https://teevee98.github.io/Synapse-Hub/#interactive-playground)** · 🚀 [Quick start](#start) · 📦 [Installation](#install) · 🤖 [AI setup](#ai) · 📚 [Documentation](#docs) · 💬 [Feedback](https://github.com/TeeVee98/Synapse-Hub/discussions)

</div>

> 🏷️ **Version:** `v5.8.2` | 🧩 **Scale:** 51 Standardized QA Skills, 15 AI Agent Roles (9 Personas + 6 Specialists), 11 DoD Quality Gates, 173 CLI Commands (250 names including aliases), 166 Catalog Tools, 7 Agent Workflows.

---

## 🚨 A test that passes without checking anything

Save this as `tests/login.spec.ts` in an empty scratch project. It waits five seconds and finishes even if the dashboard never appears:

```ts
import { test } from '@playwright/test';
test('dashboard', async ({ page }) => {
  await page.waitForTimeout(5000);
});
```

From the directory containing `tests/` (with Node.js 18+ and npm), run:

```bash
npx @teevee98/synapse-hub lint ./tests
```

Observed terminal output (exit code `1`):

```text
[Synapse Native-JS Linter] Scanned 1 file(s) | Clean: 0/1 | Critical: 1 | Warnings: 1 | Health: 0.0%
  [CRITICAL] EXCESSIVE_HARD_DELAY (tests/login.spec.ts:3) - Static sleep of 5000ms found ('await page.waitForTimeout(5000);'). Replace with dynamic Smart Wait.
  [WARNING] NO_ASSERTION_IN_TEST (tests/login.spec.ts:2) - Test contains no verification or assertion statements.
```

> [!NOTE]
> **Observed on [v5.8.1](https://github.com/TeeVee98/Synapse-Hub/releases/tag/v5.8.1)** (Windows, Node 24, Python 3.12): both the native JS linter and the Python CLI exited with `1`, reporting `EXCESSIVE_HARD_DELAY` on line 3 and warning `NO_ASSERTION_IN_TEST` on line 2. This is static source analysis — run Playwright to verify live UI behavior. 🛠️ [See the Clean POM fix →](#pom)

<div align="center">

![Illustration of finding and fixing a test](synapse/media/synapse-demo.webp)

*🎬 Simulated pull request and VS Code workflow (not live CI status; always review the Page Object after applying a fix).*<br>
🔗 [Watch the full animation on GitHub](https://github.com/TeeVee98/Synapse-Hub/blob/main/docs/diagrams/synapse-demo.webp)

</div>

---

<a name="start"></a>

## 🚀 Quick start by goal

Pick a path below (sample outputs were recorded on v5.8.1). For every path except Quick Lookup, review [prerequisites](#install) first and check [troubleshooting](#help) if results differ.

| Path | Best when you want to... | Prerequisites |
| :--- | :--- | :--- |
| 🌐 **[A. Explore without installing](#path-a)** | Try the live QA linter interactively with zero setup | Browser only |
| 🤖 **[B. Connect your AI assistant](#path-b)** | Wire QA skills & workflows into Codex, Claude, Cursor, etc. | Node.js 18+ & Git repo |
| 🔍 **[C. Inspect an existing suite](#path-c)** | Scan existing tests for fake passes and static sleeps | Node.js 18+ |
| 📊 **[D. Start a manual QA workbook](#path-d)** | Generate a 12-column manual QA Excel template | Node.js 18+ & Python + `openpyxl` |
| 🎭 **[E. Scaffold a Playwright project](#path-e)** | Bootstrap a Clean POM Playwright project in seconds | Node.js 18+ |
| 🛡️ **[F. Set a team policy and enforce it in CI](#path-f)** | Configure quality gate profiles locally and in CI | Node.js 18+ & Python 3.10+ |
| 🐍 **[G. Use the Python CLI](#path-g)** | Run `agent-qa` directly in Python without Node | Python 3.10+ & Git |

<a name="path-a"></a>

### A. 🌐 Explore without installing

Open [Quick Lookup](https://teevee98.github.io/Synapse-Hub/#interactive-playground), choose **Live QA Linter**, and switch from the buggy Playwright preset to Clean POM to watch the findings change. No installation required; continue with path C for your own repository.

<a name="path-b"></a>

### B. 🤖 Connect your AI assistant

Back up your project first. At its root, preview changes and run the second command once the scope looks right:

```bash
npx @teevee98/synapse-hub setup --target . --dry-run
npx @teevee98/synapse-hub setup --target . --local-only --no-git-hook
```

- ✅ **Verify after setup:** Check `PROJECT_AI_GUIDE.md`, `synapse.config.json`, and `git status --short`.
- ℹ️ **Note:** The preview may mention global memory even in default local mode. Review the [files for your assistant](#ai), then open a fresh session.

<a name="path-c"></a>

### C. 🔍 Inspect an existing suite

From your project root (replace `./tests` with your actual test directory):

```bash
npx @teevee98/synapse-hub doctor
npx @teevee98/synapse-hub lint ./tests
```

- ✅ **Verify:** Check the scanned file count and exclusion rules.
- ⚠️ **Empty scan behavior:** A missing path or zero eligible files exits with `2` and emits `NO_ELIGIBLE_FILES` in JSON (older releases may return `0`). See path F to enforce team policy.

<a name="path-d"></a>

### D. 📊 Start a manual QA workbook

In a writable directory (requires Python with `openpyxl` and a new filename):

```bash
npx @teevee98/synapse-hub export-excel -o cases.xlsx
```

Open `cases.xlsx` and inspect the 12-column structure (starts with zero cases). Use the [manual QA prompt](#flows) to draft test cases from requirements and verify each expected result.

<a name="path-e"></a>

### E. 🎭 Scaffold a Playwright project

Start in a parent directory where `my-tests` does not exist:

```bash
npx @teevee98/synapse-hub new my-tests --template playwright --profile starter
cd my-tests
npx @teevee98/synapse-hub lint ./tests
npx @teevee98/synapse-hub verify .
```

- ✅ **Expected on untouched scaffold:** Creates `pages/`, `tests/`, and `synapse.config.json`; `lint` scans 6 files and `verify` reports `3 PASS, 8 SKIPPED`.
- ➡️ **Next step:** Run `npm install` inside `my-tests`, install Playwright browsers, and run `npm test`.

<a name="path-f"></a>

### F. 🛡️ Set a team policy and enforce it in CI

At the project root, run the first line once if `.synapse.json` does not exist (review any existing file first). Run the second line locally and in CI after checkout and tool installation:

```bash
npx @teevee98/synapse-hub init --profile standard --ci none --yes
npx @teevee98/synapse-hub verify . --config .synapse.json
```

- `--ci none` skips generating sample CI workflows.
- Config resolution order: `--config` → `synapse.config.json` → `.synapse.json`. Pass `--config .synapse.json` explicitly for consistent behavior across versions.
- Inspect the [executed checks](#evidence), retain reports alongside real test runs, and mark the CI job required before merging. See the [CI/CD guide](docs/CI_CD_INTEGRATION.en.md).

<details>
<summary><b>⚙️ Example GitHub Actions step after checkout</b></summary>

Use once the [release tag](https://github.com/TeeVee98/Synapse-Hub/tags) below is published on GitHub (otherwise use the CLI commands above). Commit `.synapse.json` in your repository; this snippet keeps PR comments and SARIF uploads disabled.

```yaml
- uses: TeeVee98/Synapse-Hub@v5.8.2
  with:
    mode: target
    config: .synapse.json
    pr-comment: 'false'
    upload-sarif: 'false'
```

</details>

<a name="path-g"></a>

### G. 🐍 Use the Python CLI

In an active Python 3.10+ virtual environment with Git, run from the project root. Pin a reviewed revision in CI:

```bash
python -m pip install git+https://github.com/TeeVee98/Synapse-Hub.git
agent-qa --version
agent-qa doctor
```

Confirm the version and Python environment, then try `agent-qa lint ./tests`. These Python commands run without Node.

---

<a name="install"></a>

## 📦 Installation and scope

| Channel | Command / Source | Scope & Prerequisites |
| :--- | :--- | :--- |
| ⚡ **npx** | `npx @teevee98/synapse-hub <command>` | Requires Node.js 18+ and npm (may cache the package). Basic JS/TS linting runs directly in Node; full workflows also need Python 3.10+ on `PATH` and Git. |
| 📦 **npm** | `npm install -D @teevee98/synapse-hub`<br>`npm install -g @teevee98/synapse-hub` | `-D` adds the CLI as a project devDependency; `-g` exposes it on your npm `PATH`. Separate from running `setup`. |
| 🐍 **Python** | Path G or [PyPI](https://pypi.org/project/synapse-hub/) | Installs the standalone Python `agent-qa` CLI. For Excel export, install `python -m pip install openpyxl` in the same Python environment. |
| 🧩 **VS Code** | [VS Code Marketplace extension](https://marketplace.visualstudio.com/items?itemName=Teevee98.synapse-hub-vscode) | Adds editor UI controls. Installing the extension does not confirm an active MCP server or CI pipeline. |

---

<a name="ai"></a>

## 🤖 What changes for your AI assistant?

The [support matrix](docs/CLIENT_SUPPORT_MATRIX.md) rates all six hosts **Configuration Only**. Path B deploys project settings; check these files in a fresh session:

| AI Assistant | Project files deployed | Quick verification in a fresh session |
| :--- | :--- | :--- |
| 🔷 **OpenAI Codex** | `AGENTS.md`, `.agents/skills/`, `.codex/config.toml` | Look for `clean-pom-crafter` in the skills list (`core` profile); verify MCP separately. |
| 🟠 **Claude Code** | `CLAUDE.md`, `.claude/commands/` | Inspect `CLAUDE.md` and look for `review` under `.claude/commands/`. |
| ⚡ **Cursor** | `.cursor/rules/synapse-qa.mdc` | Check project rules and ask the assistant where selectors belong. |
| 🌊 **Windsurf** | `.windsurfrules`, `.windsurf/workflows/` | Inspect `.windsurfrules` and look for `debug` under `.windsurf/workflows/`. |
| 🐙 **GitHub Copilot** | `.github/copilot-instructions.md` | Check chat instruction references and state the target task explicitly. |
| 🪐 **Antigravity** | `PROJECT_AI_GUIDE.md` | Supply as context. `setup --global` can register a plugin under `~/.gemini/config/plugins` and initialize shared memory (no `--ide antigravity` flag in this release). |

🔎 **5-step verification chain:** `Files exist` → `Host lists the skill` → `Workflow is selectable` → `Transcript shows commands ran` → `You verify output against requirements`. Automatic triggering depends on the host and model; if a shortcut is missing, ask in plain language and reference the guide file.

> [!IMPORTANT]
> **🔌 MCP status:** The current npm package handles `tools/list` and `synapse_lint` over stdio (available tools depend on installed modules). The npm [v5.8.1](https://github.com/TeeVee98/Synapse-Hub/releases/tag/v5.8.1) package lacked `tools.api.api_fuzzer` — if you encounter that error, run `agent-qa mcp-serve` from Python using the [MCP guide](docs/MCP_SETUP.en.md).

---

<a name="flows"></a>

## 💬 Eight requests to try

Copy and adapt these prompts to your repository (use the workflow name as a slash shortcut where your host supports it):

**📋 1. Manual QA test design & requirement traceability**

```text
/manual Read the password reset story in story.md. Cover expired and reused links. Flag open questions.
```

↳ *Verify:* Trace requirement IDs, lint the generated cases, export to Excel, and inspect row counts and traceability.

**🎭 2. Clean POM Playwright test authoring**

```text
Use clean-pom-crafter to test the dashboard in Playwright. Keep selectors in the Page Object.
```

↳ *Verify:* Run `lint`, Gate 3, and Playwright; compare against the [two sample files](#pom) and request the run log.

<details>
<summary><b>🧭 6 workflows from planning to release readiness (/super-plan → /ship)</b></summary>

| Workflow | Example prompt | Verification & expected deliverable |
| :--- | :--- | :--- |
| 🗺️ `/super-plan` | `/super-plan Plan a date filter. Include empty and reversed ranges.` | Check dependencies and verification commands with `lint-plan`; expect a plan with acceptance criteria. |
| 🎯 `/solo` | `/solo Implement the filter plan in order. Capture a failing test before the fix.` | Compare the same tests before and after; request the patch and evidence per milestone. |
| 🐞 `/debug` | `/debug Reproduce the auth.spec.ts timeout from ci.log without increasing the timeout.` | Narrow logs with `distill`, rerun the test, and request root cause with reproduction steps. |
| 🔎 `/review` | `/review Find tests that still pass when login fails. Identify the file and line.` | Compare `lint` findings against a controlled failed login in a test fixture; expect evidence-backed findings. |
| 🤝 `/teamwork` | `/teamwork Split API and UI coverage into independent tasks. Stop if their file sets overlap.` | Use only with explicit approval and parallel-worker support; verify disjoint write sets and combined test results. |
| 🚢 `/ship` | `/ship Check release readiness. List failed and skipped gates and missing evidence. Do not publish.` | Compare the `verify` report against team policy; a human makes the final release decision. |

</details>

---

<a name="pom"></a>

## 🛠️ Fix the test and check the result

In the scratch project above, add `pages/DashboardPage.ts` and replace `tests/login.spec.ts` (loads in-memory HTML so it runs standalone; in a real app, navigate to the dashboard instead):

**📄 `pages/DashboardPage.ts`**

```ts
import { expect, type Page } from '@playwright/test';

export class DashboardPage {
  constructor(private readonly page: Page) {}

  async open() {
    await this.page.setContent('<h1>Dashboard</h1>');
  }

  async expectReady() {
    await expect(this.page.getByRole('heading', { name: 'Dashboard' })).toBeVisible();
  }
}
```

**🧪 `tests/login.spec.ts`**

```ts
import { test } from '@playwright/test';
import { DashboardPage } from '../pages/DashboardPage';

test('dashboard is ready', async ({ page }) => {
  const dashboard = new DashboardPage(page);
  await dashboard.open();
  await dashboard.expectReady();
});
```

Run `npx @teevee98/synapse-hub lint .` to scan both files, then run the two commands in path F. With `@playwright/test` and its browser installed, run `npx playwright test tests/login.spec.ts`.

> [!TIP]
> **💡 Why run both `lint` and `verify`?** Placing `page.locator('#dashboard')` directly inside the test still lets `lint` exit `0`, but **Gate 3** rejects the raw selector and `verify` exits `1`. With the separated files above, `lint`, Gate 3, and the Chrome Playwright test all pass (for the sample HTML).

---

<a name="evidence"></a>

## 📊 How to read the evidence

`lint` analyzes code quality, while `verify` evaluates project policy across up to **11 quality gates**.

> [!WARNING]
> **`SKIPPED` is not `PASS`.** Always distinguish enabled gates, executed gates, and individual verdicts. When a standard run finishes with skipped or heuristic checks, output is labeled `PARTIAL_VERIFICATION` and only direct passes count toward `summary.passed`.

Results for the two sample files above when repeating path F in a fresh directory for each `--profile`:

| Profile | Sample result | Gates executed | Operational notes |
| :--- | :--- | :--- | :--- |
| 🟢 `starter` | `3 PASS, 8 SKIPPED` | Gates 1, 6, 7 | Clean POM check is outside scope. |
| 🔵 `standard` | `6 PASS, 5 SKIPPED` | Gates 1, 2, 3, 5, 6, 7 | Adds path portability, Clean POM, and temp-file hygiene. |
| 🟣 `enterprise` | Exit code `1` (on minimal sample) | All 11 gates enabled | Gate 8 finds no mutable expressions in `tests/` and Gate 10 lacks performance data; inspect per-line output because Hub-only checks are skipped in client projects. |

- ⚠️ **If `lint` passes but `verify` fails:** In an empty, unconfigured directory, `verify .` selects `target` mode and fails Gate 10. If your policy requires performance telemetry, run an approved load test, place real output (such as `reports/perf/k6_summary.json`) in the repo, and compare latency and error rates against thresholds.
- 🧪 **Static Gate 8 & benchmark boundaries:** In static mode, Gate 8 estimates assertion sensitivity; live mutation testing requires rerunning tests against mutated code. The [synthetic evaluation](benchmarks/qa_eval/README.md) does not measure general AI reasoning or false-positive rates in your repository.

### 🔗 How the pieces fit

```mermaid
flowchart LR
  subgraph AI["🤖 AI Assistant Layer"]
    A["📝 User intent"] --> B["🤖 AI assistant"]
    B --> C["🧩 QA skills & rules"]
    C --> D["⚙️ Workflow execution"]
  end

  subgraph Verify["🛡️ Deterministic CLI & CI Layer"]
    D --> E["🧪 CLI checks & test runs"]
    F["👤 Human / CI"] --> E
    E --> G["📊 Evidence & feedback"]
  end

  G --> H["✅ Human review"]
```

A prompt states the goal → skills supply reusable methods → a workflow orders actions → CLI checks apply rules to files and emit evidence. On failure, inspect the evidence, fix the issue, and rerun; a human tester still owns the business outcome.

---

<a name="help"></a>

## ❓ FAQ and recovery

<details>
<summary><b>💰 Cost, API keys, data and offline use</b></summary>

- The CLI is open source under the MIT License; local checks require no API key or AI subscription.
- Once installed with its dependencies, `lint` works offline (`npx` may contact a package registry when uncached).
- AI hosts and CI providers may charge fees and transmit data under their own settings — review those settings and redact secrets before sharing logs.

</details>

<details>
<summary><b>🎯 Lint only, selected skills or one project</b></summary>

- Path C works standalone without AI integration.
- In path B, add `--ide codex --profile core` to narrow the target host and skill set (this skill profile is separate from `init`'s quality gate `--profile`).
- `setup` can update existing files, record state, and generate reports; without `--no-git-hook` in a Git repo, inspect `pre-push` and `post-merge`. Installing the CLI does not automatically start AI workflows.

</details>

<details>
<summary><b>🔄 Update or remove safely</b></summary>

Update through your original channel (for example `npm update @teevee98/synapse-hub`), check the version, and rerun the path B preview. Before uninstalling, back up untracked files and Git hooks too:

```bash
npx @teevee98/synapse-hub setup --target . --uninstall --dry-run
```

- Remove `--dry-run` only after reviewing the target list (removal may include `synapse.config.json` and state files).
- Restore custom settings from backup and inspect `git status`.
- Manage global plugins, the VS Code extension, and CLI packages separately (`npm uninstall @teevee98/synapse-hub` / `-g`, or `python -m pip uninstall synapse-hub`).

</details>

---

<a name="docs"></a>

## 📚 Documentation and contributing

| Category | Guides & Links |
| :--- | :--- |
| 🚀 **Quickstarts & Examples** | [QC quickstart](docs/QC_QUICKSTART.en.md) · [Playwright example](examples/playwright-crm-suite/) · [Pytest example](examples/pytest-api-suite/) |
| 📘 **Technical Reference** | [CLI reference](docs/CLI_REFERENCE.en.md) · [Quality gates](docs/QUALITY_GATES.en.md) · [Architecture](docs/ARCHITECTURE.en.md) · [Docs site](https://teevee98.github.io/Synapse-Hub/) |
| 🤝 **Community & Governance** | [Contribute](docs/CONTRIBUTING.en.md) · [File an issue](https://github.com/TeeVee98/Synapse-Hub/issues/new/choose) · [Security](SECURITY.md) · [Code of conduct](.github/CODE_OF_CONDUCT.md) · [Changelog](CHANGELOG.md) |

<details>
<summary><b>🪵 Log distillation for bug reports</b></summary>

Include the version, command, exit code, and a minimal reproducer when filing an issue. For long CI logs, distill them first and redact sensitive data before sharing:

```bash
npx @teevee98/synapse-hub distill --file path/to/ci.log
```

</details>

---

## 🏆 Credits and license

Synapse Hub is built by **Thế Vị ([@TeeVee98](https://github.com/TeeVee98))** under the [MIT License](LICENSE), drawing ideas from open-source work across the AI engineering ecosystem.

<details>
<summary><b>🙏 Referenced open-source projects and authors (Credits)</b></summary>

- **Engineering principles & lean code:** [Andrej Karpathy](https://github.com/multica-ai/andrej-karpathy-skills) (Think Before Coding, Simplicity First), [Dietrich Gebert / Ponytail](https://github.com/DietrichGebert/ponytail) (7-Rung Reuse Ladder, Lazy Senior Review).
- **Testing discipline & workflows:** [Jesse Vincent / Superpowers](https://github.com/obra/superpowers) (Iron Laws, TDD, Systematic Debugging, Worktree Isolation), [Ahmad Adi / Planning-with-Files](https://github.com/OthmanAdi/planning-with-files) (Durable 3-File Planning & Completion Gate).
- **Multi-agent orchestration:** [Garry Tan / GStack](https://github.com/garrytan/gstack) (Runaway Stopper Sentinel, Pure Headless Invariant), [Seth Hobson / Agents](https://github.com/wshobson/agents) (Agent Personas), [Bloop AI / Vibe-Kanban](https://github.com/BloopAI/vibe-kanban) (Agent Worktree Coordination).
- **Memory, AST & code analysis:** [Graphify](https://github.com/Graphify-Labs/graphify) (Knowledge Graph & Groovy AST), [Colby McHenry / Codegraph](https://github.com/colbymchenry/codegraph) (Local MCP Code Knowledge Graph), [thedotmack / Claude-Mem](https://github.com/thedotmack/claude-mem) (Hierarchical Memory OS).
- **Token optimization & environment tooling:** [Julius Brussee / Caveman](https://github.com/JuliusBrussee/caveman) (Terse Token Compression), [Jarrod Watts / Claude-HUD](https://github.com/jarrodwatts/claude-hud) (Statusline Telemetry HUD), [Kazuki Yamada / Repomix](https://github.com/yamadashy/repomix) (Repo Packaging & Token Estimation), [farion1231 / CC-Switch](https://github.com/farion1231/cc-switch) (Centralized Multi-Provider & Skill Sync), [musistudio / Claude-Code-Router](https://github.com/musistudio/claude-code-router) (Local Model Router Gateway).
- **Visual testing & design checks:** [NextLevelBuilder / UI-UX-Pro-Max](https://github.com/nextlevelbuilder/ui-ux-pro-max-skill) (BM25 Design Intelligence), [Leonxlnx / Taste-Skill](https://github.com/Leonxlnx/taste-skill) (Mechanical Finish Gate), [Hassan El Mghari / Hallmark](https://github.com/Nutlope/hallmark) (Anti-Slop Linting), [Cathryn Lavery / Diagram-Design](https://github.com/cathrynlavery/diagram-design) (Self-contained Diagram Architecture).
- **Platforms & standards:** [Anthropic](https://github.com/anthropics/skills) (Agent Skills Standard & Webapp Testing), [Microsoft Playwright](https://github.com/microsoft/playwright-mcp) (Playwright MCP Contract), [GitHub](https://github.com/github/github-mcp-server) (GitHub MCP Server), [Firecrawl](https://github.com/firecrawl/firecrawl) (Web Data Extraction API), [NVIDIA SkillSpector](https://github.com/NVIDIA/SkillSpector) (Security Taxonomy).

*Full attribution notices and licenses are maintained in [NOTICE](NOTICE) and [docs/adopted-ecosystem-tools.md](docs/adopted-ecosystem-tools.md).*

</details>
