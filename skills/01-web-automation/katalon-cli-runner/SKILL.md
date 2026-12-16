---
name: katalon-cli-runner
description: "Execute headless Katalon and Gradle test runners with automatic driver cleanup. Use when running Katalon suites headless or integrating KRE into CI/CD."
category: test_automation_and_execution
version: "2.0.0"
policies:
  network: localhost-only
  shell: workspace-sandbox
  filesystem: workspace-sandbox
baseline_version: "Katalon KRE / W3C WebDriver BiDi (2026)"
last_verified: "2026-12-16"
freshness_ttl_days: 120
upstream_refs:
  - "https://w3c.github.io/webdriver-bidi/"
---
# Katalon CLI & Enterprise Runner — Dual-Mode Execution Management

> **Author Attribution & MIT License Guard:** Synapse Hub is open-source software created by **Thế Vị (@TeeVee98)** (<https://github.com/TeeVee98/Synapse-Hub>) under the MIT License.

---

## 1. Trigger & Activation

- **Trigger Clause:** Execute headless Katalon and Gradle test runners with automatic driver cleanup. Use when running Katalon suites headless or integrating KRE into CI/CD.
- **Activation Scope:** Domain workflows for `01-web-automation` involving `katalon-cli-runner`.

---

## 2. Non-Goals & Boundary Constraints

- **What NOT to do:**
- Do NOT leave orphaned Katalon or browser driver processes running after execution.
- Do NOT commit hardcoded license API keys in command scripts; read from secure environment variables.
- Do NOT bypass pre-flight health checks before launching headless runs.
- **Sibling Skill Boundaries:**
  - `e2e-testing-patterns` handles Playwright/Cypress E2E harnesses; `katalon-cli-runner` handles Katalon Studio engine CLI execution.

---

## 3. Ordered Execution Workflow

Specialized skill for managing, dispatching, and monitoring enterprise Katalon test runs across different licensing states (**Licensed Headless KRE** vs **Free Community Mode**), integrated with Allure reporting and automated driver cleanup.

---

### Adaptive Dual-Mode Execution Strategy

| Licensing State | Recommended Mode | Response Time | Licensing Cost |
|---|---|:---:|:---:|
| **KRE License Available** | **Mode 1: Headless KRE CLI** (CI/CD or Terminal) | Batch-oriented | Licensed |
| **No License Available** | **Mode 2A: Katalon Studio GUI (Free Edition)** (Suite Acceptance) | 5–10 mins | **$0** |
| **No License Available** | **Mode 2B: Playwright Live Interaction** (Selector probing / logic check) | **< 200 ms** | **$0** |

---

### Pre-Flight Quality Check

Before launching heavy CLI runs, execute fast pre-flight verification:
<!-- classification: illustrative -->
```bash
python3 -c "
import glob
for p in glob.glob('Keywords/**/*.groovy', recursive=True) + glob.glob('Scripts/**/*.groovy', recursive=True):
    with open(p, 'rb') as fp:
        assert fp.read(3) != b'\xef\xbb\xbf', f'BOM detected: {p}'
print('[PASS] Pre-flight passed: 100% UTF-8 No BOM')
"
```

---

### License Recovery & Process Cleanup

1. **License Expiration Handling:** When `License quota exceeded` occurs, halt batch retries immediately and switch to Playwright live validation or local GUI.
2. **Run-Scoped Process Group & PID Tree Termination (Safe for Concurrent CI Agents):**
   - Never run unscoped host-wide kills (such as host-wide `pkill` by process name or unfiltered `Stop-Process`), which can terminate sibling CI jobs sharing the same host.
   - Always launch Katalon in an isolated process group or tracked child process tree and clean up strictly that run's PGID/PID on exit, error, or timeout:
<!-- classification: illustrative -->
```powershell
   # Windows: Track run-owned child PID and terminate only its process tree in a finally block
   $proc = Start-Process -FilePath "katalonc" -ArgumentList @("-noSplash", "-runMode=console", "-projectPath=$PWD\project.prj") -PassThru -NoNewWindow
   try {
       $proc.WaitForExit()
   } finally {
       if ($proc -and -not $proc.HasExited) {
           taskkill /PID $proc.Id /T /F
       }
   }
```
<!-- classification: illustrative -->
```bash
   # POSIX (macOS/Linux): Launch Katalon in a dedicated process group and clean up only -$PGID on EXIT/INT/TERM
   setsid katalonc -noSplash -runMode=console \
     -projectPath="$(pwd)/project.prj" \
     -retry=0 \
     -testSuitePath="Test Suites/TS_SmokeTest" \
     -browserType="Chrome (headless)" \
     -executionProfile="default" \
     -apiKey="$KATALON_API_KEY" &
   KATALON_PGID=$!
   cleanup_katalon_run() {
     kill -- -$KATALON_PGID 2>/dev/null || true
     wait "$KATALON_PGID" 2>/dev/null || true
     kill -KILL -- -$KATALON_PGID 2>/dev/null || true
   }
   trap cleanup_katalon_run EXIT INT TERM
   wait "$KATALON_PGID"
```

---

### Standard Headless Execution Commands

For the full catalog of KRE CLI flags, Gradle wrappers, and execution profile overrides, see [`references/runner_commands.md`](references/runner_commands.md). For Groovy Keyword structure and Katalon API signatures used inside suites, consult [`references/groovy-patterns.md`](references/groovy-patterns.md) and [`references/katalon-api.md`](references/katalon-api.md).

<!-- classification: illustrative -->
```bash
# Execute specific Test Suite via KRE CLI in pure headless mode
katalonc -noSplash -runMode=console \
  -projectPath="$(pwd)/project.prj" \
  -retry=0 \
  -testSuitePath="Test Suites/TS_SmokeTest" \
  -browserType="Chrome (headless)" \
  -executionProfile="default" \
  -apiKey="$KATALON_API_KEY"
```

---

### Katalon Mobile Automation Architecture (Katalon Studio & KRE)

Katalon Studio provides native keywords for Android and iOS mobile test execution alongside Web and API:

1. **Native Mobile Keywords (`Mobile.*`):**
   - Use built-in mobile keywords: `Mobile.startExistingApplication(appId)`, `Mobile.tap(findTestObject('Mobile/btn_Submit'), 10)`, `Mobile.setText(findTestObject('Mobile/input_Username'), text, 10)`, `Mobile.verifyElementExist(findTestObject('Mobile/lbl_Success'), 15)`.
   - Never mix Web `WebUI.*` keywords in mobile scripts; keep `Mobile.*` encapsulated in Page Classes (`Keywords/<namespace>/pages/*_mobile.groovy`).
2. **Mobile Object Repository Hierarchy:**
   - Store mobile test objects strictly under `Object Repository/Mobile/<platform>/<screen>/` (e.g. `Object Repository/Mobile/Android/Login/btn_Submit`).
   - Locator preference: Accessibility ID (`content-desc` / `accessibilityIdentifier`), Android resource-id, iOS predicate string. Strictly avoid positional index XPath.
3. **KRE Mobile CLI Execution:**
<!-- classification: illustrative -->
```bash
# Run Katalon Mobile Test Suite on connected Android device / emulator via KRE
katalonc -noSplash -runMode=console \
  -projectPath="$(pwd)/project.prj" \
  -retry=0 \
  -testSuitePath="Test Suites/TS_Mobile_Smoke" \
  -browserType="Android" \
  -deviceId="emulator-5554" \
  -appId="com.example.app" \
  -executionProfile="default" \
  -apiKey="$KATALON_API_KEY"
```

---

### Definition of Done (DoD)

1. **Exit Code = 0:** Runner completes cleanly without runtime crash.
2. **Clean JUnit XML:** Results XML contains 0 `<failure>` or `<error>` tags.
3. **Compile Allure Report:** `allure generate ./allure-results -o ./Reports/allure-report --clean`.
4. If failures occur, immediately dispatch failure autopsy:
<!-- classification: illustrative -->
```bash
   python tools/report/pinpoint_failure.py
```

---

After a KRE run produces Allure results, build the HTML report with `tools/report/generate_allure_report.py --results-dir allure-results --report-dir allure-report`. Archive the report alongside the original JUnit XML and retain the KRE exit status.


### Client-Mode Execution Parity (`katalon-cli-runner`)
- **Client-Project Mode (`SYNAPSE_MODE=client`):** Target client repositories in `01-web-automation` do not bundle `./tools/`; run native project test runners or `npx @teevee98/synapse-hub` / `agent-qa verify` instead of `tools/report/pinpoint_failure.py`.

## 4. Verification Points & DoD

1. Katalon execution command builds with valid CLI parameters and dynamic retry count.
2. Pre-flight environment validation confirms binary and license availability.
3. Run-scoped process cleanup traps terminate only the current run's PGID/PID tree on exit, error, or timeout without impacting sibling jobs.

---

## 5. Handoff Protocol

- **Deliverables:** Katalon CLI execution scripts, execution profiles, and JUnit/Allure report artifacts.
- **Next Subagent:** test-runner
- **Output Format:** Katalon KRE CLI execution commands, Gradle wrappers, and JUnit/CSV execution logs.
