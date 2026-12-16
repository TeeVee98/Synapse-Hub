# SPDX-FileCopyrightText: © 2026 Thế Vị (@TeeVee98) <https://github.com/TeeVee98/Synapse-Hub>
# SPDX-License-Identifier: MIT
# -*- coding: utf-8 -*-
"""Unit tests for DockerSandboxRunner (tests/orchestration/test_docker_sandbox_runner.py).

Verifies Docker command construction, dynamic SYNAPSE_MODE propagation,
Windows mount path normalization, fallback behavior, resource limits,
execution status handling, and Compose V2 template compliance.

Author: Thế Vị (@TeeVee98) <https://github.com/TeeVee98/Synapse-Hub>
License: MIT
"""

import csv
from dataclasses import FrozenInstanceError
import os
from pathlib import Path
import subprocess
from unittest.mock import MagicMock, patch

import pytest

from tools.runtime.docker_sandbox_runner import DockerSandboxRunner, SandboxConfig


@pytest.fixture
def default_runner():
    return DockerSandboxRunner()


def test_sandbox_config_defaults(default_runner):
    cfg = default_runner.config
    dockerfile = Path(__file__).resolve().parents[2] / "Dockerfile"
    assert cfg.image == dockerfile.read_text(encoding="utf-8").split("FROM ")[1].splitlines()[0]
    with pytest.raises(FrozenInstanceError):
        cfg.network_enabled = True
    assert cfg.memory_limit == "2g"
    assert cfg.cpu_limit == 2.0
    assert cfg.timeout_sec == 120.0
    assert cfg.network_enabled is False
    assert cfg.writable_subdir is None
    assert cfg.synapse_mode is None


def test_build_docker_command_structure(default_runner, monkeypatch):
    monkeypatch.delenv("SYNAPSE_MODE", raising=False)
    cmd = ["pytest", "tests/"]
    ws = "/tmp/workspace"
    docker_cmd = default_runner.build_docker_command(cmd, ws, container_name="test_cnt")

    assert docker_cmd[0] == "docker"
    assert docker_cmd[1] == "run"
    assert "--rm" in docker_cmd
    assert "--name" in docker_cmd
    assert "test_cnt" in docker_cmd
    assert "-m" in docker_cmd and "2g" in docker_cmd
    assert "--cpus=2.0" in docker_cmd
    assert docker_cmd[docker_cmd.index("--pids-limit") + 1] == "256"
    assert "-w" in docker_cmd and "/workspace" in docker_cmd
    assert "SYNAPSE_MODE=hub" in docker_cmd
    assert default_runner.config.image in docker_cmd
    assert docker_cmd[-2:] == ["pytest", "tests/"]


def test_dynamic_synapse_mode_from_env_and_override(monkeypatch):
    monkeypatch.setenv("SYNAPSE_MODE", "CLIENT")
    runner = DockerSandboxRunner()
    docker_cmd = runner.build_docker_command(["pytest"], "/tmp/ws")
    assert "SYNAPSE_MODE=client" in docker_cmd
    assert "SYNAPSE_MODE=hub" not in docker_cmd

    override_cmd = runner.build_docker_command(["pytest"], "/tmp/ws", mode="hub")
    assert "SYNAPSE_MODE=hub" in override_cmd


def test_invalid_mode_and_empty_workspace_raise(default_runner):
    with pytest.raises(ValueError, match="Invalid SYNAPSE_MODE"):
        default_runner.build_docker_command(["pytest"], "/tmp/ws", mode="staging")

    with pytest.raises(ValueError, match="workspace_dir"):
        default_runner.build_docker_command(["pytest"], "   ")


def test_windows_mount_path_normalization():
    docker_cmd = DockerSandboxRunner().build_docker_command(["pytest"], r"D:\Synapse Hub")
    vol_idx = docker_cmd.index("--mount") + 1
    assert "\\" not in docker_cmd[vol_idx]
    assert docker_cmd[vol_idx].endswith("target=/workspace,bind-recursive=disabled,readonly")

    # Also verifies forward-slash mount path remains intact without trailing slash corruption
    docker_cmd_posix = DockerSandboxRunner().build_docker_command(["pytest"], "/tmp/workspace/")
    vol_idx_posix = docker_cmd_posix.index("--mount") + 1
    assert "\\" not in docker_cmd_posix[vol_idx_posix]
    assert not docker_cmd_posix[vol_idx_posix].startswith("//")
    assert docker_cmd_posix[vol_idx_posix].endswith("target=/workspace,bind-recursive=disabled,readonly")


