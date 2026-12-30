# Get started with Synapse Hub

[Tiếng Việt](QC_QUICKSTART.md) | [English](QC_QUICKSTART.en.md) • [Home](../README.en.md)

> **Author:** Thế Vị ([@TeeVee98](https://github.com/TeeVee98)) | **License:** MIT  
> Choose a task to get started. Run automated checks, connect an AI assistant or prepare manual test cases.

## Installation (Pick One Channel)

- **Option A — Recommended (Node.js ≥ 18 + Python ≥ 3.10):** Run directly with `npx @teevee98/synapse-hub <command>`, or install into your project:
  ```bash
  npm install -D @teevee98/synapse-hub
  ```
- **Option B — Pure Python ≥ 3.10 (GitHub Source, no Node required):**
  ```bash
  python -m pip install git+https://github.com/TeeVee98/Synapse-Hub.git
  ```

## Track 1: Test Automation & CI (4 Core Commands)

> Use across Playwright, Cypress, Pytest, or Katalon suites to catch fake-pass tests (0 assertions), static sleeps, Clean POM breaks, and secret leaks before pushing:

| # | Daily Command | Purpose |
| :---: | :--- | :--- |
| **1** | `npx @teevee98/synapse-hub doctor` | Confirm Python, Node.js, Git, and runtime prerequisites |
| **2** | `npx @teevee98/synapse-hub init --profile standard --ci none --yes` | Initialize `.synapse.json` policy at the `standard` profile |
| **3** | `npx @teevee98/synapse-hub lint ./tests` | Catch 0-assert fake passes, static sleeps (`sleep`/`waitForTimeout`), and swallowed exceptions |
| **4** | `npx @teevee98/synapse-hub verify . --config .synapse.json` | Enforce profile quality gates |

> **Note:** `SKIPPED` is not `PASS`. On a missing path or zero eligible files, `lint` exits with code `2` (`NO_ELIGIBLE_FILES`) so empty scans never pass silently.

## Track 2: Connect 6 AI Assistants (Codex, Claude, Cursor, Windsurf, Copilot, Antigravity)

> Install QA skills and 9 workflows (`/manual`, `/super-plan`, `/solo`, `/debug`, `/review`, `/teamwork`, `/ship`, `/cu-live`, `/release-qa`) into the root of your Git repository:

| # | Setup Command | Purpose |
| :---: | :--- | :--- |
| **1** | `npx @teevee98/synapse-hub setup --target . --dry-run` | Preview all AI bridge and configuration files before writing |
| **2** | `npx @teevee98/synapse-hub setup --target . --local-only --no-git-hook` | Apply project-scoped configuration safely without touching global state |

Verify `PROJECT_AI_GUIDE.md`, `synapse.config.json`, and `git status --short`, then open a fresh chat session. See [6 AI IDEs & MCP Setup](MCP_SETUP.en.md) and [Client Support Matrix](CLIENT_SUPPORT_MATRIX.md).

## Track 3: Manual QC / Zero-Code (3 Daily Commands)

> Use the **VS Code Extension** ([QA Toolkit](https://marketplace.visualstudio.com/items?itemName=Teevee98.synapse-hub-vscode)) for single-command UI actions, or run these 3 commands (`openpyxl` required for Excel export):

| # | Daily Command | Purpose |
| :---: | :--- | :--- |
| **1** | `npx @teevee98/synapse-hub doctor` | Verify Python, Node.js, Git, and local QC environment health |
| **2** | `npx @teevee98/synapse-hub export-excel -o cases.xlsx` | Generate a 12-column ISO/IEC/IEEE 29119-3 Excel template (pair with `/manual`) |
| **3** | `npx @teevee98/synapse-hub scaffold-tc testcase.md --out tests/e2e/` | Transpile manual Markdown test cases into Clean POM Playwright specs |

## Review test results

After running tests with `qa run`, export the report and open `qa-dashboard.html` in a browser.

```bash
npx @teevee98/synapse-hub qa dashboard --export qa-dashboard.html --json
```

## Windows / PATH Troubleshooting (Top 3 Issues)

| Symptom | Root Cause | Quick Fix |
| :--- | :--- | :--- |
| `python3` opens Microsoft Store or reports `not found` | Windows App Execution Alias intercepts `python3` via `WindowsApps` stub | Install Python ≥ 3.10 with **Add python.exe to PATH**, or disable `python3.exe` under *Manage app execution aliases* |
| `npx @teevee98/synapse-hub` reports missing Python / Node | Binary is not on the active terminal `PATH` | Reopen your terminal after installation and run `npx @teevee98/synapse-hub doctor` to inspect detected paths |
| Garbled output or Gate 1 UTF-8 BOM failure on Windows | File saved with UTF-8 BOM or legacy Windows console codepage | Save files as **UTF-8** (without BOM) and set `PYTHONIOENCODING=utf-8` in your shell |

---

> **Next steps:** [11 DoD Quality Gates](QUALITY_GATES.en.md) · [CLI Reference](CLI_REFERENCE.en.md) · [6 AI IDEs & MCP Setup](MCP_SETUP.en.md) · [CI/CD Integration](CI_CD_INTEGRATION.en.md) · [Architecture Overview](ARCHITECTURE.en.md)
