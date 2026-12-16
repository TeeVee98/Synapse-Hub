#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Consolidated Tree-of-Thoughts exploratory testing engine tests."""

from __future__ import annotations

import os
import sys
from tot_exploratory_tester import TotExploratoryTester
from tot_exploratory_tester import SearchNode


# === Consolidated from tests/general/test_tot_exploratory_tester.py ===

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
TOOLS_DIR = os.path.join(ROOT_DIR, "tools")
sys.path.insert(0, TOOLS_DIR)



def test_expand_story_3_branches():
    tester = TotExploratoryTester()
    story = """
    # User Story: Checkout Payment Gateway
    As a customer, I want to checkout my shopping cart and pay with credit card
    so that I receive an order confirmation and invoice.
    """
    res = tester.expand_story(story, max_depth=3, beam_width=3)

    assert res["status"] == "PASS"
    assert res["domain"] == "FINANCIAL_CHECKOUT"
    assert res["total_branches_explored"] == 3
    assert len(res["branches"]) == 3

    branch_ids = [b["branch_id"] for b in res["branches"]]
    assert "BRANCH_BOUNDARY_RACE" in branch_ids
    assert "BRANCH_NEGATIVE_CHAOS" in branch_ids
    assert "BRANCH_HAPPY_PATH" in branch_ids

    # Highest risk branch should be boundary/race
    assert res["highest_risk_branch"] == "BRANCH_BOUNDARY_RACE"
    assert len(res["clean_pom_recommendations"]) >= 1


def test_rca_hypotheses_dom_timeout():
    tester = TotExploratoryTester()
    log = """
    playwright.errors.TimeoutError: Page.waitForSelector timed out 5000ms
    Call log:
      - waiting for locator('#submit') to be visible
    """
    res = tester.rca_hypotheses(log)

    assert res["status"] == "PASS"
    assert res["primary_root_cause"] == "DOM_TIMEOUT"
    assert res["confidence"] >= 0.8
    assert "networkidle" in res["recommended_fix"]


def test_rca_hypotheses_backend_500():
    tester = TotExploratoryTester()
    log = """
    AxiosError: Request failed with status code 500
    Internal Server Error: NullPointerException in BillingService.processPayment
    """
    res = tester.rca_hypotheses(log)

    assert res["status"] == "PASS"
    assert res["primary_root_cause"] == "BACKEND_500"
    assert res["confidence"] >= 0.9


# === Consolidated from tests/general/test_tot_real_engine.py ===

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
TOOLS_DIR = os.path.join(ROOT_DIR, "tools")
sys.path.insert(0, TOOLS_DIR)



def test_tot_search_node_structure():
    node = SearchNode(
        node_id="TEST_NODE",
        parent_id="ROOT",
        depth=1,
        branch_type="BRANCH_BOUNDARY_RACE",
        thought="Test double-click race condition",
        risk_score=0.88,
        value_score=0.92
    )
    d = node.to_dict()
    assert d["node_id"] == "TEST_NODE"
    assert d["risk_score"] == 0.88
    assert d["value_score"] == 0.92
    assert d["status"] == "EXPLORED"


def test_tot_dynamic_state_evaluation():
    tester = TotExploratoryTester()
    r_fin, v_fin = tester.evaluate_state_value("BRANCH_BOUNDARY_RACE", "Check idempotent retry", "FINANCIAL_CHECKOUT")
    r_gen, v_gen = tester.evaluate_state_value("BRANCH_BOUNDARY_RACE", "Check retry", "GENERAL_CRUD")

    # Financial checkout should carry elevated risk score
    assert r_fin >= r_gen
    assert v_fin > 0.0


def test_tot_tree_search_with_backtracking():
    tester = TotExploratoryTester()
    res = tester.expand_story(
        story_content="# User Story: Payment Checkout with High Volatility\nAs a shopper I want to pay securely",
        max_depth=3,
        beam_width=3
    )

    assert "tree_search_engine" in res
    engine_telemetry = res["tree_search_engine"]
    assert engine_telemetry["nodes_evaluated"] >= 4
    assert engine_telemetry["backtracks_count"] >= 1
    assert len(engine_telemetry["search_trace"]) >= 1

    search_tree = engine_telemetry["search_tree"]
    assert search_tree["node_id"] == "ROOT"
    assert len(search_tree["children"]) >= 3

    # Verify dead-end backtracked node exists in tree
    chaos_node = next(c for c in search_tree["children"] if c["branch_type"] == "BRANCH_NEGATIVE_CHAOS")
    assert any(c["status"] == "BACKTRACKED" for c in chaos_node["children"])
