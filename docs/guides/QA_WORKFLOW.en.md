<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
-->

# Plan, run and review a local QA suite

Use a trusted project root with Python 3.10+ and the test engines already installed. For a development checkout, replace `synapse-hub` with `node /path/to/Synapse-Hub/bin/agent-qa.js` while staying in the project directory. See [ADR-0083](../adr/ADR-0083-project-qa-workflow.md) and [ADR-0084](../adr/ADR-0084-case-evidence-and-release-decisions.md) for identity, privacy and persistence rules.

## From a change to a verified result

```sh
synapse-hub qa plan tests --changed src/cart.py --env linux-py312
synapse-hub qa run tests --changed src/cart.py --env linux-py312 --timeout 120 --json
synapse-hub qa review
synapse-hub qa history --env linux-py312 --limit 30 --json
```

1. Preview the order without executing tests or writing history. Pass one or more relative test files or directories. The default is `tests`. Repeat `--changed` for each changed source. Each file entry now includes per-case baseline risk (`cases`), rolled up by maximum priority. All selected files still run.
2. Run from the same directory. Each invocation builds a fresh plan and writes an immutable schema 2 report atomically before indexing it into `.synapse/runtime/qa/history.sqlite3`. The runner starts pytest for `test_*.py` and `*_test.py`, or the project's `node_modules/@playwright/test/cli.js` for `.spec.ts`, `.spec.js`, `.spec.mjs` and `.spec.mts`. Files run sequentially with a 1–3600 second timeout per file. Project tests execute with your normal account permissions.
3. Use `qa review` for the most recent run or `qa review RUN_ID --json` for a specific schema 1 or schema 2 report. Schema 2 adds `project`, `env`, `revision`, `producer`, `trust`, `payload_digest`, per-case `attempts` and separate `runner_duration_ms`. Compare a regression with its last pass. A blocked comparison is inconclusive.
4. Use `qa history` to inspect run history and cohort stability statistics. Reads never create `.synapse/` files or run tests. Pass `--case CASE_ID`, `--env ENV`, `--limit N` or optional test paths to scope the output.

## Classify a failure

Replace `RUN_ID`, the test path and optional `CASE_ID` with values from the report. Choose one label per failed or blocked file or non-passing native case.

```sh
synapse-hub qa feedback RUN_ID --test tests/test_cart.py --label defect
synapse-hub qa feedback RUN_ID --test tests/test_cart.py --case CASE_ID --label defect --json
synapse-hub qa plan tests --env linux-py312 --json
synapse-hub qa run tests/test_cart.py --env linux-py312
```

| Label | Recommended follow-up | Priority bonus |
| --- | --- | ---: |
| `defect` | Fix the behavior and retest | 100 |
| `flaky` | Isolate the instability and repeat | 20 |
| `environment` | Restore the missing prerequisite | 10 |

Denied case example: passing a fabricated `--case fake_case_123`, a passing case ID, a conflicting label, a path outside the project (`../escape.py`), or `--limit 0` returns exit code `2` with an explicit error message and leaves reports unchanged.

The latest result for each path or case within 30 runs contributes 40 for a failure or 15 for a blocked file. Changed or impacted files add 50. Ties are sorted deterministically by path (and `case_id` within a file). Repeating the same label is idempotent. A new passing run clears the prior priority bonus while preserving earlier evidence.

## Interpret stability and case identity

