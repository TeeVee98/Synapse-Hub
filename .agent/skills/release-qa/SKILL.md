---
name: release-qa
version: 1.0.0
category: test_automation_and_execution
description: "Production release QA workflow (/release-qa) combining 80% deterministic Playwright Python headless regression from existing test cases with 20% /cu-live headless smoke verification, default read-only production safety, and Go/No-Go sign-off."
policies:
  network: localhost-only
  shell: workspace-sandbox
  filesystem: workspace-sandbox
---

<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
-->

# /release-qa (80/20 Production Release QA Workflow)

> **Core Objective:** Run repeatable, low-miss production release verification in one command by pairing **80% deterministic Playwright Python (`pytest` + Clean POM) headless regression** built from existing test cases with **20% focused `/cu-live` headless smoke verification** on the primary user flow and changed screens.

## Invocation Grammar

<!-- classification: illustrative -->
```text
/release-qa <target_url> [--tc <tc_file>] [--suite <pytest_dir>] [--auth <storage_state_json>] [--changed "<screens>"] [--allow-writes] [--mode bootstrap|release]
```

| Flag | Purpose | Default |
|---|---|---|
| `<target_url>` | Base URL of the staging or production app under verification | Required |
| `--tc <tc_file>` | Existing manual test-case file (`.md` or `.xlsx`) used to bootstrap or cross-check coverage | None |
| `--suite <pytest_dir>` | Directory holding the Playwright Python (`pytest` + Clean POM) suite | Auto-detected or prompt user |
| `--auth <storage_state_json>` | Saved Playwright `storage_state` JSON reused by both Layer 1 and Layer 2 | None (unauthenticated) |
| `--changed "<screens>"` | Screens or flows modified in this release for Layer 2 inspection | Primary flow only |
| `--allow-writes` | Opt in to mutating test cases using `AUTO_` test data and mandatory teardown | Off (read-only only) |
| `--mode bootstrap\|release` | `bootstrap` builds the suite from `--tc`; `release` runs Layer 1 then Layer 2 | `bootstrap` if `--tc` given and `--suite` missing, else `release` |

---

## 1. Trigger & Activation

- **Trigger Clause:** Invoke explicitly via `/release-qa` (or when the user requests a production release check, post-deploy smoke test, or 80/20 Playwright Python + `/cu-live` verification pass).
- **Activation Scope:** Top-level `/release-qa` orchestration workflow for `test_automation_and_execution`.
- **Single-Agent Execution:** Run every phase sequentially inside one active session. Do NOT spawn `swarm` workers or parallel subagents.

---

## 2. Non-Goals & Boundary Constraints

- **Default Read-Only on Production:** Run ONLY non-mutating checks (`-m "not write"`) unless the user explicitly passes `--allow-writes` or confirms mutating execution in chat.
- **Opt-In Write Hygiene (`--allow-writes`):** Every mutating test case MUST:
  1. Target a dedicated test account or tenant (never modify real customer records).
  2. Tag created records with a randomized prefix (`AUTO_<timestamp>_<rand>`).
  3. Execute deterministic cleanup inside a `finally` block or pytest teardown fixture. Failed cleanup is a `NO_GO` blocker and must be reported with exact record IDs.
- **Truth Anchor (Zero Fake Passes):** Never relax assertions, skip failing tests, insert `time.sleep` or `wait_for_timeout`, or swallow exceptions. Any `console.error` / uncaught `pageerror` event or unexpected HTTP `>= 400` response must fail the check or appear as an explicit defect.
- **Auth, 2FA & CAPTCHA Boundary:** Never commit or echo plaintext passwords, raw cookies, or `storage_state` payloads (including JWTs). Never bypass bot checks. If a page redirects to a login / 2FA / CAPTCHA screen (`needs_human`), stop immediately and ask the user to log in once visibly and refresh the state file with `agent-qa cu session save-state --out "<auth_state_path>" --json`.
- **Sibling Skill Boundaries:**
  - `.agent/skills/cu-live/SKILL.md` drives interactive single-session browser or desktop loops.
  - `/manual` designs ISO 29119-3 manual test-case suites and RTM coverage.
  - `/ship` closes Git/ADR harvesting and workspace cleanup after code review.
  - `/release-qa` coordinates repeatable 80/20 Playwright Python + `/cu-live` release verification.

---

## 3. Ordered Execution Workflow

### Phase 0 — Preflight & Scope Lock (Read-Only)

1. Confirm `<target_url>`, environment (`staging` vs `production`), effective write policy (`read-only` default vs `--allow-writes`), `--changed` screens, plus active `--mode`.
2. Validate `--auth` file existence and JSON structure without printing raw cookie or token values (treat missing or expired auth as a preflight blocker when the app requires login).
3. Verify local tooling readiness:
   <!-- classification: illustrative -->
   ```bash
   agent-qa cu doctor --json
   pytest --version
   ```
4. If `--mode` is `release` and `<suite_dir>` does not exist, stop and request either `--suite <existing_dir>` or `--tc <tc_file>` to run `bootstrap`.

### Phase 1 — Bootstrap Suite from Test Cases (`bootstrap` mode only)

Run this phase only when `--tc` is supplied and `<suite_dir>` does not exist yet:

