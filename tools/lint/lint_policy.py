# SPDX-FileCopyrightText: © 2026 Thế Vị (@TeeVee98) <https://github.com/TeeVee98/Synapse-Hub>
# SPDX-License-Identifier: MIT
"""Project-bound linter policy."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any
from tools.lint.lint_rules import FilePolicy, ProjectPolicy, compile_policy, resolve_policy, RULES, NAME

__all__ = ["FilePolicy", "ProjectPolicy", "compile_policy", "resolve_policy", "read_config", "RULES", "NAME"]


def read_config(root: Path, explicit: Path | None = None) -> dict[str, Any]:
    candidates = [explicit] if explicit else [root / "synapse.config.json", root / ".synapse.json"]
    from tools.core.policy_pack import selected_policy

    selected = next((path for path in candidates if path.exists()), candidates[0])
    governed = selected_policy(root, selected)
    if governed is not None:
        return governed[0]
    for path in candidates:
        if explicit or path.exists():
            try:
                value = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError) as error:
                raise ValueError(f"Invalid configuration {path}: {error}") from error
            if not isinstance(value, dict):
                raise ValueError(f"Expected object in {path}")
            return value
    return {}
