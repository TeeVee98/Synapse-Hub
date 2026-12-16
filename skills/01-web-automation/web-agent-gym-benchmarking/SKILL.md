---
name: web-agent-gym-benchmarking
description: "Empirical benchmark harness evaluating web agents and Page Classes against standardized enterprise tasks with headless <200ms latency budgets and ground-truth DB state verification. Use when benchmarking web agents or certifying Page Classes."
category: test_automation_and_execution
version: "1.0.0"
policies:
  network: localhost-only
  shell: workspace-sandbox
  filesystem: workspace-sandbox
baseline_version: "Playwright 1.6x / W3C WebDriver BiDi (2026)"
last_verified: "2026-12-16"
freshness_ttl_days: 90
upstream_refs:
  - "https://playwright.dev/docs/intro"
---
# Web Agent Gym Benchmarking Skill — Empirical Interaction & PageClass Certification

> **Author Attribution & MIT License Guard:** Synapse Hub is open-source software created by **Thế Vị (@TeeVee98)** (<https://github.com/TeeVee98/Synapse-Hub>) under the MIT License.

---

## 1. Trigger & Activation

- **Trigger Clause:** Empirical benchmark harness evaluating web agents and Page Classes against standardized enterprise tasks with headless <200ms latency budgets and ground-truth DB state verification. Use when benchmarking web agents or certifying Page Classes.
- **Activation Scope:** Domain workflows for `01-web-automation` involving `web-agent-gym-benchmarking`.

---

## 2. Non-Goals & Boundary Constraints

- **What NOT to do:**
- Do NOT benchmark unconstrained web agents on live production environments without safety sandboxes.
- Do NOT report synthetic benchmark metrics without recording task provenance and execution metadata.
- Do NOT alter baseline benchmark scorecards without empirical run data.
- **Sibling Skill Boundaries:**
  - Use `/synapse-gain` for the [published benchmark reference](https://github.com/TeeVee98/Synapse-Hub/blob/main/docs/BENCHMARK_GAIN.md); web-agent-gym-benchmarking executes the live navigation evaluation benchmarks.

---

## 3. Ordered Execution Workflow

> **Paradigm Attribution:** Inspired by **ServiceNow Research BrowserGym & CMU WebArena**.  
> **Core Principle:** Move beyond static assertions and text-only tool tests. Measure real agent navigation efficiency, enforce < 200ms headless step latency, and confirm that UI actions trigger ground-truth database mutations (eliminating fake passes).

---

### The Benchmark Architecture

```mermaid
flowchart TD
    subgraph GymHarness["BrowserGym Evaluation Harness (tools/orchestration/browsergym_eval.py)"]
        Tasks["Standardized Tasks<br/>ecommerce_order, crm_lead_create, filter_data_grid"]
        Execution["Headless Playwright Execution<br/>Sub-200ms latency per action step"]
        DualVerify["Dual Verification Oracle<br/>1. DOM/AOM state inspection<br/>2. Underlying SQLite DB count check"]
        Certify["Certification Decision<br/>Simulated -> SIMULATED_ONLY (never APPROVED)<br/>Live Observed (DOM + DB + <=200ms) -> APPROVED"]
    end
```

1. **Execution Mode Separation (Fail-Closed Truth Anchor):**
   - **Simulated Dry-Run (default):** Estimates task step profiles offline without launching a browser or querying a database. Emits `execution_mode: "simulated"`, `certification: "SIMULATED_ONLY"`, `observed_dom_checks: 0`, `observed_db_checks: 0`, and `database_assertion_pass_rate: null`. Never emits `APPROVED`.
   - **Live-Observed Certification (`--live-browser --base-url <url> --db-path <sqlite>`):** Executes real Playwright actions against `--base-url`, verifies DOM oracles, and executes read-only `SELECT COUNT(*)` queries against `--db-path`. Fails closed (`execution_mode: "unavailable"` / `certification: "UNAVAILABLE"` or `certification: "REJECTED"`) whenever Playwright, the target URL, a DOM oracle, or a DB row assertion fails.

2. **Ground-Truth Dual Verification:**
   - A pass is NOT granted merely because a UI toast says "Success".
   - Live certification validates both DOM state (`observed_dom_checks > 0`) and database mutations (`observed_db_checks > 0`, `database_assertion_pass_rate == 1.0`).

3. **PageClass Certification:**
   - Static audit of newly synthesized Page Classes.
   - Rejects Page Classes containing `findTestObject`, raw XPaths, or static `Thread.sleep` calls.

---

### CLI Tool Usage

Autonomous commands via `tools/orchestration/browsergym_eval.py`:

<!-- classification: illustrative -->
```bash
# 1. Run offline simulated dry-run (emits certification: SIMULATED_ONLY, never APPROVED)
python3 tools/orchestration/browsergym_eval.py run-suite \
  --tasks "ecommerce_order,crm_lead_create,filter_data_grid" \
  --headless \
  --timeout-sec 30 \
  --report-out reports/browsergym_dryrun.json

# 2. Run live-observed certification against local app + SQLite fixture (fail-closed)
python3 tools/orchestration/browsergym_eval.py run-suite \
  --tasks "ecommerce_order" \
  --headless \
  --live-browser \
  --base-url "http://127.0.0.1:4173" \
  --db-path "fixtures/gym.sqlite" \
  --report-out reports/browsergym_live.json

# 3. Evaluate and certify a Page Class
python3 tools/orchestration/browsergym_eval.py evaluate-pageclass \
  --page-class src/pages/OrderManagementPage.ts
```

---

### Strict Operating Invariants

- **No Simulated Certification:** Simulated runs MUST return `certification: "SIMULATED_ONLY"` and `database_assertion_pass_rate: null`.
- **Headless Latency Ceiling:** Live observed average action step latency must remain below **200ms**.
- **No Static Sleep:** Any Page Class with `sleep()` calls is automatically flagged as `REJECTED`.
- **Clean POM:** Strictly prohibits hardcoded selectors outside Page Classes.

---


### Client-Mode Execution Parity (`web-agent-gym-benchmarking`)
- **Client-Project Mode (`SYNAPSE_MODE=client`):** Target client repositories in `01-web-automation` do not bundle `./tools/`; run native project test runners or `npx @teevee98/synapse-hub` / `agent-qa verify` instead of `tools/orchestration/browsergym_eval.py`.

## 4. Verification Points & DoD

1. Simulated runs emit `execution_mode: "simulated"` and `certification: "SIMULATED_ONLY"`; only live DOM + DB runs can emit `APPROVED`.
2. Missing Playwright runtime, unreachable `--base-url`, or missing DB rows fail closed with non-zero exit code.
3. Output benchmark metrics parse into valid structured JSON with observed check counters.

---

## 5. Handoff Protocol

- **Deliverables:** Benchmark execution logs, trajectory recordings, and score summary reports.
- **Next Subagent:** perf-engineer / orchestrator
- **Output Format:** JSON benchmark scorecards, DOM/AOM trajectory logs, and Page Class pass-rate diffs.
