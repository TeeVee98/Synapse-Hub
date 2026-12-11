#!/usr/bin/env python3
# SPDX-FileCopyrightText: © 2026 Thế Vị (@TeeVee98) <https://github.com/TeeVee98/Synapse-Hub>
# SPDX-License-Identifier: MIT

"""
Enterprise Model Context Protocol (MCP) Standard Server
-------------------------------------------------------
Exposes centralized tools/ capabilities as standardized JSON-RPC 2.0 MCP Tools
compatible with Google Antigravity, Cursor, Claude Desktop, Windsurf, and any MCP client.
Communicates via standard JSON-RPC stdio.
"""
import os
import sys
import io
import contextlib
import json
import logging
import threading
import time
from pathlib import Path
from dataclasses import dataclass
from typing import Dict, Any, List, Literal, Optional, Sequence, Set, Tuple
from urllib.parse import urlparse
from urllib.request import url2pathname

_TOOLS_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_REPO_ROOT = os.path.dirname(_TOOLS_ROOT)
for _p in (_REPO_ROOT, _TOOLS_ROOT):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from tools.context.output_budget import (
    DEFAULT_INLINE_MAX_BYTES,
    BudgetFitResultDTO,
    fit_sections_to_utf8_budget,
    truncate_head_tail_utf8_bytes,
)
from tools.context.output_offloader import reserve_secure_spill

_MINIMAL_SCHEMA_STRIPPED_KEYWORDS = frozenset(
    {
        "minimum",
        "maximum",
        "exclusiveMinimum",
        "exclusiveMaximum",
        "minItems",
        "maxItems",
        "minLength",
        "maxLength",
        "pattern",
        "multipleOf",
    }
)


@dataclass(frozen=True)
class McpServerRuntimeConfigDTO:
    allowed_tools: Optional[Tuple[str, ...]] = None
    schema_compat: Literal["standard", "minimal"] = "standard"
    inline_max_bytes: int = DEFAULT_INLINE_MAX_BYTES
    allow_non_workspace_cwd: bool = False


def sanitize_schema_to_minimal_subset(schema_node: Dict[str, Any]) -> Dict[str, Any]:
    """Recursively strips JSON Schema range/pattern keywords while preserving property names like 'pattern'."""
    out: Dict[str, Any] = {}
    for key, value in schema_node.items():
        if key in _MINIMAL_SCHEMA_STRIPPED_KEYWORDS:
            continue
        if key == "properties" and isinstance(value, dict):
            props: Dict[str, Any] = {}
            for prop_name, prop_schema in value.items():
                props[prop_name] = (
                    sanitize_schema_to_minimal_subset(prop_schema)
                    if isinstance(prop_schema, dict)
                    else prop_schema
                )
            out["properties"] = props
        elif isinstance(value, dict):
            out[key] = sanitize_schema_to_minimal_subset(value)
        elif isinstance(value, list):
            out[key] = [
                sanitize_schema_to_minimal_subset(item) if isinstance(item, dict) else item
                for item in value
            ]
        else:
            out[key] = value
    return out


def enforce_mcp_inline_cap(
    tool_name: str,
    raw_text: str,
    max_bytes: int = DEFAULT_INLINE_MAX_BYTES,
    spill_dir: Optional[str] = None,
) -> BudgetFitResultDTO:
    """Guarantees MCP tool text output is <= max_bytes UTF-8 and appends a spill footer on truncation."""
    limit = max(64, int(max_bytes))
    raw_bytes = len(raw_text.encode("utf-8", errors="replace"))
    if raw_bytes <= limit:
        return BudgetFitResultDTO(
            text=raw_text,
            byte_length=raw_bytes,
            truncated=False,
            collapsed_green_lines=0,
            spill_path=None,
        )

    reservation = reserve_secure_spill(
        tool_name=tool_name,
        raw_content=raw_text,
        available_body_bytes=limit,
        total_max_bytes=limit,
        spill_dir=spill_dir,
    )
    body_budget = limit - reservation.footer_bytes if reservation is not None else limit
    fitted = fit_sections_to_utf8_budget([raw_text], max_bytes=body_budget, truncate_mode="head-tail")

    footer = reservation.commit() if reservation is not None else None
    if footer:
        combined = f"{fitted.text}{footer}"
        if len(combined.encode("utf-8")) > limit:
            avail = max(64, limit - len(footer.encode("utf-8")))
            combined = f"{truncate_head_tail_utf8_bytes(fitted.text, avail)}{footer}"
        return BudgetFitResultDTO(
            text=combined,
            byte_length=len(combined.encode("utf-8")),
            truncated=True,
            collapsed_green_lines=fitted.collapsed_green_lines,
            spill_path=reservation.candidate_path if reservation is not None else None,
        )

    return BudgetFitResultDTO(
        text=fitted.text,
        byte_length=fitted.byte_length,
        truncated=True,
        collapsed_green_lines=fitted.collapsed_green_lines,
        spill_path=None,
    )


