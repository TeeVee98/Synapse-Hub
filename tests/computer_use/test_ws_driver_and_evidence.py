# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
"""Unit tests for M8 pure-stdlib RFC 6455 WS sidecar driver and SHA-256 evidence collector."""

from __future__ import annotations

import asyncio
import importlib
from pathlib import Path
import struct
from types import ModuleType
import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
DRIVER_PATH = REPO_ROOT / "tools" / "computer_use" / "drivers" / "freefall_ws_driver.py"
EVIDENCE_PATH = REPO_ROOT / "tools" / "computer_use" / "evidence_collector.py"


def _load_driver() -> ModuleType:
    assert DRIVER_PATH.is_file(), f"Missing module: {DRIVER_PATH}"
    return importlib.import_module("tools.computer_use.drivers.freefall_ws_driver")


def _load_evidence() -> ModuleType:
    assert EVIDENCE_PATH.is_file(), f"Missing module: {EVIDENCE_PATH}"
    return importlib.import_module("tools.computer_use.evidence_collector")


def test_ws_driver_positive_binary_framing_owner_proof_and_evidence(tmp_path: Path) -> None:
    """Positive: >BdI binary framing, HMAC owner proof, private app binding, and hash chain."""
    drv = _load_driver()
    ev_mod = _load_evidence()

    # >BdI binary header encode/decode round-trip
    frame_bytes = drv.encode_media_frame(kind=1, timestamp_s=12.5, stream_id=7, payload=b"\xff\xd8\xff")
    kind, ts, stream_id, payload = drv.decode_media_frame(frame_bytes)
    assert kind == 1
    assert ts == 12.5
    assert stream_id == 7
    assert payload == b"\xff\xd8\xff"
    assert len(frame_bytes) == struct.calcsize(">BdI") + 3

    # Bidirectional HMAC-SHA256 owner proof verification with single-use nonce
    verifier = drv.OwnerProofVerifier(shared_secret=b"ephemeral-session-secret-0123456789")
    nonce = "A" * 32
    app_sig = verifier.sign(drv.OWNER_APP_ROLE, nonce)
    brain_sig = verifier.sign(drv.OWNER_BRAIN_ROLE, nonce)
    assert app_sig != brain_sig
    assert verifier.verify_once(drv.OWNER_APP_ROLE, nonce, app_sig) is True

    # Evidence collector chains SHA-256 hashes and never stores raw secret values
    collector = ev_mod.CuEvidenceCollector(output_dir=tmp_path / "evidence")
    r1 = collector.record_action(
        action_id="act-001",
        action="type",
        selector="input[type='password']",
        value="SuperSecretPwd!99",
        mode="drive",
        surface="playwright",
        ok=True,
        latency_ms=12.3,
    )
    r2 = collector.record_action(
        action_id="act-002",
        action="click",
        selector="button#login",
        value="",
        mode="drive",
        surface="playwright",
        ok=True,
        latency_ms=9.1,
    )
    assert r1.evidence_sha256 != r2.evidence_sha256
    assert "SuperSecretPwd!99" not in r1.redacted_summary
    assert collector.verify_chain() is True
    assert "SuperSecretPwd!99" not in collector.dump_jsonl()


def test_ws_driver_negative_rejects_remote_ws_replay_nonce_and_bad_caps() -> None:
    """Negative: rejects non-loopback WS URL, replayed owner_proof nonce, and missing mask cap."""
    drv = _load_driver()
    contracts = importlib.import_module("tools.computer_use.contracts")

    with pytest.raises(ValueError):
        drv.FreefallWsSidecarDriver(ws_url="ws://evil.example:8765/v1/session")

    verifier = drv.OwnerProofVerifier(shared_secret=b"ephemeral-session-secret-0123456789")
    nonce = "B" * 32
    sig = verifier.sign(drv.OWNER_APP_ROLE, nonce)
    assert verifier.verify_once(drv.OWNER_APP_ROLE, nonce, sig) is True
    # Replayed nonce must be rejected!
    assert verifier.verify_once(drv.OWNER_APP_ROLE, nonce, sig) is False
    # Wrong role signature must fail
    assert verifier.verify_once(drv.OWNER_BRAIN_ROLE, "C" * 32, sig) is False
    # Short/invalid nonce must fail
    assert verifier.verify_once(drv.OWNER_APP_ROLE, "short", sig) is False

    # Missing password mask capability fails closed during dispatch
    bad_caps = contracts.CuSidecarCapabilitiesDTO(
        os_name="macos",
        display_server="quartz",
        supports_private_app=True,
        supports_background_ax=True,
        supports_password_mask=False,
        supports_killswitch=True,
        supports_draw=True,
    )
    driver = drv.FreefallWsSidecarDriver(
        ws_url="ws://127.0.0.1:8765/v1/session",
        capabilities=bad_caps,
    )
    receipt = asyncio.run(driver.dispatch("click", "button#submit", mode="drive"))
    assert receipt.ok is False
    assert receipt.error_code == "CU_E004_PASSWORD_MASK_HOLD"


