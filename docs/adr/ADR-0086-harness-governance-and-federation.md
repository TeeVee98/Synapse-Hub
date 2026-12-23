<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
-->

# ADR-0086: Harness Governance, Human-Gated Promotion, and Anonymized Federation

- **Status:** Accepted (v9.0.0 local verification; production release remains human-gated)
- **Date:** 2026-12-23
- **Deciders:** Synapse Hub Maintainers (`Thế Vị (@TeeVee98)`)
- **Related:** [ADR-0085](ADR-0085-recursive-harness-evolution-boundaries.md), [ADR-0084](ADR-0084-case-evidence-and-release-decisions.md), [ADR-0087](ADR-0087-guided-qa.md)

## Context

`v8.1.0` through `v8.3.0` established editable harness surfaces, leak tripwires, sandboxed `Propose-Probe-Compose` evolution, Two-Tier selection, and a TTL-bounded causal experience library. Before any evolved harness diff can reach a release branch or share lessons across project spokes, governance must enforce:

1. **Observability without side effects:** Health telemetry must expose stagnation (`KEEP_BASE` rate), stage fallbacks, diversity (`mean_line_jaccard`), `confounded` archive ratio, USD/token drift, and `k=1` repeat-run noise floors without mutating project state.
2. **Human-gated promotion:** Evolved diffs may only be packaged as HMAC-signed draft bundles bound to `candidate_digest`, `policy_hash`, and verification receipts—never auto-merged to `main`, never touching CI workflows or immutable core files, and never auto-enabling hooks or plugins.
3. **Anonymized, non-executable federation:** Cross-spoke sharing is strictly opt-in, scrubs absolute paths, credentials, and ADR-0084 canary patterns, rejects any executable script/plugin/hook import, and quarantines imported lessons as `unverified` until re-verified locally by Tier-1 gates.
4. **Noise-floor pilot gating:** Default enablement stays on `HOLD` unless a held-out evaluation covering `>= 30` independent tasks across `web_pom`, `api_contract`, and `flaky_triage` exceeds the `k=1` noise floor with zero fake-pass regressions.

## Decision

1. Extend `tools/hub/harness_sentinel.py` from 6 steps to 7 by adding read-only Step 7 (`Recursive Harness Evolution Health`) and typed frozen `SentinelHealth`, while keeping all legacy 6-step keys backward compatible.
2. Introduce `tools/harness/promotion_bridge.py` to emit HMAC-SHA256 signed draft-only `PromotionDraft` bundles reusing `heal_pr_automator` draft formatting conventions with stale-source rejection and idempotent deduplication.
3. Consume `PromotionDraft` read-only inside `tools/orchestration/qa_policy.py::evaluate_promotion` and `/ship` (`tools/orchestration/workflow_cli.py`), blocking with zero publish or cleanup side effects on any tampered HMAC, stale digest, policy mismatch, executable plugin/hook draft, or missing human release-owner approval.
4. Introduce `tools/harness/federation.py` reusing `FederatedKnowledgeLake` for opt-in anonymized bundles with zero executable imports and `unverified` quarantine on import.
5. Introduce `tools/report/harness_pilot.py` enforcing the `>= 30`-task, 3-domain, zero-fake-pass, above-`k=1`-noise-floor gate before recommending default enablement.

## Consequences

- **Positive:** Prevents silent self-modification, unreviewed plugin execution, noisy promotion claims, and cross-project canary leaks while keeping offline defaults deterministic and zero-token.
- **Negative / Trade-offs:** Requires explicit HMAC keys and human sign-off for any promotion through `/ship`, and adds one Step 7 entry to `HarnessSentinel.run_full_audit()`.
- **Rollback:** Set `SYNAPSE_HARNESS_EVOLVE=0`, freeze `promotion_bridge`, revoke bundles issued under prior `policy_hash`, and retain read-only audit trails.