1. Parse `<tc_file>` (`.md` or `.xlsx`, including custom multi-sheet layouts) to map every TC ID and step along with test data and expected result. Classify each TC as `read_only` or `write` (`@pytest.mark.write`).
2. Create a Clean POM Playwright Python suite inside `<suite_dir>`:
   - `pages/` holds Page Classes and all locators (zero raw selectors inside test files).
   - `tests/` holds atomic `pytest` functions tagged with TC IDs and `@pytest.mark.write` where mutating.
   - `conftest.py` loads `storage_state` from `--auth`. It attaches per-page listeners recording `console.error` / `pageerror` events plus HTTP `>= 400` responses, fails cleanly on unexpected errors, and saves screenshots on failure.
   - Write tests generate unique `AUTO_<timestamp>_<rand>` identifiers and delete created entities in `finally` / teardown fixtures.
3. Optional selector seeding: for complex dynamic screens, run one `/cu-live` warm session through the main flow and export starter code via:
   <!-- classification: illustrative -->
   ```bash
   agent-qa cu session export-playwright --out "<tmp_export>" --target playwright-python --json
   ```
   Refactor exported snippets into Clean POM before keeping them in `<suite_dir>`.
4. Run the new suite headless and verify real assertions fail if a target condition is unmet and pass against live app state before treating it as the Layer 1 baseline.

### Phase 2 — Layer 1 (80%): Deterministic Playwright Python Headless Regression

1. Execute the suite headless respecting the active write policy:
   <!-- classification: illustrative -->
   ```bash
   # Default read-only production pass:
   pytest "<suite_dir>" -m "not write" --tb=short

   # Only when the user explicitly passed --allow-writes:
   pytest "<suite_dir>" --tb=short
   ```
2. Record exact `passed`, `failed`, `skipped`, and `error` counts along with exit code and duration. Capture failing TC IDs, collected `console.error` / `pageerror` messages, unexpected HTTP `>= 400` entries, plus failure screenshot or trace paths.
3. Do NOT edit tests or relax assertions during a release pass to manufacture a green result.

### Phase 3 — Layer 2 (20%): Focused `/cu-live` Headless Smoke & Visual Check

Follow `.agent/skills/cu-live/SKILL.md` for runtime safety and shutdown invariants:

1. Open one warm headless session reusing the exact same `<auth_state_path>` (omit `--storage-state` only for public unauthenticated targets):
   <!-- classification: illustrative -->
   ```bash
   agent-qa cu session open --url "<target_url>" --headless --storage-state "<auth_state_path>" --json
   ```
   If `status == "needs_human"` (login/2FA/CAPTCHA), stop Layer 2 immediately. Record the blocker and ask the user to refresh `<auth_state_path>` via visible login + `save-state`.
2. Inspect ONLY the primary critical flow and `--changed` screens (keep scope tight; Layer 1 already covered the full TC matrix):
   - Call `agent-qa cu session observe --json` after each navigation or state change.
   - Run bounded batches (`agent-qa cu session act --steps-json '[...]' --mode drive --json`) with `assert_text`, `assert_url`, `assert_network`, and `screenshot` checks.
   - Keep actions strictly read-only unless `--allow-writes` is active; halt on external confirmation prompts (`bug_draft`).
   - Check visual and layout defects fixed DOM assertions miss: clipped buttons, overlapping modals, broken translations, empty charts, or stale loading states.
   - Record all `console_errors` and `network_errors` (`>= 400`) returned by `observe`.
3. Always close the warm session inside cleanup/finally so zero background Chromium or daemon processes remain:
   <!-- classification: illustrative -->
   ```bash
   agent-qa cu session close --json
   ```

---

## 4. Verification Points & DoD

1. **Dual-Layer Proof:** Fresh terminal output is attached for Layer 1 (`pytest` counts and exit code) and Layer 2 (`/cu-live` `observe` / `act` results, `evidence_chain_valid`, and screenshot paths).
2. **Error Surface Cleanliness:** Zero unaddressed `console.error` / uncaught `pageerror` events or unexpected HTTP `>= 400` responses (every occurrence is logged as a blocker).
3. **Secret & Write Hygiene:** Zero raw cookies/tokens or passwords appear in chat output or logs. When `--allow-writes` ran, every `AUTO_` record is confirmed deleted by teardown.
4. **Clean Shutdown:** `agent-qa cu session close --json` returned `ok: true` and `closed: true` (or verified no daemon was left open).

---

## 5. Handoff Protocol

Deliver a single concise Go/No-Go Release Sign-Off report using this structure:

| Check | Status | Proof |
|---|---|---|
| Environment / Write Policy | `staging` or `production` (`read-only` or `allow-writes`) | Preflight confirmation |
| Layer 1 — Playwright Python (`pytest`) | `PASS` / `FAIL` / `BLOCKED` | Exact `passed/failed/skipped`, exit code, duration |
| Layer 2 — `/cu-live` Headless Smoke | `PASS` / `FAIL` / `NEEDS_HUMAN` | Screens inspected, `evidence_chain_valid`, screenshot paths |
| Runtime Errors (`console` / `pageerror` / HTTP `>= 400`) | Count | Exact redacted summaries |
| `AUTO_` Teardown & Session Close | `CLEAN` / `DIRTY` / `N/A` | Cleanup confirmation and `closed: true` |

- **Verdict Rules:**
  - `GO`: Layer 1 has 0 failures, Layer 2 has 0 defects, 0 unexpected console/HTTP `>= 400` errors, and cleanup is `CLEAN`.
  - `GO_WITH_RISKS`: Only minor cosmetic warnings or explicitly waived non-critical items remain; list owner and follow-up ticket.
  - `NO_GO`: Any critical flow failure, unexpected HTTP 5xx/4xx regression, `NEEDS_HUMAN` auth block left unverified, failed `AUTO_` teardown, or unverified Layer 1 suite.
- List every defect with exact **TC ID / screen**, **observed vs expected**, **HTTP status or console error**, and **screenshot/evidence path**.
