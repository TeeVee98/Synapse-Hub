<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
-->

# ADR-0060: Real-World 51-Skill & 15-Agent Effectiveness Hardening and Continuous Eval Gate

- **Status:** Accepted (DoD Certified)
- **Date:** 2026-12-13
- **Author:** Thế Vị (@TeeVee98)
- **Supersedes / Extends:** Extends `ADR-0049` (live QA reasoning evidence) and `ADR-0052` (paired benchmarking)

## Context

An empirical real-world effectiveness audit across all 51 skills (`skills_index.json`) and 15 agents (`agents_manifest.json`: 9 personas + 6 specialists) exposed a sharp gap between static compliance (~9.0/10) and production readiness (**5.49/10**):

1. **Referential Drift & Ghost Agents:** 6 of 9 personas referenced 15 deleted/merged skill IDs silently ignored by `lint_ai_docs.py`; 7 of 51 active skills were orphaned; 8 of 9 personas lacked `## Prompt Defense Baseline`; all 6 specialists had 0 declared `skills:`, 0 Client-Mode differentiation, 0 FSM hooks, and 0 orchestrator dispatch wiring.
2. **Metadata-Only Orthogonal Auditor:** `fsm_enforcer.py` returned `requires_orthogonal_auditor` metadata without blocking same-model-family self-certification during `advance_stage()`.
3. **Bilingual Routing & Benchmark Drift:** `bilingual_vi_intent_bench.py` failed its gate (`87.12% < 90.0%`, ECE `0.0932`) due to 13 stale skill expectations and active collisions (`SHORT-14`, `HOM-05`); natural 102-prompt EN+VI routing scored `85.3%` Top-1, with `token-and-context-optimizer` misclassified as pure `INQUIRY` (`0.0`).
4. **Client-Mode Portability & Token Bloat:** 22 of 51 skills referenced raw `python tools/...` commands without Client-Mode (`SYNAPSE_MODE=client`) parity; `rbt-manual-testing` reached 5,506 est. tokens.
5. **Missing Trajectory & 11-Domain Eval Coverage:** 0 of 15 agents had multi-turn trajectory cassettes on `agent_aut_harness.py`, and `real_user_client_tasks.json` covered only 8 tasks.

## Decision

1. **Closed-World Agent-Skill Integrity Gate (`tools/lint/lint_ai_docs.py`):** Enforce `validate_agent_manifest_integrity()` inside `lint_docs()` checking zero broken skill refs, zero orphaned skills, 15/15 Prompt Defense & Mode Differentiation, and 100% specialist FSM + orchestrator wiring.
2. **FSM Specialist Hooks & Fail-Closed Orthogonal Auditor (`agents_manifest.json`, `tools/core/fsm_enforcer.py`):** Bind all 6 specialists to stage `specialist_hooks` and enforce `enforce_orthogonal_auditor()` in `FsmEnforcer.advance_stage()` (backward-compatible optional kwargs + explicit waiver support).
3. **Bilingual Skill Router & Canonical Benchmark Calibration (`tools/core/skill_router.py`, `tools/core/skill_utterances_registry.py`, `benchmarks/qa_eval/bilingual_vi_intent_bench.py`):** Expand imperative action verbs (`distill`, `shrink`, `prune`, `minify`), add targeted disambiguation (`skillspector-security-guard`, `file-and-report-validator`, `review-spec`, `actor-qa-swarm`), enrich VI+EN utterances, and align all 132 benchmark cases to canonical 51-skill IDs.
4. **Client-Mode Portability & 3,200-Token Progressive Disclosure Gate (`tools/lint/validate_skills_schema.py`, `tools/core/sync_skills_manifest.py`):** Enforce `validate_client_mode_portability()` (`--check-portability`), remediate all 22 Hub-only skills with tailored dual-CLI notes (`--fix-client-mode`), and split `rbt-manual-testing/SKILL.md` (`5,506 -> 1,812` tokens) into `references/field-validation-25.md`.
5. **Continuous Real-World Eval Arena (`benchmarks/qa_eval/skill_agent_real_eval.py`, `benchmarks/qa_eval/real_user_client_tasks.json`):** Evaluate all 51 skills (102 natural EN+VI probes + portability) and all 15 agents (multi-turn `agent_aut_harness.py` cassettes + FSM orthogonal checks) behind `--gate --json`, alongside a 22-task 11-domain live A/B manifest with anti-bloat concise citation rubric.

## Verification & Empirical Impact

| Metric | Baseline (Before) | Certified (After) |
|---|---:|---:|
| Composite Real-World Eval Score | `5.49 / 10` | **`9.98 / 10`** (`--gate PASS`) |
| `bilingual_vi_intent_bench.py` Top-1 / ECE | `87.12%` / `0.0932` (`FAIL`) | **`99.24%` / `0.0406` (`PASS`)** |
| Natural 102-Prompt Routing (EN / VI / Combined) | `90.2%` / `80.4%` / `85.3%` | **`98.04%` / `100.0%` / `99.02%`** |
| Broken Persona Skill Refs / Orphaned Skills | `15` / `7` | **`0` / `0`** |
| Wired Specialists / Orthogonal Auditor Gate | `0/6` / Metadata-only | **`6/6` / Fail-Closed Enforced** |
| Client-Mode Portable Skills (`<= 3,200` tokens) | `29/51` (max `5,506`) | **`51/51` (max `3,120`)** |
| Agent Multi-Turn Trajectory Cassettes Passing | `0/15` | **`15/15`** |
