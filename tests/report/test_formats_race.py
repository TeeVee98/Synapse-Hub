# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
"""Race and policy checks for opened report handles."""
import os
from unittest.mock import Mock

import pytest

from scripts import m23s_intake as m
from tests.report.test_formats_intake import source


@pytest.mark.parametrize("portable", [True] if os.name == "nt" else [True, False])
def test_changed_identity_and_timestamp_rejected(tmp_path, monkeypatch, portable):
    item = tmp_path / "junit.xml"
    item.write_bytes(b"12345678")
    monkeypatch.setattr(m.formats, "LIMIT", 8)
    with m.open_folder(tmp_path, m.discovery.stamp(tmp_path), portable) as fd:
        before = item.stat()
        assert m.stable_read(fd, item.name, before) == b"12345678"
        os.utime(item, ns=(before.st_atime_ns, before.st_mtime_ns - 10_000_000))
        with pytest.raises(ValueError):
            m.stable_read(fd, item.name, before)
        item.rename(tmp_path / "old.xml")
        item.write_bytes(b"87654321")
        os.utime(item, ns=(before.st_atime_ns, before.st_mtime_ns))
        with pytest.raises(ValueError):
            m.stable_read(fd, item.name, before)


def test_wrong_scope_does_not_enable_auto(tmp_path):
    entry, _ = source(tmp_path)
    with pytest.raises(ValueError):
        m.validate(1, dict(entry, kind="junit"))
    with pytest.raises(ValueError):
        m.validate(1, dict(entry, identity=[0, 0]))


def test_reject_link_to_single_link_file(tmp_path):
    entry, folder = source(tmp_path)
    real = tmp_path / "other"
    real.write_bytes(b"never open")
    (folder / "result.xml").symlink_to(real)
    with m.open_folder(folder, m.discovery.stamp(folder)) as fd:
        assert m.consume(None, 10, fd, "result.xml", dict(entry, since=0)) == "excluded"


def test_positive_portable_scan_enforces_identity_and_replay(tmp_path, monkeypatch):
    from scripts import m23s_offline
    from tests.report.test_m23s_offline import xml

    entry, folder = source(tmp_path)
    entry["since"] = 0
    (folder / "junit.xml").write_bytes(xml())
    monkeypatch.setattr(m, "PORTABLE", True)
    with m23s_offline.Store(tmp_path / "vault") as store:
        assert m.ingest(store, 10, entry)["read"] == 1
        assert m.ingest(store, 10, entry)["known"] == 1


def test_negative_portable_read_rejects_swapped_directory(tmp_path):
    folder = tmp_path / "folder"
    folder.mkdir()
    item = folder / "junit.xml"
    item.write_bytes(b"old")
    before = item.stat()
    stamp = m.discovery.stamp(folder)
    with m.open_folder(folder, stamp, True) as fd:
        folder.rename(tmp_path / "old")
        folder.mkdir()
        item.write_bytes(b"new")
        with pytest.raises(ValueError):
            m.stable_read(fd, item.name, before)
    for portable in ([True] if os.name == "nt" else [True, False]):
        opened = []
        with pytest.raises(ValueError):
            with m.open_folder(folder, stamp, portable) as changed:
                opened.append(changed)
        assert not opened


def test_boundary_portable_read_rejects_empty_oversized_or_unsafe(tmp_path, monkeypatch):
    monkeypatch.setattr(m.formats, "LIMIT", 2)
    item = tmp_path / "junit.xml"
    with m.open_folder(tmp_path, m.discovery.stamp(tmp_path), True) as fd:
        for raw in (b"", b"123"):
            item.write_bytes(raw)
            with pytest.raises(ValueError):
                m.stable_read(fd, item.name, item.stat())
        item.write_bytes(b"12")
        with pytest.raises(ValueError):
            m.stable_read(fd, "../junit.xml", item.stat())


