# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
"""A rejected transaction can leave spare pages. Keep the full latch until a larger budget."""
from unittest.mock import Mock

import pytest

from scripts import m23s_control as c
from tests.report.test_lite_control import empty


@pytest.fixture
def private(tmp_path, monkeypatch):
    monkeypatch.setattr(c, "STATE", tmp_path / "state")
    monkeypatch.setattr(c, "SETTINGS", tmp_path / "settings")
    monkeypatch.setattr(c, "apply", Mock())
    monkeypatch.setattr(c, "size", lambda: 100 * c.MIB)
    monkeypatch.setattr(c, "alert", Mock())
    return empty()


def test_negative_full_halts_even_when_database_rolled_back(private, monkeypatch):
    reader = Mock(return_value={"added": 1})
    monkeypatch.setattr(c.relay, "daily", reader)
    history = {"level": "full"}
    assert c.event(private, "daily", history) == 0
    reader.assert_not_called()
    assert history == {"level": "full"}


def test_boundary_no_lower_budget_can_clear_full(private):
    with pytest.raises(ValueError):
        c.configure(private, {"op": "limit", "mib": 256}, {"level": "full"})


def test_positive_resume_after_larger_limit(private):
    history = {"level": "full"}
    updated = c.configure(private, {"op": "limit", "mib": 512}, history)
    assert updated["limit"] == 512 * c.MIB
    assert history["level"] == "ok"


def test_resilience_manual_lower_limit_warns(private):
    history = {"level": "ok"}
    c.configure(private, {"op": "limit", "mib": 125}, history)
    assert history["level"] == "warning"
    c.alert.assert_called_once_with("warning", "ok")
