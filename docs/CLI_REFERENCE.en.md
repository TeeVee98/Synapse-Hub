<!-- AUTO-GENERATED FROM tools/core/cli_specs.json via cli_schema_sentinel.py --sync-cli-docs -->
# Synapse Hub CLI Reference & Cookbook

[🇻🇳 Tiếng Việt](CLI_REFERENCE.md) | [🇬🇧 English Edition](CLI_REFERENCE.en.md)

Auto-generated 100% from `tools/core/cli_specs.json` (Single Source of Truth). Install via `npm install -g @teevee98/synapse-hub` or `pip install synapse-hub`.

---

## 1. Surface Overview

### Command Inventory (184 Canonical Commands, 261 Names Including Aliases via `synapse-hub --help --all`)

- **Core CLI**: `15` commands (`lint, fix, verify, qa, mutate, distill, analyze, export-excel, scaffold-tc, mcp-serve, lsp, doctor, new, init, roi`)
- **Namespaces**: `hub` (`21`), `admin` (`28`), `eval` (`15`), `lab` (`98`)

---

## 2. Core CLI (Daily Workflows)

| Command | Engine | Summary | Example |
| :--- | :--- | :--- | :--- |
| `lint` | `native-js` | AST scan catching fake-passes (0 assert, try-catch swallow, hard sleeps) | `synapse-hub lint ./tests` |
| `fix` | `native-js` | Auto-fix common test defects (hard sleep, unawaited expect, swallowed catch) | `synapse-hub fix ./tests --dry-run` |
| `verify` | `python` | Execute 11 Quality Gates Definition of Done (DoD) verification | `synapse-hub verify` |
| `qa` | `python` | Plan tests, run pytest or Playwright, review evidence, record feedback and manage network sharing (Private default) | `synapse-hub qa plan tests --changed src/cart.py` |
| `mutate` | `python` | Syntactic micro-mutation testing measuring assertion sensitivity (Kill Score >= 80%) | `synapse-hub mutate ./tests --min-score 80` |
| `distill` | `python` | Distill and filter verbose CLI logs by 95 percent | `synapse-hub distill --file build.log` |
| `analyze` | `python` | Execute comprehensive project health & AST knowledge graph analysis | `synapse-hub analyze .` |
| `export-excel` | `python` | Export Markdown test cases to enterprise 12-column Excel (.xlsx) | `synapse-hub export-excel` |
| `scaffold-tc` | `python` | Transpile manual Markdown test cases into Clean POM Page Classes and specs | `synapse-hub scaffold-tc docs/TEST_CASES.md --out tests/e2e/` |
| `mcp-serve` | `python` | Start the JSON-RPC 2.0 stdio Model Context Protocol (MCP) server | `synapse-hub mcp-serve` |
| `lsp` | `python` | Start Universal QA Language Server (LSP 3.17 stdio for major IDEs) | `synapse-hub lsp --check-health --json` |
| `doctor` | `native-js` | Run environment diagnostic check (Node.js, Python, Git, Browsers) | `synapse-hub doctor --json` |
| `new` | `python` | Scaffold a new QA test project in 5 seconds | `synapse-hub new my-qa-suite --template playwright --profile starter` |
| `init` | `python` | Detect test framework, pick a QA profile, and generate a CI workflow | `synapse-hub init` |
| `roi` | `python` | Generate local Executive ROI Dashboard from git history (fake passes, sleeps) | `synapse-hub roi . --json` |
| `help` | `native-js` | Display CLI help and command search reference | `synapse-hub help --search flaky` |
| `set-lang` | `python` | Set and persist CLI interface language (en: English, vi: Vietnamese) | `synapse-hub set-lang en` |
| `version` | `native-js` | Show Hub version and catalog metadata | `synapse-hub version` |

---

## 3. Namespaces (`hub`, `admin`, `eval`, `lab`)

### 3.1 `synapse-hub hub <cmd>` — Hub Governance & Catalog

