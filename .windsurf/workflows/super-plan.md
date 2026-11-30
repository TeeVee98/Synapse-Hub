---
description: Synapse-Hub /super-plan workflow (Single-Agent Spec-Driven Control Plane)
---

<!-- ============================================================================== -->
<!-- AUTO-GENERATED FROM AGENTS.md — DO NOT EDIT DIRECTLY.                          -->
<!-- Run: python3 tools/core/sync_agent_rules.py                                     -->
<!-- [CACHE-ANCHOR: ROOT-PREFIX-v4.8]                                               -->
<!-- ============================================================================== -->

# /super-plan — Spec-Driven Planning Pipeline (v2.0)

> **Attribution:** Synapse Hub by Thế Vị (@TeeVee98) | MIT License
> **Canonical Skill:** `.agent/skills/super-plan/SKILL.md`
> **Unified CLI:** `agent-qa super-plan` (or `python3 tools/design/super_plan_engine.py`)

## Workflow Steps

Run in the candidate repository. Route reports risk, model fit and the suggested path. A clean worktree is required for implementation when other changes are present.
```sh
agent-qa super-plan route --task "Verify local workflow" --files app.py --json
agent-qa super-plan ambiguity-check --task "add a cache" --non-interactive --json
```
The second command illustrates a blocking fork: exit 3 and UNRESOLVED_FORK. Record a concrete choice before drafting. For a resolved task run the offline research, scaffold, validate, mutate and calibrate stages:
```sh
agent-qa super-plan run-pipeline --task "Verify local workflow" --files app.py --execution-mode solo --non-interactive --output scratch/workflow-plan --json
```
Use a fresh output directory. For a fork, pass the confirmed mapping via `--decisions`. Read the emitted plan_path and stage artifacts. Require zero validation issues, a positive applicable mutant count, at least 90% kills and successful calibration. Check selectors collect tests. Preserve diagnostics on failure and correct the plan before invoking solo with the verified path and --strict-red.
