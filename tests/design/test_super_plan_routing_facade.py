#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""
tests/design/test_super_plan_routing_facade.py — 4-Scenario Parity & Boundary Suite for M6
-----------------------------------------------------------------------------------
Verifies facade-preserving extraction of `tools/design/super_plan_routing.py` from
`tools/design/super_plan_engine.py`.
"""

from __future__ import annotations

import ast
import importlib
from dataclasses import FrozenInstanceError
from pathlib import Path
import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent.parent

REQUIRED_ROUTING_SYMBOLS = (
    "PlanningTier",
    "RiskMetricDTO",
    "WorkflowResearchCueDTO",
    "FacadeExportParityDTO",
    "calculate_risk_routing",
    "check_ambiguities",
    "assess_intent_clarity",
    "extract_file_signatures",
    "synthesize_cognitive_planning_brief",
    "run_pre_plan_research",
    "detect_active_host",
    "assess_pre_plan_model_fit",
    "verify_facade_export_parity",
)


def test_super_plan_routing_facade_positive_parity() -> None:
    """Positive: Extracted module and super_plan_engine facade expose identical contracts and outputs."""
    from tools.design import super_plan_engine, super_plan_routing

    parity = super_plan_routing.verify_facade_export_parity(
        facade_module="tools.design.super_plan_engine",
        extracted_module="tools.design.super_plan_routing",
        required_symbols=REQUIRED_ROUTING_SYMBOLS,
    )
    assert parity.is_parity_valid is True
    assert parity.missing_symbols == ()
    assert set(REQUIRED_ROUTING_SYMBOLS).issubset(set(parity.exported_symbols))

    with pytest.raises(FrozenInstanceError):
        parity.is_parity_valid = False  # type: ignore[misc]

    # Behavioral equivalence for routing and ambiguity check
    tier1, metric1 = super_plan_engine.calculate_risk_routing(
        "Update README docs", ["README.md"], repo_root=str(REPO_ROOT)
    )
    tier2, metric2 = super_plan_routing.calculate_risk_routing(
        "Update README docs", ["README.md"], repo_root=str(REPO_ROOT)
    )
    assert tier1 == tier2
    assert metric1.risk_score == metric2.risk_score

    amb1 = super_plan_engine.check_ambiguities("in-memory cache, no redis")
    amb2 = super_plan_routing.check_ambiguities("in-memory cache, no redis")
    assert amb1 == amb2


def test_super_plan_routing_facade_negative_missing_symbol_detection() -> None:
    """Negative: verify_facade_export_parity flags missing symbols and invalid module names safely."""
    from tools.design.super_plan_routing import verify_facade_export_parity

    missing_res = verify_facade_export_parity(
        facade_module="tools.design.super_plan_engine",
        extracted_module="tools.design.super_plan_routing",
        required_symbols=("calculate_risk_routing", "nonexistent_facade_symbol_404"),
    )
    assert missing_res.is_parity_valid is False
    assert "nonexistent_facade_symbol_404" in missing_res.missing_symbols

    bad_mod_res = verify_facade_export_parity(
        facade_module="tools.design.does_not_exist_xyz",
        extracted_module="tools.design.super_plan_routing",
        required_symbols=("calculate_risk_routing",),
    )
    assert bad_mod_res.is_parity_valid is False
    assert "calculate_risk_routing" in bad_mod_res.missing_symbols


def test_super_plan_routing_facade_boundary_empty_inputs() -> None:
    """Boundary: Empty required symbols, empty task strings, and empty file lists handled safely."""
    from tools.design import super_plan_routing

    empty_parity = super_plan_routing.verify_facade_export_parity(
        facade_module="tools.design.super_plan_engine",
        extracted_module="tools.design.super_plan_routing",
        required_symbols=(),
    )
    assert empty_parity.is_parity_valid is True
    assert empty_parity.exported_symbols == ()
    assert empty_parity.missing_symbols == ()

    tier, metric = super_plan_routing.calculate_risk_routing("", [], repo_root=str(REPO_ROOT))
    assert metric.risk_score >= 0.0
    assert tier in tuple(super_plan_routing.PlanningTier)


def test_super_plan_routing_resilience_acyclic_and_size_reduction() -> None:
    """Resilience/Architecture: super_plan_routing must not import super_plan_engine and must shrink the monolith."""
    routing_path = REPO_ROOT / "tools" / "design" / "super_plan_routing.py"
    engine_path = REPO_ROOT / "tools" / "design" / "super_plan_engine.py"
    assert routing_path.is_file()

    tree = ast.parse(routing_path.read_text(encoding="utf-8"))
    imported = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module)
        elif isinstance(node, ast.Import):
            for alias in node.names:
                imported.add(alias.name)
    assert not any("super_plan_engine" in m for m in imported), f"Circular import detected: {imported}"

    engine_loc = len(engine_path.read_text(encoding="utf-8").splitlines())
    assert engine_loc < 2400, f"Expected super_plan_engine.py to drop below 2400 LOC after extraction, got {engine_loc}"

    # Repeated idempotent reload/import
    mod_a = importlib.import_module("tools.design.super_plan_routing")
    mod_b = importlib.import_module("tools.design.super_plan_routing")
    assert mod_a is mod_b