def test_resilience_portable_link_rejected_without_reading(tmp_path):
    item = tmp_path / "secret"
    item.write_bytes(b"secret")
    link = tmp_path / "result.xml"
    link.symlink_to(item)
    with m.open_folder(tmp_path, m.discovery.stamp(tmp_path), True) as fd:
        assert m.consume(None, 10, fd, link.name, {"since": 0}) == "excluded"
        with pytest.raises(ValueError):
            m.stable_read(fd, link.name, item.stat())


def test_platform_folder_cleanup_and_child_scope(tmp_path):
    stamp = m.discovery.stamp(tmp_path)
    assert m.PORTABLE == (os.name == "nt")
    with m.open_folder(tmp_path, stamp) as folder:
        if os.name == "nt":
            assert folder == (tmp_path, stamp)
        else:
            assert os.fstat(folder).st_ino == stamp[1]
    if os.name != "nt":
        with pytest.raises(OSError):
            os.fstat(folder)
    with m.open_folder(tmp_path, stamp, True) as portable:
        with pytest.raises(ValueError):
            m.child(portable, "../hidden.xml")
        with pytest.raises(ValueError):
            m.child((tmp_path, [0, 0]), "junit.xml")
        item = tmp_path / "junit.xml"
        item.write_bytes(b"a")
        assert m.stable_read(portable, item.name, item.stat()) == b"a"


def test_untrusted_paths_rejected_before_open(tmp_path, monkeypatch):
    item = tmp_path / "junit.xml"
    item.write_bytes(b"oversized")
    link = tmp_path / "result.xml"
    link.symlink_to(item)

    forbidden = Mock(side_effect=PermissionError("unsafe report was opened"))

    with m.open_folder(tmp_path, m.discovery.stamp(tmp_path), True) as folder:
        with monkeypatch.context() as scope:
            scope.setattr(m.os, "open", forbidden)
            for path in (item, link):
                with pytest.raises(ValueError):
                    m.stable_read(folder, path.name, item.stat(), limit=1)
            forbidden.assert_not_called()


def test_binary_key_creation_preserves_newlines_and_request_flags(tmp_path, monkeypatch):
    from scripts import m23s_offline as offline

    key = bytes(range(32))
    monkeypatch.setattr(offline.secrets, "token_bytes", lambda n: key)
    with offline.Store(tmp_path / "vault") as store:
        assert store.key == key
    assert (tmp_path / "vault/key").read_bytes() == key
    expected = os.O_WRONLY | os.O_CREAT | os.O_EXCL
    assert offline.key_write_flags() == expected | getattr(os, "O_BINARY", 0)


@pytest.mark.parametrize("platform", ["nt", "posix"])
def test_platform_binary_write_flag_is_explicit(monkeypatch, platform):
    from types import SimpleNamespace
    from scripts import m23s_offline as offline

    flags = SimpleNamespace(name=platform, O_WRONLY=os.O_WRONLY, O_CREAT=os.O_CREAT,
                            O_EXCL=os.O_EXCL, O_BINARY=0x8000)
    monkeypatch.setattr(offline, "os", flags)
    expected = os.O_WRONLY | os.O_CREAT | os.O_EXCL
    if platform == "nt":
        expected |= flags.O_BINARY
    assert offline.key_write_flags() == expected


def test_reject_nonresident_reparse_and_hard_links():
    import stat
    from types import SimpleNamespace

    info = SimpleNamespace(st_mode=stat.S_IFREG, st_size=1, st_nlink=1, st_flags=0, st_file_attributes=0)
    assert m.readable(info, 1)
    info.st_flags = 0x40000000
    assert not m.readable(info, 1)
    info.st_flags = 0
    for flag in (0x400, 0x1000, 0x40000, 0x400000):
        info.st_file_attributes = flag
        assert not m.readable(info, 1)
    info.st_file_attributes = 0
    info.st_nlink = 2
    assert not m.readable(info, 1)