def _extract_cli_flag_values(argv: Sequence[str]) -> Tuple[Optional[str], Optional[str]]:
    raw_tools: Optional[str] = None
    raw_compat: Optional[str] = None
    it = iter(argv)
    for arg in it:
        if arg.startswith("--tools="):
            raw_tools = arg.split("=", 1)[1]
            continue
        if arg == "--tools":
            raw_tools = next(it, raw_tools)
            continue
        if arg.startswith("--schema-compat="):
            raw_compat = arg.split("=", 1)[1]
            continue
        if arg == "--schema-compat":
            raw_compat = next(it, raw_compat)
    return raw_tools, raw_compat


def parse_mcp_server_cli_args(
    argv: Sequence[str],
    env: Optional[Dict[str, str]] = None,
) -> McpServerRuntimeConfigDTO:
    """Parses --tools and --schema-compat CLI args with env fallbacks."""
    env_map = dict(os.environ) if env is None else dict(env)
    valid_names = {tool["name"] for tool in MCP_TOOLS}
    raw_tools, raw_compat = _extract_cli_flag_values(argv)
    if raw_tools is None:
        raw_tools = env_map.get("SYNAPSE_MCP_TOOLS", "").strip() or None
    if raw_compat is None:
        raw_compat = env_map.get("SYNAPSE_MCP_SCHEMA_COMPAT", "").strip().lower() or None

    allowed_tools: Optional[Tuple[str, ...]] = None
    if raw_tools is not None:
        parts = [p.strip() for p in raw_tools.split(",") if p.strip()]
        if not parts:
            raise ValueError("--tools must specify at least one valid MCP tool name.")
        unknown = [p for p in parts if p not in valid_names]
        if unknown:
            raise ValueError(f"Unknown tool(s): {', '.join(unknown)}")
        allowed_tools = tuple(dict.fromkeys(parts))

    schema_compat: Literal["standard", "minimal"] = "standard"
    if raw_compat is not None:
        norm = raw_compat.strip().lower()
        if norm not in ("standard", "minimal"):
            raise ValueError(f"Invalid --schema-compat value: {raw_compat!r} (expected standard | minimal)")
        schema_compat = "minimal" if norm == "minimal" else "standard"

    return McpServerRuntimeConfigDTO(
        allowed_tools=allowed_tools,
        schema_compat=schema_compat,
        inline_max_bytes=DEFAULT_INLINE_MAX_BYTES,
    )


from tools.mcp.mcp_tool_handlers import validate_workspace_cwd_arg  # noqa: E402, F401

logger = logging.getLogger("synapse.mcp_server")

# Enforce UTF-8 stdio encoding
if hasattr(sys.stdout, 'reconfigure'):
    try:
        sys.stdout.reconfigure(encoding='utf-8')
        sys.stderr.reconfigure(encoding='utf-8')
        sys.stdin.reconfigure(encoding='utf-8')
    except (AttributeError, io.UnsupportedOperation) as exc:
        logger.debug("Failed to reconfigure stdio encoding: %s", exc)

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
HUB_ROOT = os.path.abspath(os.path.join(SCRIPT_DIR, "..", ".."))
sys.path.insert(0, SCRIPT_DIR)

from tools.core import verify_all  # noqa: F401
from tools.core import analyze_project  # noqa: F401
from tools.core import setup_project  # noqa: F401
from tools.lint import update_sentinel  # noqa: F401
from tools.heal import auto_heal  # noqa: F401
from tools.security import safety_firewall  # noqa: F401
from tools.api import api_drift_sentinel  # noqa: F401
from tools.core import cache_resolver  # noqa: F401
from tools.core import distill_log  # noqa: F401
from tools.lint import micro_mutator  # noqa: F401
from tools.heal import heal_pr_automator  # noqa: F401
from tools.orchestration import matrix_sharder  # noqa: F401
from tools.contrib import tms_sync_bridge  # noqa: F401
from tools.core import db_sandbox  # noqa: F401
from tools.transpiler import traffic_session_converter  # noqa: F401
from tools.heal import visual_som_helper  # noqa: F401
from tools.transpiler import gherkin_suite  # noqa: F401
from tools.api import api_fuzzer  # noqa: F401

SERVER_NAME = "enterprise-agent-qa"
SERVER_VERSION = "5.4.2"