| Command | Domain | Engine | Summary | Example |
| :--- | :--- | :--- | :--- | :--- |
| `hub` | `hub` | `python` | Run Hub-internal governance, rules/catalog sync, skill validation & release tools | `synapse-hub hub --list` |
| `brain-index` | `hub` | `python` | Index a Markdown brain vault and validates [[wikilinks]] integrity | `synapse-hub hub brain-index --dir docs --dry-run --json` |
| `catalog` | `hub` | `python` | Generate machine-readable tools/TOOL_CATALOG.json and tool indexes | `synapse-hub hub catalog` |
| `check-version` | `hub` | `python` | Verify universal version synchronization across all files | `synapse-hub hub check-version` |
| `decision-log` | `hub` | `python` | Append to or audits per-run append-only decisions.tsv evidence trails | `synapse-hub hub decision-log --audit --json` |
| `distill-skill` | `hub` | `python` | Compress verbose skill instructions via dual-model distillation | `synapse-hub hub distill-skill skills/e2e-testing-patterns/SKILL.md` |
| `drift-check` | `hub` | `python` | Spec-to-Code Drift Check covering Deficit & Scope Drift | `synapse-hub hub drift-check --spec docs/SPEC.md --code tests/ --json` |
| `harvest` | `hub` | `python` | Harvest telemetry and synthesize Level 4 adaptive rule suggestions | `synapse-hub hub harvest --suggest --json` |
| `harvest-plan` | `hub` | `python` | Calibrate implementation plans and harvests architectural decisions | `synapse-hub hub harvest-plan --status --json` |
| `host-interop` | `hub` | `python` | Cross-host IDE interoperability verifier (Antigravity, Cursor, Claude Code) | `synapse-hub hub host-interop --json` |
| `lint-docs` | `hub` | `python` | Enforce structural conventions, prompt hygiene, and no-BOM across documentation | `synapse-hub hub lint-docs .` |
| `package-release` | `hub` | `python` | Package release archives and verify strict SHA256SUMS bijection | `synapse-hub hub package-release --output-dir dist --verify-checksums dist/SHA256SUMS` |
| `project-state` | `hub` | `python` | Evaluate repository maturity and quality health across 5 lifecycle stages | `synapse-hub hub project-state` |
| `publish` | `hub` | `python` | Run end-to-end publish pipeline (push main, tag, GitHub & NPM release) | `synapse-hub hub publish --dry-run` |
| `release` | `hub` | `python` | Run atomic release: bump version, verify 11 DoD gates, tag & push for NPM | `synapse-hub hub release patch --no-push` |
| `repo-map` | `hub` | `python` | Generate compact AST knowledge graphs of repository dependencies | `synapse-hub hub repo-map . --print` |
| `rules-router` | `hub` | `python` | Route progressive project rules within strict token budgets | `synapse-hub hub rules-router . --summary --json` |
| `skills` | `hub` | `python` | List, filter, and inspect AI agent skills and 4 core capability profiles | `synapse-hub hub skills --list-profiles` |
| `sync-rules` | `hub` | `python` | Synchronize AGENTS.md single source of truth across all AI IDE bridges | `synapse-hub hub sync-rules --check --json` |
| `sync-schemas` | `hub` | `python` | Synchronize JSON schemas into Python dataclasses and TypeScript definitions | `synapse-hub hub sync-schemas --check` |
| `validate-skills` | `hub` | `python` | Validate SKILL.md frontmatter, schema constraints, and triggers | `synapse-hub hub validate-skills --skills-dir skills --json` |
| `verify-author` | `hub` | `python` | Verify author attribution, provenance, and anti-tamper integrity | `synapse-hub hub verify-author` |

### 3.2 `synapse-hub admin <cmd>` — Workspace Lifecycle, Hooks & Memory

