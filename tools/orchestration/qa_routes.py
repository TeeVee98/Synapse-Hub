# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Declarative subcommand route registry and dispatcher for the qa CLI."""
from __future__ import annotations

from pathlib import Path
from typing import Any, Callable

RouteHandler = Callable[[Any, Path], tuple[dict[str, Any], int]]
ROUTES: dict[str, RouteHandler] = {}


def exit_for_status(data: dict[str, Any]) -> int:
    """Map normalized QA verdict status to deterministic CLI exit code."""
    return {"passed": 0, "failed": 1, "blocked": 2}[data["status"]]


def register_route(name: str, handler: RouteHandler) -> None:
    """Register or replace a named qa CLI subcommand route handler."""
    if not isinstance(name, str) or not name.strip():
        raise ValueError("Route name must be a non-empty string")
    ROUTES[name.strip()] = handler


def dispatch(action: str, args: Any, root: Path) -> tuple[dict[str, Any], int]:
    """Dispatch a parsed qa CLI action to its registered route handler."""
    handler = ROUTES.get(action)
    if handler is None:
        raise ValueError(f"Unknown QA action: {action}")
    return handler(args, root)


def registered_routes() -> tuple[str, ...]:
    """Return sorted names of currently registered qa CLI routes."""
    return tuple(sorted(ROUTES.keys()))


def route_contract() -> dict[str, dict[str, bool]]:
    """Return read-only metadata describing registered qa CLI route contracts."""
    read_only = {"plan", "review", "history"}
    return {
        name: {"registered": True, "read_only": name in read_only, "opt_in_heal": name == "run"}
        for name in registered_routes()
    }
