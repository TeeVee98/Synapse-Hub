<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
-->

# Maintainability reassessment

Synapse Hub 5.10.0, Windows, 18 December 2026. Baseline `836150d4c768bd73f4c3cbf44f00d751540fc131`. The candidate is on `codex/maintainability-9`. [Maintainer map](../guides/maintainer-map.md) and [ADR-0074](../adr/ADR-0074-maintainability-evidence.md).

## Scorecard

**Local result: 90/100 (9.0/10), provisional.** The numerical target is met. Formal acceptance remains open. Linux and macOS CI, the independent newcomer trial and the remaining verification gaps below preclude final certification.

Each cell awards five points per verified condition. Unknown evidence earns zero. The original expert estimate of 7.2 used a different method. The release criterion requires at least 90 points, at least five per dimension and all mandatory gates.

| Dimension | Baseline | Candidate | Evidence for each half |
|---|---:|---:|---|
| Architecture | 10 | 10 | Facade and lazy import tests. Caller graph checked for new cycles. |
| Readability | 0 | 10 | Solo dispatcher fell from 644 lines to 62. Typed handlers document their responsibilities. |
| Reuse | 0 | 10 | Generated helper comparison and isolated catalog fixtures. |
| Testability | 0 | 10 | Four-scenario receipts. Strict full suite green. Every runtime mutation slice reached 80%. |
| Extensibility | 5 | 10 | Node and Python CLI contracts. HTTP and stdio MCP envelope tests. |
| Dependencies | 10 | 10 | No mandatory dependency added. Source and installed CLI checked on Windows with Python 3.10.22 and 3.12.10. |
| Diagnostics | 0 | 10 | Child errors include stream and tool. Failed host writes retry without a success stamp. |
| Complexity | 0 | 10 | Both structural targets met. |
| Portability | 0 | 5 | Windows CLI probes passed with UTF-8 mode off and on. Linux and macOS jobs remain unverified. |
| Onboarding | 0 | 5 | Guide links checked and commands reproduced in an isolated clone. Independent newcomer session unavailable. |

The baseline column is a lower bound of 25 points for demonstrated conditions under the new rubric. It does not prove a 65-point improvement. The original 7.2 estimate was a qualitative assessment.

## Structural comparison

| Metric | Baseline | Candidate |
|---|---:|---:|
| Python files | 385 | 389 |
| Physical lines | 198830 | 200199 |
| Functions including nested definitions | 5110 | 5272 |
| Functions over 100 lines | 220 | 199 |
| Files over 1000 lines | 48 | 48 |
| Branch decisions | 30428 | 30533 |
| Duplicate groups | 4 | 4 |
| Longest function (lines) | 827 | 400 |

| Maximum decisions per function | Baseline | Candidate |
|---|---:|---:|
| solo_cli plus solo_handlers | 175 | 21 |
| setup_project | 39 | 22 |
| micro_mutator | 79 | 47 |
| infer_linter | 104 | 33 |
| workflow_cli | 55 | 34 |
| senior_code_review | 94 | 40 |
| plan_dag_bridge | 87 | 28 |

The biggest functions became simpler while total decisions rose by 105. Physical lines include embedded templates. The comparison includes new modules. All seven peak reductions exceed 25%.

## Adversarial Code Audit Receipt

M1 through M21 include Red, Green, live mutation and Purple evidence, with the additional M8b HTTP and M2b stream checks. M22 covers documentation and governance tests. No production mutation score is assigned to documentation. The live threshold remained 80%. Review covered null input, exact boundaries, meaningful assertions and downstream callers. The first M21 integration run recorded WinError 10053 while reading a rejected POST. M8b now finishes the response before bounded socket cleanup. All 44 integration checks subsequently passed. M21 also corrected two signature discrepancies found in strict review.

