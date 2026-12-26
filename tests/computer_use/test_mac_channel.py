# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
"""Tests for M13-M30 private Mac helper channel, Swift compilation, and native mutation receipts."""

from __future__ import annotations

from dataclasses import FrozenInstanceError
import hashlib
import importlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from typing import Callable, Dict, List, Sequence, Tuple

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
MAC_DIR = REPO_ROOT / "desktop" / "mac"
RECEIPTS_DIR = REPO_ROOT / ".synapse" / "runtime" / "live-parity" / "native_receipts"
HUB_RECEIPTS_DIR = REPO_ROOT / ".synapse" / "runtime" / "hub-cu-live" / "native_receipts"


def _load_channel():
    mod_path = REPO_ROOT / "tools" / "computer_use" / "drivers" / "mac_channel.py"
    assert mod_path.is_file(), f"Missing module: {mod_path}"
    return importlib.import_module("tools.computer_use.drivers.mac_channel")


def _swift_sources_and_frameworks() -> Tuple[List[Path], List[str]]:
    sources = [MAC_DIR / "LiveHelper.swift", MAC_DIR / "AXSession.swift"]
    frameworks = ["AppKit", "ApplicationServices"]
    win_src = MAC_DIR / "WindowCapture.swift"
    if win_src.is_file():
        sources.append(win_src)
        frameworks.append("ScreenCaptureKit")
    panel_src = MAC_DIR / "LivePanel.swift"
    if panel_src.is_file():
        sources.append(panel_src)
    return sources, frameworks


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _swiftc_version() -> str:
    proc = subprocess.run(  # nosec B603
        ["swiftc", "--version"],
        capture_output=True,
        text=True,
        timeout=15,
        shell=False,
        check=False,
    )
    return (proc.stdout or proc.stderr).strip().splitlines()[0] if proc.returncode == 0 else "unavailable"


def compile_swift_sources(
    sources: Sequence[Path],
    output_bin: Path,
    *,
    frameworks: Sequence[str] = (),
) -> Tuple[bool, str]:
    """Compile explicit Swift source files into an isolated binary using swiftc."""
    cmd: List[str] = ["swiftc", "-parse-as-library", *[str(s) for s in sources]]
    for fw in frameworks:
        cmd.extend(["-framework", fw])
    cmd.extend(["-o", str(output_bin)])
    proc = subprocess.run(  # nosec B603
        cmd,
        capture_output=True,
        text=True,
        timeout=120,
        shell=False,
        check=False,
    )
    return proc.returncode == 0, (proc.stderr or proc.stdout).strip()