MCP_TOOLS = [
    {
        "name": "synapse_lint",
        "description": "Runs Meta Infer-style static defect sentinel and AST analyzer catching fake passes, 0-assertion tests, static sleeps, and swallowed exceptions.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "target_path": {"type": "string", "description": "Target file or directory to lint (defaults to project root)."}
            }
        }
    },
    {
        "name": "synapse_verify",
        "description": "Validates the 11 Definition-of-Done (DoD) Quality Gates (UTF-8, paths, Clean POM, AI docs, blacklist, credentials, infer linter, mutation, collisions, SLA, author provenance).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "repo_path": {"type": "string", "description": "Absolute or relative path to target repository. Defaults to CWD."}
            }
        }
    },
    {
        "name": "synapse_lsp_health",
        "description": "Runs diagnostic health check on the Universal QA Language Server (LSP 3.17 stdio) and returns protocol version and latency telemetry.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "repo_path": {"type": "string", "description": "Workspace root directory for cross-file POM indexing. Defaults to CWD."}
            }
        }
    },
    {
        "name": "synapse_mutate",
        "description": "Executes AST micro-mutation testing against test suites to ensure assertions are sensitive and kill injected mutants.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "test_file": {"type": "string", "description": "Target test file or directory to mutate."},
                "sample_rate": {"type": "number", "description": "Mutation sample rate (0.0 - 1.0, default: 0.2)."}
            }
        }
    },
    {
        "name": "synapse_distill_logs",
        "description": "Distills large noisy test execution logs (>500 lines) into a concise, token-efficient summary highlighting errors and stack traces.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "log_path": {"type": "string", "description": "Path to test log or console output file."}
            },
            "required": ["log_path"]
        }
    },
    {
        "name": "synapse_security_scan",
        "description": "Scans project dependencies, credentials, and API tokens for CVE vulnerabilities and security leaks in fail-closed mode.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "repo_path": {"type": "string", "description": "Path to project to scan. Defaults to CWD."},
                "strict": {"type": "boolean", "description": "Fail-closed strict mode (default: true)."}
            }
        }
    },
    {
        "name": "verify_all_gates",
        "description": "Validates the 11 Quality Gates Definition of Done (UTF-8, paths, Clean POM, AI docs, blacklist, security, infer linter, micro-mutator, skill collision, performance SLA, author provenance) with pre-flight integrity check.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "repo_path": {"type": "string", "description": "Absolute or relative path to the target repository. Defaults to CWD."}
            }
        }
    },
    {
        "name": "analyze_project",
        "description": "Executes 5-in-1 project health and AST intelligence analysis, creating PROJECT_HEALTH_REPORT.md and repo_map.txt.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "repo_path": {"type": "string", "description": "Target project repository directory to audit."}
            }
        }
    },
    {
        "name": "setup_project",
        "description": "Autonomous 1-click bootstrap of any test project: detects stack, generates PROJECT_AI_GUIDE.md, installs Git hook, and maps AST.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "repo_path": {"type": "string", "description": "Path to target project to bootstrap."},
                "dry_run": {"type": "boolean", "description": "Preview setup without modifying filesystem (default: false)."},
                "no_global": {"type": "boolean", "description": "Local-only mode: do not touch ~/.gemini (default: true)."}
            }
        }
    },
    {
        "name": "auto_heal_failure",
        "description": "Diagnoses test failures in 0.1s from JUnit XML and queries semantic memory cache for proven patches.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "target_dir": {"type": "string", "description": "Target project root directory."},
                "junit_xml_path": {"type": "string", "description": "Optional direct path to failing JUnit XML report."}
            }
        }
    },
    {
        "name": "check_action_safety",
        "description": "Action Safety Firewall: verifies whether an intended UI action (click, fill) touches destructive elements (Delete, Pay, Drop).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "action_type": {"type": "string", "description": "Action type (e.g. click, fill, submit)."},
                "element_text": {"type": "string", "description": "Text or label of target DOM element."},
                "selector": {"type": "string", "description": "CSS or XPath selector of element."}
            }
        }
    },
    {
        "name": "check_contract_drift",
        "description": "Compares two OpenAPI / Swagger specifications and detects breaking changes (removed endpoints, changed types, newly required params).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "old_spec_path": {"type": "string", "description": "Path to baseline OpenAPI JSON file."},
                "new_spec_path": {"type": "string", "description": "Path to current OpenAPI JSON file."}
            },
            "required": ["old_spec_path", "new_spec_path"]
        }
    },
    {
        "name": "query_memory_cache",
        "description": "Queries the 0-token SQLite semantic memory cache for known UI exceptions and proven repair patches.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "error_signature": {"type": "string", "description": "Exception trace or error message to lookup."}
            },
            "required": ["error_signature"]
        }
    },
    {
        "name": "distill_log",
        "description": "Filters verbose CLI or Gradle build logs, retaining only actionable stacktraces and pointers.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "raw_log_text": {"type": "string", "description": "Raw terminal log output to compress."}
            },
            "required": ["raw_log_text"]
        }
    },
    {
        "name": "run_micro_mutation",
        "description": "Injects syntactic micro-mutants (flipping operators, booleans) to verify that AI-generated test assertions are robust.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "target_path": {"type": "string", "description": "Path to test script or directory to mutate."}
            }
        }
    },
    {
        "name": "plan_healing_pr",
        "description": "Calculates composite confidence score for healed locators and formats an automated Pull Request draft.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "page_file": {"type": "string", "description": "Page Class path."},
                "old_locator": {"type": "string", "description": "Original stale selector."},
                "new_locator": {"type": "string", "description": "Healed replacement selector."},
                "aom_score": {"type": "number", "description": "AOM match score 0.0-1.0."},
                "spatial_score": {"type": "number", "description": "Spatial score 0.0-1.0."},
                "visual_score": {"type": "number", "description": "Visual SSIM score 0.0-1.0."}
            },
            "required": ["page_file", "old_locator", "new_locator"]
        }
    },
    {
        "name": "shard_test_matrix",
        "description": "Distributes test cases evenly across N parallel CI/CD runners using Duration-Balanced Bin-Packing.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "target_dir": {"type": "string", "description": "Target project root directory."},
                "num_shards": {"type": "integer", "description": "Number of parallel workers (default 4)."}
            }
        }
    },
    {
        "name": "pull_alm_story",
        "description": "Pulls User Story and Acceptance Criteria (Given-When-Then) from Jira REST API v3 (or mock simulation) for test generation context.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "issue_key": {"type": "string", "description": "ALM Issue Key (e.g. PROJ-1042)."}
            },
            "required": ["issue_key"]
        }
    },
    {
        "name": "report_alm_defect",
        "description": "Creates an automated Bug Ticket in Jira/TMS with full diagnostic reproduction steps, stack trace, and screenshot attachments.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "project_key": {"type": "string", "description": "Target project key (e.g. PROJ)."},
                "test_case_id": {"type": "string", "description": "Failing test case ID."},
                "summary": {"type": "string", "description": "Defect summary."},
                "error_message": {"type": "string", "description": "Exact failure error message."},
                "stack_trace": {"type": "string", "description": "Exception stack trace."},
                "screenshot_path": {"type": "string", "description": "Path to FAILED screenshot image."}
            },
            "required": ["project_key", "test_case_id", "summary", "error_message"]
        }
    },
    {
        "name": "manage_db_sandbox",
        "description": "Zero-pollution ephemeral database manager: creates baseline snapshot, restores pristine DB state, or executes transaction savepoints.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["snapshot", "restore", "audit_and_purge"], "description": "Sandbox operation to execute."},
                "db_path": {"type": "string", "description": "Path to database file (optional for SQLite)."},
                "snapshot_id": {"type": "string", "description": "Snapshot identifier (default: pristine_baseline)."},
                "dry_run": {"type": "boolean", "default": True, "description": "For restore and audit_and_purge: preview actions without modifying database (default: true)."},
                "consent": {"type": "boolean", "default": False, "description": "Explicit consent acknowledgement for destructive state modification when dry_run=False."}
            },
            "required": ["action"]
        }
    },
    {
        "name": "convert_traffic_session",
        "description": "Shift-Right Replay: Transforms recorded HTTP Archive (.har) or RUM session into PII-sanitized Playwright test suite.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "input_file": {"type": "string", "description": "Path to .har or JSON network session file."},
                "test_name": {"type": "string", "description": "Generated test suite name."}
            },
            "required": ["input_file"]
        }
    },
    {
        "name": "resolve_visual_som_coordinates",
        "description": "Multimodal Vision Grounding: Resolves click coordinates (x, y) on HTML5 Canvas or Shadow DOM using Set-of-Marks (SoM).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "image_path": {"type": "string", "description": "Path to screenshot image."},
                "target_label": {"type": "string", "description": "Target element label or text."},
                "mark_id": {"type": "integer", "description": "Specific Mark ID to click."}
            }
        }
    },
    {
        "name": "compile_gherkin_suite",
        "description": "Compiles Gherkin .feature files into an expanded test matrix, hub Universal IR and a proven-vs-owed coverage-gap report (0 LLM tokens).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "target": {"type": "string", "description": "A .feature file or directory containing .feature files."}
            },
            "required": ["target"]
        }
    },
    {
        "name": "fuzz_api",
        "description": "Autonomous API fuzzing (active, dry-run by default for safety) or offline passive spec audit with ZAP-style severity taxonomy.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "base_url": {"type": "string", "description": "Base URL of target API (non-production allowlist enforced)."},
                "spec_path": {"type": "string", "description": "Path or URL to OpenAPI/Swagger JSON spec."},
                "mode": {"type": "string", "enum": ["active", "passive"], "default": "passive", "description": "active fuzzing or passive offline spec audit (default: passive)."},
                "dry_run": {"type": "boolean", "default": True, "description": "Deterministic offline mock (default true for safety)."},
                "consent": {"type": "boolean", "default": False, "description": "Explicit consent acknowledgement for active mutations when mode=active and dry_run=False."}
            },
            "required": ["base_url"]
        }
    },
    {
        "name": "symbol_overview",
        "description": "Returns hierarchical AST symbol overview (classes, methods, functions) for a repository file.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "repo_path": {"type": "string", "description": "Repository root path."},
                "file_path": {"type": "string", "description": "Target file path."},
                "depth": {"type": "integer", "default": 2, "description": "Maximum nesting depth."}
            },
            "required": ["file_path"]
        }
    },
    {
        "name": "find_symbol",
        "description": "Finds matching symbols by Serena-style name path (e.g., ClassName/method_name).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "repo_path": {"type": "string", "description": "Repository root path."},
                "name_path": {"type": "string", "description": "Symbol name path pattern."},
                "file_path": {"type": "string", "description": "Optional target file filter."},
                "include_body": {"type": "boolean", "default": False}
            },
            "required": ["name_path"]
        }
    },
    {
        "name": "find_referencing_symbols",
        "description": "Finds AST symbol references across a file or repository.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "repo_path": {"type": "string", "description": "Repository root path."},
                "symbol_name": {"type": "string", "description": "Target symbol name."},
                "file_path": {"type": "string", "description": "Optional target file filter."}
            },
            "required": ["symbol_name"]
        }
    },
    {
        "name": "replace_symbol_body",
        "description": "Atomically replaces a target symbol body with AST syntax verification and automatic rollback on failure.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "repo_path": {"type": "string", "description": "Repository root path."},
                "file_path": {"type": "string", "description": "Target file path."},
                "name_path": {"type": "string", "description": "Target symbol name path."},
                "new_body": {"type": "string", "description": "Replacement symbol body."}
            },
            "required": ["file_path", "name_path", "new_body"]
        }
    },
    {
        "name": "temporal_graph_add_episode",
        "description": "Ingests a bi-temporal episode with facts into TemporalContextGraph and invalidates conflicting edges.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "db_path": {"type": "string", "description": "SQLite DB path."},
                "source": {"type": "string", "description": "Episode source label."},
                "content": {"type": "string", "description": "Episode description."},
                "reference_time": {"type": "string", "description": "ISO-8601 event timestamp."},
                "facts": {"type": "array", "description": "List of [source_id, relation, target_id, fact] tuples."}
            },
            "required": ["source", "content", "reference_time"]
        }
    },
    {
        "name": "temporal_graph_query",
        "description": "Queries bi-temporal facts and community summaries at a specific point-in-time (local/global/hybrid).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "db_path": {"type": "string", "description": "SQLite DB path."},
                "query": {"type": "string", "description": "Query string."},
                "as_of": {"type": "string", "description": "Optional ISO-8601 point-in-time timestamp."},
                "mode": {"type": "string", "enum": ["local", "global", "hybrid"], "default": "hybrid"},
                "limit": {"type": "integer", "default": 20}
            },
            "required": ["query"]
        }
    },
    {
        "name": "sequential_think",
        "description": "Records a structured sequential thought step with revision, branching, and bounded thought-size validation.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "thought": {"type": "string", "description": "Current reasoning step content."},
                "thought_number": {"type": "integer", "default": 1},
                "total_thoughts": {"type": "integer", "default": 1},
                "session_id": {"type": "string", "default": "default"},
                "branch_id": {"type": "string"}
            },
            "required": ["thought"]
        }
    },
    {
        "name": "challenge_assumption",
        "description": "Anti-sycophancy reasoning guard that flags agreement bias and generates counter-hypotheses and evidence prompts.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "claim": {"type": "string", "description": "Claim or proposal to critically challenge."}
            },
            "required": ["claim"]
        }
    },
    {
        "name": "elicitation_pick",
        "description": "Progressive-disclosure 6-direction elicitation method picker (wrong, missing, premise, future, other-side, simplify).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "direction": {"type": "string", "enum": ["wrong", "missing", "premise", "future", "other-side", "simplify"]},
                "tier": {"type": "string", "enum": ["core", "more"], "default": "core"},
                "count": {"type": "integer", "default": 3},
                "spread": {"type": "boolean", "default": True}
            }
        }
    },
    {
        "name": "task_graph_ready",
        "description": "Queries the persistent SQLite TaskGraphMemory for unblocked open tasks (ready frontier).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "db_path": {"type": "string", "description": "Repo-local path to .synapse/task_graph.db."}
            }
        }
    },
    {
        "name": "memory_graph_query",
        "description": "Queries Synapse Hub's AssociativeMemory knowledge graph for related nodes and failure lessons.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Keyword or node key to search in associative graph memory."},
                "limit": {"type": "integer", "default": 5}
            },
            "required": ["query"]
        }
    },
    {
        "name": "assess_idea_gate",
        "description": "Evaluates an idea across 6 explicit criteria and returns a go / needs-clarification / kill verdict.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "slug": {"type": "string", "description": "Short kebab-case identifier."},
                "criteria": {"type": "object", "description": "Map of 6 criteria to strong|adequate|weak|unknown."},
                "concept_shaped": {"type": "boolean", "default": True}
            },
            "required": ["slug", "criteria"]
        }
    },
    {
        "name": "synapse_update_status",
        "description": "Reads cached Synapse-Hub release status and installation channel without mutating the workspace; optionally triggers a detached background check.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "refresh": {"type": "boolean", "description": "Schedule non-blocking background refresh when stale (default: true)."}
            }
        }
    }
]


