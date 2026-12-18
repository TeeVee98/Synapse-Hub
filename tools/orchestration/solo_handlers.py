# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
"""Per-invocation state for ordered Solo command handlers."""
from __future__ import annotations

from argparse import Namespace
from dataclasses import dataclass, field
from functools import cached_property
from typing import Any


@dataclass
class SoloInvocation:
    """Carry results and the selected target across flags without global state."""

    runner: Any
    args: Namespace
    options: dict[str, Any]
    results: dict[str, Any] = field(default_factory=dict)
    exit_code: int = 0
    root: str = ""

    @property
    def manual_profile(self) -> bool:
        """Derive the protocol from the parsed arguments without a second flag."""
        return bool(getattr(self.args, "profile", "code") == "manual")

    @cached_property
    def selected_target(self) -> str | None:
        """Read Git at most once, and only if no explicit path was supplied."""
        if self.args.target:
            return self.args.target
        files = self.runner.resolve_auto_targets()
        return files[0] if files else None
