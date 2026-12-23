# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Sandboxed QA probe adapter integrating env scrubbing, pre-bash guard, and safety firewall."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import shutil
from typing import Any, Callable, Mapping, Sequence
import uuid

from tools.harness.env_scrubber import (
    provision_worker_sandbox,
    scrub_env,
    validate_no_dangerous_flags,
)

ProbeRunnerFn = Callable[[str, Mapping[str, str], dict[str, str], dict[str, Path]], Mapping[str, Any]]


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
    sandbox = provision_worker_sandbox(base_sandbox_dir, rollout_id=rid)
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
