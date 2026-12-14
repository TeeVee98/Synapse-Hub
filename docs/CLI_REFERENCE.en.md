<!-- AUTO-GENERATED FROM tools/core/cli_specs.json via cli_schema_sentinel.py --sync-cli-docs -->
# Synapse-Hub CLI Reference & Cookbook

[🇻🇳 Tiếng Việt](CLI_REFERENCE.md) | [🇬🇧 English Edition](CLI_REFERENCE.en.md)

Auto-generated directly from `tools/core/cli_specs.json` (Single Source of Truth). Install via `npm install -g @teevee98/synapse-hub` or `pip install synapse-hub`.

---

## 1. Surface Overview

### Command Inventory (173 Canonical Commands, 250 Names Including Aliases via `synapse-hub --help --all`)

- **Core CLI**: `14` commands (`lint, fix, verify, mutate, distill, analyze, export-excel, scaffold-tc, mcp-serve, lsp, doctor, new, init, roi`)
- **Namespaces**: `hub` (`20`), `admin` (`23`), `eval` (`14`), `lab` (`95`)

---

## 2. Core CLI (Daily Workflows)

| Command | Engine | Summary | Example |
| :--- | :--- | :--- | :--- |
| `lint` | `native-js` | AST scan catching fake-passes (0 assert, try-catch swallow, hard sleeps) | `synapse-hub lint ./tests` |
| `fix` | `native-js` | Auto-fix common test defects (hard sleep, unawaited expect, swallowed catch) | `synapse-hub fix ./tests --dry-run` |
| `verify` | `python` | Execute 11 Quality Gates Definition of Done (DoD) verification | `synapse-hub verify` |
| `mutate` | `python` | Syntactic micro-mutation testing measuring assertion sensitivity (Kill Score >= 80%) | `synapse-hub mutate ./tests --min-score 80` |
| `distill` | `python` | Distill and filter verbose CLI logs by 95 percent | `synapse-hub distill --file build.log` |
| `analyze` | `python` | Execute comprehensive project health & AST knowledge graph analysis | `synapse-hub analyze .` |
| `export-excel` | `python` | Export Markdown test cases to enterprise 12-column Excel (.xlsx) | `synapse-hub export-excel` |
| `scaffold-tc` | `python` | Transpile manual Markdown test cases into Clean POM Page Classes and specs | `synapse-hub scaffold-tc docs/TEST_CASES.md --out tests/e2e/` |
| `mcp-serve` | `python` | Start the JSON-RPC 2.0 stdio Model Context Protocol (MCP) server | `synapse-hub mcp-serve` |
| `lsp` | `python` | Start the JSON-RPC 2.0 stdio Universal QA Language Server (JetBrains, Neovim, VS Code) | `synapse-hub lsp --check-health --json` |
| `doctor` | `native-js` | Run 1-click diagnostic check of environment (Node.js, Python, Git, Browsers) | `synapse-hub doctor --json` |
| `new` | `python` | Scaffold a new QA test project in 5 seconds | `synapse-hub new my-qa-suite --template playwright --profile starter` |
| `init` | `python` | Interactive setup wizard: auto-detects Playwright/Pytest/Cypress/Katalon, suggests profile & generates CI workflow | `synapse-hub init` |
| `roi` | `python` | 100% local Executive ROI Dashboard: fake passes blocked, hard sleeps removed & secret leaks prevented from git history | `synapse-hub roi . --json` |
| `help` | `native-js` | Display CLI help and command search reference | `synapse-hub help --help` |
| `set-lang` | `python` | Set and persist CLI interface language (en: English, vi: Vietnamese) | `synapse-hub set-lang --help` |
| `version` | `native-js` | Show Hub version and catalog metadata | `synapse-hub version --help` |

---

## 3. Namespaces (`hub`, `admin`, `eval`, `lab`)

### 3.1 `synapse-hub hub <cmd>` — Hub Governance & Catalog

