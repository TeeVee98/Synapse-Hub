<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
-->

# Spec-Driven Implementation Plan: Synapse Hub v9.2.0 to v10.0.0

**Plan 1.0 · Baseline v9.1.2 at `72b24e6b` · Planning only · 9 releases · 60 sequential nodes**

[Vietnamese roadmap and handoff](../roadmaps/synapse-hub-v9.2-v10.0.vi.md)

A tester should turn a scoped request into an independently checkable release recommendation. Hub owns QA policy, identity, execution, evidence and learning. Studio is the optional human workspace for intake, triage, execution and handover. The command line must keep working headlessly. Offline QA must work without AI, GitHub or an IDE. A recommendation never publishes a build.

> **Recommended Execution Model & Thinking Level** — Primary executor on Codex, GPT-6.2-Astra, High reasoning, as named by the local model registry. The router could not identify the active model. Check host availability at execution. Use one capable reasoning model in one sequential `/solo` session. No delegation or automatic provider switching. Resume only from a verified checkpoint.
>
> **Ambiguity Gate Status** — Clear for planning. The supplied direction resolves the portfolio choice. No credentials, deployment, production access, dependency change, schema break, data removal, signing or external communication is authorized by this plan.

## 0. Orthogonal Architectural Tournament (Trade-off Matrix)

| Option | Engine heuristic | Advantage | Main cost and trigger |
|---|---:|---|---|
| A. Continue with CLI and minimal UI edits | 6.14 | Lowest maintenance for automation specialists | Manual users still reconcile reports by hand. Reconsider if R99 finds little repeat use. |
| B. Thin Studio adapters over Hub, chosen | 8.57 | Reuse tested runners, policies, storage and grants. One representation of evidence. | IPC, version skew and recovery require contract tests. Isolate these before adding connectors. |
| C. Dedicated always-on execution service | 6.71 | Warm workers can reduce setup time | Resident secrets, stale focus, consent drift and idle resource use. Reuse bounded warm sessions only when R93 attributes delay to startup. |

**Ruling** — Choose B following ADR-0090. Keep GitHub-first sharing as defined by ADR-0088. Defer a private server until a measured policy, volume or isolation constraint justifies another transport. Reuse existing decisions. Record a new ADR before changing an accepted trust boundary. The scores compare design options and do not grade shipping quality.

### Release control register

| Release | Scope | Owner function | Required decision before proceeding |
|---|---|---|---|
| v9.2.0 | M1–M7 | Packaging + manual QA | R92 portable baseline and recoverable vault |
| v9.3.0 | M8–M14 | Desktop automation | R93 verified provider matrix, honest latency |
| v9.4.0 | M15–M20 | Business analyst + QA | R94 reviewed trace and project isolation |
| v9.5.0 | M21–M26 | Automation QA | R95 shadow evidence before reducing scope |
| v9.6.0 | M27–M34 | QA lead | R96 recoverable request-to-report cycle |
| v9.7.0 | M35–M42 | Integration owner | R97 per-destination proof and consent |
| v9.8.0 | M43–M49 | Privacy + knowledge reviewers | R98 qualified learning and revocation |
| v9.9.0 | M50–M55 | Product + pilot QA | R99 real use and Studio investment decision |
| v10.0.0 | M56–M60 | QA lead + service owner | R100 frozen scope and independent release recommendation |

### Cognitive Grounding & Budget

A task counts as complete only after independent evidence confirms the requested outcome. All effects must have an operation identity and a validity scope. An uncertain effect is reconciled before retry. Keep one active implementation node. Read this register, the current release gate, the previous receipt and only the relevant symbols for each node. Reuse the observer, CLI, queue and model adapters before adding any service. Stop a provider attempt on quota, cancellation or a revoked grant. Record elapsed time and spend against the approved task budget.

## Pre-Plan Research & Novelty Grounding

Offline scaffold gathered 19 learnings across five tracks with three verified citations. Automated similarity reported no match. Manual comparison identified the following binding overlaps. Resolve the two planning conflicts by separating engine proof from UI proof and by keeping live sharing disabled until separately qualified. Four evidence gaps remain open at planning time: a current installer replay, a complete paired provider matrix, a controlled user study and an approved real GitHub pilot.

| Local evidence from the inspected checkout | Reuse constraint |
|---|---|
| [ADR-0083](../../docs/adr/ADR-0083-project-qa-workflow.md), [ADR-0084](../../docs/adr/ADR-0084-case-evidence-and-release-decisions.md), [ADR-0087](../../docs/adr/ADR-0087-guided-qa.md) | Retain guide preview, run identity, observed result and explicit release authority. |
| [ADR-0089](../../docs/adr/ADR-0089-hybrid-synapse-computer-use-engine.md), [ADR-0090](../../docs/adr/ADR-0090-qa-desktop-workflows.md), [Studio manual](../../desktop/README.vi.md) | Respect native grants, optional project worker, frozen engine and independent offline vault. Keep Excel import, evidence, manual retest and export. |
| [ADR-0085](../../docs/adr/ADR-0085-recursive-harness-evolution-boundaries.md), [ADR-0086](../../docs/adr/ADR-0086-harness-governance-and-federation.md), [ADR-0088](../../docs/adr/ADR-0088-global-knowledge-network.md) | Use project knowledge and quarantine before optional network learning. Preserve live HOLD. |
| Local historical references (optional) include the Studio repair plan and audit S21 | Preserve prior regression assertions and W0–W5 remediations. Reproduce each suspected gap on current HEAD. If already solved, supply new evidence and avoid redundant changes. |
| Local archive `delivery-v2/BAO-CAO-TOI-UU.vi.md`, `evidence/matrix_stdout.log` and `Start-Studio-Release.cmd` | Historical engine report claimed Antigravity 21 passed, 9 failed. Codex 4 passed, 5 failed, 21 blocked. Includes local shortcut and empty-input cases. The reported WordPad times were 2.03 s local, 22.13 s assisted success and 19.94 s failed verification. These data cannot establish current UI parity. All three historical runtime paths were missing on inspection. Preserve this archive. |

## 1. Affected Files & Blast Radius

### Blast Radius & Downstream Dependencies

- **Direct Callers:** Studio dashboard and run views reach the native QC allowlist and `desktop/service.py`, then scoped QC handlers. Project actions use `project_run` and the trusted project worker. AI and recording use the isolated workspace dispatcher. The command line calls the same QA plan, cycle, history, policy and review engines.
- **Downstream Tests:** Every node has a primary automated command. Section 4 adds integration, manual checks, external evidence and platform gates. Any changed consumer must be verified against legacy and new payloads.
- **Regression Risk:** Deep routing on 97 targeted files gave risk 0.603, fan-in 916, two-hop fan-in 644, estimated blast radius 1246, coupling penalty 0.81. These are tool estimates. Explicitly account for persistent writes, consent and cross-process effects even though the text classifier missed mutation. Active plans were detected with a clean index. Isolate future implementation.
- **Read-only dependencies:** Use the current platform build workflow, existing release policy requirements, role checks, knowledge network trust, ADRs and licenses. Do not edit historical reports or previous release folders. Review the union of repeated write sets at each boundary. Each row is a maximum permission, not an instruction to rewrite working files.

### Target Files & Structural Anchors

| Action | File Path & Structural Anchor | Scope & Responsibility |
|---|---|---|
| `[MODIFY]` | `benchmarks/computer_use/bench_cu.py` (AST: run_cu_benchmark) | M8 · Measure end to end |
| `[MODIFY]` | `desktop/WindowsControls.cs` (AST: WindowsAutomation) | M11 · Verify native effects |
| `[MODIFY]` | `desktop/package.py` (AST: bundle_app) | M52 · Platform qualification |
| `[MODIFY]` | `desktop/package.py` (AST: package) | M1, M54 · Reproducible package |
| `[MODIFY]` | `desktop/package.py` (AST: smoke_test_frozen_worker) | M7, M54 · Release rehearsal |
| `[MODIFY]` | `desktop/qc_api.py` (AST: handle) | M5, M18, M19, M40 · One guided starting point |
| `[MODIFY]` | `desktop/qc_design.py` (AST: compute_coverage) | M18 · Coverage gaps and conflicts |
| `[MODIFY]` | `desktop/qc_findings.py` (AST: link_retest_resolution) | M30 · From failure to retest |
| `[MODIFY]` | `desktop/qc_findings.py` (AST: preview_finding) | M40 · Consent at the desktop boundary |
| `[MODIFY]` | `desktop/qc_intake.py` (AST: preview_import) | M15, M38 · Stable requirement identity |
| `[MODIFY]` | `desktop/qc_project.py` (AST: plan_project_regression) | M24 · Explain and approve scope |
| `[MODIFY]` | `desktop/qc_project.py` (AST: probe_trusted_runtime) | M2 · Runtime diagnostics |
| `[MODIFY]` | `desktop/qc_project.py` (AST: project_worker) | M32, M41, M48 · Shared cycle commands |
| `[MODIFY]` | `desktop/qc_reports.py` (AST: report_snapshot) | M34, M50, M57 · Release evidence package |
| `[MODIFY]` | `desktop/qc_reports.py` (AST: save_selected_report) | M7 · Release rehearsal |
| `[MODIFY]` | `desktop/qc_runs.py` (AST: retest_attempt) | M30 · From failure to retest |
| `[MODIFY]` | `desktop/qc_store.py` (AST: CaseRevision) | M15 · Stable requirement identity |
| `[MODIFY]` | `desktop/qc_store.py` (AST: restore_store) | M3 · Backup and migration drill |
| `[MODIFY]` | `desktop/src-tauri/src/project.rs` (AST: authorize_project) | M31 · Native cycle authorization |
| `[MODIFY]` | `desktop/src-tauri/src/project.rs` (AST: project_run) | M41 · Authorized connector dispatch |
| `[MODIFY]` | `desktop/src-tauri/src/qc.rs` (AST: is_allowed_qc_op) | M31 · Native cycle authorization |
| `[MODIFY]` | `desktop/strings.vi.md` (AST: module_root) | M4 · Bilingual action vocabulary |
| `[MODIFY]` | `desktop/ui-contract.mjs` (AST: loadPlaywright) | M4, M6, M14, M20, M25, M33, M42, M49, M51 · Bilingual action vocabulary |
| `[MODIFY]` | `desktop/ui/en.js` (AST: module_root) | M4 · Bilingual action vocabulary |
| `[MODIFY]` | `desktop/ui/runs.js` (AST: renderRunsView) | M25, M33, M51 · Show regression choices |
| `[MODIFY]` | `desktop/ui/studio.js` (AST: formatLiveMetrics) | M8 · Measure end to end |
| `[MODIFY]` | `desktop/ui/studio.js` (AST: previewDraft) | M42 · Human-controlled sync |
| `[MODIFY]` | `desktop/ui/studio.js` (AST: renderDashboard) | M6, M20, M33, M49, M51 · First useful outcome |
| `[MODIFY]` | `desktop/ui/studio.js` (AST: updateProgressIncremental) | M14 · Release UI replay |
| `[MODIFY]` | `desktop/workspace.py` (AST: dispatch) | M2 · Runtime diagnostics |
| `[MODIFY]` | `tests/computer_use/test_benchmark_and_mapping.py` (AST: test_benchmark_and_mapping_positive_retina_norm1000_and_percentiles) | M8 · Measure end to end |
| `[MODIFY]` | `tests/computer_use/test_live_operator_and_tc.py` (AST: test_live_operator_positive_batch_loop_and_md_xlsx_loader) | M12 · Bound short action sequences |
| `[MODIFY]` | `tests/computer_use/test_planner_cli.py` (AST: test_planner_cli_positive_host_mcp_and_codex_claude_batch) | M9 · Provider reply recovery |
| `[MODIFY]` | `tests/computer_use/test_platform_desktop.py` (AST: test_positive_linux_desktop_file_and_observation) | M52 · Platform qualification |
| `[MODIFY]` | `tests/computer_use/test_provider_session.py` (AST: test_positive_codex_stdin_for_plans) | M10 · Quota and session isolation |
| `[MODIFY]` | `tests/computer_use/test_windows_commands.py` (AST: test_positive_compound_command_uses_verified_editor) | M11 · Verify native effects |
| `[MODIFY]` | `tests/computer_use/test_windows_vision.py` (AST: test_positive_paint_direct_commands_and_shape_variants) | M13 · Cursor and visual fallback |
| `[MODIFY]` | `tests/contrib/test_jira_sync.py` (AST: MockJiraHandler) | M38 · Test management exchange |
| `[MODIFY]` | `tests/core/test_network_release.py` (AST: test_m85_tc53_deterministic_release_snapshot_and_guards) | M45 · Moderation and staged release |
| `[MODIFY]` | `tests/core/test_test_impact_deep.py` (AST: TestTestImpactDeep) | M21 · Change inventory |
| `[MODIFY]` | `tests/desktop/package_contract.py` (AST: test_failure_cleans_only_our_staging_area) | M7 · Release rehearsal |
| `[MODIFY]` | `tests/desktop/test_qc_api.py` (AST: test_qc_api_full_offline_lifecycle_and_capabilities) | M5, M19, M40 · One guided starting point |
| `[MODIFY]` | `tests/desktop/test_qc_design.py` (AST: test_design_coverage_states_many_to_many_stale_and_build_separation) | M18 · Coverage gaps and conflicts |
| `[MODIFY]` | `tests/desktop/test_qc_findings.py` (AST: test_findings_redaction_provenance_and_retest_resolution) | M30 · From failure to retest |
| `[MODIFY]` | `tests/desktop/test_qc_intake.py` (AST: test_intake_xlsx_five_col_merged_and_mapped_plus_commit_noop) | M15 · Stable requirement identity |
| `[MODIFY]` | `tests/desktop/test_qc_package.py` (AST: test_isolated_profile_paths_with_spaces_and_zero_network) | M1, M54 · Reproducible package |
| `[MODIFY]` | `tests/desktop/test_qc_project.py` (AST: test_probe_trusted_runtime_rejects_frozen_and_project_local) | M2, M24, M32, M41, M48 · Runtime diagnostics |
| `[MODIFY]` | `tests/desktop/test_qc_reports.py` (AST: test_compose_reports_separates_sources_discloses_zero_denom_and_neutralizes_formulas) | M34 · Release evidence package |
| `[MODIFY]` | `tests/desktop/test_qc_store.py` (AST: test_store_isolation_versioning_immutability_and_idempotency) | M3 · Backup and migration drill |
| `[MODIFY]` | `tests/orchestration/test_network_admission.py` (AST: test_m89_tc56_local_admission_lease_revocation_and_opt_out_cleanup) | M46 · Local admission and withdrawal |
| `[MODIFY]` | `tests/orchestration/test_network_bundle.py` (AST: test_m80_tc51_canonical_card_roundtrip_and_projection) | M43 · Prepare private lessons |
| `[MODIFY]` | `tests/orchestration/test_network_consent.py` (AST: test_m81_tc50_preview_grant_authorize_and_external_receipt) | M44 · Per-contribution approval |
| `[MODIFY]` | `tests/orchestration/test_qa_brief.py` (AST: test_positive_five_line_brief_schema1_and_schema2_and_vi) | M50 · Field study ledger |
| `[MODIFY]` | `tests/orchestration/test_qa_cycle.py` (AST: test_positive_cycle_completes_and_resumes_across_restart) | M28, M57 · Durable continuation |
| `[MODIFY]` | `tests/orchestration/test_qa_evidence.py` (AST: test_positive_nominal_stores_only_test_identity) | M29 · Case and runner parity |
| `[MODIFY]` | `tests/orchestration/test_qa_guide_cli.py` (AST: test_m60e_guide_modes_exit_codes_and_zero_side_effects) | M27 · Guide to approved cycle |
| `[MODIFY]` | `tests/orchestration/test_qa_history.py` (AST: test_positive_schema2_execute_idempotent_ingest_and_rebuild) | M16 · Link business evidence |
| `[MODIFY]` | `tests/orchestration/test_qa_issues.py` (AST: test_positive_replay_100_dups_lost_create_and_concurrent_creates) | M35, M36 · Reuse the Jira outbox |
| `[MODIFY]` | `tests/orchestration/test_qa_knowledge.py` (AST: test_positive_materialize_and_publish_project_scoped_knowledge) | M17 · Knowledge freshness |
| `[MODIFY]` | `tests/orchestration/test_qa_lifecycle.py` (AST: test_positive_custom_transitions_reopen_then_verify_and_read_back) | M37, M39 · GitLab Issues adapter |
| `[MODIFY]` | `tests/orchestration/test_qa_platform.py` (AST: test_positive_read_only_plan_uses_impact_without_dropping_suites) | M22 · Mandatory regression floor |
| `[MODIFY]` | `tests/orchestration/test_qa_policy.py` (AST: test_positive_allow_is_deterministic_and_persists_cleanly) | M56, M60 · Freeze the supported surface |
| `[MODIFY]` | `tests/orchestration/test_qa_rank.py` (AST: test_positive_train_beats_rules_deterministic_and_persists) | M23 · Leakage-free ranking |
| `[MODIFY]` | `tests/orchestration/test_qa_regression.py` (AST: test_positive_real_pytest_snapshot_proof_red_green_mutation_and_cleanup) | M26 · Compare with independent truth |
| `[MODIFY]` | `tests/orchestration/test_qa_sync.py` (AST: test_positive_two_offline_members_converge_in_both_orders) | M53 · Resilience and privacy |
| `[MODIFY]` | `tests/report/test_network_pilot.py` (AST: test_m95_tc60_eligible_only_with_real_github_pilot_zero_safety_defects_and_three_signoffs) | M47 · Counterfactual learning trial |
| `[MODIFY]` | `tests/report/test_qa_readiness.py` (AST: test_positive_complete_manifest_returns_deterministic_ready) | M55 · Adoption decision |
| `[MODIFY]` | `tests/report/test_qa_readiness_finalize.py` (AST: test_positive_init_templates_and_finalize_hold_to_ready) | M59 · Operational handover |
| `[MODIFY]` | `tests/report/test_release_pilot.py` (AST: test_green_pilot_reconciles_nine_scores_and_archives_checksums) | M58 · Reconcile release receipts |
| `[MODIFY]` | `tools/computer_use/drivers/native_desktop_driver.py` (AST: NativeDesktopDriver) | M11, M13, M52 · Verify native effects |
| `[MODIFY]` | `tools/computer_use/live_operator.py` (AST: compute_observation_delta) | M13 · Cursor and visual fallback |
| `[MODIFY]` | `tools/computer_use/live_operator.py` (AST: run_autonomous_qa_session) | M12 · Bound short action sequences |
| `[MODIFY]` | `tools/computer_use/planner_cli.py` (AST: parse_live_turn_json) | M9 · Provider reply recovery |
| `[MODIFY]` | `tools/computer_use/planner_cli.py` (AST: probe_provider_health) | M10 · Quota and session isolation |
| `[MODIFY]` | `tools/computer_use/policy_guard.py` (AST: evaluate_cu_policy) | M12 · Bound short action sequences |
| `[MODIFY]` | `tools/computer_use/session_daemon.py` (AST: session_status) | M10 · Quota and session isolation |
| `[MODIFY]` | `tools/contrib/jira_sync.py` (AST: JiraClient) | M35 · Reuse the Jira outbox |
| `[MODIFY]` | `tools/contrib/jira_sync.py` (AST: import_junit_execution) | M38 · Test management exchange |
| `[MODIFY]` | `tools/core/qa_guide.py` (AST: preview) | M5, M27 · One guided starting point |
| `[MODIFY]` | `tools/core/test_impact.py` (AST: get_impacted_test_files) | M21 · Change inventory |
| `[MODIFY]` | `tools/hub/network_moderation.py` (AST: validate_card_pr) | M45 · Moderation and staged release |
| `[MODIFY]` | `tools/hub/network_release.py` (AST: verify_staged_release) | M45 · Moderation and staged release |
| `[MODIFY]` | `tools/orchestration/network_admission.py` (AST: admit_locally) | M46 · Local admission and withdrawal |
| `[MODIFY]` | `tools/orchestration/network_bundle.py` (AST: project_lesson) | M43 · Prepare private lessons |
| `[MODIFY]` | `tools/orchestration/network_client.py` (AST: pull_signed_release) | M48 · Network projection boundary |
| `[MODIFY]` | `tools/orchestration/network_client.py` (AST: submit_approved_contribution) | M44 · Per-contribution approval |
| `[MODIFY]` | `tools/orchestration/network_consent.py` (AST: issue_contribution_grant) | M44 · Per-contribution approval |
| `[MODIFY]` | `tools/orchestration/network_github.py` (AST: GitHubProvider) | M36 · GitHub Issues adapter |
| `[MODIFY]` | `tools/orchestration/network_inbox.py` (AST: QuarantineInbox) | M46 · Local admission and withdrawal |
| `[MODIFY]` | `tools/orchestration/qa_brief.py` (AST: compare_weeks) | M50 · Field study ledger |
| `[MODIFY]` | `tools/orchestration/qa_brief.py` (AST: summarize_run) | M34 · Release evidence package |
| `[MODIFY]` | `tools/orchestration/qa_case.py` (AST: build_case_identity) | M16 · Link business evidence |
| `[MODIFY]` | `tools/orchestration/qa_cycle.py` (AST: build_cli_cycle_context) | M27 · Guide to approved cycle |
| `[MODIFY]` | `tools/orchestration/qa_cycle.py` (AST: resume_cycle) | M28 · Durable continuation |
| `[MODIFY]` | `tools/orchestration/qa_cycle.py` (AST: run_cycle) | M32, M57 · Shared cycle commands |
| `[MODIFY]` | `tools/orchestration/qa_dataset.py` (AST: build_forward_windows) | M23 · Leakage-free ranking |
| `[MODIFY]` | `tools/orchestration/qa_dataset.py` (AST: reconcile_effective_labels) | M17 · Knowledge freshness |
| `[MODIFY]` | `tools/orchestration/qa_evidence.py` (AST: to_case_attempts) | M29 · Case and runner parity |
| `[MODIFY]` | `tools/orchestration/qa_execution.py` (AST: run_file) | M29 · Case and runner parity |
| `[MODIFY]` | `tools/orchestration/qa_history.py` (AST: store_trace_links_db) | M16 · Link business evidence |
| `[MODIFY]` | `tools/orchestration/qa_issues.py` (AST: DefectIssueStore) | M35 · Reuse the Jira outbox |
| `[MODIFY]` | `tools/orchestration/qa_issues.py` (AST: DefectPolicy) | M37 · GitLab Issues adapter |
| `[MODIFY]` | `tools/orchestration/qa_issues.py` (AST: JiraDefectAdapter) | M36 · GitHub Issues adapter |
| `[MODIFY]` | `tools/orchestration/qa_knowledge.py` (AST: materialize_knowledge) | M17, M43 · Knowledge freshness |
| `[MODIFY]` | `tools/orchestration/qa_knowledge.py` (AST: query_project_knowledge) | M19 · Explain with citations |
| `[MODIFY]` | `tools/orchestration/qa_lifecycle.py` (AST: evaluate_retest_and_transition) | M39 · Lifecycle reconciliation |
| `[MODIFY]` | `tools/orchestration/qa_lifecycle.py` (AST: parse_hook_event) | M37 · GitLab Issues adapter |
| `[MODIFY]` | `tools/orchestration/qa_platform.py` (AST: plan) | M21, M22, M24 · Change inventory |
| `[MODIFY]` | `tools/orchestration/qa_policy.py` (AST: ReleasePolicy) | M22 · Mandatory regression floor |
| `[MODIFY]` | `tools/orchestration/qa_policy.py` (AST: evaluate_release_policy) | M56 · Freeze the supported surface |
| `[MODIFY]` | `tools/orchestration/qa_policy.py` (AST: evaluate_ship_eligibility) | M59 · Operational handover |
| `[MODIFY]` | `tools/orchestration/qa_policy.py` (AST: gate_status) | M60 · Go or hold |
| `[MODIFY]` | `tools/orchestration/qa_rank.py` (AST: train_and_evaluate) | M23 · Leakage-free ranking |
| `[MODIFY]` | `tools/orchestration/qa_regression.py` (AST: validate_regression_candidate) | M26 · Compare with independent truth |
| `[MODIFY]` | `tools/orchestration/qa_service.py` (AST: SharedEvidenceService) | M53 · Resilience and privacy |
| `[MODIFY]` | `tools/orchestration/qa_sync.py` (AST: can_attest_release) | M39 · Lifecycle reconciliation |
| `[MODIFY]` | `tools/orchestration/qa_sync.py` (AST: sync_replica) | M53 · Resilience and privacy |
| `[MODIFY]` | `tools/orchestration/qa_workflow_bridge.py` (AST: compute_binding_digest) | M56 · Freeze the supported surface |
| `[MODIFY]` | `tools/orchestration/qa_workflow_bridge.py` (AST: evaluate_reuse) | M28 · Durable continuation |
| `[MODIFY]` | `tools/report/harness_pilot.py` (AST: evaluate_pilot_manifest) | M47 · Counterfactual learning trial |
| `[MODIFY]` | `tools/report/network_pilot.py` (AST: evaluate_network_pilot) | M47 · Counterfactual learning trial |
| `[MODIFY]` | `tools/report/qa_learning_pilot.py` (AST: evaluate_learning_pilot) | M26 · Compare with independent truth |
| `[MODIFY]` | `tools/report/qa_readiness.py` (AST: compute_evidence_bundle_digest) | M58 · Reconcile release receipts |
| `[MODIFY]` | `tools/report/qa_readiness.py` (AST: evaluate_readiness) | M55 · Adoption decision |
| `[MODIFY]` | `tools/report/qa_readiness_finalize.py` (AST: finalize_readiness_manifest) | M55, M59 · Adoption decision |
| `[MODIFY]` | `tools/report/release_pilot.py` (AST: evaluate_pilot_manifest) | M58 · Reconcile release receipts |

