<!--
SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
SPDX-License-Identifier: MIT
Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
-->

# Synapse Hub for VS Code

Find missing checks, fixed delays and selectors while editing tests. View saved suite health and Executive ROI in the Synapse Hub activity bar.

## Get started

Install the VSIX using **Extensions → Install from VSIX**. Open a project folder. Python 3.10+ enables the bundled language server, project scan, ROI and CI preview. Install Git to measure local history. Set `synapse.pythonPath` if the editor cannot find Python. The extension does not install packages on startup.

1. Open a Playwright spec. Pause after typing a complete test and check the Problems panel.
2. Press **Cmd+.** on macOS or **Ctrl+.** elsewhere. A redundant wait immediately before a supported retrying assertion can be removed in one edit. Use Undo to restore it. Guidance leaves the text unchanged when the intended outcome is unknown.
3. For a Page shortcut, import a local Page class and construct it from the current page. Only a narrow set of simple methods can be suggested. Review the proposed action or verifier before applying it.
4. Open **Synapse Hub → Suite health & ROI**. The folder button selects the project. Use Refresh after saving or switching branches. The view header also opens the existing HTML report.

## Reading the results

**LSP** checks unsaved text with the bundled Python process. **Local checks** run when Python is unavailable, the workspace is untrusted, or `synapse.enableLspMode` is off. A Page action such as `cartPage.save()` still needs a check. In trusted folders the fallback can verify simple, directly imported Page methods with an awaited or returned Playwright assertion. It checks up to 16 Page classes per file and reads saved sources up to 128 KiB inside the workspace. Missing, ambiguous and unsaved Page sources keep the warning visible. In restricted workspaces only checks in the current document count. Use **Restart Language Server** after correcting the interpreter. Files above 2 MiB are excluded. Set `synapse.enableRealtimeLinter` to turn off editor checks or `synapse.strictCleanPom` to control raw selector warnings. Optional `synapse.enableLspBridge` enables server-assisted CodeLens and requirement navigation. Use Go to Definition on a requirement ID.

A delay such as `page.waitForTimeout(getDelay())` is flagged in both modes. Quick Fix offers guidance for computed delays because removing the argument could also remove a side effect.

The sidebar uses an existing recent lint report or scans saved tests. Scores come from the lint engine. An empty suite has no score. The local history view covers up to 100 commits over 90 days. Hours saved are estimates based on removed issues. Missing Git history and a zero score have different meanings. Last known data may be stale. The overview caches aggregates only. Use Tab, Enter and the view title actions for keyboard navigation.

## Project tools

**Set Up Project and CI** suggests a profile, offers GitHub, GitLab or no CI and previews target paths. Cancel makes no changes. Existing files are protected. **Authoring & Config** includes Markdown case conversion and Excel export. **Quality Gates** runs verification and previews CLI fixes. The current-file shortcut applies only supported safe edits.

The 14 Core actions include bundled Init, ROI and LSP health, an MCP client configuration shortcut and tools requiring a full compatible Hub CLI. Install the full CLI separately and set `synapse.cliCommand` to an installed executable. The extension never fetches a CLI through npx automatically. Check the Synapse Hub QA output channel if a tool fails.

## Local verification

Run `npm test --prefix editors/vscode` and `python3 -m pytest tests/test_vscode_extension.py tests/test_vscode_runtime.py tests/test_vscode_rules.py tests/test_vscode_vsix.py` from the checkout. For installed testing set SYNAPSE_EDITOR to the editor executable and SYNAPSE_VSCE to the local vsce executable. Run `python3 tests/test_vscode_vsix.py` to package and exercise a temporary, isolated profile. This gate requires a graphical environment. Set SYNAPSE_VSIX to an absolute output path to keep the tested archive.

The driver uses three disposable profiles. The restricted profile retains workspace trust checks. The missing-python profile deliberately selects a nonexistent interpreter. The last profile measures 100 edits after warm-up. Only the two trusted fixture profiles use `--disable-workspace-trust` with synthetic data. Keep this flag out of your personal editor settings.

[Synapse Hub](https://github.com/TeeVee98/Synapse-Hub) by Thế Vị (@TeeVee98), MIT License.
