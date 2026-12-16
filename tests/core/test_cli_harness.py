#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""4-Scenario verification suite for tests.helpers.cli_harness."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from tests.helpers.cli_harness import run_cli_inprocess

REPO_ROOT = Path(__file__).resolve().parent.parent.parent


def test_positive_script_and_module_inprocess_execution(tmp_path: Path) -> None:
    """Positive: runs both a tools/ script and -m module in-process with stdout capture."""
    script = REPO_ROOT / "tools" / "core" / "model_registry.py"
    res = run_cli_inprocess([sys.executable, str(script), "--json"], capture_output=True, text=True)
    assert res.returncode == 0
    payload = json.loads(res.stdout)
    assert isinstance(payload, dict)

    mod_res = run_cli_inprocess(
        [sys.executable, "-m", "tools.core.model_registry", "--json"],
        capture_output=True,
        text=True,
    )
    assert mod_res.returncode == 0
    assert isinstance(json.loads(mod_res.stdout), dict)


def test_negative_missing_script_and_check_true_raises(tmp_path: Path) -> None:
    """Negative: missing script returns rc=2 and check=True raises CalledProcessError."""
    missing = tmp_path / "does_not_exist.py"
    res = run_cli_inprocess([sys.executable, str(missing)], capture_output=True, text=True)
    assert res.returncode == 2
    assert "No such file" in res.stderr

    failing_script = tmp_path / "fail_cli.py"
    failing_script.write_text("import sys\nsys.stderr.write('boom\\n')\nsys.exit(3)\n", encoding="utf-8")
    with pytest.raises(subprocess.CalledProcessError) as exc_info:
        run_cli_inprocess([sys.executable, str(failing_script)], capture_output=True, text=True, check=True)
    assert exc_info.value.returncode == 3
    assert "boom" in exc_info.value.stderr


def test_boundary_empty_cmd_and_stdin_cwd_env_isolation(tmp_path: Path) -> None:
    """Boundary: rejects empty cmd and restores cwd, env, and stdin cleanly."""
    with pytest.raises(ValueError):
        run_cli_inprocess([])

    echo_script = tmp_path / "echo_env.py"
    echo_script.write_text(
        "import os, sys\n"
        "data = sys.stdin.read()\n"
        "sys.stdout.reconfigure(encoding='utf-8')\n"
        "print(f\"{os.getcwd()}|{os.environ.get('TEST_HARNESS_FLAG', '')}|{data.strip()}\")\n",
        encoding="utf-8",
    )
    orig_cwd = os.getcwd()
    orig_flag = os.environ.get("TEST_HARNESS_FLAG")

    custom_env = dict(os.environ)
    custom_env["TEST_HARNESS_FLAG"] = "HERMETIC_OK"
    res = run_cli_inprocess(
        [sys.executable, str(echo_script)],
        cwd=tmp_path,
        env=custom_env,
        input="hello-stdin\n",
        capture_output=True,
        text=True,
    )
    assert res.returncode == 0
    assert str(tmp_path.resolve()) in res.stdout
    assert "HERMETIC_OK" in res.stdout
    assert "hello-stdin" in res.stdout
    assert os.getcwd() == orig_cwd
    assert os.environ.get("TEST_HARNESS_FLAG") == orig_flag

    # Regression: even when env=None, child mutations to os.environ must never leak to parent worker
    orig_offline = os.environ.get("AGENT_QA_OFFLINE")
    leak_script = tmp_path / "env_mutator.py"
    leak_script.write_text("import os\nos.environ['AGENT_QA_OFFLINE'] = '1'\nprint('mutated')\n", encoding="utf-8")
    res_leak = run_cli_inprocess([sys.executable, str(leak_script)], capture_output=True, text=True)
    assert res_leak.returncode == 0
    assert os.environ.get("AGENT_QA_OFFLINE") == orig_offline


