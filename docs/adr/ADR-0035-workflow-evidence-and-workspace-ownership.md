<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
-->

# ADR-0035: Hardened 7-Workflow Gates, Workspace Ownership & Snapshot-Bound Evidence

- **Status:** Accepted (DoD Certified)
- **Date:** 2026-11-28
- **Source Plan:** `.synapse/plans/harden-7-workflow-gates-workspace-ownership-hmac.md`
- **Deciders:** Synapse Hub Autonomous Agent Core & Engineering Team

---

## 1. Context & Problem Statement

Seven core workflow entrypoints (`/super-plan`, `/solo`, `/review`, `/debug`, `/manual`, `/ship`, and `/teamwork`) shared several silent failure and scope-leakage gaps across dirty checkouts, external wheel installs, multi-domain routing, secondary LLM auditing, and client packaging:

1. **Workspace & Client-Root Leaks:** Rollback and scope guards lacked pre-session dirty baselines (`WorkspaceBaseline`), risking accidental rollback of user edits or false positives on dirty repos; wheel-installed `solo_runner.py` could resolve the package install path rather than the client git root.
2. **Stale / Unbound Gate Receipts:** `/ship` accepted unsigned or diff-stale receipts without live `snapshot_digest` or `repo_identity` verification; `/teamwork` could emit dispatch status before rejecting overlapping/root-escaping paths; `/manual` and `/debug` could silently pass on missing inputs, ZIP-byte `.xlsx` reads, single-failure deterministic mislabeling, or malformed JUnit XML.
3. **Router, Validator & Packaging Gaps:** Domain routing starved secondary domains and missed `06-healing-and-resilience` triage; `validate_skills_schema.py` fell back to the 57-skill manifest when pointed at `.agent/skills` or empty directories; CI shallow checkouts omitted `base..head` impact tests; npm and Python wheel archives omitted `.windsurf/workflows/*.md`.

---

## 2. Architectural Decisions

### 2.1 Pre-Session Workspace Ownership & Fail-Closed Client Root Resolution
- `tools/design/dag_self_healer.py` captures `WorkspaceBaseline` (`WorkspaceEntrySnapshot` SHA-256 + status) before milestone execution, records explicit `session_owned_paths`, and aborts rollback (`aborted_before_write=True`) on missing ownership or concurrent external modification.
- `tools/orchestration/solo_runner.py::resolve_client_git_root` resolves the caller's git top-level (across subdirectories and linked worktrees) instead of `site-packages` when run from a wheel install, failing explicitly outside repositories when relative paths are ambiguous.

### 2.2 Snapshot-Bound HMAC Receipts & Fail-Closed `/ship`, `/teamwork`, `/manual`, `/debug` Gates
- `tools/orchestration/plan_review_auditor.py` bumps `REVIEW_RECEIPT_VERSION = 2` with `repo_identity`, `base_sha`, `head_sha`, and `snapshot_digest` (covering uncommitted, untracked, deleted, staged, and branch diffs) while remaining read-compatible with v1 metadata.
- `tools/orchestration/workflow_cli.py` and `validate_ship_review_receipt_payload` enforce read-only HMAC verification and live `snapshot_digest` match before `/ship` passes; `/teamwork` canonicalizes and checks write-set containment before creating worktrees or dispatching broker shards; `/manual` validates required inputs/phases per mode and extracts `.xlsx` BRD rows via bounded `openpyxl` (`read_only=True`); `/debug` parses JUnit XML strictly via `xml.etree.ElementTree` and requires matched `test_id` history (`>= 2` runs) before calling a test deterministic or flaky.

### 2.3 Strict Separation of Recommended vs Executed vs Verified Tool Outputs
- `tools/core/skill_router.py` ranks multi-domain context signals with round-robin domain representation, token/directory-boundary patterns, and `06-healing-and-resilience` triage.
- `tools/design/super_plan_engine.py` persists `context_routing`, `signal_sources`, `profile`, and `external_research_status` (`PENDING_EXTERNAL_RESEARCH` when local learnings equal `0`).
- `tools/orchestration/solo_runner.py::run_domain_verification_adapters` executes only read-only local adapters whose inputs exist on disk, leaving mutating/network/missing-input tools as reasoned suggestions.
- `tools/orchestration/senior_code_review.py` unifies offline checks via `multi_model_gateway.is_offline_mode`, parses structured gateway findings, distinguishes `NOT_RUN` / `OFFLINE_SKIPPED` / `UNAVAILABLE` / `UNPARSEABLE` / `COMPLETED`, reads `synapse.config.json::planning.critical_paths` using path components, and separates `tool_execution_summary` (`recommended_skills`/`recommended_tools` vs `executed_tools` vs `verified_outputs`) alongside `provenance_depth`.

### 2.4 Layout-Aware Validators, CI History, and Full IDE Packaging Parity
- `tools/lint/validate_skills_schema.py` and `tools/lint/skill_collision_guard.py` distinguish 1-level workflow layouts (`.agent/skills` -> 7 workflows) from 2-level domain catalogs (`skills` -> 57 domain skills) and client-managed `.agents/skills`, failing explicitly on empty directories instead of substituting `skills_manifest.json`.
- `.github/workflows/ci_quality_gates.yml` configures `fetch-depth: 0` with `SYNAPSE_BASE_SHA`/`SYNAPSE_HEAD_SHA` wired into `tools/core/gates/gate_07_infer_linter.py::collect_impact_diff_files`.
- `package.json`, `pyproject.toml`, and `tools/core/setup_project.py` ship and idempotently deploy all 7 `.agent/skills`, 7 `.claude/commands`, and 7 `.windsurf/workflows` across npm tarballs and Python wheels while preserving custom user files.

---

## 3. Consequences

- **Positive:** Dirty checkouts are never clobbered by autonomous rollback; stale/tampered receipts cannot bypass `/ship`; unparseable cross-LLM responses or empty inputs never fabricate passes; both client distribution channels deliver full 3-IDE workflow parity.
- **Trade-offs:** Strict v2 snapshot binding requires re-running `/review` after modifying tracked or untracked files before `/ship` succeeds; CI impact verification blocks when an explicit `SYNAPSE_BASE_SHA` cannot be resolved in a shallow clone unless `SYNAPSE_IMPACT_SMOKE=1` is opted in.