| Command | Domain | Engine | Summary | Example |
| :--- | :--- | :--- | :--- | :--- |
| `admin` | `admin` | `python` | Manage workspace setup, git hooks, worktrees, caches, memory & security ops | `synapse-hub admin --list` |
| `ast-cache` | `admin` | `python` | Manage and inspects AST dataflow cache for static analysis | `synapse-hub admin ast-cache --stats` |
| `cache-proxy` | `admin` | `python` | Assemble KV-cache tuned prompt payloads across AI providers | `synapse-hub admin cache-proxy --verify-prefix --json` |
| `capabilities` | `admin` | `python` | List installed command modules and project templates | `synapse-hub capabilities --json` |
| `clean` | `admin` | `python` | Clean build artifacts, __pycache__, and bytecode | `synapse-hub admin clean` |
| `completion` | `admin` | `python` | Generate shell autocompletion scripts (bash, zsh, fish, powershell) | `synapse-hub admin completion bash` |
| `daemon` | `admin` | `python` | Manage local CLI daemon or run CI batch commands in one warm process | `synapse-hub admin daemon start` |
| `db-sandbox` | `admin` | `python` | Ephemeral DB test container & transaction sandbox manager | `synapse-hub admin db-sandbox audit --db-path test.db --json` |
| `decouple-config` | `admin` | `python` | Decouple hardcoded URLs, credentials, and secrets into env profiles | `synapse-hub admin decouple-config ./tests --json` |
| `examples` | `admin` | `python` | Search and copy bundled example projects | `synapse-hub examples --search k6` |
| `grid` | `admin` | `python` | Inspect and configures Synapse Grid distributed test runner | `synapse-hub admin grid --workers 4 --json` |
| `knowledge-lake` | `admin` | `python` | Query and inspects Federated Knowledge Lake cross-project patterns | `synapse-hub admin knowledge-lake --query login --json` |
| `memory-os` | `admin` | `python` | Manage hierarchical persistent memory OS (Core, Recall, Archival SQLite) | `synapse-hub admin memory-os` |
| `onboard` | `admin` | `python` | Run guided interactive onboarding wizard tailored to your testing role | `synapse-hub admin onboard --role sdet --non-interactive --json` |
| `pre-commit` | `admin` | `python` | Enforce pre-commit architectural guard for BOM, secrets, and test naming | `synapse-hub admin pre-commit` |
| `pre-push` | `admin` | `python` | Multi-session audit & pre-push Quality Gate verifier | `synapse-hub admin pre-push --sessions 3 --strict` |
| `sandbox` | `admin` | `python` | Run reversible execution sandbox with filesystem checkpoints and rollbacks | `synapse-hub admin sandbox --status` |
| `schedule` | `admin` | `python` | Inspect scheduled QA tasks without launching background daemon loops | `synapse-hub admin schedule --json` |
| `security-ledger` | `admin` | `python` | Manage CSO Security Coverage Ledger and DAST/SAST audit tracking | `synapse-hub admin security-ledger summary --file docs/security_ledger.json` |
| `setup` | `admin` | `python` | Bootstrap target project in 1 click (AI guide, Git hook, AST map) | `synapse-hub admin setup --target . --dry-run` |
| `skill-vault` | `admin` | `python` | Manage local Skill Vault and reusable agent capabilities | `synapse-hub admin skill-vault --list` |
| `sync-hosts` | `admin` | `python` | Auto-detect and sync global rules, skills, and MCP config across AI IDEs | `synapse-hub sync-hosts` |
| `task-memory` | `admin` | `python` | Persist and resume cross-session task memory and findings | `synapse-hub admin task-memory verify --dir .` |
| `ui` | `admin` | `python` | Launch live interactive Web UI dashboard | `synapse-hub admin ui --port 8765 --no-browser` |
| `uninstall` | `admin` | `python` | Revert and remove files installed by setup in target project | `synapse-hub admin uninstall --target . --dry-run` |
| `update` | `admin` | `native-js` | Update Synapse Hub to the latest version from GitHub or NPM in 1 click | `synapse-hub admin update --check --json` |
| `upgrade` | `admin` | `python` | Preview host changes for the installed version | `synapse-hub upgrade --preview` |
| `welcome` | `admin` | `python` | Launch interactive visual landing page introducing Synapse Hub | `synapse-hub admin welcome --no-browser` |
| `worktree` | `admin` | `python` | Manage isolated Git worktrees for concurrent subagent test runs | `synapse-hub admin worktree list --json` |

### 3.3 `synapse-hub eval <cmd>` — Benchmarks, FPR & LLM/RAG Evals

