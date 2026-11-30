<!-- closure-id: 5c5789612a9b15b018ec4573e4a0d77c581db2fb9ca7765fc141a401b154a968 -->
<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
-->

# ADR-0045: Clean-room extraction of LearnHarness runtime patterns

- **Date:** 2026-11-30
- **Status:** Accepted (DoD Certified)

## Provenance

Synapse Hub adopted five behaviors described in the implementation plan. The implementation used the plan's interface contracts, existing Synapse Hub callers, and Python standard library interfaces. The implementer did not open the LearnHarness checkout, copy source or prompts, or introduce an upstream dependency. LearnHarness is identified in the plan as AGPL-3.0-only. The original Python implementation and its tests carry the Synapse Hub MIT notice crediting Thế Vị (@TeeVee98).

The scope excludes the upstream user interface, desktop application, instructional prompts, and proposition knowledge graph.

## Decisions and consequences

| Contract | Decision and observable consequence |
| --- | --- |
| `ArgumentHealReceiptDTO` | The meta-tool boundary decodes a string only when its declared property accepts the recovered value. Membership fields also accept surrounding copy punctuation. Unmatched values reach the existing CLI serializer and validator. The receipt lists changed fields. |
| `UsageAnchoredEstimateDTO` | The latest valid assistant usage anchors the estimate. The estimator counts trailing content at approximately four characters per token and stops looking back at the last compaction marker. Cuts preserve complete user turns. The new memory-manager method delegates prune eligibility to the existing disk-integrity check. |
| `NarrationCheckResultDTO` | A caller can carry a guard across retries. A guarded tool call following reasoning alone can block twice. Delivered text resets the count. The streaming gateway evaluates the completed response so text delivered after a tool event counts. |
| `PublicAddressCheckDTO` | Cloud requests validate every DNS answer and connect directly to a vetted numeric address while retaining the original host for HTTP and TLS. Direct cloud connections reject redirects and bypass proxy routing. The local OpenAI-compatible provider retains its configured endpoint. File containment resolves symlinks in existing ancestors before comparing path components. |
| `AdmissionStatsDTO` | A shared eight-permit pool admits streams in FIFO order. Callers may supply a pool and resize it. A permit lasts through response closure, including error paths. Reducing capacity delays further admissions while active consumers finish. |

## Verification record

The five milestone suites exercise schema recovery, compaction boundaries, delivery retries, DNS and path rejection, concurrent admission, and gateway compatibility. Each milestone has Red, Green, dynamic mutation, and Purple terminal records. The combined suite passed 94 tests and skipped its opt-in live-provider smoke test. The invariant checker found zero violations across nine rules, and CLI schema verification found zero drifts across 101 tools. Hub impact verification passed 104 tests with one skip and reported nine passing gates, one static heuristic and one skipped HTTP load gate. The five separate live mutation runs killed 17/20, 19/20, 9/10, 20/20, and 7/7 mutants respectively.

The harvester's textual signature comparison flags four functions because its AST rendering omits defaults and normalizes multiline spacing, and the implementation uses built-in generic annotations. An independent AST comparison verifies all eleven Section 2 declarations, including parameter names, types, defaults, return annotations, and DTO fields.

```json
{"mit_clean_room": true, "dod_passed": true}
```
