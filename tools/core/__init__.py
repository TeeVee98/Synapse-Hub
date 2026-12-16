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
    "brain_indexer",
    "eval_runner",
    "fact_forcing_gate",
    "federated_knowledge_lake",
    "generate_homebrew_formula",
    "harness_sentinel",
    "kv_cache_sentinel",
    "macro_cache",
    "playbook_paths",
    "pytest_tier_classifier",
    "schema_minifier",
    "self_evolving_loop",
    "synapse_flow",
    "sync_schemas",
    "telegram_bot",
    "test_layout_migrator",
]


_LAZY_ALIASES = {
    "brain_indexer": "tools.hub.brain_indexer",
    "bump_version": "tools.hub.bump_version",
    "check_version_sync": "tools.hub.check_version_sync",
    "config_decoupler": "tools.hub.config_decoupler",
    "count_tokens": "tools.hub.count_tokens",
    "db_sandbox": "tools.hub.db_sandbox",
    "distill_skill": "tools.hub.distill_skill",
    "eval_runner": "tools.hub.eval_runner",
    "fact_forcing_gate": "tools.hub.fact_forcing_gate",
    "federated_knowledge_lake": "tools.hub.federated_knowledge_lake",
    "generate_homebrew_formula": "tools.hub.generate_homebrew_formula",
    "harness_sentinel": "tools.hub.harness_sentinel",
    "hub_publisher": "tools.hub.hub_publisher",
    "kv_cache_sentinel": "tools.hub.kv_cache_sentinel",
    "macro_cache": "tools.hub.macro_cache",
    "memory_bus": "tools.hub.memory_bus",
    "package_release": "tools.hub.package_release",
    "playbook_paths": "tools.hub.playbook_paths",
    "process_supervisor": "tools.hub.process_supervisor",
    "pytest_tier_classifier": "tools.hub.pytest_tier_classifier",
    "rule_harvester": "tools.hub.rule_harvester",
    "schema_minifier": "tools.hub.schema_minifier",
    "self_evolving_loop": "tools.hub.self_evolving_loop",
    "skill_canonical_digest": "tools.hub.skill_canonical_digest",
    "skill_vault": "tools.hub.skill_vault",
    "skillspector": "tools.hub.skillspector",
    "synapse_flow": "tools.hub.synapse_flow",
    "sync_schemas": "tools.hub.sync_schemas",
    "sync_skills_manifest": "tools.hub.sync_skills_manifest",
    "task_memory_manager": "tools.hub.task_memory_manager",
    "telegram_bot": "tools.hub.telegram_bot",
    "test_layout_migrator": "tools.hub.test_layout_migrator",
    "test_memory_os": "tools.hub.test_memory_os",
    "validate_host_interop": "tools.hub.validate_host_interop",
    "watch_mode": "tools.hub.watch_mode",
}

__getattr__, __dir__ = _lazy_domain(globals())
