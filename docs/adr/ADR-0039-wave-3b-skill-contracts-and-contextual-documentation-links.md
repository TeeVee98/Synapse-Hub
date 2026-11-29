<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
-->

# ADR-0039: Wave 3B Skill Contracts and Contextual Documentation Links

- **Status:** Accepted (DoD Certified)
- **Date:** 2026-11-29
- **Source Plan:** `skill-audit-wave3b-narrowing-and-doc-links.md`
- **Deciders:** Synapse Hub Autonomous Agent Core & Engineering Team


---

## Context

Wave 3A consolidated overlapping skill guidance and preserved the skill catalog. Wave 3B addresses the remaining workflow contracts and makes supporting documents discoverable at the steps where they are used. The remaining examples included a local Playwright runner that accepted any listener on a fixed port, inconsistent manual checkout table guidance, and a shard helper that failed on a zero worker count.

## Decision

- Link each supporting Markdown document from its parent skill at the workflow step where the document applies. Use the parent skill for the governing workflow and its examples, references, or playbook for detail.
- Give each local Playwright run a loopback port and health token. Require strict port binding and a matching health response from a live child before starting Playwright. Tear down the run's process group on success or failure.
- Use the shared 12/13-column manual test case contract. Keep numeric RPN in the risk matrix and validate requirement links per test case. Prefer the explicit requirement column for new workflow output.
- Reject nonpositive worker counts in the round-robin example. Route duration-weighted sharding through the teamwork workflow's Longest Processing Time algorithm.
- Keep the documentation audit in the verification scope. Record its output and the exact test fixture paths in the execution plan so review can verify the structured report and the signed Red receipts.

## Consequences

- The 57 skill IDs and seven workflow IDs remain available. All 46 supporting Markdown documents have a resolving parent link, and the 57 canonical hashes match.
- Local runner integration requires a loopback health endpoint that returns the supplied token and a launcher that binds the requested port. The example uses POSIX process groups. Its lifecycle checks used HTTP fixtures and did not exercise a production application in Chromium.
- Maintain parent links when moving supporting files. Revisit the contract if a future application launcher cannot expose the run-scoped health endpoint or the supported manual table formats change.

## Verification

- Single-agent execution covered 14 milestones and three tracked files per milestone. Strict plan review returned APPROVED with zero findings and verified all 14 signed Red receipts.
- The requested pytest suites passed 25 tests, and the milestone verification suite passed 76 checks. Live server lifecycle mutation killed 18 of 20 mutants.
- Hub impact verification on an independent checkout with the same base and byte-identical diff returned 9 PASS, 1 HEURISTIC, and 1 SKIPPED. Plan file drift was zero.
