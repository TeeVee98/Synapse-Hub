<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
-->

# ADR-0061: Uniform Skill Depth Parity (1,500–3,200 Tokens) & Progressive Disclosure Standard

- **Status:** Accepted (DoD Certified)
- **Date:** 2026-12-13
- **Author:** Thế Vị (@TeeVee98)
- **Extends:** [ADR-0060](./ADR-0060-real-world-skill-agent-effectiveness-and-eval-gate.md)

## Context

Following `ADR-0060`, an inventory audit across all 51 skills revealed uneven operational depth: while core QA skills carried 2,000–3,100 tokens plus `references/` catalogs and decision matrices, **12 of 51 skills** were thin stubs (`612–1,496` estimated tokens, `0` `references/` files, and `11/12` lacking structured decision/fault tables). Expanding them inline without discipline would breach the 3,200-token cap established in `ADR-0060` and reintroduce context bloat (`ADR-0049`).

## Decision

1. **Progressive Disclosure Two-Tier Depth Standard:**
   - **Tier 1 (`SKILL.md` core, `1,500–3,200` est. tokens):** Every skill must include explicit non-goals, a structured decision/fault matrix table, concrete Client-Mode (`SYNAPSE_MODE=client`) and Hub-Mode recipes, anti-patterns to reject, and verifiable DoD criteria.
   - **Tier 2 (`references/*.md`, on-demand):** Exhaustive golden test vectors, protocol status tables, adversarial negative catalogs, and copy-paste templates live in dedicated per-skill `references/*.md` playbooks loaded only when needed.
2. **All 12 Thin Skills Deepened:** Upgraded P0 (`localization-and-i18n-qa`, `observability-and-chaos-qa`, `ai-rag-and-llm-eval`), P1 (`architecture-decision-records`, `mcp-server-and-bridge-qa`, `graphql-and-grpc-testing`, `concurrency-and-payment-interop-qa`, `skillspector-security-guard`, `mobile-maestro-detox-patterns`), and P2 (`event-stream-qa-orchestrator`, `qa-aci-interface`, `actor-qa-swarm`), creating 12 new `references/*.md` playbooks.
3. **Mechanical Depth Parity Gate (`tools/lint/validate_skills_schema.py`):** Added `SkillDepthParityFindingDTO`, `SkillDepthParityReportDTO`, `validate_skill_depth_parity()`, and `--check-depth` enforcing `[1,500..3,200]` est. tokens and `>= 2` structured artifacts (code blocks, tables, references) across all 51 skills.

## Consequences

- **Positive:** 51/51 skills now sit uniformly inside `[1,546..3,115]` core tokens with zero thin stubs, zero bloated skills, zero sibling collisions, zero SkillSpector findings, and 12 new production-grade `references/` playbooks.
- **Negative / Cost:** Future new skills must supply real domain tables, recipes, and references to pass `--check-depth` rather than quick 50-line drafts.
- **Revisit Trigger:** Reassess the `1,500` floor if live paired A/B testing (`real_user_client_tasks.json`) demonstrates higher Pass@1 from ultra-compact `< 1,000`-token cards on specific models.

## Empirical Verification

- `python3 tools/lint/validate_skills_schema.py --check-portability --check-depth --json`: `51/51` PASS (`min=1,546`, `max=3,115` tokens).
- `python3 tools/core/skillspector.py --scan-skills --format json`: `SAFE` (`0` findings across `152` scanned files).
- `python3 tools/lint/skill_collision_guard.py --json`: `PASS` (`0` collisions).
- `python3 benchmarks/qa_eval/skill_agent_real_eval.py --gate --json`: `9.98 / 10` (`PASS`).
- `python3 tools/core/verify_all.py --mode hub --tier impact`: All 11 Quality Gates verified.
