# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
"""Trusted non-frozen Hub project regression adapter.

Delegates planning, execution, and read-only quality projections to
`tools.orchestration.{qa_platform, qa_brief, qa_view}` while enforcing:
- Separate non-frozen Python interpreter (never inside the target project)
- SHA-256 selection digest verification prior to launch (drift fails closed)
- Explicit user confirmation before executing project code
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
import logging
import os
from pathlib import Path
import subprocess
import sys
import time
from typing import Any, Callable, Sequence

from tools.orchestration import qa_brief, qa_platform, qa_view

_LOGGER = logging.getLogger(__name__)

MAX_OUTPUT_CHARS = 262_144
RunnerFn = Callable[[list[str], Path, int], tuple[int, str, str]]

__all__ = [
    "MAX_OUTPUT_CHARS",
    "ProjectPlan",
    "probe_trusted_runtime",
    "plan_project_regression",
    "verify_selection_digest",
    "execute_project_regression",
    "project_quality_projection",
]


@dataclass(frozen=True)
class ProjectPlan:
    project_root: str
    interpreter: str
    selection_digest: str
    paths: tuple[str, ...]
    runtime_ready: bool
    reason: str = ""


def _file_digest(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fp:
        for chunk in iter(lambda: fp.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _compute_selection_digest(root: Path, ordered_paths: Sequence[str]) -> str:
    entries: list[dict[str, str]] = []
    for rel in ordered_paths:
        target = (root / rel).resolve()
        if not target.is_file() or root.resolve() not in target.parents:
            raise ValueError(f"Selected test file missing or outside root: {rel}")
        entries.append({"path": rel, "sha256": _file_digest(target)})
    payload = json.dumps({"root": str(root.resolve()), "files": entries}, sort_keys=True)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def probe_trusted_runtime(hub_python: str, *, project_root: Path | None = None) -> dict[str, Any]:
    """Verify a non-frozen Hub Python interpreter located outside the target project."""
    if getattr(sys, "frozen", False):
        return {"ready": False, "reason": "Frozen bundle cannot execute project code directly"}
    if not hub_python or not isinstance(hub_python, str):
        return {"ready": False, "reason": "Missing Python interpreter"}
    py_path = Path(hub_python)
    if not py_path.is_absolute() or os.path.normcase(str(py_path)) != os.path.normcase(str(Path(sys.executable))):
        return {"ready": False, "reason": "Use the verified Hub interpreter"}
    if not py_path.is_file():
        return {"ready": False, "reason": "Interpreter not found"}
    if project_root is not None:
        root = Path(project_root).resolve()
        if root in (py_path.resolve(), *py_path.resolve().parents, *py_path.parents):
            return {"ready": False, "reason": "Interpreter inside target project is forbidden"}
    try:
        proc = subprocess.run(
            [
                str(py_path),
                "-I",
                "-c",
                "import os,sys; sys.path.insert(0,os.getcwd()); "
                "import tools.orchestration.qa_platform,pytest; sys.exit(sys.version_info < (3,10))",
            ],
            cwd=Path(__file__).resolve().parents[1],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return {"ready": False, "reason": "Runtime probe failed"}
    if proc.returncode != 0:
        return {"ready": False, "reason": "Hub qa_platform unavailable in selected interpreter"}
    return {"ready": True, "interpreter": str(py_path), "reason": ""}


def plan_project_regression(
    project_root: Path,
    paths: Sequence[str],
    changed: Sequence[str],
    *,
    hub_python: str,
) -> ProjectPlan:
    """Create a read-only regression plan bound to exact file hashes."""
    root = Path(project_root).resolve()
    if not root.is_dir() or Path(project_root).is_symlink():
        raise ValueError("Invalid project root")
    ordered = tuple(str(p).strip() for p in paths if str(p).strip())
    if not ordered:
        raise ValueError("At least one test path is required")
    for rel in ordered:
        p = Path(rel)
        if rel.startswith("-") or p.is_absolute() or p.drive or ".." in p.parts or p.suffix != ".py":
            raise ValueError(f"Invalid relative test path: {rel}")
    probe = probe_trusted_runtime(hub_python, project_root=root)
    digest = _compute_selection_digest(root, ordered)
    if probe["ready"]:
        try:
            qa_platform.plan(root, list(ordered), list(changed))
        except Exception as exc:
            # Planning falls back cleanly to explicit file order on uninitialized project roots.
            _LOGGER.debug("Hub qa_platform.plan unavailable for %s: %s", root, exc)
    return ProjectPlan(
        project_root=str(root),
        interpreter=str(probe.get("interpreter", "")),
        selection_digest=digest,
        paths=ordered,
        runtime_ready=bool(probe["ready"]),
        reason=str(probe.get("reason") or ""),
    )


def verify_selection_digest(plan: ProjectPlan) -> bool:
    """Return True iff every planned file exists unchanged under project_root."""
    try:
        actual = _compute_selection_digest(Path(plan.project_root), plan.paths)
        return actual == plan.selection_digest
    except (ValueError, OSError):
        return False


def _default_runner(cmd: list[str], cwd: Path, timeout: int) -> tuple[int, str, str]:
    proc = subprocess.run(
        cmd,
        cwd=cwd,
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )
    return proc.returncode, (proc.stdout or "")[:MAX_OUTPUT_CHARS], (proc.stderr or "")[:MAX_OUTPUT_CHARS]


def execute_project_regression(
    plan: ProjectPlan,
    *,
    confirmed: bool,
    timeout: int = 120,
    runner_fn: RunnerFn | None = None,
) -> dict[str, Any]:
    """Execute a verified, user-confirmed regression plan in a non-frozen process."""
    if not confirmed:
        raise ValueError("Explicit confirmation is required before running project code")
    if not plan.runtime_ready:
        raise ValueError(f"Trusted runtime is not ready: {plan.reason}")
    if not verify_selection_digest(plan):
        raise ValueError("Selection digest drift detected; re-plan before execution")
    if timeout < 1 or timeout > 600:
        raise ValueError("Timeout must be between 1 and 600 seconds")
    cmd = [plan.interpreter, "-m", "pytest", "-q", "--", *plan.paths]
    runner = runner_fn or _default_runner
    rc, out, err = runner(cmd, Path(plan.project_root), timeout)
    return {
        "ok": rc == 0,
        "exit_code": rc,
        "selection_digest": plan.selection_digest,
        "paths": list(plan.paths),
        "stdout": out[:MAX_OUTPUT_CHARS],
        "stderr": err[:MAX_OUTPUT_CHARS],
        "source": "hub",
    }


def project_quality_projection(project_root: Path, *, run_id: str | None = None) -> dict[str, Any]:
    """Read-only projection from Hub `qa_view` / `qa_brief` (never launches tests)."""
    root = Path(project_root).resolve()
    view_summary: dict[str, Any] = {}
    brief_summary: dict[str, Any] = {}
    try:
        qview = qa_view.build_local_quality_view(root)
        view_summary = {"available": True, "fresh": getattr(qview, "fresh", True)}
    except Exception:
        view_summary = {"available": False, "fresh": False}
    if run_id:
        try:
            brief = qa_brief.summarize_run(root, run_id)
            brief_summary = {"available": True, "run_id": run_id, "headline": getattr(brief, "headline", "")}
        except Exception:
            brief_summary = {"available": False, "run_id": run_id}
    return {
        "source": "hub",
        "project_root": str(root),
        "runner_invoked": False,
        "quality_view": view_summary,
        "brief": brief_summary,
    }

def project_worker(payload: dict[str, Any]) -> dict[str, Any]:
    """Only the host selects the interpreter. The native layer owns single-use consent."""
    if not isinstance(payload, dict) or not isinstance(payload.get("project_root"), str):
        raise ValueError("Missing project")
    root = Path(payload["project_root"])
    if not root.is_absolute() or not root.is_dir() or root.is_symlink():
        raise ValueError("Invalid project")
    op = payload.get("op")
    if op == "project-read":
        return project_quality_projection(root, run_id=payload.get("run_id"))
    if op not in ("project-plan", "project-execute") or "hub_python" in payload:
        raise ValueError("Unsupported operation")
    paths = payload.get("paths")
    if not isinstance(paths, list) or not paths or len(paths) > 256 or not all(isinstance(p, str) and p.strip() for p in paths):
        raise ValueError("Invalid selection")
    now = int(time.time())
    if op == "project-execute":
        if payload.get("confirmed") is not True:
            return {"ok": False, "error": "consent_required"}
        expiry = payload.get("expires_at")
        if type(expiry) is not int or not now < expiry <= now + 300:
            return {"ok": False, "error": "expired"}
    interpreter = "" if getattr(sys, "frozen", False) else sys.executable
    plan = plan_project_regression(root, paths, [], hub_python=interpreter)
    runtime_id = ""
    if plan.runtime_ready:
        runtime_id = hashlib.sha256((plan.interpreter + _file_digest(Path(plan.interpreter))).encode()).hexdigest()
    if op == "project-plan":
        return {"project_root": plan.project_root, "paths": list(plan.paths), "selection_digest": plan.selection_digest,
                "runtime_ready": plan.runtime_ready, "reason": plan.reason, "expires_at": now + 300, "runtime_id": runtime_id}
    if not plan.runtime_ready:
        return {"ok": False, "error": "runtime_unavailable"}
    if runtime_id != payload.get("runtime_id") or plan.selection_digest != payload.get("selection_digest"):
        return {"ok": False, "error": "stale"}
    try:
        result = execute_project_regression(plan, confirmed=True)
    except subprocess.TimeoutExpired:
        return {"ok": False, "error": "timeout", "timed_out": True}
    return {key: result[key] for key in ("ok", "exit_code", "selection_digest", "paths", "source")}
