#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""4-scenario TDD tests for tools/mcp/mcp_prompts.py (MCP 2025/2026 Prompts)."""

from __future__ import annotations

import ast
from dataclasses import FrozenInstanceError
from pathlib import Path

import pytest

HUB_ROOT = str(Path(__file__).resolve().parent.parent.parent)


def test_positive_list_and_get_all_seven_workflow_prompts() -> None:
    """Positive: lists all 7 Synapse workflows and renders canonical SKILL.md prompts with arguments."""
    from tools.mcp.mcp_prompts import get_prompt, list_prompts

    prompts = list_prompts(HUB_ROOT)
    names = [p.name for p in prompts]
    expected = ["solo", "super-plan", "manual", "review", "debug", "ship", "teamwork"]
    assert names == expected

    by_name = {p.name: p for p in prompts}
    expected_arg_requirements = {
        "solo": {"task": True, "plan_path": False, "files": False},
        "super-plan": {"task": True, "files": False, "profile": False},
        "manual": {"spec_path": True, "scope": False},
        "review": {"target": False, "plan_path": False},
        "debug": {"symptom": True, "trace_path": False},
        "ship": {"plan_path": False, "scope": False},
        "teamwork": {"plan_path": True, "max_workers": False},
    }
    for pname, expected_map in expected_arg_requirements.items():
        actual_map = {a.name: a.required for a in by_name[pname].arguments}
        assert actual_map == expected_map

    solo_res = get_prompt(
        "solo",
        {"task": "Implement token refresh retry", "plan_path": ".synapse/plans/token.md"},
        HUB_ROOT,
    )
    assert len(solo_res.messages) == 1
    assert solo_res.messages[0].role == "user"
    assert "/solo" in solo_res.messages[0].text
    assert "Implement token refresh retry" in solo_res.messages[0].text
    assert ".synapse/plans/token.md" in solo_res.messages[0].text

    # Leading slash normalization ("/super-plan" -> "super-plan")
    plan_res = get_prompt("/super-plan", {"task": "Upgrade MCP server", "profile": "code"}, HUB_ROOT)
    assert "/super-plan" in plan_res.messages[0].text
    assert "Upgrade MCP server" in plan_res.messages[0].text

    manual_res = get_prompt("manual", {"spec_path": "docs/brd.md", "scope": "Checkout"}, HUB_ROOT)
    assert "docs/brd.md" in manual_res.messages[0].text

    review_res = get_prompt("review", {}, HUB_ROOT)
    assert "/review" in review_res.messages[0].text

    debug_res = get_prompt("debug", {"symptom": "AssertionError in test_auth"}, HUB_ROOT)
    assert "AssertionError in test_auth" in debug_res.messages[0].text

    ship_res = get_prompt("ship", None, HUB_ROOT)
    assert "/ship" in ship_res.messages[0].text

    teamwork_res = get_prompt(
        "teamwork",
        {"plan_path": ".synapse/plans/multi.md", "max_workers": "2"},
        HUB_ROOT,
    )
    assert ".synapse/plans/multi.md" in teamwork_res.messages[0].text

    from tools.mcp.mcp_prompts import complete_prompt_argument

    comp_profile = complete_prompt_argument("super-plan", "profile", "co")
    assert comp_profile["completion"]["values"] == ["code"]
    assert comp_profile["completion"]["total"] == 1
    assert comp_profile["completion"]["hasMore"] is False

    comp_workers = complete_prompt_argument("teamwork", "max_workers", "", limit=2)
    assert len(comp_workers["completion"]["values"]) == 2
    assert comp_workers["completion"]["hasMore"] is True


def test_negative_rejects_unknown_prompt_missing_required_and_unsafe_args() -> None:
    """Negative: fails closed with -32602 on unknown prompt, missing required args, traversal, and bad enums."""
    from tools.mcp.mcp_prompts import McpPromptError, get_prompt

    for bad_name in ("", "   ", "unknown-workflow", "../solo"):
        with pytest.raises(McpPromptError) as exc_info:
            get_prompt(bad_name, {}, HUB_ROOT)
        assert exc_info.value.code == -32602

    with pytest.raises(McpPromptError, match="non-empty string"):
        get_prompt(None, {}, HUB_ROOT)  # type: ignore[arg-type]

    # Missing required argument
    with pytest.raises(McpPromptError, match="Missing required argument"):
        get_prompt("solo", {}, HUB_ROOT)
    with pytest.raises(McpPromptError, match="Missing required argument"):
        get_prompt("manual", None, HUB_ROOT)
    with pytest.raises(McpPromptError, match="Missing required argument"):
        get_prompt("debug", {"symptom": "   "}, HUB_ROOT)

    # Path traversal / null bytes in path arguments
    with pytest.raises(McpPromptError, match="Unsafe path"):
        get_prompt("solo", {"task": "ok", "plan_path": "../../etc/passwd"}, HUB_ROOT)
    with pytest.raises(McpPromptError, match="Unsafe path"):
        get_prompt("manual", {"spec_path": "docs\\..\\secret.md"}, HUB_ROOT)
    with pytest.raises(McpPromptError, match="Invalid control characters"):
        get_prompt("debug", {"symptom": "crash\x00here"}, HUB_ROOT)

    # Enum / integer bounds
    with pytest.raises(McpPromptError, match="Invalid profile"):
        get_prompt("super-plan", {"task": "ok", "profile": "invalid"}, HUB_ROOT)
    with pytest.raises(McpPromptError, match="max_workers"):
        get_prompt("teamwork", {"plan_path": ".synapse/plans/a.md", "max_workers": "0"}, HUB_ROOT)
    with pytest.raises(McpPromptError, match="max_workers"):
        get_prompt("teamwork", {"plan_path": ".synapse/plans/a.md", "max_workers": "abc"}, HUB_ROOT)