def test_network_disabled_flag():
    cfg = SandboxConfig(network_enabled=False, synapse_mode="client")
    runner = DockerSandboxRunner(config=cfg)
    docker_cmd = runner.build_docker_command(["python", "main.py"], "/ws")
    assert "--network" in docker_cmd
    assert "none" in docker_cmd
    assert "SYNAPSE_MODE=client" in docker_cmd


def test_error_when_docker_unavailable(default_runner):
    with patch.object(default_runner, "is_docker_available", return_value=False):
        res = default_runner.run_sandboxed(["pytest", "tests/"])
        assert res["status"] == "ERROR"
        assert res["sandboxed"] is False
        assert res["exit_code"] != 0
        assert "Docker" in res["stderr"]


def test_docker_run_success_and_error_handling(default_runner):
    mock_proc = MagicMock()
    mock_proc.returncode = 0
    mock_proc.stdout = "ALL TESTS PASSED"
    mock_proc.stderr = ""

    with patch.object(default_runner, "is_docker_available", return_value=True), \
         patch("subprocess.run", return_value=mock_proc):
        res = default_runner.run_sandboxed(["pytest", "tests/"], mode="client")
        assert res["status"] == "PASSED"
        assert res["exit_code"] == 0
        assert res["sandboxed"] is True
        assert res["stdout"] == "ALL TESTS PASSED"
        assert "SYNAPSE_MODE=client" in res["command"]

    with patch.object(default_runner, "is_docker_available", return_value=True), \
         patch("subprocess.run", side_effect=subprocess.TimeoutExpired(cmd="docker", timeout=1)):
        res_to = default_runner.run_sandboxed(["pytest"])
        assert res_to["status"] == "TIMEOUT"
        assert res_to["exit_code"] == 124


def test_jmeter_distributed_compose_v2_compliant():
    repo_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    compose_path = os.path.join(repo_root, "tools", "templates", "jmeter-distributed", "docker-compose.yml")
    with open(compose_path, "r", encoding="utf-8") as f:
        raw = f.read()

    assert not raw.lstrip().startswith("version:")
    assert "services:" in raw
    assert "jmeter-master:" in raw
    assert "JVM_ARGS=-Xms1g -Xmx2g" in raw

@pytest.mark.parametrize("network", [False, True])
def test_explicit_network_and_writable_mount_are_independent(tmp_path, network):
    workspace = tmp_path / "workspace,with comma"
    output = workspace / "reports"
    output.mkdir(parents=True)
    runner = DockerSandboxRunner(SandboxConfig(network_enabled=network, writable_subdir="reports"))
    argv = runner.build_docker_command(["echo", "ok"], str(workspace))
    assert argv[argv.index("--network") + 1] == ("bridge" if network else "none")
    assert "--read-only" in argv and "--cap-drop=ALL" in argv
    assert "--security-opt=no-new-privileges" in argv
    assert argv[argv.index("--tmpfs") + 1].startswith("/tmp:")
    mounts = [next(csv.reader([argv[i + 1]])) for i, arg in enumerate(argv) if arg == "--mount"]
    assert mounts == [
        ["type=bind", f"source={workspace.resolve().as_posix()}", "target=/workspace", "bind-recursive=disabled", "readonly"],
        ["type=bind", f"source={output.resolve().as_posix()}", "target=/workspace/reports", "bind-recursive=disabled"],
    ]
    default = DockerSandboxRunner().build_docker_command(["echo"], str(workspace))
    assert default.count("--mount") == 1
    assert default[default.index("--network") + 1] == "none"


@pytest.mark.parametrize("grant", ["", ".", "..", "../outside", "/tmp", "missing", "file", "link"])
def test_invalid_writable_subdir_rejected(tmp_path, linked_path, grant):
    ws = tmp_path / "ws"
    ws.mkdir()
    (ws / "file").touch()
    if grant == "link":
        linked_path(tmp_path, ws / "link")
    with pytest.raises(ValueError, match="writable_subdir"):
        DockerSandboxRunner(SandboxConfig(writable_subdir=grant)).build_docker_command(["echo"], str(ws))


