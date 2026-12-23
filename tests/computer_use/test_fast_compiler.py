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
