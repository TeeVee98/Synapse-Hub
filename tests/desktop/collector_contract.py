# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
import json

import pytest

from desktop import service


def engine():
    from desktop import collector
    return collector


def test_positive_local_grant_exact_report_only(tmp_path, monkeypatch):
    c = engine()
    root = tmp_path.resolve() / "qa"
    folder = tmp_path.resolve() / "Demo"
    reports = folder / "reports"
    reports.mkdir(parents=True)
    monkeypatch.setattr(c, "schedule", lambda *_: None)
    def view(**cmd):
        return service.request(root, cmd)

    preview = view(op="preview", folder=str(folder))
    assert preview["folders"] == [str(reports)]
    selected = view(op="project", allow=True, folder=str(folder), folders=preview["folders"])
    assert len(selected["entries"]) == 1 and selected["projects"] == {"10": "Demo"}
    xml = '<testsuite tests="1"><testcase name="Checkout" time=".2"><failure>Expected cart</failure></testcase></testsuite>'
    (reports / "junit.xml").write_text(xml)
    (reports / "other.txt").write_text(xml)
    cfg, history = service.settings(root)
    cfg["sources"]["10"]["since"] = 0
    assert c.collect(root, cfg, "10", history)["read"] == 1
    assert view(op="view")["queue"]["rows"][0]["detail"]["message"] == "Expected cart"
    assert not view(op="pause")["enabled"]
    assert view(op="resume")["enabled"]
    assert view(op="limit", mib=64)["limit"] == 64 * 1048576
    after = view(op="remove", id="10")
    assert after["entries"] == [] and "detail" not in after["queue"]["rows"][0]
    assert (reports / "junit.xml").exists()


def test_negative_deny_scope_injection_and_rollback(tmp_path, monkeypatch):
    c = engine()
    root = tmp_path.resolve() / "qa"
    service.request(root, {"op": "view"})
    before = (root / "sources.json").read_bytes()
    for cmd in [dict(op="limit", mib=63), dict(op="limit", mib=4097), dict(op="preview", folder=str(root)),
                dict(op="project", folder=str(root.parent), folders=[str(root)], allow=True),
                dict(op="github", repo=22, artifact="report", kind="auto", allow=False)]:
        with pytest.raises(ValueError):
            service.request(root, cmd)
    calls = []

    def broken(*_):
        calls.append(True)
        if len(calls) == 1:
            raise RuntimeError("registration failed")

    monkeypatch.setattr(c, "schedule", broken)
    with pytest.raises(RuntimeError):
        service.request(root, {"op": "pause"})
    assert (root / "sources.json").read_bytes() == before and len(calls) == 2


def test_boundary_pause_quota_and_removed_source(tmp_path):
    c = engine()
    root = tmp_path.resolve() / "qa"
    service.request(root, {"op": "view"})
    cfg, history = service.settings(root)
    assert c.collect(root, cfg, "20", history)["missing"] == 1
    assert c.collect(root, dict(cfg, enabled=False), "daily", history)["state"] == "off"
    assert c.collect(root, dict(cfg, limit=1), "daily", history)["full"]
    assert c.collect(root, cfg, "daily", {"level": "full"})["full"]


def test_cli_source_removal_never_deletes_records(tmp_path, monkeypatch):
    c = engine()
    root = tmp_path.resolve() / "qa"
    monkeypatch.setattr(c, "schedule", lambda *_: None)
    request = {"op": "github", "repo": 11, "artifact": "report", "kind": "auto", "allow": True}
    snap = service.request(root, request)
    assert snap["entries"][0]["name"] == "11 / report"
    with pytest.raises(ValueError):
        service.request(root, request)
    assert service.request(root, dict(op="remove", id="10"))["entries"] == []
    assert json.loads((root / "sources.json").read_bytes())["next"] == 11


def test_resilience_scope_boundaries_and_hardlink(tmp_path):
    import os
    c = engine()
    root = tmp_path.resolve()
    candidate = root / "case.xml"
    candidate.write_bytes(b"abc")
    assert c.read_file(candidate, candidate.stat(), 3) == b"abc"
    with pytest.raises(ValueError):
        c.read_file(candidate, candidate.stat(), 2)
    os.link(candidate, root / "copy.xml")
    with pytest.raises(ValueError):
        c.read_file(candidate, candidate.stat(), 3)
    for path in (str(root), str(root / "private"), "relative", str(root.parent)):
        with pytest.raises(ValueError):
            c.folder(root, path)


def test_cli_manual_source_is_idempotent_and_only_imports_new_data(tmp_path, monkeypatch):
    c = engine()
    base = tmp_path.resolve()
    root = base / "qa"
    folder = base / "exports"
    folder.mkdir()
    xml = '<testsuite tests="1" failures="0" skipped="0" errors="0"><testcase name="A" time=".2"/></testsuite>'
    (folder / "junit.xml").write_text(xml)
    monkeypatch.setattr(c, "schedule", lambda *_: None)
    payload = dict(op="add", folder=str(folder), kind="junit")
    snap = service.request(root, payload)
    assert snap["entries"][0]["scope"] == 10
    with pytest.raises(ValueError):
        service.request(root, payload)
    cfg, history = service.settings(root)
    item = cfg["sources"]["10"]
    assert item["identity"] == c.discovery.stamp(folder) and item["kind"] == "junit"
    assert cfg["next"] == 11 and item["since"] > 0
    assert c.collect(root, cfg, "10", history)["read"] == 0
    item["since"] = 0
    assert c.collect(root, cfg, "10", history)["read"] == 1
    assert c.collect(root, cfg, "10", history)["read"] == 0
    item["identity"] = [0, 0]
    assert c.collect(root, cfg, "10", history)["missing"] == 1


def test_negative_inaccessible_unselected_paths_and_unsupported_inputs(tmp_path, monkeypatch):
    from pathlib import Path
    from types import SimpleNamespace
    import desktop

    c = engine()
    base = tmp_path.resolve()
    root = base / "qa"
    p = base / "project"
    p.mkdir()
    cfg = {"next": 10, "sources": {}}
    with pytest.raises(ValueError):
        c.edit(root, cfg, dict(op="add", kind="other", folder=str(p)))
    with pytest.raises(ValueError):
        c.edit(root, cfg, dict(op="github", repo=1, kind="junit", artifact="junit"))
    assert cfg["next"] == 10 and cfg["sources"] == {}
    monkeypatch.setattr(c.discovery, "stamp", lambda path: None)
    with pytest.raises(ValueError):
        c.folder(root, p)
    monkeypatch.setattr(c.discovery, "stamp", lambda path: [1, 2])
    for invalid in (Path.home(), base / "missing", p / ".." / "project"):
        with pytest.raises(ValueError):
            c.folder(root, invalid)
    calls = []
    monkeypatch.setattr(desktop, "jobs", SimpleNamespace(update=lambda a, b: calls.append((a, b))), raising=False)
    c.schedule(cfg, {})
    assert calls == [(cfg, {})]