| Command | Domain | Engine | Summary | Example |
| :--- | :--- | :--- | :--- | :--- |
| `hub` | `hub` | `python` | Hub-internal governance, rules/catalog sync, skill validation & release commands | `synapse-hub hub --list` |
| `brain-index` | `hub` | `python` | Indexes a Markdown brain vault and validates [[wikilinks]] integrity | `synapse-hub hub brain-index --help` |
| `catalog` | `hub` | `python` | Generates machine-readable tools/TOOL_CATALOG.json and tool indexes | `synapse-hub hub catalog --help` |
| `check-version` | `hub` | `python` | Verify universal version synchronization across all files | `synapse-hub hub check-version --help` |
| `decision-log` | `hub` | `python` | Appends to or audits per-run append-only decisions.tsv evidence trails | `synapse-hub hub decision-log --help` |
| `distill-skill` | `hub` | `python` | Dual-model skill distillation compressing verbose instructions | `synapse-hub hub distill-skill --help` |
| `drift-check` | `hub` | `python` | Spec-to-Code Drift Sentinel checking Deficit & Scope Drift | `synapse-hub hub drift-check --help` |
| `harvest` | `hub` | `python` | Harvest telemetry and synthesize Level 4 adaptive rule suggestions | `synapse-hub hub harvest --help` |
| `harvest-plan` | `hub` | `python` | Calibrates implementation plans and harvests architectural decisions | `synapse-hub hub harvest-plan --help` |
| `host-interop` | `hub` | `python` | Cross-host IDE interoperability verifier (Antigravity, Cursor, Claude Code) | `synapse-hub hub host-interop --help` |
| `lint-docs` | `hub` | `python` | Enforces structural conventions, prompt hygiene, and no-BOM across documentation | `synapse-hub hub lint-docs --help` |
| `project-state` | `hub` | `python` | Evaluates repository maturity and quality health across 5 lifecycle stages | `synapse-hub hub project-state --help` |
| `publish` | `hub` | `python` | 1-Click end-to-end publish pipeline: push main, git tag, create release, GitHub package & NPM publish | `synapse-hub hub publish --help` |
| `release` | `hub` | `python` | 1-Click atomic release: bump version across all targets, verify DoD gates, git tag & push for NPM | `synapse-hub hub release --help` |
| `repo-map` | `hub` | `python` | Generates compact AST knowledge graphs of repository dependencies | `synapse-hub hub repo-map --help` |
| `rules-router` | `hub` | `python` | Progressive Rules Router & Token Optimizer | `synapse-hub hub rules-router --help` |
| `skills` | `hub` | `python` | List, filter, and inspect AI agent skills and 4 core capability profiles | `synapse-hub hub skills --help` |
| `sync-rules` | `hub` | `python` | Synchronize AGENTS.md single source of truth across all AI IDE bridges | `synapse-hub hub sync-rules --help` |
| `sync-schemas` | `hub` | `python` | Synchronize JSON schemas into Python dataclasses and TypeScript definitions | `synapse-hub hub sync-schemas --help` |
| `validate-skills` | `hub` | `python` | Validates SKILL.md frontmatter, schema constraints, and triggers | `synapse-hub hub validate-skills --help` |
| `verify-author` | `hub` | `python` | Verify author attribution, provenance, and anti-tamper integrity | `synapse-hub hub verify-author --help` |

### 3.2 `synapse-hub admin <cmd>` — Workspace Lifecycle, Hooks & Memory

