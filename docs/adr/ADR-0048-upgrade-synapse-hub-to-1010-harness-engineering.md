<!-- closure-id: 9b8891f7e0fafd2c60c78a0c0e89d3c3b16060b9fb4df96bde805862c2e28945 -->
<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
-->

# ADR-0048: Upgrade Synapse Hub to 10/10 Harness Engineering

- **Status:** Accepted (DoD Certified)
- **Date:** 2026-12-02
- **Source Plan:** `upgrade-synapse-hub-to-10-10-harness-engineering.md`
- **Deciders:** Synapse Hub Autonomous Agent Core & Engineering Team

---

## Context & Problem Statement
### Target Files & Structural Anchors
| Action | File Path & Structural Anchor | Scope & Responsibility |
|---|---|---|
| `[CREATE]` | `tools/core/agent_hooks.py` (AST: `run_post_edit_hook`) | Cross-IDE `PostToolUse` / post-edit UTF-8 + single-file `infer_linter` runner + `.claude/settings.json` hook payload builder |
| `[MODIFY]` | `tools/core/sync_agent_rules.py` (AST: `sync_all`) | Sync `.claude/settings.json` `PreToolUse` (`pre_bash_guard.py --json`) & `PostToolUse` (`agent_hooks.py --post-edit --json`) |
| `[CREATE]` | `tests/core/test_agent_hooks.py` (AST: `test_agent_hooks_positive`) | 4-scenario verification for lifecycle hooks & `.claude/settings.json` sync |
| `[MODIFY]` | `tools/report/generate_tool_catalog.py` (AST: `infer_tool_risk_and_cli_metadata`) | Add `surface_tier` (`core_front_door` vs `internal_specialist`), `canonical_group`, `superseded_by` + emit tiered `tools/TOOL_INDEX.json` |
| `[MODIFY]` | `tools/lint/cli_schema_sentinel.py` (AST: `main`) | Add `--check-overlap` flag detecting overlapping tool descriptions/entrypoints in `tools/TOOL_CATALOG.json` |
| `[CREATE]` | `tests/lint/test_tool_overlap_governance.py` (AST: `test_tool_overlap_positive`) | 4-scenario verification for tiered catalog index & overlap sentinel |
| `[CREATE]` | `tools/core/observability_query.py` (AST: `execute_observability_query`) | Read-only PromQL / LogQL / local JSONL log query adapter with SSRF/URL guard & bounded output |
| `[MODIFY]` | `tools/core/telemetry.py` (AST: `main`) | Add `query-runtime` CLI subcommand delegating to `observability_query.py` |
| `[CREATE]` | `tests/core/test_observability_query.py` (AST: `test_observability_query_positive`) | 4-scenario verification (mocked Loki/Prometheus HTTP + local JSONL fallback + SSRF block) |
| `[CREATE]` | `tools/lint/arch_boundary_guard.py` (AST: `audit_layer_boundaries`) | AST import-layer structural verifier enforcing acyclic `tools/` boundaries with remediation hints |
| `[MODIFY]` | `tools/lint/invariant_checker.py` (AST: `evaluate_invariants`) | Wire architectural boundary rule check into `evaluate_invariants` / `CHECKERS` |
| `[CREATE]` | `tests/lint/test_arch_boundaries.py` (AST: `test_arch_boundaries_positive`) | 4-scenario verification for acyclic layer rules & real codebase compliance |
| `[MODIFY]` | `tools/core/debt_harvester.py` (AST: `ShortcutEntry`) | Add `build_cleanup_pr_payload` & `--format pr-body` generating bounded PR summary for `shortcut:` debt |
| `[MODIFY]` | `.github/workflows/nightly_evolution.yml` (AST: `jobs.nightly-evolution`) | Replace direct `main` push with scoped branch + automated PR creation (`gh pr create`) for evolution & debt cleanup |
| `[CREATE]` | `tests/core/test_debt_pr_pipeline.py` (AST: `test_debt_pr_pipeline_positive`) | 4-scenario verification for debt PR payload builder & workflow YAML contract |
| `[CREATE]` | `.claude/settings.json` | Generated `PreToolUse`/`PostToolUse` hook config synced by `sync_agent_rules.py` |
| `[MODIFY]` | `tools/tools_schema.json` | Generated CLI schema parity & internal helper registry updated by `cli_schema_sentinel.py` |
| `[MODIFY]` | `tools/tools_schema.min.json` | Generated minified schema updated by `generate_tool_catalog.py` |
| `[MODIFY]` | `tools/TOOL_CATALOG.json` | Generated catalog enriched with `surface_tier`, `canonical_group`, and `superseded_by` |
| `[MODIFY]` | `docs/TOOL_CATALOG.md` | Generated runbook updated by `generate_tool_catalog.py` |
| `[MODIFY]` | `tools/catalogs/api_contract_testing.json` | Generated category shard updated by `generate_tool_catalog.py` |
| `[MODIFY]` | `tools/catalogs/benchmarking.json` | Generated category shard updated by `generate_tool_catalog.py` |
| `[MODIFY]` | `tools/catalogs/ci_cd_packaging.json` | Generated category shard updated by `generate_tool_catalog.py` |
| `[MODIFY]` | `tools/catalogs/code_generation_ast.json` | Generated category shard updated by `generate_tool_catalog.py` |
| `[MODIFY]` | `tools/catalogs/context_ast_intelligence.json` | Generated category shard updated by `generate_tool_catalog.py` |
| `[MODIFY]` | `tools/catalogs/core_orchestration_platform.json` | Generated category shard updated by `generate_tool_catalog.py` |
| `[MODIFY]` | `tools/catalogs/enterprise_extensions.json` | Generated category shard updated by `generate_tool_catalog.py` |
| `[MODIFY]` | `tools/catalogs/failure_autopsy_healing.json` | Generated category shard updated by `generate_tool_catalog.py` |
| `[MODIFY]` | `tools/catalogs/manual_testing_design.json` | Generated category shard updated by `generate_tool_catalog.py` |
| `[MODIFY]` | `tools/catalogs/mcp_servers.json` | Generated category shard updated by `generate_tool_catalog.py` |
| `[MODIFY]` | `tools/catalogs/orchestration.json` | Generated category shard updated by `generate_tool_catalog.py` |
| `[MODIFY]` | `tools/catalogs/performance_testing.json` | Generated category shard updated by `generate_tool_catalog.py` |
| `[MODIFY]` | `tools/catalogs/quality_gates.json` | Generated category shard updated by `generate_tool_catalog.py` |
| `[MODIFY]` | `tools/catalogs/quality_gates_linters.json` | Generated category shard updated by `generate_tool_catalog.py` |
| `[MODIFY]` | `tools/catalogs/reporting_analytics.json` | Generated category shard updated by `generate_tool_catalog.py` |
| `[MODIFY]` | `tools/catalogs/sandboxing_isolation.json` | Generated category shard updated by `generate_tool_catalog.py` |
| `[MODIFY]` | `tools/catalogs/security.json` | Generated category shard updated by `generate_tool_catalog.py` |
| `[MODIFY]` | `tools/catalogs/setup_onboarding.json` | Generated category shard updated by `generate_tool_catalog.py` |
| `[MODIFY]` | `tools/catalogs/spec_driven_design_ui.json` | Generated category shard updated by `generate_tool_catalog.py` |

