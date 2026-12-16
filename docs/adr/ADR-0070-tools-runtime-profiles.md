<!-- SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98)
SPDX-License-Identifier: MIT -->
# ADR-0070: Separate client tools into three installation profiles

Proposed for pilot on 2026-12-13.

Keep one source tree and the existing release defaults. A missing import in a sample run provides too little evidence to delete a public command. The client archive can be smaller without breaking the full distribution.

## Build and use

Run from a Git checkout with Python 3.10+, Node.js and npm. Use a new extraction directory. Excel export requires openpyxl.

```sh
python3 scripts/package_dist.py --split-tools reports/tools-round6/bundles
python3 -m zipfile -e reports/tools-round6/bundles/core.zip reports/client
node reports/client/bin/agent-qa.js solo --status
```

The core archive covers the six CLI commands in `tools/TOOL_CORE_PROFILE.json`, the VS Code runtime and GitHub Action SARIF. It includes npm files, staged editor sources, compatibility targets and their Python import closure. Register new dynamic or subprocess entry points in `_runtime_entries`. Keep the full checkout for Hub CI, building the extension and developing the tools.

Extract `optional.zip` over the same directory for specialist integrations. This layer also provides the `ui` command, its dashboard and trend charts. A core-only client prints installation guidance and exits with code 2 when asked to start the UI. Add `experimental.zip` last for research benchmarks and prompt optimization. Use archives from one build. To roll back, select a fresh extraction of the previous build.

## Verification

Run `python3 -m pytest -q tests/lint/test_npm_package_budget_sentinel.py tests/core/test_domain_packages.py tests/core/test_package_release.py`. Every Python file under `tools/` belongs to exactly one archive. The core budget counts physical Python lines, including comments and blanks, and allows up to 70% of the current tree. Report source deletions separately from files omitted during installation.
