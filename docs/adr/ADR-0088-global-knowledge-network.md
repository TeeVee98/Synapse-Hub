<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
-->

# ADR-0088: Global Knowledge Network (GitHub-First Architecture)

- **Status:** Accepted for local implementation (v9.1.0; live repositories and participation remain `HOLD`)
- **Date:** 2026-12-23
- **Deciders:** Synapse Hub Maintainers (`Thế Vị (@TeeVee98)`)
- **Related:** [ADR-0084](ADR-0084-case-evidence-and-release-decisions.md), [ADR-0085](ADR-0085-recursive-harness-evolution-boundaries.md), [ADR-0086](ADR-0086-harness-governance-and-federation.md)

## Context

After `v9.0.0` delivered governed promotion and offline anonymized federation (`M76`), teams need a controlled way to exchange verified, minimal QA lesson patterns without running an always-on backend service or exposing raw project histories.

## Decision

1. **GitHub-first, zero new always-on backend:** Ship only `LocalProvider` (default) and `GitHubProvider` in runtime. Dedicated knowledge repositories (provisionally `TeeVee98/Synapse-Knowledge` for Community, separate private repositories for Organization) host card-only PRs, SHA-pinned Actions checks, and Ed25519-signed GitHub Releases. Defer self-hosted providers until justified by data residency or sustained throughput limits.
2. **Private by default:** Install, upgrade, missing settings, invalid configuration, opt-out, and legacy paths always resolve to `Private` using `LocalProvider` with zero GitHub requests. Receive and contribute permissions are independent grants.
3. **Closed schema and explicit disclosure consent:** Only canonical bounded `LessonCard` tuples from a versioned catalog (`<= 4096` bytes, no extra/nested fields, no duplicate JSON keys, no protected markers) may be previewed or submitted. Every contribution requires exact disclosure preview and an interactive, digest-bound `ContributionGrant` stored outside the active repository.
4. **Independent trust roots and local proof:** Release manifests and cumulative revocations are verified with Node `crypto` Ed25519 pinned public keys (`tools/network_signature.js`). Downloaded packs enter quarantine (`unverified`) and require local Tier-1 verification with a 24-hour lease and live revocation/expiry checks before use.
5. **No repository creation or implicit activation:** This ADR does not authorize creating remote repositories, opening public PRs, publishing releases, or opting users in automatically.

## Consequences

- **Positive:** Zero new server infrastructure or secrets on clients for public reads; strong repository isolation, replay defense, and revocation tracking.
- **Negative / Trade-offs:** Unmapped observations stay local; GitHub recall cannot erase existing forks, clones, or historical downloads.
- **Rollback:** Run `qa network disable`, pause PR submissions/releases, rotate compromised signing keys out of band, publish a higher signed revocation sequence, and continue offline with `LocalProvider`.