### Blast Radius & Downstream Dependencies
- **Direct Callers:** `bin/agent-qa.js`, `tools/core/verify_all.py`, `tools/hub/check_version_sync.py` (checks `TOOL_CATALOG.json` schema), `tools/runtime/meta_tool_engine.py`, `tools/core/skill_router.py` (`total fan-in: 92`, `transitive_fan_in: 244`).
- **Backward Compatibility Guard:** Preserve existing `tools/TOOL_CATALOG.json` top-level keys (`schema_version`, `updated_at`, `total_tools`, `stable_count`, `experimental_count`, `tools`) and existing `sync_all()` outputs (`CLAUDE.md`, `.cursorrules`, `.windsurfrules`).
- **Regression Risk:** High (`risk_score=0.7`) — Mitigated by additive optional fields, strict `<= 3` files per milestone, and 4-scenario pytest gates at every node.

---

---

## Decision Drivers & Invariants
- Grounding Principle: "Read First – Plan Later" (AGENTS.md §5).
- Zero Fake-Passes Invariant & Deterministic Verification Matrix.
- Execution DAG with Milestone Circuit Breakers & Clean Context Handoff.

---

## Considered Options & Architectural Decision
> **Anti-Full-Code Invariant:** Define ONLY typed DTOs, schemas, and function signatures. Full implementation bodies are deferred to `/solo` execution.

