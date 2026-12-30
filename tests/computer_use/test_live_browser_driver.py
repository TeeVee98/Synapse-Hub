# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
"""Unit tests for M13 visible live Playwright driver and Node.js stdio JSON-RPC bridge."""

from __future__ import annotations

import asyncio
import importlib
from pathlib import Path
from types import ModuleType

REPO_ROOT = Path(__file__).resolve().parents[2]
DRIVER_PATH = REPO_ROOT / "tools" / "computer_use" / "drivers" / "live_browser_driver.py"
BRIDGE_PATH = REPO_ROOT / "tools" / "computer_use" / "drivers" / "playwright_bridge.mjs"


def _load_driver() -> ModuleType:
    assert DRIVER_PATH.is_file(), f"Missing module: {DRIVER_PATH}"
    return importlib.import_module("tools.computer_use.drivers.live_browser_driver")


def test_live_browser_positive_visible_launch_observe_and_errors(tmp_path: Path) -> None:
    """Positive: headless=False persistent profile, helper injection, console/network errors."""
    mod = _load_driver()
    seen: list[dict[str, object]] = []

    def fake_rpc(method: str, params: dict[str, object]) -> dict[str, object]:
        seen.append({"method": method, "params": params})
        if method == "launch":
            return {"ok": True, "headless": False, "helpers_injected": True}
        if method == "observe":
            return {
                "ok": True,
                "url": "http://localhost:3000/dashboard",
                "title": "Dashboard",
                "aom_nodes": [{"role": "button", "name": "Submit"}],
                "console_errors": ["TypeError: undefined is not a function"],
                "network_errors": [{"status": 500, "url": "http://localhost:3000/api/items"}],
                "challenge_detected": None,
            }
        if method == "act":
            return {"ok": True, "screenshot_path": str(tmp_path / "shot.png")}
        return {"ok": True}

    driver = mod.VisiblePlaywrightDriver(
        profile_dir=tmp_path / "chrome_profile",
        headless=False,
        rpc_fn=fake_rpc,
    )
    launch_res = asyncio.run(driver.launch())
    assert launch_res["ok"] is True
    assert launch_res["headless"] is False
    assert seen[0]["params"]["headless"] is False
    assert seen[0]["params"]["profile_dir"] == str(tmp_path / "chrome_profile")
    assert "browser_helpers.js" in str(seen[0]["params"]["helpers_path"])

    obs = asyncio.run(driver.observe_masked("Google Chrome", max_nodes=200))
    assert obs["ok"] is True
    assert len(obs["console_errors"]) == 1
    assert len(obs["network_errors"]) == 1

    receipt = asyncio.run(driver.dispatch("click", "button#save", mode="drive"))
    assert receipt.ok is True
    assert receipt.surface == "playwright"


def test_live_browser_negative_pauses_on_login_2fa_captcha_without_bypass() -> None:
    """Negative: detects login/2FA/CAPTCHA and returns needs_human cleanly."""
    mod = _load_driver()

    assert mod.detect_human_gate({"url": "https://example.com/login", "text": "Sign in"}) == "login"
    assert mod.detect_human_gate({"url": "https://example.com/app", "text": "Enter your 2FA OTP code"}) == "2fa"
    assert mod.detect_human_gate({"url": "https://example.com/verify", "text": "Verify you are human reCAPTCHA"}) == "captcha"
    assert mod.detect_human_gate({"url": "https://example.com/home", "text": "Welcome back"}) is None

    def captcha_rpc(method: str, _params: dict[str, object]) -> dict[str, object]:
        if method == "observe":
            return {
                "ok": True,
                "url": "https://example.com/check",
                "title": "Security Check",
                "text": "Please complete Cloudflare Turnstile CAPTCHA",
                "console_errors": [],
                "network_errors": [],
            }
        return {"ok": True}

    driver = mod.VisiblePlaywrightDriver(rpc_fn=captcha_rpc)
    obs = asyncio.run(driver.observe_masked("Google Chrome"))
    assert obs["status"] == "needs_human"
    assert obs["challenge_detected"] == "captcha"


def test_live_browser_boundary_dry_run_and_emergency_stop() -> None:
    """Boundary: dry-run simulates safely; emergency_stop blocks further dispatches."""
    mod = _load_driver()
    called: list[str] = []

    def tracking_rpc(method: str, _params: dict[str, object]) -> dict[str, object]:
        called.append(method)
        return {"ok": True}

    driver = mod.VisiblePlaywrightDriver(rpc_fn=tracking_rpc)
    sim = asyncio.run(driver.dispatch("click", "#menu", mode="dry-run"))
    assert sim.ok is True
    assert "SIMULATED" in sim.redacted_summary
    assert "act" not in called

    asyncio.run(driver.emergency_stop())
    stopped = asyncio.run(driver.dispatch("click", "#menu", mode="drive"))
    assert stopped.ok is False
    assert stopped.error_code == "CU_E007_KILLSWITCH_TRIPPED"