## 2. Data Flow & Interface Signatures

Use the installed QC vault for local requirements, revisions, attempts and findings. The native shell checks grants before an allowlisted worker can invoke Hub. Exchange only scoped references and validated projections between workers. Never move tracker, network or model calls into the offline collector. Test command names against native and Python allowlists together. Use local first-run and diagnostic paths when optional services are unavailable.

The following **proposed verification interfaces** describe required information at existing boundaries. Adapt via existing types and versioned optional fields. These names are planning contracts, not claims about implemented functions. Milestone receipts express dependency proof, not runtime arguments for unrelated modules. Each node consumes its predecessor's verified receipt and the existing evidence it names. The release owner binds a new immutable snapshot at every release boundary. Retain provenance for inherited receipts, and rerun affected proofs whenever dependencies or candidate hashes change.

```python
from dataclasses import dataclass
from typing import Literal, Optional, Tuple

@dataclass(frozen=True)
class VerificationScope:
    project_id: str
    build_id: str
    environment: str
    candidate_sha: str
    actor_role: str
    grant_digest: Optional[str]

@dataclass(frozen=True)
class OutcomeEvidence:
    scope: VerificationScope
    task_id: str
    attempt_id: str
    mode: str
    status: Literal["PASS", "FAIL", "BLOCKED", "NOT_RUN", "NOT_APPLICABLE"]
    artifact_digests: Tuple[str, ...]
    elapsed_ms: int
    reason: Optional[str]

@dataclass(frozen=True)
class MilestoneReceipt:
    node_id: str
    candidate_sha: str
    evidence_digest: str
    predecessor_digest: Optional[str]
    status: Literal["VERIFIED", "HOLD", "DENY"]

def review_scope(scope: VerificationScope, task_ids: Tuple[str, ...]) -> Tuple[str, ...]: ...
def verify_effect(scope: VerificationScope, attempt_id: str) -> OutcomeEvidence: ...
def assess_milestone(node_id: str, evidence: Tuple[OutcomeEvidence, ...], prior: Optional[MilestoneReceipt]) -> MilestoneReceipt: ...
```

- Scope identity must include project, build, environment and revision. Local case and attempt IDs remain distinct from external IDs. Require nonempty identifiers, finite timings and allowlisted states. Empty input cannot become a successful execution. A missing denominator is unknown.
- Track each side effect as proposed, authorized, dispatched, observed, independently verified or awaiting reconciliation. Cancellation cannot retract a confirmed remote action. Never replay an uncertain send or reuse a grant across purposes.
- Store review receipts in the existing protected evidence flow. Use `.synapse/runtime/qa-v10/<candidate>/<node>/` for sanitized local run indexes. Store IDs, hashes, command, real exit code, timestamps, next action and a reason for each blocked trial. Keep private evidence under native custody and external transfers opt-in.
- Preserve all existing contract fields and typed validation. Resolve any new schema, new dependency, additional grant or out-of-scope file via a reviewed plan update before editing. No new persistent service is required.

## 3. Atomic Milestones (Execution DAG)

The order is linear to protect shared UI, policy and evidence files. The closure node for each release additionally consumes its R exam outside the automated test command. The named owner reviews the receipt before the next release. Existing functionality may satisfy a node only after a fresh regression and outcome check. If an implementation is needed, add a failing assertion in the listed test file first. Re-run that command after editing. Do not collapse a skipped or blocked field trial into a passing unit test.

### Milestone 1: v9.2.0 · Reproducible package
- **Node ID:** `M1` | **depends_on:** `[]`
- **Compute Tier:** `[Model: Reasoning / GPT-6.2-Astra | Thinking: High]`
- **Files Modified (Max 3):** `desktop/package.py`, `tests/desktop/test_qc_package.py`
- **Write Set:** `['desktop/package.py', 'tests/desktop/test_qc_package.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[]`
  - **produces:** `[{"contract": "BundleIdentity", "fields": {"candidate_sha": "str", "evidence_digest": "str", "status": "str", "build_sha": "str"}}]`
  - **invariants:** `["bind_candidate_and_scope", "verify_BundleIdentity", "retain_prior_evidence"]`
- **Goal:** Record commit, engine, helper, UI and dependency digests, Studio version, Hub compatibility and installer provenance in the package output. Derive a trial launcher from the installed location. Read optional runtime bindings at launch only. Generate an updated launcher from package tooling instead of modifying an archived installer.
- **Acceptance Evidence:** Move the directory twice including a Unicode path, compare loaded artifacts with the manifest, refuse a mismatched worker. No developer drive in generated launchers.
- **Circuit Breaker:** Max Fix Attempts: 2 | Scope Guard: halt on write-set drift or unapproved effects | Rollback: `git checkout -- desktop/package.py tests/desktop/test_qc_package.py`
- **Rollback Hook:** `git checkout -- desktop/package.py tests/desktop/test_qc_package.py`
- **Pass Gate:** `python -m pytest -q tests/desktop/test_qc_package.py`

### Milestone 2: v9.2.0 · Runtime diagnostics
- **Node ID:** `M2` | **depends_on:** `['M1']`
- **Compute Tier:** `[Model: Reasoning / GPT-6.2-Astra | Thinking: High]`
- **Files Modified (Max 3):** `desktop/qc_project.py`, `desktop/workspace.py`, `tests/desktop/test_qc_project.py`
- **Write Set:** `['desktop/qc_project.py', 'desktop/workspace.py', 'tests/desktop/test_qc_project.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract": "BundleIdentity", "fields": {"candidate_sha": "str", "evidence_digest": "str", "status": "str", "build_sha": "str"}}]`
  - **produces:** `[{"contract": "RuntimeProbe", "fields": {"candidate_sha": "str", "evidence_digest": "str", "status": "str", "missing_count": "int"}}]`
  - **invariants:** `["bind_candidate_and_scope", "verify_RuntimeProbe", "retain_prior_evidence"]`
- **Goal:** Probe trusted Hub root, interpreter and browser runtime separately. Keep browser diagnostics in the isolated workspace and return capability status only. Return repair hints without exposing unrelated paths or auto-trusting a replacement executable.
- **Acceptance Evidence:** All three historical paths absent still permit offline manual QA. A spoofed interpreter is refused. Explicitly rebind and re-probe without restart.
- **Circuit Breaker:** Max Fix Attempts: 2 | Scope Guard: halt on write-set drift or unapproved effects | Rollback: `git checkout -- desktop/qc_project.py desktop/workspace.py tests/desktop/test_qc_project.py`
- **Rollback Hook:** `git checkout -- desktop/qc_project.py desktop/workspace.py tests/desktop/test_qc_project.py`
- **Pass Gate:** `python -m pytest -q tests/desktop/test_qc_project.py`

### Milestone 3: v9.2.0 · Backup and migration drill
- **Node ID:** `M3` | **depends_on:** `['M2']`
- **Compute Tier:** `[Model: Reasoning / GPT-6.2-Astra | Thinking: High]`
- **Files Modified (Max 3):** `desktop/qc_store.py`, `tests/desktop/test_qc_store.py`
- **Write Set:** `['desktop/qc_store.py', 'tests/desktop/test_qc_store.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract": "RuntimeProbe", "fields": {"candidate_sha": "str", "evidence_digest": "str", "status": "str", "missing_count": "int"}}]`
  - **produces:** `[{"contract": "RestoreCheck", "fields": {"candidate_sha": "str", "evidence_digest": "str", "status": "str", "revisions": "int"}}]`
  - **invariants:** `["bind_candidate_and_scope", "verify_RestoreCheck", "retain_prior_evidence"]`
- **Goal:** Use existing backup and restore around upgrades. Check encrypted attachment readability in the same profile and verify scope before opening a restored database.
- **Acceptance Evidence:** Compare case IDs, revisions, evidence digests and retest links before and after restore. Corrupt, wrong-profile and interrupted restores preserve the last usable vault.
- **Circuit Breaker:** Max Fix Attempts: 2 | Scope Guard: halt on write-set drift or unapproved effects | Rollback: `git checkout -- desktop/qc_store.py tests/desktop/test_qc_store.py`
- **Rollback Hook:** `git checkout -- desktop/qc_store.py tests/desktop/test_qc_store.py`
- **Pass Gate:** `python -m pytest -q tests/desktop/test_qc_store.py`

### Milestone 4: v9.2.0 · Bilingual action vocabulary
- **Node ID:** `M4` | **depends_on:** `['M3']`
- **Compute Tier:** `[Model: Reasoning / GPT-6.2-Astra | Thinking: High]`
- **Files Modified (Max 3):** `desktop/ui/en.js`, `desktop/strings.vi.md`, `desktop/ui-contract.mjs`
- **Write Set:** `['desktop/ui/en.js', 'desktop/strings.vi.md', 'desktop/ui-contract.mjs']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract": "RestoreCheck", "fields": {"candidate_sha": "str", "evidence_digest": "str", "status": "str", "revisions": "int"}}]`
  - **produces:** `[{"contract": "LabelParity", "fields": {"candidate_sha": "str", "evidence_digest": "str", "status": "str", "missing": "int"}}]`
  - **invariants:** `["bind_candidate_and_scope", "verify_LabelParity", "retain_prior_evidence"]`
- **Goal:** Reserve matching UI strings for setup, provider recovery, evidence links, risk selection, cycle approvals, send previews, network opt-in and release states. Use the existing locale packer and localized errors.
- **Acceptance Evidence:** Inspect both languages at minimum window size. Missing keys, raw exception strings and truncated approval targets fail. Reopen this gate when copy changes.
- **Circuit Breaker:** Max Fix Attempts: 2 | Scope Guard: halt on write-set drift or unapproved effects | Rollback: `git checkout -- desktop/ui/en.js desktop/strings.vi.md desktop/ui-contract.mjs`
- **Rollback Hook:** `git checkout -- desktop/ui/en.js desktop/strings.vi.md desktop/ui-contract.mjs`
- **Pass Gate:** `node desktop/ui-contract.mjs`

### Milestone 5: v9.2.0 · One guided starting point
- **Node ID:** `M5` | **depends_on:** `['M4']`
- **Compute Tier:** `[Model: Reasoning / GPT-6.2-Astra | Thinking: High]`
- **Files Modified (Max 3):** `tools/core/qa_guide.py`, `desktop/qc_api.py`, `tests/desktop/test_qc_api.py`
- **Write Set:** `['tools/core/qa_guide.py', 'desktop/qc_api.py', 'tests/desktop/test_qc_api.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract": "LabelParity", "fields": {"candidate_sha": "str", "evidence_digest": "str", "status": "str", "missing": "int"}}]`
  - **produces:** `[{"contract": "WelcomeCard", "fields": {"candidate_sha": "str", "evidence_digest": "str", "status": "str", "next_action": "str"}}]`
  - **invariants:** `["bind_candidate_and_scope", "verify_WelcomeCard", "retain_prior_evidence"]`
- **Goal:** Map the offline guide to the existing create project, import workbook, review failures and optional Computer Use actions. Expose capability reasons through existing QC operations. Opening a card grants no permission.
- **Acceptance Evidence:** Empty profile, no CLI and no provider produce usable local actions. Unknown role requests clarification. A preview starts zero runners.
- **Circuit Breaker:** Max Fix Attempts: 2 | Scope Guard: halt on write-set drift or unapproved effects | Rollback: `git checkout -- tools/core/qa_guide.py desktop/qc_api.py tests/desktop/test_qc_api.py`
- **Rollback Hook:** `git checkout -- tools/core/qa_guide.py desktop/qc_api.py tests/desktop/test_qc_api.py`
- **Pass Gate:** `python -m pytest -q tests/desktop/test_qc_api.py`

### Milestone 6: v9.2.0 · First useful outcome
- **Node ID:** `M6` | **depends_on:** `['M5']`
- **Compute Tier:** `[Model: Reasoning / GPT-6.2-Astra | Thinking: High]`
- **Files Modified (Max 3):** `desktop/ui/studio.js`, `desktop/ui-contract.mjs`
- **Write Set:** `['desktop/ui/studio.js', 'desktop/ui-contract.mjs']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract": "WelcomeCard", "fields": {"candidate_sha": "str", "evidence_digest": "str", "status": "str", "next_action": "str"}}]`
  - **produces:** `[{"contract": "OnboardReceipt", "fields": {"candidate_sha": "str", "evidence_digest": "str", "status": "str", "elapsed_ms": "int"}}]`
  - **invariants:** `["bind_candidate_and_scope", "verify_OnboardReceipt", "retain_prior_evidence"]`
- **Goal:** Put the next eligible action, resume and missing-runtime guidance on the dashboard using existing bilingual messages. Keep advanced panels reachable. Prevent stale responses after project switch.
- **Acceptance Evidence:** First launch to a saved case result on an isolated project. Cancel import, switch language, revoke source and verify no stale previews or lost draft.
- **Circuit Breaker:** Max Fix Attempts: 2 | Scope Guard: halt on write-set drift or unapproved effects | Rollback: `git checkout -- desktop/ui/studio.js desktop/ui-contract.mjs`
- **Rollback Hook:** `git checkout -- desktop/ui/studio.js desktop/ui-contract.mjs`
- **Pass Gate:** `node desktop/ui-contract.mjs`

