<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
-->

# ADR-0087 — Guided QA advisory surface, evidence ownership and authorization boundaries

## Context

New and occasional users often describe testing needs in natural language (Vietnamese with or without accents, or English) without knowing Synapse Hub subcommand names. Existing building blocks—`onboarding_wizard.py` role IDs, `bilingual_intent_normalizer.py` token normalization, `cli_discovery.py` catalog lookup, `qa_platform.review` verification, and `qa_history.list_runs`—already cover individual mechanics. Creating a separate orchestration service, `team.md` database, task scheduler, or intent classifier would fragment evidence ownership and duplicate authorization checks.

## Decision

1. **Single read-only `qa guide` route.** Expose Guided QA strictly as an advisory subcommand under `synapse-hub qa guide` returning a tagged `guide_v1` envelope. Keep `admin onboard` for persona setup, `help --start` for static previews, and all existing `qa` execution and approval paths unchanged.
2. **Advice vs execution and capability vs authorization.** `qa guide` is strictly read-only, offline, and deterministic with zero LLM tokens, zero subprocesses, zero network calls, zero stdin prompts, and zero `.synapse/` writes. Installed tools or user goal wording never imply runner, write, or release authority. Actual execution always delegates to existing authorized workflows (`qa plan`, `qa run`, `qa review`, `/manual`).
3. **Privacy and bounded input.** Accept at most 5 goals, 512 characters per goal, and optional positive integer effort estimates (`1..10000`, rejecting booleans). Ask at most 5 missing questions in one turn with selectable examples and never repeat known facts. Raw goal text is never interpolated into shell suggestions, generated questions, stored files, telemetry, or exception messages.
4. **Evidence ownership.** Run briefs (`qa_brief.summarize_run`) validate explicit run IDs solely via `qa_platform.review` and preserve original `passed`/`failed`/`blocked` verdicts verbatim. Weekly comparisons (`qa_brief.compare_weeks`) cross-check `qa_history.list_runs` against local report files, place runs strictly by verified `started_ns` in adjacent UTC 7-day windows, cap scans at 200 runs, and return descriptive counts only when support is below 5 runs per window or evidence is incomplete or truncated.
5. **Client discovery and rollback.** Add matching short hints strictly after Section 5 in `templates/ai_bridges/AGENTS.md` and `templates/ai_bridges/CLAUDE.md` (which feeds Antigravity `rules/AGENTS.md`), preserving Sections `0`–`1.1` immutable prefixes and all explicit slash commands. Older CLIs fall back to `help --start`, `qa review`, or an explicitly `unverified` checklist. To roll back, revert the guide modules, catalog entries, and bridge hints together while keeping original QA reports and legacy commands intact.

## Consequences

Users can move from natural-language goals to verified run briefs and weekly comparisons without memorizing CLI flags or creating a second database or scheduler. Unverified chat-only and files-only workflows remain honestly labeled. Original test failures remain immutable.
