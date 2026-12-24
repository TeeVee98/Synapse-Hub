<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
-->

# ADR-0090: Synapse QA/QC Desktop Workbench (Branch B — Thin Desktop Workflow Adapters)

- **Status:** Accepted for phased local implementation on branch `develop`
- **Date:** 2026-12-23
- **Deciders:** Synapse Hub Maintainers (`Thế Vị (@TeeVee98)`)
- **Related:** [ADR-0083](ADR-0083-project-qa-workflow.md), [ADR-0084](ADR-0084-case-evidence-and-release-decisions.md), [ADR-0087](ADR-0087-guided-qa.md), [ADR-0089](ADR-0089-hybrid-synapse-computer-use-engine.md)

## Context

Synapse QA (`desktop/`) already provides an offline-locked Tauri shell over the private QA vault (`~/.local/share/m23s-collector`, baseline observed at `324,368` observations, `679` batches, `74` encrypted `local_context` records, `46,501,888` bytes) plus an isolated stdio workspace worker (`desktop/workspace.py`) for optional AI chat, skills, and visible Chrome Computer Use (`tools/computer_use/`).

To serve non-technical Manual QC engineers, Automation QA engineers, and QA Leads without duplicating Hub engines, weakening the offline vault boundary, or requiring an AI subscription/API key, the workbench needs structured desktop workflow adapters across Test Management, Test Execution, Automation Studio, Failure Analysis, Reports & Analytics, Projects, and Settings.

## Decision

Adopt **Branch B: Thin Desktop Workflow Adapters** inside the existing native Tauri shell:

1. **Preserve the existing offline QA vault (`~/.local/share/m23s-collector`) verbatim:**
   - Never migrate, overwrite, backfill, or duplicate imported M23S observations, `sources.json`, `schedule.json`, or `private/review.key`.
   - Store new desktop-owned authoring data (local projects, versioned requirements, case revisions, suites, coverage links, manual run journals, encrypted manual attachments, and local bug drafts) strictly in a separate private additive SQLite store (sibling of the vault).
   - No credential migration and no plaintext credentials in source, logs, screenshots, or reports.
2. **Enforce strict authority boundaries by purpose:**
   - **Offline request worker (`desktop/service.py`):** owns local M23S views, review classifications, collector controls, and additive manual QA records under `sys.addaudithook(offline)` and macOS `sandbox-exec (deny network*)`.
   - **Workspace worker (`desktop/workspace.py`):** owns optional AI provider discovery/chat, skill guide selection, browser automation, recording drafts, and Playwright export. Holds zero vault read/write verbs (`view`, `list`, `set`, `project`, `add`, `remove`, `github`, `shell` rejected).
   - **Independent project runner (`desktop/qc_project.py` + `src-tauri/src/project.rs`):** owns explicitly consented trusted project planning/execution via a non-frozen Hub interpreter. Report source grants never imply permission to run project code.
3. **Reuse-first authoritative Hub delegation:**
   - Reuse `qa_guide`, `goldfish_review`, `requirement_trace`, `openxml_guard`, `mcp_excel_server`, `manual_tc_linter`, `checklist_query`, `qa_platform`, `qa_execution`, `qa_evidence`, `qa_case`, `qa_history`, `qa_diagnosis`, `qa_view`, `qa_brief`, `qa_issues`, `bug_reporter`, `md_to_xlsx`, `template_excel_exporter`, `tools/computer_use/*`, and `trace_to_pom`.
   - Author new code only as thin typed adapters or for the missing desktop-owned manual execution journal.
4. **Continuity of all legacy routes & bilingual UX:**
   - Preserve all 10 existing tabs (`dashboard`, `chat`, `computer`, `skills`, `review`, `results`, `reports`, `performance`, `projects`, `sources`) plus `settings` across the reorganized QA/QC workbench navigation.
   - Default to English (`EN`) with persistent Vietnamese (`VI`) parity verified on every UI fixture build; keep light/dark themes, keyboard navigation, focus return, and `840 × 610` minimum window layout.
5. **Rollback & baseline protection:**
   - Before each milestone, snapshot preimages and maintain reverse-applicable milestone deltas under `.synapse/runtime/qc-rollback/M<n>.patch`.
   - Never overwrite existing installed bundles (`~/Applications/Synapse QA.app`, `~/Applications/Synapse QA Desktop.app`, `~/Applications/Synapse QA Preview/Synapse QA.app`). Deliver the final workbench preview to `~/Applications/Synapse QA Workbench/Synapse QA.app`.
   - Leave unrelated pre-existing defects (e.g., `SECURITY.md` version string `9.1.x`) outside feature scope per Invariant 6.

## Consequences

- **Positive:** Manual QC users gain immediate offline value without AI keys or terminal usage; existing 324k+ vault records stay untouched and isolated; automation engineers share the same reviewed cases and verified Playwright export pipeline.
- **Negative / Trade-offs:** Maintaining separate offline, workspace, and project workers adds cross-boundary contract tests and packaging checks across macOS, Windows, and Linux.
- **Rollback:** Apply reverse milestone patches (`git apply --reverse .synapse/runtime/qc-rollback/M<n>.patch`), disable additive manual/project/recording entries, and reopen the prior installed bundle with the untouched M23S vault.


## Studio repair addendum (Windows candidate under evaluation)

- Manual step writes require an active run and an explicit observation or explanation. A pass requires an observation. Retrying an identical request is safe. The finalized result is immutable.
- Add nullable build identity and origin to the separate QC attempt journal. Original attempts can inherit their run identity. Retests with missing provenance remain unresolved even when notes resemble a build marker. Aggregate history and per-build denominators have distinct scopes.
- A selected project and build have one UI owner. Report previews and exports share an opaque snapshot ID. A native save only succeeds after a user-selected new file is written and synchronized. Projecting a report grants no execution capability.
- New evidence uses per-attempt authenticated storage. Legacy bytes need a separately approved conversion with a verified backup. A regression plan is pinned in native state, expires in five minutes and is consumed on execution. Draft recordings use a live browser driver and convey no verification authority.
- Adoption decision remains pending. Require native installation and recovery receipts for each target and paired, anonymized manual QA pilot observations before recommending rollout. Never infer a successful pilot from fixture timings or test counts.

Windows validation uses a disposable profile and synthetic projects. A single worker slot serializes local vault access without granting access to project execution. The renderer compares the prepared digest with the native save receipt. Recording replay is limited to a reviewed, unchanged, click-only session with a separate text assertion. A fresh browser and verified evidence are required for export. Deployment remains on hold pending cross-platform evidence and a paired pilot.