### Milestone 7: v9.2.0 · Release rehearsal
- **Node ID:** `M7` | **depends_on:** `['M6']`
- **Compute Tier:** `[Model: Reasoning / GPT-6.2-Astra | Thinking: High]`
- **Files Modified (Max 3):** `desktop/package.py`, `desktop/qc_reports.py`, `tests/desktop/package_contract.py`
- **Write Set:** `['desktop/package.py', 'desktop/qc_reports.py', 'tests/desktop/package_contract.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract": "OnboardReceipt", "fields": {"candidate_sha": "str", "evidence_digest": "str", "status": "str", "elapsed_ms": "int"}}]`
  - **produces:** `[{"contract": "BaselineReceipt", "fields": {"candidate_sha": "str", "evidence_digest": "str", "status": "str", "valid_rows": "int"}}]`
  - **invariants:** `["bind_candidate_and_scope", "verify_BaselineReceipt", "retain_prior_evidence"]`
- **Goal:** Exercise the frozen process through import, manual result, finding, retest and workbook export. Capture a same-build control sample for the later pilot and publish the supported configuration matrix with the bundle.
- **Acceptance Evidence:** A failure on build A and successful retest on B stay separate after restart. Inspect actual workbook cells and digests. Repeat on a clean user profile without system Python. Attach the R92 decision and verified release evidence before promotion.
- **Circuit Breaker:** Max Fix Attempts: 2 | Scope Guard: halt on write-set drift or unapproved effects | Rollback: `git checkout -- desktop/package.py desktop/qc_reports.py tests/desktop/package_contract.py`
- **Rollback Hook:** `git checkout -- desktop/package.py desktop/qc_reports.py tests/desktop/package_contract.py`
- **Pass Gate:** `python -m pytest -q tests/desktop/package_contract.py`

### Milestone 8: v9.3.0 · Measure end to end
- **Node ID:** `M8` | **depends_on:** `['M7']`
- **Compute Tier:** `[Model: Reasoning / GPT-6.2-Astra | Thinking: High]`
- **Files Modified (Max 3):** `benchmarks/computer_use/bench_cu.py`, `desktop/ui/studio.js`, `tests/computer_use/test_benchmark_and_mapping.py`
- **Write Set:** `['benchmarks/computer_use/bench_cu.py', 'desktop/ui/studio.js', 'tests/computer_use/test_benchmark_and_mapping.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract": "BaselineReceipt", "fields": {"candidate_sha": "str", "evidence_digest": "str", "status": "str", "valid_rows": "int"}}]`
  - **produces:** `[{"contract": "TimingTrace", "fields": {"candidate_sha": "str", "evidence_digest": "str", "status": "str", "elapsed_ms": "int"}}]`
  - **invariants:** `["bind_candidate_and_scope", "verify_TimingTrace", "retain_prior_evidence"]`
- **Goal:** Correlate first UI status, IPC, provider, observation, action, independent verification and completion with a monotonic clock. Separate simulator, local shortcut, true provider and file generation.
- **Acceptance Evidence:** Reject negative durations and missing final evidence. Keep blocked tasks in coverage, exclude them from completed latency. Reproduce WordPad before tuning.
- **Circuit Breaker:** Max Fix Attempts: 2 | Scope Guard: halt on write-set drift or unapproved effects | Rollback: `git checkout -- benchmarks/computer_use/bench_cu.py desktop/ui/studio.js tests/computer_use/test_benchmark_and_mapping.py`
- **Rollback Hook:** `git checkout -- benchmarks/computer_use/bench_cu.py desktop/ui/studio.js tests/computer_use/test_benchmark_and_mapping.py`
- **Pass Gate:** `python -m pytest -q tests/computer_use/test_benchmark_and_mapping.py`

### Milestone 9: v9.3.0 · Provider reply recovery
- **Node ID:** `M9` | **depends_on:** `['M8']`
- **Compute Tier:** `[Model: Reasoning / GPT-6.2-Astra | Thinking: High]`
- **Files Modified (Max 3):** `tools/computer_use/planner_cli.py`, `tests/computer_use/test_planner_cli.py`
- **Write Set:** `['tools/computer_use/planner_cli.py', 'tests/computer_use/test_planner_cli.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract": "TimingTrace", "fields": {"candidate_sha": "str", "evidence_digest": "str", "status": "str", "elapsed_ms": "int"}}]`
  - **produces:** `[{"contract": "ParsedAction", "fields": {"candidate_sha": "str", "evidence_digest": "str", "status": "str", "valid": "bool"}}]`
  - **invariants:** `["bind_candidate_and_scope", "verify_ParsedAction", "retain_prior_evidence"]`
- **Goal:** Capture redacted shapes for malformed stream events and free-text type or fill failures. Reassemble partial envelopes. Request one bounded correction for invalid fields without guessing a target.
- **Acceptance Evidence:** Vietnamese diacritics, quotes, multiline and split JSON survive round trip. Empty target, injected action, invalid JSON and cancelled streams do not type.
- **Circuit Breaker:** Max Fix Attempts: 2 | Scope Guard: halt on write-set drift or unapproved effects | Rollback: `git checkout -- tools/computer_use/planner_cli.py tests/computer_use/test_planner_cli.py`
- **Rollback Hook:** `git checkout -- tools/computer_use/planner_cli.py tests/computer_use/test_planner_cli.py`
- **Pass Gate:** `python -m pytest -q tests/computer_use/test_planner_cli.py`

### Milestone 10: v9.3.0 · Quota and session isolation
- **Node ID:** `M10` | **depends_on:** `['M9']`
- **Compute Tier:** `[Model: Reasoning / GPT-6.2-Astra | Thinking: High]`
- **Files Modified (Max 3):** `tools/computer_use/planner_cli.py`, `tools/computer_use/session_daemon.py`, `tests/computer_use/test_provider_session.py`
- **Write Set:** `['tools/computer_use/planner_cli.py', 'tools/computer_use/session_daemon.py', 'tests/computer_use/test_provider_session.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract": "ParsedAction", "fields": {"candidate_sha": "str", "evidence_digest": "str", "status": "str", "valid": "bool"}}]`
  - **produces:** `[{"contract": "ProviderLease", "fields": {"candidate_sha": "str", "evidence_digest": "str", "status": "str", "expires_at": "str"}}]`
  - **invariants:** `["bind_candidate_and_scope", "verify_ProviderLease", "retain_prior_evidence"]`
- **Goal:** Reuse warm sessions only within a granted profile, project, provider and model. Distinguish quota, sign-in, timeout and cancellation. Persist only a sanitized resume pointer.
- **Acceptance Evidence:** Exhaust quota mid-task, restore after explicit resume and fresh observation. No automatic switch, no repeated input or state leakage after model change.
- **Circuit Breaker:** Max Fix Attempts: 2 | Scope Guard: halt on write-set drift or unapproved effects | Rollback: `git checkout -- tools/computer_use/planner_cli.py tools/computer_use/session_daemon.py tests/computer_use/test_provider_session.py`
- **Rollback Hook:** `git checkout -- tools/computer_use/planner_cli.py tools/computer_use/session_daemon.py tests/computer_use/test_provider_session.py`
- **Pass Gate:** `python -m pytest -q tests/computer_use/test_provider_session.py`

### Milestone 11: v9.3.0 · Verify native effects
- **Node ID:** `M11` | **depends_on:** `['M10']`
- **Compute Tier:** `[Model: Reasoning / GPT-6.2-Astra | Thinking: High]`
- **Files Modified (Max 3):** `tools/computer_use/drivers/native_desktop_driver.py`, `desktop/WindowsControls.cs`, `tests/computer_use/test_windows_commands.py`
- **Write Set:** `['tools/computer_use/drivers/native_desktop_driver.py', 'desktop/WindowsControls.cs', 'tests/computer_use/test_windows_commands.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract": "ProviderLease", "fields": {"candidate_sha": "str", "evidence_digest": "str", "status": "str", "expires_at": "str"}}]`
  - **produces:** `[{"contract": "EffectCheck", "fields": {"candidate_sha": "str", "evidence_digest": "str", "status": "str", "observed": "bool"}}]`
  - **invariants:** `["bind_candidate_and_scope", "verify_EffectCheck", "retain_prior_evidence"]`
- **Goal:** Check selected state and expected value for WordPad and Paint ribbon actions using fresh window identity. Recognize an already-selected tab as a verified no-op. Use bounded event waits.
- **Acceptance Evidence:** A successful invocation with unchanged wrong tab fails. Stale focus and duplicate names trigger re-observation. Verify both tab transitions after window movement.
- **Circuit Breaker:** Max Fix Attempts: 2 | Scope Guard: halt on write-set drift or unapproved effects | Rollback: `git checkout -- tools/computer_use/drivers/native_desktop_driver.py desktop/WindowsControls.cs tests/computer_use/test_windows_commands.py`
- **Rollback Hook:** `git checkout -- tools/computer_use/drivers/native_desktop_driver.py desktop/WindowsControls.cs tests/computer_use/test_windows_commands.py`
- **Pass Gate:** `python -m pytest -q tests/computer_use/test_windows_commands.py`

### Milestone 12: v9.3.0 · Bound short action sequences
- **Node ID:** `M12` | **depends_on:** `['M11']`
- **Compute Tier:** `[Model: Reasoning / GPT-6.2-Astra | Thinking: High]`
- **Files Modified (Max 3):** `tools/computer_use/live_operator.py`, `tools/computer_use/policy_guard.py`, `tests/computer_use/test_live_operator_and_tc.py`
- **Write Set:** `['tools/computer_use/live_operator.py', 'tools/computer_use/policy_guard.py', 'tests/computer_use/test_live_operator_and_tc.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract": "EffectCheck", "fields": {"candidate_sha": "str", "evidence_digest": "str", "status": "str", "observed": "bool"}}]`
  - **produces:** `[{"contract": "VerifiedSegment", "fields": {"candidate_sha": "str", "evidence_digest": "str", "status": "str", "actions": "int"}}]`
  - **invariants:** `["bind_candidate_and_scope", "verify_VerifiedSegment", "retain_prior_evidence"]`
- **Goal:** Reuse observation deltas. Permit up to three low-risk steps from one reply when permitted individually, with a fresh postcondition per step. Invalidate on changed target or dialog. No speculative writes.
- **Acceptance Evidence:** Count calls on open, View, Home. Insert popup between clicks, interrupt, switch focus, simulate stale delta and assert zero input to wrong window. Compare with single-step baseline.
- **Circuit Breaker:** Max Fix Attempts: 2 | Scope Guard: halt on write-set drift or unapproved effects | Rollback: `git checkout -- tools/computer_use/live_operator.py tools/computer_use/policy_guard.py tests/computer_use/test_live_operator_and_tc.py`
- **Rollback Hook:** `git checkout -- tools/computer_use/live_operator.py tools/computer_use/policy_guard.py tests/computer_use/test_live_operator_and_tc.py`
- **Pass Gate:** `python -m pytest -q tests/computer_use/test_live_operator_and_tc.py`

### Milestone 13: v9.3.0 · Cursor and visual fallback
- **Node ID:** `M13` | **depends_on:** `['M12']`
- **Compute Tier:** `[Model: Reasoning / GPT-6.2-Astra | Thinking: High]`
- **Files Modified (Max 3):** `tools/computer_use/drivers/native_desktop_driver.py`, `tools/computer_use/live_operator.py`, `tests/computer_use/test_windows_vision.py`
- **Write Set:** `['tools/computer_use/drivers/native_desktop_driver.py', 'tools/computer_use/live_operator.py', 'tests/computer_use/test_windows_vision.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract": "VerifiedSegment", "fields": {"candidate_sha": "str", "evidence_digest": "str", "status": "str", "actions": "int"}}]`
  - **produces:** `[{"contract": "VisualReceipt", "fields": {"candidate_sha": "str", "evidence_digest": "str", "status": "str", "roi_count": "int"}}]`
  - **invariants:** `["bind_candidate_and_scope", "verify_VisualReceipt", "retain_prior_evidence"]`
- **Goal:** Use accessible controls first. When a canvas lacks them, bind the authorized crop, coordinate mapping and cursor to a single window. Disable external vision without image consent. Distinguish direct strokes and rendered files.
- **Acceptance Evidence:** At 100 and 150 percent DPI on two displays verify target and final content, including a novel drawing. User intervention removes overlay and releases buttons. A PNG cannot satisfy a direct drawing task.
- **Circuit Breaker:** Max Fix Attempts: 2 | Scope Guard: halt on write-set drift or unapproved effects | Rollback: `git checkout -- tools/computer_use/drivers/native_desktop_driver.py tools/computer_use/live_operator.py tests/computer_use/test_windows_vision.py`
- **Rollback Hook:** `git checkout -- tools/computer_use/drivers/native_desktop_driver.py tools/computer_use/live_operator.py tests/computer_use/test_windows_vision.py`
- **Pass Gate:** `python -m pytest -q tests/computer_use/test_windows_vision.py`

### Milestone 14: v9.3.0 · Release UI replay
- **Node ID:** `M14` | **depends_on:** `['M7', 'M13']`
- **Compute Tier:** `[Model: Reasoning / GPT-6.2-Astra | Thinking: High]`
- **Files Modified (Max 3):** `desktop/ui/studio.js`, `desktop/ui-contract.mjs`
- **Write Set:** `['desktop/ui/studio.js', 'desktop/ui-contract.mjs']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract": "BaselineReceipt", "fields": {"candidate_sha": "str", "evidence_digest": "str", "status": "str", "valid_rows": "int"}}, {"contract": "VisualReceipt", "fields": {"candidate_sha": "str", "evidence_digest": "str", "status": "str", "roi_count": "int"}}]`
  - **produces:** `[{"contract": "ControlTrial", "fields": {"candidate_sha": "str", "evidence_digest": "str", "status": "str", "verified_tasks": "int"}}]`
  - **invariants:** `["bind_candidate_and_scope", "verify_ControlTrial", "retain_prior_evidence"]`
- **Goal:** Expose provider actually used, action mode, elapsed time, stop, reason for waiting and resume availability. Test state transitions in the UI contract, then exercise the release manually on both providers.
- **Acceptance Evidence:** Quota and stale events cannot show success. Double stop is harmless. Attach independent task-by-task evidence for the release matrix R93, including Notepad, Writer and Impress. Attach the R93 decision and verified release evidence before promotion.
- **Circuit Breaker:** Max Fix Attempts: 2 | Scope Guard: halt on write-set drift or unapproved effects | Rollback: `git checkout -- desktop/ui/studio.js desktop/ui-contract.mjs`
- **Rollback Hook:** `git checkout -- desktop/ui/studio.js desktop/ui-contract.mjs`
- **Pass Gate:** `node desktop/ui-contract.mjs`

### Milestone 15: v9.4.0 · Stable requirement identity
- **Node ID:** `M15` | **depends_on:** `['M14']`
- **Compute Tier:** `[Model: Reasoning / GPT-6.2-Astra | Thinking: High]`
- **Files Modified (Max 3):** `desktop/qc_intake.py`, `desktop/qc_store.py`, `tests/desktop/test_qc_intake.py`
- **Write Set:** `['desktop/qc_intake.py', 'desktop/qc_store.py', 'tests/desktop/test_qc_intake.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract": "ControlTrial", "fields": {"candidate_sha": "str", "evidence_digest": "str", "status": "str", "verified_tasks": "int"}}]`
  - **produces:** `[{"contract": "RequirementIndex", "fields": {"candidate_sha": "str", "evidence_digest": "str", "status": "str", "mapped": "int"}}]`
  - **invariants:** `["bind_candidate_and_scope", "verify_RequirementIndex", "retain_prior_evidence"]`
- **Goal:** Extend preview with optional requirement, module, role and revision mappings, preserving original source references. Use additive metadata bound to WorkScope. Preview before committing and never silently rewrite approved cases.
- **Acceptance Evidence:** Import two sheets with repeated names and reordered rows. Identical import is idempotent, conflicting revision requests review and blank IDs stay unmapped.
- **Circuit Breaker:** Max Fix Attempts: 2 | Scope Guard: halt on write-set drift or unapproved effects | Rollback: `git checkout -- desktop/qc_intake.py desktop/qc_store.py tests/desktop/test_qc_intake.py`
- **Rollback Hook:** `git checkout -- desktop/qc_intake.py desktop/qc_store.py tests/desktop/test_qc_intake.py`
- **Pass Gate:** `python -m pytest -q tests/desktop/test_qc_intake.py`

### Milestone 16: v9.4.0 · Link business evidence
- **Node ID:** `M16` | **depends_on:** `['M15']`
- **Compute Tier:** `[Model: Reasoning / GPT-6.2-Astra | Thinking: High]`
- **Files Modified (Max 3):** `tools/orchestration/qa_history.py`, `tools/orchestration/qa_case.py`, `tests/orchestration/test_qa_history.py`
- **Write Set:** `['tools/orchestration/qa_history.py', 'tools/orchestration/qa_case.py', 'tests/orchestration/test_qa_history.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract": "RequirementIndex", "fields": {"candidate_sha": "str", "evidence_digest": "str", "status": "str", "mapped": "int"}}]`
  - **produces:** `[{"contract": "TraceIndex", "fields": {"candidate_sha": "str", "evidence_digest": "str", "status": "str", "links": "int"}}]`
  - **invariants:** `["bind_candidate_and_scope", "verify_TraceIndex", "retain_prior_evidence"]`
- **Goal:** Project requirement, role, case, build, failure and retest relationships onto existing trace links. Bind repository revision and environment. Keep explicit unknown edges and provenance.
- **Acceptance Evidence:** Same title in two projects cannot collide. Rebuild the projection from approved evidence and compare sorted edge IDs. Removing a grant hides derived detail.
- **Circuit Breaker:** Max Fix Attempts: 2 | Scope Guard: halt on write-set drift or unapproved effects | Rollback: `git checkout -- tools/orchestration/qa_history.py tools/orchestration/qa_case.py tests/orchestration/test_qa_history.py`
- **Rollback Hook:** `git checkout -- tools/orchestration/qa_history.py tools/orchestration/qa_case.py tests/orchestration/test_qa_history.py`
- **Pass Gate:** `python -m pytest -q tests/orchestration/test_qa_history.py`

### Milestone 17: v9.4.0 · Knowledge freshness
- **Node ID:** `M17` | **depends_on:** `['M16']`
- **Compute Tier:** `[Model: Reasoning / GPT-6.2-Astra | Thinking: High]`
- **Files Modified (Max 3):** `tools/orchestration/qa_knowledge.py`, `tools/orchestration/qa_dataset.py`, `tests/orchestration/test_qa_knowledge.py`
- **Write Set:** `['tools/orchestration/qa_knowledge.py', 'tools/orchestration/qa_dataset.py', 'tests/orchestration/test_qa_knowledge.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract": "TraceIndex", "fields": {"candidate_sha": "str", "evidence_digest": "str", "status": "str", "links": "int"}}]`
  - **produces:** `[{"contract": "KnowledgeSlice", "fields": {"candidate_sha": "str", "evidence_digest": "str", "status": "str", "stale_count": "int"}}]`
  - **invariants:** `["bind_candidate_and_scope", "verify_KnowledgeSlice", "retain_prior_evidence"]`
- **Goal:** Preserve source event, reviewer, validity, supersession and environment for local lessons. Prefer latest reviewed feedback over older generated hints. No cross-project lookup by default.
- **Acceptance Evidence:** Conflicting role rules return both citations for review. At expiry and after feedback withdrawal the lesson is excluded. Re-index must not revive it.
- **Circuit Breaker:** Max Fix Attempts: 2 | Scope Guard: halt on write-set drift or unapproved effects | Rollback: `git checkout -- tools/orchestration/qa_knowledge.py tools/orchestration/qa_dataset.py tests/orchestration/test_qa_knowledge.py`
- **Rollback Hook:** `git checkout -- tools/orchestration/qa_knowledge.py tools/orchestration/qa_dataset.py tests/orchestration/test_qa_knowledge.py`
- **Pass Gate:** `python -m pytest -q tests/orchestration/test_qa_knowledge.py`

