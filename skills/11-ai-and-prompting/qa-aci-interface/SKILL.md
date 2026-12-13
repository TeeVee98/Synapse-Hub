---
name: qa-aci-interface
description: "Safe Agent-Computer Interface for inspecting code windows (40-50 lines), surgical editing with pre-commit AST checks, and distilled test execution. Use when inspecting, editing, or refactoring code without context blowout."
category: architecture_and_analysis
version: "1.0.0"
policies:
  network: none
  shell: read-only
  filesystem: read-only
---
# QA Agent-Computer Interface (ACI) Skill — Context-Safe Code Editing

> **Author Attribution & MIT License Guard:** Synapse Hub is open-source software created by **Thế Vị (@TeeVee98)** (<https://github.com/TeeVee98/Synapse-Hub>) under the MIT License.

---

## 1. Trigger & Activation

- **Trigger Clause:** Safe Agent-Computer Interface for inspecting code windows (40-50 lines), surgical editing with pre-commit AST checks, and distilled test execution. Use when inspecting, editing, or refactoring code without context blowout.
- **Activation Scope:** Domain workflows for `11-ai-and-prompting` involving `qa-aci-interface`.

---

## 2. Non-Goals & Boundary Constraints

- **What NOT to do:**
- Do NOT expose raw unconstrained shell access when restricted ACI tools suffice.
- Do NOT execute tool actions without validating input arguments and paths.
- Do NOT emit non-deterministic tool outputs that confuse LLM reasoning loops.
- **Sibling Skill Boundaries:**
  - actor-qa-swarm manages agent actors; qa-aci-interface provides deterministic Agent-Computer Interface primitives (read, edit, execute).

---

## 3. Ordered Execution Workflow

> **Paradigm Attribution:** Inspired by **Princeton NLP / Stanford SWE-agent ACI**.  
> **Core Principle:** Prevent context window blowout and hallucinated edits by enforcing bounded file viewing (40–50 lines), surgical contiguous chunk replacements with AST syntax validation, and log distillation.

---

### The Three ACI Primitives

```mermaid
flowchart LR
    View["1. view-window<br/>Read 40-50 lines with line numbers"] --> Edit["2. surgical-edit<br/>Replace exact chunk with AST syntax check"]
    Edit --> Distill["3. run-distilled<br/>Run test and distill head+tail output"]
```

1. **Bounded File Viewing (`view-window`):**
   - Strictly limits context consumption by reading bounded windows (default 40 lines) with line numbers.
   - Eliminates monolithic file ingestion (reading 4,000-line PageClasses directly is strictly forbidden).

2. **Pre-Commit Surgical Editing (`surgical-edit`):**
   - Validates that target chunks exist uniquely in the file.
   - Runs **tiered pre-commit syntax verification** reporting explicit `syntax_check_level` and `ast_validation` codes:
     - `.py`: Python `ast.parse` (`syntax_check_level: "ast_parser"`, `ast_validation: "SYNTAX_VALID"` / `"SYNTAX_INVALID"`).
     - `.json`: JSON parser `json.loads` (`syntax_check_level: "json_parser"`, `ast_validation: "SYNTAX_VALID"` / `"SYNTAX_INVALID"`).
     - `.js` / `.mjs` / `.cjs`: `node --check` on a unique temp file with a 5s timeout when Node is available (`syntax_check_level: "node_check"`, rejects invalid syntax such as `const = 1;`).
     - `.ts` / `.tsx` / `.groovy` / `.java` (or `.js` when Node is absent): bracket balance only (`syntax_check_level: "bracket_balance_only"`, `ast_validation: "BRACKET_BALANCE_ONLY"` — never emits `"SYNTAX_VALID"` from delimiter balancing alone; run `tsc --noEmit` / project compiler for full TypeScript type/syntax guarantees).
   - Enforces **Clean POM**: strictly rejects raw XPath / CSS selectors if editing test scripts (`tests/`, `Scripts/`).
   - Guarantees 100% UTF-8 No BOM across all file writes.
   - See [`examples/surgical_code_window_walkthrough.md`](examples/surgical_code_window_walkthrough.md) for a step-by-step windowing and surgical-edit walkthrough.

3. **Distilled Execution (`run-distilled`):**
   - Intercepts test runner stdout/stderr and extracts the head 25 lines and tail 25 lines.
   - Prevents terminal noise and test trace dumps from saturating the conversation context.

---

### CLI Tool Usage

Autonomous commands via `tools/orchestration/swe_qa_aci.py`:

<!-- classification: illustrative -->
```bash
# 1. View 40 lines starting at line 20
python tools/orchestration/swe_qa_aci.py view-window \
  --file src/pages/LoginPage.ts \
  --start-line 20 \
  --window-size 40

# 2. Surgically edit code with AST check & Clean POM guard
python tools/orchestration/swe_qa_aci.py surgical-edit \
  --file src/pages/LoginPage.ts \
  --target-chunk "await this.page.click('#old-btn');" \
  --replacement-chunk "await this.clickSafe(this.loginButton);" \
  --validate-syntax

# 3. Run test command with distilled output
python tools/orchestration/swe_qa_aci.py run-distilled \
  --command "npx playwright test tests/login.spec.ts" \
  --max-lines 50
```

---

### Strict Operating Invariants

- **Diff Minimization:** Diff length should not exceed 30 lines per edit.
- **Syntax Integrity:** Zero syntax errors permitted; the tool rolls back on any syntax invalidity before touching disk.
- **No BOM Invariant:** Ensures zero `0xEF, 0xBB, 0xBF` bytes in modified files.

---


### Client-Mode Execution Parity (`qa-aci-interface`)
- **Client-Project Mode (`SYNAPSE_MODE=client`):** Target client repositories in `11-ai-and-prompting` do not bundle `./tools/`; run native project test runners or `npx @teevee98/synapse-hub` / `agent-qa verify` instead of `tools/orchestration/swe_qa_aci.py`.

## 4. Verification Points & DoD

1. Tool interfaces provide concise, deterministic schemas and clear parameter descriptions.
2. Tool outputs return structured results with stdout, stderr, and exit codes.
3. Path arguments validated against containment boundaries before execution.

---

## 5. Handoff Protocol

- **Deliverables:** ACI tool schemas, tool execution wrappers, and error handling protocols.
- **Next Subagent:** orchestrator
- **Output Format:** Bounded 50-line AST code windows, pre-linted search/replace patches, and syntax verification logs.
