# Changelog

All notable changes to **Synapse-Hub** will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

---

## [10.6.1] - 2026-12-31

### Fixed
- Scoped `package_release.py` SHA256SUMS bijection verification to generated archive entries so `Release / Publish` succeeds alongside pre-downloaded `dist/bin/*` binaries while keeping default `--verify-checksums` full-directory strict.
- Added AST `ast.FormattedValue` identifier extraction in `call_graph_indexer.py` so nested f-string symbols are detected consistently on Python 3.10 and 3.11 (pre-PEP 701).
- Ensured `_check_sqlite_integrity` and `_try_in_place_heal` in `content_store.py` always close SQLite handles inside `finally:` blocks to avoid Windows `[WinError 32]` locks during quarantine fallback.
- Decomposed four oversized functions (`cache_resolver.py:main`, `declarative_filters.py:load_builtin_filters_with_tests`, `distill_log.py:distill`, `gate_11_token_reduction.py:_TokenReductionChecks.report`) to satisfy the CI maintainability ratchet.

## [10.6.0] - 2026-12-31

### Added
- Shipped clean-room MIT Python 3.10+ context compression, shell permission lexing, TOML filtering, and retrieval replay safeguards (ADR-0094, `NOTICE` items 75–79) with zero new runtime dependencies.
- Added `@N=prefix/` reversible path interning (`>= 15%` JSON fallback) in `high_density_encoder.py` and offline `savings_basis` telemetry (`BYTES_PER_TOKEN_BY_LANGUAGE`, `HonestSavingsReceiptDTO`) in `token_telemetry.py`.
- Added 8 built-in QA TOML declarative filters with inline self-tests and `.synapse/filters/*.toml` drop-in loading in `declarative_filters.py`, plus lossy UTF-8 decoding and JSON-first Playwright/Vitest failure extraction in `distill_log.py`.
- Added conservative multi-dialect shell permission lexing in `pre_bash_guard.py`, `compute_effective_read_span` / adaptive thresholds / 3-tier summary / `load_context_runtime_config` in `agent_hooks.py`, and subagent budget advisories in `circuit_breaker.py`.
- Added sole-owner SQLite heal and verbatim `orphan-<UTC>/` WAL archival in `content_store.py`, pure-integer `bit_length()` compaction scoring and MMR recall in `history_processor_pipeline.py`, and SHA-256 `read_diff` / `prepare_for_edit` in `symbol_code_editor.py`.
- Added polyglot (Python, TS/JS with regex literal handling, Groovy) untested-symbol and asymmetric delete-safety checks in `call_graph_indexer.py`, `transcript_benchmark.py --discover`, `cache_resolver.py mine-corrections`, `context_slicer.py` capsules, and fence-safe MDX/OpenAPI tag rendering in `_openapi_parser.py`.
- Added opt-in `read_only_default` (`--read-only-default` / `--allow-mutations` / `SYNAPSE_MCP_READ_ONLY` / `synapse.config.json::context_runtime`), `verify_release_sha256sums`, and `run_ndcg_replay_gate` in `synapse_meta_mcp.py`, wired automatically into Gate 11 and `package_release.py`.
- Registered public CLI commands `discover`, `meta-mcp`, and `package-release` in `cli_specs.json` and added `context_runtime` to `synapse.config.schema.json`.

## [10.5.1] - 2026-12-30

### Added
- Upgraded `/cu-live` headless browser runtime with Python Playwright bundled driver fallback, `--storage-state` reuse and owner-only `save-state` export, and Windows detached daemon breakaway spawning (`CREATE_BREAKAWAY_FROM_JOB` with `PermissionError` fallback and `CREATE_NO_WINDOW`).
- Added the 9th official workflow skill `/release-qa` pairing 80% deterministic Playwright Python headless regression with 20% `/cu-live` headless smoke verification and default read-only production safety.
- Normalized HTML `<br>` line breaks across title, precondition, steps, data, expected, and notes columns in `template_excel_exporter.py`.

### Fixed
- Annotated the line mapping callbacks used by the humanize linter so strict mypy checks pass.
- Kept the incident store lock stable while concurrent writers create the storage directory.

## [10.5.0] - 2026-12-29

### Added
- Inspect installed command modules with `capabilities`, search or copy projects with `examples`, and preview host updates with `upgrade --preview`.
- Start Playwright Python, Appium/Maestro and k6/Locust/JMeter projects using `new --interactive`.
- Ship eight client utilities for token audits, incremental checks, memory, rule harvesting, skill reuse, Markdown indexing and database sandboxes.
- Include the offline client guide, agent manifest, workflows, Codex and Cursor descriptors, and offline diagnostic suggestions.

### Fixed
- Route `memory-os` and `qa-memory` to the bundled SQLite implementation. The CLI now defaults to the current project's .agent_memory/qa_memory.db. Use `--db-path` to access an existing store elsewhere.
- Supply the elicitation and prompt pattern data required by offline clients. Custom paths should now use `tools/elicitation_methods.json` and `tools/prompt_patterns_catalog.json`.
- Reject broken Computer Use payloads even when an editable checkout is installed.
- Run the incremental linter from its packaged location and read rule telemetry from the caller's project.

---

## [10.4.2] - 2026-12-28

### Fixed
- Prevent false Antigravity theme sync prompts when switching between npm and Git installations or packaging the Hub.
- Keep Portal artwork isolated from the standalone theme and improve Windows packaging checks.

### Changed
- Ship Synapse Neural QA 7.4.4 as a standalone Antigravity theme plugin with responsive chat artwork, refined layouts and improved contrast.
- Align npm package checks across all profiles at 5 MB packed, 20 MB unpacked and 1,200 files.

## [10.4.1] - 2026-12-27

### Fixed
- Normalize Windows line endings before compressing the Portal script so the packaged dashboard loads the same JavaScript as the source checkout.
- Separate test telemetry collection and verification report persistence to meet the CI function-length limits. Regression tests cover scoped reports, custom output paths and the last full run.
- Replace JSON files atomically during npm packaging and restoration so concurrent CLI readers always see a complete file.

## [10.4.0] - 2026-12-27

### Added
- Ask the QA assistant about test results using Apple Intelligence or a selected Antigravity, Codex or Claude Code CLI session on the Hub host. Check supported account limits without submitting a draft. Changing providers clears the conversation context sent to the model.
- Explore daily test trends, pass rates and missing dates. Import full verification reports for the same project and inspect failure signals from JUnit without storing raw failure text.
- Customize overview cards, export a layout or link a layout file in supported browsers.

### Changed
- Refresh the Synapse Hub dark and light dashboards, keyboard navigation, search and offline reporting.
- Update the bilingual documentation site with product previews, quick lookup and an interactive playground.
- Package the dashboard script for offline clients and preserve test evidence during verification and distribution.

## [10.3.1] - 2026-12-27

### Fixed
- Render the Portal before Git history analysis finishes. Load the ROI panel and the estimated hours separately for the current workspace.
- Prevent the dashboard and chat artwork from widening the page on small WebKit screens.
- Validate history timestamps and preserve typed telemetry across the Portal and its server.

## [10.3.0] - 2026-12-27

### Added
- Bring the QA overview, quality gates, KPI and ROI reports, tool catalog and task controls into one local Portal.
- Preview commands before starting them and restore up to 12 recent run summaries without storing chat messages or logs.
- Use the Synapse Hub emblem in the light and dark Portal themes, including offline installations.

### Fixed
- Keep cancelled tasks out of failure counts and record each cancellation once.
- Restore Vietnamese and English keyboard navigation and accessible labels on narrow screens.
- Keep npm packaging within the existing size limits and prevent schema staging from changing comparisons between verification modes.

## [10.2.0] - 2026-12-26

### Added
- **Computer Use live parity (M36–M61, ADR-0092):** Shared Hub runtime (`tools/computer_use/runtime.py`), native macOS `MacChannel`/`AXSession`/`WindowCapture`/`LiveHelper`, `codex_session`, deterministic offline `tools/core/cu_runtime.tar.xz` payload, and Computer Use UX/diagnostics/caching upgrades.
- **Theme bundle v7.1.6:** Updated Synapse Neural QA theme bundle and refreshed verify wallpapers.
- **Vietnamese documentation:** Synced Vietnamese ADR and skill translations (including `ADR-0092-studio-live-parity`).

### Fixed
- **CI & packaging hardening:** Resolved `mypy` errors, maintainability ratchet decompositions across `tools/computer_use/` and `solo_cli.py`, circular import SCC in `tools/core/file_lock.py`, non-darwin `tree_hash`, P2 npm 800-file budget, `tools/TOOL_CATALOG.json` byte parity, `core.zip` namespace shadowing, ref-counted `prepack`/`postpack` locking, and slow-tier ratchet (`130/130`).

## [10.1.0] - 2026-12-26

### Changed
- Maintenance & version release v10.1.0.

## [10.0.0] - 2026-12-25

### Changed
- Maintenance & version release v10.0.0.

## [9.1.2] - 2026-12-24

### Changed
- Maintenance & version release v9.1.2.

## [9.1.1] - 2026-12-24

### Changed
- Maintenance & version release v9.1.1.

## [9.1.0] - 2026-12-23

### Changed
- Maintenance & version release v9.1.0.

## [7.7.0] - 2026-12-23

### Changed
- Maintenance & version release v7.7.0.

## [Unreleased]

## [7.5.0] - 2026-12-22

### Release scope
- Distributed pytest execution ships only as an explicit shadow comparison. Serial execution remains the default. M23S remains on HOLD pending field validation for learning and diagnosis and independent approvals from the QA lead and service owner. This release exception does not authorize activation.
- Shadow runs use signed manifests, scoped worker leases and verified merges. They cannot enable healing or write to serial run history.

### Added
- Add isolated, opt-in locator repair proposals with negative controls and original verdict preservation. Split archive users install optional.zip over core.zip to use --heal. Full installations include the feature.
- Add readiness validators for learning, diagnosis and repair pilots. Keep approval and field evidence separate from automated tests.
- Include the local Synapse QA Desktop sources and offline report collection tools in the repository. Desktop bundles are built separately from the Hub CLI packages.

### Fixed
- Preserve case identities and retry history across QA imports and reject mismatched review evidence.
- Keep the core tool archive within its existing size budget and report missing optional healing support before running tests.

## [7.3.0] - 2026-12-22

### Added
- Extract redacted, allowlisted diagnostic signals (`FailureSignal`, `normalize_volatile_tokens`, `extract_failure_signal`) in `qa_evidence.py` and `qa_execution.py` before discarding ephemeral JUnit XML, eliminating raw test names, messages, HTML, URLs, credentials, and headers.
- Add deterministic failure clustering and non-blaming cause attribution (`qa_diagnosis.py`: `Diagnosis`, `FailureCluster`, `diagnose`, `cluster_failures`, `split_cluster`, `merge_clusters`, `evaluate_diagnosis_quality`) across `product`, `automation`, `environment`, `data`, and `unknown` with orthogonal flakiness, correlated outage merging, and Wilson 95% intervals.
- Add append-only triage correction chains (`.synapse/runtime/qa/triage_ledger.jsonl`, `Triage`, `record_triage`, `load_triage_ledger`), `qa feedback --cluster/--reviewer/--supersedes`, `qa_routes.route_contract()`, and read-only `diagnoses`/`triage`/`diagnosis_quality` projections in `qa review` while keeping schema 1 untouched.
- Integrate `/debug` confirmed feedback (`workflow_cli.submit_debug_qa_feedback`, `DiagnosticFeedback`, optional `qa_*` params on `run_debug_workflow`) and `/review` read-only QA evidence attachment (`senior_code_review.collect_qa_review_attachment`, `ReviewAttachment`, optional `qa_*` params on `evaluate_review`) without widening approval authority or invoking implicit test runs.
- Publish the v7.3.0 CLI contract (`cli_specs.json`, `tools_schema.json`, 17 `qa` flags in `generate_docs_site.py`) and extend bilingual `QA_WORKFLOW` guides (`docs/guides/QA_WORKFLOW.en.md`, `docs/guides/QA_WORKFLOW.vi.md`).

