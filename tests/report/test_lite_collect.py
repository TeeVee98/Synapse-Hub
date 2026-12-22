# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
"""Daily acquisition is independent of local projects."""
import json

from unittest.mock import Mock

from scripts import m23s_collect as relay
from tests.report.test_m23s_collect import item


def profile(**updates):
    return dict({"repo": 10, "kind": "junit", "artifacts": ["Tests-3.1"], "folder": "never-open"}, **updates)


def test_positive_generic_daily_uses_only_the_registered_artifact(monkeypatch):
    calls = []
    artifact = dict(item(), name="Tests-3.1")

    def github(route):
        calls.append(route)
        if route.endswith("/zip"):
            return b"body"
        return json.dumps({"total_count": 2, "artifacts": [artifact, item()]}).encode()

    def worker(request, data=b""):
        assert request["limit"] == 67108864 and "roots" not in request
        if "handles" in request:
            assert len(request["handles"]) == 1
            return [False]
        assert data == b"body" and request["archive"][0] == 91 and request["kind"] == "junit"
        return {"stored": True}

    monkeypatch.setattr(relay, "github", github)
    monkeypatch.setattr(relay, "isolated", worker)
    result = relay.daily({"enabled": True, "limit": 67108864, "sources": {"91": profile(), "92": {"repo": 0}}})
    assert result["added"] == 1 and result["failed"] == 0
    assert calls == ["repositories/10/actions/artifacts?per_page=100&page=1&name=Tests-3.1",
                     "repositories/10/actions/artifacts/22/zip"]


def test_negative_non_allowlisted_profile_and_forks():
    good = dict(item(), name="Tests-3.1")
    assert relay.eligible(50, 10, good, profile())
    assert not relay.eligible(50, 10, item(), profile())
    assert not relay.eligible(50, 10, good, profile(repo=11))
    assert not relay.eligible(50, 10, good, profile(kind="allure"))
    assert not relay.eligible(50, 10, good, profile(artifacts=["Tests-3.1", "../bad"]))
    assert not relay.eligible(0, 10, good, profile())
    good["workflow_run"]["head_repository_id"] = 9
    assert not relay.eligible(50, 10, good, profile())


def test_boundary_disabled_or_empty_does_not_request(monkeypatch):
    forbidden = Mock()
    monkeypatch.setattr(relay, "github", forbidden)
    monkeypatch.setattr(relay, "isolated", forbidden)
    for enabled, sources in [(False, {"100": profile()}), (True, {}), (True, {"1": {"repo": 0}})]:
        assert relay.daily({"enabled": enabled, "sources": sources, "limit": 1})["added"] == 0
        forbidden.assert_not_called()


def test_resilience_full_archives_stop_before_more_downloads(monkeypatch):
    first = dict(item(), name="Tests-3.1")
    monkeypatch.setattr(relay, "listing", lambda *args: [first, dict(first, id=23)])
    downloaded = []

    def github(route):
        downloaded.append(route)
        return b"body"

    monkeypatch.setattr(relay, "github", github)
    monkeypatch.setattr(relay, "isolated", lambda req, data=b"": [False, False] if "handles" in req else {"full": True})
    result = relay.daily({"enabled": True, "limit": 2**26, "sources": {"91": profile(), "92": profile()}})
    assert result["full"] and len(downloaded) == 1
