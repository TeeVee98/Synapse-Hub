# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
"""Metadata previews never inspect report contents or grant permission."""
from pathlib import Path

import pytest

from scripts import m23s_control as c
from tests.report.test_lite_control import empty


def discover():
    from scripts import m23s_discovery
    return m23s_discovery


@pytest.mark.parametrize("marker,name", [
    ("playwright.config.ts", "Playwright"), ("selenium.config.js", "Selenium"),
    ("cypress.config.ts", "Cypress"), ("mobile.prj", "Katalon"), ("appium.yml", "Appium"),
    (".maestro", "Maestro"), ("espresso.gradle", "Espresso"), ("Demo.xcodeproj", "XCUITest"),
    ("test.postman_collection.json", "Postman"), ("newman", "Newman"),
    ("rest-assured.xml", "REST Assured"), ("pytest.ini", "Pytest"),
    ("test.jmx", "JMeter"), ("k6.js", "k6"), ("locustfile.py", "Locust"),
])
def test_positive_metadata_only_and_bounded_paths(tmp_path, monkeypatch, marker, name):
    d = discover()
    (tmp_path / marker).touch()
    reports = tmp_path / "reports"
    reports.mkdir()
    (reports / "junit.xml").write_text("no read")
    (tmp_path / "private").mkdir()
    (tmp_path / "private/secret.jtl").touch()
    (tmp_path / "allure-results").symlink_to(tmp_path / "private")
    cfg = empty()

    def forbidden(*args, **kwargs):
        raise AssertionError("report read before consent")
    monkeypatch.setattr(Path, "open", forbidden)
    result = d.preview(tmp_path, cfg)
    assert name in result["hints"]
    assert str(reports) in result["folders"]
    assert str(tmp_path / "private") not in result["folders"]
    assert str(tmp_path / "allure-results") not in result["folders"]
    assert result["decision"] == "ask" and not cfg["sources"] and not c.jobs(cfg)


def test_negative_denial_is_persistent_and_revocable(tmp_path):
    d = discover()
    (tmp_path / "results.jtl").touch()
    cfg = empty()
    request = dict(op="project", folder=str(tmp_path), allow=False, folders=[str(tmp_path)])
    c.edit(cfg, request)
    assert not c.jobs(cfg) and d.preview(tmp_path, cfg)["decision"] == "denied"
    request["allow"] = True
    c.edit(cfg, request)
    assert d.preview(tmp_path, cfg)["decision"] == "allowed"
    assert c.jobs(cfg)["10"]["WatchPaths"][0] == str(tmp_path)
    assert not c.jobs(cfg).get("daily")
    c.edit(cfg, dict(op="remove", id="10"))
    assert not c.jobs(cfg) and d.preview(tmp_path, cfg)["decision"] == "ask"


def test_boundary_empty_no_auto_collection(tmp_path):
    d = discover()
    cfg = empty()
    assert d.preview(tmp_path, cfg)["folders"] == []
    assert not d.candidate(".env") and not d.candidate("package.json")
    assert not d.candidate("test.postman_collection.json")
    assert not d.candidate("pom.xml") and not d.candidate("credentials.json")
    for value in (None, 1, "yes"):
        with pytest.raises(ValueError):
            c.edit(cfg, dict(op="project", folder=str(tmp_path), folders=[], allow=value))
    assert not cfg["sources"]


def test_resilience_invalid_consent_and_symlink_swaps(tmp_path):
    d = discover()
    root = tmp_path / "approved"
    root.mkdir()
    reports = root / "reports"
    reports.mkdir()
    cfg = empty()
    request = dict(op="project", folder=str(root), allow=True, folders=[str(tmp_path)])
    with pytest.raises(ValueError):
        c.edit(cfg, request)
    request["folders"] = [str(reports)]
    c.edit(cfg, request)
    with pytest.raises(ValueError):
        c.edit(cfg, request)
    reports.rename(root / "old")
    reports.symlink_to(root / "old")
    assert not d.authorized(cfg["sources"]["10"])
    reports.unlink()
    reports.mkdir()
    assert not d.authorized(cfg["sources"]["10"])


def test_resilience_pause_limit_and_scope(tmp_path, monkeypatch):
    (tmp_path / "reports").mkdir()
    cfg = empty()
    calls = []
    monkeypatch.setattr(c.relay, "isolated", lambda request: calls.append(request) or {"read": 1})
    c.edit(cfg, dict(op="project", folder=str(tmp_path), allow=True, folders=[str(tmp_path / "reports")]))
    assert c.run(cfg, "10", cfg["limit"])["state"] == "full"
    assert not calls
    assert c.run(cfg, "10", 0)["read"] == 1
    assert set(calls[0]["approved"]["folders"]) == {str(tmp_path / "reports")}
    c.edit(cfg, {"op": "pause"})
    assert not c.jobs(cfg) and c.run(cfg, "10", 0)["state"] == "off"
    assert len(calls) == 1
