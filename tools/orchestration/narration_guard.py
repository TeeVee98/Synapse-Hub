# SPDX-FileCopyrightText: © 2026 Thế Vị (@TeeVee98) <https://github.com/TeeVee98/Synapse-Hub>
# SPDX-License-Identifier: MIT

"""Bound consecutive delivery retries within a caller-owned conversation."""

from dataclasses import dataclass
from typing import Sequence


@dataclass(frozen=True)
class NarrationCheckResultDTO:
    allowed: bool
    blocked_count: int
    reason: str | None = None


def evaluate_narration_delivery(
    has_reasoning_block: bool, has_delivered_prose: bool, tool_name: str,
    guarded_tools: Sequence[str], blocked_so_far: int, max_blocks: int = 2,
) -> NarrationCheckResultDTO:
    if min(blocked_so_far, max_blocks) < 0:
        raise ValueError("Block counts must be non-negative")
    if has_delivered_prose:
        return NarrationCheckResultDTO(True, 0)
    if has_reasoning_block and tool_name in guarded_tools and blocked_so_far < max_blocks:
        return NarrationCheckResultDTO(False, blocked_so_far + 1, "Deliver user-facing prose before this call")
    return NarrationCheckResultDTO(True, blocked_so_far)


class NarrationGuard:
    """Keep retry state for a single logical turn across provider requests."""

    def __init__(self, guarded_tools: Sequence[str], max_blocks: int = 2):
        if max_blocks < 0:
            raise ValueError("Maximum blocks must be non-negative")
        self.guarded_tools = tuple(guarded_tools)
        self.max_blocks = max_blocks
        self._blocked = 0

    def evaluate(
        self, has_reasoning_block: bool, has_delivered_prose: bool, tool_name: str,
    ) -> NarrationCheckResultDTO:
        result = evaluate_narration_delivery(
            has_reasoning_block, has_delivered_prose, tool_name,
            self.guarded_tools, self._blocked, self.max_blocks,
        )
        self._blocked = result.blocked_count
        return result
