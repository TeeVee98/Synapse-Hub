# 🛡️ 11 Quality Gates Definition of Done (DoD) Standard

[🇻🇳 Tiếng Việt](QUALITY_GATES.md) | [🇬🇧 English Edition](QUALITY_GATES.en.md)

> **Scope:** Enterprise automated verification sentinel enforcing 11 non-negotiable Quality Gates across Synapse Hub and target client projects.  
> **Command:** `python3 tools/core/verify_all.py` or `npx @teevee98/synapse-hub verify`
> **Integrity Guard:** Synapse Hub created by **Thế Vị (@TeeVee98)** (<https://github.com/TeeVee98/Synapse-Hub>) under MIT License.

---

> [!NOTE]
> **Pre-flight Engine Integrity Guard:** Synapse Hub automatically runs a silent pre-flight engine verification check (`tools/core/author_integrity.py`) to safeguard original author attribution for **Thế Vị (@TeeVee98)** and MIT license compliance before evaluating the 11 Quality Gates.

## 📋 Quality Gates Matrix Overview

| Gate | Name | Assurance Tier | Target Scope | Engine / Tool | Exit Code | Passing Criteria (DoD) |
| :---: | :--- | :--- | :--- | :--- | :---: | :--- |
| **Gate 1** | **UTF-8 No BOM Encoding** | `DETERMINISTIC` | All source & config files | `tools/core/verify_all.py` | 0 | Zero Byte Order Mark (`0xEF, 0xBB, 0xBF`) bytes across any file. |
| **Gate 2** | **Path Portability** | `DETERMINISTIC` | All source & test files | `tools/core/verify_all.py` | 0 | Zero hardcoded personal/machine absolute paths (`/Users/...`, `C:\...`). |
| **Gate 3** | **Clean POM & Flat Architecture** | `DETERMINISTIC` | Test scripts (`tests/`, `Scripts/`) | `tools/core/verify_all.py` | 0 | Zero raw XPaths or CSS selectors in test scripts; 100% locators encapsulated in Page Classes. |
| **Gate 4** | **AI Documentation & Anti-Drift** | `DETERMINISTIC` | Entry Markdown docs & AST | `tools/lint/lint_ai_docs.py` | 0 | 0 hallucinated PageClasses; 0 broken relative Markdown links; 100% documented methods exist in codebase AST. |
| **Gate 5** | **Temporary Files Blacklist** | `DETERMINISTIC` | Repository tree | `tools/core/verify_all.py` | 0 | Zero scratch files, heap dumps, or temporary artifacts (`*.tmp`, `.ruff_cache`, memory dumps). |
| **Gate 6** | **Credential & Secret Security** | `DETERMINISTIC` | All files & git index | `tools/core/verify_all.py` | 0 | Zero plaintext passwords, API keys, private tokens, or AWS/JWT credentials committed. |
| **Gate 7** | **Static Defect & Fake-Pass Sentinel** | `DETERMINISTIC` | Test scripts & tools | `tools/lint/infer_linter.py` | 0 | Zero empty assertions (0 assert), zero swallowed exceptions (`pass`), zero hardcoded sleeps (>= 3000ms). |
| **Gate 8** | **Assertion Sensitivity (Mutation Score)** | `HEURISTIC_OR_LIVE` | Test assertions | `tools/lint/micro_mutator.py` | 0 | Mutation kill score >= 80% (static mode logs `HEURISTIC_PASS`; live dynamic mutation requires `--test-cmd`). |
| **Gate 9** | **Skill Routing & Collision Guard** | `DETERMINISTIC` | Skill descriptions | `tools/lint/skill_collision_guard.py` | 0 | Zero overlapping trigger collisions (semantic cosine similarity < 0.75 across all skill pairs). |
| **Gate 10** | **Performance & SLA Sentinel** | `ARTIFACT_DEPENDENT` | `Reports/perf/` (`.jtl`, `.csv`, `summary.json`) | `tools/core/verify_all.py` | 0 | Meets SLA budgets (P95 $\le$ 500ms, P99 $\le$ 1000ms, Error Rate $\le$ 1.0%); Hub mode reports `SKIPPED_NO_LOAD_ARTIFACT` when absent. |
| **Gate 11** | **15-Tier Token Reduction Sentinel** | `MIXED_SIMULATION` | `AGENTS.md` & `tools/` subsystems | `tools/core/gates/gate_11_token_reduction.py` | 0 | Verifies 9 production-active tiers and explicitly flags 6 `INFO / SIMULATION` tiers; auto-SKIPPED in `TARGET` mode. |

---

## 🔍 Detailed Gate Specifications

### Gate 1: UTF-8 No BOM Encoding Integrity
- **Objective:** Eliminates cross-platform file encoding corruption between Windows, macOS, and Linux CI/CD runners.
- **Verification Rule:** Inspects raw bytes of all text files. Any occurrence of BOM bytes (`0xEF, 0xBB, 0xBF`) causes immediate failure.
- **Remediation:** Remove BOM bytes using your text editor or standard tools; `verify_all.py` acts as a verification gate and does not modify source files.

### Gate 2: Path Portability
- **Objective:** Guarantees test scripts and tooling execute seamlessly across team developer workstations, Docker containers, and CI pipelines.
- **Verification Rule:** Regex scans for machine-specific path roots (`/Users/`, `/home/`, `C:\`, `D:\`).
- **Remediation:** Replace absolute paths with dynamic workspace resolution (`Path(__file__).resolve().parent.parent` or `resolve_target_repo()`).

### Gate 3: Clean POM & Flat Architecture
- **Objective:** Enforces clean separation of concerns. Test scripts must contain solely business workflow actions, never DOM traversal.
- **Verification Rule:** Prohibits raw CSS selectors, XPaths, or `findTestObject` inside `tests/` or `Scripts/`. All UI operations must be delegated to methods on Page Classes extending `BasePage`.
- **Remediation:** Encapsulate locators and interaction logic inside dedicated Page Classes.

### Gate 4: AI Documentation & Anti-Drift Linter
- **Objective:** Prevents AI context drift where documentation refers to non-existent Page Classes or obsolete method signatures.
- **Verification Rule:** Extracts all documented Page Classes and methods from `PROJECT_AI_GUIDE.md` and verifies their physical AST existence in the codebase.
- **Remediation:** Run `python3 tools/lint/lint_ai_docs.py` to identify drifts, then re-index via `python3 tools/core/repo_map.py`.

### Gate 5: Temporary Files Blacklist
- **Objective:** Maintains git hygiene and prevents polluting repositories with binary dumps or local IDE caches.
- **Verification Rule:** Scans for prohibited extensions: `*.tmp`, `*.dump`, `*.log`, `*.orig`, `*.bak`, `.ruff_cache/`, `.mypy_cache/`.
- **Remediation:** Add unignored patterns to `.gitignore` and delete temporary files.

### Gate 6: Credential Security Sentinel
- **Objective:** Prevents enterprise credential leaks (API tokens, database connection strings, private keys).
- **Verification Rule:** High-entropy regex scanner detecting AWS secret keys, Bearer tokens, private RSA keys, and hardcoded passwords.
- **Remediation:** Move credentials to environment variables or `.env` (ensuring `.env` is listed in `.gitignore`).

### Gate 7: Static Defect & Fake-Pass Sentinel
- **Objective:** Eliminates "fake passes" created by AI code generation (tests that pass trivially without asserting anything).
- **Verification Rule:**
  - Flags tests containing 0 assertions.
  - Flags empty catch blocks (`except Exception: pass`) swallowing failure exceptions.
  - Flags hardcoded sleeps (`sleep(5000)`, `Thread.sleep(5000)`).
  - Flags unawaited Playwright assertions (`expect(el).toBeVisible()` without `await`).
- **Remediation:** Add meaningful assertions; replace sleeps with smart waits (`waitForLoadState('networkidle')`, element visibility checks).

### Gate 8: Assertion Sensitivity & Syntactic Mutation Sentinel
- **Objective:** Guarantees assertions are sensitive enough to catch real defects, not tautological (always-true) expressions.
- **Verification Rule:** Injects syntactic mutations (reversing comparison operators `==` to `!=`, swapping boolean constants, altering return values). Requires Mutation Score >= 80%.
- **Remediation:** Run `python3 tools/lint/micro_mutator.py --strict` to inspect surviving mutants and tighten test assertions.

### Gate 9: Tier-2 Skill Routing & Collision Guard
- **Objective:** Prevents AI agent prompt confusion caused by overlapping skill trigger descriptions.
- **Verification Rule:** Computes pairwise cosine similarity between all skill `SKILL.md` description fields. Similarity must remain strictly < 0.75.
- **Remediation:** Differentiate skill descriptions using the standardized formula `[Function] + Use when [context]` (<= 350 characters).

### Gate 10: Performance & SLA Sentinel
- **Objective:** Prevents latency regressions, unbounded response degradation, or uncontained error bursts from merging or deploying across Backend, Web, and Mobile applications.
- **Verification Rule:**
  - **Backend & Web:** Detects and parses load testing artifacts in `Reports/perf/` (`.jtl`, `.csv`, `summary.json`). Enforces SLA thresholds (P95 $\le$ 500ms, P99 $\le$ 1000ms, Error Rate $\le$ 1.0%), returning Exit Code 1 on failure. Automatically yields `PASS (SKIPPED)` within < 1ms if no performance test artifacts exist in the project.
  - **Mobile (Android Vitals, iOS MetricKit & OWASP MASVS v2.1):** Evaluates `adb shell dumpsys gfxinfo` or mobile telemetry JSON against `synapse.config.json::performance.sla_profiles.mobile_app` (Cold Start `<= 2000ms`, Janky Frames `<= 5.0%`, Frozen Frames `<= 0.1%`, ANR `< 0.47%`, PSS RAM `<= 250 MB`) alongside structured static audits of `AndroidManifest.xml`, `network_security_config.xml`, and `Info.plist` via `synapse lab mobile-guard --audit-manifest <xml> --audit-network-config <nsc.xml> --audit-perf-report <gfxinfo.txt> --gate --json`.
- **Remediation:** Optimize slow endpoints, DB queries, or mobile startup/rendering paths, review thread/connection pooling, or adjust custom SLA thresholds in `synapse.config.json` to reflect project-specific capacity budgets.

### Gate 11: 15-Tier Token Reduction Architecture Sentinel
- **Objective:** Ensures all 15 token-efficiency and neuro-symbolic subsystems (KV-Cache Prefix Immutability, MCP Meta-Tool, AST Slicer/TOON, CodeAct, Macro Cache, Neuro-Symbolic Solver) remain operational across the Hub.
- **Verification Rule:** Executes [gate_11_token_reduction.py](../../tools/core/gates/gate_11_token_reduction.py) verifying 15/15 tiers in Hub mode (automatically yields `PASS (SKIPPED)` in Target client project mode).
- **Remediation:** Inspect the failing tier reported by `verify_all.py --mode hub` and restore the missing subsystem module or `AGENTS.md` prefix section.

---

## 🚀 Execution & CI/CD Integration

### Run Locally:
```bash
# Verify all 11 Gates on current repository
python3 tools/core/verify_all.py

# Verify target project from Hub (positional path)
python3 tools/core/verify_all.py /path/to/project

# Output as JUnit XML to stdout (redirect to file if needed)
python3 tools/core/verify_all.py --format junit > reports/dod_gates.xml
```

### GitHub Actions Pipeline (`.github/workflows/verify.yml`):
```yaml
name: Synapse Hub 11 DoD Quality Gates
on: [push, pull_request]

jobs:
  quality-gates:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: '3.11'
      - name: Run 11 Quality Gates
        run: python tools/core/verify_all.py --mode target
```
