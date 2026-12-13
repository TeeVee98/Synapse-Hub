# SPDX-FileCopyrightText: © 2026 Thế Vị (@TeeVee98) <https://github.com/TeeVee98/Synapse-Hub>
# SPDX-License-Identifier: MIT

"""Lazy exports for tools.core."""

if "." not in __name__:  # Legacy imports with only tools/ on sys.path.
    import os
    import sys

    _root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    if _root not in sys.path:
        sys.path.insert(0, _root)

from tools import _lazy_domain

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

__getattr__, __dir__ = _lazy_domain(globals())
