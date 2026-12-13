<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
-->

# ACI Polyglot Syntax Check & Edit-Conflict Recovery Protocols

On-demand reference for [qa-aci-interface](../SKILL.md).

---

## 1. Context-Budget Comparison (Full Dump vs Bounded ACI)

| Operation | Naive Full-File Dump | Bounded ACI Protocol | Token Savings |
|---|---:|---:|---:|
| Inspect 1,200-line PageClass | ~9,500 tokens | `45` lines (~350 tokens) | **~96%** |
| Apply 4-line locator fix | Rewrite 1,200 lines (~9,500 out tok) | Surgical 4-line chunk (~80 out tok) | **~99%** |
| Inspect failing 2,000-line pytest log | ~18,000 tokens | Head 25 + Tail 25 + traceback (~450 tok) | **~97%** |

---

## 2. Edit Failure & Conflict Recovery Decision Tree

| ACI Failure Code | Root Cause | Exact Recovery Action |
|---|---|---|
| `TARGET_NOT_FOUND` | Whitespace drift or stale line window | Re-run `view-window` around exact symbol before retrying (max 2 attempts) |
| `TARGET_NOT_UNIQUE` | Snippet matches multiple locations | Expand target chunk by 3–5 surrounding anchor lines |
| `SYNTAX_INVALID` | Unclosed bracket, indentation error, or invalid JSON | Inspect reported line/col; fix in-memory before touching disk |
| `CLEAN_POM_VIOLATION` | Raw selector injected into `tests/` or `Scripts/` | Move locator into owning Page Class and call semantic method from test |
| `PATH_OUTSIDE_WORKSPACE` | Relative traversal or absolute external path | Reject immediately; confirm canonical workspace-relative path |

---

## 3. Native Compiler Certification Commands by Stack

- **Python:** `python3 -m py_compile <file.py> && python3 -m pytest <test_file.py> -q`
- **TypeScript:** `npx tsc --noEmit && npx playwright test <spec.ts> --reporter=line`
- **JavaScript:** `node --check <file.js>`
- **Groovy / Katalon:** `python3 tools/lint/validate_groovy_scripts.py` (Hub) or `./gradlew compileTestGroovy` (Client)
- **JSON Manifests:** `python3 -c "import json, pathlib; json.loads(pathlib.Path('<file.json>').read_text(encoding='utf-8'))"`
