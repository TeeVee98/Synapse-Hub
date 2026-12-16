# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
import pytest
from tools.core.flaky_history import store
from test_flaky_events import parse, xml
from test_flaky_governance import series


class Tracker:
    def __init__(self):
        self.created = []
        self.found = []

    def find(self, key):
        return self.found

    def create(self, draft):
        self.created.append(draft)
        return "Q-5"

    def update(self, ref, draft):
        self.updated = ref


def draft(tmp_path):
    from tools.report import flaky_outbox as o

    e = parse(tmp_path, xml('<failure type="AssertionError">CANARY user@sample.org</failure>'))[0]
    return o.render("jira", "Q", "qa-team", "episode", series(e, "PFPFP"), "v1", "https://ci.example/runs")


def test_positive_duplicate(tmp_path):
    from tools.report import flaky_outbox as o

    item = draft(tmp_path)
    tracker = Tracker()
    path = tmp_path / "history.db"
    with store(path, "gh:42") as db:
        assert o.enqueue(db, item)
        assert not o.enqueue(db, item)
    assert o.dispatch(path, "gh:42", tracker, "jira", "Q", 100) == "Q-5"
    assert o.dispatch(path, "gh:42", tracker, "jira", "Q", 101) is None
    assert tracker.created == [item]


def test_negative_lost_ack(tmp_path):
    from tools.report import flaky_outbox as o

    item = draft(tmp_path)
    tracker = Tracker()

    def lost(body):
        tracker.created.append(body)
        raise TimeoutError("CANARY")

    tracker.create = lost
    path = tmp_path / "history.db"
    with store(path, "gh:42") as db:
        o.enqueue(db, item)
    with pytest.raises(o.DeliveryError):
        o.dispatch(path, "gh:42", tracker, "jira", "Q", 10)
    with pytest.raises(o.DeliveryError):
        o.dispatch(path, "gh:42", tracker, "jira", "Q", 100)
    assert len(tracker.created) == 1
    tracker.found = ["Q-7"]
    assert o.dispatch(path, "gh:42", tracker, "jira", "Q", 300) == "Q-7"


def test_boundary_private(tmp_path):
    item = draft(tmp_path)
    assert "CANARY" not in item.body and "@" not in item.body and "PFPFP" in item.body
    assert "AssertionError" in item.body and "episode" in item.body


def test_resilience_lease(tmp_path):
    from tools.report import flaky_outbox as o

    item = draft(tmp_path)
    path = tmp_path / "history.db"
    with store(path, "gh:42") as db:
        o.enqueue(db, item)
        assert o.claim(db, "jira", "Q", 100)
        assert not o.claim(db, "jira", "Q", 101)
    tracker = Tracker()
    with pytest.raises(o.DeliveryError):
        o.dispatch(path, "gh:42", tracker, "jira", "Q", 300)
    assert not tracker.created


def test_render_and_lease_boundary(tmp_path):
    from dataclasses import FrozenInstanceError
    from tools.report import flaky_outbox as o

    item = draft(tmp_path)
    with pytest.raises(FrozenInstanceError):
        item.owner = "other"
    assert "4 transitions" in item.body and "Policy v1" in item.body
    assert o.DeliveryError(retry_after=0).retry_after == 1
    assert o.DeliveryError(retry_after=9999).retry_after == 3600
    window = series(parse(tmp_path, xml())[0], "PFPFP")
    args = ["jira", "Q", "qa", "episode", window, "v1", "https://ci.example"]
    for i, value in [
        (0, "bad"),
        (1, "a/b/c"),
        (2, None),
        (2, "bad owner"),
        (4, window[:-1]),
        (5, ""),
        (6, "http://ci.example"),
        (6, "https:///path"),
        (6, "https://ci.example?secret"),
    ]:
        with pytest.raises(ValueError):
            o.render(*(args[:i] + [value] + args[i + 1 :]))
    with store(tmp_path / "db", "gh:42") as db:
        assert o.enqueue(db, item)
        assert o.claim(db, "jira", "OTHER", 100) is None
        first = o.claim(db, "jira", "Q", 100)
        assert first[0] == item and first[2:] == (False, 1)
        assert o.claim(db, "jira", "Q", 219) is None
        assert o.claim(db, "jira", "Q", 220)[2:] == (True, 2)
    tracker = Tracker()
    tracker.found = ["Q-1", "Q-2"]
    with pytest.raises(o.DeliveryError):
        o.deliver(tracker, item, False)
    tracker.found = []
    assert o.deliver(tracker, o.render(*args, reference="Q-3"), False) == "Q-3" and tracker.updated == "Q-3"


@pytest.mark.parametrize("status,state", [(429, "PENDING"), (403, "DEAD"), (503, "UNKNOWN")])
def test_rate_limits(tmp_path, status, state):
    from tools.report import flaky_outbox as o

    tracker = Tracker()

    def fail(item):
        raise o.DeliveryError(status=status, retry_after=123)

    tracker.create = fail
    path = tmp_path / "db"
    with store(path, "gh:42") as db:
        assert o.enqueue(db, draft(tmp_path))
    with pytest.raises(o.DeliveryError):
        o.dispatch(path, "gh:42", tracker, "jira", "Q", 100)
    with store(path, "gh:42") as db:
        assert db.execute("SELECT state,lease_until,attempts FROM outbox").fetchone() == (state, 223, 1)


def test_dedupe_and_delivery_errors(tmp_path):
    from tools.report import flaky_outbox as o
    from tools.lint.flaky_events import fingerprint

    e = parse(tmp_path, xml())[0]
    item = draft(tmp_path)
    assert item.dedupe_key == fingerprint(e.repo_id, e.test_key, e.env_key, "episode", "open")
    error = o.DeliveryError("retry")
    assert error.status == 0 and str(error) == "retry" and error.retry_after == 60
    window = series(e, "PFPFP")
    changed = window[:-1] + (parse(tmp_path, xml(name="another"))[0],)
    with pytest.raises(ValueError, match="Mixed"):
        o.render("jira", "QA", "team", "id", changed, "v1", "https://ci.example")