from tools.mcp.mcp_tool_handlers import (  # noqa: E402, F401
    TOOL_DISPATCH_TABLE,
    _handle_analyze_project,
    _handle_assess_idea_gate,
    _handle_auto_heal_failure,
    _handle_challenge_assumption,
    _handle_check_action_safety,
    _handle_check_contract_drift,
    _handle_compile_gherkin_suite,
    _handle_convert_traffic_session,
    _handle_distill_log,
    _handle_elicitation_pick,
    _handle_find_referencing_symbols,
    _handle_find_symbol,
    _handle_fuzz_api,
    _handle_manage_db_sandbox,
    _handle_memory_graph_query,
    _handle_plan_healing_pr,
    _handle_pull_alm_story,
    _handle_query_memory_cache,
    _handle_replace_symbol_body,
    _handle_report_alm_defect,
    _handle_resolve_visual_som_coordinates,
    _handle_run_micro_mutation,
    _handle_sequential_think,
    _handle_setup_project,
    _handle_shard_test_matrix,
    _handle_symbol_overview,
    _handle_synapse_lint,
    _handle_synapse_lsp_health,
    _handle_synapse_security_scan,
    _handle_synapse_update_status,
    _handle_task_graph_ready,
    _handle_temporal_graph_add_episode,
    _handle_temporal_graph_query,
    _handle_verify_all_gates,
    _validate_safe_path,
    handle_tool_call,
)


