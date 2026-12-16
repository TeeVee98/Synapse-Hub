#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""
tools/lint/scan_cache.py — Content-Hashed Incremental Scan Cache (ADR-0071)
---------------------------------------------------------------------------
Provides a zero-dependency, fail-open, atomically persisted per-file SHA-256
cache under `<repo_root>/.synapse/runtime/cache/` for static linters and
mutation sentinels (Gate 7 `infer_linter.py` & Gate 8 `micro_mutator.py`).

Invariants:
  - Pure content SHA-256 validation (immune to frozen-mtime / `os.utime` drift).
  - Full cache invalidation when schema version or tool/context fingerprint drifts.
  - Atomic rename writes (`tempfile` + `os.replace`) with zero stray `.tmp` files.
  - Fail-open on corrupt/truncated JSON or read-only cache directories.
  - Global opt-out via `SYNAPSE_NO_LINT_CACHE=1`.
"""

from __future__ import annotations

import copy
import hashlib
import json
import logging
import os
import tempfile
from pathlib import Path
from typing import Any, Dict, Optional, Sequence, Union

logger = logging.getLogger("synapse.lint.scan_cache")

ENV_DISABLE_CACHE = "SYNAPSE_NO_LINT_CACHE"
_TRUTHY_FLAGS = frozenset({"1", "true", "yes", "on"})


def is_cache_disabled(explicit_no_cache: bool = False) -> bool:
    """Return True when caching is disabled by explicit flag or environment variable."""
    if explicit_no_cache:
        return True
    raw = os.environ.get(ENV_DISABLE_CACHE, "").strip().lower()
    return raw in _TRUTHY_FLAGS


def compute_bytes_sha256(data: bytes) -> str:
    """Compute hexadecimal SHA-256 digest of raw bytes."""
    return hashlib.sha256(data).hexdigest()


def compute_file_sha256(file_path: Union[str, os.PathLike[str]]) -> str:
    """Compute hexadecimal SHA-256 digest of a file's raw bytes (empty string if unreadable)."""
    try:
        raw = Path(file_path).read_bytes()
    except OSError:
        return ""
    return hashlib.sha256(raw).hexdigest()


def compute_context_fingerprint(*parts: str) -> str:
    """Combine ordered context components into a single deterministic SHA-256 fingerprint."""
    hasher = hashlib.sha256()
    for part in parts:
        encoded = part.encode("utf-8", errors="replace")
        hasher.update(str(len(encoded)).encode("ascii"))
        hasher.update(b":")
        hasher.update(encoded)
        hasher.update(b"\n")
    return hasher.hexdigest()


def compute_tree_fingerprint(
    file_paths: Sequence[Union[str, os.PathLike[str]]],
    base_dir: Optional[Union[str, os.PathLike[str]]] = None,
) -> str:
    """Compute deterministic SHA-256 fingerprint over a set of file paths and their raw contents."""
    hasher = hashlib.sha256()
    base = Path(base_dir).resolve() if base_dir is not None else None
    normalized: list[tuple[str, Path]] = []
    for raw_path in file_paths:
        p = Path(raw_path)
        if base is not None:
            try:
                rel = p.resolve().relative_to(base).as_posix()
            except ValueError:
                rel = p.as_posix()
        else:
            rel = p.as_posix()
        normalized.append((rel, p))
    normalized.sort(key=lambda item: item[0])

    for rel, path_obj in normalized:
        file_hash = compute_file_sha256(path_obj)
        hasher.update(rel.encode("utf-8", errors="replace"))
        hasher.update(b"\0")
        hasher.update(file_hash.encode("ascii"))
        hasher.update(b"\n")
    return hasher.hexdigest()


def resolve_cache_file(repo_root: Union[str, os.PathLike[str]], cache_name: str) -> Path:
    """Resolve canonical ADR-0071 runtime cache file path under `.synapse/runtime/cache/`."""
    safe_name = Path(cache_name).name
    return Path(repo_root) / ".synapse" / "runtime" / "cache" / safe_name