def test_boundary_argument_length_cap_and_workflow_fallback(tmp_path: Path) -> None:
    """Boundary: exact 4096-char boundary passes, 4097 fails, and fallback workflow file loads cleanly."""
    from tools.mcp.mcp_prompts import MAX_PROMPT_ARG_CHARS, McpPromptError, get_prompt

    exact_ok = get_prompt("solo", {"task": "A" * MAX_PROMPT_ARG_CHARS}, HUB_ROOT)
    assert len(exact_ok.messages) == 1

    with pytest.raises(McpPromptError, match="exceeds maximum length"):
        get_prompt("solo", {"task": "A" * (MAX_PROMPT_ARG_CHARS + 1)}, HUB_ROOT)

    with pytest.raises(McpPromptError, match="must be a JSON object"):
        get_prompt("solo", ["not-a-dict"], HUB_ROOT)  # type: ignore[arg-type]

    # Fallback to ai-agents/workflows/<name>.md when .agent/skills/<name>/SKILL.md is absent
    wf_dir = tmp_path / "ai-agents" / "workflows"
    wf_dir.mkdir(parents=True)
    (wf_dir / "solo.md").write_text("# Fallback Solo Workflow\nRun TDD loop.", encoding="utf-8")
    fallback_res = get_prompt("solo", {"task": "Test fallback"}, str(tmp_path))
    assert "Fallback Solo Workflow" in fallback_res.messages[0].text

    # Fallback when neither file exists (clean minimal instruction, no crash)
    empty_hub = tmp_path / "empty_hub"
    empty_hub.mkdir()
    minimal_res = get_prompt("review", {}, str(empty_hub))
    assert "review" in minimal_res.messages[0].text.lower()


def test_resilience_dto_serialization_immutability_and_zero_cycle() -> None:
    """Resilience / Contract: frozen DTOs, exact MCP JSON schema, idempotency, and zero mcp_server import."""
    from tools.mcp.mcp_prompts import (
        McpPromptArgumentDTO,
        McpPromptDTO,
        McpPromptGetResultDTO,
        McpPromptMessageDTO,
        get_prompt,
        list_prompts,
    )

    arg_dto = McpPromptArgumentDTO("task", "Task description")
    assert arg_dto.required is False
    prompt_dto = McpPromptDTO("solo", "Solo loop", (arg_dto,))
    msg_dto = McpPromptMessageDTO("user", "Hello")
    res_dto = McpPromptGetResultDTO("Solo loop", (msg_dto,))

    for immutable_dto, field_name in (
        (arg_dto, "name"),
        (prompt_dto, "name"),
        (msg_dto, "text"),
        (res_dto, "description"),
    ):
        with pytest.raises(FrozenInstanceError):
            setattr(immutable_dto, field_name, "mutated")

    p_dict = list_prompts(HUB_ROOT)[0].to_mcp_dict()
    assert set(p_dict.keys()) == {"name", "description", "arguments"}
    assert set(p_dict["arguments"][0].keys()) == {"name", "description", "required"}

    g1 = get_prompt("solo", {"task": "Verify idempotency"}, HUB_ROOT).to_mcp_dict()
    g2 = get_prompt("solo", {"task": "Verify idempotency"}, HUB_ROOT).to_mcp_dict()
    assert g1 == g2
    assert set(g1.keys()) == {"description", "messages"}
    assert g1["messages"][0]["role"] == "user"
    assert g1["messages"][0]["content"]["type"] == "text"

    src_path = Path(HUB_ROOT) / "tools" / "mcp" / "mcp_prompts.py"
    tree = ast.parse(src_path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                assert "mcp_server" not in alias.name
        elif isinstance(node, ast.ImportFrom):
            assert "mcp_server" not in (node.module or "")
