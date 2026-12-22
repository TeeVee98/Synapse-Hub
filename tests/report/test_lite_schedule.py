# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
"""No self-observation, no stale partial writes and rollback after OS errors."""
from unittest.mock import Mock
import json

import pytest

from scripts import m23s_control as c
from tests.report.test_lite_control import empty


def test_block_private_tree_and_its_ancestors(tmp_path, monkeypatch):
    vault = tmp_path / "vault"
    sub = vault / "private"
    sub.mkdir(parents=True)
    monkeypatch.setattr(c, "ROOT", vault)
    for folder in (vault, tmp_path, sub):
        with pytest.raises(ValueError):
            c.folder_entry(folder, "junit")
    for repo in (0, -1, True):
        with pytest.raises(ValueError):
            c.ci_entry(repo, "report", "junit")


def test_rollback_config_on_launch_failure(tmp_path, monkeypatch):
    monkeypatch.setattr(c, "SETTINGS", tmp_path / "cfg")
    deploy = Mock(side_effect=[RuntimeError("launch failed"), None])
    monkeypatch.setattr(c, "apply", deploy)
    cfg = empty()
    with pytest.raises(RuntimeError):
        c.configure(cfg, {"op": "pause"}, {})
    assert json.loads(c.SETTINGS.read_bytes()) == cfg
    assert deploy.call_count == 2


def test_cursor_kept_on_incomplete_input_and_no_plaintext(tmp_path, monkeypatch):
    # Windows may report the same clock tick twice. Model distinct collection starts explicitly.
    registered, incomplete, completed = 1_000_000_000, 2_000_000_000, 3_000_000_000
    clock = Mock()
    clock.time_ns.side_effect = [registered, incomplete, completed, completed]
    monkeypatch.setattr(c, "time", clock)
    monkeypatch.setattr(c, "STATE", tmp_path / "state")
    monkeypatch.setattr(c, "size", lambda: 0)
    monkeypatch.setattr(c, "alert", Mock())
    cfg = empty()
    c.edit(cfg, {"op": "add", "folder": str(tmp_path), "kind": "allure"})
    since = cfg["sources"]["10"]["since"]
    assert since == registered
    history = {}
    worker = Mock(side_effect=[{"invalid": 1}, {"read": 2}, {"read": 0}])
    monkeypatch.setattr(c.relay, "isolated", worker)
    assert c.event(cfg, "10", history) == 1
    assert history["10"]["since"] == since
    assert c.event(cfg, "10", history) == 0
    assert history["10"]["since"] > since
    assert history["10"]["since"] == completed
    assert c.event(cfg, "10", history) == 0
    assert history["10"]["since"] == completed
    assert [call.args[0]["changed"][-1] for call in worker.call_args_list] == [registered, registered, completed]
    assert json.loads(c.STATE.read_bytes())["10"]["since"] == completed
    assert str(tmp_path) not in c.STATE.read_text()
