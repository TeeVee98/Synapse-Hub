# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
"""Live browser contract on isolated loopback fixtures using optional local Playwright."""
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import shutil
import threading
import zipfile

import pytest

from tools.mcp.mcp_cu_tools import dispatch_cu_mcp_tool


@pytest.fixture()
def browser(tmp_path, monkeypatch):
    if not (shutil.which("playwright") or os.getenv("SYNAPSE_PLAYWRIGHT_PATH")
            or Path("node_modules/playwright").exists()):
        pytest.skip("Optional Playwright not installed")
    monkeypatch.chdir(tmp_path)
    site = tmp_path / "site"
    site.mkdir()
    (site / "index.html").write_text("""
    <button id="ask" onclick="result.textContent=prompt('Question')">Ask</button>
    <output id="result"></output><input type="file" id="upload" onchange="result.textContent=this.files[0].name">
    <a href="/sample.txt" download>Download</a>
    <div id="source" draggable="true" ondragstart="event.dataTransfer.setData('text/plain','ok')">Grab</div>
    <div id="dest" ondragover="event.preventDefault()" ondrop="result.textContent='Dropped'">Drop</div>
    <iframe id="shop" src="/frame.html"></iframe>
    <div id="host"></div><script>
    host.attachShadow({mode:'open'}).innerHTML='<button data-testid="save">Save</button>';
    </script><div style="height:2000px"></div><button id="last">Last</button>""")
    (site / "sample.txt").write_text("sample")
    (site / "frame.html").write_text("""
    <div id="host"></div><script>
    const root=host.attachShadow({mode:'open'});
    root.innerHTML='<button data-testid="buy">Buy</button>';
    root.querySelector('button').onclick=async()=>{
      const response=await fetch('/api/checkout?token=private-marker',{method:'POST'});
      if (response.status===500) parent.document.querySelector('#result').textContent='Checkout failed';
    };</script>""")
    (site / "auth.html").write_text('<input type="password" value="private-marker"><button>Login</button>')
    http = ThreadingHTTPServer(("127.0.0.1", 0), partial(SimpleHTTPRequestHandler, directory=str(site)))
    thread = threading.Thread(target=http.serve_forever, daemon=True)
    thread.start()
    url = f"http://127.0.0.1:{http.server_port}/"

    def call(name, **params):
        return json.loads(dispatch_cu_mcp_tool("synapse_cu_browser_" + name, params))

    def act(*actions):
        return call("act", steps=[dict(action=a, target=t, value=v) for a, t, v in actions])

    try:
        assert call("open", url=url, headless=True, record_trace=True, evidence_dir="ev")["ok"]
        yield call, act, url
    finally:
        call("close")
        http.shutdown()
        thread.join(timeout=3)
        http.server_close()


def test_positive_shadow_frame_network_trace_export(browser):
    call, act, _ = browser
    obs = call("observe")
    refs = {e["test_id"]: e for e in obs["elements"]}
    assert refs["save"]["ref"].startswith("@e")
    assert refs["buy"]["ref"] == "@f1:e1"
    assert refs["buy"]["role"] == "button"
    assert "placeholder" in refs["buy"]
    result = act(("mock_route", "**/api/checkout*", '{"status":500,"body":{"error":"boom"}}'),
                 ("click", "@f1:e1", ""), ("assert_network", "POST /api/checkout", "500"),
                 ("assert_text", "body", "Checkout failed"), ("assert_url", "127.0.0.1", ""))
    assert result["passed_steps"] == 5, result
    obs = call("observe")
    record = next(row for row in obs["network"] if row["method"] == "POST")
    assert record["status"] == 500 and record["duration_ms"] >= 0
    assert "private-marker" not in json.dumps(obs)
    assert set(record) == {"method", "url", "status", "duration_ms"}
    for lang, ext in (("playwright-ts", "ts"), ("playwright-python", "py")):
        report = call("export_playwright", out=ext, target=lang)
        assert report["ok"] and report["source"] == "trace.zip", report
        code = "".join(p.read_text() for p in Path(ext).rglob("*." + ext))
        assert all(v in code for v in ["buy", "shop", "500", "Checkout failed", "POST", "127.0.0.1"])
        assert "data-synapse-ref" not in code and "@f1" not in code
    with zipfile.ZipFile("ev/trace.zip") as z:
        assert "trace.trace" in z.namelist()
        assert b"Checkout failed" not in z.read("trace.trace")
        assert b"private-marker" not in b"".join(z.read(p) for p in z.namelist())
    Path("ev/trace.zip").write_bytes(b"corrupt")
    assert not call("export_playwright", out="bad")["ok"]


def test_positive_dialog_upload_download_drag_tabs_scroll(browser):
    call, act, url = browser
    Path("uploads").mkdir()
    Path("uploads/sample.txt").write_text("sample")
    assert act(("dialog", "accept", "yes"), ("click", "#ask", ""), ("assert_text", "#result", "yes"),
               ("upload_file", "#upload", "uploads/sample.txt"), ("assert_text", "#result", "sample.txt"),
               ("drag_drop", "#source", "#dest"), ("assert_text", "#result", "Dropped"),
               ("click", "a", ""))["passed_steps"] == 8
    obs = call("observe")
    assert obs["dialogs"][-1]["message"] == "Question"
    download = obs["downloads"][-1]
    assert download["suggestedFilename"] == "sample.txt"
    saved = Path(download["path"])
    assert saved.is_relative_to(Path("ev/downloads").resolve()) and saved.read_text() == "sample"
    assert act(("viewport", "720,480", ""), ("emulate_media", "dark", ""), ("scroll", "bottom", ""),
               ("scroll", "top", ""), ("scroll", "#last", "into_view"), ("scroll", "0,120", ""),
               ("dialog", "dismiss", ""), ("click", "#ask", ""))["passed_steps"] == 8
    tabs = act(("tab_new", url, ""), ("tab_list", "", ""), ("tab_switch", "0", ""), ("tab_close", "1", ""))
    assert tabs["ok"] and len(tabs["steps"][1]["tabs"]) == 2
    assert len(call("observe")["tabs"]) == 1