The four nesting findings were resolved. The AST analyzer measured one level in _target_assets, three in inject_antigravity_global_plugin, four in _uninstall_assets and four in _DirectoryScan.evaluate. All extracted helpers have three levels or fewer. The caller analysis flags 23 dependents for setup_project and 36 for micro_mutator. The initial M10b mutation score of 41.2% exposed missing cache assertions. Tests now check the hash, invalidation, empty files and writes. Red was re-certified before retesting. The fast plan passes standard validation. The full super-plan mutator rejects this shorter format before generating valid mutations. Full, manual and partitioned plan fixtures scored 100% in the plan content audit.

## Verification

Local logs are under `.synapse/runtime/maintainability/`. See `comparison-m11.json`, `M21-initial-suite.log`, `M21-suite.log` and milestone review JSON files. See the branch workflow runs for native CI results. Release and publishing are outside this assessment.

The first strict Windows run had 5,412 passes, 25 failures and four teardown errors. The failures exposed locale-dependent reads, stale packaging and translation inventories, and five type errors. The fixes preserve strict decoding and assertions. The 25 failed cases passed together with UTF-8 mode off and thread warnings treated as errors (143.81 seconds, `failed-probes.log`). The earlier Windows sharing error during npm cleanup did not recur in this probe. Its cause remains unconfirmed.

## Milestone evidence

The live tests killed 390 of 412 valid generated mutants across the selected diffs. Each slice passed separately. The aggregate includes repeat sampling of M9 and M10 in follow-up slices and counts executions, not unique defects. Sampling is bounded by the mutator. A high score on a small diff does not prove project-wide fault detection. M6 excluded one invalid mutant. M2 used plain pytest assertions for the subprocess probe to avoid rewriting the shadow module. The complete CLI suite also ran under normal assertion rewriting.

| Milestone | Change | Killed / valid | Score |
|---|---|---:|---:|
| M1 | Locked host discovery and retry | 8/8 | 100% |
| M2 | Child stream diagnostics | 6/6 | 100% |
| M3 | AST measurement and ADR | 18/18 | 100% |
| M4 | Target selection | 3/3 | 100% |
| M5 | Solo dispatch and state | 19/21 | 90.5% |
| M6 | Catalog generator and standalone parser | 9/9 | 100% |
| M7 | Node and Python contracts | 1/1 | 100% |
| M8 | MCP envelopes | 9/9 | 100% |
| M9 | Setup and uninstall | 20/20 | 100% |
| M10 | Mutation execution and reports | 7/7 | 100% |
| M11 | Linter rules and formatting | 19/20 | 95% |
| M12 | Workflow command routing | 20/20 | 100% |
| M13 | Review evidence and signing | 18/20 | 90% |
| M14 | Plan lifecycle and resume | 19/20 | 95% |
| M15 | Fifteen token tiers | 18/20 | 90% |
| M16 | Plan selection and rendering | 18/21 | 85.7% |
| M17 | Manual suite rules | 19/20 | 95% |
| M18 | JMeter XML groups | 19/20 | 95% |
| M19 | Dashboard sections and escaping | 19/20 | 95% |
| M20 | Timeline and localized target inventory | 11/11 | 100% |
| M21 | Ratchet API and CI | 18/20 | 90% |
| M8b | Windows HTTP error shutdown | 12/13 | 92.3% |
| M2b | Strict Windows benchmark streams | 2/2 | 100% |
| M9b | Exclude generated maps and transient host locks | 20/20 | 100% |
| M20b | Normalize dashboard inventory | 6/6 | 100% |
| M9c | Plugin enumeration and managed skill validation | 11/12 | 91.7% |
| M10b | Directory selection and cache assertions | 16/17 | 94.1% |
| M10c | Git selection and cache reuse | 16/19 | 84.2% |
| M2c | Chromium accessibility tree and cleanup | 6/6 | 100% |
| M11b | Resolve receiver bindings once per file | 3/3 | 100% |
| M22 | Documentation, scorecard and path assertions | n/a | n/a |

