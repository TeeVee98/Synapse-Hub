# SPDX-FileCopyrightText: © 2026 Thế Vị (@TeeVee98) <https://github.com/TeeVee98/Synapse-Hub>
# SPDX-License-Identifier: MIT

"""Lazy exports for tools.contrib."""

if "." not in __name__:  # Legacy imports with only tools/ on sys.path.
    import os
    import sys

    _root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    if _root not in sys.path:
        sys.path.insert(0, _root)

from tools import _lazy_domain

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

__getattr__, __dir__ = _lazy_domain(globals())
