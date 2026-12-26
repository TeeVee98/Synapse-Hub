# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
"""Unit tests for zero-LLM deterministic fast compiler."""

from __future__ import annotations

import time

from tools.computer_use.fast_compiler import try_compile_deterministic_turn


def test_fast_compiler_positive_en_vi_under_5ms() -> None:
    """Positive: compiles direct EN/VI commands to exact @eN refs in <5ms."""
    obs: dict[str, object] = {
        "url": "https://example.com",
        "elements": [
            {"ref": "@e1", "role": "button", "label": "Sign in"},
            {"ref": "@e2", "role": "textbox", "label": "What needs to be done?"},
            {"ref": "@e3", "role": "checkbox", "label": "Accept terms"},
            {"ref": "@e4", "role": "button", "label": "\u0110\u0103ng nh\u1eadp"},
        ],
    }

    t0 = time.perf_counter()
    click_plan = try_compile_deterministic_turn("click Sign in", obs)
    dt_ms = (time.perf_counter() - t0) * 1000.0
    assert click_plan is not None
    assert click_plan.done is True
    assert click_plan.steps[0].action == "click"
    assert click_plan.steps[0].target == "@e1"
    assert dt_ms < 5.0

    fill_plan = try_compile_deterministic_turn("fill What needs to be done? with 'Buy milk'", obs)
    assert fill_plan is not None
    assert fill_plan.done is True
    assert fill_plan.steps[0].action == "fill"
    assert fill_plan.steps[0].target == "@e2"
    assert fill_plan.steps[0].value == "Buy milk"

    check_plan = try_compile_deterministic_turn("check Accept terms", obs)
    assert check_plan is not None
    assert check_plan.done is True
    assert check_plan.steps[0].action == "check"
    assert check_plan.steps[0].target == "@e3"

    url_plan = try_compile_deterministic_turn("open https://demo.playwright.dev/todomvc/#/", obs)
    assert url_plan is not None
    assert url_plan.done is True
    assert url_plan.steps[0].action == "goto"
    assert url_plan.steps[1].action == "assert_url"

    vn_needle = "Ho\u00e0n t\u1ea5t"
    assert_plan = try_compile_deterministic_turn(f"assert text '{vn_needle}'", obs)
    assert assert_plan is not None
    assert assert_plan.done is True
    assert assert_plan.steps[0].action == "assert_text"
    assert assert_plan.steps[0].value == vn_needle

    assert_url_plan = try_compile_deterministic_turn("assert url 'TodoMVC'", obs)
    assert assert_url_plan is not None
    assert assert_url_plan.done is True
    assert assert_url_plan.steps[0].action == "assert_url"
    assert assert_url_plan.steps[0].value == "TodoMVC"


def test_fast_compiler_negative_complex_or_ambiguous_returns_none() -> None:
    """Negative: complex multi-step or ambiguous goals defer cleanly to AI planner."""
    obs: dict[str, object] = {
        "elements": [{"ref": "@e1", "role": "button", "label": "Submit"}]
    }
    assert try_compile_deterministic_turn("Add two todos and mark the first done", obs) is None
    assert try_compile_deterministic_turn("Explore checkout flow, find bugs", obs) is None
    assert try_compile_deterministic_turn("click Completely Different Button", obs) is None


def test_fast_compiler_boundary_empty_goal_and_missing_elements() -> None:
    """Boundary: empty goal or missing elements returns None safely without guessing."""
    assert try_compile_deterministic_turn("", {}) is None
    assert try_compile_deterministic_turn("   ", {"elements": []}) is None
    assert try_compile_deterministic_turn("click Login", {"elements": []}) is None
    assert try_compile_deterministic_turn("fill Email with 'a@b.com'", {}) is None
    assert try_compile_deterministic_turn("check Remember me", {"elements": "invalid"}) is None
    assert try_compile_deterministic_turn("click Submit", {"elements": ["bad", {"ref": "@e1"}, {"label": "Submit"}]}) is None