def test_cli_bytes_mode_and_unhandled_exception_returns_nonzero(tmp_path: Path) -> None:
    """Resilience: supports default/text=False bytes output, empty stdin EOF, and rc=1 on crash."""
    ok_script = tmp_path / "bytes_ok.py"
    ok_script.write_text("import sys\n_ = sys.stdin.read()\nprint('bytes-check')\n", encoding="utf-8")
    # Default (text omitted) matches subprocess.run bytes contract and never blocks on stdin
    res_default = run_cli_inprocess([sys.executable, str(ok_script)], capture_output=True)
    assert res_default.returncode == 0
    assert isinstance(res_default.stdout, bytes)
    assert b"bytes-check" in res_default.stdout

    res_bytes = run_cli_inprocess([sys.executable, str(ok_script)], capture_output=True, text=False)
    assert res_bytes.returncode == 0
    assert isinstance(res_bytes.stdout, bytes)
    assert b"bytes-check" in res_bytes.stdout

    crash_script = tmp_path / "crash_cli.py"
    crash_script.write_text("raise RuntimeError('kaboom')\n", encoding="utf-8")
    res_crash = run_cli_inprocess([sys.executable, str(crash_script)], capture_output=True, text=True)
    assert res_crash.returncode == 1
    assert "RuntimeError: kaboom" in res_crash.stderr

    # Isolated flag (-I) and inline code (-c) execution
    res_flag = run_cli_inprocess([sys.executable, "-I", str(ok_script)], capture_output=True, text=True)
    assert res_flag.returncode == 0
    assert "bytes-check" in res_flag.stdout

    res_code = run_cli_inprocess(
        [sys.executable, "-c", "import sys; print('inline:' + ','.join(sys.argv[1:]))", "a", "b"],
        capture_output=True,
        text=True,
    )
    assert res_code.returncode == 0
    assert "inline:a,b" in res_code.stdout

    # Unit checks for internal exit normalization, path resolution, and main() signature guard
    import io as _io
    from tests.helpers.cli_harness import (
        _CaptureTextIO,
        _can_call_main_zero_args,
        _normalize_exit_code,
        _resolve_direct_main_module,
        _resolve_script_path,
    )

    err_buf = _io.StringIO()
    assert _normalize_exit_code(None, err_buf) == 0
    assert _normalize_exit_code(False, err_buf) == 0
    assert _normalize_exit_code(True, err_buf) == 1
    assert _normalize_exit_code(7, err_buf) == 7
    assert _normalize_exit_code("fatal msg", err_buf) == 1
    assert "fatal msg" in err_buf.getvalue()

    assert _can_call_main_zero_args(lambda: 0) is True
    assert _can_call_main_zero_args(lambda argv=None: 0) is True
    assert _can_call_main_zero_args(lambda req: 0) is False
    assert _can_call_main_zero_args(None) is False

    class _BadSigCallable:
        @property
        def __signature__(self):
            raise ValueError("no sig")

        def __call__(self):
            return 0

    assert _can_call_main_zero_args(_BadSigCallable()) is False

    cap = _CaptureTextIO()
    assert cap.isatty() is False
    cap.reconfigure(errors="replace")
    assert cap.encoding == "utf-8"
    cap.reconfigure(encoding="latin-1")
    assert cap.encoding == "latin-1"

    rel_script = tmp_path / "cwd_local.py"
    rel_script.write_text("print('ok')\n", encoding="utf-8")
    assert _resolve_script_path("cwd_local.py", cwd=tmp_path) == rel_script.resolve()

    assert _resolve_direct_main_module(REPO_ROOT / "tools" / "core" / "model_registry.py") == "tools.core.model_registry"
    assert _resolve_direct_main_module(REPO_ROOT / "tools" / "__init__.py") is None
    assert _resolve_direct_main_module(REPO_ROOT / "tests" / "core" / "test_cli_harness.py") is None
    assert _resolve_direct_main_module(REPO_ROOT / "tools" / "tools_schema.json") is None


