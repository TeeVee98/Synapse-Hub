# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
"""Verified replay, tamper rejection and output containment."""
import hashlib
import json
from pathlib import Path
import zipfile

import pytest

from tools.computer_use.evidence_collector import CuEvidenceCollector


@pytest.fixture
def audit(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    collector = CuEvidenceCollector(output_dir=Path("ev"))

    def add(action, target, value="", mode="drive", ok=True, **metadata):
        collector.record_action(action_id=str(len(collector.receipts)), action=action, selector=target,
                                value=value, mode=mode, surface="playwright", ok=ok, latency_ms=1,
                                replay={"value": value, **metadata})
    add("goto", "https://example.com/")
    return collector, add


def make_trace(url="https://example.com/"):
    path = Path("ev/trace.zip")
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("trace.trace", json.dumps({"type": "before", "method": "goto", "params": {"url": url}}))
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_positive_trace_and_repeated_assertions(audit):
    from tools.computer_use.session_export import export_session

    collector, add = audit
    add("assert_url", "example.com")
    add("assert_text", "body", 'Saved "one"')
    add("assert_text", "body", "Saved two")
    digest = make_trace()
    for ext, lang in (("ts", "playwright-ts"), ("py", "playwright-python")):
        res = export_session(collector, {"out": ext, "target": lang}, digest)
        assert res["ok"] and res["source"] == "trace.zip"
        assert res["assertions"] == 3
        code = "".join(p.read_text() for p in Path(ext).rglob("*." + ext))
        assert "Saved two" in code and "one" in code and "example.com" in code
        assert code.count("Saved") == 2


def test_negative_corrupt_or_inconsistent_trace(audit):
    from tools.computer_use.session_export import export_session

    collector, add = audit
    add("assert_url", "example.com")
    with pytest.raises((OSError, ValueError)):
        export_session(collector, {"out": "missing"}, "abc")
    digest = make_trace("https://other.test/")
    for invalid in ("wrong", digest, ""):
        with pytest.raises(ValueError):
            export_session(collector, {"out": "wrong"}, invalid)
    add("click", "#ok")
    with pytest.raises(ValueError):
        export_session(collector, {"out": "mismatch"}, make_trace())


def test_boundary_unverified_or_tampered_events(audit):
    from tools.computer_use.session_export import export_session

    collector, add = audit
    for mode in ["dry-run", "read-only"]:
        add("assert_text", "body", "ok", mode=mode)
        with pytest.raises(ValueError):
            export_session(collector, {"out": "bad"}, None)
    add("assert_text", "body", "ok", ok=False)
    with pytest.raises(ValueError):
        export_session(collector, {"out": "bad"}, None)
    collector.stream_file.write_text("{}")
    assert not collector.verify_chain()
    with pytest.raises(ValueError):
        export_session(collector, {"out": "bad"}, None)


def test_cli_resilience_output_guards_and_refs(audit, tmp_path):
    from tools.computer_use.session_export import export_session

    collector, add = audit
    add("click", "@f1:e2", locator={"frames": ["#child"], "selector": "[data-testid=save]"})
    add("assert_text", "body", "Saved")
    Path("outside").symlink_to(tmp_path.parent, target_is_directory=True)
    for out in ("", None, "../bad", "outside/bad", ".", 1):
        with pytest.raises(ValueError):
            export_session(collector, {"out": out}, None)
    with pytest.raises(ValueError):
        export_session(collector, {"out": "bad", "target": "wrong"}, None)
    assert export_session(collector, {"out": "good"}, None)["source"] == "events.jsonl"
    with pytest.raises(ValueError):
        export_session(collector, {"out": "good"}, None)
    add("click", "@e2")
    with pytest.raises(ValueError):
        export_session(collector, {"out": "stale"}, None)


def test_output_containment_digest_and_redaction_contract(audit):
    from tools.computer_use.session_export import export_session

    collector, add = audit
    add("assert_url", "example.com")
    digest = make_trace()
    for wrong in ("", "0" * 64):
        with pytest.raises(ValueError, match="integrity"):
            export_session(collector, {"out": "wrong"}, wrong)
    with pytest.raises(ValueError, match="Invalid output"):
        export_session(collector, {"out": "nested/../internal"}, digest)
    add("fill", "#name", "[REDACTED]")
    add("press", "#name", "Enter")
    add("assert_text", "body", "Done")
    report = export_session(collector, {"out": "nested/result"}, None)
    assert report["inputs"] == ["CU_INPUT_3"]
    spec = next(Path("nested/result/tests").glob("*.spec.ts")).read_text()
    assert "CU_INPUT_3" in spec and "[REDACTED]" not in spec
    assert spec.index(".fill(") < spec.index(".press(") < spec.index("Done")
    stream = collector.stream_file
    stream.write_text(stream.read_text().replace("Done", "Tampered"))
    with pytest.raises(ValueError, match="chain"):
        export_session(collector, {"out": "tampered"}, None)
    assert not Path("tampered").exists()


def test_failed_export_before_assertions_does_not_stop_recording(audit):
    from tools.computer_use.session_daemon import WarmBrowserSessionState
    from tools.computer_use.drivers.live_browser_driver import VisiblePlaywrightDriver

    collector, _ = audit
    state = WarmBrowserSessionState(state_file=None, token="")
    state.driver = VisiblePlaywrightDriver(rpc_fn=lambda *_: {"ok": True})
    state.collector = collector
    state.record_trace = True
    assert not state.export_playwright({"out": "premature"})["ok"]
    assert not state.trace_finalized
    assert state.act({"steps": [{"action": "assert_url", "target": "example.com"}]})["ok"]
    assert not state.export_playwright({"out": "../escape"})["ok"]
    assert not state.trace_finalized
    assert state.close_browser()["ok"]
