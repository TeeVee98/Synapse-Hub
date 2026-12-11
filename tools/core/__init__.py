# SPDX-FileCopyrightText: © 2026 Thế Vị (@TeeVee98) <https://github.com/TeeVee98/Synapse-Hub>
# SPDX-License-Identifier: MIT

"""
Synapse Hub — CORE Package (tools.core)

Uses PEP 562 lazy submodule loading (__getattr__) so running
`python3 -m tools.core.cli` never triggers RuntimeWarning from eager imports
while preserving 100% compatibility for `from tools.core import <module>`.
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
    "analyze_project",
    "author_integrity",
    "bump_version",
    "cache_resolver",
    "check_env",
    "check_version_sync",
    "cli",
    "config_decoupler",
    "count_tokens",
    "db_sandbox",
    "debt_harvester",
    "distill_log",
    "distill_skill",
    "fsm_enforcer",
    "fsm_middleware",
    "hub_publisher",
    "init_config",
    "package_release",
    "project_state",
    "repo_map",
    "rule_harvester",
    "rules_router",
    "session_vault",
    "setup_project",
    "skill_canonical_digest",
    "skill_profiles",
    "skill_vault",
    "skillspector",
    "sync_agent_rules",
    "sync_skills_manifest",
    "task_memory_manager",
    "test_impact",
    "test_memory_os",
    "validate_host_interop",
    "verify_all",
    "watch_mode",
    "cli_runtime",
    "process_supervisor",
    "file_lock",
    "telemetry",
    "circuit_breaker",
    "memory_bus",
    "adapters",
    "i18n",
]

_LAZY_SUBMODULES = frozenset(__all__)


def __getattr__(name: str) -> Any:
    if name in _LAZY_SUBMODULES:
        module = importlib.import_module(f"tools.core.{name}")
        globals()[name] = module
        return module
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def __dir__() -> List[str]:
    return sorted(set(globals().keys()) | set(__all__))
