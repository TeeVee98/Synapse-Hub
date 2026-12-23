# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
"""Security and contract tests for opt-in browser interaction recording (M20)."""
from dataclasses import FrozenInstanceError
import json
from pathlib import Path
import subprocess

import pytest


def test_sanitize_recorded_steps_and_driver_opt_in(tmp_path):
    from tools.computer_use.drivers.live_browser_driver import (
        MAX_RECORDED_STEPS,
        RecordedDraft,
        VisiblePlaywrightDriver,
        sanitize_recorded_steps,
    )

    raw = [
        {"action": "click", "target": "#login-btn", "is_trusted": True},
        {"action": "fill", "target": "#email", "value": "alice@secret.example", "is_trusted": True},
        {"action": "click", "target": "#spoofed", "is_trusted": False},
        {"action": "fill", "target": "input[type='password']", "value": "MyPass123!", "is_trusted": True, "sensitive": True},
    ]
    cleaned = sanitize_recorded_steps(raw)
    assert len(cleaned) == 2
    assert cleaned[0]["action"] == "click" and cleaned[0]["target"] == "#login-btn"
    assert cleaned[1]["action"] == "fill" and cleaned[1]["value"] == "{{INPUT_1}}"
    assert "alice@secret.example" not in json.dumps(cleaned)
    assert "MyPass123!" not in json.dumps(cleaned)
    assert all(step["verified"] is False for step in cleaned)

    # Bound check <= MAX_RECORDED_STEPS
    many = [{"action": "click", "target": f"#b{i}", "is_trusted": True} for i in range(MAX_RECORDED_STEPS + 10)]
    assert len(sanitize_recorded_steps(many)) == MAX_RECORDED_STEPS

    # Mock RPC verifying opt-in gate, stop draft, and discard
    calls = []
    def fake_rpc(method, params):
        calls.append((method, params))
        if method == "record_start":
            if params.get("opt_in") is not True:
                raise ValueError("opt_in required")
            return {"ok": True, "recording": True, "verified": False}
        if method == "record_stop":
            return {"ok": True, "steps": raw, "paused_reason": "sensitive_field", "verified": False}
        if method == "record_discard":
            return {"ok": True, "discarded": True}
        raise ValueError(method)

    driver = VisiblePlaywrightDriver(profile_dir=tmp_path, headless=True, rpc_fn=fake_rpc)
    with pytest.raises(ValueError, match="opt_in"):
        driver.start_recording(opt_in=False)
    assert calls == []

    assert driver.start_recording(opt_in=True)["recording"] is True
    draft = driver.stop_recording()
    assert isinstance(draft, RecordedDraft)
    assert draft.verified is False
    assert draft.paused_reason == "sensitive_field"
    assert "MyPass123!" not in json.dumps(draft.steps)
    with pytest.raises(FrozenInstanceError):
        draft.verified = True  # type: ignore[misc]

    assert driver.discard_recording()["discarded"] is True
    assert [c[0] for c in calls] == ["record_start", "record_stop", "record_discard"]


def test_playwright_bridge_exports_opt_in_record_methods():
    bridge = Path("tools/computer_use/drivers/playwright_bridge.mjs").read_text(encoding="utf-8")
    for token in ("record_start", "record_stop", "record_discard", "isTrusted", "{{INPUT_"):
        assert token in bridge, f"Missing recording guard token {token} in playwright_bridge.mjs"
    # Verify Node syntax validity
    proc = subprocess.run(["node", "--check", "tools/computer_use/drivers/playwright_bridge.mjs"], capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
