# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Signed shadow plans. A lane is the smallest independently leasable batch."""
from __future__ import annotations

from collections import defaultdict
from dataclasses import asdict, dataclass, replace
from datetime import datetime
import hmac
import json
from pathlib import Path
import re
from typing import Iterable

from tools.orchestration.qa_case import canonical_rel_path
from tools.orchestration.qa_execution import engine


@dataclass(frozen=True)
class Work:
    path: str
    sha256: str
    duration_ms: int
    risk: int
    os: str = "linux"
    engine: str = "pytest"
    fixture: str = "default"
    affinity: str = ""

    @property
    def profile(self) -> tuple[str, str, str]:
        return self.os, self.engine, self.fixture


@dataclass(frozen=True)
class ShardPlan:
    plan_id: str
    revision: str
    units: tuple[str, ...]
    expires_at: str
    project: str
    source_digest: str
    run_id: str
    budget: int
    work: tuple[Work, ...]
    lanes: tuple[tuple[str, ...], ...]


def sign(key: bytes, domain: str, body: object) -> str:
    if not isinstance(key, bytes) or len(key) < 32:
        raise ValueError("Expected a private signing key of at least 32 bytes")
    raw = json.dumps([domain, body], sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hmac.digest(key, raw.encode(), "sha256").hex()


def label(value: str) -> str:
    if not isinstance(value, str) or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._-]{0,95}", value):
        raise ValueError("Invalid scope label")
    return value


def timestamp(value: str) -> float:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError("Timezone required")
    return parsed.timestamp()


def _validate(item: Work) -> None:
    if not isinstance(item, Work):
        raise ValueError("Expected file metadata")
    path = item.path
    if (canonical_rel_path(path) != path or path.startswith(("-", "@")) or ":" in path
            or not item.engine or engine(Path(path)) != item.engine):
        raise ValueError("Invalid runner or test path")
    for part in path.split("/"):
        if part.endswith((" ", ".")) or re.fullmatch(
                r"(?i)(con|prn|aux|nul|com[1-9]|lpt[1-9])", part.split(".")[0]):
            raise ValueError("Ambiguous Windows path")
    if item.os not in ("linux", "windows", "macos") or not re.fullmatch("[0-9a-f]{64}", item.sha256):
        raise ValueError("Invalid platform or digest")
    label(item.fixture)
    if item.affinity:
        label(item.affinity)
    for value in (item.duration_ms, item.risk):
        if type(value) is not int or value < 0:
            raise ValueError("Invalid duration or risk")


def _pack(work: tuple[Work, ...], budget: int) -> tuple[tuple[str, ...], ...]:
    """Reserve capacity for every profile before assigning spare lanes by LPT."""
    groups: dict[tuple[str, str], list[Work]] = defaultdict(list)
    for item in work:
        groups[(item.affinity, "" if item.affinity else item.path)].append(item)
    profiles = sorted({item.profile for item in work})
    if len(profiles) > budget:
        raise ValueError("Insufficient compatible capacity")
    lanes: list[list[str]] = [[] for _ in profiles]
    loads = [0] * len(lanes)
    batches = []
    for group in groups.values():
        if len({item.profile for item in group}) != 1:
            raise ValueError("Incompatible affinity")
        duration = sum(max(1, item.duration_ms) for item in group)
        batches.append((-duration, -max(item.risk for item in group),
                        tuple(item.path for item in group), group[0].profile))
    for cost, _, paths, profile in sorted(batches):
        index = min((i for i, p in enumerate(profiles) if p == profile), key=loads.__getitem__)
        if loads[index] and len(lanes) < budget:
            index = len(lanes)
            profiles.append(profile)
            lanes.append([])
            loads.append(0)
        lanes[index].extend(paths)
        loads[index] -= cost
    return tuple(tuple(lane) for lane in lanes)


def plan_shards(files: Iterable[Work], *, project: str, revision: str, source_digest: str,
                run_id: str, expires_at: str, budget: int, key: bytes) -> ShardPlan:
    label(project)
    label(run_id)
    timestamp(expires_at)
    if not re.fullmatch("[0-9a-f]{40}", revision) or not re.fullmatch("[0-9a-f]{64}", source_digest):
        raise ValueError("Invalid checkout identity")
    if type(budget) is not int or budget < 1:
        raise ValueError("Invalid worker budget")
    selected = tuple(files)
    for item in selected:
        _validate(item)
    if not selected or len({item.path.casefold() for item in selected}) != len(selected):
        raise ValueError("Empty or duplicate selection")
    work = tuple(sorted(selected, key=lambda item: item.path))
    unsigned = ShardPlan("", revision, tuple(item.path for item in work), expires_at,
                         project, source_digest, run_id, budget, work, _pack(work, budget))
    return replace(unsigned, plan_id=sign(key, "shadow-plan-v1", asdict(unsigned)))


def verify_plan(plan: ShardPlan, *, project: str, revision: str, source_digest: str,
                key: bytes, now: float) -> None:
    expected = sign(key, "shadow-plan-v1", asdict(replace(plan, plan_id="")))
    if not hmac.compare_digest(expected, plan.plan_id):
        raise ValueError("Invalid manifest signature")
    if plan.project != project:
        raise ValueError("Foreign project")
    if (revision, source_digest) != (plan.revision, plan.source_digest):
        raise ValueError("stale_base")
    if not now < timestamp(plan.expires_at):
        raise ValueError("Manifest expired")
