<!-- SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved. -->
<!-- SPDX-License-Identifier: MIT -->

# GitHub Actions schedules and manual runs

Use **Actions → Run workflow** on the destination workflow. Update external scripts that dispatch a retired filename. Each example below uses the new input names.

| Previous file | Current file | Manual selection | Automatic trigger |
| --- | --- | --- | --- |
| `publish_npm.yml` | [release.yml](workflows/release.yml) | `mode=npm` for npm and GitHub Packages | Full release on a `v*` tag push |
| `publish_pypi.yml` | [release.yml](workflows/release.yml) | `mode=pypi` | Full release on a `v*` tag push |
| `publish_vscode.yml` | [release.yml](workflows/release.yml) | `mode=vscode` | Full release on a `v*` tag push |
| `release_please.yml` | [release.yml](workflows/release.yml) | `mode=release-pr` prepares a changelog PR | Manual only |
| `nightly-mutation.yml` | [nightly_evolution.yml](workflows/nightly_evolution.yml) | `task=mutation` | Daily at 02:00 UTC |
| `monthly_skill_canary.yml` | [weekly_qa_radar.yml](workflows/weekly_qa_radar.yml) | `task=canary` | First day of each month at 04:00 UTC |
| `npm_footprint_benchmark.yml` | [ci_quality_gates.yml](workflows/ci_quality_gates.yml) | `benchmark_only=true`, optional `runs=15` | PRs touching package inputs on any base branch |
| `macos_capacity_recovery.yml` | [ci_auto_heal.yml](workflows/ci_auto_heal.yml) | Automatic inspection only | Failed first push run on the current main commit |
| `release_recovery.yml` | [ci_auto_heal.yml](workflows/ci_auto_heal.yml) | Automatic retry only | Failed first release tag push with an eligible setup error |
| `lint_corpus.yml` | [weekly_qa_radar.yml](workflows/weekly_qa_radar.yml) | `task=lint-corpus` | Mondays at 04:17 UTC when `LINT_CORPUS_READY=true` |
| `qa_distributed_acceptance.yml` | [ci_quality_gates.yml](workflows/ci_quality_gates.yml) | `distributed_proof=true`, `release_candidate=false` | Manual dispatch only |

## Release safeguards

- A tag push verifies once and fans out to the original publishers. Keep `release.yml` as the trusted publishing identity for npm, PyPI and Marketplace. Select a ref that contains the new workflow when dispatching manually.
- Manual `release`, `npm`, `pypi` and `vscode` runs default to verification. Set `publish=true` to publish. With `mode=release` this enables the binary build and GHCR push. The remaining full-release publishers require a `v*` tag. For a standalone binary build use [build_binaries.yml](workflows/build_binaries.yml).
- With `mode=release-pr`, Release Please may write a PR regardless of the publish checkbox. It skips GitHub Release creation.
- The release job in [CI / Failure Recovery](workflows/ci_auto_heal.yml) only considers tag pushes. Keep the workflow, job and publish step names aligned with `scripts/release_recovery.py`.

## Scheduled checks and CI

The other defaults are `task=evolution` at midnight UTC and `task=radar` on Monday at 02:00 UTC. Radar retains `dry_run` and `autonomy_mode`. Mutation and canary run with read access.

The quality suites still run on PRs targeting main, pushes to main or develop, and normal manual runs. Other PRs run a scope check to decide whether the benchmark applies. An explicit `release_candidate=true` takes precedence over `benchmark_only`. The required `validate-skills` check stays in [validate_skills.yml](workflows/validate_skills.yml).

The optional Rust/PyO3 build and differential parity benchmark (`native-accel-benchmark`) also lives inside [ci_quality_gates.yml](workflows/ci_quality_gates.yml). It runs on PRs touching `native/` or `native_accel` files, or manually via `native_accel=true`.

## Failure recovery

[Quality Gates](workflows/ci_quality_gates.yml) and [Release](workflows/release.yml) each have a final `request-recovery` job. Keep its `needs` list in sync with all other jobs. A successful or cancelled run skips this job and creates no separate recovery run. Only an eligible failure dispatches [Failure Recovery](workflows/ci_auto_heal.yml) on `main`. The dispatcher has Actions write access and never checks out source code.

The read-only resolver waits for the originating attempt to finish and validates it against GitHub. It routes same-repository CI failures to patch analysis, first main push failures to macOS inspection, and first stable tag push failures to the release setup check. For manual CI analysis select `main`, supply a failed `run_id`, leave `source_attempt` empty and select `dry_run` to suppress publication.

The macOS retry remains disabled unless `MACOS_CAPACITY_RECOVERY=true`. Only one eligible ARM job may be retried. The manual auto-heal inputs `run_id` and `dry_run` control the patch workflow separately.

## Dependency checks and security

[CI / Skills & Tests](workflows/validate_skills.yml) checks dependency pins once per commit before starting the matrix. Every runner still installs with `--require-hashes`. For main pushes and PRs targeting main, the required `validate-skills` check includes [Security / Audit](workflows/security_audit.yml), which runs the fast gates and uploads SARIF. Develop and manual validation run the fast gates in the static job. The standalone Monday and manual security audits still check the lockfile and run all security steps.

## Distributed execution proof

On a trusted revision, dispatch **CI / Quality Gates** with `distributed_proof=true` and `release_candidate=false`.
The three additional jobs run only on explicit dispatch. They prepare a signed
40-file pytest fixture, run two isolated Ubuntu slots and compare all 80
parameterized attempts with a serial reference. The verifier also withholds one
delivery and requires a blocked verdict. It checks distinct VM boot IDs, checkout
bytes, revision, dependency lock and installed package versions.

The handoff contains a disposable fixture key. Never use project credentials.
Artifacts expire after one day. Read `proof.json` in the shadow-proof artifact.
For an expired lease or a missing delivery, rerun all jobs together. A successful
proof covers correctness only. It neither measures release throughput nor changes
M23S. Recovery automation stays off on this diagnostic dispatch.