| Command | Domain | Engine | Summary | Example |
| :--- | :--- | :--- | :--- | :--- |
| `admin` | `admin` | `python` | Workspace setup, git hooks, worktrees, caches, memory & security ledger ops | `synapse-hub admin --list` |
| `ast-cache` | `admin` | `python` | Manages and inspects AST dataflow cache for static analysis | `synapse-hub admin ast-cache --help` |
| `cache-proxy` | `admin` | `python` | Assembles KV-cache optimized prompt payloads across AI providers | `synapse-hub admin cache-proxy --help` |
| `clean` | `admin` | `python` | Clean build artifacts, __pycache__, and bytecode | `synapse-hub admin clean --help` |
| `db-sandbox` | `admin` | `python` | Ephemeral DB test container & transaction sandbox manager | `synapse-hub admin db-sandbox --help` |
| `decouple-config` | `admin` | `python` | Decouple hardcoded URLs, credentials, and secrets into env profiles | `synapse-hub admin decouple-config --help` |
| `grid` | `admin` | `python` | Inspects and configures Synapse Grid distributed test runner | `synapse-hub admin grid --help` |
| `knowledge-lake` | `admin` | `python` | Queries and inspects Federated Knowledge Lake cross-project patterns | `synapse-hub admin knowledge-lake --help` |
| `memory-os` | `admin` | `python` | Hierarchical persistent memory OS (Core, Recall, Archival SQLite) | `synapse-hub admin memory-os --help` |
| `onboard` | `admin` | `python` | Run guided interactive onboarding wizard tailored to your testing role | `synapse-hub admin onboard --help` |
| `pre-commit` | `admin` | `python` | Pre-commit architectural guard enforcing BOM, secrets, and test naming | `synapse-hub admin pre-commit --help` |
| `pre-push` | `admin` | `python` | Multi-session audit & pre-push Quality Gate verifier | `synapse-hub admin pre-push --help` |
| `sandbox` | `admin` | `python` | Reversible execution sandbox with automatic filesystem checkpointing and rollbacks | `synapse-hub admin sandbox --help` |
| `schedule` | `admin` | `python` | Inspects scheduled QA tasks without launching background daemon loops | `synapse-hub admin schedule --help` |
| `security-ledger` | `admin` | `python` | CSO Security Coverage Ledger & DAST/SAST audit tracker | `synapse-hub admin security-ledger --help` |
| `setup` | `admin` | `python` | Autonomous 1-click bootstrap of target project (AI guide, Git hook, AST map) | `synapse-hub admin setup --help` |
| `skill-vault` | `admin` | `python` | Skill Vault & local agent capabilities manager | `synapse-hub admin skill-vault --help` |
| `sync-hosts` | `admin` | `python` | Auto-detect and synchronize global rules, skills, and MCP config across installed AI hosts (Codex, Antigravity, Claude, Cursor, Windsurf) | `synapse-hub sync-hosts` |
| `task-memory` | `admin` | `python` | Cross-session task memory persistence and resumption manager | `synapse-hub admin task-memory --help` |
| `ui` | `admin` | `python` | Launch real-time Interactive Mission Control Web UI dashboard | `synapse-hub admin ui --help` |
| `uninstall` | `admin` | `python` | Revert and remove files installed by setup in target project | `synapse-hub admin uninstall --help` |
| `update` | `admin` | `native-js` | 1-Click update Synapse-Hub to latest version from GitHub/NPM | `synapse-hub admin update --help` |
| `welcome` | `admin` | `python` | Launch interactive visual landing page introducing Synapse Hub | `synapse-hub admin welcome --help` |
| `worktree` | `admin` | `python` | Isolated Git worktree manager for concurrent subagent test runs | `synapse-hub admin worktree --help` |

### 3.3 `synapse-hub eval <cmd>` — Benchmarks, FPR & LLM/RAG Evals

| Command | Domain | Engine | Summary | Example |
| :--- | :--- | :--- | :--- | :--- |
| `eval` | `eval` | `python` | Empirical benchmarks, FPR, LLM/RAG evaluation, AUT harness & scoring | `synapse-hub eval --list` |
| `ai-eval` | `eval` | `python` | [Offline Heuristic] Evaluate RAG & LLMs for hallucinations, relevance, and safety (NIST AI RMF) | `synapse-hub eval ai-eval --help` |
| `assertion-optimizer` | `eval` | `python` | [Offline Heuristic] Unified assertion tuning & optimization engine (AST Mutation / Typed Signatures) | `synapse-hub eval assertion-optimizer --help` |
| `aut-harness` | `eval` | `python` | Deterministic AI Agent-Under-Test (AUT) regression harness (trajectory, injection guardrails, budgets) | `synapse-hub eval aut-harness --help` |
| `benchmark-runner` | `eval` | `python` | Headless execution runner for performance benchmark suites | `synapse-hub eval benchmark-runner --help` |
| `benchmark-swarm` | `eval` | `python` | Profiles token consumption, context rot, and latency across multi-agent swarms | `synapse-hub eval benchmark-swarm --help` |
| `canary` | `eval` | `python` | Run autonomous canary resilience benchmark | `synapse-hub eval canary --help` |
| `cove` | `eval` | `python` | [Offline Heuristic] Runs Chain-of-Verification (CoVe) factual audit on a markdown draft | `synapse-hub eval cove --help` |
| `coverage` | `eval` | `python` | Consolidated test coverage aggregator and visual reporter | `synapse-hub eval coverage --help` |
| `fpr-bench` | `eval` | `python` | Run empirical real-world False-Positive Rate (FPR <= 5.0%) & latency benchmark | `synapse-hub eval fpr-bench --help` |
| `gym-eval` | `eval` | `python` | Web-agent benchmark evaluator measuring DOM interaction success rates | `synapse-hub eval gym-eval --help` |
| `qa-bench` | `eval` | `python` | Evaluate autonomous tool calling accuracy and parameter conformance | `synapse-hub eval qa-bench --help` |
| `tmmi` | `eval` | `python` | Audit test process maturity against TMMi Level 1 to 5 framework | `synapse-hub eval tmmi --help` |
| `tokens` | `eval` | `python` | Audit token usage and estimated API cost across Antigravity, Cursor, and Claude Code | `synapse-hub eval tokens --help` |
| `trend` | `eval` | `python` | Historical Quality Trend & Flakiness Analytics Engine | `synapse-hub eval trend --help` |

