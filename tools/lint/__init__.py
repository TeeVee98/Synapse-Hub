# SPDX-FileCopyrightText: © 2026 Thế Vị (@TeeVee98) <https://github.com/TeeVee98/Synapse-Hub>
# SPDX-License-Identifier: MIT

"""Lazy exports for tools.lint."""

if "." not in __name__:  # Legacy imports with only tools/ on sys.path.
    import os
    import sys

    _root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    if _root not in sys.path:
        sys.path.insert(0, _root)

from tools import _lazy_domain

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

__getattr__, __dir__ = _lazy_domain(globals())
