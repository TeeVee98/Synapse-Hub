<!-- SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98)
SPDX-License-Identifier: MIT -->
# ADR-0068 — Pinned policy inheritance and isolated CI evidence

Proposed for pilot. Extends ADR-0037, ADR-0051 and ADR-0065.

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
