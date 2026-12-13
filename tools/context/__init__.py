# SPDX-FileCopyrightText: © 2026 Thế Vị (@TeeVee98) <https://github.com/TeeVee98/Synapse-Hub>
# SPDX-License-Identifier: MIT

"""
Synapse Hub — CONTEXT Package (tools.context)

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
    'ast_cache',
    'benchmark_swarm_context',
    'context_slicer',
    'lookup_tc',
    'token_telemetry',
    'trace_data_flow',
    'count_tokens',
    'distill_log',
    'repo_map',
    'rule_harvester',
]

_LAZY_ALIASES = {
    'count_tokens': 'tools.core.count_tokens',
    'distill_log': 'tools.core.distill_log',
    'repo_map': 'tools.core.repo_map',
    'rule_harvester': 'tools.core.rule_harvester',
}
_LAZY_SUBMODULES = frozenset(__all__)


def __getattr__(name: str) -> Any:
    if name in _LAZY_ALIASES:
        module = importlib.import_module(_LAZY_ALIASES[name])
        globals()[name] = module
        return module
    if name in _LAZY_SUBMODULES:
        module = importlib.import_module(f"tools.context.{name}")
        globals()[name] = module
        return module
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def __dir__() -> List[str]:
    return sorted(set(globals().keys()) | set(__all__))
