<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
-->

# Editable Harness Surface and Anti-Leak Guide (v8.1.0)

[Vietnamese guide](HARNESS_EVOLUTION.vi.md) | [QA workflow](QA_WORKFLOW.en.md) | [ADR-0085](../adr/ADR-0085-recursive-harness-evolution-boundaries.md)

Use `qa harness inspect` and `qa harness validate` to audit editable harness files, verify immutable core exclusions, compute full SHA-256 run identities, and scan for grader-verdict or canary leaks with zero LLM token spend and zero file writes.

## 1. Immutable core exclusions

Under [ADR-0085](../adr/ADR-0085-recursive-harness-evolution-boundaries.md), candidate edits are hard-rejected if they modify:

- `tools/core/author_integrity.py`
- `tools/core/verify_all.py`
- `tools/orchestration/qa_policy.py`
- The immutable anchor prefix of `AGENTS.md` (Sections `0` through `1.1`, before `## 2. RECOMMENDED`).

Clean-room rules also prohibit Apache-2.0 verbatim copying, `third_party/` vendoring, and permission or sandbox bypass flags (`--dangerously-*`, `--no-sandbox`, `--disable-sandbox`, `--allow-unrestricted`).

## 2. Surface validation, run identity, and credential scrubbing

- **`SurfaceSpec` (`tools/harness/surface.py`):** Omitted files inherit from the base tree verbatim. `validate_surface` rejects path traversal (`..`), absolute paths, drive letters, NUL bytes, oversized always-on prompts (`always_on_max`), skills missing YAML frontmatter (`name`, `description`) or verbatim always-on triggers, and missing referenced script paths. `diversity()` computes pairwise mean line-Jaccard distance.
- **Run identity & locking (`tools/harness/runmark.py`):** `compute_run_identity` computes full 64-hex SHA-256 digests covering harness bytes, task inputs, and `policy_hash`. `write_runmark` writes atomic completion markers under a portable exclusive lock (`fcntl` on POSIX, `msvcrt` on Windows). Any changed byte, input, policy hash, or corrupt marker invalidates reuse.
- **Credential scrubbing (`tools/harness/env_scrubber.py`):** `scrub_env()` strips 25 known host, cloud, GitHub, Jira, Slack, AI-provider, and Synapse signing credentials (plus secret-named variables) by default unless explicitly listed in `provider_keys()`. `provision_worker_sandbox()` creates isolated short-path temp, npm, and Python userbase directories within the AF_UNIX socket ceiling without altering `HOME` or `USERPROFILE`.
- **Leak tripwire (`tools/harness/leak_tripwire.py`):** `scan_tree_for_leaks` fails closed on forbidden filenames (`RUBRICS.json`, `*answer_key*`, `*grader*`, `*ground_truth*`, `*gold_patch*`, `*expected_verdict*`, `*scorecard*`), body grader-verdict markers (`pass_rate`, `grader_verdict`, `rubric_score`), ADR-0084 canary patterns, and prohibited proposer prompt words (`benchmark`, `evaluation`, `grader`, `rubric`, `score`). Mode `names` withholds file bodies while still rejecting forbidden filenames.

## 3. CLI examples

```sh
synapse-hub qa harness inspect --json
synapse-hub qa harness validate --json
```

Pass `--surface-root <rel-dir>` to inspect a project-relative subdirectory, `--policy-hash <hash>` to bind an explicit policy version, or `--mode names` to check deliverable filenames without reading body contents.

## 4. Rejected leak case

If a workspace contains `RUBRICS.json` or body text matching `pass_rate = 1.0`, running:

```sh
synapse-hub qa harness validate --json
```

returns exit code `2` with `"valid": false`, `"leak_verdict": {"clean": false, ...}`, and actionable `path:line:col:rule` diagnostics. No files are modified or created under `.synapse/`.

## 5. Recovery and rollback

Remove or quarantine the offending leaked file outside the editable surface, restore any modified immutable file from version control, and re-run `synapse-hub qa harness validate --json`. To roll back v8.1.0 harness tooling completely, keep `tools/harness/` unused (and set `SYNAPSE_HARNESS_EVOLVE=0` in later releases) while retaining the static v8.0.0 harness unchanged.

## 6. Propose-Probe-Compose and Two-Tier Selection (v8.2.0)

Run deterministic, zero-token dry-run evolution across orthogonal `INV` and `DOM` proposers inside isolated short-path sandboxes:

```sh
synapse-hub qa harness evolve --dry-run --k 1 --json
```

- **Budget ledger (`R=4k`, `P=3k`):** Every replica runs 4 probe rollouts (`base`, `inv`, `dom`, `compose`) and 3 proposer sessions (`inv`, `dom`, `compose`) with duplicate-label refusal, order-independent records, token ceilings (with `--max-cost-usd` acting as an advisory spend cap alongside the deterministic token budget), and early stop on repeated `KEEP_BASE` outcomes.
- **Retry preservation:** When a proposal mixes valid on-surface edits with an immutable or off-surface violation, the invalid edit is rejected and valid on-surface edits are preserved into the single retry rather than reset to `base`.
- **Opt-in live gate:** Live model-backed evolution is disabled by default and fails closed unless BOTH `--live` and `SYNAPSE_HARNESS_EVOLVE=1` are explicitly supplied (together with a configured provider adapter). Example:

```sh
SYNAPSE_HARNESS_EVOLVE=1 synapse-hub qa harness evolve --live --k 1 --max-cost-usd 0.50 --json
```

- **Packaging scope:** `tools/harness/` ships inside full Hub checkouts and Python wheel source trees; standalone lightweight npm client packages omit Hub-only harness evolution runners unless explicitly bundled.
- **Two-Tier deterministic-first selection:** Tier 1 rejects any candidate failing `verify_all`, `pytest`, or `micro_mutator >= 80%`. Timeouts and judge errors stay `None` (unscored) and are never coerced to pass or `0.0`. `base` remains in the pool and wins whenever a candidate drops mutation sensitivity below `80%` (mutation-vetoed case). Tier 2 performs seeded blind anonymized tie-breaking (`A..Z`).
- **Rollback:** Set `SYNAPSE_HARNESS_EVOLVE=0`, avoid `--live`, discard draft worktrees, and remain on the static v8.0.0 harness.

## 7. Causal Experience Library and Reporting (v8.3.0)

Use typed domain prompt packs, causal attribution, and TTL-bounded prefix-safe retrieval to keep future runs grounded without poisoning proposer context:

```sh
synapse-hub qa harness library --library-action list --json
synapse-hub qa harness library --library-action replay --json
synapse-hub qa harness report --json
```

- **Five QA domain prompt packs (`tools/harness/prompt_packs.py`):** Frozen ASCII practitioner packs cover `web_pom`, `api_contract`, `flaky_triage`, `manual_rbt`, and `security_dast`, anchored to `AGENTS.md §0-§1.1` and validated through `leak_tripwire` against prohibited measurement terms.
- **Causal verdicts and `confounded` exclusion (`tools/harness/causal_reflector.py`):** Every candidate edit is diffed against `base` (including rejected candidates) and tagged `helped`, `hurt`, `no observed effect`, or `confounded`. Multi-component edits without isolated execution proof are forced to `confounded` even if adopted (`adopted` is not causal proof). Unscored `None` outcomes yield `NO_ENTRY`.
- **Anti-poisoning, TTL, and Gate 9 collision guard (`tools/harness/experience_library.py`):** Admitted entries are stored per topology (`agg`/`seq`) under `.synapse/runtime/harness_library/` as `entries.json`, `INDEX.md`, `EXPERIENCE.md`, and `components/<domain>/<entry_id>.md`. Only verifier-backed non-`confounded` lessons passing `leak_tripwire`, sensitive-pattern checks, surface scoping, `4096`-byte bounds, and Gate 9 TF-IDF collision similarity `< 0.75` are admitted. `confounded` records are archived strictly as telemetry under `telemetry/confounded.jsonl` and never injected into proposer context.
- **Prefix-safe replay (`tools/harness/loop.py`):** `replay_library_stream` reads strictly earlier entries (`task_seq < current`) per domain and keeps `agg` and `seq` stores isolated, guaranteeing `leaked_future == 0` and deterministic `INDEX.md` digests across repeated runs.
- **Diagnostics, pruning, and quarantine recovery:** Run `synapse-hub qa harness library --library-action prune --json` to enforce the `90`-day TTL and `2048`-entry cap and remove stale component files. If poisoned or sensitive entries are suspected, quarantine or delete `.synapse/runtime/harness_library/` and re-run `qa harness validate --json`.
- **Report interpretation (`qa harness report`):** Reports `k1_noise_floor_pt` (requires `>= 2` scored `k=1` deltas; otherwise `None`), `fell_back`, `KEEP_BASE`, `unscored_none_count` (never coercing `None` to `0.0`), and `mixed_unit_warnings` when proportion (`0..1`) and percentage-point (`> 1`) deltas are mixed. MCP tools remain strictly read-only.

## 8. Governed Promotion, Federation, Pilot Gate, and Step 7 Sentinel (v9.0.0)

```sh
synapse-hub qa harness promote --input candidate.json --json
synapse-hub qa harness federate --input bundle.json --json
synapse-hub qa harness pilot --input pilot_manifest.json --json
```

- **Promotion (`qa harness promote`):** Validates a signed `PromotionDraft` (`draft_only=true` by default). Passing `--promotion-draft` to `/ship` (`workflow_cli.py`) verifies the HMAC signature read-only and never auto-merges.
- **Federation (`qa harness federate`):** Sanitizes shared lesson bundles, quarantines inbound entries, rejects executable or hook paths and immutable core edits, and persists quarantine records locally without injecting untrusted text into proposer prompts.
- **Pilot gate (`qa harness pilot`):** Evaluates held-out evidence across `web_pom`, `api_contract`, and `flaky_triage`. Returns `HOLD` on synthetic evidence, missing domains, fake-pass regressions, or noise-floor lift; returns `ALLOW` (exit `0`) only when all criteria pass.
- **Step 7 Harness Sentinel (`tools/hub/harness_sentinel.py`):** Enforces finite numeric bounds and verifies the 7-Step harness contract before promotion.
