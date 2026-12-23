# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Full SHA-256 harness run identity, atomic completion markers, and cross-OS locking."""
from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import time
from typing import Any, Iterator, Mapping

SCHEMA_VERSION = 1


@dataclass(frozen=True)
class RunIdentity:
    """Deterministic SHA-256 fingerprint binding harness tree, task inputs, and policy."""

    run_id: str
    harness_sha256: str
    inputs_sha256: str
    policy_hash: str


def _to_bytes(value: str | bytes) -> bytes:
    if isinstance(value, bytes):
        return value
    return str(value).encode("utf-8")


def fingerprint_tree(tree: Mapping[str, str | bytes]) -> str:
    """Compute a deterministic 64-hex SHA-256 digest over sorted relative paths and bytes."""
    pairs: list[list[str]] = []
    for raw_path in sorted(tree):
        posix_path = str(raw_path).replace("\\", "/")
        item_sha = hashlib.sha256(_to_bytes(tree[raw_path])).hexdigest()
        pairs.append([posix_path, item_sha])
    payload = json.dumps(pairs, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def _fingerprint_inputs(inputs: Mapping[str, Any] | str | bytes) -> str:
    if isinstance(inputs, bytes):
        return hashlib.sha256(inputs).hexdigest()
    if isinstance(inputs, str):
        return hashlib.sha256(inputs.encode("utf-8")).hexdigest()
    canonical = json.dumps(inputs, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()


def compute_run_identity(
    harness_tree: Mapping[str, str | bytes],
    inputs: Mapping[str, Any] | str | bytes,
    policy_hash: str,
) -> RunIdentity:
    """Build a full SHA-256 RunIdentity over harness content, inputs, and active policy hash."""
    clean_policy = policy_hash.strip() if isinstance(policy_hash, str) else ""
    if not clean_policy:
        raise ValueError("policy_hash must be a non-empty string")
    harness_sha = fingerprint_tree(harness_tree)
    inputs_sha = _fingerprint_inputs(inputs)
    combined = json.dumps(
        [SCHEMA_VERSION, harness_sha, inputs_sha, clean_policy],
        separators=(",", ":"),
        ensure_ascii=True,
    ).encode("utf-8")
    run_id = hashlib.sha256(combined).hexdigest()
    return RunIdentity(
        run_id=run_id,
        harness_sha256=harness_sha,
        inputs_sha256=inputs_sha,
        policy_hash=clean_policy,
    )


def _acquire_fcntl(fd: int, fcntl_mod: Any) -> bool:
    try:
        fcntl_mod.flock(fd, fcntl_mod.LOCK_EX | fcntl_mod.LOCK_NB)
        return True
    except (BlockingIOError, OSError):
        return False


def _acquire_msvcrt(fd: int, msvcrt_mod: Any) -> bool:
    try:
        os.lseek(fd, 0, os.SEEK_SET)
        msvcrt_mod.locking(fd, msvcrt_mod.LK_NBLCK, 1)
        return True
    except OSError:
        return False


def _release_lock(fd: int, selected: str, lock_mod: Any) -> None:
    if selected == "fcntl":
        lock_mod.flock(fd, lock_mod.LOCK_UN)
    else:
        os.lseek(fd, 0, os.SEEK_SET)
        lock_mod.locking(fd, lock_mod.LK_UNLCK, 1)


@contextmanager
def portable_file_lock(
    lock_path: Path,
    *,
    timeout: float = 5.0,
    backend: str | None = None,
    fcntl_module: Any = None,
    msvcrt_module: Any = None,
) -> Iterator[None]:
    """Acquire a cross-platform exclusive advisory file lock (POSIX fcntl or Windows msvcrt)."""
    selected = backend if backend is not None else ("msvcrt" if sys.platform == "win32" else "fcntl")
    if selected not in ("fcntl", "msvcrt"):
        raise ValueError(f"Unsupported lock backend: {selected}")
    if selected == "fcntl":
        lock_mod = fcntl_module if fcntl_module is not None else __import__("fcntl")
    else:
        lock_mod = msvcrt_module if msvcrt_module is not None else __import__("msvcrt")

    lock_path = Path(lock_path)
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(str(lock_path), os.O_CREAT | os.O_RDWR | getattr(os, "O_BINARY", 0), 0o600)
    acquired = False
    deadline = time.monotonic() + max(0.0, float(timeout))
    waiter = threading.Event()
    try:
        if os.fstat(fd).st_size == 0:
            os.write(fd, b"\x00")
        while not acquired:
            acquired = _acquire_fcntl(fd, lock_mod) if selected == "fcntl" else _acquire_msvcrt(fd, lock_mod)
            if acquired:
                break
            if time.monotonic() >= deadline:
                raise TimeoutError(f"Timed out acquiring file lock: {lock_path}")
            waiter.wait(0.01)
        yield
    finally:
        try:
            if acquired:
                _release_lock(fd, selected, lock_mod)
        finally:
            os.close(fd)


def write_runmark(
    marker_path: Path,
    identity: RunIdentity,
    *,
    metadata: Mapping[str, Any] | None = None,
) -> Path:
    """Atomically persist a completion runmark under a portable exclusive file lock."""
    target = Path(marker_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    payload: dict[str, Any] = {
        "schema": SCHEMA_VERSION,
        "run_id": identity.run_id,
        "harness_sha256": identity.harness_sha256,
        "inputs_sha256": identity.inputs_sha256,
        "policy_hash": identity.policy_hash,
    }
    if metadata:
        payload["metadata"] = dict(metadata)
    encoded = (json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=True) + "\n").encode("utf-8")
    lock_file = target.with_suffix(target.suffix + ".lock")
    with portable_file_lock(lock_file):
        with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
            staged = Path(tmp) / "runmark.tmp"
            with staged.open("wb") as stream:
                stream.write(encoded)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(staged, target)
    return target


def check_runmark_reuse(marker_path: Path, expected: RunIdentity) -> tuple[bool, tuple[str, ...]]:
    """Verify whether an existing runmark matches expected identity, returning mismatch reasons."""
    target = Path(marker_path)
    if not target.is_file():
        return False, ("missing_marker",)
    try:
        data = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, ValueError, UnicodeDecodeError):
        return False, ("corrupt_marker",)
    if not isinstance(data, dict) or data.get("schema") != SCHEMA_VERSION:
        return False, ("corrupt_marker",)
    reasons: list[str] = []
    for field in ("harness_sha256", "inputs_sha256", "policy_hash", "run_id"):
        if data.get(field) != getattr(expected, field):
            reasons.append(f"{field}_mismatch")
    if reasons:
        return False, tuple(reasons)
    return True, ()
