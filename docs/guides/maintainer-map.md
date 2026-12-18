<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
-->

# Synapse Hub maintainer map

Start at the repository root. Use a disposable home for host tests. To inspect the CLI without updating host configuration, set `SYNAPSE_AUTO_SYNC_HOSTS=0` in the probe process.

## Where to change behavior

| Entry | Owner and boundary | Regression tests |
|---|---|---|
| Host discovery | [host_sync.py](../../tools/core/host_sync.py) checks the saved digest and host coverage again under the lock. Keep host notes intact. Only a successful write can record coverage. | [Host fixtures](../../tests/core/test_host_sync.py) |
| Setup, refresh and uninstall | [setup_project.py](../../tools/core/setup_project.py) owns filesystem operations and backups. | [Setup tests](../../tests/core/test_setup_project_deep.py) |
| Public CLI | [cli.py](../../tools/core/cli.py) dispatches Python commands. [Entry point probes](../../tests/core/cli_entrypoints.py) also invoke Node. | [CLI contracts](../../tests/core/test_cli_contracts.py) and [encoding](../../tests/core/test_cli_encoding.py) |
| Solo | [solo_cli.py](../../tools/orchestration/solo_cli.py) orders handlers. [SoloInvocation](../../tools/orchestration/solo_handlers.py) resolves targets once. [DAG bridge](../../tools/orchestration/plan_dag_bridge.py) checks prerequisites, scope and checkpoints. | [Dispatch](../../tests/orchestration/test_solo_dispatch.py) and [resume](../../tests/orchestration/test_plan_dag_solo_bridge.py) |
| Review and workflows | [Review](../../tools/orchestration/senior_code_review.py) signs the inspected snapshot. [Workflow CLI](../../tools/orchestration/workflow_cli.py) checks that scope again before shipping. | [Review tests](../../tests/orchestration/test_senior_code_review.py) and [workflow tests](../../tests/orchestration/test_workflow_cli_commands.py) |
| MCP | [Server](../../tools/mcp/mcp_server.py) owns JSON-RPC dispatch, notifications and IDs. [HTTP transport](../../tools/mcp/mcp_http_transport.py) owns authentication, request size and connection shutdown. | [Protocol](../../tests/mcp/test_mcp_unified_server.py), [HTTP](../../tests/mcp/test_mcp_http_transport.py) and [consent](../../tests/mcp/test_mcp_scope_consent.py) |
| Catalog | Edit [frontmatter_parser.py](../../tools/core/frontmatter_parser.py) first. [Generator](../../tools/lint/sync_catalog_fallback.py) updates the marked fallback in [standalone validation](../../tools/lint/validate_skills_schema.py). | [Schema tests](../../tests/general/test_skills_schema.py) |
| Structural budgets | [Measurements](../../tools/lint/maintainability_metrics.py) implement [ADR-0074](../adr/ADR-0074-maintainability-evidence.md). The [workflow](../../.github/workflows/ci_quality_gates.yml) compares both the merge base and original snapshot. | [Ratchet](../../tests/lint/test_maintainability_ratchet.py) and [governance](../../tests/lint/test_maintainability_governance.py) |

## Reproduce the checks

Use Python 3.12 with the locked test tools, Node and a Git checkout with full history.

```sh
python -m pytest tests/core/test_host_sync.py -q
python -m pytest tests/core/test_cli_contracts.py tests/core/test_cli_encoding.py -q -W error::pytest.PytestUnhandledThreadExceptionWarning
python tools/lint/sync_catalog_fallback.py --check
python tools/lint/maintainability_metrics.py --baseline-ref 836150d4 --merge-base HEAD --check --json
```

For a branch comparison replace `HEAD` with the target branch ref. A missing ref exits with code 2. A structural regression exits with code 1. Plain measurement reads indexed paths. Enforcement also reads untracked, nonignored Python sources under tools.

## Regenerate after a catalog parser change

Run the write command only after reviewing the source changes. Check the generated diff and exercise the isolated validator without YAML installed.

```sh
python tools/lint/sync_catalog_fallback.py --write
python tools/lint/sync_catalog_fallback.py --check
python -m pytest tests/general/test_skills_schema.py -q
```

See the [reassessment](../reports/maintainability-reassessment.md) for scope and limitations.
