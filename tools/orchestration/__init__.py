# SPDX-FileCopyrightText: © 2026 Thế Vị (@TeeVee98) <https://github.com/TeeVee98/Synapse-Hub>
# SPDX-License-Identifier: MIT

"""Lazy exports for tools.orchestration."""

if "." not in __name__:  # Legacy imports with only tools/ on sys.path.
    import os
    import sys

    _root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    if _root not in sys.path:
        sys.path.insert(0, _root)

from tools import _lazy_domain

__all__ = [
    'autogen_qa_broker',
    'browsergym_eval',
    'typed_prompt_signatures',
    'goldfish_review',
    'matrix_sharder',
    'qa_event_stream',
    'qa_proposal',
    'senior_code_review',
    'swe_qa_aci',
    'synapse_doctor',
    'synapse_observer',
    'synapse_qa_bench',
    'tot_exploratory_tester',
]

__getattr__, __dir__ = _lazy_domain(globals())
