# SPDX-FileCopyrightText: © 2026 Thế Vị (@TeeVee98) <https://github.com/TeeVee98/Synapse-Hub>
# SPDX-License-Identifier: MIT
# -*- coding: utf-8 -*-
"""Docker Sandbox Runner (tools/runtime/docker_sandbox_runner.py).

Inspired by AgentScope 2.0 workspace container backends:
Provides sandboxed execution inside Docker containers with strict resource
limits, isolated networking and read-only filesystems by default.

Author: Thế Vị (@TeeVee98) <https://github.com/TeeVee98/Synapse-Hub>
License: MIT
"""

from __future__ import annotations

import csv
import os
from pathlib import Path
import shutil
import subprocess
import io
import sys
import uuid
from dataclasses import dataclass
from typing import Any, Dict, List, Optional

# Enforce UTF-8 stdout/stderr encoding
if isinstance(sys.stdout, io.TextIOWrapper):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
if isinstance(sys.stderr, io.TextIOWrapper):
    try:
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass


VALID_SYNAPSE_MODES = ("hub", "client")


def normalize_docker_mount_path(workspace_dir: str) -> str:
    """Normalizes a host workspace directory to forward-slash mount format."""
    if not isinstance(workspace_dir, str) or not workspace_dir.strip():
        raise ValueError("workspace_dir must be a non-empty path")
    return os.path.abspath(workspace_dir.strip()).replace("\\", "/")


def _bind_mount(source: str, target: str, *, readonly: bool) -> str:
    """Encode a Docker --mount value, including paths containing commas or quotes."""
    fields = ["type=bind", f"source={source}", f"target={target}", "bind-recursive=disabled"]
    if readonly:
        fields.append("readonly")
    output = io.StringIO()
    csv.writer(output).writerow(fields)
    return output.getvalue().removesuffix("\r\n")


@dataclass(frozen=True)
class SandboxConfig:
    """Configuration constraints for Docker container sandbox."""

    image: str = "python:3.12-slim-bookworm@sha256:935c3c5b12357a7e10caa9c1e6ca5692344d97cf229832ef584be2cec9fc03df"
    memory_limit: str = "2g"
    cpu_limit: float = 2.0
    timeout_sec: float = 120.0
    network_enabled: bool = False
    synapse_mode: Optional[str] = None
    writable_subdir: Optional[str] = None


def docker_run_prefix(
    config: SandboxConfig, workspace_dir: str, container_name: str,
    *, binary: str = "docker", readonly: bool = True,
) -> List[str]:
    """Share resource and privilege limits across both Docker entry points."""
    getuid = getattr(os, "getuid", None)
    getgid = getattr(os, "getgid", None)
    user_spec = f"{getuid()}:{getgid()}" if getuid is not None and getgid is not None else "65534:65534"
    return [
        binary,
        "run",
        "--rm",
        "--name",
        container_name,
        "-m",
        config.memory_limit,
        f"--cpus={config.cpu_limit}",
        "--network", "bridge" if config.network_enabled else "none",
        "--read-only",
        "--pids-limit", "256",
        "--cap-drop=ALL",
        "--security-opt=no-new-privileges",
        "--tmpfs", "/tmp:rw,nosuid,nodev,size=64m,mode=1777",  # nosec B108 - ephemeral container tmpfs mount spec, not host /tmp
        "--user", user_spec,
        "--mount", _bind_mount(normalize_docker_mount_path(workspace_dir), "/workspace", readonly=readonly),
        "-w",
        "/workspace",
    ]


def remove_timed_out_container(binary: str, container_name: str) -> str:
    """Stop the daemon-side task after the client times out and report cleanup errors."""
    try:
        cleanup = subprocess.run(
            [binary, "rm", "--force", container_name],
            capture_output=True, text=True, timeout=10, check=False,
        )
    except (OSError, subprocess.SubprocessError) as err:
        return f" Cleanup failed for {container_name}: {err}"
    if cleanup.returncode and "No such container" not in cleanup.stderr:
        return f" Cleanup failed for {container_name}: {cleanup.stderr.strip()}"
    return ""


