# SPDX-FileCopyrightText: © 2026 Thế Vị (@TeeVee98) <https://github.com/TeeVee98/Synapse-Hub>
# SPDX-License-Identifier: MIT

"""
Synapse Hub — PERF Package (tools.perf)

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
    'chaos_resilience_probe',
    'flaky_detector',
    'generate_jmx_plan',
    'heap_leak_analyzer',
    'jtl_analyzer',
    'k6_analyzer',
    'matrix_sharder',
    'mobile_resilience_sentinel',
    'newman_analyzer',
    'observability_tester',
    'slow_test_profiler',
]

_LAZY_ALIASES = {
    'generate_jmx_plan': 'tools.contrib.generate_jmx_plan',
    'flaky_detector': 'tools.lint.flaky_detector',
    'matrix_sharder': 'tools.orchestration.matrix_sharder',
}
_LAZY_SUBMODULES = frozenset(__all__)


def __getattr__(name: str) -> Any:
    if name in _LAZY_ALIASES:
        module = importlib.import_module(_LAZY_ALIASES[name])
        globals()[name] = module
        return module
    if name in _LAZY_SUBMODULES:
        module = importlib.import_module(f"tools.perf.{name}")
        globals()[name] = module
        return module
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def __dir__() -> List[str]:
    return sorted(set(globals().keys()) | set(__all__))
