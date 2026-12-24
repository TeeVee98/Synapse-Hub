# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
"""Unit tests for M1 ADR-0089 and typed Computer Use contracts."""

from __future__ import annotations

import ast
from dataclasses import FrozenInstanceError, fields, is_dataclass
import importlib
from pathlib import Path
from types import ModuleType
from typing import get_args
import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
CONTRACTS_PATH = REPO_ROOT / "tools" / "computer_use" / "contracts.py"
ADR_PATH = REPO_ROOT / "docs" / "adr" / "ADR-0089-hybrid-synapse-computer-use-engine.md"

EXPECTED_ERROR_CODES = (
    "CU_E001_SIDECAR_UNAVAILABLE",
    "CU_E002_OWNER_PROOF_FAILED",
    "CU_E003_PERMISSION_DENIED",
    "CU_E004_PASSWORD_MASK_HOLD",
    "CU_E005_POLICY_BLOCKED",
    "CU_E006_PROMPT_INJECTION_DETECTED",
    "CU_E007_KILLSWITCH_TRIPPED",
    "CU_E008_HUMAN_TAKEOVER",
    "CU_E009_STALE_TARGET",
    "CU_E010_ASSERTION_MUTATION_FORBIDDEN",
)

EXPECTED_DTO_NAMES = (
    "CuSidecarCapabilitiesDTO",
    "CuPolicyDecisionDTO",
    "CuRouteDecisionDTO",
    "CuSurfaceSelectionDTO",
    "CuTranscriptDTO",
    "CuHealProposalDTO",
    "CuActionReceiptDTO",
    "LiveActionStepDTO",
    "LiveTurnPlanDTO",
    "TestCaseStepDTO",
    "LiveSessionResultDTO",
)


def _load_contracts() -> ModuleType:
    """Load tools.computer_use.contracts, failing with AssertionError if missing."""
    assert CONTRACTS_PATH.is_file(), f"Missing contract module: {CONTRACTS_PATH}"
    return importlib.import_module("tools.computer_use.contracts")


def test_cu_contracts_positive_literals_and_dtos() -> None:
    """Positive: verify literals, frozen DTO construction, and protocol symbols."""
    cu_contracts = _load_contracts()
    assert get_args(cu_contracts.CuMode) == (
        "read-only",
        "dry-run",
        "background",
        "drive",
    )
    assert get_args(cu_contracts.PlannerBackend) == (
        "host_mcp",
        "agy_cli",
        "codex_cli",
        "claude_cli",
        "gemini_cli",
        "ollama_local",
    )
    assert get_args(cu_contracts.ExecutionSurface) == (
        "instant",
        "cli_api",
        "playwright",
        "appium",
        "desktop_ax",
        "visual_som",
        "coordinate",
    )
    assert get_args(cu_contracts.CuErrorCode) == EXPECTED_ERROR_CODES

    step = cu_contracts.LiveActionStepDTO(
        surface="playwright",
        action="click",
        target="button[type='submit']",
        value="",
        requires_confirmation=False,
    )
    plan = cu_contracts.LiveTurnPlanDTO(
        steps=(step,),
        done=False,
        summary="Submit login form",
        needs_human_reason=None,
    )
    result = cu_contracts.LiveSessionResultDTO(
        status="done",
        turns=1,
        passed_steps=1,
        failed_steps=0,
        evidence_dir=".synapse/runtime/cu/test",
    )
    assert plan.steps[0].target == "button[type='submit']"
    assert result.status == "done"
    assert result.bug_draft is None
    assert hasattr(cu_contracts, "ObservationProvider")
    assert hasattr(cu_contracts, "ActionDriver")
    assert hasattr(cu_contracts, "SpeechToTextProvider")


def test_cu_contracts_negative_dtos_are_immutable_and_reject_mutation() -> None:
    """Negative: frozen DTOs reject field reassignment with FrozenInstanceError."""
    cu_contracts = _load_contracts()
    decision = cu_contracts.CuPolicyDecisionDTO(
        allowed=False,
        requires_confirmation=True,
        effective_mode="read-only",
        reason="Denied by policy",
        error_code="CU_E005_POLICY_BLOCKED",
    )
    with pytest.raises(FrozenInstanceError):
        decision.allowed = True  # type: ignore[misc]

    for dto_name in EXPECTED_DTO_NAMES:
        dto_cls = getattr(cu_contracts, dto_name)
        assert is_dataclass(dto_cls), f"{dto_name} must be a dataclass"
        assert dto_cls.__dataclass_params__.frozen is True, (
            f"{dto_name} must be frozen"
        )


def test_cu_contracts_boundary_zero_bare_any_and_empty_defaults() -> None:
    """Boundary: enforce zero bare Any annotations and clean empty defaults."""
    cu_contracts = _load_contracts()
    source = CONTRACTS_PATH.read_text(encoding="utf-8")
    tree = ast.parse(source, filename=str(CONTRACTS_PATH))
    for node in ast.walk(tree):
        if isinstance(node, ast.Name) and node.id == "Any":
            raise AssertionError("Bare Any annotation is forbidden in contracts.py")
        if isinstance(node, ast.ImportFrom):
            imported = {alias.name for alias in node.names}
            assert "Any" not in imported, "Importing Any is forbidden in contracts.py"

    route = cu_contracts.CuRouteDecisionDTO(
        matched_instant=False,
        canonical_action="",
        target_surface="cli_api",
        latency_ms=0.0,
        confidence=0.0,
    )
    assert route.arguments == ()

    tc_step = cu_contracts.TestCaseStepDTO(
        tc_id="TC-01",
        step_no=1,
        action="",
        test_data="",
        expected_result="",
    )
    assert tc_step.action == ""
    assert len(fields(cu_contracts.CuActionReceiptDTO)) == 8


def test_cu_contracts_cli_resilience_adr_and_utf8_no_bom() -> None:
    """Resilience & Contract: verify ADR-0089 content and UTF-8 No BOM invariant."""
    assert ADR_PATH.is_file(), "ADR-0089 must exist"
    adr_bytes = ADR_PATH.read_bytes()
    contracts_bytes = CONTRACTS_PATH.read_bytes()
    assert not adr_bytes.startswith(b"\xef\xbb\xbf")
    assert not contracts_bytes.startswith(b"\xef\xbb\xbf")

    adr_text = adr_bytes.decode("utf-8")
    assert "ADR-0089" in adr_text
    assert "Branch B" in adr_text
    assert "Thế Vị (@TeeVee98)" in adr_text
    assert "dependencies = []" in adr_text
    assert "P3" in adr_text