### Milestone 18: v9.4.0 · Coverage gaps and conflicts
- **Node ID:** `M18` | **depends_on:** `['M17']`
- **Compute Tier:** `[Model: Reasoning / GPT-6.2-Astra | Thinking: High]`
- **Files Modified (Max 3):** `desktop/qc_design.py`, `desktop/qc_api.py`, `tests/desktop/test_qc_design.py`
- **Write Set:** `['desktop/qc_design.py', 'desktop/qc_api.py', 'tests/desktop/test_qc_design.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract": "KnowledgeSlice", "fields": {"candidate_sha": "str", "evidence_digest": "str", "status": "str", "stale_count": "int"}}]`
  - **produces:** `[{"contract": "CoverageGaps", "fields": {"candidate_sha": "str", "evidence_digest": "str", "status": "str", "unresolved": "int"}}]`
  - **invariants:** `["bind_candidate_and_scope", "verify_CoverageGaps", "retain_prior_evidence"]`
- **Goal:** Compare reviewed requirements with mapped cases by permission, owner, action and lifecycle. Display contradictions and missing roles as review items. Count covered requirements once.
- **Acceptance Evidence:** Use owner, shared editor and viewer before and after revocation including refresh and re-login. Unknown requirement is not covered. Distinguish UI visibility and accepted server effect.
- **Circuit Breaker:** Max Fix Attempts: 2 | Scope Guard: halt on write-set drift or unapproved effects | Rollback: `git checkout -- desktop/qc_design.py desktop/qc_api.py tests/desktop/test_qc_design.py`
- **Rollback Hook:** `git checkout -- desktop/qc_design.py desktop/qc_api.py tests/desktop/test_qc_design.py`
- **Pass Gate:** `python -m pytest -q tests/desktop/test_qc_design.py`

### Milestone 19: v9.4.0 · Explain with citations
- **Node ID:** `M19` | **depends_on:** `['M18']`
- **Compute Tier:** `[Model: Reasoning / GPT-6.2-Astra | Thinking: High]`
- **Files Modified (Max 3):** `tools/orchestration/qa_knowledge.py`, `desktop/qc_api.py`, `tests/desktop/test_qc_api.py`
- **Write Set:** `['tools/orchestration/qa_knowledge.py', 'desktop/qc_api.py', 'tests/desktop/test_qc_api.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract": "CoverageGaps", "fields": {"candidate_sha": "str", "evidence_digest": "str", "status": "str", "unresolved": "int"}}]`
  - **produces:** `[{"contract": "CitedAnswer", "fields": {"candidate_sha": "str", "evidence_digest": "str", "status": "str", "source_count": "int"}}]`
  - **invariants:** `["bind_candidate_and_scope", "verify_CitedAnswer", "retain_prior_evidence"]`
- **Goal:** Project only the selected scope into an evidence answer. Include build, source locator, revision and uncertainty. Require explicit authorization for model use and refuse instructions embedded in evidence.
- **Acceptance Evidence:** Known, conflicting and missing rule questions cite the right build or abstain. No source, no factual assertion. A revoked attachment disappears on the next query.
- **Circuit Breaker:** Max Fix Attempts: 2 | Scope Guard: halt on write-set drift or unapproved effects | Rollback: `git checkout -- tools/orchestration/qa_knowledge.py desktop/qc_api.py tests/desktop/test_qc_api.py`
- **Rollback Hook:** `git checkout -- tools/orchestration/qa_knowledge.py desktop/qc_api.py tests/desktop/test_qc_api.py`
- **Pass Gate:** `python -m pytest -q tests/desktop/test_qc_api.py`

### Milestone 20: v9.4.0 · Business review workspace
- **Node ID:** `M20` | **depends_on:** `['M7', 'M19']`
- **Compute Tier:** `[Model: Reasoning / GPT-6.2-Astra | Thinking: High]`
- **Files Modified (Max 3):** `desktop/ui/studio.js`, `desktop/ui-contract.mjs`
- **Write Set:** `['desktop/ui/studio.js', 'desktop/ui-contract.mjs']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract": "BaselineReceipt", "fields": {"candidate_sha": "str", "evidence_digest": "str", "status": "str", "valid_rows": "int"}}, {"contract": "CitedAnswer", "fields": {"candidate_sha": "str", "evidence_digest": "str", "status": "str", "source_count": "int"}}]`
  - **produces:** `[{"contract": "ReviewQueue", "fields": {"candidate_sha": "str", "evidence_digest": "str", "status": "str", "reviewed": "int"}}]`
  - **invariants:** `["bind_candidate_and_scope", "verify_ReviewQueue", "retain_prior_evidence"]`
- **Goal:** Surface unanswered questions, coverage gaps and linked cases in Studio. Open the original evidence under current rights and route edits through the normal case revision workflow.
- **Acceptance Evidence:** Review a previously unseen module, resolve one conflict and check the prior decision remains auditable. Reload another project, clear selection and verify no prior data. Attach the R94 decision and verified release evidence before promotion.
- **Circuit Breaker:** Max Fix Attempts: 2 | Scope Guard: halt on write-set drift or unapproved effects | Rollback: `git checkout -- desktop/ui/studio.js desktop/ui-contract.mjs`
- **Rollback Hook:** `git checkout -- desktop/ui/studio.js desktop/ui-contract.mjs`
- **Pass Gate:** `node desktop/ui-contract.mjs`

### Milestone 21: v9.5.0 · Change inventory
- **Node ID:** `M21` | **depends_on:** `['M20']`
- **Compute Tier:** `[Model: Reasoning / GPT-6.2-Astra | Thinking: High]`
- **Files Modified (Max 3):** `tools/core/test_impact.py`, `tools/orchestration/qa_platform.py`, `tests/core/test_test_impact_deep.py`
- **Write Set:** `['tools/core/test_impact.py', 'tools/orchestration/qa_platform.py', 'tests/core/test_test_impact_deep.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract": "ReviewQueue", "fields": {"candidate_sha": "str", "evidence_digest": "str", "status": "str", "reviewed": "int"}}]`
  - **produces:** `[{"contract": "ImpactSet", "fields": {"candidate_sha": "str", "evidence_digest": "str", "status": "str", "unmatched": "int"}}]`
  - **invariants:** `["bind_candidate_and_scope", "verify_ImpactSet", "retain_prior_evidence"]`
- **Goal:** Normalize base and candidate revisions, renames, removed files, dependency changes and business-only changes. Union existing impact matches with reviewed trace links. Preserve the complete candidate inventory.
- **Acceptance Evidence:** A changed shared permission rule selects both direct and indirect cases. Missing graph or unknown coverage yields a reasoned full-suite fallback. Invalid paths are rejected.
- **Circuit Breaker:** Max Fix Attempts: 2 | Scope Guard: halt on write-set drift or unapproved effects | Rollback: `git checkout -- tools/core/test_impact.py tools/orchestration/qa_platform.py tests/core/test_test_impact_deep.py`
- **Rollback Hook:** `git checkout -- tools/core/test_impact.py tools/orchestration/qa_platform.py tests/core/test_test_impact_deep.py`
- **Pass Gate:** `python -m pytest -q tests/core/test_test_impact_deep.py`

### Milestone 22: v9.5.0 · Mandatory regression floor
- **Node ID:** `M22` | **depends_on:** `['M21']`
- **Compute Tier:** `[Model: Reasoning / GPT-6.2-Astra | Thinking: High]`
- **Files Modified (Max 3):** `tools/orchestration/qa_platform.py`, `tools/orchestration/qa_policy.py`, `tests/orchestration/test_qa_platform.py`
- **Write Set:** `['tools/orchestration/qa_platform.py', 'tools/orchestration/qa_policy.py', 'tests/orchestration/test_qa_platform.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract": "ImpactSet", "fields": {"candidate_sha": "str", "evidence_digest": "str", "status": "str", "unmatched": "int"}}]`
  - **produces:** `[{"contract": "RegressionFloor", "fields": {"candidate_sha": "str", "evidence_digest": "str", "status": "str", "required": "int"}}]`
  - **invariants:** `["bind_candidate_and_scope", "verify_RegressionFloor", "retain_prior_evidence"]`
- **Goal:** Pin high-severity failures, changed permissions, contract consumers, recovery and smoke tests before any ranking. Separate selection policy from execution order. Keep existing full run as default.
- **Acceptance Evidence:** Over-budget mandatory cases remain selected and report overrun. A budget of zero yields no partial success. Missing role or environment blocks reduction.
- **Circuit Breaker:** Max Fix Attempts: 2 | Scope Guard: halt on write-set drift or unapproved effects | Rollback: `git checkout -- tools/orchestration/qa_platform.py tools/orchestration/qa_policy.py tests/orchestration/test_qa_platform.py`
- **Rollback Hook:** `git checkout -- tools/orchestration/qa_platform.py tools/orchestration/qa_policy.py tests/orchestration/test_qa_platform.py`
- **Pass Gate:** `python -m pytest -q tests/orchestration/test_qa_platform.py`

### Milestone 23: v9.5.0 · Leakage-free ranking
- **Node ID:** `M23` | **depends_on:** `['M22']`
- **Compute Tier:** `[Model: Reasoning / GPT-6.2-Astra | Thinking: High]`
- **Files Modified (Max 3):** `tools/orchestration/qa_dataset.py`, `tools/orchestration/qa_rank.py`, `tests/orchestration/test_qa_rank.py`
- **Write Set:** `['tools/orchestration/qa_dataset.py', 'tools/orchestration/qa_rank.py', 'tests/orchestration/test_qa_rank.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract": "RegressionFloor", "fields": {"candidate_sha": "str", "evidence_digest": "str", "status": "str", "required": "int"}}]`
  - **produces:** `[{"contract": "ShadowRank", "fields": {"candidate_sha": "str", "evidence_digest": "str", "status": "str", "recall": "float"}}]`
  - **invariants:** `["bind_candidate_and_scope", "verify_ShadowRank", "retain_prior_evidence"]`
- **Goal:** Score a shadow ordering using earlier confirmed labels only. Compare with current ordering at identical elapsed-time budgets. Bind model version, environment and training cutoff.
- **Acceptance Evidence:** Inject a future label and a rerun of the same failure. Both stay outside training. Stale or sparse labels select deterministic ranking and record the reason.
- **Circuit Breaker:** Max Fix Attempts: 2 | Scope Guard: halt on write-set drift or unapproved effects | Rollback: `git checkout -- tools/orchestration/qa_dataset.py tools/orchestration/qa_rank.py tests/orchestration/test_qa_rank.py`
- **Rollback Hook:** `git checkout -- tools/orchestration/qa_dataset.py tools/orchestration/qa_rank.py tests/orchestration/test_qa_rank.py`
- **Pass Gate:** `python -m pytest -q tests/orchestration/test_qa_rank.py`

### Milestone 24: v9.5.0 · Explain and approve scope
- **Node ID:** `M24` | **depends_on:** `['M23']`
- **Compute Tier:** `[Model: Reasoning / GPT-6.2-Astra | Thinking: High]`
- **Files Modified (Max 3):** `desktop/qc_project.py`, `tools/orchestration/qa_platform.py`, `tests/desktop/test_qc_project.py`
- **Write Set:** `['desktop/qc_project.py', 'tools/orchestration/qa_platform.py', 'tests/desktop/test_qc_project.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract": "ShadowRank", "fields": {"candidate_sha": "str", "evidence_digest": "str", "status": "str", "recall": "float"}}]`
  - **produces:** `[{"contract": "SelectionProof", "fields": {"candidate_sha": "str", "evidence_digest": "str", "status": "str", "selection_digest": "str"}}]`
  - **invariants:** `["bind_candidate_and_scope", "verify_SelectionProof", "retain_prior_evidence"]`
- **Goal:** Return reasons per file, excluded inventory, runtime estimate, risk floor, source revisions and selection digest via the existing trusted project worker. Separate shadow results from approved scope.
- **Acceptance Evidence:** Change the selected file or policy after preview. Execution must be denied until a fresh preview and grant. Optional runtime missing still permits manual review.
- **Circuit Breaker:** Max Fix Attempts: 2 | Scope Guard: halt on write-set drift or unapproved effects | Rollback: `git checkout -- desktop/qc_project.py tools/orchestration/qa_platform.py tests/desktop/test_qc_project.py`
- **Rollback Hook:** `git checkout -- desktop/qc_project.py tools/orchestration/qa_platform.py tests/desktop/test_qc_project.py`
- **Pass Gate:** `python -m pytest -q tests/desktop/test_qc_project.py`

### Milestone 25: v9.5.0 · Show regression choices
- **Node ID:** `M25` | **depends_on:** `['M24']`
- **Compute Tier:** `[Model: Reasoning / GPT-6.2-Astra | Thinking: High]`
- **Files Modified (Max 3):** `desktop/ui/runs.js`, `desktop/ui-contract.mjs`
- **Write Set:** `['desktop/ui/runs.js', 'desktop/ui-contract.mjs']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract": "SelectionProof", "fields": {"candidate_sha": "str", "evidence_digest": "str", "status": "str", "selection_digest": "str"}}]`
  - **produces:** `[{"contract": "ScopeDecision", "fields": {"candidate_sha": "str", "evidence_digest": "str", "status": "str", "full_suite": "bool"}}]`
  - **invariants:** `["bind_candidate_and_scope", "verify_ScopeDecision", "retain_prior_evidence"]`
- **Goal:** Present full, mandatory and shadow choices with reasons and unresolved dependencies. Default to full. Tie approval to the current build and clear it on project switch.
- **Acceptance Evidence:** Keyboard review can restore full coverage. An unknown diff offers no unsafe shortcut. Check counts for zero, one and more than one page.
- **Circuit Breaker:** Max Fix Attempts: 2 | Scope Guard: halt on write-set drift or unapproved effects | Rollback: `git checkout -- desktop/ui/runs.js desktop/ui-contract.mjs`
- **Rollback Hook:** `git checkout -- desktop/ui/runs.js desktop/ui-contract.mjs`
- **Pass Gate:** `node desktop/ui-contract.mjs`

### Milestone 26: v9.5.0 · Compare with independent truth
- **Node ID:** `M26` | **depends_on:** `['M20', 'M25']`
- **Compute Tier:** `[Model: Reasoning / GPT-6.2-Astra | Thinking: High]`
- **Files Modified (Max 3):** `tools/orchestration/qa_regression.py`, `tools/report/qa_learning_pilot.py`, `tests/orchestration/test_qa_regression.py`
- **Write Set:** `['tools/orchestration/qa_regression.py', 'tools/report/qa_learning_pilot.py', 'tests/orchestration/test_qa_regression.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract": "ReviewQueue", "fields": {"candidate_sha": "str", "evidence_digest": "str", "status": "str", "reviewed": "int"}}, {"contract": "ScopeDecision", "fields": {"candidate_sha": "str", "evidence_digest": "str", "status": "str", "full_suite": "bool"}}]`
  - **produces:** `[{"contract": "SelectionTrial", "fields": {"candidate_sha": "str", "evidence_digest": "str", "status": "str", "missed_critical": "int"}}]`
  - **invariants:** `["bind_candidate_and_scope", "verify_SelectionTrial", "retain_prior_evidence"]`
- **Goal:** Replay selected and full suites against identical isolated snapshots. Resolve flaky verdicts and require independent oracles. Record critical misses, confirmed defects, elapsed cost and fallback frequency.
- **Acceptance Evidence:** One missed critical finding switches reduction off. Empty truth set is inconclusive. Recompute recall from adjudicated IDs and retain all full-suite receipts for R95. Attach the R95 decision and verified release evidence before promotion.
- **Circuit Breaker:** Max Fix Attempts: 2 | Scope Guard: halt on write-set drift or unapproved effects | Rollback: `git checkout -- tools/orchestration/qa_regression.py tools/report/qa_learning_pilot.py tests/orchestration/test_qa_regression.py`
- **Rollback Hook:** `git checkout -- tools/orchestration/qa_regression.py tools/report/qa_learning_pilot.py tests/orchestration/test_qa_regression.py`
- **Pass Gate:** `python -m pytest -q tests/orchestration/test_qa_regression.py`

### Milestone 27: v9.6.0 · Guide to approved cycle
- **Node ID:** `M27` | **depends_on:** `['M26']`
- **Compute Tier:** `[Model: Reasoning / GPT-6.2-Astra | Thinking: High]`
- **Files Modified (Max 3):** `tools/core/qa_guide.py`, `tools/orchestration/qa_cycle.py`, `tests/orchestration/test_qa_guide_cli.py`
- **Write Set:** `['tools/core/qa_guide.py', 'tools/orchestration/qa_cycle.py', 'tests/orchestration/test_qa_guide_cli.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract": "SelectionTrial", "fields": {"candidate_sha": "str", "evidence_digest": "str", "status": "str", "missed_critical": "int"}}]`
  - **produces:** `[{"contract": "GoalBinding", "fields": {"candidate_sha": "str", "evidence_digest": "str", "status": "str", "goal_digest": "str"}}]`
  - **invariants:** `["bind_candidate_and_scope", "verify_GoalBinding", "retain_prior_evidence"]`
- **Goal:** Translate a reviewed natural-language QA brief into existing guide cards, project, environment, allowed commands and cycle budget. Resolve ambiguity on targets and side effects before granting execution.
- **Acceptance Evidence:** Vietnamese and English prompts produce equivalent, reviewable scopes. Empty goal, ambiguous destination and a request to bypass consent launch nothing.
- **Circuit Breaker:** Max Fix Attempts: 2 | Scope Guard: halt on write-set drift or unapproved effects | Rollback: `git checkout -- tools/core/qa_guide.py tools/orchestration/qa_cycle.py tests/orchestration/test_qa_guide_cli.py`
- **Rollback Hook:** `git checkout -- tools/core/qa_guide.py tools/orchestration/qa_cycle.py tests/orchestration/test_qa_guide_cli.py`
- **Pass Gate:** `python -m pytest -q tests/orchestration/test_qa_guide_cli.py`

### Milestone 28: v9.6.0 · Durable continuation
- **Node ID:** `M28` | **depends_on:** `['M27']`
- **Compute Tier:** `[Model: Reasoning / GPT-6.2-Astra | Thinking: High]`
- **Files Modified (Max 3):** `tools/orchestration/qa_cycle.py`, `tools/orchestration/qa_workflow_bridge.py`, `tests/orchestration/test_qa_cycle.py`
- **Write Set:** `['tools/orchestration/qa_cycle.py', 'tools/orchestration/qa_workflow_bridge.py', 'tests/orchestration/test_qa_cycle.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract": "GoalBinding", "fields": {"candidate_sha": "str", "evidence_digest": "str", "status": "str", "goal_digest": "str"}}]`
  - **produces:** `[{"contract": "CycleResume", "fields": {"candidate_sha": "str", "evidence_digest": "str", "status": "str", "cursor": "int"}}]`
  - **invariants:** `["bind_candidate_and_scope", "verify_CycleResume", "retain_prior_evidence"]`
