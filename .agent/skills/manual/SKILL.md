---
name: manual
version: 1.0.0
category: test_automation_and_execution
description: "Dedicated Manual QA & ISO/IEC/IEEE 29119-3 workflow (/manual): audit BRD specs, query 25-field validation rules, design atomic RBT test matrices, lint Markdown/Excel suites, verify 100% REQ/AC RTM coverage, and run bilingual spec-mutation."
policies:
  network: none
  shell: workspace-sandbox
  filesystem: workspace-sandbox
---

<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
-->

# /manual (Dedicated Manual QA, RBT & ISO 29119-3 Workflow)

> **Core Objective:** Provide Manual QA engineers a single first-class `/manual` slash workflow that orchestrates BRD spec auditing, 25-field checklists, ISO 29119-3 test case authoring (`.md` / `.xlsx`), RTM traceability, and bilingual Spec-Mutation without memorizing `--profile manual` CLI flags.
> **Unified CLI:** `agent-qa manual` (`python3 tools/orchestration/workflow_cli.py manual`)
> **Canonical `.md` Standards Integrated:** `skills/02-test-design/rbt-manual-testing/SKILL.md` | `skills/02-test-design/manual-qa-and-rtm-bridge/SKILL.md` | `skills/02-test-design/review-spec/SKILL.md` | `playbooks/testing/manual/manual_testing_rules.md`

---

## 1. Trigger & Activation

- **Trigger Clause:** Use when auditing a BRD/User Story specification, generating ISO 29119-3 manual test suites (Markdown or Excel `.xlsx`), checking 25-field validation coverage, or signing off Manual QA RTM coverage.
- **Activation Scope:** Top-level `/manual` workflow for `test_automation_and_execution`.

---

## 2. Non-Goals & Boundary Constraints

- **What NOT to do:**
  - Do NOT compress multi-screen BRD workflows into coarse single-row requirements; enforce 1-condition = 1-TC atomicity.
  - Do NOT use vague oracles (`works properly`, `as expected`) or skip boundary pairs (`N` vs `N+1`).
  - Do NOT apply Python/Playwright AST or POM code rules to non-code manual QA `.md`/`.xlsx` deliverables.
- **Sibling Skill Boundaries:**
  - `skills/02-test-design/rbt-manual-testing/SKILL.md` and `playbooks/testing/manual/manual_testing_rules.md` define domain test design rules; `/manual` orchestrates the end-to-end `/super-plan` -> `/solo` -> `/review` manual profile pipeline automatically.

---

## 3. Ordered Execution Workflow

1. **Stage 1 — Spec Audit & 25-Field Surface Discovery:**
   - Inspect the BRD/story via `tools/orchestration/goldfish_review.py` (`--mode brd --json`) and extract applicable field validation & resilience invariant rules via `agent-qa manual --fields <types> --invariants <invs> --json` (backed by `tools/manual/checklist_query.py`).
   - Plan milestones cleanly using `tools/design/super_plan_engine.py` (`--profile manual`) so every screen/AC is decomposed across happy, negative, boundary, RBAC/IDOR, and concurrency axes.
   <!-- classification: illustrative -->
   ```bash
   python3 tools/orchestration/goldfish_review.py <brd_spec.md> --mode brd --json
   python3 tools/orchestration/workflow_cli.py manual --fields email,otp,number --invariants unicode-ime,payment-ui-latency --json
   python3 tools/design/super_plan_engine.py scaffold --profile manual --task "<manual_task>" --files <brd_spec.md> <tc_suite.md> --output auto --json
   ```
2. **Stage 2 — Lock Spec Scope (Manual Red) & Author Atomic Test Suite (Manual Green):**
   - Lock `spec_hash` and `AC-`/`REQ-`/`YC-` IDs via `agent-qa manual --mode red --spec <brd_spec.md> --milestone M1 --json` (or `solo_runner.py --profile manual --red`).
   - Author atomic 13-column workflow output with `REQ ID` immediately after `TC ID`, so exports can filter on an explicit requirement. Follow the [shared RBT table contract](../../../skills/02-test-design/rbt-manual-testing/references/field-validation-25.md#5-standard-table-output-specification-1213-column-iso-29119-3).
   - For 12-column legacy intake, preserve the submitted table and extract requirement tags per TC. TC-045 tagged `@REQ-102` can carry `REQ-102` into the explicit column. Report TC-046 with no tag as missing REQ and repair that row before green certification. Convert the accepted cases to 13 columns when producing workflow output.
   - Verify 100% RTM traceability (including multi-file suites via `--target file1.md file2.md` and `.docx` requirement extraction via internal `tools/manual/requirement_trace.py`) and linter hygiene via `agent-qa manual --mode green --spec <brd_spec.md> --target <tc_suite.md> --linter-profile <profile> --strict-semantic --json` (`tools/lint/manual_tc_linter.py`).
3. **Stage 3 — Bilingual CAO Spec-Mutation (`>= 80%`), OpenAPI Cross-Check, Excel Export & Zero-Trust Manual Review:**
   - Run bilingual Condition-Action-Outcome fault injection, OpenAPI reconciliation (`--openapi`), dynamic Excel export (`--export-xlsx` with optional `--template`), and signed manual review (`--run-review`) in one command via `agent-qa manual --mode full --spec <brd_spec.md|.docx|.xlsx|.pdf> --target <tc_suite.md> --openapi <openapi.json> --export-xlsx <out.xlsx> --run-review --milestone M1 --threshold 80 --strict-semantic --json` (`tools/manual/manual_pipeline_adapter.py`).
   - Or close separately with `tools/orchestration/senior_code_review.py --profile manual --plan <plan_path> --strict-solo --json`.
   - **Mandatory 2-Pass Humanize Deliverable Gate:** Whenever producing or exporting any `.md`, `.docx`, or `.xlsx` test suite/spec, automatically run `python3 tools/lint/humanize_linter.py --file <deliverable> --min-severity warning --lang auto` (Pass 1), fix every flagged AI slop or vague QA phrase, then re-run and self-check (Pass 2) before handing off to the user.

---

## 4. Verification Points & DoD

1. `goldfish_review.py --mode brd` passes and all Dev/BA ambiguities are logged with deterministic temporary assumptions (`@qa-xx`).
2. `manual_tc_linter.py` passes with zero vague oracles, zero compound test cases, and Golden Ratio compliance.
3. `manual_pipeline_adapter.py` certifies 100% REQ/AC RTM coverage, zero orphan TCs, Spec-Mutation kill score `>= 80.0%`, and `APPROVED` manual `/review` receipt.
4. Every delivered `.md`, `.docx`, and `.xlsx` artifact passes the 2-Pass `humanize_linter.py --file <deliverable> --min-severity warning --lang auto` gate (Pass 1 -> Fix -> Pass 2 self-check).

---

## 5. Handoff Protocol

- On `APPROVED` manual `/review` receipt, export final `.xlsx` workbook if requested (`tools/contrib/template_excel_exporter.py`) or run `/ship` to harvest and clean up temporary plan drafts.
