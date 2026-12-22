# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
from datetime import datetime
import json
from unittest.mock import Mock

import pytest

from desktop import service


def agent():
    from desktop import watch
    return watch


def test_positive_local_watch_mapping(tmp_path):
    w = agent()
    folder = tmp_path.resolve()
    entries = {"2":{"folder":str(folder)}, "3":{"repo":3}, "4":{"folder":str(folder / "gone")}}
    assert w.folders({"sources":entries}) == {folder:{"2"}}
    assert not w.folders({"sources":{}})


def test_boundary_daily_time():
    w = agent()
    morning = datetime(2026, 9, 1, 9, 59, 59)
    assert w.deadline(morning) == datetime(2026, 9, 1, 10)
    assert w.deadline(datetime(2026, 9, 1, 10)) == datetime(2026, 9, 2, 10)


def test_negative_paused_or_empty_exits_without_listener(tmp_path, monkeypatch):
    w = agent()
    child = Mock()
    monkeypatch.setattr(w, "Observer", Mock(side_effect=AssertionError("unexpected listener")))
    for cfg in ({"enabled":False, "sources":{"1":{}}}, {"enabled":True, "sources":{}}):
        (tmp_path / "sources.json").write_text(json.dumps(cfg))
        assert w.observe(tmp_path, child, datetime.now) == 0
    child.assert_not_called()


def test_cli_token_not_in_snapshot_or_settings(tmp_path, monkeypatch):
    from desktop import collector
    monkeypatch.setattr(collector, "schedule", lambda *_: None)
    folder = tmp_path.resolve() / "qa"
    cmd = dict(op="github", artifact="report", repo=22, allow=True, kind="auto", token="example-private-value")
    snapshot = service.request(folder, cmd)
    cfg = (folder / "sources.json").read_bytes()
    assert cmd["token"] not in str(snapshot) and cmd["token"].encode() not in cfg
    box = json.loads(cfg)["sources"]["10"]["credential"]
    assert service.decrypt((folder / "private/review.key").read_bytes(), "repo:22", box) == cmd["token"]
    with pytest.raises(ValueError):
        service.request(folder, dict(cmd, repo=34, token="x\ny"))


def test_resilience_event_only_selected_directories_and_clean_shutdown(tmp_path, monkeypatch):
    w = agent()
    root = tmp_path.resolve()
    folder = root / "Demo"
    folder.mkdir()
    path = root / "sources.json"
    path.write_text(json.dumps({"enabled":True,"sources":{"8":{"folder":str(folder)}}}))
    observer = Mock()
    real_queue = w.queue.Queue

    def bounded(maxsize):
        assert maxsize == 1
        signals = real_queue(maxsize)
        take = signals.get
        received = []

        def checked_get(timeout):
            assert timeout is None and len(received) < 3
            received.append(True)
            return take(block=False)

        signals.get = checked_get
        return signals

    monkeypatch.setattr(w.queue, "Queue", bounded)
    monkeypatch.setattr(w, "Observer", lambda: observer)

    def emit(event, filename):
        handler = observer.schedule.call_args.args[0]
        handler.on_any_event(Mock(is_directory=False, event_type=event, dest_path="", src_path=str(filename)))

    def start():
        assert observer.start.call_count == 1 and observer.schedule.call_count == 2
        assert all(call.kwargs["recursive"] is False for call in observer.schedule.call_args_list)
        emit("opened", path)
        emit("modified", folder / "example.txt")
        emit("opened", folder / "junit.xml")
        emit("created", folder / "junit.xml")

    calls = []

    def child(args, **kwargs):
        calls.append(args)
        assert args == ["run", "8"]
        path.write_text(json.dumps({"enabled":False}))
        emit("modified", path)
        return Mock()

    observer.start.side_effect = start
    assert w.observe(root, child, datetime.now) == 0
    assert calls == [["run", "8"]]
    observer.stop.assert_called_once()
    observer.join.assert_called_once()


def test_daily_deadline_and_no_repeat_between_batches(tmp_path, monkeypatch):
    w = agent()
    root = tmp_path.resolve()
    path = root / "sources.json"
    folder = root / "folder"
    folder.mkdir()
    cfg = {"enabled": True, "sources": {"7": {"repo": 77}, "9": {"folder": str(folder)}}}
    path.write_text(json.dumps(cfg))
    observer = Mock()
    monkeypatch.setattr(w, "Observer", lambda: observer)
    now = datetime(2026, 10, 1, 9, 59, 59)
    steps = []
    events = Mock()
    events.empty.return_value = True

    def take(timeout):
        assert timeout == 1
        handler = observer.schedule.call_args.args[0]
        steps.append(timeout)
        if len(steps) == 1:
            raise w.queue.Empty()
        if len(steps) == 3:
            handler.on_any_event(Mock(is_directory=False, event_type="created", dest_path="", src_path=str(folder / "tests.xml")))
        if len(steps) == 4:
            path.write_text(json.dumps({"enabled": False}))
            handler.on_any_event(Mock(is_directory=False, event_type="modified", dest_path="", src_path=str(path)))
        assert len(steps) <= 4

    events.get.side_effect = take
    monkeypatch.setattr(w.queue, "Queue", lambda maxsize: events)
    child = Mock()
    assert w.observe(root, child, lambda: now) == 0
    assert [c.args[0] for c in child.call_args_list] == [["run", "daily"], ["run", "9"]]
    assert all(call.args == (True,) for call in events.put_nowait.call_args_list)
