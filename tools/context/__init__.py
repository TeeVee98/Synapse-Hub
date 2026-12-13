# SPDX-FileCopyrightText: © 2026 Thế Vị (@TeeVee98) <https://github.com/TeeVee98/Synapse-Hub>
# SPDX-License-Identifier: MIT

"""Lazy exports for tools.context."""

if "." not in __name__:  # Legacy imports with only tools/ on sys.path.
    import os
    import sys

    _root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    if _root not in sys.path:
        sys.path.insert(0, _root)

from tools import _lazy_domain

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

__getattr__, __dir__ = _lazy_domain(globals())