def test_ws_driver_boundary_rfc6455_roundtrip_private_app_binding_and_dedup(
    tmp_path: Path,
) -> None:
    """Boundary: RFC 6455 frame encode/decode, private app PID+start_time check, action dedup."""
    drv = _load_driver()
    ev_mod = _load_evidence()

    # Pure-stdlib RFC 6455 text/binary frame codec
    raw_frame = drv.build_ws_frame(opcode=0x1, payload=b'{"type":"ping"}', mask_key=b"\x01\x02\x03\x04")
    opcode, decoded = drv.parse_ws_frame(raw_frame)
    assert opcode == 0x1
    assert decoded == b'{"type":"ping"}'

    # Private app PID + start_time mismatch fails with CU_E009_STALE_TARGET
    binding = drv.PrivateAppBinding(pid=1234, start_time_epoch=1700000000.0, bundle_id="com.apple.Safari")
    assert binding.matches(pid=1234, start_time_epoch=1700000000.0) is True
    assert binding.matches(pid=1234, start_time_epoch=1700000999.0) is False
    assert binding.matches(pid=9999, start_time_epoch=1700000000.0) is False

    # Truncated binary media header rejected
    with pytest.raises(ValueError):
        drv.decode_media_frame(b"\x01\x02\x03")

    # Idempotent action_id deduplication in evidence collector
    collector = ev_mod.CuEvidenceCollector(output_dir=tmp_path / "ev_dedup")
    first = collector.record_action(
        action_id="dup-1",
        action="click",
        selector="#ok",
        value="",
        mode="dry-run",
        surface="playwright",
        ok=True,
        latency_ms=1.0,
    )
    second = collector.record_action(
        action_id="dup-1",
        action="click",
        selector="#ok",
        value="",
        mode="dry-run",
        surface="playwright",
        ok=True,
        latency_ms=1.0,
    )
    assert first.evidence_sha256 == second.evidence_sha256
    assert len(collector.receipts) == 1


def test_ws_driver_cli_resilience_offline_dispatch_and_envelope() -> None:
    """Resilience & Contract: JSON envelope strict keys and offline sidecar returns CU_E001."""
    drv = _load_driver()
    env = drv.build_protocol_envelope(
        msg_type="observe",
        msg_id="m-1",
        session_id="s-1",
        data={"max_nodes": 50},
    )
    assert set(env.keys()) == {"type", "id", "session", "ts", "data"}
    assert env["type"] == "observe"

    # Unreachable loopback port returns CU_E001_SIDECAR_UNAVAILABLE cleanly without hanging
    driver = drv.FreefallWsSidecarDriver(
        ws_url="ws://127.0.0.1:59999/v1/session",
        timeout_s=0.3,
    )
    obs = asyncio.run(driver.observe_masked("Safari", max_nodes=10))
    assert obs["error_code"] == "CU_E001_SIDECAR_UNAVAILABLE"

    # Emergency stop closes safely
    asyncio.run(driver.emergency_stop())
    assert driver.stopped is True


def test_evidence_collector_relative_path_no_doubling(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Regression: relative output_dir must resolve cleanly and pass verify_chain()."""
    ev_mod = _load_evidence()
    monkeypatch.chdir(tmp_path)
    rel_dir = Path("rel_ev/nested")
    collector = ev_mod.CuEvidenceCollector(output_dir=rel_dir, session_id="rel-session")
    collector.record_action(
        action_id="rel-1",
        action="click",
        selector="@e1",
        value="",
        mode="drive",
        surface="playwright",
        ok=True,
        latency_ms=4.2,
    )
    expected_file = tmp_path / "rel_ev" / "nested" / "events.jsonl"
    assert expected_file.is_file()
    assert not (expected_file.parent / "rel_ev").exists()
    assert collector.verify_chain() is True

    # Tampered / missing / malformed chain cases must fail closed (False)
    missing_col = ev_mod.CuEvidenceCollector.__new__(ev_mod.CuEvidenceCollector)
    missing_col.stream_file = tmp_path / "does_not_exist.jsonl"
    assert missing_col.verify_chain() is False

    bad_type = tmp_path / "bad_type.jsonl"
    bad_type.write_text('"not-a-dict"\n', encoding="utf-8")
    missing_col.stream_file = bad_type
    assert missing_col.verify_chain() is False

    bad_hash = tmp_path / "bad_hash.jsonl"
    bad_hash.write_text('{"prev_hash":"0","event_hash":"short"}\n', encoding="utf-8")
    missing_col.stream_file = bad_hash
    assert missing_col.verify_chain() is False

    bad_prev = tmp_path / "bad_prev.jsonl"
    h1 = "a" * 64
    h2 = "b" * 64
    bad_prev.write_text(
        f'{{"prev_hash":"{"0"*64}","event_hash":"{h1}"}}\n'
        f'{{"prev_hash":"{"c"*64}","event_hash":"{h2}"}}\n',
        encoding="utf-8",
    )
    missing_col.stream_file = bad_prev
    assert missing_col.verify_chain() is False