- **Logical case identity (`v1`).** Each case is keyed by project, engine, canonical relative path, suite or class name, title, opaque parameter token and repeat index. Bracketed parameters are split and hashed with a project-scoped HMAC-SHA256 secret (`.synapse/runtime/qa/.identity.key`) before label truncation so raw test inputs and failure messages never persist in JSON or SQLite. Identical labels across suites and distinct parameters stay separate.
- **Cohorts and thresholds.** Stability evaluates comparable first attempts (`attempt == 1`) grouped strictly by `(case_id, env, revision, trust)`. At least **10** comparable first runs are required: fewer than 10 (for example, 9) yields `insufficient`; 10 consecutive failures yields `persistent_failure`; 2+ failures with 2+ outcome flips across 10+ runs yields `suspected_flaky`; a single pass-to-fail step yields `deterministic_regression`. Every record includes support `n`, flips, Wilson 95% interval (`wilson_low`, `wilson_high`), `p50_ms`, `p95_ms`, `timing_samples` and explicit `retry_conflicts`.
- **Retries and quarantine.** A failed attempt always dominates the run verdict even if a later retry passes or the process exits `0`. Retries never inflate `support`. Stability never auto-quarantines or suppresses tests (`quarantined` is always `false`).
- **Missing or invalid timing.** Missing JUnit `time` stays `null`; `NaN`, `Inf`, negative values, oversized XML (> 8 MiB) or indistinguishable non-retry duplicates are blocked instead of passing. Per-case JUnit milliseconds remain separate from `runner_duration_ms`.

## Unified workflow integration (`/manual` and `/solo`)

All Hub workflows share `.synapse/runtime/qa/` and its single SQLite index through `tools/orchestration/qa_workflow_bridge.py` with explicit rights (`read`, `link`, `ingest`, `annotate`, `execute`):

- **`/manual` traceability:** Approved mappings link requirements and manual test IDs bidirectionally to opaque automation `CaseKey` values in `trace_links.json` and the shared SQLite index. Unmapped, ambiguous and cross-project links are reported explicitly. Automation passing never changes manual test execution or sign-off status.
- **`/solo` observation ingestion:** Green certification ingests any structured JUnit artifact produced by the original run once without launching a second runner. Expected Red failures, mutation runs, deliberate controls and diagnostic probes are marked excluded so they never pollute product failure or flakiness statistics. Missing or corrupt JUnit artifacts record an explicit `evidence_gap`.

## Adaptive Learning and `/super-plan` risk guidance (`qa learn`)

```sh
synapse-hub qa learn --env linux-py312 --mode shadow --json
synapse-hub qa learn --env linux-py312 --promote --json
synapse-hub qa learn --rollback --json
```

1. **Chronological training sets (`qa_dataset.py`).** Causal pre-execution features (`impacted`, `prior_fail_rate`, `prior_flake_rate`, `recency_decay`, `prior_duration_log`, `prior_defect_rate`, `prior_support_log`) are snapshotted strictly from earlier runs, grouped by `(run_id, revision)` builds, and labeled only with feedback adjudicated before the cutoff. Unlabeled failures stay `label=None` (never negative `0`), and retries, excluded `/solo` phases and untrusted runs are omitted.
2. **Shadow-before-promotion gates (`qa_rank.py`).** Models are pure data-only JSON artifacts under `.synapse/runtime/qa/models/` with SHA-256 `artifact_digest` verification (never pickle or executable weights). Promotion to `active` requires at least **500** labeled attempts, **50** confirmed-defect positives, **3** forward-only validation windows each with **10+** positives, mean **+5pp** higher confirmed-defect recall in the first 20% of execution time, mean Brier score `<=` the calibrated rules baseline, zero empty denominators, and fewer than **2** degraded windows.
3. **Denied cases.** Passing `--promote` when ineligible keeps the model in `shadow` mode and reports explicit `ineligible_reasons`. Invalid arguments such as `--min-samples 0`, `--min-positives 0`, or an unknown `--mode` return exit code `2`.
4. **Advisory ranking & rollback.** `qa plan` keeps the exact v7.1.0 rules order in `rules` and `shadow` modes while exposing `risk_order`, `contributions`, `prior_rules_rank` and `shadow_rank`. In `active` mode, all selected files still run. Corrupt artifacts or drift (`>= 2` degraded windows) fall back automatically to the rules baseline; recover manually with `qa learn --rollback --json` or by deleting `.synapse/runtime/qa/models/`.
5. **`/super-plan` integration.** `super_plan_routing.consult_qa_planning_risk` reads scoped case history and active model risk read-only (`runner_invocations: 0`, zero `.synapse/` writes), surfacing `qa_planning_risk` in `route` output while never lowering the architecture risk floor or dropping mandatory tests.

## Intelligent Failure Analysis, `/debug` and `/review` (v7.3.0)