def run_swift_mutation_suite(
    *,
    milestone: str,
    sources: Sequence[Path],
    target_source: Path,
    mutants: Sequence[Dict[str, str]],
    run_assertions: Callable[[Path], Tuple[bool, str]],
    frameworks: Sequence[str] = (),
    threshold: float = 80.0,
) -> Dict[str, object]:
    """Compile disposable Swift mutant variants, distinguish compile errors/timeouts from kills, and emit receipt."""
    RECEIPTS_DIR.mkdir(parents=True, exist_ok=True)
    orig_text = target_source.read_text(encoding="utf-8")
    ledger: List[Dict[str, object]] = []
    killed = 0
    applicable = 0
    with tempfile.TemporaryDirectory(prefix=f"swift_mut_{milestone}_") as tmp:
        tmp_root = Path(tmp)
        # Baseline must compile and pass assertions first
        base_bin = tmp_root / "baseline_bin"
        ok_b, err_b = compile_swift_sources(sources, base_bin, frameworks=frameworks)
        if not ok_b:
            raise AssertionError(f"Baseline Swift build failed for {milestone}: {err_b}")
        pass_b, detail_b = run_assertions(base_bin)
        if not pass_b:
            raise AssertionError(f"Baseline Swift assertions failed for {milestone}: {detail_b}")

        for idx, mut in enumerate(mutants):
            needle = mut["find"]
            repl = mut["replace"]
            label = mut.get("id") or f"SMUT-{idx + 1}"
            if needle not in orig_text:
                ledger.append({"id": label, "status": "NOT_APPLICABLE", "reason": "needle_missing"})
                continue
            applicable += 1
            mut_dir = tmp_root / f"m_{idx}"
            mut_dir.mkdir()
            mut_sources: List[Path] = []
            for src in sources:
                dest = mut_dir / src.name
                if src.resolve() == target_source.resolve():
                    dest.write_text(orig_text.replace(needle, repl, 1), encoding="utf-8")
                else:
                    dest.write_bytes(src.read_bytes())
                mut_sources.append(dest)
            mut_bin = mut_dir / "mut_bin"
            c_ok, c_err = compile_swift_sources(mut_sources, mut_bin, frameworks=frameworks)
            if not c_ok:
                ledger.append({"id": label, "status": "COMPILE_ERROR", "reason": c_err[:200]})
                continue
            try:
                a_ok, a_detail = run_assertions(mut_bin)
            except subprocess.TimeoutExpired:
                ledger.append({"id": label, "status": "TIMEOUT", "reason": "assertion_timeout"})
                continue
            if not a_ok:
                killed += 1
                ledger.append({"id": label, "status": "KILLED", "reason": a_detail[:200]})
            else:
                ledger.append({"id": label, "status": "SURVIVED", "reason": "assertions_passed"})

    score = round((killed / float(applicable)) * 100.0, 2) if applicable > 0 else 0.0
    receipt: Dict[str, object] = {
        "milestone": milestone,
        "compiler": _swiftc_version(),
        "target_file": str(target_source.relative_to(REPO_ROOT)),
        "target_hashes": {str(s.relative_to(REPO_ROOT)): _sha256_file(s) for s in sources},
        "applicable": applicable,
        "killed": killed,
        "score": score,
        "threshold": threshold,
        "passed": applicable > 0 and score >= threshold,
        "ledger": ledger,
    }
    (RECEIPTS_DIR / f"{milestone}.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
    return receipt


def test_m13_positive_mac_packet_and_real_swift_helper_handshake(tmp_path: Path) -> None:
    """Positive: MacPacket is frozen, capabilities ship disabled until verified, and real Swift helper answers handshake."""
    mc = _load_channel()
    pkt = mc.MacPacket(
        version=1,
        run_id="run-1",
        epoch=1,
        sequence=1,
        operation="handshake",
        request_id="req-1",
    )
    assert pkt.version == 1
    assert pkt.operation == "handshake"
    with pytest.raises(FrozenInstanceError):
        pkt.epoch = 2  # type: ignore[misc]

    assert mc.MAX_CONTROL_BYTES == 65536
    assert mc.MAX_CROP_BYTES == 4194304
    assert mc.MAX_PENDING_INPUT == 1
    assert mc.MAX_IMAGE_BUFFERS == 2
    assert mc.MAX_COALESCED_STATUS == 128

    helper_src = MAC_DIR / "LiveHelper.swift"
    assert helper_src.is_file(), f"Missing Swift helper: {helper_src}"
    if sys.platform == "darwin":
        bin_path = tmp_path / "LiveHelper"
        srcs, fws = _swift_sources_and_frameworks()
        ok, err = compile_swift_sources(srcs, bin_path, frameworks=fws)
        assert ok, f"swiftc failed: {err}"
        digest = _sha256_file(bin_path)
        with mc.MacChannel(binary_path=bin_path, expected_sha256=digest, run_id="run-1") as ch:
            reply = ch.handshake()
            assert reply["ok"] is True
            assert reply["version"] == 1
            # Payload capabilities must ship disabled by default until verified in owning milestones
            caps = reply["capabilities"]
            assert isinstance(caps, dict)
            for cap_name in ("action", "latest_frame", "audio", "panel"):
                assert caps.get(cap_name) is False
            stop_reply = ch.send_priority_stop(reason="test_stop")
            assert stop_reply["ok"] is True
            assert stop_reply["stopped"] is True


def test_m13_negative_rejects_bad_digest_oversize_unknown_op_and_lost_write_no_retry(tmp_path: Path) -> None:
    """Negative: rejects tampered binary hash, oversized frame, unknown op, and prevents retrying lost write receipt."""
    mc = _load_channel()
    fake_bin = tmp_path / "helper"
    fake_bin.write_bytes(b"abc")
    with pytest.raises(ValueError, match="digest|hash"):
        mc.MacChannel(binary_path=fake_bin, expected_sha256="0" * 64, run_id="r1")

    # Oversized control frame rejected before writing
    oversize = {"version": 1, "run_id": "r1", "epoch": 1, "sequence": 1, "operation": "ping", "request_id": "q1", "payload": "x" * (mc.MAX_CONTROL_BYTES + 10)}
    with pytest.raises(ValueError, match="oversize|size|65536"):
        mc.encode_frame(oversize)

    # Unknown operation rejected
    bad_op = {"version": 1, "run_id": "r1", "epoch": 1, "sequence": 1, "operation": "exec_shell", "request_id": "q2"}
    with pytest.raises(ValueError, match="operation|unknown"):
        mc.encode_frame(bad_op)

    # Lost write receipt must NOT retry automatically
    attempts = {"n": 0}

    def fake_send(_pkt: dict[str, object]) -> dict[str, object]:
        attempts["n"] += 1
        return {"error": "incomplete_reply", "write_dispatched": True}

    res = mc.dispatch_without_write_retry(fake_send, {"operation": "action", "request_id": "w1"}, is_write=True)
    assert res["ok"] is False
    assert attempts["n"] == 1
    assert mc.dispatch_without_write_retry(lambda _p: {"ok": True, "ack": 1}, {"operation": "action"}, is_write=True)["ok"] is True


def test_m13_boundary_malformed_partial_repeated_and_delayed_packets() -> None:
    """Boundary: rejects malformed/partial JSON lines, duplicate request_id, and wrong version."""
    mc = _load_channel()
    for raw in (b"", b"not-json", b'{"version":1}\n', b'{"version":1', b"[1,2,3]\n"):
        with pytest.raises(ValueError):
            mc.decode_frame(raw)

    encoded_uni = mc.encode_frame({"version": 1, "run_id": "r1", "epoch": 1, "sequence": 1, "operation": "ping", "request_id": "req-1", "note": "é"})
    assert b"\\u00e9" in encoded_uni
    assert mc.decode_frame(encoded_uni)["request_id"] == "req-1"
    with pytest.raises(ValueError, match="Incomplete"):
        mc.decode_frame(encoded_uni.rstrip(b"\n"))

    with pytest.raises(ValueError, match="version"):
        mc.encode_frame({"version": 99, "run_id": "r1", "epoch": 1, "sequence": 1, "operation": "ping", "request_id": "req-v"})

    tracker = mc.RequestTracker(max_seen=2)
    assert tracker.register("   ") is False
    assert tracker.register("req-dup") is True
    assert tracker.register("req-dup") is False
    assert tracker.register("req-2") is True
    assert tracker.register("req-3") is True
    assert tracker.register("req-dup") is True


def test_m13_resilience_child_death_and_priority_stop_non_droppable(tmp_path: Path) -> None:
    """Resilience: non-droppable stop packet succeeds even when control queue is full; child death cleans up cleanly."""
    mc = _load_channel()
    status_q = mc.CoalescedStatusBuffer(limit=mc.MAX_COALESCED_STATUS)
    for i in range(200):
        status_q.push({"seq": i, "kind": "status"})
    assert len(status_q) == mc.MAX_COALESCED_STATUS
    # Latest status retained
    assert status_q.snapshot()[-1]["seq"] == 199
    # Priority stop is always admitted even when full
    status_q.push_priority_stop({"seq": 200, "kind": "stop"})
    assert status_q.has_pending_stop() is True

    # Inert Swift binary exit handling
    if sys.platform == "darwin":
        bin_path = tmp_path / "LiveHelper_close"
        srcs, fws = _swift_sources_and_frameworks()
        ok, err = compile_swift_sources(srcs, bin_path, frameworks=fws)
        assert ok, err
        ch = mc.MacChannel(binary_path=bin_path, expected_sha256=_sha256_file(bin_path), run_id="r-die")
        ch.handshake()
        ch.close()
        assert ch.is_alive() is False


def test_m15_native_ax_session_reorder_masking_and_swift_mutation() -> None:
    """M15 Mandatory Native Gate: compiles AXSession.swift + LiveHelper.swift and kills critical Swift mutants >=80%."""
    ax_src = MAC_DIR / "AXSession.swift"
    helper_src = MAC_DIR / "LiveHelper.swift"
    assert ax_src.is_file(), f"Missing Swift AX module: {ax_src}"
    if sys.platform != "darwin":
        pytest.skip("Native macOS Swift gate requires darwin")

    def _run_ax_assertions(binary: Path) -> Tuple[bool, str]:
        proc = subprocess.run(  # nosec B603
            [str(binary), "--self-test-ax"],
            capture_output=True,
            text=True,
            timeout=15,
            shell=False,
            check=False,
        )
        if proc.returncode != 0:
            return False, proc.stderr or f"rc={proc.returncode}"
        try:
            data = json.loads(proc.stdout)
        except ValueError as exc:
            return False, f"invalid_json:{exc}"
        if data.get("masked") is not True:
            return False, "masked_not_true"
        if data.get("secure_value") != "[REDACTED_PASSWORD_FIELD]":
            return False, f"secure_leak:{data.get('secure_value')}"
        if data.get("secret_leaked") is not False:
            return False, "secret_leaked"
        if data.get("stable_after_reorder") is not True:
            return False, "reorder_id_unstable"
        if data.get("pid_reuse_rejected") is not True:
            return False, "pid_reuse_accepted"
        if data.get("observers_after_close") != 0:
            return False, "observer_leak"
        return True, "ok"

    mutants = [
        {
            "id": "M15-CRITICAL-NO-PROCESS-START",
            "find": "guard current.processStart == bound.processStart else { return false }",
            "replace": "// mutant removed processStart check",
        },
        {
            "id": "M15-CRITICAL-NO-SECURE-MASK",
            "find": "if isSecureField(role: role, label: label) { return \"[REDACTED_PASSWORD_FIELD]\" }",
            "replace": "// mutant removed secure field masking",
        },
        {
            "id": "M15-STABLE-ID-BROKEN",
            "find": "if let existing = identityMap[stableKey] { return existing }",
            "replace": "// mutant always mints new id on reorder",
        },
        {
            "id": "M15-OBSERVER-LEAK",
            "find": "observers.removeAll()",
            "replace": "// mutant leaked observers on close",
        },
        {
            "id": "M15-MASKED-FLAG-FALSE",
            "find": "masked: true",
            "replace": "masked: false",
        },
    ]
    srcs, fws = _swift_sources_and_frameworks()
    receipt = run_swift_mutation_suite(
        milestone="M15",
        sources=srcs,
        target_source=ax_src,
        mutants=mutants,
        run_assertions=_run_ax_assertions,
        frameworks=fws,
        threshold=80.0,
    )
    assert receipt["passed"] is True, receipt
    assert float(receipt["score"]) >= 80.0
    for row in receipt["ledger"]:  # type: ignore[union-attr]
        if str(row["id"]).startswith("M15-CRITICAL"):
            assert row["status"] == "KILLED", row


def test_m17_native_hands_gestures_release_and_swift_mutation() -> None:
    """M17 Mandatory Native Gate: validates bounded gesture ack, letGo release, duplicate guard, and Swift mutation >=80%."""
    ax_src = MAC_DIR / "AXSession.swift"
    helper_src = MAC_DIR / "LiveHelper.swift"
    if sys.platform != "darwin":
        pytest.skip("Native macOS Swift gate requires darwin")

    def _run_hands_assertions(binary: Path) -> Tuple[bool, str]:
        proc = subprocess.run(  # nosec B603
            [str(binary), "--self-test-hands"],
            capture_output=True,
            text=True,
            timeout=15,
            shell=False,
            check=False,
        )
        if proc.returncode != 0:
            return False, proc.stderr or f"rc={proc.returncode}"
        try:
            data = json.loads(proc.stdout)
        except ValueError as exc:
            return False, f"invalid_json:{exc}"
        if data.get("held_after_cancel") != 0:
            return False, f"stuck_inputs:{data.get('held_after_cancel')}"
        if data.get("duplicate_action_rejected") is not True:
            return False, "duplicate_action_accepted"
        if data.get("human_pointer_preserved") is not True:
            return False, "pointer_stolen_from_human"
        if data.get("non_fixture_write_blocked") is not True:
            return False, "non_fixture_write_allowed"
        if data.get("out_of_scope_blocked") is not True:
            return False, "out_of_scope_allowed"
        if data.get("ack_ok") is not True:
            return False, "ack_missing"
        return True, "ok"

    mutants = [
        {
            "id": "M17-CRITICAL-NO-RELEASE",
            "find": "heldKeys.removeAll(); heldModifiers.removeAll(); mouseButtonHeld = false",
            "replace": "// mutant skipped release path",
        },
        {
            "id": "M17-CRITICAL-ALLOW-DUP-ACTION",
            "find": "if executedActionIds.contains(actionId) { return nil }",
            "replace": "// mutant allowed duplicate action ID",
        },
        {
            "id": "M17-STEAL-HUMAN-POINTER",
            "find": "if hypot(currentPointer.x - lastAgentPointer.x, currentPointer.y - lastAgentPointer.y) > 2.0 { return false }",
            "replace": "// mutant overwrote human pointer",
        },
        {
            "id": "M17-ALLOW-PROD-WRITE",
            "find": "guard syntheticFixtureMode else { return nil }",
            "replace": "// mutant allowed non-fixture write",
        },
        {
            "id": "M17-SKIP-VISIBILITY-CHECK",
            "find": "guard visible && hitTestOk && inScope else { return nil }",
            "replace": "// mutant skipped final OS boundary check",
        },
    ]
    srcs, fws = _swift_sources_and_frameworks()
    receipt = run_swift_mutation_suite(
        milestone="M17",
        sources=srcs,
        target_source=ax_src,
        mutants=mutants,
        run_assertions=_run_hands_assertions,
        frameworks=fws,
        threshold=80.0,
    )
    assert receipt["passed"] is True, receipt
    assert float(receipt["score"]) >= 80.0
    for row in receipt["ledger"]:  # type: ignore[union-attr]
        if str(row["id"]).startswith("M17-CRITICAL"):
            assert row["status"] == "KILLED", row


def test_m19_native_window_capture_stale_rejection_and_resync_swift_mutation() -> None:
    """M19 Mandatory Native Gate: compiles WindowCapture.swift, verifies stale rejection & lossless resync, and kills Swift mutants >=80%."""
    win_src = MAC_DIR / "WindowCapture.swift"
    assert win_src.is_file(), f"Missing Swift capture module: {win_src}"
    if sys.platform != "darwin":
        pytest.skip("Native macOS Swift gate requires darwin")

    def _run_capture_assertions(binary: Path) -> Tuple[bool, str]:
        proc = subprocess.run(  # nosec B603
            [str(binary), "--self-test-capture"],
            capture_output=True,
            text=True,
            timeout=15,
            shell=False,
            check=False,
        )
        if proc.returncode != 0:
            return False, proc.stderr or f"rc={proc.returncode}"
        try:
            data = json.loads(proc.stdout)
        except ValueError as exc:
            return False, f"invalid_json:{exc}"
        required_true = (
            "excluded_window_blocked",
            "grant_expired_stopped",
            "permission_denied_blocked",
            "screen_locked_blocked",
            "occluded_or_empty_blocked",
            "black_frame_blocked",
            "mask_fail_blocked",
            "stale_frame_rejected",
            "tile_delta_detected",
            "unchanged_distinct_from_lost_base",
            "lost_base_resync_required",
            "lossless_resync_ok",
            "geometry_reset_ok",
            "buffer_cap_ok",
        )
        for key in required_true:
            if data.get(key) is not True:
                return False, f"failed:{key}={data.get(key)}"
        return True, "ok"

    mutants = [
        {
            "id": "M19-CRITICAL-ACCEPT-STALE",
            "find": "if eventEpoch < minEventEpoch || (lastActionCompletedNs > 0 && capturedNs <= lastActionCompletedNs) { return .rejected(\"stale_frame\") }",
            "replace": "// mutant accepted stale frame",
        },
        {
            "id": "M19-CRITICAL-SUPPRESS-LOST-BASE",
            "find": "guard let base = baseFrame, let known = knownBaseFrameId, known == base.stamp.frameId else {",
            "replace": "guard let base = (baseFrame ?? latestFrame) else { return (false, \"no_latest_frame\", [], true) }; if false {",
        },
        {
            "id": "M19-ALLOW-EXCLUDED-WINDOW",
            "find": "if windowId != authorizedWindowId || excludedWindowIds.contains(windowId) { return \"excluded_window\" }",
            "replace": "// mutant captured Studio/overlay window",
        },
        {
            "id": "M19-IGNORE-GRANT-EXPIRY",
            "find": "if nowNs >= grantExpiresNs { captureActive = false; baseFrame = nil; latestFrame = nil; return \"grant_expired\" }",
            "replace": "// mutant ignored grant expiry",
        },
        {
            "id": "M19-SKIP-BLACK-CHECK",
            "find": "if isBlackFrame(pixels) { return .rejected(\"black_frame\") }",
            "replace": "// mutant accepted black frame",
        },
        {
            "id": "M19-SKIP-MASK-CHECK",
            "find": "guard maskOk else { return .rejected(\"mask_failed\") }",
            "replace": "// mutant skipped mask check",
        },
    ]
    srcs, fws = _swift_sources_and_frameworks()
    receipt = run_swift_mutation_suite(
        milestone="M19",
        sources=srcs,
        target_source=win_src,
        mutants=mutants,
        run_assertions=_run_capture_assertions,
        frameworks=fws,
        threshold=80.0,
    )
    assert receipt["passed"] is True, receipt
    assert float(receipt["score"]) >= 80.0
    for row in receipt["ledger"]:  # type: ignore[union-attr]
        if str(row["id"]).startswith("M19-CRITICAL"):
            assert row["status"] == "KILLED", row


def test_m27_positive_stop_barrier_global_key_and_agent_tag_filter() -> None:
    """Positive: StopBarrier integrates with CuKillSwitch and Swift stop listener ignores tagged agent events."""
    from tools.computer_use import killswitch as ks_mod

    assert hasattr(ks_mod, "StopBarrier")
    ks = ks_mod.CuKillSwitch()
    assert hasattr(ks, "trip_global_stop")
    assert hasattr(ks, "admit_queued_command")
    assert hasattr(ks, "disarm")

    # Tagged agent events (0x53594E50) must not trip human stop
    assert ks.admit_queued_command(command_epoch=0) is True
    barrier = ks.trip_global_stop(reason="global_hotkey", held_count=2, pending_count=3, stop_ns=123456)
    assert isinstance(barrier, ks_mod.StopBarrier)
    assert barrier.epoch == 1
    assert barrier.stop_ns == 123456
    assert barrier.held_count == 0
    assert barrier.pending_count == 0
    assert ks.check_state() == "CU_E007_KILLSWITCH_TRIPPED"
    with pytest.raises(FrozenInstanceError):
        barrier.epoch = 9  # type: ignore[misc]

    if sys.platform == "darwin":
        srcs, fws = _swift_sources_and_frameworks()
        with tempfile.TemporaryDirectory() as tmp:
            bin_path = Path(tmp) / "LiveHelper_stop"
            ok, err = compile_swift_sources(srcs, bin_path, frameworks=fws)
            assert ok, err
            proc = subprocess.run([str(bin_path), "--self-test-stop"], capture_output=True, text=True, timeout=15, shell=False, check=False)  # nosec B603
            assert proc.returncode == 0, proc.stderr
            data = json.loads(proc.stdout)
            assert data["agent_tag_ignored"] is True
            assert data["human_stop_tripped"] is True
            assert data["event_tap_denied_reported"] is True
            assert data["drag_released_on_stop"] is True
            assert data["late_token_blocked"] is True
            assert data["disarmed_after_stop"] is True


def test_m27_negative_rejects_queued_and_late_commands_after_stop() -> None:
    """Negative: queued commands and late tokens after stop epoch are unconditionally rejected."""
    from tools.computer_use import killswitch as ks_mod

    ks = ks_mod.CuKillSwitch()
    ks.trip_global_stop(reason="hotkey_during_drag", held_count=1, pending_count=2, stop_ns=500)
    assert ks.admit_queued_command(command_epoch=0) is False
    assert ks.admit_queued_command(command_epoch=1) is False
    assert ks.admit_queued_command(command_epoch=99) is False
    assert ks.is_disarmed is True


def test_m27_boundary_monotonic_epoch_and_reset_preserves_barrier_epoch() -> None:
    """Boundary: multiple stops increment epoch monotonically; reset clears latch without rolling back epoch."""
    from tools.computer_use import killswitch as ks_mod

    ks = ks_mod.CuKillSwitch()
    b1 = ks.trip_global_stop(reason="s1", stop_ns=10)
    b2 = ks.trip_global_stop(reason="s2", stop_ns=20)
    assert b2.epoch == b1.epoch + 1
    assert b2.stop_ns == 20
    ks.reset()
    assert ks.check_state() is None
    assert ks.admit_queued_command(command_epoch=b1.epoch) is False
    assert ks.admit_queued_command(command_epoch=b2.epoch) is True


def test_m27_resilience_disarm_and_stop_barrier_snapshot() -> None:
    """Resilience: disarm releases callback hook cleanly and last_stop_barrier stays readable after stop."""
    from tools.computer_use import killswitch as ks_mod

    released = {"n": 0}
    ks = ks_mod.CuKillSwitch()
    ks.trip_global_stop(reason="lock", release_fn=lambda: released.__setitem__("n", released["n"] + 1), held_count=3, stop_ns=99)
    assert released["n"] == 1
    assert ks.last_stop_barrier is not None
    assert ks.last_stop_barrier.held_count == 0
    ks.disarm()
    assert ks.is_disarmed is True


def test_m30_native_live_panel_nonactivating_capture_exclusion_and_swift_mutation() -> None:
    """M30 Mandatory Native Gate: compiles LivePanel.swift, checks capture exclusion & focus return, kills Swift mutants >=80%."""
    panel_src = MAC_DIR / "LivePanel.swift"
    assert panel_src.is_file(), f"Missing Swift panel module: {panel_src}"
    if sys.platform != "darwin":
        pytest.skip("Native macOS Swift gate requires darwin")

    def _run_panel_assertions(binary: Path) -> Tuple[bool, str]:
        proc = subprocess.run(  # nosec B603
            [str(binary), "--self-test-panel"],
            capture_output=True,
            text=True,
            timeout=15,
            shell=False,
            check=False,
        )
        if proc.returncode != 0:
            return False, proc.stderr or f"rc={proc.returncode}"
        try:
            data = json.loads(proc.stdout)
        except ValueError as exc:
            return False, f"invalid_json:{exc}"
        for key in (
            "hidden_in_capture",
            "nonactivating_panel",
            "focus_not_stolen",
            "focus_returned_after_input",
            "click_through_toggled",
            "ghost_pointer_visible",
            "human_takeover_hides_pointer",
            "reduced_motion_respected",
            "stale_command_cleared_on_teardown",
        ):
            if data.get(key) is not True:
                return False, f"failed:{key}={data.get(key)}"
        return True, "ok"

    mutants = [
        {
            "id": "M30-CRITICAL-ALLOW-PANEL-CAPTURE",
            "find": "var hiddenInCapture: Bool = true",
            "replace": "var hiddenInCapture: Bool = false",
        },
        {
            "id": "M30-CRITICAL-STEAL-FOCUS",
            "find": "let nonActivating: Bool = true",
            "replace": "let nonActivating: Bool = false",
        },
        {
            "id": "M30-SKIP-FOCUS-RETURN",
            "find": "focusOwner = previousFocusOwner",
            "replace": "// mutant forgot to give back keys",
        },
        {
            "id": "M30-KEEP-POINTER-ON-TAKEOVER",
            "find": "pointerVisible = false",
            "replace": "pointerVisible = true",
        },
        {
            "id": "M30-RETAIN-STALE-COMMAND",
            "find": "pendingActionLabel = \"\"",
            "replace": "// mutant retained stale command on teardown",
        },
    ]
    srcs, fws = _swift_sources_and_frameworks()
    receipt = run_swift_mutation_suite(
        milestone="M30",
        sources=srcs,
        target_source=panel_src,
        mutants=mutants,
        run_assertions=_run_panel_assertions,
        frameworks=fws,
        threshold=80.0,
    )
    assert receipt["passed"] is True, receipt
    assert float(receipt["score"]) >= 80.0
    for row in receipt["ledger"]:  # type: ignore[union-attr]
        if str(row["id"]).startswith("M30-CRITICAL"):
            assert row["status"] == "KILLED", row


def _write_hub_swift_receipt(milestone: str, target_source: Path, mutants: List[Dict[str, str]], run_assertions: Callable[[Path], Tuple[bool, str]]) -> Dict[str, object]:
    srcs, fws = _swift_sources_and_frameworks()
    HUB_RECEIPTS_DIR.mkdir(parents=True, exist_ok=True)
    orig_text = target_source.read_text(encoding="utf-8")
    ledger: List[Dict[str, object]] = []
    killed = 0
    for mut in mutants:
        find_s, repl_s = mut["find"], mut["replace"]
        assert find_s in orig_text, f"Mutant anchor missing for {mut['id']}: {find_s}"
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            mut_srcs: List[Path] = []
            for src in srcs:
                dst = td_path / src.name
                text = src.read_text(encoding="utf-8")
                if src.resolve() == target_source.resolve():
                    text = text.replace(find_s, repl_s, 1)
                dst.write_text(text, encoding="utf-8")
                mut_srcs.append(dst)
            bin_path = td_path / f"LiveHelper_{mut['id']}"
            ok_c, err_c = compile_swift_sources(mut_srcs, bin_path, frameworks=fws)
            if not ok_c:
                ledger.append({"id": mut["id"], "status": "INVALID", "reason": err_c[:200]})
                continue
            ok_a, reason = run_assertions(bin_path)
            if ok_a:
                ledger.append({"id": mut["id"], "status": "SURVIVED", "reason": reason})
            else:
                killed += 1
                ledger.append({"id": mut["id"], "status": "KILLED", "reason": reason})
    applicable = sum(1 for r in ledger if r["status"] in ("KILLED", "SURVIVED"))
    score = round((killed / applicable) * 100.0, 2) if applicable else 0.0
    receipt: Dict[str, object] = {
        "milestone": milestone,
        "target_file": str(target_source.relative_to(REPO_ROOT)),
        "target_hash": _sha256_file(target_source),
        "applicable": applicable,
        "killed": killed,
        "score": score,
        "threshold": 80.0,
        "passed": applicable > 0 and score >= 80.0,
        "ledger": ledger,
    }
    (HUB_RECEIPTS_DIR / f"{milestone}.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
    return receipt


def _probe_m42_binary(bin_path: Path) -> Tuple[bool, str]:
    mc = _load_channel()
    digest = _sha256_file(bin_path)
    with mc.MacChannel(binary_path=bin_path, expected_sha256=digest, run_id="m42-run") as ch:
        # Positive: isolated fixture returns pid, window_id, revision, masks secrets, flags duplicate labels
        pos = ch.request("observe_ax", {
            "grant_active": True, "fixture_mode": True, "production": False,
            "pid": 500, "process_start": 1111, "window_id": "win-f1",
            "controls": [
                {"role": "AXButton", "label": "Save", "parent": "Bar", "value": "", "enabled": True},
                {"role": "AXButton", "label": "Save", "parent": "Sheet", "value": "", "enabled": True},
                {"role": "AXSecureTextField", "label": "Password", "parent": "Form", "value": "TOP_SECRET", "enabled": True},
            ],
        })
        if pos.get("ok") is not True or pos.get("pid") != 500 or pos.get("window_id") != "win-f1":
            return False, f"pos_bad:{pos}"
        if int(pos.get("revision", 0)) < 1 or pos.get("production_evidence") is not False:
            return False, f"pos_rev_or_prod:{pos}"
        if "TOP_SECRET" in json.dumps(pos):
            return False, "secret_leaked"
        if not pos.get("ambiguous_labels"):
            return False, f"dup_label_missing:{pos}"
        # Negative: missing grant, self_test source, fabricated tree with production=True
        no_grant = ch.request("observe_ax", {
            "grant_active": False, "fixture_mode": True, "production": False,
            "pid": 500, "process_start": 1111, "window_id": "win-f1",
        })
        if no_grant.get("ok") is not False or no_grant.get("error") != "ax_grant_required":
            return False, f"no_grant_accepted:{no_grant}"
        st_rej = ch.request("observe_ax", {
            "grant_active": True, "source": "self_test",
            "pid": 500, "process_start": 1111, "window_id": "win-f1",
        })
        if st_rej.get("ok") is not False or st_rej.get("error") != "self_test_rejected":
            return False, f"self_test_accepted:{st_rej}"
        fab_rej = ch.request("observe_ax", {
            "grant_active": True, "production": True, "fixture_mode": False,
            "pid": 500, "process_start": 1111, "window_id": "win-f1",
            "controls": [{"role": "AXButton", "label": "Fake", "parent": "Root", "value": "", "enabled": True}],
        })
        if fab_rej.get("ok") is not False or fab_rej.get("error") != "fabricated_tree_rejected":
            return False, f"fabricated_accepted:{fab_rej}"
        # Boundary: invalid pid / empty window_id / pid reuse
        bad_pid = ch.request("observe_ax", {
            "grant_active": True, "fixture_mode": True, "production": False,
            "pid": 0, "process_start": 1111, "window_id": "win-f1",
        })
        if bad_pid.get("ok") is not False:
            return False, f"bad_pid_accepted:{bad_pid}"
        reuse = ch.request("observe_ax", {
            "grant_active": True, "fixture_mode": True, "production": False,
            "pid": 500, "process_start": 9999, "window_id": "win-f1",
            "controls": [{"role": "AXButton", "label": "Save", "parent": "Bar", "value": "", "enabled": True}],
        })
        if reuse.get("identity_changed") is not True:
            return False, f"pid_reuse_not_flagged:{reuse}"
    return True, "ok"


@pytest.mark.skipif(sys.platform != "darwin", reason="macOS Swift helper test")
def test_m42_positive_negative_boundary_resilience_observe_ax_envelope(tmp_path: Path) -> None:
    """M42: handleHelperEnvelope routes observe_ax to AXSession and rejects fabricated/self-test evidence."""
    helper_src = MAC_DIR / "LiveHelper.swift"
    srcs, fws = _swift_sources_and_frameworks()
    bin_path = tmp_path / "LiveHelper_m42"
    ok_c, err_c = compile_swift_sources(srcs, bin_path, frameworks=fws)
    assert ok_c, f"swiftc failed: {err_c}"
    ok, reason = _probe_m42_binary(bin_path)
    assert ok, reason

    # Resilience: real Swift mutation suite over LiveHelper observe_ax guards
    mutants = [
        {"id": "M42-SKIP-GRANT-CHECK", "find": "guard msg[\"grant_active\"] as? Bool == true else {", "replace": "guard true || (msg[\"grant_active\"] as? Bool == true) else {"},
        {"id": "M42-ALLOW-SELFTEST", "find": "if (msg[\"source\"] as? String) == \"self_test\" {", "replace": "if false && ((msg[\"source\"] as? String) == \"self_test\") {"},
        {"id": "M42-ALLOW-FABRICATED-PROD", "find": "if isProd && msg[\"controls\"] != nil {", "replace": "if false && isProd && msg[\"controls\"] != nil {"},
        {"id": "M42-ALLOW-BAD-PID", "find": "guard pid > 0, !windowId.isEmpty else {", "replace": "guard pid >= 0, !windowId.isEmpty else {"},
        {"id": "M42-DROP-PROD-FLAG", "find": "if !isProd && (msg[\"fixture_mode\"] as? Bool == true) {", "replace": "if false && (msg[\"fixture_mode\"] as? Bool == true) {"},
    ]
    receipt = _write_hub_swift_receipt("M42", helper_src, mutants, _probe_m42_binary)
    assert receipt["passed"] is True, receipt
    assert float(receipt["score"]) >= 80.0


def _probe_m43_binary(bin_path: Path) -> Tuple[bool, str]:
    mc = _load_channel()
    digest = _sha256_file(bin_path)
    with mc.MacChannel(binary_path=bin_path, expected_sha256=digest, run_id="m43-run") as ch:
        # Positive: first frame accepted as base, second with flipped tile reports changed_tiles and <=2 buffers
        f1 = ch.request("latest_frame", {
            "grant_active": True, "fixture_mode": True, "window_id": 101,
            "excluded_window_ids": [202], "grant_expires_ns": 900000,
            "width": 64, "height": 32, "scale": 2.0, "display_id": "D1",
            "captured_ns": 1000, "now_ns": 1000, "mask_ok": True, "occluded": False,
            "pixel_seed": 40, "flip_tile1": False,
        })
        if f1.get("ok") is not True or f1.get("window_id") != 101 or int(f1.get("frame_id", 0)) < 1:
            return False, f"f1_bad:{f1}"
        if int(f1.get("buffer_count", 99)) > 2:
            return False, f"buffer_unbounded:{f1}"
        f2 = ch.request("latest_frame", {
            "grant_active": True, "fixture_mode": True, "window_id": 101,
            "excluded_window_ids": [202], "grant_expires_ns": 900000,
            "width": 64, "height": 32, "scale": 2.0, "display_id": "D1",
            "captured_ns": 2000, "now_ns": 2000, "mask_ok": True, "occluded": False,
            "pixel_seed": 40, "flip_tile1": True,
        })
        if f2.get("ok") is not True or f2.get("changed_tiles") != [1] or int(f2.get("frame_id", 0)) <= int(f1.get("frame_id", 0)):
            return False, f"f2_delta_bad:{f2}"
        # Negative: grant revoked, full_display substitution, excluded window, mask_ok=false, occluded
        for bad, err in (
            ({"grant_active": False, "fixture_mode": True, "window_id": 101}, "capture_grant_required"),
            ({"grant_active": True, "fixture_mode": True, "window_id": 101, "full_display": True}, "full_display_forbidden"),
            ({"grant_active": True, "fixture_mode": True, "window_id": 202, "excluded_window_ids": [202], "captured_ns": 3000, "now_ns": 3000, "mask_ok": True, "occluded": False, "pixel_seed": 40}, "excluded_window"),
            ({"grant_active": True, "fixture_mode": True, "window_id": 101, "captured_ns": 3000, "now_ns": 3000, "mask_ok": False, "occluded": False, "pixel_seed": 40}, "mask_failed"),
        ):
            res = ch.request("latest_frame", bad)
            if res.get("ok") is not False or res.get("error") != err:
                return False, f"neg_bad:{err}:{res}"
        # Boundary: clock drift rejected
        drift = ch.request("latest_frame", {
            "grant_active": True, "fixture_mode": True, "window_id": 101,
            "captured_ns": 999999999, "now_ns": 4000, "mask_ok": True, "occluded": False, "pixel_seed": 40,
        })
        if drift.get("ok") is not False or drift.get("error") != "clock_drift_rejected":
            return False, f"drift_accepted:{drift}"
    return True, "ok"


@pytest.mark.skipif(sys.platform != "darwin", reason="macOS Swift helper test")
def test_m43_positive_negative_boundary_resilience_latest_frame_envelope(tmp_path: Path) -> None:
    """M43: handleHelperEnvelope routes latest_frame to WindowCaptureSession with freshness and scope guards."""
    helper_src = MAC_DIR / "LiveHelper.swift"
    srcs, fws = _swift_sources_and_frameworks()
    bin_path = tmp_path / "LiveHelper_m43"
    ok_c, err_c = compile_swift_sources(srcs, bin_path, frameworks=fws)
    assert ok_c, f"swiftc failed: {err_c}"
    ok, reason = _probe_m43_binary(bin_path)
    assert ok, reason

    mutants = [
        {"id": "M43-SKIP-CAPTURE-GRANT", "find": "guard (msg[\"grant_active\"] as? Bool) == true else {", "replace": "guard true || ((msg[\"grant_active\"] as? Bool) == true) else {"},
        {"id": "M43-ALLOW-FULL-DISPLAY", "find": "if (msg[\"full_display\"] as? Bool) == true {", "replace": "if false && ((msg[\"full_display\"] as? Bool) == true) {"},
        {"id": "M43-SKIP-CLOCK-DRIFT", "find": "if capturedNs > nowNs &+ 5_000_000 {", "replace": "if false && (capturedNs > nowNs &+ 5_000_000) {"},
        {"id": "M43-DROP-WINDOW-ID", "find": "\"window_id\": Int(capture.authorizedWindowId),", "replace": "\"window_id\": 0,"},
        {"id": "M43-FORCE-FRAME-ZERO", "find": "\"frame_id\": stamp.frameId,", "replace": "\"frame_id\": 0,"},
    ]
    receipt = _write_hub_swift_receipt("M43", helper_src, mutants, _probe_m43_binary)
    assert receipt["passed"] is True, receipt
    assert float(receipt["score"]) >= 80.0


def _probe_m44_binary(bin_path: Path) -> Tuple[bool, str]:
    mc = _load_channel()
    digest = _sha256_file(bin_path)
    with mc.MacChannel(binary_path=bin_path, expected_sha256=digest, run_id="m44-run") as ch:
        # Positive: guarded fixture action dispatches once, returns acknowledged=True and verified=False (ACK alone != verified)
        pos = ch.request("action", {
            "action_grant_active": True, "fixture_mode": True,
            "action_id": "act-m44-1", "verb": "type_unicode", "target_hash": "th-1",
            "x": 100.0, "y": 120.0, "text": "Xin chào thế giới",
            "focus_ok": True, "binding_ok": True, "geometry_ok": True, "visible": True, "hit_test_ok": True, "in_scope": True,
        })
        if pos.get("ok") is not True or pos.get("acknowledged") is not True or pos.get("verified") is not False:
            return False, f"pos_bad:{pos}"
        # Negative: duplicate action_id rejected (at-most-one effect); focus/binding/geometry/grant failures rejected
        dup = ch.request("action", {
            "action_grant_active": True, "fixture_mode": True,
            "action_id": "act-m44-1", "verb": "click", "target_hash": "th-1",
            "x": 100.0, "y": 120.0,
            "focus_ok": True, "binding_ok": True, "geometry_ok": True, "visible": True, "hit_test_ok": True, "in_scope": True,
        })
        if dup.get("ok") is not False or dup.get("error") != "action_rejected_or_duplicate":
            return False, f"dup_accepted:{dup}"
        no_grant = ch.request("action", {
            "action_grant_active": False, "fixture_mode": True,
            "action_id": "act-m44-ng", "verb": "click", "target_hash": "th-1",
        })
        if no_grant.get("ok") is not False or no_grant.get("error") != "action_grant_required":
            return False, f"no_grant_accepted:{no_grant}"
        focus_lost = ch.request("action", {
            "action_grant_active": True, "fixture_mode": True,
            "action_id": "act-m44-fl", "verb": "drag", "target_hash": "th-1",
            "x": 10.0, "y": 20.0, "hold_mouse": True,
            "focus_ok": False, "binding_ok": True, "geometry_ok": True, "visible": True, "hit_test_ok": True, "in_scope": True,
        })
        if focus_lost.get("ok") is not False or focus_lost.get("error") != "pre_write_check_failed" or focus_lost.get("held_count") != 0:
            return False, f"focus_lost_accepted:{focus_lost}"
        # Boundary: drag with hold_mouse interrupted releases held inputs on next failure / stop
        drag_ok = ch.request("action", {
            "action_grant_active": True, "fixture_mode": True,
            "action_id": "act-m44-drag", "verb": "drag", "target_hash": "th-2",
            "x": 50.0, "y": 50.0, "hold_mouse": True,
            "focus_ok": True, "binding_ok": True, "geometry_ok": True, "visible": True, "hit_test_ok": True, "in_scope": True,
        })
        if drag_ok.get("ok") is not True or drag_ok.get("held_count") != 1:
            return False, f"drag_ok_bad:{drag_ok}"
        geom_bad = ch.request("action", {
            "action_grant_active": True, "fixture_mode": True,
            "action_id": "act-m44-gb", "verb": "click", "target_hash": "th-2",
            "focus_ok": True, "binding_ok": True, "geometry_ok": False, "visible": True, "hit_test_ok": True, "in_scope": True,
        })
        if geom_bad.get("ok") is not False or geom_bad.get("held_count") != 0:
            return False, f"geom_release_failed:{geom_bad}"
        stop_res = ch.send_priority_stop(reason="m44_stop")
        if stop_res.get("ok") is not True:
            return False, f"stop_failed:{stop_res}"
        after_stop = ch.request("action", {
            "action_grant_active": True, "fixture_mode": True,
            "action_id": "act-m44-after-stop", "verb": "click", "target_hash": "th-3",
            "focus_ok": True, "binding_ok": True, "geometry_ok": True, "visible": True, "hit_test_ok": True, "in_scope": True,
        })
        if after_stop.get("ok") is not False:
            return False, f"action_after_stop_accepted:{after_stop}"
    return True, "ok"


@pytest.mark.skipif(sys.platform != "darwin", reason="macOS Swift helper test")
def test_m44_positive_negative_boundary_resilience_action_envelope(tmp_path: Path) -> None:
    """M44: handleHelperEnvelope routes action with pre-write rechecks, at-most-one effect, and verified=False on ACK alone."""
    helper_src = MAC_DIR / "LiveHelper.swift"
    srcs, fws = _swift_sources_and_frameworks()
    bin_path = tmp_path / "LiveHelper_m44"
    ok_c, err_c = compile_swift_sources(srcs, bin_path, frameworks=fws)
    assert ok_c, f"swiftc failed: {err_c}"
    ok, reason = _probe_m44_binary(bin_path)
    assert ok, reason

    mutants = [
        {"id": "M44-SKIP-ACTION-GRANT", "find": "guard (msg[\"action_grant_active\"] as? Bool) == true else {", "replace": "guard true || ((msg[\"action_grant_active\"] as? Bool) == true) else {"},
        {"id": "M44-FAKE-VERIFIED-ON-ACK", "find": "res[\"verified\"] = false", "replace": "res[\"verified\"] = true"},
        {"id": "M44-SKIP-PREWRITE-CHECKS", "find": "guard focusOk && bindingOk && geometryOk else {", "replace": "guard true || (focusOk && bindingOk && geometryOk) else {"},
        {"id": "M44-SKIP-LETGO-ON-FAIL", "find": "guard focusOk && bindingOk && geometryOk else {\n            state.handsController.letGo()", "replace": "guard focusOk && bindingOk && geometryOk else {\n            // mutant forgot letGo"},
        {"id": "M44-ALLOW-STOPPED-ACTION", "find": "if state.isStopped() {", "replace": "if false && state.isStopped() {"},
    ]
    receipt = _write_hub_swift_receipt("M44", helper_src, mutants, _probe_m44_binary)
    assert receipt["passed"] is True, receipt
    assert float(receipt["score"]) >= 80.0


def _probe_m45_binary(bin_path: Path) -> Tuple[bool, str]:
    mc = _load_channel()
    digest = _sha256_file(bin_path)
    with mc.MacChannel(binary_path=bin_path, expected_sha256=digest, run_id="m45-run") as ch:
        # Positive: authorized Studio owner updates panel cleanly without stealing focus or enabling capture
        p_ok = ch.request("panel", {
            "owner": "studio", "panel_grant_active": True, "headless": False,
            "panel_action": "update", "label": "Click Save", "show_pointer": True,
        })
        if p_ok.get("ok") is not True or p_ok.get("hidden_in_capture") is not True or p_ok.get("pointer_visible") is not True:
            return False, f"panel_pos_bad:{p_ok}"
        # Negative: CLI/MCP headless default or non-studio owner denied panel control
        p_cli = ch.request("panel", {"owner": "cli", "panel_grant_active": True, "headless": True, "panel_action": "update"})
        if p_cli.get("ok") is not False or p_cli.get("error") != "panel_owner_denied":
            return False, f"cli_panel_allowed:{p_cli}"
        p_ng = ch.request("panel", {"owner": "studio", "panel_grant_active": False, "headless": False, "panel_action": "update"})
        if p_ng.get("ok") is not False or p_ng.get("error") != "panel_grant_required":
            return False, f"no_grant_panel_allowed:{p_ng}"
        # Boundary: hold drag then send global stop; StopReceipt returns epoch, pending=0, held_count=0, clears panel
        drag = ch.request("action", {
            "action_grant_active": True, "fixture_mode": True,
            "action_id": "m45-drag", "verb": "drag", "target_hash": "th",
            "x": 10.0, "y": 20.0, "hold_mouse": True,
            "focus_ok": True, "binding_ok": True, "geometry_ok": True, "visible": True, "hit_test_ok": True, "in_scope": True,
        })
        if drag.get("held_count") != 1:
            return False, f"drag_setup_bad:{drag}"
        stop_r = ch.send_priority_stop(reason="global_esc")
        if stop_r.get("ok") is not True or stop_r.get("stopped") is not True or stop_r.get("pending") != 0 or stop_r.get("held_count") != 0 or stop_r.get("panel_cleared") is not True:
            return False, f"stop_receipt_bad:{stop_r}"
        # Late command after stop rejected
        late = ch.request("panel", {"owner": "studio", "panel_grant_active": True, "headless": False, "panel_action": "update"})
        if late.get("ok") is not False or late.get("error") != "stopped":
            return False, f"late_panel_accepted:{late}"
    return True, "ok"


@pytest.mark.skipif(sys.platform != "darwin", reason="macOS Swift helper test")
def test_m45_positive_negative_boundary_resilience_panel_and_stop_barrier(tmp_path: Path) -> None:
    """M45: panel ownership enforced, CLI/MCP stay headless, and stop tears down panel/capture/held inputs."""
    helper_src = MAC_DIR / "LiveHelper.swift"
    srcs, fws = _swift_sources_and_frameworks()
    bin_path = tmp_path / "LiveHelper_m45"
    ok_c, err_c = compile_swift_sources(srcs, bin_path, frameworks=fws)
    assert ok_c, f"swiftc failed: {err_c}"
    ok, reason = _probe_m45_binary(bin_path)
    assert ok, reason

    mutants = [
        {"id": "M45-ALLOW-NON-STUDIO-PANEL", "find": "guard owner == \"studio\", !headless else {", "replace": "guard true || (owner == \"studio\" && !headless) else {"},
        {"id": "M45-SKIP-PANEL-GRANT", "find": "guard (msg[\"panel_grant_active\"] as? Bool) == true else {", "replace": "guard true || ((msg[\"panel_grant_active\"] as? Bool) == true) else {"},
        {"id": "M45-SKIP-PANEL-TEARDOWN-ON-STOP", "find": "state.panelController.teardown()", "replace": "// mutant skipped teardown"},
        {"id": "M45-DROP-PENDING-ZERO", "find": "\"pending\": 0,", "replace": "\"pending\": 1,"},
        {"id": "M45-ALLOW-PANEL-AFTER-STOP", "find": "if state.isStopped() {\n            return [\"ok\": false, \"version\": protocolVersion, \"run_id\": runId, \"epoch\": epoch, \"sequence\": seq, \"operation\": op, \"request_id\": reqId, \"error\": \"stopped\"]", "replace": "if false && state.isStopped() {\n            return [\"ok\": false, \"version\": protocolVersion, \"run_id\": runId, \"epoch\": epoch, \"sequence\": seq, \"operation\": op, \"request_id\": reqId, \"error\": \"stopped\"]"},
    ]
    receipt = _write_hub_swift_receipt("M45", helper_src, mutants, _probe_m45_binary)
    assert receipt["passed"] is True, receipt
    assert float(receipt["score"]) >= 80.0