def test_absolute_writable_subdir_inside_workspace_is_rejected(tmp_path):
    reports = tmp_path / "reports"
    reports.mkdir()
    runner = DockerSandboxRunner(SandboxConfig(writable_subdir=str(reports)))
    with pytest.raises(ValueError, match="writable_subdir"):
        runner.build_docker_command(["echo"], str(tmp_path))


def test_daemon_availability_requires_successful_info(default_runner):
    with patch("shutil.which", return_value="/bin/docker"), patch("subprocess.run") as run:
        run.return_value.returncode = 0
        run.return_value.stdout = "linux\r\n"
        assert default_runner.is_docker_available()
        assert run.call_args.args[0] == ["docker", "info", "--format", "{{.OSType}}"]
        assert run.call_args.kwargs["stdout"] == subprocess.PIPE
        assert run.call_args.kwargs["text"] is True
        assert run.call_args.kwargs["check"] is False
        assert run.call_args.kwargs["timeout"] == 15.0
        assert default_runner.is_docker_available(timeout=7.5)
        assert run.call_args.kwargs["timeout"] == 7.5
        run.return_value.returncode = 1
        assert not default_runner.is_docker_available()
        run.side_effect = OSError("unavailable")
        assert not default_runner.is_docker_available()


@pytest.mark.parametrize("os_type", ["windows\n", "unknown", "", None])
def test_non_linux_daemon_rejects_sandbox_before_launch(default_runner, os_type):
    with patch("shutil.which", return_value="/bin/docker"), patch("subprocess.run") as run:
        run.return_value = subprocess.CompletedProcess(["docker", "info"], 0, os_type, "")
        result = default_runner.run_sandboxed(["python", "--version"])
        assert result["status"] == "ERROR"
        assert result["sandboxed"] is False
        assert result["exit_code"] == 125
        assert "Linux" in result["stderr"]
        assert run.call_count == 1


def _require_linux_docker(runner):
    available = runner.is_docker_available()
    if os.environ.get("GITHUB_ACTIONS") == "true" and os.environ.get("RUNNER_OS") == "Linux":
        assert available, "Linux CI must run the live Docker sandbox checks"
    elif not available:
        pytest.skip("The sandbox requires a Docker daemon running Linux containers")


def test_live_docker_network_and_filesystem(tmp_path):
    runner = DockerSandboxRunner(SandboxConfig(writable_subdir="reports"))
    _require_linux_docker(runner)
    (tmp_path / "reports").mkdir()
    # Only the designated mount and temporary storage should accept writes.
    script = """
from pathlib import Path
import os
from errno import EACCES, EROFS
assert {p.name for p in Path('/sys/class/net').iterdir()} == {'lo'}
for candidate in ('/workspace/forbidden', '/forbidden'):
    assert os.statvfs(Path(candidate).parent).f_flag & os.ST_RDONLY
    try:
        Path(candidate).touch()
    except OSError as err:
        assert err.errno in (EROFS, EACCES), err
    else:
        raise AssertionError(candidate)
Path('/tmp/probe').touch()
Path('/workspace/reports/probe').write_text('ok')
"""
    result = runner.run_sandboxed(["python", "-c", script], str(tmp_path))
    assert result["exit_code"] == 0, result["stderr"]
    assert (tmp_path / "reports/probe").read_text() == "ok"


def test_timeout_removes_only_the_timed_out_container(default_runner, tmp_path):
    timeout = subprocess.TimeoutExpired("docker run", 1)
    cleanup = subprocess.CompletedProcess(["docker", "rm"], 0, "", "")
    with patch.object(default_runner, "is_docker_available", return_value=True), \
         patch("subprocess.run", side_effect=[timeout, cleanup]) as run:
        result = default_runner.run_sandboxed(["python", "--version"], str(tmp_path))
    assert result["exit_code"] == 124
    launch, removal = run.call_args_list
    argv = launch.args[0]
    assert removal.args[0] == ["docker", "rm", "--force", argv[argv.index("--name") + 1]]
    assert removal.kwargs["timeout"] > 0


@pytest.mark.parametrize("message,reported", [
    ("daemon unavailable", True), ("No such container", False),
])
def test_timeout_reports_failed_cleanup(default_runner, message, reported):
    failure = subprocess.CompletedProcess([], 1, "", message)
    with patch.object(default_runner, "is_docker_available", return_value=True), \
         patch("subprocess.run", side_effect=[subprocess.TimeoutExpired("docker", 1), failure]):
        result = default_runner.run_sandboxed(["python", "--version"])
    assert result["exit_code"] == 124
    assert ("Cleanup failed" in result["stderr"]) == reported