```sh
synapse-hub qa review RUN_ID --json
synapse-hub qa feedback RUN_ID --cluster CLUSTER_ID --label product --reviewer qa-lead --json
synapse-hub qa feedback RUN_ID --cluster CLUSTER_ID --label automation --reviewer qa-lead --supersedes TRIAGE_ID --json
```

1. **Redacted diagnostic signals (`qa_evidence.py`, `qa_execution.py`).** Before discarding ephemeral JUnit XML, failed attempts extract only allowlisted fields (`family`, `frame_hash`, `frame_token`, HMAC `locator_fingerprint`, normalized `request_signature`, `assertion_signature`, `env_health`, `step_token`, `component`). Raw names, messages, HTML snippets, URLs, credentials and headers never persist in JSON or SQLite. Missing optional fields degrade to `unknown`.
2. **Failure clustering & cause attribution (`qa_diagnosis.py`).** Related failures group by `(build, env, component, frame_hash, step_token)` and correlated infrastructure outages merge across components. Categories are strictly `product`, `automation`, `environment`, `data` and `unknown`. Flakiness (`flakiness_state`) stays orthogonal and never turns a product bug into a flaky cause. Contradictory or insufficient evidence abstains to `unknown` with competing `alternates`. Explanations never assign blame to a person.
3. **Append-only triage ledger (`triage_ledger.jsonl`).** `qa feedback` accepts `--test`, `--case`, or `--cluster`, records `--reviewer` provenance, preserves the original prediction (`predicted_category`, `predicted_confidence`), and reports per-class precision/recall with Wilson 95% intervals, abstention rate and overturn rate in `qa review`. Exact replay is idempotent. Conflicting labels require `--supersedes TRIAGE_ID`, preserving the original run verdict while updating future `qa plan` priority and shadow release-policy labels.
4. **Denied cases.** Passing a conflicting label without `--supersedes`, an unknown `--cluster` or `--supersedes` ID, an empty `--reviewer`, a disallowed label (for example `blame_dev`), or omitting both `--test` and `--cluster` returns exit code `2` with no mutation.
5. **`/debug` and `/review` integration.** `workflow_cli.submit_debug_qa_feedback` (and optional `qa_*` arguments on `run_debug_workflow`) writes only explicitly confirmed causes under the `annotate` right while keeping unconfirmed hypotheses as proposals and explicit reproductions excluded (`exclude_from_product_stats: true`). `senior_code_review.collect_qa_review_attachment` (and `evaluate_review(..., attach_qa_evidence=True)`) reads the exact `synapse_qa_review` path read-only (`runner_invocations: 0`, zero `.synapse/` writes), cites matching runs once, reports stale/foreign/missing/blocked gaps, and never turns a failing code review into `APPROVED`.
6. **Rollback.** To disable suggestions without losing manual triage or history, ignore `diagnoses` / `diagnosis_quality` projections (or stop passing `attach_qa_evidence=True`) and continue classifying manually with `qa feedback --test ... --label defect|flaky|environment`.

## Autonomous Test Healing (v7.4.0)

For split archives, extract `optional.zip` over `core.zip` before requesting `--heal`. Full installations already include healing support.

```sh
synapse-hub qa run tests --heal local --heal-authority local-only --json
synapse-hub qa run tests --heal draft-pr --heal-authority none --json
```

