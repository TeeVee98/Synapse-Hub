# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""TC-37 contract tests for SHA-256 run identity, atomic runmarks, and cross-OS locking."""
from __future__ import annotations

from dataclasses import FrozenInstanceError
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest

from tools.harness.runmark import (
    check_runmark_reuse,
    compute_run_identity,
    fingerprint_tree,
    portable_file_lock,
    write_runmark,
)


def test_positive_sha256_identity_and_atomic_reuse(tmp_path: Path) -> None:
    tree_a = {"b.py": "print(2)\n", "a.py": b"print(1)\n"}
    tree_b = {"a.py": "print(1)\n", "b.py": b"print(2)\n"}
    assert fingerprint_tree(tree_a) == fingerprint_tree(tree_b)
    assert len(fingerprint_tree(tree_a)) == 64

    id_a = compute_run_identity(tree_a, {"task": "t1", "seed": 7}, "pol-v1")
    id_b = compute_run_identity(tree_b, {"seed": 7, "task": "t1"}, "pol-v1")
    assert id_a == id_b
    assert len(id_a.run_id) == 64 and len(id_a.harness_sha256) == 64 and len(id_a.inputs_sha256) == 64
    with pytest.raises(FrozenInstanceError):
        id_a.policy_hash = "tampered"  # type: ignore[misc]

    marker = tmp_path / "markers" / "run.json"
    written = write_runmark(marker, id_a, metadata={"runner": "local"})
    assert written == marker and marker.is_file()
    assert b"\r\n" not in marker.read_bytes()

    ok, reasons = check_runmark_reuse(marker, id_b)
    assert ok is True and reasons == ()


def test_negative_mismatches_and_corrupt_markers(tmp_path: Path) -> None:
    base_tree = {"AGENTS.md": "rules\n"}
    base_id = compute_run_identity(base_tree, {"case": 1}, "pol-v1")
    marker = tmp_path / "run.json"

    assert check_runmark_reuse(marker, base_id) == (False, ("missing_marker",))

    marker.write_text("{corrupt", encoding="utf-8")
    assert check_runmark_reuse(marker, base_id) == (False, ("corrupt_marker",))

    marker.write_text("[]", encoding="utf-8")
    assert check_runmark_reuse(marker, base_id) == (False, ("corrupt_marker",))

    write_runmark(marker, base_id)

    harness_changed = compute_run_identity({"AGENTS.md": "rules!\n"}, {"case": 1}, "pol-v1")
    ok, reasons = check_runmark_reuse(marker, harness_changed)
    assert not ok and "harness_sha256_mismatch" in reasons

    input_changed = compute_run_identity(base_tree, {"case": 2}, "pol-v1")
    ok, reasons = check_runmark_reuse(marker, input_changed)
    assert not ok and "inputs_sha256_mismatch" in reasons

    policy_changed = compute_run_identity(base_tree, {"case": 1}, "pol-v2")
    ok, reasons = check_runmark_reuse(marker, policy_changed)
    assert not ok and "policy_hash_mismatch" in reasons

    renamed_tree = compute_run_identity({"OTHER.md": "rules\n"}, {"case": 1}, "pol-v1")
    assert renamed_tree.harness_sha256 != base_id.harness_sha256


def test_cross_platform_lock_backends_and_timeout(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    lock_file = tmp_path / "state.lock"
    with portable_file_lock(lock_file, timeout=1.0):
        assert lock_file.exists()

    if sys.platform == "win32":
        with portable_file_lock(lock_file, timeout=1.0, backend="msvcrt"):
            assert lock_file.exists()
    else:
        msvcrt_calls: list[tuple[str, int]] = []
        fake_msvcrt = SimpleNamespace(
            LK_NBLCK=2,
            LK_UNLCK=0,
            locking=lambda fd, mode, nbytes: msvcrt_calls.append(("locking", mode)),
        )
        with portable_file_lock(lock_file, timeout=1.0, backend="msvcrt", msvcrt_module=fake_msvcrt):
            assert ("locking", 2) in msvcrt_calls
        assert ("locking", 0) in msvcrt_calls

    calls: list[tuple[str, int]] = []
    fake_fcntl = SimpleNamespace(
        LOCK_EX=2,
        LOCK_NB=4,
        LOCK_UN=8,
        flock=lambda fd, flags: calls.append(("flock", flags)),
    )
    with portable_file_lock(lock_file, timeout=1.0, backend="fcntl", fcntl_module=fake_fcntl):
        assert ("flock", 6) in calls
    assert ("flock", 8) in calls

    def _always_busy(fd: int, flags: int) -> None:
        if flags & 4:
            raise BlockingIOError("busy")

    busy_fcntl = SimpleNamespace(LOCK_EX=2, LOCK_NB=4, LOCK_UN=8, flock=_always_busy)
    with pytest.raises(TimeoutError, match="lock"):
        with portable_file_lock(lock_file, timeout=0.05, backend="fcntl", fcntl_module=busy_fcntl):
            pass

    def _busy_msvcrt(fd: int, mode: int, nbytes: int) -> None:
        raise OSError("locked")

    busy_msvcrt = SimpleNamespace(LK_NBLCK=2, LK_UNLCK=0, locking=_busy_msvcrt)
    with pytest.raises(TimeoutError, match="lock"):
        with portable_file_lock(lock_file, timeout=0.05, backend="msvcrt", msvcrt_module=busy_msvcrt):
            pass

    with pytest.raises(ValueError, match="backend"):
        with portable_file_lock(lock_file, backend="unknown"):
            pass


def test_non_ascii_canonical_ensure_ascii_stability() -> None:
    import hashlib
    import json

    tree = {"caf\u00e9.py": "x"}
    expected_tree_payload = json.dumps(
        [["caf\u00e9.py", hashlib.sha256(b"x").hexdigest()]],
        separators=(",", ":"),
        ensure_ascii=True,
    ).encode("utf-8")
    assert fingerprint_tree(tree) == hashlib.sha256(expected_tree_payload).hexdigest()

    ident = compute_run_identity({}, {"note": "caf\u00e9"}, "pol-\u00e9")
    expected_inputs = json.dumps({"note": "caf\u00e9"}, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
    assert ident.inputs_sha256 == hashlib.sha256(expected_inputs).hexdigest()
    expected_combined = json.dumps([1, ident.harness_sha256, ident.inputs_sha256, "pol-\u00e9"], separators=(",", ":"), ensure_ascii=True).encode("utf-8")
    assert ident.run_id == hashlib.sha256(expected_combined).hexdigest()


def test_boundary_empty_tree_and_invalid_policy(tmp_path: Path) -> None:
    empty_id = compute_run_identity({}, b"", "pol-empty")
    assert len(empty_id.harness_sha256) == 64
    marker = tmp_path / "empty.json"
    write_runmark(marker, empty_id)
    assert check_runmark_reuse(marker, empty_id) == (True, ())

    with pytest.raises(ValueError, match="policy_hash"):
        compute_run_identity({}, "", "   ")
