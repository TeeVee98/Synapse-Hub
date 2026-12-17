---
name: solo
version: 2.0.0
category: verification_and_resilience
description: "Single-Agent Verification Loop (v2.0) with 4 Pillars & Closed-Loop Plan Bridge: Milestone-Scoped HMAC Red/Green Receipts (--milestone, --recertify-red, --require-four-scenarios), Auto-Target Purple Audit, Live Mutation Sentinel (>= 80%), AST-Grounded Prover-Verifier Debate, and --from-plan DAG Execution."
policies:
  network: none
  shell: workspace-sandbox
  filesystem: workspace-sandbox
---

<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
-->

# /solo (Single-Agent Verification Loop & Closed-Loop Plan Executor — v2.0)

> **Core Objective:** Give a single AI Agent the multi-perspective rigor, adversarial testing depth, and quality consistency of a full engineering team while preserving context coherence, zero Git conflicts, and optimal token efficiency.
> **Unified CLI:** `agent-qa solo` (`python3 tools/orchestration/solo_runner.py`) | **Plan Bridge:** `tools/orchestration/plan_dag_bridge.py`

## 1. Trigger & Activation

- **Trigger Clause:** Execute tasks or validated Super-Plans (`.synapse/plans/<slug>.md`) via the 4-Pillar Single-Agent Verification Loop (`Red -> Blue -> Purple -> /review`) with milestone-scoped HMAC receipts and live mutation testing (`>= 80%`).
- **Activation Scope:** Top-level `/solo` execution workflow for `verification_and_resilience` (default execution mode for `/super-plan`).

---

## 2. Non-Goals & Boundary Constraints (`Strict Single-Agent Execution Boundary`)

- **One Session, One Agent:** `/solo` executes **exclusively within the single active agent session**, running milestones and verification phases sequentially (`Red -> Blue -> Purple`).
- **No Worker Spawning:** It is **STRICTLY FORBIDDEN** to spawn `swarm` workers (`swarm` tool `action: "add"`), launch parallel subagents, or fan out worktrees across agents when executing via `/solo` (or whenever the user did not invoke `/teamwork` or explicitly request parallel workers).
- **3-Phase Cognitive Persona Shifting:** Multi-perspective rigor comes from **sequential persona shifting** inside one agent via `agent-qa solo` / `tools/orchestration/solo_runner.py` — never multi-agent parallelism. Multi-worker parallel execution belongs strictly to `/teamwork`.
- **Sequential Milestones Only:** Even if an implementation plan marks nodes `[PARALLEL_OK]` (metadata for `/teamwork` write-set safety), `/solo` MUST execute those milestones sequentially in topological dependency order within this single session.

---

## 3. Ordered Execution Workflow

When `/solo` is invoked for a task or a validated Super-Plan (`.synapse/plans/<slug>.md` or legacy `implementation_plan.md`), execute these steps sequentially:
- **Concurrent Session Isolation:** If another active plan or uncommitted diff from another task exists in the current workspace, isolate into a dedicated git worktree first (`agent-qa worktree create --agent-id <slug>`) before editing files.

### Route offline RAG requests before Red

The user types `/solo` as usual. The host handles the arguments below. Keep manual QA and unrelated work on their normal paths.

1. Summarize the current request in the user's language. Preserve exclusions. Remove secrets, quoted content and raw observations. Pass the summary as one literal `--task-context` argument and each confirmed project-relative fixture as a separate `--rag-input`. Use an argument list from the client root, never shell interpolation. In a plan, scope evidence to the active milestone. Never infer expectations from example text or answers.
2. For evaluation alone, run `agent-qa solo --task-context <summary> --json` with any selected inputs. This evaluates ready cases offline without code certificates. For changes, pass the same context and references to the existing `--red` command for discovery and to `--purple` or `--from-plan` for verification. Keep the test command intact. A ready preflight is insufficient to claim success.
3. Inspect `rag.status`, `missing`, `conflicts` and check results. For `not_applicable`, continue without RAG questions. For `needs_input`, first use trusted project evidence and facts already confirmed in the same session. Group remaining required gaps or ambiguous bundle choices into one question in the user's language. Ask only once per unchanged gap. Continue independent checks while waiting. In unattended runs, report the gaps and stay blocked. Never choose a default on timeout.
4. Apply confirmed values only to the named case in a private temporary copy inside the client root. Pass its path explicitly, include any companion fixtures and reuse this selection for verification. Recheck after changes. Remove private copies after the task. Never change original fixtures or carry decisions to a new task. For invalid input, failed checks or execution errors, report the affected row or turn and corrective action. Keep raw values private. Never downgrade a failed policy to a legacy run.

