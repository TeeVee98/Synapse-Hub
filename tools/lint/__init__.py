# SPDX-FileCopyrightText: © 2026 Thế Vị (@TeeVee98) <https://github.com/TeeVee98/Synapse-Hub>
# SPDX-License-Identifier: MIT

"""
Synapse Hub — LINT Package (tools.lint)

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
    'agent_canary',
    'ai_eval_sentinel',
    'ast_engine',
    'ASTAnalyzer',
    'ASTFinding',
    'author_integrity',
    'flaky_detector',
    'git_pre_commit_guard',
    'humanize_linter',
    'infer_linter',
    'lint_ai_docs',
    'micro_mutator',
    'mipro_assertion_tuner',
    'pre_bash_guard',
    'pre_push_guard',
    'skill_collision_guard',
    'update_sentinel',
    'validate_groovy_scripts',
    'validate_skills_schema',
]

_LAZY_ALIASES = {
    'author_integrity': 'tools.core.author_integrity',
}
_LAZY_SYMBOLS = {
    'ASTAnalyzer': ('tools.lint.ast_engine', 'ASTAnalyzer'),
    'ASTFinding': ('tools.lint.ast_engine', 'ASTFinding'),
}
_LAZY_SUBMODULES = frozenset(__all__)


def __getattr__(name: str) -> Any:
    if name in _LAZY_SYMBOLS:
        mod_path, attr_name = _LAZY_SYMBOLS[name]
        val = getattr(importlib.import_module(mod_path), attr_name)
        globals()[name] = val
        return val
    if name in _LAZY_ALIASES:
        module = importlib.import_module(_LAZY_ALIASES[name])
        globals()[name] = module
        return module
    if name in _LAZY_SUBMODULES:
        module = importlib.import_module(f"tools.lint.{name}")
        globals()[name] = module
        return module
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def __dir__() -> List[str]:
    return sorted(set(globals().keys()) | set(__all__))