1. **Constrained locator candidates (`qa_locator.py`).** Healing is restricted to reviewed Playwright (`playwright`) and pytest-Playwright (`pytest-playwright`) page objects with an `automation` diagnosis and masked DOM nodes from a trusted reproduction. Only a single locator literal line may change; business assertions must remain identical. Ambiguous targets, hidden or disabled elements, shared `BasePage` files, test spec files, arbitrary diffs, forced clicks, sleeps, brittle positional XPaths, unmasked HTML/credentials and unsupported drivers are rejected.
2. **Isolated 5-phase verification (`qa_repair.py`).** Each trial copies the trusted fixture into a disposable directory managed by `ExecutionSandbox` (WAL-backed cleanup) with separate per-trial data directories: reproduce the exact failure signature, apply the patch inside the copy, pass two clean runs, pass affected neighbors, and confirm an intentional wrong business state still fails. Timeouts and infrastructure errors return `INFRA_ERROR`, never masquerade as failures, and record zero ADR-0079 repair votes.
3. **Opt-in proposals and draft PRs (`qa_proposal.py`).** `qa run` defaults to `--heal off` and `--heal-authority none`, leaving saved `<run_id>.json` reports and original failed verdicts immutable. When explicitly opted in, verified trials reuse `heal_pr_automator.generate_pr_draft` to produce a deterministic scoped branch (`qa-heal/<sha>/<patch>`) and local patch under `.synapse/runtime/qa/proposals/`. Draft PR creation requires explicit project-scoped `HealAuthority` and a configured remote (`draft=True` only; auto-merge is prohibited).
4. **Denied cases.** Passing `--heal auto-merge` or `--heal-authority admin` exits `2`. Requesting `--heal draft-pr` with denied authority, a foreign project, or no remote degrades safely to `local_patch_only` with zero remote calls. Unverified trials and non-`automation` diagnoses write zero patches and open zero PRs.
5. **Rollback.** Leave `--heal off` (the default), delete local drafts under `.synapse/runtime/qa/proposals/`, close any draft PR, and preserve the immutable original failed run report. Recover interrupted trials with `qa_repair.recover_crashed_trials(wal_path)`.

## Correctness, Repair Safety and v7.5.0 Readiness (v7.4.1–v7.4.2)

1. **Correctness and repair safety (`M23A–M23I`).** Triage resolution enforces a single effective decision per item without resurrecting superseded labels (`qa_diagnosis.py`, `qa_dataset.py`). Flakiness detection requires comparable project/env/revision/trust cohorts (`qa_stability.py`). Forward evaluation windows separate builds and revisions without future label leakage (`qa_dataset.py`). Time-budget recall measures defects strictly at observed completion times in file dispatch order (`qa_rank.py`). Private case names are HMAC-redacted before export (`qa_case.py`). Browser locator checks enforce exact uniqueness, frame and component scoping (`qa_locator.py`). Proposals bind patches to base revision, file digest and changed span (`qa_proposal.py`). Negative controls must fail for the intended business assertion; wrong causes, modified assertions and stale source digests record zero ADR-0079 votes (`qa_repair.py`).
2. **Security and maintainability (`M23J–M23O`).** `qa_history.py` uses static parameterized SQL queries (Bandit `B608` clean with zero `# nosec` suppressions). Seven oversized functions across `qa_dataset.py`, `qa_evidence.py`, `super_plan_routing.py`, `solo_phase_certifier.py`, `workflow_cli.py`, `qa_repair.py` and `qa_proposal.py` were decomposed into focused helpers within the 100-line limit while preserving behavior.
3. **Field validation pilots and readiness gate (`M23P–M23S`).** Run these read-only validators before entering v7.5.0 (`M24`):

```sh
python tools/report/qa_learning_pilot.py --manifest .synapse/runtime/qa-readiness/learning.json --json
python tools/report/qa_diagnosis_pilot.py --manifest .synapse/runtime/qa-readiness/diagnosis.json --json
python tools/report/qa_healing_pilot.py --manifest .synapse/runtime/qa-readiness/healing.json --json
python tools/report/qa_readiness.py --evidence .synapse/runtime/qa-readiness/manifest.json --require-ready --json
```

`qa_readiness.py` returns `0` only on `READY`, `1` on `HOLD` (missing, incomplete, synthetic, expired, dirty or unapproved evidence), `3` on `DENY` (confirmed failures, skipped jobs, open findings, wrong revisions or violations) and `2` on invalid manifests.

## Distributed execution in shadow mode

[Vietnamese guide](../guides/QA_WORKFLOW.vi.md)

Serial execution remains the default. The v7.5.0 release exception covers only explicit shadow comparisons of signed pytest results across trusted checkouts. M23S remains on HOLD. A READY decision is still required before distributed execution can become authoritative. Shadow results grant no approval, do not enter serial history and cannot enable healing.

### Prepare a trusted run

