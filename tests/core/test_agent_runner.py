#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License

"""
tests/core/test_agent_runner.py — 4-Scenario Test Battery for Context-Shielded Agent Runner
-------------------------------------------------------------------------------------
Validates agent_runner.py across:
  1. Positive Scenarios (successful process execution, log generation, <60 token summary)
  2. Negative Scenarios (exit code preservation, failure excerpt extraction, missing binary)
  3. Boundary Scenarios (empty command, watch/interactive trap guard, process timeout termination)
  4. CLI Flag Scenarios (--json formatting, --allow-watch override, custom --label and --log-dir)
"""

import json
import os
import signal
import sys
from unittest.mock import MagicMock, patch

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
TOOLS_DIR = os.path.join(ROOT_DIR, "tools")
for p in (ROOT_DIR, TOOLS_DIR):
    if p not in sys.path:
        sys.path.insert(0, p)

from tools.core.agent_runner import (
    _terminate_timed_out_process,
    execute_agent_run,
    detect_watch_flags,
    extract_failure_excerpt,
    main,
)


class TestAgentRunnerPositive:
    """Scenario A: Positive paths with successful command execution."""

    def test_successful_command_execution(self, tmp_path):
        log_dir = str(tmp_path / "logs")
        cmd = [sys.executable, "-c", "print('Hello Synapse Agent'); print('Line 2')"]

        result = execute_agent_run(
            command=cmd,
            timeout_sec=10.0,
            log_dir=log_dir,
            label="positive_test",
        )

        assert result["status"] == "PASSED"
        assert result["exit_code"] == 0
        assert result["duration_sec"] >= 0.0
        assert os.path.isfile(result["log_path"])
        assert result["failure_excerpt"] == []
        assert "completed successfully" in result["summary"]

        with open(result["log_path"], "r", encoding="utf-8") as f:
            content = f.read()
        assert "Hello Synapse Agent" in content
        assert "Line 2" in content

    def test_summary_under_60_tokens_token_budget(self, tmp_path):
        log_dir = str(tmp_path / "logs")
        cmd = [sys.executable, "-c", "print('OK')"]

        result = execute_agent_run(
            command=cmd,
            timeout_sec=5.0,
            log_dir=log_dir,
        )

        summary_words = result["summary"].split()
        # Word count is strict upper bound for token count in simple English
        assert len(summary_words) < 30
        assert result["status"] == "PASSED"


class TestAgentRunnerNegative:
    """Scenario B: Negative paths with failures, exit codes, and excerpts."""

    def test_failed_command_captures_exit_code_and_excerpt(self, tmp_path):
        log_dir = str(tmp_path / "logs")
        cmd = [
            sys.executable,
            "-c",
            "import sys; sys.stderr.write('Fatal DB connection failed\\n'); sys.exit(42)",
        ]

        result = execute_agent_run(
            command=cmd,
            timeout_sec=10.0,
            log_dir=log_dir,
            label="fail_test",
            max_excerpt=5,
        )

        assert result["status"] == "FAILED"
        assert result["exit_code"] == 42
        assert os.path.isfile(result["log_path"])
        assert len(result["failure_excerpt"]) >= 1
        assert any("Fatal DB connection failed" in line for line in result["failure_excerpt"])
        assert "exit code 42" in result["summary"]

    def test_nonexistent_binary_returns_127_without_crash(self, tmp_path):
        log_dir = str(tmp_path / "logs")
        cmd = ["__definitely_non_existent_binary_synapse_999__", "--flag"]

        result = execute_agent_run(
            command=cmd,
            timeout_sec=5.0,
            log_dir=log_dir,
        )

        assert result["status"] == "FAILED"
        assert result["exit_code"] == 127
        assert "Command not found" in result["summary"]
        assert len(result["failure_excerpt"]) == 1


