# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
"""Authenticate routing input in a trusted process. Never pass its key to tests."""

from __future__ import annotations
from collections.abc import Callable
from datetime import datetime
import hashlib
import hmac
import json
from typing import Any, TypeGuard

Entries = dict[str, dict[str, Any]]
Runner = Callable[[str, dict[str, str]], dict[str, str | None]]


def signature(payload: dict[str, Any], key: bytes) -> str:
    if len(key) < 32:
        raise ValueError("Missing or weak signing key")
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    return hmac.new(key, raw, hashlib.sha256).hexdigest()


def sign(payload: dict[str, Any], key: bytes) -> dict[str, Any]:
    if "hmac" in payload:
        raise ValueError("Already signed")
    return {**payload, "hmac": signature(payload, key)}


def _is_timestamp(value: object) -> TypeGuard[int | float]:
    # JSON booleans must not be accepted as epoch seconds.
    return type(value) in (int, float)


def verify(signed: dict[str, Any], key: bytes, repo_id: str, env_key: str, policy: str, now: datetime) -> Entries:
    if not isinstance(signed, dict):
        raise ValueError("Missing manifest")
    payload = dict(signed)
    mac = payload.pop("hmac", None)
    if not isinstance(mac, str) or not mac.isascii() or not hmac.compare_digest(mac, signature(payload, key)):
        raise ValueError("Invalid signature")
    if (payload.get("repo_id"), payload.get("env_key"), payload.get("policy")) != (repo_id, env_key, policy):
        raise ValueError("Manifest scope mismatch")
    issued, expires = payload.get("issued"), payload.get("expires")
    clock = now.timestamp()
    if not _is_timestamp(issued) or not _is_timestamp(expires) or not issued <= clock < expires <= issued + 3600:
        raise ValueError("Stale manifest")
    entries = payload.get("entries")
    if not isinstance(entries, dict):
        raise ValueError("Invalid entries")
    for item in entries.values():
        if (
            not isinstance(item, dict)
            or not all(item.get(k) for k in ("episode", "reference", "owner", "signature"))
            or not _is_timestamp(item.get("expires"))
            or not clock < item["expires"] <= issued + 604800
        ):
            raise ValueError("Unconfirmed or expired episode")
    return entries


def partition(selected: frozenset[str], isolated: frozenset[str]) -> tuple[frozenset[str], frozenset[str]]:
    if not selected or not isolated <= selected:
        raise ValueError("Collection mismatch")
    return selected - isolated, isolated


def run_lanes(mapping: dict[str, str], entries: Entries, run: Runner) -> bool:
    """Run exact pytest node IDs. Results map each key to None on pass or its failure hash."""
    if len(set(mapping.values())) != len(mapping):
        raise ValueError("Duplicate pytest node")
    required, lab = partition(frozenset(mapping), frozenset(entries))
    passed = True
    for lane, keys in (("main", required), ("lab", lab)):
        if not keys:
            continue
        results = run(lane, {k: mapping[k] for k in sorted(keys)})
        if set(results) != keys:
            passed = False
            continue
        for k, failure in results.items():
            if failure is not None and (lane == "main" or not failure or failure != entries[k]["signature"]):
                passed = False
    return passed


class PytestSelection:
    """Pass this plugin to pytest.main on an unprivileged worker for one lane."""

    def __init__(self, node_ids: dict[str, str]):
        self.wanted = frozenset(node_ids.values())
        if not self.wanted or len(self.wanted) != len(node_ids):
            raise ValueError("Invalid pytest selection")

    def pytest_collection_modifyitems(self, config: Any, items: list[Any]) -> None:
        selected = [item for item in items if item.nodeid in self.wanted]
        if len(selected) != len(self.wanted) or {i.nodeid for i in selected} != self.wanted:
            raise ValueError("Unresolved pytest IDs")
        config.hook.pytest_deselected(items=[item for item in items if item.nodeid not in self.wanted])
        items[:] = selected