def test_live_browser_cli_resilience_bridge_exists_and_shell_false() -> None:
    """Resilience & Contract: playwright_bridge.mjs exists with no shell=True usage."""
    assert BRIDGE_PATH.is_file(), f"Missing Node bridge: {BRIDGE_PATH}"
    bridge_src = BRIDGE_PATH.read_text(encoding="utf-8")
    assert not BRIDGE_PATH.read_bytes().startswith(b"\xef\xbb\xbf")
    assert "headless" in bridge_src
    assert "captcha" in bridge_src.lower()
    assert "browser_helpers" in bridge_src

    driver_src = DRIVER_PATH.read_text(encoding="utf-8")
    assert "shell=True" not in driver_src
    assert "shell=False" in driver_src
    assert "data-synapse-ref" in bridge_src
    assert "assert_text" in bridge_src
    assert "assert_url" in bridge_src


def test_live_browser_ref_and_screenshot_flag_and_close() -> None:
    """Verify @eN ref passthrough, capture_screenshot flag, channel option, and close()."""
    mod = _load_driver()
    seen: list[dict[str, object]] = []

    def fake_rpc(method: str, params: dict[str, object]) -> dict[str, object]:
        seen.append({"method": method, "params": params})
        return {"ok": True}

    driver = mod.VisiblePlaywrightDriver(channel="chrome", rpc_fn=fake_rpc)
    asyncio.run(driver.launch(start_url="https://example.com"))
    assert seen[0]["params"]["channel"] == "chrome"

    receipt = asyncio.run(
        driver.dispatch("click", "@e1", mode="drive", capture_screenshot=False)
    )
    assert receipt.ok is True
    assert seen[1]["params"]["target"] == "@e1"
    assert seen[1]["params"]["capture_screenshot"] is False

    asyncio.run(driver.close())
    assert driver.stopped is False


def test_python_playwright_driver_discovery_and_env_injection(tmp_path: Path, monkeypatch) -> None:
    """Positive & Negative: discovers Python Playwright driver/package and injects env without overriding."""
    import importlib.machinery
    import subprocess
    import sys
    from unittest.mock import MagicMock

    mod = _load_driver()
    assert hasattr(mod, "discover_python_playwright_driver_path")

    fake_pkg_root = tmp_path / "pw_site" / "playwright"
    fake_driver_pkg = fake_pkg_root / "driver" / "package"
    fake_driver_pkg.mkdir(parents=True)
    (fake_driver_pkg / "index.js").write_text("module.exports = {};\n", encoding="utf-8")

    spec = importlib.machinery.ModuleSpec("playwright", loader=None, is_package=True)
    spec.submodule_search_locations = [str(fake_pkg_root)]
    monkeypatch.setattr(mod.importlib.util, "find_spec", lambda name: spec if name == "playwright" else None)
    assert mod.discover_python_playwright_driver_path() == str(fake_driver_pkg)

    monkeypatch.setattr(mod.importlib.util, "find_spec", lambda _name: None)
    assert mod.discover_python_playwright_driver_path() is None

    monkeypatch.setattr(mod.importlib.util, "find_spec", lambda name: spec if name == "playwright" else None)
    monkeypatch.setattr(mod.shutil, "which", lambda name: "node" if name == "node" else None)
    monkeypatch.delenv("SYNAPSE_PYTHON_PLAYWRIGHT_PATH", raising=False)

    fake_proc = MagicMock()
    fake_proc.poll.return_value = None
    captured: list[dict[str, object]] = []

    def fake_popen(cmd, **kwargs):
        captured.append({"cmd": cmd, **kwargs})
        return fake_proc

    monkeypatch.setattr(mod.subprocess, "Popen", fake_popen)
    monkeypatch.setattr(sys, "platform", "win32")
    driver = mod.VisiblePlaywrightDriver()
    driver._ensure_proc()
    assert captured[0]["env"]["SYNAPSE_PYTHON_PLAYWRIGHT_PATH"] == str(fake_driver_pkg)
    assert captured[0]["creationflags"] == getattr(subprocess, "CREATE_NO_WINDOW", 0)
    assert captured[0]["shell"] is False

    # Existing explicit env var must not be overwritten
    explicit = str(tmp_path / "explicit_pw")
    monkeypatch.setenv("SYNAPSE_PYTHON_PLAYWRIGHT_PATH", explicit)
    driver2 = mod.VisiblePlaywrightDriver()
    driver2._ensure_proc()
    assert captured[1]["env"]["SYNAPSE_PYTHON_PLAYWRIGHT_PATH"] == explicit


def test_storage_state_launch_and_save_rpc_passthrough(tmp_path: Path) -> None:
    """Positive & Boundary: storage_state flows via ctor or launch() and save_storage_state() calls RPC."""
    mod = _load_driver()
    seen: list[dict[str, object]] = []
    state_in = tmp_path / "auth.json"
    state_override = tmp_path / "override.json"
    state_out = tmp_path / "saved.json"

    def fake_rpc(method: str, params: dict[str, object]) -> dict[str, object]:
        seen.append({"method": method, "params": params})
        if method == "save_storage_state":
            return {"ok": True, "cookies_count": 2, "origins_count": 1}
        return {"ok": True, "storage_state_loaded": bool(params.get("storage_state"))}

    driver = mod.VisiblePlaywrightDriver(storage_state=state_in, rpc_fn=fake_rpc)
    res1 = asyncio.run(driver.launch(start_url="https://example.com"))
    assert res1["ok"] is True
    assert seen[0]["params"]["storage_state"] == str(state_in)

    res2 = asyncio.run(driver.launch(start_url="https://example.com", storage_state=state_override))
    assert res2["ok"] is True
    assert seen[1]["params"]["storage_state"] == str(state_override)

    saved = asyncio.run(driver.save_storage_state(state_out))
    assert saved["ok"] is True
    assert seen[2] == {"method": "save_storage_state", "params": {"path": str(state_out)}}