class DockerSandboxRunner:
    """Manages container lifecycle, volume mounting, and isolated execution."""

    def __init__(self, config: Optional[SandboxConfig] = None) -> None:
        self.config = config or SandboxConfig()

    def _resolve_synapse_mode(self, mode: Optional[str] = None) -> str:
        """Resolves and validates SYNAPSE_MODE from explicit override, config, or env."""
        raw = mode if mode is not None else (
            self.config.synapse_mode if self.config.synapse_mode is not None else os.environ.get("SYNAPSE_MODE", "hub")
        )
        normalized = str(raw).strip().lower()
        if normalized not in VALID_SYNAPSE_MODES:
            raise ValueError(f"Invalid SYNAPSE_MODE '{raw}': expected 'hub' or 'client'.")
        return normalized

    def is_docker_available(self, timeout: float = 15.0) -> bool:
        """Require a Linux daemon for the sandbox image, mounts and kernel limits."""
        docker_bin = shutil.which("docker")
        if not docker_bin:
            return False
        try:
            res = subprocess.run(
                ["docker", "info", "--format", "{{.OSType}}"],
                stdout=subprocess.PIPE,
                text=True,
                stderr=subprocess.DEVNULL,
                timeout=timeout,
                check=False,
            )
            return res.returncode == 0 and (res.stdout or "").strip() == "linux"
        except (subprocess.SubprocessError, OSError) as err:
            sys.stderr.write(f"[WARN] Docker availability check failed: {err}\n")
            return False

    def build_docker_command(
        self,
        command_args: List[str],
        workspace_dir: str,
        container_name: Optional[str] = None,
        mode: Optional[str] = None,
    ) -> List[str]:
        """Constructs an isolated 'docker run' CLI command string list."""
        c_name = container_name or f"synapse_sandbox_{uuid.uuid4().hex}"
        effective_mode = self._resolve_synapse_mode(mode)

        docker_cmd = docker_run_prefix(self.config, workspace_dir, c_name)
        docker_cmd.extend([
            "-e",
            f"SYNAPSE_MODE={effective_mode}",
            "-e",
            "CI=true",
            "-e",
            "PYTHONUNBUFFERED=1",
        ])

        if self.config.writable_subdir is not None:
            grant = Path(self.config.writable_subdir)
            workspace = Path(normalize_docker_mount_path(workspace_dir)).resolve()
            output = (workspace / grant).resolve()
            if (grant.is_absolute() or ".." in grant.parts or output == workspace
                    or not output.is_relative_to(workspace) or not output.is_dir()):
                raise ValueError("writable_subdir must be an existing directory strictly inside the workspace")
            target = "/workspace/" + output.relative_to(workspace).as_posix()
            docker_cmd.extend(["--mount", _bind_mount(output.as_posix(), target, readonly=False)])

        docker_cmd.append(self.config.image)
        docker_cmd.extend(command_args)
        return docker_cmd

    def run_sandboxed(
        self,
        command: List[str],
        workspace_dir: Optional[str] = None,
        mode: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Execute in Docker, reporting an error when isolation is unavailable."""
        ws_dir = workspace_dir or os.getcwd()
        if not self.is_docker_available():
            return {
                "status": "ERROR",
                "stderr": "Docker CLI or Linux container daemon unavailable.",
                "command": command,
                "exit_code": 125,
                "sandboxed": False,
            }

        container_name = f"synapse_sandbox_{uuid.uuid4().hex}"
        docker_cmd = self.build_docker_command(command, ws_dir, container_name=container_name, mode=mode)
        try:
            proc = subprocess.run(
                docker_cmd,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=self.config.timeout_sec,
                check=False,
            )
            return {
                "status": "PASSED" if proc.returncode == 0 else "FAILED",
                "command": " ".join(docker_cmd),
                "exit_code": proc.returncode,
                "stdout": proc.stdout,
                "stderr": proc.stderr,
                "sandboxed": True,
            }
        except subprocess.TimeoutExpired:
            message = f"Docker container timed out after {self.config.timeout_sec}s."
            message += remove_timed_out_container("docker", container_name)
            return {
                "status": "TIMEOUT",
                "command": " ".join(docker_cmd),
                "exit_code": 124,
                "stdout": "",
                "stderr": message,
                "sandboxed": True,
            }
        except OSError as os_err:
            return {
                "status": "ERROR",
                "command": " ".join(docker_cmd),
                "exit_code": 1,
                "stdout": "",
                "stderr": str(os_err),
                "sandboxed": True,
            }