Use the CLI from this branch. Start at a clean Git root with at least two independent pytest files under `tests/`. Ignore `.synapse/` and Python caches in Git. Pin the same commit, tracked bytes, OS, Python and locked dependencies on each host. Supply the same private `SYNAPSE_QA_KEY` through your secret manager, encoded as hex from at least 32 random bytes. Use a separate key per trusted project. Anyone with the key can sign evidence. Keep it out of commands, logs and artifacts.

For a local rehearsal, run these commands in order in one checkout. Use a fresh run name in place of `trial` for every repeat.

```sh
synapse-hub qa run tests --distributed trial --project demo --workers 2 --json
synapse-hub qa worker --distributed trial --project demo --slot 1 --json
synapse-hub qa worker --distributed trial --project demo --slot 2 --json
synapse-hub qa run --distributed trial --project demo --merge --json
```

For separate hosts, run the first command on the coordinator. Transfer `.synapse/runtime/distributed/trial/state.json` to the identical relative path on each worker through an authenticated channel. Each worker runs only its assigned slot. Return `worker-1.json` and `worker-2.json` to that directory on the coordinator before running the final command. Use the returned `slots` count if there are fewer batches than workers. A slot number identifies an assignment. Independent host identity requires the CI proof.

### Read the receipt and recover

Check that every `manifest_id` matches. A worker exit of 0 confirms delivery only. The merge counts files in `received` and `missing`. Each attempt records the path, case ID, parameter token, attempt number and outcome. Missing files block the run. A prior failure survives a successful retry. A skipped case prevents a pass. Merge exits are 0 for passed, 1 for failed and 2 for blocked or invalid input.

With the same state and key, this invalid slot returns 2.

```sh
synapse-hub qa worker --distributed trial --project demo --slot 0 --json
```

For missing evidence, recover the original signed file before expiry. Do not overwrite a conflicting delivery. On `stale_base`, changed source, cancellation or expiry, stop the workers, preserve the old files and create a fresh run. To return to serial, use `synapse-hub qa run tests --json`.

For explicit `/teamwork`, use `synapse-hub lab teamwork --manifest .synapse/team.json --json` with a JSON object containing `"kind": "qa-shadow-v1"`, `"action": "plan"`, `"project": "demo"`, a new `run_id` and `"tests": ["tests"]`. Run the worker commands with that ID. Change the action to `merge`, omit `tests` and repeat the teamwork command. Review `team_evidence` for completeness and build SHA. Keep broker work and code edits in separate worktrees. A newly integrated tree needs fresh results. Default `/solo` never starts these workers.

## Shared QA Intelligence (v7.6.0)

[Vietnamese guide](../guides/QA_WORKFLOW.vi.md)

Use `qa sync` to bind a local workspace to an authenticated, project-scoped shared evidence service (`tools/orchestration/qa_service.py`), flush offline outbox changes idempotently, pull remote events, rebuild commutative `ReplicaState` projections, and materialize expiring `KnowledgeView` summaries (`qa_knowledge.py`). Unbound status reads create no files under `.synapse/`. Raw logs, customer data, credentials and ephemeral repair source code are rejected before entering the outbox.

### Preconditions and working example

Provision a project-scoped signing key via `SYNAPSE_QA_SYNC_KEY` (32+ random bytes in hex; separate from other projects) and the service backup key via `SYNAPSE_QA_SERVICE_KEY`.

```sh
synapse-hub qa sync --action status --json
synapse-hub qa sync --action bind --project alpha --service-dir /secure/qa-svc --principal alice --key-id ak1 --json
synapse-hub qa sync --action sync --json
synapse-hub qa sync --action knowledge --json
```

### Denied case, evidence interpretation and recovery

Running `synapse-hub qa sync --action push --json` without `SYNAPSE_QA_SYNC_KEY`, or attempting to access another project, fails closed with exit code `2` (or `PermissionError` at the service boundary). A `ReplicaState` reporting `pending > 0`, `conflicts > 0`, `cursor < watermark` or `stale: true` cannot attest a release (`can_attest_release` returns `False`).