def test_live_timeout_removes_container(tmp_path):
    runner = DockerSandboxRunner(SandboxConfig(timeout_sec=2))
    _require_linux_docker(runner)
    subprocess.run(["docker", "run", "--rm", "--network", "none", runner.config.image, "python", "--version"],
                   check=True, capture_output=True, timeout=120)
    result = runner.run_sandboxed(["python", "-c", "import signal; signal.pause()"], str(tmp_path))
    assert result["exit_code"] == 124, result
    name = result["command"].split("--name ", 1)[1].split(" ", 1)[0]
    containers = subprocess.run(["docker", "ps", "-aq", "--filter", f"name=^{name}$"],
                                capture_output=True, text=True, check=True, timeout=10)
    assert containers.stdout.strip() == ""


@pytest.mark.skipif(os.name != "posix", reason="Uses a POSIX CLI fixture")
def test_timeout_preserves_docker_cleanup_diagnostic(tmp_path, monkeypatch, default_runner):
    docker = tmp_path / "docker"
    docker.write_text('#!/bin/sh\necho "daemon cleanup diagnostic" >&2\nexit 1\n')
    docker.chmod(0o755)
    monkeypatch.setenv("PATH", str(tmp_path) + os.pathsep + os.environ["PATH"])
    real_run = subprocess.run

    def simulate_expired_task(argv, **kwargs):
        if argv[:2] == ["docker", "run"]:
            raise subprocess.TimeoutExpired(argv, 1)
        return real_run(argv, **kwargs)

    with patch.object(default_runner, "is_docker_available", return_value=True), \
         patch("subprocess.run", side_effect=simulate_expired_task):
        result = default_runner.run_sandboxed(["python", "--version"])
    assert result["exit_code"] == 124
    assert result["stderr"].endswith(": daemon cleanup diagnostic")


def test_solo_docker_only_grants_writes_to_prepared_copy(tmp_path):
    from tools.orchestration.sandbox_runner import create_sandbox_backend

    backend = create_sandbox_backend("docker")
    assert backend.image.startswith("python:3.11-slim@sha256:")
    assert len(backend.image.split("sha256:")[1]) == 64
    source = backend.build_docker_command("python --version", str(tmp_path))
    assert source[source.index("--mount") + 1].endswith(",readonly")
    staged = backend.prepare(str(tmp_path), [])
    try:
        cmd = backend.build_docker_command("python --version", staged)
        assert cmd[cmd.index("--network") + 1] == "none"
        assert cmd[cmd.index("--pids-limit") + 1] == "256"
        assert "--read-only" in cmd and "--cap-drop=ALL" in cmd
        assert "--security-opt=no-new-privileges" in cmd
        assert cmd[cmd.index("--mount") + 1].endswith("target=/workspace,bind-recursive=disabled")
        assert cmd[cmd.index("--mount") + 1].startswith(f"type=bind,source={Path(staged).as_posix()},")
        assert cmd[-3:] == [backend.image, "python", "--version"]
    finally:
        backend.cleanup(staged)
    enabled = create_sandbox_backend("docker", network_none=False, image="custom")
    cmd = enabled.build_docker_command("python --version", str(tmp_path))
    assert cmd[cmd.index("--network") + 1] == "bridge"
    assert cmd[-3] == "custom"


def test_solo_docker_timeout_uses_configured_binary(tmp_path):
    from tools.orchestration.sandbox_runner import DockerSandbox

    backend = DockerSandbox(docker_binary="custom-docker")
    failed = subprocess.CompletedProcess([], 1, "", "daemon unavailable")
    with patch("shutil.which", return_value="/bin/custom-docker"), \
         patch("subprocess.run", side_effect=[subprocess.TimeoutExpired("run", 1), failed]) as run:
        code, message = backend.execute("python --version", str(tmp_path), timeout=1)
    assert code == 124 and "daemon unavailable" in message
    launch, cleanup = run.call_args_list
    argv = launch.args[0]
    assert cleanup.args[0] == ["custom-docker", "rm", "--force", argv[argv.index("--name") + 1]]