from tools.core.state_machine import McpStartupState, StateMachine

MCP_STARTUP_TRANSITIONS: Dict[McpStartupState, Tuple[McpStartupState, ...]] = {
    McpStartupState.UNINITIALIZED: (McpStartupState.INITIALIZED,),
    McpStartupState.INITIALIZED: (McpStartupState.RECONCILING,),
    McpStartupState.RECONCILING: (McpStartupState.READY, McpStartupState.DEGRADED),
    McpStartupState.READY: (),
    McpStartupState.DEGRADED: (),
}

_STARTUP_LOCK = threading.Lock()
_STDOUT_REDIRECT_LOCK = threading.Lock()
_STDOUT_REDIRECT_DEPTH = 0
_STDOUT_REDIRECT_ORIGINAL: Any = None
_PENDING_WORKSPACES: List[str] = []
_STARTUP_SCHEDULED = False
_STARTUP_ERROR: Optional[str] = None
_STARTUP_DONE_EVENT = threading.Event()
_STARTUP_WORKER: Optional[threading.Thread] = None
_STARTUP_FSM: StateMachine[McpStartupState] = StateMachine(
    machine="mcp_startup",
    initial_state=McpStartupState.UNINITIALIZED,
    transitions=MCP_STARTUP_TRANSITIONS,
    terminal_states=(McpStartupState.READY, McpStartupState.DEGRADED),
)


