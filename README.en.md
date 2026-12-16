[Tiếng Việt](README.md) · [English](README.en.md)

# Synapse Hub

**Turn requirements into tests you can verify.**

Synapse Hub pairs QA skills for AI assistants with checks you can run in a terminal or CI. Export manual cases to Excel, flag tests that never assert anything and see which quality checks ran. The local checks also work without AI.

[![CI](https://github.com/TeeVee98/Synapse-Hub/actions/workflows/ci_quality_gates.yml/badge.svg)](https://github.com/TeeVee98/Synapse-Hub/actions/workflows/ci_quality_gates.yml)
[![npm](https://img.shields.io/npm/v/%40teevee98%2Fsynapse-hub)](https://www.npmjs.com/package/@teevee98/synapse-hub)
[![PyPI](https://img.shields.io/pypi/v/synapse-hub)](https://pypi.org/project/synapse-hub/)
[![Python](https://img.shields.io/badge/python-3.10%2B-blue)](https://www.python.org/)
[![MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)

**[Try the Playground](https://teevee98.github.io/Synapse-Hub/#interactive-playground)** · [Quick start](#start) · [Installation](#install) · [AI setup](#ai) · [Documentation](#docs) · [Feedback](https://github.com/TeeVee98/Synapse-Hub/discussions)

## A test that passes without checking anything

Save this as `tests/login.spec.ts` in an empty scratch project. It waits five seconds and finishes even if the dashboard never appears.

```ts
import { test } from '@playwright/test';
test('dashboard', async ({ page }) => {
  await page.waitForTimeout(5000);
});
```

From the directory containing `tests/`, run this with Node.js 18+ and npm.

```bash
npx @teevee98/synapse-hub lint ./tests
```

**Observed on [v5.8.1](https://github.com/TeeVee98/Synapse-Hub/releases/tag/v5.8.1)** with Windows, Node 24 and Python 3.12. Both the native JS linter and the Python CLI exited with `1`, reporting `EXCESSIVE_HARD_DELAY` on line 3 and warning `NO_ASSERTION_IN_TEST` on line 2. This checks source code. Run Playwright to see whether the UI works. [See the fix](#pom).

<details>
<summary>Watch the illustrated pull request and VS Code workflow</summary>

This is a simulation. The counts and quick fix illustrate one scenario. Check the live CI badge for current status and review the Page Object after applying a fix.

[Watch the full animation on GitHub](https://github.com/TeeVee98/Synapse-Hub/blob/main/docs/diagrams/synapse-demo.webp)

![Illustration of finding and fixing a test](synapse/media/synapse-demo.webp)

</details>

<a name="start"></a>

## Quick start by goal

The results below were recorded on v5.8.1. Pick one path. For all but the Playground, check the [prerequisites](#install). If a result differs, start with [troubleshooting](#help).

### A. Explore without installing

Open the [Playground](https://teevee98.github.io/Synapse-Hub/#interactive-playground), choose **Live QA Linter** and switch from the buggy Playwright preset to Clean POM. Watch the findings change. All you need is a browser. For your own project, continue with C.

### B. Connect your AI assistant

Back up your project first. At its root, preview the changes and run the second command only if the scope looks right.

```bash
npx @teevee98/synapse-hub setup --target . --dry-run
npx @teevee98/synapse-hub setup --target . --local-only --no-git-hook
```

Check `PROJECT_AI_GUIDE.md`, `synapse.config.json` and `git status --short`. The preview can mention global memory even in the default local mode. Check the [files for your assistant](#ai), then open a new session.

### C. Inspect an existing suite

From your project root, substitute the directory that contains your tests.

```bash
npx @teevee98/synapse-hub doctor
npx @teevee98/synapse-hub lint ./tests
```

Check the file count. In builds from this branch, a missing path or no eligible files yields exit code `2` and `NO_ELIGIBLE_FILES` in JSON. Older versions can return `0` for an empty scan. Check the path and exclusions. See F for team policy.

### D. Start a manual QA workbook

In a writable directory, use Python with `openpyxl` and a new filename.

```bash
npx @teevee98/synapse-hub export-excel -o cases.xlsx
```

Open `cases.xlsx` and check the 12 columns. The template starts with zero cases. Use the [manual QA prompt](#flows) to draft cases from requirements and review each expected result.

### E. Scaffold a Playwright project

Start in a parent directory where `my-tests` does not exist.

```bash
npx @teevee98/synapse-hub new my-tests --template playwright --profile starter
cd my-tests
npx @teevee98/synapse-hub lint ./tests
npx @teevee98/synapse-hub verify .
```

Look for `pages/`, `tests/` and `synapse.config.json`. On the untouched scaffold, lint scanned six files and `verify` reported `3 PASS, 8 SKIPPED`. Next run `npm install` inside the new project, install the Playwright browsers and run `npm test`.

### F. Set a team policy and enforce it in CI

At the project root, run the first line once if `.synapse.json` is absent. Review an existing file before using it. Run the second line locally and in CI after checkout and tool installation.

```bash
npx @teevee98/synapse-hub init --profile standard --ci none --yes
npx @teevee98/synapse-hub verify . --config .synapse.json
```

`--ci none` skips sample workflow creation. Builds from this branch prefer `--config`, then `synapse.config.json`, then the `.synapse.json` written by `init`. Specify the file as shown for consistent behavior across versions. Inspect the [executed checks](#evidence), retain reports alongside real test results and require the CI job to pass before merging. [CI/CD guide](docs/CI_CD_INTEGRATION.en.md).

<details>
<summary>Example GitHub Actions step after checkout</summary>

Use this step once the [release tag](https://github.com/TeeVee98/Synapse-Hub/tags) below is available on GitHub. Until then, use the CLI above with a tested version. Include `.synapse.json` in the checkout. This example leaves PR comments and SARIF uploads off.

```yaml
- uses: TeeVee98/Synapse-Hub@v5.8.2
  with:
    mode: target
    config: .synapse.json
    pr-comment: 'false'
    upload-sarif: 'false'
```

</details>

### G. Use the Python CLI

Use an active Python 3.10+ virtual environment with Git. Run from the project root. This installs the default branch. Pin a reviewed revision in CI.

```bash
python -m pip install git+https://github.com/TeeVee98/Synapse-Hub.git
agent-qa --version
agent-qa doctor
```

Confirm the version and Python environment, then try `agent-qa lint ./tests`. These Python commands work without Node.

<a name="install"></a>

## Installation and scope

- **npx** uses Node.js 18+ and npm and can download the package into a cache. Simple JS/TS lint runs can use Node directly. For the full walkthrough, also put Python 3.10+ on `PATH` and install Git.
- **npm** · `npm install -D @teevee98/synapse-hub` records a project dependency. `npm install -g @teevee98/synapse-hub` exposes the CLI on your npm environment’s `PATH`. Run `setup` separately for AI integration.
- **Python** · Follow G or inspect [PyPI](https://pypi.org/project/synapse-hub/). For Excel support, run `python -m pip install openpyxl` in the environment used by the CLI.
- **VS Code** · The [extension](https://marketplace.visualstudio.com/items?itemName=Teevee98.synapse-hub-vscode) adds editor controls. Installing it does not confirm an MCP connection or an active CI job.

<a name="ai"></a>

## What changes for your AI assistant?

The [support matrix](docs/CLIENT_SUPPORT_MATRIX.md) rates all six hosts **Configuration Only**. Path B deploys project settings. Check the following files in a fresh session.

- **OpenAI Codex** · `AGENTS.md`, `.agents/skills/`, `.codex/config.toml`. Look for `clean-pom-crafter` in the skills list with the `core` profile. Check MCP separately.
- **Claude Code** · Inspect `CLAUDE.md` and look for `review` among the commands from `.claude/commands/`.
- **Cursor** · Check the project rules for `.cursor/rules/synapse-qa.mdc`. Ask where selectors belong.
- **Windsurf** · Check `.windsurfrules` and look for `debug` in the workflows from `.windsurf/workflows/`.
- **GitHub Copilot** · Check chat references for `.github/copilot-instructions.md`. Ask for the task explicitly.
- **Antigravity** · Supply `PROJECT_AI_GUIDE.md` as context. `setup --global` can write a plugin under `~/.gemini/config/plugins` and initialize shared memory. Check the IDE’s plugin list. This version has no `--ide antigravity` option.

**How to verify** · Files exist → the host lists the skill → the workflow is selectable → a transcript shows commands ran → you check the result against the requirement. Automatic selection depends on the host and model. If a shortcut is missing, ask in plain language and point to the guide.

> **MCP** · The npm archive built from this branch handled `tools/list` and a real `synapse_lint` call over stdio. Available tools depend on installed modules. The npm [v5.8.1](https://github.com/TeeVee98/Synapse-Hub/releases/tag/v5.8.1) package lacked `tools.api.api_fuzzer`. If you see that error, follow the [MCP guide](docs/MCP_SETUP.en.md) to run `agent-qa mcp-serve` in your Python environment.

<a name="flows"></a>

## Eight requests to try

Adapt these prompts to your files. Each includes a check and an expected deliverable. Use the workflow name as a shortcut where your host supports it.

> /manual Read the password reset story in story.md. Cover expired and reused links. Flag open questions.

Trace requirement IDs, lint the cases and export to Excel. Reopen the workbook and check row counts and traceability.

> Use clean-pom-crafter to test the dashboard in Playwright. Keep selectors in the Page Object.

Run lint, Gate 3 and Playwright. Compare the [two files](#pom) and request the run log.

<details>
<summary>From planning to release review</summary>

> /super-plan Plan a date filter. Include empty and reversed ranges.

Use `lint-plan` to check dependencies and verification commands. Expect a plan with acceptance criteria.

> /solo Implement the filter plan in order. Capture a failing test before the fix.

Compare the same tests before and after. Request the patch and evidence for each milestone.

> /debug Reproduce the auth.spec.ts timeout from ci.log without increasing the timeout.

Use `distill` to narrow the log, rerun the test and request a diagnosis with reproduction steps.

> /review Find tests that still pass when login fails. Identify the file and line.

Compare lint findings with a controlled failed login in a fixture. Expect findings backed by a run.

> /teamwork Split API and UI coverage into independent tasks. Stop if their file sets overlap.

Use only with explicit approval and a host that supports parallel workers. Check the write sets and request a combined test report after integration.

> /ship Check release readiness. List failed and skipped gates and missing evidence. Do not publish.

Compare the `verify` report with team policy. A human makes the release decision.

</details>

<a name="pom"></a>

## Fix the test and check the result

In the scratch project above, add `pages/DashboardPage.ts` and replace `tests/login.spec.ts`. The example loads in-memory HTML so it runs independently. In a real app, navigate to the dashboard instead.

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

Run `npx @teevee98/synapse-hub lint .` to scan both files, then run the two commands in F. With `@playwright/test` and its browser installed, run `npx playwright test tests/login.spec.ts`.

**Why run both checks?** With `page.locator('#dashboard')` directly in the test, lint exited with `0` but Gate 3 rejected the selector and `verify` exited with `1`. The two files above passed lint and Gate 3. One Playwright test passed in Chrome. That result covers only the sample HTML.

<a name="evidence"></a>

## How to read the evidence

`lint` inspects code. `verify` evaluates project policy. There are 11 gates. Check which were enabled, which actually ran and each result. A `SKIPPED` gate did not pass. Builds from this branch report `PARTIAL_VERIFICATION` when a successful standard run includes skipped or heuristic checks. Only strict passes count toward `summary.passed`.

Results for the two files above, repeating F in a fresh directory for each `--profile` value.

- `starter` · `3 PASS, 8 SKIPPED`. Gates 1, 6 and 7 ran. Clean POM was outside the scope.
- `standard` · `6 PASS, 5 SKIPPED`. This also ran gates 2, 3 and 5.
- `enterprise` · All 11 enabled. Gate 8 found no mutable expressions in `tests/` and Gate 10 lacked performance data. Exit code `1`. Inspect individual lines for Hub-only checks skipped in a client project.

**If lint passes but verify fails** · In an empty, unconfigured directory, `verify .` selected `target` mode and failed Gate 10. If your policy requires performance data, run an approved load test, supply real results such as `reports/perf/k6_summary.json` and check latency and error rates against the configured limits.

In static mode, Gate 8 estimates assertion sensitivity. Live mutation testing requires rerunning tests against mutated code. The [synthetic evaluation](benchmarks/qa_eval/README.md) cannot tell you whether AI reasoning improves in general or how often the checks will flag valid code in your project.

### How the pieces fit

```mermaid
flowchart TD
  A[User intent] --> B[AI assistant]
  B --> C[QA skills and rules]
  C --> D[Workflow execution]
  D --> E[CLI checks and test runs]
  F[Human or CI] --> E
  E --> G[Evidence and feedback]
  G --> H[Human review]
```

A prompt states the goal. Skills supply reusable methods. A workflow orders the assistant’s actions. CLI checks apply rules to files and reports. On failure, inspect the evidence, correct the problem and rerun. A tester still decides what the business outcome should be.

<a name="help"></a>

## FAQ and recovery

<details>
<summary>Cost, API keys, data and offline use</summary>

The CLI is open source under MIT. Local lint requires no API key or AI subscription. Once installed with its dependencies it can run offline. `npx` may contact a registry. AI hosts and CI providers may charge fees and transmit data under their own settings. Review those settings and redact logs before sharing.

</details>

<details>
<summary>Lint only, selected skills or one project</summary>

C works on its own. For B, add `--ide codex --profile core` to narrow the integration and skill set. This skill profile is separate from the `init` gate profile. Setup can update existing files, record state and generate reports. Without `--no-git-hook` in a Git repository, check for `pre-push` and `post-merge`. Hooks respond to Git events. Installing a CLI does not start AI workflows.

</details>

<details>
<summary>Update or remove safely</summary>

Update through the original channel, for example `npm update @teevee98/synapse-hub` for a local dependency. Check the version, review changes and repeat B’s preview. Before removal, back up untracked files and hooks too.

```bash
npx @teevee98/synapse-hub setup --target . --uninstall --dry-run
```

Remove `--dry-run` only after reviewing the list. Removal can include `synapse.config.json` and state files. Restore custom settings from backup, check `git status` and inspect leftovers. Manage global plugins and the VS Code extension separately. Remove the CLI with `npm uninstall @teevee98/synapse-hub` (add `-g` for global installs) or `python -m pip uninstall synapse-hub` in the matching environment.

</details>

<a name="docs"></a>

## Documentation and contributing

- [QC quickstart](docs/QC_QUICKSTART.en.md) · [Playwright example](examples/playwright-crm-suite/) · [Pytest example](examples/pytest-api-suite/)
- [CLI reference](docs/CLI_REFERENCE.en.md) · [Quality gates](docs/QUALITY_GATES.en.md) · [Architecture](docs/ARCHITECTURE.en.md) · [Docs site](https://teevee98.github.io/Synapse-Hub/)
- [Contribute](docs/CONTRIBUTING.en.md) · [File an issue](https://github.com/TeeVee98/Synapse-Hub/issues/new/choose) · [Security](SECURITY.md) · [Code of conduct](.github/CODE_OF_CONDUCT.md) · [Changelog](CHANGELOG.md)

<details>
<summary>Release inventory and bug reports</summary>

> **Version:** `v5.8.2` | **Scale:** 51 Standardized QA Skills, 15 AI Agent Roles (9 Personas + 6 Specialists), 11 DoD Quality Gates, 173 CLI Commands (250 names including aliases), 166 Catalog Tools, 7 Agent Workflows.

Include the version, command, exit code and a minimal reproducer. For long logs, substitute your file below and review the output before sharing.

```bash
npx @teevee98/synapse-hub distill --file path/to/ci.log
```

</details>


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
