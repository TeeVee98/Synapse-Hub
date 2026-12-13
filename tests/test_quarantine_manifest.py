# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
from datetime import datetime, timezone
import secrets
import pytest


def test_positive_partition():
    from tools.lint import quarantine_manifest as m

    main, lab = m.partition(frozenset({"a", "ab", "a[x]"}), frozenset({"a"}))
    assert main == {"ab", "a[x]"} and lab == {"a"} and main.isdisjoint(lab)


def test_negative_stale_scope():
    from tools.lint import quarantine_manifest as m

    key = secrets.token_bytes(32)
    signed = m.sign(
        {
            "repo_id": "gh:2",
            "env_key": "os",
            "policy": "p",
            "expires": 200,
            "issued": 100,
            "entries": {"a": {"signature": "sig", "owner": "qa", "episode": "id", "reference": "T-3", "expires": 190}},
        },
        key,
    )

    def verify(t=110, repo="gh:2", secret=key):
        return m.verify(signed, secret, repo, "os", "p", datetime.fromtimestamp(t, timezone.utc))

    assert verify()["a"]["episode"] == "id"
    for t in [99, 190, 200]:
        with pytest.raises(ValueError):
            verify(t)
    with pytest.raises(ValueError):
        verify(repo="gh:3")
    with pytest.raises(ValueError):
        verify(secret=secrets.token_bytes(32))
    signed["entries"]["a"]["owner"] = "other"
    with pytest.raises(ValueError):
        verify()


def test_boundary_missing():
    from tools.lint import quarantine_manifest as m

    for selected, isolated in [(set(), set()), ({"a"}, {"b"})]:
        with pytest.raises(ValueError):
            m.partition(frozenset(selected), frozenset(isolated))


def test_resilience_lanes():
    from tools.lint import quarantine_manifest as m

    mapping = {"a": "tests/a.py::test_a", "b": "tests/b.py::test_b"}
    entries = {"b": {"signature": "known"}}
    seen = []

    def run(lane, ids):
        seen.append((lane, ids))
        return {key: None if lane == "main" else "known" for key in ids}

    assert m.run_lanes(mapping, entries, run)
    assert [x[0] for x in seen] == ["main", "lab"]
    assert not m.run_lanes(mapping, entries, lambda lane, ids: {})
    assert not m.run_lanes(mapping, entries, lambda lane, ids: {k: "other" if lane == "lab" else None for k in ids})
    assert not m.run_lanes(mapping, entries, lambda lane, ids: {k: "known" for k in ids})


def test_manifest_contract():
    from tools.lint import quarantine_manifest as m

    key = secrets.token_bytes(32)
    item = dict(signature="sig", owner="qa", episode="id", reference="T-3", expires=200)
    payload = dict(repo_id="repo", env_key="env", policy="pin", issued=100, expires=3700, entries={"a": item})

    def verify(doc):
        return m.verify(doc, key, "repo", "env", "pin", datetime.fromtimestamp(100, timezone.utc))

    signed = m.sign(payload, key)
    assert verify(dict(reversed(list(signed.items())))) == {"a": item}
    with pytest.raises(ValueError):
        m.sign(payload, key[:-1])
    with pytest.raises(ValueError):
        m.sign(signed, key)
    with pytest.raises(ValueError):
        m.sign({"a": float("nan")}, key)
    for bad in [None, {}, dict(signed, hmac=None), dict(signed, hmac="bad")]:
        with pytest.raises(ValueError):
            verify(bad)
    for change in [
        dict(issued=None),
        dict(expires=None),
        dict(expires=3701),
        dict(entries=None),
        dict(entries={"a": None}),
    ] + [
        dict(entries={"a": dict(item, **attr)})
        for attr in [dict(reference=""), dict(expires=None), dict(expires=604901), dict(expires=100)]
    ]:
        with pytest.raises(ValueError):
            verify(m.sign(dict(payload, **change), key))
    with pytest.raises(ValueError):
        m.run_lanes({"a": "x", "b": "x"}, {}, lambda lane, ids: {})
    with pytest.raises(ValueError):
        m.PytestSelection({"a": "x", "b": "x"})
    assert m.run_lanes({"a": "x"}, {}, lambda lane, ids: {"a": None})


@pytest.mark.parametrize("field", ["issued", "expires", "episode_expiry"])
def test_signed_boolean_times_are_not_epoch_seconds(field):
    from tools.lint import quarantine_manifest as m

    key = secrets.token_bytes(32)
    entry = dict(signature="failure", owner="qa", episode="id", reference="T-3", expires=60)
    payload = dict(repo_id="repo", env_key="env", policy="pin", entries={"a": entry}, issued=0, expires=60)
    now = datetime.fromtimestamp(0.5, timezone.utc)
    assert m.verify(m.sign(payload, key), key, "repo", "env", "pin", now) == {"a": entry}
    if field == "episode_expiry":
        entry["expires"] = True
    else:
        payload[field] = field == "expires"
    with pytest.raises(ValueError, match="Stale manifest|Unconfirmed or expired episode"):
        m.verify(m.sign(payload, key), key, "repo", "env", "pin", now)
