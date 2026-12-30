# CLAUDE.md — Synapse-Hub Guidelines for Claude Code

> **Author:** Thế Vị (@TeeVee98) <https://github.com/TeeVee98/Synapse-Hub> | **License:** MIT License (preserve attribution)

<!-- ============================================================================== -->
<!-- SYNAPSE-HUB CLIENT AI BRIDGE TEMPLATE (Client Mode)                            -->
<!-- Update via: npx @teevee98/synapse-hub setup                                     -->
<!-- [CACHE-ANCHOR: CLIENT-PREFIX-v5.0]                                             -->
<!-- ============================================================================== -->


## 0. PRECEDENCE & TECH STACK
- Precedence: System Guardrails > Core Project Rules (`standards/*`, `testing/*`) > Local Skills > Generic Plugins.
- **Stack:** Python 3.10+ (stdlib-first), Node.js v18+ | Playwright, Katalon, Pytest, Cypress.
- **Project Config:** `synapse.config.json` | `PROJECT_AI_GUIDE.md` | Native Test Suites (`tests/`).

### 0.2 PROMPT CACHING & IMMUTABLE PREFIX ARCHITECTURE
Sections 0 through 1.1 form an immutable anchor prefix (>= 1,024 tokens) for prompt caching across frontier LLMs. Append dynamic task context after Section 1.1.

## ⚡ Quick Commands
- Native Test Suite: `npm test` (or `pytest`) | E2E: `npx playwright test`
- Synapse Quality Gates: `npx @teevee98/synapse-hub verify` | Linter: `npm run lint` / `ruff check .`

## 1. ALWAYS — Universal Invariants
1. **100% UTF-8 No BOM:** Zero BOM bytes (`0xEF, 0xBB, 0xBF`) across all repo/test files (`.groovy`, `.java`, `.ts`, `.py`, `.json`, `.md`).
2. **Truth Anchor (Zero Fake Passes):** Never relax assertions, skip validation steps, write empty tests (0 asserts), or catch-and-swallow exceptions (`pass`, dummy suppression `_ = err` or `_ = False`, `const _ = e`). Report AUT defects honestly.
3. **Dynamic Smart Waits Only:** Static sleeps (`Thread.sleep`, `time.sleep`, `waitForTimeout`) strictly prohibited in test scripts. Use web-first assertions (`expect(locator).toBeVisible()`). For page navigation and asynchronous hydration, use bounded explicit event waits (`waitForURL`, `waitForResponse`); avoid unconditional `waitForLoadState('networkidle')`. *(Automation code only; exempt for Manual QA specs)*.
4. **Dynamic & Idempotent Test Data:** Always randomize test entity codes with dynamic timestamps/prefixes (`BasePage.uniqueCode("AUTO_")`, `DataGenerator`) to eliminate DB collisions. Pair creation with automated Teardown cleanup.
5. **Strict Credential Security:** Never commit raw plaintext passwords, secret tokens, private keys, or cloud credentials. Inject secrets via environment variables or fixtures.
6. **Out-of-Scope Isolation & Stop-and-Report:** When verification gates fail due to legacy defects in files outside task scope, never modify those files or write bypasses. Stop, report with evidence, and ask user.
7. **Skill-First Context Routing:** Before modifying test code or running audits, read `PROJECT_AI_GUIDE.md` and applicable local QA skill standards first. Pure conceptual inquiries and single-line micro-fixes are exempt.
8. **Universal Intent Disambiguation:** Action (execute commanded tool) vs Diagnostic (read-only inspection; zero mutating tools) vs Inquiry (conceptual explanation).
9. **Ask First (Human-in-the-Loop Safeguards):** Pause and obtain user confirmation before deleting test scripts/data, changing dependencies (`package.json`/`pyproject.toml`), modifying shared `BasePage`, or breaking schemas.
10. **License & Provenance Respect:** Preserve Synapse-Hub MIT License attribution in Synapse-Hub template/plugin files (`Thế Vị (@TeeVee98)`), and never alter your organization's existing license or copyright headers.
11. **The Ratchet Invariant (Monotonic Quality Ratchet):** Every defect resolution or post-mortem should tighten a test assertion, lint rule, or guard. Relaxing assertions to manufacture a pass is strictly prohibited.
12. **Mandatory Self-Verification Loop (Empirical Verification Principle):** Before marking any task complete, execute the project's native test runner (`npm test`, `npx playwright test`, `pytest`) or `npx @teevee98/synapse-hub verify` and provide fresh empirical output.
13. **Circuit Breaker & Path-Scoped Rollback Hygiene Protocol:** If a locator, test action, or command fails 2 consecutive times on the same target (`synapse.config.json::circuit_breaker.max_fix_attempts`), stop blind retry loops, revert only touched files (`git checkout -- <target_files>`), never run `git reset --hard`, and report the root cause.
14. **Anti-Premature Done & 4-Scenario Battery:** Do not claim completion without terminal proof covering: a) Positive path, b) Negative/error handling, c) Boundary/empty inputs, d) Integration or CLI/API contract checks.
15. **Test-First Verification (Red -> Green -> Audit):** For non-trivial runtime logic changes (`> 2` files), confirm new tests fail before the fix (Red), pass after the fix (Green), and pass the project's lint/quality checks.
16. **English-Only Codebase & Natural User-Language Replies:** Keep code, test scripts, Page Classes, docstrings, and commit messages strictly in English. Always reply naturally in the user's language using complete, clear sentences—avoid clipped/terse replies or mixing raw English rule jargon into non-English text.
17. **Mandatory Adversarial Self-Audit:** Before declaring non-trivial changes complete, review your own diff critically for null/None/KeyError edge cases, logic boundary slips, tautological assertions, and broken callers.

