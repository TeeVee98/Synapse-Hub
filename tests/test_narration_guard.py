# SPDX-FileCopyrightText: © 2026 Thế Vị (@TeeVee98) <https://github.com/TeeVee98/Synapse-Hub>
# SPDX-License-Identifier: MIT

from importlib.util import find_spec

import pytest


@pytest.fixture
def module():
    assert find_spec("tools.orchestration.narration_guard"), "Delivery guard is required"
    from tools.orchestration import narration_guard
    return narration_guard


@pytest.mark.parametrize(("reasoning", "delivered", "tool"), [
    (False, False, "ask"), (True, True, "ask"), (True, False, "search"),
])
def test_positive_delivery_or_unguarded_tool_passes(module, reasoning, delivered, tool):
    result = module.evaluate_narration_delivery(reasoning, delivered, tool, ("ask",), 0)
    assert (result.allowed, result.blocked_count, result.reason) == (True, 0, None)


def test_negative_guarded_reasoning_only_call(module):
    result = module.evaluate_narration_delivery(True, False, "ask", ["ask"], 0)
    assert result.allowed is False and result.blocked_count == 1
    assert result.reason and "prose" in result.reason


def test_boundary_zero_limit_and_invalid_counts(module):
    assert module.evaluate_narration_delivery(True, False, "ask", ("ask",), 0, 0).allowed
    with pytest.raises(ValueError):
        module.NarrationGuard(("ask",), max_blocks=-1)
    with pytest.raises(ValueError):
        module.evaluate_narration_delivery(True, False, "ask", ("ask",), -1)


def test_resilience_retry_ceiling_and_reset_on_delivery(module):
    guard = module.NarrationGuard(("ask",))
    first = guard.evaluate(True, False, "ask")
    unrelated = guard.evaluate(True, False, "search")
    second = guard.evaluate(True, False, "ask")
    third = guard.evaluate(True, False, "ask")
    assert (first.allowed, first.blocked_count) == (False, 1)
    assert (unrelated.allowed, unrelated.blocked_count) == (True, 1)
    assert (second.allowed, second.blocked_count) == (False, 2)
    assert (third.allowed, third.blocked_count) == (True, 2)
    assert guard.evaluate(True, True, "ask").blocked_count == 0
    assert guard.evaluate(True, False, "ask").allowed is False
