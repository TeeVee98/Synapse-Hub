# Synapse Hub — Tooling Ecosystem Catalog & Runbook

> **Audience:** QA Engineers, Autonomous AI Agents (Lead Orchestrator, POM-Crafter, Test-Runner, Failure-Analyst, Quality-Gatekeeper).
> **Total Tools Cataloged:** `166` | **Stable:** `160` | **Experimental:** `6`
> **Profiles:** Core: `81` | Optional: `79` | Experimental: `6`

## 1. Priority workflows

- synapse-hub lint ./tests — Detect missing assertions and hard sleeps.
- synapse-hub verify . — Run the quality gates.
- synapse-hub distill --file ci.log — Summarize test failures.
- synapse-hub init — Configure a project and its CI workflow.
- synapse-hub export-excel cases.md -o cases.xlsx — Export test cases with openpyxl.
- synapse-hub solo --status — Inspect the /solo verification workflow.
- **VS Code Extension**. Open QA Sentinel Toolkit to lint, verify or export test cases. Docs: https://marketplace.visualstudio.com/items?itemName=Teevee98.synapse-hub-vscode
- **GitHub Action SARIF**. Set format to sarif and upload-sarif to true for code scanning. Docs: https://teevee98.github.io/Synapse-Hub/guide/ci-cd-integration

## 2. Script inventory

Use `synapse-hub help --search <term>` to find specialist commands. Deprecated entry points remain available for existing scripts.