Superseding a triage label (`product` to `environment`) or appending a `tombstone` withdraws derived `KnowledgeView` entries (`withdrawn` count increments) without mutating historical run verdicts. To recover from a corrupted local replica projection, run `synapse-hub qa sync --action rebuild --json`, or restore the central service from a signed snapshot plus append-only `events.jsonl` tail. To pause replication, stop invoking `qa sync` and retain local immutable reports.

## Quality Command Center (v7.7.0)

[Vietnamese guide](../guides/QA_WORKFLOW.vi.md)

Use `qa dashboard` to render or inspect a strictly read-only `QualityView` (`tools/orchestration/qa_view.py`) and standalone `DashboardResult` HTML report (`tools/dashboard/serve_dashboard.py`) across local offline workspaces or an authenticated `SharedEvidenceService`. The dashboard exposes zero write actions over HTTP or MCP, escapes untrusted labels before rendering, and creates no files under `.synapse/` when reading local evidence.

### Preconditions and working example

For offline local inspection, run from any project directory containing `.synapse/runtime/qa/` reports (or an empty workspace to verify zero-case honesty). For shared service views, bind with `qa sync --action bind` and supply `SYNAPSE_QA_SYNC_KEY` (and `SYNAPSE_QA_SERVICE_KEY`).

```sh
synapse-hub qa dashboard --json
synapse-hub qa dashboard --engine pytest --status failed --page 1 --page-size 25 --json
synapse-hub qa dashboard --export qa-dashboard.html --json
```

### Denied case, evidence interpretation and recovery

Passing invalid pagination such as `synapse-hub qa dashboard --page 0 --json` returns exit code `2`. On the authenticated loopback HTTP server, `POST`/`PUT`/`DELETE`/`PATCH` return `405 Method Not Allowed`, missing or invalid tokens return `401`, and cross-project or revoked principals immediately return `403` with zero rows across overview and deep links.

Check `watermark`, `total_cases` (matching `passed + failed + skipped + blocked`), `missing_timing_samples`, `unknown_counts`, explicit flaky and risk numerators/denominators, and `incomplete` before relying on totals. When `stale: true` (or the HTML banner shows `data-stale="true"`), do not attest a release. To recover offline, run `synapse-hub qa sync --action sync --json` (or `rebuild`) and re-export with `qa dashboard --export ...`.

## Defect Lifecycle Automation (v7.8.0)

[Vietnamese guide](../guides/QA_WORKFLOW.vi.md)

Use `qa defects` to inspect, pause, resume, manually reconcile and synchronize deduplicated Jira `IssueLink` records (`tools/orchestration/qa_issues.py`) and fix-bound `RetestReceipt` transitions (`tools/orchestration/qa_lifecycle.py`). Outbound defect creation reuses `JiraClient`, strips secret/PII patterns before leaving the workspace, serializes concurrent creates per occurrence fingerprint, and reconciles ambiguous timeouts by correlation token before creating a new ticket.

### Preconditions and working example

Reading status works offline in any workspace without creating `.synapse/` files. To synchronize transitions against a Jira sandbox, pass `--project` and configure `JIRA_BASE_URL`, `JIRA_EMAIL` and `JIRA_API_TOKEN` (or `JIRA_PAT`).

```sh
synapse-hub qa defects --action status --json
synapse-hub qa defects --action sync --project demo --json
synapse-hub qa defects --action pause --json
```

### Denied case, evidence interpretation and recovery

Passing invalid polling bounds such as `synapse-hub qa defects --action status --poll-limit 0 --json` returns exit code `2`. Closure transitions fail closed with `outcome: "blocked_for_review"` and empty `transition_applied` when `fix_sha` is missing or mismatches the run revision, diagnosis confidence is below policy, conflicts are unresolved, the `QualityView` is stale or incomplete, or impacted cases are missing (`partial_retest`). Unauthenticated webhook events are rejected before mutating state.

Inspect `links`, `by_state`, `retests`, `paused`, `manual_overrides` and `blocked_reasons` before relying on issue status. When an ambiguous create response cannot prove remote state, the link stops at `reconcile_required` (`issue_key: null`) instead of filing a duplicate. To recover, pause delivery with `qa defects --action pause --json`, verify the remote Jira key, attach it via `qa defects --action reconcile --fingerprint OCC_ID --issue-key DEMO-1 --json`, and resume with `--action resume`.

