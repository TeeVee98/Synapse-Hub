# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
"""Race and policy checks for opened report handles."""
import os

import pytest

from scripts import m23s_intake as m
from tests.report.test_formats_intake import source


def test_changed_identity_and_timestamp_rejected(tmp_path, monkeypatch):
    item = tmp_path / "junit.xml"
    item.write_bytes(b"12345678")
    monkeypatch.setattr(m.formats, "LIMIT", 8)
    fd = os.open(tmp_path, os.O_RDONLY | os.O_DIRECTORY)
    try:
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
    finally:
        os.close(fd)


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
    fd = os.open(folder, os.O_RDONLY | os.O_DIRECTORY)
    try:
        assert m.consume(None, 10, fd, "result.xml", dict(entry, since=0)) == "excluded"
    finally:
        os.close(fd)
