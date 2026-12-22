# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Fixed local runner adapters. Never execute a command from a saved plan."""
from __future__ import annotations

import hashlib
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

from tools.orchestration.qa_case import canonical_project_id, project_secret
from tools.orchestration.qa_evidence import MAX_XML_BYTES, extract_attempts


def engine(path: Path) -> str:
    if path.match("test_*.py") or path.match("*_test.py"):
        return "pytest"
    if path.name.endswith((".spec.ts", ".spec.js", ".spec.mjs", ".spec.mts")):
        return "playwright"
    return ""


def confined(root: Path, name: str) -> Path:
    """Disallow escapes, symlinked components and runner option syntax."""
    path = root / name
    if (not name or not name.isprintable() or Path(name).is_absolute()
            or ".." in Path(name).parts or path.resolve() != path
            or not path.is_relative_to(root) or "::" in name or name.startswith(("-", "@"))):
        raise ValueError("Expected a project-relative path without links or traversal")
    return path


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def invoke(argv: list[str], cwd: Path, env: dict[str, str], timeout: int) -> int:
    return subprocess.run(argv, cwd=cwd, env=env, check=False, timeout=timeout,
                          stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                          stderr=subprocess.DEVNULL).returncode


def _blocked(reason: str) -> dict[str, Any]:
    return {"status": "blocked", "reason": reason, "cases": [], "attempts": [], "signals": []}


def _run(
    root: Path,
    item: dict[str, Any],
    timeout: int,
    work: Path,
    *,
    project_id: str | None = None,
    secret: bytes | None = None,
    env: str = "unknown",
) -> dict[str, Any]:
    test = confined(root, item["path"])
    if digest(test) != item["sha256"] or engine(test) != item["engine"]:
        return _blocked("source_changed")
    report = work / "results.xml"
    proc_env = os.environ.copy()
    if engine(test) == "pytest":
        argv = [sys.executable, "-m", "pytest", "-q", f"--junitxml={report}", "--", str(test)]
    elif engine(test) == "playwright":
        cli = root / "node_modules/@playwright/test/cli.js"
        node = shutil.which("node")
        if not cli.is_file() or not node:
            return _blocked("playwright_missing")
        proc_env["PLAYWRIGHT_JUNIT_OUTPUT_FILE"] = str(report)
        pattern = r"[\\/]".join(re.escape(part) for part in test.relative_to(root).parts)
        argv = [node, str(cli), "test", "--reporter=junit", f"--output={work / 'artifacts'}",
                r"(?:^|[\\/])" + pattern + "$"]
    else:
        return _blocked("unsupported_engine")
    begin = time.monotonic()
    code = invoke(argv, root, proc_env, timeout)
    runner_duration_ms = round((time.monotonic() - begin) * 1000)
    if not report.is_file() or report.is_symlink() or report.stat().st_size > MAX_XML_BYTES:
        return {**_blocked("missing_or_oversized_report"), "exit_code": code, "runner_duration_ms": runner_duration_ms}
    raw = report.read_bytes()
    eff_project = project_id or canonical_project_id(root)
    eff_secret = secret if secret is not None else project_secret(root, create=False)
    result = extract_attempts(
        raw,
        code,
        project=eff_project,
        engine=item["engine"],
        file_path=item["path"],
        secret=eff_secret,
        env=env,
    )
    return {
        **result,
        "exit_code": code,
        "junit_sha256": hashlib.sha256(raw).hexdigest(),
        "runner_duration_ms": runner_duration_ms,
    }


def run_file(
    root: Path,
    item: dict[str, Any],
    timeout: int,
    *,
    project_id: str | None = None,
    secret: bytes | None = None,
    env: str = "unknown",
) -> dict[str, Any]:
    try:
        with tempfile.TemporaryDirectory(prefix="synapse-qa-") as temp:
            return _run(root, item, timeout, Path(temp), project_id=project_id, secret=secret, env=env)
    except subprocess.TimeoutExpired:
        return _blocked("timeout")
    except (ValueError, OSError):
        return _blocked("runner_or_file_error")