### Fixed
- Preserve the `env` parameter in `qa_execution._run` without shadowing by process environment mapping, and guard missing `trend` keys in `qa_platform._next_action` for bridge-ingested workflow reports.

## [7.2.0] - 2026-12-22

### Added
- Build chronological, build-grouped, leakage-free training datasets from prior QA runs (`qa_dataset.py`), preserving unlabeled failures as `label=None` and excluding retries, excluded `/solo` phases, untrusted runs, and post-cutoff labels.
- Train and evaluate pure stdlib L2-regularized logistic regression weights (`qa_rank.py`) with SHA-256-verified data-only JSON artifacts, shadow-before-promotion forward validation gates (`500` labeled samples, `50` positives, `3` forward windows, `+5pp` recall@20%, Brier `<=` calibrated rules baseline), drift detection, and rollback.
- Add `qa learn` (`--env`, `--mode`, `--min-samples`, `--min-positives`, `--promote`, `--rollback`, `--json`), advisory `RiskOrder` explanations in `qa plan`, and read-only `/super-plan` case-history risk guidance (`consult_qa_planning_risk`, `PlanningRisk`) that preserves architecture risk floors and mandatory checks.
- Publish `synapse-hub qa learn --json` in `cli_specs.json` and `tools_schema.json`, update all 14 `qa` flags in docs generation, and extend bilingual `QA_WORKFLOW` guides (`docs/guides/QA_WORKFLOW.en.md`, `docs/guides/QA_WORKFLOW.vi.md`).

## [7.1.0] - 2026-12-22

### Added
- Add case-level Test Intelligence (`qa history`, `qa history --rebuild`) backed by a single disposable SQLite index (`.synapse/runtime/qa/history.sqlite3`), secret-hashed parameter tokens (`qa_case.py`), Wilson 95% stability intervals (`qa_stability.py`), and baseline case risk ordering in `qa plan`.
- Add the shared Unified Workflow Integration bridge (`qa_workflow_bridge.py`) with explicit rights, bidirectional `/manual` requirement-to-case traceability, and zero-duplicate `/solo` Green evidence ingestion that excludes Red, Mutation, and diagnostic runs.
- Update bilingual `QA_WORKFLOW` guides (`docs/guides/QA_WORKFLOW.en.md`, `docs/guides/QA_WORKFLOW.vi.md`), add [ADR-0084](docs/adr/ADR-0084-case-evidence-and-release-decisions.md) with Vietnamese translation sync, and publish `synapse-hub qa history --json` in CLI specs and schema.

### Fixed
- Enforce LF line endings when synchronizing `tools/tools_schema.json` on Windows in `cli_schema_sentinel.py`.

## [7.0.0] - 2026-12-22

### Added
- Use [the QA workflow](docs/guides/QA_WORKFLOW.en.md) to prioritize pytest and Playwright files by change impact and recent outcomes. `qa plan` previews the order and `qa run` runs every selected file locally.
- Compare results with `qa review` and classify failures with `qa feedback`. Feedback changes future priorities while preserving the original verdict.
- Read project evidence through the read-only `synapse_qa_review` MCP tool. Missing, inconsistent or incomplete evidence cannot produce a passing verdict.

## [6.1.0] - 2026-12-22

### Added
- Preview three onboarding paths with `help --start`. Look up a command or alias with `help <command>` and search for tasks in English or Vietnamese with or without accents. Python and native Node.js can both display examples without running them.

### Fixed
- Isolate daemon lifecycle tests on macOS Intel and retain failed verification evidence outside the checkout. Only eligible CI and release failures request recovery.

### Security
- CI rebuilds the Pillow ImageMath extension with the upstream fix for CVE-2026-137940 on the Skills & Tests, Security Audit and Quality Gates workflows. The audit retains the original finding and checks the installed extension before accepting the fix.

## [6.0.1] - 2026-12-21

### Fixed
- Report the line containing a null byte in Python source instead of stopping the linter on Python 3.10.
- Keep empty sessions quiet when a workspace scan times out. The snapshot still records the timeout and preserves any project information already available.
- Separate SOP stage recording from transition checks and extract the quality gate summary formatter. Regression tests cover missing proof tokens, premature completion, and gate counts.

### Security
- Update the optional Rust extension to PyO3 0.29.3 and include `Cargo.lock`. CI now builds with `--locked` on Linux, macOS, and Windows. Standard Python and npm installations still work without Rust.

## [6.0.0] - 2026-12-21

### Added
- Check function preconditions and postconditions with `@requires` and `@ensures`. Replay state-machine failures with a fixed seed and inspect the first counterexample.
- Use the new `formal-contract-verification` skill to design contract tests and compare implementations. The catalog now contains 52 QA skills.
- Optionally build the Rust/PyO3 extension for source scanning and file hashing. Standard installations continue to work with Python alone.

