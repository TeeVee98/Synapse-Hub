<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
-->

# Global Knowledge Network Guide (v9.1.0)

[Vietnamese guide](GLOBAL_KNOWLEDGE_NETWORK.vi.md) | [Harness Evolution](HARNESS_EVOLUTION.en.md) | [ADR-0088](../adr/ADR-0088-global-knowledge-network.md)

The Global Knowledge Network exchanges bounded, schema-checked QA lesson patterns through GitHub without requiring a new always-on backend service. By default, every installation stays in **`Private`** mode using `LocalProvider` with zero GitHub requests.

## 1. Modes and permissions

- **`Private` (default):** Active on install, upgrade, missing/invalid settings, opt-out, or legacy paths. Only offline `status`, `preview`, `withdraw` instructions, and `disable` operate.
- **`Organization`:** Opt-in against a distinct private repository owned by your organization. Exact repository ID, owner, and private visibility are verified before access; never falls back to a public fork.
- **`Community`:** Opt-in download of signed domain packs (no write credentials or `gh` required for public reads). Every contribution requires a separate interactive `ContributionGrant` bound to exact card bytes, account, visibility, and 10-minute expiry.

## 2. Client commands (`qa network`)

```sh
synapse-hub qa network status --json
synapse-hub qa network preview --domain web_pom --trigger after_list_refresh --check repeat_permission_check --expected forbidden_action_stays_denied --json
synapse-hub qa network subscribe --audience community --domain web_pom --json
synapse-hub qa network withdraw --receipt RECEIPT_ID --json
synapse-hub qa network disable --json
```

Use `gh auth login` (or host credential manager tokens) only when interacting with private repositories or submitting an explicitly approved contribution PR. Consent receipts are stored strictly outside the active repository root.

## 3. Visibility, opt-out, and recall limits

- **Public fork exposure:** Pushing a card branch to a public fork exposes the card and Git attribution immediately before PR review.
- **Opt-out:** Run `synapse-hub qa network disable --json` to block future network calls immediately and invalidate quarantined leases without sending a final ping.
- **Recall limits:** Withdrawal closes unmerged PRs or triggers a higher signed revocation sequence for merged cards. Recall removes items from future releases and local lookups, **but cannot erase existing forks, clones, caches, or prior downloads**. Use a private maintainer incident channel rather than posting sensitive data in public issues.

## 4. Separate knowledge-repository bootstrap runbook

Do **not** create or configure a live repository during installation. Maintainers bootstrapping a dedicated repository (provisionally `TeeVee98/Synapse-Knowledge`) separately copy the inert Hub templates:

1. Copy [validate.yml](../../templates/knowledge_repo/validate.yml) and [release.yml](../../templates/knowledge_repo/release.yml) into the target repository's `.github/workflows/`. Both use SHA-pinned Actions, `persist-credentials: false`, zero contributor code execution, and zero Hub npm publishing.
2. Add `CODEOWNERS` protecting `templates/`, `registry/revoked.json`, and `.github/workflows/`, and require independent maintainer review plus the trusted default-branch validation check on every PR.
3. Configure a protected release environment (`knowledge-release-approval`) holding the Ed25519 signing key out of band; rotate pinned `key_id` public keys via `tools/network_signature.js` and respect GitHub API rate limits and Actions quotas.
4. Keep `tools/hub/` excluded from client npm installs; clients depend only on `tools/network_signature.js` and verify signed manifests offline before placing cards into quarantine (`unverified`) pending local 24-hour-leased Tier-1 verification.

## 5. Private-plan constraints and interrupted-draft / compromise recovery

- **Private-plan defaults and constraints:** In `Private` mode no network requests are issued, no GitHub repository is auto-created or published to, and all consent receipts and quarantine files stay isolated outside the active repository root. In `Organization` mode, private repositories remain subject to GitHub plan/Actions quotas and must never fall back to a public fork.
- **Interrupted-draft recovery:** If a contribution `submit` times out after creating a branch or PR, the durable pending receipt (`submit-*.json`) is preserved; delete any abandoned temporary branch if no PR was opened, or re-run the same command to reconcile the existing PR instead of creating duplicates, then run a fresh `preview` and obtain a new 10-minute `ContributionGrant` when re-submitting.
- **Suspected key or data compromise:** Run `synapse-hub qa network disable --json` immediately, revoke the affected public key in the pinned `key_id` list, bump the signed revocation sequence with an out-of-band rotated Ed25519 key, clear or quarantine local inbox state, and audit prior PRs or releases before re-enabling.