class TestAgentRunnerBoundary:
    """Scenario C: Boundary conditions, watch traps, timeouts, and limits."""

    def test_empty_command_fails_gracefully(self):
        result = execute_agent_run(command=[])
        assert result["status"] == "FAILED"
        assert result["exit_code"] == 2
        assert "No command specified" in result["summary"]

    def test_watch_flag_circuit_breaker_intercepts_before_spawning(self, tmp_path):
        log_dir = str(tmp_path / "logs")

        # Test various watch tokens
        watch_cmds = [
            ["pytest", "--watch"],
            ["pnpm", "test", "-w"],
            ["jest", "--watchAll"],
            ["npm", "run", "test:watch"],
            ["npm", "run", "dev:ui"],
        ]

        for cmd in watch_cmds:
            offending = detect_watch_flags(cmd)
            assert offending is not None

            result = execute_agent_run(
                command=cmd,
                log_dir=log_dir,
                allow_watch=False,
            )
            assert result["status"] == "FAILED"
            assert result["exit_code"] == 2
            assert "Blocked by agent safety guard" in result["summary"]
            # Zero log file created since process was blocked before spawn
            assert result["log_path"] == ""

    def test_process_timeout_cleanly_terminates_and_returns_124(self, tmp_path):
        log_dir = str(tmp_path / "logs")
        # Command that would hang without timeout
        cmd = [
            sys.executable,
            "-c",
            "import time; time.sleep(10)",
        ]

        result = execute_agent_run(
            command=cmd,
            timeout_sec=0.5,
            log_dir=log_dir,
            label="timeout_test",
        )

        assert result["status"] == "TIMEOUT"
        assert result["exit_code"] == 124
        assert "timed out after 0.5s" in result["summary"]
        assert os.path.isfile(result["log_path"])

    def test_excerpt_truncation_boundary(self):
        long_log = "\n".join([f"Log line {i}" for i in range(100)])
        excerpt = extract_failure_excerpt(long_log, max_lines=15)
        assert len(excerpt) == 15
        assert excerpt[-1] == "Log line 99"


