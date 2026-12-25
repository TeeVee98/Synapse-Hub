# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Fixed local runner adapters. Never execute a command from a saved plan."""
from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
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
from tools.orchestration.qa_evidence import (
    MAX_XML_BYTES,
    AttemptSet,
    extract_attempts,
    normalize_scoped_attempts,
)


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
        "env": env,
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


def _default_version_probe(cmd: list[str]) -> str:
    proc = subprocess.run(
        cmd,
        check=False,
        timeout=5,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
    )
    return (proc.stdout or proc.stderr or "").strip()


def detect_runner_version(
    runner_kind: str,
    root: Path | None = None,
    *,
    probe_fn: Callable[[list[str]], str] | None = None,
) -> str:
    """Detect a runner version string without shell interpolation."""
    kind = str(runner_kind or "").strip().lower()
    if kind == "manual":
        return "manual-local"
    if kind == "junit":
        return "junit-import"
    if kind == "pytest":
        cmd = [sys.executable, "-m", "pytest", "--version"]
    elif kind in ("playwright", "browser"):
        if probe_fn is not None:
            cmd = ["playwright", "--version"]
        else:
            node = shutil.which("node")
            cli = (Path(root) / "node_modules/@playwright/test/cli.js") if root is not None else None
            if not node or cli is None or not cli.is_file():
                return "unknown"
            cmd = [node, str(cli), "--version"]
    else:
        return "unknown"
    probe = probe_fn if probe_fn is not None else _default_version_probe
    try:
        raw = str(probe(cmd) or "")
    except (OSError, subprocess.SubprocessError, ValueError):
        return "unknown"
    first = next((ln.strip() for ln in raw.splitlines() if ln.strip()), "")
    return first[:64] if first and first.isprintable() else "unknown"


def normalize_runner_output(
    result: Mapping[str, Any],
    *,
    candidate_sha: str,
    expected_env: str,
    run_id: str,
    runner_version: str = "",
    source: str = "pytest",
    artifact_ref: str = "",
    require_artifact: bool = False,
    required_collectors: Sequence[str] = (),
    secret: bytes = b"",
) -> AttemptSet:
    """Translate raw runner output dicts into a fail-closed normalized AttemptSet."""
    exit_code = int(result.get("exit_code", 0) or 0)
    reason = str(result.get("reason") or "").strip()
    killed = bool(result.get("killed", False)) or reason == "timeout" or exit_code < 0
    env = str(result.get("env") or "unknown").strip() or "unknown"
    junit_sha = str(result.get("junit_sha256") or "").strip()
    eff_artifact = artifact_ref or (f"junit:{junit_sha[:16]}" if junit_sha else "")
    extra_reasons: list[str] = []
    if reason:
        extra_reasons.append(reason)
    if killed and not result.get("attempts"):
        extra_reasons.append("process_killed")
    entries = [
        {
            "source": source,
            "case_id": row.get("case_id", ""),
            "name": row.get("name", ""),
            "param_token": row.get("param_token", ""),
            "env": env,
            "run_id": run_id,
            "runner_version": runner_version,
            "outcome": row.get("outcome", ""),
            "actual_result": row.get("actual_result") or row.get("error_kind", ""),
            "artifact_ref": eff_artifact,
            "duration_ms": row.get("duration_ms"),
            "attempt": row.get("attempt", 1),
            "exit_code": exit_code,
            "killed": killed,
            "require_artifact": require_artifact,
        }
        for row in (result.get("attempts") or ())
        if isinstance(row, Mapping)
    ]
    return normalize_scoped_attempts(
        entries,
        candidate_sha=candidate_sha,
        expected_env=expected_env,
        required_collectors=required_collectors,
        secret=secret,
        extra_blocked_reasons=extra_reasons,
    )