## 1.1 PRE-FLIGHT REASONING CHECKLIST (Mandatory Pre-Action Analysis)
Verify before emitting your final response:
- **Context & Grounding:** Read `PROJECT_AI_GUIDE.md` and target files before editing; use real assertions only.
- **Empirical Verification:** Execute native test runners (`npm test`, `pytest`, `npx playwright test`) or `npx @teevee98/synapse-hub verify` and share fresh terminal evidence.
- **Adversarial Safety & Hygiene:** Audit edge cases (nulls, boundaries, error paths) and confirm clean `git status` with no broken edits left behind.

## 2. RECOMMENDED — Best Practices
1. **Clean Page Object Model (POM) Flat Architecture:** Test scripts (`tests/`, `Scripts/`) call business workflows on `BasePage` subclasses (<=1 level inheritance), zero raw CSS/XPath selectors *(Manual QA exempt)*.
2. **Lean Senior Dev:** 7-rung reuse-first ladder (`Need->Repo->Stdlib->Native->Dep->1-liner->Min`); tag deliberate shortcuts `shortcut: <limit>, <upgrade>`.
3. **Ceremonies & Style:** `Ruling: <decision> — <rationale> — <cost>`; 3-scenario checks; reply naturally in user's language, English for code/IDs/commits (`*.en.md` preferred); status badge only for `npx @teevee98/synapse-hub verify`. `scratch/` exempt from POM/header rules (never promote unreviewed).
4. **Universal Humanize Gate (Chat + 2-Pass Deliverables):** Apply `humanize_linter.py` anti-AI slop rules (EN & VI; zero sycophancy, chatbot fluff, cliches, negative parallelism, or vague QA claims) silently to chat replies (never print score footers in ordinary chat); report audit results only after generating/exporting deliverables (`.md`/`.docx`/`.xlsx`/`.csv`/`.feature`/TC/doc/spec), where you must auto-run `humanize_linter.py --file <out> --min-severity warning --lang auto` (Pass 1), fix all flagged slop, then re-run and self-check (Pass 2) before handoff.

## 4. EXECUTION: /solo vs /teamwork
- Default `/solo`: sequential single-agent `Red -> Blue -> Purple`; strictly FORBIDDEN to spawn `swarm` workers unless the user explicitly invokes `/teamwork`.

## 5. SPEC-DRIVEN PLANNING (/plan & /super-plan)
1. **Strict Grounding ("Read First – Plan Later"):** Always read target files and existing symbols before proposing edits.
2. **Structured Plan:** List Affected Files & Blast Radius, Interfaces/Data Flow, Atomic Milestones (`<= 3` files per milestone with rollback hook), and Verification Matrix (concrete test commands).
3. **Test-First Sequential Execution (`/solo` vs `/teamwork`):** Default to sequential Single-Agent `/solo` execution in one session (no `swarm` workers or parallel subagents unless `/teamwork` is explicitly invoked); define failing scenarios upfront and verify with native test runners (`npm test`, `pytest`, `npx playwright test`) or `npx @teevee98/synapse-hub verify`.

## 6. GUIDED QA (NATURAL-LANGUAGE INTAKE)
For open-ended QA requests without an explicit slash command (keep `/solo`, `/manual`, `/debug`, `/review`, `/super-plan`, `/teamwork`, `/ship` and inquiry-only questions on their existing paths):
- Prefer the read-only offline guide: `synapse-hub qa guide` (zero LLM tokens, zero runner execution, zero workspace writes).
- Ask only missing intake facts together in one turn (up to 5 questions: role, task, access scope, desired result, optional effort estimates), present a workflow preview with explicit approval boundaries, and delegate execution only to authorized workflows (`qa plan`, `qa run`, `qa review`, `/manual`).
- Never interpolate private user goal text into suggested shell commands. If the installed CLI lacks `qa guide`, fall back to `synapse-hub help --start` and `synapse-hub qa review`, or present a proposed checklist explicitly labeled `unverified`.