## Production Learning (v7.9.0)

[Vietnamese guide](../guides/QA_WORKFLOW.vi.md)

Use `qa incident` to inspect, ingest, disable/enable, quarantine and revoke derived artifacts from sanitized production `Incident` records (`tools/orchestration/qa_incidents.py`), verified red/green/mutation `RegressionProof` templates (`tools/orchestration/qa_regression.py`), and draft-only `CoverageLink` proposals (`tools/orchestration/qa_proposal.py`). Raw customer values are replaced with deterministic synthetic fixtures, unknown fields, credentials, oversized payloads, executable text and direct production replay are rejected fail-closed, and coverage indexes update only after reviewed merge.

### Preconditions and working example

Reading status works offline in any workspace without creating `.synapse/` files. Provide an approved JSON export (`--input`) scoped to `--project` when ingesting, and never connect production endpoints directly.

```sh
synapse-hub qa incident --action status --json
synapse-hub qa incident --action disable --json
synapse-hub qa incident --action enable --json
```

### Denied case, evidence interpretation and recovery

Running `synapse-hub qa incident --action ingest --json` without `--project` and `--input` returns exit code `2`. The sanitizer also denies unknown fields, secrets, executable/prompt-injection text, oversized payloads, duplicate incident IDs and production replay URLs. Proposals reject missing or tautological oracles, missing/identical snapshots, flaky greens, surviving mutations, duplicates and stale or incomplete `QualityView` projections.

Interpret `incidents`, `needs_oracle`, `drafts`, `merged_cases`, `quarantined`, `revoked` and `intake_enabled` separately from unsupported pattern reasons. Draft proposals never increment `trace_links.json` or `coverage_summary.json` until human review records the merge. To recover or halt learning immediately, run `qa incident --action disable --json`, then `qa incident --action quarantine --incident-id INC_ID --json` or `--action revoke` to delete derived drafts and trace links while preserving immutable QA run reports.

## Autonomous Quality Engineering (v8.0.0)

[Vietnamese guide](../guides/QA_WORKFLOW.vi.md)

Use `qa cycle` and `qa gate` to orchestrate resumable closed-loop QA cycles (`tools/orchestration/qa_cycle.py`) and evaluate deterministic `ALLOW`, `HOLD`, or `DENY` release decisions (`tools/orchestration/qa_policy.py`). Every `Decision`, `ShipEligibility`, `GateReceipt` and `ReleaseReceipt` binds to candidate `build_sha`, `source_ref`, `artifact_digest`, `target`, `attempt` and `policy_hash`. In `/ship` (`workflow_cli.py`), passing `--release-policy-input` runs the exact same policy engine as CI before harvesting or cleanup and never triggers publication.

### Preconditions and working example

Reading cycle and gate status works offline without creating `.synapse/` files. During CI and release rehearsals, evaluate policies in shadow mode (`--shadow`) first and keep human release approvals (`inputs.publish == true`, OIDC, SLSA) independent.

```sh
synapse-hub qa cycle --action status --json
synapse-hub qa gate --action status --json
```

### Denied case, evidence interpretation and recovery

Running `synapse-hub qa gate --action evaluate --json` without `--policy` and `--evidence` returns exit code `2`. Missing binding fields, disallowed targets, tampered evidence, override attempts, failed critical cases, reopened retests and severe open issues yield `DENY`; missing environments, incomplete shards, unsynced replicas, stale evidence or missing review approvals yield `HOLD`. Valid signed `PolicyException` waivers expire automatically and cannot waive tampering or override attempts.

Inspect `decision_id`, `policy_hash`, `outcome`, `reasons`, `binding_digest`, `exceptions_applied` and `shadow` before relying on a verdict. All release fan-out jobs in `release.yml` require `decision_outcome == 'ALLOW'`. To recover from an unexpected policy change or failed integration, keep publishers blocked, restore the last approved policy hash or manual workflow under change control, and never republish an existing tag automatically.

