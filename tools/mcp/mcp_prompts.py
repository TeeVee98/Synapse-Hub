#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License

"""tools/mcp/mcp_prompts.py — MCP 2025/2026 Native Workflow Prompts Engine.

Zero-cycle leaf module exposing Synapse Hub's 7 native workflows
(`/solo`, `/super-plan`, `/manual`, `/review`, `/debug`, `/ship`, `/teamwork`)
via standard MCP `prompts/list` and `prompts/get` so AI IDEs (Claude Desktop,
Cursor, Windsurf, Antigravity, Codex) invoke workflows without bridge files.
Must NOT import `tools.mcp.mcp_server`.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, FrozenSet, List, Literal, Optional, Tuple
from urllib.parse import unquote

MAX_PROMPT_ARG_CHARS: int = 4096
_PATH_ARG_NAMES: FrozenSet[str] = frozenset({"plan_path", "spec_path", "trace_path"})
_VALID_PROFILES: FrozenSet[str] = frozenset({"code", "manual"})


class McpPromptError(Exception):
    """Raised on unknown prompt name or invalid/missing required arguments (-32602)."""

    def __init__(self, message: str, code: int = -32602) -> None:
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class McpPromptArgumentDTO:
    name: str
    description: str
    required: bool = False

    def to_mcp_dict(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "description": self.description,
            "required": self.required,
        }


@dataclass(frozen=True)
class McpPromptDTO:
    name: str
    description: str
    arguments: Tuple[McpPromptArgumentDTO, ...]

    def to_mcp_dict(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "description": self.description,
            "arguments": [arg.to_mcp_dict() for arg in self.arguments],
        }


@dataclass(frozen=True)
class McpPromptMessageDTO:
    role: Literal["user", "assistant"]
    text: str

    def to_mcp_dict(self) -> Dict[str, Any]:
        return {
            "role": self.role,
            "content": {"type": "text", "text": self.text},
        }


@dataclass(frozen=True)
class McpPromptGetResultDTO:
    description: str
    messages: Tuple[McpPromptMessageDTO, ...]

    def to_mcp_dict(self) -> Dict[str, Any]:
        return {
            "description": self.description,
            "messages": [msg.to_mcp_dict() for msg in self.messages],
        }


_PROMPT_CATALOG: Tuple[McpPromptDTO, ...] = (
    McpPromptDTO(
        name="solo",
        description="Run Synapse Hub Single-Agent Verification Loop (/solo): Red -> Blue -> Purple with HMAC receipts and >=80% live mutation.",
        arguments=(
            McpPromptArgumentDTO("task", "Concrete implementation or fix goal to execute sequentially.", required=True),
            McpPromptArgumentDTO("plan_path", "Optional Super-Plan markdown path (e.g. .synapse/plans/feature.md).", required=False),
            McpPromptArgumentDTO("files", "Optional comma-separated target file paths.", required=False),
        ),
    ),
    McpPromptDTO(
        name="super-plan",
        description="Run Synapse Hub Deep Spec-Driven Planning Pipeline (/super-plan): Risk Routing, Ambiguity Gate, N-File DAG, and 12-Mutant Audit.",
        arguments=(
            McpPromptArgumentDTO("task", "Feature, refactor, or QA objective to plan.", required=True),
            McpPromptArgumentDTO("files", "Optional comma-separated candidate file paths.", required=False),
            McpPromptArgumentDTO("profile", "Planning profile: code (default) or manual.", required=False),
        ),
    ),
    McpPromptDTO(
        name="manual",
        description="Run Synapse Hub Manual QA & ISO/IEC/IEEE 29119-3 workflow (/manual): BRD audit, 25-field matrix, RTM coverage, and spec-mutation.",
        arguments=(
            McpPromptArgumentDTO("spec_path", "Path to BRD, SRS, user story, or feature specification.", required=True),
            McpPromptArgumentDTO("scope", "Optional screen, module, or release scope filter.", required=False),
        ),
    ),
    McpPromptDTO(
        name="review",
        description="Run Synapse Hub Closed-Loop Adversarial Code Review (/review) reconciling diffs, AST callers, and HMAC receipts.",
        arguments=(
            McpPromptArgumentDTO("target", "Optional target file, directory, or diff scope.", required=False),
            McpPromptArgumentDTO("plan_path", "Optional Super-Plan path to verify contract conformance.", required=False),
        ),
    ),
    McpPromptDTO(
        name="debug",
        description="Run Synapse Hub Root-Cause Triage & Surgical Bug-Fix workflow (/debug): isolate fault, reproduce Red test, fix minimally.",
        arguments=(
            McpPromptArgumentDTO("symptom", "Observed failure message, stack trace summary, or defect symptom.", required=True),
            McpPromptArgumentDTO("trace_path", "Optional path to failing log, JUnit XML, or trace artifact.", required=False),
        ),
    ),
    McpPromptDTO(
        name="ship",
        description="Run Synapse Hub Post-Review Closure workflow (/ship): final DoD verification, ADR archiving, and workspace cleanup.",
        arguments=(
            McpPromptArgumentDTO("plan_path", "Optional completed Super-Plan path to harvest and clean up.", required=False),
            McpPromptArgumentDTO("scope", "Optional release or PR closure notes.", required=False),
        ),
    ),
    McpPromptDTO(
        name="teamwork",
        description="Run Synapse Hub Opt-In Multi-Agent Parallel Execution (/teamwork) for strictly disjoint [PARALLEL_OK] plan milestones.",
        arguments=(
            McpPromptArgumentDTO("plan_path", "Validated Super-Plan path containing disjoint [PARALLEL_OK] milestones.", required=True),
            McpPromptArgumentDTO("max_workers", "Optional maximum parallel workers (1-8).", required=False),
        ),
    ),
)

_PROMPT_BY_NAME: Dict[str, McpPromptDTO] = {p.name: p for p in _PROMPT_CATALOG}


def list_prompts(hub_root: str) -> List[McpPromptDTO]:
    """Lists native Synapse Hub workflow prompts."""
    _ = hub_root
    return list(_PROMPT_CATALOG)


def _normalize_prompt_name(name: str) -> str:
    if not isinstance(name, str) or not name.strip():
        raise McpPromptError("Prompt name must be a non-empty string.", code=-32602)
    cleaned = name.strip()
    if cleaned.startswith("/"):
        cleaned = cleaned[1:]
    if cleaned not in _PROMPT_BY_NAME:
        raise McpPromptError(f"Unknown MCP prompt: {name!r}", code=-32602)
    return cleaned


def _validate_arg_value(arg_name: str, raw_val: Any) -> str:
    if not isinstance(raw_val, str):
        raise McpPromptError(f"Argument '{arg_name}' must be a string.", code=-32602)
    if "\0" in raw_val:
        raise McpPromptError(f"Invalid control characters in argument '{arg_name}'.", code=-32602)
    if len(raw_val) > MAX_PROMPT_ARG_CHARS:
        raise McpPromptError(
            f"Argument '{arg_name}' exceeds maximum length ({MAX_PROMPT_ARG_CHARS} chars).",
            code=-32602,
        )
    value = raw_val.strip()
    if arg_name in _PATH_ARG_NAMES and value:
        decoded = unquote(value)
        if ".." in value or ".." in decoded or "\\" in value or "\\" in decoded or os.path.isabs(value):
            raise McpPromptError(f"Unsafe path in argument '{arg_name}': {value!r}", code=-32602)
    if arg_name == "profile" and value and value not in _VALID_PROFILES:
        raise McpPromptError(f"Invalid profile {value!r} (expected 'code' or 'manual').", code=-32602)
    if arg_name == "max_workers" and value:
        if not value.isdigit() or not (1 <= int(value) <= 8):
            raise McpPromptError("Argument 'max_workers' must be an integer between 1 and 8.", code=-32602)
    return value


def _load_workflow_markdown(prompt_name: str, hub_root: str) -> str:
    root = Path(hub_root).resolve()
    candidates = (
        root / ".agent" / "skills" / prompt_name / "SKILL.md",
        root / "ai-agents" / "workflows" / f"{prompt_name}.md",
    )
    for candidate in candidates:
        resolved = candidate.resolve()
        root_norm = os.path.normcase(str(root))
        res_norm = os.path.normcase(str(resolved))
        if (res_norm == root_norm or res_norm.startswith(root_norm + os.sep)) and resolved.is_file():
            return resolved.read_text(encoding="utf-8", errors="replace")
    return (
        f"# /{prompt_name} — Synapse Hub Workflow\n\n"
        f"Execute the Synapse Hub `/{prompt_name}` protocol adhering strictly to AGENTS.md invariants.\n"
    )


_PROMPT_COMPLETION_CHOICES: Dict[Tuple[str, str], Tuple[str, ...]] = {
    ("super-plan", "profile"): ("code", "manual"),
    ("teamwork", "max_workers"): ("1", "2", "3", "4", "6", "8"),
}


def complete_prompt_argument(
    prompt_name: str,
    arg_name: str,
    prefix: str,
    limit: int = 25,
) -> Dict[str, Any]:
    """Returns MCP completion/complete suggestions for a registered prompt argument."""
    if not isinstance(limit, int) or isinstance(limit, bool) or limit < 1:
        raise McpPromptError("Completion limit must be a positive integer.", code=-32602)
    canonical = _normalize_prompt_name(prompt_name)
    needle = (prefix or "").strip().lower()
    choices = list(_PROMPT_COMPLETION_CHOICES.get((canonical, arg_name), ()))
    matched = [c for c in choices if c.lower().startswith(needle)] if needle else choices
    sliced = matched[:limit]
    return {
        "completion": {
            "values": sliced,
            "total": len(matched),
            "hasMore": len(matched) > len(sliced),
        }
    }


def get_prompt(
    name: str,
    arguments: Optional[Dict[str, str]],
    hub_root: str,
) -> McpPromptGetResultDTO:
    """Validates prompt name and arguments, loads SKILL.md, and renders MCP prompt messages."""
    canonical = _normalize_prompt_name(name)
    spec = _PROMPT_BY_NAME[canonical]

    if arguments is None:
        raw_args: Dict[str, Any] = {}
    elif isinstance(arguments, dict):
        raw_args = arguments
    else:
        raise McpPromptError("Prompt arguments must be a JSON object.", code=-32602)

    validated: Dict[str, str] = {}
    for arg_spec in spec.arguments:
        if arg_spec.name in raw_args and raw_args[arg_spec.name] is not None:
            cleaned = _validate_arg_value(arg_spec.name, raw_args[arg_spec.name])
            if cleaned:
                validated[arg_spec.name] = cleaned
        if arg_spec.required and arg_spec.name not in validated:
            raise McpPromptError(
                f"Missing required argument '{arg_spec.name}' for prompt '{canonical}'.",
                code=-32602,
            )

    protocol_body = _load_workflow_markdown(canonical, hub_root)
    context_lines = [f"- **{k}:** {v}" for k, v in validated.items()]
    context_section = "\n".join(context_lines) if context_lines else "- *(No extra parameters provided)*"
    rendered = (
        f"{protocol_body.rstrip()}\n\n"
        f"---\n"
        f"## Active Invocation Parameters (`/{canonical}`)\n"
        f"{context_section}\n"
    )
    return McpPromptGetResultDTO(
        description=spec.description,
        messages=(McpPromptMessageDTO(role="user", text=rendered),),
    )
