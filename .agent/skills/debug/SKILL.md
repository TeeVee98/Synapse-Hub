---
name: debug
version: 1.0.0
category: verification_and_resilience
description: "Root-cause triage and surgical bug-fix workflow (/debug): pinpoint failing traces, separate flaky vs deterministic faults, check zero-token defect cache, reproduce with a Red test, fix minimally, and hand off to /review."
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

# /debug (Systematic Root-Cause Triage & Surgical Repair)

> **Core Objective:** Diagnose unexpected failures, flaky tests, and production regressions via empirical root-cause investigation before editing code, reusing existing Hub RCA sensors instead of speculative guessing.
> **Unified CLI:** `agent-qa debug` (`python3 tools/orchestration/workflow_cli.py debug`)
> **Canonical `.md` Standards Integrated:** `skills/06-healing-and-resilience/systematic-debugging/SKILL.md` | `skills/06-healing-and-resilience/failure-autopsy-and-healing/SKILL.md` | `skills/06-healing-and-resilience/flaky-test-sentinel-and-quarantine/SKILL.md`

---

## 1. Trigger & Activation

- **Trigger Clause:** Use when investigating a failing test, runtime stack trace, CI regression, or flaky failure outside a full `/super-plan` feature build.
- **Activation Scope:** Top-level `/debug` workflow for `verification_and_resilience`.

---

## 2. Non-Goals & Boundary Constraints

- **What NOT to do:**
  - Do NOT propose or apply code edits before reproducing the failure and isolating root cause.
  - Do NOT relax assertions, add static sleeps, or swallow exceptions to mask a failing test.
  - Do NOT stack multiple speculative edits in one pass; test one hypothesis at a time.
- **Sibling Skill Boundaries:**
  - `/super-plan` owns multi-file architectural feature blueprints; `/solo` owns full plan-driven TDD execution; `/debug` owns fast root-cause triage and minimal regression-tested defect repair.

---

## 3. Ordered Execution Workflow

1. **Phase 1 — Pinpoint & Cache Lookup (0-Token Triage):**
   - Extract exact failing line, error fingerprint, and stack frame via `tools/report/pinpoint_failure.py` and `tools/report/failure_autopsy.py`.
   - Query previously solved identical fingerprints via `tools/core/cache_resolver.py` before re-investigating from scratch.
   - Separate flaky timing issues from deterministic bugs via `tools/lint/flaky_detector.py`.
   <!-- classification: illustrative -->
   ```bash
   fixture=$(mktemp)
   cat > "$fixture" <<'XML'
   <testsuite name="checkout" tests="1" failures="1">
     <testcase classname="checkout" name="test_invoice_total" file="tests/test_invoice.py" line="12">
       <failure message="expected 45.00, observed 42.00">AssertionError: expected 45.00, observed 42.00</failure>
     </testcase>
   </testsuite>
   XML
   agent-qa debug --junit "$fixture" --error 'File "tests/test_invoice.py", line 12: AssertionError: expected 45.00, observed 42.00' --no-cache --json
   rm -f "$fixture"
   ```
   Expected triage excerpt for a clean telemetry store (the fixture contains a failure).

   <!-- classification: illustrative -->
   ```json
   {
     "status": "TRIAGED",
     "failed_locations": ["tests/test_invoice.py:12"],
     "junit_failures_count": 1,
     "flaky_triage": {"status": "NO_DATA"}
   }
   ```

   For a stale cache hit, compare the cached build and affected symbol with the current checkout. If a build 41 entry suggests an old locator patch, rerun the current invoice test and check whether the failure is still locator-related. A visible total of 42.00 against an expected 45.00 points to the calculation path. Use fresh reproductions to check whether the failure is deterministic and choose the patch.
2. **Phase 2 — Guided Auto-Heal Diagnosis:**
   - Run `tools/heal/auto_heal.py` to classify failure category (`ASSERTION_MISMATCH`, `LOCATOR_TIMEOUT`, `SYNTAX`, `SCHEMA_DRIFT`) and retrieve bounded context slices.
   - Follow the 4-phase Iron Law in `skills/06-healing-and-resilience/systematic-debugging/SKILL.md` (trace data flow backward; fix source, never symptom).
3. **Phase 3 — Red Reproduction & Minimal Fix:**
   - Reproduce the bug with a minimal failing test and certify Red via `tools/orchestration/solo_runner.py` (`--red`), keeping verbose tracebacks compressed with active errors preserved.
   - Apply the smallest root-cause fix (`tools/orchestration/swe_qa_aci.py` `surgical-edit`), then certify Green (`--green`) and run `solo_runner.py --purple` (which runs pre-submit syntax/Clean-POM checks and `/review --strict-solo`).
   - If 2 consecutive fix attempts fail on the same target, trip the Circuit Breaker and escalate rather than looping blindly.

---

## 4. Verification Points & DoD

1. Reproducing test failed before the fix (`CERTIFIED_RED`) and passed after the fix (`CERTIFIED_GREEN`).
2. `tools/orchestration/solo_runner.py --purple` passes pre-submit syntax/Clean-POM gate and `/review` returns `APPROVED` or `APPROVED_WITH_NOTES`.
3. Root-cause fix and lesson are recorded without touching out-of-scope files.

---

## 5. Handoff Protocol

- Hand off verified fix to `/review` (`tools/orchestration/senior_code_review.py --strict-solo --json`) and finalize via `/ship` when ready to archive and clean up.