def test_negative_boundary_actions_and_human_pause(browser, filesystem_alias):
    call, act, url = browser
    Path("uploads").mkdir()
    filesystem_alias(Path("uploads/leak"), Path("site/sample.txt").resolve())
    for args in [("upload_file", "#upload", p) for p in ("../site/sample.txt", "uploads/leak", "missing", "")] + [
        ("mock_route", "**", "{}"), ("mock_route", "", "null"), ("assert_network", "POST /missing", "500"),
        ("assert_network", "GET /", "999"), ("click", "@f20:e1", ""), ("drag_drop", "@e1", ""),
        ("dialog", "wrong", ""), ("tab_close", "0", ""), ("tab_switch", "-1", ""),
        ("tab_new", "file:///bad", ""), ("emulate_media", "red", ""), ("viewport", "0,1", ""),
        ("scroll", "foo", "")]:
        assert not act(args)["ok"], args
    assert not call("export_playwright", out="bad")["ok"]
    paused = act(("goto", url + "auth.html", ""), ("click", "button", ""))
    assert paused["status"] == "needs_human"
    obs = call("observe")
    assert obs["elements"][0]["value"] == "[REDACTED]"
    assert "private-marker" not in json.dumps(obs)


def test_m12_positive_dom_snapshot_and_reuse_when_unchanged():
    """Positive: DomSnapshot captures tab/frame/epoch/target_hash and reuses only when unchanged."""
    from dataclasses import FrozenInstanceError
    import subprocess
    from tools.computer_use.drivers import live_browser_driver as lbd

    snap = lbd.DomSnapshot(tab_id="t0", frame_id="main", document_epoch=4, target_hash="h" * 64)
    assert snap.tab_id == "t0"
    assert snap.frame_id == "main"
    assert snap.document_epoch == 4
    with pytest.raises(FrozenInstanceError):
        snap.document_epoch = 5  # type: ignore[misc]

    assert lbd.can_reuse_dom_snapshot(
        snap,
        tab_id="t0",
        frame_id="main",
        document_epoch=4,
    ) is True
    rd = lbd.RecordedDraft(session_id="s", steps=())
    assert rd.verified is False
    with pytest.raises(FrozenInstanceError):
        rd.verified = True  # type: ignore[misc]

    bridge_path = Path(__file__).resolve().parents[2] / "tools" / "computer_use" / "drivers" / "playwright_bridge.mjs"
    chk = subprocess.run(["node", "--check", str(bridge_path)], capture_output=True, text=True, check=False)
    assert chk.returncode == 0, chk.stderr
    src = bridge_path.read_text(encoding="utf-8")
    assert "isConnected" in src and "isVisible" in src and "isEnabled" in src


def test_m12_negative_invalidates_snapshot_and_forbids_web_pixel_downgrade():
    """Negative: navigation, modal, rerender, tab/frame change invalidate snapshot; web pixel fallback forbidden."""
    from tools.computer_use.drivers import live_browser_driver as lbd

    snap = lbd.DomSnapshot(tab_id="t0", frame_id="main", document_epoch=4, target_hash="h" * 64)
    for kw in (
        {"tab_id": "t1"},
        {"frame_id": "f1"},
        {"document_epoch": 5},
        {"navigated": True},
        {"modal_changed": True},
        {"rerendered": True},
    ):
        args = {
            "tab_id": "t0",
            "frame_id": "main",
            "document_epoch": 4,
            "navigated": False,
            "modal_changed": False,
            "rerendered": False,
            **kw,
        }
        assert lbd.can_reuse_dom_snapshot(snap, **args) is False, kw

    assert lbd.allow_web_pixel_fallback(surface="playwright", policy_denied=True, locator_failed=False) is False
    assert lbd.allow_web_pixel_fallback(surface="playwright", policy_denied=False, locator_failed=False) is False
    assert lbd.allow_web_pixel_fallback(surface="playwright", policy_denied=False, locator_failed=True) is False
    assert lbd.allow_web_pixel_fallback(surface="playwright", policy_denied=False, locator_failed=False, explicit_canvas=True) is True


def test_m12_boundary_and_resilience_missing_snapshot_and_empty_hash():
    """Boundary & Resilience: None snapshot or empty target_hash never reuses; explicit_canvas blocked when denied."""
    from tools.computer_use.drivers import live_browser_driver as lbd

    assert lbd.can_reuse_dom_snapshot(None, tab_id="t0", frame_id="main", document_epoch=1) is False
    empty_hash = lbd.DomSnapshot(tab_id="t0", frame_id="main", document_epoch=1, target_hash="")
    assert lbd.can_reuse_dom_snapshot(empty_hash, tab_id="t0", frame_id="main", document_epoch=1) is False
    assert lbd.allow_web_pixel_fallback(surface="playwright", policy_denied=True, locator_failed=False, explicit_canvas=True) is False
    assert lbd.allow_web_pixel_fallback(surface="desktop_ax", policy_denied=False, locator_failed=False, explicit_canvas=True) is False