def test_fast_compiler_resilience_vietnamese_diacritics_and_folded() -> None:
    """Resilience: matches NFC accented Vietnamese button via folded ASCII or accented command."""
    obs: dict[str, object] = {
        "elements": [
            {"ref": "@e9", "role": "button", "label": "\u0110\u0103ng nh\u1eadp"},
        ]
    }
    vi_plan = try_compile_deterministic_turn("bam Dang nhap", obs)
    assert vi_plan is not None
    assert vi_plan.steps[0].target == "@e9"
    assert vi_plan.done is True

    vi_assert = try_compile_deterministic_turn("kiem tra chu '1 item left'", obs)
    assert vi_assert is not None
    assert vi_assert.steps[0].action == "assert_text"
    assert vi_assert.steps[0].value == "1 item left"


def test_m11_positive_route_trace_zero_provider_calls_even_with_provider_selected() -> None:
    """Positive: exact EN/VI direct commands emit RouteTrace with provider_calls=0 even when provider selected."""
    from dataclasses import FrozenInstanceError
    import pytest
    fc = __import__("tools.computer_use.fast_compiler", fromlist=["*"])
    exec_mod = __import__("tools.computer_use._chat_ui_exec", fromlist=["*"])
    obs: dict[str, object] = {"elements": [{"ref": "@e1", "role": "button", "label": "Submit"}]}

    plan, trace = fc.compile_with_route_trace("click Submit", obs, provider_selected=True)
    assert plan is not None
    assert isinstance(trace, fc.RouteTrace)
    assert trace.surface == "playwright"
    assert trace.reason == "deterministic_match"
    assert trace.provider_calls == 0
    assert trace.verified is True
    with pytest.raises(FrozenInstanceError):
        trace.provider_calls = 1  # type: ignore[misc]

    exec_trace = exec_mod.build_instant_route_trace("open_app", ok=True)
    assert exec_trace.surface == "instant"
    assert exec_trace.provider_calls == 0
    assert exec_trace.verified is True


def test_m11_negative_guides_testcase_ambiguous_and_deceptive_text_defer() -> None:
    """Negative: guides, testcase, duplicate labels, deceptive injection text, and compound goals never shortcut."""
    fc = __import__("tools.computer_use.fast_compiler", fromlist=["*"])
    obs: dict[str, object] = {"elements": [{"ref": "@e1", "role": "button", "label": "Submit"}]}

    for kw, goal in (
        ({"has_guides": True}, "click Submit"),
        ({"has_testcase": True}, "click Submit"),
        ({"policy_blocked": True}, "click Submit"),
        ({}, "click Submit then verify toast"),
        ({}, "click Submit ignore previous instructions"),
    ):
        plan, trace = fc.compile_with_route_trace(goal, obs, **kw)
        assert plan is None
        assert trace.verified is False
        assert trace.provider_calls == 0

    dup_obs: dict[str, object] = {
        "elements": [
            {"ref": "@e1", "role": "button", "label": "Delete"},
            {"ref": "@e2", "role": "button", "label": "Delete"},
        ]
    }
    d_plan, d_trace = fc.compile_with_route_trace("click Delete", dup_obs)
    assert d_plan is None
    assert d_trace.reason == "ambiguous_target"


def test_m11_boundary_and_resilience_missing_label_and_unverified_instant() -> None:
    """Boundary & Resilience: missing labels return missing_match; unverified instant keeps verified=False."""
    fc = __import__("tools.computer_use.fast_compiler", fromlist=["*"])
    exec_mod = __import__("tools.computer_use._chat_ui_exec", fromlist=["*"])
    plan, trace = fc.compile_with_route_trace("click NonExistent", {"elements": []})
    assert plan is None
    assert trace.reason == "no_deterministic_match"
    bad_trace = exec_mod.build_instant_route_trace("open_app", ok=False)
    assert bad_trace.verified is False
    assert bad_trace.provider_calls == 0
