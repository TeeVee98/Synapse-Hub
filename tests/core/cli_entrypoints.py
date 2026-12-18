# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
"""Exercise both supported launchers offline in the current checkout."""
from __future__ import annotations

import os
from pathlib import Path
from subprocess import CompletedProcess
import sys
from typing import Callable


def probe(run: Callable[..., CompletedProcess[str]], *args: str) -> dict[str, CompletedProcess[str]]:
    """Preserve each command's original exit code, stdout and stderr."""
    root = Path(__file__).resolve().parents[2]
    env = dict(os.environ, SYNAPSE_AUTO_SYNC_HOSTS="0", SYNAPSE_OFFLINE="1")
    launchers = {"python": [sys.executable, "tools/core/cli.py"], "node": ["node", "bin/agent-qa.js"]}
    return {
        name: run([*command, *args], cwd=root, env=env, timeout=30, check=False)
        for name, command in launchers.items()
    }
