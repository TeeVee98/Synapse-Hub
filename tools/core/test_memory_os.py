#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""
Hierarchical QA Test Memory OS (Letta / MemGPT Pattern) — Canonical CLI & Facade
----------------------------------------------------------------------------------
Re-exports ManagedConnection and TestMemoryOS from tools.core.qa_memory_os so all
3-tier SQLite persistence lives in a single canonical module while preserving the
documented CLI entrypoint:

Usage:
  python3 tools/core/test_memory_os.py --db-path .agent_memory/qa_memory.db init
  python3 tools/core/test_memory_os.py --db-path .agent_memory/qa_memory.db update-core --block auth_state --data '{"token_expiry": "..."}'
  python3 tools/core/test_memory_os.py --db-path .agent_memory/qa_memory.db get-core --block auth_state
  python3 tools/core/test_memory_os.py --db-path .agent_memory/qa_memory.db archival-insert --key LOCATOR_MUTATION --payload '{"page": "LoginPage"}' --aut-version "v2.1"
  python3 tools/core/test_memory_os.py --db-path .agent_memory/qa_memory.db archival-search --query "Login submit button" --aut-version "v2.1" --json
  python3 tools/core/test_memory_os.py --db-path .agent_memory/qa_memory.db gc --scrub-secrets --max-age-days 30
"""

from __future__ import annotations

import os
import sys

_TOOLS_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_REPO_ROOT = os.path.dirname(_TOOLS_ROOT)
for _p in (_REPO_ROOT, _TOOLS_ROOT):
    if _p not in sys.path:
        sys.path.insert(0, _p)

try:
    from tools.core.qa_memory_os import ManagedConnection, SECRET_PATTERNS, TestMemoryOS, test_memory_main
except ImportError:
    from core.qa_memory_os import ManagedConnection, SECRET_PATTERNS, TestMemoryOS, test_memory_main  # type: ignore[import-not-found]

__all__ = ["ManagedConnection", "SECRET_PATTERNS", "TestMemoryOS", "main"]


def main() -> None:
    """Delegates CLI execution to canonical tools.core.qa_memory_os.test_memory_main."""
    test_memory_main(TestMemoryOS)


if __name__ == "__main__":
    main()
