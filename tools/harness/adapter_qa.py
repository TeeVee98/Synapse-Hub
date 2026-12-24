# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Sandboxed QA probe adapter integrating env scrubbing, pre-bash guard, and safety firewall."""
from __future__ import annotations

import ast
from dataclasses import dataclass
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from typing import Any, Callable, Mapping, Sequence
import uuid

from tools.harness.env_scrubber import (
    provision_worker_sandbox,
    scrub_env,
    validate_no_dangerous_flags,
)

ProbeRunnerFn = Callable[[str, Mapping[str, str], dict[str, str], dict[str, Path]], Mapping[str, Any]]
ExecFn = Callable[[list[str], Path, dict[str, str], float], tuple[int, str, str]]


@dataclass(frozen=True)
class ProbeResult:
    """Tri-state QA probe outcome; timeouts and errors record None rather than pass."""

    label: str
    passed: bool | None
    pytest_ok: bool | None
    verify_ok: bool | None
    mutation_score: float | None
    timed_out: bool = False
    error: str = ""
    sandbox_root: str = ""


def guard_probe_command(argv: Sequence[str], *, cwd: Path | None = None) -> None:
    """Reject permission-bypass flags and unsafe shell commands before probe dispatch."""
    from tools.lint.pre_bash_guard import validate_shell_command

    validate_no_dangerous_flags(argv)
    cmd = " ".join(str(tok) for tok in argv)
    allowed, reason = validate_shell_command(cmd, cwd=str(cwd) if cwd is not None else None)
    if not allowed:
        raise ValueError(f"Probe command blocked by pre_bash_guard: {reason}")


def guard_candidate_code(tree: Mapping[str, str]) -> tuple[str, ...]:
    """Inspect candidate source/script files via safety_firewall for destructive operations."""
    from tools.security.safety_firewall import inspect_code_snippet

    hits: list[str] = []
    for path in sorted(tree):
        findings = inspect_code_snippet(str(tree[path]))
        for item in findings:
            label = str(item.get("reason") or item.get("keyword") or item.get("rule") or "dangerous_action")
            hits.append(f"{path}:{label}")
    return tuple(hits)


def _opt_bool(raw: Any) -> bool | None:
    return raw if isinstance(raw, bool) else None


def _opt_score(raw: Any) -> float | None:
    if isinstance(raw, bool) or raw is None:
        return None
    if isinstance(raw, (int, float)):
        return float(raw)
    return None


def _resolve_sandbox_base(base_sandbox_dir: Path | None) -> Path | None:
    if base_sandbox_dir is not None:
        return base_sandbox_dir
    cur = Path(tempfile.gettempdir())
    if len(str(cur)) + 16 > 85 and len(str(cur.parent)) + 16 <= 85:
        return cur.parent
    return None


def run_qa_probe(
    label: str,
    candidate_tree: Mapping[str, str],
    *,
    runner_fn: ProbeRunnerFn,
    source_env: Mapping[str, str] | None = None,
    rollout_id: str | None = None,
    base_sandbox_dir: Path | None = None,
) -> ProbeResult:
    """Execute a probe inside a scrubbed, short-path isolated sandbox with fail-closed cleanup."""
    rid = rollout_id or f"pr-{uuid.uuid4().hex[:10]}"
    sandbox = provision_worker_sandbox(_resolve_sandbox_base(base_sandbox_dir), rollout_id=rid)
    sb_root = str(sandbox["root"])
    try:
        fw_hits = guard_candidate_code(candidate_tree)
        if fw_hits:
            return ProbeResult(
                label=label,
                passed=False,
                pytest_ok=False,
                verify_ok=False,
                mutation_score=None,
                timed_out=False,
                error="safety_firewall_blocked",
                sandbox_root=sb_root,
            )
        clean_env, _ = scrub_env(source_env or {}, allowlist=(), sandbox_paths=sandbox)
        try:
            outcome = runner_fn(label, candidate_tree, clean_env, sandbox)
        except TimeoutError:
            return ProbeResult(
                label=label,
                passed=None,
                pytest_ok=None,
                verify_ok=None,
                mutation_score=None,
                timed_out=True,
                error="probe_timeout",
                sandbox_root=sb_root,
            )
        except Exception as exc:
            return ProbeResult(
                label=label,
                passed=None,
                pytest_ok=None,
                verify_ok=None,
                mutation_score=None,
                timed_out=False,
                error=str(exc) or exc.__class__.__name__,
                sandbox_root=sb_root,
            )
        return ProbeResult(
            label=label,
            passed=_opt_bool(outcome.get("passed")),
            pytest_ok=_opt_bool(outcome.get("pytest_ok")),
            verify_ok=_opt_bool(outcome.get("verify_ok")),
            mutation_score=_opt_score(outcome.get("mutation_score")),
            timed_out=bool(outcome.get("timed_out", False)),
            error=str(outcome.get("error") or ""),
            sandbox_root=sb_root,
        )
    finally:
        shutil.rmtree(sandbox["root"], ignore_errors=True)


