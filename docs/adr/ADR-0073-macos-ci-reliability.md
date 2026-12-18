<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
-->

# ADR-0073 | Separate macOS capacity and test latency

Accepted for standard runners. CI maintainers own triage and rollback. Repository owners approve spending.

## Evidence and decision

Quality runs 50086259519 and 50075587428 needed three attempts for ARM. Build 50075591563 needed two. Five unassigned jobs ended after 901 seconds each with zero steps. Longer execution limits cannot allocate hardware. In Intel job 154420471613 a normalizer took 143.57 ms against 100 ms. Setup exceeded 30 seconds on the next attempt. The third passed in 303.69 seconds. This sample cannot establish a failure rate or prove CPU contention.

Keep the two latency-sensitive suites serial on shard 1. Exclude all six serial files from both parallel shards. Compare collected node IDs including duplicates. Preserve the test budgets. Use the seven-day JUnit artifacts to compare cold and warm trials of auto and two workers on matching Intel hosts before changing concurrency. Keep auto unless two improves latency within 30 minutes without more failures. Native ARM acceptance and native binary checks remain mandatory.

## Triage

Set RUN_ID, N and JOB_ID from the failed attempt. Verify head_sha against the intended commit. Inspect all pages.

```sh
repo=repos/TeeVee98/Synapse-Hub
gh api "$repo/actions/runs/$RUN_ID" --jq '{head_sha,run_attempt,conclusion}'
gh api --paginate "$repo/actions/runs/$RUN_ID/attempts/$N/jobs" --jq '.jobs[] | {id,name,runner_name,started_at,steps,conclusion}'
gh api --paginate "$repo/check-runs/$JOB_ID/annotations" --jq '.[].message'
```

A cancelled job with an empty runner name, no steps and explicit hosted acquisition failure is capacity loss. Exclude user cancellations and superseded attempts. Investigate process_timeout, assertion and timed_out in test logs. Treat missing evidence as unknown. Never replay these automatically. If isolated capacity loss is confirmed on current main and automation is disabled, use GitHub Actions to rerun only that job with its dependents. Check for an intervening attempt first.

## Rollout and rollback

Both repository variables default off. Inspect the read-only result first. MACOS_CAPACITY_RECOVERY=true allows one retry of an isolated ARM acquisition failure on the first failed quality push to current main. The dependent DoD failure is allowed. A second capacity loss requires human review. No PR, release or binary replay.

Measure 20 eligible main pushes before and after the change. Count distinct first attempts per lane, exclusions, capacity misses, reruns per SHA, billed minutes, median and p95 time to first step and execution p95 per shard. Deduplicate copied jobs using original timestamps and steps. Require 19/20 first-attempt successes per lane, no repeat latency failures, no missing tests or false passes.

After two ARM misses in ten runs, verify GitHub-hosted macos-latest-xlarge eligibility and pricing. The extra spending ceiling is zero until the owner approves a pilot budget. MACOS_ARM_XLARGE=true changes only main push acceptance and trusted version tag ARM builds. Keep native architecture checks and attestations. Disable either switch by removing it or setting false. Stop on budget overrun, missing evidence or more than 10% p95 execution regression. Revert the isolation change with its contract tests if required and verify collection parity again.