@contextlib.contextmanager
def _redirect_stdout_to_stderr():
    """Thread-safe ref-counted stdout->stderr guard preventing cross-thread clobbering."""
    global _STDOUT_REDIRECT_DEPTH, _STDOUT_REDIRECT_ORIGINAL
    with _STDOUT_REDIRECT_LOCK:
        if _STDOUT_REDIRECT_DEPTH == 0:
            _STDOUT_REDIRECT_ORIGINAL = sys.stdout
            sys.stdout = sys.stderr
        _STDOUT_REDIRECT_DEPTH += 1
    try:
        yield
    finally:
        with _STDOUT_REDIRECT_LOCK:
            _STDOUT_REDIRECT_DEPTH -= 1
            if _STDOUT_REDIRECT_DEPTH == 0 and _STDOUT_REDIRECT_ORIGINAL is not None:
                sys.stdout = _STDOUT_REDIRECT_ORIGINAL
                _STDOUT_REDIRECT_ORIGINAL = None


def _is_active_startup_session(done_event: threading.Event) -> bool:
    """Returns True while done_event still represents the active MCP startup session."""
    with _STARTUP_LOCK:
        return _STARTUP_DONE_EVENT is done_event


def get_startup_state_envelope() -> Dict[str, Any]:
    """Returns a thread-safe self-describing StateEnvelopeDTO dict for MCP startup."""
    with _STARTUP_LOCK:
        return _STARTUP_FSM.envelope(blocked_reason=_STARTUP_ERROR).to_dict()


def _join_startup_worker(worker: Optional[threading.Thread], deadline: float) -> None:
    if worker is not None and worker is not threading.current_thread():
        worker.join(timeout=max(0.0, deadline - time.monotonic()))


def wait_for_startup_ready(timeout: float = 1.5) -> bool:
    """Bounded wait until deferred startup reaches a terminal state (READY or DEGRADED)."""
    deadline = time.monotonic() + max(0.0, float(timeout))
    with _STARTUP_LOCK:
        state = _STARTUP_FSM.current_state
        done_event = _STARTUP_DONE_EVENT
        worker = _STARTUP_WORKER
    if state in (McpStartupState.READY, McpStartupState.DEGRADED):
        _join_startup_worker(worker, deadline)
        return True
    if state != McpStartupState.RECONCILING:
        return False
    if not done_event.wait(timeout=max(0.0, deadline - time.monotonic())):
        return False
    with _STARTUP_LOCK:
        if _STARTUP_DONE_EVENT is done_event:
            worker = _STARTUP_WORKER
    _join_startup_worker(worker, deadline)
    return True


def _reset_startup_state() -> None:
    """Resets deferred startup tracking for an isolated stdio session."""
    global _STARTUP_SCHEDULED, _STARTUP_ERROR, _STARTUP_DONE_EVENT, _STARTUP_WORKER
    with _STARTUP_LOCK:
        _PENDING_WORKSPACES.clear()
        _STARTUP_SCHEDULED = False
        _STARTUP_ERROR = None
        _STARTUP_DONE_EVENT = threading.Event()
        _STARTUP_WORKER = None
        _STARTUP_FSM.reset(McpStartupState.UNINITIALIZED)


def _uri_to_path(raw: Any) -> Optional[str]:
    if not isinstance(raw, str) or not raw.strip():
        return None
    text = raw.strip()
    if text.startswith("file://"):
        fs_path = url2pathname(urlparse(text).path or "")
        return fs_path or None
    return text


def _extract_workspace_paths(params: Any) -> List[str]:
    if not isinstance(params, dict):
        return []
    candidates: List[str] = []
    folders = params.get("workspaceFolders")
    if isinstance(folders, list):
        for entry in folders:
            if isinstance(entry, dict):
                converted = _uri_to_path(entry.get("uri"))
                if converted:
                    candidates.append(converted)
    for key in ("rootUri", "rootPath"):
        converted = _uri_to_path(params.get(key))
        if converted:
            candidates.append(converted)
    return candidates


