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
| **Gate 3** | **Clean POM & Flat Architecture** | `DETERMINISTIC` | Test scripts & Page Classes | `tools/core/gates/gate_03_clean_pom.py` | 0 | Zero raw XPaths or CSS selectors in test scripts; Page Class inheritance depth $\le 1$ above `BasePage`. |
| **Gate 4** | **AI Documentation & Anti-Drift** | `DETERMINISTIC` | Entry Markdown docs & AST | `tools/lint/lint_ai_docs.py` | 0 | 0 hallucinated PageClasses; 0 broken relative Markdown links; 0 JSON/CLI schema drift in Hub mode. |
| **Gate 5** | **Temporary Files Blacklist** | `DETERMINISTIC` | Repository tree (recursive) | `tools/core/gates/gate_05_blacklist.py` | 0 | Zero temporary/dump artifacts (`*.tmp`, `*.bak`, `*.orig`, `*.dump`, `*_debug.txt`, `*.heapsnapshot`, `*.hprof`) and zero `@crumbs` (fail-closed). |
| **Gate 6** | **Credential & Secret Security** | `DETERMINISTIC` | All source/config files & unignored `.env` | `tools/core/gates/gate_06_credentials.py` | 0 | Zero plaintext passwords, API/cloud tokens, private keys, DB credential URIs, or high-entropy secret literals. |
| **Gate 7** | **Static Defect & Fake-Pass Sentinel** | `DETERMINISTIC` | All test dirs, tools & Hub pytest | `tools/lint/infer_linter.py` | 0 | Zero syntax/F821 errors, zero 0-assert tests, zero swallowed exceptions, zero hardcoded sleeps (>= 3000ms). |
| **Gate 8** | **Assertion Sensitivity (Mutation Score)** | `HEURISTIC_OR_LIVE` | Test assertions / changed tools | `tools/lint/micro_mutator.py` | 0 | Mutation kill score >= 80% (static mode logs `HEURISTIC_PASS`; live dynamic mutation via `--test-cmd`, `--changed-only`, or `--live-sample`). |
| **Gate 9** | **Skill Routing & Collision Guard** | `DETERMINISTIC` | Skill descriptions & lockfile | `tools/lint/skill_collision_guard.py` | 0 | Zero frontmatter schema errors, zero lockfile drift, and smooth TF-IDF cosine similarity < 0.75 across all skill pairs. |
| **Gate 10** | **Performance & SLA Sentinel** | `ARTIFACT_DEPENDENT` | `reports/perf/` (`.jtl`, `.csv`, `*k6*.json`, `summary.json`) | `tools/core/gates/gate_10_perf_sla.py` | 0 | Meets SLA budgets (P95 $\le$ 500ms, P99 $\le$ 1000ms, Error Rate $\le$ 1.0%, P95 regression $\le 15\%$); Target mode fails closed when absent; Hub mode yields `SKIPPED_NO_LOAD_ARTIFACT` (or `SKIPPED_STALE_FAST_MODE` in `--fast`). |
| **Gate 11** | **15-Tier Token Reduction Sentinel** | `MIXED_SIMULATION` | `AGENTS.md` & `tools/` subsystems | `tools/core/gates/gate_11_token_reduction.py` | 0 | Runs behavioral probes on 9 production-active tiers and inventories 6 `INFO / SIMULATION` tiers; auto-SKIPPED in `TARGET` mode. |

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
- **Objective:** Enforces clean separation of concerns and shallow inheritance. Test scripts must contain solely business workflow actions, never DOM traversal.
- **Verification Rule:** Prohibits raw CSS selectors, XPaths, Playwright semantic locators (unless `SYNAPSE_ALLOW_SEMANTIC_LOCATORS=1`), or `findTestObject` inside test scripts, strips multiline comments/docstrings, supports `--fast` scoped runs, and verifies Page Class inheritance depth $\le 1$ above `BasePage`.
- **Remediation:** Encapsulate locators and interaction logic inside dedicated Page Classes extending `BasePage` directly.

### Gate 4: AI Documentation & Anti-Drift Linter
- **Objective:** Prevents AI context drift where documentation or schemas diverge from the physical codebase.
- **Verification Rule:** Runs `lint_ai_docs.py` against repository docs/AST (plus `sync_schemas.py --check` and `cli_schema_sentinel.py --check` in Hub mode, all pinned to `cwd=repo_root`) and emits SARIF findings on drift.
- **Remediation:** Run `python3 tools/lint/lint_ai_docs.py` to identify drifts, then re-index via `python3 tools/core/repo_map.py`.

### Gate 5: Temporary Files Blacklist
- **Objective:** Maintains git hygiene and prevents polluting repositories with temporary dumps or leftover debug breadcrumbs.
- **Verification Rule:** Performs a pruned recursive scan for prohibited artifacts (`*.tmp`, `*.bak`, `*.orig`, `*.dump`, `*_debug.txt`, `debug_output.txt`, `.temp-*`, `*_tmp.db`, `temp_*.db`, `*.heapsnapshot`, `*.hprof`, `Reports/batch*.properties`, exempting `Reports/perf/` and `.synapse/heapsnapshots/`) and enforces fail-closed `@crumbs` verification via `tools/core/debug_crumbs.py`.
- **Remediation:** Delete temporary artifacts (or run `python3 tools/core/gates/gate_05_blacklist.py --clean`) and strip debug breadcrumbs via `python3 tools/core/debug_crumbs.py --strip`.