## Guided QA (v8.1.0)

[Vietnamese guide](../guides/QA_WORKFLOW.vi.md) | [Harness evolution guide](HARNESS_EVOLUTION.en.md) | [ADR-0087](../adr/ADR-0087-guided-qa.md)

Use `synapse-hub qa guide` as the single read-only, zero-token offline advisor from natural-language intake to a prioritized workflow preview, a 5-line verified run brief, or an on-demand two-week UTC comparison. It never executes runners, opens network connections, prompts on stdin, or creates `.synapse/` files.

### Working examples

```sh
synapse-hub qa guide --goal "Reduce daily checkout regression work" --locale en --json
synapse-hub qa guide --run-id RUN_ID --locale en
synapse-hub qa guide --weekly --env staging --json
```

### Denied cases, no-run behavior, and handoffs

- **Denied cases (exit `2`, zero mutations):** combining `--goal`, `--run-id`, and `--weekly`; passing `--weekly` without `--env`; passing `--env` outside `--weekly`; unpaired `--monthly-runs`/`--minutes`; more than 5 goals; goals over 512 characters; or an invalid/missing `--run-id` (never defaults to the newest run).
- **No-run behavior:** with `chat-only` or `files-only` scope, `qa guide` outputs a proposed checklist explicitly labeled `unverified` and marks `runner` and `checker` nodes unavailable. Installed tools never imply execution or write permission.
- **Weekly limits:** compares adjacent UTC windows `[now-14d, now-7d)` and `[now-7d, now)` strictly by verified `started_ns` (never file mtime), capped at 200 runs with truncation signaling, matched suites and engines only, and returns descriptive counts with empty `proposals` when either window has fewer than 5 comparable runs or evidence is incomplete. Never modifies ranking weights.
- **Manual and Playwright handoffs:** manual requirement goals route to `/manual` with traceable acceptance criteria and never invent automated runner coverage; Playwright and pytest execution goals delegate explicitly to authorized `qa plan`, `qa run`, and `qa review`.
- **Rollback:** revert the Guided QA modules, catalog entries, and bridge hints together while keeping original immutable QA reports and legacy commands (`help --start`, `qa review`) intact.

## Recovery, CI and AI tools

If `.synapse/runtime/qa/history.sqlite3` is deleted or corrupted, rebuild it atomically from verified JSON reports, `.label` files and `trace_links.json`:

```sh
synapse-hub qa history --rebuild --json
```

Legacy schema 1 reports remain readable as file-only evidence without migration or mutation. If you must fall back to file review, delete the disposable SQLite index and inspect reports directly with `qa review`.

All sixteen actions (`plan`, `run`, `worker`, `review`, `feedback`, `history`, `learn`, `sync`, `dashboard`, `defects`, `incident`, `cycle`, `gate`, `harness`, `guide`, `network`) support `--json`. `run`, `review`, `guide --run-id` and enforcement `gate --action evaluate` return `0` for passed/`ALLOW`, `1` for failed/`DENY` and `2` for blocked/`HOLD` or invalid input. `harness validate` returns `0` when clean and `2` on surface or leak violations. `plan`, `feedback`, `history`, `learn`, `sync`, `dashboard`, `defects`, `incident`, `cycle`, `harness inspect`, `guide` intake/preview, `guide --weekly` and `network` (`status`, `preview`, `subscribe`, `submit`, `pull`, `verify`, `withdraw`, `disable`) return `0` on success and `2` on invalid or denied input.

The read-only MCP tool `synapse_qa_review` accepts `{}` or `{"run_id":"RUN_ID"}` for both schema 1 and schema 2 reports. Use the active workspace or set `SYNAPSE_PROJECT_ROOT` in the server environment. The tool cannot run tests, rebuild indexes or change classifications.

Reports live under `.synapse/runtime/qa/` alongside `.label` files, `trace_links.json`, `.identity.key` and the disposable `history.sqlite3` index. Keep this directory private and preserve it between CI runs if historical ranking is desired. The 8 MiB limit applies per XML file and per combined JSON record.
