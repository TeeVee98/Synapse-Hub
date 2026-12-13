# SPDX-FileCopyrightText: © 2026 Thế Vị (@TeeVee98) <https://github.com/TeeVee98/Synapse-Hub>
# SPDX-License-Identifier: MIT

"""Lazy exports for tools.security."""

if "." not in __name__:  # Legacy imports with only tools/ on sys.path.
    import os
    import sys

    _root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    if _root not in sys.path:
        sys.path.insert(0, _root)

from tools import _lazy_domain

__all__ = [
    'asvs_auditor',
    'cvss_calculator',
    'pentest_scope_guard',
    'regulatory_compliance',
    'safety_firewall',
    'security_coverage_ledger',
    'security_scanner',
    'wcag_audit',
]

_LAZY_ALIASES = {
    'wcag_audit': 'tools.contrib.wcag_audit',
}

__getattr__, __dir__ = _lazy_domain(globals())