### 3.4 `synapse-hub lab <cmd>` — Domain-Grouped QA Specialist Tools

| Command | Domain | Engine | Summary | Example |
| :--- | :--- | :--- | :--- | :--- |
| `lab` | `lab` | `python` | Domain-grouped QA specialist commands (`lab --list --group <qa\|test\|api\|perf\|security\|agent\|report\|integrations>`) | `synapse-hub lab --list --group security` |
| `aci` | `agent` | `python` | Agent-Computer Interface providing 40-50 line code windows and AST linting | `synapse-hub lab aci --help` |
| `agentless-patch` | `agent` | `python` | Deterministic 3-stage patch generator for localized test defects | `synapse-hub lab agentless-patch --help` |
| `break-ui` | `agent` | `python` | Adversarial UI chaos generator creating boundary and race condition tests | `synapse-hub lab break-ui --help` |
| `dag-heal` | `agent` | `python` | Parses and executes self-healing milestone DAG plans | `synapse-hub lab dag-heal --help` |
| `debug` | `agent` | `python` | Run /debug root-cause triage across pinpoint_failure, cache_resolver, flaky_detector & auto_heal | `synapse-hub lab debug --help` |
| `event-stream` | `agent` | `python` | Replay engine recording action/observation timelines with SHA-256 hash chains | `synapse-hub lab event-stream --help` |
| `flow` | `agent` | `python` | Compiles and dry-runs deterministic Synapse Flow state graphs | `synapse-hub lab flow --help` |
| `fsm` | `agent` | `python` | Finite State Machine execution governor for agent swarms | `synapse-hub lab fsm --help` |
| `humanize` | `agent` | `python` | Linter for conversational natural tone and jargon reduction | `synapse-hub lab humanize --help` |
| `lint-plan` | `agent` | `python` | Validate Markdown implementation plans against Spec-Driven Planning pillars & AST anchors | `synapse-hub lab lint-plan --help` |
| `mcp` | `agent` | `python` | Start the JSON-RPC 2.0 stdio Model Context Protocol (MCP) server | `synapse-hub lab mcp --help` |
| `mcp-docx` | `agent` | `python` | Start the JSON-RPC 2.0 stdio MCP Word (.docx) server | `synapse-hub lab mcp-docx --help` |
| `mcp-excel` | `agent` | `python` | Start the JSON-RPC 2.0 stdio MCP Excel server | `synapse-hub lab mcp-excel --help` |
| `observer` | `agent` | `python` | Cognitive observer logging tradeoff insights and learning records | `synapse-hub lab observer --help` |
| `plan-mutate` | `agent` | `python` | Execute the 12-mutant mechanical plan mutation audit (Stage 4 Red-Teaming Sensor) | `synapse-hub lab plan-mutate --help` |
| `probe-flow` | `agent` | `python` | Probe end-to-end user journeys and identify unreachable DOM branches | `synapse-hub lab probe-flow --help` |
| `reflexion` | `agent` | `python` | Multi-trial episodic reflexion engine for complex test failures | `synapse-hub lab reflexion --help` |
| `review` | `agent` | `python` | Senior developer quality & lean diff review (bugs, security, scale, tests, bloat) | `synapse-hub lab review --help` |
| `ship` | `agent` | `python` | Run /ship post-review DoD verification, debt/plan harvesting & safe ephemeral cleanup | `synapse-hub lab ship --help` |
| `solo` | `agent` | `python` | Run Single-Agent /solo 4-pillar verification (--red, --green, --mutation, --purple, --from-plan) | `synapse-hub lab solo --help` |
| `som` | `agent` | `python` | Visual Set-of-Marks grounding on Canvas/GIS elements without DOM | `synapse-hub lab som --help` |
| `super-plan` | `agent` | `python` | Run the Spec-Driven Super-Plan pipeline (route, ambiguity-check, scaffold, validate, mutate, calibrate, run-pipeline) | `synapse-hub lab super-plan --help` |
| `swarm-broker` | `agent` | `python` | Asynchronous Actor Model message broker and work sharding coordinator | `synapse-hub lab swarm-broker --help` |
| `teamwork` | `agent` | `python` | Run /teamwork disjoint DAG validation, worktree setup & ActorQaBroker health check | `synapse-hub lab teamwork --help` |
| `analyze-newman` | `api` | `python` | Analyze Postman / Newman test results, triage failed assertions, and enforce CI/CD Quality Gate | `synapse-hub lab analyze-newman --help` |
| `api-matrix` | `api` | `python` | Generate Positive, Boundary, and Negative test matrix from OpenAPI/Swagger | `synapse-hub lab api-matrix --help` |
| `contract-check` | `api` | `python` | Swarm data contract and schema validation engine | `synapse-hub lab contract-check --help` |
| `contract-drift` | `api` | `python` | Detect breaking API changes across OpenAPI / Swagger specs | `synapse-hub lab contract-drift --help` |
| `export-postman` | `api` | `python` | Export OpenAPI / Swagger / HAR to Postman Collection v2.1.0 with auto-asserts | `synapse-hub lab export-postman --help` |
| `fuzz-api` | `api` | `python` | Autonomous API fuzzing & chaos fault injection breaker | `synapse-hub lab fuzz-api --help` |
| `fuzz-payloads` | `api` | `python` | Generates edge-case fuzzing payloads for API and UI boundary testing | `synapse-hub lab fuzz-payloads --help` |
| `mock-shield` | `api` | `python` | Auto-generate Playwright network route mocks and stubs from OpenAPI specs | `synapse-hub lab mock-shield --help` |
| `payment-sim` | `api` | `python` | Mock payment gateway simulator (Stripe, PayPal, VNPay) with 3DS challenge | `synapse-hub lab payment-sim --help` |
| `traffic-convert` | `api` | `python` | Converts HAR network recordings into reproducible k6 load scenarios | `synapse-hub lab traffic-convert --help` |
| `vcr` | `api` | `python` | HTTP traffic recording & session playback converter (VCR) | `synapse-hub lab vcr --help` |
| `ci-hook` | `integrations` | `python` | CI/CD Silent Self-Healing Pipeline Hook & Automated PR Generator | `synapse-hub lab ci-hook --help` |
| `cldr` | `integrations` | `python` | Verify Unicode CLDR formatting and generate pseudo-localization strings | `synapse-hub lab cldr --help` |
| `etl` | `integrations` | `python` | Audit data quality (ISO 25012) and reconcile ETL migrations (DAMA-DMBOK) | `synapse-hub lab etl --help` |
| `sync-jira` | `integrations` | `python` | Bidirectional sync with Jira / Xray / Zephyr (pull stories, push tests, create bugs) | `synapse-hub lab sync-jira --help` |
| `tms-sync` | `integrations` | `python` | Bi-directional Test Management System (TMS) sync bridge | `synapse-hub lab tms-sync --help` |
| `analyze-jtl` | `perf` | `python` | Analyze JMeter .jtl results, evaluate P90/P95/P99 SLA, and enforce CI/CD Quality Gate | `synapse-hub lab analyze-jtl --help` |
| `chaos-probe` | `perf` | `python` | Fault injection probe testing UI/API resilience against network and DOM delays | `synapse-hub lab chaos-probe --help` |
| `correlate-telemetry` | `perf` | `python` | Correlate Client-Side JMeter latency with Server-Side APM CPU/RAM/DB telemetry | `synapse-hub lab correlate-telemetry --help` |
| `generate-jmx` | `perf` | `python` | Generate Apache JMeter 5.x Test Plan XML (.jmx) with JMeter 360 Enterprise Capabilities | `synapse-hub lab generate-jmx --help` |
| `heap-leak` | `perf` | `python` | Detect client-side JS heap growth leaks and detached DOM nodes | `synapse-hub lab heap-leak --help` |
| `observability` | `perf` | `python` | OpenTelemetry and distributed trace assertion harness for API transactions | `synapse-hub lab observability --help` |
| `slow-tests` | `perf` | `python` | Analyze test execution times and profile bottlenecks from JUnit XML | `synapse-hub lab slow-tests --help` |
| `checklist` | `qa` | `python` | Query 25-field validation checklist & resilience invariants on demand | `synapse-hub lab checklist --help` |
| `generate-tc` | `qa` | `python` | Compile natural language user stories into Clean POM test cases | `synapse-hub lab generate-tc --help` |
| `gherkin` | `qa` | `python` | Compile Gherkin .feature files into test matrix, Universal IR and coverage-gap report (0-token) | `synapse-hub lab gherkin --help` |
| `interview-story` | `qa` | `python` | Pocock Grilling ambiguity detector for user stories and acceptance criteria | `synapse-hub lab interview-story --help` |
| `lookup-tc` | `qa` | `python` | Search test cases by ID, tag, priority, or flow | `synapse-hub lab lookup-tc --help` |
| `lookup-xpath` | `qa` | `python` | Query cached resilient XPath & AOM locators | `synapse-hub lab lookup-xpath --help` |
| `manual` | `qa` | `python` | Run /manual BRD audit, 25-field checklist query, RTM check & bilingual spec mutation | `synapse-hub lab manual --help` |
| `pairwise` | `qa` | `python` | Combinatorial pairwise test matrix generator | `synapse-hub lab pairwise --help` |
| `review-spec` | `qa` | `python` | Zero-context stress-test for specifications and user stories (Elephant-Goldfish Model) | `synapse-hub lab review-spec --help` |
| `tot-test` | `qa` | `python` | [Offline Heuristic] Tree-of-Thoughts exploratory test charter and hypothesis generator | `synapse-hub lab tot-test --help` |
| `verify-manual` | `qa` | `python` | Execute Triple-Filter linter on manual test cases (ISO 29119-3 & Golden Ratio) | `synapse-hub lab verify-manual --help` |
| `allure` | `report` | `python` | Consolidated Allure HTML test execution report generator | `synapse-hub lab allure --help` |
| `dashboard` | `report` | `python` | Generate standalone executive HTML project health dashboard | `synapse-hub lab dashboard --help` |
| `debt` | `report` | `python` | Harvest shortcut: comments into a tracked technical debt ledger | `synapse-hub lab debt --help` |
| `diagram` | `report` | `python` | Generate Mermaid/SVG test architecture and workflow diagrams | `synapse-hub lab diagram --help` |
| `harvest-journey` | `report` | `python` | Clusters production telemetry events into Clean POM journey suites | `synapse-hub lab harvest-journey --help` |
| `report-bug` | `report` | `python` | Auto-generate enterprise Jira/Markdown Bug Ticket with RCA | `synapse-hub lab report-bug --help` |
| `report-summary` | `report` | `python` | Aggregate multi-suite test execution results into executive summaries | `synapse-hub lab report-summary --help` |
| `slides` | `report` | `python` | Slide Deck executive briefing & HTML presentation exporter | `synapse-hub lab slides --help` |
| `asvs` | `security` | `python` | OWASP ASVS 4.0.3 security verification engine & checklist suite | `synapse-hub lab asvs --help` |
| `compliance` | `security` | `python` | Audit GDPR, PCI-DSS v4.0 PAN/CVV leaks, and ISO 15489 records retention | `synapse-hub lab compliance --help` |
| `cvss` | `security` | `python` | Calculate CVSS v3.1/v4.0 vulnerability scores and severity ratings | `synapse-hub lab cvss --help` |
| `pentest-guard` | `security` | `python` | Pentest scope validation & dynamic firewall guard | `synapse-hub lab pentest-guard --help` |
| `safety-check` | `security` | `python` | Action Safety Firewall & Blast Radius Containment | `synapse-hub lab safety-check --help` |
| `sbom` | `security` | `python` | CycloneDX / SPDX Software Bill of Materials (SBOM) generator | `synapse-hub lab sbom --help` |
| `security-scan` | `security` | `python` | Multi-layer dependency and secret security scanner | `synapse-hub lab security-scan --help` |
| `skill-guard` | `security` | `python` | Tier-2 skill routing and semantic collision detection engine | `synapse-hub lab skill-guard --help` |
| `skillspector` | `security` | `python` | AI Agent Skill & MCP Security Sentinel (71 prompt injection vectors, NVIDIA SkillSpector spec) | `synapse-hub lab skillspector --help` |
| `vpat` | `security` | `python` | Generate Section 508 & EN 301 549 VPAT accessibility conformance reports | `synapse-hub lab vpat --help` |
| `wcag-audit` | `security` | `python` | Audit WCAG 2.2 accessibility conformance and contrast ratios | `synapse-hub lab wcag-audit --help` |
| `auto-heal` | `test` | `python` | Autonomous test self-healing (Reflexion K=3) using AOM contextual diff | `synapse-hub lab auto-heal --help` |
| `canvas-diff` | `test` | `python` | HTML5 Canvas visual regression diffing & blank check | `synapse-hub lab canvas-diff --help` |
| `flaky` | `test` | `python` | Detect flaky tests and manage quarantine lifecycle | `synapse-hub lab flaky --help` |
| `heal` | `test` | `python` | Query, learn, or record-failed into semantic memory cache | `synapse-hub lab heal --help` |
| `heal-pr` | `test` | `python` | Calculate self-healing confidence and generate Git PR draft | `synapse-hub lab heal-pr --help` |
| `impact` | `test` | `python` | Analyze code change impact using AST Knowledge Graph | `synapse-hub lab impact --help` |
| `migrate` | `test` | `python` | Autonomous suite migration from legacy (Katalon/Cypress) to modern Playwright | `synapse-hub lab migrate --help` |
| `mobile-guard` | `test` | `python` | Mobile QA sentinel for OWASP MASVS v2.1 security audits, Android Vitals / iOS MetricKit performance SLA, and HIG/Material tap targets | `synapse-hub lab mobile-guard --sample --json` |
| `omni-scan` | `test` | `python` | Scan repository and build polyglot test inventory (0-token) | `synapse-hub lab omni-scan --help` |
| `pinpoint-failure` | `test` | `python` | Parse JUnit XML and locate exact failing line in 0.1s | `synapse-hub lab pinpoint-failure --help` |
| `shard` | `test` | `python` | Balance parallel CI/CD test execution using duration-balanced bin-packing | `synapse-hub lab shard --help` |
| `slice` | `test` | `python` | Slice AST-aware micro-context (<100 tokens) for a file or git diff | `synapse-hub lab slice --help` |
| `trace-data-flow` | `test` | `python` | Trace test data lifecycles to detect DB leaks and missing teardowns | `synapse-hub lab trace-data-flow --help` |
| `trace2pom` | `test` | `python` | Converts Playwright trace (.zip) or DevTools Recorder JSON into sanitized Clean POM suites | `synapse-hub lab trace2pom --help` |
| `transpile` | `test` | `python` | Zero-token polyglot test transpilation across Playwright, Cypress, Selenium | `synapse-hub lab transpile --help` |
| `validate-groovy` | `test` | `python` | Pre-check Groovy scripts & keywords syntax balance | `synapse-hub lab validate-groovy --help` |
| `visual-mask` | `test` | `python` | Smart Visual Masking & Anti-Flake Animation Blocker | `synapse-hub lab visual-mask --help` |
| `watch` | `test` | `python` | Real-Time incremental watch mode & test engineering HUD (< 100ms feedback) | `synapse-hub lab watch --help` |

