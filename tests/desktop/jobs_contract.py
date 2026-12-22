# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
from pathlib import Path
import pytest


def engine():
    from desktop import jobs
    return jobs


def test_positive_only_read_approved_artifact(tmp_path, monkeypatch):
    j = engine()
    calls = []
    monkeypatch.setattr(j, "read_api", lambda route, token: calls.append((route, token)) or b"ok")
    fn = j.fetcher(19, "sample")
    assert fn("repositories/19/actions/artifacts/7/zip") == b"ok"
    assert calls == [("repositories/19/actions/artifacts/7/zip", "sample")]


def test_negative_cross_repository_or_other_routes():
    j = engine()
    for path in ["repositories/1/actions/artifacts/7/zip", "repositories/2/actions/artifacts/7/zip\n",
                 "https://example.invalid", "repositories/2/actions/artifacts/../settings"]:
        with pytest.raises(ValueError):
            j.fetcher(2, "")(path)


def test_boundary_no_network_with_no_sources(monkeypatch, tmp_path):
    j = engine()
    seen = []
    monkeypatch.setattr(j, "read_api", lambda *a: seen.append(a))
    cfg = {"enabled": True, "sources": {}}
    assert j.daily(tmp_path, cfg)["added"] == 0 and seen == []
    assert not j.should_start(cfg)
    cfg["sources"]["1"] = {"repo": 42}
    assert j.should_start(cfg)
    cfg["enabled"] = False
    assert not j.should_start(cfg) and j.daily(tmp_path, cfg)["added"] == 0 and seen == []


def test_cli_relay_never_forwards_credentials_to_storage():
    j = engine()
    assert j.approved_download("https://abc.blob.core.windows.net/path")
    assert j.approved_download("https://results-receiver.actions.githubusercontent.com/file")
    for url in ["http://abc.blob.core.windows.net/file", "https://evilblob.core.windows.net",
                "https://example.org", "https://abc.blob.core.windows.net.evil.example/path"]:
        assert not j.approved_download(url)


def test_resilience_posix_scheduler_only_references_the_bundled_worker(tmp_path):
    j = engine()
    assert Path(j.executable()).is_absolute()
    cfg = {"enabled":True,"sources":{"1":{"repo": 7},"2":{"folder":str(tmp_path),"kind":"junit"}}}
    plan = j.mac_plan(cfg)
    assert set(plan) == {"2","daily"}
    assert plan["daily"]["StartCalendarInterval"] == {"Hour":10, "Minute":0}
    assert plan["daily"]["ProgramArguments"] == [j.executable(), "run", "daily"]
    assert plan["2"]["ProgramArguments"][-3:] == [j.executable(), "run", "2"]
    assert "(deny network*)" in plan["2"]["ProgramArguments"][2]


def test_boundary_only_specific_routes_and_http_errors(monkeypatch):
    j = engine()
    assert j.should_start({"enabled":True, "sources":{"10":{}}})
    assert not j.should_start({"enabled":False, "sources":{"10":{}}})
    assert not j.approved_download("https://user@abc.blob.core.windows.net/file")
    assert not j.approved_download("https://abc.blob.core.windows.net:444/file")
    assert not j.approved_download("https://blob.core.windows.net/file")
    assert not j.approved_download("https://example.com.invalid")
    calls = []

    class Response:
        def __init__(self, status):
            self.status = status

        def read(self, size):
            assert size == j.relay.LIMIT + 1
            return b"report"

        def getheader(self, field):
            assert field == "Location"
            return "https://results.blob.core.windows.net/private?signature=value"

    class Connection:
        def __init__(self, host, **options):
            assert options["timeout"] == 60
            self.host = host

        def request(self, method, path, headers):
            assert method == "GET"
            calls.append((self.host, path, headers))

        def getresponse(self):
            return Response(302 if self.host == "api.github.com" else 200)

        def close(self):
            self.closed = True

    monkeypatch.setattr(j.http.client, "HTTPSConnection", Connection)
    assert j.read_api("repositories/1/actions/artifacts/7/zip", "sample") == b"report"
    assert calls[0][0] == "api.github.com"
    assert calls[0][2]["Authorization"] == "Bearer sample"
    assert calls[1][0] == "results.blob.core.windows.net" and "Authorization" not in calls[1][2]
    assert len(calls) == 2


def test_negative_http_boundaries(monkeypatch):
    from types import SimpleNamespace
    j = engine()
    state = dict(status=500, url="https://example.invalid/")
    calls = []

    class Transport:
        def request(self, method, path, headers):
            calls.append((method, path, headers))

        def getresponse(self):
            return SimpleNamespace(status=state["status"], read=lambda n: b"large",
                                   getheader=lambda name: state["url"])

        def close(self):
            calls.append("closed")

    monkeypatch.setattr(j.http.client, "HTTPSConnection", lambda *a, **k: Transport())
    monkeypatch.setattr(j.relay, "LIMIT", 4)
    for code in (500, 200, 302):
        state["status"] = code
        with pytest.raises(ValueError):
            j.read_api("route", "")
    state["url"] = "https://test.blob.core.windows.net/a"
    with pytest.raises(ValueError):
        j.read_api("route", "")
    assert len(calls) == 12 and calls[0] == ("GET", "/route", {"User-Agent": "Synapse-QA-Desktop",
                                                             "Accept": "application/vnd.github+json"})
    assert calls[1::2] == ["closed"] * 6


def test_mac_schedule_creates_private_user_launch_directory(tmp_path, monkeypatch):
    j = engine()
    folder = tmp_path / "Library/LaunchAgents"
    monkeypatch.setattr(j.sys, "platform", "darwin")
    monkeypatch.setattr(j.ctl, "AGENTS", folder)
    calls = []
    monkeypatch.setattr(j.ctl, "apply", lambda *args, planner: calls.append(planner))
    j.update({}, {"enabled": True, "sources": {"1": {"repo": 42}}})
    assert folder.is_dir() and calls == [j.mac_plan]
    j.update({}, {"enabled": True, "sources": {"1": {"repo": 42}}})
    assert calls == [j.mac_plan, j.mac_plan]
    alias = tmp_path / "alias"
    alias.symlink_to(folder, target_is_directory=True)
    monkeypatch.setattr(j.ctl, "AGENTS", alias)
    with pytest.raises(ValueError):
        j.update({}, {"enabled": True, "sources": {"1": {"repo": 42}}})
    assert len(calls) == 2
