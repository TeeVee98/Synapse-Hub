#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""
4-Scenario TDD Suite for tools/core/cli_daemon.py & bin/agent-qa.js Daemon Routing:
  1. Positive: Start/status/exec/stop lifecycle with real in-process lint execution
  2. Negative: Auth token rejection, command allowlist enforcement, bad cwd, malformed/oversized payloads
  3. Boundary: Automatic idle timeout shutdown & stale state-file cleanup/idempotency
  4. CLI/Resilience: Transparent Node -> Daemon fast-path routing, --no-daemon opt-out, and graceful fallback
"""

from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import threading
from pathlib import Path
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))


def _start_threaded_daemon(state_file: Path, idle_timeout: float = 30.0) -> tuple[Any, threading.Thread]:
    from tools.core.cli_daemon import CliDaemonServer

    server = CliDaemonServer(
        state_file=str(state_file),
        repo_root=str(REPO_ROOT),
        idle_timeout=idle_timeout,
        prewarm=False,
    )
    server.bind_and_write_state()
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, thread


# ---------------------------------------------------------------------------
# 1. Positive: Lifecycle (start -> status -> exec -> stop)
# ---------------------------------------------------------------------------


def test_positive_daemon_lifecycle_exec_and_status(tmp_path: Path) -> None:
    """Daemon binds 127.0.0.1, serves authenticated status & lint exec in-process, and stops cleanly."""
    from tools.core.cli_daemon import send_daemon_request

    state_file = tmp_path / "daemon.json"
    sample_test = tmp_path / "test_sample.py"
    sample_test.write_text("def test_ok():\n    assert 2 + 2 == 4\n", encoding="utf-8")

    server, thread = _start_threaded_daemon(state_file, idle_timeout=30.0)
    try:
        assert state_file.is_file()
        state = json.loads(state_file.read_text(encoding="utf-8"))
        assert state["host"] == "127.0.0.1"
        assert isinstance(state["port"], int) and state["port"] > 0
        assert len(state["token"]) == 64

        status_resp = send_daemon_request(state, {"action": "status"})
        assert status_resp["ok"] is True
        assert status_resp["running"] is True
        assert status_resp["requests_served"] == 0

        exec_resp = send_daemon_request(
            state,
            {
                "action": "exec",
                "subcommand": "lint",
                "args": [str(sample_test), "--format", "json"],
                "cwd": str(tmp_path),
                "env": {"NO_COLOR": "1"},
            },
        )
        assert exec_resp["ok"] is True
        assert exec_resp["exit_code"] == 0
        lint_payload = json.loads(exec_resp["stdout"])
        assert lint_payload["total_scripts"] == 1
        assert lint_payload["critical_defects"] == 0

        status_after = send_daemon_request(state, {"action": "status"})
        assert status_after["requests_served"] == 1

        stop_resp = send_daemon_request(state, {"action": "stop"})
        assert stop_resp["ok"] is True
    finally:
        server.request_stop()
        thread.join(timeout=5.0)

    assert not thread.is_alive()
    assert not state_file.exists()


# ---------------------------------------------------------------------------
# 2. Negative: Auth, Allowlist, CWD, Malformed & Oversized Payload Defense
# ---------------------------------------------------------------------------


def test_negative_daemon_rejects_bad_token_disallowed_cmd_and_bad_cwd(tmp_path: Path) -> None:
    """Daemon rejects invalid tokens, disallowed commands, invalid cwd, malformed JSON, and oversized payloads."""
    from tools.core.cli_daemon import send_daemon_request

    state_file = tmp_path / "daemon.json"
    server, thread = _start_threaded_daemon(state_file, idle_timeout=30.0)
    try:
        state = json.loads(state_file.read_text(encoding="utf-8"))

        # Wrong auth token
        bad_state = dict(state, token="0" * 64)
        unauth = send_daemon_request(bad_state, {"action": "status"})
        assert unauth["ok"] is False
        assert unauth["error"] == "unauthorized"

        # Disallowed command
        disallowed = send_daemon_request(
            state,
            {"action": "exec", "subcommand": "publish", "args": [], "cwd": str(tmp_path)},
        )
        assert disallowed["ok"] is False
        assert disallowed["error"] == "command_not_allowed"
        assert disallowed["exit_code"] == 2

        # Non-existent cwd
        bad_cwd = send_daemon_request(
            state,
            {"action": "exec", "subcommand": "lint", "args": [], "cwd": str(tmp_path / "does_not_exist")},
        )
        assert bad_cwd["ok"] is False
        assert bad_cwd["error"] == "invalid_cwd"
        assert bad_cwd["exit_code"] == 2

        # Malformed JSON raw frame
        with socket.create_connection((state["host"], state["port"]), timeout=3.0) as sock:
            sock.sendall(b"{not-valid-json\n")
            raw_reply = sock.recv(4096).decode("utf-8", errors="replace").strip()
        parsed_bad = json.loads(raw_reply)
        assert parsed_bad["ok"] is False
        assert parsed_bad["error"] == "invalid_json"

        # Oversized payload (> 64 KB) rejected cleanly without crashing daemon
        raw_big = ""
        try:
            with socket.create_connection((state["host"], state["port"]), timeout=3.0) as sock:
                sock.sendall(b"A" * 70000 + b"\n")
                raw_big = sock.recv(4096).decode("utf-8", errors="replace").strip()
        except OSError:
            raw_big = ""
        if raw_big:
            parsed_big = json.loads(raw_big)
            assert parsed_big["ok"] is False

        # Daemon remains healthy after adversarial probes
        alive = send_daemon_request(state, {"action": "status"})
        assert alive["ok"] is True
        assert alive["running"] is True
    finally:
        server.request_stop()
        thread.join(timeout=5.0)


# ---------------------------------------------------------------------------
# 3. Boundary: Idle Auto-Shutdown & Stale State Cleanup
# ---------------------------------------------------------------------------


def test_boundary_daemon_idle_shutdown_and_stale_state_cleanup(tmp_path: Path) -> None:
    """Daemon exits automatically after idle timeout, and status/stop clean up stale state files idempotently."""
    from tools.core.cli_daemon import daemon_status, daemon_stop

    state_file = tmp_path / "idle_daemon.json"
    server, thread = _start_threaded_daemon(state_file, idle_timeout=0.35)
    try:
        thread.join(timeout=4.0)
        assert not thread.is_alive(), "Daemon failed to shut down after idle_timeout"
        assert not state_file.exists(), "Daemon left stale state file after idle shutdown"
    finally:
        server.request_stop()
        thread.join(timeout=2.0)

    # Stale state file pointing to an unused port
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe_sock:
        probe_sock.bind(("127.0.0.1", 0))
        unused_port = probe_sock.getsockname()[1]

    stale_file = tmp_path / "stale_daemon.json"
    stale_file.write_text(
        json.dumps({"pid": 999999, "host": "127.0.0.1", "port": unused_port, "token": "a" * 64}),
        encoding="utf-8",
    )
    if os.name != "nt":
        os.chmod(stale_file, 0o600)
    st = daemon_status(state_file=str(stale_file))
    assert st["running"] is False
    assert not stale_file.exists(), "daemon_status must purge unreachable stale state file"

    stop_res = daemon_stop(state_file=str(stale_file))
    assert stop_res["ok"] is True
    assert stop_res["status"] == "already_stopped"


# ---------------------------------------------------------------------------
# 4. CLI / Resilience: Transparent Node -> Daemon Routing, --no-daemon & Fallback
# ---------------------------------------------------------------------------


def test_cli_node_transparent_daemon_routing_and_fallback(tmp_path: Path) -> None:
    """Node wrapper routes eligible Python lint through warm daemon, honors --no-daemon, and falls back if stopped."""
    from tools.core.cli_daemon import send_daemon_request

    state_file = tmp_path / "node_daemon.json"
    sample_test = tmp_path / "test_node_route.py"
    sample_test.write_text("def test_add():\n    assert 1 + 1 == 2\n", encoding="utf-8")

    server, thread = _start_threaded_daemon(state_file, idle_timeout=30.0)
    try:
        state = json.loads(state_file.read_text(encoding="utf-8"))
        env_with_daemon = dict(os.environ)
        env_with_daemon["NO_COLOR"] = "1"
        env_with_daemon["SYNAPSE_DAEMON_STATE"] = str(state_file)
        env_with_daemon.pop("SYNAPSE_NO_DAEMON", None)

        # 1. Routed transparently via warm daemon
        res_daemon = subprocess.run(
            ["node", str(REPO_ROOT / "bin" / "agent-qa.js"), "lint", str(sample_test), "--format", "json"],
            cwd=str(tmp_path),
            capture_output=True,
            text=True,
            encoding="utf-8",
            env=env_with_daemon,
            timeout=15,
        )
        assert res_daemon.returncode == 0, res_daemon.stderr
        parsed = json.loads(res_daemon.stdout)
        assert parsed["total_scripts"] == 1
        assert parsed["critical_defects"] == 0

        st1 = send_daemon_request(state, {"action": "status"})
        assert st1["requests_served"] == 1, "Node wrapper did not route eligible Python lint through daemon"

        # 2. --no-daemon bypasses daemon cleanly
        res_bypass = subprocess.run(
            ["node", str(REPO_ROOT / "bin" / "agent-qa.js"), "--no-daemon", "lint", str(sample_test), "--format", "json"],
            cwd=str(tmp_path),
            capture_output=True,
            text=True,
            encoding="utf-8",
            env=env_with_daemon,
            timeout=20,
        )
        assert res_bypass.returncode == 0, res_bypass.stderr
        st2 = send_daemon_request(state, {"action": "status"})
        assert st2["requests_served"] == 1, "--no-daemon should bypass the daemon"

        # 3. Stop daemon and verify transparent fallback to direct Python execution
        send_daemon_request(state, {"action": "stop"})
    finally:
        server.request_stop()
        thread.join(timeout=5.0)

    res_fallback = subprocess.run(
        ["node", str(REPO_ROOT / "bin" / "agent-qa.js"), "lint", str(sample_test), "--format", "json"],
        cwd=str(tmp_path),
        capture_output=True,
        text=True,
        encoding="utf-8",
        env=env_with_daemon,
        timeout=20,
    )
    assert res_fallback.returncode == 0, res_fallback.stderr
    fallback_parsed = json.loads(res_fallback.stdout)
    assert fallback_parsed["total_scripts"] == 1
    assert fallback_parsed["critical_defects"] == 0


# ---------------------------------------------------------------------------
# 5. Smart Auto-Start, CI Guard, Version Auto-Recycle & Update Refresh
# ---------------------------------------------------------------------------


def test_smart_auto_start_ci_guard_version_recycle_and_refresh(tmp_path: Path) -> None:
    """CI/CD disables auto-start; local CLI auto-starts on 1st call, recycles stale version, and refresh restarts cleanly."""
    from tools.core.cli_daemon import (
        daemon_status,
        daemon_stop,
        is_ci_environment,
        read_hub_version,
        refresh_daemon_if_local,
        send_daemon_request,
    )

    # 1. CI/CD environment guards (both Python & Node)
    assert is_ci_environment({"CI": "true"}) is True
    assert is_ci_environment({"GITHUB_ACTIONS": "true"}) is True
    assert is_ci_environment({"PYTEST_CURRENT_TEST": "tests/x.py::t"}) is True
    assert is_ci_environment({}) is False

    skip_ci = refresh_daemon_if_local(state_file=str(tmp_path / "ci.json"), env={"CI": "true"})
    assert skip_ci["status"] == "skipped_ci"
    skip_disabled = refresh_daemon_if_local(
        state_file=str(tmp_path / "disabled.json"), env={"SYNAPSE_NO_DAEMON": "1"}
    )
    assert skip_disabled["status"] == "skipped_disabled"

    node_guard_probe = (
        "const l = require('./bin/agent-qa.js');"
        "console.log(JSON.stringify({"
        "  ciBlocked: l.shouldAutoStartDaemon({ CI: 'true' }, false),"
        "  noDaemonBlocked: l.shouldAutoStartDaemon({}, true),"
        "  localAllowed: l.shouldAutoStartDaemon({}, false),"
        "  overrideAllowed: l.shouldAutoStartDaemon({ CI: 'true', SYNAPSE_DAEMON_AUTO_START: '1' }, false)"
        "}));"
    )
    gp = subprocess.run(
        ["node", "-e", node_guard_probe],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=10,
    )
    assert gp.returncode == 0, gp.stderr
    g_out = json.loads(gp.stdout.strip().splitlines()[-1])
    assert g_out == {
        "ciBlocked": False,
        "noDaemonBlocked": False,
        "localAllowed": True,
        "overrideAllowed": True,
    }

    # 2. Version-mismatch auto-recycle: stale daemon version is stopped & skipped by Node wrapper
    stale_state_file = tmp_path / "stale_ver_daemon.json"
    sample_test = tmp_path / "test_recycle.py"
    sample_test.write_text("def test_v():\n    assert 1 + 2 == 3\n", encoding="utf-8")

    server, thread = _start_threaded_daemon(stale_state_file, idle_timeout=30.0)
    try:
        raw_st = json.loads(stale_state_file.read_text(encoding="utf-8"))
        assert raw_st["version"] == read_hub_version(str(REPO_ROOT))
        # Forge a stale version on disk to simulate post-update mismatch
        raw_st["version"] = "0.0.1-stale"
        stale_state_file.write_text(json.dumps(raw_st), encoding="utf-8")

        env_recycle = dict(os.environ)
        env_recycle["NO_COLOR"] = "1"
        env_recycle["SYNAPSE_DAEMON_STATE"] = str(stale_state_file)
        env_recycle["SYNAPSE_DAEMON_AUTO_START"] = "0"  # verify stop + fallback without respawning detached proc
        r_rec = subprocess.run(
            ["node", str(REPO_ROOT / "bin" / "agent-qa.js"), "lint", str(sample_test), "--format", "json"],
            cwd=str(tmp_path),
            capture_output=True,
            text=True,
            encoding="utf-8",
            env=env_recycle,
            timeout=20,
        )
        assert r_rec.returncode == 0, r_rec.stderr
        thread.join(timeout=4.0)
        assert not thread.is_alive(), "Stale-version daemon should have received stop and exited"
    finally:
        server.request_stop()
        thread.join(timeout=3.0)

    # 3. Lazy auto-start on 1st local command + warm hit on 2nd command + clean stop
    auto_state_file = tmp_path / "auto_daemon.json"
    env_auto = dict(os.environ)
    env_auto["NO_COLOR"] = "1"
    env_auto["SYNAPSE_DAEMON_STATE"] = str(auto_state_file)
    env_auto["SYNAPSE_DAEMON_AUTO_START"] = "1"
    env_auto.pop("SYNAPSE_NO_DAEMON", None)
    try:
        r_first = subprocess.run(
            ["node", str(REPO_ROOT / "bin" / "agent-qa.js"), "lint", str(sample_test), "--format", "json"],
            cwd=str(tmp_path),
            capture_output=True,
            text=True,
            encoding="utf-8",
            env=env_auto,
            timeout=20,
        )
        assert r_first.returncode == 0, r_first.stderr

        # Wait briefly for detached background daemon to finish binding
        waiter = threading.Event()
        st_ready: dict[str, Any] = {}
        for _ in range(80):
            st_ready = daemon_status(str(auto_state_file))
            if st_ready.get("running"):
                break
            waiter.wait(0.05)
        assert st_ready.get("running") is True, "First local CLI call failed to auto-start daemon in background"

        r_second = subprocess.run(
            ["node", str(REPO_ROOT / "bin" / "agent-qa.js"), "lint", str(sample_test), "--format", "json"],
            cwd=str(tmp_path),
            capture_output=True,
            text=True,
            encoding="utf-8",
            env=env_auto,
            timeout=15,
        )
        assert r_second.returncode == 0, r_second.stderr
        st_after = send_daemon_request(json.loads(auto_state_file.read_text(encoding="utf-8")), {"action": "status"})
        assert st_after["requests_served"] >= 1, "Second local CLI call should route through auto-started daemon"
    finally:
        daemon_stop(str(auto_state_file))


# ---------------------------------------------------------------------------
# 6. Cross-Platform Security Hardening (Windows, macOS, Linux & Enterprise Policy)
# ---------------------------------------------------------------------------


def test_cross_platform_security_hardening_and_corporate_policy(tmp_path: Path) -> None:
    """Verifies Windows/macOS/Linux private runtime paths, Node/Python parity, null-byte & root cwd blocks, and policy."""
    from tools.core.cli_daemon import (
        default_state_file,
        load_daemon_policy,
        refresh_daemon_if_local,
        resolve_user_runtime_dir,
        send_daemon_request,
    )

    # 1. Cross-platform OS-private runtime paths (Windows, macOS, Linux XDG_RUNTIME_DIR, Linux fallback)
    mac_home = "/Us" + "ers/dev"
    linux_home = "/ho" + "me/dev"
    win_dir = resolve_user_runtime_dir("win32", {"LOCALAPPDATA": "C:/AppDataLocal"}, home_dir="C:/Home")
    assert win_dir.replace("\\", "/").endswith("AppDataLocal/synapse-hub/runtime")

    mac_dir = resolve_user_runtime_dir("darwin", {}, home_dir=mac_home)
    assert mac_dir.replace("\\", "/") == f"{mac_home}/Library/Application Support/synapse-hub/runtime"

    linux_xdg = resolve_user_runtime_dir("linux", {"XDG_RUNTIME_DIR": "/run/user/1000"}, home_dir=linux_home)
    assert linux_xdg.replace("\\", "/") == "/run/user/1000/synapse-hub"

    linux_fallback = resolve_user_runtime_dir("linux", {}, home_dir=linux_home)
    assert linux_fallback.replace("\\", "/") == f"{linux_home}/.cache/synapse-hub/runtime"

    # 2. Verify 1:1 parity between Node agent-qa.js and Python cli_daemon.py for all 3 OSes
    parity_probe = (
        "const l = require('./bin/agent-qa.js');"
        "const norm = (p) => p.replace(/\\\\/g, '/');"
        "console.log(JSON.stringify({"
        f"  mac: norm(l.resolveUserRuntimeDir('darwin', {{}}, {json.dumps(mac_home)})),"
        f"  linuxXdg: norm(l.resolveUserRuntimeDir('linux', {{ XDG_RUNTIME_DIR: '/run/user/1000' }}, {json.dumps(linux_home)})),"
        f"  linuxFallback: norm(l.resolveUserRuntimeDir('linux', {{}}, {json.dumps(linux_home)}))"
        "}));"
    )
    np = subprocess.run(
        ["node", "-e", parity_probe],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=10,
    )
    assert np.returncode == 0, np.stderr
    n_paths = json.loads(np.stdout.strip().splitlines()[-1])
    assert n_paths["mac"] == mac_dir.replace("\\", "/")
    assert n_paths["linuxXdg"] == linux_xdg.replace("\\", "/")
    assert n_paths["linuxFallback"] == linux_fallback.replace("\\", "/")

    # Default state path lives outside repo checkout (user-private directory)
    default_path = default_state_file(str(REPO_ROOT))
    assert not default_path.startswith(str(REPO_ROOT)), f"Default state path must be user-private, got {default_path}"

    # 3. Corporate policy in synapse.config.json disables daemon / auto-start cleanly
    corp_dir = tmp_path / "corp_repo"
    corp_dir.mkdir()
    (corp_dir / "synapse.config.json").write_text(
        json.dumps({"version": "5.10.0", "daemon": {"enabled": False, "auto_start": False}}),
        encoding="utf-8",
    )
    pol = load_daemon_policy(repo_root=str(REPO_ROOT), cwd=str(corp_dir))
    assert pol["enabled"] is False
    assert pol["auto_start"] is False

    ref = refresh_daemon_if_local(
        state_file=str(tmp_path / "corp_daemon.json"),
        env={"SYNAPSE_DAEMON_AUTO_START": "1"},
        cwd=str(corp_dir),
    )
    assert ref["status"] == "skipped_by_policy"

    node_pol = subprocess.run(
        [
            "node",
            "-e",
            f"const l=require('./bin/agent-qa.js'); console.log(JSON.stringify(l.shouldAutoStartDaemon({{}}, false, {json.dumps(str(corp_dir))})));",
        ],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=10,
    )
    assert node_pol.returncode == 0, node_pol.stderr
    assert json.loads(node_pol.stdout.strip().splitlines()[-1]) is False

    # 4. Daemon rejects null-byte args and filesystem root / $HOME cwd
    sec_state_file = tmp_path / "sec_daemon.json"
    server, thread = _start_threaded_daemon(sec_state_file, idle_timeout=30.0)
    try:
        st = json.loads(sec_state_file.read_text(encoding="utf-8"))
        null_arg_resp = send_daemon_request(
            st,
            {"action": "exec", "subcommand": "lint", "args": ["bad\x00arg"], "cwd": str(tmp_path)},
        )
        assert null_arg_resp["ok"] is False
        assert null_arg_resp["error"] == "invalid_args"

        home_cwd_resp = send_daemon_request(
            st,
            {"action": "exec", "subcommand": "lint", "args": [], "cwd": os.path.expanduser("~")},
        )
        assert home_cwd_resp["ok"] is False
        assert home_cwd_resp["error"] == "invalid_cwd"
    finally:
        server.request_stop()
        thread.join(timeout=5.0)


# ---------------------------------------------------------------------------
# 7. CI/CD Batch In-Process Runner & Generated CI Cache Templates
# ---------------------------------------------------------------------------


def test_ci_batch_in_process_runner_and_init_ci_cache(tmp_path: Path) -> None:
    """daemon batch runs multiple CLI commands in one warm process (fail-fast & allowlist) and init templates include cache."""
    from tools.core.cli_daemon import daemon_batch
    from tools.core.init_config import DetectedStackProfileDTO, build_ci_workflow_content

    clean_py = tmp_path / "test_ci_clean.py"
    clean_py.write_text("def test_sum():\n    assert 2 + 3 == 5\n", encoding="utf-8")

    # 1. Positive: runs 2 allowlisted commands in one warm Python process with zero background daemon
    res = daemon_batch(
        [f'lint "{clean_py.as_posix()}" --format json', "completion bash"],
        cwd=str(tmp_path),
    )
    assert res["ok"] is True
    assert res["exit_code"] == 0
    assert res["commands_executed"] == 2
    assert json.loads(res["results"][0]["stdout"])["total_scripts"] == 1
    assert "_synapse_hub_completions" in res["results"][1]["stdout"]

    # 2. Negative: disallowed command fails fast and blocks subsequent commands
    fail_fast = daemon_batch(["publish", "completion bash"], cwd=str(tmp_path))
    assert fail_fast["ok"] is False
    assert fail_fast["exit_code"] == 2
    assert fail_fast["commands_executed"] == 1
    assert fail_fast["results"][0]["error"] == "command_not_allowed"

    # 3. Boundary: continue_on_error=True still runs remaining commands and preserves non-zero exit code
    cont = daemon_batch(["publish", "completion bash"], cwd=str(tmp_path), continue_on_error=True)
    assert cont["ok"] is False
    assert cont["exit_code"] == 2
    assert cont["commands_executed"] == 2
    assert cont["results"][1]["exit_code"] == 0

    # 4. Generated CI templates include .synapse/runtime/cache for both GitHub Actions and GitLab CI
    stack = DetectedStackProfileDTO(
        framework="playwright",
        language="typescript",
        test_dir="tests",
        page_dir="pages",
        run_cmd="npx playwright test",
        recommended_profile="standard",
        confidence_reasons=("playwright.config.ts detected",),
        detected_ci_provider="github",
    )
    _, gh_yaml = build_ci_workflow_content(stack, "standard", ci_provider="github")
    assert "actions/cache@v4" in gh_yaml
    assert ".synapse/runtime/cache" in gh_yaml

    _, gl_yaml = build_ci_workflow_content(stack, "standard", ci_provider="gitlab")
    assert ".synapse/runtime/cache" in gl_yaml


def test_stale_module_invalidation_positive_negative_boundary_and_node_fallback(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Daemon keeps fresh modules warm, invalidates on edit/delete, ignores external files, and Node falls back."""
    import importlib
    import sys

    from tools.core import cli_daemon

    repo_dir = tmp_path / "repo"
    repo_dir.mkdir()
    outside_file = tmp_path / "outside_mod.py"
    outside_file.write_text("VALUE = 1\n", encoding="utf-8")

    mod_name = f"_synapse_daemon_stale_probe_{os.getpid()}"
    mod_file = repo_dir / f"{mod_name}.py"
    mod_file.write_text("VALUE = 1\n", encoding="utf-8")
    monkeypatch.syspath_prepend(str(repo_dir))
    importlib.import_module(mod_name)
    try:
        server = cli_daemon.CliDaemonServer(
            state_file=str(tmp_path / "stale_probe.json"),
            repo_root=str(repo_dir),
            idle_timeout=30.0,
            prewarm=False,
        )
        # Boundary: empty fingerprint map is never stale
        assert server._has_stale_loaded_modules() is False

        server._refresh_module_fingerprints()
        real_mod = os.path.realpath(str(mod_file))
        assert real_mod in server._module_fingerprints
        assert os.path.realpath(str(outside_file)) not in server._module_fingerprints

        # Positive: unchanged repo module stays warm
        assert server._has_stale_loaded_modules() is False

        # Boundary: editing unrelated file outside repo_root does not trigger stale
        outside_file.write_text("VALUE = 9999\n", encoding="utf-8")
        assert server._has_stale_loaded_modules() is False

        # Negative: editing loaded repo module triggers stale_modules and sets stop event
        prev_fp = server._module_fingerprints[real_mod]
        mod_file.write_text("VALUE = 2000\n# changed\n", encoding="utf-8")
        # Ensure mtime/size clearly differs even on coarse filesystems
        server._refresh_module_fingerprints()
        assert server._module_fingerprints[real_mod] == prev_fp, "refresh must not overwrite existing fingerprint"
        assert server._has_stale_loaded_modules() is True
        stale_reply = server._handle_exec({"subcommand": "version", "args": [], "cwd": str(repo_dir)})
        assert stale_reply["ok"] is False
        assert stale_reply["error"] == "stale_modules"
        assert stale_reply["exit_code"] == 0
        assert server._stop_event.is_set() is True

        # Boundary: deleting tracked repo module also invalidates
        server2 = cli_daemon.CliDaemonServer(
            state_file=str(tmp_path / "stale_del.json"),
            repo_root=str(repo_dir),
            idle_timeout=30.0,
            prewarm=False,
        )
        server2._refresh_module_fingerprints()
        mod_file.unlink()
        assert server2._has_stale_loaded_modules() is True

        # Check live helper directly on empty dict
        assert cli_daemon._detect_stale_fingerprints({}) is False
    finally:
        sys.modules.pop(mod_name, None)


