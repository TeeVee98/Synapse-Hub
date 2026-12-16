<!-- closure-id: 08a6799d7361a5b618d0bfc9882170a6d84a7d63ed454bebe9311fef2ef98159 -->
<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
-->

# ADR-0063: Verified releases and Docker runtime isolation

- **Status:** Accepted (DoD Certified)
- **Date:** 2026-12-13
- **Source Plan:** `release-and-runtime-closure.md`

## Context

Release tools have a separate dependency graph from the packages shipped to users.
A registry tag can point to a different image after publication. QA commands need
scratch space for generated tests and reports, while the source checkout must
remain protected from unintended changes.

## Decision

- Install VSCE with the release-only npm lockfile and PyInstaller with the
  platform-specific hashes in the Python lock. Keep both outside product dependencies.
- Publish the tested npm archive only after checking its SHA-256 digest. Require
  OIDC for both release and recovery workflows. A missing identity or a failed
  publish stops the job.
- Check the SPDX package inventory and BuildKit provenance, then attest the
  pushed GHCR digest. The release smoke test and
  [consumer script](../../scripts/run-verified-release.sh) require GitHub
  attestation verification for the repository, Docker workflow, source tag and
  SLSA predicate before running the image by digest.
- Disable networking by default. The CLI grants network access and a writable
  output directory independently. The solo backend writes to a disposable copy.
  Both Docker runners bound execution time and clean up timed-out containers.
- Run all five Compose services with a read-only root and input, no external
  network, no capabilities and no privilege escalation. Each service has
  2 CPUs, 2 GiB of memory, 256 processes and a 30-minute timeout. Staging uses
  a 768 MiB temporary filesystem and /tmp has a separate 128 MiB limit.

## Consequences

The image can exist in GHCR before signing succeeds. Consumers must reject a
missing or mismatched attestation. The GitHub release waits for the smoke test.
Configure npm trusted publishing for each workflow used by maintainers.

Prepare the input and report directories before starting Compose. Use
`SYNAPSE_TARGET_DIR` and `SYNAPSE_REPORTS_DIR` to override their paths. Only
reports persist, and UID 10001 needs write access there. Larger projects must
fit the staging budget or run on a separately provisioned runner.

## Verification

Run `python -m pytest tests/general/test_release_tool_pins.py tests/general/test_docker_integration.py tests/orchestration/test_docker_sandbox_runner.py tests/core/test_agent_runner.py`
with a Docker daemon for the live cases. Registry fixtures check the signed
success path. A real release still requires the registry and identity checks
in [the release workflow](../../.github/workflows/release.yml).
