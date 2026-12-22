# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
"""Reject untrusted archive metadata before importing results."""
from unittest.mock import patch

import pytest

from scripts import m23s_offline as m
from tests.report.test_m23s_offline import packed, report, xml


def test_limit_smaller_than_database_preserves_existing_content_and_closes(tmp_path):
    with m.Store(tmp_path) as db:
        db.archive(1, "run", "rev", 1, 1, "original", packed({"a.xml": xml()}))
    with patch.object(m.sqlite3, "connect", wraps=m.sqlite3.connect) as connect:
        with pytest.raises(m.Capacity):
            m.Store(tmp_path, 4096)
        assert connect.call_count == 1
    with m.Store(tmp_path) as db:
        assert db.known(["original"]) == [True]
    with patch.object(m.sqlite3, "connect") as connect:
        connect.return_value.execute.return_value.fetchone.return_value = (4096,)
        with pytest.raises(m.Capacity):
            m.Store(tmp_path, 0)
        connect.return_value.close.assert_called_once()


def test_missing_revision_rejected_before_archive_is_committed(tmp_path):
    with m.Store(tmp_path) as db:
        for invalid in (0, True, -1, 42):
            with pytest.raises(ValueError):
                db.archive(invalid, "run", "", 1, 1, "item", packed({"a.xml": xml()}), kind="junit")
        assert db.known(["item"]) == [False]


def test_browser_does_not_load_other_html(tmp_path):
    with m.Store(tmp_path) as db:
        db.archive(5, "run", "rev", 0, 0, "web",
                   packed({"index.html": report(), "attachments/raw.html": report()}), kind="playwright")
        assert db.summary()["observations"] == 2
