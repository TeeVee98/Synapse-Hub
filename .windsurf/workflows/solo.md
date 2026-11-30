---
description: Synapse-Hub /solo workflow (Single-Agent Spec-Driven Control Plane)
---

<!-- ============================================================================== -->
<!-- AUTO-GENERATED FROM AGENTS.md — DO NOT EDIT DIRECTLY.                          -->
<!-- Run: python3 tools/core/sync_agent_rules.py                                     -->
<!-- [CACHE-ANCHOR: ROOT-PREFIX-v4.8]                                               -->
<!-- ============================================================================== -->

# /solo — Single-Agent 4-Pillar Verification Loop (v2.0)

> **Attribution:** Synapse Hub by Thế Vị (@TeeVee98) | MIT License
> **Canonical Skill:** `.agent/skills/solo/SKILL.md`
> **Unified CLI:** `agent-qa solo` (or `python3 tools/orchestration/solo_runner.py`)

## Strict Single-Agent Execution Boundary
- Execute milestones sequentially (`M1 -> M2 -> ...`) within one active session (`Red -> Blue -> Purple`).
- Strictly FORBIDDEN to spawn `swarm` workers or parallel subagents unless the user explicitly invokes `/teamwork`.

## Workflow Steps

Execute plan nodes sequentially in one session. Prepare the four cases (positive, negative, boundary and CLI/resilience) and observe the failing assertion. Bind the exact command in the milestone pass gate:
```sh
agent-qa solo --red --milestone M1 --require-four-scenarios --test-cmd "python -m pytest tests/test_example.py" --json
agent-qa solo --green --milestone M1 --test-cmd "python -m pytest tests/test_example.py" --json
agent-qa solo --mutation --milestone M1 --target app.py --test-cmd "python -m pytest tests/test_example.py" --threshold 80 --json
agent-qa solo --purple --milestone M1 --json
```
Implement the fix after CERTIFIED_RED and preserve the signed test tree. Require CERTIFIED_GREEN, live mutation >=80% with applicable mutants, and a passing Purple audit. For a validated plan, use the bridge:
```sh
agent-qa solo --from-plan plan.md --strict-red --json
```
Inspect decisions.tsv, scope, each gate and the automatic --strict-solo review. If --no-review was used, obtain fresh strict approval before closure. On scope drift, expired evidence or two failed repairs, keep the trace and return to the affected milestone. After APPROVED call ship separately; Purple alone does not perform harvest or cleanup.