class ScanCache:
    """Per-file SHA-256 validated JSON cache with atomic persistence and fail-open recovery."""

    def __init__(
        self,
        cache_path: Path,
        schema_version: str,
        context_fingerprint: str,
        entries: Optional[Dict[str, Dict[str, Any]]] = None,
    ) -> None:
        self.cache_path = cache_path
        self.schema_version = schema_version
        self.context_fingerprint = context_fingerprint
        self._entries: Dict[str, Dict[str, Any]] = entries if entries is not None else {}
        self._dirty = False

    @classmethod
    def load(
        cls,
        cache_path: Union[str, os.PathLike[str]],
        schema_version: str,
        context_fingerprint: str,
    ) -> "ScanCache":
        """Load cache from disk; fail open to an empty cache on corruption or context mismatch."""
        path_obj = Path(cache_path)
        entries: Dict[str, Dict[str, Any]] = {}
        try:
            if path_obj.is_file():
                raw = json.loads(path_obj.read_text(encoding="utf-8"))
                if (
                    isinstance(raw, dict)
                    and raw.get("schema_version") == schema_version
                    and raw.get("context_fingerprint") == context_fingerprint
                    and isinstance(raw.get("entries"), dict)
                ):
                    loaded_entries = raw["entries"]
                    for k, v in loaded_entries.items():
                        if isinstance(k, str) and isinstance(v, dict) and isinstance(v.get("sha256"), str):
                            entries[k] = v
        except (OSError, ValueError, TypeError):
            entries = {}
        return cls(path_obj, schema_version, context_fingerprint, entries)

    def get(self, key: str, content_sha256: str) -> Optional[Dict[str, Any]]:
        """Return deep-copied cached payload if key and content SHA-256 both match."""
        if not content_sha256:
            return None
        entry = self._entries.get(key)
        if not isinstance(entry, dict):
            return None
        if entry.get("sha256") != content_sha256:
            return None
        payload = entry.get("payload")
        if not isinstance(payload, dict):
            return None
        return copy.deepcopy(payload)

    def put(self, key: str, content_sha256: str, payload: Dict[str, Any]) -> None:
        """Store payload keyed by path and content SHA-256."""
        if not content_sha256:
            return
        self._entries[key] = {
            "sha256": content_sha256,
            "payload": copy.deepcopy(payload),
        }
        self._dirty = True

    def prune_missing(self, valid_keys: Sequence[str]) -> None:
        """Drop cache entries for files no longer present in the scanned target."""
        valid_set = set(valid_keys)
        stale = [k for k in self._entries if k not in valid_set]
        if stale:
            for k in stale:
                del self._entries[k]
            self._dirty = True

    @property
    def dirty(self) -> bool:
        return self._dirty

    def save(self) -> bool:
        """Atomically persist cache JSON to disk; fail open returning False on unwritable paths."""
        if not self._dirty and self.cache_path.is_file():
            return True
        tmp_path: Optional[Path] = None
        try:
            self.cache_path.parent.mkdir(parents=True, exist_ok=True)
            payload = {
                "schema_version": self.schema_version,
                "context_fingerprint": self.context_fingerprint,
                "entries": self._entries,
            }
            fd, raw_tmp = tempfile.mkstemp(
                dir=str(self.cache_path.parent),
                prefix=f".{self.cache_path.name}.",
                suffix=".tmp",
            )
            tmp_path = Path(raw_tmp)
            try:
                with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
                    json.dump(payload, fh, separators=(",", ":"))
            except Exception:
                tmp_path.unlink(missing_ok=True)
                raise
            os.replace(str(tmp_path), str(self.cache_path))
            self._dirty = False
            return True
        except OSError as exc:
            logger.debug("ScanCache atomic save failed for %s: %s", self.cache_path, exc)
            if tmp_path is not None:
                try:
                    tmp_path.unlink(missing_ok=True)
                except OSError as cleanup_exc:
                    logger.debug("ScanCache temp cleanup failed for %s: %s", tmp_path, cleanup_exc)
            return False
