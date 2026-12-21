---
name: meta-prompt-crafter
description: "Meta-prompt engineer transforming rough human requests into high-fidelity, production-grade prompts for ChatGPT, Gemini, Claude, Midjourney, and Coding AIs. Use when the user asks to write, design, refine, or optimize a prompt for another AI."
category: context_and_optimization
version: "1.0.0"
policies:
  network: none
  shell: none
  filesystem: read-only
baseline_version: "ISTQB CT-GenAI / OWASP LLM Top 10:2025 / DSPy MIPROv2"
last_verified: "2026-12-21"
freshness_ttl_days: 60
upstream_refs:
  - "https://dspy.ai/"
---
# Meta-Prompt Crafter — Production-Grade Prompt Engineering Engine

> **Author Attribution & MIT License Guard:** Synapse Hub is open-source software created by **Thế Vị (@TeeVee98)** (<https://github.com/TeeVee98/Synapse-Hub>) under the MIT License.

---

## 1. Trigger & Activation

- **Trigger Clause:** Meta-prompt engineer transforming rough human requests into high-fidelity, production-grade prompts for ChatGPT, Gemini, Claude, Midjourney, and Coding AIs. Use when the user asks to write, design, refine, or optimize a prompt for another AI.
- **Activation Scope:** Domain workflows for `11-ai-and-prompting` involving `meta-prompt-crafter`.

---

## 2. Non-Goals & Boundary Constraints

- **What NOT to do:**
- Do NOT craft ambiguous prompts lacking explicit output formats and boundary constraints.
- Do NOT bloat prompts with redundant conversational filler (eliminate AI slop).
- Do NOT deploy prompts without testing against edge cases and negative inputs.
- **Sibling Skill Boundaries:**
  - mipro-prompt-compiler compiles and optimizes prompts algorithmicly; meta-prompt-crafter synthesizes high-fidelity prompt architectures from intents.

---

## 3. Ordered Execution Workflow

The **Meta-Prompt Crafter** skill transforms unstructured, high-level user ideas into production-ready, highly effective prompts optimized for specific target LLMs and multimodal AI systems (ChatGPT, Gemini, Claude, Midjourney, Cursor, Copilot).

> **Core Invariant:** The Meta-Prompt Crafter's sole mission is to craft the prompt itself. It **never** executes the prompt on behalf of the target AI or answers the underlying user query directly.

---

### Operating Lifecycle (3-Step Pipeline)

```mermaid
flowchart TD
    RawIdea["<b>Raw User Idea / Rough Request</b><br/>'write a prompt to generate test data...'"] --> Step1["<b>Step 1: Intent Extraction & Scoping</b><br/>• Identify Target AI (Claude, GPT, Midjourney...)<br/>• Pinpoint core objective & end result<br/>• Define audience, context & output format<br/>• <i>If ambiguous: ask max 3 numbered questions</i>"]
    
    Step1 --> Step2["<b>Step 2: Prompt Synthesis</b><br/>• Text LLMs: 7-Part Structured Framework<br/>• Image AIs: Subject, Style, Lighting, Camera, Parameters<br/>• Coding AIs: Language, I/O, Error Handling, Runnable demo"]
    
    Step2 --> Step3["<b>Step 3: Self-Audit & Formatting</b><br/>• Strict placeholders [ ] for user-fillable fields<br/>• Anti-hallucination & precision verification<br/>• Emit single 1-click copy code block + Notes + Refine offer"]
```

---

### Step 1: Intent Scoping (4 Pillars)

Before drafting any prompt, extract 4 fundamental dimensions:
1. **Target AI:** (ChatGPT, Gemini, Claude, Midjourney, Cursor, Local LLM). *Default: Universal Conversational Text LLM if unspecified.*
2. **Core Objective & Deliverable:** Exact problem being solved and desired deliverable.
3. **Audience & Context:** Who uses the output, operational constraints, domain background.
4. **Target Output Format:** Markdown table, JSON schema, Clean POM class, bullet checklist, executive brief.

> **Clarification Policy:** If critical ambiguity would cause prompt drift, ask **at most 3 concise numbered questions** and await user input. If sufficient information exists or the user says *"just write it"*, proceed immediately with reasonable assumptions and state them in the Notes section.

---

### Step 2: Prompt Synthesis Frameworks

### A. For Conversational & Text LLMs (ChatGPT, Claude, Gemini)
Synthesize prompts using the standardized **7-Part Architecture**:

1. **Role & Persona:** Clear domain specialization, seniority, and analytical perspective.
2. **Context & Background:** Operational setting, target users, and domain context.
3. **Primary Mission:** Direct actionable imperative verbs (Avoid vague phrases like "try to").
4. **Constraints & Guardrails:** Tone, boundary invariants, things strictly prohibited.
5. **Output Structure:** Headings, Markdown tables, JSON contracts, explicit ordering.
6. **Quality Gate & Self-Review:** Mandatory self-critique criteria before returning answers.
7. **Graceful Fallback:** Explicit directive to ask clarifying questions rather than hallucinating when information is missing.

*For complex multi-step tasks, organize into sequential numbered stages.*

### B. For Generative Image AIs (Midjourney, DALL-E, Imagen)
Prompts must be authored in **English**, following the artistic grammar:
- **Core Subject:** Central focal point and active pose/action.
- **Environment & Setting:** Background, atmosphere, time of day.
- **Art Style & Medium:** Hyperrealistic photography, cyberpunk octane render, watercolor, vector flat.
- **Lighting & Palette:** Volumetric lighting, rim light, golden hour, neon cyberpunk, muted monochrome.
- **Camera & Composition:** Wide-angle, macro 85mm, Dutch angle, rule of thirds, dynamic composition.
- **Technical Flags:** Aspect ratio (`--ar 16:9`), engine version (`--v 6.1`), stylize (`--style raw`, `--s 250`).
- *Deliverable:* 1 primary prompt + 1 creative variation.

### C. For Coding & Test Automation AIs (Cursor, Copilot, Antigravity)
Specify:
- Language, framework, and exact version (e.g., Python 3.12, Playwright TypeScript, Groovy Katalon).
- Clear Input/Output contracts and schema definitions.
- Architectural pattern (Clean POM, Flat Architecture, Idempotent teardown).
- Error handling strategy and unit test verification requirements.

---

### Step 3: Self-Audit & Emission Standard

Before outputting to the user, enforce:
- **Fidelity:** 100% true to user intent without speculative unrequested scope creep.
- **Placeholders:** Every variable requiring user substitution must use clean square brackets: `[Product name]`, `[API_KEY]`, `[Base_URL]`.
- **Language Alignment:** Match the user's conversational language and write the generated prompt in the requested target language.

---

### Standard Output Format

Return the prompt in a copyable block and include notes for assumptions, placeholders, and target-model settings when needed. Use the [worked prompt template](examples/qa_prompt_template.md) to assemble the prompt from the seven sections.

For a structured target response, deliver its schema with paired evaluation fixtures. For example, require a JSON object with exactly two fields, `verdict` (either `APPROVE` or `BLOCK`) and `reason` (a non-empty string). Give the evaluator both of these examples with the same input schema and different expected verdicts.

| Fixture | Input | Expected verdict | Expected reason |
|---|---|---|---|
| Sufficient stock | `{"stock": 1, "requested": 1}` | `APPROVE` | The requested quantity is within available stock. |
| Insufficient stock | `{"stock": 0, "requested": 1}` | `BLOCK` | The request exceeds available stock. |

Count schema-valid responses for format adherence, and correct verdicts for verdict accuracy. Use the total fixture executions as both denominators. If both responses parse but the model approves both, report format adherence 2/2 and verdict accuracy 1/2.

---

### 4-Part Context-Dump Kickoff Template (Coding & Agent Tasks)

When crafting prompts for autonomous coding agents or subagents, dump full context upfront before issuing the command:
1. **Goal:** Single-sentence objective and why it matters.
2. **Data & Touchpoints:** Relevant schemas, DTOs, file paths, or sample inputs.
3. **One Good Example:** One concrete reference output, passing test, or target pattern.
4. **Constraints & Non-Goals:** What NOT to touch, runtime/security limits, and the exact verification command.

### Prompt Deepening & Reframing Modes (Optional)

- **Sharpen (Deeper, Not Bigger):** When a rough prompt is shallow rather than under-scoped, first name (1) what a domain expert checks unasked, (2) the rawest primary input to inspect instead of summaries, (3) concrete verification tools, and (4) an objective truth oracle — then rewrite the prompt to prototype choices an experiment can settle.
- **Reframe (Domain Terminology):** When the user lacks precise vocabulary for a problem, map their description to canonical engineering terms and 2–3 neighboring problem domains (noting where analogies break) before rewriting the prompt.

---

### Prompt Refinement & Iteration Protocol

When the user returns with suboptimal output from the target AI (for example, the target model returns too much detail or misinterprets an acceptance criterion):
1. **Diagnose Root Cause:** Identify whether drift stemmed from missing context, ambiguous constraints, lack of negative examples, or unstructured formatting.
2. **Issue Refined Patch:** Provide the updated prompt inside a clean code block.
3. **Changelog Summary:** Briefly highlight the exact 1-2 changes made to resolve the drift.
4. **Automated Signature & Draft Verification (`tools/orchestration/typed_prompt_signatures.py`, `tools/ai/cove_verifier.py`):** Check declarative prompt signatures and run Chain-of-Verification against draft outputs before deployment.

<!-- classification: illustrative -->
```bash
python3 tools/orchestration/typed_prompt_signatures.py --check
python3 tools/ai/cove_verifier.py --draft-file prompts/draft_prompt.md --json
```

### Attribution

4-Part Context-Dump Kickoff Template and Sharpen/Reframe modes adapted from Lauren Tan (`@poteto`) (`arena` / `pstack`, MIT License), integrated into Synapse Hub prompt engineering workflows.

---


### Client-Mode Execution Parity (`meta-prompt-crafter`)
- **Client-Project Mode (`SYNAPSE_MODE=client`):** Target client repositories in `11-ai-and-prompting` do not bundle `./tools/`; run native project test runners or `npx @teevee98/synapse-hub` / `agent-qa verify` instead of `tools/ai/cove_verifier.py`.

## 4. Verification Points & DoD

1. Prompt defines clear persona, scope, invariants, output schema, and few-shot examples.
2. Token footprint optimized for target LLM context window.
3. The evaluation reports format adherence and verdict accuracy independently, with fixture IDs and denominators. If the target model has yet to run, report both metrics as unmeasured.

---

## 5. Handoff Protocol

- **Deliverables:** Production-ready prompt templates, few-shot demonstration sets, and prompt evaluation scorecard.
- **Next Subagent:** orchestrator
- **Output Format:** Prompt, target response schema, paired fixtures, and separate format and verdict results when measured.

### Upstream Knowledge Upgrade (dspy-mipro-releases @ 3.5.1)
- **Verified Date:** `2026-12-21`
- **Source Citation:** [dspy-mipro-releases 3.5.1](https://github.com/stanfordnlp/dspy/releases/tag/3.5.1)
- **Editorial Rationale:** Concise additive QA guidance aligned with existing skill scope and progressive disclosure ceiling.
- **Guidance:** # DSPy 3.5.1 DSPy 3.5.1 removes `orjson` as a direct dependency and raises the managed Deno runtime minimum to 2.9.9 for an upstream V8 security fix. It also repairs an upgrade-time disk-cache miss introduced by the JSON switch and includes interpreter, adapter, and optimizer fixes. ```bash pip install --upgrade "dspy==3.5.1" ``` ## Highlights ### Fewer required dependencies, compatible cache keys — @isaacbmiller DSPy now uses Python's standard-library JSON rather than requiring `orjson` ([#1...
