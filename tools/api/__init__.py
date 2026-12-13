# SPDX-FileCopyrightText: © 2026 Thế Vị (@TeeVee98) <https://github.com/TeeVee98/Synapse-Hub>
# SPDX-License-Identifier: MIT

"""
Synapse Hub — API Package (tools.api)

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
    '_openapi_parser',
    'api_drift_sentinel',
    'api_fuzzer',
    'contract_validator',
    'e2e_flow_prober',
    'fuzz_payloads',
    'generate_api_matrix',
    'network_mock_shield',
    'pairwise_generator',
    'spec_drift_sentinel',
    'vcr_cassette_guard',
]

_LAZY_SUBMODULES = frozenset(__all__)


def __getattr__(name: str) -> Any:
    if name in _LAZY_SUBMODULES:
        module = importlib.import_module(f"tools.api.{name}")
        globals()[name] = module
        return module
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def __dir__() -> List[str]:
    return sorted(set(globals().keys()) | set(__all__))
