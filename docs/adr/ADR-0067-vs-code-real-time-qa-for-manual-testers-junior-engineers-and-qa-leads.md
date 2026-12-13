<!-- closure-id: 595035716ab2a57471b61e64f102ac99d64f70dbe470bc166980d8f4e9e4045e -->
<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
-->

# ADR-0067: VS Code real-time QA for manual testers, junior engineers and QA leads

- **Status:** Accepted (DoD Certified)
- **Date:** 2026-12-13
- **Source Plan:** `vs-code-real-time-qa-and-lsp-for-junior-testers.md`
- **Deciders:** Synapse Hub Autonomous Agent Core & Engineering Team

---

## Context

Manual testers and junior engineers need guidance while editing a spec. Leads need suite-level trends with a clear indication of freshness. See [ADR-0066](./ADR-0066-vscode-realtime-qa.md) for the runtime and workspace trust model.

## Decision

Use versioned LSP publications and UTF-16 spans. Discard late results after changes, closure or a workspace switch. Run local checks when Python is unavailable or the workspace is untrusted. Keep the fallback independent of workspace code execution. A Page action alone cannot satisfy the verification rule. Preserve computed wait arguments and offer guidance when an automatic edit could discard side effects.

Run the overview and CI wizard through the trusted runner. Separate project aggregates from current editor findings. Preview generated files before applying configuration. Package the Python runtime with file hashes for offline checks.

## Installation and verification

An empty npm client installs 12 core skills and seven workflows. The full profile installs 51 domain skills and the same workflows. Framework detection excludes dependency trees. The optional Auto-Sanity generator remains source-only. The npm package reached 500 files, leaving no room for additional entries under the current limit.

The installed VSIX passed three isolated profiles on Antigravity IDE with VS Code API 1.107.0. The warm P95 was 220.3 ms over 100 edits. On the extracted VSIX, 384 generated cases matched across both analyzers. These measurements cover the tested host and sample corpus.

## Interpreting the automated calibration

The plan harvester compares names literally. The planned publication, remedy, dashboard and wizard operations landed as `LiveDiagnostics.publish`, `SynapseQuickFixProvider.provideCodeActions`, `Dashboard.refresh` and `initWizard`. The Python analyzer kept three positional parameters and added two optional keyword-only parameters for workspace policy. The staged review found no broken callers. The distribution filter was in the M12 write set. The verification run itself generated the project state update.

## Plan Calibration & Drift Analysis
- **Plan File Accuracy Score:** 95.6%
- **Plan File Drift Ratio:** 0.044
- **Semantic Contract Accuracy Score:** 16.7%
- **Semantic Contract Drift Ratio:** 0.833
- **Composite Plan Accuracy Score:** 56.1%
- **Unplanned Files (2):** `editors/vscode/.vscodeignore`, `project_state.json`