Use `M<n>-{red,green,mutation,purple,review}.json` under the local evidence directory. For M1 use `M1-reopened-*` and `M1-review.json`. For M5 and M16 the multi-target mutation payload is at the JSON root. For M2b, M2c, M9b, M9c, M10b, M10c, M11b and M20b the review verdict is embedded in the Purple receipt. M2b covers the separately authorized Windows benchmark change. Its first Green check correctly rejected an intervening test edit. Red was certified again before implementation. M8b is the separately authorized HTTP addition. These are local per-step results. The review baseline excluded already verified predecessor files. No single end-to-end signed plan execution is claimed.

## Churn and ownership

Review of the last 100 non-merge commits through the baseline distinguished updates limited to versions or provenance from behavior and mixed edits.

| Path | Metadata only | Behavior | Mixed |
|---|---:|---:|---:|
| tools/core/cli.py | 9 | 2 | 1 |
| tools/mcp/mcp_server.py | 10 | 3 | 0 |
| tools/__init__.py | 9 | 2 | 1 |

Commit `70aac95b` includes both kinds of changes. Preserve the public CLI facade and the independent standalone parser. Reproduce drift with the [maintainer commands](../guides/maintainer-map.md). The public CLI versions agree. Unknown commands remain rejected by both wrappers, with different pre-existing process exits (Node 1, Python 2).

## Local verification record

- Clean checkout of the candidate, Windows CPython 3.10.22 and 3.12.10. Run `python tools/core/cli.py --version` and `python tools/core/cli.py solo --help`. Install with `uv pip install --no-deps --python <venv-python> .` and repeat with the installed `agent-qa` outside the source tree. See `package-smoke-final.log` and `baseline-smoke.log`. The isolated verification clone used local snapshot cd56b1d7 for the final package checks.
- Run the host and CLI commands from the map with PYTHONUTF8 set to 0 and 1 for the CLI checks. Clean candidate results were 17 host tests plus two subtests and 29 CLI tests per encoding. Baseline CLI help reproduced a cp1252 decode failure at byte 0x90. See `clean-host.log`, `clean-cli-0.log`, `clean-cli-1.log` and `baseline-tests.log`.
- Run `python tools/lint/infer_linter.py` and `python tools/core/verify_all.py --mode hub --tier impact`. The first fourth-wave attempt timed out at 300 seconds. The call graph for a temporary source scanned the shared Windows temporary directory. Use a fresh isolated TEMP and TMP per test run. No timeout increase or assertion change was applied.

- The next Windows run (`strict-final-pytest.log`) had 5,440 passes and one failure. Host sync attempted to read a disappearing tools/repo_map.txt.lock. M9b reproduces this race and excludes generated map files from the Antigravity inventory. Dependency locks and similarly named assets remain covered. All eleven setup scenarios passed.
- The Windows host and setup regression suite passed 61 tests and two subtests after M9b. The packaging split preserves all 23 tests with the same 167 per-test assertions. The wheel tests share a fresh isolated build per module. Cross-format scenarios use a separate non-isolated wheel. All 23 passed together in 137.33 seconds on Windows with UTF-8 mode off. The secondary CI lane now names all three files.
- Expanding the impact suite exposed a bottleneck in the original packaging file. Multiple attempts hit 300 seconds. A scheduling experiment completed in 164.27 seconds but the inherited pytest option `--nf` broke two nested mutation tests without the cache plugin. Both tests passed without that option. The temporary ordering settings were removed.
- Windows suite before nesting follow-ups (`strict-verified-pytest.log` and `strict-verified-results.xml`), Python 3.12.10, PYTHONUTF8=0. Command `python -m pytest -q -W error::pytest.PytestUnhandledThreadExceptionWarning -n 8 --dist loadfile`. Result: 5,445 passed, 130 subtests passed, 18 skipped, four expected failures, zero errors and one tar extraction deprecation warning in 333.09 seconds. The 300-second limit applies to the impact run.
- Matching exact module names from the 41-file impact selection against the strict full-suite XML yields 950 passes, one skipped live CRM browser test and zero failures. The two nested mutation tests passed there as well. See `impact-crosscheck.json`. This cross-check cannot certify the elapsed time of the standalone impact run.

