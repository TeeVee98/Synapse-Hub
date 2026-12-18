#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""
tools/core/ansi.py — Shared NO_COLOR / TTY-Aware ANSI Formatting Helper
------------------------------------------------------------------------
Centralizes terminal color detection across Synapse Hub CLI tools in compliance
with https://no-color.org/ and FORCE_COLOR conventions.
"""
from __future__ import annotations

import os
import sys
from typing import Any, Dict

_CODES: Dict[str, str] = {
    "GREEN": "\033[92m",
    "RED": "\033[91m",
    "YELLOW": "\033[93m",
    "CYAN": "\033[96m",
    "BLUE": "\033[94m",
    "MAGENTA": "\033[95m",
    "DIM": "\033[2m",
    "BOLD": "\033[1m",
    "ITALIC": "\033[3m",
    "BG_BLUE": "\033[44m",
    "BG_DARK": "\033[100m",
    "RESET": "\033[0m",
}


def is_color_allowed(stream: Any = None) -> bool:
    """Returns True iff ANSI color output is permitted for the target stream."""
    if os.environ.get("NO_COLOR") is not None or os.environ.get("TERM") == "dumb":
        return False
    if os.environ.get("FORCE_COLOR") in ("1", "true", "TRUE"):
        return True
    target = stream if stream is not None else sys.stdout
    return bool(hasattr(target, "isatty") and target.isatty())


def ansi(code: str, stream: Any = None) -> str:
    """Returns the ANSI sequence for `code` (name or raw escape) when color is allowed."""
    if not is_color_allowed(stream):
        return ""
    return _CODES.get(code.upper(), code)


def palette(stream: Any = None) -> Dict[str, str]:
    """Returns a full color dictionary dynamically evaluated for `stream`."""
    if not is_color_allowed(stream):
        return {k: "" for k in _CODES}
    return dict(_CODES)


def style(text: str, *codes: str, stream: Any = None) -> str:
    """Wraps `text` with one or more ANSI style names when color is allowed."""
    if not is_color_allowed(stream) or not codes:
        return text
    prefix = "".join(_CODES.get(c.upper(), c) for c in codes)
    return f"{prefix}{text}{_CODES['RESET']}"


# Module-level convenience constants (evaluated at import time against stdout)
_enabled = is_color_allowed(sys.stdout)
GREEN: str = _CODES["GREEN"] if _enabled else ""
RED: str = _CODES["RED"] if _enabled else ""
YELLOW: str = _CODES["YELLOW"] if _enabled else ""
CYAN: str = _CODES["CYAN"] if _enabled else ""
BLUE: str = _CODES["BLUE"] if _enabled else ""
MAGENTA: str = _CODES["MAGENTA"] if _enabled else ""
DIM: str = _CODES["DIM"] if _enabled else ""
BOLD: str = _CODES["BOLD"] if _enabled else ""
ITALIC: str = _CODES["ITALIC"] if _enabled else ""
BG_BLUE: str = _CODES["BG_BLUE"] if _enabled else ""
BG_DARK: str = _CODES["BG_DARK"] if _enabled else ""
RESET: str = _CODES["RESET"] if _enabled else ""
