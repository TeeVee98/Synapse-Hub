# SPDX-FileCopyrightText: © 2026 Thế Vị (@TeeVee98) <https://github.com/TeeVee98/Synapse-Hub>
# SPDX-License-Identifier: MIT

"""
Synapse Hub — REPORT Package (tools.report)

Uses PEP 562 lazy submodule loading (__getattr__) so lean npm core installs
and fast CLI cold-starts never eagerly import optional or unused modules.
"""

from __future__ import annotations

import importlib
import os
import sys
from typing import Any, List

_DOMAIN_DIR = os.path.dirname(os.path.abspath(__file__))
_TOOLS_DIR = os.path.dirname(_DOMAIN_DIR)
_REPO_ROOT = os.path.dirname(_TOOLS_DIR)
for _p in (_REPO_ROOT, _TOOLS_DIR):
    if _p not in sys.path:
        sys.path.insert(0, _p)

__all__ = [
    'bug_reporter',
    'coverage_reporter',
    'dashboard_generator',
    'generate_allure_report',
    'generate_sbom',
    'generate_test_reports',
    'generate_tool_catalog',
    'output_formatter',
    'pinpoint_failure',
    'telemetry_correlator',
    'trend_analytics',
]

_LAZY_ALIASES = {
    'dashboard_generator': 'tools.contrib.dashboard_generator',
}
_LAZY_SUBMODULES = frozenset(__all__)


def __getattr__(name: str) -> Any:
    if name in _LAZY_ALIASES:
        module = importlib.import_module(_LAZY_ALIASES[name])
        globals()[name] = module
        return module
    if name in _LAZY_SUBMODULES:
        module = importlib.import_module(f"tools.report.{name}")
        globals()[name] = module
        return module
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def __dir__() -> List[str]:
    return sorted(set(globals().keys()) | set(__all__))
