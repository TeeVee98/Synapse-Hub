<!-- SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98)
SPDX-License-Identifier: MIT -->
<!-- closure-id: 6f18491b3a9f8138372ee3276c31258c3af8606b4d4b15a51d96990a5620c7a5 -->
# ADR-0069: Pinned policy inheritance and isolated CI evidence

- **Status:** Accepted for pilot
- **Date:** 2026-12-13

Extends ADR-0037, ADR-0051 and ADR-0065. See the [operator guide](../enterprise-governance.md)
for staged rollout, evidence requirements and rollback.

The QA lead publishes immutable JSON. A protected job supplies the chain digest independently.
Python and native Node resolve the same bounded inputs offline and reject weaker child rules.
Standalone clients retain existing configuration semantics.

A trusted writer owns one persistent SQLite database per provider and repository.
Evaluate independent runs across PRs, retain retries only as corroboration and require
a tracked incident before routing an exact pytest ID into a separate required lane.
Keep existing local telemetry and scoring intact. Never execute PR code in the writer.

This avoids trusting ephemeral caches or deploying a shared service. Move to a transactional
service if independent writer hosts are required. On failure disable isolation, restore
the last approved pack and pin together, and require full test coverage.
