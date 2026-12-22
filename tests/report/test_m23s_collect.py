# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
"""Read-only acquisition, private worker boundaries and service status."""
import hashlib
import json
from types import SimpleNamespace

import pytest


def agent():
    from scripts import m23s_collect
    return m23s_collect


def item():
    return {"name": "mac-timings-2-1", "expired": False, "id": 22,
            "workflow_run": {"id": 5, "repository_id": 10, "head_repository_id": 10, "head_sha": "a" * 40},
            "created_at": "2026-12-22T09:00:00Z", "size_in_bytes": 4,
            "digest": "sha256:" + hashlib.sha256(b"body").hexdigest()}


def test_positive_read_only_download_skip_seen_and_verify_before_processing():
    a = agent()
    events = []
    first = item()
    seen = dict(first, id=21)

    def api(route):
        events.append(route)
        return b"body"

    def isolated(request, data=b""):
        if "handles" in request:
            assert request["handles"] == [[1, 21, seen["digest"]], [1, 22, first["digest"]]]
            return [True, False]
        assert request["archive"] == [1, 5, "a" * 40, 1, 2, [1, 22, first["digest"]]]
        assert request["day"] > 0 and data == b"body"
        return {"stored": True}

    result = a.transfer(1, 10, [seen, first], api, isolated)
    assert events == ["repositories/10/actions/artifacts/22/zip"]
    assert result == {"added": 1, "known": 1, "failed": 0}


@pytest.mark.parametrize("field,value", [("name", "mac-timings-0-1"), ("name", "mac-timings-3-1"),
                                         ("name", "mac-timings-1-0"), ("name", "mac-timings-1-1-extra"),
                                         ("name", "playwright-report"), ("expired", True), ("id", "../22"),
                                         ("size_in_bytes", 0), ("size_in_bytes", 500000000), ("digest", None)])
def test_negative_bad_metadata_excluded(field, value):
    a = agent()
    assert not a.eligible(1, 10, dict(item(), **{field: value}))


def test_negative_fork_and_wrong_repository():
    a = agent()
    obj = item()
    assert a.eligible(1, 10, obj)
    assert not a.eligible(1, 11, obj)
    assert a.eligible(2, 10, dict(obj, name="playwright-report"))
    assert not a.eligible(3, 10, dict(obj, name="playwright-report"))
    obj["workflow_run"]["head_repository_id"] = 99
    assert not a.eligible(1, 10, obj)


def test_boundary_empty_and_corrupt_download():
    a = agent()
    assert a.transfer(1, 10, [], None, None) == {"added": 0, "known": 0, "failed": 0}

    def lookup(request):
        assert "handles" in request
        return [False]

    for data in (b"fake", b"body-extra"):
        assert a.transfer(1, 10, [item()], lambda _: data, lookup)["failed"] == 1


def test_resilience_partial_failure_retry_next_cycle_and_no_log_leak(tmp_path, monkeypatch):
    a = agent()
    monkeypatch.setattr(a, "ROOT", tmp_path)
    config = {"repositories": {"1": 10, "2": 20}, "roots": {"1": "root"}}
    seen = []

    def listing(src, repo):
        if src == 1:
            raise RuntimeError("private error")
        seen.append(repo)
        return []

    def isolated(request, data=b""):
        return {"observations": 1, "invalid": 0, "missing_roots": 0, "ready": False}

    monkeypatch.setattr(a, "listing", listing)
    monkeypatch.setattr(a, "isolated", isolated)
    result = a.cycle(config)
    assert result["failed"] == 1 and result["observations"] == 1
    assert seen == [20]
    assert "private error" not in (tmp_path / "status.json").read_text()
    assert json.loads((tmp_path / "status.json").read_text()) == result


def test_resilience_network_isolation_and_read_only_routes(monkeypatch):
    a = agent()
    calls = []

    def execute(argv, **kwargs):
        calls.append((argv, kwargs))
        return SimpleNamespace(returncode=0, stdout=b'{"ready": false}')

    monkeypatch.setattr(a, "execute", execute)
    assert a.isolated({"handles": []}) == {"ready": False}
    args, opts = calls[-1]
    assert args[0] == "/usr/bin/sandbox-exec" and "(deny network*)" in args[2]
    assert set(opts["env"]) <= {"HOME", "PATH", "LANG", "TMPDIR"}
    a.github("repositories/10/actions/artifacts/22/zip")
    args = calls[-1][0]
    assert "GET" in args and "github.com" in args and "api" in args
    for path in ("repos/other/issues", "repositories/10/actions/artifacts/../secrets", "https://example.org"):
        with pytest.raises(ValueError):
            a.github(path)
