# SPDX-FileCopyrightText: © 2026 Thế Vị (@TeeVee98) <https://github.com/TeeVee98/Synapse-Hub>
# SPDX-License-Identifier: MIT

"""Run Playwright against a verified local dev server on macOS or Linux.

The Vite-style dev command must bind the exact host and port, and the app's
/healthz handler must return HTTP 200 with {"token": process.env.SYNAPSE_HEALTH_TOKEN}
once it is ready. Keep that handler confined to the loopback test server.
"""
import argparse
import http.client
import json
import os
import secrets
import signal
import socket
import subprocess
import time
from collections.abc import Iterator, Sequence
from contextlib import contextmanager, suppress
from dataclasses import dataclass, field
from pathlib import Path

HOST = "127.0.0.1"
APP_DIR = Path("apps/web")
START_CMD = ("npm", "run", "dev", "--", "--host", HOST, "--strictPort", "--port", "{port}")
READY_TIMEOUT_S = 30.0


@dataclass(frozen=True)
class ServerLifecycleConfigDTO:
    host: str
    port: int
    health_path: str
    expected_build_token: str = field(repr=False)
    startup_timeout_sec: float


def _select_port(port: int) -> int:
    """Use the OS allocator or reject an occupied explicit port before spawn."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        try:
            probe.bind((HOST, port))
        except OSError as exc:
            raise RuntimeError(f"Cannot use port {port}: busy or unavailable") from exc
        return probe.getsockname()[1]


def _health_matches(config: ServerLifecycleConfigDTO, timeout: float) -> bool:
    # Connect directly, without following redirects or consulting proxy settings.
    connection = http.client.HTTPConnection(config.host, config.port, timeout=timeout)
    try:
        connection.request("GET", config.health_path)
        response = connection.getresponse()
        if response.status != 200:
            return False
        payload = json.loads(response.read(4096))
    except (OSError, http.client.HTTPException, UnicodeError, json.JSONDecodeError):
        return False
    finally:
        connection.close()

    if not isinstance(payload, dict) or payload.get("token") != config.expected_build_token:
        raise RuntimeError(f"Unexpected health token on port {config.port}")
    return True


def _wait_until_ready(
    process: subprocess.Popen, config: ServerLifecycleConfigDTO
) -> None:
    deadline = time.monotonic() + config.startup_timeout_sec
    while (remaining := deadline - time.monotonic()) > 0:
        exit_code = process.poll()
        if exit_code is not None:
            raise RuntimeError(f"Server exited before readiness with status {exit_code}")
        if _health_matches(config, min(0.25, remaining)):
            exit_code = process.poll()
            if exit_code is not None:
                raise RuntimeError(f"Server exited before readiness with status {exit_code}")
            return
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            break
        try:
            exit_code = process.wait(timeout=min(0.1, remaining))
        except subprocess.TimeoutExpired:
            continue
        raise RuntimeError(f"Server exited before readiness with status {exit_code}")
    raise RuntimeError(f"Server on port {config.port} was not ready within {config.startup_timeout_sec:g}s")


def _stop_process_group(process: subprocess.Popen) -> None:
    # start_new_session gives the group the child's PID. Keep using that group
    # even if the leader exits first and leaves descendants behind.
    with suppress(ProcessLookupError):
        os.killpg(process.pid, signal.SIGTERM)
    try:
        with suppress(subprocess.TimeoutExpired):
            process.wait(timeout=2)
    finally:
        with suppress(ProcessLookupError):
            os.killpg(process.pid, signal.SIGKILL)
        process.wait(timeout=2)


@contextmanager
def managed_server(
    start_cmd: Sequence[str],
    port: int = 0,
    *,
    app_dir: Path = APP_DIR,
    timeout: float = READY_TIMEOUT_S,
    health_path: str = "/healthz",
) -> Iterator[str]:
    """Yield the verified run URL and tear down only this run's process group."""
    if os.name != "posix":
        raise RuntimeError("This example requires POSIX process groups")
    config = ServerLifecycleConfigDTO(
        host=HOST,
        port=_select_port(port),
        health_path=health_path,
        expected_build_token=secrets.token_urlsafe(24),
        startup_timeout_sec=timeout,
    )
    env = {**os.environ, "PORT": str(config.port), "SYNAPSE_HEALTH_TOKEN": config.expected_build_token}
    command = [arg.replace("{port}", str(config.port)) for arg in start_cmd]
    process = subprocess.Popen(command, cwd=app_dir, env=env, start_new_session=True)
    try:
        _wait_until_ready(process, config)
        yield f"http://{config.host}:{config.port}"
    finally:
        _stop_process_group(process)


def run_automation(base_url: str) -> None:
    from playwright.sync_api import expect, sync_playwright

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        try:
            page = browser.new_page(viewport={"width": 1920, "height": 1080})
            page.goto(base_url, wait_until="domcontentloaded")
            create_button = page.get_by_role("button", name="Create invoice")
            expect(create_button).to_have_count(1)
            create_button.click()
            dialog = page.get_by_role("dialog")
            expect(dialog).to_be_visible()
            expect(dialog.get_by_role("heading", name="Invoice")).to_be_visible()
        finally:
            browser.close()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--app-dir", type=Path, default=APP_DIR)
    parser.add_argument("--port", type=int, default=0, help="Run port (0 lets the OS select an available port)")
    args = parser.parse_args()
    if not 0 <= args.port <= 65535:
        parser.error("--port must be between 0 and 65535")
    try:
        with managed_server(START_CMD, args.port, app_dir=args.app_dir) as base_url:
            run_automation(base_url)
    except (OSError, RuntimeError) as exc:
        parser.exit(1, f"{exc}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
