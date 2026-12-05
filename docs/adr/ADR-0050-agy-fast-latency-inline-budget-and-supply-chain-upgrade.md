<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
-->

# ADR-0050: Latency, Inline UTF-8 Budgeting, SessionStart Snapshot, MCP Hardening, Atomic Batch Editing & Supply-Chain Integrity Upgrade

- **Status:** Accepted
- **Date:** 2026-12-05
- **Author:** Thế Vị (@TeeVee98)
- **Drivers:** Clean-room architectural upgrade of Synapse Hub v5.2.1 informed by empirical latency, KV-cache prefix alignment, and safety-pipeline findings from `agy-fast` v0.3.4.

## Context

Empirical analysis of multi-turn Antigravity coding sessions demonstrates that wall-clock latency and billable token quota are dominated by four structural bottlenecks rather than raw decoding speed:
1. **MCP disk spills (`>10 KB` UTF-8):** Unbounded MCP text responses trigger Antigravity disk spills (`output.txt`), forcing extra LLM turns (`~6-8 s` TTFT + context/cache tax).
2. **Cold-start exploration & silent rule truncation:** Fresh sessions spend turns 1-3 inspecting `git status`, layout, and scripts, while workspace rule files exceeding Antigravity's `24,000 B` cap are silently truncated at the tail.
3. **Serial tool calls & fragmented edits:** Splitting multi-hunk/multi-file edits or shell checks multiplies serial Tier-2 cloud safety reviews (`~1.1-1.5 s` each) and risks crossing the `60 s` Prompt Cache TTL.
4. **Telemetry & release supply-chain gaps:** Synapse Hub lacked an offline `transcript.jsonl` KV-cache prefix-alignment benchmark wired to `synapse.config.json::telemetry.min_kv_cache_hit_rate_pct`, and `update_sentinel.py` lacked anti-tag-hijacking commit-SHA pinning and constant-time `SHA256SUMS.txt` digest verification.

## Decision

Adopt a 6-pillar clean-room Python 3.10+ stdlib-only upgrade while preserving 100% backward compatibility with existing callers and zero external runtime dependencies:

1. **Water-Fill UTF-8 Output Budget & Hardened Spill (`tools/context/output_budget.py`, `tools/context/output_offloader.py`):**
   - Pure water-filling byte allocation (`compute_water_fill_budgets`), codepoint-safe UTF-8 head & head-tail truncation (`DEFAULT_INLINE_MAX_BYTES = 8,800`), terminal ANSI/CR spinner cleanup, benign zero-count stripping, and green build/pass folding (`fold_green_build_lines`).
   - Hardened `reserve_secure_spill` and `OutputOffloader`: POSIX `0o700`/`0o600` private permissions, `lstat` non-symlink + owner-UID + `realpath` TOCTOU guards, 2 MiB payload cap, and 20-file FIFO + 24h TTL rotation.
2. **Fail-Open `SessionStart` Snapshot & `24,000 B` Rule-Cap Ratchet (`tools/core/session_snapshot.py`, `ai-agents/hooks/session_start.py`, `tools/core/agent_hooks.py`, `tools/lint/lint_ai_docs.py`):**
   - Sub-50 ms `<= 1,500 B` workspace snapshot (`250 ms` deadline, hardened read-only git flags, `$HOME`/root safety skips, 2-level layout, detected scripts) integrated into existing `session_start.py` and `agent_hooks.py`.
   - `< 1 ms` pure-stat detector (`detect_oversized_rule_files`) and deterministic `lint_ai_docs.py::check_rule_file_byte_caps` ratchet enforcing `<= 24,000 B` on `AGENTS.md`, `CLAUDE.md`, `GEMINI.md`, and `.agent/rules/*.md`.
3. **MCP Inline Cap, Least-Privilege `--tools`, `--schema-compat=minimal` & `cwd` Guard (`tools/mcp/mcp_server.py`, `tools/mcp/synapse_meta_mcp.py`):**
   - Guarantees all MCP tool responses fit within `<= 8,800 B` UTF-8 with automatic spill footers on truncation.
   - Adds `--tools` / `SYNAPSE_MCP_TOOLS` allowlist filtering, `--schema-compat=minimal` recursive range-keyword sanitization preserving properties named `pattern`, and non-workspace `cwd` rejection (`/` and `$HOME`).
4. **Atomic Multi-Hunk Batch Editor & Head-Tail `ActionBundler` (`tools/runtime/batch_editor.py`, `tools/runtime/action_bundler.py`):**
   - Up to 50 files per call, atomic all-or-nothing or `best_effort` per-file atomic commit, strict `cwd`/`.git`/symlink containment, CRLF & permission preservation, `<= 50`-line unique drift recovery, whitespace/tab-vs-space diagnostics, compact `+-2` diff, inline `verify`, and allowlisted read-only `git` flag validation.
5. **Offline Transcript Benchmark & Prefix-Alignment Gate (`tools/context/transcript_benchmark.py`):**
   - 100% offline local `transcript.jsonl` analyzer and Before/After A/B comparator calculating turns per 10 logical actions, TTFT P50/P90, continuous prefix alignment (`sum(cache_read_tokens) / sum(prev_total_ctx)`), `>60s` miss rate, disk spills, and `--gate` enforcement.
6. **Anti-Tag-Hijacking & Constant-Time `SHA256SUMS.txt` Verification (`tools/lint/update_sentinel.py`):**
   - Enforces immutable `known_tag_commits` tag-to-commit-SHA pinning, constant-time `hmac.compare_digest` verification of `SHA256SUMS.txt` with traversal guards, and fail-closed `SYNAPSE_REQUIRE_CHECKSUMS=1` opt-in.

## Consequences

- **Positive:** Zero third-party dependencies added; eliminates MCP `output.txt` disk spills; protects `AGENTS.md`/`CLAUDE.md` from silent 24 KB truncation; reduces cold-start turns and serial tool review tax; enables empirical offline KV-cache benchmarking; hardens self-updates against tag hijacking and tampered release artifacts.
- **Trade-offs:** Default `ActionBundler` passing commands preserve legacy `1500`/`500` char caps for backward compatibility while failed commands or explicit budgets use head-tail folding; `SessionStart` omits snapshots on empty directories so zero-noise client tests remain untouched.
