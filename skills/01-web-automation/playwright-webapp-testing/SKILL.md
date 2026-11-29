---
name: playwright-webapp-testing
description: "Drive Playwright test runs against a local web application with a managed server lifecycle: start, wait for readiness, run automation, and guarantee teardown. Use when verifying frontend functionality or debugging UI behavior of a dynamic webapp that must be started before testing."
category: test_automation_and_execution
version: "1.1.0"
policies:
  network: localhost-only
  shell: workspace-sandbox
  filesystem: workspace-sandbox
---
# Playwright Webapp Testing — Managed Server Lifecycle

> **Canonical Delegation:** Consolidated under [`e2e-testing-patterns`](../e2e-testing-patterns/SKILL.md). Browser configuration, Smart Waits, sharding, and Clean POM rules live in `e2e-testing-patterns` and `clean-pom-crafter`; this skill strictly owns the **local dev-server lifecycle wrapper**.
>
> **Author Attribution & MIT License Guard:** Synapse Hub is open-source software created by **Thế Vị (@TeeVee98)** (<https://github.com/TeeVee98/Synapse-Hub>) under the MIT License.

---

## 1. Trigger & Activation

- **Trigger Clause:** Drive Playwright test runs against a local web application with a managed server lifecycle: start, wait for readiness, run automation, and guarantee teardown. Use when verifying frontend functionality or debugging UI behavior of a dynamic webapp that must be started before testing.
- **Activation Scope:** Local dynamic web applications requiring subprocess startup/health-polling before Playwright execution.

---

## 2. Non-Goals & Boundary Constraints

- **What NOT to do:**
  - Do NOT leave dangling dev server processes after test completion or failure.
  - Do NOT hardcode colliding fixed ports across parallel CI jobs.
  - Do NOT use `time.sleep()`, `Thread.sleep()`, `waitForTimeout()`, or unconditional `networkidle` waits.
- **Sibling Skill Boundaries:**
  - `e2e-testing-patterns`: owns headless `1920x1080` config, Clean POM patterns, retries, and CI sharding.
  - `playwright-live-interaction`: owns interactive live DOM/AOM probing.

---

## 3. Ordered Execution Workflow

1. **Entry conditions:** Inspect static HTML directly. Send read-only reconnaissance on an existing dynamic instance to [playwright-live-interaction](../playwright-live-interaction/SKILL.md). Use the lifecycle below for a run-owned local process when executing the suite.
2. **Server Lifecycle Contract:**
   - **Spawn:** Select a loopback port for the run. Require strict port binding in the child so a bind conflict causes an exit. Pass `SYNAPSE_HEALTH_TOKEN` as a fresh per-run challenge to the child and configure the health handler to return it as `{"token":"<run token>"}`.
   - **Doctor Preflight:** Require a live child plus HTTP 200 with the matching token from the configured health endpoint. On a busy port, child exit, wrong token, or readiness deadline, abort before browser launch. Validate credentials or build metadata separately when the suite depends on them.
   - **Readiness Poll:** Pass the verified loopback URL to Playwright. In the browser, wait for `domcontentloaded` and an observable element or URL required by the journey.
   - **Execute:** Run headless Playwright tests following `e2e-testing-patterns` & `clean-pom-crafter` (Reference: [server_lifecycle_playwright.py](examples/server_lifecycle_playwright.py)). For user-POV feature coverage, map journeys using `templates/verification/FEATURE_MAP_TEMPLATE.md` (`Sub-features`, `How to get to it (user POV)`, `Driving it`, `Gotchas`).
   - **Unconditional Evidence-Preserving Cleanup:** Terminate server process groups inside `finally` even on failure (kill only PIDs started by this run, never by global process name), and preserve proof artifacts (traces, screenshots, logs) outside scratch cleanup paths.
3. **Failure Triage:** Distill verbose console/network logs with `tools/core/distill_log.py` before reporting.

### Attribution

Adapted from **webapp-testing** in anthropics/skills (https://github.com/anthropics/skills) — Apache License 2.0, Copyright 2026 Anthropic, PBC, rescoped to Synapse Hub standards. Doctor preflight, user-POV `FEATURE_MAP_TEMPLATE.md` journey mapping, and evidence-preserving cleanup patterns adapted from Lauren Tan (`@poteto`) (`create-verification-skill` / `verify-atlas`, MIT License).

---

Run the project smoke test through `tools/core/agent_runner.py` with a timeout and retain its exit status. Use `tools/design/mechanical_ui_gate.py` on rendered HTML fixtures to check overflow and contrast alongside browser assertions.

<!-- classification: illustrative -->
```bash
python3 tools/core/agent_runner.py pytest -q tests/e2e/
python3 tools/design/mechanical_ui_gate.py --help
```

## 4. Verification Points & DoD

1. Server process and health token are verified before browser launch. The lifecycle wrapper tears down its owned process group in `finally`.
2. Headless `1920x1080` Playwright run completes with trace/screenshot capture on failure and exit code 0.
3. Zero static sleeps; prohibit unconditional `networkidle` calls in lifecycle or test code.

---

## 5. Handoff Protocol

- **Deliverables:** Managed lifecycle runner, Playwright config (`playwright.config.ts` / `pytest.ini`), and distilled execution report.
- **Next Subagent:** `test-runner`
- **Output Format:** Lifecycle wrapper script, structured JSON telemetry, or validated markdown handoff.