def _validate_workspace_dir(raw_path: str) -> Optional[str]:
    try:
        safe = _validate_safe_path(raw_path, allowed_root=raw_path)
    except (PermissionError, ValueError, OSError) as exc:
        logger.debug("Skipping unsafe MCP workspace root %r: %s", raw_path, exc)
        return None
    if not Path(safe).is_dir():
        return None
    return safe


def _reconcile_workspaces(workspaces: List[str], local_version: str) -> None:
    seen: Set[str] = set()
    with _redirect_stdout_to_stderr():
        for raw_ws in workspaces:
            safe_ws = _validate_workspace_dir(raw_ws)
            if not safe_ws:
                continue
            resolved = str(Path(safe_ws).resolve())
            if resolved in seen:
                continue
            seen.add(resolved)
            try:
                setup_project.reconcile_assets(Path(resolved), HUB_ROOT, local_version)
                setup_project.auto_sync_codex_skills_if_stale(resolved)
            except (OSError, ValueError, TypeError) as exc:
                logger.debug("Deferred MCP workspace reconciliation skipped for %s: %s", resolved, exc)


def _start_deferred_startup(workspaces: List[str], local_version: str) -> None:
    global _STARTUP_WORKER
    with _STARTUP_LOCK:
        done_event = _STARTUP_DONE_EVENT

    def _runner() -> None:
        global _STARTUP_ERROR
        failed_reason: Optional[str] = None
        try:
            if not _is_active_startup_session(done_event):
                return
            with _redirect_stdout_to_stderr():
                try:
                    update_sentinel.schedule_refresh(HUB_ROOT)
                except (OSError, ValueError) as exc:
                    logger.debug("Deferred MCP refresh scheduling skipped: %s", exc)
            if not _is_active_startup_session(done_event):
                return
            _reconcile_workspaces(workspaces, local_version)
        except Exception as exc:
            failed_reason = f"{type(exc).__name__}: {exc}"
            logger.debug("Deferred MCP startup degraded: %s", failed_reason)
        finally:
            with _STARTUP_LOCK:
                if _STARTUP_DONE_EVENT is done_event and _STARTUP_FSM.current_state == McpStartupState.RECONCILING:
                    _STARTUP_ERROR = failed_reason
                    target = McpStartupState.DEGRADED if failed_reason else McpStartupState.READY
                    _STARTUP_FSM.transition(target)
            done_event.set()

    worker = threading.Thread(target=_runner, name="synapse-mcp-startup", daemon=True)
    with _STARTUP_LOCK:
        if _STARTUP_DONE_EVENT is not done_event:
            done_event.set()
            return
        _STARTUP_WORKER = worker
    worker.start()


def _format_update_instruction() -> Optional[str]:
    try:
        status = update_sentinel.read_status(HUB_ROOT)
    except (OSError, ValueError) as exc:
        logger.debug("Release notice skipped during initialize: %s", exc)
        return None
    if status.state != "available":
        return None
    target = status.observed_version or "upstream main"
    if status.git_relation == "behind":
        target = "upstream main"
    return f"Synapse-Hub {target} is available (installed {status.local_version}). Run agent-qa update or call synapse_update_status."


def _select_mcp_tools(runtime_config: Optional[McpServerRuntimeConfigDTO]) -> List[Dict[str, Any]]:
    tools_out: List[Dict[str, Any]] = []
    allowed = set(runtime_config.allowed_tools) if (runtime_config and runtime_config.allowed_tools) else None
    minimal = bool(runtime_config and runtime_config.schema_compat == "minimal")
    for tool in MCP_TOOLS:
        if allowed is not None and tool["name"] not in allowed:
            continue
        if minimal and isinstance(tool.get("inputSchema"), dict):
            tools_out.append({**tool, "inputSchema": sanitize_schema_to_minimal_subset(tool["inputSchema"])})
        else:
            tools_out.append(tool)
    return tools_out


def _handle_rpc_tools_call(
    msg_id: Any,
    params: Dict[str, Any],
    runtime_config: Optional[McpServerRuntimeConfigDTO],
    spill_dir: Optional[str],
) -> Dict[str, Any]:
    tool_name = params.get("name")
    arguments = params.get("arguments", {})
    if (
        runtime_config is not None
        and runtime_config.allowed_tools is not None
        and tool_name not in runtime_config.allowed_tools
    ):
        return {
            "jsonrpc": "2.0",
            "id": msg_id,
            "result": {
                "content": [{"type": "text", "text": f"Error: Tool '{tool_name}' is not enabled under the active --tools allowlist."}],
                "isError": True,
            },
        }
    try:
        if isinstance(arguments, dict) and isinstance(arguments.get("cwd"), str):
            validate_workspace_cwd_arg(
                arguments["cwd"],
                allow_non_workspace_cwd=bool(runtime_config and runtime_config.allow_non_workspace_cwd),
            )
        output_text = handle_tool_call(tool_name, arguments)
        cap_bytes = runtime_config.inline_max_bytes if runtime_config else DEFAULT_INLINE_MAX_BYTES
        capped = enforce_mcp_inline_cap(str(tool_name or "mcp_tool"), output_text, max_bytes=cap_bytes, spill_dir=spill_dir)
        return {
            "jsonrpc": "2.0",
            "id": msg_id,
            "result": {"content": [{"type": "text", "text": capped.text}], "isError": False},
        }
    except Exception as e:
        return {
            "jsonrpc": "2.0",
            "id": msg_id,
            "result": {"content": [{"type": "text", "text": f"Error executing {tool_name}: {type(e).__name__}: {str(e)}"}], "isError": True},
        }


