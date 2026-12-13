# SPDX-FileCopyrightText: © 2026 Thế Vị (@TeeVee98) <https://github.com/TeeVee98/Synapse-Hub>
# SPDX-License-Identifier: MIT

"""Lazy exports for tools.heal."""

if "." not in __name__:  # Legacy imports with only tools/ on sys.path.
    import os
    import sys

    _root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    if _root not in sys.path:
        sys.path.insert(0, _root)

from tools import _lazy_domain

__all__ = [
    'agentless_patcher',
    'assertion_optimizer',
    'ast_assertion_optimizer',
    'auto_heal',
    'auto_heal_reflexion',
    'cache_resolver',
    'ci_healing_hook',
    'heal_pr_automator',
    'heuristic_locator_matcher',
    'live_visual_healer',
    'lookup_xpath',
    'reversible_sandbox',
    'visual_som_helper',
]

_LAZY_ALIASES = {
    'cache_resolver': 'tools.core.cache_resolver',
}

__getattr__, __dir__ = _lazy_domain(globals())
