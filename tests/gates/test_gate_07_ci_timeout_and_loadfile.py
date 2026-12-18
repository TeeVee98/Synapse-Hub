#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""
4-Scenario Verification Suite: Gate 7 Configurable Timeout & xdist --dist loadfile
----------------------------------------------------------------------------------
Verifies that Gate 7 Hub regression execution:
  1. Uses a 900s default timeout (overridable via SYNAPSE_GATE7_TIMEOUT) and passes
     `--dist loadfile` when pytest-xdist is installed.
  2. Falls back safely to 900.0s on malformed, non-positive, or non-finite env values
     and reports the active timeout cleanly when subprocess.TimeoutExpired is raised.
  3. Propagates `--dist loadfile` in impact-tier xdist runs and configures publish_npm.yml
     with >= 30m job timeout, SYNAPSE_GATE7_TIMEOUT, and `--dist loadfile`.
  4. Keeps hub_publisher.py pre-flight verification timeout >= 900s and passes CLI syntax/lint.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

from tools.core.gates import gate_07_infer_linter as gate

REPO_ROOT = Path(__file__).resolve().parents[2]


# ---------------------------------------------------------------------------
# 1. POSITIVE: Default 900s timeout, env override, and --dist loadfile
# ---------------------------------------------------------------------------


def test_positive_hub_regression_uses_900s_default_and_loadfile(tmp_path: Path, monkeypatch) -> None:
    (tmp_path / "tests").mkdir()
    monkeypatch.delenv("SYNAPSE_GATE7_TIMEOUT", raising=False)
    monkeypatch.setattr(gate, "_try_cached_dod_receipt", lambda _: False)

    assert gate._resolve_hub_regression_timeout() == 900.0

    with patch.object(gate.importlib.util, "find_spec", return_value=object()), \
         patch.object(gate.subprocess, "run") as mock_run:
        mock_run.return_value = MagicMock(returncode=0, stdout="10 passed in 1.20s", stderr="")
        ok, handled = gate._run_hub_regression_suite(str(tmp_path))

    assert ok is True
    assert handled is False
    pytest_call = next(c for c in mock_run.call_args_list if "pytest" in c.args[0])
    cmd = pytest_call.args[0]
    assert "-n" in cmd
    assert "--dist" in cmd
    assert cmd[cmd.index("--dist") + 1] == "loadfile"
    assert pytest_call.kwargs["timeout"] == 900.0

    # Valid positive SYNAPSE_GATE7_TIMEOUT override takes effect
    monkeypatch.setenv("SYNAPSE_GATE7_TIMEOUT", "1200")
    assert gate._resolve_hub_regression_timeout() == 1200.0

    # Configurable infer_linter timeout defaults to 180s and falls back safely
    monkeypatch.delenv("SYNAPSE_GATE7_LINT_TIMEOUT", raising=False)
    assert gate._resolve_infer_linter_timeout() == 180.0
    monkeypatch.setenv("SYNAPSE_GATE7_LINT_TIMEOUT", "240")
    assert gate._resolve_infer_linter_timeout() == 240.0
    for bad_val in ("abc", "0", "-10", "nan", "inf", ""):
        monkeypatch.setenv("SYNAPSE_GATE7_LINT_TIMEOUT", bad_val)
        assert gate._resolve_infer_linter_timeout() == 180.0


# ---------------------------------------------------------------------------
# 2. NEGATIVE: Invalid / non-positive / NaN env values fall back & timeout reports value
# ---------------------------------------------------------------------------


def test_negative_invalid_timeout_env_falls_back_and_timeout_handled(tmp_path: Path, monkeypatch) -> None:
    for bad_val in ("abc", "0", "-50", "nan", "inf", "-inf", ""):
        monkeypatch.setenv("SYNAPSE_GATE7_TIMEOUT", bad_val)
        assert gate._resolve_hub_regression_timeout() == 900.0, f"Failed fallback for {bad_val!r}"

    (tmp_path / "tests").mkdir()
    monkeypatch.setenv("SYNAPSE_GATE7_TIMEOUT", "750")
    monkeypatch.setattr(gate, "_try_cached_dod_receipt", lambda _: False)

    with patch.object(gate.subprocess, "run", side_effect=subprocess.TimeoutExpired(cmd="pytest", timeout=750.0)), \
         patch.object(gate, "safe_print") as mock_print:
        ok, handled = gate._run_hub_regression_suite(str(tmp_path))

    assert ok is False
    assert handled is True
    printed = "\n".join(str(c.args[0]) for c in mock_print.call_args_list if c.args)
    assert "750s" in printed


# ---------------------------------------------------------------------------
# 3. BOUNDARY: Impact-tier xdist --dist loadfile & publish_npm.yml workflow contract
# ---------------------------------------------------------------------------