def test_playwright_bridge_python_fallback_and_storage_state_validation(tmp_path: Path) -> None:
    """CLI/Resilience: real node subprocess loads fake Python driver fallback and validates storage_state."""
    import json
    import os
    import shutil
    import subprocess

    assert shutil.which("node") is not None, "node is required to validate playwright_bridge.mjs"
    chk = subprocess.run(["node", "--check", str(BRIDGE_PATH)], capture_output=True, text=True, check=False)
    assert chk.returncode == 0, chk.stderr

    # Build a fake Python virtualenv layout with playwright/driver/package/index.js
    fake_venv = tmp_path / "venv"
    if os.name == "nt":
        pw_pkg = fake_venv / "Lib" / "site-packages" / "playwright" / "driver" / "package"
    else:
        pw_pkg = fake_venv / "lib" / "python3.12" / "site-packages" / "playwright" / "driver" / "package"
    pw_pkg.mkdir(parents=True)
    (pw_pkg / "package.json").write_text(json.dumps({"name": "playwright-fake", "main": "index.js"}), encoding="utf-8")
    (pw_pkg / "index.js").write_text(
        """
module.exports = {
  chromium: {
    executablePath() { return ""; },
    async launch() {
      return {
        async newContext(opts) {
          globalThis.__lastContextOpts = opts;
          return {
            on() {},
            pages() { return []; },
            async addInitScript() {},
            async storageState({ path }) {
              const fs = require("node:fs");
              const data = { cookies: [{ name: "sid", value: "x", domain: "example.com", path: "/" }], origins: [] };
              fs.writeFileSync(path, JSON.stringify(data), "utf-8");
              return data;
            },
            async newPage() {
              return {
                url() { return "about:blank"; },
                on() {},
                frames() { return []; },
                async goto() {},
                async close() {},
              };
            },
            async close() {},
          };
        },
        async close() {},
      };
    },
  },
};
""",
        encoding="utf-8",
    )

    valid_state = tmp_path / "valid_state.json"
    valid_state.write_text(json.dumps({"cookies": [], "origins": []}), encoding="utf-8")
    saved_state = tmp_path / "out_state.json"
    bad_json = tmp_path / "bad.json"
    bad_json.write_text("{not-json", encoding="utf-8")

    def _run_bridge(requests: list[dict[str, object]], extra_env: dict[str, str]) -> list[dict[str, object]]:
        env = {k: v for k, v in os.environ.items() if k not in ("SYNAPSE_PLAYWRIGHT_PATH", "SYNAPSE_PYTHON_PLAYWRIGHT_PATH")}
        env.update(extra_env)
        proc = subprocess.run(
            ["node", str(BRIDGE_PATH)],
            input="\n".join(json.dumps(r) for r in requests) + "\n",
            env=env,
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
        assert proc.returncode == 0, proc.stderr
        return [json.loads(line) for line in proc.stdout.splitlines() if line.strip()]

    # Positive: loads via VIRTUAL_ENV fallback, validates storage_state, and saves state
    replies = _run_bridge(
        [
            {"jsonrpc": "2.0", "id": 1, "method": "launch", "params": {"headless": True, "storage_state": str(valid_state)}},
            {"jsonrpc": "2.0", "id": 2, "method": "save_storage_state", "params": {"path": str(saved_state)}},
            {"jsonrpc": "2.0", "id": 3, "method": "close", "params": {}},
        ],
        {"VIRTUAL_ENV": str(fake_venv)},
    )
    assert replies[0]["result"]["ok"] is True
    assert replies[0]["result"]["storage_state_loaded"] is True
    assert replies[1]["result"] == {"ok": True, "cookies_count": 1, "origins_count": 0}
    assert saved_state.is_file()
    assert replies[2]["result"]["ok"] is True

    # Negative: explicit SYNAPSE_PYTHON_PLAYWRIGHT_PATH rejects combining profile_dir + storage_state and bad JSON
    err_replies = _run_bridge(
        [
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "launch",
                "params": {"headless": True, "profile_dir": str(tmp_path / "prof"), "storage_state": str(valid_state)},
            },
            {
                "jsonrpc": "2.0",
                "id": 2,
                "method": "launch",
                "params": {"headless": True, "storage_state": str(bad_json)},
            },
        ],
        {"SYNAPSE_PYTHON_PLAYWRIGHT_PATH": str(pw_pkg)},
    )
    assert "error" in err_replies[0]
    assert "profile_dir" in err_replies[0]["error"]["message"]
    assert "error" in err_replies[1]