### Gate 6: Credential Security Sentinel
- **Objective:** Prevents enterprise credential leaks (API tokens, database connection URIs, private keys, and high-entropy secrets).
- **Verification Rule:** Scans source/config files plus `.pem`, `.key`, `.toml`, `.ini`, `.cfg`, `.xml`, and non-gitignored `.env*` files using curated token patterns (GitHub, AWS, Stripe, OpenAI, Anthropic, Slack, Google, JWT, Telegram, RSA/EC/DSA/OpenSSH private keys), non-placeholder DB credential URIs, polyglot env-fallback patterns, Katalon `Profiles/default.glbl` protection checks, and deterministic base-2 Shannon entropy scoring (`>= 4.2` bits/char for sensitive assignments).
- **Remediation:** Move credentials to environment variables or a gitignored `.env` file.

### Gate 7: Static Defect & Fake-Pass Sentinel
- **Objective:** Eliminates "fake passes" created by AI code generation (tests that pass trivially without asserting anything) and enforces AST/Ruff/regression integrity.
- **Verification Rule:**
  - Enforces Python AST & F821 integrity plus adaptive Ruff checks.
  - Scans **all** present target test directories (`Scripts/`, `tests/`, `test/`, `e2e/`, `specs/`, `cypress/`) via `infer_linter.py` for 0-assertion tests, swallowed exceptions, hardcoded sleeps (`>= 3000ms`), and unawaited Playwright assertions.
  - In Hub mode, validates version synchronization and executes Pytest across `--tier fast`, `--tier impact`, or full regression tiers.
- **Remediation:** Add meaningful assertions; replace hardcoded sleeps with web-first assertions (`expect(locator).toBeVisible()`) and bounded explicit event waits (`waitForURL`, `waitForResponse`).

### Gate 8: Assertion Sensitivity & Syntactic Mutation Sentinel
- **Objective:** Guarantees assertions are sensitive enough to catch real defects, not tautological (always-true) expressions.
- **Verification Rule:** Injects syntactic mutations (`==` to `!=`, boolean flips, boundary shifts). Requires Mutation Score >= 80%; static AST analysis emits `HEURISTIC_PASS` (`non_blocking: true`, `passed: false` per ADR-0022), while live dynamic execution via `--test-cmd`, `--changed-only`, or `--live-sample` yields strict `PASS`. Emits SARIF (`SYNAPSE008`) on failure.
- **Remediation:** Run `python3 tools/lint/micro_mutator.py --strict` to inspect surviving mutants and tighten test assertions.

### Gate 9: Tier-2 Skill Routing & Collision Guard
- **Objective:** Prevents AI agent prompt confusion caused by overlapping skill trigger descriptions or tampered skill lockfiles.
- **Verification Rule:** Validates Frontmatter schema and Markdown links (`validate_skills_schema.py --check-links`), computes pairwise smooth TF-IDF cosine similarity across all `SKILL.md` descriptions (strictly `< 0.75`), and verifies canonical `skills-lock.json` content hashes in Hub mode — all pinned to `cwd=repo_root` with SARIF findings on failure.
- **Remediation:** Differentiate skill descriptions using `[Function] + Use when [context]` (`<= 350` characters) and re-sync `skills-lock.json`.

### Gate 10: Performance & SLA Sentinel
- **Objective:** Prevents latency regressions, P99 tail spikes, or uncontained error bursts from merging or deploying.
- **Verification Rule:**
  - **Backend & Web Load Artifacts (`gate_10_perf_sla.py`):** Detects and parses Apache JMeter (`.jtl`, `*_results.csv`) and k6 (`*k6*.json`, `summary.json`) artifacts under `reports/perf/`, `Reports/perf/`, or `.synapse/perf/`. Enforces SLA budgets (P95 $\le$ 500ms, P99 $\le$ 1000ms, Error Rate $\le$ 1.0%, baseline P95 regression $\le$ 15%), rejects synthetic CPU microbenchmarks masquerading as HTTP load tests, and emits SARIF findings on breaches. Target mode is **fail-closed** when no load artifacts exist; Hub mode yields `SKIPPED_NO_LOAD_ARTIFACT` when absent and `SKIPPED_STALE_FAST_MODE` in `--fast` mode when only an earlier-commit loopback artifact is present (full Hub/CI mode remains fail-closed on commit mismatch).
  - **Mobile Audits (Standalone Companion CLI):** Mobile Vitals (`adb shell dumpsys gfxinfo`, iOS MetricKit) and manifest/network audits against `synapse.config.json::performance.sla_profiles.mobile_app` are executed via the companion CLI `synapse lab mobile-guard --audit-manifest <xml> --audit-network-config <nsc.xml> --audit-perf-report <gfxinfo.txt> --gate --json` rather than inside Gate 10's JTL/k6 parser.
- **Remediation:** Improve slow endpoints or DB queries, regenerate fresh commit-bound load artifacts via `tools/perf/benchmark_perf_runner.py`, or tune SLA thresholds in `synapse.config.json`.

### Gate 11: 15-Tier Token Reduction Architecture Sentinel
- **Objective:** Ensures the Hub's token-efficiency and neuro-symbolic subsystems remain operational.
- **Verification Rule:** Executes [gate_11_token_reduction.py](../../tools/core/gates/gate_11_token_reduction.py) in Hub mode: gates PASS/FAIL on behavioral probes across all **9 Production-Active Tiers** (Tiers 1–7, 10, 15) and inventories **6 Research/Simulation Tiers** (`[INFO / SIMULATION]`, Tiers 8, 9, 11–14). Automatically yields `SKIPPED` in Target client mode and emits SARIF findings on production tier failures.
- **Remediation:** Inspect the failing tier reported by `verify_all.py --mode hub` and restore the affected subsystem module or `AGENTS.md` prefix section.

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