def test_boundary_impact_tier_loadfile_and_publish_npm_workflow(tmp_path: Path) -> None:
    changed = [f"tests/test_sample_{i}.py" for i in range(4)]
    with patch.object(gate.importlib.util, "find_spec", return_value=object()), \
         patch.object(gate.subprocess, "run") as mock_run:
        mock_run.return_value = MagicMock(returncode=0, stdout="4 passed in 0.50s", stderr="")
        ok = gate._run_impact_pytest_suites(str(tmp_path), changed)

    assert ok is True
    pytest_call = next(c for c in mock_run.call_args_list if "pytest" in c.args[0])
    cmd = pytest_call.args[0]
    assert "-n" in cmd
    assert "--dist" in cmd
    assert cmd[cmd.index("--dist") + 1] == "loadfile"

    wf_text = (REPO_ROOT / ".github" / "workflows" / "publish_npm.yml").read_text(encoding="utf-8")
    assert "SYNAPSE_GATE7_TIMEOUT" in wf_text
    assert "--dist loadfile" in wf_text
    assert "timeout-minutes: 35" in wf_text


# ---------------------------------------------------------------------------
# 4. CLI CONTRACT: hub_publisher preflight timeout >= 900s & --dry-run CLI
# ---------------------------------------------------------------------------


def test_cli_hub_publisher_preflight_timeout_and_dry_run() -> None:
    pub_source = (REPO_ROOT / "tools" / "hub" / "hub_publisher.py").read_text(encoding="utf-8")
    assert "timeout=960.0" in pub_source

    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GITHUB_TOKEN": "dry-run-token"}
    proc = subprocess.run(
        [sys.executable, str(REPO_ROOT / "tools" / "hub" / "hub_publisher.py"), "--dry-run", "--skip-verify"],
        cwd=str(REPO_ROOT),
        env=env,
        capture_output=True,
        encoding="utf-8", text=True,
        timeout=30,
        check=False,
    )
    assert proc.returncode == 0, f"hub_publisher --dry-run failed:\n{proc.stdout}\n{proc.stderr}"
    assert "DRY-RUN" in proc.stdout


def test_positive_gate7_marker_and_shard_env_propagation(tmp_path: Path, monkeypatch) -> None:
    (tmp_path / "tests").mkdir()
    monkeypatch.setenv("SYNAPSE_GATE7_MARKER", "not slow")
    monkeypatch.setenv("SYNAPSE_GATE7_SHARD", "1/2")
    monkeypatch.setattr(gate, "_try_cached_dod_receipt", lambda _: False)

    marker, shard = gate.resolve_gate7_marker_and_shard(
        {"SYNAPSE_GATE7_MARKER": "not slow", "SYNAPSE_GATE7_SHARD": "1/2"}
    )
    assert marker == "not slow"
    assert shard == (1, 2)

    with patch.object(gate.importlib.util, "find_spec", return_value=object()), \
         patch.object(gate.subprocess, "run") as mock_run:
        mock_run.return_value = MagicMock(returncode=0, stdout="12 passed in 0.90s", stderr="")
        ok, handled = gate._run_hub_regression_suite(str(tmp_path))

    assert ok is True
    assert handled is False
    cmd = next(c for c in mock_run.call_args_list if "pytest" in c.args[0]).args[0]
    pytest_args = cmd[cmd.index("pytest") + 1 :]
    assert "-m" in pytest_args and pytest_args[pytest_args.index("-m") + 1] == "not slow"
    assert "--shard-index" in pytest_args and pytest_args[pytest_args.index("--shard-index") + 1] == "1"
    assert "--shard-total" in pytest_args and pytest_args[pytest_args.index("--shard-total") + 1] == "2"


def test_negative_gate7_rejects_unsafe_marker_and_malformed_shard(tmp_path: Path, monkeypatch) -> None:
    (tmp_path / "tests").mkdir()
    monkeypatch.setattr(gate, "_try_cached_dod_receipt", lambda _: False)

    for bad_marker in ("slow; rm -rf /", "unit", "not fast", "$(id)"):
        monkeypatch.setenv("SYNAPSE_GATE7_MARKER", bad_marker)
        monkeypatch.delenv("SYNAPSE_GATE7_SHARD", raising=False)
        with patch.object(gate.subprocess, "run") as mock_run:
            ok, handled = gate._run_hub_regression_suite(str(tmp_path))
        assert ok is False and handled is True
        mock_run.assert_not_called()

    monkeypatch.delenv("SYNAPSE_GATE7_MARKER", raising=False)
    for bad_shard in ("0/2", "3/2", "abc", "1/0"):
        monkeypatch.setenv("SYNAPSE_GATE7_SHARD", bad_shard)
        with patch.object(gate.subprocess, "run") as mock_run:
            ok, handled = gate._run_hub_regression_suite(str(tmp_path))
        assert ok is False and handled is True
        mock_run.assert_not_called()


def test_boundary_gate7_unset_marker_and_shard_runs_full_suite() -> None:
    assert gate.resolve_gate7_marker_and_shard({}) == (None, None)
    assert gate.resolve_gate7_marker_and_shard({"SYNAPSE_GATE7_MARKER": "  ", "SYNAPSE_GATE7_SHARD": ""}) == (None, None)
    assert gate.resolve_gate7_marker_and_shard({"SYNAPSE_GATE7_MARKER": "slow"}) == ("slow", None)