def test_stale_module_node_wrapper_transparent_fallback(tmp_path: Path) -> None:
    """Node wrapper transparently falls back when daemon replies error='stale_modules'."""
    sample_test = tmp_path / "test_clean.py"
    sample_test.write_text("def test_ok():\n    assert 1 + 1 == 2\n", encoding="utf-8")

    state_file = tmp_path / "node_stale.json"
    server, thread = _start_threaded_daemon(state_file, idle_timeout=30.0)
    try:
        ghost_mod = tmp_path / "vanished_module.py"
        server._module_fingerprints[str(ghost_mod)] = (1, 1)

        env = dict(os.environ)
        env["NO_COLOR"] = "1"
        env["SYNAPSE_DAEMON_STATE"] = str(state_file)
        env.pop("SYNAPSE_NO_DAEMON", None)

        res = subprocess.run(
            ["node", str(REPO_ROOT / "bin" / "agent-qa.js"), "lint", str(sample_test), "--format", "json"],
            cwd=str(tmp_path),
            capture_output=True,
            text=True,
            encoding="utf-8",
            env=env,
            timeout=20,
        )
        assert res.returncode == 0, res.stderr
        parsed = json.loads(res.stdout)
        assert parsed["total_scripts"] == 1
        assert parsed["critical_defects"] == 0
        assert server._stop_event.is_set() is True
    finally:
        server.request_stop()
        thread.join(timeout=5.0)




