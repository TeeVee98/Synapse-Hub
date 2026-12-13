# SPDX-FileCopyrightText: © 2026 Thế Vị (@TeeVee98) <https://github.com/TeeVee98/Synapse-Hub>
# SPDX-License-Identifier: MIT

"""
Synapse Hub — CONTRIB Package (tools.contrib)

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
    'cldr_l10n_verifier',
    'dashboard_generator',
    'diagram_architect',
    'etl_data_reconciler',
    'export_postman_collection',
    'generate_jmx_plan',
    'generate_tc_from_story',
    'interview_story',
    'jira_sync',
    'md_to_xlsx',
    'openxml_guard',
    'payment_interop_simulator',
    'slide_deck_exporter',
    'template_excel_exporter',
    'tmmi_auditor',
    'tms_sync_bridge',
    'ui_server',
    'vpat_exporter',
    'wcag_audit',
    'welcome_page',
]

_LAZY_SUBMODULES = frozenset(__all__)


def __getattr__(name: str) -> Any:
    if name in _LAZY_SUBMODULES:
        module = importlib.import_module(f"tools.contrib.{name}")
        globals()[name] = module
        return module
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def __dir__() -> List[str]:
    return sorted(set(globals().keys()) | set(__all__))
