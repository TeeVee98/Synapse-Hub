# SPDX-FileCopyrightText: © 2026 Thế Vị (@TeeVee98) <https://github.com/TeeVee98/Synapse-Hub>
# SPDX-License-Identifier: MIT

"""Lazy exports for tools.report."""

if "." not in __name__:  # Legacy imports with only tools/ on sys.path.
    import os
    import sys

    _root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    if _root not in sys.path:
        sys.path.insert(0, _root)

from tools import _lazy_domain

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

__getattr__, __dir__ = _lazy_domain(globals())