- Full Hub verification used `python tools/core/verify_all.py --mode hub --parallel` with strict thread warnings. A first attempt forced cache invalidation inside a cache test and recorded a slow timeout probe. Both passed independently. With the override removed and the cache confirmed invalid, the regression suite passed 5,337 tests with 18 skips in 363.96 seconds. The Hub runner excludes tests/aut_api, which the separate native run includes.
- The initial successful Hub command returned zero with partial verification. Nine gates passed, Gate 8 estimated 93.01% through static analysis, and the load gate skipped because there was no real HTTP load artifact. See `full-gates-final.log`. The distinct per-milestone live mutation scores above control the 80% requirement.

## Follow-up verification

- The standalone impact run passed with default ordering. Across 41 files, 950 tests passed, one was skipped and 13 subtests passed in 224.59 seconds against a 300-second limit. See `wave4-impact-final.log` and `wave4-default.xml`.
- The Windows run on da7d71e3 passed 5,451 tests plus 130 subtests with 18 skips and four expected failures. The first [acceptance matrix](https://github.com/TeeVee98/Synapse-Hub/actions/runs/50238075571) passed the seven-workflow jobs on Windows, Ubuntu and macOS. On the same commit 200 local k6 health checks passed with p95 of 7.7 ms. For another 200 requests the Hub measured p95 of 218 ms with zero errors. These are loopback MCP health measurements only.
- The [first skills matrix](https://github.com/TeeVee98/Synapse-Hub/actions/runs/50238079975) exposed four type mismatches and a macOS Intel sample of 55.417 ms against the 50 ms p95 limit. The optional local Playwright installation also exposed a removed API. The corrected CLI passes the verified specification into the audit callback. The review session stores structured violations. Full mypy now checks all 389 files with zero errors. The local scan took 13.182 ms at p95. The focused suite passed 110 tests.
- Chromium accessibility capture uses a CDP session. Browser errors close the browser. Duplicate or cyclic references fail closed. An initial mutation run scored 77.8%. The new traversal consumes node IDs as it visits them and the final tests cover repeated children and session failures. The browser probe verified button state, field names and downstream pruning.
- For sign-off use the latest runs on [the candidate branch](https://github.com/TeeVee98/Synapse-Hub/actions?query=branch%3Acodex%2Fmaintainability-9) matching the delivered SHA. The score above reflects local evidence before assigning native CI points. Independent newcomer evidence remains unavailable. A maintainer who has not worked on this change must locate both owners and run the host and CLI checks without help in 30 minutes for the final onboarding credit.
- On 85cc0221, the Hub verified 5,348 tests with 18 skips. Ten gates passed, including the fresh HTTP load gate. The static mutation gate remained heuristic. The macOS Intel p95 probe still exceeded 50 ms. M11b now resolves receiver bindings lazily within one scan. The local example corpus dropped from 94 binding extractions to four. All 71 focused tests passed and 54 benchmark cases had full recall with zero false positives. The benchmark threshold is unchanged.

## Addendum: 2026-12-19 — v5.12.0 Structural Ratchet

- Decomposed `tools/lint/micro_mutator.py` from `2,076` lines to `983` lines by extracting `tools/lint/mutator_generator.py` (`752` lines) and `tools/lint/mutator_reporting.py` (`424` lines) with explicit facade re-exports.
- Structural ceilings ratcheted in `tools/lint/maintainability_metrics.py`: `large_files: 48 -> 47` and `large_functions: 205 -> 200` (live HEAD: `47` large files, `195` large functions after extracting `_AstTargetCollector` and `_should_skip_syntactic_line` in `tools/lint/mutator_generator.py`).
- Duplicate function groups dropped from `4 -> 3` (remaining 3 are intentional generated standalone fallback helpers in `tools/lint/validate_skills_schema.py`).