| Command | Domain | Engine | Summary | Example |
| :--- | :--- | :--- | :--- | :--- |
| `eval` | `eval` | `python` | Run empirical benchmarks, FPR, LLM/RAG evaluation & AUT scoring harnesses | `synapse-hub eval --list` |
| `ai-eval` | `eval` | `python` | Evaluate RAG & LLM faithfulness, relevance & safety (offline heuristic) | `synapse-hub eval ai-eval --benchmark --json` |
| `assertion-optimizer` | `eval` | `python` | Tune test assertions via AST mutation & signatures (offline heuristic) | `synapse-hub eval assertion-optimizer signatures --json` |
| `aut-harness` | `eval` | `python` | Run deterministic AI agent regression harness (trajectory & guardrails) | `synapse-hub eval aut-harness --cassette tests/aut_cassette.json --json` |
| `benchmark-runner` | `eval` | `python` | Run headless performance benchmark suites against latency SLAs | `synapse-hub eval benchmark-runner --iterations 10 --json` |
| `benchmark-swarm` | `eval` | `python` | Profile token consumption, context rot, and latency across multi-agent swarms | `synapse-hub eval benchmark-swarm --no-write --json` |
| `canary` | `eval` | `python` | Run canary resilience benchmark | `synapse-hub eval canary --list` |
| `cove` | `eval` | `python` | Run Chain-of-Verification factual audit on Markdown (offline heuristic) | `synapse-hub eval cove --draft-file docs/SPEC.md --json` |
| `coverage` | `eval` | `python` | Aggregate unified test coverage and enforce line/branch floors | `synapse-hub eval coverage --check --json` |
| `discover` | `eval` | `python` | Analyze transcripts and discover missed compression opportunities offline | `synapse-hub eval discover --discover --files events.jsonl --json` |
| `fpr-bench` | `eval` | `python` | Run empirical real-world False-Positive Rate (FPR <= 5.0%) & latency benchmark | `synapse-hub eval fpr-bench --json` |
| `gym-eval` | `eval` | `python` | Evaluate web-agent DOM interaction success rates against benchmark suites | `synapse-hub eval gym-eval run-suite --headless` |
| `qa-bench` | `eval` | `python` | Evaluate tool calling accuracy and parameter conformance | `synapse-hub eval qa-bench --json` |
| `tmmi` | `eval` | `python` | Audit test process maturity against TMMi Level 1 to 5 framework | `synapse-hub eval tmmi --root . --json` |
| `tokens` | `eval` | `python` | Audit token usage and estimated API cost across Antigravity, Cursor, and Claude Code | `synapse-hub eval tokens --current` |
| `trend` | `eval` | `python` | Analyze historical quality trends and flakiness analytics | `synapse-hub eval trend --summary` |

### 3.4 `synapse-hub lab <cmd>` — Domain-Grouped QA Specialist Tools