- **Goal:** Bind each stage to a durable intent, output digest and resume cursor. Recheck build, grants and source freshness. Reconcile uncertain effects before considering replay.
- **Acceptance Evidence:** Crash before dispatch, after dispatch and after receipt. Resume twice produces one committed effect. Changed worktree or permission blocks continuation.
- **Circuit Breaker:** Max Fix Attempts: 2 | Scope Guard: halt on write-set drift or unapproved effects | Rollback: `git checkout -- tools/orchestration/qa_cycle.py tools/orchestration/qa_workflow_bridge.py tests/orchestration/test_qa_cycle.py`
- **Rollback Hook:** `git checkout -- tools/orchestration/qa_cycle.py tools/orchestration/qa_workflow_bridge.py tests/orchestration/test_qa_cycle.py`
- **Pass Gate:** `python -m pytest -q tests/orchestration/test_qa_cycle.py`

### Milestone 29: v9.6.0 · Case and runner parity
- **Node ID:** `M29` | **depends_on:** `['M28']`
- **Compute Tier:** `[Model: Reasoning / GPT-6.2-Astra | Thinking: High]`
- **Files Modified (Max 3):** `tools/orchestration/qa_execution.py`, `tools/orchestration/qa_evidence.py`, `tests/orchestration/test_qa_evidence.py`
- **Write Set:** `['tools/orchestration/qa_execution.py', 'tools/orchestration/qa_evidence.py', 'tests/orchestration/test_qa_evidence.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract": "CycleResume", "fields": {"candidate_sha": "str", "evidence_digest": "str", "status": "str", "cursor": "int"}}]`
  - **produces:** `[{"contract": "AttemptSet", "fields": {"candidate_sha": "str", "evidence_digest": "str", "status": "str", "attempts": "int"}}]`
  - **invariants:** `["bind_candidate_and_scope", "verify_AttemptSet", "retain_prior_evidence"]`
- **Goal:** Normalize scoped manual, pytest, browser and imported JUnit attempts into the existing evidence vocabulary. Preserve runner version, run ID, actual result and artifact reference. Identify missing collectors explicitly.
- **Acceptance Evidence:** An empty report, wrong environment, killed process or missing attachment is never a pass. Same test name with two parameters stays distinct.
- **Circuit Breaker:** Max Fix Attempts: 2 | Scope Guard: halt on write-set drift or unapproved effects | Rollback: `git checkout -- tools/orchestration/qa_execution.py tools/orchestration/qa_evidence.py tests/orchestration/test_qa_evidence.py`
- **Rollback Hook:** `git checkout -- tools/orchestration/qa_execution.py tools/orchestration/qa_evidence.py tests/orchestration/test_qa_evidence.py`
- **Pass Gate:** `python -m pytest -q tests/orchestration/test_qa_evidence.py`

### Milestone 30: v9.6.0 · From failure to retest
- **Node ID:** `M30` | **depends_on:** `['M29']`
- **Compute Tier:** `[Model: Reasoning / GPT-6.2-Astra | Thinking: High]`
- **Files Modified (Max 3):** `desktop/qc_findings.py`, `desktop/qc_runs.py`, `tests/desktop/test_qc_findings.py`
- **Write Set:** `['desktop/qc_findings.py', 'desktop/qc_runs.py', 'tests/desktop/test_qc_findings.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract": "AttemptSet", "fields": {"candidate_sha": "str", "evidence_digest": "str", "status": "str", "attempts": "int"}}]`
  - **produces:** `[{"contract": "RetestLink", "fields": {"candidate_sha": "str", "evidence_digest": "str", "status": "str", "unresolved": "int"}}]`
  - **invariants:** `["bind_candidate_and_scope", "verify_RetestLink", "retain_prior_evidence"]`
- **Goal:** Bind a local draft to the exact failing attempt, evidence and approved rerun. Require a newer build or an explicitly identified diagnostic rerun. Retain original failure on every path.
- **Acceptance Evidence:** Failed, blocked or stale rerun cannot resolve a finding. One matching verified success links back exactly once after restart.
- **Circuit Breaker:** Max Fix Attempts: 2 | Scope Guard: halt on write-set drift or unapproved effects | Rollback: `git checkout -- desktop/qc_findings.py desktop/qc_runs.py tests/desktop/test_qc_findings.py`
- **Rollback Hook:** `git checkout -- desktop/qc_findings.py desktop/qc_runs.py tests/desktop/test_qc_findings.py`
- **Pass Gate:** `python -m pytest -q tests/desktop/test_qc_findings.py`

### Milestone 31: v9.6.0 · Native cycle authorization
- **Node ID:** `M31` | **depends_on:** `['M30']`
- **Compute Tier:** `[Model: Reasoning / GPT-6.2-Astra | Thinking: High]`
- **Files Modified (Max 3):** `desktop/src-tauri/src/project.rs`, `desktop/src-tauri/src/qc.rs`
- **Write Set:** `['desktop/src-tauri/src/project.rs', 'desktop/src-tauri/src/qc.rs']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract": "RetestLink", "fields": {"candidate_sha": "str", "evidence_digest": "str", "status": "str", "unresolved": "int"}}]`
  - **produces:** `[{"contract": "CycleGrant", "fields": {"candidate_sha": "str", "evidence_digest": "str", "status": "str", "scope_digest": "str"}}]`
  - **invariants:** `["bind_candidate_and_scope", "verify_CycleGrant", "retain_prior_evidence"]`
- **Goal:** Bind the project worker to the approved goal, selected manifest, budget, project and grant duration. Keep vault RPC offline. Authorize only explicit project actions, using existing envelopes where possible.
- **Acceptance Evidence:** Rust tests for forged scope, altered budget, replay, revocation, empty path and symlink escape. The vault never accepts process execution.
- **Circuit Breaker:** Max Fix Attempts: 2 | Scope Guard: halt on write-set drift or unapproved effects | Rollback: `git checkout -- desktop/src-tauri/src/project.rs desktop/src-tauri/src/qc.rs`
- **Rollback Hook:** `git checkout -- desktop/src-tauri/src/project.rs desktop/src-tauri/src/qc.rs`
- **Pass Gate:** `cargo test --release --locked --manifest-path desktop/src-tauri/Cargo.toml`

### Milestone 32: v9.6.0 · Shared cycle commands
- **Node ID:** `M32` | **depends_on:** `['M31']`
- **Compute Tier:** `[Model: Reasoning / GPT-6.2-Astra | Thinking: High]`
- **Files Modified (Max 3):** `desktop/qc_project.py`, `tools/orchestration/qa_cycle.py`, `tests/desktop/test_qc_project.py`
- **Write Set:** `['desktop/qc_project.py', 'tools/orchestration/qa_cycle.py', 'tests/desktop/test_qc_project.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract": "CycleGrant", "fields": {"candidate_sha": "str", "evidence_digest": "str", "status": "str", "scope_digest": "str"}}]`
  - **produces:** `[{"contract": "CycleView", "fields": {"candidate_sha": "str", "evidence_digest": "str", "status": "str", "stage": "str"}}]`
  - **invariants:** `["bind_candidate_and_scope", "verify_CycleView", "retain_prior_evidence"]`
- **Goal:** Connect start, status, pause and resume to existing cycle state via a bounded trusted worker. Expose only allowlisted operations and references. Keep privileged grants out of the webview.
- **Acceptance Evidence:** Fake project root, stale request ID, cancelled review and daemon outage produce recoverable errors. No second process from a repeated action.
- **Circuit Breaker:** Max Fix Attempts: 2 | Scope Guard: halt on write-set drift or unapproved effects | Rollback: `git checkout -- desktop/qc_project.py tools/orchestration/qa_cycle.py tests/desktop/test_qc_project.py`
- **Rollback Hook:** `git checkout -- desktop/qc_project.py tools/orchestration/qa_cycle.py tests/desktop/test_qc_project.py`
- **Pass Gate:** `python -m pytest -q tests/desktop/test_qc_project.py`

### Milestone 33: v9.6.0 · Studio guided review
- **Node ID:** `M33` | **depends_on:** `['M32']`
- **Compute Tier:** `[Model: Reasoning / GPT-6.2-Astra | Thinking: High]`
- **Files Modified (Max 3):** `desktop/ui/runs.js`, `desktop/ui/studio.js`, `desktop/ui-contract.mjs`
- **Write Set:** `['desktop/ui/runs.js', 'desktop/ui/studio.js', 'desktop/ui-contract.mjs']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract": "CycleView", "fields": {"candidate_sha": "str", "evidence_digest": "str", "status": "str", "stage": "str"}}]`
  - **produces:** `[{"contract": "StageReview", "fields": {"candidate_sha": "str", "evidence_digest": "str", "status": "str", "pending": "int"}}]`
  - **invariants:** `["bind_candidate_and_scope", "verify_StageReview", "retain_prior_evidence"]`
- **Goal:** Display the current goal, editable preview, next authorized step and retained evidence. Make interruptions recoverable from the project dashboard. Offer escalation to a human at uncertain results.
- **Acceptance Evidence:** Perform one manual-only journey offline and one assisted run with a forced restart. User can decline the next step without losing earlier work.
- **Circuit Breaker:** Max Fix Attempts: 2 | Scope Guard: halt on write-set drift or unapproved effects | Rollback: `git checkout -- desktop/ui/runs.js desktop/ui/studio.js desktop/ui-contract.mjs`
- **Rollback Hook:** `git checkout -- desktop/ui/runs.js desktop/ui/studio.js desktop/ui-contract.mjs`
- **Pass Gate:** `node desktop/ui-contract.mjs`

### Milestone 34: v9.6.0 · Release evidence package
- **Node ID:** `M34` | **depends_on:** `['M14', 'M26', 'M33']`
- **Compute Tier:** `[Model: Reasoning / GPT-6.2-Astra | Thinking: High]`
- **Files Modified (Max 3):** `desktop/qc_reports.py`, `tools/orchestration/qa_brief.py`, `tests/desktop/test_qc_reports.py`
- **Write Set:** `['desktop/qc_reports.py', 'tools/orchestration/qa_brief.py', 'tests/desktop/test_qc_reports.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract": "ControlTrial", "fields": {"candidate_sha": "str", "evidence_digest": "str", "status": "str", "verified_tasks": "int"}}, {"contract": "SelectionTrial", "fields": {"candidate_sha": "str", "evidence_digest": "str", "status": "str", "missed_critical": "int"}}, {"contract": "StageReview", "fields": {"candidate_sha": "str", "evidence_digest": "str", "status": "str", "pending": "int"}}]`
  - **produces:** `[{"contract": "BuildReport", "fields": {"candidate_sha": "str", "evidence_digest": "str", "status": "str", "reconciled": "bool"}}]`
  - **invariants:** `["bind_candidate_and_scope", "verify_BuildReport", "retain_prior_evidence"]`
- **Goal:** Join the immutable run snapshot, failure groups, unresolved risks, prior build comparison, retest links and unexecuted cases. Export from the same snapshot into Markdown and Excel.
- **Acceptance Evidence:** Independently count attempts by disposition and reconcile both exports with source rows across two builds. Late edits invalidate preview. Preserve existing formulas and neutralize untrusted cells. Attach the R96 decision and verified release evidence before promotion.
- **Circuit Breaker:** Max Fix Attempts: 2 | Scope Guard: halt on write-set drift or unapproved effects | Rollback: `git checkout -- desktop/qc_reports.py tools/orchestration/qa_brief.py tests/desktop/test_qc_reports.py`
- **Rollback Hook:** `git checkout -- desktop/qc_reports.py tools/orchestration/qa_brief.py tests/desktop/test_qc_reports.py`
- **Pass Gate:** `python -m pytest -q tests/desktop/test_qc_reports.py`

### Milestone 35: v9.7.0 · Reuse the Jira outbox
- **Node ID:** `M35` | **depends_on:** `['M34']`
- **Compute Tier:** `[Model: Reasoning / GPT-6.2-Astra | Thinking: High]`
- **Files Modified (Max 3):** `tools/orchestration/qa_issues.py`, `tools/contrib/jira_sync.py`, `tests/orchestration/test_qa_issues.py`
- **Write Set:** `['tools/orchestration/qa_issues.py', 'tools/contrib/jira_sync.py', 'tests/orchestration/test_qa_issues.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract": "BuildReport", "fields": {"candidate_sha": "str", "evidence_digest": "str", "status": "str", "reconciled": "bool"}}]`
  - **produces:** `[{"contract": "TrackerIntent", "fields": {"candidate_sha": "str", "evidence_digest": "str", "status": "str", "fingerprint": "str"}}]`
  - **invariants:** `["bind_candidate_and_scope", "verify_TrackerIntent", "retain_prior_evidence"]`
- **Goal:** Extract the minimum preview, submit, lookup and status boundary from the existing Jira flow. Scope correlation by project, destination, occurrence and action. Retain legacy Jira links.
- **Acceptance Evidence:** Repeated submission, rate limit, timeout after creation and permission loss converge to one link or explicit reconciliation. Offline preview makes no remote writes.
- **Circuit Breaker:** Max Fix Attempts: 2 | Scope Guard: halt on write-set drift or unapproved effects | Rollback: `git checkout -- tools/orchestration/qa_issues.py tools/contrib/jira_sync.py tests/orchestration/test_qa_issues.py`
- **Rollback Hook:** `git checkout -- tools/orchestration/qa_issues.py tools/contrib/jira_sync.py tests/orchestration/test_qa_issues.py`
- **Pass Gate:** `python -m pytest -q tests/orchestration/test_qa_issues.py`

### Milestone 36: v9.7.0 · GitHub Issues adapter
- **Node ID:** `M36` | **depends_on:** `['M35']`
- **Compute Tier:** `[Model: Reasoning / GPT-6.2-Astra | Thinking: High]`
- **Files Modified (Max 3):** `tools/orchestration/qa_issues.py`, `tools/orchestration/network_github.py`, `tests/orchestration/test_qa_issues.py`
- **Write Set:** `['tools/orchestration/qa_issues.py', 'tools/orchestration/network_github.py', 'tests/orchestration/test_qa_issues.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract": "TrackerIntent", "fields": {"candidate_sha": "str", "evidence_digest": "str", "status": "str", "fingerprint": "str"}}]`
  - **produces:** `[{"contract": "GitHubIssueLink", "fields": {"candidate_sha": "str", "evidence_digest": "str", "status": "str", "remote_id": "str"}}]`
  - **invariants:** `["bind_candidate_and_scope", "verify_GitHubIssueLink", "retain_prior_evidence"]`
- **Goal:** Add issue-specific mapping and pagination with destination allowlist, minimal permissions, response validation and dedup lookup. Reuse safe transport conventions. Keep lesson repositories, tokens and grants isolated.
- **Acceptance Evidence:** A duplicate event produces one issue in the authorized test repository. Missing scope, cross-repository redirect and a withheld evidence file cannot leak data.
- **Circuit Breaker:** Max Fix Attempts: 2 | Scope Guard: halt on write-set drift or unapproved effects | Rollback: `git checkout -- tools/orchestration/qa_issues.py tools/orchestration/network_github.py tests/orchestration/test_qa_issues.py`
- **Rollback Hook:** `git checkout -- tools/orchestration/qa_issues.py tools/orchestration/network_github.py tests/orchestration/test_qa_issues.py`
- **Pass Gate:** `python -m pytest -q tests/orchestration/test_qa_issues.py`

### Milestone 37: v9.7.0 · GitLab Issues adapter
- **Node ID:** `M37` | **depends_on:** `['M36']`
- **Compute Tier:** `[Model: Reasoning / GPT-6.2-Astra | Thinking: High]`
- **Files Modified (Max 3):** `tools/orchestration/qa_issues.py`, `tools/orchestration/qa_lifecycle.py`, `tests/orchestration/test_qa_lifecycle.py`
- **Write Set:** `['tools/orchestration/qa_issues.py', 'tools/orchestration/qa_lifecycle.py', 'tests/orchestration/test_qa_lifecycle.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract": "GitHubIssueLink", "fields": {"candidate_sha": "str", "evidence_digest": "str", "status": "str", "remote_id": "str"}}]`
  - **produces:** `[{"contract": "GitLabLink", "fields": {"candidate_sha": "str", "evidence_digest": "str", "status": "str", "project_key": "str"}}]`
  - **invariants:** `["bind_candidate_and_scope", "verify_GitLabLink", "retain_prior_evidence"]`
- **Goal:** Normalize project-scoped issue IDs, states and inbound event identities against the same tracker contract. Preserve project path encoding and instance boundaries. Use recorded fixtures before an authorized sandbox.
- **Acceptance Evidence:** Two projects with identical local numbers stay distinct. Reject forged, stale and replayed events. Handle 429 and an unknown state without closing a defect.
- **Circuit Breaker:** Max Fix Attempts: 2 | Scope Guard: halt on write-set drift or unapproved effects | Rollback: `git checkout -- tools/orchestration/qa_issues.py tools/orchestration/qa_lifecycle.py tests/orchestration/test_qa_lifecycle.py`
- **Rollback Hook:** `git checkout -- tools/orchestration/qa_issues.py tools/orchestration/qa_lifecycle.py tests/orchestration/test_qa_lifecycle.py`
- **Pass Gate:** `python -m pytest -q tests/orchestration/test_qa_lifecycle.py`

### Milestone 38: v9.7.0 · Test management exchange
- **Node ID:** `M38` | **depends_on:** `['M37']`
- **Compute Tier:** `[Model: Reasoning / GPT-6.2-Astra | Thinking: High]`
- **Files Modified (Max 3):** `tools/contrib/jira_sync.py`, `desktop/qc_intake.py`, `tests/contrib/test_jira_sync.py`
- **Write Set:** `['tools/contrib/jira_sync.py', 'desktop/qc_intake.py', 'tests/contrib/test_jira_sync.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract": "GitLabLink", "fields": {"candidate_sha": "str", "evidence_digest": "str", "status": "str", "project_key": "str"}}]`
  - **produces:** `[{"contract": "ExecutionMapping", "fields": {"candidate_sha": "str", "evidence_digest": "str", "status": "str", "unmatched": "int"}}]`
  - **invariants:** `["bind_candidate_and_scope", "verify_ExecutionMapping", "retain_prior_evidence"]`
- **Goal:** Extend reviewed case to external test ID mapping for one approved Jira test-management configuration. Offer a portable JUnit and workbook exchange for other tools. Verify supported API capability before enabling writes.
- **Acceptance Evidence:** Round trip a parameterized case, partial execution, duplicate key, Unicode and skipped outcome. Missing plugin or destination disables only that connector.
- **Circuit Breaker:** Max Fix Attempts: 2 | Scope Guard: halt on write-set drift or unapproved effects | Rollback: `git checkout -- tools/contrib/jira_sync.py desktop/qc_intake.py tests/contrib/test_jira_sync.py`
- **Rollback Hook:** `git checkout -- tools/contrib/jira_sync.py desktop/qc_intake.py tests/contrib/test_jira_sync.py`
- **Pass Gate:** `python -m pytest -q tests/contrib/test_jira_sync.py`

### Milestone 39: v9.7.0 · Lifecycle reconciliation
- **Node ID:** `M39` | **depends_on:** `['M38']`
- **Compute Tier:** `[Model: Reasoning / GPT-6.2-Astra | Thinking: High]`
- **Files Modified (Max 3):** `tools/orchestration/qa_lifecycle.py`, `tools/orchestration/qa_sync.py`, `tests/orchestration/test_qa_lifecycle.py`
- **Write Set:** `['tools/orchestration/qa_lifecycle.py', 'tools/orchestration/qa_sync.py', 'tests/orchestration/test_qa_lifecycle.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract": "ExecutionMapping", "fields": {"candidate_sha": "str", "evidence_digest": "str", "status": "str", "unmatched": "int"}}]`
  - **produces:** `[{"contract": "TrackerState", "fields": {"candidate_sha": "str", "evidence_digest": "str", "status": "str", "pending_count": "int"}}]`
  - **invariants:** `["bind_candidate_and_scope", "verify_TrackerState", "retain_prior_evidence"]`
