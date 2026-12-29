<!--
SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
SPDX-License-Identifier: MIT
Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
-->

# Synapse Hub for VS Code & Cursor

**Catch fake-pass tests, fixed delays, or Clean POM violations as you type, then run 11 Quality Gates and track Suite Health & Test ROI right from your sidebar.**

*Runs locally with zero AI subscription or API key required. The extension never installs packages or downloads CLIs automatically.*

[![Visual Studio Marketplace](https://img.shields.io/visual-studio-marketplace/v/Teevee98.synapse-hub-vscode)](https://marketplace.visualstudio.com/items?itemName=Teevee98.synapse-hub-vscode)
[![CI](https://github.com/TeeVee98/Synapse-Hub/actions/workflows/ci_quality_gates.yml/badge.svg)](https://github.com/TeeVee98/Synapse-Hub/actions/workflows/ci_quality_gates.yml)
[![MIT License](https://img.shields.io/badge/license-MIT-green)](https://github.com/TeeVee98/Synapse-Hub/blob/main/LICENSE)

[GitHub Repository](https://github.com/TeeVee98/Synapse-Hub) · [QA Wiki (EN)](https://github.com/TeeVee98/Synapse-Hub/wiki/Home-EN) · [Sổ tay Wiki (VI)](https://github.com/TeeVee98/Synapse-Hub/wiki) · [Interactive Playground](https://teevee98.github.io/Synapse-Hub/#interactive-playground) · [Report an Issue](https://github.com/TeeVee98/Synapse-Hub/issues/new/choose)

![Synapse Hub walkthrough from pull request to VS Code](https://raw.githubusercontent.com/TeeVee98/Synapse-Hub/main/docs/diagrams/synapse-demo.webp)

---

## Install & Get Started

### 1. Install the Extension
- **VS Code / Cursor Marketplace:** Search for **Synapse Hub - QA Linter & Quality Gates** or press `Ctrl+P` (`Cmd+P` on macOS) and run:
  ```text
  ext install teevee98.synapse-hub-vscode
  ```
- **Offline / Local Build:** Use **Extensions → Install from VSIX** with a built `.vsix` archive.

### 2. Prerequisites
- **Editor:** VS Code `>= 1.80.0` (or Cursor).
- **Python 3.10+ (recommended):** Enables the bundled QA language server, project scans, Suite Health & ROI, and CI preview. Set `synapse.pythonPath` if the editor cannot locate Python.
- **Git (optional):** Enables local commit history trends in the ROI sidebar.
- **Full Hub CLI (optional):** Required only for extended CLI actions outside the bundled core. Install `@teevee98/synapse-hub` (npm) or `synapse-hub` (Python) separately and point `synapse.cliCommand` to the installed executable.

### 3. First 60 Seconds
1. **Open a Playwright, Cypress, Pytest, Selenium, or Katalon test file.** Pause after editing and check the **Problems** panel for missing assertions, hard delays, swallowed exceptions, or raw selectors.
2. **Apply a Quick Fix (`Ctrl+.` / `Cmd+.`).** A redundant fixed wait immediately before a supported retrying assertion can be removed in one edit (reversible with Undo). For computed delays such as `page.waitForTimeout(getDelay())`, Quick Fix shows guidance without modifying code so side effects are not lost.
3. **Use Page Object shortcuts.** Import a local Page class and instantiate it from the current `page` to inspect narrow, reviewable action or verifier suggestions before applying.
4. **Open the Synapse Hub Activity Bar → `Suite health & ROI`.** Use the folder button to pick your QA project, **Refresh** after saving or switching branches, and the dashboard button to open an existing HTML report.

---

## QA Toolkit & Keyboard Shortcuts

Open the **Synapse Hub** shield icon in the Activity Bar to access **Suite health & ROI** plus 3 organized command groups:

| Sidebar Group | Included Actions |
| :--- | :--- |
| **Quality Gates** | Run 11 Quality Gates (`verify`), Linter scan (`lint`), Preview Auto-Fix (`fix --dry-run`), Mutation testing (`mutate`), Fix safe issues in current file, Repair locators, Katalon & Groovy linter |
| **Health & Diagnostics** | Test ROI, Environment Doctor (`doctor`), 5-in-1 Project Analysis (`analyze`), Summarize a Log (`distill`), Check/Restart Language Server (`lsp`), Open HTML Scorecard & Dashboard |
| **Authoring & Config** | Set Up Project and CI (`init` wizard for GitHub, GitLab, or none), Generate Tests from Markdown (`scaffold-tc`), Export Cases to Excel (`export-excel`), New QA Project (`new`), Manual QA Checklist, Sync AI Rules, Configure MCP Server (`mcp-serve`) |

### Default Keyboard Shortcuts

| Command | Windows / Linux | macOS |
| :--- | :---: | :---: |
| **Run Static AST Linter (Fake-Pass Scan)** | `Ctrl+Alt+L` | `Cmd+Alt+L` |
| **Run 11 Quality Gates DoD Verification** | `Ctrl+Alt+V` | `Cmd+Alt+V` |
| **Apply Safe Edits in Current File** | `Ctrl+Alt+F` | `Cmd+Alt+F` |
| **Quick Fix / Refactor Suggestion** | `Ctrl+.` | `Cmd+.` |

---

## How Diagnostics, ROI & Workspace Trust Work

| Topic | Behavior |
| :--- | :--- |
| Bundled LSP vs. local fallback | In trusted folders with Python 3.10+, the bundled LSP inspects unsaved buffers in real time. **Local checks** run automatically when Python is unavailable, the workspace is untrusted, or `synapse.enableLspMode` is disabled. Use **Restart Language Server** after fixing `synapse.pythonPath`. |
| Page Object assertion checking | Calling a Page action such as `cartPage.save()` still requires verification. In trusted folders, local fallback inspects simple, directly imported Page methods containing an awaited or returned Playwright assertion (up to 16 Page classes per file, saved files up to 128 KiB inside the workspace; files above 2 MiB are skipped). Missing, ambiguous, or unsaved Page sources keep the warning visible. |
| Workspace Trust safety | In untrusted/restricted workspaces, only in-memory checks on the active document run; CLI commands and LSP processes plus project reports stay disabled until you trust the folder. Mutating project wizards preview target paths before writing and protect existing files behind explicit confirmation. |
| Reading Suite Health & ROI | Scores come from the lint engine using a recent saved lint report or a saved-file scan. An empty suite has no score; missing Git history and a zero score are reported separately. Local history covers up to 100 commits over 90 days, hours saved are estimates based on removed issues, and only aggregates are cached. Use `Tab`, `Enter`, and view title buttons for keyboard navigation. |
| Troubleshooting tool runs | Check the **Synapse Hub QA** Output channel whenever a CLI or LSP action fails, or run **Check environment (`doctor`)** from the sidebar. |

---

## Configuration Settings

| Setting | Default | Description |
| :--- | :---: | :--- |
| `synapse.enableRealtimeLinter` | `true` | Enable real-time in-editor AST checks for fake passes, static sleeps, and Clean POM violations. |
| `synapse.enableLspMode` | `true` | Use the bundled Python QA language server in trusted folders; falls back to local checks if unavailable. |
| `synapse.enableCodeLens` | `true` | Show inline CodeLens badges (RTM IDs, Run Impact, Mutate) above tests and Page Classes. |
| `synapse.enableLspBridge` | `false` | Opt-in stdio JSON-RPC bridge to `tools/mcp/qa_lsp_server.py` in trusted workspaces for server-assisted CodeLens and bidirectional RTM Go-to-Definition. |
| `synapse.strictCleanPom` | `true` | Flag raw CSS and XPath selectors inside test scripts as Clean POM violations. |
| `synapse.cliCommand` | `"agent-qa"` | Installed Hub CLI executable name or absolute path (machine-scoped; never auto-downloaded). |
| `synapse.pythonPath` | `""` | Python 3.10+ executable path (machine-scoped; defaults to `python3`, or `python` on Windows). |

---

## Local Development & Verification

From the repository root:

```bash
# Run JS unit tests for the VS Code extension
npm test --prefix editors/vscode

# Run Python integration, runtime, rule and VSIX tests
python3 -m pytest tests/general/test_vscode_extension.py tests/general/test_vscode_runtime.py tests/context/test_vscode_rules.py tests/general/test_vscode_vsix.py
```

For installed VSIX testing in a graphical environment, set `SYNAPSE_EDITOR` to the editor executable and `SYNAPSE_VSCE` to the local `vsce` binary, then run `python3 tests/general/test_vscode_vsix.py` (optionally set `SYNAPSE_VSIX` to an absolute output path to keep the packaged archive). The harness uses three disposable profiles: a restricted profile retaining workspace trust checks, a missing-python profile using a nonexistent interpreter, and a benchmark profile measuring 100 edits after warm-up (only the two trusted synthetic fixture profiles pass `--disable-workspace-trust`, keep that flag out of personal settings).

---

## Documentation & License

- **Full Documentation:** [README (EN)](https://github.com/TeeVee98/Synapse-Hub/blob/main/README.en.md) · [README (VI)](https://github.com/TeeVee98/Synapse-Hub/blob/main/README.md) · [QA Wiki](https://github.com/TeeVee98/Synapse-Hub/wiki/Home-EN) · [11 Quality Gates](https://github.com/TeeVee98/Synapse-Hub/blob/main/docs/reference/QUALITY_GATES.en.md)
- **Community:** [GitHub Discussions](https://github.com/TeeVee98/Synapse-Hub/discussions) · [Bug Reports & Feature Ideas](https://github.com/TeeVee98/Synapse-Hub/issues/new/choose)

[Synapse Hub](https://github.com/TeeVee98/Synapse-Hub) by **Thế Vị ([@TeeVee98](https://github.com/TeeVee98))**, licensed under the [MIT License](https://github.com/TeeVee98/Synapse-Hub/blob/main/LICENSE).
