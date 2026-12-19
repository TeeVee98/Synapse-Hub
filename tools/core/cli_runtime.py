#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# SPDX-FileCopyrightText: © 2026 Thế Vị (@TeeVee98) <https://github.com/TeeVee98/Synapse-Hub>
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""
Shared CLI Runtime Utilities for Synapse-Hub Tools
--------------------------------------------------
Eliminates duplicated boilerplate across CLI tools:
  - Robust UTF-8 console output setup (Windows cp1252 / cmd.exe compatibility)
  - Canonical repository root resolution
  - Standardized JSON formatting and error exits
"""
import os
import sys

_TOOLS_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_REPO_ROOT = os.path.dirname(_TOOLS_ROOT)
for _p in (_REPO_ROOT, _TOOLS_ROOT):
    if _p not in sys.path:
        sys.path.insert(0, _p)
try:
    import tools  # noqa: F401
except ImportError:
    pass


import json
import logging
from typing import Any, Optional


def setup_utf8_output() -> None:
    """Configures sys.stdout and sys.stderr with UTF-8 encoding safely."""
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass


# Automatically configure UTF-8 output when this module is imported
setup_utf8_output()


def get_repo_root(start_file: Optional[str] = None) -> str:
    """Returns the canonical absolute repository root path.
    Prioritizes SYNAPSE_PROJECT_ROOT env var, then walks up from start_file or CWD."""
    env_root = os.environ.get("SYNAPSE_PROJECT_ROOT")
    if env_root and os.path.isdir(env_root):
        return os.path.abspath(env_root)

    origin = os.path.abspath(start_file or __file__)
    current = os.path.dirname(origin) if os.path.isfile(origin) else origin

    # Walk up to locate marker files (package.json, pyproject.toml, .agents)
    for _ in range(8):
        if any(os.path.exists(os.path.join(current, marker)) for marker in ("package.json", "pyproject.toml", "AGENTS.md")):
            return current
        parent = os.path.dirname(current)
        if parent == current:
            break
        current = parent

    return os.path.abspath(os.getcwd())


def print_json(data: Any, indent: int = 2, file: Any=None) -> None:
    """Prints serializable data as UTF-8 formatted JSON."""
    out = json.dumps(data, indent=indent, ensure_ascii=False, default=str)
    print(out, file=file or sys.stdout)


def exit_with_error(message: str, code: int = 1) -> None:
    """Prints a formatted error message to stderr and exits."""
    sys.stderr.write(f"[ERROR] {message}\n")
    sys.exit(code)


# Standard Exit Codes
EXIT_SUCCESS = 0
EXIT_FAILURE = 1
EXIT_USAGE_ERROR = 2
EXIT_SECURITY_BLOCK = 3
EXIT_ENVIRONMENT_ERROR = 4


def is_color_enabled() -> bool:
    """
    Determines if ANSI color codes should be rendered.
    Honors https://no-color.org specification (NO_COLOR env var).
    """
    if os.environ.get("NO_COLOR") is not None:
        return False
    if os.environ.get("TERM") == "dumb":
        return False
    if os.environ.get("FORCE_COLOR") in ("1", "true", "TRUE"):
        return True
    return hasattr(sys.stdout, "isatty") and sys.stdout.isatty()


class Colors:
    """ANSI color codes with dynamic NO_COLOR enforcement."""
    ESC = "\033"
    CYAN = "\033[96m"
    GREEN = "\033[92m"
    YELLOW = "\033[93m"
    RED = "\033[91m"
    BOLD = "\033[1m"
    DIM = "\033[2m"
    RESET = "\033[0m"

    @staticmethod
    def _wrap(code: str, text: str) -> str:
        return f"{code}{text}{Colors.RESET}" if is_color_enabled() else text

    @classmethod
    def cyan(cls, text: str) -> str:
        return cls._wrap(cls.CYAN, text)

    @classmethod
    def green(cls, text: str) -> str:
        return cls._wrap(cls.GREEN, text)

    @classmethod
    def yellow(cls, text: str) -> str:
        return cls._wrap(cls.YELLOW, text)

    @classmethod
    def red(cls, text: str) -> str:
        return cls._wrap(cls.RED, text)

    @classmethod
    def bold(cls, text: str) -> str:
        return cls._wrap(cls.BOLD, text)

    @classmethod
    def dim(cls, text: str) -> str:
        return cls._wrap(cls.DIM, text)



class OutputFormatter:
    """Keep JSON output clean and preserve pass/fail messages in quiet mode."""

    def __init__(self, quiet: bool = False, json_mode: bool = False, verbose: bool = False):
        self.quiet = quiet
        self.json_mode = json_mode
        self.verbose = verbose

    def _emit(self, badge: str, message: str, *, important: bool = False) -> None:
        if not self.json_mode and (important or not self.quiet):
            print(f"{badge} {message}")

    def debug(self, message: str) -> None:
        if self.verbose:
            self._emit(Colors.dim("🔍 [DEBUG]"), message)

    def header(self, title: str) -> None:
        if not self.quiet and not self.json_mode:
            border = Colors.cyan("=" * 70)
            print(f"\n{border}\n   {Colors.bold(title)}\n{border}\n")

    def step(self, current: int, total: int, title: str) -> None:
        self._emit(Colors.bold(f"[{current}/{total}]"), title)

    def pass_msg(self, message: str) -> None:
        self._emit(Colors.green("✅ [PASS]"), message, important=True)

    def fail_msg(self, message: str) -> None:
        self._emit(Colors.red("❌ [FAIL]"), message, important=True)

    def warn_msg(self, message: str) -> None:
        self._emit(Colors.yellow("⚠️  [WARN]"), message)

    def info_msg(self, message: str) -> None:
        self._emit(Colors.cyan("ℹ️  [INFO]"), message)

    success = pass_msg
    error = fail_msg
    warn = warn_msg
    info = info_msg

    def print_data(self, data: Any, format_type: str = "text") -> None:
        if (format_type == "json" or self.json_mode) and isinstance(data, (dict, list)):
            print_json(data)
        else:
            print(str(data))


def get_logger(name: str = "synapse", verbose: bool = False, quiet: bool = False) -> logging.Logger:
    """Creates or returns a standard logging.Logger configured with Synapse formatting."""
    logger = logging.getLogger(name)
    if not logger.handlers:
        handler = logging.StreamHandler(sys.stderr)
        fmt = logging.Formatter("[%(levelname)s] %(message)s")
        handler.setFormatter(fmt)
        logger.addHandler(handler)
    if quiet:
        logger.setLevel(logging.ERROR)
    elif verbose:
        logger.setLevel(logging.DEBUG)
    else:
        logger.setLevel(logging.INFO)
    return logger


# Global default instance
console = OutputFormatter()


def _resolve_profile_layer(mod_path: str) -> str:
    """Return 'experimental.zip' for ADR-0070 experimental modules, else 'optional.zip'."""
    try:
        from tools.lint.npm_package_budget_sentinel import EXPERIMENTAL_TOOL_MODULES
    except ImportError:
        return "optional.zip"
    return "experimental.zip" if mod_path in EXPERIMENTAL_TOOL_MODULES else "optional.zip"


def format_missing_profile_layer_error(
    subcommand: str,
    missing_module: Optional[str],
) -> Optional[str]:
    """Return ADR-0070 guidance for missing tools.* profile modules, else None."""
    mod_name = (missing_module or "").strip()
    if not mod_name or not mod_name.startswith("tools."):
        return None
    mod_path = mod_name.replace(".", "/") + ".py"
    layer = _resolve_profile_layer(mod_path)
    return (
        f"The '{subcommand}' command requires {layer} over core.zip "
        f"or the full Synapse Hub installation (missing module: {mod_name})."
    )