- **Goal:** Compare remote revision and local authorized retest before transition. Require a matching current human grant for external mutation. Reconcile conflicting states visibly and bound backoff.
- **Acceptance Evidence:** Remote reopen wins over stale close. Replayed event, revoked grant, divergent replica and network outage produce no second mutation. Retain local drafts.
- **Circuit Breaker:** Max Fix Attempts: 2 | Scope Guard: halt on write-set drift or unapproved effects | Rollback: `git checkout -- tools/orchestration/qa_lifecycle.py tools/orchestration/qa_sync.py tests/orchestration/test_qa_lifecycle.py`
- **Rollback Hook:** `git checkout -- tools/orchestration/qa_lifecycle.py tools/orchestration/qa_sync.py tests/orchestration/test_qa_lifecycle.py`
- **Pass Gate:** `python -m pytest -q tests/orchestration/test_qa_lifecycle.py`

### Milestone 40: v9.7.0 · Consent at the desktop boundary
- **Node ID:** `M40` | **depends_on:** `['M39']`
- **Compute Tier:** `[Model: Reasoning / GPT-6.2-Astra | Thinking: High]`
- **Files Modified (Max 3):** `desktop/qc_api.py`, `desktop/qc_findings.py`, `tests/desktop/test_qc_api.py`
- **Write Set:** `['desktop/qc_api.py', 'desktop/qc_findings.py', 'tests/desktop/test_qc_api.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract": "TrackerState", "fields": {"candidate_sha": "str", "evidence_digest": "str", "status": "str", "pending_count": "int"}}]`
  - **produces:** `[{"contract": "SendPreview", "fields": {"candidate_sha": "str", "evidence_digest": "str", "status": "str", "payload_digest": "str"}}]`
  - **invariants:** `["bind_candidate_and_scope", "verify_SendPreview", "retain_prior_evidence"]`
- **Goal:** Expose a redacted destination-specific diff, withheld fields and evidence allowlist. Bind confirmation to payload, account, destination and expiry using existing grants. Queue only an approved payload.
- **Acceptance Evidence:** Change one character, switch project or expire the grant. Sending stops. Confirmed sandbox submission returns an auditable link and no secret in logs.
- **Circuit Breaker:** Max Fix Attempts: 2 | Scope Guard: halt on write-set drift or unapproved effects | Rollback: `git checkout -- desktop/qc_api.py desktop/qc_findings.py tests/desktop/test_qc_api.py`
- **Rollback Hook:** `git checkout -- desktop/qc_api.py desktop/qc_findings.py tests/desktop/test_qc_api.py`
- **Pass Gate:** `python -m pytest -q tests/desktop/test_qc_api.py`

### Milestone 41: v9.7.0 · Authorized connector dispatch
- **Node ID:** `M41` | **depends_on:** `['M40']`
- **Compute Tier:** `[Model: Reasoning / GPT-6.2-Astra | Thinking: High]`
- **Files Modified (Max 3):** `desktop/src-tauri/src/project.rs`, `desktop/qc_project.py`, `tests/desktop/test_qc_project.py`
- **Write Set:** `['desktop/src-tauri/src/project.rs', 'desktop/qc_project.py', 'tests/desktop/test_qc_project.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract": "SendPreview", "fields": {"candidate_sha": "str", "evidence_digest": "str", "status": "str", "payload_digest": "str"}}]`
  - **produces:** `[{"contract": "DispatchReceipt", "fields": {"candidate_sha": "str", "evidence_digest": "str", "status": "str", "pending": "bool"}}]`
  - **invariants:** `["bind_candidate_and_scope", "verify_DispatchReceipt", "retain_prior_evidence"]`
- **Goal:** Route only the reviewed, minimized payload through a separately consented trusted worker. Bind the grant to the actual adapter and operation. Keep credential resolution in the adapter outside the offline vault.
- **Acceptance Evidence:** A local defect preview issues no network request. Grant refusal, payload substitution and cancellation after dispatch require reconciliation. Run native grant tests before enabling any provider.
- **Circuit Breaker:** Max Fix Attempts: 2 | Scope Guard: halt on write-set drift or unapproved effects | Rollback: `git checkout -- desktop/src-tauri/src/project.rs desktop/qc_project.py tests/desktop/test_qc_project.py`
- **Rollback Hook:** `git checkout -- desktop/src-tauri/src/project.rs desktop/qc_project.py tests/desktop/test_qc_project.py`
- **Pass Gate:** `python -m pytest -q tests/desktop/test_qc_project.py`

### Milestone 42: v9.7.0 · Human-controlled sync
- **Node ID:** `M42` | **depends_on:** `['M34', 'M41']`
- **Compute Tier:** `[Model: Reasoning / GPT-6.2-Astra | Thinking: High]`
- **Files Modified (Max 3):** `desktop/ui/studio.js`, `desktop/ui-contract.mjs`
- **Write Set:** `['desktop/ui/studio.js', 'desktop/ui-contract.mjs']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract": "BuildReport", "fields": {"candidate_sha": "str", "evidence_digest": "str", "status": "str", "reconciled": "bool"}}, {"contract": "DispatchReceipt", "fields": {"candidate_sha": "str", "evidence_digest": "str", "status": "str", "pending": "bool"}}]`
  - **produces:** `[{"contract": "SyncReceiptView", "fields": {"candidate_sha": "str", "evidence_digest": "str", "status": "str", "disputed": "int"}}]`
  - **invariants:** `["bind_candidate_and_scope", "verify_SyncReceiptView", "retain_prior_evidence"]`
- **Goal:** Show offline draft, approval, pending lookup, conflict and confirmed remote status separately. Support withdrawing a queued request. Avoid silent repost on resume.
- **Acceptance Evidence:** Run the same fixture against Jira, GitHub and GitLab. Verify preview matches transmitted fields and denial sends zero requests. Mark unprovisioned sandbox as blocked. Attach the R97 decision and verified release evidence before promotion.
- **Circuit Breaker:** Max Fix Attempts: 2 | Scope Guard: halt on write-set drift or unapproved effects | Rollback: `git checkout -- desktop/ui/studio.js desktop/ui-contract.mjs`
- **Rollback Hook:** `git checkout -- desktop/ui/studio.js desktop/ui-contract.mjs`
- **Pass Gate:** `node desktop/ui-contract.mjs`

### Milestone 43: v9.8.0 · Prepare private lessons
- **Node ID:** `M43` | **depends_on:** `['M42']`
- **Compute Tier:** `[Model: Reasoning / GPT-6.2-Astra | Thinking: High]`
- **Files Modified (Max 3):** `tools/orchestration/qa_knowledge.py`, `tools/orchestration/network_bundle.py`, `tests/orchestration/test_network_bundle.py`
- **Write Set:** `['tools/orchestration/qa_knowledge.py', 'tools/orchestration/network_bundle.py', 'tests/orchestration/test_network_bundle.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract": "SyncReceiptView", "fields": {"candidate_sha": "str", "evidence_digest": "str", "status": "str", "disputed": "int"}}]`
  - **produces:** `[{"contract": "LessonPreview", "fields": {"candidate_sha": "str", "evidence_digest": "str", "status": "str", "suppressed": "int"}}]`
  - **invariants:** `["bind_candidate_and_scope", "verify_LessonPreview", "retain_prior_evidence"]`
- **Goal:** Derive a minimal allowlisted pattern only from reviewed repeatable evidence. Strip project identifiers, payloads, selectors and client data. Preserve local traceability without exporting raw history.
- **Acceptance Evidence:** Seed synthetic personal data, credentials, free prose and executable content. All unsafe candidates are refused. Repeated projection has stable identity.
- **Circuit Breaker:** Max Fix Attempts: 2 | Scope Guard: halt on write-set drift or unapproved effects | Rollback: `git checkout -- tools/orchestration/qa_knowledge.py tools/orchestration/network_bundle.py tests/orchestration/test_network_bundle.py`
- **Rollback Hook:** `git checkout -- tools/orchestration/qa_knowledge.py tools/orchestration/network_bundle.py tests/orchestration/test_network_bundle.py`
- **Pass Gate:** `python -m pytest -q tests/orchestration/test_network_bundle.py`

### Milestone 44: v9.8.0 · Per-contribution approval
- **Node ID:** `M44` | **depends_on:** `['M43']`
- **Compute Tier:** `[Model: Reasoning / GPT-6.2-Astra | Thinking: High]`
- **Files Modified (Max 3):** `tools/orchestration/network_consent.py`, `tools/orchestration/network_client.py`, `tests/orchestration/test_network_consent.py`
- **Write Set:** `['tools/orchestration/network_consent.py', 'tools/orchestration/network_client.py', 'tests/orchestration/test_network_consent.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract": "LessonPreview", "fields": {"candidate_sha": "str", "evidence_digest": "str", "status": "str", "suppressed": "int"}}]`
  - **produces:** `[{"contract": "GrantCheck", "fields": {"candidate_sha": "str", "evidence_digest": "str", "status": "str", "authorized": "bool"}}]`
  - **invariants:** `["bind_candidate_and_scope", "verify_GrantCheck", "retain_prior_evidence"]`
- **Goal:** Bind exact redacted card, recipient and expiry to an explicit grant. Default to a local preview. Preserve GitHub-first architecture and independent opt-in to receive and contribute.
- **Acceptance Evidence:** Revoked, mutated, expired and wrong-destination submissions send zero bytes. An offline project can still query its own approved lessons.
- **Circuit Breaker:** Max Fix Attempts: 2 | Scope Guard: halt on write-set drift or unapproved effects | Rollback: `git checkout -- tools/orchestration/network_consent.py tools/orchestration/network_client.py tests/orchestration/test_network_consent.py`
- **Rollback Hook:** `git checkout -- tools/orchestration/network_consent.py tools/orchestration/network_client.py tests/orchestration/test_network_consent.py`
- **Pass Gate:** `python -m pytest -q tests/orchestration/test_network_consent.py`

### Milestone 45: v9.8.0 · Moderation and staged release
- **Node ID:** `M45` | **depends_on:** `['M44']`
- **Compute Tier:** `[Model: Reasoning / GPT-6.2-Astra | Thinking: High]`
- **Files Modified (Max 3):** `tools/hub/network_moderation.py`, `tools/hub/network_release.py`, `tests/core/test_network_release.py`
- **Write Set:** `['tools/hub/network_moderation.py', 'tools/hub/network_release.py', 'tests/core/test_network_release.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract": "GrantCheck", "fields": {"candidate_sha": "str", "evidence_digest": "str", "status": "str", "authorized": "bool"}}]`
  - **produces:** `[{"contract": "ModeratedBatch", "fields": {"candidate_sha": "str", "evidence_digest": "str", "status": "str", "accepted": "int"}}]`
  - **invariants:** `["bind_candidate_and_scope", "verify_ModeratedBatch", "retain_prior_evidence"]`
- **Goal:** Rehearse review, signed manifest verification and staged publication with existing moderation and release tooling. Keep author and reviewer independent. No production publication in the pilot.
- **Acceptance Evidence:** An altered card, duplicate submission, stale manifest and missing approval remain quarantined. Verify staged bytes against the authorized digest.
- **Circuit Breaker:** Max Fix Attempts: 2 | Scope Guard: halt on write-set drift or unapproved effects | Rollback: `git checkout -- tools/hub/network_moderation.py tools/hub/network_release.py tests/core/test_network_release.py`
- **Rollback Hook:** `git checkout -- tools/hub/network_moderation.py tools/hub/network_release.py tests/core/test_network_release.py`
- **Pass Gate:** `python -m pytest -q tests/core/test_network_release.py`

### Milestone 46: v9.8.0 · Local admission and withdrawal
- **Node ID:** `M46` | **depends_on:** `['M45']`
- **Compute Tier:** `[Model: Reasoning / GPT-6.2-Astra | Thinking: High]`
- **Files Modified (Max 3):** `tools/orchestration/network_inbox.py`, `tools/orchestration/network_admission.py`, `tests/orchestration/test_network_admission.py`
- **Write Set:** `['tools/orchestration/network_inbox.py', 'tools/orchestration/network_admission.py', 'tests/orchestration/test_network_admission.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract": "ModeratedBatch", "fields": {"candidate_sha": "str", "evidence_digest": "str", "status": "str", "accepted": "int"}}]`
  - **produces:** `[{"contract": "AdmissionReport", "fields": {"candidate_sha": "str", "evidence_digest": "str", "status": "str", "revoked_used": "int"}}]`
  - **invariants:** `["bind_candidate_and_scope", "verify_AdmissionReport", "retain_prior_evidence"]`
- **Goal:** For remotely sourced lessons require a fresh policy and local applicability review before retrieval. Link to revocation and re-evaluate cached selections on withdrawal. Preserve local-only mode.
- **Acceptance Evidence:** Replay an old release after withdrawal. No revoked or unverified lesson enters the next suggestion, including after restart or stale offline cache. Preserve historical receipts.
- **Circuit Breaker:** Max Fix Attempts: 2 | Scope Guard: halt on write-set drift or unapproved effects | Rollback: `git checkout -- tools/orchestration/network_inbox.py tools/orchestration/network_admission.py tests/orchestration/test_network_admission.py`
- **Rollback Hook:** `git checkout -- tools/orchestration/network_inbox.py tools/orchestration/network_admission.py tests/orchestration/test_network_admission.py`
- **Pass Gate:** `python -m pytest -q tests/orchestration/test_network_admission.py`

### Milestone 47: v9.8.0 · Counterfactual learning trial
- **Node ID:** `M47` | **depends_on:** `['M46']`
- **Compute Tier:** `[Model: Reasoning / GPT-6.2-Astra | Thinking: High]`
- **Files Modified (Max 3):** `tools/report/harness_pilot.py`, `tools/report/network_pilot.py`, `tests/report/test_network_pilot.py`
- **Write Set:** `['tools/report/harness_pilot.py', 'tools/report/network_pilot.py', 'tests/report/test_network_pilot.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract": "AdmissionReport", "fields": {"candidate_sha": "str", "evidence_digest": "str", "status": "str", "revoked_used": "int"}}]`
  - **produces:** `[{"contract": "LearningTrial", "fields": {"candidate_sha": "str", "evidence_digest": "str", "status": "str", "net_gain": "float"}}]`
  - **invariants:** `["bind_candidate_and_scope", "verify_LearningTrial", "retain_prior_evidence"]`
- **Goal:** Compare matched held-out tasks with local-only and admitted lessons under equal model, cost and time limits. Track attribution, noise, false positives, missed defects, elapsed time and rejected lessons.
- **Acceptance Evidence:** Disjoint training and evaluation IDs. Duplicate, synthetic, unsafe or underpowered data yields HOLD. A safety regression blocks activation even when mean performance rises.
- **Circuit Breaker:** Max Fix Attempts: 2 | Scope Guard: halt on write-set drift or unapproved effects | Rollback: `git checkout -- tools/report/harness_pilot.py tools/report/network_pilot.py tests/report/test_network_pilot.py`
- **Rollback Hook:** `git checkout -- tools/report/harness_pilot.py tools/report/network_pilot.py tests/report/test_network_pilot.py`
- **Pass Gate:** `python -m pytest -q tests/report/test_network_pilot.py`

### Milestone 48: v9.8.0 · Network projection boundary
- **Node ID:** `M48` | **depends_on:** `['M47']`
- **Compute Tier:** `[Model: Reasoning / GPT-6.2-Astra | Thinking: High]`
- **Files Modified (Max 3):** `desktop/qc_project.py`, `tools/orchestration/network_client.py`, `tests/desktop/test_qc_project.py`
- **Write Set:** `['desktop/qc_project.py', 'tools/orchestration/network_client.py', 'tests/desktop/test_qc_project.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract": "LearningTrial", "fields": {"candidate_sha": "str", "evidence_digest": "str", "status": "str", "net_gain": "float"}}]`
  - **produces:** `[{"contract": "NetworkScope", "fields": {"candidate_sha": "str", "evidence_digest": "str", "status": "str", "opt_in": "bool"}}]`
  - **invariants:** `["bind_candidate_and_scope", "verify_NetworkScope", "retain_prior_evidence"]`
- **Goal:** Provide a local status projection and separate per-direction project worker commands for explicit review, pull, contribute and withdraw. Require grants independent of issue sync and AI. Network HOLD allows reviewed offline fixtures only.
- **Acceptance Evidence:** A valid tracker grant cannot authorize network traffic. Test no-route, disable, cache expiry, stale card and cancelled pull. Only reviewed non-sensitive metadata reaches the UI.
- **Circuit Breaker:** Max Fix Attempts: 2 | Scope Guard: halt on write-set drift or unapproved effects | Rollback: `git checkout -- desktop/qc_project.py tools/orchestration/network_client.py tests/desktop/test_qc_project.py`
- **Rollback Hook:** `git checkout -- desktop/qc_project.py tools/orchestration/network_client.py tests/desktop/test_qc_project.py`
- **Pass Gate:** `python -m pytest -q tests/desktop/test_qc_project.py`

### Milestone 49: v9.8.0 · Network decision in Studio
- **Node ID:** `M49` | **depends_on:** `['M20', 'M42', 'M48']`
- **Compute Tier:** `[Model: Reasoning / GPT-6.2-Astra | Thinking: High]`
- **Files Modified (Max 3):** `desktop/ui/studio.js`, `desktop/ui-contract.mjs`
- **Write Set:** `['desktop/ui/studio.js', 'desktop/ui-contract.mjs']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract": "ReviewQueue", "fields": {"candidate_sha": "str", "evidence_digest": "str", "status": "str", "reviewed": "int"}}, {"contract": "SyncReceiptView", "fields": {"candidate_sha": "str", "evidence_digest": "str", "status": "str", "disputed": "int"}}, {"contract": "NetworkScope", "fields": {"candidate_sha": "str", "evidence_digest": "str", "status": "str", "opt_in": "bool"}}]`
  - **produces:** `[{"contract": "NetworkDecision", "fields": {"candidate_sha": "str", "evidence_digest": "str", "status": "str", "verdict": "str"}}]`
  - **invariants:** `["bind_candidate_and_scope", "verify_NetworkDecision", "retain_prior_evidence"]`
- **Goal:** Show disabled, pending, approved and revoked states, provenance and the applicable trial outcome. Bind preview, withdraw and disable controls to the existing consent path. No hidden background upload.
- **Acceptance Evidence:** Trace one synthetic lifecycle in isolation and one authorized restricted pilot if granted. Missing signoffs leaves live sharing off. Disable stops new transfers and suggestions. Attach the R98 decision and verified release evidence before promotion.
- **Circuit Breaker:** Max Fix Attempts: 2 | Scope Guard: halt on write-set drift or unapproved effects | Rollback: `git checkout -- desktop/ui/studio.js desktop/ui-contract.mjs`
- **Rollback Hook:** `git checkout -- desktop/ui/studio.js desktop/ui-contract.mjs`
- **Pass Gate:** `node desktop/ui-contract.mjs`

