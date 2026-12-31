<div align="center">

🌐 [Tiếng Việt](README.md) · [English](README.en.md)

<p align="center"><img src="assets/logo.svg" width="60" height="60" alt="Synapse Hub" /></p>

# Synapse Hub

**Turn requirements into evidence-backed tests.**

Standardized QA skills for AI coding assistants, paired with 11 deterministic quality gates in your terminal and CI.<br>
Catch fake-pass tests, enforce Clean POM, and export Manual QA workbooks to Excel.<br>
*All local checks run standalone, with no AI subscription or API key required.*

[![CI](https://github.com/TeeVee98/Synapse-Hub/actions/workflows/ci_quality_gates.yml/badge.svg)](https://github.com/TeeVee98/Synapse-Hub/actions/workflows/ci_quality_gates.yml)
[![npm](https://img.shields.io/npm/v/%40teevee98%2Fsynapse-hub?style=flat-square&labelColor=0F172E&color=006C6A)](https://www.npmjs.com/package/@teevee98/synapse-hub)
[![PyPI](https://img.shields.io/pypi/v/synapse-hub?style=flat-square&labelColor=0F172E&color=006C6A)](https://pypi.org/project/synapse-hub/)
[![Python](https://img.shields.io/badge/python-3.10%2B-2058BD?style=flat-square&labelColor=0F172E)](https://www.python.org/)
[![MIT](https://img.shields.io/badge/license-MIT-00633A?style=flat-square&labelColor=0F172E)](LICENSE)

🔎 **[Quick Lookup](https://teevee98.github.io/Synapse-Hub/#interactive-playground)** · 📖 **[QA Wiki](https://github.com/TeeVee98/Synapse-Hub/wiki/Home-EN)** · ⚡ [60-Second Demo](#demo) · 🚀 [Quick Start](#start) · 🤖 [AI Setup](#ai) · 📊 [Quality Gates](#evidence) · 📚 [Docs](#docs)

</div>

<br>

| 52 QA Skills | 15 Agent Roles | 11 Quality Gates | 9 End-to-End Workflows |
| :--- | :--- | :--- | :--- |
| Web, API, Mobile, Perf, Security & Manual RBT | 9 Personas + 6 Specialists for cross-review | Fake-pass, Clean POM, secrets, perf & mutation | `/manual`, `/super-plan`, `/solo`, `/debug`, `/review`, `/teamwork`, `/ship`, `/cu-live`, `/release-qa` |

<div align="center">

![Animated walkthrough of finding and fixing a test](https://raw.githubusercontent.com/TeeVee98/Synapse-Hub/main/docs/diagrams/synapse-demo.webp)

*Animated workflow from pull request to VS Code ([open full size on GitHub](https://github.com/TeeVee98/Synapse-Hub/blob/main/docs/diagrams/synapse-demo.webp))*

</div>

---

<a name="demo"></a>

[Offline npm guide](CLIENT_GUIDE.md) · Run `synapse-hub capabilities` to inspect installed modules or `synapse-hub new --interactive` to select a project template.

## See It in 60 Seconds: Catch a Fake-Pass Test & Fix It with Clean POM

### Step 1: A fake-pass test that checks nothing

Save this as `tests/login.spec.ts` in an empty scratch folder. It sleeps for 5 seconds and passes even if the dashboard never loads:

```ts
import { test } from '@playwright/test';
test('dashboard', async ({ page }) => {
  await page.waitForTimeout(5000);
});
```

### Step 2: Catch it with one CLI command

From the folder containing `tests/` (Node.js 18+ required), run:

```bash
npx @teevee98/synapse-hub lint ./tests
```

Observed terminal output (exit code `1`):

```text
[Synapse Native-JS Linter] Scanned 1 file(s) | Clean: 0/1 | Critical: 1 | Warnings: 1 | Health: 0.0%
  [CRITICAL] EXCESSIVE_HARD_DELAY (tests/login.spec.ts:3) - Static sleep of 5000ms found ('await page.waitForTimeout(5000);'). Replace with dynamic Smart Wait.
  [WARNING] NO_ASSERTION_IN_TEST (tests/login.spec.ts:2) - Test contains no verification or assertion statements.
```

<a name="pom"></a>

### Step 3: Refactor to Clean POM and verify with both `lint` and `verify`

Move locators and assertions into `pages/DashboardPage.ts` and keep `tests/login.spec.ts` declarative (uses in-memory HTML so it runs standalone; in a real app, replace `setContent` with page navigation):

**`pages/DashboardPage.ts`**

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

**`tests/login.spec.ts`**

```ts
import { test } from '@playwright/test';
import { DashboardPage } from '../pages/DashboardPage';

test('dashboard is ready', async ({ page }) => {
  const dashboard = new DashboardPage(page);
  await dashboard.open();
  await dashboard.expectReady();
});
```

Re-run the quality gates (and run `npx playwright test tests/login.spec.ts` once Playwright is installed to verify real browser behavior):

```bash
npx @teevee98/synapse-hub lint .
npx @teevee98/synapse-hub init --profile standard --ci none --yes
npx @teevee98/synapse-hub verify . --config .synapse.json
```

> [!TIP]
> **Why run both `lint` and `verify`?** Putting `page.locator('#dashboard')` directly inside the test still lets `lint` exit `0`, but **Gate 3** in `verify` catches the Clean POM violation and exits `1`. With the separated files above, both `lint` and `verify` (`6 PASS, 5 SKIPPED`) pass.

---

<a name="start"></a>

## Quick Start (3 Core Tracks)

Pick the track that fits what you need. Review [installation prerequisites](#install) first, and check [FAQ & uninstall](#help) if you hit any issues.

| Track | Best when you want to... | Key commands |
| :--- | :--- | :--- |
| **[1. Test Automation & CI](#track-1)** | Audit an existing suite, scaffold Playwright, or enforce CI gates | `lint`, `new`, `init`, `verify` |
| **[2. Connect Your AI Assistant](#track-2)** | Wire 52 QA skills & 8 workflows into Codex, Claude, Cursor, Windsurf... | `setup --target .` |
| **[3. Manual QA/QC & Quick Lookup](#track-3)** | Export a 12-column Excel workbook or browse skills / test linter online | `export-excel` · [Quick Lookup](https://teevee98.github.io/Synapse-Hub/#interactive-playground) |

<details>
<summary><b>Look up commands directly in your terminal (<code>help</code>)</b></summary>

Run `synapse-hub help --start --lang en` (or `node bin/agent-qa.js help --start --lang en` from the Hub checkout) to view these guides in your terminal:

| Goal | Command |
| :--- | :--- |
| Search for a task | `synapse-hub help --search "export excel" --lang en` |
| See examples and runtime requirements | `synapse-hub help lab heal --lang en` |
| Resolve an alias to its canonical name | `synapse-hub help jira --lang en` |
| Read the result from a script | `synapse-hub help verify --json` |

</details>

<a name="track-1"></a>

### 1. Test Automation & CI

**Inspect an existing test suite** (replace `./tests` with your test directory):

```bash
npx @teevee98/synapse-hub doctor
npx @teevee98/synapse-hub lint ./tests
```

A missing path or zero eligible files exits with `2` and emits `NO_ELIGIBLE_FILES` in JSON so empty scans never silently pass.

**Or scaffold a Clean POM Playwright project:**

```bash
npx @teevee98/synapse-hub new my-tests --template playwright --profile starter
cd my-tests
npx @teevee98/synapse-hub lint ./tests
npx @teevee98/synapse-hub verify .
```

This creates `pages/`, `tests/`, and `synapse.config.json`. On the untouched starter scaffold, `lint` scans 6 files and `verify` reports `3 PASS, 8 SKIPPED`. Next run `npm install`, install Playwright browsers, and run `npm test`.

**Enforce team policy in CI:** run the `init` + `verify . --config .synapse.json` commands from Step 3 (see the [CI/CD guide](docs/guides/CI_CD_INTEGRATION.en.md)).

<details>
<summary><b>Example GitHub Actions step (after checkout)</b></summary>

Commit `.synapse.json` to your repository and add this step to your workflow:

```yaml
- uses: TeeVee98/Synapse-Hub@v10.6.0
  with:
    mode: target
    config: .synapse.json
    pr-comment: 'false'
    upload-sarif: 'false'
```

</details>

<a name="track-2"></a>

### 2. Connect Your AI Assistant

At the root of your Git repository, preview the planned files first, then apply locally:

```bash
npx @teevee98/synapse-hub setup --target . --dry-run
npx @teevee98/synapse-hub setup --target . --local-only --no-git-hook
```

Inspect `PROJECT_AI_GUIDE.md`, `synapse.config.json`, and `git status --short`, check the [6-host AI table](#ai), and start a fresh chat session.

<a name="track-3"></a>

### 3. Manual QA/QC & Quick Lookup

**Generate a 12-column Excel workbook** for manual testing (requires Python with `openpyxl`):

```bash
npx @teevee98/synapse-hub export-excel -o cases.xlsx
```

This creates a ready-to-use 12-column workbook (starting at 0 cases) designed to pair with the [`/manual` prompt](#flows) for generating traceable test cases from requirements.

**Prefer zero installation?** Open [Quick Lookup](https://teevee98.github.io/Synapse-Hub/#interactive-playground) in your browser to browse skills, find the right CLI commands, and try the Live QA Linter (comparing buggy Playwright code against Clean POM).

---

<a name="install"></a>

## Installation

| Channel | Command / Source | Requirements & Notes |
| :--- | :--- | :--- |
| **npx** | `npx @teevee98/synapse-hub <command>` | Node.js 18+ and npm. Basic JS/TS linting runs directly in Node; full workflows also need Python 3.10+ on `PATH` and Git. |
| **npm** | `npm install -D @teevee98/synapse-hub`<br>`npm install -g @teevee98/synapse-hub` | Install locally as a devDependency (`-D`) or globally (`-g`). Separate from `setup` for AI IDEs. |
| **Python CLI** | `python -m pip install git+https://github.com/TeeVee98/Synapse-Hub.git` | Runs standalone without Node (`agent-qa --version`, `agent-qa doctor`, `agent-qa lint ./tests`). See [PyPI](https://pypi.org/project/synapse-hub/); install `openpyxl` for Excel export. |
| **VS Code** | [VS Code Marketplace extension](https://marketplace.visualstudio.com/items?itemName=Teevee98.synapse-hub-vscode) | Editor UI controls for running lint checks and viewing gate results. |

---

<a name="ai"></a>

## AI Assistant Integration & Workflows

Per the [support matrix](docs/CLIENT_SUPPORT_MATRIX.md), all six hosts are integrated at the **Configuration Only** level (deploying rules, skills, and workflow commands directly into your project):

| AI Assistant | Project files deployed | Quick check in a fresh session |
| :--- | :--- | :--- |
| **OpenAI Codex** | `AGENTS.md`, `.agents/skills/`, `.codex/config.toml` | Look for `clean-pom-crafter` in the skills list (`core` profile); verify MCP separately. |
| **Claude Code** | `CLAUDE.md`, `.claude/commands/` | Inspect `CLAUDE.md` and look for `review` under `.claude/commands/`. |
| **Cursor** | `.cursor/rules/synapse-qa.mdc` | Check project rules and ask the assistant where selectors belong. |
| **Windsurf** | `.windsurfrules`, `.windsurf/workflows/` | Inspect `.windsurfrules` and look for `debug` under `.windsurf/workflows/`. |
| **GitHub Copilot** | `.github/copilot-instructions.md` | Check chat instruction sources and state the target task explicitly. |
| **Antigravity** | `PROJECT_AI_GUIDE.md` | Load as project context (`setup --global` also supports registering a plugin under `~/.gemini/config/plugins`). |

> [!NOTE]
> **MCP Server (stdio):** Serves `tools/list` and direct tool calls such as `synapse_lint` via the npm package or Python's `agent-qa mcp-serve`. See the [MCP guide](docs/guides/MCP_SETUP.en.md) for full client setup.

<a name="flows"></a>

### 8 Prompts to Try

Copy and adapt these prompts to your repository (use the workflow name as a slash shortcut where supported):

**1. Manual QA test design & requirement traceability**

```text
/manual Read the password reset story in story.md. Cover expired and reused links. Flag open questions.
```

*Verify:* Trace requirement IDs, lint the generated cases, export to Excel, and inspect row counts and traceability.

**2. Clean POM Playwright test authoring**

```text
Use clean-pom-crafter to test the dashboard in Playwright. Keep selectors in the Page Object.
```

*Verify:* Run `lint`, Gate 3, and Playwright. Compare against the [two sample files](#pom) and check the run log.

<details>
<summary><b>6 lifecycle workflows from planning to release readiness (/super-plan → /ship)</b></summary>

| Workflow | Example prompt | Deliverable & Verification |
| :--- | :--- | :--- |
| `/super-plan` | `/super-plan Plan a date filter. Include empty and reversed ranges.` | Spec plan with acceptance criteria; validate dependencies and verify commands via `lint-plan`. |
| `/solo` | `/solo Implement the filter plan in order. Capture a failing test before the fix.` | Patch with Red → Green evidence on the same tests for every milestone. |
| `/debug` | `/debug Reproduce the auth.spec.ts timeout from ci.log without increasing the timeout.` | Distill logs with `distill`, isolate root cause, and rerun tests to confirm. |
| `/review` | `/review Find tests that still pass when login fails. Identify the file and line.` | Evidence-backed file/line findings cross-checked against a controlled failed login. |
| `/teamwork` | `/teamwork Split API and UI coverage into independent tasks. Stop if their file sets overlap.` | Use only with explicit approval and parallel-worker support; verify disjoint write sets. |
| `/ship` | `/ship Check release readiness. List failed and skipped gates and missing evidence. Do not publish.` | `verify` report mapped against team policy so a human makes the final release call. |

</details>

---

<a name="evidence"></a>

## Reading Evidence & the 11 Quality Gates

`lint` analyzes test source quality. `verify` evaluates project policy across up to **11 quality gates**.

> [!IMPORTANT]
> **`SKIPPED` is not `PASS`.** When a standard run finishes with skipped or heuristic checks, output is explicitly labeled `PARTIAL_VERIFICATION` and only direct passes count toward `summary.passed`.

Observed `verify` outcomes on the two Clean POM sample files above across each `--profile`:

| Profile | Sample result | Gates executed | Best fit |
| :--- | :--- | :--- | :--- |
| `starter` | `3 PASS, 8 SKIPPED` | Gates 1, 6, 7 | Getting started quickly (Clean POM check off). |
| `standard` | `6 PASS, 5 SKIPPED` | Gates 1, 2, 3, 5, 6, 7 | Automation teams enforcing Clean POM, path portability, and hygiene. |
| `enterprise` | All 11 gates enabled | Gates 1 → 11 | Full policy enforcement (requires mutable expressions for Gate 8 and real load data like `reports/perf/k6_summary.json` for Gate 10). |

In static mode, Gate 8 estimates assertion sensitivity. Live mutation testing requires rerunning your suite against mutated code. See evaluation scope and boundaries in [benchmarks/qa_eval/README.md](benchmarks/qa_eval/README.md).

### How the Pieces Fit

```mermaid
flowchart LR
  subgraph AI["AI Assistant Layer"]
    A[User intent] --> B[AI assistant]
    B --> C[QA skills & rules]
    C --> D[Workflow execution]
  end

  subgraph Verify["Deterministic CLI & CI Layer"]
    D --> E[CLI checks & test runs]
    F[Human / CI] --> E
    E --> G[Evidence & feedback]
  end

  G --> H[Human review]
```

The AI assistant reads your request and applies QA skills and workflows to write or update tests, then the CLI checks the files and reports evidence. On failure, you inspect the output, fix the root cause, and rerun. Humans keep the final release call.

### Compare AI-assisted QA across Hub versions

Run `python -m tools.report.ai_upgrade baseline.json candidate.json` from the Hub root to compare detections, missed defects, and false alarms on the same test cases. Add `--memory-db .synapse/runtime/qa.db` to retain missed defects for future runs. The [upgrade comparison guide](docs/guides/ai-upgrade.md) includes sample data, instructions for comparing token estimates with provider records, and the criteria for `--gate`.

### Learn from repair outcomes

After testing a fix, you can record the outcome so Hub suggests it again if a similar failure recurs in the same project and module:

```bash
synapse-hub lab heal feedback --error "ReceiptGridError after 3s" --module Grid --patch "readTotal()" --outcome pass --run-id ci-184
synapse-hub lab heal query --error "ReceiptGridError after 1s" --module Grid --json
```

If a later run fails, report `--outcome fail` with a new run ID so Hub stops suggesting that fix ([ranking, retention, and opt-out settings](docs/adr/ADR-0079-repair-learning.md)).

---

<a name="help"></a>

## FAQ & Uninstall

<details>
<summary><b>Cost, API keys, and offline use</b></summary>

- The CLI is open source under MIT. Local checks require no API key or AI subscription.
- Once dependencies are installed, `lint` works offline. AI hosts and CI providers follow their own billing and data policies. Always redact secrets before sharing logs.

</details>

<details>
<summary><b>Scoping to one IDE, skill subset, or standalone CLI</b></summary>

- `lint` and `verify` work standalone without AI integration.
- With `setup`, pass `--ide codex --profile core` to narrow the target IDE and skill profile (separate from `init`'s quality gate `--profile`).
- If you omit `--no-git-hook` inside a Git repo, inspect the installed `pre-push` and `post-merge` hooks.

</details>

<details>
<summary><b>Updating or uninstalling safely</b></summary>

Update through your installation channel (e.g. `npm update @teevee98/synapse-hub`), then rerun `setup --target . --dry-run`. Before removing, back up custom config and preview first:

```bash
npx @teevee98/synapse-hub setup --target . --uninstall --dry-run
```

Remove `--dry-run` only after reviewing the target list (may include `synapse.config.json` and state files), then uninstall the CLI separately via `npm uninstall @teevee98/synapse-hub` (or `python -m pip uninstall synapse-hub`).

</details>

---

<a name="docs"></a>

## Documentation & Contributing

| Category | Links |
| :--- | :--- |
| **Quickstarts & Examples** | [QA Wiki](https://github.com/TeeVee98/Synapse-Hub/wiki/Home-EN) · [QC quickstart](docs/guides/QC_QUICKSTART.en.md) · [Playwright example](examples/playwright-crm-suite/) · [Pytest example](examples/pytest-api-suite/) |
| **Technical Reference** | [CLI reference](docs/CLI_REFERENCE.en.md) · [Quality gates](docs/reference/QUALITY_GATES.en.md) · [Architecture](docs/ARCHITECTURE.en.md) · [Docs site](https://teevee98.github.io/Synapse-Hub/) |
| **Community & Governance** | [Contribute](docs/CONTRIBUTING.en.md) · [File an issue](https://github.com/TeeVee98/Synapse-Hub/issues/new/choose) · [Discussions](https://github.com/TeeVee98/Synapse-Hub/discussions) · [Security](SECURITY.md) · [Code of conduct](.github/CODE_OF_CONDUCT.md) · [Changelog](CHANGELOG.md) |

<details>
<summary><b>Release inventory & log distillation for bug reports</b></summary>

> **Version:** `v10.6.0` | **Scale:** 52 Standardized QA Skills, 15 AI Agent Roles (9 Personas + 6 Specialists), 11 DoD Quality Gates, 184 CLI Commands (261 names including aliases), 166 Catalog Tools, 9 Agent Workflows.

Include the version, command, exit code, and a minimal reproducer when filing an issue. For long CI logs, distill them first and redact sensitive data:

```bash
npx @teevee98/synapse-hub distill --file path/to/ci.log
```

</details>

<details>
<summary><b>Context Compression, TOML Filters & Polyglot Safety CLIs (ADR-0094)</b></summary>

- **Offline missed-compression discovery & CLI correction-pair learning:**
  ```bash
  npx @teevee98/synapse-hub discover --discover --files events.jsonl --json
  npx @teevee98/synapse-hub heal mine-corrections --events events.jsonl --persist --json
  ```
- **Opt-in read-only Meta-Tool MCP & strict release checksum bijection:**
  ```bash
  npx @teevee98/synapse-hub meta-mcp --read-only-default   # or SYNAPSE_MCP_READ_ONLY=1 / synapse.config.json::context_runtime
  npx @teevee98/synapse-hub package-release --output-dir dist --verify-checksums dist/SHA256SUMS
  ```
- **TOML filters & automated gates:** 8 built-in QA filters (`pre-commit`, `pytest-summary`, `playwright-noise`, `vitest-noise`, `git-compact`, `npm-noise`, `gradle-katalon`, `docker-build`) plus `.synapse/filters/*.toml` drop-ins; `call_graph_indexer.py` checks untested symbols and delete safety for Python, TypeScript/JavaScript, and Groovy; **Gate 11** runs the frozen `nDCG@5 >= 0.95` retrieval replay gate automatically.

</details>

---

## Credits & License

Synapse Hub is built by **Thế Vị ([@TeeVee98](https://github.com/TeeVee98))** under the [MIT License](LICENSE), drawing ideas from open-source work across the AI engineering ecosystem.

<details>
<summary><b>Referenced open-source projects and authors (Credits)</b></summary>

- **Engineering principles & lean code:** [Andrej Karpathy](https://github.com/multica-ai/andrej-karpathy-skills) (Think Before Coding, Simplicity First), [Dietrich Gebert / Ponytail](https://github.com/DietrichGebert/ponytail) (7-Rung Reuse Ladder, Lazy Senior Review).
- **Testing discipline & workflows:** [Jesse Vincent / Superpowers](https://github.com/obra/superpowers) (Iron Laws, TDD, Systematic Debugging, Worktree Isolation), [Ahmad Adi / Planning-with-Files](https://github.com/OthmanAdi/planning-with-files) (Durable 3-File Planning & Completion Gate).
- **Multi-agent orchestration:** [Garry Tan / GStack](https://github.com/garrytan/gstack) (Runaway Stopper Guard, Pure Headless Invariant), [Seth Hobson / Agents](https://github.com/wshobson/agents) (Agent Personas), [Bloop AI / Vibe-Kanban](https://github.com/BloopAI/vibe-kanban) (Agent Worktree Coordination).
- **Memory, AST & code analysis:** [Graphify](https://github.com/Graphify-Labs/graphify) (Knowledge Graph & Groovy AST), [Colby McHenry / Codegraph](https://github.com/colbymchenry/codegraph) (Local MCP Code Knowledge Graph), [thedotmack / Claude-Mem](https://github.com/thedotmack/claude-mem) (Hierarchical Memory OS).
- **Token optimization & environment tooling:** [Julius Brussee / Caveman](https://github.com/JuliusBrussee/caveman) (Terse Token Compression), [Jarrod Watts / Claude-HUD](https://github.com/jarrodwatts/claude-hud) (Statusline Telemetry HUD), [Kazuki Yamada / Repomix](https://github.com/yamadashy/repomix) (Repo Packaging & Token Estimation), [farion1231 / CC-Switch](https://github.com/farion1231/cc-switch) (Centralized Multi-Provider & Skill Sync), [musistudio / Claude-Code-Router](https://github.com/musistudio/claude-code-router) (Local Model Router Gateway).
- **Visual testing & design checks:** [NextLevelBuilder / UI-UX-Pro-Max](https://github.com/nextlevelbuilder/ui-ux-pro-max-skill) (BM25 Design Intelligence), [Leonxlnx / Taste-Skill](https://github.com/Leonxlnx/taste-skill) (Mechanical Finish Gate), [Hassan El Mghari / Hallmark](https://github.com/Nutlope/hallmark) (Anti-Slop Linting), [Cathryn Lavery / Diagram-Design](https://github.com/cathrynlavery/diagram-design) (Self-contained Diagram Architecture).
- **Platforms & standards:** [Anthropic](https://github.com/anthropics/skills) (Agent Skills Standard & Webapp Testing), [Microsoft Playwright](https://github.com/microsoft/playwright-mcp) (Playwright MCP Contract), [GitHub](https://github.com/github/github-mcp-server) (GitHub MCP Server), [Firecrawl](https://github.com/firecrawl/firecrawl) (Web Data Extraction API), [NVIDIA SkillSpector](https://github.com/NVIDIA/SkillSpector) (Security Taxonomy).

*Full attribution notices and licenses are maintained in [NOTICE](NOTICE) and [docs/reference/adopted-ecosystem-tools.md](docs/reference/adopted-ecosystem-tools.md).*

</details>