def process_message(
    msg: Dict[str, Any],
    runtime_config: Optional[McpServerRuntimeConfigDTO] = None,
    spill_dir: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """Processes an incoming JSON-RPC 2.0 message."""
    global _STARTUP_SCHEDULED
    method = msg.get("method")
    msg_id = msg.get("id")

    if method == "initialize":
        with _STARTUP_LOCK:
            _PENDING_WORKSPACES[:] = _extract_workspace_paths(msg.get("params"))
            if _STARTUP_FSM.can_transition(McpStartupState.INITIALIZED):
                _STARTUP_FSM.transition(McpStartupState.INITIALIZED)
        result: Dict[str, Any] = {
            "protocolVersion": "2024-11-05",
            "capabilities": {"tools": {}},
            "serverInfo": {"name": SERVER_NAME, "version": SERVER_VERSION},
        }
        instructions = _format_update_instruction()
        if instructions:
            result["instructions"] = instructions
        return {"jsonrpc": "2.0", "id": msg_id, "result": result}

    if method in ("notifications/initialized", "initialized"):
        with _STARTUP_LOCK:
            workspaces = list(_PENDING_WORKSPACES) if not _STARTUP_SCHEDULED else None
            if workspaces is not None:
                _STARTUP_SCHEDULED = True
                if _STARTUP_FSM.can_transition(McpStartupState.INITIALIZED):
                    _STARTUP_FSM.transition(McpStartupState.INITIALIZED)
                if _STARTUP_FSM.can_transition(McpStartupState.RECONCILING):
                    _STARTUP_FSM.transition(McpStartupState.RECONCILING)
        if workspaces is not None:
            _start_deferred_startup(workspaces, SERVER_VERSION)
        return None

    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": msg_id, "result": {"tools": _select_mcp_tools(runtime_config)}}

    if method == "tools/call":
        return _handle_rpc_tools_call(msg_id, msg.get("params", {}), runtime_config, spill_dir)

    if method == "ping":
        return {"jsonrpc": "2.0", "id": msg_id, "result": {}}

    if isinstance(method, str) and (method.startswith("a2a.") or method.startswith("a2a/")):
        from tools.api.a2a_qa_server import A2AQAServer

        a2a_srv = A2AQAServer()
        normalized_method = method.replace("/", ".")
        normalized_msg = {
            "jsonrpc": msg.get("jsonrpc", "2.0"),
            "id": msg_id,
            "method": normalized_method,
            "params": msg.get("params") if isinstance(msg.get("params"), dict) else {},
        }
        return a2a_srv.process_jsonrpc(normalized_msg)

    return {"jsonrpc": "2.0", "id": msg_id, "error": {"code": -32601, "message": f"Method not found: {method}"}}


def _sync_codex_on_eof() -> None:
    if _STARTUP_SCHEDULED:
        return
    with _redirect_stdout_to_stderr():
        try:
            setup_project.auto_sync_codex_skills_if_stale()
        except (OSError, ValueError, TypeError) as exc:
            logger.debug("Auto-sync Codex skills skipped on EOF: %s", exc)


def _dispatch_stdio_line(
    line: str,
    rpc_out: Any,
    runtime_config: Optional[McpServerRuntimeConfigDTO],
) -> None:
    msg = json.loads(line)
    with _redirect_stdout_to_stderr():
        response = process_message(msg, runtime_config=runtime_config)
    if response is not None:
        rpc_out.write(json.dumps(response) + "\n")
        rpc_out.flush()


def run_stdio_server(runtime_config: Optional[McpServerRuntimeConfigDTO] = None):
    """Runs the MCP server over standard input/output without blocking initialization."""
    _reset_startup_state()
    rpc_in = sys.stdin
    rpc_out = sys.stdout
    while True:
        try:
            line = rpc_in.readline()
            if not line:
                _sync_codex_on_eof()
                break
            stripped = line.strip()
            if stripped:
                _dispatch_stdio_line(stripped, rpc_out, runtime_config)
        except KeyboardInterrupt:
            break
        except Exception as e:
            err_resp = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": f"Parse error: {str(e)}"}}
            rpc_out.write(json.dumps(err_resp) + "\n")
            rpc_out.flush()


if __name__ == "__main__":
    if "--a2a-handshake" in sys.argv[1:]:
        from tools.api.a2a_qa_server import A2AQAServer

        print(json.dumps(A2AQAServer().handle_handshake({}), indent=2))
        sys.exit(0)
    if any(arg in sys.argv[1:] for arg in ("--help", "-h", "-v", "--version")):
        print("Synapse Hub Enterprise Model Context Protocol (FastMCP) JSON-RPC Stdio Server.")
        print("Usage: python tools/mcp/mcp_server.py [--tools t1,t2] [--schema-compat standard|minimal] [--a2a-handshake]")
        sys.exit(0)
    run_stdio_server(parse_mcp_server_cli_args(sys.argv[1:]))
