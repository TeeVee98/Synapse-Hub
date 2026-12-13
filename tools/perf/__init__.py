# SPDX-FileCopyrightText: © 2026 Thế Vị (@TeeVee98) <https://github.com/TeeVee98/Synapse-Hub>
# SPDX-License-Identifier: MIT

"""Lazy exports for tools.perf."""

if "." not in __name__:  # Legacy imports with only tools/ on sys.path.
    import os
    import sys

    _root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    if _root not in sys.path:
        sys.path.insert(0, _root)

from tools import _lazy_domain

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

__getattr__, __dir__ = _lazy_domain(globals())
