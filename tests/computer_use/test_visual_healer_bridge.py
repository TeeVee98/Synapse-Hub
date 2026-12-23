# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
"""Unit tests for M7 Vietnamese-aware AX matcher and visual/AX self-healing bridge."""

from __future__ import annotations

import importlib
from pathlib import Path
from types import ModuleType

REPO_ROOT = Path(__file__).resolve().parents[2]
AX_PATH = REPO_ROOT / "tools" / "computer_use" / "grounding" / "ax_matcher.py"
BRIDGE_PATH = REPO_ROOT / "tools" / "computer_use" / "grounding" / "visual_healer_bridge.py"


def _load_ax() -> ModuleType:
    assert AX_PATH.is_file(), f"Missing module: {AX_PATH}"
    return importlib.import_module("tools.computer_use.grounding.ax_matcher")


def _load_bridge() -> ModuleType:
    assert BRIDGE_PATH.is_file(), f"Missing module: {BRIDGE_PATH}"
    return importlib.import_module("tools.computer_use.grounding.visual_healer_bridge")


def test_visual_healer_positive_unicode_vi_match_and_dom_ax_tiers() -> None:
    """Positive: preserves Vietnamese diacritics and heals via DOM AOM, desktop AX, or dHash."""
    ax = _load_ax()
    bridge = _load_bridge()

    # Exact NFC accented Vietnamese label vs folded ASCII query
    vn_login = "\u0110\u0103ng nh\u1eadp"
    nodes: tuple[dict[str, object], ...] = (
        {"role": "button", "label": vn_login, "locator": "button[data-testid='login']"},
        {"role": "button", "label": "\u0110\u0103ng k\u00fd", "locator": "button[data-testid='signup']"},
    )
    exact_match = ax.match_ax_unicode(vn_login, nodes)
    assert exact_match is not None
    assert exact_match["locator"] == "button[data-testid='login']"
    assert exact_match["score"] == 1.0

    folded_match = ax.match_ax_unicode("dang nhap", nodes)
    assert folded_match is not None
    assert folded_match["locator"] == "button[data-testid='login']"
    assert float(folded_match["score"]) >= 0.90

    # DOM AOM heal wins before AX / VLM
    prop_dom = bridge.propose_visual_ax_heal(
        "#old-login",
        vn_login,
        aom_nodes=nodes,
        ax_nodes=(),
        diff_touches_assertion=False,
    )
    assert prop_dom.tier_used == "dom_aom"
    assert prop_dom.proposed_locator == "button[data-testid='login']"
    assert prop_dom.confidence >= 0.90
    assert prop_dom.cache_hit is False
    assert prop_dom.requires_human_review is False
    assert prop_dom.error_code is None


def test_visual_healer_negative_forbids_assertion_mutation() -> None:
    """Negative: Truth Anchor blocks any heal proposal touching test assertions."""
    bridge = _load_bridge()
    prop = bridge.propose_visual_ax_heal(
        "#old-login",
        "Login",
        aom_nodes=({"role": "button", "label": "Login", "locator": "#new-login"},),
        diff_touches_assertion=True,
    )
    assert prop.proposed_locator is None
    assert prop.tier_used == "none"
    assert prop.confidence == 0.0
    assert prop.cache_hit is False
    assert prop.requires_human_review is True
    assert prop.error_code == "CU_E010_ASSERTION_MUTATION_FORBIDDEN"


def test_visual_healer_boundary_dhash_cache_empty_nodes_and_low_confidence() -> None:
    """Boundary: dHash >= 0.98 returns 0-token cache hit; low confidence flags human review."""
    ax = _load_ax()
    bridge = _load_bridge()

    assert ax.match_ax_unicode("", ()) is None
    assert ax.match_ax_unicode("Submit", ()) is None
    assert bridge.dhash_similarity(0, 0, bits=0) == 0.0

    # Empty nodes with no cache or VLM -> tier none
    miss = bridge.propose_visual_ax_heal("#missing", "Nonexistent", aom_nodes=(), ax_nodes=())
    assert miss.tier_used == "none"
    assert miss.proposed_locator is None
    assert miss.cache_hit is False
    assert miss.requires_human_review is True

    # Screenshot hash without cache dictionary must not hit cache
    no_cache = bridge.propose_visual_ax_heal("#missing", "Save", screenshot_dhash=0x01, dhash_cache=None)
    assert no_cache.tier_used == "none"
    assert no_cache.cache_hit is False

    # Low-similarity hash must not hit cache
    far_miss = bridge.propose_visual_ax_heal(
        "#missing",
        "Save",
        screenshot_dhash=0xFFFFFFFFFFFFFFFF,
        dhash_cache={0x0: "button.unrelated"},
    )
    assert far_miss.tier_used == "none"
    assert far_miss.cache_hit is False

    # dHash cache hit (similarity 1.0 >= 0.98 -> 0-token hit)
    cache = {0x0F0F0F0F0F0F0F0F: "button[data-testid='cached-save']"}
    hit = bridge.propose_visual_ax_heal(
        "#broken-save",
        "Save",
        screenshot_dhash=0x0F0F0F0F0F0F0F0F,
        dhash_cache=cache,
    )
    assert hit.tier_used == "visual_dhash"
    assert hit.cache_hit is True
    assert hit.proposed_locator == "button[data-testid='cached-save']"
    assert hit.confidence >= 0.98
    assert hit.requires_human_review is False

    # Low-confidence VLM fallback forces requires_human_review=True
    low = bridge.propose_visual_ax_heal(
        "#broken-btn",
        "Maybe Pay",
        vlm_candidate=("button.maybe-pay", 0.72),
    )
    assert low.tier_used == "vlm_grounder"
    assert low.proposed_locator == "button.maybe-pay"
    assert low.requires_human_review is True


def test_visual_healer_cli_resilience_desktop_ax_and_similarity() -> None:
    """Resilience & Contract: desktop_ax tier and 64-bit dHash similarity behave accurately."""
    bridge = _load_bridge()
    assert bridge.dhash_similarity(0xFFFF, 0xFFFF) == 1.0
    assert bridge.dhash_similarity(0x0, 0xFFFFFFFFFFFFFFFF) == 0.0

    # 1 bit flipped out of 64 -> 63/64 = 0.984375 >= 0.98
    near_sim = bridge.dhash_similarity(0x0000000000000000, 0x0000000000000001)
    assert near_sim >= 0.98

    ax_prop = bridge.propose_visual_ax_heal(
        "#legacy",
        "X\u00e1c nh\u1eadn",
        aom_nodes=(),
        ax_nodes=({"role": "AXButton", "title": "X\u00e1c nh\u1eadn", "locator": "ax:btn_confirm"},),
    )
    assert ax_prop.tier_used == "desktop_ax"
    assert ax_prop.proposed_locator == "ax:btn_confirm"
    assert ax_prop.cache_hit is False
    assert ax_prop.requires_human_review is False
