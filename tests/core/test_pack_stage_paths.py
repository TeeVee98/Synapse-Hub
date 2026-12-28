# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98)
# SPDX-License-Identifier: MIT
"""Path handling for the reversible npm metadata staging area."""

import os
from pathlib import Path

from tools.core import cu_payload


def test_stage_directory_preserves_drive_and_share_roots(tmp_path):
    stage = Path(".synapse/runtime/cu_pack_stage")
    if os.name != "nt":
        assert cu_payload._pack_stage_dir(tmp_path) == tmp_path / stage
        return
    for local, extended in (
        (r"C:\client", r"\\?\C:\client"),
        (r"\\server\share\client", r"\\?\UNC\server\share\client"),
    ):
        expected = Path(extended) / stage
        assert cu_payload._pack_stage_dir(Path(local)) == expected
        assert cu_payload._pack_stage_dir(Path(extended)) == expected


def test_sync_uses_shared_pack_lock_and_only_complete_backups(tmp_path, monkeypatch):
    from tools.core import setup_project

    stage = tmp_path / ".synapse/runtime/cu_pack_stage"
    stage.mkdir(parents=True)
    index = tmp_path / "skills_index.json"
    index.write_bytes(b"current")
    saved = stage / index.name
    saved.write_bytes(b"original")
    locks = []
    lock_class = setup_project.FileLock

    def track_lock(path, **kwargs):
        lock = lock_class(path, **kwargs)
        locks.append((Path(lock.target_path), lock.shared))
        return lock

    monkeypatch.setattr(setup_project, "FileLock", track_lock)
    assert setup_project.sync_source_bytes(tmp_path, index) == b"current"
    assert locks == [(stage.with_suffix(".lock"), True)]
    (stage / "saved_files.json").write_bytes(b'["skills_index.json"]')
    assert setup_project.sync_source_bytes(tmp_path, index) == b"original"
    saved.unlink()
    assert setup_project.sync_source_bytes(tmp_path, index) == b"current"