```python
from dataclasses import dataclass
from typing import Dict, List, Literal, Optional


@dataclass(frozen=True)
class AgentHookVerdictDTO:
    hook_event: Literal["PreToolUse", "PostToolUse"]
    file_path: str
    passed: bool
    violations_count: int
    remediation_hints: List[str]


@dataclass(frozen=True)
class ToolOverlapFindingDTO:
    canonical_tool: str
    overlapping_tool: str
    similarity_score: float
    shared_group: str
    recommendation: str


@dataclass(frozen=True)
class ObservabilityQueryInputDTO:
    backend: Literal["promql", "logql", "local_jsonl"]
    query: str
    endpoint_url: str = ""
    limit: int = 50
    timeout_sec: float = 5.0
    allow_private_net: bool = False


@dataclass(frozen=True)
class ObservabilityQueryResultDTO:
    backend: str
    success: bool
    matched_count: int
    records: List[Dict[str, str]]
    error_code: Optional[str] = None


@dataclass(frozen=True)
class ArchBoundaryViolationDTO:
    source_file: str
    source_layer: str
    imported_module: str
    target_layer: str
    line_no: int
    remediation: str


@dataclass(frozen=True)
class DebtCleanupPRPayloadDTO:
    branch_name: str
    pr_title: str
    pr_body: str
    items_count: int
    target_files: List[str]


def run_post_edit_hook(file_path: str, repo_root: str = "") -> AgentHookVerdictDTO:
    """Runs fast UTF-8 BOM and single-file AST defect checks after an agent edits a file."""
    ...


def detect_tool_overlaps(catalog_path: str, threshold: float = 0.72) -> List[ToolOverlapFindingDTO]:
    """Detects overlapping tool descriptions and duplicate front-door capabilities in TOOL_CATALOG.json."""
    ...


def execute_observability_query(request: ObservabilityQueryInputDTO) -> ObservabilityQueryResultDTO:
    """Executes a bounded, read-only PromQL, LogQL, or local JSONL log query with SSRF validation."""
    ...


def audit_layer_boundaries(tools_root: str) -> List[ArchBoundaryViolationDTO]:
    """Statically inspects AST imports in tools/ to enforce acyclic layer boundaries."""
    ...


def build_cleanup_pr_payload(repo_root: str, max_items: int = 10, date_slug: str = "") -> DebtCleanupPRPayloadDTO:
    """Builds a bounded, deterministic PR title, branch name, and markdown body from harvested shortcut debt."""
    ...
```

---

---

## Vulnerability Self-Critique & Mitigation Strategies
1. **Vulnerability 1 (Concurrency / Dirty Root Workspace):**
   - *Risk:* Root workspace currently has uncommitted edits (`CHANGELOG.md`, `project_state.json`, `tools/mcp/mcp_server.py`). Editing directly in root risks interleaving unrelated changes.
   - *Mitigation:* Isolate execution into an ephemeral git worktree via `git_worktree_manager.py` before `M1`, and enforce path-scoped `Circuit Breaker` rollbacks.
