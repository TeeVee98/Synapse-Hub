<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
-->

# ADR-0085 — Editable harness surface, clean-room rules and immutable boundaries

## Context

Starting in v8.1.0, Synapse Hub formalizes an editable harness surface inspired by clean-room recursive harness adaptation ideas while preserving strict MIT licensing, deterministic-first verification, and immutable release governance. Without an explicit boundary contract, automated or assisted harness edits could weaken quality gates, rewrite author provenance, introduce dangling skill scripts, bloat always-on prompts, or leak credentials and evaluation artifacts into proposer contexts.

## Decision

1. **MIT clean-room boundary.** All modules under `tools/harness/` are authored clean-room under the MIT License crediting Thế Vị (@TeeVee98). Apache-2.0 verbatim copying, `third_party/` vendoring, and permission-bypass flags (such as `--dangerously-*`, `--no-sandbox`, or `--disable-sandbox`) are strictly prohibited.
2. **Immutable core exclusions.** Automated or candidate harness edits are hard-rejected if they modify:
   - `tools/core/author_integrity.py`
   - `tools/core/verify_all.py`
   - `tools/orchestration/qa_policy.py`
   - The prompt-cache anchor prefix of `AGENTS.md` (Sections `0` through `1.1`, ending before `## 2. RECOMMENDED`).
3. **Explicit editable `SurfaceSpec` with omitted-is-inherited semantics.** Reading a surface overlay preserves unmodified base files verbatim. Every write or validation rejects path traversal (`..`), absolute paths, Windows drive prefixes, NUL bytes, and edits targeting immutable paths.
4. **Always-on budget, skill autotrigger and script closure.** Always-on prompt files must remain within `always_on_max` characters. Every skill Markdown file under `skill_roots` must declare YAML frontmatter containing non-empty `name` and `description` fields and appear verbatim as a trigger reference in the always-on text. Every referenced script path under `script_roots` or `tools/` must resolve inside the candidate tree.
5. **Run identity, scrubbing and anti-leak defaults.** Content identity uses full SHA-256 over tree bytes, task inputs, and policy hash with cross-OS locking (`fcntl` on POSIX, `msvcrt` on Windows). Subprocesses strip credentials by default via `env_scrubber`, and proposer contexts fail closed under `leak_tripwire` for answer-key filenames, grader-verdict markers, ADR-0084 canary patterns, and prohibited measurement terms (`benchmark`, `evaluation`, `grader`, `rubric`, `score`).
6. **Human-gated rollback.** v8.1.0 exposes strictly read-only `qa harness inspect` and `qa harness validate` routes with zero LLM token spend. To roll back, leave `tools/harness/` unused (or set `SYNAPSE_HARNESS_EVOLVE=0` in later releases) and retain the static v8.0.0 harness unchanged.

## Consequences

Any candidate harness edit violating immutable gates, prompt caps, trigger hygiene, script closure, or anti-leak invariants fails closed with actionable diagnostics before execution. Existing v8.0.0 release gates and core runtime files remain untouched.