For relevant cases see [offline examples and troubleshooting](https://github.com/TeeVee98/Synapse-Hub/blob/main/docs/guides/RAG_EVALUATION_MIGRATION.en.md) in the Hub checkout.

### 🎯 Pre-Execution 3-Line Contract (In Your Own Words)
Before creating Red tests or editing files, state in 3 concise lines:
- **Goal:** What is being built/fixed and the smallest complete change.
- **Won't Do:** Explicit out-of-scope boundaries and untouched files/APIs.
- **Done When:** Exact test/gate command and observable outcome proving completion.

### 🛑 Phase 0: AST-Grounded Prover-Verifier Debate (Pillar 4)
*If the task involves architectural forks or high-risk design decisions:*
1. Run the AST-grounded Prover-Verifier debate engine (labels `[AST-Heuristic]` vs `[External-Oracle]`):
   <!-- classification: illustrative -->
   ```bash
   agent-qa solo --proposal "<task_proposal>" --rounds 3 --json
   ```
2. Lock down the winning consensus and include extracted `structured_test_scenarios` (`TC-ADV-xx`) into the test plan.

---

### 🔴 Phase 1: Red Team — Adversarial QA & Specification Sentinel (Pillar 1 & 2)
1. **Strict Invariant:** Do NOT write any functional implementation code.
2. Draft full unit/integration test suites covering **4 mandatory scenarios** (Positive, Negative, Boundary, CLI/Resilience).
3. Certify the Red Phase mechanically with milestone-scoped HMAC receipts (`reports/solo_receipts/<milestone>_red.json`):
   <!-- classification: illustrative -->
   ```bash
   agent-qa solo --red --milestone M1 --require-four-scenarios --ttl 1800 \
     --test-cmd "python3 -m pytest tests/<target_test>.py" --json
   ```
4. **Audited Red Recertification (`--recertify-red`):** If a Red test must be refined before implementation, re-certify with cryptographic lineage (`recertified_from_hmac`):
   <!-- classification: illustrative -->
   ```bash
   agent-qa solo --red --milestone M1 --require-four-scenarios --recertify-red \
     --test-cmd "python3 -m pytest tests/<target_test>.py" --json
   ```
5. **Mandatory Red Check:** Verify `status: CERTIFIED_RED` in the signed receipt.

---

### 🔵 Phase 2: Blue Team — Senior Developer Persona (Pillar 2)
1. **Strict Invariant:** Do NOT modify or relax the test assertions authored in Phase 1 (`test_tree_hash` is cryptographically verified; milestone-scoped mode allows ancestor commit progression as long as `test_tree_hash` remains intact).
2. Implement the minimum complete code (Lean Senior Dev / 7-Rung Ladder & Clean POM).
3. Certify the Green Phase mechanically (failures automatically attach `triage_diagnostics` with `compute_error_fingerprint`, `cache_resolver` lookup, and `flaky_detector` classification):
   <!-- classification: illustrative -->
   ```bash
   agent-qa solo --green --milestone M1 \
     --test-cmd "python3 -m pytest tests/<target_test>.py" --json
   ```
4. **Mandatory Green Check:** Verify `status: CERTIFIED_GREEN` with exit code `0`.
   For `--from-plan`, bounded `/review -> /solo` repair uses `synapse.config.json::workflow_automation.default_max_repair_rounds` (overridable via `--max-repair-rounds`) and `--repair-cmd` CLI hooks.

---

### 🟣 Phase 3: Purple Team — Tech Lead & Mutation Auditor (Pillar 3)
1. **Live Dynamic Mutation Testing (Pillar 3):**
   Run the mutation testing sentinel targeting the **source file** to ensure assertion sensitivity `>= 80.0%`:
   <!-- classification: illustrative -->
   ```bash
   agent-qa solo --mutation --target <source_file.py> \
     --test-cmd "python3 -m pytest tests/<test_file>.py" --threshold 80.0 --json
   ```
   *If score `< 80.0%`, strengthen test assertions until mutants are killed.*
2. **Auto-Target Purple Audit, Log Compression & Pre-Submit ACI Gate:**
   - **Automatic Log Compression (`HistoryProcessorPipeline` / `SweQaAci.compress_history`):** `--red`, `--green` failures, and `--from-plan` automatically compress verbose runner logs, eliding superseded `DEBUG:`/chatter turns while strictly preserving active failure tracebacks (`log_compression` / `history_compression` receipts).
   - **Automatic Pre-Submit ACI Syntax & Clean-POM Gate (`SweQaAci.review_on_submit`):** `--purple` and `--from-plan` automatically verify modified target files for valid Python/JSON/JS/TS/Groovy syntax, UTF-8 No BOM encoding, write-set scope, and Clean POM compliance before submission (`submit_review`), blocking on any syntax or BOM defect.
   - `--purple` automatically resolves changed source targets via `resolve_auto_targets()` when `--target` is omitted so Neuro-Symbolic acyclicity and Call-Graph blast-radius checks always run, and in standalone CLI mode automatically triggers `/review --strict-solo` (pass `--milestone <ID>` for milestone-scoped receipts, or `--no-review` to opt out):
   <!-- classification: illustrative -->
   ```bash
   agent-qa solo --purple --json
   # Or with milestone-scoped standalone receipt:
   agent-qa solo --purple --milestone M1 --json
   python3 tools/lint/infer_linter.py
   python3 tools/core/verify_all.py --mode hub --tier impact
   ```
3. **Closed-Loop Plan Verification Bridge (`--from-plan`):**
   `agent-qa solo --from-plan` is a **deterministic milestone verifier & gate orchestrator** (it does not synthesize code; the agent writes Red tests and implementation per milestone, then invokes `--from-plan` to verify). It compiles a validated Super-Plan Markdown DAG sequentially across milestones with **cumulative ancestor Scope Guard** enforcement (preserving completed earlier milestone edits across M1 -> M2 -> ... while enforcing `/` path-segment boundary matching and path-scoped rollback on unauthorized edits), O(1) memory flushing, strict `decisions.tsv` audit logging, and **automatic post-`/solo` `/review` verification**:
   <!-- classification: illustrative -->
   ```bash
   # Recommended per-milestone loop: write Red tests -> certify --red -> implement -> verify milestone:
   agent-qa solo --from-plan <plan_path> --milestone M1 --strict-red --json
   # Verify full DAG sequentially (cumulative Scope Guard preserves completed M1..Mk edits across milestones):
   agent-qa solo --from-plan <plan_path> --strict-red --json
   # Audit the decision trail strictly before handoff:
   python3 tools/core/decision_log.py --log decisions.tsv --audit --strict --json
   ```
4. **Manual QA Profile (`--profile manual --spec <brd.md>`):**
   - For Manual QA test suite authoring (default remains `--profile code`; supports both ISO 29119-3 Markdown `.md` suites and corporate multi-sheet `.xlsx` workbooks):
     - **Red Phase (`--profile manual --red --spec <brd.md> --milestone M1`):** Computes SHA-256 `spec_hash` and locks extracted `AC-`/`REQ-`/`YC-` IDs in an HMAC-signed receipt so requirements cannot be dropped.
     - **Green Phase (`--profile manual --green --spec <brd.md> --target <tc.md|tc.xlsx> --milestone M1`):** Enforces `manual_tc_linter.py` (ISO 29119-3 columns or corporate `.xlsx` layout, zero vague oracles, Golden Ratio, 1-condition = 1-TC `COMPOUND_TEST_CASE` atomicity guard) + 100% REQ/AC RTM coverage + zero orphan TCs. Author atomic test cases (`>= 2.0` TCs per requirement on multi-requirement specs) and tag assumption-bound cases with `@qa-xx`.
     - **Purple / Spec-Mutation (`--profile manual --mutation --spec <brd.md> --target <tc.md|tc.xlsx> --threshold 80.0`):** Injects bilingual English/Vietnamese fault mutants (requirement omission, boundary inversion, RBAC/IDOR bypass, OTP lockout, double-submit race, 25-field faults) enforcing `kill_score >= 80.0%` with an HMAC-signed receipt.
     - `--from-plan` automatically detects `Profile: manual` plans and executes manual milestones sequentially.

---

## 4. Verification Points & DoD

1. Every milestone produces cryptographic Red (`CERTIFIED_RED` with `require-four-scenarios`) and Green (`CERTIFIED_GREEN`) HMAC receipts without modifying Phase 1 test assertions (`test_tree_hash` verified).
2. Purple Team mutation score achieves `>= 80.0%` over applicable mutants (`applicable_mutants > 0`), and `SweQaAci.review_on_submit` + `infer_linter.py` + `verify_all.py` pass cleanly.
3. Strict `decisions.tsv` trail passes `decision_log.py --audit --strict --json`.

---

## 5. Handoff Protocol (Automatic Closed-Loop `/review` Gate)
1. **Automatic Post-`/solo` Invocation:** Immediately after `/solo` finishes all milestones (or after Phase 3 in standalone single-target mode), ensure a fresh signed review receipt exists in strict read-only DIAGNOSTIC mode before claiming completion:
   - Plan-driven `/solo`: `agent-qa solo --from-plan <plan.md>` automatically invokes `evaluate_review(..., strict_solo=strict_red)` at the end of the DAG (unless `--no-review` is explicitly passed). If `--no-review` was used or no matching receipt exists for the current diff, run:
     <!-- classification: illustrative -->
     ```bash
     agent-qa review --plan <plan.md> --strict-solo --json
     ```
   - Standalone `/solo` (no plan): `agent-qa solo --purple` automatically invokes `evaluate_review(..., strict_solo=True)` (pass `--milestone <ID>` when using milestone receipts, or `--no-review` at CLI to opt out). When running `/review` directly in standalone mode, enforce `--strict-solo`:
     <!-- classification: illustrative -->
     ```bash
     agent-qa review --strict-solo --json
     # Or scope to a milestone receipt / staged diff:
     agent-qa review --milestone <ID> --strict-solo --json
     agent-qa review --staged --strict-solo --json
     ```
2. **Review-Receipt Reuse & Interrupted-Milestone Resume Decision Table:**
   Avoid emitting duplicate review receipts on an unchanged diff and never reuse a stale receipt after post-review edits. To resume after an interrupted milestone, inspect `reports/solo_receipts/` and re-invoke `agent-qa solo --from-plan <plan.md> --milestone M<k> --strict-red --json` from the first uncertified milestone.

   | Workspace & Receipt State | Receipt Validity | Required Action |
   |---|---|---|
   | **Unreviewed (no `reports/code_review_receipt.json`)** | Missing | Run `agent-qa review --plan <plan.md> --strict-solo --json` (or standalone `--strict-solo`) to generate a signed receipt. |
   | **Signed receipt matches active `plan_path`, milestone scope, `git_head`, and `diff_hash`** | Fresh & Valid | **Reuse** the existing signed `reports/code_review_receipt.json` directly for handoff or `/ship` (do not overwrite with a redundant run). |
   | **Diff changed after review (`git_head` or `diff_hash` mismatch)** | `STALE_REVIEW_RECEIPT` | Invalidate the prior receipt and re-run `/review` against the updated diff before handoff or `/ship`. |

3. **Closed-Loop Verdict Handling:**
   - If `/review` returns `APPROVED` with a diff-matched signed `reports/code_review_receipt.json`, proceed to ship closure with verified terminal proof and the Adversarial Code Audit Receipt. An `APPROVED_WITH_NOTES` verdict is advisory. Address the findings and obtain a fresh `APPROVED` receipt before closure.
   - If `/review` returns `CHANGES_REQUESTED` (including `--strict` rejection on `Should fix` when `must_fix == 0`), fix the reported findings in `/solo` and re-run `/review` until certified.