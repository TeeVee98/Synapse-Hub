#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Measure fresh CLI and stdio MCP processes from one or more trusted Hub roots."""
from __future__ import annotations

import argparse
import json
import os
import platform
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from typing import IO, Any

if __package__:
    from .benchmark_npx_latency import compute_percentile
else:
    from benchmark_npx_latency import compute_percentile

TIMEOUT = 30
PROTOCOL = "2025-06-18"


def handshake(writer: IO[str], reader: IO[str], version: str) -> None:
    def send(method: str, **fields: Any) -> None:
        writer.write(json.dumps({"jsonrpc": "2.0", "method": method, **fields}) + "\n")
        writer.flush()

    def receive(request_id: int) -> dict[str, Any]:
        reply = json.loads(reader.readline())
        if (not isinstance(reply, dict) or reply.get("jsonrpc") != "2.0"
                or reply.get("id") != request_id or "error" in reply
                or not isinstance(reply.get("result"), dict)):
            raise ValueError(f"Invalid response to MCP request {request_id}")
        return reply["result"]

    send("initialize", id=1, params={
        "protocolVersion": PROTOCOL, "capabilities": {},
        "clientInfo": {"name": "startup-benchmark", "version": "1"},
    })
    result = receive(1)
    info = result.get("serverInfo")
    if (result.get("protocolVersion") != PROTOCOL or not isinstance(info, dict)
            or info.get("version") != version):
        raise ValueError(f"MCP did not initialize with {PROTOCOL} and Hub {version}")
    send("notifications/initialized")
    send("tools/list", id=2, params={})
    tools = receive(2).get("tools")
    if not isinstance(tools, list) or not tools or not all(
        isinstance(t, dict) and isinstance(t.get("name"), str) and t["name"].strip() for t in tools
    ):
        raise ValueError("Invalid or empty MCP tools/list response")


def node_version() -> str:
    return subprocess.check_output(["node", "--version"], text=True, timeout=TIMEOUT).strip()


def _probe_mcp(root: Path, version: str, home: str, env: dict[str, str]) -> float:
    command = [sys.executable, str(root / "tools/mcp/mcp_server.py")]
    start = time.perf_counter()
    with subprocess.Popen(command, cwd=home, env=env, encoding="utf-8",
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE) as proc:
        timer = threading.Timer(TIMEOUT, proc.kill)
        timer.start()
        try:
            if proc.stdin is None or proc.stdout is None:
                raise RuntimeError("Missing MCP stdio pipes")
            handshake(proc.stdin, proc.stdout, version)
            return time.perf_counter() - start
        finally:
            # EOF lets the supervisor reap its worker before Windows removes the temporary home.
            try:
                if proc.stdin is not None:
                    proc.stdin.close()
                proc.wait(timeout=5)
            except (BrokenPipeError, subprocess.TimeoutExpired):
                proc.kill()
                proc.wait()
            finally:
                timer.cancel()
                timer.join()


def probe(root: Path, version: str, target: str) -> float:
    with tempfile.TemporaryDirectory(prefix="hub-startup-") as home:
        env = {
            **os.environ, "HOME": home, "USERPROFILE": home, "SYNAPSE_API_OFFLINE": "1",
            "SYNAPSE_AUTO_SYNC_HOSTS": "0", "SYNAPSE_AUTO_SYNC_SKILLS": "0",
            "PYTHONIOENCODING": "utf-8", "SYNAPSE_MODE": "client",
        }
        if target == "cli":
            command = ["node", str(root / "bin/agent-qa.js"), "--version"]
            start = time.perf_counter()
            output = subprocess.check_output(command, cwd=home, env=env, text=True, timeout=TIMEOUT)
            elapsed = time.perf_counter() - start
            if output.strip() != f"Synapse Hub CLI v{version}":
                raise ValueError(f"Unexpected CLI version from {root}")
        else:
            elapsed = _probe_mcp(root, version, home, env)
        return round(elapsed * 1000, 4)


def benchmark(root: Path, runs: int) -> dict[str, Any]:
    package = json.loads((root / "package.json").read_text(encoding="utf-8"))
    version = package.get("version") if isinstance(package, dict) else None
    if not isinstance(version, str) or not version.strip():
        raise ValueError(f"Missing package version in {root}")
    report: dict[str, Any] = {"root": str(root), "version": version}
    samples: dict[str, list[float]] = {"cli": [], "mcp": []}
    for _ in range(runs):
        for target, values in samples.items():
            values.append(probe(root, version, target))
    for target, values in samples.items():
        report[target] = {
            "samples_ms": values, "p50_ms": compute_percentile(values, 50),
            "p90_ms": compute_percentile(values, 90),
        }
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("roots", nargs="*", type=Path, default=[Path(__file__).resolve().parents[1]])
    parser.add_argument("--runs", type=int, default=5, help="Fresh processes per target and version")
    parser.add_argument("--output", type=Path, help="Optional JSON receipt path")
    args = parser.parse_args()
    if args.runs < 1:
        parser.error("--runs must be positive")
    try:
        result = {
            "node": node_version(), "python": platform.python_version(), "platform": platform.platform(),
            "runs": args.runs, "packages": [benchmark(root.resolve(), args.runs) for root in args.roots],
        }
        data = json.dumps(result, indent=2)
        if args.output:
            args.output.write_text(data + "\n", encoding="utf-8")
        print(data)
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
