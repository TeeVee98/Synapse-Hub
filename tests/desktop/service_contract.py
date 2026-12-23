# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
"""End-to-end application contracts against a disposable vault."""
import base64
import json
import os

import pytest


def service():
    from desktop import service
    return service


def test_boundary_first_run_empty_private_and_persistent(tmp_path):
    s = service()
    root = tmp_path.resolve() / "qa"
    view = s.request(root, {"op": "view"})
    assert view["entries"] == [] and view["enabled"] and view["observations"] == 0
    assert view["limit"] == 256 * 1048576 and view["queue"]["rows"] == []
    key = root / "private/review.key"
    first = key.read_bytes()
    assert len(first) == 32
    if os.name == "posix":
        assert key.stat().st_mode & 0o077 == 0
    assert s.request(root, {"op": "view"}) == view and key.read_bytes() == first


def test_positive_sealed_failure_and_revision_round_trip(tmp_path):
    s = service()
    root = tmp_path.resolve() / "qa"
    s.request(root, {"op": "view"})
    cfg = json.loads((root / "sources.json").read_text())
    cfg["sources"]["1"] = {"repo": 42, "kind": "junit", "artifacts": ["known"]}
    s.control.save(root / "sources.json", cfg)
    with s.vault(root, cfg) as store:
        body = b'<testsuite tests="1" failures="1" errors="0" skipped="0"><testcase name="Checkout" time=".1"><failure message="Bad state"/></testcase></testsuite>'
        store.record(1, "ci", "id", "rev", 1, 1, 4, "a", list(s.off.junit(body)))
    page = s.request(root, {"op": "view"})["queue"]
    row, = page["rows"]
    assert row["detail"] == {"title": "Checkout", "message": "Bad state"} and "box" not in row
    assert page["pending"] == 1
    cmd = dict(op="set", filter="pending", page=0, source=0, label="data", version=0, id=row["id"])
    assert s.request(root, cmd)["pending"] == 0
    with pytest.raises(s.review.Conflict):
        s.request(root, cmd)
    saved, = s.request(root, dict(op="list", filter="reviewed", page=0, source=0))["rows"]
    assert saved["label"] == "data" and saved["detail"] == row["detail"]
    assert s.request(root, dict(cmd, label="pending", version=1))["pending"] == 1
    assert b"Bad state" not in (root / "private/observations.sqlite3").read_bytes()


def test_negative_context_swap_tamper_and_key_loss(tmp_path):
    s = service()
    root = tmp_path.resolve() / "qa"
    s.request(root, {"op": "view"})
    key = (root / "private/review.key").read_bytes()
    a = s.encrypt(key, {"a": '{"title":"Hello"}'})["a"]
    assert s.decrypt(key, "a", a) == {"title": "Hello"}
    for name, box in (("b", a), ("a", a[:-8]), ("a", "???"), ("a", base64.b64encode(bytes(28)).decode())):
        assert s.decrypt(key, name, box) is None
    (root / "private/review.key").rename(root / "saved")
    with pytest.raises(ValueError):
        s.request(root, {"op": "view"})
    assert not (root / "private/review.key").exists()


@pytest.mark.parametrize("cmd", [None, [], {}, {"op": "approve"}, {"op": "run"}, {"op": "set"}, {"op": "view", "source": "../x"}])
def test_cli_invalid_payloads(tmp_path, cmd):
    with pytest.raises(ValueError):
        service().request(tmp_path.resolve() / "qa", cmd)


def test_resilience_busy_does_not_write(tmp_path):
    s = service()
    root = tmp_path.resolve() / "qa"
    s.request(root, {"op": "view"})
    with s.locked(root):
        with pytest.raises(BlockingIOError):
            s.request(root, {"op": "view"})


def test_negative_quota_and_private_grant(tmp_path):
    s = service()
    root = tmp_path.resolve() / "qa"
    s.request(root, {"op": "view"})
    cfg = json.loads((root / "sources.json").read_bytes())
    cfg["limit"] = 1
    s.control.save(root / "sources.json", cfg)
    with pytest.raises(s.off.Capacity):
        s.request(root, dict(op="set", filter="pending", page=0, source=0, label="data", version=0, id="a"*32+".1"))
    assert s.request(root, {"op": "view"})["level"] == "full"


def test_negative_reject_alias_and_shared_key(tmp_path):
    root = tmp_path.resolve()
    s = service()
    file = root / "key"
    file.touch(mode=0o600)
    alias = root / "alias"
    os.link(file, alias)
    with pytest.raises(ValueError):
        s.private(file)
    if os.name == "posix":
        target = root / "real"
        target.mkdir(mode=0o700)
        link = root / "other"
        link.symlink_to(target)
        with pytest.raises(ValueError):
            s.private(link / "child")
        target.chmod(0o755)
        with pytest.raises(ValueError):
            s.private(target)


def test_boundary_noncanonical_box_and_invalid_key(tmp_path):
    root = tmp_path.resolve() / "qa"
    s = service()
    s.request(root, {"op": "view"})
    key = root / "private/review.key"
    full = key.read_bytes()
    box = s.encrypt(full, {"x": "{}"})["x"]
    assert s.decrypt(full, "x", "!" + box) is None
    assert s.locked.__wrapped__.__defaults__ == (False,)
    for length in [31, 33]:
        key.write_bytes(bytes(length))
        with pytest.raises(ValueError):
            s.request(root, {"op": "view"})


def test_storage_requires_256_bit_keys_and_compatible_wire_format():
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    import desktop.storage as s
    key = os.urandom(32)
    with pytest.raises(ValueError):
        s.encrypt(key[:16], {"demo": "{}"})
    nonce = os.urandom(12)
    for length in [16, 24, 32]:
        combined = nonce + AESGCM(key[:length]).encrypt(nonce, b'{"value":3}', b"demo")
        decoded = s.decrypt(key[:length], "demo", base64.b64encode(combined))
        assert decoded == ({"value": 3} if length == 32 else None)
    box = base64.b64decode(s.encrypt(key, {"demo": "{}"})["demo"])
    assert AESGCM(key).decrypt(box[:12], box[12:], b"demo") == b"{}"


def test_boundary_review_key_preserves_newline_bytes_on_windows(tmp_path, monkeypatch):
    import desktop.storage as storage

    root = tmp_path.resolve() / "qa"
    expected = b"\n" * 16 + bytes(range(16))
    seen_flags = []
    real_open = storage.os.open

    def spy_open(path, flags, mode=0o777):
        if str(path).endswith("review.key") or str(path).endswith("cycle.lock"):
            seen_flags.append((os.path.basename(str(path)), flags))
        return real_open(path, flags, mode)

    monkeypatch.setattr(storage.secrets, "token_bytes", lambda n: expected[:n])
    monkeypatch.setattr(storage.os, "open", spy_open)
    service().request(root, {"op": "view"})
    key_bytes = (root / "private/review.key").read_bytes()
    assert len(key_bytes) == 32
    assert key_bytes == expected
    key_flags = [flags for name, flags in seen_flags if name == "review.key"]
    lock_flags = [flags for name, flags in seen_flags if name == "cycle.lock"]
    assert key_flags == [storage.off.key_write_flags()]
    if os.name == "nt":
        assert all(flags & os.O_BINARY for flags in key_flags)
        assert all(flags & os.O_BINARY for flags in lock_flags)
