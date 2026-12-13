# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
import pytest
from test_flaky_outbox import draft
from dataclasses import replace
from tools.report.flaky_outbox import DeliveryError


@pytest.mark.parametrize("provider,dest,ref", [("github", "acme/web", "4"), ("jira", "QA", "QA-4")])
def test_positive_contract(tmp_path, provider, dest, ref):
    from tools.contrib import flaky_trackers as t

    item = replace(draft(tmp_path), provider=provider, destination=dest)
    calls = []

    def request(method, path, payload):
        calls.append((method, path, payload))
        if method == "GET":
            if provider == "github":
                return [{"number": 4, "body": item.body}]
            return {"issues": [{"key": ref}], "total": 1}
        return {"number": 4, "key": ref}

    client = t.IssueTracker(provider, dest, request)
    assert client.create(item) == ref
    assert client.find(item.dedupe_key) == [ref]
    client.update(ref, item)
    assert all(c[0] == "POST" for c in (calls[0], calls[-1]))
    assert item.dedupe_key in str(calls[0][2]) and "comment" in calls[-1][1]


@pytest.mark.parametrize("dest", ["../a", "x/y/z", "x", "a/b?query"])
def test_negative_destination(dest):
    from tools.contrib import flaky_trackers as t

    with pytest.raises(ValueError):
        t.IssueTracker("github", dest, None)


def test_boundary_pagination(tmp_path):
    from tools.contrib import flaky_trackers as t

    item = draft(tmp_path)
    pages = [[{"number": 1, "body": "x"}] * 100, [{"number": 8, "body": item.body}]]
    client = t.IssueTracker("github", "org/app", lambda *args: pages.pop(0))
    assert client.find(item.dedupe_key) == ["8"] and not pages


def test_resilience_503_and_403(tmp_path):
    from tools.contrib import flaky_trackers as t

    calls = []

    def transient(*args):
        calls.append(args)
        raise DeliveryError(status=503)

    client = t.IssueTracker("jira", "Q", transient)
    item = draft(tmp_path)
    with pytest.raises(DeliveryError):
        client.find(item.dedupe_key)
    assert len(calls) == 3
    with pytest.raises(DeliveryError):
        client.create(item)
    assert len(calls) == 4

    def denied(*args):
        calls.append(args)
        raise DeliveryError(status=403)

    with pytest.raises(DeliveryError):
        t.IssueTracker("jira", "Q", denied).find(item.dedupe_key)
    assert len(calls) == 5


def test_cli_dry_run(tmp_path):
    from tools.contrib import flaky_trackers as t

    assert t.dispatch_issue(draft(tmp_path)) is None


@pytest.mark.parametrize("provider,host", [("github", "api.github.com"), ("jira", "jira.example")])
def test_protected_transport(monkeypatch, provider, host):
    from tools.contrib import flaky_trackers as t
    import secrets
    from unittest.mock import Mock

    for name in ("GITHUB_TOKEN", "JIRA_EMAIL", "JIRA_API_TOKEN"):
        monkeypatch.setenv(name, secrets.token_hex(12))
    monkeypatch.setenv("SYNAPSE_JIRA_HOST", "jira.example")
    factory = Mock()
    monkeypatch.setattr(t, "HTTPSConnection", factory)
    request = t.protected_transport(provider)
    conn = factory.return_value
    response = conn.getresponse.return_value
    response.status = 200
    response.read.return_value = b'{"ok":true}'
    assert request("POST", "/api", {"data": 1}) == {"ok": True}
    factory.assert_called_once_with(host, timeout=5)
    conn.close.assert_called_once()
    assert conn.request.call_args.args[2] == b'{"data": 1}'
    assert response.read.call_args.args == (2097153,)
    response.read.return_value = b"{}" + b" " * 2097150
    assert request("GET", "/api", None) == {}
    response.read.return_value += b" "
    with pytest.raises(DeliveryError, match="large"):
        request("GET", "/api", None)
    for status, header, delay in [
        (300, None, 60),
        (429, "123", 123),
        (429, "n/a", 60),
        (429, "12345678", 60),
        (199, None, 60),
    ]:
        response.status = status
        response.getheader.return_value = header
        with pytest.raises(DeliveryError) as err:
            request("GET", "/api", None)
        assert (err.value.status, err.value.retry_after) == (status, delay)
    monkeypatch.setenv("SYNAPSE_JIRA_HOST", "bad/path")
    with pytest.raises(ValueError):
        t.protected_transport("jira")
    with pytest.raises(ValueError):
        t.protected_transport("other")


def test_malformed_tracker_responses(tmp_path):
    from tools.contrib import flaky_trackers as t

    item = draft(tmp_path)
    for provider, project, data in [
        ("github", "org/app", {}),
        ("github", "org/app", [{}]),
        ("github", "org/app", [{"number": 1, "body": 123}]),
        ("jira", "Q", []),
        ("jira", "Q", {"issues": [{"key": "OTHER-2"}]}),
        ("jira", "Q", {"issues": [], "isLast": False}),
    ]:
        with pytest.raises(DeliveryError):
            t.IssueTracker(provider, project, lambda *args: data).find(item.dedupe_key)
    pr = [{"number": 1, "pull_request": {}, "body": item.body}]
    client = t.IssueTracker("github", "org/app", lambda *args: pr)
    assert client.find(item.dedupe_key) == []
    with pytest.raises(ValueError):
        client.find("bad")