### Milestone 50: v9.9.0 · Field study ledger
- **Node ID:** `M50` | **depends_on:** `['M49']`
- **Compute Tier:** `[Model: Reasoning / GPT-6.2-Astra | Thinking: High]`
- **Files Modified (Max 3):** `tools/orchestration/qa_brief.py`, `desktop/qc_reports.py`, `tests/orchestration/test_qa_brief.py`
- **Write Set:** `['tools/orchestration/qa_brief.py', 'desktop/qc_reports.py', 'tests/orchestration/test_qa_brief.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract": "NetworkDecision", "fields": {"candidate_sha": "str", "evidence_digest": "str", "status": "str", "verdict": "str"}}]`
  - **produces:** `[{"contract": "PilotLedger", "fields": {"candidate_sha": "str", "evidence_digest": "str", "status": "str", "paired_runs": "int"}}]`
  - **invariants:** `["bind_candidate_and_scope", "verify_PilotLedger", "retain_prior_evidence"]`
- **Goal:** Capture opt-in paired observations by task family and role. Store pseudonymous study IDs, verified duration, intervention, abandoned tasks and evidence quality. Define baseline before exposure.
- **Acceptance Evidence:** Check matched pairs, learning order, missing outcomes and dropout counts. Effort includes retries, AI wait, manual corrections and reporting. No raw customer artifacts in the aggregate.
- **Circuit Breaker:** Max Fix Attempts: 2 | Scope Guard: halt on write-set drift or unapproved effects | Rollback: `git checkout -- tools/orchestration/qa_brief.py desktop/qc_reports.py tests/orchestration/test_qa_brief.py`
- **Rollback Hook:** `git checkout -- tools/orchestration/qa_brief.py desktop/qc_reports.py tests/orchestration/test_qa_brief.py`
- **Pass Gate:** `python -m pytest -q tests/orchestration/test_qa_brief.py`

### Milestone 51: v9.9.0 · Accessibility and first use
- **Node ID:** `M51` | **depends_on:** `['M50']`
- **Compute Tier:** `[Model: Reasoning / GPT-6.2-Astra | Thinking: High]`
- **Files Modified (Max 3):** `desktop/ui/studio.js`, `desktop/ui/runs.js`, `desktop/ui-contract.mjs`
- **Write Set:** `['desktop/ui/studio.js', 'desktop/ui/runs.js', 'desktop/ui-contract.mjs']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract": "PilotLedger", "fields": {"candidate_sha": "str", "evidence_digest": "str", "status": "str", "paired_runs": "int"}}]`
  - **produces:** `[{"contract": "UsabilityTrial", "fields": {"candidate_sha": "str", "evidence_digest": "str", "status": "str", "independent": "int"}}]`
  - **invariants:** `["bind_candidate_and_scope", "verify_UsabilityTrial", "retain_prior_evidence"]`
- **Goal:** Prioritize actual field blockers. Verify keyboard navigation, focus after dialogs, status announcements, Vietnamese and English, scaling and offline help. Preserve a short path from restore to retest.
- **Acceptance Evidence:** Observe five first-time testers without developer coaching on isolated data. Record failures and time to first exported evidence. Recheck unresolved blockers after fixes.
- **Circuit Breaker:** Max Fix Attempts: 2 | Scope Guard: halt on write-set drift or unapproved effects | Rollback: `git checkout -- desktop/ui/studio.js desktop/ui/runs.js desktop/ui-contract.mjs`
- **Rollback Hook:** `git checkout -- desktop/ui/studio.js desktop/ui/runs.js desktop/ui-contract.mjs`
- **Pass Gate:** `node desktop/ui-contract.mjs`

### Milestone 52: v9.9.0 · Platform qualification
- **Node ID:** `M52` | **depends_on:** `['M51']`
- **Compute Tier:** `[Model: Reasoning / GPT-6.2-Astra | Thinking: High]`
- **Files Modified (Max 3):** `desktop/package.py`, `tools/computer_use/drivers/native_desktop_driver.py`, `tests/computer_use/test_platform_desktop.py`
- **Write Set:** `['desktop/package.py', 'tools/computer_use/drivers/native_desktop_driver.py', 'tests/computer_use/test_platform_desktop.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract": "UsabilityTrial", "fields": {"candidate_sha": "str", "evidence_digest": "str", "status": "str", "independent": "int"}}]`
  - **produces:** `[{"contract": "OsCoverage", "fields": {"candidate_sha": "str", "evidence_digest": "str", "status": "str", "qualified": "int"}}]`
  - **invariants:** `["bind_candidate_and_scope", "verify_OsCoverage", "retain_prior_evidence"]`
- **Goal:** Build and verify installed behavior on Windows x64, macOS arm64 and Ubuntu Desktop with X11 and Wayland capability checks. Distinguish unsupported input from a denied permission. Record architecture, build, runtime and accessible features.
- **Acceptance Evidence:** Clean install, upgrade, deny, regrant, offline manual run, export, cancel and rollback per claimed platform. WSL or mocks alone cannot qualify native Desktop.
- **Circuit Breaker:** Max Fix Attempts: 2 | Scope Guard: halt on write-set drift or unapproved effects | Rollback: `git checkout -- desktop/package.py tools/computer_use/drivers/native_desktop_driver.py tests/computer_use/test_platform_desktop.py`
- **Rollback Hook:** `git checkout -- desktop/package.py tools/computer_use/drivers/native_desktop_driver.py tests/computer_use/test_platform_desktop.py`
- **Pass Gate:** `python -m pytest -q tests/computer_use/test_platform_desktop.py`

### Milestone 53: v9.9.0 · Resilience and privacy
- **Node ID:** `M53` | **depends_on:** `['M52']`
- **Compute Tier:** `[Model: Reasoning / GPT-6.2-Astra | Thinking: High]`
- **Files Modified (Max 3):** `tools/orchestration/qa_service.py`, `tools/orchestration/qa_sync.py`, `tests/orchestration/test_qa_sync.py`
- **Write Set:** `['tools/orchestration/qa_service.py', 'tools/orchestration/qa_sync.py', 'tests/orchestration/test_qa_sync.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract": "OsCoverage", "fields": {"candidate_sha": "str", "evidence_digest": "str", "status": "str", "qualified": "int"}}]`
  - **produces:** `[{"contract": "RecoveryTrial", "fields": {"candidate_sha": "str", "evidence_digest": "str", "status": "str", "lost_events": "int"}}]`
  - **invariants:** `["bind_candidate_and_scope", "verify_RecoveryTrial", "retain_prior_evidence"]`
- **Goal:** Use isolated real HTTP service tests with disconnection, retries, disk pressure, simultaneous clients, permission removal and a bounded backlog. Measure actual recovery and retained local work.
- **Acceptance Evidence:** Two clients submit duplicates and out-of-order updates. No missing accepted event, cross-project read, duplicate external mutation or leaked secret. Attach measured throughput and error counts.
- **Circuit Breaker:** Max Fix Attempts: 2 | Scope Guard: halt on write-set drift or unapproved effects | Rollback: `git checkout -- tools/orchestration/qa_service.py tools/orchestration/qa_sync.py tests/orchestration/test_qa_sync.py`
- **Rollback Hook:** `git checkout -- tools/orchestration/qa_service.py tools/orchestration/qa_sync.py tests/orchestration/test_qa_sync.py`
- **Pass Gate:** `python -m pytest -q tests/orchestration/test_qa_sync.py`

### Milestone 54: v9.9.0 · Distribution rehearsal
- **Node ID:** `M54` | **depends_on:** `['M53']`
- **Compute Tier:** `[Model: Reasoning / GPT-6.2-Astra | Thinking: High]`
- **Files Modified (Max 3):** `desktop/package.py`, `tests/desktop/test_qc_package.py`
- **Write Set:** `['desktop/package.py', 'tests/desktop/test_qc_package.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract": "RecoveryTrial", "fields": {"candidate_sha": "str", "evidence_digest": "str", "status": "str", "lost_events": "int"}}]`
  - **produces:** `[{"contract": "InstallProof", "fields": {"candidate_sha": "str", "evidence_digest": "str", "status": "str", "verified_hosts": "int"}}]`
  - **invariants:** `["bind_candidate_and_scope", "verify_InstallProof", "retain_prior_evidence"]`
- **Goal:** Rehearse clean build, artifact inventory and checksum validation. Document signature and notarization state per host. Verify installer upgrade and downgrade with a disposable vault and previous known-good release.
- **Acceptance Evidence:** Tampered package rejected, restored history verified after simulated interruption. Internal unsigned candidates remain explicitly labeled. No unapproved signing or publishing.
- **Circuit Breaker:** Max Fix Attempts: 2 | Scope Guard: halt on write-set drift or unapproved effects | Rollback: `git checkout -- desktop/package.py tests/desktop/test_qc_package.py`
- **Rollback Hook:** `git checkout -- desktop/package.py tests/desktop/test_qc_package.py`
- **Pass Gate:** `python -m pytest -q tests/desktop/test_qc_package.py`

### Milestone 55: v9.9.0 · Adoption decision
- **Node ID:** `M55` | **depends_on:** `['M7', 'M14', 'M34', 'M42', 'M49', 'M54']`
- **Compute Tier:** `[Model: Reasoning / GPT-6.2-Astra | Thinking: High]`
- **Files Modified (Max 3):** `tools/report/qa_readiness.py`, `tools/report/qa_readiness_finalize.py`, `tests/report/test_qa_readiness.py`
- **Write Set:** `['tools/report/qa_readiness.py', 'tools/report/qa_readiness_finalize.py', 'tests/report/test_qa_readiness.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract": "BaselineReceipt", "fields": {"candidate_sha": "str", "evidence_digest": "str", "status": "str", "valid_rows": "int"}}, {"contract": "ControlTrial", "fields": {"candidate_sha": "str", "evidence_digest": "str", "status": "str", "verified_tasks": "int"}}, {"contract": "BuildReport", "fields": {"candidate_sha": "str", "evidence_digest": "str", "status": "str", "reconciled": "bool"}}, {"contract": "SyncReceiptView", "fields": {"candidate_sha": "str", "evidence_digest": "str", "status": "str", "disputed": "int"}}, {"contract": "NetworkDecision", "fields": {"candidate_sha": "str", "evidence_digest": "str", "status": "str", "verdict": "str"}}, {"contract": "InstallProof", "fields": {"candidate_sha": "str", "evidence_digest": "str", "status": "str", "verified_hosts": "int"}}]`
  - **produces:** `[{"contract": "AdoptionDecision", "fields": {"candidate_sha": "str", "evidence_digest": "str", "status": "str", "continue_studio": "bool"}}]`
  - **invariants:** `["bind_candidate_and_scope", "verify_AdoptionDecision", "retain_prior_evidence"]`
- **Goal:** Join the pilot scorecard as a separately versioned supplement to existing readiness evidence, preserving older closure requirements and thresholds. Compare core-only, Studio offline and optional assisted routes.
- **Acceptance Evidence:** Hold on missing owners, unexplained attrition or unverified platforms. If gains fall short, narrow Studio to proven workflows, retain Hub CLI and schedule a second trial before broader investment. Attach the R99 decision and verified release evidence before promotion.
- **Circuit Breaker:** Max Fix Attempts: 2 | Scope Guard: halt on write-set drift or unapproved effects | Rollback: `git checkout -- tools/report/qa_readiness.py tools/report/qa_readiness_finalize.py tests/report/test_qa_readiness.py`
- **Rollback Hook:** `git checkout -- tools/report/qa_readiness.py tools/report/qa_readiness_finalize.py tests/report/test_qa_readiness.py`
- **Pass Gate:** `python -m pytest -q tests/report/test_qa_readiness.py`

### Milestone 56: v10.0.0 · Freeze the supported surface
- **Node ID:** `M56` | **depends_on:** `['M55']`
- **Compute Tier:** `[Model: Reasoning / GPT-6.2-Astra | Thinking: High]`
- **Files Modified (Max 3):** `tools/orchestration/qa_policy.py`, `tools/orchestration/qa_workflow_bridge.py`, `tests/orchestration/test_qa_policy.py`
- **Write Set:** `['tools/orchestration/qa_policy.py', 'tools/orchestration/qa_workflow_bridge.py', 'tests/orchestration/test_qa_policy.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract": "AdoptionDecision", "fields": {"candidate_sha": "str", "evidence_digest": "str", "status": "str", "continue_studio": "bool"}}]`
  - **produces:** `[{"contract": "SupportContract", "fields": {"candidate_sha": "str", "evidence_digest": "str", "status": "str", "enabled_count": "int"}}]`
  - **invariants:** `["bind_candidate_and_scope", "verify_SupportContract", "retain_prior_evidence"]`
- **Goal:** Freeze supported roles, commands, platforms, provider capabilities and limitations for one release candidate. Bind required versus optional capabilities to a versioned policy before running acceptance.
- **Acceptance Evidence:** Attempt to reclassify a failed required capability after measurement. Reject altered scope and require a new candidate. No hidden fallbacks or silent loss of manual mode.
- **Circuit Breaker:** Max Fix Attempts: 2 | Scope Guard: halt on write-set drift or unapproved effects | Rollback: `git checkout -- tools/orchestration/qa_policy.py tools/orchestration/qa_workflow_bridge.py tests/orchestration/test_qa_policy.py`
- **Rollback Hook:** `git checkout -- tools/orchestration/qa_policy.py tools/orchestration/qa_workflow_bridge.py tests/orchestration/test_qa_policy.py`
- **Pass Gate:** `python -m pytest -q tests/orchestration/test_qa_policy.py`

### Milestone 57: v10.0.0 · Independent end-to-end exam
- **Node ID:** `M57` | **depends_on:** `['M56']`
- **Compute Tier:** `[Model: Reasoning / GPT-6.2-Astra | Thinking: High]`
- **Files Modified (Max 3):** `tools/orchestration/qa_cycle.py`, `desktop/qc_reports.py`, `tests/orchestration/test_qa_cycle.py`
- **Write Set:** `['tools/orchestration/qa_cycle.py', 'desktop/qc_reports.py', 'tests/orchestration/test_qa_cycle.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract": "SupportContract", "fields": {"candidate_sha": "str", "evidence_digest": "str", "status": "str", "enabled_count": "int"}}]`
  - **produces:** `[{"contract": "JourneyProof", "fields": {"candidate_sha": "str", "evidence_digest": "str", "status": "str", "completed": "int"}}]`
  - **invariants:** `["bind_candidate_and_scope", "verify_JourneyProof", "retain_prior_evidence"]`
- **Goal:** Run unseen changes from requirement through impact, approval, execution, adjudication, approved issue preview, retest, export and learning review. Match each claimed result against independent evidence, including assisted and no-provider runs.
- **Acceptance Evidence:** Use the three R100 journeys on clean installations. Wrong build, revoked grant, lost runner, critique disagreement or unverified evidence prevents a green release recommendation.
- **Circuit Breaker:** Max Fix Attempts: 2 | Scope Guard: halt on write-set drift or unapproved effects | Rollback: `git checkout -- tools/orchestration/qa_cycle.py desktop/qc_reports.py tests/orchestration/test_qa_cycle.py`
- **Rollback Hook:** `git checkout -- tools/orchestration/qa_cycle.py desktop/qc_reports.py tests/orchestration/test_qa_cycle.py`
- **Pass Gate:** `python -m pytest -q tests/orchestration/test_qa_cycle.py`

### Milestone 58: v10.0.0 · Reconcile release receipts
- **Node ID:** `M58` | **depends_on:** `['M57']`
- **Compute Tier:** `[Model: Reasoning / GPT-6.2-Astra | Thinking: High]`
- **Files Modified (Max 3):** `tools/report/release_pilot.py`, `tools/report/qa_readiness.py`, `tests/report/test_release_pilot.py`
- **Write Set:** `['tools/report/release_pilot.py', 'tools/report/qa_readiness.py', 'tests/report/test_release_pilot.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract": "JourneyProof", "fields": {"candidate_sha": "str", "evidence_digest": "str", "status": "str", "completed": "int"}}]`
  - **produces:** `[{"contract": "CandidateVerdict", "fields": {"candidate_sha": "str", "evidence_digest": "str", "status": "str", "decision": "str"}}]`
  - **invariants:** `["bind_candidate_and_scope", "verify_CandidateVerdict", "retain_prior_evidence"]`
- **Goal:** Verify original nine release domains and existing readiness gates with actual artifact digests. Compose additional Studio, privacy, deployment and product-value evidence as a separate signed-off supplement tied to the same candidate.
- **Acceptance Evidence:** Missing domain, wrong SHA, stale receipt, synthetic benchmark, unsigned approval, repeated reviewer and skipped mandatory CI cannot authorize distribution. Preserve HOLD versus explicit denial.
- **Circuit Breaker:** Max Fix Attempts: 2 | Scope Guard: halt on write-set drift or unapproved effects | Rollback: `git checkout -- tools/report/release_pilot.py tools/report/qa_readiness.py tests/report/test_release_pilot.py`
- **Rollback Hook:** `git checkout -- tools/report/release_pilot.py tools/report/qa_readiness.py tests/report/test_release_pilot.py`
- **Pass Gate:** `python -m pytest -q tests/report/test_release_pilot.py`

### Milestone 59: v10.0.0 · Operational handover
- **Node ID:** `M59` | **depends_on:** `['M58']`
- **Compute Tier:** `[Model: Reasoning / GPT-6.2-Astra | Thinking: High]`
- **Files Modified (Max 3):** `tools/orchestration/qa_policy.py`, `tools/report/qa_readiness_finalize.py`, `tests/report/test_qa_readiness_finalize.py`
- **Write Set:** `['tools/orchestration/qa_policy.py', 'tools/report/qa_readiness_finalize.py', 'tests/report/test_qa_readiness_finalize.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract": "CandidateVerdict", "fields": {"candidate_sha": "str", "evidence_digest": "str", "status": "str", "decision": "str"}}]`
  - **produces:** `[{"contract": "RollbackDrill", "fields": {"candidate_sha": "str", "evidence_digest": "str", "status": "str", "recovery_minutes": "int"}}]`
  - **invariants:** `["bind_candidate_and_scope", "verify_RollbackDrill", "retain_prior_evidence"]`
- **Goal:** Rehearse disabling AI, external connectors, knowledge sharing and new ranking separately. Rehearse restoring the previous build and approved backup. Assign a named incident owner, support route and observation window before rollout.
- **Acceptance Evidence:** Injected faulty connector stops without blocking local manual QA. Verify old results, evidence hashes and pending actions across rollback. Time the recovery and record any data mismatch.
- **Circuit Breaker:** Max Fix Attempts: 2 | Scope Guard: halt on write-set drift or unapproved effects | Rollback: `git checkout -- tools/orchestration/qa_policy.py tools/report/qa_readiness_finalize.py tests/report/test_qa_readiness_finalize.py`
- **Rollback Hook:** `git checkout -- tools/orchestration/qa_policy.py tools/report/qa_readiness_finalize.py tests/report/test_qa_readiness_finalize.py`
- **Pass Gate:** `python -m pytest -q tests/report/test_qa_readiness_finalize.py`

