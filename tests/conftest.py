#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""
tests/conftest.py
-----------------
Pytest test harness configuration for Synapse Hub test suites.
Guarantees deterministic hermetic test execution with English fallback.
Bootstraps all 13 modular domain packages in tools/ into sys.path.
"""

import os
import sys

import pytest

# Enforce deterministic English output during test execution across all environments
os.environ.setdefault("SYNAPSE_LANG", "en")

# Canonical sys.path bootstrapping for modular domain architecture
_REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_TOOLS_DIR = os.path.join(_REPO_ROOT, "tools")
_DOMAINS = [
    "core", "lint", "heal", "context", "security", "api", "perf",
    "design", "report", "transpiler", "orchestration", "mcp", "contrib"
]
for _d in _DOMAINS:
    _dp = os.path.join(_TOOLS_DIR, _d)
    if _dp not in sys.path:
        sys.path.insert(0, _dp)

if _TOOLS_DIR not in sys.path:
    sys.path.insert(0, _TOOLS_DIR)
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)


def pytest_runtest_setup(item):
    """Restore native empty Windows variables lost when prior tests restore os.environ."""
    if sys.platform == "win32":
        import ctypes

        for key, value in os.environ.items():
            if value == "" and not ctypes.windll.kernel32.SetEnvironmentVariableW(key, ""):
                raise ctypes.WinError()


@pytest.fixture
def linked_path():
    """Return a filesystem alias to the requested fixture file or directory."""
    def create(source, link):
        try:
            link.symlink_to(source, target_is_directory=source.is_dir())
            return link
        except OSError as exc:
            if getattr(exc, "winerror", None) != 1314:
                raise
        import _winapi

        directory = source if source.is_dir() else source.parent
        _winapi.CreateJunction(str(directory), str(link))
        return link if source.is_dir() else link / source.name

    return create
