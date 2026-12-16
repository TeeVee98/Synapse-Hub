<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
-->

# ADR-0071: Three-Phase Workspace Hygiene, Runtime Containment & Layout Consolidation

- **Status:** Accepted (DoD Certified)
- **Date:** 2026-12-16
- **Extends:** [ADR-0070: Separate client tools into three installation profiles](./ADR-0070-tools-runtime-profiles.md)

## Context

Synapse Hub accumulated ~98 top-level filesystem entries at repository root (72 tracked + 26 untracked build/cache/report/lock artifacts totaling >530 MB), flat `tests/test_*.py` suites (424 files), manual `!tools/...` negation sprawl in `package.json`, and 7 small top-level QA playbook/schema directories (`standards/`, `testing/`, `automation/`, `test-design/`, `requirement/`, `schemas/`, `integrations/`).

## Decision

Adopt a backward-compatible **3-phase consolidation architecture** that eliminates root clutter immediately while protecting all 87+ direct callers and ADR-0070 client split profiles:

1. **Phase 1 — Workspace Hygiene & `.synapse/runtime/` Containment:**
   - Introduce `tools/core/workspace_hygiene.py` (`resolve_runtime_artifact_path`, `prune_workspace_clutter`) with an explicit allowlist, `git ls-files` tracked-file guard, path-traversal validation, and dry-run default.
   - Contain default runtime outputs (`repo_map.{txt,json}`, `decisions.tsv`, and opt-in `SYNAPSE_RUNTIME_STATE=1` `PROJECT_STATE.md`) under `.synapse/runtime/` with transparent legacy read fallback.
   - Expand `.vscode/settings.json` `files.exclude` and `explorer.fileNesting.patterns` to conceal caches, locks, and root manifest sprawl.
2. **Phase 2 — Internal Domain Organization & Packaging Hygiene:**
   - Extend `tools/lint/npm_package_budget_sentinel.py` with `audit_package_negations` to reject stale/duplicate negations and ADR-0070 core-profile conflicts in `package.json`.
   - Merge `dev` and `extras` dependency groups in `pyproject.toml`, prune non-existent `../.agents/rules/*` globs, and sync `scripts/package_dist.py::EXCLUDE_DIRS`.
   - Provide `tools/hub/test_layout_migrator.py` and a session-scoped `repo_root` fixture in `tests/conftest.py` to safely classify flat `tests/test_*.py` suites into domain packages and detect fragile `parents[1]` depth assumptions before moving physical files.
3. **Phase 3 — Dual-Mode Playbook Layout Adapters:**
   - Introduce `tools/hub/playbook_paths.py` (`resolve_playbook_path`, `resolve_playbook_relpath`) bridging legacy top-level directories to merged target locations (`playbooks/*`, `docs/schemas/`, `templates/ci/`), wired into `tools/core/sync_agent_rules.py`.
   - Physical migration of legacy top-level directories will occur in a subsequent major/minor release once external callers adopt the dual-mode resolver.

## Verification

- `python -m pytest -q tests/core/test_workspace_hygiene.py tests/core/test_decision_log.py tests/core/test_project_state.py tests/lint/test_npm_package_budget_sentinel.py tests/core/test_package_release.py tests/core/test_layout_migrator.py tests/core/test_sync_agent_rules.py`
- `python tools/core/verify_all.py --mode hub --tier impact`
