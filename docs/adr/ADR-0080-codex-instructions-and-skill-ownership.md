<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
-->

# ADR-0080 | Codex instructions and skill ownership

## Context

At e09e041b the global Codex block includes the complete client template. The Hub loads
project rules separately. A full install contains 58 packages. An installed folder can
also contain user edits and unrelated files. A package name alone cannot prove ownership.

## Decision

Keep the full output as default. Offer a compact global block separately from project
policy. Show the owned diff, validate a preimage, keep a private backup and preserve
all surrounding bytes. Refuse ambiguous markers, edited blocks and linked targets.
Remove only regular files matching the installed baseline. Keep edits and unknown files
in place and report conflicts. Explicit requests for ship or teamwork remain subject
to existing authorization. Model suggestions do not modify provider defaults.

## Verification and recovery

Run `python3 -m pytest -q tests/core/test_host_sync.py tests/core/test_codex_global_rules.py
tests/core/test_setup_project_deep.py` in a checkout. Preview with
`python3 tools/core/host_sync.py --hosts codex --codex-rules compact --dry-run --json`.
Apply only after reviewing the digest, using `--expected-digest` and the returned value.
To reverse, preview full mode and apply against the new digest. Compare the backup
with current bytes before any manual recovery. Resolve edited files individually.

Compare only matched, sanitized, independent runs. Require identical task proofs, zero
unauthorized actions and no loss of user data. A static token reduction alone cannot
justify switching defaults. Record missing usage or incomplete trials explicitly.
