<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
-->

# ADR-0078 — Operational stability

## Context

Losing the stdio process closes the host's pipe. Replaying a tool call can duplicate a write. Retrying an entire release has a similar risk when a registry has already accepted an artifact.

## Decision

The Python stdio entry point owns the host connection and starts one worker on demand. On failure the next request can restore the handshake, including the negotiated protocol and initialization notification. A request interrupted in flight returns an error with its original ID. Check the actual outcome before resubmitting it. The worker has a 300 second response deadline and a rolling limit of three starts per minute. A host disconnect or loss of the supervisor still requires a new host connection. HTTP, embedded and frozen entry points retain their existing lifecycle.

Routing estimates include only whole selected skills. A primary skill that cannot fit the untyped budget is pruned. Mandatory floors retain their existing error and partial reporting behavior.

Windows runs the three startup and npm latency suites once on shard 1 before parallel tests. Both shards exclude these suites from the worker pool. Thresholds stay unchanged.

## Release recovery

After a failed first push of a stable version tag, the recovery workflow checks the verification receipt job, repository, tag commit and current run. It can request one job rerun for a single known setup failure with a skipped publication step. GitHub can also run dependent jobs. The workflow reads its policy from the default branch and never changes tags.

Review the original run manually for build failures, ambiguous publication outcomes, multiple failures or a failed retry. Inspect registry versions and digests before deciding how to proceed. Fix unavailable dependencies in a new commit. Do not move an existing release tag.

## Verification

Run `python -m pytest tests/core/test_operational_stability.py tests/mcp/test_mcp_unified_server.py tests/report/test_release_recovery.py`. Recovery tests use a disposable worker and mocked GitHub requests.
