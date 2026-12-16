<!-- closure-id: b5ad7510c8e750d928f1be6cd4fe28b5ac18fe4a53b2c224c2045ec06bdea319 -->

# ADR-0043: Skill ecosystem audit remediation

- **Status:** Accepted (DoD Certified)
- **Date:** 2026-11-29
- **Source Plan:** `remediate-skill-ecosystem-audit-findings-from-sk.md`

## Context

Three domain skills overlapped existing owners. The published catalog, release checks and router tests also assumed different inventory sizes. Clients needed the same skill and command inventory from a wheel, sdist and npm installation.

## Decision

- Move the surgical patch example to `lean-code-ladder`, the sprint completion checks to `verification-before-completion`, and the benchmark reference to `docs/audits/BENCHMARK_GAIN.md` with the `/synapse-gain` command.
- Register four domain skills covering observability and chaos, RAG evaluation, localization, and GraphQL and gRPC testing. Verify the 58 domain IDs against their indexed paths and SHA-256 content hashes. Verify the seven workflow routes alongside the domain routes.
- Keep bilingual intent classification stateless across requests. Allow SkillSpector to recognize links to shipped workflows while continuing to detect unauthorized reads of peer skills.
- Exercise the release contract from freshly built packages. Preserve the full profile wildcard so installed clients resolve all 58 domain skills.

## Verification

The signed review covered all 89 changed files at commit `2a09121` and returned `APPROVED` with zero findings. Hub impact verification passed 203 tests across 21 affected test files. Nine gates passed directly, Gate 8 used its static heuristic, and Gate 10 skipped because the run had no HTTP load artifact. SkillSpector reported zero findings across 150 scanned files.

The source milestones have signed Red and mutation evidence. The three test-only milestones each detected all three independent artifact mutations. Their mutation evidence is recorded separately from the native DAG mutation receipts.