---

## 4. Quick Cookbook Recipes

- **Lint and auto-fix test defects**: `synapse-hub lint ./tests && synapse-hub fix ./tests --dry-run`
- **Initialize a project with stack detection & CI workflow**: `synapse-hub init --ci github`
- **Inspect Executive ROI from local git commit history**: `synapse-hub roi . --out reports/ROI_DASHBOARD.html`
- **Discover specialist commands by domain or keyword**: `synapse-hub help --search flaky && synapse-hub lab --list --group security`

---

## 5. Legacy & Convenience Alias Index (1:1 Mapping)

| Alias | Canonical Command | Namespace | Alias Policy |
| :--- | :--- | :--- | :--- |
| `swe-aci` | `aci` | `lab` | `legacy_compat` |
| `agentless` | `agentless-patch` | `lab` | `legacy_compat` |
| `generate-allure` | `allure` | `lab` | `legacy_compat` |
| `assert-opt` | `assertion-optimizer` | `eval` | `legacy_compat` |
| `cache-ast` | `ast-cache` | `admin` | `legacy_compat` |
| `agent-aut` | `aut-harness` | `eval` | `legacy_compat` |
| `perf-runner` | `benchmark-runner` | `eval` | `legacy_compat` |
| `swarm-bench` | `benchmark-swarm` | `eval` | `legacy_compat` |
| `ui-chaos` | `break-ui` | `lab` | `legacy_compat` |
| `gen-catalog` | `catalog` | `hub` | `legacy_compat` |
| `tool-catalog` | `catalog` | `hub` | `legacy_compat` |
| `chaos` | `chaos-probe` | `lab` | `legacy_compat` |
| `swarm-contract` | `contract-check` | `lab` | `legacy_compat` |
| `cov-report` | `coverage` | `eval` | `legacy_compat` |
| `sandbox-db` | `db-sandbox` | `admin` | `legacy_compat` |
| `harvest-debt` | `debt` | `lab` | `legacy_compat` |
| `architecture-diagram` | `diagram` | `lab` | `legacy_compat` |
| `skill-distill` | `distill-skill` | `hub` | `legacy_compat` |
| `qa-events` | `event-stream` | `lab` | `legacy_compat` |
| `fsm-guard` | `fsm` | `lab` | `legacy_compat` |
| `payloads` | `fuzz-payloads` | `lab` | `legacy_compat` |
| `browsergym` | `gym-eval` | `eval` | `legacy_compat` |
| `adaptive-rules` | `harvest` | `hub` | `legacy_compat` |
| `rule-harvester` | `harvest` | `hub` | `legacy_compat` |
| `leak-check` | `heap-leak` | `lab` | `legacy_compat` |
| `memory-leak` | `heap-leak` | `lab` | `legacy_compat` |
| `check-host` | `host-interop` | `hub` | `legacy_compat` |
| `humanize-lint` | `humanize` | `lab` | `legacy_compat` |
| `init-config` | `init` | `core` | `convenience` |
| `interview` | `interview-story` | `lab` | `legacy_compat` |
| `doc-lint` | `lint-docs` | `hub` | `legacy_compat` |
| `qa-memory` | `memory-os` | `admin` | `legacy_compat` |
| `mobile-sentinel` | `mobile-guard` | `lab` | `legacy_compat` |
| `otel-tester` | `observability` | `lab` | `legacy_compat` |
| `synapse-observer` | `observer` | `lab` | `legacy_compat` |
| `all-pairs` | `pairwise` | `lab` | `legacy_compat` |
| `payment-simulator` | `payment-sim` | `lab` | `legacy_compat` |
| `pentest` | `pentest-guard` | `lab` | `legacy_compat` |
| `scope-guard` | `pentest-guard` | `lab` | `legacy_compat` |
| `commit-guard` | `pre-commit` | `admin` | `legacy_compat` |
| `guard-push` | `pre-push` | `admin` | `legacy_compat` |
| `flow-probe` | `probe-flow` | `lab` | `legacy_compat` |
| `pstate` | `project-state` | `hub` | `legacy_compat` |
| `hub-push` | `publish` | `hub` | `legacy_compat` |
| `push-hub` | `publish` | `hub` | `legacy_compat` |
| `bench-tool` | `qa-bench` | `eval` | `legacy_compat` |
| `auto-reflexion` | `reflexion` | `lab` | `legacy_compat` |
| `ast-map` | `repo-map` | `hub` | `legacy_compat` |
| `test-summary` | `report-summary` | `lab` | `legacy_compat` |
| `code-review` | `review` | `lab` | `legacy_compat` |
| `route-rules` | `rules-router` | `hub` | `legacy_compat` |
| `rev-sandbox` | `sandbox` | `admin` | `legacy_compat` |
| `cyclonedx` | `sbom` | `lab` | `legacy_compat` |
| `cso-ledger` | `security-ledger` | `admin` | `legacy_compat` |
| `sec-scan` | `security-scan` | `lab` | `legacy_compat` |
| `lang` | `set-lang` | `core` | `convenience` |
| `collision-guard` | `skill-guard` | `lab` | `legacy_compat` |
| `vault` | `skill-vault` | `admin` | `legacy_compat` |
| `list-skills` | `skills` | `hub` | `legacy_compat` |
| `profiles` | `skills` | `hub` | `legacy_compat` |
| `context-slice` | `slice` | `lab` | `legacy_compat` |
| `export-slides` | `slides` | `lab` | `legacy_compat` |
| `slow-profiler` | `slow-tests` | `lab` | `legacy_compat` |
| `slowest-tests` | `slow-tests` | `lab` | `legacy_compat` |
| `qa-broker` | `swarm-broker` | `lab` | `legacy_compat` |
| `jira` | `sync-jira` | `lab` | `legacy_compat` |
| `jira-sync` | `sync-jira` | `lab` | `legacy_compat` |
| `task-mem` | `task-memory` | `admin` | `legacy_compat` |
| `tms-bridge` | `tms-sync` | `lab` | `legacy_compat` |
| `tot-exploratory` | `tot-test` | `lab` | `legacy_compat` |
| `trace-to-pom` | `trace2pom` | `lab` | `legacy_compat` |
| `har-to-k6` | `traffic-convert` | `lab` | `legacy_compat` |
| `history` | `trend` | `eval` | `legacy_compat` |
| `trends` | `trend` | `eval` | `legacy_compat` |
| `check-skills` | `validate-skills` | `hub` | `legacy_compat` |
| `traffic-converter` | `vcr` | `lab` | `legacy_compat` |
| `git-worktree` | `worktree` | `admin` | `legacy_compat` |