2. **Vulnerability 2 (SSRF & Slow Network Hang in LogQL/PromQL Adapter):**
   - *Risk:* Agent passing an internal metadata URL (`169.254.169.254`) or an unreachable Prometheus endpoint stalls verification.
   - *Mitigation:* Enforce scheme allowlist (`http`/`https`), private-IP/metadata blocking unless `allow_private_net=True` (explicit local dev), and a hard `5.0s` timeout.
3. **Vulnerability 3 (Blast Radius / `TOOL_CATALOG.json` Schema Consumers):**
   - *Risk:* `tools/hub/check_version_sync.py`, `tools/runtime/meta_tool_engine.py`, and `tools/core/skill_router.py` (`total fan-in: 92`) parse `TOOL_CATALOG.json`. Changing structure could break downstream consumers.
   - *Mitigation:* Keep all existing `TOOL_CATALOG.json` keys intact; add `surface_tier`, `canonical_group`, and `superseded_by` purely as additive optional fields and publish tiered subsets in `tools/TOOL_INDEX.json`.

---

## 6. Rollback & State-Migration Matrix (Zero-Downtime Guard)

| Phase | Trigger Scenario | Mitigation / Dual-mode | Rollback Command |
|---|---|---|---|
| Hook Wiring (`M1`) | `.claude/settings.json` breaks local CLI hook invocation | Keep hook non-mutating on `PostToolUse`; fail-closed only on `PreToolUse` destructive commands | `git checkout -- tools/core/sync_agent_rules.py && rm -f .claude/settings.json tools/core/agent_hooks.py` |
| Catalog Tiering (`M2`) | Downstream tool lookup fails `check_version_sync.py` | Additive-only schema fields + preserve `total_tools` parity | `git checkout -- tools/report/generate_tool_catalog.py tools/lint/cli_schema_sentinel.py tools/TOOL_CATALOG.json` |
| Boundary & CI (`M4-M5`) | Legitimate lazy import flagged or PR action fails permissions | Whitelist `TYPE_CHECKING` / documented lazy-import lines; `if: success()` PR step | `git checkout -- tools/lint/invariant_checker.py tools/core/debt_harvester.py .github/workflows/nightly_evolution.yml` |

---

## 7. Execution Transition & Plan Harvesting
- **Execution Mode:** Single-Agent Sequential (`/solo`) — One session, one recommended model/thinking level; execute `M1 -> M2 -> M3 -> M4 -> M5` sequentially. Do NOT spawn `swarm` workers or parallel subagents.
- **Recommended Execution Model & Thinking Level:** `Gemini 4 Neon (High)` — High-risk cross-boundary DAG (`fan_in=92`, 5 milestones); High thinking prevents schema drift and layer violations.
- **Clean Context Handoff:** `"Read .synapse/plans/upgrade-synapse-hub-to-10-10-harness-engineering.md and execute sequentially via /solo (single-agent mode, no swarm workers)"`
- **Closed-Loop CLI Handoff:** `python3 tools/orchestration/solo_runner.py --from-plan .synapse/plans/upgrade-synapse-hub-to-10-10-harness-engineering.md --json`
- **Surgical Patch Protocol:** Edit only targeted milestone write-sets; verify each milestone's `Pass Gate` before advancing.
- **Plan Harvesting Hook:** Upon passing `verify_all.py --mode hub --tier impact` and all 4 scenarios, record an ADR in `docs/adr/` for the Lifecycle Hooks & Layer Boundary architecture and delete `.synapse/plans/upgrade-synapse-hub-to-10-10-harness-engineering.md`.

---

## Consequences & Guarantees
- **Positive:** Sealed interface contracts, zero-regression blast radius, idempotent execution.
- **Negative / Constraints:** Strict adherence to atomic milestone budget (<= 3 files) and type contracts.
---

## Plan Calibration & Drift Analysis
- **Plan File Accuracy Score:** 100.0%
- **Plan File Drift Ratio:** 0.0
- **Semantic Contract Accuracy Score:** 72.7%
- **Semantic Contract Drift Ratio:** 0.273
- **Composite Plan Accuracy Score:** 86.3%
- **Unplanned Files (0):** None (100% Plan Accuracy)

