# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
"""Only ciphertext bound to the exact stored observation may persist."""
import base64
import json
import os
from types import SimpleNamespace

import pytest

from scripts import m23s_offline as off
from tests.report.test_m23s_offline import xml


def sample():
    return list(off.junit(xml()))


def seal(payload):
    return {key: base64.b64encode(bytes(28 + len(value.encode()))).decode() for key, value in payload.items()}


def record(store, execution=1):
    store.record(12, "ci", "x", "rev", execution, 1, 8, "sample", sample())


def test_positive_capture_bound_to_failed_row_and_not_summary(tmp_path):
    with off.Store(tmp_path) as store:
        seen = {}

        def encrypt(values):
            seen.update(values)
            return seal(values)

        store.sealer = encrypt
        record(store)
        token = store.identity(0, "sample")
        assert list(seen) == [token + ".1"]
        assert json.loads(next(iter(seen.values())))["message"] == "Timeout customer-secret"
        cells = store.db.execute("select batch,position,box from local_context").fetchall()
        assert cells == [(token, 1, seal(seen)[token + ".1"])]
        assert "customer-secret" not in str(store.summary()) + str(store.recent(12))
        assert store.capture(12, "ci", "sample", sample()) == 0
    assert b"customer-secret" not in (tmp_path / "observations.sqlite3").read_bytes()


def test_boundary_optional_no_context_and_rerun(tmp_path):
    with off.Store(tmp_path) as store:
        record(store, execution=2)
        store.sealer = seal
        assert store.capture(12, "ci", "sample", sample()) == 0
        assert not store.db.execute("select 1 from sqlite_master where name='local_context'").fetchone()
        assert store.capture(12, "ci", "missing", []) == 0


def test_negative_reject_wrong_scope_origin_case_duration_or_handle(tmp_path):
    with off.Store(tmp_path) as store:
        record(store)
        store.sealer = seal
        assert store.capture(12, "ci", "other", sample()) == 0
        assert store.capture(1, "ci", "sample", sample()) == 0
        assert store.capture(12, "local", "sample", sample()) == 0
        for wrong in (xml().replace(b'name="failure"', b'name="different"'), xml().replace(b"0.1", b"0.2")):
            assert store.capture(12, "ci", "sample", list(off.junit(wrong))) == 0
        assert store.capture(12, "ci", "sample", sample()) == 1
        assert store.db.execute("select count(*) from observations").fetchone()[0] == 2


@pytest.mark.parametrize("bad", [None, {}, {"unexpected": "clear"}, "x", 0])
def test_resilience_bad_ciphertext_rolls_back(tmp_path, bad):
    with off.Store(tmp_path) as store:
        store.sealer = lambda payload: bad
        with pytest.raises(ValueError):
            record(store)
        assert not store.known(["sample"])[0]


def test_negative_plaintext_or_invalid_length_rejected(tmp_path):
    with off.Store(tmp_path) as store:
        for transform in (lambda s: s, lambda s: "QUJD"):
            store.sealer = lambda payload: {k: transform(v) for k, v in payload.items()}
            with pytest.raises(ValueError):
                record(store)
            assert not store.known(["sample"])[0]


def test_boundary_empty_payload_does_not_launch_helper(tmp_path):
    with off.Store(tmp_path) as store:
        attempts = []
        store.sealer = attempts.append
        store.record(1, "local", "x", None, 0, 0, 1, "empty", [(1, [("ok", 1, "pass", 3, "live")])])
        assert store.capture(1, "local", "empty", []) == 0
        assert store.summary()["unreviewed_failures"] == 0 and attempts == []


def test_negative_helper_permissions_and_network_free_stdin(tmp_path, monkeypatch):
    monkeypatch.setattr(off, "ROOT", tmp_path)
    key = tmp_path / "private/review.key"
    key.parent.mkdir()
    helper = tmp_path / "seal-review"
    helper.touch(mode=0o700)
    key.touch(mode=0o600)
    captured = []

    def run(args, **options):
        captured.append(args)
        assert options["timeout"] == 10 and options["check"] is True
        assert json.loads(options["input"]) == {"id": "detail"}
        assert set(options["env"]) == {"HOME", "PATH"}
        return off.subprocess.CompletedProcess(args, 0, stdout=b'{"id": "output"}')

    monkeypatch.setattr(off.subprocess, "run", run)
    with monkeypatch.context() as simulated:
        simulated.setattr(off, "os", SimpleNamespace())
        with pytest.raises(ValueError):
            off.seal({})
        assert not captured

    # The standalone helper uses POSIX mode bits. Exercise them even on Windows.
    modes = {key: 0o600, helper: 0o700}
    if os.name == "nt":
        monkeypatch.setattr(off, "os", SimpleNamespace(getuid=lambda: 123))

        def posix_lstat(path):
            return SimpleNamespace(st_uid=123, st_mode=0o100000 | modes[path])

        monkeypatch.setattr(type(key), "lstat", posix_lstat)
    assert off.seal({"id": "detail"}) == {"id": "output"}
    assert captured == [[str(helper)]]
    for file in (helper, key):
        modes[file] = 0o644
        file.chmod(0o644)
        with pytest.raises(ValueError):
            off.seal({})
        modes[file] = 0o600
        file.chmod(0o600)
    assert len(captured) == 1


def test_positive_rows_for_a_new_profile_and_no_seal_for_passing_batch(tmp_path):
    with off.Store(tmp_path) as store:
        store.sealer = seal
        record(store, execution=0)
        assert store.db.execute("select position from local_context").fetchall() == [(1,)]
        calls = []
        store.capture = lambda *args: calls.append(args)
        record(store, execution=2)
        store.record(2, "ci", "a", None, 2, 0, 2, "second", sample())
        store.record(2, "local", "b", None, 0, 0, 3, "third", [(1, [("ok", 0, "pass", 3, "live")])])
        assert calls == []


def test_positive_utf8_before_encryption(tmp_path):
    with off.Store(tmp_path) as store:
        seen = {}

        def encrypt(payload):
            seen.update(payload)
            return seal(payload)

        store.sealer = encrypt
        rows = list(off.junit(xml().replace(b"Timeout", b"&#x2603;")))
        store.record(2, "ci", "x", "rev", 1, 1, 8, "utf", rows)
        assert "\u2603" in next(iter(seen.values()))