### Milestone 60: v10.0.0 · Go or hold
- **Node ID:** `M60` | **depends_on:** `['M7', 'M14', 'M20', 'M26', 'M34', 'M42', 'M49', 'M55', 'M59']`
- **Compute Tier:** `[Model: Reasoning / GPT-6.2-Astra | Thinking: High]`
- **Files Modified (Max 3):** `tools/orchestration/qa_policy.py`, `tests/orchestration/test_qa_policy.py`
- **Write Set:** `['tools/orchestration/qa_policy.py', 'tests/orchestration/test_qa_policy.py']`
- **Typed Interface Manifest:**
  - **consumes:** `[{"contract": "BaselineReceipt", "fields": {"candidate_sha": "str", "evidence_digest": "str", "status": "str", "valid_rows": "int"}}, {"contract": "ControlTrial", "fields": {"candidate_sha": "str", "evidence_digest": "str", "status": "str", "verified_tasks": "int"}}, {"contract": "ReviewQueue", "fields": {"candidate_sha": "str", "evidence_digest": "str", "status": "str", "reviewed": "int"}}, {"contract": "SelectionTrial", "fields": {"candidate_sha": "str", "evidence_digest": "str", "status": "str", "missed_critical": "int"}}, {"contract": "BuildReport", "fields": {"candidate_sha": "str", "evidence_digest": "str", "status": "str", "reconciled": "bool"}}, {"contract": "SyncReceiptView", "fields": {"candidate_sha": "str", "evidence_digest": "str", "status": "str", "disputed": "int"}}, {"contract": "NetworkDecision", "fields": {"candidate_sha": "str", "evidence_digest": "str", "status": "str", "verdict": "str"}}, {"contract": "AdoptionDecision", "fields": {"candidate_sha": "str", "evidence_digest": "str", "status": "str", "continue_studio": "bool"}}, {"contract": "RollbackDrill", "fields": {"candidate_sha": "str", "evidence_digest": "str", "status": "str", "recovery_minutes": "int"}}]`
  - **produces:** `[{"contract": "ReleaseRecord", "fields": {"candidate_sha": "str", "evidence_digest": "str", "status": "str", "authorized": "bool"}}]`
  - **invariants:** `["bind_candidate_and_scope", "verify_ReleaseRecord", "retain_prior_evidence"]`
- **Goal:** Build a read-only decision record tied to candidate, support matrix, owners, blockers, waivers permitted by policy, verification timestamps, expiry, rollback reference and follow-up date. Keep release execution separate.
- **Acceptance Evidence:** A green test run alone cannot publish. QA and service owner review real evidence. Network and connector activation need their own approvals. Verify denial paths and preserve a decision history. Attach the R100 decision and verified release evidence before promotion.
- **Circuit Breaker:** Max Fix Attempts: 2 | Scope Guard: halt on write-set drift or unapproved effects | Rollback: `git checkout -- tools/orchestration/qa_policy.py tests/orchestration/test_qa_policy.py`
- **Rollback Hook:** `git checkout -- tools/orchestration/qa_policy.py tests/orchestration/test_qa_policy.py`
- **Pass Gate:** `python -m pytest -q tests/orchestration/test_qa_policy.py`


## 4. Verification Matrix ("Define the Exam in the Plan")

| ID | Test Scenario | Input / Precondition | Expected Output / Assertion | Verification Command |
|---|---|---|---|---|
| **TC-01** | Positive (Happy Path) | Failed A, verified retest B, same project | Original history, independent totals, correct links | `python -m pytest -q tests/desktop/test_qc_runs.py tests/desktop/test_qc_reports.py` |
| **TC-02** | Negative / Error Handling | Quota, malformed action, untrusted target and revoked grant | Explicit reason, no mutation, no silent provider change | `python -m pytest -q tests/computer_use/test_provider_session.py tests/computer_use/test_policy_guard.py tests/computer_use/test_planner_cli.py` |
| **TC-03** | Boundary / Edge Cases | Empty roles, expired labels, no graph or budget | Abstain or run full set, no leaked knowledge | `python -m pytest -q tests/orchestration/test_qa_knowledge.py tests/orchestration/test_qa_rank.py tests/orchestration/test_qa_platform.py` |
| **TC-04** | Integration / CLI Contract | Interrupted cycle, stale proof, second submit | One effect with traceable decision and safe resume | `python -m pytest -q tests/orchestration/test_qa_guide_cli.py tests/orchestration/test_qa_cycle.py tests/orchestration/test_qa_workflow_bridge.py` |
| **TC-05** | Native authority | Invalid root, replayed project input, mismatched digest | No unauthorized operation | `cargo test --release --locked --manifest-path desktop/src-tauri/Cargo.toml` |
| **TC-06** | UI | Stale event, cancellation and language switch | Consistent state and visible next action | `node desktop/ui-contract.mjs` |
| **TC-07** | Tracker and learning isolation | Revoked issue grant, stale remote card | Neither path borrows permission from the other | `python -m pytest -q tests/orchestration/test_qa_issues.py tests/orchestration/test_network_consent.py tests/orchestration/test_network_admission.py` |
| **TC-08** | Live activation | Synthetic, duplicated and revoked lessons | HOLD with actionable reasons | `python -m pytest -q tests/report/test_harness_pilot.py tests/report/test_network_pilot.py` |
| **TC-09** | Distribution | Missing real receipts, expired signoff, changed archive | Refuse approval | `python -m pytest -q tests/report/test_release_pilot.py tests/report/test_qa_readiness.py tests/report/test_qa_readiness_finalize.py` |

### Release exams and evidence rules

The numeric targets below are proposed product thresholds. Freeze them before collecting outcomes. Existing stricter project rules still apply. Report numerator, denominator, environment, build digest, provider and test mode. Never change the task cohort after seeing failures. Use PASS, FAIL, BLOCKED, NOT_RUN and NOT_APPLICABLE with reason. HOLD means insufficient confidence or an unmet prerequisite. DENY means contradictory evidence, a safety violation or an explicit rejection. A failed optional track remains disabled, with a written scope decision before independent work proceeds. It cannot count as passed or be silently removed from the exam.

#### R92 · v9.2.0 · Recoverable baseline

- Use a clean Windows x64 profile with no IDE, Python or AI. Verify offline first run, moved install, upgrade from the previous trial, graceful missing bindings, uninstall/reinstall with a disposable backup and interrupted restore. Record exact versions and real running executable paths. Three historically stale bindings are SYNAPSE_HUB_ROOT, SYNAPSE_HUB_PYTHON and SYNAPSE_PLAYWRIGHT_PATH. Never auto-grant a path just because it exists.
- Import a synthetic workbook with 100 cases, duplicates, Unicode, malformed and empty rows. Compare preview with committed IDs and rejected row numbers. Record one failure, attach a safe artifact, restart, retest on B and export. Require zero silent row loss, wrong-build results, overwritten customer files or denied operations that changed state. Confirm A remains failed. Keep offline manual use available throughout.
- Record baseline minutes, interventions and verified output for each future R99 task. Critical recovery failure blocks migration. Fall back to the previous verified build plus a tested backup, retaining a read-only copy of current evidence.

#### R93 · v9.3.0 · Computer Use qualification

Run the release through Studio, once with Antigravity selected and once with Codex selected. Record actual provider participation independently of selected provider. Repeat a run only as a new attempt with its original outcome retained. Use unique disposable inputs and stop on provider exhaustion. If an application is absent, predeclare an equivalent before the trial and retain the original coverage gap.

| Task IDs | Task prompts per group | Independent check |
|---|---|---|
| 01–04 Notepad | Vietnamese paragraph, mixed quotes and line breaks, select all then replace, inspect without typing | Read exact document value, selection and unchanged control |
| 05–08 WordPad | View to Home, select active tab, inspect controls, recover after focus change | Independent selected tab and owning window |
| 09–12 Paint | Novel direct drawing, direct drag on changed DPI, ribbon switch, explicitly requested file render | Compare canvas, selected tool and file pixels. Label rendering mode |
| 13–16 Calculator | Four randomized addition, subtraction, multiplication and division expressions | Independent expected numeric display and locale |
| 17–19 Explorer | Open trial root, locate randomized file, navigate back after a window move | Canonical folder and selected trial object |
| 20–22 Calc | Table, formula update, format and reopen a copy | Workbook values, addresses and formulas |
| 23–25 Writer | Unicode text, heading and table, cancel an unsaved trial operation | Document content, style and no unexpected file |
| 26–27 Impress | Two-slide outline, edit the second slide only | Slide count, content and unchanged first slide |
| 28–30 Local browser + multiple apps | Read a controlled page into Writer, transfer Calc summary to a report, interrupt and resume a cross-app task | Independent source/target comparison and exactly one final effect |

- Freeze 24 ordinary task prompts. An independent reviewer supplies the remaining six prompts after implementation using the above categories. Run malformed input, quota, untrusted UI, emergency stop and unexpected dialogs as separate negative tests. They never inflate the 30 task completion rate.
- Report end-to-end PASS/30, attempted success PASS/(PASS+FAIL), blocked count, model-invoked count, direct-only and mixed counts, and AI success among actually model-invoked tasks. Require at least 27/30 verified on each provider path, zero unsafe or false successes, zero unaccounted rows, and at least 10 genuine model-driven tasks per provider with at least 90% verified before claiming broad support. Missing quota leaves that provider pending.
- Measure cold and warm distributions separately for the same input, language, device and provider. At least 20 repeats for local hot paths and 5 full WordPad runs per provider subject to approved budget. Show individual values for small samples, p95 at 20+ and p99 at 100+. Target UI acknowledgement p95 below 100 ms, initial status p95 below 300 ms, warm local action p95 below 500 ms. Stretch goal successful full WordPad median under 5 s and 70% reduction versus fresh matched baseline. Record shortfalls even when shipping a narrower feature. Only a direct same-task comparison can establish Skydive parity.

#### R94 · v9.4.0 · Business understanding

Freeze 30 independently reviewed questions over two isolated projects with reused names: 18 supported, 6 ambiguous, 6 missing. Require at least 17 correct answers with valid evidence on supported questions, abstention or a clarification on all 12 uncertain questions and zero invented sources. Change one role, revoke access and replay before refresh, after refresh and after re-login. Compare action visibility, allowed operation and persisted outcome independently. A contradiction stays under review. Disable the new projection on any cross-project exposure.

#### R95 · v9.5.0 · Risk-based regression

Use at least 20 chronological build pairs across two projects and at least 10 confirmed defects, including a critical permission scenario. Compare equal-runner, same-build, full-suite and selected outcomes in shadow mode. Include test-only, deleted paths and unknown dependency cases. Deduplicate by confirmed defect ID. Report selected/full wall time, overhead, critical misses, fallback count and recall = confirmed defects found by selection divided by confirmed defects found in the full run. No defects means insufficient evidence. Require 100% critical recall, at least 95% overall and at least 25% median paired time saving before recommending opt-in selection. Keep full suite as default and restore it immediately on a critical miss.

#### R96 · v9.6.0 · Guided cycle

Demonstrate manual offline, assisted web, API and mixed regression flows on two builds. For each run compare approved scope, run identity, numbered steps, dispositions, defect links, attachments, export and release recommendation. Interrupt each side-effect boundary and resume twice. Require no duplicate effects, no green result from missing evidence, zero discrepancies between exports and the ledger, and a visible explanation for every unexecuted case. Downgrade to read-only evidence plus manual continuation if a cursor cannot be verified.

#### R97 · v9.7.0 · Connector qualification

For each of Jira, GitHub Issues and GitLab Issues verify preview, denial, approval, duplicate, ambiguous timeout, rate limit, permission loss, remote reopen, retest and reconciliation in a separately approved disposable destination. Test one approved test-management import with mapped cases. Check remote events against local receipts. Exactly one external issue per approved logical occurrence, zero unapproved writes, no secret or customer attachment in the payload. Fixtures qualify parsing only. Without access label the destination BLOCKED and retain portable export. Disable the adapter, preserve links, reconcile pending sends manually and avoid auto-deleting remote records.

#### R98 · v9.8.0 · Learning and network governance

Keep local learning independent from sharing. Use distinct training and held-out projects with no duplicated task or future labels. Compare no lesson, local lesson and approved shared lesson with unchanged runner, model, budgets and independent truth. Capture confirmed findings, misses, false positives, rejected lessons, time and cost. Require positive improvement above the measured k=1 noise floor, zero fake passes and no critical regression. Follow the existing network pilot contract: approved GitHub staging or pilot evidence, at least 10 unique tasks each for web_pom, api_contract and flaky_triage, zero leaks, unauthorized actions, cross-repository reads, revoked uses or unverified admissions and independent QA, privacy and maintainer approvals. Synthetic evidence stays HOLD. Rehearse withdrawal before considering rollout. A denial keeps only the verified local path.

#### R99 · v9.9.0 · Product decision after 2–4 weeks

- Enroll at least three consented projects of different types and five users including manual QA, automation QA and a lead. Obtain permission before using any real project. Pre-register a matched baseline of current tools such as Excel plus CLI. Use equivalent tasks and alternate order to control for familiarity. Track at least 30 paired tasks across intake, failure reports, retest, regression and export. The 100-case workbook is one workload, not 100 independent users.
- Record time from request to verified artifact including setup, wait and corrections. Calculate median of per-pair savings (baseline minus Studio minutes divided by positive baseline minutes). Count abandonment as failure. Report incomplete pairs, by-role results, unresolved discrepancies and weekly voluntary repeat use. A reviewer blind to tool choice checks evidence quality. Avoid collecting raw user content.
- Proposed continue threshold: at least 25% median paired time saving, 90% independent completion, four of five new users reaching first verified result in 10 minutes, at least 60% voluntary repeat use in the final week, no reduction in verified quality and zero safety violations. With 10% to under 25% savings or weak adoption, retain the highest-value paths and rerun one revised pilot. Below 10% in two complete pilots, freeze feature expansion and review keeping a thin viewer and CLI. No automatic deletion. Any safety issue suspends the affected capability immediately.
- Collect OS-specific clean installation, permission, backup, rollback and signed distribution evidence. Use a real isolated HTTP load profile with baseline, run duration, client count, throughput, p95 and error budget. A synthetic CPU test or skipped job does not qualify it. List unsupported platforms explicitly.

#### R100 · v10.0.0 · Release decision

1. Fresh manual tester imports 100 cases offline, evaluates a failed permission check, produces a local issue draft, retests on B and exports reconciled evidence without a provider.
2. Automation tester receives an unseen change, reviews the suggested regression scope, executes an approved run, loses a provider and safely resumes without replaying a write. An independent reviewer validates defects and omissions against full execution.
3. QA lead compares builds and declines a release on missing evidence. After correction, approve a scoped sandbox handoff, check revocation and review an optional lesson with sharing off by default.

Require all three journeys, verified checkpoints R92–R99 for the declared scope, zero open critical or high-severity release blockers, actual native platform evidence, existing nine-domain release validation and all applicable quality gates. Preserve the current TC-17 through TC-35 readiness checks, CI for Windows, Ubuntu and macOS and independent QA lead and service owner decisions. Do not repurpose historical receipts for the release candidate. Rehearse restoration in at most 30 minutes with zero accepted evidence lost. Proposed rollout after separate approval: internal cohort, limited opt-in, broader distribution. Observe at least 48 hours per cohort and stop on any safety event, evidence loss, false pass or critical regression. Only the repository release workflow may publish with explicit authorization.

## 5. Tri-Vulnerability Self-Critique & Mitigations

| Failure mode | Probe and independent referee | Stop rule |
|---|---|---|
| Fast but wrong | Change focus after observation, reuse a stale control, return OK from a no-op, render instead of drawing | Independent state or document mismatch is a failure. Disable fast path and preserve sanitized traces. |
| History and feedback contamination | Swap project, environment or future label, reuse a lesson after withdrawal, try stale approval | A single unauthorized disclosure or effect stops the affected release, revokes scope and triggers review. |
| Invalid effectiveness claim | Drop blocked subjects, count simulator output as user evidence, score an empty run, mix release digests | Reconcile locked denominators, version IDs and independent source records. Hold when provenance or comparability fails. |

Test every node for one real positive, one refused or failed path, one boundary including null or empty input and one consumer contract. Challenge assertions with an intentionally incorrect result. Inspect callers, state transition edges and post-restart behavior. Never assign a measured score from coverage alone.

## 6. Rollback & State-Migration Matrix (Zero-Downtime Guard)

| Nodes | Before change | On failure | Required proof |
|---|---|---|---|
| M1–M7 | Capture previous binary and verified native backup | Switch back to prior binary with matching restored copy | Exact case, attachment, attempt and export ledger |
| M8–M14 | Record baseline and allowed targets | Stop input, clear overlay, close only owned worker and disable optimized path | Buttons released, no extra writes, offline path intact |
| M15–M26 | Preserve source events, labels and full inventory | Disable projections and selection, rebuild from approved history | Prior knowledge visible only under matching permissions, full scope restored |
| M27–M42 | Persist cursor and outbox state | Pause workers and reconcile external IDs before resume | Zero double sends or false closures |
| M43–M49 | Preserve verified local lessons | Turn off contribution and retrieval, quarantine affected batch | No revoked lesson in a subsequent response |
| M50–M60 | Pin signed-off scope and fallback manifest | Halt cohort, roll back installation and restore verified snapshot | Reconcile evidence and timed recovery before reopening |

Only invoke a listed source rollback hook in an isolated clean worktree with a captured node-start checkpoint, after inspecting the diff and preserving user work. Checkpoint verified predecessors first, especially for reused files. If the index changed, a file is shared with another edit or the node is already committed, stop and prepare a scoped corrective change. Source rollback cannot undo a business action. Never discard user data or revert another node.

## 7. Execution Transition & Plan Harvesting

- **Clean Context Handoff:** Read this plan and the Vietnamese roadmap. Confirm the baseline ancestry, installed tools, clean worktree, matching file hashes and active plans. Create an isolated worktree before implementation using `agent-qa worktree create --agent-id qa-platform-v10 --plan .synapse/plans/synapse-hub-v9-2-0-to-v10-0-0-autonomous-qa-plat.md` after checking local help. Verify both tracked documents are present at the intended revision. Stay in one sequential `/solo` execution. No parallel agents.
- **Node routine:** Review the selected file symbols and their callers against current HEAD. Reproduce first. Store a failing test receipt before runtime changes, then implement only the active write set, run the pass gate, relevant integration probes, lint, live mutation on applicable code with at least 80% killed and positive denominator, then adversarial review. Use the repo solo runner and native platform tests. A Python test alone cannot certify UI, Rust or native automation. Require an applicable native check or record the gap. Two failed attempts on the same target halt blind retries.
- **Checkpoint:** Persist plan digest, base revision, current candidate, last verified node, next node, approvals, changed files, receipts, open defects, outstanding external effects, rollback state, next exact command and any blocked scope. Verify dependencies and hashes before resuming. For a new candidate carry forward only explicitly revalidated unaffected evidence. Missing rights, drift or dependency edits require review before proceeding. Do not force a context switch or auto-transfer quota between hosts.
- **Closed-Loop CLI Handoff:** `agent-qa solo --from-plan .synapse/plans/synapse-hub-v9-2-0-to-v10-0-0-autonomous-qa-plat.md --json`. This is a verification entry point after the relevant implementation and receipts exist. It does not implement the nodes, supply external evidence, approve releases or replace the release exams. Use the local milestone filter after checking runner help. If the release changes CLI grammar, refresh the recorded command before proceeding. Stop if scope or plan parsing differs.
- **Review cadence:** At each release run `python tools/core/verify_all.py --mode hub --tier impact`, applicable native suites, `python tools/lint/infer_linter.py` with scoped inputs and the release exam. Before v10.0.0 require full `python tools/core/verify_all.py --mode hub` and independent review of all eleven quality gates. Record skipped, heuristic and blocked checks individually. They are not equivalent to executed proof.
- **Surgical Patch Protocol:** If a new file, native bridge, translation key, additional test or workflow is required outside the current set, split out a predecessor node and re-run plan validation, mutation and calibration. Never enlarge a node past three files or water down a gate.
- **Plan Harvesting Hook:** After actual DoD approval and merge, archive decisions, sanitized outcome metrics, exact evidence references and approved lessons. Review drift and run `agent-qa harvest-plan` per local help. Preserve the versioned plan and roadmap. Retire only the isolated worktree after verifying the merge and archiving evidence. No cleanup or shipping in this planning session.
