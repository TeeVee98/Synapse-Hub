# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
"""Unit tests for M5 zero-token VI/EN intent router and deterministic surface ladder."""

from __future__ import annotations

import importlib
from pathlib import Path
from types import ModuleType

REPO_ROOT = Path(__file__).resolve().parents[2]
INTENT_PATH = REPO_ROOT / "tools" / "computer_use" / "intent_router.py"
SURFACE_PATH = REPO_ROOT / "tools" / "computer_use" / "surface_router.py"


def _load_intent() -> ModuleType:
    assert INTENT_PATH.is_file(), f"Missing module: {INTENT_PATH}"
    return importlib.import_module("tools.computer_use.intent_router")


def _load_surface() -> ModuleType:
    assert SURFACE_PATH.is_file(), f"Missing module: {SURFACE_PATH}"
    return importlib.import_module("tools.computer_use.surface_router")


def test_cu_intent_and_surface_positive_vi_en_and_ladder() -> None:
    """Positive: routes VI/EN QA commands under 50ms and prefers deterministic web/API surfaces."""
    intent = _load_intent()
    surface = _load_surface()

    ascii_cmd = "chay lai cac test bi loi hom qua, kiem tra nguyen nhan va xuat bao cao Excel"
    # NFC accented Vietnamese form using Unicode escapes (Invariant 16 safe)
    nfc_cmd = "ch\u1ea1y l\u1ea1i c\u00e1c test b\u1ecb l\u1ed7i h\u00f4m qua, ki\u1ec3m tra nguy\u00ean nh\u00e2n v\u00e0 xu\u1ea5t b\u00e1o c\u00e1o Excel"

    for cmd in (ascii_cmd, nfc_cmd):
        res = intent.route_bilingual_cu_intent(cmd, locale="vi", is_browser=False)
        assert res.matched_instant is True
        assert res.canonical_action == "rerun_failed_and_export_excel"
        assert res.target_surface == "cli_api"
        assert res.latency_ms < 50.0
        assert res.confidence >= 0.85

    tab_res = intent.route_bilingual_cu_intent("open new tab", locale="en", is_browser=True)
    assert tab_res.matched_instant is True
    assert tab_res.canonical_action == "browser_new_tab"
    assert tab_res.target_surface == "playwright"

    web_sel = surface.select_execution_surface(
        "Test login flow on staging site",
        has_api=False,
        has_dom=True,
        has_desktop_ax=True,
        sidecar_available=True,
    )
    assert web_sel.surface == "playwright"
    assert web_sel.requires_sidecar is False

    api_sel = surface.select_execution_surface(
        "Verify /api/login status 401",
        has_api=True,
        has_dom=True,
        sidecar_available=True,
    )
    assert api_sel.surface == "cli_api"
    assert api_sel.requires_sidecar is False


def test_cu_intent_and_surface_negative_browser_guard_and_web_isolation() -> None:
    """Negative: guards browser-only shortcuts outside browser and prevents pixel drop for web."""
    intent = _load_intent()
    surface = _load_surface()

    non_browser = intent.route_bilingual_cu_intent("mo tab moi", locale="vi", is_browser=False)
    assert non_browser.matched_instant is False
    assert non_browser.canonical_action == ""

    for browser_cmd in ("reload page", "close tab", "address bar"):
        blocked = intent.route_bilingual_cu_intent(browser_cmd, locale="en")
        assert blocked.matched_instant is False, f"Expected browser guard for: {browser_cmd}"
        assert blocked.canonical_action == ""
        assert blocked.latency_ms < 50.0
        allowed = intent.route_bilingual_cu_intent(browser_cmd, locale="en", is_browser=True)
        assert allowed.matched_instant is True
        assert allowed.target_surface == "playwright"

    assert intent._InstantRule.__dataclass_params__.frozen is True  # type: ignore[attr-defined]

    unknown = intent.route_bilingual_cu_intent("xyzzy frobnicate quantum banana", locale="en", is_browser=True)
    assert unknown.matched_instant is False
    assert unknown.confidence == 0.0
    assert 0.0 <= unknown.latency_ms < 50.0

    # Web tasks with DOM must never select desktop_ax or coordinate
    web_sel = surface.select_execution_surface(
        "Click submit on checkout webpage",
        has_dom=True,
        has_desktop_ax=True,
        sidecar_available=True,
    )
    assert web_sel.surface not in ("desktop_ax", "visual_som", "coordinate")
    assert web_sel.surface == "playwright"


def test_cu_intent_and_surface_boundary_empty_and_fallbacks() -> None:
    """Boundary: handles empty strings, mobile, desktop AX, and last-resort coordinate fallback."""
    intent = _load_intent()
    surface = _load_surface()

    empty_res = intent.route_bilingual_cu_intent("   ", locale="vi", is_browser=False)
    assert empty_res.matched_instant is False
    assert empty_res.latency_ms < 50.0

    mobile_sel = surface.select_execution_surface("Tap login button", has_mobile_session=True)
    assert mobile_sel.surface == "appium"
    assert mobile_sel.requires_sidecar is False

    ax_sel = surface.select_execution_surface("Click Calculator 7", has_desktop_ax=True, sidecar_available=True)
    assert ax_sel.surface == "desktop_ax"
    assert ax_sel.requires_sidecar is True

    som_sel = surface.select_execution_surface("Inspect custom canvas chart", sidecar_available=True)
    assert som_sel.surface == "visual_som"
    assert som_sel.requires_sidecar is True

    coord_sel = surface.select_execution_surface("Blind legacy window click", sidecar_available=False)
    assert coord_sel.surface == "coordinate"
    assert coord_sel.requires_sidecar is True


def test_cu_intent_and_surface_cli_resilience_order_and_latency_budget() -> None:
    """Resilience & Contract: deterministic ladder order is locked and fast under repeated calls."""
    intent = _load_intent()
    surface = _load_surface()

    assert surface.ESCALATION_LADDER == (
        "instant",
        "cli_api",
        "playwright",
        "appium",
        "desktop_ax",
        "visual_som",
        "coordinate",
    )

    sel = surface.select_execution_surface("Run smoke check", is_instant=True)
    assert sel.surface == "instant"
    assert sel.escalation_path == surface.ESCALATION_LADDER

    for _ in range(25):
        out = intent.route_bilingual_cu_intent("reload page", locale="en", is_browser=True)
        assert out.matched_instant is True
        assert out.latency_ms < 50.0