### Changed
- Consolidate 25 GitHub Actions workflows into 14. Tag releases use `release.yml` and share one verification run across publishers. Dependency checks run once before the test matrix.
- **Migration for automation maintainers** — Update scripts that dispatch retired workflow filenames. See the [workflow migration table](https://github.com/TeeVee98/Synapse-Hub/blob/v6.0.0/.github/WORKFLOWS.md) for replacement names and inputs. For example, run `weekly_qa_radar.yml` with `task=lint-corpus` for the lint corpus check.

### Fixed
- Retrieve the failed attempt’s logs even when a new CI attempt is already running.
- Preserve canonical project state in worktrees and scoped verification runs.

## [5.14.0] - 2026-12-21

### Added
- Learn project-local repair suggestions from test outcomes (`feat(heal)`).
- Protect Codex skill edits with compact global rules, workflow routing, and proof checks (`feat(codex)`).
- Bundle Synapse Hub's canonical neural S-logo (`assets/logo.svg`) in `plugin.json`, wheel/npm/sdist packages, and global Antigravity plugin installers, with manifest logo validation in `validate_host_interop.py`.

### Fixed
- Align lockfile CVE refresh with Node 24.24 TypeScript syntax checks and strict `mypy` typing in `codex_rules.py` and `host_sync.py`.

## [5.13.1] - 2026-12-21

### Fixed
- Keep the Python MCP stdio session open after a worker failure. Restore the handshake on the next request without replaying interrupted tool calls.
- Report the full cost of selected skills and omit optional skills that cannot fit the remaining token budget.
- Close MCP workers before removing temporary benchmark directories on Windows. Run Windows startup benchmarks outside the parallel test pool.
- Defer QA Radar updates when a required AI review is unavailable and clean up deterministic excerpts.
- Refresh the Docker browser pins and align standalone Docker verification with the release runtime.

### Added
- Retry a single eligible release setup failure once after verification, only when the publication step was skipped.

## [5.13.0] - 2026-12-21

### Added
- Set an optional per-skill token ceiling with `--skill-token-cap`. Routing reports show the estimated size of each skill and why it was selected or omitted.
- Compare CLI and MCP startup across Hub versions with `scripts/benchmark_hub_startup.py`. The benchmark records individual samples, median and P90 latency.
- Check local and npx configuration transitions for Codex, Claude Code, Cursor, Windsurf and Antigravity.

### Changed
- Separate workspace detection, candidate selection, budget enforcement and reporting while preserving default routing behavior.

## [5.12.0] - 2026-12-21

### Added
- Compare two Hub versions on the same labeled QA cases with `python -m tools.report.ai_upgrade`. Reports identify missed defects, recovered findings and false alarms.
- Replay paired provider receipts to compare observed token counts, cost estimates and latency. The optional release gate rejects incomplete evidence and regressions.
- Save missed defects as reusable scenarios in local QA memory and flag lost coverage in subsequent comparisons.

### Changed
- Skill recommendations can use checked outcomes from at least three distinct sessions per skill and task domain. Explicit requests retain priority.
- Bilingual routing uses term postings and character masks to avoid scoring unrelated documents.

## [5.11.1] - 2026-12-21

### Changed
- Offline Playwright runs use local fixtures and ignore staging credentials. Live CRM checks run in the manually triggered release-candidate workflow.
- Release verification checks the origin, run attempt and digest of API, browser, Appium and k6 reports. It rejects missing reports, unsafe XML and simulated results presented as live evidence.
- Gate 11 distinguishes offline token estimates from observed provider usage and exercises context reduction in the healing and model-routing paths.

### Fixed
- Appium connection errors now fail live runs instead of falling back to a mock session.
- CRM logout works with localized actions in the sidebar. The standalone mutation pack includes its generator and reporting modules.

## [5.11.0] - 2026-12-18

### Added
- **Cross-Platform Hardened Local CLI Daemon (`tools/core/cli_daemon.py`, `bin/agent-qa.js`):** Added `synapse-hub daemon start|stop|status|restart|batch` (`--idle-timeout`, `--foreground`, `--no-wait`, `--state-file`, `--continue-on-error`, `--json`) to keep the Python runtime warm across repeated CLI invocations (~68–70ms warm lint, ~3.25s `verify --tier fast`). Hardened for Windows, macOS, and Linux with OS-private runtime directories, atomic `0600`/`O_NOFOLLOW` state files, symlink/UID/mode fail-closed guards, 256-bit HMAC loopback authentication, `$HOME`/root `cwd` blocking, Windows `CREATE_NO_WINDOW` subprocess protection (zero flashing console windows), automatic version-mismatch recycle, CI auto-disable, corporate policy controls in `synapse.config.schema.json` (`daemon.enabled`, `daemon.auto_start`, `daemon.idle_timeout_sec`), and post-setup/update hooks.
- **Shell Autocompletion & CLI UX Standards (`tools/core/cli_completion.py`, `tools/core/ansi.py`):** Added `synapse-hub completion bash|zsh|fish|powershell`, centralized `NO_COLOR`/TTY-aware ANSI styling across 35 CLI tools, POSIX `stderr` diagnostics with exit code `2`, Damerau-Levenshtein typo suggestions in `bin/agent-qa.js`, canonical `synapse-hub` branding, concise summaries (<= 82 chars), and synchronized `docs/CLI_REFERENCE*.md` & `tools/TOOL_CATALOG.json` (`175` canonical commands).

### Changed
- **CI/CD Pipeline Acceleration (`.github/workflows/ci_quality_gates.yml`, `.github/workflows/_reusable_verify_suite.yml`, `tools/core/init_config.py`):** Split a lightweight `scope` job to fan out `static-gates`, `api-suite`, 4-shard `e2e-crm-suite`, `perf-sla-sentinel`, `mobile-som-suite`, and `audit-ratchet-verification` in parallel; migrated `e2e-crm-suite` to the pre-baked `mcr.microsoft.com/playwright:v1.65.1-noble` container image; added SHA-pinned `actions/cache` for `.synapse/runtime/cache`, `.ruff_cache`, and `.mypy_cache` keyed on `requirements.lock`; switched Python dependency installation to `uv` with `pip` fallback; enabled shallow `fetch-depth: 1` checkouts and `--parallel` gate runs; removed redundant gate reruns in `audit-ratchet-verification`; and updated `init_config.py` GitHub/GitLab CI templates with cache blocks.
- **CLI & Quality Gate Execution Speedups:** Implemented single-pass Python AST extraction with lazy POM indexing in `tools/context/pom_assertion_indexer.py` & `tools/lint/infer_linter.py`, SHA-256 disk caching in `bin/native-linter.js`, lazy `tomllib` loading in `tools/context/polyglot_ast_parser.py`, fast pre-filters in `arch_boundary_guard.py`, `invariant_checker.py`, `gate_02_portability.py`, and `gate_06_credentials.py`, in-process `debug_crumbs` checks in `gate_05_blacklist.py`, `ScopedGitFilesCache` in `tools/core/gates/base.py`, and parallel static gate execution for `verify_all.py --tier fast`.
- **Code Maintainability Refactors:** Flattened deep nesting in `tools/core/verify_all.py` (`run_all_gates_detailed`), `tools/lint/invariant_checker.py` (`check_rule_5_credentials`), and `tools/security/cvss_calculator.py` (`main`).

### Fixed
- **JS/Python POM Lexer & ReDoS Bottlenecks (`bin/lib/lexer-and-roles.js`, `bin/lib/pom-indexer.js`, `tools/context/pom_assertion_indexer.py`):** Fixed multiline regex-literal tokenization in the JS lexer and eliminated catastrophic backtracking in `methodRe` (~20.5x faster indexing on `bin/`).

## [5.10.0] - 2026-12-17

### Added

- `/solo` selects offline checks for chatbot and document search tasks from English or Vietnamese requests. It reports missing evidence together, runs independent checks when possible and leaves unrelated tasks alone.
- Use `agent-qa solo --task-context "evaluate chatbot" --json` for an offline evaluation. Repeat `--rag-input` to select specific project fixtures. The same inputs work with plan verification.
- RAG benchmarks can validate numeric citations against approved source IDs and compare index and query embedding models, dimensions and normalization. Reports identify the original failing row and preserve safety verdicts.
- Recorded retrieval calls can be checked for filter and store continuity across follow-up turns. The [migration guide](https://github.com/TeeVee98/Synapse-Hub/blob/v5.10.0/docs/guides/RAG_EVALUATION_MIGRATION.en.md) includes offline examples, failure cases and rollback steps.

### Fixed

- Skill frontmatter validation handles supported catalog fields consistently when PyYAML is unavailable.
- Existing callers can omit the new Solo arguments. Existing evaluation fixtures keep their behavior when the new policies are omitted.

## [5.9.5] - 2026-12-17

### Added
- **VS Code Extension Marketplace Polish & Native Onboarding (`editors/vscode/`):** Added dedicated `editors/vscode/CHANGELOG.md`, 3-step native VS Code `contributes.walkthroughs` (`media/walkthrough-{doctor,lint,roi}.md`), dark brand `galleryBanner` (`#0F172A`), and `qna` pointing to GitHub Discussions.
- **Full-Feature P2 npm Package Budget & Distribution Alignment (ADR-0057):** Updated P2 npm package budget ceilings (`800` files, `3.5 MB` tarball, `12 MB` unpacked) with Hub-isolation guards across `npm_package_budget_sentinel.py`, `package.json`, `scripts/package_dist.py`, and packaging parity suites.

### Fixed
- **VS Code Command Palette & SEO (`editors/vscode/package.json`):** Removed duplicate `"Synapse Hub: "` prefixes from 14 commands that already declare `"category": "Synapse Hub"`, curated top 5 Marketplace `keywords`, and removed redundant `"Other"` category with regression guards in `tests/general/test_vscode_extension.py`.
- **CI/CD Resilience (`gate_07_infer_linter.py` & `nightly-mutation.yml`):** Added configurable `_resolve_infer_linter_timeout()` (`SYNAPSE_GATE7_LINT_TIMEOUT`, default `180s`) to eliminate macOS Intel xdist CPU-contention 60s timeouts in `validate_skills.yml`, and scoped `nightly-mutation.yml` live AST mutation to `tools/security/cvss_calculator.py` (`100.0%` live kill score in ~15s) to eliminate 30-minute timeouts.

## [5.9.4] - 2026-12-17

### Changed
- **VS Code Marketplace README (`editors/vscode/README.md`):** Overhauled extension documentation for VS Code & Cursor Marketplace with Marketplace install instructions, animated walkthrough, 3-group QA Sentinel Toolkit table, default keyboard shortcuts, full 7-setting configuration reference, truthful LSP/Workspace Trust bounds, and fixed pytest paths.
- **Documentation & Issue Forms:** Linked the 13-page GitHub QA Wiki handbook from `README.md`, `README.en.md`, `docs/CONTRIBUTING.md`, `docs/CONTRIBUTING.en.md`, and `.github/ISSUE_TEMPLATE/config.yml`, and refreshed issue form placeholders.

## [5.9.3] - 2026-12-16

### Performance & Quality Engineering
- **In-Process CLI Test Harness (`tests/helpers/cli_harness.py`):** Migrated 124 pure-Python CLI test suites from subprocess spawning to hermetic in-process execution, cutting `slow`-tier files by 53.6% (`233 -> 108`), raising fast-tier throughput by ~57%, and lifting measured `tools/` coverage from ~80.2% to **83.26%**.
- **Test Suite Consolidation & Parametrization:** Consolidated 30 fragmented wave/audit/gate/sibling test files into cohesive domain suites and parametrized repetitive BVA/profile blocks with zero assertion loss.
- **Content-Hashed Incremental Scan Cache (Gate 7 & Gate 8):** Added pure SHA-256 ADR-0071 runtime caching (`--no-cache` / `SYNAPSE_NO_LINT_CACHE=1`) across `tools/lint/infer_linter.py` (including cross-file POM assertion map) and `tools/lint/micro_mutator.py`, shrinking static mutation artifacts from `110 MB` to `<1 MB` and cutting `verify_all.py --mode hub --fast` from `~22s` to **`~3.7s`**.
- **CI/CD Rebalancing & Quality Gate Hardening:** Right-sized `_reusable_verify_suite.yml` slow shards from 6 to 3 with `--dist loadgroup`, aligned `nightly-mutation.yml` to the accelerated fast tier with locked hash installs, and hardened all 11 Quality Gates (`GateExecutionContext`, `NON_STRICT_PASS_STATUSES`, and fast-mode stale perf handling).

## [5.9.2] - 2026-12-16

### Fixed
- **Docker Sandbox CI Resilience:** Raised the default `docker info` availability check timeout in `tools/runtime/docker_sandbox_runner.py` from `5.0s` to `15.0s` (configurable via `timeout` parameter) to eliminate false timeouts under parallel Linux CI load.
- **Coverage-Instrumented Benchmark Stability:** Detected active in-process `coverage.py` / `pytest-cov` frame tracing in `tests/general/test_real_world_fpr_runner.py` while keeping the strict `50ms` p95 SLA enforced for normal and uninstrumented CLI runs.

## [5.9.1] - 2026-12-16

### Fixed
- **Lean npm Tarball Compatibility for `/super-plan`:** Added a zero-dependency fallback in `tools/reasoning/self_discover_engine.py` when Hub-only `tools/hub/playbook_paths.py` is not bundled in the lean `@teevee98/synapse-hub` npm package, restoring full client-mode CLI parity across all 7 workflows.
- **Python 3.10 Compatibility & Packaging Parity:** Added `tomli` fallback for `tomllib` in `tests/core/test_package_release.py` and finalized `v5.9.0` ADR-0071 packaging paths, `tools/hub/` split references, subpackage test roots, and Vietnamese i18n hashes across all release channels.

## [5.9.0] - 2026-12-16

### Added
- **Workspace Hygiene & `.synapse/runtime/` Containment (`ADR-0071`):** Added `tools/core/workspace_hygiene.py` (allowlisted, git-tracked-safe cleaner with path-traversal protection and `--dry-run`/`--apply`/`--json` CLI), `tools/hub/playbook_paths.py` (dual-mode consolidated/legacy path resolver), and `tools/hub/test_layout_migrator.py` (AST-safe domain test classifier).
- **Hub-Internal Domain Package (`tools/hub/`):** Split 35 Hub-only maintenance, release, and governance modules out of `tools/core/` into `tools/hub/` with PEP 562 backward-compatible `_LAZY_ALIASES` in `tools/core/__init__.py`.

### Changed
- **Top-Level Playbook, Schema & CI Consolidation:** Consolidated `standards/`, `testing/`, `automation/`, `test-design/`, and `requirement/` into `playbooks/*`, merged `schemas/universal_ir.schema.json` into `docs/schemas/`, moved CI templates from `integrations/ci-cd/ci/` to `templates/ci/`, and organized 22 standalone docs (including `TEST_INFRA.md`) into `docs/{guides,reference,audits}/`.
- **19-Domain `tests/` Layout:** Migrated all 425 flat `tests/test_*.py` suites into 19 domain subpackages matching `tools/` (`tests/core/`, `tests/lint/`, `tests/orchestration/`, `tests/mcp/`, etc.) with a session-scoped `repo_root` fixture in `tests/conftest.py`.
- **Packaging & Root Hygiene:** Removed 35 manual `!tools/core/*.py` exclusion lines from `package.json`, consolidated `requirements-extras.txt` into `pyproject.toml::[project.optional-dependencies]`, removed tracked temporary cache file `tools/test_cache_tmp.*.json`, and expanded `.vscode/settings.json` explorer nesting and exclusions.

## [5.8.2] - 2026-12-16

### Fixed
- Codex global sync now upgrades both original Synapse Hub `AGENTS.md` templates in place and removes the duplicate left by earlier upgrades. It preserves personal notes and leaves edited templates untouched.
- Local MCP configuration now resolves a runnable Python interpreter for macOS desktop clients.

## [5.8.1] - 2026-12-14

### Added
- **Bilingual 60 FPS Animated WebP Walkthrough Demos:** Added 22-second 60 FPS 24-bit walkthrough demos (`docs/diagrams/synapse-demo.webp`, `docs/diagrams/synapse-demo.vi.webp`, and matching `website/public/` assets) illustrating AI fake-pass PR blocking, 1-click VS Code Quick Fixes, and 11/11 DoD Quality Gate verification across `README.md`, `README.en.md`, and the Docs Website (`/` & `/vi/`).

### Changed
- **VS Code Extension Icon Synchronization:** Updated `editors/vscode/media/icon.png` (256x256 transparent PNG) and `editors/vscode/media/shield.svg` (24x24 Activity Bar monochrome vector) to match the Synapse neural S-logo across Marketplace, Docs Website, and GitHub banners.

## [5.8.0] - 2026-12-14

### Added
- Run `synapse-hub sync-hosts` to synchronize rules, skills and MCP settings across installed AI hosts. Use `--check` to inspect the current state or `--dry-run` to preview changes.
- Mobile QA checks now cover Android Vitals, iOS MetricKit and OWASP MASVS 2.1.

### Changed
- Separated core QA tools from optional runtime profiles.
- Expanded the Vietnamese documentation portal and added incremental translation for updated pages.

### Fixed
- Improved Git Bash detection on Windows and TOML parsing on Python 3.10.

## [5.7.4] - 2026-12-13

### Added
- **Docs Website Vietnamese 51-Skill Localization:** Added localized Vietnamese summaries and `/vi/skills/<id>` pages for all 51 QA skills in `website/i18n/vi.json`, `tools/report/generate_docs_site.py`, and `InteractivePlayground.vue`, plus direct Docs Website & Homebrew Tap links in `README.md` and `README.en.md`.

### Fixed
- **Strict Mypy Ratchet & Win32 Typing Parity (380/380 Clean):** Narrowed `IssueDraft` literal provider in `tools/report/flaky_outbox.py`, typed generic dict/cursor annotations in `tools/contrib/flaky_trackers.py`, and guarded `os.getuid`/`os.getgid` for Win32 strict mypy in `tools/runtime/docker_sandbox_runner.py`.
- **Bandit SAST Gate Cleanliness:** Annotated verified safe calls (`B310` pinned `https://api.github.com` in `tools/report/github_pr_annotator.py` and `B108` ephemeral container `--tmpfs` mount in `tools/runtime/docker_sandbox_runner.py`).

## [5.7.3] - 2026-12-13

### Changed
- Maintenance & version release v5.7.3.

## [5.7.2] - 2026-12-13

### Changed
- Maintenance & version release v5.7.2.

## [5.7.1] - 2026-12-13

### Changed
- Maintenance & version release v5.7.1.

## [5.7.0] - 2026-12-13

### Changed
- Maintenance & version release v5.7.0.

## [5.6.0] - 2026-12-13

### Added
- **CLI DX Stratification & 4 Explicit Namespaces (ADR-0059):** Upgraded `tools/core/cli_specs.json` into a single-source metadata catalog (`172` canonical commands, `77` aliases, `249` accepted names), elevated **14 Core CLI** daily commands (`lint`, `fix`, `verify`, `mutate`, `distill`, `analyze`, `export-excel`, `scaffold-tc`, `mcp-serve`, `lsp`, `doctor`, `new`, `init`, `roi`), added dedicated namespace routers (`hub`, `admin`, `eval`, and domain-grouped `lab`), task-oriented bilingual `--help`, `help --search` / `--group` / `--legacy`, and canonical-only `--help --all` while keeping 100% backward-compatible top-level aliases and ADR-0057/ADR-0058 budgets (`500/500` npm files, `p50 <= 100ms` Node `--help`).
- **Interactive `synapse-hub init` Stack & CI Workflow Wizard:** Upgraded `tools/core/init_config.py` to auto-detect Playwright, Pytest, Cypress, and Katalon projects, recommend `starter`/`standard`/`enterprise` profiles, generate `.synapse.json`, and emit ready-to-run pinned GitHub Actions (`.github/workflows/synapse-qa-gates.yml`) or GitLab CI workflows.
- **100% Local Executive ROI Dashboard (`synapse-hub roi` / `dashboard --mode roi`):** Added zero-network `tools/contrib/roi_history_analyzer.py` and zero-CDN inline-SVG HTML renderer quantifying fake passes blocked, hard sleeps eliminated, and secret leaks prevented (strictly redacted) across local Git commit history while excluding vendor/generated files (`node_modules/`, `*.d.ts`, `*.svg`, lockfiles).
- **Auto-Generated Bilingual CLI Reference & Drift Sentinel:** Added `--check-cli-metadata`, `--sync-cli-docs`, and `--check-cli-docs` in `tools/lint/cli_schema_sentinel.py`, generating 100% of canonical commands, Cookbook recipes, and the 1:1 Alias Index into `docs/CLI_REFERENCE.md` and `docs/CLI_REFERENCE.en.md`.

### Fixed
- **Windows CI Startup Benchmark & Gate 11 Cold-Start Resilience:** Scaled NTFS/Defender subprocess timeouts on Windows (`180s`/`120s`) in `tests/test_cli_startup_latency.py` and `scripts/benchmark_npx_latency.py`, and calibrated Windows cold-import budget (`2.5s` on `nt`, strict `1.0s` on POSIX) in `tests/test_gate_11_all_15_tiers.py`.
- **Playwright WebKit Navigation Hang in CRM E2E Shard 4/4:** Added bounded `waitForDomLoaded(25000)`, `waitUntil: 'domcontentloaded'` in `LoginPage.navigate()`, and explicit `actionTimeout`/`navigationTimeout` in `examples/playwright-crm-suite/playwright.config.ts`.

## [5.5.4] - 2026-12-13

### Changed
- Maintenance & version release v5.5.4.

## [5.5.3] - 2026-12-13

### Performance
- **Weighted LPT 6-Way Slow Sharding:** Added deterministic static execution weights (`compute_file_shard_weight`) in `tools/hub/pytest_tier_classifier.py` and `tests/conftest.py` and scaled `_reusable_verify_suite.yml` slow packaging/subprocess verification from 4 shards to 6 balanced parallel shards (preserving merged `>= 80%` coverage enforcement).
- **Zero-Overhead Docker Release Fast-Path:** Skipped redundant runner provisioning and pip install in `docker.yml::verify` when `inputs.verified_by_release == true` (fail-closed on PR/manual runs) and removed unused QEMU emulation for native `linux/amd64` GHCR builds.

## [5.5.2] - 2026-12-13

### Performance
- **Unified Single-Verification Release Orchestrator (ADR-0056):** Added `.github/workflows/_reusable_verify_suite.yml` and `.github/workflows/release.yml` so each `v*` tag verifies 11 Quality Gates and 100% of tests (`>= 80%` merged coverage) once before fanning out in parallel to inlined OIDC publish jobs (NPM, GitHub Packages, PyPI PEP 740, VS Code Marketplace) and reusable Docker/Binaries workflows.
- **Fast/Slow Test Tiering & Deterministic Sharding (ADR-0056):** Added `tools/hub/pytest_tier_classifier.py` and zero-dependency `tests/conftest.py` hooks separating Fast Unit (`1,795` tests in `16.68s`) from Slow Packaging/Subprocess (`2,468` tests sharded evenly `1,234 / 1,234`), sharded `windows-latest` 2-way in `validate_skills.yml`, and enabled explicit `pytest-xdist` in `publish_pypi.yml`.
- **Playwright E2E Parallelism & Caching:** Increased `ci_quality_gates.yml` `e2e-crm-suite` `max-parallel` from `2` to `4`, added SHA-pinned `actions/cache` for `~/.cache/ms-playwright`, and added a PR-only docs fast-path.

### Changed
- **Release Monitoring & CI SLO Observability:** Updated `tools/hub/hub_publisher.py` to monitor `release.yml` (with `publish_npm.yml` fallback) and added `classify_workflow_run_outcomes` / `render_release_slo_markdown` in `tools/report/ci_summary_generator.py`.

## [5.5.1] - 2026-12-12

### Security
- **Hermetic Lockfile CVE Remediation:** Upgraded `cryptography==51.0.1`, `cffi==2.1.1`, `filelock==4.5.1`, `setuptools==84.2.1`, and `wheel==0.48.0` in `requirements.lock` with full multi-platform SHA-256 hashes (eliminating all 42 `pip-audit` vulnerabilities).

### Fixed
- **Python 3.10 Hermetic Lockfile & Governance Compatibility:** Pinned Python 3.10-compatible `more-itertools==11.1.0`, `regex==2026.9.29`, and `pbr==7.1.3; python_version < '3.11'` in `requirements.lock`, and added a `tomli` fallback for `tomllib` in `tests/test_maintainability_governance.py`.
- **Cross-Platform Windows & Linux CI Hardening:** Restored `import msvcrt` on Win32 in `tools/core/file_lock.py`, fixed `mypy --platform win32` guards across `tools/core/setup_project.py`, `tools/core/agent_runner.py`, and `tools/orchestration/worktree_manager.py`, guarded cross-drive `os.path.relpath` in `tools/core/codemod_tool_imports.py` and `tools/context/lookup_tc.py`, and fixed case-sensitive Linux screenshot path resolution in `tests/test_wave2_coverage_uplift.py`.
- **PyInstaller & Standalone Agensi Packaging Parity:** Added dual-mode `pentest_scope_guard` import fallback in `tools/api/api_fuzzer.py` and expanded `tools/*` package search paths in `scripts/build_standalone_binary.py`.

## [5.5.0] - 2026-12-12

### Added
- **Zero-Cycle Dependency Architecture & Boundary Guard (ADR-0054):** Eliminated all circular imports across all 359 Python modules (`0` Tarjan SCC cycles) and enforced `tools/lint/arch_boundary_guard.py` in governance tests.
- **Hermetic Cross-Platform Supply Chain (ADR-0054):** Pinned 85/85 packages in `requirements.lock` with multi-platform `--hash=sha256:` digests, pinned 24/24 `apt-get` packages in `Dockerfile`, enabled `--require-hashes` across Docker/GitHub/GitLab CI, and added `tools/lint/lockfile_hash_auditor.py`.
- **Modular Zero-Python Native Node.js Linter (ADR-0054):** Decomposed `bin/native-linter.js` into a 340-LOC facade backed by 4 modules under `bin/lib/` with `node --test` coverage.
- **80% Global Coverage Ratchet & Nesting Ceiling (ADR-0055):** Added 9 deterministic unit/CLI coverage suites lifting `tools/` statement coverage from `75.60%` to `80.25%` (`4,367` tests passing across main, `aut_api`, and Node suites, `0` failed), ratcheted `[tool.coverage.report] fail_under = 80`, and locked an AST compound nesting ceiling in `tests/test_maintainability_governance.py`.

### Changed
- **Zero-Waiver Global Strict Mypy (ADR-0055):** Resolved 660 strict type errors across all 156 legacy waiver modules and removed all `tools.*` mypy waivers from `pyproject.toml` (`mypy tools`: 359/359 source files clean under pure `strict = true`).
- **Facade-Preserving Monolith Decomposition & Complexity Cleanup (ADR-0053 & Simplify):** Decomposed 5 legacy monoliths with 100% export parity and flattened all 27 senior code review `Should fix` findings (`senior_code_review.py --strict`: `APPROVED`, `0` findings).

### Fixed
- **Latent Production Bugs Caught by Strict Verification:** Fixed mismatched `record_failed_fix` kwargs in `tools/heal/auto_heal_reflexion.py`, fixed `NoneType.__format__` crash on missing mutation score in `tools/hub/telegram_bot.py:_cmd_verify`, and restored standalone CLI `sys.path` bootstrap across 6 scripts.

## [5.4.2] - 2026-12-11

### Fixed
- **MCP Deferred Startup Concurrency & Stdio Isolation:** Guard superseded `synapse-mcp-startup` background workers across `_reset_startup_state()`, join completed startup workers with bounded deadlines in `wait_for_startup_ready()`, and replace non-thread-safe `contextlib.redirect_stdout` calls in `tools/mcp/mcp_server.py` with a ref-counted, lock-protected `_redirect_stdout_to_stderr()` guard (95.0% diff-scoped live mutation score, 5/5 cross-OS CI matrix pass).

## [5.4.1] - 2026-12-11

### Changed
- Maintenance & version release v5.4.1.

## [5.4.0] - 2026-12-11

### Changed
- Maintenance & version release v5.4.0.

## [5.3.0] - 2026-12-09

### Added
- **Playwright Trace & DevTools Recorder to Clean POM (`trace2pom` / `trace-to-pom`):** Add `tools/transpiler/trace_to_pom.py` with zip-slip/zip-bomb guards, semantic locator ranking (`role > test_id > label > placeholder > text > css > xpath`), PII redaction via `TrafficConverter`, `OmniEmitter` Clean POM generation, and `infer_linter` self-gate (`tests/test_trace_to_pom.py`, 95.0% live mutation score).
- **Deterministic AI Agent-Under-Test Regression Harness (`aut-harness` / `agent-aut`):** Add `tools/ai/agent_aut_harness.py` for offline fail-closed cassette replay (`strict_consistency`), tool-call trajectory assertions (`exact_order`/`subsequence`/`unordered`, forbidden tools, required arguments, loop caps), indirect prompt-injection & secret exfiltration guardrails (reusing `ai_eval_sentinel.detect_adversarial_injection` and `vcr_cassette_guard.sanitize_payload`), and per-turn/aggregate token, latency, and USD cost budget gates (`tests/test_agent_aut_harness.py`, 100.0% live mutation score).
- **VS Code Extension 2.0 — Inline CodeLens, Bidirectional RTM Go-to-Definition & RAM LSP 3.17 Bridge:** Extend `tools/mcp/qa_lsp_server.py` with `textDocument/codeLens` and `textDocument/definition` (`REQ`/`AC`/`YC` bidirectional navigation with `RLock` mtime-cached indexing and `didSave` invalidation); add zero-dependency `editors/vscode/src/codeLens.js` + `editors/vscode/tests/codelens.test.js` with strict `vscode.workspace.isTrusted` subprocess isolation, inline `Run Impact` / `Mutate` CodeLenses, and opt-in `synapse.enableLspBridge` stdio bridge (`tests/test_qa_lsp_codelens_rtm.py`, 85.0% live mutation score).

### Changed
- Register `trace2pom` and `aut-harness` declaratively in `tools/core/cli_specs.json`, `bin/agent-qa.js`, and `tools/tools_schema.json` (108/108 tools, 0 drift; 168 canonical CLI commands / 245 names including aliases), and sync `skills-lock.json` (51/51 skills) plus README & CLI Reference documentation.

## [5.2.2] - 2026-12-06

### Changed
- Clarify natural conversational reply style in `AGENTS.md` (Section 2, preserving the byte-immutable Section 0-1.1 KV-cache prefix and `<= 3350` token budget) and `tools/core/sync_agent_rules.py` (`CLIENT_INVARIANTS_MD` #16 and `generate_codex_agents_md`) so Codex and client bridges reply naturally in the user's language without clipped/terse terminal phrasing or raw English rule-jargon mixing, while keeping code, identifiers, CLI commands, and commits strictly in English.
- Re-sync client AI bridge templates (`templates/ai_bridges/*`) and add 4-scenario regression coverage in `tests/test_codex_reply_style_bridge.py`.

## [5.2.1] - 2026-12-01

### Fixed
- Enable `--parallel` test execution in `publish_npm.yml` and `docker.yml` release verification workflows and share M7 packaging fixtures to keep CI DoD runs well within timeouts.
- Isolate `GITHUB_ACTIONS`/`CI` offline environment guards cleanly inside release-update simulation tests.

## [5.2.0] - 2026-12-01

### Added
- Add installation-scoped release status cache (`~/.agent_memory/update_cache.<digest>.json`) and cross-process `.refresh` / `.apply` directory leases shared across Python and Native Node.js.
- Add non-blocking SessionStart hooks (`Antigravity` and `Claude`), `agent-qa update --status`, MCP `initialize.instructions` + read-only `synapse_update_status` tool, and trust-guarded VS Code extension update notices.
- Enforce install-ownership boundaries across `git clone`, `npm -g`, `pip`/`pipx`/`uv`, project-local `node_modules`, `npx`, and Antigravity/client owned assets.

### Fixed
- Include root plugin descriptors (`plugin.json`, `agents_manifest.json`, `LICENSE`, `NOTICE`, `README.md`, `commands/`) inside built Python wheels for clean `setup --global --session-hooks` parity.

## [5.1.1] - 2026-12-01

### Fixed
- Preserve literal types for formal contract outcomes, race schedule scope and solo verification summaries so they pass static type checking.

## [5.1.0] - 2026-11-30

### Added
- Report witness counts for sampled contracts and exploration limits for deterministic race schedules.
- Record property evidence in SQLite and check its freshness after source changes.
- Prepare and score paired blind skill comparisons offline.

## [5.0.2] - 2026-11-30

### Changed
- Maintenance & version release v5.0.2.

## [5.0.1] - 2026-11-29

### Changed
- Maintenance & version release v5.0.1.

## [5.0.0] - 2026-11-29

### Changed
- Maintenance & version release v5.0.0.

## [4.11.0] - 2026-11-27

### Changed
- Maintenance & version release v4.11.0.

## [4.10.1] - 2026-11-27

### Changed
- Maintenance & version release v4.10.1.

## [4.10.0] - 2026-11-26

### Changed
- Maintenance & version release v4.10.0.

## [4.9.0] - 2026-11-25

### Changed
- Maintenance & version release v4.9.0.

## [4.8.5] - 2026-11-25

### Changed
- Maintenance & version release v4.8.5.

## [4.8.4] - 2026-11-25

### Changed
- Maintenance & version release v4.8.4.

## [4.8.3] - 2026-11-24

### Changed
- Maintenance & version release v4.8.3.

## [4.8.2] - 2026-11-24

### Changed
- Maintenance & version release v4.8.2.

## [4.8.1] - 2026-11-24

### Changed
- Maintenance & version release v4.8.1.

## [4.8.0] - 2026-11-23

### Changed
- Maintenance & version release v4.8.0.

## [4.7.5] - 2026-11-23

### Changed
- Maintenance & version release v4.7.5.

## [4.7.4] - 2026-11-22

### Changed
- Maintenance & version release v4.7.4.

## [4.7.3] - 2026-11-22

### Changed
- Maintenance & version release v4.7.3.

## [4.7.2] - 2026-11-21

### Changed
- Maintenance & version release v4.7.2.

## [4.7.1] - 2026-11-21

### Changed
- Maintenance & version release v4.7.1.

## [4.7.0] - 2026-11-20

## [4.7.0] - 2026-11-20

### Added
- **Manual QA Cursor Rule (`.cursor/rules/manual-qa.mdc`)**: 6 core rules dedicated to Manual QA, ISO/IEC/IEEE 29119-3 standards, zero-speculative language enforcement, pre-delivery linting, on-demand checklist querying, and mandatory practical edge cases (whitespace trim baseline & payment redirect resilience).
- **`manual-qa` Profile in `skills_manifest.json`**: Standardized profile for manual testing workflows (`review-spec`, `rbt-manual-testing`, `gherkin-to-suite`, `tot-exploratory-testing`, `manual-qa-and-rtm-bridge`) while preserving backwards compatibility for `enterprise-rbt`.
- **On-Demand 0-Token Checklist Query Tool (`tools/manual/checklist_query.py`)**: Stdlib-only query engine for `field_validation_checklist.md` supporting 25 field types and 8 invariants (including `payment-ui-latency`) with `--list`, `--fields`, `--invariants`, and `--format` flags; registered via CLI subcommand `checklist`.
- **Context-Aware Linter Profiles & Semantic Rules in `tools/lint/manual_tc_linter.py`**: Added `--profile` (`default`, `crud`, `auth-payment`, `api-integration`, `ui-readonly`), inline comment support (`<!-- synapse-linter-profile: ... -->`), and mandatory semantic rules S1-S3 with `--strict-semantic` flag.
- **ISO/IEC/IEEE 29119-3 Exit Report & SBTM Charter**: Extended `testing/manual/manual-qa-and-rtm-bridge/SKILL.md` with Section 5 (Execution Summary, Defect Breakdown, DRE/leakage metrics, Residual Risks, Sign-off matrix) and Section 6 (SBTM Charter Sheet with task breakdown percentages and debrief records).
- **BRD Mode in Specification Reviewer (`tools/orchestration/goldfish_review.py`)**: Added `--mode brd` re-weighting vectors to Comprehension (25%), Business Rules (25%), Assertion Rigor (25%), and Boundary Coverage (25%), exempting teardown hooks and DOM PageClass/selector requirements for business requirements.
- **Invariant 8 & Whitespace Baseline in `field_validation_checklist.md`**: Added `payment-ui-latency` covering Slow Network double-click, browser interrupt during payment redirect, session TTL, and explicit whitespace & trim() baselines across text inputs.
- **Shift-Left Inquiries in `requirement/workflows/analyze_requirement_document.md`**: Added default Q&A register inquiries for Whitespace & Trim policy and Payment UI Latency & redirect interrupts.
- **Katalon Architecture Separation**: Extracted Katalon Studio reference guide (`automation/shared-utils/clean-pom-crafter/references/katalon_pom.md`) and Angular/PrimeNG preset (`references/angular_primeng_preset.md`), establishing framework-agnostic universal Clean POM.

### Changed
- **Scope Isolation for Automation Invariants**: Clarified Clean POM and Smart Waits rules in `AGENTS.md`, `.cursor/rules/agents.mdc`, and AI bridges as applying to automation code only and exempting Manual QA markdown specs.
- **Canonical Lockfile Dual-Parity**: Maintained byte-for-byte dual parity between `skills-lock.json` (canonical) and `.skill-lock.json` (compatibility mirror) with synchronized canonical SHA-256 digests.
- **Audit Remediation (Groups A, B, C)**: Fully reconciled tool paths across documentation, refined Skill-First Hard Blocker with Inquiry exemption, expanded k6 globs, standardized 6-tier locator hierarchy, and eliminated machine-specific absolute paths.

## [4.6.5] - 2026-11-20

### Changed
- Maintenance & version release v4.6.5.

## [4.6.4] - 2026-11-19

### Changed
- Maintenance & version release v4.6.4.

## [4.6.3] - 2026-11-19

### Changed
- Maintenance & version release v4.6.3.

## [4.6.2] - 2026-11-19

### Changed
- Maintenance & version release v4.6.2.

## [4.6.1] - 2026-11-19

### Changed
- Maintenance & version release v4.6.1.

## [4.6.0] - 2026-11-19

### Changed
- Maintenance & version release v4.6.0.

## [4.5.1] - 2026-11-19

### Changed
- Maintenance & version release v4.5.1.

## [4.5.0] - 2026-11-17

### Changed
- Maintenance & version release v4.5.0.

## [4.4.3] - 2026-11-17

### Changed
- Maintenance & version release v4.4.3.

## [4.4.2] - 2026-11-17

### Changed
- Maintenance & version release v4.4.2.

## [4.4.1] - 2026-11-17

### Changed
- Maintenance & version release v4.4.1.

## [4.4.0] - 2026-11-17

### Changed
- Maintenance & version release v4.4.0.

## [4.3.1] - 2026-11-17

### Changed
- Maintenance & version release v4.3.1.

## [4.3.0] - 2026-11-16

### Changed
- Maintenance & version release v4.3.0.

## [4.2.5] - 2026-11-16

### Changed
- Maintenance & version release v4.2.5.

## [4.2.4] - 2026-11-16

### Changed
- Maintenance & version release v4.2.4.

## [4.2.3] - 2026-11-16

### Fixed
- **CI Parallel Runner Race Conditions:** Eliminated transient sdist build collision on parallel runners in `tools/verify_all.py`, `scripts/package_dist.py`, and `tools/package_release.py` by excluding `*.egg-info` and `synapse_hub-*` staging trees.
- **Repository Hygiene & File Nesting:** Streamlined root filesystem by relocating community docs to `.github/` and enabling IDE file nesting via `.vscode/settings.json`.

## [4.2.2] - 2026-11-16

### Changed
- Maintenance & version release v4.2.2.

## [4.2.1] - 2026-11-15

### Changed
- Maintenance & version release v4.2.1.

## [4.2.0] - 2026-11-15

### Changed
- Maintenance & version release v4.2.0.

## [Unreleased]

## [4.1.5] - 2026-11-15

### Added
- **Release Packaging Parity & Distribution Resources:** Added full routing and hydration support to Python wheel (`.whl`), packaging `.agents` skills, rules, agents, workflows, and `skills_manifest.json` with 100% parity to npm tarball.
- **Dynamic CLI Registry & Command List:** Implemented `get_registered_commands()` introspecting registered subparsers directly from registry; added `agent-qa help --json` and `agent-qa help --markdown` for dynamic command documentation; eliminated brittle static test counts and command counts.
- **Direct CLI & API Consent Boundaries:** Mandated `--confirm` flag (or `SYNAPSE_FORCE_PURGE=1`) for destructive database purge in `tools/db_sandbox.py audit --apply`, enforced explicit consent validation in `ApiFuzzer.execute_request(..., dry_run=False)` prior to socket dispatch, and implemented socket-level IP binding against DNS rebinding / TOCTOU.
- **Canonical Skill Folder Content Digest:** Unified canonical SHA-256 tree hashing in `tools/skill_canonical_digest.py` across generator, validator, and CI, ensuring byte-level deterministic locking without in-place modification during verification.
- **Unclassified Workspace Task Routing & Token Floor:** Preserved task-specific primary skills and task rules when `task_type` is explicitly specified on unclassified workspaces, with structured `TokenCapExceededError` on boundary starvations and content-digest cache invalidation.
- **Scientific Token Engineering & Clean Benchmark Reporting:** Standardized measurement taxonomy (`static_estimate`, `synthetic`, `provider_reported_input_tokens`, `provider_reported_output_tokens`), clean JSON benchmark stdout, and `ProviderUsageAdapter`.
- **Quality Metrics & CI Semantics:** Separated Line Coverage (>= 60.00%) and Branch Coverage (>= 50.00%), Gate 8 valid mutant denominator without counting timeouts as killed or giving fake 100% on empty mutants, and Gate 10 SLA performance provenance metadata with staleness detection.
- **Ecosystem Evidence & Multi-Host Interoperability Sentinel:** Validated 53 skills under pinned Agent Skills reference schema with progressive disclosure, verified 7 host agent platforms with concrete runtime discovery evidence, expanded QC/QA benchmark to 45 challenges across 11 failure domains with paired comparison, and eliminated ungrounded superlative ranking claims.

### Fixed
- **Cross-Platform UTF-8 Stdio & Path Handling:** Configured UTF-8 encoding across stdout/stderr streams and resolved Windows path separators and temporary directory handling in `tools/mcp_server.py`, `tools/validate_skills_schema.py`, and `tests/test_packaging_parity.py`.

## [4.1.4] - 2026-11-14

### Added
- **Attribution & License Integrity Guard:** Mandated full MIT license headers and author attribution (`Thế Vị (@TeeVee98)`) across 178 codebase files.
- **Enterprise Audit Report:** Published `AUDIT_REPORT.md` providing comprehensive root cause analyses and remediation matrices across P0-P2 findings.
- **Dynamic Token Baseline Enumeration:** Automated dynamic enumeration of all 53 skills and 13 rules in `tools/core/token_estimator.py` without hardcoded static multipliers.
- **Out-of-Scope Isolation Invariant:** Formalized protocol in `AGENTS.md` and `.agents/rules/systematic-debugging.md` forbidding ad-hoc modifications or dummy bypasses on unrelated files when verification fails.
- **Hardened Anti-Fake-Pass Sentinel (Gate 7):** Upgraded `tools/infer_linter.py` to detect and block dummy exception suppressions (`_ = err`, `_ = False`, `const _ = e;`) across Python, TypeScript, and Groovy test suites.

## [4.1.3] - 2026-11-14

### Added
- **Hard-Capped Token Budget Invariant:** Enforced strict mathematical hard cap (`count_tokens(output) <= token_budget`) across all budget tiers in `tools/distill_log.py`, reserving metadata envelopes and handling low-budget fallbacks (`BUDGET_BELOW_MINIMUM`).
- **Synchronized Exact BPE Token Benchmark:** Resolved CLI path resolution discrepancy in `tools/benchmark_swarm_context.py`, synchronizing Track 1 (2,396 -> 423 tokens, 82.35%) and Track 2 empirical measurements to match native `cl100k_base` execution down to single tokens.
- **Benchmark Drift Sentinel:** Implemented regression test `test_benchmark_report_drift_sentinel` in `tests/test_benchmark_context.py` ensuring committed documentation matches live runner execution.
- **Explicit Tokenizer Scope Disclosure:** Documented `cl100k_base` BPE scope and engine metadata across benchmark reports and CLI outputs.

## [4.1.2] - 2026-11-14

### Added
- **Hardened Anti-Fake-Pass Sentinel (Gate 7):** Upgraded `tools/infer_linter.py` to detect and block dummy exception suppressions (`_ = err`, `_ = False`, `const _ = e;`) across Python, TypeScript, and Groovy test suites.
- **Out-of-Scope Isolation & Stop-and-Report Invariant:** Formalized behavioral protocol in `AGENTS.md` and `.agents/rules/systematic-debugging.md` forbidding ad-hoc modifications or workarounds on unrelated files when verification fails.
- **Legacy Debt Baseline:** Generated `tools/.infer_baseline.json` freezing existing internal tool debt to enforce diff-aware strict verification on new code.
- **Log Distiller Conflicting Signals Detection:** Flagged runner exit code 0 paired with failure traces as `⚠️ CONFLICTING_SIGNALS` in `tools/distill_log.py`.
- **Dynamic Token Baseline Enumeration:** Automated dynamic enumeration of all 53 skills and 13 rules in `tools/core/token_estimator.py` without hardcoded static multipliers.

## [4.1.1] - 2026-11-13

### Changed
- Synchronized metric parameters, tool counts (121 internal tools), test counts (880+ passing), and 10 Quality Gates DoD across all bilingual markdown documentation and README files.
- Regenerated AST tool catalog (`docs/TOOL_CATALOG.md` and `tools/TOOL_CATALOG.json`) indexing all 121 enterprise CLI and auxiliary tools.
- Updated version references across VS Code extension documentation, downstream Spoke pinning guides, and architecture specifications.

## [4.1.0] - 2026-11-13

### Changed
- Maintenance & version release v4.1.0.

## [4.0.0] - 2026-11-13

### Changed
- Maintenance & version release v4.0.0.

## [3.10.0] - 2026-11-13

### Changed
- Maintenance & version release v3.10.0.

## [3.9.1] - 2026-11-13

### Changed
- Maintenance & version release v3.9.1.

## [3.9.0] - 2026-11-13

### Changed
- Maintenance & version release v3.9.0.

## [3.8.5] - 2026-11-12

### Changed
- Maintenance & version release v3.8.5.

## [3.8.4] - 2026-11-12

### Changed
- Maintenance & version release v3.8.4.

## [3.8.3] - 2026-11-12

### Changed
- Maintenance & version release v3.8.3.

## [3.8.2] - 2026-11-12

### Changed
- Maintenance & version release v3.8.2.

## [3.8.1] - 2026-11-12

### Changed
- Maintenance & version release v3.8.1.

## [3.8.0] - 2026-11-12

### Changed
- Maintenance & version release v3.8.0.

## [3.7.2] - 2026-11-09

### Changed
- Maintenance & version release v3.7.2.

## [3.7.1] - 2026-11-09

### Changed
- Maintenance & version release v3.7.1.

## [3.7.0] - 2026-11-09

### Changed
- Maintenance & version release v3.7.0.

## [Unreleased]

### Added
- **Dedicated API & Contract Engineer Subagent (`api-engineer`)**: Introduced 9th specialized subagent profile dedicated to OpenAPI 3.x matrices, Pact Consumer-Driven Contract (CDC) testing, schema drift detection, Newman CLI execution, and network route mocking (`.agents/agents/api-engineer.md`). Completely decoupled API test creation from `pom-crafter` and API CLI runs from `test-runner`.
- **Complete Decoupling of 9 Subagents & Tools**: Strictly segmented subagent roles and tooling across the 4 Pillars of QA Intelligence (Manual $\rightarrow$ `test-designer`, Web UI $\rightarrow$ `pom-crafter`, API $\rightarrow$ `api-engineer`, Functional Execution $\rightarrow$ `test-runner`, Performance $\rightarrow$ `perf-engineer`, Autopsy $\rightarrow$ `failure-analyst`, Gatekeeping $\rightarrow$ `quality-gatekeeper`, Probing $\rightarrow$ `live-explorer`, Lead $\rightarrow$ `orchestrator`).
- **Dedicated Test Designer & Manual QA Subagent (`test-designer`)**: Introduced 8th specialized subagent profile dedicated to requirement ambiguity audits, AI-RBT risk matrices, 15-field validation checklists, and 12-column Excel test suite generation (`.agents/agents/test-designer.md`). Decoupled manual testing from `pom-crafter`.
- **Dedicated Performance Engineer Subagent (`perf-engineer`)**: Introduced 7th specialized subagent profile orchestrating JMeter, k6, Locust load profiles, real-time telemetry streaming, and APM bottleneck correlation (`.agents/agents/perf-engineer.md`).
- **FSM Integration**: Registered `test-designer` as an authorized discovery actor in FSM Stage 1 `DISCOVERY`, `api-engineer` in Stage 2 `CODE_SYNTHESIS` and Stage 3 `HEADLESS_EXEC`, and `perf-engineer` in Stage 3 `HEADLESS_EXEC` (`tools/fsm_enforcer.py`).
- **Tool Catalog Ownership**: Assigned dedicated tool ownership across all 9 subagents (`tools/generate_tool_catalog.py`), eliminating cross-agent role overloading.
- **Ecosystem Showcase Updates**: Synchronized `README.md`, `README.en.md`, `templates/welcome.html.tmpl`, `reports/WELCOME.html`, `tools/dashboard_generator.py`, and `reports/PROJECT_DASHBOARD.html` to showcase all 9 specialized subagent profiles.

## [3.6.0] - 2026-11-09

### Changed
- Maintenance & version release v3.6.0.

## [3.5.1] - 2026-11-09

### Changed
- Maintenance & version release v3.5.1.

## [3.5.0] - 2026-11-09

### Changed
- Maintenance & version release v3.5.0.

## [3.4.0] - 2026-11-09

### Changed
- Maintenance & version release v3.4.0.

## [3.3.0] - 2026-11-08

### Changed
- Maintenance & version release v3.3.0.

## [3.2.4] - 2026-11-08

### Changed
- Universal version bump to v3.2.4 across all 18 polyglot manifests, configs, and tool entrypoints.
- Integrated `tools/ui_server.py` into atomic version bumper (`tools/bump_version.py`).

### Security & Hardening
- Complete verification of 10 DoD Quality Gates and zero critical defects across active test suites.
- Production-grade package distribution integrity and cross-platform runtime guarantees.

## [3.2.3] - 2026-11-06

### Added
- Interactive QA Mission Control Web UI dashboard (`tools/ui_server.py`).
- Jira TMS Synchronization Bridge (`tools/tms_sync_bridge.py`).
- Quality Trends Analytics engine (`tools/trend_analytics.py`).
- Docker all-in-one container image & compose orchestration.
- VS Code Extension integration (`editors/vscode`).
- Bilingual CLI internationalization engine (`tools/core/i18n.py`).

### Security
- Fixed Path Traversal vulnerability on Mission Control `/reports/` endpoint.
- Restricted CORS headers to localhost/127.0.0.1 origins with spoofing prevention.
- Enforced Hub-Spoke workspace isolation to eliminate client data leakage into Hub root.

### Fixed
- Added `--target` argument support to project bootstrap CLI (`tools/setup_project.py`).
- Fixed silent pass vulnerability in generated Git pre-push hook.
- Added strict `NO_COLOR`, `TERM=dumb`, and `isatty` compliance suppressing ANSI escapes.
- Excluded `.lock` files from npm package distribution (`package.json`).
- Synchronized documentation skill count to 53 standardized QA skills.

## [3.2.2] - 2026-11-06

### Changed
- Maintenance & version release v3.2.2.

## [3.2.1] - 2026-11-06

### Changed
- Maintenance & version release v3.2.1.

## [3.2.0] - 2026-11-05

### Changed
- Maintenance & version release v3.2.0.

## [3.1.2] - 2026-11-05

### Changed
- Maintenance & version release v3.1.2.

## [3.1.1] - 2026-11-05

### Changed
- Maintenance & version release v3.1.1.

## [3.1.0] - 2026-11-05

### Added
- **Cognitive Observer & Tradeoff Sentinel (`tools/synapse_observer.py`):** Anthropic Claude Code observer pattern with high-bar tradeoff detection, anti-nagging memory, file-aware diff parsing, and inner-whitespace sleep detection.
- **Anti-AI Slop & Tone Linter (`tools/humanize_linter.py`):** Lints and swaps 53 AI buzzwords, 16 cliches, and em-dash misuse with CommonMark stateful code fence and inline backtick masking.
- **Enterprise Security Coverage Ledger (`tools/security_coverage_ledger.py`):** Cloudflare mathematical coverage ledger (Surface × Boundary × Subsystem × Attack Class) with RFC 3986 percent-encoding and 19-field schema in Python 3.
- **AI & Multi-Agent Security Hunting Guides:** Added `references/AI-AND-LLM.md` and `references/ATTACK-CLASSES.md` to `security-dast-sentinel`.
- **Anti-Junk Test Protocol:** 4-question Authoring Gate and junk pattern blacklist integrated into `clean-pom-crafter` and `senior-code-review`.
- **Markdown Export:** Added `--output-md` / `-o` export functionality to `tools/senior_code_review.py`.

## [3.0.1] - 2026-11-04

### Fixed
- **Security (MCP Path Traversal):** Enforced `_validate_safe_path()` on `tools/mcp_server.py` endpoints (`_handle_resolve_visual_som_coordinates`, `_handle_compile_gherkin_suite`, `_handle_report_alm_defect`) to prevent directory traversal and arbitrary file reads.
- **Security (SQL Injection):** Sanitized transaction savepoint identifiers in `tools/db_sandbox.py` with alphanumeric regex.
- **Reliability (DB Sandbox):** Replaced hardcoded `users` table query in `tools/db_sandbox.py` with dynamic schema table inspection.
- **Reliability (Process Timeouts):** Added explicit 30s-120s execution timeouts to `subprocess.run` calls in `reversible_sandbox.py`, `senior_code_review.py`, `test_impact.py`, `generate_allure_report.py`, and `bump_version.py`.
- **Git Hygiene:** Replaced broad `git add -A` with tracked-only staging `git add -u` in `tools/bump_version.py` to guard untracked scratch files.
- **Performance:** Added vendor and artifact exclusions (`claude-ecosystem-repos`, `graphify-out`, `.synapse`, `reports`) to `tools/skillspector.py` `SKIP_DIRS`, slashing scan times to ~2s.
- **Documentation:** Fixed script reference in `docs/research/agent_skill_training_analysis.md` to point to `tools/textgrad_mutation_optimizer.py`.

## [3.0.0] - 2026-11-04

### Changed
- Maintenance & version release v3.0.0.

## [2.9.0] - 2026-11-04

### Changed
- Maintenance & version release v2.9.0.

## [2.7.0] - 2026-11-04

### Added
- **Comprehensive Project Audit & Remediation Deliverable (`PROJECT_AUDIT_REPORT.md`):** Complete survey of 51 skills, 101 tool scripts, operational rules, and agent personas with zero unhandled defects.
- **9 New Autonomous Agent Skills (Catalog expanded to 51 skills):**
  - `actor-qa-swarm`: Asynchronous Actor Model message broker and matrix sharding coordinator.
  - `agentless-qa-repair`: Agentless 3-phase automated repair flow (localization, synthesis, minimal diff).
  - `event-stream-qa-orchestrator`: SHA-256 hash-chained deterministic action/observation timeline.
  - `mipro-prompt-compiler`: MIPROv2 Bayesian teleprompter optimizer against AST mutation kill scores.
  - `qa-aci-interface`: Safe Agent-Computer Interface for 40-50 line code windows and surgical edits.
  - `qa-memory-os`: 3-tier hierarchical memory OS (Core blocks, Recall step logs, Archival semantic store).
  - `review-spec`: Stateless zero-context Elephant-Goldfish specification stress-testing engine (`goldfish_review.py`).
  - `tot-exploratory-testing`: Tree-of-Thoughts exploratory testing engine with Beam Search risk scoring.
  - `web-agent-gym-benchmarking`: Empirical benchmark harness for web agents and Page Classes (<200ms latency budget).
- **Shared OpenAPI Specification Parser (`tools/_openapi_parser.py`):** Unified schema loader, `$ref` resolver, endpoint extractor, and boundary scenario synthesizer across API testing tools.

### Fixed
- **4 CLI Runtime Defects Resolved:**
  - `tools/pinpoint_failure.py`: Enforced UTF-8 stdout/stderr encoding on Windows consoles (`cp1252`), added standard `-h`/`--help` flag.
  - `tools/project_state.py`: Intercepted `--help` flag to prevent directory-creation collisions (`--help\PROJECT_STATE.md`).
  - `tools/db_sandbox.py`: Added zero-argument command guard to print help cleanly instead of raising `AttributeError`.
  - `tools/reversible_sandbox.py`: Implemented missing `stack_size()` method on `ExecutionSandbox`.
- **Legacy Path Prefixes Cleaned:** Sanitized 15 occurrences of `~/.zcode` across 6 skill manifests to portable relative invocations.
- **Decoupled Proprietary Page Classes:** Replaced hardcoded project classes in `triage_failures.sh` with dynamic AST lookup via `tools/repo_map.txt`.
- **Output Hygiene:** Fixed `api-spec-to-e2e-matrix` output target from `tools/` to `reports/`.

### Changed
- **Rule & Swarm Harmonization:** Decoupled `quality-gatekeeper` (Stage 5 Air-Gap Sentinel) from `failure-analyst` in `.agents/rules/mandatory-playwright-live.md`, removed phantom documentation persona, and generalized polyglot test runners.
- **Git Push Protocol Alignment:** Eliminated automated git push instructions from `PROJECT_HEALTH_REPORT.md` and `tools/TOOLS_RUNBOOK.md`, enforcing explicit two-step user confirmation protocol.
- **10 Quality Gates Standardized:** Integrated Author attribution pre-flight, Gate 8 (Mutation score), and Gate 9 (Skill collision guard) into `tools/analyze_project.py` and across all bridge configurations.
- **Mobile Appium Formalized:** Marked `.agents/rules/mobile_appium_rules.md` as an on-demand enterprise extension module.
- **Tool & Skill Consolidations:** Unified `--reflexion` flag into `tools/auto_heal.py` and `--ci-hook` into `tools/heal_pr_automator.py`.

## [2.6.2] - 2026-11-04

### Changed
- Maintenance & version release v2.6.2.

## [2.6.1] - 2026-11-04

### Changed
- Maintenance & version release v2.6.1.

## [2.6.0] - 2026-11-04

### Added
- **8 Autonomous AI/QA Tools:**
  - `auto_heal_reflexion.py`: Noah Shinn Reflexion loop (K=3) for iterative test failure healing.
  - `textgrad_mutation_optimizer.py`: TextGrad mutation loss optimizer for strengthening assertions.
  - `reversible_sandbox.py`: LIFO undo rollback stack for safe mutations.
  - `skill_vault.py`: Lifelong library for verified Clean POM interaction primitives.
  - `interview_story.py`: Systematic requirement grilling for ambiguous user stories.
  - `dspy_qa_signatures.py`: Stanford DSPy typed signatures for QA pipelines.
  - `synapse_qa_bench.py`: Function calling and tool-use evaluation benchmark.
  - `skill_collision_guard.py`: Semantic collision detection across skill triggers.
- **New Standard Specification (`agentskills.json`):** Formal AI agent skill ecosystem manifest.
- **Integration Test Suite:** P0, P1, P2 integration tests validating multi-turn tool calling and end-to-end deliverables.

### Changed
- **Rules Token Footprint Optimization:** Streamlined 5 core rule files (`systematic-debugging.md`, `context-engineering.md`, `skill-precedence.md`, `mobile_appium_rules.md`, `performance_testing_rules.md`) saving ~5,400 tokens (34% payload reduction) while preserving 100% of invariants.
- **Central Memory Sync:** Synchronized `AGENTS.md` and rule definitions to global Antigravity plugin.

---

## [2.5.0] - 2026-11-03

### Added
- **Lean Senior Dev & Ponytail Integration:** Ported core capabilities from Ponytail v5.3 into Synapse-Hub, implementing the 7-Rung Ladder (`lean-code-ladder`), `shortcut:` comment tracking, and anti-bloat principles.
- **4 New Standardized Skills (Catalog expanded 38 -> 42):**
  - `senior-code-review`: 6-pillar code review engine (Bugs, Security, Scale, Tests, Speed, Bloat).
  - `repo-quality-audit`: Whole-codebase quality audit with "Fix this first" prioritization.
  - `technical-debt-harvester`: Harvests and tracks `shortcut:` markers across repos into structured ledgers.
  - `lean-impact-scoreboard`: Empirical benchmarking scoreboard measuring code, token, and time reductions.
- **2 New CLI Tools & Commands (Subcommands expanded 51 -> 53):**
  - `agent-qa debt` (`tools/debt_harvester.py`): Scans and reports technical debt markers across polyglot comments.
  - `agent-qa review` (`tools/senior_code_review.py`): Automated 6-pillar Git diff inspection.
- **Claude Code Slash Commands:** 12 modular slash commands in `commands/` (`synapse-*` and `ponytail-*`).

### Changed
- **Optimized `AGENTS.md` Context Footprint:** Compacted root rule specification from ~3.8k tokens down to ~1.2k tokens (68% token reduction) while preserving 100% of core QA invariants and integrating the 7-Rung Ladder.
- **Markdown Rules & Agent Ecosystem Audit:** Standardized and synchronized all 5 Markdown tiers (Root Bridges, Core Rules, Swarm Agents, Skills, and Tool Runbooks).
- **Subagent Capabilities Expansion:** Granted `senior-code-review` and `technical-debt-harvester` to `quality-gatekeeper`, and `repo-quality-audit` to `orchestrator`.
- **Tools Runbook & CLI Reference:** Sequenced tool numbering 0–31 in `TOOLS_RUNBOOK.md` and added full CLI reference documentation for `debt` and `review`.

---

## [2.4.3] - 2026-11-03

### Fixed
- **NPM Trusted Publishing (OIDC) (`publish_npm.yml`):** Removed conflicting `NODE_AUTH_TOKEN` and pre-configured `.npmrc` to allow tokenless authentication via GitHub Actions OIDC Trusted Publishing.
- **Unit test runner output (`test_author_integrity.py`):** Captured stdout/stderr in intentional missing-license test to eliminate confusing error banners during test runs.
- **Global Plugin Installation (`setup_project.py`, `update_sentinel.py`):** Added automatic sync of `LICENSE` and `NOTICE` to `~/.gemini/config/plugins/synapse-hub`.
- **Environment Doctor (`check_env.py`):** Added standalone host environment detection and polyglot framework support (Playwright, Cypress, Pytest, Katalon).

---

## [2.4.2] - 2026-11-03

### Fixed
- **Python 3.9–3.11 f-string compatibility (`output_formatter.py`):** Extracted ANSI escapes to class constants, removing backslashes from inside f-string expressions.
- **GitHub Composite Action security (`action.yml`):** Replaced direct string interpolation in shell script with safe `env:` variables and Bash array quoting (`"${ARGS[@]}"`) to eliminate injection risks.
- **MCP Server Path Traversal (`mcp_server.py`):** Enforced `_validate_safe_path` on `spec_path` argument in `fuzz_api` handler.
- **Dynamic Version Assertions (`tests/test_borrow_wave2.py`, `tests/test_mcp_excel_server.py`):** Replaced hardcoded version strings with dynamic regex and `SERVER_VERSION` attribute constants.
- **Optional dependencies in tests (`test_tools.py`):** Added dynamic `skipUnless` guard on `test_md_to_xlsx_conversion` when `openpyxl` is not present.
- **Documentation & Catalog Sync:** Corrected heading sequence in `docs/ARCHITECTURE.md`, supplied `docs/schemas/synapse.config.schema.json`.

### Added
- **AI Agent Rules Sync CI Check (`validate_skills.yml`):** Added automated verification step checking `AGENTS.md` against IDE bridge files.
- **Host-Scoped API Fuzzing (`api_fuzzer.py`):** Added `SYNAPSE_ALLOW_PROD_HOSTS` to support host-specific allowlisting instead of global bypass.
- **Pure Stdlib Runtime Decoupling (`requirements.txt`, `requirements-extras.txt`):** Decoupled optional dependencies `Pillow` and `openpyxl` into extras.
- **Nomenclature & Package Architecture Guide (`docs/ARCHITECTURE.md`):** Documented component naming conventions across NPM, PyPI, and MCP registries.

---

## [2.4.1] - 2026-11-02

### Added
- **27 Golden Unit Tests (Coverage Expanded to 201 Tests):**
  - `tests/test_spec_drift_sentinel.py` (8 tests): Validates spec criteria extraction, code assertion matching, and Deficit/Scope drift calculation.
  - `tests/test_goldfish_review.py` (6 tests): Validates 5-vector zero-context spec audit, vague assertion penalties, and dynamic data enforcement.
  - `tests/test_mcp_excel_server.py` (6 tests): Validates JSON-RPC 2.0 stdio server, `list_excel_sheets`, and stdlib `.xlsx` row parsing.
  - `tests/test_sync_agent_rules.py` (7 tests): Validates AI bridge generation and non-drift checks.
- **5 CLI Commands Added to Central Dispatcher (`tools/cli.py`):**
  - `api-matrix`: Generates positive, boundary, and negative test matrix from OpenAPI/Swagger.
  - `canvas-diff`: HTML5 Canvas visual regression comparison and blank-screen detector.
  - `validate-groovy`: Pre-check validator for Groovy scripts and keywords syntax balance.
  - `check-version`: Verifies universal version synchronization across 10 manifest and code targets.
  - `mcp-excel`: Launches Model Context Protocol Excel stdio server.
- **Complete Subagent Skill Coverage:** Assigned all 38 standardized skills across subagents (0 orphan skills).

### Fixed
- **Swallowed Exceptions Remediated:** Narrowed 140+ generic `except Exception: pass` blocks across core tools (`verify_all.py`, `dashboard_generator.py`, `count_tokens.py`, `update_sentinel.py`) to precise exception classes (`OSError`, `json.JSONDecodeError`, `ET.ParseError`, `UnicodeDecodeError`).
- **Version & Metadata Drift Aligned:** Resolved legacy `2.3.0` strings across `docs/ARCHITECTURE.md`, `mcp_excel_server.py`, and `update_sentinel.py`.
- **Line Ending Normalization:** Enforced LF line endings for `dist/omni-qc` in `.gitattributes`.
- **Dependabot Actions Updates:** Enabled periodic security PRs for GitHub Actions dependencies.

---

## [2.4.0] - 2026-11-02

### Added
- **Skill 38 (`meta-prompt-crafter`):** Meta-prompt engineering skill transforming rough human ideas into production-ready prompts for ChatGPT, Gemini, Claude, Midjourney, and Coding AIs. Includes 3-step pipeline, 7-part architecture, and complete demonstrable examples.
- **Elephant-Goldfish Zero-Contamination Architecture:**
  - `tools/goldfish_review.py`: Cold 0-context spec reviewer detecting 5 ambiguity patterns (vague criteria, missing error handling, untyped schemas, unstated roles, magic numbers).
  - `tools/spec_drift_sentinel.py`: AST-based spec-to-code alignment sentinel identifying deficit (missed acceptance criteria) and scope creep (unspecified tests).
  - Protocol added to `.agents/rules/context-engineering.md` as Pillar 6.
- **Blazo Observability & Health Guardrails:**
  - Action Loop Detection in `tools/safety_firewall.py`: Sliding window 2-3 step cycle detection halting repetitive agent loops.
  - Watch Mode Sentinel & Inactivity Watchdog in `tools/watch_mode.py`: Real-time incremental TUI monitor with ANSI badges and automatic hang protection.
  - Error Fingerprinting in `tools/cache_resolver.py` & `tools/bug_reporter.py`: Deterministic DJB2 32-bit hex fingerprinting grouping recurrent defects.
  - 5-Stage Stepper & Step Inspector in `tools/dashboard_generator.py`: Interactive execution timeline reporting OpenTelemetry GenAI semantic convention attributes.
  - OpenTelemetry GenAI Spans & ResourceMetrics export in `tools/count_tokens.py` (`--otel`) and `tools/telemetry_correlator.py` (`--otel`).
- **Standardized Root Contributing Guide:** Added root-level `CONTRIBUTING.md` aligned with `docs/CONTRIBUTING.md` documenting 170+ unit test suite execution.

### Changed
- **Professional Vietnamese Linguistic Polish:** Replaced literal/awkward translations across Welcome page (`templates/welcome.html.tmpl`, `reports/WELCOME.html`) and Executive Dashboard (`tools/dashboard_generator.py`, `reports/PROJECT_DASHBOARD.html`) with natural, professional IT/QA terminology.
- **Catalog & Manifest Sync:** Expanded catalog to 38 standardized skills across `skills_manifest.json`, `docs/ARCHITECTURE.md`, `README.md`, `README.en.md`, and CLI commands.

---

## [2.3.0] - 2026-10-31

### Added
- **Single Core Value Proposition:** Finalized focus on *"The Complete QA Intelligence Hub for AI Agents: Empowering Testers Across Manual, Automation, API, and Performance."*
- **7 Adopted Skills (Catalog Expanded to 37):** Integrated and re-scoped skills from vetted open-source projects in the Claude ecosystem, each rewritten to hub standards (frontmatter, examples, Boundary sections) with full attribution:
  - `surgical-coding-principles` (adapted from andrej-karpathy-skills, MIT) - disciplined minimal-diff coding behavior.
  - `lean-code-ladder` (adapted from ponytail, MIT) - 7-rung reuse-first ladder with a never-cut safety floor.
  - `persistent-planning-files` (adapted from planning-with-files, MIT) - disk-backed 3-file planning with a completion gate.
  - `playwright-webapp-testing` (adapted from anthropics/skills webapp-testing, Apache-2.0) - managed server lifecycle for local Playwright runs.
  - `test-driven-development`, `systematic-debugging`, `verification-before-completion` (adapted from superpowers, MIT) - RED-GREEN-REFACTOR, four-phase root-cause discipline, and the evidence protocol.
- **Swarm Persona Enhancements:** all six `.agents/agents/*.md` profiles gained a Persona Enhancements section and new skill bindings cherry-picked from wshobson/agents (MIT).
- **Public Comparison Matrix:** Added in-depth comparison table contrasting Synapse Hub with ESLint Playwright, Stryker Mutator, Allure Report, and Healenium.
- **Known Limitations Section:** Documented system boundaries (AST syntactic mutation heuristic, headless browser requirement, human domain knowledge invariant).
- **Environment Diagnostic Command:** Added `agent-qa doctor` / `npx @teevee98/synapse-hub doctor` for instant 1-click prerequisite auditing.
- **Encoding Integrity Guard (Gate 1):** Upgraded Gate 1 in `verify_all.py` to scan for both UTF-8 No BOM and Mojibake character corruption.
- **Dedicated Python Package:** Created `tools/__init__.py` to allow standard package imports and PEP 621 packaging without `sys.path` hacks.
- **Explicit `--insecure` Flag:** Replaced hardcoded `ssl.CERT_NONE` with explicit `--insecure` CLI parameters across `api_fuzzer.py` and `check_env.py`.
- **Runtime Behavioral Tests:** Replaced static string assertions with Node.js in-context execution tests for `tools/browser_helpers.js`.
- **Attribution & Provenance:** NOTICE entries 16-21 record source repositories, authors, licenses, and modification notes for every adoption.
- **External Tooling Guide:** `docs/adopted-ecosystem-tools.md` documents vetted install/config snippets for ecosystem tools that stay external.

### Changed
- `skills_manifest.json` catalog expanded to 37 entries; categories updated; README/README.en catalogs and counts synced.
- Excluded entrypoint guards (`if __name__ == "__main__":` and `if TYPE_CHECKING:`) from `micro_mutator.py` to eliminate trivial mutations.
- Isolated all test fixtures and temporary artifacts in `tempfile.TemporaryDirectory()`, eliminating test file pollution in the repository root.
- Configured code coverage threshold (`fail_under = 40` baseline for lightweight environments, with a target of 80% for full runner stacks) in `pyproject.toml` and multi-OS matrix CI.

### Fixed
- Fixed corrupted Vietnamese character encoding (mojibake) in `.agents/skills/self-healing-locator/SKILL.md` and `.agents/skills/api-spec-to-e2e-matrix/SKILL.md`.
- Fixed defensive `localStorage` lookup in `tools/browser_helpers.js` to prevent `ReferenceError` in restricted window contexts.

---

## [2.2.0] - 2026-10-28

### Added
- Multi-Agent Swarm system featuring 6 specialized agent profiles (`orchestrator`, `live-explorer`, `pom-crafter`, `test-runner`, `failure-analyst`, `quality-gatekeeper`).
- Large Action Model (LAM) parser compiling user stories into Clean POM page classes (`tools/generate_tc_from_story.py`).
- 9 Quality Gates Definition-of-Done (DoD) verification pipeline (`tools/verify_all.py`).

---

## [2.1.0] - 2026-10-15

### Added
- Meta Infer-style static defect & fake-pass linter (`tools/infer_linter.py`).
- Real-time CLI log distillation reducing log context bloat by 95% (`tools/distill_log.py`).
- Central Agent Memory SQLite cache (`~/.agent_memory/global_cache.db`).

---

## [2.0.0] - 2026-09-01

### Added
- Initial standalone architecture decoupling Synapse Hub from target spoke projects.
- Universal AI bridges for Cursor (`.cursorrules`), Claude Code (`CLAUDE.md`), and Windsurf (`.windsurfrules`).