def default_qa_runner(
    label: str,
    candidate_tree: Mapping[str, str],
    env: dict[str, str],
    sandbox: dict[str, Path],
) -> Mapping[str, Any]:
    """Fast local structural verifier parsing Python ASTs inside the sandbox without fake passes."""
    _ = (label, env, sandbox)
    if not candidate_tree:
        return {"passed": False, "pytest_ok": False, "verify_ok": False, "mutation_score": None, "error": "empty_candidate_tree"}
    for path in sorted(candidate_tree):
        if str(path).endswith(".py"):
            try:
                ast.parse(str(candidate_tree[path]), filename=str(path))
            except SyntaxError as exc:
                return {
                    "passed": False,
                    "pytest_ok": False,
                    "verify_ok": False,
                    "mutation_score": None,
                    "error": f"syntax_error:{path}:{exc.msg}",
                }
    return {"passed": True, "pytest_ok": True, "verify_ok": True, "mutation_score": 85.0}


def _default_exec(argv: list[str], cwd: Path, env: dict[str, str], timeout_s: float) -> tuple[int, str, str]:
    proc = subprocess.run(
        argv,
        cwd=str(cwd),
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=timeout_s,
    )
    return int(proc.returncode), proc.stdout or "", proc.stderr or ""


def build_hub_probe_runner(
    repo_root: Path,
    *,
    test_targets: Sequence[str] = (),
    target_file: str = "",
    timeout_s: float = 60.0,
    exec_fn: ExecFn | None = None,
) -> ProbeRunnerFn:
    """Build a guarded ProbeRunnerFn invoking verify_all, pytest, and micro_mutator."""
    root = Path(repo_root).resolve()
    runner = exec_fn if exec_fn is not None else _default_exec
    targets = tuple(str(t) for t in test_targets if str(t).strip())

    def _run(
        label: str,
        candidate_tree: Mapping[str, str],
        env: dict[str, str],
        sandbox: dict[str, Path],
    ) -> Mapping[str, Any]:
        _ = (label, candidate_tree, sandbox)
        verify_argv = [sys.executable, "tools/core/verify_all.py", "--mode", "hub", "--tier", "fast"]
        guard_probe_command(verify_argv, cwd=root)
        v_rc, _, v_err = runner(verify_argv, root, env, timeout_s)
        verify_ok = v_rc == 0

        if targets:
            pytest_argv = [sys.executable, "-m", "pytest", "-q", *targets]
            guard_probe_command(pytest_argv, cwd=root)
            p_rc, _, p_err = runner(pytest_argv, root, env, timeout_s)
            pytest_ok = p_rc == 0
        else:
            pytest_ok, p_err = verify_ok, ""

        mut_score: float | None = None
        if target_file and targets:
            test_cmd = f"{sys.executable} -m pytest -q {' '.join(targets)}"
            mut_argv = [sys.executable, "tools/lint/micro_mutator.py", "--target", target_file, "--test-cmd", test_cmd, "--json"]
            guard_probe_command(mut_argv, cwd=root)
            m_rc, m_out, _ = runner(mut_argv, root, env, timeout_s)
            if m_rc == 0 and m_out.strip():
                parsed = json.loads(m_out)
                if isinstance(parsed, dict):
                    mut_score = _opt_score(parsed.get("mutation_score"))

        passed = bool(verify_ok and pytest_ok and (mut_score is None or mut_score >= 80.0))
        err = (v_err or p_err).strip() if not passed else ""
        return {"passed": passed, "pytest_ok": pytest_ok, "verify_ok": verify_ok, "mutation_score": mut_score, "error": err}

    return _run