| Command | Domain | Engine | Summary | Example |
| :--- | :--- | :--- | :--- | :--- |
| `lab` | `lab` | `python` | Run domain-grouped QA specialist tools (`lab --list --group <domain>`) | `synapse-hub lab --list --group security` |
| `aci` | `agent` | `python` | Inspect 40-50 line code windows and run surgical AST edits via ACI | `synapse-hub lab aci view-window --file tools/core/cli.py --start-line 1 --window-size 40 --json` |
| `agentless-patch` | `agent` | `python` | Generate deterministic 3-stage patches for localized test defects | `synapse-hub lab agentless-patch localize-error --error-log err.log` |
| `break-ui` | `agent` | `python` | Generate adversarial UI chaos tests for boundary and race conditions | `synapse-hub lab break-ui --category boundary --limit 5 --json` |
| `dag-heal` | `agent` | `python` | Parse and executes self-healing milestone DAG plans | `synapse-hub lab dag-heal --simulate-failure --json` |
| `debug` | `agent` | `python` | Run /debug root-cause triage (pinpoint, cache, flaky & auto-heal) | `synapse-hub lab debug --target-dir ./tests --json` |
| `event-stream` | `agent` | `python` | Replay engine recording action/observation timelines with SHA-256 hash chains | `synapse-hub lab event-stream verify-stream --stream .synapse/runtime/events.jsonl` |
| `flow` | `agent` | `python` | Compile and dry-runs deterministic Synapse Flow state graphs | `synapse-hub lab flow --json` |
| `fsm` | `agent` | `python` | Enforce Finite State Machine execution governance for agent swarms | `synapse-hub lab fsm status` |
| `humanize` | `agent` | `python` | Audit conversational natural tone and reduce technical jargon | `synapse-hub lab humanize --file README.md --json` |
| `lint-plan` | `agent` | `python` | Validate Markdown implementation plans against Spec-Driven AST anchors | `synapse-hub lab lint-plan --file .synapse/plans/sample.md --json` |
| `mcp` | `agent` | `python` | Start the JSON-RPC 2.0 stdio Model Context Protocol (MCP) server | `synapse-hub lab mcp` |
| `mcp-docx` | `agent` | `python` | Start the JSON-RPC 2.0 stdio MCP Word (.docx) server | `synapse-hub lab mcp-docx --index docs/` |
| `mcp-excel` | `agent` | `python` | Start the JSON-RPC 2.0 stdio MCP Excel server | `synapse-hub lab mcp-excel` |
| `meta-mcp` | `agent` | `python` | Start the Tier-2 Meta-Tool MCP server (supports --read-only-default) | `synapse-hub lab meta-mcp --read-only-default` |
| `observer` | `agent` | `python` | Log cognitive tradeoff insights and engineering learning records | `synapse-hub lab observer --diff --staged` |
| `plan-mutate` | `agent` | `python` | Run the 12-mutant mechanical plan mutation audit (Stage 4 Red-Teaming Sensor) | `synapse-hub lab plan-mutate --self-test --json` |
| `probe-flow` | `agent` | `python` | Probe end-to-end user journeys and identify unreachable DOM branches | `synapse-hub lab probe-flow --mode fast` |
| `reflexion` | `agent` | `python` | Run multi-trial episodic reflexion engine for complex test failures | `synapse-hub lab reflexion --test tests/login.spec.ts --max-trials 3` |
| `review` | `agent` | `python` | Senior developer quality & lean diff review (bugs, security, scale, tests, bloat) | `synapse-hub lab review . --staged --json` |
| `ship` | `agent` | `python` | Run /ship post-review DoD verification, debt/plan harvesting & safe ephemeral cleanup | `synapse-hub lab ship --dry-run` |
| `solo` | `agent` | `python` | Run single-agent /solo 4-pillar verification (red, green, mutation, purple) | `synapse-hub lab solo --status` |
| `som` | `agent` | `python` | Visual Set-of-Marks grounding on Canvas/GIS elements without DOM | `synapse-hub lab som --image screen.png --detect-only --json` |
| `super-plan` | `agent` | `python` | Run Spec-Driven Super-Plan pipeline (route, scaffold, validate, mutate) | `synapse-hub lab super-plan route --task "Harden login flow" --json` |
| `swarm-broker` | `agent` | `python` | Coordinate asynchronous Actor Model messaging and work sharding for agent swarms | `synapse-hub lab swarm-broker check-health` |
| `teamwork` | `agent` | `python` | Run /teamwork disjoint DAG validation, worktree setup & ActorQaBroker health check | `synapse-hub lab teamwork --check-health` |
| `analyze-newman` | `api` | `python` | Analyze Postman/Newman results, triage failures & enforce CI gates | `synapse-hub lab analyze-newman --sample --json` |
| `api-matrix` | `api` | `python` | Generate Positive, Boundary, and Negative test matrix from OpenAPI/Swagger | `synapse-hub lab api-matrix --sample --format json` |
| `contract-check` | `api` | `python` | Validate swarm data contracts and inter-agent payload schemas | `synapse-hub lab contract-check contracts/swarm.json` |
| `contract-drift` | `api` | `python` | Detect breaking API changes across OpenAPI / Swagger specs | `synapse-hub lab contract-drift --old v1.yaml --new v2.yaml --json` |
| `export-postman` | `api` | `python` | Export OpenAPI / Swagger / HAR to Postman Collection v2.1.0 with auto-asserts | `synapse-hub lab export-postman --sample --output collection.json` |
| `fuzz-api` | `api` | `python` | API fuzzing & chaos fault injection breaker | `synapse-hub lab fuzz-api --spec openapi.yaml --dry-run --json` |
| `fuzz-payloads` | `api` | `python` | Generate edge-case fuzzing payloads for API and UI boundary testing | `synapse-hub lab fuzz-payloads --category sqli --json` |
| `mock-shield` | `api` | `python` | Auto-generate Playwright network route mocks and stubs from OpenAPI specs | `synapse-hub lab mock-shield --list-presets` |
| `payment-sim` | `api` | `python` | Simulate payment gateways (Stripe, PayPal, VNPay) with 3DS challenges | `synapse-hub lab payment-sim --sample` |
| `traffic-convert` | `api` | `python` | Convert HAR network recordings into reproducible k6 load scenarios | `synapse-hub lab traffic-convert list` |
| `vcr` | `api` | `python` | Record and replay HTTP traffic cassettes for deterministic offline tests | `synapse-hub lab vcr list` |
| `cu` | `contrib` | `python` | Inspect, route, or run optional Computer Use commands (doctor, observe, run) | `agent-qa cu doctor --json` |
| `voice` | `contrib` | `python` | Check optional Vietnamese voice STT/VAD dependencies | `agent-qa voice listen --language vi --json` |
| `ci-hook` | `integrations` | `python` | CI/CD Silent Self-Healing Pipeline Hook & Automated PR Generator | `synapse-hub lab ci-hook --file tests/login.spec.ts --confidence 0.92` |
| `cldr` | `integrations` | `python` | Verify Unicode CLDR formatting and generate pseudo-localization strings | `synapse-hub lab cldr --pseudo "Save changes" --json` |
| `etl` | `integrations` | `python` | Audit data quality (ISO 25012) and reconcile ETL migrations (DAMA-DMBOK) | `synapse-hub lab etl --quality-audit --source data.csv --json` |
| `sync-jira` | `integrations` | `python` | Bidirectional sync with Jira / Xray / Zephyr (pull stories, push tests, create bugs) | `synapse-hub lab sync-jira test-conn --dry-run` |
| `tms-sync` | `integrations` | `python` | Bi-directional Test Management System (TMS) sync bridge | `synapse-hub lab tms-sync export --plan-key QA-101 --json` |
| `analyze-jtl` | `perf` | `python` | Analyze JMeter .jtl results, evaluate P90/P95/P99 SLA, and enforce CI/CD Quality Gate | `synapse-hub lab analyze-jtl --sample --json` |
| `chaos-probe` | `perf` | `python` | Inject network and DOM faults to test UI/API resilience SLAs | `synapse-hub lab chaos-probe --sample` |
| `correlate-telemetry` | `perf` | `python` | Correlate Client-Side JMeter latency with Server-Side APM CPU/RAM/DB telemetry | `synapse-hub lab correlate-telemetry --sample --json` |
| `generate-jmx` | `perf` | `python` | Generate Apache JMeter 5.x load test plans (.jmx) from API specs | `synapse-hub lab generate-jmx --spec openapi.yaml --vus 20 --duration 60 --output load.jmx` |
| `heap-leak` | `perf` | `python` | Detect client-side JS heap growth leaks and detached DOM nodes | `synapse-hub lab heap-leak --t0 snap0.heapsnapshot --t1 snap1.heapsnapshot --json` |
| `observability` | `perf` | `python` | Verify OpenTelemetry distributed traces and service signals for APIs | `synapse-hub lab observability --sample` |
| `slow-tests` | `perf` | `python` | Analyze test execution times and profile bottlenecks from JUnit XML | `synapse-hub lab slow-tests --report reports/junit.xml --top 10 --json` |
| `checklist` | `qa` | `python` | Query 25-field validation checklist & resilience invariants on demand | `synapse-hub lab checklist --list` |
| `generate-tc` | `qa` | `python` | Compile natural language user stories into Clean POM test cases | `synapse-hub lab generate-tc --story docs/STORY.md --out tests/` |
| `gherkin` | `qa` | `python` | Compile Gherkin .feature files into test matrix, IR & coverage gaps | `synapse-hub lab gherkin ./features --json` |
| `interview-story` | `qa` | `python` | Detect ambiguity in user stories and acceptance criteria via Pocock Grilling | `synapse-hub lab interview-story --story "As a user, I want fast login" --json` |
| `lookup-tc` | `qa` | `python` | Search test cases by ID, tag, priority, or flow | `synapse-hub lab lookup-tc login` |
| `lookup-xpath` | `qa` | `python` | Query cached resilient XPath & AOM locators | `synapse-hub lab lookup-xpath submit` |
| `manual` | `qa` | `python` | Run /manual BRD audit, 25-field checklist query, RTM check & bilingual spec mutation | `synapse-hub lab manual --fields email` |
| `pairwise` | `qa` | `python` | Generate constraint-aware pairwise and feature-driven web/mobile/desktop compatibility matrices with sprint slicing, config emit, and lightweight reports | `synapse-hub lab pairwise --params '{"browser":["chrome","firefox"],"os":["win","mac"]}' --json` |
| `review-spec` | `qa` | `python` | Stress-test specifications and user stories with zero-context checks | `synapse-hub lab review-spec docs/SPEC.md --json` |
| `tot-test` | `qa` | `python` | Generate Tree-of-Thoughts exploratory test charters (offline heuristic) | `synapse-hub lab tot-test expand-story --story-file docs/STORY.md` |
| `verify-manual` | `qa` | `python` | Execute Triple-Filter linter on manual test cases (ISO 29119-3 & Golden Ratio) | `synapse-hub lab verify-manual --audit-all` |
| `allure` | `report` | `python` | Generate unified Allure HTML test execution reports | `synapse-hub lab allure --results-dir allure-results --report-dir allure-report` |
| `dashboard` | `report` | `python` | Generate standalone executive HTML project health dashboard | `synapse-hub lab dashboard . --output reports/DASHBOARD.html` |
| `debt` | `report` | `python` | Harvest shortcut: comments into a tracked technical debt ledger | `synapse-hub lab debt . --json` |
| `diagram` | `report` | `python` | Generate Mermaid/SVG test architecture and workflow diagrams | `synapse-hub lab diagram --type architecture --output docs/arch.mmd` |
| `harvest-journey` | `report` | `python` | Cluster production telemetry events into Clean POM journey suites | `synapse-hub lab harvest-journey --events-file events.json --json` |
| `report-bug` | `report` | `python` | Auto-generate enterprise Jira/Markdown Bug Ticket with RCA | `synapse-hub lab report-bug --test-id TC-001 --title "Login timeout" --format markdown` |
| `report-summary` | `report` | `python` | Aggregate multi-suite test execution results into executive summaries | `synapse-hub lab report-summary reports/junit.xml --project-name Synapse` |
| `slides` | `report` | `python` | Export executive briefing slide decks and HTML presentations | `synapse-hub lab slides --input reports/summary.md --output reports/deck.html` |
| `asvs` | `security` | `python` | Verify security controls against OWASP ASVS 4.0.3 checklist suite | `synapse-hub lab asvs --level 2 --json` |
| `compliance` | `security` | `python` | Audit GDPR, PCI-DSS v4.0 PAN/CVV leaks, and ISO 15489 records retention | `synapse-hub lab compliance --scan-file ./tests/fixtures.ts --json` |
| `cvss` | `security` | `python` | Calculate CVSS v3.1/v4.0 vulnerability scores and severity ratings | `synapse-hub lab cvss "CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:H/A:H" --json` |
| `pentest-guard` | `security` | `python` | Pentest scope validation & dynamic firewall guard | `synapse-hub lab pentest-guard --validate-url https://staging.example.com --json` |
| `safety-check` | `security` | `python` | Validate action safety firewall and blast radius containment | `synapse-hub lab safety-check --history` |
| `sbom` | `security` | `python` | Generate CycloneDX / SPDX Software Bill of Materials (SBOM) | `synapse-hub lab sbom --repo-root . --output reports/sbom.json` |
| `security-scan` | `security` | `python` | Scan dependencies and codebase for CVEs and secret leaks | `synapse-hub lab security-scan --json` |
| `skill-guard` | `security` | `python` | Detect Tier-2 skill routing collisions and semantic overlaps | `synapse-hub lab skill-guard --dir skills --json` |
| `skillspector` | `security` | `python` | Audit AI skills & MCP configs against 71 prompt injection vectors | `synapse-hub lab skillspector --scan-skills --format json` |
| `vpat` | `security` | `python` | Generate Section 508 & EN 301 549 VPAT accessibility conformance reports | `synapse-hub lab vpat --input audit.html --format md` |
| `wcag-audit` | `security` | `python` | Audit WCAG 2.2 accessibility conformance and contrast ratios | `synapse-hub lab wcag-audit ./dist` |
| `auto-heal` | `test` | `python` | Automated test locator repair (Reflexion K=3) using AOM contextual diff | `synapse-hub lab auto-heal ./tests --aom` |
| `canvas-diff` | `test` | `python` | HTML5 Canvas visual regression diffing & blank check | `synapse-hub lab canvas-diff check-blank current.png` |
| `flaky` | `test` | `python` | Detect flaky tests and manage quarantine lifecycle | `synapse-hub lab flaky --reports reports/junit.xml --json` |
| `heal` | `test` | `python` | Query, learn, or record-failed into semantic memory cache | `synapse-hub lab heal stats` |
| `heal-pr` | `test` | `python` | Calculate self-healing confidence and generate Git PR draft | `synapse-hub lab heal-pr --json` |
| `impact` | `test` | `python` | Analyze code change impact using AST Knowledge Graph | `synapse-hub lab impact --git-diff --json` |
| `migrate` | `test` | `python` | Migrate legacy test suites (Katalon/Cypress) to modern Playwright | `synapse-hub lab migrate --src ./cypress --dest ./playwright-tests --target playwright-ts` |
| `mobile-guard` | `test` | `python` | Audit mobile apps for OWASP MASVS v2.1 security, Vitals/MetricKit SLA & tap targets | `synapse-hub lab mobile-guard --sample --json` |
| `omni-scan` | `test` | `python` | Scan repository and build polyglot test inventory (0-token) | `synapse-hub lab omni-scan . --json` |
| `pinpoint-failure` | `test` | `python` | Parse JUnit XML and locate exact failing line in 0.1s | `synapse-hub lab pinpoint-failure reports/junit.xml` |
| `shard` | `test` | `python` | Balance parallel CI/CD test execution using duration-balanced bin-packing | `synapse-hub lab shard ./tests --shards 4 --json` |
| `slice` | `test` | `python` | Slice AST-aware micro-context (<100 tokens) for a file or git diff | `synapse-hub lab slice tools/core/cli.py --skeleton-only` |
| `trace-data-flow` | `test` | `python` | Trace test data lifecycles to detect DB leaks and missing teardowns | `synapse-hub lab trace-data-flow ./tests` |
| `trace2pom` | `test` | `python` | Convert Playwright traces or DevTools recordings to Clean POM suites | `synapse-hub lab trace2pom --input trace.zip --target playwright-ts --json` |
| `transpile` | `test` | `python` | Zero-token polyglot test transpilation across Playwright, Cypress, Selenium | `synapse-hub lab transpile tests/login.cy.js --to playwright-ts --out pages/` |
| `validate-groovy` | `test` | `python` | Pre-check Groovy scripts & keywords syntax balance | `synapse-hub lab validate-groovy ./Scripts` |
| `visual-mask` | `test` | `python` | Generate visual masking and anti-flake animation blockers | `synapse-hub lab visual-mask --playwright-snippet` |
| `watch` | `test` | `python` | Real-Time incremental watch mode & test engineering HUD (< 100ms feedback) | `synapse-hub lab watch ./tests --once` |

