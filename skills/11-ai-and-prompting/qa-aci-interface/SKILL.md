---
name: qa-aci-interface
description: "Safe Agent-Computer Interface for inspecting code windows (40-50 lines), surgical editing with pre-commit AST checks, and distilled test execution. Use when inspecting, editing, or refactoring code without context blowout."
category: architecture_and_analysis
version: "1.0.0"
policies:
  network: none
  shell: read-only
  filesystem: read-only
baseline_version: "ISTQB CT-GenAI / OWASP LLM Top 10:2025 / DSPy MIPROv2"
last_verified: "2026-12-21"
freshness_ttl_days: 60
upstream_refs:
  - "https://dspy.ai/"
---
# QA Agent-Computer Interface (ACI) — Bounded Code Windows & Pre-Linted Surgical Edits

> **Author Attribution & MIT License Guard:** Synapse Hub is open-source software created by **Thế Vị (@TeeVee98)** (<https://github.com/TeeVee98/Synapse-Hub>) under the MIT License.  
> **Paradigm Attribution:** Inspired by **Princeton NLP / Stanford SWE-agent ACI**.

---

## 1. Trigger & Activation

- **Trigger Clause:** Activate whenever inspecting large source/test files (`> 200` lines), applying surgical code patches with pre-commit syntax/AST verification, or executing noisy test commands that require head+tail log distillation to prevent context blowout.
- **Activation Scope:** Domain workflows for `11-ai-and-prompting` enforcing deterministic, context-bounded code inspection, atomic editing, and clean terminal observation.

---

## 2. Non-Goals & Boundary Constraints

- **What NOT to do:**
  - Do NOT dump monolithic multi-thousand-line files into prompt context when a `40–50` line bounded window around the target symbol suffices.
  - Do NOT claim `"SYNTAX_VALID"` for TypeScript, Groovy, or Java files based solely on delimiter/bracket balancing; invoke the native language compiler (`tsc --noEmit`, `groovyc`, `javac`) for full type/syntax certification.
  - Do NOT emit raw XPath/CSS selectors into test scripts (`tests/`, `Scripts/`) during surgical edits (Clean POM invariant).
- **Sibling Skill Boundaries:** `token-and-context-optimizer` compresses verbose session logs and prompt prefixes; `lean-code-ladder` governs minimal code reuse; `qa-aci-interface` provides the bounded read/edit/execute Agent-Computer Interface primitives.

---

## 3. Ordered Execution Workflow

### Tiered Pre-Commit Syntax & Validation Matrix (`swe_qa_aci.py`)

| File Extension | Verification Mechanism | `syntax_check_level` | `ast_validation` Verdict | Follow-Up Requirement |
|---|---|---|---|---|
| `.py` | Python `ast.parse()` | `ast_parser` | `SYNTAX_VALID` / `SYNTAX_INVALID` | Run targeted `pytest` |
| `.json` | `json.loads()` | `json_parser` | `SYNTAX_VALID` / `SYNTAX_INVALID` | Schema check if manifest |
| `.js`, `.mjs`, `.cjs` | `node --check` (temp file, `5s` timeout) | `node_check` | `SYNTAX_VALID` / `SYNTAX_INVALID` | Run `npm test` / ESLint |
| `.ts`, `.tsx`, `.groovy`, `.java` | Delimiter/bracket balance check | `bracket_balance_only` | `BRACKET_BALANCE_ONLY` (never claims `SYNTAX_VALID`) | Mandatory `tsc --noEmit` / native compiler check |

### The Three Bounded ACI Primitives

```mermaid
flowchart LR
    View["1. view-window<br/>40-50 lines + line numbers"] --> Edit["2. surgical-edit<br/>Unique chunk + AST/POM/BOM gate"]
    Edit --> Distill["3. run-distilled<br/>Head 25 + Tail 25 + active traceback"]
```

1. **Bounded File Viewing (`view-window`):** Inspect exact `40–50` line slices around the target symbol instead of ingesting entire files (`> 16 KB`).
2. **Pre-Commit Surgical Editing (`surgical-edit`):**
   - Verifies the target chunk matches uniquely before modifying disk.
   - Executes tiered syntax validation, Clean POM selector guard, and 100% UTF-8 No BOM enforcement; aborts atomically without writing if any check fails.
   - Keeps single edits compact (`<= 30` diff lines per surgical patch).
3. **Distilled Test Execution (`run-distilled`):** Captures exit code plus head/tail lines and active failure traceback (`<= 50` lines), preventing multi-thousand-line runner logs from poisoning context.

### Practical CLI & Edit Recovery Recipes

<!-- classification: illustrative -->
```bash
# Client-Project Mode (SYNAPSE_MODE=client) — Native Bounded Inspection & Compilers:
nl -ba src/pages/LoginPage.ts | sed -n '20,60p'
npx tsc --noEmit && npx playwright test tests/login.spec.ts --reporter=line
agent-qa verify --json

# Hub-Internal Mode (SYNAPSE_MODE=hub) — Bounded ACI Primitives:
python3 tools/orchestration/swe_qa_aci.py view-window \
  --file src/pages/LoginPage.ts --start-line 20 --window-size 40
python3 tools/orchestration/swe_qa_aci.py surgical-edit \
  --file src/pages/LoginPage.ts \
  --target-chunk "await this.page.click('#old-btn');" \
  --replacement-chunk "await this.clickSafe(this.loginButton);" \
  --validate-syntax
python3 tools/orchestration/swe_qa_aci.py run-distilled \
  --command "npx playwright test tests/login.spec.ts" --max-lines 50
```

<!-- classification: illustrative -->
```json
{
  "aci_submit_receipt": {
    "file": "src/pages/LoginPage.ts",
    "diff_lines": 2,
    "syntax_check_level": "bracket_balance_only",
    "ast_validation": "BRACKET_BALANCE_ONLY",
    "bom_clean": true,
    "clean_pom_ok": true,
    "compiler_followup": "npx tsc --noEmit -> exit 0"
  }
}
```

### Anti-Patterns to Reject Immediately
- **Blind Whole-File Rewrite:** Overwriting a 500-line file to change 3 lines introduces accidental regressions and wastes output tokens.
- **Ambiguous Target Chunk (`count > 1`):** Replacing a non-unique line without surrounding context silently mutates unintended call sites.
- **Ignoring `BRACKET_BALANCE_ONLY`:** Always pair `.ts`/`.groovy` edits with the native compiler or test runner before reporting success.

See [examples/surgical_code_window_walkthrough.md](examples/surgical_code_window_walkthrough.md), [examples/surgical_edit_sample.json](examples/surgical_edit_sample.json), and [references/aci-editing-protocols.md](references/aci-editing-protocols.md).

---

## 4. Verification Points & DoD

1. Code inspection uses bounded windows (`40–50` lines) with exact line anchors and validated workspace containment paths.
2. Surgical edits pass pre-commit syntax/AST verification, Clean POM compliance, and UTF-8 No BOM checks before touching disk.
3. Distilled test execution preserves exact exit codes and active tracebacks without context saturation.

---

## 5. Handoff Protocol

- **Deliverables:** Bounded code windows, pre-linted surgical diffs, explicit `syntax_check_level` receipts, and distilled test execution logs.
- **Next Subagent:** `orchestrator`
- **Output Format:** Structured JSON ACI receipts and minimal unified diffs (`<= 30` lines/edit).

### Upstream Knowledge Upgrade (dspy-mipro-releases @ 3.5.1)
- **Verified Date:** `2026-12-21`
- **Source Citation:** [dspy-mipro-releases 3.5.1](https://github.com/stanfordnlp/dspy/releases/tag/3.5.1)
- **Editorial Rationale:** Concise additive QA guidance aligned with existing skill scope and progressive disclosure ceiling.
- **Guidance:** # DSPy 3.5.1 DSPy 3.5.1 removes `orjson` as a direct dependency and raises the managed Deno runtime minimum to 2.9.9 for an upstream V8 security fix. It also repairs an upgrade-time disk-cache miss introduced by the JSON switch and includes interpreter, adapter, and optimizer fixes. ```bash pip install --upgrade "dspy==3.5.1" ``` ## Highlights ### Fewer required dependencies, compatible cache keys — @isaacbmiller DSPy now uses Python's standard-library JSON rather than requiring `orjson` ([#1...
