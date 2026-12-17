---
description: Synapse-Hub /manual workflow (Single-Agent Spec-Driven Control Plane)
---

<!-- ============================================================================== -->
<!-- AUTO-GENERATED FROM AGENTS.md — DO NOT EDIT DIRECTLY.                          -->
<!-- Run: python3 tools/core/sync_agent_rules.py                                     -->
<!-- [CACHE-ANCHOR: ROOT-PREFIX-v4.8]                                               -->
<!-- ============================================================================== -->

# /manual — Dedicated Manual QA, RBT & ISO 29119-3 Workflow

> **Attribution:** Synapse Hub by Thế Vị (@TeeVee98) | MIT License
> **Canonical Skill:** `.agent/skills/manual/SKILL.md`
> **Unified CLI:** `agent-qa manual` (or `python3 tools/orchestration/workflow_cli.py manual`)
> **Integrated Guides:** `skills/02-test-design/rbt-manual-testing/SKILL.md`, `skills/02-test-design/manual-qa-and-rtm-bridge/SKILL.md`, `playbooks/testing/manual/manual_testing_rules.md`

## Workflow Steps

Use brd.md (or `.docx`/`.xlsx`/`.pdf`) with atomic requirement IDs. Record each ambiguity, its temporary assumption and a deterministic expected result. Lock the specification before authoring suite.md or its XLSX equivalent:
```sh
agent-qa manual --mode red --spec brd.md --milestone M1 --json
```
Write atomic test cases with RTM links. In QUICK include happy, negative and boundary cases and tag all cases to requirements. In FULL apply the module risk distribution (default 40/40/20 happy/negative/security and resilience). With both artifacts ready (pass multiple `--target` files when split across screens, plus optional `--openapi`, `--export-xlsx`, `--template`, and `--run-review`):
```sh
agent-qa manual --mode audit --spec brd.md --target suite.md --fields email,otp --invariants unicode-ime --milestone M1 --strict-solo --json
agent-qa manual --mode green --spec brd.md --target suite.md --milestone M1 --linter-profile auth-payment --strict-semantic --json
agent-qa manual --mode mutation --spec brd.md --target suite.md --milestone M1 --threshold 80 --json
agent-qa manual --mode full --spec brd.pdf --target suite.md --openapi openapi.json --export-xlsx out.xlsx --run-review --milestone M1 --threshold 80 --json
```
A fields/invariants-only lookup is a checklist. On MISSING_REQUIRED_INPUTS supply the reported paths; for spec drift relock the revised BRD. Require passing audit, full requirement coverage, deterministic oracles and a measured spec-mutation score of at least 80%. Retain JSON and receipts and request strict manual review for the same plan and milestone.