---

## 4. Quick Cookbook Recipes

- **Lint test suites for fake passes and hard sleeps**: `synapse-hub lint ./tests`
- **Initialize a project with stack detection & CI workflow**: `synapse-hub init --ci github`
- **Inspect Executive ROI from local git commit history**: `synapse-hub roi . --out reports/ROI_DASHBOARD.html`
- **Discover specialist commands by domain or keyword**: `synapse-hub help --search flaky`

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

---

## 6. Standard Exit Codes

| Exit Code | Meaning | Typical Scenarios |
| :--- | :--- | :--- |
| `0` | Success | Command completed cleanly; all quality gates or checks passed. |
| `1` | Quality / Runtime Failure | Critical lint/gate defects found, mutation score below threshold, or execution failed. |
| `2` | Usage / Configuration Error | Unknown command or invalid flag, missing target files (`NO_ELIGIBLE_FILES`), invalid config, or missing optional Python extras. |

---

## 7. Environment Variables

| Variable | Values | Behavior |
| :--- | :--- | :--- |
| `SYNAPSE_LANG` | `en` \| `vi` | Override CLI interface language for the current session. |
| `SYNAPSE_OFFLINE` / `AGENT_QA_OFFLINE` | `1` \| `true` | Force 100% air-gapped offline mode (disable network update checks and external LLM calls). |
| `SYNAPSE_QUIET` | `1` | Suppress non-essential banners and alias migration hints. |
| `SYNAPSE_NON_INTERACTIVE` | `1` | Disable interactive terminal prompts and wizards (recommended in CI). |
| `SYNAPSE_NO_ALIAS_HINT` | `1` | Silence stderr migration hints when invoking `legacy_compat` aliases. |
| `SYNAPSE_CONFIG_PATH` | `<path>` | Override path used to persist or read CLI language configuration. |
| `NO_COLOR` | any | Disable ANSI color escape sequences across stdout and stderr (per no-color.org). |
| `FORCE_COLOR` | `1` \| `true` | Force ANSI color output even when stdout/stderr is not a TTY. |
| `NO_UPDATE_NOTIFIER` | `1` \| `true` | Disable background update checks and update notices. |
