---
name: surgical-coding-principles
description: "Enforce four behavioral principles (Think Before Coding, Simplicity First, Surgical Changes, Goal-Driven Execution) when writing or modifying test automation code. Use when implementing Page Classes, editing test scripts, or changing hub tools to prevent assumption drift and over-engineering."
category: architecture_and_analysis
version: "1.0.0"
policies:
  network: none
  shell: workspace-sandbox
  filesystem: workspace-sandbox
---
# Surgical Coding Principles — Canonical Alias Redirect

> **Canonical Delegation Notice:** The Four Surgical Principles, Pre-Execution 3-Line Contract, and line-by-line Pre-Diff Self-Check are now maintained canonically in [`lean-code-ladder`](../lean-code-ladder/SKILL.md). This skill ID (`surgical-coding-principles`) is preserved as a backward-compatible redirect alias; prefer delegating directly to [`lean-code-ladder`](../lean-code-ladder/SKILL.md) for unified minimal-diff and reuse-first discipline.
>
> **Author Attribution & MIT License Guard:** Synapse Hub is open-source software created by **Thế Vị (@TeeVee98)** (<https://github.com/TeeVee98/Synapse-Hub>) under the MIT License.

---

## 1. Trigger & Activation

- **Trigger Clause:** Enforce four behavioral principles (Think Before Coding, Simplicity First, Surgical Changes, Goal-Driven Execution) when writing or modifying test automation code. Use when implementing Page Classes, editing test scripts, or changing hub tools to prevent assumption drift and over-engineering.
- **Activation Scope:** Domain workflows for `08-code-quality` invoking legacy ID `surgical-coding-principles`; delegates execution directly to [`lean-code-ladder`](../lean-code-ladder/SKILL.md).

---

## 2. Non-Goals & Boundary Constraints

- **What NOT to do:**
  - Do NOT duplicate or fork the Four Surgical Principles or Pre-Diff Self-Check here; all normative edits belong in [`lean-code-ladder`](../lean-code-ladder/SKILL.md).
  - Do NOT perform broad speculative edits across unrelated files or reformat untouched lines creating noisy diffs.
  - Do NOT modify code without reading the target file and verifying callers first.
- **Sibling Skill Boundaries:**
  - [`lean-code-ladder`](../lean-code-ladder/SKILL.md) is the canonical owner for both the 7-rung reuse-first ladder and the Four Surgical Principles + Pre-Diff Self-Check.
  - `code-refactoring-refactor-clean` owns deliberate debt-elimination refactors on existing working code.

---

## 3. Ordered Execution Workflow

1. Open and follow the canonical workflow in [`lean-code-ladder`](../lean-code-ladder/SKILL.md), including **The Four Surgical Principles**, **Pre-Execution 3-Line Contract**, and **Pre-Diff Self-Check**.
2. Inspect the scope-creep contrast example in [`examples/surgical_vs_scope_creep.md`](examples/surgical_vs_scope_creep.md) when reviewing diff hygiene.
3. Verify zero fake-pass assertions and impacted callers before handoff:
   - `python3 tools/core/test_impact.py --git-diff`
   - `python3 tools/lint/infer_linter.py`

### Attribution

Adapted from **andrej-karpathy-skills** (<https://github.com/multica-ai/andrej-karpathy-skills>) — MIT License (declared in repository `plugin.json`), by forrestchang, derived from Andrej Karpathy's published observations on LLM coding pitfalls. Pre-Execution 3-Line Contract adapted from Lauren Tan (`@poteto`) (`in-your-own-words`, MIT License). Principles re-scoped for enterprise QA automation in Synapse Hub; canonical content merged into [`lean-code-ladder`](../lean-code-ladder/SKILL.md) with full attribution preserved.

---

## 4. Verification Points & DoD

1. Canonical delegation link resolves cleanly to [`../lean-code-ladder/SKILL.md`](../lean-code-ladder/SKILL.md) and [`examples/surgical_vs_scope_creep.md`](examples/surgical_vs_scope_creep.md).
2. Shortest complete diff that satisfies the requirement while updating all affected callers and preserving unrelated lines intact.
3. All Pre-Diff Self-Check boxes in [`lean-code-ladder`](../lean-code-ladder/SKILL.md) are verified with empirical command output.

---

## 5. Handoff Protocol

- **Deliverables:** Minimal surgical patch diff and caller impact verification report produced under [`lean-code-ladder`](../lean-code-ladder/SKILL.md).
- **Next Subagent:** pom-crafter
- **Output Format:** Scoped single-purpose patch diffs strictly bounded to declared target files and symbols.
