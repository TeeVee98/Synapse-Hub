# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
"""Unit, security, dual-surface, and ChatState tests for NativeDesktopDriver."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

from tools.computer_use import chat_ui, instant_launcher as il
from tools.computer_use.drivers import native_desktop_driver as nd
from tools.computer_use.live_operator import run_autonomous_qa_session
from tools.computer_use.planner_cli import _build_fenced_prompt, _compact_observation


def test_parse_shortcut_and_compiler(monkeypatch):
    # Verify _default_runner strictly enforces shell=False and check=False and preserves stdout/stderr.
    seen_kw = {}

    class _FakeProc:
        returncode = 1
        stdout = "out"
        stderr = "err"

    def _fake_subproc_run(argv, **kwargs):
        seen_kw["argv"] = argv
        seen_kw.update(kwargs)
        return _FakeProc()

    monkeypatch.setattr(nd.subprocess, "run", _fake_subproc_run)
    rc, out, err = nd._default_runner(["/usr/bin/true"])
    assert (rc, out, err) == (1, "out", "err")
    assert seen_kw["shell"] is False and seen_kw["check"] is False

    assert nd._parse_shortcut("cmd+n") == ("char", "n", ["command down"])
    assert nd._parse_shortcut("command+shift+s") == ("char", "s", ["command down", "shift down"])
    assert nd._parse_shortcut("ctrl+return") == ("code", "36", ["control down"])
    assert nd._parse_shortcut("enter") == ("code", "36", [])
    assert nd._parse_shortcut("cmd+cmd+a") == ("char", "a", ["command down"])
    assert nd._parse_shortcut("") is None
    assert nd._parse_shortcut("   ") is None
    assert nd._parse_shortcut("badmod+a") is None
    assert nd._parse_shortcut("cmd+f99") is None
    assert nd._parse_shortcut("cmd+é") is None
    assert nd._parse_shortcut("cmd+!") is None
    assert nd._parse_shortcut("cmd+ab") is None

    shot = nd.try_compile_desktop_command("chụp màn hình", platform="darwin")
    assert shot is not None and shot.done is True and shot.steps[0].action == "screenshot"

    apps = nd.try_compile_desktop_command("danh sách ứng dụng", platform="darwin")
    assert apps is not None and apps.done is True and apps.steps[0].action == "list_apps"

    fake_apps = {"notes": ("Notes", "/System/Applications/Notes.app")}
    ot = nd.try_compile_desktop_command("mở Notes rồi gõ xin chào", platform="darwin", installed_apps=fake_apps)
    assert ot is not None and ot.done is True and [s.action for s in ot.steps] == ["open_app", "wait", "type"]
    assert ot.steps[2].value == "xin chào"

    ok_key = nd.try_compile_desktop_command("open Notes and press cmd+n", platform="darwin", installed_apps=fake_apps)
    assert ok_key is not None and ok_key.done is True and [s.action for s in ok_key.steps] == ["open_app", "wait", "shortcut"]
    assert ok_key.steps[2].target == "cmd+n"

    assert nd.try_compile_desktop_command("open Notes and press badmod+n", platform="darwin", installed_apps=fake_apps) is None
    assert nd.try_compile_desktop_command("", platform="darwin") is None
    assert nd.try_compile_desktop_command("[]", platform="darwin") is None
    assert nd.try_compile_desktop_command("open unknown_xyz", platform="darwin", installed_apps=fake_apps) is None
    assert nd.try_compile_desktop_command("open github.com and type hi", platform="darwin", installed_apps=fake_apps) is None
    assert nd.try_compile_desktop_command("mở github.com rồi gõ hi", platform="darwin", installed_apps=fake_apps) is None


def test_observe_masking_accessibility_denied_and_dispatch(tmp_path):
    calls = []

    def observe_runner(argv):
        calls.append(argv)
        if "-e" in argv:
            payload = {
                "app": "Notes",
                "title": "New Note",
                "running_apps": ["Notes", "Finder"],
                "elements": [
                    {"ref": "@ax1", "role": "AXButton", "label": "Save", "sensitive": False},
                    {"ref": "@ax2", "role": "AXSecureTextField", "label": "MySecret", "sensitive": False},
                    {"ref": "@ax3", "role": "AXTextField", "label": "Password input", "sensitive": False},
                    "skip-non-dict",
                ],
                "error": "",
            }
            return 0, json.dumps(payload), ""
        if argv[0] == "/usr/sbin/screencapture":
            Path(argv[-1]).write_bytes(b"\x89PNG\r\n\x1a\nshot")
            return 0, "", ""
        return 0, "ok", ""

    drv = nd.NativeDesktopDriver(screenshot_dir=tmp_path / "shots", platform="darwin", runner=observe_runner)
    caps = drv.capabilities()
    assert caps.os_name == "macos" and caps.display_server == "quartz" and caps.supports_password_mask is True

    obs = asyncio.run(drv.observe_masked("Notes.app", max_nodes=20))
    assert obs["ok"] is True and obs["surface"] == "desktop_ax" and obs["app"] == "Notes"
    els = obs["elements"]
    assert isinstance(els, list) and len(els) == 3
    assert els[0]["label"] == "Save"
    assert els[1]["sensitive"] is True and els[1]["label"] == "[REDACTED_PASSWORD_FIELD]"
    assert els[2]["sensitive"] is True and els[2]["label"] == "[REDACTED_PASSWORD_FIELD]"

    # Sensitive fields blocked from typing (CU_E004_PASSWORD_MASK_HOLD)
    r_pw = asyncio.run(drv.dispatch("type", "@ax2", mode="drive", value="hunter2"))
    assert r_pw.ok is False and r_pw.error_code == "CU_E004_PASSWORD_MASK_HOLD"

    # Dry-run simulates without executing OS commands
    before = len(calls)
    r_sim = asyncio.run(drv.dispatch("click", "@ax1", mode="dry-run"))
    assert r_sim.ok is True and r_sim.mode == "dry-run" and len(calls) == before

    # Live allowlisted actions
    assert asyncio.run(drv.dispatch("list_apps", "system", mode="drive")).ok is True
    assert asyncio.run(drv.dispatch("wait", "0.01", mode="drive")).ok is True
    assert asyncio.run(drv.dispatch("wait", "not-a-num", mode="drive")).ok is True
    assert asyncio.run(drv.dispatch("click", "@ax1", mode="drive")).ok is True
    assert asyncio.run(drv.dispatch("type", "focused", mode="drive", value="hello")).ok is True
    assert asyncio.run(drv.dispatch("shortcut", "cmd+n", mode="drive")).ok is True
    assert asyncio.run(drv.dispatch("scroll", "up", mode="drive")).ok is True
    assert asyncio.run(drv.dispatch("screenshot", "screen", mode="drive")).ok is True
    assert asyncio.run(drv.dispatch("open_app", "Calculator", mode="drive", capture_screenshot=True)).ok is True

    # Negative: arbitrary binary, unknown verb, invalid shortcut, killswitch
    assert asyncio.run(drv.dispatch("open_app", "/bin/sh", mode="drive")).error_code == "CU_E005_POLICY_BLOCKED"
    assert asyncio.run(drv.dispatch("shortcut", "bad+key", mode="drive")).error_code == "CU_E005_POLICY_BLOCKED"
    assert asyncio.run(drv.dispatch("rm_rf_all", "x", mode="drive")).error_code == "CU_E005_POLICY_BLOCKED"
    drv.interrupt()
    assert asyncio.run(drv.dispatch("click", "@ax1", mode="drive")).error_code == "CU_E007_KILLSWITCH_TRIPPED"

    # Accessibility permission denied surfaces needs_human cleanly
    def denied_runner(argv):
        return 1, "", "osascript is not allowed assistive access (-25211)"

    drv_denied = nd.NativeDesktopDriver(platform="darwin", runner=denied_runner)
    obs_denied = asyncio.run(drv_denied.observe_masked("Notes"))
    assert obs_denied["status"] == "needs_human" and obs_denied["needs_permission"] == "accessibility"

    # Invalid JSON / non-darwin handling
    drv_bad_json = nd.NativeDesktopDriver(platform="darwin", runner=lambda argv: (0, "not-json", ""))
    assert drv_bad_json.capabilities().os_name == "macos"
    assert asyncio.run(drv_bad_json.observe_masked("Notes"))["ok"] is False

    drv_win = nd.NativeDesktopDriver(platform="win32", runner=lambda argv: (0, "", ""))
    assert drv_win.capabilities().os_name == "windows"
    assert asyncio.run(drv_win.observe_masked("Notepad"))["ok"] is True
    assert asyncio.run(drv_win.dispatch("click", "Save", mode="drive")).error_code == "CU_E001_SIDECAR_UNAVAILABLE"

    # Inline error field inside valid JSON also maps to accessibility needs_human
    drv_inner_err = nd.NativeDesktopDriver(
        platform="darwin",
        runner=lambda argv: (0, json.dumps({"app": "Notes", "elements": [], "error": "not allowed assistive access"}), ""),
    )
    assert asyncio.run(drv_inner_err.observe_masked("Notes"))["needs_permission"] == "accessibility"


def test_dual_surface_planner_prompt_live_operator_and_chat_state(tmp_path, monkeypatch):
    # Planner prompt switches to desktop_ax instructions when observing desktop apps
    obs_desk = {
        "surface": "desktop_ax",
        "app": "Notes",
        "installed_apps": ["Notes", "Discord"],
        "running_apps": ["Notes"],
        "elements": [{"ref": "@ax1", "role": "AXButton", "label": "New"}],
    }
    compact = _compact_observation(obs_desk)
    assert compact["app"] == "Notes" and "Discord" in compact["installed_apps"]
    prompt = _build_fenced_prompt("Create note", obs_desk, ())
    assert "desktop_ax" in prompt and "open_app" in prompt and "installed_apps" in prompt

    # Autonomous loop runs multi-step desktop actions without Playwright
    def ok_runner(argv):
        if "-e" in argv and "running_apps" in argv[argv.index("-e") + 1]:
            return 0, json.dumps({"app": "Notes", "title": "Main", "running_apps": ["Notes"], "elements": [], "error": ""}), ""
        return 0, "ok", ""

    drv = nd.NativeDesktopDriver(screenshot_dir=tmp_path / "shots", platform="darwin", runner=ok_runner)
    events = []
    res = run_autonomous_qa_session(
        "Open Notes and type hi",
        mode="drive",
        backend="codex_cli",
        max_turns=2,
        browser_driver=None,
        desktop_driver=drv,
        evidence_dir=tmp_path / "ev",
        on_event=events.append,
        planner_runner=lambda argv, p, env, t: json.dumps({
            "steps": [{"surface": "desktop_ax", "action": "type", "target": "focused", "value": "hi"}],
            "done": True,
            "summary": "typed hi",
        }),
    )
    assert res.status == "done" and res.passed_steps == 1
    assert any(e["event"] == "session_start" and e["surface"] == "desktop_ax" for e in events)

    # ChatState never spawns Chrome for missing apps or multi-step desktop tasks
    spawned = []
    def fail_browser(profile, headless, shots):
        spawned.append(1)
        raise AssertionError("Chrome must not spawn for desktop app requests")

    monkeypatch.setattr(il, "discover_installed_apps", lambda plat=None, **kw: {"discord": ("Discord", "/Applications/Discord.app")})
    state = chat_ui.ChatState(tmp_path / "ws", driver_factory=fail_browser, planner_runner=None)
    state.start_run({"goal": "mở app_khong_co_that_123", "backend": "deterministic_only", "mode": "drive"})
    assert state.worker is not None
    state.worker.join(timeout=5)
    assert spawned == []
    ev_list = [e for _, e in state.events]
    assert ev_list[-1]["event"] == "error" and "app_khong_co_that_123" in ev_list[-1]["reason"]

    # Deterministic multi-step desktop command uses NativeDesktopDriver, not Chrome
    orig_driver_cls = nd.NativeDesktopDriver
    monkeypatch.setattr(nd, "NativeDesktopDriver", lambda **kw: orig_driver_cls(**{**kw, "runner": ok_runner}))
    state.start_run({"goal": "mở Discord rồi gõ hello", "backend": "deterministic_only", "mode": "drive"})
    assert state.worker is not None
    state.worker.join(timeout=5)
    assert spawned == []
    state.close_workspace()


def test_m10_positive_window_binding_and_invalidation_on_switch():
    """Positive: WindowBinding validates front window identity and invalidates stale refs on authorized switch."""
    from dataclasses import FrozenInstanceError
    import pytest

    wb = nd.WindowBinding(
        bundle_id="com.apple.finder",
        pid=222,
        process_start=1000,
        window_id="w-1",
        generation=1,
    )
    assert wb.bundle_id == "com.apple.finder"
    with pytest.raises(FrozenInstanceError):
        wb.generation = 2  # type: ignore[misc]

    drv = nd.NativeDesktopDriver(platform="darwin", runner=lambda _argv: (0, "{}", ""), active_app="Finder")
    drv._last_elements["@ax1"] = {"ref": "@ax1", "label": "File"}
    drv._bound_targets["@ax1"] = nd.bind_target(
        session="s", generation=1, pid=222, process_start=1000, window_id="w-1",
        node_id="@ax1", role="AXButton", label="File",
    )
    assert drv.bind_front_window(
        wb,
        observed={"bundle_id": "com.apple.finder", "pid": 222, "process_start": 1000, "window_id": "w-1", "generation": 1},
    ) is True
    assert drv._window_binding == wb

    # Authorized switch to another app invalidates previous refs and bindings
    wb2 = nd.WindowBinding(bundle_id="com.apple.Notes", pid=333, process_start=2000, window_id="w-2", generation=1)
    assert drv.bind_front_window(
        wb2,
        observed={"bundle_id": "com.apple.Notes", "pid": 333, "process_start": 2000, "window_id": "w-2", "generation": 1},
    ) is True
    assert drv._last_elements == {}
    assert drv._bound_targets == {}
    assert drv._window_binding == wb2


def test_m10_negative_rejects_wrong_app_permission_dialog_and_changed_results():
    """Negative: rejects front window mismatch, permission dialog, and changed Finder/Spotlight result list."""
    wb = nd.WindowBinding(bundle_id="com.apple.finder", pid=222, process_start=1000, window_id="w-1", generation=1)
    drv = nd.NativeDesktopDriver(platform="darwin", runner=lambda _argv: (0, "{}", ""))
    # Wrong bundle_id
    assert drv.bind_front_window(
        wb,
        observed={"bundle_id": "com.evil.other", "pid": 222, "process_start": 1000, "window_id": "w-1", "generation": 1},
    ) is False
    # Permission dialog visible
    assert drv.bind_front_window(
        wb,
        observed={"bundle_id": "com.apple.finder", "pid": 222, "process_start": 1000, "window_id": "w-1", "generation": 1, "permission_dialog": True},
    ) is False
    # Changed result list digest rejected for controlled Finder/Spotlight selection
    assert drv.validate_search_selection(
        expected_results_digest="abc",
        current_results_digest="xyz",
        granted_scope="Documents/Fixture",
        item_scope="Documents/Fixture/report.txt",
    ) is False
    # Out-of-scope file rejected
    assert drv.validate_search_selection(
        expected_results_digest="abc",
        current_results_digest="abc",
        granted_scope="Documents/Fixture",
        item_scope="Documents/Private/secret.txt",
    ) is False


def test_m10_boundary_empty_scope_and_matching_finder_selection():
    """Boundary: rejects blank scope or traversal; accepts exact in-scope matching result digest."""
    drv = nd.NativeDesktopDriver(platform="darwin", runner=lambda _argv: (0, "{}", ""))
    assert drv.validate_search_selection(
        expected_results_digest="d1",
        current_results_digest="d1",
        granted_scope="Fixture",
        item_scope="Fixture/sub/doc.txt",
    ) is True
    assert drv.validate_search_selection(
        expected_results_digest="d1",
        current_results_digest="d1",
        granted_scope="",
        item_scope="Fixture/doc.txt",
    ) is False
    assert drv.validate_search_selection(
        expected_results_digest="d1",
        current_results_digest="d1",
        granted_scope="Fixture",
        item_scope="Fixture/../Private/doc.txt",
    ) is False


def test_m10_resilience_shared_chat_ui_exec_window_binding_helper():
    """Resilience: _chat_ui_exec shares identity verification helper rejecting mismatched PID or missing front window."""
    exec_mod = __import__("tools.computer_use._chat_ui_exec", fromlist=["*"])
    expected = nd.WindowBinding("com.apple.Notes", 500, 1234, "win-a", 1)
    assert exec_mod.verify_front_window_binding(expected, {"bundle_id": "com.apple.Notes", "pid": 500, "process_start": 1234, "window_id": "win-a", "generation": 1}) is True
    assert exec_mod.verify_front_window_binding(expected, {"bundle_id": "com.apple.Notes", "pid": 999, "process_start": 1234, "window_id": "win-a", "generation": 1}) is False
    assert exec_mod.verify_front_window_binding(expected, {}) is False


def test_m16_positive_native_session_reuse_and_single_helper_in_chat_state(tmp_path):
    """Positive: NativeSession reuses one helper per workspace/grant and ChatState shares one active driver slot."""
    from dataclasses import FrozenInstanceError
    import pytest

    drv = nd.NativeDesktopDriver(platform="darwin", runner=lambda _argv: (0, "{}", ""))
    ns1 = drv.ensure_native_session(workspace_id="ws-1", grant_digest="g1", capabilities_mask=0b0011)
    assert isinstance(ns1, nd.NativeSession)
    assert ns1.epoch == 1
    assert ns1.capabilities == 0b0011
    assert ns1.fallback_reason == ""
    with pytest.raises(FrozenInstanceError):
        ns1.epoch = 2  # type: ignore[misc]

    # Same workspace + grant reuses identical session_id and epoch
    ns2 = drv.ensure_native_session(workspace_id="ws-1", grant_digest="g1", capabilities_mask=0b0011)
    assert ns2.session_id == ns1.session_id
    assert ns2.epoch == 1

    # ChatState attaches one shared desktop driver slot
    st = chat_ui.ChatState(tmp_path / "m16", driver_factory=None, planner_runner=None)
    assert st.attach_native_driver(drv) is drv
    assert st.desktop_driver is drv
    assert st.attach_native_driver(nd.NativeDesktopDriver(platform="darwin", runner=lambda _a: (0, "{}", ""))) is drv
    st.close_workspace()


def test_m16_negative_reset_on_grant_change_and_no_replay_after_uncertain_dispatch():
    """Negative: grant/workspace change rotates epoch & session; uncertain write never replays; unsupported gestures stay disabled."""
    drv = nd.NativeDesktopDriver(platform="darwin", runner=lambda _argv: (0, "{}", ""))
    ns1 = drv.ensure_native_session(workspace_id="ws-1", grant_digest="g1", capabilities_mask=0b0001)
    ns_grant = drv.ensure_native_session(workspace_id="ws-1", grant_digest="g2", capabilities_mask=0b0001)
    assert ns_grant.session_id != ns1.session_id
    assert ns_grant.epoch == ns1.epoch + 1

    ns_ws = drv.ensure_native_session(workspace_id="ws-2", grant_digest="g2", capabilities_mask=0b0001)
    assert ns_ws.session_id != ns_grant.session_id
    assert ns_ws.epoch == ns_grant.epoch + 1

    # Unsupported gesture bit stays disabled
    assert drv.supports_negotiated_gesture("crop_transport") is False
    assert drv.supports_negotiated_gesture("observe_ax") is True

    # Uncertain dispatch forbids automatic replay
    assert drv.allow_retry_after_failure(operation="click", write_dispatched=True) is False
    assert drv.allow_retry_after_failure(operation="observe", write_dispatched=False) is True


def test_m16_boundary_and_resilience_windows_linux_fallback_and_stop():
    """Boundary & Resilience: non-macOS reports explicit fallback_reason and interrupt clears active session."""
    drv_linux = nd.NativeDesktopDriver(platform="linux", runner=lambda _argv: (0, "{}", ""))
    ns_l = drv_linux.ensure_native_session(workspace_id="ws-l", grant_digest="gl", capabilities_mask=0)
    assert ns_l.fallback_reason == "non_darwin_platform"
    drv_win = nd.NativeDesktopDriver(platform="win32", runner=lambda _argv: (0, "{}", ""))
    ns_w = drv_win.ensure_native_session(workspace_id="ws-w", grant_digest="gw", capabilities_mask=0)
    assert ns_w.fallback_reason == "non_darwin_platform"
    drv_mac = nd.NativeDesktopDriver(platform="darwin", runner=lambda _argv: (0, "{}", ""))
    drv_mac.ensure_native_session(workspace_id="ws-m", grant_digest="gm", capabilities_mask=1)
    drv_mac.interrupt()
    assert drv_mac.active_native_session is None


def test_m46_positive_negative_boundary_resilience_native_session_proof(tmp_path: Path) -> None:
    """M46: NativeSessionProof runs real MacChannel lifecycle, rejects spoofed helpers, and forbids post-dispatch switch."""
    from dataclasses import FrozenInstanceError
    import hashlib
    import pytest
    import subprocess
    import sys
    from tools.computer_use.drivers import mac_channel as mc

    assert hasattr(mc, "NativeSessionProof")
    assert hasattr(mc, "verify_helper_trust")
    drv = nd.NativeDesktopDriver(platform="darwin", runner=lambda _a: (0, "{}", ""))

    # Positive: real compiled Swift helper executes handshake -> observe_ax -> latest_frame -> action -> stop -> teardown
    if sys.platform == "darwin":
        mac_dir = Path(__file__).resolve().parents[2] / "desktop" / "mac"
        bin_path = tmp_path / "LiveHelper_m46"
        srcs = [str(mac_dir / n) for n in ("LiveHelper.swift", "AXSession.swift", "WindowCapture.swift", "LivePanel.swift")]
        comp = subprocess.run(
            ["swiftc", "-parse-as-library", *srcs, "-framework", "AppKit", "-framework", "ApplicationServices", "-framework", "ScreenCaptureKit", "-o", str(bin_path)],
            capture_output=True, text=True, timeout=180, shell=False, check=False,
        )
        assert comp.returncode == 0, comp.stderr
        digest = hashlib.sha256(bin_path.read_bytes()).hexdigest()
        proof = drv.verify_native_helper_session(
            binary_path=bin_path,
            expected_sha256=digest,
            run_id="m46-real",
            fixture_mode=True,
        )
        assert isinstance(proof, mc.NativeSessionProof)
        assert proof.verified is True
        assert proof.helper_hash == digest
        assert proof.pid > 0
        assert proof.transport == "native_helper"
        assert "stop" in proof.capabilities
        # Non-fixture handshake + stop path verifies without fabricating fixture actions
        prod_hs = drv.verify_native_helper_session(
            binary_path=bin_path,
            expected_sha256=digest,
            run_id="m46-hs",
            fixture_mode=False,
        )
        assert prod_hs.verified is True
        assert prod_hs.pid > 0
        with pytest.raises(FrozenInstanceError):
            proof.verified = False  # type: ignore[misc]

    # Negative: spoofed hash, symlinked helper, and missing hash rejected fail-closed
    fake = tmp_path / "spoof_helper"
    fake.write_bytes(b"not-real")
    sym = tmp_path / "sym_helper"
    sym.symlink_to(fake)
    bad_hash = drv.verify_native_helper_session(binary_path=fake, expected_sha256="0" * 64, run_id="m46-bad")
    assert bad_hash.verified is False
    assert bad_hash.pid == 0
    assert bad_hash.transport == "rejected_untrusted_helper"
    bad_sym = drv.verify_native_helper_session(binary_path=sym, expected_sha256=hashlib.sha256(b"not-real").hexdigest(), run_id="m46-sym")
    assert bad_sym.verified is False
    assert bad_sym.pid == 0
    assert bad_sym.transport == "rejected_untrusted_helper"
    with pytest.raises(ValueError):
        mc.verify_helper_trust(fake, "")

    # Boundary: explicit transport selection & zero silent switch after dispatch
    assert drv.select_transport_label(has_native_helper=True) == "native_helper"
    assert drv.select_transport_label(has_native_helper=False, use_freefall_sidecar=True) == "freefall_sidecar"
    assert drv.select_transport_label(has_native_helper=False, use_freefall_sidecar=False) == "jxa_legacy"
    assert drv.allow_post_dispatch_switch(dispatched=True) is False
    assert drv.allow_post_dispatch_switch(dispatched=False) is True

    # Resilience: absent helper reports explicit legacy transport (never fake native_helper)
    no_helper = drv.verify_native_helper_session(binary_path=None, expected_sha256="", run_id="m46-none")
    assert no_helper.verified is False
    assert no_helper.pid == 0
    assert no_helper.transport == "jxa_legacy"
    win_drv = nd.NativeDesktopDriver(platform="win32", runner=lambda _a: (0, "{}", ""))
    assert win_drv.select_transport_label(has_native_helper=True) == "non_darwin"
    win_proof = win_drv.verify_native_helper_session(binary_path=None)
    assert win_proof.transport == "non_darwin"
    assert win_proof.verified is False
    assert win_proof.pid == 0
    # Fake non-executable/garbage helper fails handshake safely
    bad_bin = tmp_path / "garbage"
    bad_bin.write_bytes(b"#!/bin/sh\necho '{\"ok\":false,\"version\":1,\"run_id\":\"r\",\"epoch\":1,\"sequence\":1,\"operation\":\"handshake\",\"request_id\":\"q\"}'\n")
    bad_bin.chmod(0o755)
    bad_hs = drv.verify_native_helper_session(
        binary_path=bad_bin,
        expected_sha256=hashlib.sha256(bad_bin.read_bytes()).hexdigest(),
        run_id="m46-bad-hs",
    )
    assert bad_hs.verified is False
    assert bad_hs.transport == "native_helper"


def test_unlaunchable_native_helper_fails_closed(tmp_path: Path) -> None:
    """A matching digest does not guarantee that the OS can execute the helper."""
    import hashlib

    binary = tmp_path / "invalid.exe"
    binary.write_bytes(b"invalid executable format")
    binary.chmod(0o755)
    drv = nd.NativeDesktopDriver(platform="darwin", runner=lambda _a: (0, "{}", ""))
    proof = drv.verify_native_helper_session(
        binary_path=binary,
        expected_sha256=hashlib.sha256(binary.read_bytes()).hexdigest(),
        run_id="invalid-format",
    )
    assert proof.verified is False
    assert proof.pid == 0
    assert proof.transport == "native_helper"
    assert not proof.capabilities