| Command | Category | Owner Role | Profile | Status | Risk Level | Description |
|---|---|:---:|:---:|:---:|:---:|---|
| `python tools/api/_openapi_parser.py` | **API & Contract Testing** | `orchestrator` | `core` | 🟢 Stable | `read_only` | tools/api/_openapi_parser.py — Shared OpenAPI & Swagger Specification Parser |
| `python tools/core/adapters.py` | **Core Orchestration & Platform** | `orchestrator` | `core` | 🟢 Stable | `read_only` | tools/core/adapters.py — Unified Memory Bus Bridges & Adapters |
| `python tools/lint/agent_canary.py` | **Quality Gates & Linters** | `orchestrator` | `optional` | 🟢 Stable | `read_only` | ENTERPRISE AUTONOMOUS AGENT Canary & Mutation Testing Arena |
| `python tools/heal/agentless_patcher.py` | **Failure Autopsy & Healing** | `orchestrator` | `optional` | 🟢 Stable | `read_only` | Agentless 3-Stage Deterministic Patcher (OpenAutoCoder Agentless Pattern) |
| `python tools/lint/ai_eval_sentinel.py` | **Quality Gates & Linters** | `orchestrator` | `core` | 🟢 Stable | `read_only` | tools/lint/ai_eval_sentinel.py — Enterprise RAG & LLM Evaluation Sentinel (NIST AI RMF & ISO 42001) |
| `python tools/core/analyze_project.py` | **Quality Gates** | `quality-gatekeeper` | `core` | 🟢 Stable | `read_only` | Full health audit analyzing environment, POM structure, and Quality Gates. |
| `python tools/api/api_drift_sentinel.py` | **API & Contract Testing** | `api-engineer` | `core` | 🟢 Stable | `read_only` | Detects contract drift and breaking schema mutations against OpenAPI specifications. |
| `python tools/api/api_fuzzer.py` | **API & Contract Testing** | `orchestrator` | `optional` | 🟢 Stable | `read_only` | Enterprise Autonomous API Fuzzing & Chaos Breaker |
| `python tools/heal/assertion_optimizer.py` | **Failure Autopsy & Healing** | `orchestrator` | `experimental` | 🟡 Exp | `read_only` | tools/heal/assertion_optimizer.py — Unified Assertion Optimization & Tuning Suite |
| `python tools/heal/ast_assertion_optimizer.py` | **Failure Autopsy & Healing** | `orchestrator` | `optional` | 🟢 Stable | `read_only` | AST-Directed Assertion Optimizer (Syntactic Mutation Feedback Loop) |
| `python tools/context/ast_cache.py` | **Context & AST Intelligence** | `orchestrator` | `optional` | 🟢 Stable | `read_only` | tools/context/ast_cache.py — AST Dataflow Pre-Validation Cache (Boost B3) |
| `python tools/security/asvs_auditor.py` | **Security** | `orchestrator` | `optional` | 🟢 Stable | `read_only` | tools/security/asvs_auditor.py — OWASP Application Security Verification Standard (ASVS 4.0.3) Engine |
| `python tools/core/author_integrity.py` | **Core Orchestration & Platform** | `orchestrator` | `core` | 🟢 Stable | `read_only` | tools/core/author_integrity.py — Author Attribution & Repository Provenance Guard |
| `python tools/heal/auto_heal.py` | **Failure Autopsy & Healing** | `failure-analyst` | `core` | 🟢 Stable | `modifying` | Closed-loop locator self-healing engine matching broken selectors against DOM/AOM. |
| `python tools/heal/auto_heal_reflexion.py` | **Failure Autopsy & Healing** | `orchestrator` | `core` | 🟢 Stable | `modifying` | Multi-Trial Episodic Reflexion Loop for Autonomous Healing (Noah Shinn / Reflexion Pattern) |
| `python tools/orchestration/autogen_qa_broker.py` | **Orchestration** | `orchestrator` | `core` | 🟢 Stable | `read_only` | Asynchronous Actor QA Message Broker (Microsoft AutoGen v0.4+ Pattern) |
| `python tools/perf/benchmark_perf_runner.py` | **Performance Testing** | `orchestrator` | `core` | 🟢 Stable | `read_only` | tools/perf/benchmark_perf_runner.py — Synthetic Local Performance Benchmark Runner |
| `python tools/context/benchmark_swarm_context.py` | **Benchmarking** | `orchestrator` | `experimental` | 🟡 Exp | `read_only` | Empirical context token reduction benchmark harness proving >= 40% savings. |
| `python tools/core/bm25_retriever.py` | **Core Orchestration & Platform** | `orchestrator` | `core` | 🟢 Stable | `read_only` | tools/core/bm25_retriever.py — Zero-Dependency Pure Python BM25 Knowledge Retriever |
| `python tools/design/break_ui_generator.py` | **Spec-Driven Design & UI** | `orchestrator` | `optional` | 🟢 Stable | `read_only` | tools/design/break_ui_generator.py — Edge-Case UI Stress Testing Data Generator |
| `python tools/orchestration/browsergym_eval.py` | **Orchestration** | `orchestrator` | `experimental` | 🟡 Exp | `read_only` | BrowserGym Web Agent Benchmark Harness (BrowserGym / WebArena Pattern) |
| `python tools/report/bug_reporter.py` | **Reporting & Analytics** | `orchestrator` | `optional` | 🟢 Stable | `read_only` | Auto-Bug Reporter & Root Cause Analysis (RCA) Ticket Generator |
| `python tools/hub/bump_version.py` | **Auxiliary Utilities** | `orchestrator` | `core` | 🟢 Stable | `modifying` | tools/hub/bump_version.py — Atomic Universal Version Bumper for Synapse Hub |
| `python tools/core/cache_resolver.py` | **Core Orchestration & Platform** | `orchestrator` | `core` | 🟢 Stable | `read_only` | Universal Local Semantic Memory Cache & Self-Healing Resolver |
| `python tools/perf/chaos_resilience_probe.py` | **Performance Testing** | `orchestrator` | `optional` | 🟢 Stable | `read_only` | tools/perf/chaos_resilience_probe.py — Enterprise Chaos Engineering & Reliability Sentinel |
| `python tools/core/check_env.py` | **Core Orchestration & Platform** | `orchestrator` | `core` | 🟢 Stable | `read_only` | Enterprise Automation - Environment & Onboarding Diagnostic Tool |
| `python tools/hub/check_version_sync.py` | **Auxiliary Utilities** | `orchestrator` | `core` | 🟢 Stable | `modifying` | tools/hub/check_version_sync.py — Version Synchronization Sentinel for Synapse Hub |
| `python tools/heal/ci_healing_hook.py` | **Failure Autopsy & Healing** | `orchestrator` | `optional` | 🟢 Stable | `read_only` | CI/CD Silent Self-Healing Pipeline Hook |
| `python tools/report/ci_summary_generator.py` | **Reporting & Analytics** | `orchestrator` | `optional` | 🟢 Stable | `modifying` | Summarize required test suites and release evidence for CI. |
| `python tools/core/circuit_breaker.py` | **Core Orchestration & Platform** | `orchestrator` | `core` | 🟢 Stable | `read_only` | Synapse Hub — In-Flight Token Circuit Breaker & Model Cascade Engine |
| `python tools/contrib/cldr_l10n_verifier.py` | **Enterprise Extensions** | `orchestrator` | `optional` | 🟢 Stable | `read_only` | tools/contrib/cldr_l10n_verifier.py — Enterprise Unicode CLDR & L10n/I18n Verification Engine |
| `python tools/core/cli.py` | **Core Orchestration & Platform** | `orchestrator` | `core` | 🟢 Stable | `read_only` | Enterprise Agent-QA CLI Entrypoint |
| `python tools/core/cli_runtime.py` | **Core Orchestration & Platform** | `orchestrator` | `core` | 🟢 Stable | `read_only` | Shared CLI Runtime Utilities for Synapse-Hub Tools |
| `python tools/hub/config_decoupler.py` | **Auxiliary Utilities** | `orchestrator` | `optional` | 🟢 Stable | `read_only` | Environment & Secret Decoupling Engine |
| `python tools/context/content_store.py` | **Context & AST Intelligence** | `orchestrator` | `core` | 🟢 Stable | `read_only` | tools/context/content_store.py — Dual-Index SQLite FTS5 Content Store. |
| `python tools/context/context_slicer.py` | **Context & AST Intelligence** | `orchestrator` | `core` | 🟢 Stable | `read_only` | tools/context/context_slicer.py — Tier 3 AST-Aware Micro-Context & Skeleton Slicer |
| `python tools/api/contract_validator.py` | **API & Contract Testing** | `orchestrator` | `optional` | 🟢 Stable | `read_only` | Swarm Data Contract Validator (Single Front-Door Integrity Guard) |
| `python tools/hub/count_tokens.py` | **Auxiliary Utilities** | `orchestrator` | `optional` | 🟢 Stable | `read_only` | Cross-Platform Token & Cost Auditor (Synapse-Hub) |
| `python tools/report/coverage_reporter.py` | **Reporting & Analytics** | `orchestrator` | `optional` | 🟢 Stable | `read_only` | tools/report/coverage_reporter.py — Standardized Coverage Metrics & Roadmap Evaluator |
| `python tools/security/cvss_calculator.py` | **Security** | `orchestrator` | `core` | 🟢 Stable | `read_only` | tools/security/cvss_calculator.py — Enterprise Common Vulnerability Scoring System Engine |
| `python tools/contrib/dashboard_generator.py` | **Enterprise Extensions** | `orchestrator` | `optional` | 🟢 Stable | `read_only` | tools/contrib/dashboard_generator.py — Standalone One-Page Enterprise QA HTML Dashboard |
| `python tools/hub/db_sandbox.py` | **Sandboxing & Isolation** | `failure-analyst` | `optional` | 🟢 Stable | `modifying` | Database state isolation sentinel with granular consent-governed snapshot and purge capabilities. |
| `python tools/core/debt_harvester.py` | **Core Orchestration & Platform** | `orchestrator` | `core` | 🟢 Stable | `read_only` | tools/core/debt_harvester.py — Technical Debt & Shortcut Harvester |
| `python tools/contrib/diagram_architect.py` | **Enterprise Extensions** | `orchestrator` | `optional` | 🟢 Stable | `read_only` | tools/contrib/diagram_architect.py — Standalone Self-Contained SVG & HTML Diagram Builder |
| `python tools/core/distill_log.py` | **Core Orchestration & Platform** | `orchestrator` | `core` | 🟢 Stable | `read_only` | tools/core/distill_log.py — Enterprise Multi-Framework Log Distiller (Token & Failure Sentinel) |
| `python tools/hub/distill_skill.py` | **Auxiliary Utilities** | `orchestrator` | `optional` | 🟢 Stable | `read_only` | tools/hub/distill_skill.py — Dual-Skill Distillation Engine |
| `python tools/api/e2e_flow_prober.py` | **API & Contract Testing** | `orchestrator` | `optional` | 🟢 Stable | `read_only` | Enterprise E2E Flow Prober & XPath Crawler Dispatcher (Cross-Platform) |
| `python tools/contrib/etl_data_reconciler.py` | **Enterprise Extensions** | `orchestrator` | `optional` | 🟢 Stable | `read_only` | tools/contrib/etl_data_reconciler.py — Enterprise Data Quality & ETL Reconciliation Engine |
| `python tools/contrib/export_postman_collection.py` | **API & Contract Testing** | `api-engineer` | `optional` | 🟢 Stable | `read_only` | Exports API test matrices into runnable Postman Collections with pre-request scripts. |
| `python tools/core/file_lock.py` | **Core Orchestration & Platform** | `orchestrator` | `core` | 🟢 Stable | `read_only` | Cross-Platform Advisory File Locking (tools.core.file_lock) |
| `python tools/lint/flaky_detector.py` | **Quality Gates & Linters** | `orchestrator` | `core` | 🟢 Stable | `read_only` | Enterprise Flaky Test Detector & Quarantine Sentinel |
| `python -m tools.core.fsm_middleware` | **Core Orchestration & Platform** | `orchestrator` | `core` | 🟢 Stable | `modifying` | Check FSM preconditions and intercept tool calls. |
| `python tools/core/fsm_enforcer.py` | **Orchestration** | `orchestrator` | `core` | 🟢 Stable | `modifying` | 5-Stage QA Multi-Agent Finite State Machine enforcer with cryptographic proof tokens. |
| `python tools/api/fuzz_payloads.py` | **API & Contract Testing** | `orchestrator` | `optional` | 🟢 Stable | `read_only` | Enterprise Edge-Case Fuzzing & Input Sanitization Payload Catalog |
| `python tools/report/generate_allure_report.py` | **Reporting & Analytics** | `orchestrator` | `optional` | 🟢 Stable | `read_only` | Enterprise Allure HTML Report Generator (Cross-Platform) |
| `python tools/api/generate_api_matrix.py` | **API & Contract Testing** | `api-engineer` | `optional` | 🟢 Stable | `read_only` | Converts OpenAPI/Swagger specs into automated positive, boundary, and negative test matrices. |
| `python tools/contrib/generate_jmx_plan.py` | **Performance Testing** | `perf-engineer` | `optional` | 🟢 Stable | `read_only` | Enterprise Apache JMeter 5.x & Locust test plan generator from OpenAPI/Postman/HAR specs. |
| `python tools/report/generate_sbom.py` | **Security** | `orchestrator` | `optional` | 🟢 Stable | `read_only` | Standard SPDX 2.3 JSON Software Bill of Materials (SBOM) generator for software supply chain security. |
| `python tools/contrib/generate_tc_from_story.py` | **Enterprise Extensions** | `orchestrator` | `optional` | 🟢 Stable | `read_only` | tools/contrib/generate_tc_from_story.py — Large Action Model (LAM) Script Generator |
| `python tools/report/generate_test_reports.py` | **Reporting & Analytics** | `orchestrator` | `optional` | 🟢 Stable | `read_only` | Enterprise Test Report Aggregator & summaryTemp Generator (Cross-Platform) |
| `python tools/report/generate_tool_catalog.py` | **Reporting & Analytics** | `orchestrator` | `optional` | 🟢 Stable | `read_only` | tools/report/generate_tool_catalog.py — Enterprise Tooling Ecosystem Catalog Generator |
| `python tools/transpiler/gherkin_suite.py` | **Manual Testing & Design** | `test-designer` | `optional` | 🟢 Stable | `read_only` | Compiles Gherkin .feature specs into expanded test matrices and coverage reports. |
| `python tools/lint/git_pre_commit_guard.py` | **Quality Gates & Linters** | `orchestrator` | `optional` | 🟢 Stable | `read_only` | Enterprise Git Pre-Commit Architecture & Discipline Guard |
| `python tools/report/github_pr_annotator.py` | **Reporting & Analytics** | `orchestrator` | `core` | 🟢 Stable | `network` | Annotate changed lines and publish a GitHub pull request summary. |
| `python tools/orchestration/goldfish_review.py` | **Orchestration** | `orchestrator` | `core` | 🟢 Stable | `read_only` | tools/orchestration/goldfish_review.py — Zero-Context Test Specification Reviewer |
| `python tools/heal/heal_pr_automator.py` | **Failure Autopsy & Healing** | `orchestrator` | `optional` | 🟢 Stable | `modifying` | Enterprise Self-Healing Confidence Scorer & PR Automator |
| `python tools/perf/heap_leak_analyzer.py` | **Performance Testing** | `orchestrator` | `optional` | 🟢 Stable | `read_only` | tools/perf/heap_leak_analyzer.py — Client-Side Memory Leak Sentinel & Heap Analyzer |
| `python tools/heal/heuristic_locator_matcher.py` | **Failure Autopsy & Healing** | `orchestrator` | `core` | 🟢 Stable | `read_only` | 3-Layer Heuristic Locator Matcher (0-Token Autonomous Recovery) |
| `python tools/hub/hub_publisher.py` | **CI/CD & Packaging** | `orchestrator` | `optional` | 🟢 Stable | `modifying` | Autonomous 1-click 5-step release pipeline for Synapse Hub. |
| `python tools/lint/humanize_linter.py` | **Quality Gates & Linters** | `orchestrator` | `core` | 🟢 Stable | `read_only` | Humanize & Anti-AI Slop Linter (Enterprise QA Hub) |
| `python tools/core/i18n.py` | **Core Orchestration & Platform** | `orchestrator` | `core` | 🟢 Stable | `read_only` | Synapse Hub — Bilingual Internationalization Engine (tools.core.i18n) |
| `python tools/lint/infer_linter.py` | **Quality Gates & Linters** | `orchestrator` | `core` | 🟢 Stable | `read_only` | Universal QA Static Defect & Assertion Sentinel (Inspired by facebook/infer) |
| `python tools/core/init_config.py` | **Core Orchestration & Platform** | `orchestrator` | `core` | 🟢 Stable | `modifying` | tools/core/init_config.py — Standardized Project Configuration Bootstrapper |
| `python tools/contrib/interview_story.py` | **Manual Testing & Design** | `test-designer` | `optional` | 🟢 Stable | `read_only` | Interactive requirement interrogation engine surfacing hidden assumptions and ambiguous acceptance criteria. |
| `python tools/contrib/jira_sync.py` | **Enterprise Extensions** | `orchestrator` | `optional` | 🟢 Stable | `modifying` | tools/contrib/jira_sync.py — Jira / Xray / Zephyr Enterprise 2-Way Synchronization Engine |
| `python tools/perf/jtl_analyzer.py` | **Performance Testing** | `perf-engineer` | `core` | 🟢 Stable | `read_only` | Sub-0.1s Apache JMeter JTL results analyzer enforcing automated CI/CD SLA quality gates. |
| `python tools/lint/lint_ai_docs.py` | **Quality Gates & Linters** | `orchestrator` | `core` | 🟢 Stable | `read_only` | Enterprise AI Documentation & Artifact Linter (Anti-Drift Guard v2.0) |
| `python tools/context/lookup_tc.py` | **Context & AST Intelligence** | `orchestrator` | `optional` | 🟢 Stable | `read_only` | Enterprise QA: Fast Test Case Metadata Lookup (lookup_tc.py) |
| `python tools/heal/lookup_xpath.py` | **Failure Autopsy & Healing** | `orchestrator` | `optional` | 🟢 Stable | `read_only` | Enterprise QA: Fast XPath / Selector Lookup (lookup_xpath.py) |
| `python tools/orchestration/matrix_sharder.py` | **Orchestration** | `orchestrator` | `core` | 🟢 Stable | `read_only` | Enterprise Duration-Balanced Test Matrix Sharder |
| `python tools/mcp/mcp_docx_server.py` | **MCP Servers** | `orchestrator` | `core` | 🟢 Stable | `read_only` | Enterprise Cross-Platform MCP Docx Server (Zero-Dependency) |
| `python tools/mcp/mcp_excel_server.py` | **MCP Servers** | `orchestrator` | `optional` | 🟢 Stable | `read_only` | Enterprise Cross-Platform MCP Excel Server (Zero-Dependency) |
| `python tools/mcp/mcp_server.py` | **MCP Servers** | `orchestrator` | `optional` | 🟢 Stable | `read_only` | Enterprise Model Context Protocol (MCP) Standard Server |
| `python tools/contrib/md_to_xlsx.py` | **Enterprise Extensions** | `orchestrator` | `core` | Deprecated. Use `tools/contrib/template_excel_exporter.py` | `read_only` | Markdown to Excel (.xlsx) Enterprise Converter |
| `python tools/design/mechanical_ui_gate.py` | **Spec-Driven Design & UI** | `orchestrator` | `core` | 🟢 Stable | `read_only` | tools/design/mechanical_ui_gate.py — Headless Chrome Mechanical Layout & Contrast Gate |
| `python tools/hub/memory_bus.py` | **Auxiliary Utilities** | `orchestrator` | `core` | 🟢 Stable | `read_only` | tools/hub/memory_bus.py — Unified QA Memory Bus Architecture |
| `python tools/lint/micro_mutator.py` | **Quality Gates** | `quality-gatekeeper` | `core` | 🟢 Stable | `read_only` | Syntactic micro-mutation sentinel eliminating tautological tests and measuring assertion sensitivity. |
| `python tools/lint/mipro_assertion_tuner.py` | **Quality Gates & Linters** | `orchestrator` | `experimental` | 🟡 Exp | `read_only` | MIPROv2 Prompt Assertion Tuner (Bayesian Instruction & TPE Pattern) |
| `python tools/perf/mobile_resilience_sentinel.py` | **Performance Testing** | `orchestrator` | `optional` | 🟢 Stable | `read_only` | tools/perf/mobile_resilience_sentinel.py — Mobile Resilience, OWASP MASVS v2.1 & Vitals/MetricKit Sentinel |
| `python tools/api/network_mock_shield.py` | **API & Contract Testing** | `api-engineer` | `optional` | 🟢 Stable | `modifying` | Network interception shield stubbing external routes and injecting chaos network faults. |
| `python tools/perf/newman_analyzer.py` | **API & Contract Testing** | `api-engineer` | `optional` | 🟢 Stable | `read_only` | Sub-0.1s Postman/Newman JSON test report analyzer enforcing CI/CD quality gates. |
| `python tools/perf/observability_tester.py` | **Performance Testing** | `orchestrator` | `optional` | 🟢 Stable | `read_only` | tools/perf/observability_tester.py — OpenTelemetry Trace & Log Hygiene Verification Sentinel |
| `python tools/transpiler/omni_emitter.py` | **Code Generation & AST** | `pom-crafter` | `core` | 🟢 Stable | `read_only` | Universal polyglot code generator emitting Clean POM Flat Architecture scripts. |
| `python tools/transpiler/omni_parser.py` | **Code Generation & AST** | `pom-crafter` | `core` | 🟢 Stable | `read_only` | Deterministic 0-token polyglot AST parser extracting Page Classes and test workflows. |
| `python tools/transpiler/omni_transpiler.py` | **Code Generation & AST** | `pom-crafter` | `core` | 🟢 Stable | `modifying` | Instant 0-token transpiler between Playwright, Selenium, and Katalon. |
| `python tools/contrib/openxml_guard.py` | **Enterprise Extensions** | `orchestrator` | `core` | 🟢 Stable | `read_only` | OpenXML Security & Protocol Defense Guard |
| `python tools/context/output_offloader.py` | **Context & AST Intelligence** | `orchestrator` | `core` | 🟢 Stable | `read_only` | Output Offloader Engine (tools/context/output_offloader.py). |
| `python tools/hub/package_release.py` | **CI/CD & Packaging** | `orchestrator` | `optional` | 🟢 Stable | `modifying` | Enterprise release packager preserving .github/workflows and generating SHA-256 provenance. |
| `python tools/api/pairwise_generator.py` | **API & Contract Testing** | `orchestrator` | `optional` | 🟢 Stable | `read_only` | tools/api/pairwise_generator.py — Pairwise (2-Way) Combinatorial Test Case Generator |
| `python tools/contrib/payment_interop_simulator.py` | **Enterprise Extensions** | `orchestrator` | `optional` | 🟢 Stable | `read_only` | tools/contrib/payment_interop_simulator.py — ISO 8583 & Financial Gateway Interoperability Sentinel |
| `python tools/security/pentest_scope_guard.py` | **Security** | `orchestrator` | `optional` | 🟢 Stable | `read_only` | tools/security/pentest_scope_guard.py — Enterprise Pentest Scope & DAST Runtime Guard |
| `python tools/report/pinpoint_failure.py` | **Failure Autopsy & Healing** | `failure-analyst` | `core` | 🟢 Stable | `read_only` | Sub-0.1s JUnit XML autopsy parser diagnosing test crashes without LLM token waste. |
| `python tools/lint/pre_bash_guard.py` | **Quality Gates & Linters** | `orchestrator` | `core` | 🟢 Stable | `read_only` | tools/lint/pre_bash_guard.py — Active Defense-in-Depth Pre-Tool Shell Interceptor |
| `python tools/lint/pre_push_guard.py` | **Quality Gates & Linters** | `orchestrator` | `optional` | 🟢 Stable | `modifying` | Pre-Push Quality & Anti-Hallucination Guard (Multi-Session Audit) |
| `python tools/hub/process_supervisor.py` | **Auxiliary Utilities** | `orchestrator` | `optional` | 🟢 Stable | `modifying` | Reusable Process Group Supervisor & Zombie Process Reaper (tools.hub.process_supervisor) |
| `python tools/core/project_state.py` | **Core Orchestration & Platform** | `orchestrator` | `core` | 🟢 Stable | `read_only` | Enterprise Project State Machine & Token-Capped Memory Anchor |
| `python tools/core/provider_usage_adapter.py` | **Core Orchestration & Platform** | `orchestrator` | `core` | 🟢 Stable | `read_only` | tools/core/provider_usage_adapter.py — Standardized Provider Usage Ingestion & Context Splitter |
| `python tools/orchestration/qa_event_stream.py` | **Orchestration** | `orchestrator` | `core` | 🟢 Stable | `read_only` | Immutable QA Event Stream Engine (OpenHands EventStream Pattern) |
| `python tools/security/regulatory_compliance.py` | **Security** | `orchestrator` | `optional` | 🟢 Stable | `read_only` | tools/security/regulatory_compliance.py — Enterprise Regulatory & Compliance Audit Sentinel |
| `python tools/core/repo_map.py` | **Core Orchestration & Platform** | `orchestrator` | `core` | 🟢 Stable | `read_only` | Enterprise Repository Map Compressor (Inspired by Aider-AI/aider) |
| `python tools/heal/reversible_sandbox.py` | **Sandboxing & Isolation** | `failure-analyst` | `optional` | 🟢 Stable | `modifying` | Two-phase commit write-ahead logging (WAL) execution sandbox providing crash-resilient rollback guarantees. |
| `python tools/hub/rule_harvester.py` | **Auxiliary Utilities** | `orchestrator` | `optional` | 🟢 Stable | `read_only` | tools/hub/rule_harvester.py — Dynamic Rule & Episodic Learning Harvester (Level 4 Adaptive Hub) |
| `python tools/core/rules_router.py` | **Core Orchestration & Platform** | `orchestrator` | `optional` | 🟢 Stable | `read_only` | tools/core/rules_router.py — Progressive Rules Router & Context Optimizer (Boost B2) |
| `python tools/security/safety_firewall.py` | **Security** | `quality-gatekeeper` | `optional` | 🟢 Stable | `read_only` | Non-bypassable safety firewall blocking destructive operations (drop database, git push force, rm -rf). |
| `python tools/report/sarif_exporter.py` | **Reporting & Analytics** | `orchestrator` | `core` | 🟢 Stable | `modifying` | Export verification findings for GitHub Code Scanning. |
| `python tools/security/security_coverage_ledger.py` | **Security** | `orchestrator` | `optional` | 🟢 Stable | `read_only` | Mathematical Security Coverage Ledger & Audit Tracker |
| `python tools/security/security_scanner.py` | **Security** | `quality-gatekeeper` | `optional` | 🟢 Stable | `read_only` | Full enterprise security sentinel auditing Python & NPM dependencies and threat-model defense. |
| `python tools/orchestration/senior_code_review.py` | **Orchestration** | `orchestrator` | `core` | 🟢 Stable | `read_only` | tools/orchestration/senior_code_review.py — Senior Developer Quality & Lean Diff Reviewer |
| `python tools/core/setup_project.py` | **Setup & Onboarding** | `orchestrator` | `core` | 🟢 Stable | `modifying` | Zero-command automated project bootstrap tailoring AI agent rules to the target stack. |
| `python tools/hub/skill_canonical_digest.py` | **Auxiliary Utilities** | `orchestrator` | `core` | 🟢 Stable | `read_only` | tools/hub/skill_canonical_digest.py — Single Source of Truth for Skill Canonical Digest & Lockfile Integrity |
| `python tools/lint/skill_collision_guard.py` | **Quality Gates & Linters** | `orchestrator` | `core` | 🟢 Stable | `read_only` | Tier-2 Skill Routing & Collision Guard (Addy Osmani Pattern) |
| `python tools/core/skill_profiles.py` | **Core Orchestration & Platform** | `orchestrator` | `core` | 🟢 Stable | `read_only` | tools/core/skill_profiles.py — Skill Catalog Capability Profile Manager |
| `python tools/hub/skill_vault.py` | **Auxiliary Utilities** | `orchestrator` | `optional` | 🟢 Stable | `read_only` | SkillVault Lifelong Page Object Model & Interaction Library (MineDojo / Voyager Pattern) |
| `python tools/hub/skillspector.py` | **Security** | `quality-gatekeeper` | `optional` | 🟢 Stable | `read_only` | Security scanner detecting prompt injection, Unicode obfuscation, and dangerous CLI tools. |
| `python tools/contrib/slide_deck_exporter.py` | **Enterprise Extensions** | `orchestrator` | `optional` | 🟢 Stable | `read_only` | tools/contrib/slide_deck_exporter.py — Pure HTML/CSS 16:9 Vector Slide Deck Exporter |
| `python tools/perf/slow_test_profiler.py` | **Performance Testing** | `orchestrator` | `optional` | 🟢 Stable | `read_only` | tools/perf/slow_test_profiler.py — Slowest Test Execution Profiler (JUnit XML) |
| `python tools/design/smart_visual_masker.py` | **Spec-Driven Design & UI** | `orchestrator` | `optional` | 🟢 Stable | `read_only` | Smart Visual Masker & Anti-Flake Visual Engine |
| `python tools/api/spec_drift_sentinel.py` | **API & Contract Testing** | `orchestrator` | `optional` | 🟢 Stable | `read_only` | tools/api/spec_drift_sentinel.py — Spec-to-Code Drift Sentinel |
| `python tools/orchestration/swe_qa_aci.py` | **Orchestration** | `orchestrator` | `core` | 🟢 Stable | `read_only` | QA Agent-Computer Interface (SWE-agent ACI Pattern) |
| `python tools/orchestration/synapse_observer.py` | **Orchestration** | `orchestrator` | `optional` | 🟢 Stable | `read_only` | Synapse Cognitive Observer & Tradeoff Sentinel |
| `python tools/orchestration/synapse_qa_bench.py` | **Orchestration** | `orchestrator` | `experimental` | 🟡 Exp | `read_only` | Synapse-QA-Bench: Tool Function Calling Benchmark (Gorilla BFCL Pattern) |
| `python tools/core/sync_agent_rules.py` | **Core Orchestration & Platform** | `orchestrator` | `core` | 🟢 Stable | `modifying` | tools/core/sync_agent_rules.py — Synchronizes AGENTS.md single-source rules to all AI bridges |
| `python tools/hub/sync_skills_manifest.py` | **Auxiliary Utilities** | `orchestrator` | `core` | 🟢 Stable | `modifying` | tools/hub/sync_skills_manifest.py — Synchronize Skill Policies & Frontmatter into Manifest |
| `python tools/hub/task_memory_manager.py` | **Auxiliary Utilities** | `orchestrator` | `optional` | 🟢 Stable | `read_only` | tools/hub/task_memory_manager.py — Compaction-Resilient Working Memory Manager |
| `python tools/core/telemetry.py` | **Core Orchestration & Platform** | `orchestrator` | `core` | 🟢 Stable | `read_only` | Synapse Hub — Structured Observability & OpenTelemetry W3C Trace Context |
| `python tools/report/telemetry_correlator.py` | **Performance Testing** | `perf-engineer` | `core` | 🟢 Stable | `read_only` | Full-stack APM & server telemetry performance correlator linking client latencies with server hardware. |
| `python tools/contrib/template_excel_exporter.py` | **Manual Testing & Design** | `test-designer` | `core` | 🟢 Stable | `modifying` | Enterprise template-driven Excel test case exporter with dropdown Data Validation. |
| `python tools/core/test_impact.py` | **Core Orchestration & Platform** | `orchestrator` | `core` | 🟢 Stable | `read_only` | Universal Test Impact Analyzer (Graphify AST-Powered) |
| `python tools/hub/test_memory_os.py` | **Testing & Utilities** | `orchestrator` | `optional` | 🟢 Stable | `read_only` | Hierarchical QA Test Memory OS (Letta / MemGPT Pattern) — Canonical CLI & Facade |
| `python -m tools.design.auto_sanity_engine` | **Spec-Driven Design & UI** | `orchestrator` | `core` | 🟢 Stable | `modifying` | Check manual steps against HTML or a live Playwright page. |
| `python tools/contrib/tmmi_auditor.py` | **Enterprise Extensions** | `orchestrator` | `optional` | 🟢 Stable | `read_only` | tools/contrib/tmmi_auditor.py — Enterprise TMMi (Test Maturity Model integration) Assessment Sentinel |
| `python tools/contrib/tms_export_core.py` | **Enterprise Extensions** | `orchestrator` | `core` | 🟢 Stable | `modifying` | Export Markdown test cases to TestRail CSV/XML and Jira Xray CSV/JSON. |
| `python tools/contrib/tms_sync_bridge.py` | **Enterprise Extensions** | `orchestrator` | `optional` | 🟢 Stable | `modifying` | Enterprise ALM & TMS Sync Bridge (Jira / Xray / Zephyr / TestRail) |
| `python tools/core/token_estimator.py` | **Core Orchestration & Platform** | `orchestrator` | `core` | 🟢 Stable | `read_only` | tools/core/token_estimator.py — Unified Polyglot BPE Token Estimator |
| `python tools/context/token_telemetry.py` | **Context & AST Intelligence** | `orchestrator` | `core` | 🟢 Stable | `read_only` | tools/context/token_telemetry.py — Live LLM Token & MTTR Telemetry Engine |
| `python tools/orchestration/tot_exploratory_tester.py` | **Manual Testing & Design** | `test-designer` | `optional` | 🟢 Stable | `read_only` | Tree-of-Thoughts exploratory scenario generator with risk scoring and boundary decomposition. |
| `python tools/context/trace_data_flow.py` | **Context & AST Intelligence** | `orchestrator` | `core` | 🟢 Stable | `read_only` | Universal Data Flow & Teardown Tracer (Taint Analysis) |
| `python -m tools.core.session_vault` | **Core Orchestration & Platform** | `orchestrator` | `core` | 🟢 Stable | `modifying` | Manage local Playwright sessions and check their expiry. |
| `python tools/transpiler/traffic_session_converter.py` | **API & Contract Testing** | `api-engineer` | `core` | 🟢 Stable | `read_only` | Converts recorded HAR traffic sessions into executable API automation test cases. |
| `python tools/report/trend_analytics.py` | **Reporting & Analytics** | `orchestrator` | `optional` | 🟢 Stable | `read_only` | tools/report/trend_analytics.py — Historical Quality Trend & Flakiness Analytics Engine |
| `python tools/orchestration/typed_prompt_signatures.py` | **Orchestration** | `orchestrator` | `experimental` | 🟡 Exp | `read_only` | Declarative Typed QA Signatures & Instruction Optimization Engine |
| `python tools/contrib/ui_server.py` | **Enterprise Extensions** | `orchestrator` | `optional` | 🟢 Stable | `read_only` | tools/contrib/ui_server.py — Synapse Hub Interactive QA Mission Control Web Server |
| `python tools/transpiler/universal_ir.py` | **Code Generation & AST** | `pom-crafter` | `core` | 🟢 Stable | `read_only` | Language-agnostic and framework-agnostic AST data model for automated test suites. |
| `python tools/lint/update_sentinel.py` | **Quality Gates & Linters** | `orchestrator` | `core` | 🟢 Stable | `read_only` | Enterprise Synapse-Hub Auto-Update & Version Drift Sentinel |
| `python tools/lint/validate_groovy_scripts.py` | **Quality Gates & Linters** | `orchestrator` | `optional` | 🟢 Stable | `read_only` | Pre-check validator for Groovy scripts and POM keywords in enterprise test suites. |
| `python tools/hub/validate_host_interop.py` | **Auxiliary Utilities** | `orchestrator` | `optional` | 🟢 Stable | `read_only` | tools/hub/validate_host_interop.py — Multi-Host AI Agent Interoperability Sentinel |
| `python tools/lint/validate_skills_schema.py` | **Quality Gates & Linters** | `orchestrator` | `core` | 🟢 Stable | `read_only` | tools/lint/validate_skills_schema.py — Standalone Skill Schema & Policy Validator |
| `python tools/api/vcr_cassette_guard.py` | **API & Contract Testing** | `orchestrator` | `core` | 🟢 Stable | `read_only` | tools/api/vcr_cassette_guard.py — Deterministic Network VCR Shield & Cassette Linter |
| `python tools/core/verify_all.py` | **Quality Gates** | `quality-gatekeeper` | `core` | 🟢 Stable | `read_only` | Run all 11 Definition of Done quality gates before merging a change. |
| `python tools/design/visual_diff_canvas.py` | **Spec-Driven Design & UI** | `orchestrator` | `optional` | 🟢 Stable | `read_only` | Enterprise Canvas Visual Diff & Regression Checker |
| `python tools/heal/visual_som_helper.py` | **Failure Autopsy & Healing** | `orchestrator` | `core` | 🟢 Stable | `read_only` | Enterprise Vision-Grounded Fallback & Set-of-Marks (SoM) Engine |
| `python tools/contrib/vpat_exporter.py` | **Enterprise Extensions** | `orchestrator` | `optional` | 🟢 Stable | `read_only` | tools/contrib/vpat_exporter.py — Enterprise Section 508 & EN 301 549 VPAT Report Generator |
| `python tools/hub/watch_mode.py` | **Auxiliary Utilities** | `orchestrator` | `optional` | 🟢 Stable | `read_only` | tools/hub/watch_mode.py — Incremental Watch Mode & Real-Time Test Engineering HUD |
| `python tools/contrib/wcag_audit.py` | **Enterprise Extensions** | `orchestrator` | `optional` | 🟢 Stable | `read_only` | tools/contrib/wcag_audit.py - Automated Accessibility (WCAG 2.2) Linter & Auditor |
| `python tools/contrib/welcome_page.py` | **Enterprise Extensions** | `orchestrator` | `core` | 🟢 Stable | `read_only` | tools/contrib/welcome_page.py — Interactive Visual Landing Page for Synapse Hub |
| `python tools/orchestration/worktree_manager.py` | **Orchestration** | `orchestrator` | `core` | 🟢 Stable | `read_only` | tools/orchestration/worktree_manager.py — Multi-Agent Git Worktree Orchestration Harness |

## 3. Risk & Operational Classification

- `read_only`: Diagnostic, linting, AST inspection, reporting (zero side effects on workspace or git).
- `modifying`: Generates files, updates Page Classes, or writes test suites.
- `network`: Queries external APIs, monitors npm registry, or checks live URLs.
- `destructive`: High-impact actions guarded by `safety_firewall.py` (e.g. drop database, hard resets).

*Catalog generated: `2026-12-19T12:34:26.932182+00:00` by `tools/report/generate_tool_catalog.py`*