<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
-->

# Spec-Driven Implementation Plan — Synapse Hub QA intelligence, v7.1.0 to v9.1.0

> **Plan Changelog (v1.6)** • GitHub is the primary shared backend for v9.1.0. Use a dedicated knowledge repository, PR review, GitHub Actions and signed Releases. LocalProvider and GitHubProvider ship first. A separate server is deferred until justified. M79–M95 and TC-50–TC-60 replace their v1.5 definitions in place. Preserve all 131 IDs across 17 checkpoints. Revalidate any earlier network receipts. No repository, deployment or upload is authorized by this plan.

> **Plan Changelog (v1.5)** • v9.1.0 adds the Global Knowledge Network after accepted v9.0.0 federation. Preserve all 114 earlier nodes. M79–M95 bring the plan to 131 nodes across 17 checkpoints. TC-50–TC-60 cover consent, service boundaries, moderation, delivery, recall and local proof. ADR-0088 is provisional. No service has been deployed and no participation has been enabled.

> **Plan Changelog (v1.4)** • Guided QA joins v8.1.0 after M60. Preserve all 105 existing IDs. M60A–M60I bring the total to 114 nodes across the same 16 checkpoints. M61 requires M60I. This roadmap supersedes the separate Guided QA draft and its provisional M1–M9 IDs. Use ADR-0087 for Guided QA because ADR-0085 and ADR-0086 are reserved. Status is planned. No version approval is implied.

> **Plan Changelog (v1.3)** • Extends the roadmap after `v8.0.0` (`M54` / `Guide80`) with 24 clean-room recursive harness evolution milestones (`M55–M78`) spanning `v8.1.0` to `v9.0.0` (105 total nodes across 16 version checkpoints), inspired by `google-research/harness2` (`6868817`) under strict MIT clean-room, deterministic-first, and human-gated boundaries. Keep all 81 prior IDs (`M1–M54`, `M5A–M50A`, `M23A–M23S`). `M55` is strictly blocked pending signed `v8.0.0` (`M49–M54` + `M50A`) acceptance evidence. No Apache-2.0 verbatim copying, no `third_party/` vendoring, and no `--dangerously-*` permission or sandbox bypass flags.

> **Plan Changelog (v1.2)** • Reviewing v7.3.0 at `3a6f5c96` and the v7.4.0 work in progress adds M23A–M23S. Keep all 62 prior IDs. The 81 nodes span 12 version checkpoints. v7.5.0 is blocked pending both patches and their acceptance evidence. [Vietnamese roadmap](../roadmaps/qa-intelligence-v7-v8.vi.md)

> **Plan Changelog (v1.1)** • Unified Workflow Integration adds eight nodes to the original plan at `645cb759`. Source baseline for this revision is v7.0.0 at `b4adf6bd`. Existing milestone IDs are stable. This document authorizes no runtime changes or external actions.
> **Execution Mode** • Sequential single-agent `/solo`, one version at a time. Parallel test workers belong to the future product. Keep the implementation session sequential.
> **Recommended Execution Model & Thinking Level** • Codex, GPT-6.2-Astra, high reasoning, deep_architect tier per the local registry. Confirm the executor is selectable at handoff. Active model was unspecified by the fit sensor.
> **Ambiguity Gate Status** • No syntactic forks detected. Decisions below are proposals. Obtain owner decisions at each operational boundary.
> **Scope** • Start with pytest and Playwright. Keep local file execution and schema 1 reads available. A trusted project can run code. A review cannot.

[Vietnamese roadmap and release decisions](../roadmaps/qa-intelligence-v7-v8.vi.md)

## Roadmap and release checkpoints

The v7.0.0 source is the functional baseline. Proposed versions are delivery checkpoints and do not trigger publication.

- **Evidence first, v7.1–v7.3.** One immutable execution history feeds statistics, supervised learning and diagnosis. Collect human-confirmed labels and release outcomes starting in v7.1. Keep learning in shadow until there are enough independent cases.
- **Controlled actions, v7.4–v7.6.** Verify one change on isolated fixtures before scaling out. Resolve correctness findings in v7.4.1 and require representative evidence plus CI closure in v7.4.2 before introducing authenticated run exchange in v7.5. Keep durable team synchronization and conflict resolution for v7.6.
- **Team operations, v7.7–v7.9.** Read operational evidence first. Enable Jira writes only after deduplication and reconciliation. Generate regression drafts from sanitized incidents with independent expected results.
- **Release decisions, v8.0.** Start recording candidate SHA, environment, artifact bindings and sign-off earlier. Compare shadow decisions before enforcing a deterministic gate in the existing orchestrator.
- **Guided QA, v8.1.0.** After the original harness foundation, add one read-only entry point from bilingual intake to a verified brief and a weekly comparison. A shared client hint makes it discoverable on Antigravity and Codex. The built-in path is deterministic, offline and uses zero provider tokens. The host conversation itself is outside that cost claim.
- **Recursive harness evolution, v8.1–v9.0.** Start only after v8.0.0 release-policy acceptance. Formalize an editable harness surface, SHA-256 run identity, centralized env scrubbing and anti-leak tripwires in v8.1; add sandboxed Propose-Probe-Compose with Two-Tier deterministic-first blind selection in v8.2; persist a TTL-bounded non-confounded causal experience library with Gate 9 collision guards in v8.3; and enforce 7-step HarnessSentinel health, human-approved HMAC draft promotion in `/ship`, and anonymized lesson federation in v9.0.

- **Global Knowledge Network, v9.1.0.** Use GitHub for explicitly approved contributions and signed distribution, with local verification at the recipient. Keep offline use as the default. No standalone backend in this checkpoint.

### Capability trace

| Requirement | Operational acceptance | Delivery nodes |
|---|---|---|
| R1 Learn from past failures | A reviewed correction affects a subsequent prediction, never its originating result | M3–M5, M9–M11, M16, M32, M23A–M23B, M23P |
| R2 Learn weights | Fit, shadow, compare, promote, roll back a reproducible statistical model | M9–M11, M23D–M23E, M23K, M23P |
| R3 Detect flaky cases | Distinguish inconsistent comparable trials from a single fail-to-pass or a build change | M1–M5, M23C, M23P |
| R4 Attribute failures | Product, automation, data, environment or unknown with evidence, correction and measured error | M14–M16, M23A, M23O, M23Q |
| R5 Repair and verify a locator | Reproduce a real locator failure and propose an isolated, verified draft | M19–M21, M23G–M23I, M23R |
| R6 Generate regression tests | Approved incident to reproducible red/green draft with a trusted oracle | M44–M46 |
| R7 Distribute execution | At least two independent workers, resilient coordination, verified complete merge | M24–M27, M23S |
| R8 Central dashboard | Aggregate to authorized case details with a freshness indicator | M35–M37 |
| R9 Share histories | Offline synchronization, provenance, recovery and isolation | M30–M32, M23F, M23J |
| R10 Jira lifecycle | One correlated issue, fix-bound retest, close or reopen under policy | M40–M41 |
| R11 Case risk | Explain each case score and file scheduling decision without filtering | M1–M5, M11, M23C–M23E, M23M |
| R12 Build eligibility | One auditable decision consumed by every applicable release destination | M49–M52 |
| R13 Editable harness surface and anti-leak | Immutable core exclusion, always-on cap, skill-script closure, SHA-256 run identity, cross-OS lock, scrubbed env and grader-verdict tripwire | M55–M60 |
| R17 Guided QA | Up to five questions, goal selection, role cards, handoff graph, five-line evidence summary, weekly comparison and bilingual host guidance | M60A–M60I, TC-44–TC-49 |
| R14 Sandboxed Propose-Probe-Compose | Orthogonal INV/DOM edits, `R=4k`/`P=3k` budget identity, sandboxed probes, Two-Tier deterministic-first blind selection retaining `base` | M61–M66 |
| R15 Causal experience library | Domain prompt packs, causal verdict tagging (`helped`/`hurt`/`no observed effect`/`confounded`), TTL-bounded non-confounded library and Gate 9 collision guard | M67–M72 |
| R16 Governed promotion and federation | 7-step HarnessSentinel health, human-approved HMAC draft promotion in `/ship`, anonymized lesson federation blocking executable imports, and held-out lift pilot | M73–M78 |
| R18 Global Knowledge Network | Private by default, GitHub repository isolation, disclosure preview, fork or private PR, trusted checks, signed Releases, revocation and local proof | M79–M95, TC-50–TC-60 |

### Unified Workflow Integration

Start in v7.1.0 with a project-local evidence adapter. QA owns run history, outcome normalization, case identities and feedback. Each workflow keeps its existing purpose, checks and approval authority. Keep M1–M54, eight workflow nodes and 19 corrective nodes. The corrective sequence is M23 → M23A–M23I → M23J–M23S → M24. Finish each lettered node before the next numbered node. The exit conditions below and the corresponding workflow checks are cumulative.

| Release | Insert after | Required integration | Evidence of acceptance |
|---|---|---|---|
| v7.1.0 | M5 | M5A shared evidence, M5B `/manual`, M5C `/solo` | Reviewed mappings, one stored event per eligible attempt, no extra execution for import |
| v7.2.0 | M11 | M11A `/super-plan` | Scoped history and model rationale, unchanged mandatory scope and safe fallback |
| v7.3.0 | M16 | M16A `/debug`, M16B `/review` | Confirmed feedback with provenance, read-only QA citations tied to the reviewed diff |
| v7.5.0 | M27 | M27A `/teamwork` | Same test allocation and verified merge as distributed QA, only on explicit request |
| v8.0.0 | M50 | M50A `/ship` | Same eligibility decision as CI for identical inputs, independent approvals and no implicit publication |
| v9.0.0 | M74 | M75 `/ship` + `qa_policy` read-only harness promotion check | Human-approved HMAC draft receipt bound to `candidate_digest` and `policy_hash`, zero auto-promotion to `main` |
| v9.1.0 | M69, M76, M78 | M79–M95 GitHub exchange and local admission | Repository ID, approved head SHA, signed release and recall sequence, local evidence. No contribution via /ship. |

For the first implementation increment follow **M1–M5 → M5A → M5B → M5C → M6–M8**. If working from an earlier plan snapshot, reconcile existing receipts against their original scope and verify the new prerequisites separately. Never infer completion of an inserted node from a later receipt.

### Exit conditions by version

Proposed targets for pilot calibration, never measured performance claims. The QA lead and service owner freeze the acceptance set, hardware, environment and targets before running each pilot. A missed target leaves the feature disabled or in shadow. Do not silently relax it. Store the input manifest, report hashes, measured results, rejected examples and owner decision per version outside the source tree.

| Release | Nodes | Required evidence | Operational rollback |
|---|---|---|---|
| **v7.1.0 Test Intelligence + Unified Workflow Integration** | M1–M8 incl. M5A–M5C | Two runner fixtures each include two same-name parameter cases, identical labels across suites, one retry and a missing time. Every unambiguous case maps once, no raw canary leaks. Schema 1 remains readable. Import twice yields identical counts. On 10 comparable first runs at one revision, 2 failures and 2 or more outcome flips flag suspected flaky. With 9 return insufficient. Ten consecutive failures mean persistent failure. Include Wilson 95% interval, support and explicit conflicting rerun evidence. Measure time per case from JUnit, keep process overhead separate. | Fall back to file review and rebuild the index. |
| **v7.2.0 Adaptive Learning** | M9–M13 incl. M11A | Define risk as the probability of a confirmed product failure on the next eligible first attempt. Use impact, past failure and flake rates, recency and prior duration. Start in shadow. Proposed minimum 500 labeled attempts including 50 positives, then 3 forward-only validation windows each with at least 10 positives. Promote only with at least 5 percentage points higher confirmed-defect recall in the first 20% of executed time, no worse Brier score against the calibrated rules baseline and no missing tests. Hold on an empty denominator. Roll back on drift, data gaps or two degraded windows. | Select the signed previous model or fixed file weights. |
| **v7.3.0 Intelligent Failure Analysis** | M14–M18 incl. M16A–M16B | Two reviewers label grouped incidents, resolve disagreements and split by incident and time. At least 100 independent held-out examples each for product and automation. Target at least 90% precision for each, at least 70% combined coverage and pairwise cluster F1 at least 0.85. Publish confidence intervals and manual overturn rate. Insufficient support or contradictory evidence means unknown. Never assign blame to a person. Start release-policy shadow labels now. | Hide suggestions, preserve manual triage. |
| **v7.4.0 Autonomous Test Healing** | M19–M23 | On 20 seeded locator changes per supported runner, verify at least 16 on each with the same business assertions. Zero proposals accepted for 20 negative controls including real product regressions and ambiguous elements. Reproduce red, verify twice green, run neighbors and fail an intentional negative control. One authorized draft PR per candidate. Preserve the original failed verdict. Run a real browser in a disposable project before enablement. | Disable repair and withdraw the draft, preserve the red run. |
| **v7.4.1 Correctness and repair safety** | M23A–M23I | Close TC-17–TC-25 together on the checkpoint revision. Rebuild history twice, compare both runners and preserve original failures. Verify every denied repair has zero positive votes and zero draft writes. | Disable ranking and repair, preserve original reports and rebuild safe views. |
| **v7.4.2 Field validation and CI recovery** | M23J–M23S | Close TC-26–TC-35. Recheck v7.4.1 on the final revision. Require all three representative pilots, clean CI and both owners' approval. No open finding may carry into M24. | Keep serial execution, stop promotion and revoke readiness on stale evidence. |
| **v7.5.0 Distributed Execution** | M24–M29 incl. M27A | On at least two distinct hosts run the same 40-file balanced fixture 10 times serially and distributed. Compare median wall time including dispatch and merge. Target at least 1.5x speedup with identical case multisets and outcomes. Test skew separately. Killing a worker must yield a fenced replacement or blocked evidence, never a false pass. Route every selected file once logically even if retried. | Drain leases and start a new serial run with a new ID. |
| **v7.6.0 Shared QA Intelligence** | M30–M34 | Two members run offline, a third has different project permissions. Replay 10000 events including duplicates, conflicting corrections and interrupted batches in both orders. Equal authorized projections and zero cross-project reads or writes. Restore from backup and repeat. Target convergence within 60 seconds of reconnect for the measured fixture. A stale replica cannot attest a release. | Stop writes, retain local evidence and reconcile the outbox. |
| **v7.7.0 Quality Command Center** | M35–M39 | Reconcile case, status and duration totals exactly to authorized evidence. Show numerator, denominator, missing samples and last sync. Proposed p95 under 2 seconds for a project overview over 100000 case events, 10 concurrent readers and 100 measured requests on a declared machine. Demonstrate accessible keyboard and mobile drill-down plus a revoked user receiving no rows. | Disable shared view and serve local read-only summaries. |
| **v7.8.0 Defect Lifecycle Automation** | M40–M43 | Replay 100 duplicate and out-of-order events, simulate a lost create response and verify one Jira issue per confirmed occurrence group. Exercise configurable Create, Ready for QA, Verified and Reopened transitions in a permitted sandbox. Missing fix SHA, low confidence, unresolved conflict or partial retest cannot close. Retest a fresh build and link both outcomes. | Pause outbox delivery and reconcile outstanding references manually. |
| **v7.9.0 Production Learning** | M44–M48 | Replay 20 approved synthetic incidents across supported UI and API shapes. Target at least 15 runnable independent regression proposals. Every accepted proposal fails for the expected reason before the fix, passes on the fix and catches a deliberate regression. Demonstrate no production requests and zero secret or customer canaries in output. Report unsupported reasons and post-merge coverage separately. | Disable intake, quarantine proposals and revoke derived data. |
| **v8.0.0 Autonomous Quality Engineering** | M49–M54 incl. M50A | Replay at least 30 adjudicated builds including 10 known rejects and run at least 10 consecutive live shadow decisions without a false allow. Include missing evidence, wrong SHA, partial shards, unknown critical failures, policy change and expired exceptions. Require release-owner sign-off on disagreements before enforcement. All publish routes must consume the matching decision. No actual publication during rehearsal. | Block publishers, revert to the previously approved manual workflow under change control. |
| **v8.1.0 Editable Harness Surface, Anti-Leak & Guided QA** | M55–M60 + M60A–M60I | Zero LLM tokens. Pass on POSIX and Windows lock fallback. Matrix of 25 secret env vars leaks zero credentials into subprocesses. Reject 100% of candidates touching immutable core paths (`author_integrity.py`, `verify_all.py`, `qa_policy.py`, `AGENTS.md` §0–§1.1), referencing missing scripts, leaving untriggered skills, or containing grader-verdict markers. Also require TC-44–TC-49, parity, zero false passes, zero unapproved actions and the M60I pilot evidence. | Revert the guide and client hints together, retain original QA reports and legacy commands. Keep `tools/harness/` unused; retain static `v8.0.0` harness unchanged. |
| **v8.2.0 Sandboxed Propose-Probe-Compose** | M61–M66 | Deterministic local pilot over 20 seeded QA harness regressions satisfies `R=4k` and `P=3k` with zero duplicate labels; every failed or timed-out probe records `None`/failed (never pass); `base` wins whenever a candidate drops `micro_mutator` below 80%. Opt-in live pilot (`>= 10` real QA tasks, `k=1` vs `k=2`) records `k=1` noise floor, USD/tokens, `KEEP_BASE` and `fell_back` rates. | Disable `--evolve` / set `SYNAPSE_HARNESS_EVOLVE=0`; fall back to static `v8.0.0` harness. |
| **v8.3.0 Causal Experience Library** | M67–M72 | Replay 100 tasks mixing duplicates, multi-component `confounded` edits, and secret canaries. Zero raw canaries persisted, zero `confounded` lessons injected into proposer context, zero Gate 9 skill collisions `>= 0.75` admitted, and 90-day TTL / 2,048-entry cap enforced. Read-only MCP remains strictly read-only. | Run `qa harness library prune` or quarantine `.synapse/runtime/harness_library/`. |
| **v9.0.0 Governed Promotion & Federation** | M73–M78 | Held-out evaluation across `>= 30` independent QA tasks (`web_pom`, `api_contract`, `flaky_triage`) clears the `k=1` noise floor with zero fake-pass regressions, zero unauthorized edits to core gates, zero executable script/hook imports from external spokes, and zero publish side effects without independent human release-owner approval. | Freeze promotion bridge, revoke bundle under prior `qa_policy` hash, retain audit trail. |
| **v9.1.0 Global Knowledge Network** | M79–M95 | Require TC-50–TC-60 with no unapproved writes, cross-repo exposure or unverified adoption. Verify benefit above the M77 noise floor and independent GitHub pilot approvals. | Pause contributions, invalidate affected hints and publish a higher signed recall when authorized. Preserve offline exchange. |

## 0. Orthogonal Architectural Tournament (Trade-off Matrix)

| Branch | Cost and fit | Main limitation | Engine score |
|---|---|---|---|
| A. Extend the local CLI only | Smallest initial diff, offline operation | No shared authority for leases, replicas and issues | 6.14 |
| B. Domain contracts and adapters | Local reports plus derived projections, opt-in worker and team boundaries | Requires migrations, authentication, operations and contract tests | 8.57 |
| C. Central scheduler and model service first | Concentrates throughput control | Forces network access and operational dependencies before case evidence is reliable | 6.71 |

**Ruling** — Choose B. Countersign the access model before the first remote deployment. The extra schema and synchronization work buys offline operation, source-bound audit and reversible adoption. Scores come from the heuristic tournament on the original target set. They measure no live service.

## Pre-Plan Research & Novelty Grounding

The initial 25-file route reports deep planning, risk 0.603, direct fan-in 235, transitive fan-in 664 and cross-boundary coupling. These are discovery signals, with generated paths among the callers. The scaffold reported 20 bounded local learnings and four verified citations. Its title comparison found no matching ADR. The source review below identifies existing decisions that still constrain this work. Re-route the specific write set when beginning each version.

1. **Runner maintainer** — [ADR 0083](../../docs/adr/ADR-0083-project-qa-workflow.md) and [qa_evidence._case](../../tools/orchestration/qa_evidence.py) retain a truncated name with bracketed parameters removed. [qa_execution._run](../../tools/orchestration/qa_execution.py) discards XML after parsing. Derive identity, timings and safe signals there. Earlier records cannot reconstruct erased parameters.
2. **QA lead** — [qa_platform.plan and execute](../../tools/orchestration/qa_platform.py) use the latest file outcome among 30 reports, fixed feedback and impact weights, per-file wall time and schema 1. A changed file can be worth 50 points, a labeled defect 100. Keep the original order as the measured baseline. [test_impact.get_impacted_test_files](../../tools/core/test_impact.py) supplies file-level evidence. Report inferred case impact explicitly.
3. **Data engineer** — [RunEvent and test_identity](../../tools/lint/flaky_events.py) and [flaky_history.record_batch](../../tools/core/flaky_history.py) already scope CI observations. Map compatible records through a separate projection. Never turn an unsigned local report into trusted CI evidence. [flaky_detector.calculate_flakiness](../../tools/lint/flaky_detector.py) is a candidate for comparison, not permission to quarantine.
4. **Automation reviewer** — [failure_autopsy.classify_failure](../../tools/report/failure_autopsy.py) provides hints. [verify_fail_to_pass_sandbox](../../tools/orchestration/auto_heal_pipeline.py) calls a boolean callback. A timeout must never masquerade as its initial failure. Reuse [ExecutionSandbox](../../tools/heal/reversible_sandbox.py) for reversible changes and [generate_pr_draft](../../tools/heal/heal_pr_automator.py) for content. Enforce [ADR 0079](../../docs/adr/ADR-0079-repair-learning.md) on repair votes.
5. **Platform operator** — [matrix_sharder.shard_tests_lpt](../../tools/orchestration/matrix_sharder.py), [QATaskScheduler](../../tools/orchestration/qa_task_scheduler.py) and [QaEventStream](../../tools/orchestration/qa_event_stream.py) provide local scheduling and event primitives. A remote lease broker, authenticated evidence transport and team replication still need proof. [FederatedKnowledgeLake](../../tools/hub/federated_knowledge_lake.py), [dashboard](../../tools/dashboard/serve_dashboard.py) and [JiraClient](../../tools/contrib/jira_sync.py) are integration seams.
6. **Release owner** — Preserve [ADR 0056](../../docs/adr/ADR-0056-unified-cicd-release-fanout-and-test-tiering.md) and [ADR 0063](../../docs/adr/ADR-0063-verified-releases-and-docker-runtime-isolation.md). [release.yml](../../.github/workflows/release.yml) has combined and channel-specific checks. Bind [verify_bundle](../../tools/report/rc_evidence.py) and physical artifact verification to the candidate. [evaluate_pilot_manifest](../../tools/report/release_pilot.py) alone cannot certify artifact bytes.
7. **Harness evolution architect** — Existing Hub seams include [SelfImproveHarness](../../tools/orchestration/self_improve_harness.py) (currently an offline demo ratchet), [HarnessSentinel](../../tools/hub/harness_sentinel.py) (6-step audit), [skill_vault.py](../../tools/hub/skill_vault.py), [repair_memory.py](../../tools/core/repair_memory.py) (ADR-0079 bounded voting with 90-day TTL and 2,048-event cap), [agent_aut_harness.py](../../tools/ai/agent_aut_harness.py), [skill_collision_guard.py](../../tools/lint/skill_collision_guard.py) (Gate 9), [reversible_sandbox.py](../../tools/heal/reversible_sandbox.py) and [pre_bash_guard.py](../../tools/lint/pre_bash_guard.py). Clean-room architectural patterns inspired by `google-research/harness2` (`6868817`) adopt editable `SurfaceSpec`, anti-leak tripwires, `R=4k`/`P=3k` budget identity, SHA-256 run fingerprinting, causal edit attribution (`helped`/`hurt`/`no observed effect`/`confounded`), stage retry preserving on-surface edits, and `k=1` noise-floor reporting; adapt Propose-Probe-Compose behind Two-Tier deterministic-first selection (keeping `base` eligible) and top-K TTL-bounded library retrieval; and strictly reject `--dangerously-*` bypass flags, open network egress, POSIX-only `fcntl` locking, Apache-2.0 verbatim copying, and `third_party/` vendoring (including Tencent territorial licenses).

### Workflow integration research

The workflow route reported a deep cross-boundary plan with risk 0.603 and no unresolved syntactic fork. Preserve branch B and one public QA history contract. Duplicating orchestration inside every workflow would fragment identity, while a central service would block offline adoption in v7.1. The shared adapter adds compatibility and access checks that must be exercised at each entry point.

- [Workflow CLI](../../tools/orchestration/workflow_cli.py) dispatches `run_manual_workflow`, `run_debug_workflow`, `run_teamwork_workflow` and `run_ship_workflow`. Preserve manual sign-off, diagnostic controls, explicit opt-in, disjoint write sets and final review checks.
- [Solo certification](../../tools/orchestration/solo_phase_certifier.py) checks prior Red evidence during Green certification. Import conclusive observations without replacing the certification chain.
- [Planning router](../../tools/design/super_plan_routing.py) and [planning CLI](../../tools/design/super_plan_engine.py) own change risk. Keep predicted test risk as a separate advisory input.
- [Code review](../../tools/orchestration/senior_code_review.py) owns approval. [MCP QA review](../../tools/mcp/mcp_tool_handlers.py) reads active-workspace results through the QA review function. Reuse that read path without widening its authority.

### Guided QA design decision for v8.1.0

Use a single advisory `qa guide` route. A prose-only template cannot validate reports. A second orchestration service would duplicate permissions and scheduling. Keep `admin onboard` for personas and `help --start` for existing previews. Preserve the original execution and approval paths. No new provider, scheduler or team database.

| Prompt idea | Existing source and limit | Integration decision |
|---|---|---|
| Mode, tools, interview | tools/core/onboarding_wizard.py (L88-L164) probes executables and recommends by role. npx alone can make playwright_ready true. tools/core/bilingual_intent_normalizer.py (L687-L723) asks a technical domain question and can echo input. | Reuse role IDs, normalize_bilingual_intent and question shape. Never infer write or runner rights from installed tools. No raw question previews or automatic probes in guide mode. |
| Choose one goal | tools/core/cli_discovery.py (L41-L59) ranks catalog entries. _start previews fixed paths. qa_platform.plan prioritizes test files within a task. | Rank user tasks separately. Reuse catalog entries for display and plan for actual test order. Do not rank business tasks by test failure probability. |
| Agent jobs, handoffs, graph | tools/orchestration/plan_dag_bridge.py compiles and verifies milestones. workflow_cli.py supports explicit teamwork. qa_workflow_bridge.py (L295-L333) checks evidence reuse. | Render logical responsibilities and a text graph. Show separate workers only for existing explicit teamwork evidence. Do not feed display nodes into the execution DAG. |
| Checker, retries, permissions | qa_platform.review checks digest, counts and triage. qa_routes.render_qa_output already prints per-file next_action. plan_dag_bridge._run_bounded_review_repair_loop exists. | Add a single prioritized summary. Preserve every original verdict. No new scoring threshold, repair loop, autonomous worker or approval token. |
| Release, failure guards | Local qa_routes.run_cycle (L416-L426) supports status only. qa_cycle._execute_from_cursor (L141-L215) advances earlier stage markers and evaluates supplied evidence at the gate. CycleBudget defaults to two attempts. | A cursor cannot certify a test run. No cycle start/resume via CLI, inferred approvals or exports. A shadow process returning zero may still report HOLD or DENY. |
| Memory, lessons, V1 vs V2 | qa_history.list_runs, qa_view.QualityQuery, qa_knowledge.query_project_knowledge, qa_platform.learn, tools/report/ai_upgrade.py compare different types of evidence. | Keep runs, triage and knowledge in their owners. No team.md database. Use verified runs for workload trends. Reserve ai_upgrade.compare for matched AI benchmark inputs. Leave changes to prompts, promotion and learning opt-in. |
| Weekly review and launch | qa_view._load_local_reports (L619-L623) uses file mtime. tools/core/cli.py cmd_schedule lists tasks on a fresh scheduler. | Prefer verified started_ns for intervals. Show on demand, suggest one experiment. No agent leaderboard without attributable samples, no promise of a persistent scheduler. |

**Baseline reproduction.** Run python -m pytest -q tests/core/test_onboarding_wizard.py tests/core/test_command_discovery.py tests/orchestration/test_qa_platform.py tests/orchestration/test_qa_view.py tests/orchestration/test_qa_cycle.py tests/orchestration/test_qa_policy.py --tb=short on the inspected checkout.

**Baseline exception.** Native selection on the 2026-12-23 pre-8.0 working tree at e6f000a2 produced 73 passed and 1 failed. tests/orchestration/test_qa_cycle.py (L207) expects ALLOW using fixed evidence at 01:59 UTC. qa_routes.run_gate uses wall time. With identical inputs evaluate_release_policy returns ALLOW at 02:04:00 UTC, HOLD with stale_evidence at 02:04:01 and 02:22:35 UTC. The default 300-second freshness guard is correct for this boundary. Recheck on the signed base. Do not weaken freshness or silently include an 8.0 fix in M60A–M60I.

### Guided QA journeys and pilot

Proposed syntax only. Commands below describe the target behavior.

```text
synapse-hub qa guide --goal "Reduce daily checkout regression work" --locale en --json
synapse-hub qa guide --goal "Review the newest failure" --role sdet --locale vi
synapse-hub qa guide --run-id RUN_ID --locale en
synapse-hub qa guide --weekly --env staging --json
```

1. New user. Ask only missing items in a single message with selectable examples and free text. Cover role, repetitive task, tools or scope, desired result and frequency plus minutes per run. Zero questions if already clear. Allow unknowns. Never block noninteractive callers on stdin.
2. Multiple goals. Example daily regression 15 minutes x 20 and weekly reporting 30 minutes x 4 yield 300 and 120 minutes of monthly effort. Explain the ordering in two lines. This estimates workload. Claim savings only after timing comparable runs. Ask on ties or missing estimates. Confirm the selected task before any execution.
3. Preview. Example graph for one person is Lead -> plan [paths] -> runner [run ID] -> checker [verified review] -> Lead [brief]. Mark unavailable nodes, approval points and edge payloads. For manual requirements offer /manual and traceable acceptance criteria. Do not invent runner coverage. For automation suggest qa plan, then the existing authorized qa run, then qa review. A user with only chat gets a proposed checklist with unverified state. When only file access is available, identify the evidence source and keep the run unverified. When execution is available, use the original user scope for authorization.
4. After a real run, a sample five-line display follows. This is a synthetic failure example. Keep full machine detail accessible through the original review command.

```text
Work       Checkout regression, staging, run R
Result     Failed, 11 passed, 1 failed, 0 skipped
Evidence   Verified report R, no issue sent
Decision   Confirm the failure classification
Next       Inspect the failing checkout case against its last pass
```

5. Seven-day pilot. Day 1 select a real recurring task and record baseline time. Day 2 confirm roles and scope. Day 3 preview the plan. Day 4 use the existing runner with authorization. Day 5 verify an intentional failure in a disposable fixture. Day 6 compare the same task after one approved change. Day 7 review coverage, time and remaining uncertainty. A missing second week yields insufficient history.

### Global Knowledge Network design decision (v9.1.0)

**Decision.** GitHub is the primary shared infrastructure. Ship a local provider and a GitHub provider only. Use a dedicated knowledge repository, provisionally `TeeVee98/Synapse-Knowledge`, for community contributions, review and versioned release assets. This is a proposed destination, not evidence that the repository exists. Keep the Hub source, npm releases and QA evidence separate. No new always-on API, database, DNS domain, server credentials, account system or deployment is required for the client. No repository creation or external writes are authorized by this planning step.

| Mode | Permissions and visibility | Infrastructure |
|---|---|---|
| Private | Default on install, upgrade, invalid settings or opt-out. Status and preview only. No GitHub request by this feature. Existing separately authorized sync is unaffected. | LocalProvider over existing project knowledge and M76 offline exchange. |
| Organization | Explicit receive or contribution grant and approved membership. Verify exact private repository ID, owner and visibility before access. Never fall back to a public fork. If a safe private branch is unavailable, keep the card local. | GitHubProvider targeting a distinct private repository controlled by that organization. No shared community index or key. |
| Community | Users may download without contributing. Every upload needs explicit project permission and personal confirmation that the card and attribution may become public before review. | GitHubProvider, dedicated public repository, fork-based PRs, protected default branch, Actions checks and signed GitHub Releases. |

**Example.** An authorization check fails after refreshing a list. Hub proposes a local catalog card, renders the exact JSON, intended repository, fork or branch, account, commit attribution and PR text. A user may decline without affecting local QA. If approved, the client submits only the card. A maintainer verifies a reproduction. A different tester can fetch the signed domain pack and run a local verification without sharing the result.

```json
{"check":"repeat_permission_check","domain":"web_pom","expected":"forbidden_action_stays_denied","schema":1,"support_band":"multiple","trigger":"after_list_refresh"}
```

This is a proposed catalog entry. New expertise in the pilot comes from verified combinations of bounded terms. Unmapped observations stay local until a separately reviewed catalog update. The client renders human-readable translations from trusted local resources. No free-form lesson bodies or rare exact counts. Even generalized combinations may be sensitive. Do not promise anonymity or deletion of copies already seen.

**Reuse review.** Inspected checkout 7d5315d1 plus ongoing local edits. Route risk 0.70, deep tier, concurrent changes detected. M69–M78 are roadmap prerequisites, not assumed deployed. Verify their actual interfaces at the accepted v9.0 base. Grounding includes ADR-0084, proposed ADR-0086 and the following owners.

| Owner | Reuse | Keep separate |
|---|---|---|
| tools/orchestration/qa_knowledge.py (L138-L269) and qa_sync.py (L586-L605) | Reviewed summaries, project filter after authorization, expiry and reviewed-source references for local selection. | Never upload the SQLite file, summary objects, model cards, run events or raw local identifiers. Existing team sync grants no public permission. |
| tools/hub/federated_knowledge_lake.py (L49-L189) and knowledge_promoter.py (L148-L195) | Existing SQLite knowledge and optional ranking over an already isolated local scope. | Current consensus combines project observations. Do not expose its queries as tenant authorization, proof or publication. |
| tools/orchestration/qa_service.py (L100-L155, L822-L850) and qa_sync.py (L322-L421) | Canonical digest, bounded validation principles, idempotent receipts, retry and cursor patterns. | Existing server is loopback-only and accepts a closed set of QA event types. Keep it unchanged. Do not masquerade as a run_summary or expose its shared secrets. |
| M58, M69–M70, M76 | Reuse leak checks for their actual scope, local experience admission, federation restrictions and unverified import. | Existing leak detectors do not guarantee de-identification. Add a closed schema and maintainer review. No second learning engine. |
| tools/hub/knowledge_editorial_council.py and knowledge_synthesizer.py | Keep optional internal editorial workflows downstream of separate approvals. | No remote LLM, third-party enrichment, patch generation, CI changes or automatic promotion in the network path. |
| tools/orchestration/qa_platform.py, qa_routes.py, tools/core/cli_specs.json | Existing routing, discovery, tagged output and Node forwarding. | Keep the client independent of tools/hub, which the inspected npm packaging excludes. |
| .github/workflows/ci_auto_heal.yml and tools/heal/heal_pr_automator.py | Reuse the existing gh PR flow as a reference for head/base checks and draft handling. | Never push the active project branch. Healing drafts can contain code and project details. Use a new fixed, safe contribution body. |
| tools/report/github_pr_annotator.py (L309-L350) | Reuse workflow command escaping, bounded findings and summary-only output from a trusted pinned validator build. | The fork check has no comment-write authority. Do not echo input, tokens or raw failure payloads. |
| .github/workflows/release.yml, tools/hub/package_release.py and tools/hub/hub_publisher.py | Reuse SHA-pinned actions, least-privilege jobs, artifact digest checks and release confirmation patterns. | The Hub publisher coordinates product tags and npm. Do not invoke it, release the product or include the product file inventory in a knowledge release. |

**Operator handoff.** The Hub repository owns reviewed templates under `templates/knowledge_repo/`. Only a separately authorized bootstrap copies templates to the target repository and configures CODEOWNERS, rules, independent maintainers, required checks and release credentials. Templates are inert in the product repository. The knowledge repository owns `knowledge/<domain>/<card-digest>.json`, `registry/revoked.json`, reviewed catalog metadata, maintainer policy and its own workflows. Keep executable validators in the trusted Hub distribution at a reviewed immutable revision. Check private repository feature availability before activation. Where controls cannot be enforced keep sharing disabled for that destination.

**Alternatives and future extension.** GitHub Releases fits read-mostly, versioned packs. GitHub Pages may host documentation only. Editing one shared database or putting raw project events on GitHub would defeat isolation. Defer a self-hosted provider until supported demand for data residency, private pre-moderation, fine-grained tenant controls, enforceable deletion terms or sustained measured throttling justifies it. Reuse the same card, consent, manifest, rollback and admission contracts. Add provider conformance tests, separate trust roots and a migration ADR before moving any data. Bind new grants to the new destination. Never mirror existing repositories automatically. No later version number is reserved.

**Implementation references.** Check [release asset download responses](https://docs.github.com/en/rest/releases/assets), [GitHub Actions secure use](https://docs.github.com/en/actions/reference/security/secure-use), [protected branch rules](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-protected-branches/about-protected-branches), [API limits](https://docs.github.com/en/rest/using-the-rest-api/rate-limits-for-the-rest-api) and [limits of history cleanup](https://docs.github.com/en/authentication/keeping-your-account-and-data-secure/removing-sensitive-data-from-a-repository) before implementation. Recheck on the target GitHub plan and repository.

## 1. Affected Files & Blast Radius

Review the targets below against the current branch before execution. A proposed new path is reserved only in this plan. A repeated path is permitted only across serial milestones. Leave unrelated work, active plans and provider configuration intact. Existing modules referenced above remain read-only unless declared below.

### Target Files & Structural Anchors

| Action | File Path & Structural Anchor | Scope & Responsibility |
|---|---|---|
| `[MODIFY]` | `docs/adr/ADR-0084-case-evidence-and-release-decisions.md` (AST: ADR-0084) | Define case identity and privacy • M1 |
| `[MODIFY]` | `tools/orchestration/qa_case.py` (AST: CaseKey) | Define case identity and privacy • M1, M23F |
| `[MODIFY]` | `tests/orchestration/test_qa_estcase.py` (AST: test_positive_distinct_identities_and_secret_redaction) | Define case identity and privacy • M1 |
| `[MODIFY]` | `tools/orchestration/qa_evidence.py` (AST: _case) | Extract attempts at the evidence boundary • M2, M14, M23F, M23L |
| `[MODIFY]` | `tools/orchestration/qa_execution.py` (AST: _run) | Extract attempts at the evidence boundary • M2, M14 |
| `[MODIFY]` | `tests/orchestration/test_qa_evidence.py` (AST: test_positive_nominal_stores_only_test_identity) | Extract attempts at the evidence boundary • M2, M23L |
| `[MODIFY]` | `tools/orchestration/qa_history.py` (AST: load_attempts) | Persist evidence and rebuild history • M3, M4, M23B, M23J |
| `[MODIFY]` | `tools/orchestration/qa_platform.py` (AST: plan) | Persist evidence and rebuild history • M3, M5, M11, M16, M23A, M23C, M23E, M60E, M90 |
| `[MODIFY]` | `tests/orchestration/test_qa_history.py` (AST: test_positive_schema2_execute_idempotent_ingest_and_rebuild) | Persist evidence and rebuild history • M3, M23J |
| `[MODIFY]` | `tools/orchestration/qa_stability.py` (AST: Stability) | Detect intermittent outcomes • M4, M23C |
| `[MODIFY]` | `tests/orchestration/test_qa_stability.py` (AST: test_positive_suspected_flaky_persistent_stable_regression_and_retries) | Detect intermittent outcomes • M4 |
| `[MODIFY]` | `tools/orchestration/qa_routes.py` (AST: exit_for_status) | Expose case history and baseline risk • M5, M11, M16, M21, M26, M31, M36, M41, M46, M50, M59, M65, M71, M60E, M90 |
| `[MODIFY]` | `tests/orchestration/test_qa_platform.py` (AST: test_positive_read_only_plan_uses_impact_without_dropping_suites) | Expose case history and baseline risk • M5, M6, M23C |
| `[MODIFY]` | `tests/orchestration/test_qa_interfaces.py` (AST: test_integration_mcp_review_is_read_only) | Protect legacy clients • M6 |
| `[MODIFY]` | `tests/core/test_cli_dx_namespaces.py` (AST: test_positive_cli_discovery_and_execution) | Protect legacy clients • M6, M7, M12, M17, M22, M28, M33, M38, M42, M47, M53, M59, M65, M71, M78, M91 |
| `[MODIFY]` | `tools/core/cli_specs.json` (AST: cmd_qa) | Publish the Test Intelligence CLI contract • M7, M12, M17, M22, M28, M33, M38, M42, M47, M53, M59, M65, M71, M78, M60F, M91 |
| `[MODIFY]` | `tools/tools_schema.json` (AST: qa_platform) | Publish the Test Intelligence CLI contract • M7, M12, M17, M22, M28, M33, M38, M42, M47, M53, M59, M65, M71, M78, M60F, M91 |
| `[MODIFY]` | `docs/guides/QA_WORKFLOW.en.md` (AST: qa) | Document and verify Test Intelligence • M8, M13, M18, M23, M29, M34, M39, M43, M48, M54, M60I |
| `[MODIFY]` | `docs/guides/QA_WORKFLOW.vi.md` (AST: qa) | Document and verify Test Intelligence • M8, M13, M18, M23, M29, M34, M39, M43, M48, M54, M60I |
| `[MODIFY]` | `tests/report/test_docs_site_generator.py` (AST: test_positive_compiles_52_skills_15_core_cli_and_zero_broken_links) | Document and verify Test Intelligence • M8, M13, M18, M23, M29, M34, M39, M43, M48, M54, M60, M66, M72, M94 |
| `[MODIFY]` | `tools/orchestration/qa_dataset.py` (AST: build_chronological_dataset) | Create chronological training sets • M9, M23B, M23D, M23K |
| `[MODIFY]` | `tests/orchestration/test_qa_dataset.py` (AST: test_positive_chronological_features_replay_digest_and_forward_splits) | Create chronological training sets • M9, M23B, M23D, M23K |
| `[MODIFY]` | `tools/orchestration/qa_rank.py` (AST: recall_at_time_budget) | Train and evaluate new weights • M10, M23D, M23E |
| `[MODIFY]` | `tests/orchestration/test_qa_rank.py` (AST: test_positive_train_beats_rules_deterministic_and_persists) | Train and evaluate new weights • M10, M11, M23E |
| `[MODIFY]` | `tests/orchestration/test_qa_signal.py` (AST: test_positive_failure_signal_contract_and_allowlisted_normalization) | Collect safe diagnostic signals • M14, M23F |
| `[MODIFY]` | `tools/orchestration/qa_diagnosis.py` (AST: load_triage_ledger) | Cluster and classify causes • M15, M23A |
| `[MODIFY]` | `tests/orchestration/test_qa_diagnosis.py` (AST: test_positive_diagnose_categories_orthogonal_flakiness_and_clustering) | Cluster and classify causes • M15, M16, M23A |
| `[MODIFY]` | `tools/orchestration/qa_locator.py` (AST: DomNode) | Constrain locator candidates • M19, M20, M23G, M23H |
| `[MODIFY]` | `tests/orchestration/test_qa_locator.py` (AST: test_positive_playwright_and_pytest_playwright_20_seeded_each) | Constrain locator candidates • M19, M23G |
| `[MODIFY]` | `tools/orchestration/qa_repair.py` (AST: TrialOutcome) | Reproduce and verify in isolation • M20, M23I |
| `[MODIFY]` | `tests/orchestration/test_qa_repair.py` (AST: test_positive_full_verification_and_adr0079_vote) | Reproduce and verify in isolation • M20, M23I |
| `[MODIFY]` | `tools/orchestration/qa_proposal.py` (AST: HealAuthority) | Integrate opt-in healing and draft PR • M21, M46, M23H, M23I |
| `[MODIFY]` | `tests/orchestration/test_qa_proposal.py` (AST: test_positive_authorized_draft_pr_and_idempotency) | Integrate opt-in healing and draft PR • M21, M23H |
| `[MODIFY]` | `tests/orchestration/test_qa_browser_targets.py` | Reject ambiguous browser targets • M23G |
| `[MODIFY]` | `tools/report/qa_learning_pilot.py` | Measure learning on real history • M23P |
| `[MODIFY]` | `tests/report/test_qa_learning_pilot.py` | Measure learning on real history • M23P |
| `[MODIFY]` | `tools/report/qa_diagnosis_pilot.py` | Measure independent failure analysis • M23Q |
| `[MODIFY]` | `tests/report/test_qa_diagnosis_pilot.py` | Measure independent failure analysis • M23Q |
| `[MODIFY]` | `tools/report/qa_healing_pilot.py` | Verify repairs in real browsers • M23R |
| `[MODIFY]` | `tests/report/test_qa_healing_pilot.py` | Verify repairs in real browsers • M23R |
| `[MODIFY]` | `tools/report/qa_readiness.py` | Decide whether distributed work may start • M23S |
| `[MODIFY]` | `tests/report/test_qa_readiness.py` | Decide whether distributed work may start • M23S |
| `[MODIFY]` | `tools/orchestration/qa_shards.py` | Design a closed work manifest • M24 |
| `[MODIFY]` | `tests/orchestration/test_qa_shards.py` | Design a closed work manifest • M24 |
| `[MODIFY]` | `tools/orchestration/qa_workers.py` | Lease work to separate hosts • M25 |
| `[MODIFY]` | `tests/orchestration/test_qa_workers.py` | Lease work to separate hosts • M25 |
| `[MODIFY]` | `tools/orchestration/qa_merge.py` | Merge actual multi-host runs • M26 |
| `[MODIFY]` | `tests/orchestration/test_qa_merge.py` | Merge actual multi-host runs • M26, M27 |
| `[CREATE]` | `.github/workflows/qa_distributed_acceptance.yml` | Prove routing on two CI hosts • M27 |
| `[MODIFY]` | `tools/orchestration/qa_service.py` | Add a shared evidence service • M30 |
| `[MODIFY]` | `tests/orchestration/test_qa_service.py` | Add a shared evidence service • M30 |
| `[MODIFY]` | `tools/orchestration/qa_sync.py` | Sync disconnected members and feedback • M31, M32 |
| `[MODIFY]` | `tests/orchestration/test_qa_sync.py` | Sync disconnected members and feedback • M31 |
| `[MODIFY]` | `tools/orchestration/qa_knowledge.py` | Publish reviewed knowledge • M32 |
| `[MODIFY]` | `tests/orchestration/test_qa_knowledge.py` | Publish reviewed knowledge • M32 |
| `[MODIFY]` | `tools/orchestration/qa_view.py` | Build read-only quality projections • M35 |
| `[MODIFY]` | `tests/orchestration/test_qa_view.py` | Build read-only quality projections • M35 |
| `[MODIFY]` | `tools/dashboard/serve_dashboard.py` (AST: generate_dashboard_html) | Deliver the dashboard • M36 |
| `[MODIFY]` | `tests/orchestration/test_qa_dash.py` | Deliver the dashboard • M36, M37 |
| `[MODIFY]` | `tests/context/test_qa_dashboard_browser.py` | Verify team dashboard end to end • M37 |
| `[MODIFY]` | `tools/orchestration/qa_issues.py` | Deduplicate Jira creation by occurrence group • M40 |
| `[MODIFY]` | `tests/orchestration/test_qa_issues.py` | Deduplicate Jira creation by occurrence group • M40 |
| `[MODIFY]` | `tools/orchestration/qa_lifecycle.py` | Synchronize transitions and retest • M41 |
| `[MODIFY]` | `tests/orchestration/test_qa_lifecycle.py` | Synchronize transitions and retest • M41 |
| `[MODIFY]` | `tools/orchestration/qa_incidents.py` | Sanitize production incidents • M44 |
| `[MODIFY]` | `tests/orchestration/test_qa_incidents.py` | Sanitize production incidents • M44 |
| `[MODIFY]` | `tools/orchestration/qa_regression.py` | Generate and validate regression tests • M45 |
| `[MODIFY]` | `tests/orchestration/test_qa_regression.py` | Generate and validate regression tests • M45, M46 |
| `[MODIFY]` | `tools/orchestration/qa_policy.py` | Evaluate release policy per artifact • M49, M75 |
| `[MODIFY]` | `tests/orchestration/test_qa_policy.py` | Evaluate release policy per artifact • M49 |
| `[MODIFY]` | `tools/orchestration/qa_cycle.py` | Orchestrate the closed loop • M50 |
| `[MODIFY]` | `tests/orchestration/test_qa_cycle.py` | Orchestrate the closed loop • M50 |
| `[MODIFY]` | `.github/workflows/ci_quality_gates.yml` (AST: jobs) | Rehearse CI decisions without publishing • M51 |
| `[MODIFY]` | `.github/workflows/_reusable_verify_suite.yml` (AST: coverage-and-receipt) | Rehearse CI decisions without publishing • M51 |
| `[MODIFY]` | `tests/design/test_qa_release_policy.py` | Rehearse CI decisions without publishing • M51, M52 |
| `[MODIFY]` | `.github/workflows/release.yml` (AST: verify-release) | Enforce the decision before fan-out • M52 |
| `[MODIFY]` | `tools/orchestration/qa_workflow_bridge.py` (AST: WorkflowEvidence) | Unified Workflow Integration • M5A |
| `[MODIFY]` | `tests/orchestration/test_qa_workflow_bridge.py` (AST: test_positive_dedup_ingest_exact_reuse_feedback_and_trace_links) | Unified Workflow Integration • M5A |
| `[MODIFY]` | `tools/orchestration/workflow_cli.py` (AST: run_manual_workflow) | Unified Workflow Integration • M5B, M16A, M27A, M50A, M23O, M75 |
| `[MODIFY]` | `tests/orchestration/test_qa_workflow_manual.py` (AST: test_positive_manual_links_two_variants_reverse_lookup_and_independent_verdict) | Unified Workflow Integration • M5B |
| `[MODIFY]` | `tools/orchestration/solo_phase_certifier.py` (AST: certify_green_phase) | Unified Workflow Integration • M5C, M23N |
| `[MODIFY]` | `tests/orchestration/test_qa_workflow_solo.py` (AST: test_positive_ingest_pytest_and_playwright_once_and_replay_idempotent) | Unified Workflow Integration • M5C, M23N |
| `[MODIFY]` | `tools/design/super_plan_routing.py` (AST: calculate_risk_routing) | Unified Workflow Integration • M11A, M23M |
| `[MODIFY]` | `tools/design/super_plan_engine.py` (AST: _cli_handle_route) | Unified Workflow Integration • M11A |
| `[MODIFY]` | `tests/orchestration/test_qa_workflow_risk.py` (AST: test_positive_active_model_elevates_cases_and_preserves_risk_floor) | Unified Workflow Integration • M11A, M23M |
| `[MODIFY]` | `tests/orchestration/test_qa_workflow_debug.py` (AST: test_positive_debug_confirmed_feedback_idempotency_correction_and_reproduction) | Unified Workflow Integration • M16A, M23O |
| `[MODIFY]` | `tools/orchestration/senior_code_review.py` (AST: evaluate_review) | Unified Workflow Integration • M16B |
| `[MODIFY]` | `tests/orchestration/test_qa_workflow_review.py` (AST: test_positive_matching_run_cited_once_and_confirmed_debug_notes_only) | Unified Workflow Integration • M16B |
| `[MODIFY]` | `tests/orchestration/test_qa_workflow_teamwork.py` | Unified Workflow Integration • M27A |
| `[MODIFY]` | `tests/orchestration/test_qa_workflow_ship.py` | Unified Workflow Integration • M50A |
| `[MODIFY]` | `tools/orchestration/self_improve_harness.py` (AST: SelfImproveHarness) | Wire Two-Tier selection into offline/opt-in ratchet • M64 |
| `[MODIFY]` | `tools/hub/harness_sentinel.py` (AST: HarnessSentinel) | Add Step 7 recursive harness evolution health check • M73 |
| `[MODIFY]` | `docs/adr/ADR-0085-recursive-harness-evolution-boundaries.md` | Define immutable core exclusions and MIT clean-room rules • M55 |
| `[MODIFY]` | `tools/harness/surface.py` | Editable SurfaceSpec, validation, autotrigger and Jaccard diversity • M55 |
| `[MODIFY]` | `tests/harness/test_surface.py` | Verify SurfaceSpec caps, closure and immutable guards • M55 |
| `[MODIFY]` | `tools/harness/runmark.py` | SHA-256 harness/input/policy fingerprint and cross-OS file lock • M56 |
| `[MODIFY]` | `tests/harness/test_runmark.py` | Verify atomic runmark reuse and POSIX/Windows lock fallback • M56 |
| `[MODIFY]` | `tools/harness/env_scrubber.py` | Centralized credential scrubbing and short-path worker sandbox • M57 |
| `[MODIFY]` | `tests/harness/test_env_scrubber.py` | Verify 25-var secret scrub matrix and worker isolation • M57 |
| `[MODIFY]` | `tools/harness/leak_tripwire.py` | Grader-verdict marker scan, canary block and prompt-pack word lint • M58 |
| `[MODIFY]` | `tests/harness/test_leak_tripwire.py` | Verify anti-leak tripwire and forbidden measurement terms • M58 |
| `[MODIFY]` | `docs/guides/HARNESS_EVOLUTION.en.md` | Document v8.1-v8.3 harness evolution CLI and safety • M60, M66, M72 |
| `[MODIFY]` | `docs/guides/HARNESS_EVOLUTION.vi.md` | Vietnamese guide for v8.1-v8.3 harness evolution CLI • M60, M66, M72 |
| `[CREATE]` | `tools/harness/evidence_tree.py` | Filesystem-as-context builder with names-only and redaction modes • M61, M70 |
| `[CREATE]` | `tests/harness/test_evidence_tree.py` | Verify redacted evidence layout and names-only mode • M61 |
| `[CREATE]` | `tools/harness/budget_ledger.py` | Enforce `R=4k`, `P=3k`, duplicate-label guard, USD/token/KV caps • M62 |
| `[CREATE]` | `tests/harness/test_budget_ledger.py` | Verify budget identity, early-stop and duplicate rejection • M62 |
| `[CREATE]` | `tools/harness/loop.py` | Clean-room INV/DOM Propose-Probe-Compose engine (`agg`/`seq`) • M63, M70 |
| `[CREATE]` | `tools/harness/adapter_qa.py` | Deterministic QA adapter binding pytest, verify_all and micro_mutator • M63 |
| `[CREATE]` | `tests/harness/test_loop.py` | Verify parallel/sequential modes and retry edit preservation • M63 |
| `[CREATE]` | `tools/harness/selection.py` | Two-Tier deterministic gate plus blind shuffled tie-break with `base` • M64 |
| `[CREATE]` | `tests/harness/test_selection.py` | Verify `base` retention, mutation veto and seeded anonymization • M64 |
| `[CREATE]` | `tools/harness/prompt_packs.py` | Typed QA domain prompt packs with measurement-word enforcement • M67 |
| `[CREATE]` | `tests/harness/test_prompt_packs.py` | Verify 5 QA domain prompt packs and schema bans • M67 |
| `[CREATE]` | `tools/harness/causal_reflector.py` | Extract causal edit rows (`helped`/`hurt`/`no observed effect`/`confounded`) • M68 |
| `[CREATE]` | `tests/harness/test_causal_reflector.py` | Verify causal classification and confounded suppression • M68 |
| `[CREATE]` | `tools/harness/experience_library.py` | Top-K TTL-bounded causal library with Gate 9 collision guard • M69, M89 |
| `[CREATE]` | `tests/harness/test_experience_library.py` | Verify anti-poisoning, TTL 90d, cap 2048 and prefix retention • M69 |
| `[CREATE]` | `tests/harness/test_loop_library_replay.py` | Verify prefix-safe replay without future leakage • M70 |
| `[CREATE]` | `docs/adr/ADR-0086-harness-governance-and-federation.md` | Define governed harness promotion and anonymized federation policy • M73 |
| `[CREATE]` | `tests/harness/test_harness_sentinel_step7.py` | Verify Step 7 evolution health telemetry and noise floor • M73 |
| `[CREATE]` | `tools/harness/promotion_bridge.py` | Emit HMAC-signed draft PR/shadow promotion bundles • M74 |
| `[CREATE]` | `tests/harness/test_promotion_bridge.py` | Verify draft-only emission, HMAC binding and stale refusal • M74 |
| `[CREATE]` | `tests/harness/test_harness_ship_gate.py` | Verify read-only `/ship` and `qa_policy` promotion gating • M75 |
| `[CREATE]` | `tools/harness/federation.py` | Anonymized cross-spoke lesson exchange blocking executable imports • M76, M80 |
| `[CREATE]` | `tests/harness/test_federation.py` | Verify canary scrub and script/hook import refusal • M76 |
| `[CREATE]` | `tools/report/harness_pilot.py` | Held-out QA harness lift evaluator vs `k=1` noise floor • M77 |
| `[CREATE]` | `tests/report/test_harness_pilot.py` | Verify noise-floor threshold and missing-data abstention • M77 |

### Guided QA additional targets

| Action | Target | Responsibility |
|---|---|---|
| `[MODIFY]` | `docs/adr/ADR-0087-guided-qa.md` (New) | Record advice versus execution and evidence ownership. Recheck number before authoring. |
| `[MODIFY]` | `tools/core/qa_guide.py` (New) | Pure intent questions, task choice and role cards. |
| `[MODIFY]` | `tests/core/test_qa_guide.py` (New) | Bilingual, ambiguous and unsafe requests. |
| `[MODIFY]` | `tools/orchestration/qa_brief.py` (New) | Verified run summary and weekly comparison. |
| `[MODIFY]` | `tests/orchestration/test_qa_brief.py` (New) | Evidence, selection and window boundaries. |
| `[MODIFY]` | `tests/orchestration/test_qa_guide_cli.py` (New) | Local route tests and Node/Python contract. |
| `[MODIFY]` | `docs/CLI_REFERENCE.md` | Generated Vietnamese reference., M93 |
| `[MODIFY]` | `docs/CLI_REFERENCE.en.md` | Generated English reference., M93 |
| `[MODIFY]` | `templates/ai_bridges/AGENTS.md` | Codex client hint after immutable prefix. |
| `[MODIFY]` | `tests/core/test_host_sync.py` | Check client upgrade and idempotence. |
| `[MODIFY]` | `tests/core/test_command_discovery.py` (AST: test_positive_task_lookup) | Bilingual discoverability and legacy path stability., M93 |
| `[MODIFY]` | `templates/ai_bridges/CLAUDE.md` | Antigravity plugin rules source and Claude client • M60H |

Direct consumers are Python CLI, Node forwarding, catalog discovery and Codex and the shared Claude/Antigravity template. Keep legacy onboarding JSON, all existing qa actions, report schema 1/2, MCP synapse_qa_review, desktop storage, CI policy, package manifests and installed host files unchanged. A client with an older CLI must fall back to help --start and qa review. Check generated references against the exact integration base. Avoid touching unrelated diffs.

### Global Knowledge Network additional targets

| Action | Target | Owner nodes |
|---|---|---|
| `[CREATE]` | `docs/adr/ADR-0088-global-knowledge-network.md` | M79 |
| `[CREATE]` | `tools/orchestration/network_policy.py` | M79 |
| `[CREATE]` | `tests/orchestration/test_network_policy.py` | M79 |
| `[CREATE]` | `tools/orchestration/network_bundle.py` | M80 |
| `[CREATE]` | `tests/orchestration/test_network_bundle.py` | M80 |
| `[CREATE]` | `tools/orchestration/network_consent.py` | M81 |
| `[CREATE]` | `tests/orchestration/test_network_consent.py` | M81 |
| `[CREATE]` | `tools/network_signature.js` | M82 |
| `[CREATE]` | `tools/orchestration/network_trust.py` | M82 |
| `[CREATE]` | `tests/orchestration/test_network_trust.py` | M82 |
| `[CREATE]` | `tools/orchestration/network_github.py` | M83 |
| `[CREATE]` | `tests/orchestration/test_network_github.py` | M83 |
| `[CREATE]` | `tools/hub/network_moderation.py` | M84 |
| `[CREATE]` | `templates/knowledge_repo/validate.yml` | M84 |
| `[CREATE]` | `tests/core/test_network_moderation.py` | M84 |
| `[CREATE]` | `tools/hub/network_release.py` | M85, M87 |
| `[CREATE]` | `templates/knowledge_repo/release.yml` | M85 |
| `[CREATE]` | `tests/core/test_network_release.py` | M85 |
| `[CREATE]` | `tools/orchestration/network_client.py` | M86, M87, M88 |
| `[CREATE]` | `tests/orchestration/test_network_client.py` | M86 |
| `[CREATE]` | `tests/core/test_network_withdrawal.py` | M87 |
| `[CREATE]` | `tools/orchestration/network_inbox.py` | M88 |
| `[CREATE]` | `tests/orchestration/test_network_inbox.py` | M88 |
| `[CREATE]` | `tools/orchestration/network_admission.py` | M89 |
| `[CREATE]` | `tests/orchestration/test_network_admission.py` | M89 |
| `[CREATE]` | `tests/orchestration/test_network_cli.py` | M90 |
| `[MODIFY]` | `package.json` | M92 |
| `[MODIFY]` | `tests/core/test_packaging_npm.py` | M92 |
| `[MODIFY]` | `tests/core/test_packaging_wheel.py` | M92 |
| `[CREATE]` | `docs/guides/GLOBAL_KNOWLEDGE_NETWORK.en.md` | M94 |
| `[CREATE]` | `docs/guides/GLOBAL_KNOWLEDGE_NETWORK.vi.md` | M94 |
| `[CREATE]` | `tools/report/network_pilot.py` | M95 |
| `[CREATE]` | `tests/report/test_network_pilot.py` | M95 |
| `[CREATE]` | `tests/orchestration/test_network_e2e.py` | M95 |

Existing targets above carry their M79–M95 IDs. M80 and M89 modify the M76 and M69 targets on the accepted base. The two knowledge repository templates are staged files only. No changes to active product workflows. Reconcile generated or missing files before implementation.

### Blast Radius & Downstream Dependencies

- **Direct Callers** — Node CLI via `tools/core/cli_specs.json::cmd_qa`, direct Python callers and `tools/mcp/mcp_tool_handlers.py::handle_tool_call`. Re-run [the CLI contract](../../tests/core/test_cli_dx_namespaces.py), [MCP review](../../tests/orchestration/test_qa_interfaces.py) and packed npm and wheel tests for every public change. Keep review read-only and active-workspace scoped.
- **Regression Risk** — High. Prevent status promotion, silent data loss, foreign evidence and repeated writes. Validate the actual invocation and artifact boundary. A mocked API alone is insufficient for pilot approval.
- **Working scope** — Route detected other active plan files. This export is planning only. Before runtime edits recheck concurrency and use an isolated worktree on collision. Reserve a fresh ADR number if necessary. Regenerate per-release anchors after each accepted checkpoint. Re-plan a scope change before writing it.

## 2. Data Flow & Interface Signatures

**Event flow** — Collect runner evidence once, normalize, commit a bounded immutable report, project into history and calculate risk. Triage and review append records linked to the prior digest. Workers submit observations to a verifier. The shared service replicates accepted events. Dashboards are projections. Jira, repair and regression use explicit action receipts. Release consumes an exact snapshot.

**Case identity** — Project, engine, canonical path, suite, full title token, explicit parameter ID or protected digest and stable repeat index. Keep execution environment, revision and attempt outside the logical ID. Version the identity algorithm. For uncertain joins mark identity incomplete and omit the item from training while keeping its file in scope. No ordinal matching across reordered tests. Prefer collection manifests to detect partially emitted suites. Record case durations and runner wall time separately.

**Immutable facts** — Envelope carries schema, project, producer, source and artifact digests, build, run, shard, environment, UTC timestamps, attempt, trust and payload digest. Deduplication keys include project, build, run, case, environment and attempt. An exact replay does nothing. Divergent data under the same key is a conflict. Failed evidence dominates the run, otherwise incomplete evidence blocks. Skips, retries and infrastructure errors do not increase the independent sample count. Stricter policy can hold a release even when tests passed.

**Learning** — Statistical model fits only trusted, reviewed prior events. Run modes are disabled, shadow and active for ranking. Estimate the rules baseline probability from the training partition only. Compute time-budget recall against confirmed eligible failures, group by build and deduplicate retries. Monitor exposure and abstention by project. Keep a separate deterministic policy for publishing.

**Trust and actions** — Local SQLite is a disposable index. Use a single authorized service writer for the first team pilot, never a shared SQLite file over a network. Use a project-scoped transport with established authentication, encrypted connections, separate read and action rights, key rotation and auditable revocation. Design retention, deletion of derived data and backup recovery with the data owner. External writes default to preview. Explicit per-project authority may enable draft creation, issue transitions and retests. No model output is executable input.

**Harness evolution** — After `v8.0.0` acceptance, recursive harness adaptation operates strictly on an explicit `SurfaceSpec` whitelist while hard-excluding immutable core files (`tools/core/author_integrity.py`, `tools/core/verify_all.py`, `tools/orchestration/qa_policy.py`, and `AGENTS.md` §0–§1.1). Every probe executes inside sandboxed worktrees with centralized credential scrubbing (`env_scrubber`), short-path temp isolation, `pre_bash_guard`, and zero `--dangerously-*` bypass flags. Candidate selection is Two-Tier: Tier 1 enforces deterministic `verify_all`, `pytest`, and `micro_mutator >= 80%` hard gates; Tier 2 applies seeded blind anonymized tie-breaking with `base` always retained in the pool. Only verifier-backed, non-`confounded` lessons enter the active domain library (90-day TTL, 2,048-entry cap, Gate 9 collision `< 0.75`). Promotion to `main` or CI gates emits HMAC-signed draft bundles only and requires independent human release-owner approval through `qa_policy` and `/ship`.

### Unified Workflow Integration contract

Use an internal adapter over the M3 history, without a second database or a new public command. At v7.1 keep only local adapters. A workflow receives authorized references to run and case IDs plus a binding digest. It cannot choose an arbitrary workspace. Check these separate rights at the service boundary.

| Operation | Permitted effect | Failure handling |
|---|---|---|
| Read or link evidence | Read a scoped projection. Only a mapping editor can persist an approved trace link | Return an explicit gap on missing, stale or mismatched evidence. No implicit rerun |
| Ingest | An authorized producer appends a normalized result with source, trust level and receipt reference | Exact replay has no effect. Reject conflicts and preserve the original record. A local result never acquires CI trust |
| Annotate | An authorized reviewer appends a confirmed scoped correction | Unconfirmed diagnoses remain separate. Never overwrite an original verdict |
| Execute | Only an explicit authorized runner or required verification phase starts a test | Reads, imports and proposed fixes grant no execution or publication right |

**Reuse rule.** Verify the evidence digest and origin, project, full source tree including uncommitted changes, runner and dependency versions, relevant environment and configuration, fixture revision, exact selection, attempt, purpose, trust and policy freshness. Reject missing fields, partial reports and incompatible scopes. A verified prior failure can inform diagnosis. It cannot certify a later build. Deduplicate by the original execution identity from M3, independent of the importing workflow. Fresh reproduction, Red and Green, mutation, fix verification and policy-mandated reruns always execute as required. Count runner launches at the adapter boundary.

**Rollback.** Disable a failing adapter independently and retain the original workflow plus immutable reports. Mark gaps explicitly. Required checks remain mandatory. Fail closed for shared allocation and release eligibility if their required evidence is unavailable.

### Proposed operator contracts

| First release | Entry points to add or extend | Persisted result and controlled effect |
|---|---|---|
| 7.1 | `qa history`, `qa review`, `qa feedback`, `qa plan` | History and statistics by project, case and environment. Keep feedback separate and avoid writes from plan or review |
| 7.2 | `qa learn`, `qa plan` | Versioned coefficients and an explanation of order. Refit only from an explicit learn action or approved scheduled task |
| 7.3 | `qa review`, `qa feedback` | Cluster, proposed cause, evidence and a correction chain |
| 7.4 | `qa run` with opt-in repair | Separate verification run and local patch or authorized draft PR |
| 7.5 | `qa run` with distributed mode, `qa worker` | Manifest-bound shard receipts and merged results |
| 7.6 | `qa sync` | Per-project cursor, conflicts and last verified watermark |
| 7.7 | `qa dashboard` | Local or authenticated team view, read-only |
| 7.8 | `qa defects sync` | External reference, transition ledger and targeted retest receipt |
| 7.9 | `qa incident` | Sanitized record, red and green proofs, regression draft |
| 8.0 | `qa cycle`, `qa gate` | Restartable state machine and deterministic ALLOW, DENY or HOLD receipt |
| 8.1 | `qa harness inspect`, `qa harness validate` | Read-only surface census, immutable guard check, run identity digest and leak scan |
| 8.2 | `qa harness evolve` (`--dry-run` default, `--k 1`) | Sandboxed Propose-Probe-Compose run, budget ledger and Two-Tier selection receipt |
| 8.3 | `qa harness library`, `qa harness report` | Prefix-safe top-K causal lesson lookup, prune, TTL status and `k=1` noise-floor summary |
| 9.0 | `qa harness promote`, `qa harness federate` | HMAC-signed draft PR bundle (human approval required) and anonymized lesson exchange |

In M5 register a small subcommand dispatcher from the current main function. Each later CLI slice owns its adapter and tests before the registry refresh. Keep the new route module limited to parser and dispatch. Recheck the registry, help examples, generated schema and package inventory separately. Additional write paths require a new scoped node.

**Release milestones vs operating modes** — A version can ship a disabled or observation-only capability while its field trial continues. Record it as pending activation. Do not mark its acceptance objective fulfilled until evidence meets the table. Simulated fixtures verify mechanics. Measured promotion and permission decisions require separate real pilot evidence. A validated fallback may support later increments with dependent actions disabled, except at the mandatory M24 boundary. A provisional v7.4.0 or v7.4.1 checkpoint may advance only to corrective work while known findings remain open. Carry each finding forward explicitly. No waiver, fallback or observation-only result permits v7.5.0.

**Minimal typed projections** — New contracts below are design targets. Every stored or transported event also includes the envelope. Display records, test receipts and release receipts have separate lifetimes. Keep additional fields backward compatible.

```python
from dataclasses import dataclass

@dataclass(frozen=True)
class CaseKey:
    project: str
    case_id: str
    env: str
    revision: str

@dataclass(frozen=True)
class CaseAttempt:
    case_id: str
    attempt: int
    outcome: str
    duration_ms: int | None

@dataclass(frozen=True)
class HistoryBatch:
    run_id: str
    schema: int
    digest: str
    complete: bool

@dataclass(frozen=True)
class Stability:
    case_id: str
    support: int
    flips: int
    state: str

@dataclass(frozen=True)
class BaselineRisk:
    case_id: str
    priority: float
    reasons: tuple[str, ...]

@dataclass(frozen=True)
class Compatibility:
    reports: int
    read_only: bool
    legacy_ok: bool

@dataclass(frozen=True)
class Cli71:
    version: str
    schema_ok: bool

@dataclass(frozen=True)
class Guide71:
    version: str
    examples: int

@dataclass(frozen=True)
class TrainingWindow:
    cutoff: str
    samples: int
    positives: int
    digest: str

@dataclass(frozen=True)
class ModelCard:
    model_id: str
    lift: float
    brier: float
    eligible: bool

@dataclass(frozen=True)
class RiskOrder:
    case_id: str
    probability: float | None
    model_id: str
    reason: str

@dataclass(frozen=True)
class Cli72:
    version: str
    schema_ok: bool

@dataclass(frozen=True)
class Guide72:
    version: str
    examples: int

@dataclass(frozen=True)
class FailureSignal:
    case_id: str
    family: str
    frame_hash: str
    env: str

@dataclass(frozen=True)
class Diagnosis:
    cluster_id: str
    category: str
    confidence: float
    reason: str

@dataclass(frozen=True)
class Triage:
    cluster_id: str
    label: str
    reviewer: str
    supersedes: str | None

@dataclass(frozen=True)
class Cli73:
    version: str
    schema_ok: bool

@dataclass(frozen=True)
class Guide73:
    version: str
    examples: int

@dataclass(frozen=True)
class LocatorCandidate:
    target: str
    old_hash: str
    patch_hash: str
    eligible: bool

@dataclass(frozen=True)
class RepairTrial:
    patch_hash: str
    reproduced: bool
    clean_runs: int
    verified: bool

@dataclass(frozen=True)
class Proposal:
    trial_id: str
    head_sha: str
    draft_url: str | None
    state: str

@dataclass(frozen=True)
class Cli74:
    version: str
    schema_ok: bool

@dataclass(frozen=True)
class Guide74:
    version: str
    examples: int

@dataclass(frozen=True)
class EffectiveTriage:
    revision: str
    decision_id: str
    accepted: bool

@dataclass(frozen=True)
class ReconciledLabels:
    revision: str
    snapshot_id: str
    accepted: bool

@dataclass(frozen=True)
class ComparableTrials:
    revision: str
    cohort_id: str
    accepted: bool

@dataclass(frozen=True)
class ForwardWindows:
    revision: str
    split_digest: str
    accepted: bool

@dataclass(frozen=True)
class BudgetRecall:
    revision: str
    order_digest: str
    accepted: bool

@dataclass(frozen=True)
class PrivateCaseView:
    revision: str
    schema_id: str
    accepted: bool

@dataclass(frozen=True)
class VerifiedTarget:
    revision: str
    target_digest: str
    accepted: bool

@dataclass(frozen=True)
class BoundPatch:
    revision: str
    source_digest: str
    accepted: bool

@dataclass(frozen=True)
class RepairProof:
    revision: str
    control_digest: str
    accepted: bool

@dataclass(frozen=True)
class QueryReview:
    revision: str
    scan_digest: str
    accepted: bool

@dataclass(frozen=True)
class ParityDataset:
    revision: str
    comparison_digest: str
    accepted: bool

@dataclass(frozen=True)
class ParityEvidence:
    revision: str
    comparison_digest: str
    accepted: bool

@dataclass(frozen=True)
class ParityRisk:
    revision: str
    comparison_digest: str
    accepted: bool

@dataclass(frozen=True)
class ParitySolo:
    revision: str
    comparison_digest: str
    accepted: bool

@dataclass(frozen=True)
class ParityDebug:
    revision: str
    comparison_digest: str
    accepted: bool

@dataclass(frozen=True)
class LearningPilot:
    revision: str
    evidence_digest: str
    accepted: bool

@dataclass(frozen=True)
class DiagnosisPilot:
    revision: str
    evidence_digest: str
    accepted: bool

@dataclass(frozen=True)
class HealingPilot:
    revision: str
    evidence_digest: str
    accepted: bool

@dataclass(frozen=True)
class ReadyForDistribution:
    revision: str
    evidence_digest: str
    accepted: bool

@dataclass(frozen=True)
class ShardPlan:
    plan_id: str
    revision: str
    units: tuple[str, ...]
    expires_at: str

@dataclass(frozen=True)
class Lease:
    unit_id: str
    generation: int
    worker: str
    deadline: str

@dataclass(frozen=True)
class RunBundle:
    manifest_id: str
    received: int
    missing: int
    verdict: str

@dataclass(frozen=True)
class HostProof:
    plan_id: str
    distinct_hosts: int
    parity: bool

@dataclass(frozen=True)
class Cli75:
    version: str
    schema_ok: bool

@dataclass(frozen=True)
class Guide75:
    version: str
    examples: int

@dataclass(frozen=True)
class SyncReceipt:
    project: str
    sequence: int
    digest: str
    accepted: bool

@dataclass(frozen=True)
class ReplicaState:
    cursor: str
    pending: int
    conflicts: int
    lag_ms: int

@dataclass(frozen=True)
class KnowledgeView:
    scope: str
    version: int
    lessons: int
    withdrawn: int

@dataclass(frozen=True)
class Cli76:
    version: str
    schema_ok: bool

@dataclass(frozen=True)
class Guide76:
    version: str
    examples: int

@dataclass(frozen=True)
class QualityView:
    project: str
    watermark: str
    incomplete: int
    stale: bool

@dataclass(frozen=True)
class DashboardResult:
    watermark: str
    authorized: bool
    case_count: int

@dataclass(frozen=True)
class DashboardProbe:
    accounts: int
    pages: int
    accessible: bool

@dataclass(frozen=True)
class Cli77:
    version: str
    schema_ok: bool

@dataclass(frozen=True)
class Guide77:
    version: str
    examples: int

@dataclass(frozen=True)
class IssueLink:
    fingerprint: str
    issue_key: str | None
    state: str

@dataclass(frozen=True)
class RetestReceipt:
    issue_key: str
    fix_sha: str
    run_id: str
    outcome: str

@dataclass(frozen=True)
class Cli78:
    version: str
    schema_ok: bool

@dataclass(frozen=True)
class Guide78:
    version: str
    examples: int

@dataclass(frozen=True)
class Incident:
    incident_id: str
    build: str
    contract_id: str
    signature: str

@dataclass(frozen=True)
class RegressionProof:
    incident_id: str
    case_id: str
    red_sha: str
    green_sha: str

@dataclass(frozen=True)
class CoverageLink:
    incident_id: str
    draft_url: str | None
    merged_case: str | None

@dataclass(frozen=True)
class Cli79:
    version: str
    schema_ok: bool

@dataclass(frozen=True)
class Guide79:
    version: str
    examples: int

@dataclass(frozen=True)
class Decision:
    build_sha: str
    policy_hash: str
    outcome: str
    reasons: tuple[str, ...]

@dataclass(frozen=True)
class Cycle:
    cycle_id: str
    state: str
    cursor: str
    decision: str

@dataclass(frozen=True)
class GateReceipt:
    attempt: str
    expected: str
    observed: str
    matched: bool

@dataclass(frozen=True)
class ReleaseReceipt:
    decision_id: str
    destination: str
    allowed: bool

@dataclass(frozen=True)
class Cli80:
    version: str
    schema_ok: bool

@dataclass(frozen=True)
class Guide80:
    version: str
    examples: int

@dataclass(frozen=True)
class WorkflowEvidence:
    run_id: str
    case_id: str
    attempt: int
    binding_digest: str
    producer: str
    trust: str
    complete: bool

@dataclass(frozen=True)
class TraceLink:
    project: str
    manual_case_id: str
    case_id: str
    requirement_id: str
    revision: str

@dataclass(frozen=True)
class SoloObservation:
    run_id: str
    milestone: str
    phase: str
    receipt_digest: str
    imported: bool

@dataclass(frozen=True)
class PlanningRisk:
    snapshot_id: str
    model_id: str
    source: str
    reasons: tuple[str,...]

@dataclass(frozen=True)
class DiagnosticFeedback:
    run_id: str
    case_id: str
    evidence_digest: str
    label: str
    reviewer: str

@dataclass(frozen=True)
class ReviewAttachment:
    run_id: str
    snapshot_digest: str
    evidence_state: str
    gaps: tuple[str,...]

@dataclass(frozen=True)
class TeamEvidence:
    manifest_id: str
    build_sha: str
    distinct_workers: int
    complete: bool

@dataclass(frozen=True)
class ShipEligibility:
    decision_id: str
    candidate_digest: str
    outcome: str
    reasons: tuple[str,...]

def score_case(key: CaseKey, prior: Stability, model: ModelCard | None) -> RiskOrder: ...
def diagnose(signal: FailureSignal, prior: Stability) -> Diagnosis: ...
def decide(bundle: RunBundle, policy_hash: str, unresolved: tuple[IssueLink, ...]) -> Decision: ...

@dataclass(frozen=True)
class HarnessSurface:
    name: str
    always_on_max: int
    immutable_paths: tuple[str, ...]
    mean_line_jaccard: float

@dataclass(frozen=True)
class RunIdentity:
    run_id: str
    harness_sha256: str
    inputs_sha256: str
    policy_hash: str

@dataclass(frozen=True)
class ScrubbedEnv:
    kept_keys: tuple[str, ...]
    removed_count: int
    sandbox_tmpdir: str

@dataclass(frozen=True)
class LeakVerdict:
    clean: bool
    hits: tuple[str, ...]
    mode: str

@dataclass(frozen=True)
class Cli81:
    version: str
    schema_ok: bool

@dataclass(frozen=True)
class Guide81:
    version: str
    examples: int

@dataclass(frozen=True)
class EvidencePack:
    task_id: str
    root_path: str
    deliverables_mode: str
    redacted: bool

@dataclass(frozen=True)
class BudgetLedger:
    mode: str
    k: int
    rollouts: int
    sessions: int
    cost_usd: float
    kv_cache_hit_pct: float

@dataclass(frozen=True)
class EvolutionRun:
    mode: str
    k: int
    finals: tuple[str, ...]
    fell_back: tuple[str, ...]
    diversity_jaccard: float

@dataclass(frozen=True)
class SelectionVerdict:
    chosen_label: str
    chosen_is_base: bool
    tier1_passed: bool
    mutation_score: float

@dataclass(frozen=True)
class Cli82:
    version: str
    schema_ok: bool

@dataclass(frozen=True)
class Guide82:
    version: str
    examples: int

@dataclass(frozen=True)
class PromptPack:
    domain: str
    prompt_pack_id: str
    measurement_terms_clean: bool

@dataclass(frozen=True)
class CausalLesson:
    task_id: str
    verdict: str
    cue: str
    lesson: str
    evidence: str

@dataclass(frozen=True)
class LibraryAdmission:
    entry_id: str
    admitted: bool
    reason: str
    collision_score: float

@dataclass(frozen=True)
class ReplayBound:
    prefix_size: int
    leaked_future: int
    deterministic: bool

@dataclass(frozen=True)
class Cli83:
    version: str
    schema_ok: bool

@dataclass(frozen=True)
class Guide83:
    version: str
    examples: int

@dataclass(frozen=True)
class SentinelHealth:
    step_count: int
    keep_base_rate: float
    fallback_rate: float
    noise_floor_pt: float

@dataclass(frozen=True)
class PromotionDraft:
    draft_id: str
    candidate_digest: str
    policy_hash: str
    receipt_hmac: str

@dataclass(frozen=True)
class GovernedShip:
    decision_id: str
    allowed: bool
    human_approved: bool
    reasons: tuple[str, ...]

@dataclass(frozen=True)
class FederationBundle:
    bundle_id: str
    lesson_count: int
    executables_rejected: int
    digest_sha256: str

@dataclass(frozen=True)
class HarnessPilotReport:
    tasks_evaluated: int
    lift_above_noise: float
    fake_pass_regressions: int
    verdict: str

@dataclass(frozen=True)
class Cli90:
    version: str
    schema_ok: bool

def validate_surface(surface: HarnessSurface, tree: dict[str, str]) -> dict[str, int]: ...
def propose_probe_compose(pack: EvidencePack, ledger: BudgetLedger, surface: HarnessSurface) -> EvolutionRun: ...
def admit_lesson(lesson: CausalLesson, surface: HarnessSurface, leak: LeakVerdict) -> LibraryAdmission: ...
def evaluate_promotion(draft: PromotionDraft, eligibility: ShipEligibility) -> GovernedShip: ...
```

### Guided QA advisory contracts (v8.1.0)

Proposed internal contracts. Normalize bounded input into primitives. Never concatenate user input into a shell command. Use structured IDs with localized labels and allowlisted catalog examples. Keep original goal text out of telemetry, transcripts generated by the tool, file storage and exception strings. Host users should submit a sanitized task description.

```python
@dataclass(frozen=True)
class Goal:
    task: str
    monthly_runs: int | None
    minutes: int | None

@dataclass(frozen=True)
class GuideRequest:
    goals: tuple[Goal, ...]
    role: str | None
    locale: Literal["en", "vi"]
    scope: str | None
    desired_result: str | None

@dataclass(frozen=True)
class RoleCard:
    job: str
    inputs: tuple[str, ...]
    outputs: tuple[str, ...]
    done: tuple[str, ...]
    forbidden: tuple[str, ...]
    needs_approval: tuple[str, ...]

@dataclass(frozen=True)
class Handoff:
    completed: tuple[str, ...]
    evidence_refs: tuple[str, ...]
    open_items: tuple[str, ...]
    first_check: str

@dataclass(frozen=True)
class GuidePreview:
    state: Literal["needs_input", "preview"]
    questions: tuple[str, ...]
    selected_index: int | None
    cards: tuple[RoleCard, ...]
    next_action: str

@dataclass(frozen=True)
class RunBrief:
    run_id: str
    verdict: Literal["passed", "failed", "blocked"]
    lines: tuple[str, ...]
    next_action: str

@dataclass(frozen=True)
class WeeklyBrief:
    windows_utc: tuple[str, ...]
    support: tuple[int, int]
    incomplete: bool
    proposals: tuple[str, ...]

def preview(request: GuideRequest) -> GuidePreview: ...
def summarize_run(root: Path, run_id: str, locale: str) -> RunBrief: ...
def compare_weeks(root: Path, env: str, now_ns: int) -> WeeklyBrief: ...
```

Route: qa_platform.main -> qa_routes.dispatch -> guide handler -> pure preview or local evidence -> tagged guide_v1 envelope -> qa_routes.render_qa_output or JSON. Pass the existing review function into the adapter via a bound callback to prevent circular imports. Internal functions above show the bound interface. Each state returns one next_action and a source label. Separate capability from authorization. Default to advice, report observed evidence only, and never infer privilege from task text.

CLI: at most one mode among repeatable --goal, --run-id and --weekly. No mode gives the starter questions. Optional --role, --scope, --desired-result and paired --monthly-runs / --minutes repeat in goal order, valid only for intake. --env required only for weekly. --locale vi|en and --json work in all modes. Use localized resources consistent with project conventions. JSON never prompts. A valid preview, missing intake detail or descriptive weekly result returns 0. A selected report mirrors qa review 0/1/2. Invalid syntax or evidence returns 2 with a safe error. No default selection of the newest run for an explicit invalid ID.

### v9.1.0 network contracts and data flow

Proposed commands. The trusted settings bind each audience to one provider and repository ID. Do not accept a host, URL, token or destination from a card, untrusted workspace or CLI override.

```text
synapse-hub qa network status --json
synapse-hub qa network preview --lesson LOCAL_ID --audience community --json
synapse-hub qa network subscribe --audience community --domain web_pom
synapse-hub qa network submit --preview PREVIEW_ID
synapse-hub qa network pull --domain web_pom --json
synapse-hub qa network verify --item ITEM_ID
synapse-hub qa network withdraw --receipt RECEIPT_ID
synapse-hub qa network disable
```

Status and preview are offline. Subscribe records a local receive-only preference. Submit first checks independent policy and permission to contact GitHub, then checks the authenticated account, repository identity, head/base and visibility. Rebuild the preview if any field changes. A separate interactive approval is required before creating even a fork, ref, commit or PR. No noninteractive approval or environment-based yes. Pull never submits. Verify runs only explicitly authorized local fixtures. Disable immediately blocks this provider's future network calls, cancels pending sends and invalidates remote references without sending a final ping. In Private mode withdrawal gives offline instructions only. Return 0 for completed operations, 1 for a rejected check, 2 for malformed, unavailable or unauthorized operations. Pending PR, withdrawal requested and quarantined are never proof of acceptance.

```python
@dataclass(frozen=True)
class LessonCard:
    schema: int
    domain: str
    trigger: str
    check: str
    expected: str
    support_band: Literal["single", "multiple"]

@dataclass(frozen=True)
class ContributionGrant:
    digest: str
    audience: Literal["organization", "community"]
    endpoint_id: str
    project_ref: str
    subject_ref: str
    policy_epoch: int
    expires_utc: str

@dataclass(frozen=True)
class FeedCursor:
    audience: str
    repository_id: str
    domain: str
    sequence: int
    checkpoint_digest: str

def project_lesson(lesson_ref: str, policy: SharingPolicy) -> LessonCard: ...
def authorize_card(card: LessonCard, grant: ContributionGrant, now_utc: str) -> bool: ...
def admit_locally(card: LessonCard, proof_ref: str, cursor: FeedCursor) -> LocalLessonStatus: ...

class KnowledgeProvider(Protocol):
    def preview(self, lesson_ref: str, audience: str) -> LessonCard: ...
    def submit(self, card: LessonCard, grant: ContributionGrant) -> DeliveryStatus: ...
    def pull(self, cursor: FeedCursor) -> VerifiedManifest: ...
    def withdraw(self, receipt_id: str, grant: ContributionGrant) -> WithdrawalReceipt: ...
```

**Binding.** Use an explicit provider registry with LocalProvider and GitHubProvider. Local reads delegate to M69/M76 with transport operations denied. Resolve the registry from trusted user or managed policy, deny unknown entries, and never load plug-ins from downloaded content. Bind grant digest to exact bytes, account, destination identity, visibility, planned writes, audience, policy revision and short expiry. Local project references and consent receipts never leave the device. Remote references are repo ID, PR number, head SHA, card digest and release tag. Use GitHub CLI authentication or scoped GitHub API credentials via the host credential manager. No shared developer token or secrets in command arguments. Public reads need no write credentials.

**Submission and review.** One schema-checked card per PR. Allow only one new regular file at its canonical digest path. Reject edits, hidden files, links, executables, URLs, hooks, free-form prose, workflows, duplicates, oversize blobs, unknown enums, malformed JSON and unapproved domains. Rebuild the payload locally from approved fields. Use GitHub API blobs or a clean isolated tree with no inherited Git history, remotes, hooks, project files or project configuration. Use a deterministic contribution key scoped to destination, account and card. Reconcile a lost response against the expected branch, open and closed PRs and merged digest. A committed card in a public fork may remain public even if its PR fails. Never silently retry a write of uncertain outcome.

**Workflow split.** Read-only PR feedback is advisory. Require independent maintainer review, a successful trusted check on the exact head and a fresh branch before merging. Validate via a trusted default-branch workflow or equivalent protected check, reading API diff and card bytes as data. Neither run the PR head nor trust workflow code, cache or artifacts supplied by it. No secret-bearing fork jobs or privileged checkout of contributors. Protect templates, policy files, revocation registry, workflow files and CODEOWNERS separately. Revalidate the accepted tree in an approved release job with SHA-pinned actions, serialized publication, narrowly scoped credentials and protected signing. A missing required control puts the destination on HOLD.

**Delivery and trust.** Build deterministic domain packs and publish independent version tags such as `knowledge-YYYYMMDD.N`. Each complete release contains `manifest.json`, `manifest.sig`, `revoked.json` and domain JSON assets. Sign canonical manifest bytes using M82. Include stable repository ID, audience, tag, approved source SHA, integer sequence, schema, key ID, expiry, per-asset size and SHA-256, and the revocation digest. Resolve the latest complete non-draft release once, pin its ID and exact assets, authenticate before parsing packs, and atomically install only verified selected domains into quarantine. Never mix assets from multiple tags. Exact repeats are idempotent. Reject old sequences, same sequence with changed content or stale signatures. Use full snapshots with cumulative revocations to allow clients to skip versions safely. New trust roots require authenticated out-of-band enrollment.

**Resource and privacy limits.** Proposed pilot defaults are 4 KiB per card, 1 MiB per selected pack, 10-minute grants, 10-second request timeout and at most two bounded attempts. Use conditional metadata reads and respect rate-limit and retry headers. API downloads may stream or redirect. Follow only bounded HTTPS redirects to reviewed GitHub asset hosts and never forward credentials cross-origin or log signed URLs. Stop on missing, private-to-public or transferred destinations. Fail closed on private access loss. No automatic polling. On explicit pull, verify the newest revocations before admission. Enforce a 24-hour local verification lease and manifest expiry independently. A stale client cannot use an expired imported hint.

**Recall.** Close an unmerged PR where authorized. For an accepted lesson, request a maintainer-reviewed revocation by digest. Track requested, merged, released and locally enforced separately. Remove the card from the active index, publish a higher signed sequence with the digest in the cumulative denylist, invalidate imported references on the next successful pull or lease expiry, and suppress re-export. Revocation cannot erase forks, clones, notifications, caches, old downloads or Git history. Never upload material requiring guaranteed erasure. Use a private incident channel for suspected leaks, not an issue containing the data.

## 3. Atomic Milestones (Execution DAG)

Each node consumes its predecessor as an execution checkpoint and the domain inputs named in its manifest. Run in order. Stop at each release boundary for the exit criteria above. The commands validate the implementation after the corresponding node is written. Recheck file existence before each step. Targets now present are marked for modification even where the original plan introduced them. First make the intended test fail for the right behavior, then implement, rerun the focused suite and verify the unaffected paths. Keep each node in a clean, isolated, recoverable checkpoint. No activation on a partial release.

For each implementation node persist pass, negative, empty or boundary, and integration evidence. Apply the Hub solo regression, mutation, audit and impact gates for critical changes. Before executing a rollback hook, confirm the diff is exclusive to the current node and save its digest. The path-limited stash captures both tracked and newly created node files. If a path overlaps unrelated work, stop and preserve both versions. Restore an earlier deployed version through an approved revert. A code rollback never reverses a remote write.


### Milestone 1: v7.1.0 — Define case identity and privacy
- **Node ID:** `M1` | **depends_on:** `[]`
- **Compute Tier:** `[Model: Reasoning | Thinking: High]`
- **Files Modified (Max 3):** `docs/adr/ADR-0084-case-evidence-and-release-decisions.md`, `tools/orchestration/qa_case.py`, `tests/orchestration/test_qa_estcase.py`
- **Write Set:** `['docs/adr/ADR-0084-case-evidence-and-release-decisions.md','tools/orchestration/qa_case.py','tests/orchestration/test_qa_estcase.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[]`
  - **produces:** `[{"contract":"CaseKey","fields":{"project":"str","case_id":"str","env":"str","revision":"str"}}]`
  - **invariants:** `["immutable_run_verdict","project_scope","replay_safe"]`
- **Goal:** Record the ADR and fixtures for pytest node IDs and Playwright project, suite, file, title and repeat index. Canonicalize paths relative to a stable project ID. Derive an opaque parameter token before truncation with a project secret or a public explicit parameter ID. Reject indistinguishable duplicates. Never store raw parameter literals. Different revisions share an identity, different environments stay separate. Test renames only via reviewed aliases.
- **Circuit Breaker:** Max Fix Attempts: 2 | Stop on scope drift, missing evidence or authority.
- **Rollback Hook:** `git stash push --include-untracked -m qa-roadmap-M1 -- docs/adr/ADR-0084-case-evidence-and-release-decisions.md tools/orchestration/qa_case.py tests/orchestration/test_qa_estcase.py`
- **Pass Gate:** `python -m pytest -q tests/orchestration/test_qa_estcase.py`

### Milestone 2: v7.1.0 — Extract attempts at the evidence boundary
- **Node ID:** `M2` | **depends_on:** `[M1]`
- **Compute Tier:** `[Model: Reasoning | Thinking: High]`
- **Files Modified (Max 3):** `tools/orchestration/qa_evidence.py`, `tools/orchestration/qa_execution.py`, `tests/orchestration/test_qa_evidence.py`
- **Write Set:** `['tools/orchestration/qa_evidence.py','tools/orchestration/qa_execution.py','tests/orchestration/test_qa_evidence.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract":"CaseKey"}]`
  - **produces:** `[{"contract":"CaseAttempt","fields":{"case_id":"str","attempt":"int","outcome":"str","duration_ms":"int | None"}}]`
  - **invariants:** `["immutable_run_verdict","project_scope","replay_safe"]`
- **Goal:** Read class, case token, ordinal, finite JUnit seconds and sanitized error kind before discarding XML. Preserve missing timing as unknown. Exercise zero, NaN, oversized input, duplicate names, parameter redaction, nested suites and inconsistent counts on real pytest and Playwright fixtures. Preserve legacy summarize output for callers and keep the existing evidence size cap.
- **Circuit Breaker:** Max Fix Attempts: 2 | Stop on scope drift, missing evidence or authority.
- **Rollback Hook:** `git stash push --include-untracked -m qa-roadmap-M2 -- tools/orchestration/qa_evidence.py tools/orchestration/qa_execution.py tests/orchestration/test_qa_evidence.py`
- **Pass Gate:** `python -m pytest -q tests/orchestration/test_qa_evidence.py`

### Milestone 3: v7.1.0 — Persist evidence and rebuild history
- **Node ID:** `M3` | **depends_on:** `[M2, M1]`
- **Compute Tier:** `[Model: Reasoning | Thinking: High]`
- **Files Modified (Max 3):** `tools/orchestration/qa_history.py`, `tools/orchestration/qa_platform.py`, `tests/orchestration/test_qa_history.py`
- **Write Set:** `['tools/orchestration/qa_history.py','tools/orchestration/qa_platform.py','tests/orchestration/test_qa_history.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract":"CaseAttempt"},{"contract":"CaseKey"}]`
  - **produces:** `[{"contract":"HistoryBatch","fields":{"run_id":"str","schema":"int","digest":"str","complete":"bool"}}]`
  - **invariants:** `["immutable_run_verdict","project_scope","replay_safe"]`
- **Goal:** Read schema 1 as file-only evidence. Commit immutable schema 2 atomically and derive a project SQLite index from verified reports. Recover a crash between report and index by replay. Deduplicate run, case, environment, attempt. Reject conflicting payloads. Preserve failure before retry, old feedback and SHA checks. Keep local and trusted CI producers separate.
- **Circuit Breaker:** Max Fix Attempts: 2 | Stop on scope drift, missing evidence or authority.
- **Rollback Hook:** `git stash push --include-untracked -m qa-roadmap-M3 -- tools/orchestration/qa_history.py tools/orchestration/qa_platform.py tests/orchestration/test_qa_history.py`
- **Pass Gate:** `python -m pytest -q tests/orchestration/test_qa_history.py`

### Milestone 4: v7.1.0 — Detect intermittent outcomes
- **Node ID:** `M4` | **depends_on:** `[M3]`
- **Compute Tier:** `[Model: Reasoning | Thinking: High]`
- **Files Modified (Max 3):** `tools/orchestration/qa_stability.py`, `tools/orchestration/qa_history.py`, `tests/orchestration/test_qa_stability.py`
- **Write Set:** `['tools/orchestration/qa_stability.py','tools/orchestration/qa_history.py','tests/orchestration/test_qa_stability.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract":"HistoryBatch"}]`
  - **produces:** `[{"contract":"Stability","fields":{"case_id":"str","support":"int","flips":"int","state":"str"}}]`
  - **invariants:** `["immutable_run_verdict","project_scope","replay_safe"]`
- **Goal:** Use completed, comparable first attempts plus separate retry evidence. Compute n, failures, transitions, rate interval, p50 and p95 per case. Verify sparse and all-fail histories, deterministic regression, environment changes, retries, duplicate imports and reordered clocks. No automatic quarantine or suppression.
- **Circuit Breaker:** Max Fix Attempts: 2 | Stop on scope drift, missing evidence or authority.
- **Rollback Hook:** `git stash push --include-untracked -m qa-roadmap-M4 -- tools/orchestration/qa_stability.py tools/orchestration/qa_history.py tests/orchestration/test_qa_stability.py`
- **Pass Gate:** `python -m pytest -q tests/orchestration/test_qa_stability.py`

### Milestone 5: v7.1.0 — Expose case history and baseline risk
- **Node ID:** `M5` | **depends_on:** `[M4, M1, M3]`
- **Compute Tier:** `[Model: Reasoning | Thinking: High]`
- **Files Modified (Max 3):** `tools/orchestration/qa_platform.py`, `tools/orchestration/qa_routes.py`, `tests/orchestration/test_qa_platform.py`
- **Write Set:** `['tools/orchestration/qa_platform.py','tools/orchestration/qa_routes.py','tests/orchestration/test_qa_platform.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract":"Stability"},{"contract":"CaseKey"},{"contract":"HistoryBatch"}]`
  - **produces:** `[{"contract":"BaselineRisk","fields":{"case_id":"str","priority":"float","reasons":"tuple[str, ...]"}}]`
  - **invariants:** `["immutable_run_verdict","project_scope","replay_safe"]`
- **Goal:** Add qa history and case-level review, feedback and qa plan detail. Keep existing file commands and read-only MCP compatible. Rank observed cases with the rules baseline and aggregate by maximum to files. Include unknown cases and new files. Require actual native IDs for case labels. Prove every selected file still runs with changed, empty and mixed histories.
- **Circuit Breaker:** Max Fix Attempts: 2 | Stop on scope drift, missing evidence or authority.
- **Rollback Hook:** `git stash push --include-untracked -m qa-roadmap-M5 -- tools/orchestration/qa_platform.py tools/orchestration/qa_routes.py tests/orchestration/test_qa_platform.py`
- **Pass Gate:** `python -m pytest -q tests/orchestration/test_qa_platform.py`

### Node M5A: v7.1.0 — Unified Workflow Integration
- **Node ID:** `M5A` | **depends_on:** `[M5, M1, M2, M3]`
- **Compute Tier:** `[Model: Reasoning | Thinking: High]`
- **Files Modified (Max 3):** `tools/orchestration/qa_workflow_bridge.py`, `tests/orchestration/test_qa_workflow_bridge.py`
- **Write Set:** `['tools/orchestration/qa_workflow_bridge.py', 'tests/orchestration/test_qa_workflow_bridge.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract":"BaselineRisk"},{"contract":"CaseKey"},{"contract":"CaseAttempt"},{"contract":"HistoryBatch"}]`
  - **produces:** `[{"contract":"WorkflowEvidence","fields":{"run_id":"str","case_id":"str","attempt":"int","binding_digest":"str","producer":"str","trust":"str","complete":"bool"}}]`
  - **invariants:** `["project_scope","preserve_verdict","no_implicit_execution","replay_safe"]`
- **Goal:** Define one project-scoped adapter over the versioned QA history. Normalize existing runner evidence once, expose exact-scope read and link operations, and enforce distinct read, ingest, annotate and execute rights. Persist producer, phase, run, attempt, source, environment, selection and policy bindings. Use the same uniqueness rules as M3. Return a reason for every rejected reuse request.
- **Acceptance:** Import a run from two entry points and count it once. Reject conflicting bytes, incomplete reports, missing scope, foreign project and stale bindings. Count zero runner invocations for reads and duplicate delivery.
- **Circuit Breaker:** Max Fix Attempts: 2 | Stop on scope drift, missing evidence or authority.
- **Rollback Hook:** `git stash push --include-untracked -m qa-roadmap-M5A -- tools/orchestration/qa_workflow_bridge.py tests/orchestration/test_qa_workflow_bridge.py`
- **Pass Gate:** `python -m pytest -q tests/orchestration/test_qa_workflow_bridge.py`

### Node M5B: v7.1.0 — Link /manual cases to automation
- **Node ID:** `M5B` | **depends_on:** `[M5A, M1]`
- **Compute Tier:** `[Model: Reasoning | Thinking: High]`
- **Files Modified (Max 3):** `tools/orchestration/workflow_cli.py`, `tests/orchestration/test_qa_workflow_manual.py`
- **Write Set:** `['tools/orchestration/workflow_cli.py', 'tests/orchestration/test_qa_workflow_manual.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract":"WorkflowEvidence"},{"contract":"CaseKey"}]`
  - **produces:** `[{"contract":"TraceLink","fields":{"project":"str","manual_case_id":"str","case_id":"str","requirement_id":"str","revision":"str"}}]`
  - **invariants:** `["project_scope","preserve_verdict","no_implicit_execution","replay_safe"]`
- **Goal:** Connect run_manual_workflow to the shared adapter through an explicit reviewed mapping from requirement and stable manual ID to automation CaseKey. Support several cases per requirement and multiple parameter variants. Display unmapped and ambiguous links separately. Persist only approved links and opaque IDs. Keep manual execution and sign-off independent from automation.
- **Acceptance:** Link one manual case to two parameter variants and reverse the lookup. Reject cross-project IDs. Flag missing or ambiguous IDs without guesswork. Reimport the mapping without duplicates and prove that automation success leaves manual status unchanged.
- **Circuit Breaker:** Max Fix Attempts: 2 | Stop on scope drift, missing evidence or authority.
- **Rollback Hook:** `git stash push --include-untracked -m qa-roadmap-M5B -- tools/orchestration/workflow_cli.py tests/orchestration/test_qa_workflow_manual.py`
- **Pass Gate:** `python -m pytest -q tests/orchestration/test_qa_workflow_manual.py tests/orchestration/test_workflow_cli_commands.py`

### Node M5C: v7.1.0 — Record /solo evidence without a second run
- **Node ID:** `M5C` | **depends_on:** `[M5B, M5A, M3]`
- **Compute Tier:** `[Model: Reasoning | Thinking: High]`
- **Files Modified (Max 3):** `tools/orchestration/solo_phase_certifier.py`, `tests/orchestration/test_qa_workflow_solo.py`
- **Write Set:** `['tools/orchestration/solo_phase_certifier.py', 'tests/orchestration/test_qa_workflow_solo.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract":"TraceLink"},{"contract":"WorkflowEvidence"},{"contract":"HistoryBatch"}]`
  - **produces:** `[{"contract":"SoloObservation","fields":{"run_id":"str","milestone":"str","phase":"str","receipt_digest":"str","imported":"bool"}}]`
  - **invariants:** `["project_scope","preserve_verdict","no_implicit_execution","replay_safe"]`
- **Goal:** Ingest eligible original-suite results produced during /solo certification automatically through the bridge. Carry the milestone and receipt reference. Separate expected Red failures, mutation runs, deliberate controls and diagnostic retries from normal product statistics. A missing structured artifact records an evidence gap. Keep every existing signed proof and verification stage mandatory.
- **Acceptance:** Instrument a real pytest and a Playwright fixture. One invocation per required trial, one history entry per eligible attempt and no invocation by the adapter. Replaying a receipt does not duplicate data. Missing or corrupt evidence never becomes a pass or a substitute for a required run.
- **Circuit Breaker:** Max Fix Attempts: 2 | Stop on scope drift, missing evidence or authority.
- **Rollback Hook:** `git stash push --include-untracked -m qa-roadmap-M5C -- tools/orchestration/solo_phase_certifier.py tests/orchestration/test_qa_workflow_solo.py`
- **Pass Gate:** `python -m pytest -q tests/orchestration/test_qa_workflow_solo.py tests/orchestration/test_solo_runner.py`

### Milestone 6: v7.1.0 — Protect legacy clients
- **Node ID:** `M6` | **depends_on:** `[M5C, M5]`
- **Compute Tier:** `[Model: Reasoning | Thinking: High]`
- **Files Modified (Max 3):** `tests/orchestration/test_qa_interfaces.py`, `tests/core/test_cli_dx_namespaces.py`, `tests/orchestration/test_qa_platform.py`
- **Write Set:** `['tests/orchestration/test_qa_interfaces.py','tests/core/test_cli_dx_namespaces.py','tests/orchestration/test_qa_platform.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract":"SoloObservation"},{"contract":"BaselineRisk"}]`
  - **produces:** `[{"contract":"Compatibility","fields":{"reports":"int","read_only":"bool","legacy_ok":"bool"}}]`
  - **invariants:** `["immutable_run_verdict","project_scope","replay_safe"]`
- **Goal:** Exercise source CLI and MCP round-trips for old and current schemas. Require exactly the old default behavior for existing commands, no writes on reads, no alternate root or command execution via MCP. Reject fabricated case IDs and forbidden paths.
- **Circuit Breaker:** Max Fix Attempts: 2 | Stop on scope drift, missing evidence or authority.
- **Rollback Hook:** `git stash push --include-untracked -m qa-roadmap-M6 -- tests/orchestration/test_qa_interfaces.py tests/core/test_cli_dx_namespaces.py tests/orchestration/test_qa_platform.py`
- **Pass Gate:** `python -m pytest -q tests/orchestration/test_qa_interfaces.py tests/core/test_cli_dx_namespaces.py tests/orchestration/test_qa_platform.py tests/orchestration/test_qa_interfaces.py`

### Milestone 7: v7.1.0 — Publish the Test Intelligence CLI contract
- **Node ID:** `M7` | **depends_on:** `[M6]`
- **Compute Tier:** `[Model: Reasoning | Thinking: High]`
- **Files Modified (Max 3):** `tools/core/cli_specs.json`, `tools/tools_schema.json`, `tests/core/test_cli_dx_namespaces.py`
- **Write Set:** `['tools/core/cli_specs.json','tools/tools_schema.json','tests/core/test_cli_dx_namespaces.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract":"Compatibility"}]`
  - **produces:** `[{"contract":"Cli71","fields":{"version":"str","schema_ok":"bool"}}]`
  - **invariants:** `["immutable_run_verdict","project_scope","replay_safe"]`
- **Goal:** Refresh the qa registry, generate the CLI schema and test help, JSON, invalid arguments and the shipped Test Intelligence commands through the Node entry point. Retain the existing core namespace and stable defaults. Check exact flag parity, package inclusion and compatibility with all older examples.
- **Circuit Breaker:** Max Fix Attempts: 2 | Stop on scope drift, missing evidence or authority.
- **Rollback Hook:** `git stash push --include-untracked -m qa-roadmap-M7 -- tools/core/cli_specs.json tools/tools_schema.json tests/core/test_cli_dx_namespaces.py`
- **Pass Gate:** `python -m pytest -q tests/core/test_cli_dx_namespaces.py tests/orchestration/test_qa_interfaces.py`

### Milestone 8: v7.1.0 — Document and verify Test Intelligence
- **Node ID:** `M8` | **depends_on:** `[M7]`
- **Compute Tier:** `[Model: Reasoning | Thinking: High]`
- **Files Modified (Max 3):** `docs/guides/QA_WORKFLOW.en.md`, `docs/guides/QA_WORKFLOW.vi.md`, `tests/report/test_docs_site_generator.py`
- **Write Set:** `['docs/guides/QA_WORKFLOW.en.md','docs/guides/QA_WORKFLOW.vi.md','tests/report/test_docs_site_generator.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract":"Cli71"}]`
  - **produces:** `[{"contract":"Guide71","fields":{"version":"str","examples":"int"}}]`
  - **invariants:** `["immutable_run_verdict","project_scope","replay_safe"]`
- **Goal:** Update both workflow guides for Test Intelligence with the entry point, preconditions, a working example, one denied case, evidence interpretation and recovery. Verify examples against the current CLI and include their links in the generated documentation test. Record the release acceptance evidence before starting the next increment.
- **Circuit Breaker:** Max Fix Attempts: 2 | Stop on scope drift, missing evidence or authority.
- **Rollback Hook:** `git stash push --include-untracked -m qa-roadmap-M8 -- docs/guides/QA_WORKFLOW.en.md docs/guides/QA_WORKFLOW.vi.md tests/report/test_docs_site_generator.py`
- **Pass Gate:** `python -m pytest -q tests/report/test_docs_site_generator.py tests/core/test_cli_dx_namespaces.py`

### Milestone 9: v7.2.0 — Create chronological training sets
- **Node ID:** `M9` | **depends_on:** `[M8, M3, M4, M5]`
- **Compute Tier:** `[Model: Reasoning | Thinking: High]`
- **Files Modified (Max 3):** `tools/orchestration/qa_dataset.py`, `tests/orchestration/test_qa_dataset.py`
- **Write Set:** `['tools/orchestration/qa_dataset.py','tests/orchestration/test_qa_dataset.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract":"Guide71"},{"contract":"HistoryBatch"},{"contract":"Stability"},{"contract":"BaselineRisk"}]`
  - **produces:** `[{"contract":"TrainingWindow","fields":{"cutoff":"str","samples":"int","positives":"int","digest":"str"}}]`
  - **invariants:** `["immutable_run_verdict","project_scope","replay_safe"]`
- **Goal:** Snapshot features available before execution and adjudicated labels available before the training cutoff. Keep all attempts of a build together. Isolate projects and validation periods. Test delayed corrections, future labels, leakage, missing values and deterministic replay. Reject untrusted feedback and distinguish absence of a label from a verified negative.
- **Circuit Breaker:** Max Fix Attempts: 2 | Stop on scope drift, missing evidence or authority.
- **Rollback Hook:** `git stash push --include-untracked -m qa-roadmap-M9 -- tools/orchestration/qa_dataset.py tests/orchestration/test_qa_dataset.py`
- **Pass Gate:** `python -m pytest -q tests/orchestration/test_qa_dataset.py`

### Milestone 10: v7.2.0 — Train and evaluate new weights
- **Node ID:** `M10` | **depends_on:** `[M9]`
- **Compute Tier:** `[Model: Reasoning | Thinking: High]`
- **Files Modified (Max 3):** `tools/orchestration/qa_rank.py`, `tests/orchestration/test_qa_rank.py`
- **Write Set:** `['tools/orchestration/qa_rank.py','tests/orchestration/test_qa_rank.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract":"TrainingWindow"}]`
  - **produces:** `[{"contract":"ModelCard","fields":{"model_id":"str","lift":"float","brier":"float","eligible":"bool"}}]`
  - **invariants:** `["immutable_run_verdict","project_scope","replay_safe"]`
- **Goal:** Implement regularized logistic regression with versioned numeric features and deterministic fitting. Compare with rules on forward windows. Log coefficients, sample counts, calibration, top-budget recall and rollback version. Test cold start, class imbalance, corrupt weights, drift and a dataset where rules win. Persist data-only artifacts.
- **Circuit Breaker:** Max Fix Attempts: 2 | Stop on scope drift, missing evidence or authority.
- **Rollback Hook:** `git stash push --include-untracked -m qa-roadmap-M10 -- tools/orchestration/qa_rank.py tests/orchestration/test_qa_rank.py`
- **Pass Gate:** `python -m pytest -q tests/orchestration/test_qa_rank.py`

### Milestone 11: v7.2.0 — Run predictive ordering alongside rules
- **Node ID:** `M11` | **depends_on:** `[M10, M4, M5]`
- **Compute Tier:** `[Model: Reasoning | Thinking: High]`
- **Files Modified (Max 3):** `tools/orchestration/qa_platform.py`, `tools/orchestration/qa_routes.py`, `tests/orchestration/test_qa_rank.py`
- **Write Set:** `['tools/orchestration/qa_platform.py','tools/orchestration/qa_routes.py','tests/orchestration/test_qa_rank.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract":"ModelCard"},{"contract":"Stability"},{"contract":"BaselineRisk"}]`
  - **produces:** `[{"contract":"RiskOrder","fields":{"case_id":"str","probability":"float | None","model_id":"str","reason":"str"}}]`
  - **invariants:** `["immutable_run_verdict","project_scope","replay_safe"]`
- **Goal:** Wire qa learn and qa plan risk explanations. Refit on a bounded schedule after new confirmed outcomes, shadow before promotion, automatically fall back on invalid or drifting versions. Show per-case contribution, file roll-up and the prior rules order. Compare before and after sets and deterministic ties. Never change a verdict from a score.
- **Circuit Breaker:** Max Fix Attempts: 2 | Stop on scope drift, missing evidence or authority.
- **Rollback Hook:** `git stash push --include-untracked -m qa-roadmap-M11 -- tools/orchestration/qa_platform.py tools/orchestration/qa_routes.py tests/orchestration/test_qa_rank.py`
- **Pass Gate:** `python -m pytest -q tests/orchestration/test_qa_rank.py`

### Node M11A: v7.2.0 — Inform /super-plan with case history
- **Node ID:** `M11A` | **depends_on:** `[M11, M5A, M5C]`
- **Compute Tier:** `[Model: Reasoning | Thinking: High]`
- **Files Modified (Max 3):** `tools/design/super_plan_routing.py`, `tools/design/super_plan_engine.py`, `tests/orchestration/test_qa_workflow_risk.py`
- **Write Set:** `['tools/design/super_plan_routing.py', 'tools/design/super_plan_engine.py', 'tests/orchestration/test_qa_workflow_risk.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract":"RiskOrder"},{"contract":"WorkflowEvidence"},{"contract":"SoloObservation"}]`
  - **produces:** `[{"contract":"PlanningRisk","fields":{"snapshot_id":"str","model_id":"str","source":"str","reasons":"tuple[str,...]"}}]`
  - **invariants:** `["project_scope","preserve_verdict","no_implicit_execution","replay_safe"]`
- **Goal:** Consult scoped read-only case history and M11 risk order for affected paths in the planning router and expose evidence age, support, rationale and version in planning output. Use the approved model only in active mode. Elevate test priority or add verification scenarios. Preserve the architecture risk floor and every mandatory test.
- **Acceptance:** Compare routing for an identical diff with known failures, a fresh project, a stale model and an inaccessible history. Verify predictable baseline fallback, identical mandatory scope, zero test executions and no history writes.
- **Circuit Breaker:** Max Fix Attempts: 2 | Stop on scope drift, missing evidence or authority.
- **Rollback Hook:** `git stash push --include-untracked -m qa-roadmap-M11A -- tools/design/super_plan_routing.py tools/design/super_plan_engine.py tests/orchestration/test_qa_workflow_risk.py`
- **Pass Gate:** `python -m pytest -q tests/orchestration/test_qa_workflow_risk.py tests/design/test_super_plan_reasoning_upgrades.py`

### Milestone 12: v7.2.0 — Publish the Adaptive Learning CLI contract
- **Node ID:** `M12` | **depends_on:** `[M11A, M11]`
- **Compute Tier:** `[Model: Reasoning | Thinking: High]`
- **Files Modified (Max 3):** `tools/core/cli_specs.json`, `tools/tools_schema.json`, `tests/core/test_cli_dx_namespaces.py`
- **Write Set:** `['tools/core/cli_specs.json','tools/tools_schema.json','tests/core/test_cli_dx_namespaces.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract":"PlanningRisk"},{"contract":"RiskOrder"}]`
  - **produces:** `[{"contract":"Cli72","fields":{"version":"str","schema_ok":"bool"}}]`
  - **invariants:** `["immutable_run_verdict","project_scope","replay_safe"]`
- **Goal:** Refresh the qa registry, generate the CLI schema and test help, JSON, invalid arguments and the shipped Adaptive Learning commands through the Node entry point. Retain the existing core namespace and stable defaults. Check exact flag parity, package inclusion and compatibility with all older examples.
- **Circuit Breaker:** Max Fix Attempts: 2 | Stop on scope drift, missing evidence or authority.
- **Rollback Hook:** `git stash push --include-untracked -m qa-roadmap-M12 -- tools/core/cli_specs.json tools/tools_schema.json tests/core/test_cli_dx_namespaces.py`
- **Pass Gate:** `python -m pytest -q tests/core/test_cli_dx_namespaces.py tests/orchestration/test_qa_interfaces.py`

### Milestone 13: v7.2.0 — Document and verify Adaptive Learning
- **Node ID:** `M13` | **depends_on:** `[M12]`
- **Compute Tier:** `[Model: Reasoning | Thinking: High]`
- **Files Modified (Max 3):** `docs/guides/QA_WORKFLOW.en.md`, `docs/guides/QA_WORKFLOW.vi.md`, `tests/report/test_docs_site_generator.py`
- **Write Set:** `['docs/guides/QA_WORKFLOW.en.md','docs/guides/QA_WORKFLOW.vi.md','tests/report/test_docs_site_generator.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract":"Cli72"}]`
  - **produces:** `[{"contract":"Guide72","fields":{"version":"str","examples":"int"}}]`
  - **invariants:** `["immutable_run_verdict","project_scope","replay_safe"]`
- **Goal:** Update both workflow guides for Adaptive Learning with the entry point, preconditions, a working example, one denied case, evidence interpretation and recovery. Verify examples against the current CLI and include their links in the generated documentation test. Record the release acceptance evidence before starting the next increment.
- **Circuit Breaker:** Max Fix Attempts: 2 | Stop on scope drift, missing evidence or authority.
- **Rollback Hook:** `git stash push --include-untracked -m qa-roadmap-M13 -- docs/guides/QA_WORKFLOW.en.md docs/guides/QA_WORKFLOW.vi.md tests/report/test_docs_site_generator.py`
- **Pass Gate:** `python -m pytest -q tests/report/test_docs_site_generator.py tests/core/test_cli_dx_namespaces.py`

### Milestone 14: v7.3.0 — Collect safe diagnostic signals
- **Node ID:** `M14` | **depends_on:** `[M13, M1, M2]`
- **Compute Tier:** `[Model: Reasoning | Thinking: High]`
- **Files Modified (Max 3):** `tools/orchestration/qa_evidence.py`, `tools/orchestration/qa_execution.py`, `tests/orchestration/test_qa_signal.py`
- **Write Set:** `['tools/orchestration/qa_evidence.py','tools/orchestration/qa_execution.py','tests/orchestration/test_qa_signal.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract":"Guide72"},{"contract":"CaseKey"},{"contract":"CaseAttempt"}]`
  - **produces:** `[{"contract":"FailureSignal","fields":{"case_id":"str","family":"str","frame_hash":"str","env":"str"}}]`
  - **invariants:** `["immutable_run_verdict","project_scope","replay_safe"]`
- **Goal:** Capture allowlisted exception family, relative code frame token, locator fingerprint, environment health and optional request or assertion signature in memory. Normalize volatile IDs. Test redaction using canaries in names, messages, HTML, URLs and headers. Missing optional data must degrade to unknown.
- **Circuit Breaker:** Max Fix Attempts: 2 | Stop on scope drift, missing evidence or authority.
- **Rollback Hook:** `git stash push --include-untracked -m qa-roadmap-M14 -- tools/orchestration/qa_evidence.py tools/orchestration/qa_execution.py tests/orchestration/test_qa_signal.py`
- **Pass Gate:** `python -m pytest -q tests/orchestration/test_qa_signal.py`

### Milestone 15: v7.3.0 — Cluster and classify causes
- **Node ID:** `M15` | **depends_on:** `[M14, M4]`
- **Compute Tier:** `[Model: Reasoning | Thinking: High]`
- **Files Modified (Max 3):** `tools/orchestration/qa_diagnosis.py`, `tests/orchestration/test_qa_diagnosis.py`
- **Write Set:** `['tools/orchestration/qa_diagnosis.py','tests/orchestration/test_qa_diagnosis.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract":"FailureSignal"},{"contract":"Stability"}]`
  - **produces:** `[{"contract":"Diagnosis","fields":{"cluster_id":"str","category":"str","confidence":"float","reason":"str"}}]`
  - **invariants:** `["immutable_run_verdict","project_scope","replay_safe"]`
- **Goal:** Group related failures by normalized stack, failing step, component and build. Separate product, automation, environment, test data and unknown. Attach evidence and alternate causes, keep flakiness orthogonal. Test two unrelated bugs with one message, correlated outages, ambiguous cases, cluster split and merge. Validate against independent adjudications.
- **Circuit Breaker:** Max Fix Attempts: 2 | Stop on scope drift, missing evidence or authority.
- **Rollback Hook:** `git stash push --include-untracked -m qa-roadmap-M15 -- tools/orchestration/qa_diagnosis.py tests/orchestration/test_qa_diagnosis.py`
- **Pass Gate:** `python -m pytest -q tests/orchestration/test_qa_diagnosis.py`

### Milestone 16: v7.3.0 — Collect corrections and measure quality
- **Node ID:** `M16` | **depends_on:** `[M15, M3]`
- **Compute Tier:** `[Model: Reasoning | Thinking: High]`
- **Files Modified (Max 3):** `tools/orchestration/qa_platform.py`, `tools/orchestration/qa_routes.py`, `tests/orchestration/test_qa_diagnosis.py`
- **Write Set:** `['tools/orchestration/qa_platform.py','tools/orchestration/qa_routes.py','tests/orchestration/test_qa_diagnosis.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract":"Diagnosis"},{"contract":"HistoryBatch"}]`
  - **produces:** `[{"contract":"Triage","fields":{"cluster_id":"str","label":"str","reviewer":"str","supersedes":"str | None"}}]`
  - **invariants:** `["immutable_run_verdict","project_scope","replay_safe"]`
- **Goal:** Integrate qa review and qa feedback for single cases and clusters. Append reviewer corrections with provenance, retain predictions and measure class precision, recall and abstention. Only trusted reviewed labels enter later training. Replaying feedback does not double count. A conflicting label needs explicit resolution.
- **Circuit Breaker:** Max Fix Attempts: 2 | Stop on scope drift, missing evidence or authority.
- **Rollback Hook:** `git stash push --include-untracked -m qa-roadmap-M16 -- tools/orchestration/qa_platform.py tools/orchestration/qa_routes.py tests/orchestration/test_qa_diagnosis.py`
- **Pass Gate:** `python -m pytest -q tests/orchestration/test_qa_diagnosis.py`

### Node M16A: v7.3.0 — Return verified /debug findings through qa feedback
- **Node ID:** `M16A` | **depends_on:** `[M16, M5A, M15]`
- **Compute Tier:** `[Model: Reasoning | Thinking: High]`
- **Files Modified (Max 3):** `tools/orchestration/workflow_cli.py`, `tests/orchestration/test_qa_workflow_debug.py`
- **Write Set:** `['tools/orchestration/workflow_cli.py', 'tests/orchestration/test_qa_workflow_debug.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract":"Triage"},{"contract":"WorkflowEvidence"},{"contract":"Diagnosis"}]`
  - **produces:** `[{"contract":"DiagnosticFeedback","fields":{"run_id":"str","case_id":"str","evidence_digest":"str","label":"str","reviewer":"str"}}]`
  - **invariants:** `["project_scope","preserve_verdict","no_implicit_execution","replay_safe"]`
- **Goal:** Let run_debug_workflow read a bound failing run and return the supported diagnosis through the same append-only service as qa feedback. Store only confirmed labels under the caller’s annotation right. Keep inferred, conflicting or unsupported causes as proposals. Keep environment, intermittent behavior and product attribution separate. Record explicit reproductions as separate attempts.
- **Acceptance:** Confirm one cause twice and get one label. Deny unauthorized writes. Missing evidence and unknown diagnoses leave the label unset. A confirmed correction references its predecessor and changes future ranking without changing the old outcome.
- **Circuit Breaker:** Max Fix Attempts: 2 | Stop on scope drift, missing evidence or authority.
- **Rollback Hook:** `git stash push --include-untracked -m qa-roadmap-M16A -- tools/orchestration/workflow_cli.py tests/orchestration/test_qa_workflow_debug.py`
- **Pass Gate:** `python -m pytest -q tests/orchestration/test_qa_workflow_debug.py tests/orchestration/test_workflow_cli_commands.py`

### Node M16B: v7.3.0 — Attach qa review evidence to /review
- **Node ID:** `M16B` | **depends_on:** `[M16A, M5A, M16]`
- **Compute Tier:** `[Model: Reasoning | Thinking: High]`
- **Files Modified (Max 3):** `tools/orchestration/senior_code_review.py`, `tests/orchestration/test_qa_workflow_review.py`
- **Write Set:** `['tools/orchestration/senior_code_review.py', 'tests/orchestration/test_qa_workflow_review.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract":"DiagnosticFeedback"},{"contract":"WorkflowEvidence"},{"contract":"Triage"}]`
  - **produces:** `[{"contract":"ReviewAttachment","fields":{"run_id":"str","snapshot_digest":"str","evidence_state":"str","gaps":"tuple[str,...]"}}]`
  - **invariants:** `["project_scope","preserve_verdict","no_implicit_execution","replay_safe"]`
- **Goal:** Attach the scoped qa review projection and optional confirmed /debug notes to evaluate_review. Use the same read semantics as synapse_qa_review. Check project, diff, environment and test scope before citing results. Report unmatched evidence as a gap. Preserve diff analysis, signature checks and existing review verdict rules.
- **Acceptance:** A matching run is cited once with its ID. A changed working tree, missing artifact or unrelated green run cannot satisfy required proof. A failing source review remains failing despite green QA. Verify zero new test launches and zero QA writes.
- **Circuit Breaker:** Max Fix Attempts: 2 | Stop on scope drift, missing evidence or authority.
- **Rollback Hook:** `git stash push --include-untracked -m qa-roadmap-M16B -- tools/orchestration/senior_code_review.py tests/orchestration/test_qa_workflow_review.py`
- **Pass Gate:** `python -m pytest -q tests/orchestration/test_qa_workflow_review.py tests/orchestration/test_senior_code_review.py`

### Milestone 17: v7.3.0 — Publish the Intelligent Failure Analysis CLI contract
- **Node ID:** `M17` | **depends_on:** `[M16B, M16]`
- **Compute Tier:** `[Model: Reasoning | Thinking: High]`
- **Files Modified (Max 3):** `tools/core/cli_specs.json`, `tools/tools_schema.json`, `tests/core/test_cli_dx_namespaces.py`
- **Write Set:** `['tools/core/cli_specs.json','tools/tools_schema.json','tests/core/test_cli_dx_namespaces.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract":"ReviewAttachment"},{"contract":"Triage"}]`
  - **produces:** `[{"contract":"Cli73","fields":{"version":"str","schema_ok":"bool"}}]`
  - **invariants:** `["immutable_run_verdict","project_scope","replay_safe"]`
- **Goal:** Refresh the qa registry, generate the CLI schema and test help, JSON, invalid arguments and the shipped Intelligent Failure Analysis commands through the Node entry point. Retain the existing core namespace and stable defaults. Check exact flag parity, package inclusion and compatibility with all older examples.
- **Circuit Breaker:** Max Fix Attempts: 2 | Stop on scope drift, missing evidence or authority.
- **Rollback Hook:** `git stash push --include-untracked -m qa-roadmap-M17 -- tools/core/cli_specs.json tools/tools_schema.json tests/core/test_cli_dx_namespaces.py`
- **Pass Gate:** `python -m pytest -q tests/core/test_cli_dx_namespaces.py tests/orchestration/test_qa_interfaces.py`

### Milestone 18: v7.3.0 — Document and verify Intelligent Failure Analysis
- **Node ID:** `M18` | **depends_on:** `[M17]`
- **Compute Tier:** `[Model: Reasoning | Thinking: High]`
- **Files Modified (Max 3):** `docs/guides/QA_WORKFLOW.en.md`, `docs/guides/QA_WORKFLOW.vi.md`, `tests/report/test_docs_site_generator.py`
- **Write Set:** `['docs/guides/QA_WORKFLOW.en.md','docs/guides/QA_WORKFLOW.vi.md','tests/report/test_docs_site_generator.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract":"Cli73"}]`
  - **produces:** `[{"contract":"Guide73","fields":{"version":"str","examples":"int"}}]`
  - **invariants:** `["immutable_run_verdict","project_scope","replay_safe"]`
- **Goal:** Update both workflow guides for Intelligent Failure Analysis with the entry point, preconditions, a working example, one denied case, evidence interpretation and recovery. Verify examples against the current CLI and include their links in the generated documentation test. Record the release acceptance evidence before starting the next increment.
- **Circuit Breaker:** Max Fix Attempts: 2 | Stop on scope drift, missing evidence or authority.
- **Rollback Hook:** `git stash push --include-untracked -m qa-roadmap-M18 -- docs/guides/QA_WORKFLOW.en.md docs/guides/QA_WORKFLOW.vi.md tests/report/test_docs_site_generator.py`
- **Pass Gate:** `python -m pytest -q tests/report/test_docs_site_generator.py tests/core/test_cli_dx_namespaces.py`

### Milestone 19: v7.4.0 — Constrain locator candidates
- **Node ID:** `M19` | **depends_on:** `[M18, M15]`
- **Compute Tier:** `[Model: Reasoning | Thinking: High]`
- **Files Modified (Max 3):** `tools/orchestration/qa_locator.py`, `tests/orchestration/test_qa_locator.py`
- **Write Set:** `['tools/orchestration/qa_locator.py','tests/orchestration/test_qa_locator.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract":"Guide73"},{"contract":"Diagnosis"}]`
  - **produces:** `[{"contract":"LocatorCandidate","fields":{"target":"str","old_hash":"str","patch_hash":"str","eligible":"bool"}}]`
  - **invariants:** `["immutable_run_verdict","project_scope","replay_safe"]`
- **Goal:** Start with Playwright page objects and pytest with Playwright. Match role, label, accessible name and local context using masked DOM data from a trusted reproduction. Require one target and an unchanged business assertion. Allow only locator literal edits in a reviewed page object. Reject ambiguous targets, arbitrary diffs, disabled assertions, forced clicks, shared BasePage and unsupported drivers.
- **Circuit Breaker:** Max Fix Attempts: 2 | Stop on scope drift, missing evidence or authority.
- **Rollback Hook:** `git stash push --include-untracked -m qa-roadmap-M19 -- tools/orchestration/qa_locator.py tests/orchestration/test_qa_locator.py`
- **Pass Gate:** `python -m pytest -q tests/orchestration/test_qa_locator.py`

### Milestone 20: v7.4.0 — Reproduce and verify in isolation
- **Node ID:** `M20` | **depends_on:** `[M19]`
- **Compute Tier:** `[Model: Reasoning | Thinking: High]`
- **Files Modified (Max 3):** `tools/orchestration/qa_repair.py`, `tools/orchestration/qa_locator.py`, `tests/orchestration/test_qa_repair.py`
- **Write Set:** `['tools/orchestration/qa_repair.py','tools/orchestration/qa_locator.py','tests/orchestration/test_qa_repair.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract":"LocatorCandidate"}]`
  - **produces:** `[{"contract":"RepairTrial","fields":{"patch_hash":"str","reproduced":"bool","clean_runs":"int","verified":"bool"}}]`
  - **invariants:** `["immutable_run_verdict","project_scope","replay_safe"]`
- **Goal:** Use a disposable trusted fixture environment with separate data per trial. Adapt verify_fail_to_pass_sandbox with tri-state infrastructure errors. Reproduce the same signature, run repaired case twice and affected neighbors, then prove a wrong business state still fails. Check crash cleanup, timeouts, original tree integrity and complete evidence before learning.
- **Circuit Breaker:** Max Fix Attempts: 2 | Stop on scope drift, missing evidence or authority.
- **Rollback Hook:** `git stash push --include-untracked -m qa-roadmap-M20 -- tools/orchestration/qa_repair.py tools/orchestration/qa_locator.py tests/orchestration/test_qa_repair.py`
- **Pass Gate:** `python -m pytest -q tests/orchestration/test_qa_repair.py`

### Milestone 21: v7.4.0 — Integrate opt-in healing and draft PR
- **Node ID:** `M21` | **depends_on:** `[M20, M15, M19]`
- **Compute Tier:** `[Model: Reasoning | Thinking: High]`
- **Files Modified (Max 3):** `tools/orchestration/qa_proposal.py`, `tools/orchestration/qa_routes.py`, `tests/orchestration/test_qa_proposal.py`
- **Write Set:** `['tools/orchestration/qa_proposal.py','tools/orchestration/qa_routes.py','tests/orchestration/test_qa_proposal.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract":"RepairTrial"},{"contract":"Diagnosis"},{"contract":"LocatorCandidate"}]`
  - **produces:** `[{"contract":"Proposal","fields":{"trial_id":"str","head_sha":"str","draft_url":"str | None","state":"str"}}]`
  - **invariants:** `["immutable_run_verdict","project_scope","replay_safe"]`
- **Goal:** Wire qa run with explicit healing policy and a separate draft publisher using the existing PR draft generator. Keep the first failed run immutable. For verified trials only, create one scoped branch and draft PR per base SHA and patch, with before and after evidence. Use a fake remote for contract tests. Denied authority yields a local patch only. Never merge.
- **Circuit Breaker:** Max Fix Attempts: 2 | Stop on scope drift, missing evidence or authority.
- **Rollback Hook:** `git stash push --include-untracked -m qa-roadmap-M21 -- tools/orchestration/qa_proposal.py tools/orchestration/qa_routes.py tests/orchestration/test_qa_proposal.py`
- **Pass Gate:** `python -m pytest -q tests/orchestration/test_qa_proposal.py`

### Milestone 22: v7.4.0 — Publish the Autonomous Test Healing CLI contract
- **Node ID:** `M22` | **depends_on:** `[M21]`
- **Compute Tier:** `[Model: Reasoning | Thinking: High]`
- **Files Modified (Max 3):** `tools/core/cli_specs.json`, `tools/tools_schema.json`, `tests/core/test_cli_dx_namespaces.py`
- **Write Set:** `['tools/core/cli_specs.json','tools/tools_schema.json','tests/core/test_cli_dx_namespaces.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract":"Proposal"}]`
  - **produces:** `[{"contract":"Cli74","fields":{"version":"str","schema_ok":"bool"}}]`
  - **invariants:** `["immutable_run_verdict","project_scope","replay_safe"]`
- **Goal:** Refresh the qa registry, generate the CLI schema and test help, JSON, invalid arguments and the shipped Autonomous Test Healing commands through the Node entry point. Retain the existing core namespace and stable defaults. Check exact flag parity, package inclusion and compatibility with all older examples.
- **Circuit Breaker:** Max Fix Attempts: 2 | Stop on scope drift, missing evidence or authority.
- **Rollback Hook:** `git stash push --include-untracked -m qa-roadmap-M22 -- tools/core/cli_specs.json tools/tools_schema.json tests/core/test_cli_dx_namespaces.py`
- **Pass Gate:** `python -m pytest -q tests/core/test_cli_dx_namespaces.py tests/orchestration/test_qa_interfaces.py`

### Milestone 23: v7.4.0 — Document and verify Autonomous Test Healing
- **Node ID:** `M23` | **depends_on:** `[M22]`
- **Compute Tier:** `[Model: Reasoning | Thinking: High]`
- **Files Modified (Max 3):** `docs/guides/QA_WORKFLOW.en.md`, `docs/guides/QA_WORKFLOW.vi.md`, `tests/report/test_docs_site_generator.py`
- **Write Set:** `['docs/guides/QA_WORKFLOW.en.md','docs/guides/QA_WORKFLOW.vi.md','tests/report/test_docs_site_generator.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract":"Cli74"}]`
  - **produces:** `[{"contract":"Guide74","fields":{"version":"str","examples":"int"}}]`
  - **invariants:** `["immutable_run_verdict","project_scope","replay_safe"]`
- **Goal:** Update both workflow guides for Autonomous Test Healing with the entry point, preconditions, a working example, one denied case, evidence interpretation and recovery. Verify examples against the current CLI and include their links in the generated documentation test. Record the release acceptance evidence before starting the next increment.
- **Circuit Breaker:** Max Fix Attempts: 2 | Stop on scope drift, missing evidence or authority.
- **Rollback Hook:** `git stash push --include-untracked -m qa-roadmap-M23 -- docs/guides/QA_WORKFLOW.en.md docs/guides/QA_WORKFLOW.vi.md tests/report/test_docs_site_generator.py`
- **Pass Gate:** `python -m pytest -q tests/report/test_docs_site_generator.py tests/core/test_cli_dx_namespaces.py`

### Node M23A: v7.4.1 — Resolve one effective human decision
- **Node ID:** `M23A` | **depends_on:** `[M23]`
- **Compute Tier:** `[Model: Reasoning | Thinking: High]`
- **Files Modified (Max 3):** `tools/orchestration/qa_diagnosis.py`, `tools/orchestration/qa_platform.py`, `tests/orchestration/test_qa_diagnosis.py`
- **Write Set:** `['tools/orchestration/qa_diagnosis.py','tools/orchestration/qa_platform.py','tests/orchestration/test_qa_diagnosis.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract":"Guide74"}]`
  - **produces:** `[{"contract":"EffectiveTriage","fields":{"revision":"str","decision_id":"str","accepted":"bool"}}]`
  - **invariants:** `["immutable_run_verdict","project_scope","replay_safe","evidence_required"]`
- **Goal:** Resolve trusted case, file and cluster feedback as of a cutoff. Scope by project and run. Follow valid supersession links, deduplicate identical votes and keep the raw ledger. Reject unauthorized overrides. Abstain on cycles or competing heads. Require TC-17 and the applicable checkpoint checks in Section 4.
- **Circuit Breaker:** Max Fix Attempts: 2 | Stop on scope drift, missing evidence or authority.
- **Rollback Hook:** `git stash push --include-untracked -m qa-roadmap-M23A -- tools/orchestration/qa_diagnosis.py tools/orchestration/qa_platform.py tests/orchestration/test_qa_diagnosis.py`
- **Pass Gate:** `python -m pytest -q tests/orchestration/test_qa_diagnosis.py`

### Node M23B: v7.4.1 — Rebuild labels from corrected evidence
- **Node ID:** `M23B` | **depends_on:** `[M23A]`
- **Compute Tier:** `[Model: Reasoning | Thinking: High]`
- **Files Modified (Max 3):** `tools/orchestration/qa_dataset.py`, `tools/orchestration/qa_history.py`, `tests/orchestration/test_qa_dataset.py`
- **Write Set:** `['tools/orchestration/qa_dataset.py','tools/orchestration/qa_history.py','tests/orchestration/test_qa_dataset.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract":"EffectiveTriage"}]`
  - **produces:** `[{"contract":"ReconciledLabels","fields":{"revision":"str","snapshot_id":"str","accepted":"bool"}}]`
  - **invariants:** `["immutable_run_verdict","project_scope","replay_safe","evidence_required"]`
- **Goal:** Use the effective decision on import, rebuild and training. Expand confirmed clusters to eligible members once. Keep uncertain cases out of training. Invalidate derived labels and model eligibility when their source changes. Require TC-18 and the applicable checkpoint checks in Section 4.
- **Circuit Breaker:** Max Fix Attempts: 2 | Stop on scope drift, missing evidence or authority.
- **Rollback Hook:** `git stash push --include-untracked -m qa-roadmap-M23B -- tools/orchestration/qa_dataset.py tools/orchestration/qa_history.py tests/orchestration/test_qa_dataset.py`
- **Pass Gate:** `python -m pytest -q tests/orchestration/test_qa_dataset.py`

### Node M23C: v7.4.1 — Keep comparable trials together
- **Node ID:** `M23C` | **depends_on:** `[M23B]`
- **Compute Tier:** `[Model: Reasoning | Thinking: High]`
- **Files Modified (Max 3):** `tools/orchestration/qa_platform.py`, `tools/orchestration/qa_stability.py`, `tests/orchestration/test_qa_platform.py`
- **Write Set:** `['tools/orchestration/qa_platform.py','tools/orchestration/qa_stability.py','tests/orchestration/test_qa_platform.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract":"ReconciledLabels"}]`
  - **produces:** `[{"contract":"ComparableTrials","fields":{"revision":"str","cohort_id":"str","accepted":"bool"}}]`
  - **invariants:** `["immutable_run_verdict","project_scope","replay_safe","evidence_required"]`
- **Goal:** Make the default plan and history views use the same project, case, environment, build revision and trust filters. Count independent first attempts only. Hold on unbound revisions, dirty or untracked test inputs and missing metadata. Require TC-19 and the applicable checkpoint checks in Section 4.
- **Circuit Breaker:** Max Fix Attempts: 2 | Stop on scope drift, missing evidence or authority.
- **Rollback Hook:** `git stash push --include-untracked -m qa-roadmap-M23C -- tools/orchestration/qa_platform.py tools/orchestration/qa_stability.py tests/orchestration/test_qa_platform.py`
- **Pass Gate:** `python -m pytest -q tests/orchestration/test_qa_platform.py`

### Node M23D: v7.4.1 — Separate builds and future feedback
- **Node ID:** `M23D` | **depends_on:** `[M23C]`
- **Compute Tier:** `[Model: Reasoning | Thinking: High]`
- **Files Modified (Max 3):** `tools/orchestration/qa_dataset.py`, `tools/orchestration/qa_rank.py`, `tests/orchestration/test_qa_dataset.py`
- **Write Set:** `['tools/orchestration/qa_dataset.py','tools/orchestration/qa_rank.py','tests/orchestration/test_qa_dataset.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract":"ComparableTrials"}]`
  - **produces:** `[{"contract":"ForwardWindows","fields":{"revision":"str","split_digest":"str","accepted":"bool"}}]`
  - **invariants:** `["immutable_run_verdict","project_scope","replay_safe","evidence_required"]`
- **Goal:** Split on immutable build identity and source revision, grouping reruns before sorting. Reconstruct features and labels at their permitted timestamps for each window. Freeze evaluation outcomes separately. Hold when provenance is missing. Require TC-20 and the applicable checkpoint checks in Section 4.
- **Circuit Breaker:** Max Fix Attempts: 2 | Stop on scope drift, missing evidence or authority.
- **Rollback Hook:** `git stash push --include-untracked -m qa-roadmap-M23D -- tools/orchestration/qa_dataset.py tools/orchestration/qa_rank.py tests/orchestration/test_qa_dataset.py`
- **Pass Gate:** `python -m pytest -q tests/orchestration/test_qa_dataset.py`

### Node M23E: v7.4.1 — Count only defects found within budget
- **Node ID:** `M23E` | **depends_on:** `[M23D]`
- **Compute Tier:** `[Model: Reasoning | Thinking: High]`
- **Files Modified (Max 3):** `tools/orchestration/qa_rank.py`, `tools/orchestration/qa_platform.py`, `tests/orchestration/test_qa_rank.py`
- **Write Set:** `['tools/orchestration/qa_rank.py','tools/orchestration/qa_platform.py','tests/orchestration/test_qa_rank.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract":"ForwardWindows"}]`
  - **produces:** `[{"contract":"BudgetRecall","fields":{"revision":"str","order_digest":"str","accepted":"bool"}}]`
  - **invariants:** `["immutable_run_verdict","project_scope","replay_safe","evidence_required"]`
- **Goal:** Compare model and rules on the same executed set using achievable file dispatch order, observed completion times and equal total time. Freeze predictions before labels. Hold on missing timing or empty denominators. Require TC-21 and the applicable checkpoint checks in Section 4.
- **Circuit Breaker:** Max Fix Attempts: 2 | Stop on scope drift, missing evidence or authority.
- **Rollback Hook:** `git stash push --include-untracked -m qa-roadmap-M23E -- tools/orchestration/qa_rank.py tools/orchestration/qa_platform.py tests/orchestration/test_qa_rank.py`
- **Pass Gate:** `python -m pytest -q tests/orchestration/test_qa_rank.py`

### Node M23F: v7.4.1 — Prevent private case names escaping
- **Node ID:** `M23F` | **depends_on:** `[M23E]`
- **Compute Tier:** `[Model: Reasoning | Thinking: High]`
- **Files Modified (Max 3):** `tools/orchestration/qa_case.py`, `tools/orchestration/qa_evidence.py`, `tests/orchestration/test_qa_signal.py`
- **Write Set:** `['tools/orchestration/qa_case.py','tools/orchestration/qa_evidence.py','tests/orchestration/test_qa_signal.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract":"BudgetRecall"}]`
  - **produces:** `[{"contract":"PrivateCaseView","fields":{"revision":"str","schema_id":"str","accepted":"bool"}}]`
  - **invariants:** `["immutable_run_verdict","project_scope","replay_safe","evidence_required"]`
- **Goal:** Use opaque stable identities and safe display names for both runners. Cover suite names, titles, free text and parameters at ingestion and projection. Keep restricted legacy evidence intact, with sanitized reads and rebuilds. Require TC-22 and the applicable checkpoint checks in Section 4.
- **Circuit Breaker:** Max Fix Attempts: 2 | Stop on scope drift, missing evidence or authority.
- **Rollback Hook:** `git stash push --include-untracked -m qa-roadmap-M23F -- tools/orchestration/qa_case.py tools/orchestration/qa_evidence.py tests/orchestration/test_qa_signal.py`
- **Pass Gate:** `python -m pytest -q tests/orchestration/test_qa_signal.py`

### Node M23G: v7.4.1 — Reject ambiguous browser targets
- **Node ID:** `M23G` | **depends_on:** `[M23F]`
- **Compute Tier:** `[Model: Reasoning | Thinking: High]`
- **Files Modified (Max 3):** `tools/orchestration/qa_locator.py`, `tests/orchestration/test_qa_locator.py`, `tests/orchestration/test_qa_browser_targets.py`
- **Write Set:** `['tools/orchestration/qa_locator.py','tests/orchestration/test_qa_locator.py','tests/orchestration/test_qa_browser_targets.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract":"PrivateCaseView"}]`
  - **produces:** `[{"contract":"VerifiedTarget","fields":{"revision":"str","target_digest":"str","accepted":"bool"}}]`
  - **invariants:** `["immutable_run_verdict","project_scope","replay_safe","evidence_required"]`
- **Goal:** Use the exact proposed locator in its intended page, frame and component. Require a unique visible enabled match and independent semantic identity from the reviewed page object. Check a trusted source before attempting interaction. Require TC-23 and the applicable checkpoint checks in Section 4.
- **Circuit Breaker:** Max Fix Attempts: 2 | Stop on scope drift, missing evidence or authority.
- **Rollback Hook:** `git stash push --include-untracked -m qa-roadmap-M23G -- tools/orchestration/qa_locator.py tests/orchestration/test_qa_locator.py tests/orchestration/test_qa_browser_targets.py`
- **Pass Gate:** `python -m pytest -q tests/orchestration/test_qa_locator.py tests/orchestration/test_qa_browser_targets.py`

### Node M23H: v7.4.1 — Bind repair to unchanged source
- **Node ID:** `M23H` | **depends_on:** `[M23G]`
- **Compute Tier:** `[Model: Reasoning | Thinking: High]`
- **Files Modified (Max 3):** `tools/orchestration/qa_locator.py`, `tools/orchestration/qa_proposal.py`, `tests/orchestration/test_qa_proposal.py`
- **Write Set:** `['tools/orchestration/qa_locator.py','tools/orchestration/qa_proposal.py','tests/orchestration/test_qa_proposal.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract":"VerifiedTarget"}]`
  - **produces:** `[{"contract":"BoundPatch","fields":{"revision":"str","source_digest":"str","accepted":"bool"}}]`
  - **invariants:** `["immutable_run_verdict","project_scope","replay_safe","evidence_required"]`
- **Goal:** Bind base revision, full file digest, permitted locator span and exact patch to the proposal. Recheck before sandbox apply and before authorized draft creation. Refuse an out-of-date or widened patch. Require TC-24 and the applicable checkpoint checks in Section 4.
- **Circuit Breaker:** Max Fix Attempts: 2 | Stop on scope drift, missing evidence or authority.
- **Rollback Hook:** `git stash push --include-untracked -m qa-roadmap-M23H -- tools/orchestration/qa_locator.py tools/orchestration/qa_proposal.py tests/orchestration/test_qa_proposal.py`
- **Pass Gate:** `python -m pytest -q tests/orchestration/test_qa_proposal.py`

### Node M23I: v7.4.1 — Require the intended negative failure
- **Node ID:** `M23I` | **depends_on:** `[M23H]`
- **Compute Tier:** `[Model: Reasoning | Thinking: High]`
- **Files Modified (Max 3):** `tools/orchestration/qa_repair.py`, `tools/orchestration/qa_proposal.py`, `tests/orchestration/test_qa_repair.py`
- **Write Set:** `['tools/orchestration/qa_repair.py','tools/orchestration/qa_proposal.py','tests/orchestration/test_qa_repair.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract":"BoundPatch"}]`
  - **produces:** `[{"contract":"RepairProof","fields":{"revision":"str","control_digest":"str","accepted":"bool"}}]`
  - **invariants:** `["immutable_run_verdict","project_scope","replay_safe","evidence_required"]`
- **Goal:** Require the original failure signature, two independent successful repaired runs, unchanged assertions, passing neighbors and the named business assertion failure under the negative control. Keep the original failure visible. Complete TC-17 through TC-25 together. Require TC-25 and the applicable checkpoint checks in Section 4.
- **Circuit Breaker:** Max Fix Attempts: 2 | Stop on scope drift, missing evidence or authority.
- **Rollback Hook:** `git stash push --include-untracked -m qa-roadmap-M23I -- tools/orchestration/qa_repair.py tools/orchestration/qa_proposal.py tests/orchestration/test_qa_repair.py`
- **Pass Gate:** `python -m pytest -q tests/orchestration/test_qa_repair.py`

### Node M23J: v7.4.2 — Close three Bandit warnings
- **Node ID:** `M23J` | **depends_on:** `[M23I]`
- **Compute Tier:** `[Model: Reasoning | Thinking: High]`
- **Files Modified (Max 3):** `tools/orchestration/qa_history.py`, `tests/orchestration/test_qa_history.py`
- **Write Set:** `['tools/orchestration/qa_history.py','tests/orchestration/test_qa_history.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract":"RepairProof"}]`
  - **produces:** `[{"contract":"QueryReview","fields":{"revision":"str","scan_digest":"str","accepted":"bool"}}]`
  - **invariants:** `["immutable_run_verdict","project_scope","replay_safe","evidence_required"]`
- **Goal:** Replace dynamic query assembly in query_trace_links_db, load_attempts and list_runs with fixed statements and bound parameters. Preserve filter semantics, ordering, limits and empty results. Recheck the complete scan without suppressions. Require TC-26 and the applicable checkpoint checks in Section 4.
- **Circuit Breaker:** Max Fix Attempts: 2 | Stop on scope drift, missing evidence or authority.
- **Rollback Hook:** `git stash push --include-untracked -m qa-roadmap-M23J -- tools/orchestration/qa_history.py tests/orchestration/test_qa_history.py`
- **Pass Gate:** `python -m pytest -q tests/orchestration/test_qa_history.py`

### Node M23K: v7.4.2 — Simplify dataset without changing behavior
- **Node ID:** `M23K` | **depends_on:** `[M23J]`
- **Compute Tier:** `[Model: Reasoning | Thinking: High]`
- **Files Modified (Max 3):** `tools/orchestration/qa_dataset.py`, `tests/orchestration/test_qa_dataset.py`
- **Write Set:** `['tools/orchestration/qa_dataset.py','tests/orchestration/test_qa_dataset.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract":"QueryReview"}]`
  - **produces:** `[{"contract":"ParityDataset","fields":{"revision":"str","comparison_digest":"str","accepted":"bool"}}]`
  - **invariants:** `["immutable_run_verdict","project_scope","replay_safe","evidence_required"]`
- **Goal:** Characterize build_chronological_dataset (141 lines at review), then extract focused helpers. Preserve public interfaces and the v7.4.1 regression suite. Keep every changed function within the existing limit. Require TC-27 and the applicable checkpoint checks in Section 4.
- **Circuit Breaker:** Max Fix Attempts: 2 | Stop on scope drift, missing evidence or authority.
- **Rollback Hook:** `git stash push --include-untracked -m qa-roadmap-M23K -- tools/orchestration/qa_dataset.py tests/orchestration/test_qa_dataset.py`
- **Pass Gate:** `python -m pytest -q tests/orchestration/test_qa_dataset.py`

### Node M23L: v7.4.2 — Simplify evidence without changing behavior
- **Node ID:** `M23L` | **depends_on:** `[M23K]`
- **Compute Tier:** `[Model: Reasoning | Thinking: High]`
- **Files Modified (Max 3):** `tools/orchestration/qa_evidence.py`, `tests/orchestration/test_qa_evidence.py`
- **Write Set:** `['tools/orchestration/qa_evidence.py','tests/orchestration/test_qa_evidence.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract":"ParityDataset"}]`
  - **produces:** `[{"contract":"ParityEvidence","fields":{"revision":"str","comparison_digest":"str","accepted":"bool"}}]`
  - **invariants:** `["immutable_run_verdict","project_scope","replay_safe","evidence_required"]`
- **Goal:** Characterize extract_attempts (123 lines at review), then extract focused helpers. Preserve public interfaces and the v7.4.1 regression suite. Keep every changed function within the existing limit. Require TC-28 and the applicable checkpoint checks in Section 4.
- **Circuit Breaker:** Max Fix Attempts: 2 | Stop on scope drift, missing evidence or authority.
- **Rollback Hook:** `git stash push --include-untracked -m qa-roadmap-M23L -- tools/orchestration/qa_evidence.py tests/orchestration/test_qa_evidence.py`
- **Pass Gate:** `python -m pytest -q tests/orchestration/test_qa_evidence.py`

### Node M23M: v7.4.2 — Simplify risk routing without changing behavior
- **Node ID:** `M23M` | **depends_on:** `[M23L]`
- **Compute Tier:** `[Model: Reasoning | Thinking: High]`
- **Files Modified (Max 3):** `tools/design/super_plan_routing.py`, `tests/orchestration/test_qa_workflow_risk.py`
- **Write Set:** `['tools/design/super_plan_routing.py','tests/orchestration/test_qa_workflow_risk.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract":"ParityEvidence"}]`
  - **produces:** `[{"contract":"ParityRisk","fields":{"revision":"str","comparison_digest":"str","accepted":"bool"}}]`
  - **invariants:** `["immutable_run_verdict","project_scope","replay_safe","evidence_required"]`
- **Goal:** Characterize calculate_risk_routing (147 lines at review), then extract focused helpers. Preserve public interfaces and the v7.4.1 regression suite. Keep every changed function within the existing limit. Require TC-29 and the applicable checkpoint checks in Section 4.
- **Circuit Breaker:** Max Fix Attempts: 2 | Stop on scope drift, missing evidence or authority.
- **Rollback Hook:** `git stash push --include-untracked -m qa-roadmap-M23M -- tools/design/super_plan_routing.py tests/orchestration/test_qa_workflow_risk.py`
- **Pass Gate:** `python -m pytest -q tests/orchestration/test_qa_workflow_risk.py`

### Node M23N: v7.4.2 — Simplify green certification without changing behavior
- **Node ID:** `M23N` | **depends_on:** `[M23M]`
- **Compute Tier:** `[Model: Reasoning | Thinking: High]`
- **Files Modified (Max 3):** `tools/orchestration/solo_phase_certifier.py`, `tests/orchestration/test_qa_workflow_solo.py`
- **Write Set:** `['tools/orchestration/solo_phase_certifier.py','tests/orchestration/test_qa_workflow_solo.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract":"ParityRisk"}]`
  - **produces:** `[{"contract":"ParitySolo","fields":{"revision":"str","comparison_digest":"str","accepted":"bool"}}]`
  - **invariants:** `["immutable_run_verdict","project_scope","replay_safe","evidence_required"]`
- **Goal:** Characterize certify_green_phase (415 lines at review), then extract focused helpers. Preserve public interfaces and the v7.4.1 regression suite. Keep every changed function within the existing limit. Require TC-30 and the applicable checkpoint checks in Section 4.
- **Circuit Breaker:** Max Fix Attempts: 2 | Stop on scope drift, missing evidence or authority.
- **Rollback Hook:** `git stash push --include-untracked -m qa-roadmap-M23N -- tools/orchestration/solo_phase_certifier.py tests/orchestration/test_qa_workflow_solo.py`
- **Pass Gate:** `python -m pytest -q tests/orchestration/test_qa_workflow_solo.py`

### Node M23O: v7.4.2 — Simplify debug feedback without changing behavior
- **Node ID:** `M23O` | **depends_on:** `[M23N]`
- **Compute Tier:** `[Model: Reasoning | Thinking: High]`
- **Files Modified (Max 3):** `tools/orchestration/workflow_cli.py`, `tests/orchestration/test_qa_workflow_debug.py`
- **Write Set:** `['tools/orchestration/workflow_cli.py','tests/orchestration/test_qa_workflow_debug.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract":"ParitySolo"}]`
  - **produces:** `[{"contract":"ParityDebug","fields":{"revision":"str","comparison_digest":"str","accepted":"bool"}}]`
  - **invariants:** `["immutable_run_verdict","project_scope","replay_safe","evidence_required"]`
- **Goal:** Characterize run_debug_workflow and submit_debug_qa_feedback (135 and 122 lines at review), then extract focused helpers. Preserve public interfaces and the v7.4.1 regression suite. Keep every changed function within the existing limit. Require TC-31 and the applicable checkpoint checks in Section 4.
- **Circuit Breaker:** Max Fix Attempts: 2 | Stop on scope drift, missing evidence or authority.
- **Rollback Hook:** `git stash push --include-untracked -m qa-roadmap-M23O -- tools/orchestration/workflow_cli.py tests/orchestration/test_qa_workflow_debug.py`
- **Pass Gate:** `python -m pytest -q tests/orchestration/test_qa_workflow_debug.py`

### Node M23P: v7.4.2 — Measure learning on real history
- **Node ID:** `M23P` | **depends_on:** `[M23O]`
- **Compute Tier:** `[Model: Reasoning | Thinking: High]`
- **Files Modified (Max 3):** `tools/report/qa_learning_pilot.py`, `tests/report/test_qa_learning_pilot.py`
- **Write Set:** `['tools/report/qa_learning_pilot.py','tests/report/test_qa_learning_pilot.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract":"ParityDebug"}]`
  - **produces:** `[{"contract":"LearningPilot","fields":{"revision":"str","evidence_digest":"str","accepted":"bool"}}]`
  - **invariants:** `["immutable_run_verdict","project_scope","replay_safe","evidence_required"]`
- **Goal:** Import consented, de-identified first attempts from real projects. Validate M23C cohorts and M23D splits. Freeze the calibrated rules comparator. Publish per-window denominators, budget recall, Brier and exclusions. Require TC-32 and the applicable checkpoint checks in Section 4.
- **Circuit Breaker:** Max Fix Attempts: 2 | Stop on scope drift, missing evidence or authority.
- **Rollback Hook:** `git stash push --include-untracked -m qa-roadmap-M23P -- tools/report/qa_learning_pilot.py tests/report/test_qa_learning_pilot.py`
- **Pass Gate:** `python -m pytest -q tests/report/test_qa_learning_pilot.py`

### Node M23Q: v7.4.2 — Measure independent failure analysis
- **Node ID:** `M23Q` | **depends_on:** `[M23P]`
- **Compute Tier:** `[Model: Reasoning | Thinking: High]`
- **Files Modified (Max 3):** `tools/report/qa_diagnosis_pilot.py`, `tests/report/test_qa_diagnosis_pilot.py`
- **Write Set:** `['tools/report/qa_diagnosis_pilot.py','tests/report/test_qa_diagnosis_pilot.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract":"LearningPilot"}]`
  - **produces:** `[{"contract":"DiagnosisPilot","fields":{"revision":"str","evidence_digest":"str","accepted":"bool"}}]`
  - **invariants:** `["immutable_run_verdict","project_scope","replay_safe","evidence_required"]`
- **Goal:** Use two independent reviewers, adjudicate disagreements and separate incidents by time and group. Freeze predictions before revealing consensus. Include unknowns, corrections, overturn rate and confidence intervals. Require TC-33 and the applicable checkpoint checks in Section 4.
- **Circuit Breaker:** Max Fix Attempts: 2 | Stop on scope drift, missing evidence or authority.
- **Rollback Hook:** `git stash push --include-untracked -m qa-roadmap-M23Q -- tools/report/qa_diagnosis_pilot.py tests/report/test_qa_diagnosis_pilot.py`
- **Pass Gate:** `python -m pytest -q tests/report/test_qa_diagnosis_pilot.py`

### Node M23R: v7.4.2 — Verify repairs in real browsers
- **Node ID:** `M23R` | **depends_on:** `[M23Q]`
- **Compute Tier:** `[Model: Reasoning | Thinking: High]`
- **Files Modified (Max 3):** `tools/report/qa_healing_pilot.py`, `tests/report/test_qa_healing_pilot.py`
- **Write Set:** `['tools/report/qa_healing_pilot.py','tests/report/test_qa_healing_pilot.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract":"DiagnosisPilot"}]`
  - **produces:** `[{"contract":"HealingPilot","fields":{"revision":"str","evidence_digest":"str","accepted":"bool"}}]`
  - **invariants:** `["immutable_run_verdict","project_scope","replay_safe","evidence_required"]`
- **Goal:** Run qa run end to end on disposable projects with real browsers for Playwright TypeScript and pytest with Playwright. Collect isolated rerun, neighbor, negative-control and source-digest receipts. Use a local draft sink. No outbound writes. Require TC-34 and the applicable checkpoint checks in Section 4.
- **Circuit Breaker:** Max Fix Attempts: 2 | Stop on scope drift, missing evidence or authority.
- **Rollback Hook:** `git stash push --include-untracked -m qa-roadmap-M23R -- tools/report/qa_healing_pilot.py tests/report/test_qa_healing_pilot.py`
- **Pass Gate:** `python -m pytest -q tests/report/test_qa_healing_pilot.py`

### Node M23S: v7.4.2 — Decide whether distributed work may start
- **Node ID:** `M23S` | **depends_on:** `[M23R, M23Q, M23P, M23O, M23J, M23I]`
- **Compute Tier:** `[Model: Reasoning | Thinking: High]`
- **Files Modified (Max 3):** `tools/report/qa_readiness.py`, `tests/report/test_qa_readiness.py`
- **Write Set:** `['tools/report/qa_readiness.py','tests/report/test_qa_readiness.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract":"HealingPilot"},{"contract":"DiagnosisPilot"},{"contract":"LearningPilot"},{"contract":"ParityDebug"},{"contract":"QueryReview"},{"contract":"RepairProof"}]`
  - **produces:** `[{"contract":"ReadyForDistribution","fields":{"revision":"str","evidence_digest":"str","accepted":"bool"}}]`
  - **invariants:** `["immutable_run_verdict","project_scope","replay_safe","evidence_required"]`
- **Goal:** Implement a read-only readiness check for both checkpoints. Verify trusted CI receipts, pilot artifacts and independent approvals against the frozen candidate, evidence policy and actual source tree. Require M23A through M23R, including regression replays on the final candidate. Emit a reason per failed condition and return nonzero unless ready. Require TC-35 and the applicable checkpoint checks in Section 4.
- **Circuit Breaker:** Max Fix Attempts: 2 | Stop on scope drift, missing evidence or authority.
- **Rollback Hook:** `git stash push --include-untracked -m qa-roadmap-M23S -- tools/report/qa_readiness.py tests/report/test_qa_readiness.py`
- **Pass Gate:** `python tools/report/qa_readiness.py --evidence .synapse/runtime/qa-readiness/manifest.json --require-ready`

### Milestone 24: v7.5.0 — Design a closed work manifest
- **Node ID:** `M24` | **depends_on:** `[M23S, M23I, M23, M3, M11]`
- **Compute Tier:** `[Model: Reasoning | Thinking: High]`
- **Files Modified (Max 3):** `tools/orchestration/qa_shards.py`, `tests/orchestration/test_qa_shards.py`
- **Write Set:** `['tools/orchestration/qa_shards.py','tests/orchestration/test_qa_shards.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract":"ReadyForDistribution"},{"contract":"RepairProof"},{"contract":"Guide74"},{"contract":"HistoryBatch"},{"contract":"RiskOrder"}]`
  - **produces:** `[{"contract":"ShardPlan","fields":{"plan_id":"str","revision":"str","units":"tuple[str, ...]","expires_at":"str"}}]`
  - **invariants:** `["immutable_run_verdict","project_scope","replay_safe"]`
- **Goal:** Before any M24 edit run `python tools/report/qa_readiness.py --evidence .synapse/runtime/qa-readiness/manifest.json --require-ready` on the accepted base. Stop unless both checkpoints are verified and READY. Pin that base for the branch. Revalidate after a base change. Adapt LPT ordering from matrix_sharder to measured duration and case risk. Pack entire files and affinity groups by compatible OS, engine and fixture keys. Sign a run manifest of expected units, source digest, budget and allowed project. Check empty selection, more workers than files, stale base and deterministic tie breaks.
- **Circuit Breaker:** Max Fix Attempts: 2 | Stop on scope drift, missing evidence or authority.
- **Rollback Hook:** `git stash push --include-untracked -m qa-roadmap-M24 -- tools/orchestration/qa_shards.py tests/orchestration/test_qa_shards.py`
- **Pass Gate:** `python -m pytest -q tests/orchestration/test_qa_shards.py`

### Milestone 25: v7.5.0 — Lease work to separate hosts
- **Node ID:** `M25` | **depends_on:** `[M24]`
- **Compute Tier:** `[Model: Reasoning | Thinking: High]`
- **Files Modified (Max 3):** `tools/orchestration/qa_workers.py`, `tests/orchestration/test_qa_workers.py`
- **Write Set:** `['tools/orchestration/qa_workers.py','tests/orchestration/test_qa_workers.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract":"ShardPlan"}]`
  - **produces:** `[{"contract":"Lease","fields":{"unit_id":"str","generation":"int","worker":"str","deadline":"str"}}]`
  - **invariants:** `["immutable_run_verdict","project_scope","replay_safe"]`
- **Goal:** Add authenticated coordinator and pull workers over a narrow transport. Require project-scoped assignment, allowlisted runner and pinned checkout. Enforce leases, heartbeat, cancellation, retry budget and fencing. Isolate data per worker. Simulate worker loss after execution, late completion, hostile paths, duplicate delivery and exhausted capacity. No arbitrary command payload.
- **Circuit Breaker:** Max Fix Attempts: 2 | Stop on scope drift, missing evidence or authority.
- **Rollback Hook:** `git stash push --include-untracked -m qa-roadmap-M25 -- tools/orchestration/qa_workers.py tests/orchestration/test_qa_workers.py`
- **Pass Gate:** `python -m pytest -q tests/orchestration/test_qa_workers.py`

### Milestone 26: v7.5.0 — Merge actual multi-host runs
- **Node ID:** `M26` | **depends_on:** `[M25, M2, M24]`
- **Compute Tier:** `[Model: Reasoning | Thinking: High]`
- **Files Modified (Max 3):** `tools/orchestration/qa_merge.py`, `tools/orchestration/qa_routes.py`, `tests/orchestration/test_qa_merge.py`
- **Write Set:** `['tools/orchestration/qa_merge.py','tools/orchestration/qa_routes.py','tests/orchestration/test_qa_merge.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract":"Lease"},{"contract":"CaseAttempt"},{"contract":"ShardPlan"}]`
  - **produces:** `[{"contract":"RunBundle","fields":{"manifest_id":"str","received":"int","missing":"int","verdict":"str"}}]`
  - **invariants:** `["immutable_run_verdict","project_scope","replay_safe"]`
- **Goal:** Expose distributed mode in qa run and worker entry points. Merge authenticated shards by manifest and attempt. Reject duplicates with changed bytes. Preserve older failures on retry and block missing, foreign or stale evidence. Compare a two-runner CI fixture with serial execution including parameter identities and skip handling. Keep serial as default.
- **Circuit Breaker:** Max Fix Attempts: 2 | Stop on scope drift, missing evidence or authority.
- **Rollback Hook:** `git stash push --include-untracked -m qa-roadmap-M26 -- tools/orchestration/qa_merge.py tools/orchestration/qa_routes.py tests/orchestration/test_qa_merge.py`
- **Pass Gate:** `python -m pytest -q tests/orchestration/test_qa_merge.py`

### Milestone 27: v7.5.0 — Prove routing on two CI hosts
- **Node ID:** `M27` | **depends_on:** `[M26]`
- **Compute Tier:** `[Model: Reasoning | Thinking: High]`
- **Files Modified (Max 3):** `.github/workflows/qa_distributed_acceptance.yml`, `tests/orchestration/test_qa_merge.py`
- **Write Set:** `['.github/workflows/qa_distributed_acceptance.yml','tests/orchestration/test_qa_merge.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract":"RunBundle"}]`
  - **produces:** `[{"contract":"HostProof","fields":{"plan_id":"str","distinct_hosts":"int","parity":"bool"}}]`
  - **invariants:** `["immutable_run_verdict","project_scope","replay_safe"]`
- **Goal:** Provide a dispatch-only integration workflow for two isolated runners using authenticated artifact handoff or the test coordinator. Verify distinct runner IDs, identical expected source and locked dependencies. Compare the merged evidence against a serial reference, then inject lost delivery. No real project secrets in untrusted jobs.
- **Circuit Breaker:** Max Fix Attempts: 2 | Stop on scope drift, missing evidence or authority.
- **Rollback Hook:** `git stash push --include-untracked -m qa-roadmap-M27 -- .github/workflows/qa_distributed_acceptance.yml tests/orchestration/test_qa_merge.py`
- **Pass Gate:** `python -m pytest -q tests/orchestration/test_qa_merge.py`

### Node M27A: v7.5.0 — Share allocation and results with /teamwork
- **Node ID:** `M27A` | **depends_on:** `[M27, M5A, M24, M26]`
- **Compute Tier:** `[Model: Reasoning | Thinking: High]`
- **Files Modified (Max 3):** `tools/orchestration/workflow_cli.py`, `tests/orchestration/test_qa_workflow_teamwork.py`
- **Write Set:** `['tools/orchestration/workflow_cli.py', 'tests/orchestration/test_qa_workflow_teamwork.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract":"HostProof"},{"contract":"WorkflowEvidence"},{"contract":"ShardPlan"},{"contract":"RunBundle"}]`
  - **produces:** `[{"contract":"TeamEvidence","fields":{"manifest_id":"str","build_sha":"str","distinct_workers":"int","complete":"bool"}}]`
  - **invariants:** `["project_scope","preserve_verdict","no_implicit_execution","replay_safe"]`
- **Goal:** Only on explicit /teamwork requests use the same duration-based assignment, fenced leases and verified merge as qa run for test work. Preserve the agent broker, disjoint code write sets and worktree isolation. Never combine results from different source trees. The coordinator owns ingestion. New integrated source requires fresh evidence.
- **Acceptance:** Exercise two isolated worker identities, worker loss, late result, duplicate receipt and different checkout digests. Require serial parity for one source, retain original failures and block incomplete merges. Default /solo must neither launch agents nor opt into remote execution.
- **Circuit Breaker:** Max Fix Attempts: 2 | Stop on scope drift, missing evidence or authority.
- **Rollback Hook:** `git stash push --include-untracked -m qa-roadmap-M27A -- tools/orchestration/workflow_cli.py tests/orchestration/test_qa_workflow_teamwork.py`
- **Pass Gate:** `python -m pytest -q tests/orchestration/test_qa_workflow_teamwork.py tests/orchestration/test_workflow_cli_commands.py`

### Milestone 28: v7.5.0 — Publish the Distributed Execution CLI contract
- **Node ID:** `M28` | **depends_on:** `[M27A, M27]`
- **Compute Tier:** `[Model: Reasoning | Thinking: High]`
- **Files Modified (Max 3):** `tools/core/cli_specs.json`, `tools/tools_schema.json`, `tests/core/test_cli_dx_namespaces.py`
- **Write Set:** `['tools/core/cli_specs.json','tools/tools_schema.json','tests/core/test_cli_dx_namespaces.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract":"TeamEvidence"},{"contract":"HostProof"}]`
  - **produces:** `[{"contract":"Cli75","fields":{"version":"str","schema_ok":"bool"}}]`
  - **invariants:** `["immutable_run_verdict","project_scope","replay_safe"]`
- **Goal:** Refresh the qa registry, generate the CLI schema and test help, JSON, invalid arguments and the shipped Distributed Execution commands through the Node entry point. Retain the existing core namespace and stable defaults. Check exact flag parity, package inclusion and compatibility with all older examples.
- **Circuit Breaker:** Max Fix Attempts: 2 | Stop on scope drift, missing evidence or authority.
- **Rollback Hook:** `git stash push --include-untracked -m qa-roadmap-M28 -- tools/core/cli_specs.json tools/tools_schema.json tests/core/test_cli_dx_namespaces.py`
- **Pass Gate:** `python -m pytest -q tests/core/test_cli_dx_namespaces.py tests/orchestration/test_qa_interfaces.py`

### Milestone 29: v7.5.0 — Document and verify Distributed Execution
- **Node ID:** `M29` | **depends_on:** `[M28]`
- **Compute Tier:** `[Model: Reasoning | Thinking: High]`
- **Files Modified (Max 3):** `docs/guides/QA_WORKFLOW.en.md`, `docs/guides/QA_WORKFLOW.vi.md`, `tests/report/test_docs_site_generator.py`
- **Write Set:** `['docs/guides/QA_WORKFLOW.en.md','docs/guides/QA_WORKFLOW.vi.md','tests/report/test_docs_site_generator.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract":"Cli75"}]`
  - **produces:** `[{"contract":"Guide75","fields":{"version":"str","examples":"int"}}]`
  - **invariants:** `["immutable_run_verdict","project_scope","replay_safe"]`
- **Goal:** Update both workflow guides for Distributed Execution with the entry point, preconditions, a working example, one denied case, evidence interpretation and recovery. Verify examples against the current CLI and include their links in the generated documentation test. Record the release acceptance evidence before starting the next increment.
- **Circuit Breaker:** Max Fix Attempts: 2 | Stop on scope drift, missing evidence or authority.
- **Rollback Hook:** `git stash push --include-untracked -m qa-roadmap-M29 -- docs/guides/QA_WORKFLOW.en.md docs/guides/QA_WORKFLOW.vi.md tests/report/test_docs_site_generator.py`
- **Pass Gate:** `python -m pytest -q tests/report/test_docs_site_generator.py tests/core/test_cli_dx_namespaces.py`

### Milestone 30: v7.6.0 — Add a shared evidence service
- **Node ID:** `M30` | **depends_on:** `[M29, M3, M26]`
- **Compute Tier:** `[Model: Reasoning | Thinking: High]`
- **Files Modified (Max 3):** `tools/orchestration/qa_service.py`, `tests/orchestration/test_qa_service.py`
- **Write Set:** `['tools/orchestration/qa_service.py','tests/orchestration/test_qa_service.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract":"Guide75"},{"contract":"HistoryBatch"},{"contract":"RunBundle"}]`
  - **produces:** `[{"contract":"SyncReceipt","fields":{"project":"str","sequence":"int","digest":"str","accepted":"bool"}}]`
  - **invariants:** `["immutable_run_verdict","project_scope","replay_safe"]`
- **Goal:** Serve a versioned append-only project log and a cursor-based read API over an authenticated team boundary. Verify producer identity separately from content digest. Enforce role and project isolation, quotas, retention and revocation. Test replica restart, tenant mixups, invalid manifests and restoring a snapshot plus log tail.
- **Circuit Breaker:** Max Fix Attempts: 2 | Stop on scope drift, missing evidence or authority.
- **Rollback Hook:** `git stash push --include-untracked -m qa-roadmap-M30 -- tools/orchestration/qa_service.py tests/orchestration/test_qa_service.py`
- **Pass Gate:** `python -m pytest -q tests/orchestration/test_qa_service.py`

### Milestone 31: v7.6.0 — Sync disconnected members and feedback
- **Node ID:** `M31` | **depends_on:** `[M30, M16]`
- **Compute Tier:** `[Model: Reasoning | Thinking: High]`
- **Files Modified (Max 3):** `tools/orchestration/qa_sync.py`, `tools/orchestration/qa_routes.py`, `tests/orchestration/test_qa_sync.py`
- **Write Set:** `['tools/orchestration/qa_sync.py','tools/orchestration/qa_routes.py','tests/orchestration/test_qa_sync.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract":"SyncReceipt"},{"contract":"Triage"}]`
  - **produces:** `[{"contract":"ReplicaState","fields":{"cursor":"str","pending":"int","conflicts":"int","lag_ms":"int"}}]`
  - **invariants:** `["immutable_run_verdict","project_scope","replay_safe"]`
- **Goal:** Implement qa sync with opt-in project binding, durable outbox, bounded retries and checkpointed pull. Merge two offline clients in either order, preserve conflicts, replay tombstones and rebuild projections. Test an interrupted upload and revocation. Do not replicate raw test logs, customer data, credentials or ephemeral repair content.
- **Circuit Breaker:** Max Fix Attempts: 2 | Stop on scope drift, missing evidence or authority.
- **Rollback Hook:** `git stash push --include-untracked -m qa-roadmap-M31 -- tools/orchestration/qa_sync.py tools/orchestration/qa_routes.py tests/orchestration/test_qa_sync.py`
- **Pass Gate:** `python -m pytest -q tests/orchestration/test_qa_sync.py`

### Milestone 32: v7.6.0 — Publish reviewed knowledge
- **Node ID:** `M32` | **depends_on:** `[M31, M10, M20]`
- **Compute Tier:** `[Model: Reasoning | Thinking: High]`
- **Files Modified (Max 3):** `tools/orchestration/qa_knowledge.py`, `tools/orchestration/qa_sync.py`, `tests/orchestration/test_qa_knowledge.py`
- **Write Set:** `['tools/orchestration/qa_knowledge.py','tools/orchestration/qa_sync.py','tests/orchestration/test_qa_knowledge.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract":"ReplicaState"},{"contract":"ModelCard"},{"contract":"RepairTrial"}]`
  - **produces:** `[{"contract":"KnowledgeView","fields":{"scope":"str","version":"int","lessons":"int","withdrawn":"int"}}]`
  - **invariants:** `["immutable_run_verdict","project_scope","replay_safe"]`
- **Goal:** Materialize scoped flaky trends, verified repair outcomes, reviewed failure clusters and model cards. Reuse the existing knowledge lake only for permitted summaries. Require lineage, expiry and revocation. Test that corrected labels invalidate derived data and do not change prior build verdicts, leak across projects or train on predictions.
- **Circuit Breaker:** Max Fix Attempts: 2 | Stop on scope drift, missing evidence or authority.
- **Rollback Hook:** `git stash push --include-untracked -m qa-roadmap-M32 -- tools/orchestration/qa_knowledge.py tools/orchestration/qa_sync.py tests/orchestration/test_qa_knowledge.py`
- **Pass Gate:** `python -m pytest -q tests/orchestration/test_qa_knowledge.py`

### Milestone 33: v7.6.0 — Publish the Shared QA Intelligence CLI contract
- **Node ID:** `M33` | **depends_on:** `[M32]`
- **Compute Tier:** `[Model: Reasoning | Thinking: High]`
- **Files Modified (Max 3):** `tools/core/cli_specs.json`, `tools/tools_schema.json`, `tests/core/test_cli_dx_namespaces.py`
- **Write Set:** `['tools/core/cli_specs.json','tools/tools_schema.json','tests/core/test_cli_dx_namespaces.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract":"KnowledgeView"}]`
  - **produces:** `[{"contract":"Cli76","fields":{"version":"str","schema_ok":"bool"}}]`
  - **invariants:** `["immutable_run_verdict","project_scope","replay_safe"]`
- **Goal:** Refresh the qa registry, generate the CLI schema and test help, JSON, invalid arguments and the shipped Shared QA Intelligence commands through the Node entry point. Retain the existing core namespace and stable defaults. Check exact flag parity, package inclusion and compatibility with all older examples.
- **Circuit Breaker:** Max Fix Attempts: 2 | Stop on scope drift, missing evidence or authority.
- **Rollback Hook:** `git stash push --include-untracked -m qa-roadmap-M33 -- tools/core/cli_specs.json tools/tools_schema.json tests/core/test_cli_dx_namespaces.py`
- **Pass Gate:** `python -m pytest -q tests/core/test_cli_dx_namespaces.py tests/orchestration/test_qa_interfaces.py`

### Milestone 34: v7.6.0 — Document and verify Shared QA Intelligence
- **Node ID:** `M34` | **depends_on:** `[M33]`
- **Compute Tier:** `[Model: Reasoning | Thinking: High]`
- **Files Modified (Max 3):** `docs/guides/QA_WORKFLOW.en.md`, `docs/guides/QA_WORKFLOW.vi.md`, `tests/report/test_docs_site_generator.py`
- **Write Set:** `['docs/guides/QA_WORKFLOW.en.md','docs/guides/QA_WORKFLOW.vi.md','tests/report/test_docs_site_generator.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract":"Cli76"}]`
  - **produces:** `[{"contract":"Guide76","fields":{"version":"str","examples":"int"}}]`
  - **invariants:** `["immutable_run_verdict","project_scope","replay_safe"]`
- **Goal:** Update both workflow guides for Shared QA Intelligence with the entry point, preconditions, a working example, one denied case, evidence interpretation and recovery. Verify examples against the current CLI and include their links in the generated documentation test. Record the release acceptance evidence before starting the next increment.
- **Circuit Breaker:** Max Fix Attempts: 2 | Stop on scope drift, missing evidence or authority.
- **Rollback Hook:** `git stash push --include-untracked -m qa-roadmap-M34 -- docs/guides/QA_WORKFLOW.en.md docs/guides/QA_WORKFLOW.vi.md tests/report/test_docs_site_generator.py`
- **Pass Gate:** `python -m pytest -q tests/report/test_docs_site_generator.py tests/core/test_cli_dx_namespaces.py`

### Milestone 35: v7.7.0 — Build read-only quality projections
- **Node ID:** `M35` | **depends_on:** `[M34, M4, M11, M15, M26, M31]`
- **Compute Tier:** `[Model: Reasoning | Thinking: High]`
- **Files Modified (Max 3):** `tools/orchestration/qa_view.py`, `tests/orchestration/test_qa_view.py`
- **Write Set:** `['tools/orchestration/qa_view.py','tests/orchestration/test_qa_view.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract":"Guide76"},{"contract":"Stability"},{"contract":"RiskOrder"},{"contract":"Diagnosis"},{"contract":"RunBundle"},{"contract":"ReplicaState"}]`
  - **produces:** `[{"contract":"QualityView","fields":{"project":"str","watermark":"str","incomplete":"int","stale":"bool"}}]`
  - **invariants:** `["immutable_run_verdict","project_scope","replay_safe"]`
- **Goal:** Define versioned team queries by project, build, branch, engine and time range. Include case timelines, failure clusters, duration trends, risk calibration, flaky denominators, repair outcomes, release readiness and later issue references. Keep unknowns visible. Reconcile counts against raw authorized fixtures after replay and deletion.
- **Circuit Breaker:** Max Fix Attempts: 2 | Stop on scope drift, missing evidence or authority.
- **Rollback Hook:** `git stash push --include-untracked -m qa-roadmap-M35 -- tools/orchestration/qa_view.py tests/orchestration/test_qa_view.py`
- **Pass Gate:** `python -m pytest -q tests/orchestration/test_qa_view.py`

### Milestone 36: v7.7.0 — Deliver the dashboard
- **Node ID:** `M36` | **depends_on:** `[M35, M31]`
- **Compute Tier:** `[Model: Reasoning | Thinking: High]`
- **Files Modified (Max 3):** `tools/dashboard/serve_dashboard.py`, `tools/orchestration/qa_routes.py`, `tests/orchestration/test_qa_dash.py`
- **Write Set:** `['tools/dashboard/serve_dashboard.py','tools/orchestration/qa_routes.py','tests/orchestration/test_qa_dash.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract":"QualityView"},{"contract":"ReplicaState"}]`
  - **produces:** `[{"contract":"DashboardResult","fields":{"watermark":"str","authorized":"bool","case_count":"int"}}]`
  - **invariants:** `["immutable_run_verdict","project_scope","replay_safe"]`
- **Goal:** Integrate the QA view with the current dashboard via an authenticated scoped read endpoint and qa dashboard. Link run to case to redacted evidence, then issue and decision when available. Verify keyboard navigation, small screens, pagination, escaping, no cross-project leakage, stale banner and local offline mode. No write actions via dashboard or MCP.
- **Circuit Breaker:** Max Fix Attempts: 2 | Stop on scope drift, missing evidence or authority.
- **Rollback Hook:** `git stash push --include-untracked -m qa-roadmap-M36 -- tools/dashboard/serve_dashboard.py tools/orchestration/qa_routes.py tests/orchestration/test_qa_dash.py`
- **Pass Gate:** `python -m pytest -q tests/orchestration/test_qa_dash.py`

### Milestone 37: v7.7.0 — Verify team dashboard end to end
- **Node ID:** `M37` | **depends_on:** `[M36]`
- **Compute Tier:** `[Model: Reasoning | Thinking: High]`
- **Files Modified (Max 3):** `tests/context/test_qa_dashboard_browser.py`, `tests/orchestration/test_qa_dash.py`
- **Write Set:** `['tests/context/test_qa_dashboard_browser.py','tests/orchestration/test_qa_dash.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract":"DashboardResult"}]`
  - **produces:** `[{"contract":"DashboardProbe","fields":{"accounts":"int","pages":"int","accessible":"bool"}}]`
  - **invariants:** `["immutable_run_verdict","project_scope","replay_safe"]`
- **Goal:** Use a real browser and isolated synthetic identities on the approved dashboard fixture. Check filters, deep link access after revocation, keyboard order and narrow viewport. Compare aggregate numbers and individual histories to scoped data. Probe delayed sync and untrusted labels without requiring external services.
- **Circuit Breaker:** Max Fix Attempts: 2 | Stop on scope drift, missing evidence or authority.
- **Rollback Hook:** `git stash push --include-untracked -m qa-roadmap-M37 -- tests/context/test_qa_dashboard_browser.py tests/orchestration/test_qa_dash.py`
- **Pass Gate:** `python -m pytest -q tests/context/test_qa_dashboard_browser.py tests/orchestration/test_qa_dash.py`

### Milestone 38: v7.7.0 — Publish the Quality Command Center CLI contract
- **Node ID:** `M38` | **depends_on:** `[M37]`
- **Compute Tier:** `[Model: Reasoning | Thinking: High]`
- **Files Modified (Max 3):** `tools/core/cli_specs.json`, `tools/tools_schema.json`, `tests/core/test_cli_dx_namespaces.py`
- **Write Set:** `['tools/core/cli_specs.json','tools/tools_schema.json','tests/core/test_cli_dx_namespaces.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract":"DashboardProbe"}]`
  - **produces:** `[{"contract":"Cli77","fields":{"version":"str","schema_ok":"bool"}}]`
  - **invariants:** `["immutable_run_verdict","project_scope","replay_safe"]`
- **Goal:** Refresh the qa registry, generate the CLI schema and test help, JSON, invalid arguments and the shipped Quality Command Center commands through the Node entry point. Retain the existing core namespace and stable defaults. Check exact flag parity, package inclusion and compatibility with all older examples.
- **Circuit Breaker:** Max Fix Attempts: 2 | Stop on scope drift, missing evidence or authority.
- **Rollback Hook:** `git stash push --include-untracked -m qa-roadmap-M38 -- tools/core/cli_specs.json tools/tools_schema.json tests/core/test_cli_dx_namespaces.py`
- **Pass Gate:** `python -m pytest -q tests/core/test_cli_dx_namespaces.py tests/orchestration/test_qa_interfaces.py`

### Milestone 39: v7.7.0 — Document and verify Quality Command Center
- **Node ID:** `M39` | **depends_on:** `[M38]`
- **Compute Tier:** `[Model: Reasoning | Thinking: High]`
- **Files Modified (Max 3):** `docs/guides/QA_WORKFLOW.en.md`, `docs/guides/QA_WORKFLOW.vi.md`, `tests/report/test_docs_site_generator.py`
- **Write Set:** `['docs/guides/QA_WORKFLOW.en.md','docs/guides/QA_WORKFLOW.vi.md','tests/report/test_docs_site_generator.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract":"Cli77"}]`
  - **produces:** `[{"contract":"Guide77","fields":{"version":"str","examples":"int"}}]`
  - **invariants:** `["immutable_run_verdict","project_scope","replay_safe"]`
- **Goal:** Update both workflow guides for Quality Command Center with the entry point, preconditions, a working example, one denied case, evidence interpretation and recovery. Verify examples against the current CLI and include their links in the generated documentation test. Record the release acceptance evidence before starting the next increment.
- **Circuit Breaker:** Max Fix Attempts: 2 | Stop on scope drift, missing evidence or authority.
- **Rollback Hook:** `git stash push --include-untracked -m qa-roadmap-M39 -- docs/guides/QA_WORKFLOW.en.md docs/guides/QA_WORKFLOW.vi.md tests/report/test_docs_site_generator.py`
- **Pass Gate:** `python -m pytest -q tests/report/test_docs_site_generator.py tests/core/test_cli_dx_namespaces.py`

### Milestone 40: v7.8.0 — Deduplicate Jira creation by occurrence group
- **Node ID:** `M40` | **depends_on:** `[M39, M15, M16, M31]`
- **Compute Tier:** `[Model: Reasoning | Thinking: High]`
- **Files Modified (Max 3):** `tools/orchestration/qa_issues.py`, `tests/orchestration/test_qa_issues.py`
- **Write Set:** `['tools/orchestration/qa_issues.py','tests/orchestration/test_qa_issues.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract":"Guide77"},{"contract":"Diagnosis"},{"contract":"Triage"},{"contract":"ReplicaState"}]`
  - **produces:** `[{"contract":"IssueLink","fields":{"fingerprint":"str","issue_key":"str | None","state":"str"}}]`
  - **invariants:** `["immutable_run_verdict","project_scope","replay_safe"]`
- **Goal:** Reuse JiraClient with project-specific field mapping and a durable outbox. Only promote policy-eligible product defects. Search or reconcile by external correlation token after ambiguous timeouts. Serialize concurrent creates and stop for reconciliation if the remote result cannot be proven. Test sandbox payloads, retry throttling, revoked credentials and redacted evidence references.
- **Circuit Breaker:** Max Fix Attempts: 2 | Stop on scope drift, missing evidence or authority.
- **Rollback Hook:** `git stash push --include-untracked -m qa-roadmap-M40 -- tools/orchestration/qa_issues.py tests/orchestration/test_qa_issues.py`
- **Pass Gate:** `python -m pytest -q tests/orchestration/test_qa_issues.py`

### Milestone 41: v7.8.0 — Synchronize transitions and retest
- **Node ID:** `M41` | **depends_on:** `[M40, M26, M35]`
- **Compute Tier:** `[Model: Reasoning | Thinking: High]`
- **Files Modified (Max 3):** `tools/orchestration/qa_lifecycle.py`, `tools/orchestration/qa_routes.py`, `tests/orchestration/test_qa_lifecycle.py`
- **Write Set:** `['tools/orchestration/qa_lifecycle.py','tools/orchestration/qa_routes.py','tests/orchestration/test_qa_lifecycle.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract":"IssueLink"},{"contract":"RunBundle"},{"contract":"QualityView"}]`
  - **produces:** `[{"contract":"RetestReceipt","fields":{"issue_key":"str","fix_sha":"str","run_id":"str","outcome":"str"}}]`
  - **invariants:** `["immutable_run_verdict","project_scope","replay_safe"]`
- **Goal:** Add qa defects sync and hook processing with authenticated events or bounded polling. Map tenant-specific transitions, suppress echoes, deduplicate event IDs and read back state. On ready for QA, pin fix SHA and retest impacted cases. Close only with complete passing evidence under policy, reopen on reproduced failure and keep blocked for review. Verify out-of-order events and manual overrides.
- **Circuit Breaker:** Max Fix Attempts: 2 | Stop on scope drift, missing evidence or authority.
- **Rollback Hook:** `git stash push --include-untracked -m qa-roadmap-M41 -- tools/orchestration/qa_lifecycle.py tools/orchestration/qa_routes.py tests/orchestration/test_qa_lifecycle.py`
- **Pass Gate:** `python -m pytest -q tests/orchestration/test_qa_lifecycle.py`

### Milestone 42: v7.8.0 — Publish the Defect Lifecycle Automation CLI contract
- **Node ID:** `M42` | **depends_on:** `[M41]`
- **Compute Tier:** `[Model: Reasoning | Thinking: High]`
- **Files Modified (Max 3):** `tools/core/cli_specs.json`, `tools/tools_schema.json`, `tests/core/test_cli_dx_namespaces.py`
- **Write Set:** `['tools/core/cli_specs.json','tools/tools_schema.json','tests/core/test_cli_dx_namespaces.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract":"RetestReceipt"}]`
  - **produces:** `[{"contract":"Cli78","fields":{"version":"str","schema_ok":"bool"}}]`
  - **invariants:** `["immutable_run_verdict","project_scope","replay_safe"]`
- **Goal:** Refresh the qa registry, generate the CLI schema and test help, JSON, invalid arguments and the shipped Defect Lifecycle Automation commands through the Node entry point. Retain the existing core namespace and stable defaults. Check exact flag parity, package inclusion and compatibility with all older examples.
- **Circuit Breaker:** Max Fix Attempts: 2 | Stop on scope drift, missing evidence or authority.
- **Rollback Hook:** `git stash push --include-untracked -m qa-roadmap-M42 -- tools/core/cli_specs.json tools/tools_schema.json tests/core/test_cli_dx_namespaces.py`
- **Pass Gate:** `python -m pytest -q tests/core/test_cli_dx_namespaces.py tests/orchestration/test_qa_interfaces.py`

### Milestone 43: v7.8.0 — Document and verify Defect Lifecycle Automation
- **Node ID:** `M43` | **depends_on:** `[M42]`
- **Compute Tier:** `[Model: Reasoning | Thinking: High]`
- **Files Modified (Max 3):** `docs/guides/QA_WORKFLOW.en.md`, `docs/guides/QA_WORKFLOW.vi.md`, `tests/report/test_docs_site_generator.py`
- **Write Set:** `['docs/guides/QA_WORKFLOW.en.md','docs/guides/QA_WORKFLOW.vi.md','tests/report/test_docs_site_generator.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract":"Cli78"}]`
  - **produces:** `[{"contract":"Guide78","fields":{"version":"str","examples":"int"}}]`
  - **invariants:** `["immutable_run_verdict","project_scope","replay_safe"]`
- **Goal:** Update both workflow guides for Defect Lifecycle Automation with the entry point, preconditions, a working example, one denied case, evidence interpretation and recovery. Verify examples against the current CLI and include their links in the generated documentation test. Record the release acceptance evidence before starting the next increment.
- **Circuit Breaker:** Max Fix Attempts: 2 | Stop on scope drift, missing evidence or authority.
- **Rollback Hook:** `git stash push --include-untracked -m qa-roadmap-M43 -- docs/guides/QA_WORKFLOW.en.md docs/guides/QA_WORKFLOW.vi.md tests/report/test_docs_site_generator.py`
- **Pass Gate:** `python -m pytest -q tests/report/test_docs_site_generator.py tests/core/test_cli_dx_namespaces.py`

### Milestone 44: v7.9.0 — Sanitize production incidents
- **Node ID:** `M44` | **depends_on:** `[M43, M40]`
- **Compute Tier:** `[Model: Reasoning | Thinking: High]`
- **Files Modified (Max 3):** `tools/orchestration/qa_incidents.py`, `tests/orchestration/test_qa_incidents.py`
- **Write Set:** `['tools/orchestration/qa_incidents.py','tests/orchestration/test_qa_incidents.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract":"Guide78"},{"contract":"IssueLink"}]`
  - **produces:** `[{"contract":"Incident","fields":{"incident_id":"str","build":"str","contract_id":"str","signature":"str"}}]`
  - **invariants:** `["immutable_run_verdict","project_scope","replay_safe"]`
- **Goal:** Import an approved incident export or authorized connector into an isolated sanitizer. Normalize traces to allowlisted operations, observed outcome class and build. Correlate the issue or ask for expected behavior. Replace customer values with synthetic fixtures. Reject unknown fields, credentials, oversized payloads and executable text. No direct production replay.
- **Circuit Breaker:** Max Fix Attempts: 2 | Stop on scope drift, missing evidence or authority.
- **Rollback Hook:** `git stash push --include-untracked -m qa-roadmap-M44 -- tools/orchestration/qa_incidents.py tests/orchestration/test_qa_incidents.py`
- **Pass Gate:** `python -m pytest -q tests/orchestration/test_qa_incidents.py`

### Milestone 45: v7.9.0 — Generate and validate regression tests
- **Node ID:** `M45` | **depends_on:** `[M44, M1, M20]`
- **Compute Tier:** `[Model: Reasoning | Thinking: High]`
- **Files Modified (Max 3):** `tools/orchestration/qa_regression.py`, `tests/orchestration/test_qa_regression.py`
- **Write Set:** `['tools/orchestration/qa_regression.py','tests/orchestration/test_qa_regression.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract":"Incident"},{"contract":"CaseKey"},{"contract":"RepairTrial"}]`
  - **produces:** `[{"contract":"RegressionProof","fields":{"incident_id":"str","case_id":"str","red_sha":"str","green_sha":"str"}}]`
  - **invariants:** `["immutable_run_verdict","project_scope","replay_safe"]`
- **Goal:** Map supported API and UI incident patterns to deterministic pytest or Playwright templates and existing page methods. Require an independent oracle and bounded fixtures. Reproduce on a known-bad snapshot and pass on the fixed snapshot. Check mutation sensitivity, cleanup and duplicate detection. Unsupported incidents produce an explicit evidence gap.
- **Circuit Breaker:** Max Fix Attempts: 2 | Stop on scope drift, missing evidence or authority.
- **Rollback Hook:** `git stash push --include-untracked -m qa-roadmap-M45 -- tools/orchestration/qa_regression.py tests/orchestration/test_qa_regression.py`
- **Pass Gate:** `python -m pytest -q tests/orchestration/test_qa_regression.py`

### Milestone 46: v7.9.0 — Publish verified regression proposals
- **Node ID:** `M46` | **depends_on:** `[M45, M21, M35]`
- **Compute Tier:** `[Model: Reasoning | Thinking: High]`
- **Files Modified (Max 3):** `tools/orchestration/qa_proposal.py`, `tools/orchestration/qa_routes.py`, `tests/orchestration/test_qa_regression.py`
- **Write Set:** `['tools/orchestration/qa_proposal.py','tools/orchestration/qa_routes.py','tests/orchestration/test_qa_regression.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract":"RegressionProof"},{"contract":"Proposal"},{"contract":"QualityView"}]`
  - **produces:** `[{"contract":"CoverageLink","fields":{"incident_id":"str","draft_url":"str | None","merged_case":"str | None"}}]`
  - **invariants:** `["immutable_run_verdict","project_scope","replay_safe"]`
- **Goal:** Wire qa incident to the reviewed draft workflow. Attach only sanitized lineage and proof. Check that missing snapshots, unclear expected results, duplicates and flaky reproductions cannot generate an eligible draft. Update the dashboard and case-impact index only after reviewed merge. Retain a manual path when no connector is configured.
- **Circuit Breaker:** Max Fix Attempts: 2 | Stop on scope drift, missing evidence or authority.
- **Rollback Hook:** `git stash push --include-untracked -m qa-roadmap-M46 -- tools/orchestration/qa_proposal.py tools/orchestration/qa_routes.py tests/orchestration/test_qa_regression.py`
- **Pass Gate:** `python -m pytest -q tests/orchestration/test_qa_regression.py`

### Milestone 47: v7.9.0 — Publish the Production Learning CLI contract
- **Node ID:** `M47` | **depends_on:** `[M46]`
- **Compute Tier:** `[Model: Reasoning | Thinking: High]`
- **Files Modified (Max 3):** `tools/core/cli_specs.json`, `tools/tools_schema.json`, `tests/core/test_cli_dx_namespaces.py`
- **Write Set:** `['tools/core/cli_specs.json','tools/tools_schema.json','tests/core/test_cli_dx_namespaces.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract":"CoverageLink"}]`
  - **produces:** `[{"contract":"Cli79","fields":{"version":"str","schema_ok":"bool"}}]`
  - **invariants:** `["immutable_run_verdict","project_scope","replay_safe"]`
- **Goal:** Refresh the qa registry, generate the CLI schema and test help, JSON, invalid arguments and the shipped Production Learning commands through the Node entry point. Retain the existing core namespace and stable defaults. Check exact flag parity, package inclusion and compatibility with all older examples.
- **Circuit Breaker:** Max Fix Attempts: 2 | Stop on scope drift, missing evidence or authority.
- **Rollback Hook:** `git stash push --include-untracked -m qa-roadmap-M47 -- tools/core/cli_specs.json tools/tools_schema.json tests/core/test_cli_dx_namespaces.py`
- **Pass Gate:** `python -m pytest -q tests/core/test_cli_dx_namespaces.py tests/orchestration/test_qa_interfaces.py`

### Milestone 48: v7.9.0 — Document and verify Production Learning
- **Node ID:** `M48` | **depends_on:** `[M47]`
- **Compute Tier:** `[Model: Reasoning | Thinking: High]`
- **Files Modified (Max 3):** `docs/guides/QA_WORKFLOW.en.md`, `docs/guides/QA_WORKFLOW.vi.md`, `tests/report/test_docs_site_generator.py`
- **Write Set:** `['docs/guides/QA_WORKFLOW.en.md','docs/guides/QA_WORKFLOW.vi.md','tests/report/test_docs_site_generator.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract":"Cli79"}]`
  - **produces:** `[{"contract":"Guide79","fields":{"version":"str","examples":"int"}}]`
  - **invariants:** `["immutable_run_verdict","project_scope","replay_safe"]`
- **Goal:** Update both workflow guides for Production Learning with the entry point, preconditions, a working example, one denied case, evidence interpretation and recovery. Verify examples against the current CLI and include their links in the generated documentation test. Record the release acceptance evidence before starting the next increment.
- **Circuit Breaker:** Max Fix Attempts: 2 | Stop on scope drift, missing evidence or authority.
- **Rollback Hook:** `git stash push --include-untracked -m qa-roadmap-M48 -- docs/guides/QA_WORKFLOW.en.md docs/guides/QA_WORKFLOW.vi.md tests/report/test_docs_site_generator.py`
- **Pass Gate:** `python -m pytest -q tests/report/test_docs_site_generator.py tests/core/test_cli_dx_namespaces.py`

### Milestone 49: v8.0.0 — Evaluate release policy per artifact
- **Node ID:** `M49` | **depends_on:** `[M48, M26, M31, M35, M41]`
- **Compute Tier:** `[Model: Reasoning | Thinking: High]`
- **Files Modified (Max 3):** `tools/orchestration/qa_policy.py`, `tests/orchestration/test_qa_policy.py`
- **Write Set:** `['tools/orchestration/qa_policy.py','tests/orchestration/test_qa_policy.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract":"Guide79"},{"contract":"RunBundle"},{"contract":"ReplicaState"},{"contract":"QualityView"},{"contract":"RetestReceipt"}]`
  - **produces:** `[{"contract":"Decision","fields":{"build_sha":"str","policy_hash":"str","outcome":"str","reasons":"tuple[str, ...]"}}]`
  - **invariants:** `["immutable_run_verdict","project_scope","replay_safe"]`
- **Goal:** Adapt the existing policy_pack and release evidence readers. Define a versioned policy for required environments, critical cases, trustworthy complete evidence, severe unresolved issues, approved exceptions and freshness. Evaluate deterministically with replayable reasons and links. Bind decision to source, artifact digest, target, policy and attempt. Prove blocked, rejected and eligible paths including stale or tampered evidence and attempted overrides.
- **Circuit Breaker:** Max Fix Attempts: 2 | Stop on scope drift, missing evidence or authority.
- **Rollback Hook:** `git stash push --include-untracked -m qa-roadmap-M49 -- tools/orchestration/qa_policy.py tests/orchestration/test_qa_policy.py`
- **Pass Gate:** `python -m pytest -q tests/orchestration/test_qa_policy.py`

### Milestone 50: v8.0.0 — Orchestrate the closed loop
- **Node ID:** `M50` | **depends_on:** `[M49, M11, M16, M21, M26, M41, M46]`
- **Compute Tier:** `[Model: Reasoning | Thinking: High]`
- **Files Modified (Max 3):** `tools/orchestration/qa_cycle.py`, `tools/orchestration/qa_routes.py`, `tests/orchestration/test_qa_cycle.py`
- **Write Set:** `['tools/orchestration/qa_cycle.py','tools/orchestration/qa_routes.py','tests/orchestration/test_qa_cycle.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract":"Decision"},{"contract":"RiskOrder"},{"contract":"Triage"},{"contract":"Proposal"},{"contract":"RunBundle"},{"contract":"RetestReceipt"},{"contract":"CoverageLink"}]`
  - **produces:** `[{"contract":"Cycle","fields":{"cycle_id":"str","state":"str","cursor":"str","decision":"str"}}]`
  - **invariants:** `["immutable_run_verdict","project_scope","replay_safe"]`
- **Goal:** Compose plan, execution, review, optional remediation, issue tracking, regression proof and re-evaluation in qa cycle and qa gate. Persist transitions and resume safely across restarts. Enforce explicit budgets and privileges. Stop loops on repeat failure, never promote a draft, and require fresh evidence for the candidate under review.
- **Circuit Breaker:** Max Fix Attempts: 2 | Stop on scope drift, missing evidence or authority.
- **Rollback Hook:** `git stash push --include-untracked -m qa-roadmap-M50 -- tools/orchestration/qa_cycle.py tools/orchestration/qa_routes.py tests/orchestration/test_qa_cycle.py`
- **Pass Gate:** `python -m pytest -q tests/orchestration/test_qa_cycle.py`

### Node M50A: v8.0.0 — Evaluate /ship eligibility with the release policy
- **Node ID:** `M50A` | **depends_on:** `[M50, M49, M5A, M16B, M27A]`
- **Compute Tier:** `[Model: Reasoning | Thinking: High]`
- **Files Modified (Max 3):** `tools/orchestration/workflow_cli.py`, `tests/orchestration/test_qa_workflow_ship.py`
- **Write Set:** `['tools/orchestration/workflow_cli.py', 'tests/orchestration/test_qa_workflow_ship.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract":"Cycle"},{"contract":"Decision"},{"contract":"WorkflowEvidence"},{"contract":"ReviewAttachment"},{"contract":"TeamEvidence"}]`
  - **produces:** `[{"contract":"ShipEligibility","fields":{"decision_id":"str","candidate_digest":"str","outcome":"str","reasons":"tuple[str,...]"}}]`
  - **invariants:** `["project_scope","preserve_verdict","no_implicit_execution","replay_safe"]`
- **Goal:** Consume M49 through the same policy evaluator as qa gate. Bind /ship readiness to candidate, artifact, target, policy, attempt and audited history. Keep human approval, existing review receipts, required verification and release.yml controls independent. HOLD or DENY stops readiness and preserves diagnostic evidence before cleanup. ALLOW records eligibility only.
- **Acceptance:** Use fake destinations for matching ALLOW, confirmed failure, stale receipt, incomplete shard and missing review approval. Require consistent decisions across /ship and CI for identical policy inputs, no publishing side effect and no cleanup when blocked.
- **Circuit Breaker:** Max Fix Attempts: 2 | Stop on scope drift, missing evidence or authority.
- **Rollback Hook:** `git stash push --include-untracked -m qa-roadmap-M50A -- tools/orchestration/workflow_cli.py tests/orchestration/test_qa_workflow_ship.py`
- **Pass Gate:** `python -m pytest -q tests/orchestration/test_qa_workflow_ship.py tests/orchestration/test_workflow_cli_commands.py`

### Milestone 51: v8.0.0 — Rehearse CI decisions without publishing
- **Node ID:** `M51` | **depends_on:** `[M50A, M50, M49]`
- **Compute Tier:** `[Model: Reasoning | Thinking: High]`
- **Files Modified (Max 3):** `.github/workflows/ci_quality_gates.yml`, `.github/workflows/_reusable_verify_suite.yml`, `tests/design/test_qa_release_policy.py`
- **Write Set:** `['.github/workflows/ci_quality_gates.yml','.github/workflows/_reusable_verify_suite.yml','tests/design/test_qa_release_policy.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract":"ShipEligibility"},{"contract":"Cycle"},{"contract":"Decision"}]`
  - **produces:** `[{"contract":"GateReceipt","fields":{"attempt":"str","expected":"str","observed":"str","matched":"bool"}}]`
  - **invariants:** `["immutable_run_verdict","project_scope","replay_safe"]`
- **Goal:** Run the candidate policy in shadow on representative push, PR and release rehearsals. Compare against manual sign-off and historical rejected builds. Verify forks receive no secrets, evidence bundles are bound to the right source, and a missing artifact cannot produce a positive receipt. Rehearse denied and unavailable outcomes with fake destinations.
- **Circuit Breaker:** Max Fix Attempts: 2 | Stop on scope drift, missing evidence or authority.
- **Rollback Hook:** `git stash push --include-untracked -m qa-roadmap-M51 -- .github/workflows/ci_quality_gates.yml .github/workflows/_reusable_verify_suite.yml tests/design/test_qa_release_policy.py`
- **Pass Gate:** `python -m pytest -q tests/design/test_qa_release_policy.py`

### Milestone 52: v8.0.0 — Enforce the decision before fan-out
- **Node ID:** `M52` | **depends_on:** `[M51, M49]`
- **Compute Tier:** `[Model: Reasoning | Thinking: High]`
- **Files Modified (Max 3):** `.github/workflows/release.yml`, `tests/design/test_qa_release_policy.py`
- **Write Set:** `['.github/workflows/release.yml','tests/design/test_qa_release_policy.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract":"GateReceipt"},{"contract":"Decision"}]`
  - **produces:** `[{"contract":"ReleaseReceipt","fields":{"decision_id":"str","destination":"str","allowed":"bool"}}]`
  - **invariants:** `["immutable_run_verdict","project_scope","replay_safe"]`
- **Goal:** Bind release.yml to one verified decision per candidate and target set. Cover tag and dispatch, combined and single-channel paths, binaries, Docker, GitHub release and Homebrew. Test permissions, reruns and stale approvals with fake publish jobs. Preserve existing manual authorization and independent checks. A failed integration holds publication.
- **Circuit Breaker:** Max Fix Attempts: 2 | Stop on scope drift, missing evidence or authority.
- **Rollback Hook:** `git stash push --include-untracked -m qa-roadmap-M52 -- .github/workflows/release.yml tests/design/test_qa_release_policy.py`
- **Pass Gate:** `python -m pytest -q tests/design/test_qa_release_policy.py`

### Milestone 53: v8.0.0 — Publish the Autonomous Quality Engineering CLI contract
- **Node ID:** `M53` | **depends_on:** `[M52]`
- **Compute Tier:** `[Model: Reasoning | Thinking: High]`
- **Files Modified (Max 3):** `tools/core/cli_specs.json`, `tools/tools_schema.json`, `tests/core/test_cli_dx_namespaces.py`
- **Write Set:** `['tools/core/cli_specs.json','tools/tools_schema.json','tests/core/test_cli_dx_namespaces.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract":"ReleaseReceipt"}]`
  - **produces:** `[{"contract":"Cli80","fields":{"version":"str","schema_ok":"bool"}}]`
  - **invariants:** `["immutable_run_verdict","project_scope","replay_safe"]`
- **Goal:** Refresh the qa registry, generate the CLI schema and test help, JSON, invalid arguments and the shipped Autonomous Quality Engineering commands through the Node entry point. Retain the existing core namespace and stable defaults. Check exact flag parity, package inclusion and compatibility with all older examples.
- **Circuit Breaker:** Max Fix Attempts: 2 | Stop on scope drift, missing evidence or authority.
- **Rollback Hook:** `git stash push --include-untracked -m qa-roadmap-M53 -- tools/core/cli_specs.json tools/tools_schema.json tests/core/test_cli_dx_namespaces.py`
- **Pass Gate:** `python -m pytest -q tests/core/test_cli_dx_namespaces.py tests/orchestration/test_qa_interfaces.py`

### Milestone 54: v8.0.0 — Document and verify Autonomous Quality Engineering
- **Node ID:** `M54` | **depends_on:** `[M53]`
- **Compute Tier:** `[Model: Reasoning | Thinking: High]`
- **Files Modified (Max 3):** `docs/guides/QA_WORKFLOW.en.md`, `docs/guides/QA_WORKFLOW.vi.md`, `tests/report/test_docs_site_generator.py`
- **Write Set:** `['docs/guides/QA_WORKFLOW.en.md','docs/guides/QA_WORKFLOW.vi.md','tests/report/test_docs_site_generator.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract":"Cli80"}]`
  - **produces:** `[{"contract":"Guide80","fields":{"version":"str","examples":"int"}}]`
  - **invariants:** `["immutable_run_verdict","project_scope","replay_safe"]`
- **Goal:** Update both workflow guides for Autonomous Quality Engineering with the entry point, preconditions, a working example, one denied case, evidence interpretation and recovery. Verify examples against the current CLI and include their links in the generated documentation test. Record the release acceptance evidence before starting the next increment.
- **Circuit Breaker:** Max Fix Attempts: 2 | Stop on scope drift, missing evidence or authority.
- **Rollback Hook:** `git stash push --include-untracked -m qa-roadmap-M54 -- docs/guides/QA_WORKFLOW.en.md docs/guides/QA_WORKFLOW.vi.md tests/report/test_docs_site_generator.py`
- **Pass Gate:** `python -m pytest -q tests/report/test_docs_site_generator.py tests/core/test_cli_dx_namespaces.py`

### Milestone 55: v8.1.0 — Define editable harness surface and immutable boundaries
- **Node ID:** `M55` | **depends_on:** `[M54]`
- **Compute Tier:** `[Model: Reasoning | Thinking: High]`
- **Files Modified (Max 3):** `docs/adr/ADR-0085-recursive-harness-evolution-boundaries.md`, `tools/harness/surface.py`, `tests/harness/test_surface.py`
- **Write Set:** `['docs/adr/ADR-0085-recursive-harness-evolution-boundaries.md','tools/harness/surface.py','tests/harness/test_surface.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract":"Guide80"}]`
  - **produces:** `[{"contract":"HarnessSurface","fields":{"name":"str","always_on_max":"int","immutable_paths":"tuple[str, ...]","mean_line_jaccard":"float"}}]`
  - **invariants:** `["immutable_core_guard","mit_clean_room","project_scope"]`
- **Goal:** Record ADR-0085 codifying MIT clean-room rules and immutable exclusions (`author_integrity.py`, `verify_all.py`, `qa_policy.py`, `AGENTS.md` §0–§1.1). Implement `SurfaceSpec` with omitted-is-inherited read/write, always-on character cap, skill frontmatter and verbatim trigger checks (`autotrigger`), script reference closure, path-traversal rejection, and pairwise line-Jaccard `diversity()`. Prove oversized always-on text, untriggered skills, missing scripts, traversal paths and edits to immutable files are rejected.
- **Circuit Breaker:** Max Fix Attempts: 2 | Stop on scope drift, missing evidence or authority.
- **Rollback Hook:** `git stash push --include-untracked -m qa-roadmap-M55 -- docs/adr/ADR-0085-recursive-harness-evolution-boundaries.md tools/harness/surface.py tests/harness/test_surface.py`
- **Pass Gate:** `python -m pytest -q tests/harness/test_surface.py`

### Milestone 56: v8.1.0 — Add SHA-256 run identity and cross-platform file locking
- **Node ID:** `M56` | **depends_on:** `[M55]`
- **Compute Tier:** `[Model: Flash | Thinking: Medium]`
- **Files Modified (Max 3):** `tools/harness/runmark.py`, `tests/harness/test_runmark.py`
- **Write Set:** `['tools/harness/runmark.py','tests/harness/test_runmark.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract":"HarnessSurface"}]`
  - **produces:** `[{"contract":"RunIdentity","fields":{"run_id":"str","harness_sha256":"str","inputs_sha256":"str","policy_hash":"str"}}]`
  - **invariants:** `["cross_platform_lock","sha256_integrity","replay_safe"]`
- **Goal:** Upgrade content fingerprinting to full SHA-256 covering harness tree bytes, task prompt/inputs and active policy hash, writing atomic completion markers with cache-reuse mismatch explanations. Replace POSIX-only `fcntl` with a portable lock helper supporting `fcntl` on POSIX and `msvcrt` fallback on Windows. Prove stale harness, changed inputs, changed policy hash and corrupt marker all invalidate reuse cleanly.
- **Circuit Breaker:** Max Fix Attempts: 2 | Stop on scope drift, missing evidence or authority.
- **Rollback Hook:** `git stash push --include-untracked -m qa-roadmap-M56 -- tools/harness/runmark.py tests/harness/test_runmark.py`
- **Pass Gate:** `python -m pytest -q tests/harness/test_runmark.py`

### Milestone 57: v8.1.0 — Centralize credential scrubbing and short-path worker isolation
- **Node ID:** `M57` | **depends_on:** `[M56]`
- **Compute Tier:** `[Model: Flash | Thinking: Medium]`
- **Files Modified (Max 3):** `tools/harness/env_scrubber.py`, `tests/harness/test_env_scrubber.py`
- **Write Set:** `['tools/harness/env_scrubber.py','tests/harness/test_env_scrubber.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract":"RunIdentity"}]`
  - **produces:** `[{"contract":"ScrubbedEnv","fields":{"kept_keys":"tuple[str, ...]","removed_count":"int","sandbox_tmpdir":"str"}}]`
  - **invariants:** `["zero_secret_leak","worker_isolation","no_dangerous_flags"]`
- **Goal:** Implement centralized `scrub_env()` and explicit `provider_keys()` allowlists stripping 25 host, runner, cloud, GitHub, Jira and Slack credentials from subprocesses by default. Provision short-path per-rollout sandbox directories holding isolated npm prefix, Python user base and temp dir (respecting the 107-byte AF_UNIX socket ceiling) without altering credential discovery paths. Prove concurrent probes cannot read sibling temp files or inherit unrelated API keys.
- **Circuit Breaker:** Max Fix Attempts: 2 | Stop on scope drift, missing evidence or authority.
- **Rollback Hook:** `git stash push --include-untracked -m qa-roadmap-M57 -- tools/harness/env_scrubber.py tests/harness/test_env_scrubber.py`
- **Pass Gate:** `python -m pytest -q tests/harness/test_env_scrubber.py`

### Milestone 58: v8.1.0 — Enforce grader-verdict tripwire and prompt-pack word bans
- **Node ID:** `M58` | **depends_on:** `[M55, M57]`
- **Compute Tier:** `[Model: Reasoning | Thinking: High]`
- **Files Modified (Max 3):** `tools/harness/leak_tripwire.py`, `tests/harness/test_leak_tripwire.py`
- **Write Set:** `['tools/harness/leak_tripwire.py','tests/harness/test_leak_tripwire.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract":"HarnessSurface"},{"contract":"ScrubbedEnv"}]`
  - **produces:** `[{"contract":"LeakVerdict","fields":{"clean":"bool","hits":"tuple[str, ...]","mode":"str"}}]`
  - **invariants:** `["anti_leakage","privacy_redaction","fail_closed"]`
- **Goal:** Scan both filenames and text contents of proposer contexts and candidate harness trees against answer-key globs, grader-verdict markers and ADR-0084 canary patterns. Reject prohibited measurement terms (`benchmark`, `evaluation`, `grader`, `rubric`, `score`) in proposer-visible prompt fields. Support `names`-only withholding when deliverables share directories with verifier output. Prove every leak vector fails closed with actionable offset diagnostics.
- **Circuit Breaker:** Max Fix Attempts: 2 | Stop on scope drift, missing evidence or authority.
- **Rollback Hook:** `git stash push --include-untracked -m qa-roadmap-M58 -- tools/harness/leak_tripwire.py tests/harness/test_leak_tripwire.py`
- **Pass Gate:** `python -m pytest -q tests/harness/test_leak_tripwire.py`

### Milestone 59: v8.1.0 — Publish harness foundation CLI contract
- **Node ID:** `M59` | **depends_on:** `[M58]`
- **Compute Tier:** `[Model: Reasoning | Thinking: High]`
- **Files Modified (Max 3):** `tools/orchestration/qa_routes.py`, `tools/core/cli_specs.json`, `tools/tools_schema.json`
- **Write Set:** `['tools/orchestration/qa_routes.py','tools/core/cli_specs.json','tools/tools_schema.json']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract":"LeakVerdict"}]`
  - **produces:** `[{"contract":"Cli81","fields":{"version":"str","schema_ok":"bool"}}]`
  - **invariants:** `["read_only_default","schema_parity","backward_compat"]`
- **Goal:** Register read-only `qa harness inspect` and `qa harness validate` routes in `qa_routes.py`, update `cli_specs.json` and `tools_schema.json` additively, and preserve all existing core and `v8.0.0` routes. Verify JSON output, invalid-argument handling and exact flag parity with zero token spend.
- **Circuit Breaker:** Max Fix Attempts: 2 | Stop on scope drift, missing evidence or authority.
- **Rollback Hook:** `git stash push --include-untracked -m qa-roadmap-M59 -- tools/orchestration/qa_routes.py tools/core/cli_specs.json tools/tools_schema.json`
- **Pass Gate:** `python -m pytest -q tests/core/test_cli_dx_namespaces.py tests/orchestration/test_qa_interfaces.py`

### Milestone 60: v8.1.0 — Document and verify editable harness surface and anti-leak
- **Node ID:** `M60` | **depends_on:** `[M59]`
- **Compute Tier:** `[Model: Flash | Thinking: Medium]`
- **Files Modified (Max 3):** `docs/guides/HARNESS_EVOLUTION.en.md`, `docs/guides/HARNESS_EVOLUTION.vi.md`, `tests/report/test_docs_site_generator.py`
- **Write Set:** `['docs/guides/HARNESS_EVOLUTION.en.md','docs/guides/HARNESS_EVOLUTION.vi.md','tests/report/test_docs_site_generator.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract":"Cli81"}]`
  - **produces:** `[{"contract":"Guide81","fields":{"version":"str","examples":"int"}}]`
  - **invariants:** `["bilingual_parity","zero_broken_links","read_only_default"]`
- **Goal:** Author bilingual operator guides for `v8.1.0` covering immutable core exclusions, `SurfaceSpec` validation, `env_scrubber`, `leak_tripwire`, working CLI examples, one rejected leak case and recovery. Wire links into the generated documentation test and record harness evidence only. M60I closes the combined v8.1.0 checkpoint.
- **Circuit Breaker:** Max Fix Attempts: 2 | Stop on scope drift, missing evidence or authority.
- **Rollback Hook:** `git stash push --include-untracked -m qa-roadmap-M60 -- docs/guides/HARNESS_EVOLUTION.en.md docs/guides/HARNESS_EVOLUTION.vi.md tests/report/test_docs_site_generator.py`
- **Pass Gate:** `python -m pytest -q tests/report/test_docs_site_generator.py tests/core/test_cli_dx_namespaces.py`

### Node M60A: v8.1.0 — Elicit one useful task
- **Node ID:** `M60A` | **depends_on:** `[M60]`
- **Compute Tier:** `[Model: Reasoning | Thinking: High]`
- **Files Modified (Max 3):** `docs/adr/ADR-0087-guided-qa.md`, `tools/core/qa_guide.py`, `tests/core/test_qa_guide.py`
- **Write Set:** `["docs/adr/ADR-0087-guided-qa.md","tools/core/qa_guide.py","tests/core/test_qa_guide.py"]`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract":"Guide81"}]`
  - **produces:** `[{"contract":"GuidePreview","fields":{"questions":"tuple[str, ...]","next_action":"str"}}]`
  - **invariants:** `["read_only_advice","original_verdict_preserved","no_implicit_execution"]`
- **Goal:** Reuse onboarding role IDs without calling the wizard. Normalize Vietnamese with and without accents and English, respect negations, and use cli_discovery.find for bounded suggestions. Suppress the raw-text preview in ambiguous prompts. Test known, unknown, empty and conflicting inputs. Limit to five goals, 512 characters per goal, five questions total, positive integer estimates up to 10000, no booleans. Mark estimates as optional. No writes or commands.
- **Circuit Breaker:** Max Fix Attempts: 2 | Stop at a scope conflict, missing evidence or unsafe side effect.
- **Rollback Hook:** `git stash push --include-untracked -m qa-roadmap-M60A -- docs/adr/ADR-0087-guided-qa.md tools/core/qa_guide.py tests/core/test_qa_guide.py`
- **Pass Gate:** `python -m pytest -q tests/core/test_qa_guide.py tests/core/test_command_discovery.py`

### Node M60B: v8.1.0 — Explain the smallest workflow
- **Node ID:** `M60B` | **depends_on:** `[M60A]`
- **Compute Tier:** `[Model: Reasoning | Thinking: High]`
- **Files Modified (Max 3):** `tools/core/qa_guide.py`, `tests/core/test_qa_guide.py`
- **Write Set:** `["tools/core/qa_guide.py","tests/core/test_qa_guide.py"]`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract":"GuidePreview","fields":{"questions":"tuple[str, ...]","next_action":"str"}}]`
  - **produces:** `[{"contract":"RoleCard","fields":{"job":"str","done":"tuple[str, ...]"}}]`
  - **invariants:** `["read_only_advice","original_verdict_preserved","no_implicit_execution"]`
- **Goal:** Build cards for only the necessary duties. Include three to five observable checks per card. Lead alone summarizes. Each edge carries completed work, evidence, unresolved items and first check. Render a text graph from the same cards, including a stop for missing evidence. Confirm no worker launch for a requested team preview and no executable interpolation of untrusted goals.
- **Circuit Breaker:** Max Fix Attempts: 2 | Stop at a scope conflict, missing evidence or unsafe side effect.
- **Rollback Hook:** `git stash push --include-untracked -m qa-roadmap-M60B -- tools/core/qa_guide.py tests/core/test_qa_guide.py`
- **Pass Gate:** `python -m pytest -q tests/core/test_qa_guide.py tests/core/test_onboarding_wizard.py`

### Node M60C: v8.1.0 — Read one verified report
- **Node ID:** `M60C` | **depends_on:** `[M60B]`
- **Compute Tier:** `[Model: Reasoning | Thinking: High]`
- **Files Modified (Max 3):** `tools/orchestration/qa_brief.py`, `tests/orchestration/test_qa_brief.py`
- **Write Set:** `["tools/orchestration/qa_brief.py","tests/orchestration/test_qa_brief.py"]`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract":"RoleCard","fields":{"job":"str","done":"tuple[str, ...]"}}]`
  - **produces:** `[{"contract":"RunBrief","fields":{"run_id":"str","verdict":"str"}}]`
  - **invariants:** `["read_only_advice","original_verdict_preserved","no_implicit_execution"]`
- **Goal:** Accept explicit run IDs only. Delegate validation to qa_platform.review. Preserve blocked or failed verdicts and expose one next action selected from existing row actions. Prioritize missing prerequisites, failed rows, then routine follow-up, stable path tie-break. Report actual counts including skipped, never claim a delivery or approval. Reject modified, empty or malformed data and keep raw logs out. Test schema 1 and 2, immutable original results and classified failures.
- **Circuit Breaker:** Max Fix Attempts: 2 | Stop at a scope conflict, missing evidence or unsafe side effect.
- **Rollback Hook:** `git stash push --include-untracked -m qa-roadmap-M60C -- tools/orchestration/qa_brief.py tests/orchestration/test_qa_brief.py`
- **Pass Gate:** `python -m pytest -q tests/orchestration/test_qa_brief.py tests/orchestration/test_qa_platform.py`

### Node M60D: v8.1.0 — Compare two weeks on demand
- **Node ID:** `M60D` | **depends_on:** `[M60C]`
- **Compute Tier:** `[Model: Reasoning | Thinking: High]`
- **Files Modified (Max 3):** `tools/orchestration/qa_brief.py`, `tests/orchestration/test_qa_brief.py`
- **Write Set:** `["tools/orchestration/qa_brief.py","tests/orchestration/test_qa_brief.py"]`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract":"RunBrief","fields":{"run_id":"str","verdict":"str"}}]`
  - **produces:** `[{"contract":"WeeklyBrief","fields":{"support":"tuple[int, int]","incomplete":"bool"}}]`
  - **invariants:** `["read_only_advice","original_verdict_preserved","no_implicit_execution"]`
- **Goal:** Use qa_history.list_runs as candidate IDs only, verify with review, and cross-check local report IDs for incomplete indexing. Cap at 200 runs plus a truncation signal. Filter matching local project, trust, env and product scope. Deduplicate IDs. Use adjacent UTC windows [now-14d,now-7d) and [now-7d,now), based on verified started_ns. Display numerator, denominator, missing timing and incomplete scope. Compare only matched suites and engines. Below five eligible runs per window or with missing, corrupt or truncated evidence give descriptive counts only. Offer up to three traceable proposals, never change weights. Test exact cutoffs and copied files.
- **Circuit Breaker:** Max Fix Attempts: 2 | Stop at a scope conflict, missing evidence or unsafe side effect.
- **Rollback Hook:** `git stash push --include-untracked -m qa-roadmap-M60D -- tools/orchestration/qa_brief.py tests/orchestration/test_qa_brief.py`
- **Pass Gate:** `python -m pytest -q tests/orchestration/test_qa_brief.py tests/orchestration/test_qa_view.py`

### Node M60E: v8.1.0 — Expose the read-only action
- **Node ID:** `M60E` | **depends_on:** `[M60D, M60C, M60B, M60A]`
- **Compute Tier:** `[Model: Reasoning | Thinking: High]`
- **Files Modified (Max 3):** `tools/orchestration/qa_platform.py`, `tools/orchestration/qa_routes.py`, `tests/orchestration/test_qa_guide_cli.py`
- **Write Set:** `["tools/orchestration/qa_platform.py","tools/orchestration/qa_routes.py","tests/orchestration/test_qa_guide_cli.py"]`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract":"GuidePreview"},{"contract":"RoleCard"},{"contract":"RunBrief"},{"contract":"WeeklyBrief","fields":{"support":"tuple[int, int]","incomplete":"bool"}}]`
  - **produces:** `[{"contract":"GuideEnvelope","fields":{"guide_v1":"dict[str, object]"}}]`
  - **invariants:** `["read_only_advice","original_verdict_preserved","no_implicit_execution"]`
- **Goal:** Add the guide parser, register in _register_default_routes and route_contract, and detect the tagged envelope before existing output branches. Inject review from the platform and bind the current working directory. No imports of policy or cycle are required for guide. Test no subprocess, network, runner, writes or stdin by the handler. Exercise conflicting modes, JSON, exit semantics, locale and fallback when tools are absent.
- **Circuit Breaker:** Max Fix Attempts: 2 | Stop at a scope conflict, missing evidence or unsafe side effect.
- **Rollback Hook:** `git stash push --include-untracked -m qa-roadmap-M60E -- tools/orchestration/qa_platform.py tools/orchestration/qa_routes.py tests/orchestration/test_qa_guide_cli.py`
- **Pass Gate:** `python -m pytest -q tests/orchestration/test_qa_guide_cli.py tests/orchestration/test_qa_platform.py tests/orchestration/test_qa_diagnosis.py`

### Node M60F: v8.1.0 — Publish discovery and command schema together
- **Node ID:** `M60F` | **depends_on:** `[M60E]`
- **Compute Tier:** `[Model: Reasoning | Thinking: High]`
- **Files Modified (Max 3):** `tools/core/cli_specs.json`, `tools/tools_schema.json`, `tests/orchestration/test_qa_guide_cli.py`
- **Write Set:** `["tools/core/cli_specs.json","tools/tools_schema.json","tests/orchestration/test_qa_guide_cli.py"]`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract":"GuideEnvelope","fields":{"guide_v1":"dict[str, object]"}}]`
  - **produces:** `[{"contract":"GuideCatalog","fields":{"examples":"list[str]"}}]`
  - **invariants:** `["read_only_advice","original_verdict_preserved","no_implicit_execution"]`
- **Goal:** Append bilingual task terms and examples without shifting existing example indexes. Add the guide argument list to qa_platform.subcommands and classify new helper modules under the existing schema conventions. Assert CLI parity from a disposable root using tools/core/cli.py and bin/agent-qa.js. Preserve existing routes including any integrated cycle and gate. Keep M60F and M60G in the same review before merge.
- **Circuit Breaker:** Max Fix Attempts: 2 | Stop at a scope conflict, missing evidence or unsafe side effect.
- **Rollback Hook:** `git stash push --include-untracked -m qa-roadmap-M60F -- tools/core/cli_specs.json tools/tools_schema.json tests/orchestration/test_qa_guide_cli.py`
- **Pass Gate:** `python -m pytest -q tests/orchestration/test_qa_guide_cli.py tests/core/test_cli_dx_namespaces.py`

### Node M60G: v8.1.0 — Regenerate help and verify discovery
- **Node ID:** `M60G` | **depends_on:** `[M60F]`
- **Compute Tier:** `[Model: Reasoning | Thinking: High]`
- **Files Modified (Max 3):** `docs/CLI_REFERENCE.md`, `docs/CLI_REFERENCE.en.md`, `tests/core/test_command_discovery.py`
- **Write Set:** `["docs/CLI_REFERENCE.md","docs/CLI_REFERENCE.en.md","tests/core/test_command_discovery.py"]`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract":"GuideCatalog","fields":{"examples":"list[str]"}}]`
  - **produces:** `[{"contract":"GuideHelp","fields":{"tracks":"list[str]"}}]`
  - **invariants:** `["read_only_advice","original_verdict_preserved","no_implicit_execution"]`
- **Goal:** Generate both references with python tools/lint/cli_schema_sentinel.py --sync-cli-docs. Verify existing three help --start paths unchanged, discovery for accented and unaccented Vietnamese and English, and zero implicit dispatch. Confirm generated output changes are limited to the intended command.
- **Circuit Breaker:** Max Fix Attempts: 2 | Stop at a scope conflict, missing evidence or unsafe side effect.
- **Rollback Hook:** `git stash push --include-untracked -m qa-roadmap-M60G -- docs/CLI_REFERENCE.md docs/CLI_REFERENCE.en.md tests/core/test_command_discovery.py`
- **Pass Gate:** `python -m pytest -q tests/core/test_command_discovery.py tests/lint/test_cli_schema_sentinel.py && python tools/lint/cli_schema_sentinel.py --check-cli-docs --check --json`

### Node M60H: v8.1.0 — Connect Antigravity and Codex chat guidance
- **Node ID:** `M60H` | **depends_on:** `[M60G]`
- **Compute Tier:** `[Model: Reasoning | Thinking: High]`
- **Files Modified (Max 3):** `templates/ai_bridges/AGENTS.md`, `templates/ai_bridges/CLAUDE.md`, `tests/core/test_host_sync.py`
- **Write Set:** `["templates/ai_bridges/AGENTS.md","templates/ai_bridges/CLAUDE.md","tests/core/test_host_sync.py"]`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract":"GuideHelp","fields":{"tracks":"list[str]"}}]`
  - **produces:** `[{"contract":"GuideHost","fields":{"workflow":"str"}}]`
  - **invariants:** `["read_only_advice","original_verdict_preserved","no_implicit_execution"]`
- **Goal:** Append matching short hints after section 5 of the Codex and CLAUDE templates for open-ended QA requests. Keep explicit slash commands and inquiry-only requests intact. The host asks only missing questions together, offers a preview and uses existing workflows only within authority. Without CLI support, label the checklist unverified. In a disposable home verify setup_project.inject_antigravity_global_plugin copies CLAUDE.md into rules/AGENTS.md. Check Claude parity too. Test no duplicate blocks, no prefix changes, no installation in the real user home and no command suggestions containing private text.
- **Circuit Breaker:** Max Fix Attempts: 2 | Stop at a scope conflict, missing evidence or unsafe side effect.
- **Rollback Hook:** `git stash push --include-untracked -m qa-roadmap-M60H -- templates/ai_bridges/AGENTS.md templates/ai_bridges/CLAUDE.md tests/core/test_host_sync.py`
- **Pass Gate:** `python -m pytest -q tests/core/test_host_sync.py tests/orchestration/test_qa_guide_cli.py`

### Node M60I: v8.1.0 — Validate the pilot and bilingual guides
- **Node ID:** `M60I` | **depends_on:** `[M60H]`
- **Compute Tier:** `[Model: Reasoning | Thinking: High]`
- **Files Modified (Max 3):** `docs/guides/QA_WORKFLOW.en.md`, `docs/guides/QA_WORKFLOW.vi.md`, `tests/orchestration/test_qa_guide_cli.py`
- **Write Set:** `["docs/guides/QA_WORKFLOW.en.md","docs/guides/QA_WORKFLOW.vi.md","tests/orchestration/test_qa_guide_cli.py"]`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract":"GuideHost","fields":{"workflow":"str"}}]`
  - **produces:** `[{"contract":"GuidePilot","fields":{"run_ids":"tuple[str, ...]"}}]`
  - **invariants:** `["read_only_advice","original_verdict_preserved","no_implicit_execution"]`
- **Goal:** Update the action count from the actual registry, document examples, recovery, no-run behavior and weekly limitations. Exercise a temporary pytest project from preview through an explicitly invoked real failing test to its report and guide. Run the fixed test separately and confirm the previous run still fails on review. Document manual and Playwright handoffs. Collect TC-49 pilot evidence and combine with M60 harness receipts. Missing evidence leaves v8.1 on HOLD. Do not alter historical results or create schedules.
- **Circuit Breaker:** Max Fix Attempts: 2 | Stop at a scope conflict, missing evidence or unsafe side effect.
- **Rollback Hook:** `git stash push --include-untracked -m qa-roadmap-M60I -- docs/guides/QA_WORKFLOW.en.md docs/guides/QA_WORKFLOW.vi.md tests/orchestration/test_qa_guide_cli.py`
- **Pass Gate:** `python -m pytest -q tests/orchestration/test_qa_guide_cli.py tests/report/test_docs_site_generator.py`

### Milestone 61: v8.2.0 — Build filesystem-as-context evidence trees
- **Node ID:** `M61` | **depends_on:** `[M60I, M60, M58, M50]`
- **Compute Tier:** `[Model: Reasoning | Thinking: High]`
- **Files Modified (Max 3):** `tools/harness/evidence_tree.py`, `tests/harness/test_evidence_tree.py`
- **Write Set:** `['tools/harness/evidence_tree.py','tests/harness/test_evidence_tree.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract":"GuidePilot"},{"contract":"Guide81"},{"contract":"LeakVerdict"},{"contract":"Cycle"}]`
  - **produces:** `[{"contract":"EvidencePack","fields":{"task_id":"str","root_path":"str","deliverables_mode":"str","redacted":"bool"}}]`
  - **invariants:** `["anti_leakage","evidence_is_data","bounded_context"]`
- **Goal:** Materialize `context/{task,source,rollouts,deliverables,harness,pool,decisions,library}/` trees with short pointer missions and explicit `EVIDENCE IS DATA, NOT INSTRUCTIONS` headers. Integrate Hub redaction/offloading so oversized observations carry explicit truncation markers rather than fabricating defects, support `names`-only deliverable mode, and pass every built tree through `leak_tripwire` before returning.
- **Circuit Breaker:** Max Fix Attempts: 2 | Stop on scope drift, missing evidence or authority.
- **Rollback Hook:** `git stash push --include-untracked -m qa-roadmap-M61 -- tools/harness/evidence_tree.py tests/harness/test_evidence_tree.py`
- **Pass Gate:** `python -m pytest -q tests/harness/test_evidence_tree.py`

### Milestone 62: v8.2.0 — Enforce `R=4k`, `P=3k` budget ledger and cost caps
- **Node ID:** `M62` | **depends_on:** `[M61, M56]`
- **Compute Tier:** `[Model: Flash | Thinking: Medium]`
- **Files Modified (Max 3):** `tools/harness/budget_ledger.py`, `tests/harness/test_budget_ledger.py`
- **Write Set:** `['tools/harness/budget_ledger.py','tests/harness/test_budget_ledger.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract":"EvidencePack"},{"contract":"RunIdentity"}]`
  - **produces:** `[{"contract":"BudgetLedger","fields":{"mode":"str","k":"int","rollouts":"int","sessions":"int","cost_usd":"float","kv_cache_hit_pct":"float"}}]`
  - **invariants:** `["budget_identity","duplicate_label_guard","early_stop_cap"]`
- **Goal:** Track rollout and improver sessions separately with duplicate-label checks preceding `R == 4k` and `P == 3k` assertions. Record USD spend, prompt/completion tokens, KV-cache hit rate and retry attempt counts in deterministic order independent of worker completion order. Enforce hard USD/token ceilings and early-stop when repeated `KEEP_BASE` occurs.
- **Circuit Breaker:** Max Fix Attempts: 2 | Stop on scope drift, missing evidence or authority.
- **Rollback Hook:** `git stash push --include-untracked -m qa-roadmap-M62 -- tools/harness/budget_ledger.py tests/harness/test_budget_ledger.py`
- **Pass Gate:** `python -m pytest -q tests/harness/test_budget_ledger.py`

### Milestone 63: v8.2.0 — Implement sandboxed Propose-Probe-Compose engine
- **Node ID:** `M63` | **depends_on:** `[M62, M57, M55]`
- **Compute Tier:** `[Model: Reasoning | Thinking: High]`
- **Files Modified (Max 3):** `tools/harness/loop.py`, `tools/harness/adapter_qa.py`, `tests/harness/test_loop.py`
- **Write Set:** `['tools/harness/loop.py','tools/harness/adapter_qa.py','tests/harness/test_loop.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract":"BudgetLedger"},{"contract":"ScrubbedEnv"},{"contract":"HarnessSurface"}]`
  - **produces:** `[{"contract":"EvolutionRun","fields":{"mode":"str","k":"int","finals":"tuple[str, ...]","fell_back":"tuple[str, ...]","diversity_jaccard":"float"}}]`
  - **invariants:** `["sandboxed_probes","no_dangerous_flags","retry_preserves_edits"]`
- **Goal:** Build orthogonal `INV`/`DOM` proposers supporting parallel (`agg`) and sequential (`seq`) modes with `k=1` default, writing back valid on-surface edits during single retries so proposals are never silently reset to base. Bind `adapter_qa.py` to Hub runners (`pytest`, `verify_all`, `micro_mutator`, `agent_aut_harness`) inside `worktree_manager` / `reversible_sandbox` with `env_scrubber`, `pre_bash_guard` and `safety_firewall`. Include deterministic fake-proposer demo mode for zero-token CI verification.
- **Circuit Breaker:** Max Fix Attempts: 2 | Stop on scope drift, missing evidence or authority.
- **Rollback Hook:** `git stash push --include-untracked -m qa-roadmap-M63 -- tools/harness/loop.py tools/harness/adapter_qa.py tests/harness/test_loop.py`
- **Pass Gate:** `python -m pytest -q tests/harness/test_loop.py`

### Milestone 64: v8.2.0 — Add Two-Tier deterministic-first blind selection
- **Node ID:** `M64` | **depends_on:** `[M63, M49]`
- **Compute Tier:** `[Model: Reasoning | Thinking: High]`
- **Files Modified (Max 3):** `tools/harness/selection.py`, `tools/orchestration/self_improve_harness.py`, `tests/harness/test_selection.py`
- **Write Set:** `['tools/harness/selection.py','tools/orchestration/self_improve_harness.py','tests/harness/test_selection.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract":"EvolutionRun"},{"contract":"Decision"}]`
  - **produces:** `[{"contract":"SelectionVerdict","fields":{"chosen_label":"str","chosen_is_base":"bool","tier1_passed":"bool","mutation_score":"float"}}]`
  - **invariants:** `["truth_anchor","base_always_eligible","backward_compat"]`
- **Goal:** Implement Two-Tier selection keeping `base` inside the candidate pool: Tier 1 rejects any candidate failing `verify_all`, `pytest`, or `micro_mutator >= 80%`, treating judge errors/timeouts as `None` (never pass or zero); Tier 2 runs seeded anonymized ID shuffling (`A..Z`) for tie-breaking among passing candidates. Wire into `SelfImproveHarness` while preserving existing `--demo` behavior and tests.
- **Circuit Breaker:** Max Fix Attempts: 2 | Stop on scope drift, missing evidence or authority.
- **Rollback Hook:** `git stash push --include-untracked -m qa-roadmap-M64 -- tools/harness/selection.py tools/orchestration/self_improve_harness.py tests/harness/test_selection.py`
- **Pass Gate:** `python -m pytest -q tests/harness/test_selection.py tests/core/test_self_improve_and_memory_compaction.py`

### Milestone 65: v8.2.0 — Publish Propose-Probe-Compose CLI contract
- **Node ID:** `M65` | **depends_on:** `[M64]`
- **Compute Tier:** `[Model: Reasoning | Thinking: High]`
- **Files Modified (Max 3):** `tools/orchestration/qa_routes.py`, `tools/core/cli_specs.json`, `tools/tools_schema.json`
- **Write Set:** `['tools/orchestration/qa_routes.py','tools/core/cli_specs.json','tools/tools_schema.json']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract":"SelectionVerdict"}]`
  - **produces:** `[{"contract":"Cli82","fields":{"version":"str","schema_ok":"bool"}}]`
  - **invariants:** `["opt_in_live_evolution","dry_run_default","schema_parity"]`
- **Goal:** Register `qa harness evolve` defaulting to `--dry-run` / deterministic local mode and requiring explicit opt-in (`--live` and `SYNAPSE_HARNESS_EVOLVE=1`) for model-backed runs. Refresh `cli_specs.json` and `tools_schema.json`, check exact flag parity and preserve all prior routes.
- **Circuit Breaker:** Max Fix Attempts: 2 | Stop on scope drift, missing evidence or authority.
- **Rollback Hook:** `git stash push --include-untracked -m qa-roadmap-M65 -- tools/orchestration/qa_routes.py tools/core/cli_specs.json tools/tools_schema.json`
- **Pass Gate:** `python -m pytest -q tests/core/test_cli_dx_namespaces.py tests/orchestration/test_qa_interfaces.py`

### Milestone 66: v8.2.0 — Document and verify Propose-Probe-Compose
- **Node ID:** `M66` | **depends_on:** `[M65]`
- **Compute Tier:** `[Model: Flash | Thinking: Medium]`
- **Files Modified (Max 3):** `docs/guides/HARNESS_EVOLUTION.en.md`, `docs/guides/HARNESS_EVOLUTION.vi.md`, `tests/report/test_docs_site_generator.py`
- **Write Set:** `['docs/guides/HARNESS_EVOLUTION.en.md','docs/guides/HARNESS_EVOLUTION.vi.md','tests/report/test_docs_site_generator.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract":"Cli82"}]`
  - **produces:** `[{"contract":"Guide82","fields":{"version":"str","examples":"int"}}]`
  - **invariants:** `["bilingual_parity","zero_broken_links","opt_in_live_evolution"]`
- **Goal:** Extend both guides with `qa harness evolve` dry-run and opt-in live examples, budget cap guidance, Two-Tier selection interpretation, one mutation-vetoed case and rollback instructions (`SYNAPSE_HARNESS_EVOLVE=0`). Verify links and record `v8.2.0` pilot evidence.
- **Circuit Breaker:** Max Fix Attempts: 2 | Stop on scope drift, missing evidence or authority.
- **Rollback Hook:** `git stash push --include-untracked -m qa-roadmap-M66 -- docs/guides/HARNESS_EVOLUTION.en.md docs/guides/HARNESS_EVOLUTION.vi.md tests/report/test_docs_site_generator.py`
- **Pass Gate:** `python -m pytest -q tests/report/test_docs_site_generator.py tests/core/test_cli_dx_namespaces.py`

### Milestone 67: v8.3.0 — Define typed QA domain prompt packs
- **Node ID:** `M67` | **depends_on:** `[M66, M58]`
- **Compute Tier:** `[Model: Flash | Thinking: Medium]`
- **Files Modified (Max 3):** `tools/harness/prompt_packs.py`, `tests/harness/test_prompt_packs.py`
- **Write Set:** `['tools/harness/prompt_packs.py','tests/harness/test_prompt_packs.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract":"Guide82"},{"contract":"LeakVerdict"}]`
  - **produces:** `[{"contract":"PromptPack","fields":{"domain":"str","prompt_pack_id":"str","measurement_terms_clean":"bool"}}]`
  - **invariants:** `["anti_leakage","english_only_prompts","domain_isolation"]`
- **Goal:** Author typed, frozen prompt packs for five QA domains (`web_pom`, `api_contract`, `flaky_triage`, `manual_rbt`, `security_dast`) separating practitioner guidance from measurement language. Validate every field at construction through `leak_tripwire` forbidding benchmark/evaluation/grader/rubric/score leakage and preserving `AGENTS.md` §0–§1.1 cache-prefix stability.
- **Circuit Breaker:** Max Fix Attempts: 2 | Stop on scope drift, missing evidence or authority.
- **Rollback Hook:** `git stash push --include-untracked -m qa-roadmap-M67 -- tools/harness/prompt_packs.py tests/harness/test_prompt_packs.py`
- **Pass Gate:** `python -m pytest -q tests/harness/test_prompt_packs.py`

### Milestone 68: v8.3.0 — Extract causal edit reflections and confounded tags
- **Node ID:** `M68` | **depends_on:** `[M67, M64]`
- **Compute Tier:** `[Model: Reasoning | Thinking: High]`
- **Files Modified (Max 3):** `tools/harness/causal_reflector.py`, `tests/harness/test_causal_reflector.py`
- **Write Set:** `['tools/harness/causal_reflector.py','tests/harness/test_causal_reflector.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract":"PromptPack"},{"contract":"SelectionVerdict"}]`
  - **produces:** `[{"contract":"CausalLesson","fields":{"task_id":"str","verdict":"str","cue":"str","lesson":"str","evidence":"str"}}]`
  - **invariants:** `["causal_honesty","adoption_not_proof","anti_poisoning"]`
- **Goal:** Diff every candidate against base and classify each component edit as `helped`, `hurt`, `no observed effect`, or `confounded`. Force `confounded` whenever multiple components change without isolated execution proof, and treat rejected candidates as valid contrast evidence. Emit `NO_ENTRY` rather than speculating when no reproducible contrast exists.
- **Circuit Breaker:** Max Fix Attempts: 2 | Stop on scope drift, missing evidence or authority.
- **Rollback Hook:** `git stash push --include-untracked -m qa-roadmap-M68 -- tools/harness/causal_reflector.py tests/harness/test_causal_reflector.py`
- **Pass Gate:** `python -m pytest -q tests/harness/test_causal_reflector.py`

### Milestone 69: v8.3.0 — Persist TTL-bounded causal experience library
- **Node ID:** `M69` | **depends_on:** `[M68, M55, M58]`
- **Compute Tier:** `[Model: Reasoning | Thinking: High]`
- **Files Modified (Max 3):** `tools/harness/experience_library.py`, `tests/harness/test_experience_library.py`
- **Write Set:** `['tools/harness/experience_library.py','tests/harness/test_experience_library.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract":"CausalLesson"},{"contract":"HarnessSurface"},{"contract":"LeakVerdict"}]`
  - **produces:** `[{"contract":"LibraryAdmission","fields":{"entry_id":"str","admitted":"bool","reason":"str","collision_score":"float"}}]`
  - **invariants:** `["ttl_90d_cap_2048","gate9_collision_guard","non_confounded_only"]`
- **Goal:** Store admitted domain harnesses as `INDEX.md`, `EXPERIENCE.md` and component trees aligned with `repair_memory.py` (ADR-0079: 90-day TTL, 2,048-entry cap, secret/size bounds), `skill_vault.py` and `qa_instinct_vault.py`. Admit only verifier-backed non-`confounded` lessons passing `leak_tripwire` and Gate 9 `skill_collision_guard` (`< 0.75`); archive `confounded` records separately as telemetry only. Implement top-K cue retrieval instead of bulk directory copying.
- **Circuit Breaker:** Max Fix Attempts: 2 | Stop on scope drift, missing evidence or authority.
- **Rollback Hook:** `git stash push --include-untracked -m qa-roadmap-M69 -- tools/harness/experience_library.py tests/harness/test_experience_library.py`
- **Pass Gate:** `python -m pytest -q tests/harness/test_experience_library.py`

### Milestone 70: v8.3.0 — Integrate prefix-safe library replay into evolution loop
- **Node ID:** `M70` | **depends_on:** `[M69, M63]`
- **Compute Tier:** `[Model: Reasoning | Thinking: High]`
- **Files Modified (Max 3):** `tools/harness/loop.py`, `tools/harness/evidence_tree.py`, `tests/harness/test_loop_library_replay.py`
- **Write Set:** `['tools/harness/loop.py','tools/harness/evidence_tree.py','tests/harness/test_loop_library_replay.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract":"LibraryAdmission"},{"contract":"EvolutionRun"}]`
  - **produces:** `[{"contract":"ReplayBound","fields":{"prefix_size":"int","leaked_future":"int","deterministic":"bool"}}]`
  - **invariants:** `["prefix_only_retrieval","no_future_leakage","replay_safe"]`
- **Goal:** Wire `retain()` prefix scoping and top-K domain retrieval into `loop.py` and `evidence_tree.py` so each task in a stream reads strictly earlier admitted entries and never future tasks or cross-domain entries. Keep `agg` and `seq` libraries isolated. Prove replay twice produces identical `INDEX.md`, retrieval sets and zero future-task leakage.
- **Circuit Breaker:** Max Fix Attempts: 2 | Stop on scope drift, missing evidence or authority.
- **Rollback Hook:** `git stash push --include-untracked -m qa-roadmap-M70 -- tools/harness/loop.py tools/harness/evidence_tree.py tests/harness/test_loop_library_replay.py`
- **Pass Gate:** `python -m pytest -q tests/harness/test_loop_library_replay.py tests/harness/test_loop.py`

### Milestone 71: v8.3.0 — Publish causal library and report CLI contract
- **Node ID:** `M71` | **depends_on:** `[M70]`
- **Compute Tier:** `[Model: Reasoning | Thinking: High]`
- **Files Modified (Max 3):** `tools/orchestration/qa_routes.py`, `tools/core/cli_specs.json`, `tools/tools_schema.json`
- **Write Set:** `['tools/orchestration/qa_routes.py','tools/core/cli_specs.json','tools/tools_schema.json']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract":"ReplayBound"}]`
  - **produces:** `[{"contract":"Cli83","fields":{"version":"str","schema_ok":"bool"}}]`
  - **invariants:** `["read_only_mcp","schema_parity","backward_compat"]`
- **Goal:** Register `qa harness library` (`list`, `prune`, `replay`) and `qa harness report` (`k=1` noise floor, `fell_back`, `KEEP_BASE`, unscored `None` counts, mixed-unit warnings). Refresh `cli_specs.json` and `tools_schema.json` while keeping MCP review strictly read-only.
- **Circuit Breaker:** Max Fix Attempts: 2 | Stop on scope drift, missing evidence or authority.
- **Rollback Hook:** `git stash push --include-untracked -m qa-roadmap-M71 -- tools/orchestration/qa_routes.py tools/core/cli_specs.json tools/tools_schema.json`
- **Pass Gate:** `python -m pytest -q tests/core/test_cli_dx_namespaces.py tests/orchestration/test_qa_interfaces.py`

### Milestone 72: v8.3.0 — Document and verify causal experience library
- **Node ID:** `M72` | **depends_on:** `[M71]`
- **Compute Tier:** `[Model: Flash | Thinking: Medium]`
- **Files Modified (Max 3):** `docs/guides/HARNESS_EVOLUTION.en.md`, `docs/guides/HARNESS_EVOLUTION.vi.md`, `tests/report/test_docs_site_generator.py`
- **Write Set:** `['docs/guides/HARNESS_EVOLUTION.en.md','docs/guides/HARNESS_EVOLUTION.vi.md','tests/report/test_docs_site_generator.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract":"Cli83"}]`
  - **produces:** `[{"contract":"Guide83","fields":{"version":"str","examples":"int"}}]`
  - **invariants:** `["bilingual_parity","zero_broken_links","anti_poisoning"]`
- **Goal:** Update bilingual guides with causal attribution examples, `confounded` exclusion rules, Gate 9 collision diagnostics, `prune`/quarantine recovery and `k=1` noise-floor interpretation. Verify generated doc links and record `v8.3.0` acceptance evidence.
- **Circuit Breaker:** Max Fix Attempts: 2 | Stop on scope drift, missing evidence or authority.
- **Rollback Hook:** `git stash push --include-untracked -m qa-roadmap-M72 -- docs/guides/HARNESS_EVOLUTION.en.md docs/guides/HARNESS_EVOLUTION.vi.md tests/report/test_docs_site_generator.py`
- **Pass Gate:** `python -m pytest -q tests/report/test_docs_site_generator.py tests/core/test_cli_dx_namespaces.py`

### Milestone 73: v9.0.0 — Add Step 7 recursive evolution health to HarnessSentinel
- **Node ID:** `M73` | **depends_on:** `[M72, M62]`
- **Compute Tier:** `[Model: Reasoning | Thinking: High]`
- **Files Modified (Max 3):** `docs/adr/ADR-0086-harness-governance-and-federation.md`, `tools/hub/harness_sentinel.py`, `tests/harness/test_harness_sentinel_step7.py`
- **Write Set:** `['docs/adr/ADR-0086-harness-governance-and-federation.md','tools/hub/harness_sentinel.py','tests/harness/test_harness_sentinel_step7.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract":"Guide83"},{"contract":"BudgetLedger"}]`
  - **produces:** `[{"contract":"SentinelHealth","fields":{"step_count":"int","keep_base_rate":"float","fallback_rate":"float","noise_floor_pt":"float"}}]`
  - **invariants:** `["observability_read_only","noise_floor_disclosure","backward_compat"]`
- **Goal:** Record ADR-0086 defining human-gated promotion and anonymized federation rules. Extend `HarnessSentinel` from 6 steps to 7 by adding Step 7 (Recursive Harness Evolution Health) reporting `KEEP_BASE` rate, stage fallback rate, `mean_line_jaccard` diversity, `confounded` archive ratio, USD/token drift and `k=1` noise floor without mutating project state. Keep existing 6-step JSON keys backward compatible.
- **Circuit Breaker:** Max Fix Attempts: 2 | Stop on scope drift, missing evidence or authority.
- **Rollback Hook:** `git stash push --include-untracked -m qa-roadmap-M73 -- docs/adr/ADR-0086-harness-governance-and-federation.md tools/hub/harness_sentinel.py tests/harness/test_harness_sentinel_step7.py`
- **Pass Gate:** `python -m pytest -q tests/harness/test_harness_sentinel_step7.py`

### Milestone 74: v9.0.0 — Emit HMAC-signed draft promotion bundles
- **Node ID:** `M74` | **depends_on:** `[M73, M49, M50A]`
- **Compute Tier:** `[Model: Reasoning | Thinking: High]`
- **Files Modified (Max 3):** `tools/harness/promotion_bridge.py`, `tests/harness/test_promotion_bridge.py`
- **Write Set:** `['tools/harness/promotion_bridge.py','tests/harness/test_promotion_bridge.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract":"SentinelHealth"},{"contract":"Decision"},{"contract":"ShipEligibility"}]`
  - **produces:** `[{"contract":"PromotionDraft","fields":{"draft_id":"str","candidate_digest":"str","policy_hash":"str","receipt_hmac":"str"}}]`
  - **invariants:** `["draft_only_no_auto_merge","hmac_bound_candidate","immutable_core_guard"]`
- **Goal:** Package winning harness diffs (never hooks/plugins auto-enabled) into HMAC-signed draft PR/shadow promotion bundles bound to `candidate_digest`, `policy_hash` and `solo_runner` verification receipts. Reuse `heal_pr_automator` draft formatting with strict stale-source refusal and idempotent deduplication. Forbid direct writes to `main`, CI workflows or immutable core files.
- **Circuit Breaker:** Max Fix Attempts: 2 | Stop on scope drift, missing evidence or authority.
- **Rollback Hook:** `git stash push --include-untracked -m qa-roadmap-M74 -- tools/harness/promotion_bridge.py tests/harness/test_promotion_bridge.py`
- **Pass Gate:** `python -m pytest -q tests/harness/test_promotion_bridge.py`

### Milestone 75: v9.0.0 — Gate harness promotion inside `qa_policy` and `/ship`
- **Node ID:** `M75` | **depends_on:** `[M74, M50A]`
- **Compute Tier:** `[Model: Reasoning | Thinking: High]`
- **Files Modified (Max 3):** `tools/orchestration/qa_policy.py`, `tools/orchestration/workflow_cli.py`, `tests/harness/test_harness_ship_gate.py`
- **Write Set:** `['tools/orchestration/qa_policy.py','tools/orchestration/workflow_cli.py','tests/harness/test_harness_ship_gate.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract":"PromotionDraft"},{"contract":"ShipEligibility"}]`
  - **produces:** `[{"contract":"GovernedShip","fields":{"decision_id":"str","allowed":"bool","human_approved":"bool","reasons":"tuple[str, ...]"}}]`
  - **invariants:** `["human_release_approval","no_implicit_publish","read_only_check"]`
- **Goal:** Consume `PromotionDraft` read-only inside `qa_policy` and `/ship` (`workflow_cli.py`), blocking eligibility on tampered HMAC, stale `candidate_digest`, unreviewed plugin/hook drafts, or missing human release-owner approval. Preserve all existing `v8.0.0` `ALLOW`/`DENY`/`HOLD` semantics and verify zero publishing or cleanup side effects when blocked.
- **Circuit Breaker:** Max Fix Attempts: 2 | Stop on scope drift, missing evidence or authority.
- **Rollback Hook:** `git stash push --include-untracked -m qa-roadmap-M75 -- tools/orchestration/qa_policy.py tools/orchestration/workflow_cli.py tests/harness/test_harness_ship_gate.py`
- **Pass Gate:** `python -m pytest -q tests/harness/test_harness_ship_gate.py tests/orchestration/test_workflow_cli_commands.py`

### Milestone 76: v9.0.0 — Exchange anonymized lessons across spokes safely
- **Node ID:** `M76` | **depends_on:** `[M75, M69]`
- **Compute Tier:** `[Model: Reasoning | Thinking: High]`
- **Files Modified (Max 3):** `tools/harness/federation.py`, `tests/harness/test_federation.py`
- **Write Set:** `['tools/harness/federation.py','tests/harness/test_federation.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract":"GovernedShip"},{"contract":"LibraryAdmission"}]`
  - **produces:** `[{"contract":"FederationBundle","fields":{"bundle_id":"str","lesson_count":"int","executables_rejected":"int","digest_sha256":"str"}}]`
  - **invariants:** `["zero_executable_import","adr0084_anonymization","project_scope"]`
- **Goal:** Export/import opt-in anonymized causal lessons via `federated_knowledge_lake` after scrubbing absolute paths, secret patterns and ADR-0084 HMAC canary tokens. Strictly reject any imported executable scripts, `.ts` plugins, or `.codex/hooks.json` entries from external spokes; quarantine imported lessons as `unverified` until re-verified locally by Tier-1 gates.
- **Circuit Breaker:** Max Fix Attempts: 2 | Stop on scope drift, missing evidence or authority.
- **Rollback Hook:** `git stash push --include-untracked -m qa-roadmap-M76 -- tools/harness/federation.py tests/harness/test_federation.py`
- **Pass Gate:** `python -m pytest -q tests/harness/test_federation.py`

### Milestone 77: v9.0.0 — Evaluate held-out QA harness lift vs `k=1` noise floor
- **Node ID:** `M77` | **depends_on:** `[M76, M73]`
- **Compute Tier:** `[Model: Reasoning | Thinking: High]`
- **Files Modified (Max 3):** `tools/report/harness_pilot.py`, `tests/report/test_harness_pilot.py`
- **Write Set:** `['tools/report/harness_pilot.py','tests/report/test_harness_pilot.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract":"FederationBundle"},{"contract":"SentinelHealth"}]`
  - **produces:** `[{"contract":"HarnessPilotReport","fields":{"tasks_evaluated":"int","lift_above_noise":"float","fake_pass_regressions":"int","verdict":"str"}}]`
  - **invariants:** `["noise_floor_gate","unscored_none_excluded","truth_anchor"]`
- **Goal:** Validate held-out manifests spanning `>= 30` independent QA tasks across `web_pom`, `api_contract` and `flaky_triage`, computing `k=1` noise floor, lift margin, unscored `None` counts, `fake_pass_regressions` and total USD/token cost. Hold default enablement whenever lift fails to exceed the `k=1` noise floor, sample size is insufficient, or any fake-pass regression appears.
- **Circuit Breaker:** Max Fix Attempts: 2 | Stop on scope drift, missing evidence or authority.
- **Rollback Hook:** `git stash push --include-untracked -m qa-roadmap-M77 -- tools/report/harness_pilot.py tests/report/test_harness_pilot.py`
- **Pass Gate:** `python -m pytest -q tests/report/test_harness_pilot.py`

### Milestone 78: v9.0.0 — Publish governed harness evolution CLI contract
- **Node ID:** `M78` | **depends_on:** `[M77]`
- **Compute Tier:** `[Model: Reasoning | Thinking: High]`
- **Files Modified (Max 3):** `tools/core/cli_specs.json`, `tools/tools_schema.json`, `tests/core/test_cli_dx_namespaces.py`
- **Write Set:** `['tools/core/cli_specs.json','tools/tools_schema.json','tests/core/test_cli_dx_namespaces.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract":"HarnessPilotReport"}]`
  - **produces:** `[{"contract":"Cli90","fields":{"version":"str","schema_ok":"bool"}}]`
  - **invariants:** `["schema_parity","backward_compat","no_implicit_publish"]`
- **Goal:** Refresh `cli_specs.json` and `tools_schema.json` for `v9.0.0` harness governance commands (`promote`, `federate`, pilot report), verify Node CLI entry-point parity, invalid-arg handling, package inclusion and zero regressions across all `v7.1–v8.3` commands.
- **Circuit Breaker:** Max Fix Attempts: 2 | Stop on scope drift, missing evidence or authority.
- **Rollback Hook:** `git stash push --include-untracked -m qa-roadmap-M78 -- tools/core/cli_specs.json tools/tools_schema.json tests/core/test_cli_dx_namespaces.py`
- **Pass Gate:** `python -m pytest -q tests/core/test_cli_dx_namespaces.py tests/orchestration/test_qa_interfaces.py`

### Milestone 79: v9.1.0 — Select LocalProvider or GitHubProvider by policy
- **Node ID:** `M79` | **depends_on:** `[M78, M76]`
- **Compute Tier:** `[Model: Reasoning | Thinking: High]`
- **Files Modified (Max 3):** `docs/adr/ADR-0088-global-knowledge-network.md`, `tools/orchestration/network_policy.py`, `tests/orchestration/test_network_policy.py`
- **Write Set:** `["docs/adr/ADR-0088-global-knowledge-network.md","tools/orchestration/network_policy.py","tests/orchestration/test_network_policy.py"]`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract":"Cli90"},{"contract":"FederationBundle"}]`
  - **produces:** `[{"contract":"SharingPolicy","fields":{"mode":"str","receive":"bool","contribute":"bool","policy_epoch":"int"}}]`
  - **invariants:** `["private_by_default","repository_isolation","no_implicit_upload","local_verification_required"]`
- **Goal:** Record ADR-0088 and the KnowledgeProvider protocol. Reuse local storage and M76 offline exchange. Define immutable repository identity, private default, separate receive and contribute grants and independent scopes. Keep future self-hosted adapters out of the runtime. Add a recording fake and provider conformance tests. Assert zero calls from Private, default, opt-out, missing settings, unknown provider and legacy paths.
- **Circuit Breaker:** Max Fix Attempts: 2 | Stop on scope drift, missing evidence or authority.
- **Rollback Hook:** `git stash push --include-untracked -m qa-roadmap-M79 -- docs/adr/ADR-0088-global-knowledge-network.md tools/orchestration/network_policy.py tests/orchestration/test_network_policy.py`
- **Pass Gate:** `python -m pytest -q tests/orchestration/test_network_policy.py`

### Milestone 80: v9.1.0 — Project a locally verified lesson into safe fields
- **Node ID:** `M80` | **depends_on:** `[M79, M76, M69]`
- **Compute Tier:** `[Model: Reasoning | Thinking: High]`
- **Files Modified (Max 3):** `tools/orchestration/network_bundle.py`, `tools/harness/federation.py`, `tests/orchestration/test_network_bundle.py`
- **Write Set:** `["tools/orchestration/network_bundle.py","tools/harness/federation.py","tests/orchestration/test_network_bundle.py"]`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract":"SharingPolicy"},{"contract":"FederationBundle"},{"contract":"LibraryAdmission"}]`
  - **produces:** `[{"contract":"LessonCard","fields":{"schema":"int","domain":"str","trigger":"str","check":"str","expected":"str","support_band":"str"}}]`
  - **invariants:** `["private_by_default","repository_isolation","no_implicit_upload","local_verification_required"]`
- **Goal:** Extract portable validation from the accepted M76 contract. M76 must use the shared validator while preserving offline bundle compatibility. Reuse M69 admission, M76 import restrictions and project-scoped selection. A local mapping chooses one bounded tuple from the versioned catalog. Reject unknown combinations, extra fields, raw strings outside enums, duplicate JSON keys, nested payloads and protected markers. No raw rows leave the project. Show a reason when a lesson has no safe representation.
- **Circuit Breaker:** Max Fix Attempts: 2 | Stop on scope drift, missing evidence or authority.
- **Rollback Hook:** `git stash push --include-untracked -m qa-roadmap-M80 -- tools/orchestration/network_bundle.py tools/harness/federation.py tests/orchestration/test_network_bundle.py`
- **Pass Gate:** `python -m pytest -q tests/orchestration/test_network_bundle.py`

### Milestone 81: v9.1.0 — Confirm public disclosure before the first GitHub write
- **Node ID:** `M81` | **depends_on:** `[M80, M79]`
- **Compute Tier:** `[Model: Reasoning | Thinking: High]`
- **Files Modified (Max 3):** `tools/orchestration/network_consent.py`, `tests/orchestration/test_network_consent.py`
- **Write Set:** `["tools/orchestration/network_consent.py","tests/orchestration/test_network_consent.py"]`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract":"LessonCard"},{"contract":"SharingPolicy"}]`
  - **produces:** `[{"contract":"ContributionGrant","fields":{"digest":"str","audience":"str","endpoint_id":"str","expires_utc":"str","policy_epoch":"int"}}]`
  - **invariants:** `["private_by_default","repository_isolation","no_implicit_upload","local_verification_required"]`
- **Goal:** Offline preview shows exact bounded JSON, target audience, proposed repo, account and attribution when known, branch, commit and PR text, potential public visibility at fork push and persistence limits. Refuse secrets in payload, path or metadata. Resolve identity before final confirmation. Bind one grant to the planned writes and visibility. Deny changes, replay, managed-policy denial, expired approval and unattended confirmation. Store receipts outside the repo.
- **Circuit Breaker:** Max Fix Attempts: 2 | Stop on scope drift, missing evidence or authority.
- **Rollback Hook:** `git stash push --include-untracked -m qa-roadmap-M81 -- tools/orchestration/network_consent.py tests/orchestration/test_network_consent.py`
- **Pass Gate:** `python -m pytest -q tests/orchestration/test_network_consent.py`

### Milestone 82: v9.1.0 — Verify signed GitHub release manifests and revocations
- **Node ID:** `M82` | **depends_on:** `[M81]`
- **Compute Tier:** `[Model: Reasoning | Thinking: High]`
- **Files Modified (Max 3):** `tools/network_signature.js`, `tools/orchestration/network_trust.py`, `tests/orchestration/test_network_trust.py`
- **Write Set:** `["tools/network_signature.js","tools/orchestration/network_trust.py","tests/orchestration/test_network_trust.py"]`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract":"ContributionGrant"}]`
  - **produces:** `[{"contract":"VerifiedManifest","fields":{"audience":"str","sequence":"int","key_id":"str","digest":"str","expires_utc":"str"}}]`
  - **invariants:** `["private_by_default","repository_isolation","no_implicit_upload","local_verification_required"]`
- **Goal:** Use Node built-in crypto and pinned Ed25519 operator public keys with a packaged fixed helper. Bind M82 fields to destination identity, sequence, source commit, expiry and asset digests. Use offline fixture keys only. Verify key rotation, cross-repository substitution, replay, missing runtime and malformed manifests. Preserve offline QA. No signing secret on clients or fork jobs.
- **Circuit Breaker:** Max Fix Attempts: 2 | Stop on scope drift, missing evidence or authority.
- **Rollback Hook:** `git stash push --include-untracked -m qa-roadmap-M82 -- tools/network_signature.js tools/orchestration/network_trust.py tests/orchestration/test_network_trust.py`
- **Pass Gate:** `python -m pytest -q tests/orchestration/test_network_trust.py`

### Milestone 83: v9.1.0 — Bind GitHub API access to approved repositories
- **Node ID:** `M83` | **depends_on:** `[M82, M80]`
- **Compute Tier:** `[Model: Reasoning | Thinking: High]`
- **Files Modified (Max 3):** `tools/orchestration/network_github.py`, `tests/orchestration/test_network_github.py`
- **Write Set:** `["tools/orchestration/network_github.py","tests/orchestration/test_network_github.py"]`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract":"VerifiedManifest"},{"contract":"LessonCard"}]`
  - **produces:** `[{"contract":"GitHubBinding","fields":{"repository_id":"str","visibility":"str","account":"str"}}]`
  - **invariants:** `["private_by_default","repository_isolation","no_implicit_upload","local_verification_required"]`
- **Goal:** Implement GitHubProvider registration, request adapter and approved destination resolution. Use GitHub REST for read-only public assets and authenticated private operations. Leverage configured gh credentials where available. Validate the actual repository ID, owner, fork parent, visibility and account. Test missing permissions, changed owner, denied private access, no credential forwarding, rate limiting and the local provider contract. Inject test transport and clock.
- **Circuit Breaker:** Max Fix Attempts: 2 | Stop on scope drift, missing evidence or authority.
- **Rollback Hook:** `git stash push --include-untracked -m qa-roadmap-M83 -- tools/orchestration/network_github.py tests/orchestration/test_network_github.py`
- **Pass Gate:** `python -m pytest -q tests/orchestration/test_network_github.py`

### Milestone 84: v9.1.0 — Validate card-only PRs and reproduce the lesson
- **Node ID:** `M84` | **depends_on:** `[M83, M80]`
- **Compute Tier:** `[Model: Reasoning | Thinking: High]`
- **Files Modified (Max 3):** `tools/hub/network_moderation.py`, `templates/knowledge_repo/validate.yml`, `tests/core/test_network_moderation.py`
- **Write Set:** `["tools/hub/network_moderation.py","templates/knowledge_repo/validate.yml","tests/core/test_network_moderation.py"]`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract":"GitHubBinding"},{"contract":"LessonCard"}]`
  - **produces:** `[{"contract":"ModerationRecord","fields":{"head_sha":"str","card_digest":"str","decision":"str","proof_ref":"str"}}]`
  - **invariants:** `["private_by_default","repository_isolation","no_implicit_upload","local_verification_required"]`
- **Goal:** Provide an inert validation workflow template for the dedicated repo and a pinned validator. Separate read-only fork feedback from the authoritative trusted head check. Scan the entire diff and validate bytes with M80. Reuse github_pr_annotator workflow annotations with fixed reason codes. Run a controlled catalog fixture plus negative control. Reject data or workflow changes outside the allowed path, self-approval, stale heads and missing independent review. No contributor code execution.
- **Circuit Breaker:** Max Fix Attempts: 2 | Stop on scope drift, missing evidence or authority.
- **Rollback Hook:** `git stash push --include-untracked -m qa-roadmap-M84 -- tools/hub/network_moderation.py templates/knowledge_repo/validate.yml tests/core/test_network_moderation.py`
- **Pass Gate:** `python -m pytest -q tests/core/test_network_moderation.py`

### Milestone 85: v9.1.0 — Package a signed GitHub Release independently of Hub
- **Node ID:** `M85` | **depends_on:** `[M84, M83, M82]`
- **Compute Tier:** `[Model: Reasoning | Thinking: High]`
- **Files Modified (Max 3):** `tools/hub/network_release.py`, `templates/knowledge_repo/release.yml`, `tests/core/test_network_release.py`
- **Write Set:** `["tools/hub/network_release.py","templates/knowledge_repo/release.yml","tests/core/test_network_release.py"]`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract":"ModerationRecord"},{"contract":"GitHubBinding"},{"contract":"VerifiedManifest"}]`
  - **produces:** `[{"contract":"KnowledgeRelease","fields":{"repository_id":"str","tag":"str","sequence":"int","manifest_digest":"str"}}]`
  - **invariants:** `["private_by_default","repository_isolation","no_implicit_upload","local_verification_required"]`
- **Goal:** Generate a deterministic full snapshot from the protected reviewed tree. Validate the retained cards and cumulative revoked registry. Reuse SHA-pinned Actions and product release verification patterns in a separate template with no npm, package tag, product workflow or push to main. Stage draft, sign, verify uploaded assets, then publish only after environment approval. Guard decoupled rebuilds on expiry, version races, interrupted drafts and duplicate tags. Use fixture assets and dry runs only for tests.
- **Circuit Breaker:** Max Fix Attempts: 2 | Stop on scope drift, missing evidence or authority.
- **Rollback Hook:** `git stash push --include-untracked -m qa-roadmap-M85 -- tools/hub/network_release.py templates/knowledge_repo/release.yml tests/core/test_network_release.py`
- **Pass Gate:** `python -m pytest -q tests/core/test_network_release.py`

### Milestone 86: v9.1.0 — Create and reconcile one approved contribution PR
- **Node ID:** `M86` | **depends_on:** `[M85, M81, M79, M83]`
- **Compute Tier:** `[Model: Reasoning | Thinking: High]`
- **Files Modified (Max 3):** `tools/orchestration/network_client.py`, `tests/orchestration/test_network_client.py`
- **Write Set:** `["tools/orchestration/network_client.py","tests/orchestration/test_network_client.py"]`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract":"KnowledgeRelease"},{"contract":"ContributionGrant"},{"contract":"SharingPolicy"},{"contract":"GitHubBinding"}]`
  - **produces:** `[{"contract":"DeliveryStatus","fields":{"request_id":"str","state":"str","pr_number":"int","head_sha":"str"}}]`
  - **invariants:** `["private_by_default","repository_isolation","no_implicit_upload","local_verification_required"]`
- **Goal:** Implement the submit adapter via the M83 transport with a user-owned approved public fork or a permitted private same-repo branch. Reuse head/base checking patterns in ci_auto_heal.yml. Serialize only the exact confirmed card and fixed metadata. Never push the active project. Keep a durable local receipt before each write. Reconcile a timeout at every step and require fresh approval on changed identity, bytes, exposure or plan. Test stale forks, closed PRs, rate limits, blocked workflows and no duplicate PRs.
- **Circuit Breaker:** Max Fix Attempts: 2 | Stop on scope drift, missing evidence or authority.
- **Rollback Hook:** `git stash push --include-untracked -m qa-roadmap-M86 -- tools/orchestration/network_client.py tests/orchestration/test_network_client.py`
- **Pass Gate:** `python -m pytest -q tests/orchestration/test_network_client.py`

### Milestone 87: v9.1.0 — Handle withdrawal requests and signed recall
- **Node ID:** `M87` | **depends_on:** `[M86, M83, M85]`
- **Compute Tier:** `[Model: Reasoning | Thinking: High]`
- **Files Modified (Max 3):** `tools/orchestration/network_client.py`, `tools/hub/network_release.py`, `tests/core/test_network_withdrawal.py`
- **Write Set:** `["tools/orchestration/network_client.py","tools/hub/network_release.py","tests/core/test_network_withdrawal.py"]`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract":"DeliveryStatus"},{"contract":"GitHubBinding"},{"contract":"KnowledgeRelease"}]`
  - **produces:** `[{"contract":"WithdrawalReceipt","fields":{"card_digest":"str","sequence":"int","state":"str"}}]`
  - **invariants:** `["private_by_default","repository_isolation","no_implicit_upload","local_verification_required"]`
- **Goal:** Require owner authorization for closing a pending PR or requesting recall of an accepted digest. Preview any new public metadata. Maintain an independent protected revocation path for maintainers. Enforce cumulative denylist checks on every release, including recovery and key rotation. Never mark a request as erased or effective before publication. Test a close-vs-merge race, repeated withdrawal, client opt-out and old tags. No destructive history rewrite.
- **Circuit Breaker:** Max Fix Attempts: 2 | Stop on scope drift, missing evidence or authority.
- **Rollback Hook:** `git stash push --include-untracked -m qa-roadmap-M87 -- tools/orchestration/network_client.py tools/hub/network_release.py tests/core/test_network_withdrawal.py`
- **Pass Gate:** `python -m pytest -q tests/core/test_network_withdrawal.py`

### Milestone 88: v9.1.0 — Download signed domain assets into quarantine
- **Node ID:** `M88` | **depends_on:** `[M87, M82, M79, M83, M85]`
- **Compute Tier:** `[Model: Reasoning | Thinking: High]`
- **Files Modified (Max 3):** `tools/orchestration/network_client.py`, `tools/orchestration/network_inbox.py`, `tests/orchestration/test_network_inbox.py`
- **Write Set:** `["tools/orchestration/network_client.py","tools/orchestration/network_inbox.py","tests/orchestration/test_network_inbox.py"]`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract":"WithdrawalReceipt"},{"contract":"VerifiedManifest"},{"contract":"SharingPolicy"},{"contract":"GitHubBinding"},{"contract":"KnowledgeRelease"}]`
  - **produces:** `[{"contract":"QuarantineBatch","fields":{"audience":"str","accepted":"int","rejected":"int","sequence":"int"}}]`
  - **invariants:** `["private_by_default","repository_isolation","no_implicit_upload","local_verification_required"]`
- **Goal:** Resolve one GitHub release, verify its pinned manifest and cumulative revocation list, then fetch only subscribed domain packs. Bound sizes before decode. Atomically advance a project-specific cursor after validation. Enforce verified revocations even if the new pack download fails. A 304 alone cannot renew an expired manifest. Cover 200, 302, 304, 403, 404 and 429, interrupted assets, cache substitution, skipped versions, conflicting sequences and revoked private access.
- **Circuit Breaker:** Max Fix Attempts: 2 | Stop on scope drift, missing evidence or authority.
- **Rollback Hook:** `git stash push --include-untracked -m qa-roadmap-M88 -- tools/orchestration/network_client.py tools/orchestration/network_inbox.py tests/orchestration/test_network_inbox.py`
- **Pass Gate:** `python -m pytest -q tests/orchestration/test_network_inbox.py`

### Milestone 89: v9.1.0 — Recheck each lesson before local use
- **Node ID:** `M89` | **depends_on:** `[M88, M69, M76]`
- **Compute Tier:** `[Model: Reasoning | Thinking: High]`
- **Files Modified (Max 3):** `tools/orchestration/network_admission.py`, `tools/harness/experience_library.py`, `tests/orchestration/test_network_admission.py`
- **Write Set:** `["tools/orchestration/network_admission.py","tools/harness/experience_library.py","tests/orchestration/test_network_admission.py"]`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract":"QuarantineBatch"},{"contract":"LibraryAdmission"},{"contract":"FederationBundle"}]`
  - **produces:** `[{"contract":"LocalLessonStatus","fields":{"lesson_digest":"str","local_verdict":"str","usable":"bool"}}]`
  - **invariants:** `["private_by_default","repository_isolation","no_implicit_upload","local_verification_required"]`
- **Goal:** Map an unverified card to a trusted local test recipe. Reuse M76 quarantine semantics and M69–M70 admission, TTL and collision checks. Keep only a bounded reference with provenance. On every retrieval recheck network lease, scope, tombstone, local proof and policy. Do not change offline library behavior for local entries. No compatible fixture means unverified. Test rejection despite popularity, cross-domain reads, clock drift, cleanup after opt-out and no write into prompts, CI or skills.
- **Circuit Breaker:** Max Fix Attempts: 2 | Stop on scope drift, missing evidence or authority.
- **Rollback Hook:** `git stash push --include-untracked -m qa-roadmap-M89 -- tools/orchestration/network_admission.py tools/harness/experience_library.py tests/orchestration/test_network_admission.py`
- **Pass Gate:** `python -m pytest -q tests/orchestration/test_network_admission.py`

### Milestone 90: v9.1.0 — Expose explicit network operations
- **Node ID:** `M90` | **depends_on:** `[M89, M79, M81, M86, M87]`
- **Compute Tier:** `[Model: Reasoning | Thinking: High]`
- **Files Modified (Max 3):** `tools/orchestration/qa_platform.py`, `tools/orchestration/qa_routes.py`, `tests/orchestration/test_network_cli.py`
- **Write Set:** `["tools/orchestration/qa_platform.py","tools/orchestration/qa_routes.py","tests/orchestration/test_network_cli.py"]`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract":"LocalLessonStatus"},{"contract":"SharingPolicy"},{"contract":"ContributionGrant"},{"contract":"DeliveryStatus"},{"contract":"WithdrawalReceipt"}]`
  - **produces:** `[{"contract":"NetworkResult","fields":{"operation":"str","state":"str","reason_code":"str"}}]`
  - **invariants:** `["private_by_default","repository_isolation","no_implicit_upload","local_verification_required"]`
- **Goal:** Register qa network through the existing parser and route registry. Use lazy imports and a tagged renderer. Status, preview, subscribe and disable stay offline. Require explicit mutating operations. Preserve qa sync, qa guide, qa harness and MCP behavior. Test CLI JSON and text, no-stdin, unsupported command, exact preview, refusal, no credential leakage and offline withdrawal instructions under Private. Support status, preview, subscribe, submit, pull, verify, withdraw and disable. Provide an offline way to select eligible local lesson references, load trusted policies and render the exact authorized destination.
- **Circuit Breaker:** Max Fix Attempts: 2 | Stop on scope drift, missing evidence or authority.
- **Rollback Hook:** `git stash push --include-untracked -m qa-roadmap-M90 -- tools/orchestration/qa_platform.py tools/orchestration/qa_routes.py tests/orchestration/test_network_cli.py`
- **Pass Gate:** `python -m pytest -q tests/orchestration/test_network_cli.py`

### Milestone 91: v9.1.0 — Publish command discovery and schema
- **Node ID:** `M91` | **depends_on:** `[M90]`
- **Compute Tier:** `[Model: Reasoning | Thinking: High]`
- **Files Modified (Max 3):** `tools/core/cli_specs.json`, `tools/tools_schema.json`, `tests/core/test_cli_dx_namespaces.py`
- **Write Set:** `["tools/core/cli_specs.json","tools/tools_schema.json","tests/core/test_cli_dx_namespaces.py"]`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract":"NetworkResult"}]`
  - **produces:** `[{"contract":"Cli91","fields":{"version":"str","schema_ok":"bool"}}]`
  - **invariants:** `["private_by_default","repository_isolation","no_implicit_upload","local_verification_required"]`
- **Goal:** Append bilingual examples, named operations and schema arguments without reordering existing examples. Categorize client helpers and maintainer-only validators and release tools. Assert Python and Node parity from disposable roots, no suggested command auto-executes, and existing v9.0 routes remain stable.
- **Circuit Breaker:** Max Fix Attempts: 2 | Stop on scope drift, missing evidence or authority.
- **Rollback Hook:** `git stash push --include-untracked -m qa-roadmap-M91 -- tools/core/cli_specs.json tools/tools_schema.json tests/core/test_cli_dx_namespaces.py`
- **Pass Gate:** `python -m pytest -q tests/core/test_cli_dx_namespaces.py`

### Milestone 92: v9.1.0 — Verify installed client and isolated service boundaries
- **Node ID:** `M92` | **depends_on:** `[M91]`
- **Compute Tier:** `[Model: Reasoning | Thinking: High]`
- **Files Modified (Max 3):** `package.json`, `tests/core/test_packaging_npm.py`, `tests/core/test_packaging_wheel.py`
- **Write Set:** `["package.json","tests/core/test_packaging_npm.py","tests/core/test_packaging_wheel.py"]`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract":"Cli91"}]`
  - **produces:** `[{"contract":"NetworkPackages","fields":{"npm_ok":"bool","wheel_ok":"bool"}}]`
  - **invariants:** `["private_by_default","repository_isolation","no_implicit_upload","local_verification_required"]`
- **Goal:** Recheck accepted M78 packaging. If still necessary, request the repository-required approval for a packaging-only allowlist edit to ship tools/network_signature.js. No dependency changes. Smoke test packed npm and wheel outside the checkout, with no tools/hub dependency for default or client flows. Keep tools/hub exclusions. Test signed public reads via fixtures, with no gh requirement for public downloads. On clients lacking optional v9.0 runtime support, allow verified quarantine only and report unavailable local admission. Exclude private keys, user history and local databases from the knowledge feature. No server listener may start.
- **Circuit Breaker:** Max Fix Attempts: 2 | Stop on scope drift, missing evidence or authority.
- **Rollback Hook:** `git stash push --include-untracked -m qa-roadmap-M92 -- package.json tests/core/test_packaging_npm.py tests/core/test_packaging_wheel.py`
- **Pass Gate:** `python -m pytest -q tests/core/test_packaging_npm.py tests/core/test_packaging_wheel.py`

### Milestone 93: v9.1.0 — Regenerate bilingual references
- **Node ID:** `M93` | **depends_on:** `[M92]`
- **Compute Tier:** `[Model: Reasoning | Thinking: High]`
- **Files Modified (Max 3):** `docs/CLI_REFERENCE.md`, `docs/CLI_REFERENCE.en.md`, `tests/core/test_command_discovery.py`
- **Write Set:** `["docs/CLI_REFERENCE.md","docs/CLI_REFERENCE.en.md","tests/core/test_command_discovery.py"]`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract":"NetworkPackages"}]`
  - **produces:** `[{"contract":"NetworkHelp","fields":{"examples":"int","parity":"bool"}}]`
  - **invariants:** `["private_by_default","repository_isolation","no_implicit_upload","local_verification_required"]`
- **Goal:** Generate references via python tools/lint/cli_schema_sentinel.py --sync-cli-docs. Exercise search in both languages, default privacy and zero-dispatch examples. Check --check-cli-docs and all legacy aliases.
- **Circuit Breaker:** Max Fix Attempts: 2 | Stop on scope drift, missing evidence or authority.
- **Rollback Hook:** `git stash push --include-untracked -m qa-roadmap-M93 -- docs/CLI_REFERENCE.md docs/CLI_REFERENCE.en.md tests/core/test_command_discovery.py`
- **Pass Gate:** `python -m pytest -q tests/core/test_command_discovery.py && python tools/lint/cli_schema_sentinel.py --check --check-cli-docs --json`

### Milestone 94: v9.1.0 — Document client choices and repository bootstrap
- **Node ID:** `M94` | **depends_on:** `[M93]`
- **Compute Tier:** `[Model: Reasoning | Thinking: High]`
- **Files Modified (Max 3):** `docs/guides/GLOBAL_KNOWLEDGE_NETWORK.en.md`, `docs/guides/GLOBAL_KNOWLEDGE_NETWORK.vi.md`, `tests/report/test_docs_site_generator.py`
- **Write Set:** `["docs/guides/GLOBAL_KNOWLEDGE_NETWORK.en.md","docs/guides/GLOBAL_KNOWLEDGE_NETWORK.vi.md","tests/report/test_docs_site_generator.py"]`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract":"NetworkHelp"}]`
  - **produces:** `[{"contract":"NetworkGuide","fields":{"languages":"int","broken_links":"int"}}]`
  - **invariants:** `["private_by_default","repository_isolation","no_implicit_upload","local_verification_required"]`
- **Goal:** Document client modes, gh login, controlled contributor fork or private branch, visibility, opt-out, incident channel and recall limits. Include a reproducible separate-repo bootstrap runbook for template placement, CODEOWNERS, PR settings, trusted validation, protected signing and recovery. Cover private-plan constraints, quotas and key rotation. Verify bilingual examples, links and absence of product-release side effects. Do not create or configure the proposed repository here.
- **Circuit Breaker:** Max Fix Attempts: 2 | Stop on scope drift, missing evidence or authority.
- **Rollback Hook:** `git stash push --include-untracked -m qa-roadmap-M94 -- docs/guides/GLOBAL_KNOWLEDGE_NETWORK.en.md docs/guides/GLOBAL_KNOWLEDGE_NETWORK.vi.md tests/report/test_docs_site_generator.py`
- **Pass Gate:** `python -m pytest -q tests/report/test_docs_site_generator.py`

### Milestone 95: v9.1.0 — Rehearse the GitHub network and decide readiness
- **Node ID:** `M95` | **depends_on:** `[M94, M89, M90, M92, M84, M85, M86, M87, M88]`
- **Compute Tier:** `[Model: Reasoning | Thinking: High]`
- **Files Modified (Max 3):** `tools/report/network_pilot.py`, `tests/report/test_network_pilot.py`, `tests/orchestration/test_network_e2e.py`
- **Write Set:** `["tools/report/network_pilot.py","tests/report/test_network_pilot.py","tests/orchestration/test_network_e2e.py"]`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract":"NetworkGuide"},{"contract":"LocalLessonStatus"},{"contract":"NetworkResult"},{"contract":"NetworkPackages"},{"contract":"ModerationRecord"},{"contract":"KnowledgeRelease"},{"contract":"DeliveryStatus"},{"contract":"WithdrawalReceipt"},{"contract":"QuarantineBatch"}]`
  - **produces:** `[{"contract":"NetworkPilotReport","fields":{"eligible":"bool","leaks":"int","unauthorized":"int","accepted":"int"}}]`
  - **invariants:** `["private_by_default","repository_isolation","no_implicit_upload","local_verification_required"]`
- **Goal:** Run TC-60 through recorded transports, isolated clients, a temporary knowledge repository, simulated fork and trusted fixture signing. Exercise the same validator and release templates destined for GitHub. Record actual independent checks, missing controls, privacy outcomes and useful local effects. Separate synthetic and approved GitHub pilot evidence. Require independent QA, privacy and maintainer sign-off. Never enable users automatically.
- **Circuit Breaker:** Max Fix Attempts: 2 | Stop on scope drift, missing evidence or authority.
- **Rollback Hook:** `git stash push --include-untracked -m qa-roadmap-M95 -- tools/report/network_pilot.py tests/report/test_network_pilot.py tests/orchestration/test_network_e2e.py`
- **Pass Gate:** `python -m pytest -q tests/report/test_network_pilot.py tests/orchestration/test_network_e2e.py`

## 4. Verification Matrix ("Define the Exam in the Plan")

These commands are for the target version. A missing suite, skipped required job or empty collection cannot satisfy a release criterion.

| ID | Test Scenario | Input / Precondition | Expected Output / Assertion | Verification Command |
|---|---|---|---|---|
| **TC-01** | Positive (Happy Path) | Known test histories and a file with two parameter values | Stable distinct IDs, per-case milliseconds, complete selection and no secret text | `python -m pytest -q tests/orchestration/test_qa_evidence.py tests/orchestration/test_qa_history.py` |
| **TC-02** | Negative (Error Handling) | Malformed JUnit, false-green exit, missing shard or altered candidate digest | No clean decision, explicit failure or block, no publisher calls | `python -m pytest -q tests/orchestration/test_qa_evidence.py tests/orchestration/test_qa_merge.py tests/design/test_qa_release_policy.py` |
| **TC-03** | Boundary (Empty Input) | New project, 9 vs 10 comparable trials, absent labels, stale model, zero eligible defects | Insufficient evidence and full rules-based order, no promotion | `python -m pytest -q tests/orchestration/test_qa_stability.py tests/orchestration/test_qa_rank.py` |
| **TC-04** | Resilience / CLI Contract | Old and new reports, MCP, invalid input, interrupted retries | Read-only review, predictable JSON, stable exit codes and no duplicate side effects | `python -m pytest -q tests/core/test_cli_dx_namespaces.py tests/orchestration/test_qa_interfaces.py tests/orchestration/test_qa_cycle.py` |
| **TC-05** | Product defect vs locator | Button moves, then a valid locator reaches an incorrect total | Only the first admits a verified locator draft. The second remains red | `python -m pytest -q tests/orchestration/test_qa_repair.py tests/orchestration/test_qa_proposal.py` |
| **TC-06** | Team isolation and Jira | Partition, replay, incompatible permissions, timeout after create | Equal authorized state, zero leaks, one linked issue, fix-bound retest | `python -m pytest -q tests/orchestration/test_qa_sync.py tests/orchestration/test_qa_issues.py tests/orchestration/test_qa_lifecycle.py` |
| **TC-07** | Production learning | Synthetic incident with known oracle, adversarial text and duplicate input | One verified regression proposal for the eligible incident only | `python -m pytest -q tests/orchestration/test_qa_incidents.py tests/orchestration/test_qa_regression.py` |
| **TC-08** | Release orchestration | Rehearse multi-channel and single-target workflows with instrumented fake publishers | Eligibility bound to exact candidate, zero calls on failure, hold or stale evidence | `python -m pytest -q tests/design/test_qa_release_policy.py tests/report/test_rc_evidence.py tests/report/test_release_pilot.py` |
| **TC-09** | Unified Workflow Integration | Bound project fixture and adverse inputs at M5A | Import a run from two entry points and count it once. Reject conflicting bytes, incomplete reports, missing scope, foreign project and stale bindings. Count zero runner invocations for reads and duplicate delivery. | `python -m pytest -q tests/orchestration/test_qa_workflow_bridge.py` |
| **TC-10** | Link /manual cases to automation | Bound project fixture and adverse inputs at M5B | Link one manual case to two parameter variants and reverse the lookup. Reject cross-project IDs. Flag missing or ambiguous IDs without guesswork. Reimport the mapping without duplicates and prove that automation success leaves manual status unchanged. | `python -m pytest -q tests/orchestration/test_qa_workflow_manual.py tests/orchestration/test_workflow_cli_commands.py` |
| **TC-11** | Record /solo evidence without a second run | Bound project fixture and adverse inputs at M5C | Instrument a real pytest and a Playwright fixture. One invocation per required trial, one history entry per eligible attempt and no invocation by the adapter. Replaying a receipt does not duplicate data. Missing or corrupt evidence never becomes a pass or a substitute for a required run. | `python -m pytest -q tests/orchestration/test_qa_workflow_solo.py tests/orchestration/test_solo_runner.py` |
| **TC-12** | Inform /super-plan with case history | Bound project fixture and adverse inputs at M11A | Compare routing for an identical diff with known failures, a fresh project, a stale model and an inaccessible history. Verify predictable baseline fallback, identical mandatory scope, zero test executions and no history writes. | `python -m pytest -q tests/orchestration/test_qa_workflow_risk.py tests/design/test_super_plan_reasoning_upgrades.py` |
| **TC-13** | Return verified /debug findings through qa feedback | Bound project fixture and adverse inputs at M16A | Confirm one cause twice and get one label. Deny unauthorized writes. Missing evidence and unknown diagnoses leave the label unset. A confirmed correction references its predecessor and changes future ranking without changing the old outcome. | `python -m pytest -q tests/orchestration/test_qa_workflow_debug.py tests/orchestration/test_workflow_cli_commands.py` |
| **TC-14** | Attach qa review evidence to /review | Bound project fixture and adverse inputs at M16B | A matching run is cited once with its ID. A changed working tree, missing artifact or unrelated green run cannot satisfy required proof. A failing source review remains failing despite green QA. Verify zero new test launches and zero QA writes. | `python -m pytest -q tests/orchestration/test_qa_workflow_review.py tests/orchestration/test_senior_code_review.py` |
| **TC-15** | Share allocation and results with /teamwork | Bound project fixture and adverse inputs at M27A | Exercise two isolated worker identities, worker loss, late result, duplicate receipt and different checkout digests. Require serial parity for one source, retain original failures and block incomplete merges. Default /solo must neither launch agents nor opt into remote execution. | `python -m pytest -q tests/orchestration/test_qa_workflow_teamwork.py tests/orchestration/test_workflow_cli_commands.py` |
| **TC-16** | Evaluate /ship eligibility with the release policy | Bound project fixture and adverse inputs at M50A | Use fake destinations for matching ALLOW, confirmed failure, stale receipt, incomplete shard and missing review approval. Require consistent decisions across /ship and CI for identical policy inputs, no publishing side effect and no cleanup when blocked. | `python -m pytest -q tests/orchestration/test_qa_workflow_ship.py tests/orchestration/test_workflow_cli_commands.py` |
| **TC-17** | M23A · Resolve one effective human decision | Confirm a product defect twice, correct it to environment, then supply an older or conflicting correction. | One effective label at most. Replaying never resurrects the old decision. A conflict yields unknown. | `python -m pytest -q tests/orchestration/test_qa_diagnosis.py` |
| **TC-18** | M23B · Rebuild labels from corrected evidence | Rebuild twice after a product-to-environment correction with a stale .label sidecar. Repeat with cluster-only confirmation. | The product count falls from 1 to 0 and stays there. Each eligible member contributes once. Original failed runs survive. | `python -m pytest -q tests/orchestration/test_qa_dataset.py` |
| **TC-19** | M23C · Keep comparable trials together | Mix five Dev failures with five staging passes, then mix revisions. Compare nine and ten valid trials with retries. | Mixed groups and nine trials are insufficient. Ten comparable trials follow M4 exactly. Both views agree. | `python -m pytest -q tests/orchestration/test_qa_platform.py` |
| **TC-20** | M23D · Separate builds and future feedback | Place one build on both sides of a cutoff with different run IDs and a late correction. Include a second build of the same revision. | No shared build or revision across train and validation. Future decisions cannot change earlier training. Unverifiable windows cannot promote. | `python -m pytest -q tests/orchestration/test_qa_dataset.py` |
| **TC-21** | M23E · Count only defects found within budget | The only failing case finishes at 90 ms of 100 ms. Repeat at exactly 20 ms and just after 20 ms, with real file order differing from predicted case order. | Recall at 20% is 0.0, 1.0 and 0.0 respectively. No credit before completion, no dropped tests and no promotion on empty evidence. | `python -m pytest -q tests/orchestration/test_qa_rank.py` |
| **TC-22** | M23F · Prevent private case names escaping | Inject CUSTOMER_DEMO_182 outside brackets and in nested suites. Export new and legacy projections twice. | Zero raw canaries in generated JSON, database views, logs, CLI and MCP output. Distinct cases remain distinguishable. | `python -m pytest -q tests/orchestration/test_qa_signal.py` |
| **TC-23** | M23G · Reject ambiguous browser targets | Offer Pay beside Pay later, duplicate Pay, disabled Pay, a wrong frame and one valid renamed target in a real browser. | Only the unique intended action may proceed. No click on a substitute or ambiguous element. | `python -m pytest -q tests/orchestration/test_qa_locator.py tests/orchestration/test_qa_browser_targets.py` |
| **TC-24** | M23H · Bind repair to unchanged source | Change only a different line before applying and again after validation but before draft creation. Replay a valid proposal. | No overwrite, publication or positive feedback for stale input. One valid draft at most per authorized candidate. | `python -m pytest -q tests/orchestration/test_qa_proposal.py` |
| **TC-25** | M23I · Require the intended negative failure | Break the tax expectation but fail earlier on a missing locator, timeout or setup. Compare a genuine wrong-tax assertion. | Only the intended assertion proves the control. Every other cause blocks learning and draft creation. Replaying preserves the original verdict. | `python -m pytest -q tests/orchestration/test_qa_repair.py` |
| **TC-26** | M23J · Close three Bandit warnings | Compare filtered and unfiltered reads on two projects, empty history, boundary limits and combined filters. | Identical scoped reads. All three B608 findings clear with no new exclusions. | `python -m pytest -q tests/orchestration/test_qa_history.py` |
| **TC-27** | M23K · Simplify dataset without changing behavior | Compare before and after for identical sample IDs, label cutoffs and split membership. | All observations match the accepted contract. No new maintainability violation, baseline increase or waiver. | `python -m pytest -q tests/orchestration/test_qa_dataset.py` |
| **TC-28** | M23L · Simplify evidence without changing behavior | Compare before and after for both runner formats, sanitized identities, retries, missing durations and malformed reports. | All observations match the accepted contract. No new maintainability violation, baseline increase or waiver. | `python -m pytest -q tests/orchestration/test_qa_evidence.py` |
| **TC-29** | M23M · Simplify risk routing without changing behavior | Compare before and after for unchanged tier boundaries, unavailable QA data and read-only behavior. | All observations match the accepted contract. No new maintainability violation, baseline increase or waiver. | `python -m pytest -q tests/orchestration/test_qa_workflow_risk.py` |
| **TC-30** | M23N · Simplify green certification without changing behavior | Compare before and after for failed, missing and mismatched receipts, exit codes and exactly-once import. | All observations match the accepted contract. No new maintainability violation, baseline increase or waiver. | `python -m pytest -q tests/orchestration/test_qa_workflow_solo.py` |
| **TC-31** | M23O · Simplify debug feedback without changing behavior | Compare before and after for denied, duplicate, corrected and valid feedback with unchanged command output. | All observations match the accepted contract. No new maintainability violation, baseline increase or waiver. | `python -m pytest -q tests/orchestration/test_qa_workflow_debug.py` |
| **TC-32** | M23P · Measure learning on real history | Use at least 500 real training labels with 50 product positives, then three independent future windows with at least 10 positives each. Include an insufficient set. | Require at least +5 percentage points recall at 20% time versus rules, no worse Brier and no missing tests in each window. Otherwise stay in shadow and block M24. | `python -m pytest -q tests/report/test_qa_learning_pilot.py` |
| **TC-33** | M23Q · Measure independent failure analysis | Hold out at least 100 real independent product incidents and 100 automation incidents. Include abstentions and replayed incidents. | Require precision of at least 90% for each group, combined coverage at least 70% and pairwise cluster F1 at least 0.85. A synthetic 260/260 cannot qualify. | `python -m pytest -q tests/report/test_qa_diagnosis_pilot.py` |
| **TC-34** | M23R · Verify repairs in real browsers | Per runner preselect 20 recoverable changes and at least 20 negative cases including product defects, ambiguous elements, stale source and wrong failure causes. | At least 16 of 20 verified per runner and zero incorrect approvals across all negatives. No skipped runner or pooled results. Keep every original failed verdict. | `python -m pytest -q tests/report/test_qa_healing_pilot.py` |
| **TC-35** | M23S · Decide whether distributed work may start | Try missing, duplicate, expired, contradictory or wrong-revision receipts, skipped jobs, open findings, a dirty checkout and an unapproved pilot. Repeat with one complete manifest. | Every adverse input blocks M24. Only complete evidence yields READY for the exact candidate. Rechecking is deterministic and cannot trigger publishing. | `python -m pytest -q tests/report/test_qa_readiness.py` |
| **TC-36** | M55 · Editable surface and immutable boundaries | Oversized always-on text, untriggered skill, missing script ref, path traversal, edit to `verify_all.py`/`author_integrity.py`/`qa_policy.py` | 100% rejected with actionable diagnostics; valid surface passes with Jaccard diversity score | `python -m pytest -q tests/harness/test_surface.py` |
| **TC-37** | M56 · SHA-256 runmark and cross-OS lock | Changed harness byte, changed task input, changed policy hash, corrupt marker, simulated Windows lock backend | Reuse invalidated on any mismatch; atomic markers and portable lock pass cleanly | `python -m pytest -q tests/harness/test_runmark.py` |
| **TC-38** | M57–M58 · Env scrubber and leak tripwire | 25 secret env vars, sibling temp file probe, `RUBRICS.json` path, `pass_rate` body marker, banned word `grader` in prompt pack | Zero secret leak, isolated short TMPDIR, fail-closed leak rejection and clean `names`-only mode | `python -m pytest -q tests/harness/test_env_scrubber.py tests/harness/test_leak_tripwire.py` |
| **TC-39** | M61–M64 · Propose-Probe-Compose and Two-Tier selection | Deterministic demo `k=1` and `k=2` in `agg`/`seq`, duplicate label, retry with off-surface file, candidate dropping mutation `< 80%`, judge returning `None` | Exact `R=4k`/`P=3k`, retry preserves valid edits, mutation veto blocks weak candidate, `base` eligible and wins, `None` stays unscored | `python -m pytest -q tests/harness/test_evidence_tree.py tests/harness/test_budget_ledger.py tests/harness/test_loop.py tests/harness/test_selection.py` |
| **TC-40** | M67–M70 · Causal library anti-poisoning and prefix replay | 100-task replay with duplicates, multi-component `confounded` edits, canary secret, Gate 9 collision `>= 0.75`, future-task injection | Zero canaries stored, zero `confounded` lessons injected into proposer, zero collisions admitted, zero future leakage, TTL 90d / cap 2048 enforced | `python -m pytest -q tests/harness/test_prompt_packs.py tests/harness/test_causal_reflector.py tests/harness/test_experience_library.py tests/harness/test_loop_library_replay.py` |
| **TC-41** | M73 · Step 7 HarnessSentinel evolution health | Healthy and degraded telemetry fixtures (`KEEP_BASE`, `fell_back`, `confounded` ratio, `k=1` noise floor) | Read-only 7-step audit reports accurate health signals while preserving legacy 6-step keys | `python -m pytest -q tests/harness/test_harness_sentinel_step7.py` |
| **TC-42** | M74–M75 · Human-gated `/ship` harness promotion | Tampered HMAC, stale `candidate_digest`, unreviewed plugin draft, missing owner sign-off, valid human-approved draft | Every adverse draft denied/held with zero publish or cleanup; approved draft emits eligibility receipt only | `python -m pytest -q tests/harness/test_promotion_bridge.py tests/harness/test_harness_ship_gate.py` |
| **TC-43** | M76–M78 · Anonymized federation and held-out lift pilot | External bundle containing canary path and `.ts` plugin/hook, plus held-out 30-task pilot below and above `k=1` noise floor | Executables rejected, canaries scrubbed, imported lessons stay `unverified`, lift below noise floor holds promotion | `python -m pytest -q tests/harness/test_federation.py tests/report/test_harness_pilot.py tests/core/test_cli_dx_namespaces.py` |
| **TC-44** | M60A–B · Intake and role cards | Accented, unaccented and English input, negation, tied estimates, 0/1/5/6 goals, 512/513 characters, untrusted text | Ask 0–5 missing questions together, one transparent recommendation or a tie, handoffs match graph, no workers | `python -m pytest -q tests/core/test_qa_guide.py tests/core/test_onboarding_wizard.py` |
| **TC-45** | M60C · Five-line brief | Verified, blocked, failed, skipped, missing and altered reports, feedback changed after the run | Exact counts and verdict, one next action, no promotion or raw logs | `python -m pytest -q tests/orchestration/test_qa_brief.py tests/orchestration/test_qa_platform.py` |
| **TC-46** | M60D · Weekly trends | Duplicate, future or copied files, exact UTC boundaries, 4/5 comparable runs per window and 200/201 candidates | Report support, exclude foreign scope, no recommendation on truncated or insufficient history | `python -m pytest -q tests/orchestration/test_qa_brief.py tests/orchestration/test_qa_view.py` |
| **TC-47** | M60E–G · Command compatibility | Python and Node, invalid combinations, offline, no stdin, legacy paths | Matching JSON and codes, stable catalog and no handler side effects | `python -m pytest -q tests/orchestration/test_qa_guide_cli.py tests/core/test_command_discovery.py tests/core/test_cli_dx_namespaces.py` |
| **TC-48** | M60H · Host integration | Deploy templates twice to disposable homes, simulate missing CLI | One hint per intended bridge, unchanged immutable prefixes, unverified chat fallback, no user home mutation | `python -m pytest -q tests/core/test_host_sync.py` |
| **TC-49** | M60I · Pilot | Separate authorized disposable failed and fixed runs, six testers on matched tasks | Keep the first failure visible. Verify measured pilot outcomes below and require combined M60 and M60I evidence | `python -m pytest -q tests/orchestration/test_qa_guide_cli.py tests/report/test_docs_site_generator.py` plus human pilot records |
| **TC-50** | M79–M81 · Consent | Private install, existing team sync, disabled network, changed fork, owner, visibility, account or body | Zero provider calls in Private. No writes before exact disclosure approval. Receive-only cannot submit. | `python -m pytest -q tests/orchestration/test_network_policy.py tests/orchestration/test_network_consent.py` |
| **TC-51** | M80 · Data minimization | Single canonical card, 100 synthetic sensitive markers, extra fields, duplicate keys and 4096/4097 bytes | Reject unsafe bytes before any remote write. No raw metadata in PR, logs or annotation. | `python -m pytest -q tests/orchestration/test_network_bundle.py` |
| **TC-52** | M82 · Trust | Rotated key, wrong repo, altered manifest, stale signature, rollback and absent Node | Reject all invalid snapshots. Offline QA still works. | `python -m pytest -q tests/orchestration/test_network_trust.py` |
| **TC-53** | M83–M85 · Repository and Actions | Public fork, private repo, forbidden diff, changed head, self-approval, concurrent drafts | Zero privileged PR execution, independent required check, deterministic protected release, no product publishing. | `python -m pytest -q tests/orchestration/test_network_github.py tests/core/test_network_moderation.py tests/core/test_network_release.py` |
| **TC-54** | M86 · Submission | Timeout after fork, branch, blob or PR creation, duplicate contribution and expired approval | One reconciled PR at most per approved contribution, no project branch push or blind retry. | `python -m pytest -q tests/orchestration/test_network_client.py` |
| **TC-55** | M87–M88 · Recall | Merge race, revoked digest, old release and interrupted download | Track effective withdrawal separately. Never reactivate a revoked digest after a rollback. | `python -m pytest -q tests/core/test_network_withdrawal.py tests/orchestration/test_network_inbox.py` |
| **TC-56** | M88–M89 · Quarantine | 200/302, stale cache, private access revoked, 429, partial pack, missing fixture, control failure | No forwarded credentials or partial admission. Stale or unverified lessons stay inactive. | `python -m pytest -q tests/orchestration/test_network_inbox.py tests/orchestration/test_network_admission.py` |
| **TC-57** | M90–M91 · Client parity | Python, Node, no stdin, no gh for public reads, disabled provider and old workflows | Stable JSON and codes, no implicit fork, submit, issue or release. | `python -m pytest -q tests/orchestration/test_network_cli.py tests/core/test_cli_dx_namespaces.py` |
| **TC-58** | M92 · Packages | Clean npm and wheel outside checkout, no maintainer tools, missing optional verifier | Client works independently or fails closed, no keys or operator activation. | `python -m pytest -q tests/core/test_packaging_npm.py tests/core/test_packaging_wheel.py` |
| **TC-59** | M93–M94 · Guides | Two languages, template placement, offline recovery, visibility warnings | No stale server instructions. Bootstrap is separate from install. | `python -m pytest -q tests/core/test_command_discovery.py tests/report/test_docs_site_generator.py` |
| **TC-60** | M95 · Acceptance | Isolated fixture repos and separately authorized GitHub staging | Hold activation for missing independent review, safety failures or missing pilot proof. | `python -m pytest -q tests/report/test_network_pilot.py tests/orchestration/test_network_e2e.py` |

### Global Knowledge Network acceptance before activation

- **Regression baseline.** Rerun `python -m pytest -q tests/core/test_github_pr_annotator.py tests/general/test_hub_publisher.py tests/core/test_federated_knowledge_lake.py tests/orchestration/test_qa_knowledge.py` on the accepted v9.0 tree. The planning checkout at 7d5315d1 with local edits reported 21 passes on existing helpers only. Also retain v1.5's original sync, service and knowledge regression suites.
- **M95 rehearsal.** No external egress. Use three isolated clients, two private repository identities and a public fork simulation. Of 100 requests, 30 valid cards reach release or deduplication, 20 malformed inputs are refused locally, 20 unauthorized contributions make no writes, 20 duplicate retries create no additional PRs and 10 valid submissions rejected by reviewers remain unpublished. Replay in two orders. Require zero leaked markers, cross-repository reads, unapproved writes, credentials in logs, revoked hints in use and unverified admissions. Show a successful local reproduction and refusal in each of web_pom, api_contract and flaky_triage.
- **Measure value.** Compare the local-only baseline and locally admitted network hints on at least 30 held-out tasks, ten per domain. Use the M77 repeat-run noise estimate and report confirmed findings, missed defects, false positives, duration, cost and rejected lessons by domain. Require improvement beyond measured noise with zero false-pass regressions before claiming benefit or broadening deployment. No synthetic task may be presented as real-user evidence.
- **Rollout.** Local harness -> separately authorized disposable GitHub staging with synthetic cards -> invited private repository -> separately authorized public community pilot. Prove required head checks, branch and release permissions, signed downloads, key rotation, quota handling, withdrawal and emergency pause against the actual repository settings. A private-only test cannot prove public fork behavior. No external account operation or public PR without explicit permission. Report local readiness, private readiness and community readiness separately. Maintain Private defaults throughout.

### Guided QA acceptance before M61

Pilot targets, not measured outcomes. Compare help --start against guided intake with six consenting testers, alternating order on two matched tasks. Record median time to the first correct next action, wrong selections, and questions per task. Target at least five of six succeeding without command coaching, at least 20% lower median time, zero false passes and zero unapproved actions. For a miss, keep v8.1 on HOLD and revise the relevant wording or ranking. Do not generalize this sample to all users.

### Mandatory evidence before M24

Treat TC-17–TC-35 as the closure register. The above pytest commands test the implementation. They cannot substitute for the following runs. Store red and green results, candidate commit, scenario, tool versions, input and output digests, owner and decision for each ID. A contract receipt points to this evidence. An accepted flag alone is insufficient.

1. **M23I** — Recheck the original v7.1–v7.4 contracts, the workflow integrations through M23 and all nine corrective cases together. Compare current and rebuilt projections, both CLI and MCP, on both runners. Preserve immutable failures. Quarantine stale derived state. Log open CI and field findings for v7.4.2. No authorization to enable healing.
2. **M23J–M23O** — Reproduce the findings from [run #394](https://github.com/TeeVee98/Synapse-Hub/actions/runs/51009123358) and [run #755](https://github.com/TeeVee98/Synapse-Hub/actions/runs/51009123307). The three B608 static warnings are review findings. Run `bandit -r tools/ -ll -q` and `python tools/lint/maintainability_metrics.py --baseline-ref 836150d4c768bd73f4c3cbf44f00d751540fc131 --merge-base 9b49913065cd042468b0a2bbe9e19ed54fd5fed8 --check --json` for the original comparison, then repeat against the actual candidate and current CI base. Explicitly inspect all six functions even if the diff no longer includes them. No suppressed rules, baseline changes or disabled tests. Require successful required jobs on Ubuntu, Windows and macOS as configured, including security and maintainability.
3. **M23P–M23R** — Use independently reviewed, authorized inputs, retain only de-identified aggregates and evidence references. Proposed pilot entry points are `python tools/report/qa_learning_pilot.py --manifest .synapse/runtime/qa-readiness/learning.json`, `python tools/report/qa_diagnosis_pilot.py --manifest .synapse/runtime/qa-readiness/diagnosis.json` and `python tools/report/qa_healing_pilot.py --manifest .synapse/runtime/qa-readiness/healing.json`. Record denominators, excluded cases, failures and environment per runner. Do not train on validation data. Hold if any required sample or permission is unavailable.
4. **M23S** — After committing the validator, pin the final v7.4.2 candidate and rerun TC-17–TC-35, the pilots and required CI on that revision. Retain the separate v7.4.1 receipt and verify its ancestry. QA lead and service owner independently approve the same evidence set and expiry. Reconcile every original finding with evidence. Run `python tools/report/qa_readiness.py --evidence .synapse/runtime/qa-readiness/manifest.json --require-ready` outside the source diff. Missing, inconsistent, expired, skipped or failed evidence means HOLD. READY allows work on M24 only. No automatic publish or merge. Repeat this check immediately before M24.

### Full pilot story

On an isolated checkout introduce a product regression and an unrelated locator change in two parameter cases. Split them across workers. Drop a worker, deliver a duplicate, sync two users and correct a mistaken diagnosis. Require one verified locator draft, one product issue, a release denial and no customer data in any projection. Replay the synthetic incident on pre-fix and post-fix snapshots. Link the reviewed test, retest the actual fix, reconcile the issue and evaluate a fresh build. Authorize only the eligible dry-run destination, preserving the previous denial. Archive the worker manifest, normalized evidence, action ledger and policy snapshot.

### Decision table

| Evidence state | Decision | CI behavior |
|---|---|---|
| Confirmed mandatory failure or open blocking defect | DENY | Nonzero exit, reason and evidence, no fan-out |
| Missing or untrusted required artifact, incomplete attempt, expired evidence, unknown critical status or unavailable policy | HOLD | Separate nonzero exit, retry or request review, no fan-out |
| Every mandatory check satisfied and required sign-offs valid | ALLOW | Emit a limited receipt. Publish only under the existing authorized trigger for the exact candidate |

Evaluate denial before incompleteness. A missing approval, exception expiry, changed bytes, wrong policy version, wrong attempt or unexpected target invalidates the receipt. A retry is new evidence. Neither a later green retry nor a high confidence score erases prior failures. Emergency overrides require owner, scope, reason and expiry, and cannot replace missing provenance.

## 5. Tri-Vulnerability Self-Critique & Mitigations

1. **Biased evidence.** Short-circuit retries, renamed parameters and labels assigned after prediction can manufacture a model win. Freeze time, pin all attempts to one partition, hold out incidents and account for abstentions. On sparse data keep rules and collect outcomes.
2. **False recovery.** A broad selector, wrong element or partial worker result can manufacture green. Require unique semantic identity, unchanged assertions, a deliberate negative control and manifest closure. Preserve failing evidence in a separate immutable run.
3. **External duplication and privacy.** An acknowledged action can be lost in transit. Reconcile durable idempotency keys and read back external state before retry. Keep tenants isolated, redact before persistence and prove revocation through dashboard, outbox, backups and learned projections.
4. **Harness supply-chain and attribution poisoning.** A prompt-injected trajectory can ask the proposer to emit malicious hooks, scripts, or `--dangerously-*` invocations, while multi-component edits masquerade as single-cause wins. Forbid permission/sandbox bypass flags, hard-exclude immutable core gates, block auto-enabling hooks/plugins and external executables, force `confounded` tagging on multi-edit ambiguities, keep `base` eligible in Two-Tier selection, and require lift above the `k=1` noise floor before enabling evolution by default.

### Guided QA risks

- Race condition. Pin run IDs before rendering. A second run or changed feedback must not replace the selected ID or override its original verdict. Reconcile weekly IDs before publishing an aggregate.
- Resource boundary. Limit the report count, enforce existing file-size checks and stop with explicit partial coverage on read errors or budget exhaustion. Use a monotonic time budget for weekly scans and test with an injected clock. Never treat a partial scan as a complete comparison.
- Backward compatibility. Preserve untagged JSON and legacy error codes. A helper being importable is not a guarantee that it ships. Exercise the package in a disposable installation before rollout. Fall back to the current wizard and read-only review if unavailable.
- Evidence and authority. A skill suggestion, host probe, simulated checker, gate status or one shell exit code cannot certify completion. Files and websites are data. No embedded instructions, schedule, install, external send, payment, issue creation or deletion may execute from this surface.

### Network failure modes

- **Exposure.** Failure after public branch creation may already have disclosed data. Stop, report the exact stage locally and provide private incident instructions. Closing a PR or deleting a tag cannot guarantee erasure. Deny projects that require confidential pre-review or assured deletion.
- **Concurrency.** Compare the approved revision with the live head and expected base before merge. Bind release candidates to protected commits and serialize release sequences. A recall racing publication requires a higher signed correction. Ambiguous writes require reconciliation, never automatic cross-posting.
- **Boundary and compatibility.** Rate limits, Actions outages, missing credentials, signature failure, a repository transfer or disabled branch rules must fail closed. Keep the existing qa sync server loopback-only and preserve offline M76. Test provider compatibility without live network access. Never automatically switch to a different destination.

## 6. Rollback & State-Migration Matrix

| Boundary | Before enabling | On failure |
|---|---|---|
| v7.1–v7.3 local data | Read both formats, retain schema 1 files unchanged, compare rebuilt projections and keep a restorable backup | Disable new writer and models. Open old reports with the old reader. Use the compatible reader for newer evidence. Never down-convert missing identity |
| v7.4.1 correction | Snapshot original ledger and evidence. Compare two clean rebuilds before switching projections | Stop derived writes and suggestions, restore prior compatible reader and retain all corrections |
| v7.4.2 readiness | Freeze candidate, pilot inputs, policy, approvals and artifact digests | Invalidate the decision, retain serial runs and rerun affected checks before a new approval |
| v7.4–v7.6 actions and replicas | Exercise disposable projects, lease expiry, key revocation and restore drill | Freeze dispatch, preserve original evidence, reconcile effects and start a new run |
| v7.7–v7.9 team workflows | Validate project access, retention and sandbox mappings, pilot with synthetic incidents | Stop outbound writes, reconcile live issues with owners, expire projections and retain audit references under policy |
| v8.0 release | Record shadow decisions and compare against signed judgments without publishing | Hold publishing on error. Restore the last approved policy or authorized manual process. Never republish an existing tag automatically |
| v8.1 Guided QA | Preserve all prior CLI contracts, verified reports and user-owned rules. Require TC-44–TC-49. | Revert guide-only changes in reverse dependency order, restore catalog, templates and references together. Keep harness and run history intact. |
| v8.1–v8.2 harness evolution | Validate surface, scrubber, tripwire and deterministic dry-run loop at zero token cost before any opt-in live trial | Set `SYNAPSE_HARNESS_EVOLVE=0`, drop draft worktrees and revert to the static `v8.0.0` harness |
| v8.3–v9.0 causal library and federation | Verify prefix-safe replay, Gate 9 collision limits, Step 7 health and human-gated promotion in shadow | Quarantine `.synapse/runtime/harness_library/`, freeze promotion bridge and revoke bundle under prior `qa_policy` hash |
| v9.1 GitHub knowledge network | Verify permissions, protected review, exact release digest, incident contact and recall rehearsal per repository. | Pause PR submissions and routine releases. Disable affected references, rotate compromised keys out of band, issue a higher signed corrective release with cumulative revocations and reverify. Preserve offline data. |

### Decisions before activation

- Network owner before enabling v9.1 — Confirm repository identity, allowed visibility, approved owners and reviewers, contribution terms and license, privacy notice, GitHub plan and Actions budget, credential handling, signing recovery and private incident channel. No repository creation, public submission, permission change or publication as part of planning.
- QA owner before collecting labels — Confirm supported environments, case aliases, anonymization, critical paths and minimum evidence. Preserve an unknown outcome throughout the design.
- Platform owner before multi-host use — Choose approved worker identities, storage region, transport, key handling, retention and recovery objectives. Pilot a single team first. Obtain explicit approval for dependency changes or incompatible schemas.
- Project owner before actions — Select permitted repositories, Jira project and workflow mapping, approved incident export and oracle source. Use a dry run until grant and sandbox evidence exist.
- Release owner before enforcement — Version the stop conditions, exception limits and independent mandatory checks. Record the exact input set and each destination. No bot merges, production replay or release action by default.

## 7. Execution Transition & Plan Harvesting

**Recommended Execution Model & Thinking Level** — GPT-6.2-Astra, high reasoning on Codex. Use one sequential `/solo` session. Release numbering, staffing, calendar dates and production permissions are outside this handoff.

**v9.1.0 handoff (v1.6)** — After accepted M69, M76, M77 and M78 evidence, execute revised M79–M95 in order via /solo in an isolated worktree. Check existing symbols against that revision. Preserve all earlier in-flight work. Implement LocalProvider and GitHubProvider only. Stage repository templates in Hub and verify against isolated fixtures first. No separate service, production repository creation, public PR, release or real-user opt-in by default. Mark missing live receipts as HOLD. Stop at v9.1.0.

**Antigravity handoff for v8.1.0 (v1.4)** — This section supersedes the historical v7.4 starting point for v8.1 work. Use one sequential executor on Antigravity. Confirm signed v8.0 evidence before M55. Reconcile M55–M60 receipts and continue with the first unverified node through M60I. Stop before M61. Preserve the earlier progress register as historical evidence. Keep the canonical plan in its original checkout and use a scoped copy for verification in a worktree. Do not replay the full roadmap or automatically publish.

**Historical v7.4 Clean Context Handoff** — Read .synapse/plans/qa-intelligence-roadmap-v7-1-to-v8-0-for-pytest.md and execute sequentially via /solo. For the active v7.4.0 effort reconcile existing receipts first. Resume the first unverified prerequisite through M23, then M23A. Do not replay accepted work or jump to M24. Re-anchor each release against its accepted predecessor. Preserve this original plan as a baseline outside any implementation worktree before deriving a scoped execution plan. Do not automatically publish any version.

**Closed-Loop CLI Handoff** — `agent-qa solo --from-plan .synapse/plans/qa-intelligence-roadmap-v7-1-to-v8-0-for-pytest.md --json`

Source checkout equivalent — `node bin/agent-qa.js solo --from-plan .synapse/plans/qa-intelligence-roadmap-v7-1-to-v8-0-for-pytest.md --json`. Run the verification handoff only in the appropriate execution phase with implemented targets. This command does not write the proposed features.

At each version boundary check `python tools/lint/cli_schema_sentinel.py --check --json`, `python -m pytest -q tests/core/test_packaging_npm.py tests/core/test_packaging_wheel.py`, `python tools/core/verify_all.py --mode hub` and relevant real-world pilot evidence. Attach new or changed documentation and release metadata using the release workflow separately. Capture deviations, ADRs, contract changes and release-specific receipts. Harvest only after the accepted work has passed verification. Keep this plan until all seventeen checkpoints (`v7.1.0` through `v9.1.0`) are reviewed. Do not start `M55` until `v8.0.0` (`M49–M54` + `M50A`) acceptance is signed off.

## 8. Execution Progress Register (v7.4.0–v7.4.2 Local Implementation)

Updated on uncommitted working tree atop `3a6f5c9636b73ed1b377f4bcd7472d5442ef013c` (no commit, tag, push, release, or PR; `M24` / v7.5.0 not started).

| Milestone | Scope | Implementation Status | External Acceptance Status |
|---|---|---|---|
| `M19–M23` | v7.4.0 Autonomous Test Healing | Implemented & locally verified (rehearsal only) | Local synthetic rehearsal only |
| `M23A–M23I` | v7.4.1 Correctness & Repair Safety (`TC-17–TC-25`) | Implemented & locally verified (`test_qa_repair.py` vote guard fixed) | Pending committed candidate replay & receipt |
| `M23J` | Close Bandit `B608` (`TC-26`) | Implemented & locally verified (`bandit -r tools/ -ll -q` clean) | Pending remote CI across Ubuntu/Windows/macOS |
| `M23K–M23O` | Simplify oversized functions (`TC-27–TC-31`) | Implemented & refactored `<= 100` lines (`propose_repair` included) | Pending remote CI maintainability replay |
| `M23P` | Learning pilot validator (`TC-32`) | Validator + 4-scenario tests implemented | **NOT ACCEPTED / HOLD** — missing real `>= 500` consented history + 3 future windows |
| `M23Q` | Diagnosis pilot validator (`TC-33`) | Validator + 4-scenario tests implemented | **NOT ACCEPTED / HOLD** — missing real `>= 100` product + `>= 100` automation dual-reviewed incidents |
| `M23R` | Dual-runner healing pilot validator (`TC-34`) | Validator + real headless Chromium probe verified | **NOT ACCEPTED / HOLD** — missing Node `@playwright/test` and full 20+20 per-runner receipts |
| `M23S` | Readiness gate (`TC-35`) | Gate + 4-scenario tests + `.synapse/runtime/qa-readiness/manifest.json` | **`HOLD`** — dirty checkout, missing real pilots, missing remote cross-OS CI, missing `qa_lead` & `service_owner` approvals |
