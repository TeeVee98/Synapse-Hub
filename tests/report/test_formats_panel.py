# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
"""Project preview, explicit GitHub grant and result provenance."""
import json

import pytest

from scripts import m23s_collect as relay
from scripts import m23s_control as c
from scripts import m23s_discovery as d
from scripts import m23s_formats as f
from tests.report.test_lite_control import empty
from tests.report.test_m23s_collect import item


def test_positive_one_time_scoped_permission(tmp_path):
    cfg = empty()
    (tmp_path / "reports").mkdir()
    (tmp_path / "reports/results.jtl").touch()
    (tmp_path / "reports/secret.json").touch()
    preview = d.preview(tmp_path, cfg)
    assert preview["formats"] == ["JTL"]
    assert "secret" not in str(preview)
    assert not c.jobs(cfg)
    assert c.ci_entry(10, "trusted-report", "auto")["kind"] == "auto"


def test_negative_unapproved_ci_requires_explicit_grant():
    cfg = empty()
    request = {"op": "github", "kind": "auto", "repo": 10, "artifact": "trusted-report"}
    with pytest.raises(ValueError):
        c.edit(cfg, request)
    assert not c.jobs(cfg)
    c.edit(cfg, dict(request, allow=True))
    entry = cfg["sources"]["10"]
    assert relay.eligible(10, 10, dict(item(), name="trusted-report"), entry)
    assert not relay.eligible(10, 10, item(), entry)
    assert list(c.jobs(cfg)) == ["daily"]


def test_boundary_no_evidence_for_tool(tmp_path):
    assert d.preview(tmp_path, empty())["formats"] == []
    assert f.identify("pytest and appium") == "Unknown"
    assert not d.candidate("xcresult.xcresult")
    assert d.candidate("tests.json")
    assert d.candidate("k6_summary.json")


def test_resilience_postman_export():
    body = {"results": [{"id": "r", "name": "secret", "time": 25, "tests": {"A": True, "B": False}}]}
    result = f.decode("postman-results.json", json.dumps(body).encode())
    assert result.framework == "Postman"
    assert result.pieces[0][1][0][2:4] == ("fail", 25)
    with pytest.raises(ValueError):
        f.decode("postman.json", b'{"results":[{"id":"r","time":5,"tests":{"ok":"false"}}]}')


def test_resilience_no_fake_pass_from_incomplete_newman():
    payload = {"run": {"executions": [{"item": {"id": "a"}, "response": {"responseTime": 7},
                                       "assertions": [{"assertion": "a"}]}], "failures": [{"error": {}}]}}
    with pytest.raises(ValueError):
        f.decode("newman.json", json.dumps(payload).encode())