class TestAgentRunnerCLIFlags:
    """Scenario D: CLI interface, flags, and JSON output formatting."""

    def test_cli_json_flag_output(self, tmp_path, capsys):
        log_dir = str(tmp_path / "logs")
        exit_code = main([
            "--json",
            "--log-dir", log_dir,
            "--label", "cli_json",
            "--",
            sys.executable, "-c", "print('JSON CLI Output Test')",
        ])

        assert exit_code == 0
        captured = capsys.readouterr().out
        data = json.loads(captured)
        assert data["status"] == "PASSED"
        assert data["exit_code"] == 0
        assert "JSON CLI Output Test" in open(data["log_path"]).read()

    def test_cli_allow_watch_override(self, tmp_path, capsys):
        log_dir = str(tmp_path / "logs")
        # With --allow-watch, runner does not block watch flag
        exit_code = main([
            "--allow-watch",
            "--json",
            "--log-dir", log_dir,
            "--",
            sys.executable, "-c", "import sys; print('Watch allowed'); sys.exit(0)", "--watch",
        ])

        assert exit_code == 0
        data = json.loads(capsys.readouterr().out)
        assert data["status"] == "PASSED"

    def test_cli_non_json_human_output(self, tmp_path, capsys):
        log_dir = str(tmp_path / "logs")
        exit_code = main([
            "--log-dir", log_dir,
            "--",
            sys.executable, "-c", "print('Human Output Test')",
        ])
        assert exit_code == 0
        out = capsys.readouterr().out
        assert "[PASSED]" in out
        assert "Log:" in out

    def test_ast_command_guard_intercepts_destructive_command(self, tmp_path):
        res = execute_agent_run(["rm", "-rf", "/"], log_dir=str(tmp_path))
        assert res["status"] == "FAILED"
        assert res["exit_code"] == 2
        assert "Blocked by AST command safety guard" in res["summary"]

    def test_output_offloader_integrated_on_large_output(self, tmp_path):
        # Generate large output > 2KB
        script = "print('X' * 3000)"
        res = execute_agent_run([sys.executable, "-c", script], log_dir=str(tmp_path))
        assert res["status"] == "PASSED"
        assert res["offloaded"] is not None
        assert res["offloaded"]["total_bytes"] >= 3000

    def test_docker_failure_never_executes_on_host(self, tmp_path):
        command = ["echo", "hello"]
        with patch("tools.runtime.docker_sandbox_runner.DockerSandboxRunner.is_docker_available", return_value=False), \
             patch("tools.core.agent_runner._run_local_subprocess") as local:
            result = execute_agent_run(command, sandbox="docker", log_dir=str(tmp_path))
        local.assert_not_called()
        assert result["status"] == "FAILED"
        assert result["exit_code"] == 125
        assert "Docker" in result["failure_excerpt"][0]

    def test_docker_startup_error_is_reported(self, tmp_path):
        with patch("tools.runtime.docker_sandbox_runner.DockerSandboxRunner", side_effect=RuntimeError("boom")), \
             patch("tools.core.agent_runner._run_local_subprocess") as local:
            result = execute_agent_run(["echo"], sandbox="docker", log_dir=str(tmp_path))
        local.assert_not_called()
        assert result["exit_code"] == 125
        assert "boom" in result["failure_excerpt"][0]

    def test_docker_grants_without_docker_reject_local_execution(self, tmp_path):
        with patch("tools.core.agent_runner._run_local_subprocess") as local:
            result = execute_agent_run(["echo"], log_dir=str(tmp_path), docker_write_dir="reports")
        local.assert_not_called()
        assert result["exit_code"] == 2

    def test_cli_passes_only_requested_docker_grants(self, tmp_path, capsys):
        with patch("tools.runtime.docker_sandbox_runner.DockerSandboxRunner") as runner:
            runner.return_value.run_sandboxed.return_value = {
                "sandboxed": True, "exit_code": 7, "status": "FAILED", "stdout": "out\n", "stderr": "err",
            }
            rc = main(["--json", "--log-dir", str(tmp_path), "--sandbox", "docker",
                       "--docker-network", "--docker-write-dir", "reports", "--", "echo", "hi"])
        assert rc == 7
        result = json.loads(capsys.readouterr().out)
        assert result["failure_excerpt"] == ["out", "err"]
        assert runner.call_args.kwargs["config"].network_enabled is True
        assert runner.call_args.kwargs["config"].writable_subdir == "reports"
        runner.return_value.run_sandboxed.assert_called_once_with(["echo", "hi"])

    def test_terminate_timed_out_process_posix_and_windows_paths(self, tmp_path):
        proc = MagicMock()
        proc.pid = 43210
        proc.communicate.return_value = ("partial", None)
        sigkill = getattr(signal, "SIGKILL", 9)

        with patch("os.getpgid", return_value=43210, create=True), patch(
            "os.killpg", create=True
        ) as mock_killpg, patch.object(signal, "SIGKILL", sigkill, create=True):
            out = _terminate_timed_out_process(proc, is_posix=True)
        assert out == "partial"
        mock_killpg.assert_called_once_with(43210, sigkill)

        proc2 = MagicMock()
        proc2.pid = 43211
        proc2.communicate.return_value = ("fallback", None)
        with patch("os.getpgid", side_effect=ProcessLookupError(), create=True):
            _terminate_timed_out_process(proc2, is_posix=True)
        proc2.kill.assert_called_once()

        proc3 = MagicMock()
        proc3.communicate.return_value = ("win", None)
        _terminate_timed_out_process(proc3, is_posix=False)
        proc3.kill.assert_called_once()

        with patch("tools.core.agent_runner.sys.platform", "win32"), patch(
            "tools.core.agent_runner.subprocess.Popen"
        ) as mock_popen:
            mock_proc = MagicMock()
            mock_proc.communicate.return_value = ("ok", None)
            mock_proc.returncode = 0
            mock_popen.return_value = mock_proc
            execute_agent_run(["echo", "hi"], log_dir=str(tmp_path / "win_logs"))
            assert mock_popen.call_args.kwargs["start_new_session"] is False
