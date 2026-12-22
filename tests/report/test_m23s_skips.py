# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
"""Reports without executed attempts must never create pass observations."""
import base64
import json

import pytest

from scripts import m23s_offline as m
from tests.report.test_m23s_offline import packed


def empty_report(skipped):
    summary = {"files": [{"fileId": "aa"}], "stats": {"total": 2, "skipped": skipped}}
    body = {"tests": [{"testId": k, "results": []} for k in ("a", "b")]}
    return base64.b64encode(packed({"report.json": json.dumps(summary), "aa.json": json.dumps(body)}))


def test_positive_boundary_skip_only(tmp_path):
    root = tmp_path / "playwright-report"
    root.mkdir()
    (root / "index.html").write_bytes(empty_report(2))
    with m.Store(tmp_path / "private") as store:
        counts = store.scan({3: tmp_path})
        assert counts["not_executed"] == 2 and counts["invalid"] == 0
        assert store.summary()["observations"] == 0


def test_negative_resilience_missing_attempts():
    with pytest.raises(ValueError):
        m.browser(empty_report(1))
